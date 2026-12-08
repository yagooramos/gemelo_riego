"""Pruebas del gemelo en marcha (0.18): salud, plan y órdenes, API de equipos, registro, SOSA y bucle cerrado."""
import io
import json
from datetime import datetime, timedelta
from pathlib import Path
import random
import tempfile
import threading
import unittest
from unittest import mock

import alertas
import clima
import gemelo
import operacion
import salud
import sensores
from campo_virtual import CampoVirtual
from finca import validar_proyecto
from operacion import Operacion, Servicio, enclavamientos, nivel, plan
from servidor import Repositorio, crear_servidor
from test_sensores import clima_falso, finca_prueba

T0 = datetime(2026, 12, 3, 23, 30)  # media hora después de la última hora pasada de clima_falso()
BASE = clima_falso()


class Reloj:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t

    def avanzar(self, **kw):
        self.t += timedelta(**kw)


def clima_movil(reloj):
    """El clima de prueba con la previsión desde la hora del reloj, como el de Open-Meteo con el paso del tiempo."""
    def prevision(lat, lon, dias_pasados=14, dias_futuros=7, **kw):
        hoy = reloj().strftime("%Y-%m-%dT%H:00")
        return {**BASE, "horas": [dict(h, prevision=h["ts"][:16] > hoy) for h in BASE["horas"]]}
    return prevision


def finca_fresa():
    """Frutales con fresa en suelo franco arenoso: raíz corta, así que el gemelo necesita regar en las próximas horas."""
    f = finca_prueba(ident=None)
    for n in f["nodos"]:
        if n["tipo"] == "zona":
            n["agronomia"] = {**(n.get("agronomia") or {}), "cultivo": "fresa", "suelo": "franco_arenoso"}
    return validar_proyecto(f)


# ---------------------------------------------------------------- Salud
class Salud(unittest.TestCase):
    def test_intervalo_del_nis(self):
        self.assertIsNone(salud.intervalo_nis(0))
        lo, hi = salud.intervalo_nis(50)  # χ²(50): 32,36 y 71,42 (tablas)
        self.assertAlmostEqual(lo, 32.36 / 50, delta=0.01)
        self.assertAlmostEqual(hi, 71.42 / 50, delta=0.01)
        lo, hi = salud.intervalo_nis(500)
        self.assertTrue(lo < 1 < hi and hi - lo < 0.3)

    def test_resumen(self):
        self.assertEqual(salud.resumen([{"salud": None}])["estado"], "sin_sensores")
        zonas = [{"salud": {"estado": "sincronizado"}}, {"salud": {"estado": "desviado"}}, {"salud": None}]
        self.assertEqual(salud.resumen(zonas), {"estado": "desviado", "zonas_con_sonda": 2, "desviadas": 1, "sin_datos": 0})

    def test_modelo_perfecto_queda_sincronizado(self):
        """Lecturas generadas por el propio modelo con el ruido de la sonda: el gemelo debe darse por sincronizado."""
        p = finca_prueba()
        with mock.patch.object(clima, "prevision", return_value=clima_falso()):
            libre = gemelo.finca(p)
            rng = random.Random(3)
            filas = []
            for z in libre["zonas"]:
                s = z["serie"]
                for k in range(libre["ahora"] + 1):
                    filas.append({"zona": z["id"], "tipo": "humedad", "ts": s["ts"][k], "valor": round(s["sim"][k] + rng.gauss(0, 0.2), 2),
                                  "origen": "simulado"})
                    filas.append({"zona": z["id"], "tipo": "riego_l", "ts": s["ts"][k], "valor": s["riego"][k] * z["area_m2"],
                                  "origen": "simulado"})
            r = gemelo.finca(p, lecturas=lambda d, h: [f for f in filas if d <= f["ts"] <= h])
        for z in r["zonas"]:
            with self.subTest(zona=z["id"]):
                s = z["salud"]
                self.assertEqual(s["estado"], "sincronizado")
                self.assertLess(s["rmse_24h"], 0.5 * s["limite_24h"])
                self.assertIsNone(s["deriva"])
                self.assertNotEqual(s["consistencia"], "optimista")
                self.assertGreaterEqual(s["dias_24h"], 5)
        self.assertEqual(r["salud"]["estado"], "sincronizado")

    def test_modelo_sesgado_desviado_y_tras_ajustar_sincronizado(self):
        p = finca_prueba()
        with mock.patch.object(clima, "prevision", return_value=clima_falso()):
            filas, _ = sensores.simulados(p)
            filas = [dict(f, origen="simulado") for f in filas]
            cargar = lambda d, h: [f for f in filas if d <= f["ts"] <= h]  # noqa: E731
            r = gemelo.finca(p, lecturas=cargar)
            self.assertEqual(r["salud"]["estado"], "desviado")
            tipos = {(a["zona_id"], a["tipo"]) for a in alertas.evaluar(r)}
            self.assertIn((r["zonas"][0]["id"], "desviacion"), tipos)
            self.assertNotIn((r["zonas"][0]["id"], "calibrar"), tipos)  # la desviación ya lleva la acción de ajustar
            c = sensores.calibrar(p, cargar)
            q = json.loads(json.dumps(p))
            for n in q["nodos"]:
                z = next((x for x in c["zonas"] if x["zona_id"] == n["id"]), None)
                if z:
                    n["agronomia"].update({k: v for k, v in z["despues"].items() if k != "rmse"}, calibrada="2026-12-03")
            r2 = gemelo.finca(validar_proyecto(q), lecturas=cargar)
        for z1, z2 in zip(r["zonas"], r2["zonas"]):
            self.assertLess(z2["salud"]["rmse_24h"], z1["salud"]["rmse_24h"])
        self.assertEqual(r2["salud"]["estado"], "sincronizado")

    def test_sin_datos_si_la_sonda_calla(self):
        p = finca_prueba()
        with mock.patch.object(clima, "prevision", return_value=clima_falso()):
            filas, _ = sensores.simulados(p)
            corte = "2026-12-03T12:00"
            filas = [dict(f, origen="simulado") for f in filas if f["ts"] <= corte]
            r = gemelo.finca(p, lecturas=lambda d, h: [f for f in filas if d <= f["ts"] <= h])
        self.assertTrue(all(z["salud"]["estado"] == "sin_datos" and z["salud"]["ultima_lectura_h"] == 11 for z in r["zonas"]))


# ---------------------------------------------------------------- Plan, enclavamientos y nivel
def resultado_falso(riego_z1, ahora=2, lamina=2.0, area=100.0, aplazable=None):
    ts = [(datetime(2026, 12, 4) + timedelta(hours=k)).strftime("%Y-%m-%dT%H:%M") for k in range(len(riego_z1))]
    z = lambda i, riego: {"id": i, "nombre": f"Zona {i}", "lamina_mm_h": lamina, "area_m2": area,  # noqa: E731
                          "hoy": {"horas_hasta_estres": 30}, "aplazable": aplazable, "serie": {"ts": ts, "riego": riego}}
    return {"ahora": ahora, "zonas": [z("Z1", riego_z1), z("Z2", [0.0] * len(riego_z1))]}


class Plan(unittest.TestCase):
    def test_siguiente_riego_de_cada_zona(self):
        r = resultado_falso([0, 0, 0, 0, 2, 2, 0, 2])
        items = plan(r, datetime(2026, 12, 4, 2, 20))
        self.assertEqual(len(items), 1)
        it = items[0]
        self.assertEqual((it["zona_id"], it["inicio"], it["mm"], it["minutos"], it["litros"]),
                         ("Z1", datetime(2026, 12, 4, 3), 4, 120, 400))
        self.assertIn("estrés en 30 h", it["motivo"])
        self.assertEqual(plan(r, datetime(2026, 12, 4, 2, 20), horizonte_h=0.5), [])

    def test_riego_inmediato_empieza_ahora(self):
        items = plan(resultado_falso([0, 0, 0, 3]), datetime(2026, 12, 4, 2, 20, 33))
        self.assertEqual(items[0]["inicio"], datetime(2026, 12, 4, 2, 20))


class Enclavamientos(unittest.TestCase):
    def test_motivos(self):
        item = {"zona_id": "Z1"}
        a = lambda tipo, nivel, zona="Z1": {"tipo": tipo, "nivel": nivel, "zona_id": zona}  # noqa: E731
        self.assertEqual(enclavamientos(item, [a("fuga", "info"), a("fuga", "aviso", "Z2"), a("estres", "critica")]), [])
        self.assertEqual(len(enclavamientos(item, [a("agua_valvula_cerrada", "aviso")])), 1)
        self.assertIn("presión", enclavamientos(item, [a("presion", "critica")])[0])
        self.assertEqual(enclavamientos(item, [a("presion", "aviso")]), [])
        self.assertIn("depósito", enclavamientos(item, [a("deposito", "critica", None)])[0])


class Nivel(unittest.TestCase):
    def test_niveles_de_integracion(self):
        ahora = T0
        reciente, viejo = (ahora - timedelta(hours=1)).isoformat(), (ahora - timedelta(days=3)).isoformat()
        self.assertEqual(nivel([], True, ahora)["id"], "modelo")
        envia = {"lecturas_ts": reciente, "ordenes_ts": None, "simulado": False}
        self.assertEqual(nivel([envia], True, ahora)["id"], "sombra")
        self.assertEqual(nivel([dict(envia, lecturas_ts=viejo)], True, ahora)["id"], "modelo")
        ambos = dict(envia, ordenes_ts=reciente, simulado=True)
        n = nivel([ambos], True, ahora)
        self.assertEqual((n["id"], n["entrada"], n["salida"], n["simulado"], n["siguiente"]), ("gemelo", True, True, True, None))
        self.assertEqual(nivel([ambos], False, ahora)["id"], "sombra")  # en pausa, las órdenes no salen
        self.assertFalse(nivel([envia, dict(ambos, simulado=False)], True, ahora)["simulado"])


# ---------------------------------------------------------------- Órdenes
class Ordenes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Repositorio(Path(self.tmp.name) / "op.db")
        self.op = Operacion(self.repo)
        self.reloj = Reloj()
        self.patch = mock.patch.object(operacion, "reloj", self.reloj)
        self.patch.start()
        self.f = "finca1"
        eq, clave = self.op.nuevo_equipo(self.f, "Controlador")
        self.eq = self.op.autenticar(clave)

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def item(self, zona="Z1", h=1.0, minutos=60.0, ap=None):
        return {"zona_id": zona, "zona": f"Zona {zona}", "inicio": self.reloj() + timedelta(hours=h), "minutos": minutos,
                "mm": minutos / 30, "litros": minutos * 20, "motivo": "Prueba.", "aplazable": ap}

    def replan(self, items, alertas_=(), memoria=None):
        modo = self.op._fila(self.f)["modo"]
        with self.repo.connect() as db:
            self.op.replanificar(db, self.f, items, list(alertas_), modo, memoria if memoria is not None else {})

    def vivas(self):
        return [o for o in self.op.ordenes(self.f) if o["estado"] in operacion.ABIERTAS + operacion.EN_EQUIPO]

    def test_asesor_propone_y_una_persona_aprueba(self):
        self.op.activar(self.f, "asesor")
        self.replan([self.item()])
        self.replan([self.item(h=1.2)])  # mismo riego: no se duplica
        (o,) = self.vivas()
        self.assertEqual(o["estado"], "propuesta")
        self.assertEqual(self.op.entregar(self.eq), [])  # sin aprobar no sale
        self.op.decidir(self.f, o["id"], "aprobar")
        self.replan([self.item(h=5, minutos=200)])  # aprobada por una persona: el gemelo ya no la toca ni propone otra
        (o,) = self.vivas()
        self.assertEqual((o["estado"], o["minutos"], o["historial"][-1]["por"]), ("aprobada", 60, "usuario"))
        (e,) = self.op.entregar(self.eq)
        self.assertEqual((e["id"], e["estado"], e["minutos"]), (o["id"], "enviada", 60))
        self.assertEqual(self.op.entregar(self.eq), [e])  # la sigue viendo mientras no informe de ella
        self.reloj.avanzar(hours=1)
        self.op.informar(self.eq, o["id"], {"estado": "en_curso"})
        self.reloj.avanzar(hours=1)
        self.op.informar(self.eq, o["id"], {"estado": "ejecutada", "litros": 1150})
        o = next(x for x in self.op.ordenes(self.f) if x["id"] == o["id"])
        self.assertEqual((o["estado"], o["resultado"]["cumplimiento_pct"]), ("ejecutada", 95.8))
        textos = [e["texto"] for e in self.op.eventos(self.f)]
        self.assertTrue(any("El gemelo propone: regar Zona Z1" in t for t in textos))
        self.assertTrue(any("1 150 L de 1 200 L previstos" in t for t in textos))
        self.assertFalse(any("revisa goteros" in t for t in textos))

    def test_automatico_sigue_al_plan(self):
        self.op.activar(self.f, "automatico")
        self.replan([self.item(h=3)])
        (o,) = self.vivas()
        self.assertEqual(o["estado"], "aprobada")
        self.assertEqual(self.op.entregar(self.eq), [])  # empieza dentro de 3 h: el equipo la recibe 2 h antes
        n = len(self.op.eventos(self.f))
        self.replan([self.item(h=3.5, minutos=66)])  # retoque pequeño: nada
        self.replan([self.item(h=3.5, minutos=90)])  # +50 % de minutos: se ajusta sin ruido en el registro
        self.assertEqual(len(self.op.eventos(self.f)), n)
        self.replan([self.item(h=8, minutos=90)])  # cambia de hora: se mueve y se registra
        (o2,) = self.vivas()
        self.assertEqual((o2["id"], o2["minutos"], o2["inicio"]), (o["id"], 90, (T0 + timedelta(hours=8)).strftime("%Y-%m-%dT%H:%M")))
        self.assertIn("mueve el riego", self.op.eventos(self.f)[0]["texto"])
        self.replan([self.item(h=30)])  # más allá del horizonte: la orden abierta sigue al plan, no se anula
        self.assertEqual(len(self.vivas()), 1)
        self.replan([])
        self.assertEqual(self.vivas(), [])
        self.assertEqual(self.op.ordenes(self.f)[0]["estado"], "anulada")
        self.replan([self.item(h=30)])  # lejos y sin orden abierta: todavía no se propone
        self.assertEqual(self.vivas(), [])

    def test_un_riego_comprometido_por_zona(self):
        self.op.activar(self.f, "automatico")
        self.replan([self.item(h=1), self.item("Z2", h=1)])
        self.assertEqual(len(self.op.entregar(self.eq)), 2)
        self.replan([self.item(h=6), self.item("Z2", h=1.2)])
        vivas = self.vivas()
        self.assertEqual(sorted((o["zona"], o["estado"]) for o in vivas), [("Z1", "enviada"), ("Z2", "enviada")])

    def test_caducada_y_sin_confirmar(self):
        self.op.activar(self.f, "asesor")
        self.replan([self.item(h=0.5, minutos=30), self.item("Z2", h=0.5)])
        z2 = next(o for o in self.vivas() if o["zona"] == "Z2")
        self.op.decidir(self.f, z2["id"], "aprobar")
        self.op.entregar(self.eq)
        self.reloj.avanzar(hours=1.5)
        self.replan([])
        estados = {o["zona"]: o["estado"] for o in self.op.ordenes(self.f)}
        self.assertEqual(estados, {"Z1": "caducada", "Z2": "enviada"})
        self.reloj.avanzar(hours=2.5)
        self.replan([])
        self.assertEqual({o["zona"]: o["estado"] for o in self.op.ordenes(self.f)}["Z2"], "sin_confirmar")

    def test_retencion_por_averia(self):
        fuga = [{"tipo": "agua_valvula_cerrada", "nivel": "aviso", "zona_id": "Z1"}]
        for modo, liberada in (("asesor", "propuesta"), ("automatico", "aprobada")):
            with self.subTest(modo=modo):
                self.op.activar(self.f, modo)
                self.replan([self.item()], fuga)
                (o,) = self.vivas()
                self.assertEqual(o["estado"], "retenida")
                self.assertIn("válvula cerrada", o["retencion"][0])
                self.assertEqual(self.op.entregar(self.eq), [])
                self.replan([self.item()])
                (o,) = self.vivas()
                self.assertEqual(o["estado"], liberada)
                self.replan([self.item()], fuga)
                self.assertEqual(self.vivas()[0]["estado"], "retenida")
                self.op.decidir(self.f, o["id"], "rechazar")
                self.assertEqual(self.vivas(), [])

    def test_aplazar_por_lluvia(self):
        ap = {"ts": "2026-12-05T10:00", "lluvia_mm": 12.0}
        memoria = {}
        self.op.activar(self.f, "automatico")
        self.replan([self.item(ap=ap)], memoria=memoria)
        self.replan([self.item(ap=ap)], memoria=memoria)
        self.assertEqual(self.vivas(), [])
        self.assertEqual(sum(e["tipo"] == "aplazado" for e in self.op.eventos(self.f)), 1)
        self.op.cambiar_modo(self.f, "asesor")
        self.replan([self.item(ap=ap)], memoria=memoria)
        (o,) = self.vivas()
        self.assertEqual(o["estado"], "propuesta")
        self.assertIn("Se puede aplazar", o["historial"][0]["nota"])

    def test_limites_de_duracion(self):
        self.op.activar(self.f, "automatico")
        self.replan([self.item(minutos=600), self.item("Z2", minutos=0.4)])
        (o,) = self.vivas()
        self.assertEqual((o["zona"], o["minutos"], o["litros"]), ("Z1", 240, 4800))

    def test_pausa_y_modo(self):
        self.op.activar(self.f, "asesor")
        self.replan([self.item(), self.item("Z2")])
        self.op.cambiar_modo(self.f, "automatico")  # las propuestas pendientes quedan aprobadas
        self.assertEqual({o["estado"] for o in self.vivas()}, {"aprobada"})
        self.op.pausar(self.f)
        self.assertEqual(self.vivas(), [])
        self.op.regar(self.f, {"nodos": [{"id": "Z1", "tipo": "zona", "nombre": "Uno", "caudal_m3h": 1.2, "superficie_m2": 100}]}, "Z1", 10)
        self.assertEqual(self.op.entregar(self.eq), [])  # en pausa no sale nada
        with self.assertRaises(ValueError):
            self.op.cambiar_modo(self.f, "otro")
        with self.assertRaises(ValueError):
            self.op.pausar("otra")

    def test_riego_manual(self):
        self.op.activar(self.f, "asesor")
        proyecto = {"nodos": [{"id": "Z1", "tipo": "zona", "nombre": "Uno", "caudal_m3h": 1.2, "superficie_m2": 100}]}
        o = self.op.regar(self.f, proyecto, "Z1", 30)
        self.assertEqual((o["estado"], o["origen"], o["litros"], o["mm"]), ("aprobada", "usuario", 600, 6))
        self.assertTrue(self.op.comprometida(o))
        self.assertEqual(self.op.regar(self.f, proyecto, "Z1", 10, {"Z1": 0.6})["litros"], 100)
        for zona, minutos in (("Z9", 10), ("Z1", 0), ("Z1", 500), ("Z1", "x")):
            with self.assertRaises(ValueError):
                self.op.regar(self.f, proyecto, zona, minutos)
        self.assertEqual(len(self.op.entregar(self.eq)), 2)

    def test_informes_del_equipo(self):
        self.op.activar(self.f, "automatico")
        self.replan([self.item(h=0.5)])
        (o,) = self.vivas()
        with self.assertRaises(ValueError):  # aún no la tiene el equipo
            self.op.informar(self.eq, o["id"], {"estado": "ejecutada"})
        self.op.entregar(self.eq)
        for datos in ({"estado": "hecha"}, {"estado": "ejecutada", "litros": -1}, {"estado": "ejecutada", "litros": True}):
            with self.assertRaises(ValueError):
                self.op.informar(self.eq, o["id"], datos)
        with self.assertRaises(KeyError):
            self.op.informar(self.eq, "nada", {"estado": "en_curso"})
        otro = self.op.autenticar(self.op.nuevo_equipo("otra_finca", "Ajeno")[1])
        with self.assertRaises(KeyError):  # un equipo solo ve las órdenes de su finca
            self.op.informar(otro, o["id"], {"estado": "en_curso"})
        self.op.informar(self.eq, o["id"], {"estado": "ejecutada", "litros": 720})
        self.op.informar(self.eq, o["id"], {"estado": "ejecutada", "litros": 720})  # repetido: no falla
        avisos = [e for e in self.op.eventos(self.f) if e["nivel"] == "aviso"]
        self.assertEqual(len(avisos), 1)
        self.assertIn("60 % del agua prevista", avisos[0]["texto"])
        with self.assertRaises(ValueError):
            self.op.decidir(self.f, o["id"], "anular")

    def test_procesar_registra_alertas_salud_y_ordenes(self):
        self.op.activar(self.f, "asesor")
        r = resultado_falso([0, 0, 0, 2, 0], ahora=1)
        r["zonas"][0]["salud"] = {"estado": "desviado", "rmse_24h": 2.0, "sesgo_24h": -1.0}
        r["alertas"] = [{"tipo": "fuga", "nivel": "aviso", "zona_id": "Z1", "titulo": "Posible fuga en Zona Z1"},
                        {"tipo": "lluvia", "nivel": "info", "zona_id": None, "titulo": "Lluvia"}]
        with mock.patch.object(operacion, "reloj", lambda: datetime(2026, 12, 4, 1, 10)):
            res = self.op.procesar(self.f, r, "prueba")
            self.assertEqual((res["activo"], res["por_decidir"]), (True, 1))
            r["alertas"] = []
            r["zonas"][0]["salud"]["estado"] = "sincronizado"
            self.op.procesar(self.f, r, "prueba")
        tipos = [e["tipo"] for e in reversed(self.op.eventos(self.f))]
        self.assertEqual(tipos.count("alerta"), 1)  # la informativa no se registra
        self.assertEqual(tipos.count("alerta_resuelta"), 1)
        self.assertEqual(tipos.count("salud"), 2)
        self.assertEqual(self.vivas()[0]["estado"], "propuesta")  # retenida por la fuga y liberada después
        self.assertEqual(self.op.ultimo(self.f)["ahora"], 1)
        self.assertIsNone(self.op.procesar("otra", r))

    def test_equipos_y_claves(self):
        eq, clave = self.op.nuevo_equipo(self.f, "  ")
        self.assertTrue(clave.startswith("gdr_") and len(clave) > 30)
        self.assertEqual(eq["nombre"], "Equipo de campo")
        with self.repo.connect() as db:
            guardadas = [r[0] for r in db.execute("SELECT clave FROM equipos")]
        self.assertNotIn(clave, guardadas)  # solo su huella
        self.assertEqual(self.op.autenticar(clave)["id"], eq["id"])
        self.assertIsNone(self.op.autenticar("gdr_falsa"))
        self.assertIsNone(self.op.autenticar(""))
        self.op.quitar_equipo(self.f, eq["id"])
        self.assertIsNone(self.op.autenticar(clave))
        with self.assertRaises(KeyError):
            self.op.quitar_equipo(self.f, eq["id"])
        self.assertEqual([e["nombre"] for e in self.op.equipos(self.f)], ["Controlador"])

    def test_servicio_de_fondo(self):
        llamadas = []
        servicio = Servicio(self.op, periodo_min=15)
        with mock.patch.object(self.op, "ciclo", lambda f, motivo: llamadas.append((f, motivo))):
            self.assertEqual(servicio.una_vuelta(), [])
            self.op.activar(self.f)  # despierta al servicio
            self.assertEqual(servicio.una_vuelta(), [self.f])
            with self.repo.connect() as db:
                db.execute("UPDATE gemelos SET ultimo_ciclo=? WHERE finca=?", (T0.isoformat(), self.f))
            self.assertEqual(servicio.una_vuelta(), [])
            self.op.lecturas_recibidas(self.eq, 10, 1)
            self.assertEqual(servicio.una_vuelta(), [self.f])
            self.reloj.avanzar(minutes=16)
            self.assertEqual(servicio.una_vuelta(), [self.f])
        self.assertEqual(llamadas, [(self.f, "lecturas"), (self.f, "lecturas"), (self.f, "periodico")])
        servicio.start()
        servicio.parar()
        servicio.join(5)
        self.assertFalse(servicio.is_alive())


# ---------------------------------------------------------------- API
class API(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.server = crear_servidor(port=0, db_path=Path(self.tmp.name) / "api.db")
        self.reloj = Reloj()
        self.patches = [mock.patch.object(operacion, "reloj", self.reloj), mock.patch.object(clima, "prevision", clima_movil(self.reloj))]
        for p in self.patches:
            p.start()
        code, self.p, _ = self.request("POST", "/api/fincas", {"proyecto": finca_prueba(ident=None)})
        self.assertEqual(code, 200)
        self.pid = self.p["id"]
        self.base = f"/api/fincas/{self.pid}/gemelo"

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.server.server_close()
        self.tmp.cleanup()

    def request(self, method, path, data=None, clave=None, cabeceras=None):
        raw = b"" if data is None else json.dumps(data).encode()
        lineas = [f"{method} {path} HTTP/1.0", "Host: 127.0.0.1"]
        if data is not None:
            lineas += ["Content-Type: application/json", f"Content-Length: {len(raw)}"]
        if clave:
            lineas.append(f"Authorization: Bearer {clave}")
        lineas += [f"{k}: {v}" for k, v in (cabeceras or {}).items()]

        class Socket:
            def __init__(self):
                self.output = bytearray()

            def makefile(self, *args):
                return io.BytesIO(("\r\n".join(lineas) + "\r\n\r\n").encode() + raw)

            def sendall(self, b):
                self.output.extend(b)
        sock = Socket()
        self.server.RequestHandlerClass(sock, ("127.0.0.1", 1234), self.server)
        head, body = bytes(sock.output).split(b"\r\n\r\n", 1)
        heads = dict(l.split(": ", 1) for l in head.decode("latin-1").split("\r\n")[1:])
        tipo = heads.get("Content-Type", "")
        return int(head.split()[1]), json.loads(body) if "json" in tipo else body, heads

    def accion(self, accion, **datos):
        code, r, _ = self.request("POST", self.base, {"accion": accion, **datos})
        self.assertEqual(code, 200, r)
        return r

    def test_api_de_equipos(self):
        self.assertEqual(self.request("GET", "/api/equipo/config")[0], 401)
        self.assertEqual(self.request("GET", "/api/equipo/ordenes", clave="gdr_falsa")[0], 401)
        r = self.accion("equipo", nombre="Registrador norte")
        clave = r["clave"]
        self.assertEqual([e["nombre"] for e in r["equipos"]], ["Registrador norte"])
        self.assertNotIn("clave", json.dumps(self.request("GET", self.base)[1]))  # la clave solo se muestra al crearla
        code, cfg, _ = self.request("GET", "/api/equipo/config", clave=clave)
        self.assertEqual(code, 200)
        self.assertEqual((cfg["finca"]["id"], len(cfg["zonas"]), cfg["ubicacion"]["lat"]), (self.pid, 2, 37.4))
        self.assertTrue(all(z["caudal_m3h"] > 0 for z in cfg["zonas"]))
        z1 = cfg["zonas"][0]["id"]
        code, cfg2, _ = self.request("GET", "/api/equipo/config", cabeceras={"X-Gemelo-Clave": clave})
        self.assertEqual((code, cfg2["equipo"]["nombre"]), (200, "Registrador norte"))
        lecturas = [{"ts": "2026-12-03T22:00", "zona": z1, "humedad": 21.5, "litros": 0}, {"ts": "2026-12-03T23:00", "lluvia": 0.4}]
        code, r, _ = self.request("POST", "/api/equipo/lecturas", {"lecturas": lecturas}, clave=clave)
        self.assertEqual((code, r["guardadas"]), (200, 3))
        self.assertEqual({x["origen"][0] for x in self.server.repo.resumen_lecturas(self.pid)}, {"equipo"})
        self.assertEqual(self.request("POST", "/api/equipo/lecturas", {"nada": 1}, clave=clave)[0], 400)
        self.assertEqual(self.request("POST", "/api/equipo/lecturas", {"lecturas": lecturas}, clave="x")[0], 401)
        code, r, _ = self.request("GET", "/api/equipo/ordenes", clave=clave)
        self.assertEqual((code, r["ordenes"]), (200, []))
        self.assertEqual(self.request("POST", "/api/equipo/ordenes/abc123", {"estado": "en_curso"}, clave=clave)[0], 404)
        self.assertEqual(self.request("GET", "/api/equipo/otra", clave=clave)[0], 404)
        estado = self.request("GET", self.base)[1]
        self.assertEqual(estado["nivel"]["id"], "sombra")
        self.assertTrue(any(e["tipo"] == "lecturas" for e in estado["eventos"]))
        # Riego manual, recogido y confirmado por el equipo.
        self.accion("activar", modo="asesor")
        orden = self.accion("regar", zona=z1, minutos=20)["orden"]
        code, r, _ = self.request("GET", "/api/equipo/ordenes", clave=clave)
        self.assertEqual([(o["id"], o["minutos"]) for o in r["ordenes"]], [(orden, 20)])
        self.assertEqual(self.request("POST", f"/api/equipo/ordenes/{orden}", {"estado": "en_curso"}, clave=clave)[0], 200)
        code, r, _ = self.request("POST", f"/api/equipo/ordenes/{orden}", {"estado": "ejecutada", "litros": 300}, clave=clave)
        self.assertEqual((code, r["estado"]), (200, "ejecutada"))
        self.assertEqual(self.request("GET", self.base)[1]["nivel"]["id"], "gemelo")
        # Baja del equipo: su clave deja de valer.
        eq = self.request("GET", self.base)[1]["equipos"][0]
        self.accion("quitar_equipo", id=eq["id"])
        self.assertEqual(self.request("GET", "/api/equipo/config", clave=clave)[0], 401)

    def test_acciones_del_gemelo(self):
        r = self.request("GET", self.base)[1]
        self.assertEqual((r["activo"], r["nivel"]["id"], r["salud"]["estado"], r["finca_simulada"]), (False, "modelo", "sin_ciclo", None))
        self.assertEqual(self.request("GET", "/api/fincas/nadie/gemelo")[0], 404)
        self.assertEqual(self.request("POST", "/api/fincas/nadie/gemelo", {"accion": "pausar"})[0], 404)
        self.assertEqual(self.request("POST", self.base, {"accion": "volar"})[0], 400)
        self.assertEqual(self.request("POST", self.base, {"accion": "sincronizar"})[0], 400)
        self.assertEqual(self.request("POST", self.base, {"accion": "activar", "modo": "turbo"})[0], 400)
        self.assertEqual(self.request("POST", self.base, {"accion": "orden", "id": "x", "decision": "aprobar"})[0], 404)
        self.assertEqual(self.request("POST", self.base, {"accion": "pausar"}, cabeceras={"Origin": "http://otro.example"})[0], 403)
        r = self.accion("activar", modo="automatico", caudales={"Z1": 1.5})
        self.assertEqual((r["activo"], r["modo"]), (True, "automatico"))
        r = self.accion("sincronizar")
        self.assertEqual((r["ciclo"]["motivo"], r["ciclo"]["error"]), ("usuario", None))
        code, res, _ = self.request("GET", self.base + "/resultado")
        self.assertEqual((code, res["ciclo"], res["proyecto"]["id"]), (200, "usuario", self.pid))
        r = self.accion("modo", modo="asesor")
        self.assertEqual(r["modo"], "asesor")
        r = self.accion("pausar")
        self.assertFalse(r["activo"])
        code, csv, heads = self.request("GET", self.base + "/eventos")
        self.assertEqual(code, 200)
        self.assertTrue(heads["Content-Type"].startswith("text/csv"))
        self.assertIn("attachment", heads["Content-Disposition"])
        texto = csv.decode("utf-8-sig")
        self.assertTrue(texto.startswith("fecha_hora;nivel;tipo;zona;texto"))
        self.assertIn("gemelo_activado", texto)
        self.assertLess(texto.index("gemelo_activado"), texto.index("gemelo_pausado"))  # en orden cronológico

    def test_el_calculo_de_la_finca_cuenta_como_ciclo(self):
        code, r, _ = self.request("POST", "/api/gemelo/finca", {"proyecto": self.p})
        self.assertEqual((code, r["operacion"]["activo"]), (200, False))
        self.accion("activar")
        code, r, _ = self.request("POST", "/api/gemelo/finca", {"proyecto": self.p, "caudales": {"Z1": 1.1}})
        self.assertEqual((code, r["operacion"]["activo"], r["operacion"]["modo"]), (200, True, "asesor"))
        self.assertEqual(self.server.operacion._fila(self.pid)["caudales"], {"Z1": 1.1})
        self.assertEqual(self.request("GET", self.base + "/resultado")[1]["id"], r["id"])
        sin_guardar = dict(self.p, revision=self.p["revision"] + 5)  # cambios sin guardar: no cuenta como ciclo
        code, r2, _ = self.request("POST", "/api/gemelo/finca", {"proyecto": sin_guardar})
        self.assertEqual(code, 200)
        self.assertEqual(self.request("GET", self.base + "/resultado")[1]["id"], r["id"])

    def test_finca_simulada_encender_y_apagar(self):
        with mock.patch.object(CampoVirtual, "en_marcha") as arranque:
            r = self.accion("finca_simulada", encender=True, modo="asesor")
            self.assertEqual(arranque.call_count, 1)
            self.assertEqual((r["activo"], r["finca_simulada"]["estado"]), (True, "parada"))
            self.assertEqual([(e["nombre"], e["simulado"]) for e in r["equipos"]], [("Finca simulada", True)])
            r = self.accion("finca_simulada", encender=True)  # volver a encenderla sustituye a la anterior
            self.assertEqual(len(r["equipos"]), 1)
            campo = self.server.campos[self.pid]
            self.assertTrue(campo.clave.startswith("gdr_") and campo.url.startswith("http://127.0.0.1:"))
            r = self.accion("finca_simulada", encender=False)
            self.assertEqual((r["equipos"], r["finca_simulada"]), ([], None))
            self.assertTrue(campo.parada.is_set())
            sin_ubicacion = dict(self.p)
            sin_ubicacion.pop("ubicacion")
            code, q, _ = self.request("POST", "/api/fincas", {"proyecto": sin_ubicacion, "revision_base": self.p["revision"]})
            self.assertEqual(code, 200, q)
            code, r, _ = self.request("POST", self.base, {"accion": "finca_simulada", "encender": True})
            self.assertEqual(code, 400)
            self.assertIn("ubicación", r["error"])

    def test_exportacion_sosa(self):
        code, doc, heads = self.request("GET", f"/api/fincas/{self.pid}/sosa")
        self.assertEqual(code, 200)
        self.assertTrue(heads["Content-Type"].startswith("application/ld+json"))
        self.assertIn("attachment", heads["Content-Disposition"])
        tipos = {n["@type"] for n in doc["@graph"]}
        self.assertTrue({"sosa:Platform", "sosa:Actuator", "sosa:FeatureOfInterest", "sosa:Sensor", "sosa:Procedure"} <= tipos)
        self.assertNotIn("sosa:Observation", tipos)  # sin lecturas ni cálculos aún
        with mock.patch.object(clima, "prevision", return_value=clima_falso()):
            self.request("POST", f"/api/fincas/{self.pid}/lecturas/simular", {})
            self.request("POST", "/api/gemelo/finca", {"proyecto": self.p})
        doc = self.request("GET", f"/api/fincas/{self.pid}/sosa")[1]
        ids = {n["@id"] for n in doc["@graph"]}
        plataforma = next(n for n in doc["@graph"] if n["@type"] == "sosa:Platform")
        self.assertEqual((plataforma["geo:lat"], plataforma["geo:long"]), (37.4, -5.9))
        self.assertTrue(all(h["@id"] in ids for h in plataforma["sosa:hosts"]))
        obs = [n for n in doc["@graph"] if n["@type"] == "sosa:Observation"]
        reales = [o for o in obs if "gemelo" not in o["sosa:madeBySensor"]["@id"]]
        estimadas = [o for o in obs if "gemelo" in o["sosa:madeBySensor"]["@id"]]
        self.assertTrue(reales and estimadas)
        self.assertTrue(all(o["sosa:madeBySensor"]["@id"] in ids and o["sosa:hasFeatureOfInterest"]["@id"] in ids for o in obs))
        humedad = [o for o in estimadas if o["sosa:observedProperty"]["@id"].endswith("/humedad")]
        self.assertTrue(all(o["sosa:hasResult"]["qudt:standardUncertainty"] > 0 for o in humedad))
        self.assertTrue(all(o["sosa:usedProcedure"]["@id"] == "gr:procedimiento/fao56-kalman" for o in estimadas))
        self.assertEqual(self.request("GET", "/api/fincas/nadie/sosa")[0], 404)


# ---------------------------------------------------------------- Bucle cerrado
class BucleCerrado(unittest.TestCase):
    """La finca simulada y el gemelo, conectados de verdad por HTTP y con el tiempo acelerado."""

    def test_finca_simulada_y_gemelo_en_bucle_cerrado(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        reloj = Reloj()
        with mock.patch.object(operacion, "reloj", reloj), mock.patch.object(clima, "prevision", clima_movil(reloj)):
            server = crear_servidor(port=0, db_path=Path(tmp.name) / "bucle.db")
            hilo = threading.Thread(target=server.serve_forever, daemon=True)
            hilo.start()
            try:
                op, repo = server.operacion, server.repo
                pid = repo.guardar_finca(finca_fresa())["id"]
                op.activar(pid, "automatico")
                _, clave = op.nuevo_equipo(pid, "Finca simulada", simulado=True)
                campo = CampoVirtual(f"http://127.0.0.1:{server.server_port}", clave, dias=10, cada_s=1200)
                servicio = Servicio(op, periodo_min=60)
                retenida = False
                for paso in range(3 * 60):
                    campo.paso(reloj())
                    if paso == 0:
                        self.assertEqual(servicio.pendientes, {pid})  # las lecturas despiertan al gemelo
                    servicio.una_vuelta()
                    vivas = [o for o in op.ordenes(pid) if o["estado"] in operacion.ABIERTAS + operacion.EN_EQUIPO]
                    zonas = [o["zona"] for o in vivas]
                    self.assertEqual(len(zonas), len(set(zonas)), "dos órdenes vivas en una zona")
                    retenida |= any(o["estado"] == "retenida" for o in vivas)
                    reloj.avanzar(minutes=20)
                estado = op.estado(pid)
                doc = json.loads(urlopen_texto(f"http://127.0.0.1:{server.server_port}/api/fincas/{pid}/sosa"))
            finally:
                server.shutdown()
                server.server_close()
        self.assertEqual(estado["nivel"]["id"], "gemelo")
        self.assertTrue(estado["nivel"]["simulado"])
        self.assertIsNone(estado["ciclo"]["error"])
        self.assertTrue(retenida, "la fuga de la primera noche debe retener el riego de la primera zona")
        ejecutadas = [o for o in estado["ordenes"] if o["estado"] == "ejecutada"]
        self.assertGreaterEqual(len(ejecutadas), 2)
        cumplimiento = {o["zona"]: o["resultado"]["cumplimiento_pct"] for o in ejecutadas}
        zonas = [n["id"] for n in finca_fresa()["nodos"] if n["tipo"] == "zona"]
        self.assertAlmostEqual(cumplimiento[zonas[1]], 72, delta=1)  # goteros atascados en la segunda zona
        self.assertTrue(any("72 % del agua prevista" in e["texto"] for e in estado["eventos"]))
        self.assertTrue({"sincronizado", "desviado"} >= {z["estado"] for z in estado["salud"]["zonas"]})
        self.assertEqual(len(estado["salud"]["zonas"]), 2)
        actuaciones = [n for n in doc["@graph"] if n["@type"] == "sosa:Actuation"]
        self.assertEqual(len(actuaciones), len(ejecutadas))
        info = campo.info()
        self.assertEqual(info["ordenes"]["ejecutada"], len(ejecutadas))
        self.assertGreater(info["lecturas"], 24 * 10 * 7)


def urlopen_texto(url):
    from urllib.request import urlopen
    with urlopen(url, timeout=30) as r:
        return r.read().decode("utf-8")


if __name__ == "__main__":
    unittest.main()
