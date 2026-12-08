"""Pruebas de los sensores de campo (0.17): lecturas, filtro de Kalman, averías, calibración y API."""
from datetime import datetime, timedelta, timezone
import io
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import alertas
import balance_hidrico as bh
import clima
import gemelo
import lecturas
import sensores
from finca import validar_proyecto
from servidor import Repositorio, crear_servidor
from test_gemelo import clima_sintetico, horas

ZONAS = [("Z1", "Zona 1"), ("Z2", "Tomates del sur")]


def finca_prueba(tipo="frutales", ident="prueba"):
    from demo_finca import plantilla_local
    p = plantilla_local(tipo)
    p["ubicacion"] = {"lat": 37.4, "lon": -5.9}
    if ident:
        p["id"] = ident
    return validar_proyecto(p)


def clima_falso():
    """21 días (14 pasados y 7 de previsión) con un chubasco el sexto día."""
    ts = horas(24 * 21, "2026-11-20T00:00")
    filas = clima_sintetico(ts, 5, {24 * 5 + 14: 6.0, 24 * 5 + 15: 4.0})
    return {"horas": [dict(f, prevision=i >= 24 * 14) for i, f in enumerate(filas)], "origen": "open-meteo", "atribucion": clima.ATRIBUCION}


class LeerLecturas(unittest.TestCase):
    def test_csv_espanol_con_zona_por_nombre_y_filas_con_problemas(self):
        texto = ("﻿Fecha hora;Zona;Humedad (%);Litros\n"
                 "2026-12-07 13:20;Zona 1;23,5;\n"
                 "2026-12-07 14:00;tomates del SUR;24,1;1.120,5\n"
                 "07/12/2026 15:00;Z9;22;\n"
                 "2026-12-07T16:00Z;Z1;22;\n"
                 "2026-12-07 17:00;Z1;140;\n"
                 "2026/12/07 18:00;z1;21,9;0\n")
        r = lecturas.leer(texto, ZONAS)
        self.assertEqual(r["total"], 6)
        self.assertIn({"zona": "Z2", "tipo": "riego_l", "ts": "2026-12-07T14:00", "valor": 1120.5}, r["filas"])
        self.assertIn({"zona": "Z1", "tipo": "humedad", "ts": "2026-12-07T18:00", "valor": 21.9}, r["filas"])
        # La hora en UTC («Z») se pasa a la hora local del gemelo.
        local = datetime(2026, 12, 7, 16, tzinfo=timezone.utc).astimezone().strftime("%Y-%m-%dT%H:%M")
        self.assertIn({"zona": "Z1", "tipo": "humedad", "ts": local, "valor": 22.0}, r["filas"])
        # 140 % no es una humedad posible: se guarda con K=30 (fuera de rango superior) y se avisa.
        self.assertIn({"zona": "Z1", "tipo": "humedad", "ts": "2026-12-07T17:00", "valor": 140.0, "k": 30}, r["filas"])
        self.assertEqual([a["linea"] for a in r["anomalas"]], [6])
        self.assertIn("K=30", r["anomalas"][0]["motivo"])
        motivos = {i["linea"]: i["motivo"] for i in r["ignoradas"]}
        self.assertEqual(set(motivos), {4})
        self.assertIn("«Z9» no existe", motivos[4])

    def test_columnas_por_sensor_y_pluviometro(self):
        r = lecturas.leer("ts,humedad Zona 1,litros_Z2,lluvia (mm)\n2026-12-07 10:00,20.5,30,0.2\n", ZONAS)
        self.assertEqual(sorted((f["zona"], f["tipo"]) for f in r["filas"]), [("", "lluvia_mm"), ("Z1", "humedad"), ("Z2", "riego_l")])

    def test_fecha_y_hora_en_columnas_separadas_y_contador_acumulado(self):
        texto = "fecha;hora;zona;contador\n07/12/2026;10:00;Z1;100\n07/12/2026;11:00;Z1;160,5\n07/12/2026;12:00;Z1;5\n07/12/2026;13:00;Z1;25\n"
        r = lecturas.leer(texto, ZONAS)
        # 60,5 L de 10 a 11 h; el salto atrás (reinicio del contador) no cuenta; 20 L de 12 a 13 h.
        self.assertEqual([(f["ts"][11:], f["valor"]) for f in r["filas"]], [("11:00", 60.5), ("13:00", 20.0)])

    def test_una_sola_zona_no_hace_falta_indicarla_y_json_de_un_equipo(self):
        r = lecturas.leer([{"ts": "2026-12-07T10:00", "humedad": 21.2}, {"ts": "2026-12-07T11:00", "humedad": "x"}], [("Z1", "Huerto")])
        self.assertEqual(r["filas"], [{"zona": "Z1", "tipo": "humedad", "ts": "2026-12-07T10:00", "valor": 21.2}])
        self.assertEqual(r["ignoradas"][0]["linea"], 2)
        r = lecturas.leer([{"ts": "2026-12-07T10:00", "humedad": 21.2}], ZONAS)
        self.assertIn("indica la zona", r["ignoradas"][0]["motivo"].lower())

    def test_calidad_vqk_tags_de_la_guia_y_marcas_de_tiempo(self):
        ahora = datetime(2026, 12, 8, 12, 0)
        epoca = datetime(2026, 12, 8, 9, tzinfo=timezone.utc)
        r = lecturas.leer([
            {"t": "Z1.humedad.pv", "v": 23.4, "q": 0, "k": 0, "ts": "2026-12-08T10:00"},
            {"type": "tag", "body": {"t": "Z2.riego.acum", "v": 35, "q": 1, "k": 0, "ts": "2026-12-08T10:00"}},
            {"t": "FINCA.lluvia.acum", "v": 0.4, "ts": epoca.timestamp()},
            {"t": "Z1.caudal.pv", "v": -3, "ts": "2026-12-08T10:00"},
            {"t": "Z1.humedad", "v": 22.0, "k": 20, "ts": "2026-12-08T11:00"},
            {"t": "Z1.temperatura.pv", "v": 15, "ts": "2026-12-08T10:00"},
            {"t": "Z1.humedad.pv", "v": 22, "ts": "2026-12-08T13:00"},
            {"t": "Z1.humedad.pv", "v": 22, "q": 2, "ts": "2026-12-08T10:00"},
        ], ZONAS, ahora=ahora)
        self.assertIn({"zona": "Z1", "tipo": "humedad", "ts": "2026-12-08T10:00", "valor": 23.4}, r["filas"])
        self.assertIn({"zona": "Z2", "tipo": "riego_l", "ts": "2026-12-08T10:00", "valor": 35.0, "q": 1}, r["filas"])
        self.assertIn({"zona": "", "tipo": "lluvia_mm", "ts": epoca.astimezone().strftime("%Y-%m-%dT%H:%M"), "valor": 0.4}, r["filas"])
        self.assertIn({"zona": "Z1", "tipo": "caudal_l_h", "ts": "2026-12-08T10:00", "valor": -3.0, "k": 40}, r["filas"])
        self.assertIn({"zona": "Z1", "tipo": "humedad", "ts": "2026-12-08T11:00", "valor": 22.0, "k": 20}, r["filas"])
        self.assertEqual([a["linea"] for a in r["anomalas"]], [2, 4, 5])
        motivos = {i["linea"]: i["motivo"] for i in r["ignoradas"]}
        self.assertEqual(set(motivos), {6, 7, 8})
        self.assertIn("catálogo", motivos[6])
        self.assertIn("reloj del equipo", motivos[7])
        self.assertIn("Q debe ser 0 o 1", motivos[8])
        # Los modelos solo ven lecturas válidas.
        rej = [f"2026-12-08T{h:02d}:00" for h in range(24)]
        a = lecturas.alinear(r["filas"], rej)
        self.assertEqual(set(a), {"Z1", ""})
        self.assertNotIn("caudal_l_h", a["Z1"])
        self.assertEqual(a["Z1"]["humedad"][10], 23.4)
        self.assertIsNone(a["Z1"]["humedad"][11])

    def test_umbral_de_coherencia_con_margen_del_10_por_ciento(self):
        self.assertEqual(lecturas.umbrales("humedad"), (0, 66.0))
        self.assertEqual([lecturas.coherencia("humedad", v) for v in (-0.1, 0, 60, 66, 66.1)], [40, 0, 0, 0, 30])
        self.assertEqual(lecturas.coherencia("lluvia_mm", 111), 30)
        self.assertEqual(lecturas.nombre_tag("", "lluvia_mm"), "FINCA.lluvia.acum")
        self.assertEqual(lecturas._de_tag("FINCA.lluvia"), ("", "lluvia_mm"))
        self.assertEqual(lecturas._de_tag("Z2.riego.total"), ("Z2", "contador_l"))
        self.assertIsNone(lecturas._de_tag("Z2.riego.command"))
        cat = lecturas.catalogo(ZONAS)
        self.assertEqual(len({t["tag"] for t in cat}), len(cat))
        self.assertEqual(len(cat), 6 * len(ZONAS) + 1)
        claves = {"tag", "elemento", "tipo", "unidad", "rango", "descripcion", "origen", "sentido", "periodo", "calidad", "servicios"}
        self.assertTrue(all(claves <= set(t) for t in cat))

    def test_errores_de_formato(self):
        for malo in ("zona;humedad\nZ1;20\n", "ts;zona;nada\n2026-12-07 10:00;Z1;3\n", "", "ts;humedad\n"):
            with self.subTest(malo=malo), self.assertRaises(ValueError):
                lecturas.leer(malo, ZONAS)

    def test_alinear_por_hora(self):
        filas = [{"zona": "Z1", "tipo": "humedad", "ts": "2026-12-07T13:20", "valor": 20.0},
                 {"zona": "Z1", "tipo": "humedad", "ts": "2026-12-07T14:00", "valor": 22.0},
                 {"zona": "Z1", "tipo": "riego_l", "ts": "2026-12-07T10:30", "valor": 30.0},
                 {"zona": "Z1", "tipo": "riego_l", "ts": "2026-12-07T11:00", "valor": 50.0},
                 {"zona": "Z1", "tipo": "riego_l", "ts": "2026-12-07T13:00", "valor": 10.0},
                 {"zona": "Z1", "tipo": "humedad", "ts": "2026-12-07T20:00", "valor": 30.0}]
        rej = [f"2026-12-07T{h:02d}:00" for h in range(24)]
        a = lecturas.alinear(filas, rej, hasta=18)["Z1"]
        self.assertEqual(a["humedad"][14], 21.0)  # 13:20 y 14:00 son de la hora que acaba a las 14
        self.assertIsNone(a["humedad"][20])  # posterior a «ahora»
        self.assertEqual(a["riego_l"][10:15], [None, 80.0, 0.0, 10.0, None])  # sin lectura dentro de la cobertura = 0 L


class FiltroKalman(unittest.TestCase):
    def setUp(self):
        self.ts = horas(24 * 14)
        self.clima = clima_sintetico(self.ts, 5)
        # Tomate en plena campaña (sembrado 78 días antes de empezar la serie).
        self.p = bh.parametros({"cultivo": "tomate"}, suelo="franco", zr=0.6, sincronizacion="nunca", inicio_cultivo="2025-03-15")
        # «Verdad»: el cultivo consume un 40 % menos que el modelo y se riega cada día 3 mm (el suelo se va secando).
        self.riego = [3.0 if int(t[11:13]) == 7 else 0.0 for t in self.ts]
        verdad = bh.simular(self.ts, self.clima, self.riego, None, None, dict(self.p, factor_et0=0.6))["pasos"]
        self.verdad = [x["sim"] for x in verdad]
        self.lectura = [v + (0.2 if k % 2 else -0.2) if k < 24 * 9 else None for k, v in enumerate(self.verdad)]

    def test_sin_lecturas_es_el_modelo_libre_con_su_incertidumbre(self):
        libre = bh.simular(self.ts, self.clima, self.riego, None, None, self.p)["pasos"]
        kal = bh.simular(self.ts, self.clima, self.riego, None, None, dict(self.p, sincronizacion="kalman"))["pasos"]
        self.assertEqual([x["sim"] for x in libre], [x["sim"] for x in kal])
        self.assertIsNone(libre[0]["inc"])
        self.assertTrue(all(x["inc"] > 0 for x in kal))
        self.assertLessEqual(kal[0]["inc"], kal[-1]["inc"])

    def test_corrige_un_modelo_equivocado_y_la_incertidumbre_crece_sin_lecturas(self):
        def error(pasos, desde, hasta):
            return math.sqrt(sum((x["sim"] - v) ** 2 for x, v in zip(pasos[desde:hasta], self.verdad[desde:hasta])) / (hasta - desde))
        libre = bh.simular(self.ts, self.clima, self.riego, self.lectura, None, self.p)
        kal = bh.simular(self.ts, self.clima, self.riego, self.lectura, None, dict(self.p, sincronizacion="kalman"))
        self.assertLess(error(kal["pasos"], 24 * 3, 24 * 9), 0.5 * error(libre["pasos"], 24 * 3, 24 * 9))
        inc = [x["inc"] for x in kal["pasos"]]
        self.assertLess(inc[24 * 9 - 1], inc[-1])  # tras la última lectura la banda se abre
        self.assertAlmostEqual(kal["balance_mm"]["cierre"], 0, places=4)  # la corrección se contabiliza aparte
        self.assertNotEqual(kal["balance_mm"]["sincronizado"], 0)

    def test_riego_medido_en_el_pasado_y_programa_en_el_futuro(self):
        medido = [3.0 if k == 30 else 0.0 for k in range(24 * 7)] + [None] * (24 * 7)
        r = bh.simular(self.ts, self.clima, medido, None, None, self.p, programa={"mm_h": 4.0, "ventana": (6, 20), "umbral": 1.0})["pasos"]
        self.assertEqual([x["riego"] for x in r[:24 * 7]], medido[:24 * 7])
        self.assertGreater(sum(x["riego"] for x in r[24 * 7:]), 0)
        self.assertTrue(all(x["riego"] in (0.0, 4.0) for x in r[24 * 7:]))

    def test_el_sesgo_de_la_sonda_se_resta(self):
        con = bh.simular(self.ts, self.clima, self.riego, [v + 2 if v is not None else None for v in self.lectura], None,
                         dict(self.p, sesgo_sonda=2.0))["pasos"]
        sin = bh.simular(self.ts, self.clima, self.riego, self.lectura, None, self.p)["pasos"]
        self.assertEqual([x["med"] for x in con], [x["med"] for x in sin])
        self.assertEqual([x["sim"] for x in con], [x["sim"] for x in sin])


class Averias(unittest.TestCase):
    Q = 1200.0  # L/h de la zona

    def setUp(self):
        self.ts = horas(24 * 4, "2026-12-01T00:00")
        self.ahora = len(self.ts) - 1
        self.escala = bh.Escala({"pwp": 12, "fc": 25, "sp": 45}, 65)
        self.pasos = [{"dr": 20.0}] * len(self.ts)

    def tipos(self, medidas, **k):
        return [(a["nivel"], a["tipo"]) for a in sensores.anomalias("Zona 1", medidas, self.pasos, self.ts, self.ahora, self.Q, 400, self.escala, k or None)]

    def riegos(self, caudal, horas_riego=(7, 8, 9)):
        return [caudal if int(t[11:13]) in horas_riego else 0.0 for t in self.ts]

    def test_caudal_al_regar(self):
        self.assertEqual(self.tipos({"caudal_l_h": self.riegos(1210)}), [])
        self.assertEqual(self.tipos({"caudal_l_h": self.riegos(1500)}), [("aviso", "fuga")])
        self.assertEqual(self.tipos({"caudal_l_h": self.riegos(1700)}), [("critica", "fuga")])
        self.assertEqual(self.tipos({"caudal_l_h": self.riegos(1000)}), [("aviso", "atasco")])
        self.assertEqual(self.tipos({"caudal_l_h": self.riegos(800)}), [("critica", "atasco")])
        # Solo con litros por hora valen las horas completas: las del medio de cada riego.
        litros = self.riegos(800, (7, 8, 9))
        for k, t in enumerate(self.ts):
            if t[11:13] in ("07", "09"):
                litros[k] = 300.0  # primera y última hora, incompletas
        self.assertEqual(self.tipos({"riego_l": litros}), [("critica", "atasco")])

    def test_agua_con_la_valvula_cerrada(self):
        caudal = self.riegos(1200)
        noche = [k for k, t in enumerate(self.ts) if t[8:10] == "03" and t[11:13] in ("01", "02", "03", "04")]
        for k in noche:
            caudal[k] = 20.0
        self.assertEqual(self.tipos({"caudal_l_h": caudal}), [("aviso", "agua_valvula_cerrada")])
        for k in noche[2:]:
            caudal[k] = 0.0
        self.assertEqual(self.tipos({"caudal_l_h": caudal}), [])  # dos horas sueltas no bastan

    def test_sonda_sin_datos_y_bloqueada(self):
        hum = [22.0 + 0.1 * (k % 3) for k in range(len(self.ts))]
        self.assertEqual(self.tipos({"humedad": hum}), [])
        self.assertEqual(self.tipos({"humedad": hum[:-10] + [None] * 10}), [("aviso", "sonda_sin_datos")])
        self.assertEqual(self.tipos({"humedad": [22.0] * len(self.ts)}), [("aviso", "sonda_bloqueada")])

    def test_el_riego_no_llega_a_la_sonda(self):
        litros = self.riegos(1200)  # 3 h · 1200 L sobre 400 m² = 9 mm: la sonda debería subir unos 1,8 puntos
        plana = [22.0 + 0.05 * (k % 2) for k in range(len(self.ts))]
        self.assertIn(("aviso", "riego_no_llega"), self.tipos({"humedad": plana, "riego_l": litros}))
        sube = [22.0 + (1.8 if 7 <= int(t[11:13]) < 14 else 0) + 0.05 * (k % 2) for k, t in enumerate(self.ts)]
        self.assertNotIn(("aviso", "riego_no_llega"), self.tipos({"humedad": sube, "riego_l": litros}))


class GemeloConSensores(unittest.TestCase):
    def setUp(self):
        self.p = finca_prueba()
        self.patch = mock.patch.object(clima, "prevision", return_value=clima_falso())
        self.patch.start()
        filas, self.info = sensores.simulados(self.p)
        self.filas = [dict(f, origen="simulado") for f in filas]

    def tearDown(self):
        self.patch.stop()

    def cargar(self, desde, hasta):
        return [f for f in self.filas if desde <= f["ts"] <= hasta]

    def test_sensores_simulados_detectan_sus_averias(self):
        self.assertEqual({a["tipo"] for a in self.info["averias"]}, {"atasco", "agua_valvula_cerrada"})
        r = gemelo.finca(self.p, lecturas=self.cargar)
        self.assertTrue(r["clima"]["lluvia_medida"])
        self.assertEqual(r["lecturas"], {"zonas": 2, "origen": ["simulado"]})
        averias = {(a["zona_id"], a["tipo"]) for a in self.info["averias"]}
        for z in r["zonas"]:
            s = z["sensores"]
            self.assertTrue(s["kalman"])
            self.assertEqual(s["ultima_humedad"]["hace_h"], 0)
            self.assertIsNotNone(z["serie"]["inc"][r["ahora"]])
            self.assertLess(z["serie"]["inc"][r["ahora"]], z["serie"]["inc"][-1])
            detectadas = {(z["id"], a["tipo"]) for a in s["anomalias"] if a["nivel"] != "info"}
            self.assertEqual(detectadas, {x for x in averias if x[0] == z["id"]})
        tipos = {(a["zona_id"], a["tipo"]) for a in alertas.evaluar(r)}
        self.assertTrue(averias <= tipos)
        # El modelo sin ajustar se ha desviado de la finca (0.18): la alerta de desviación sustituye a la de calibrar.
        self.assertIn((r["zonas"][0]["id"], "desviacion"), tipos)
        self.assertNotIn((r["zonas"][0]["id"], "calibrar"), tipos)

    def test_calibrar_recupera_el_sesgo_y_mejora_la_validacion(self):
        c = sensores.calibrar(self.p, self.cargar)
        for z in c["zonas"]:
            with self.subTest(zona=z["zona"]):
                self.assertTrue(z["aplicable"])
                # Con 10 días de datos, superficie, consumo y sesgo se compensan entre sí (son «efectivos»): lo que se
                # exige es que el modelo ajustado siga a la sonda en la validación casi tan bien como su ruido (0,25).
                self.assertGreater(z["mejora_pct"], 50)
                self.assertLess(z["despues"]["rmse"], 0.6)
                self.assertGreater(z["despues"]["sesgo_sonda"], 0)
        # Con el ajuste aplicado, el gemelo ya no propone calibrar y el modelo sigue a la sonda.
        q = json.loads(json.dumps(self.p))
        for n in q["nodos"]:
            z = next((x for x in c["zonas"] if x["zona_id"] == n["id"]), None)
            if z:
                n["agronomia"].update({k: v for k, v in z["despues"].items() if k != "rmse"}, calibrada="2026-12-03")
        r = gemelo.finca(validar_proyecto(q), lecturas=self.cargar)
        self.assertFalse(any(a["tipo"] == "calibrar" for z in r["zonas"] for a in z["sensores"]["anomalias"]))
        self.assertEqual(r["zonas"][0]["parametros"]["sesgo_sonda"], c["zonas"][0]["despues"]["sesgo_sonda"])

    def test_sin_lecturas_todo_sigue_como_antes(self):
        r = gemelo.finca(self.p)
        self.assertTrue(all(z["sensores"] is None for z in r["zonas"]))
        self.assertTrue(all(v is None for v in r["zonas"][0]["serie"]["inc"]))
        self.assertFalse(r["clima"]["lluvia_medida"])
        with self.assertRaises(ValueError):
            sensores.calibrar(finca_prueba("huerto", ident=None) | {"nodos": []}, self.cargar)

    def test_calibrar_pide_datos_suficientes(self):
        pocas = [f for f in self.filas if f["ts"] >= "2026-12-02T00:00"]
        c = sensores.calibrar(self.p, lambda d, h: [f for f in pocas if d <= f["ts"] <= h])
        self.assertFalse(c["zonas"][0]["aplicable"])
        self.assertIn("72 h", c["zonas"][0]["motivo"])
        sin_caudal = [f for f in self.filas if f["tipo"] == "humedad"]
        c = sensores.calibrar(self.p, lambda d, h: [f for f in sin_caudal if d <= f["ts"] <= h])
        self.assertIn("caudalímetro", c["zonas"][0]["motivo"])

    def test_agronomia_calibrada_validada(self):
        q = json.loads(json.dumps(self.p))
        q["nodos"][2]["agronomia"].update(factor_et0=0.8, tau_drenaje_h=12, sesgo_sonda=-1.5, calibrada="2026-12-03")
        validar_proyecto(q)
        for malo in ({"factor_et0": 3}, {"tau_drenaje_h": 0}, {"sesgo_sonda": 50}, {"calibrada": "ayer"}):
            r = json.loads(json.dumps(self.p))
            r["nodos"][2]["agronomia"].update(malo)
            with self.subTest(malo=malo), self.assertRaises(ValueError):
                validar_proyecto(r)


class APILecturas(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.server = crear_servidor(port=0, db_path=Path(self.tmp.name) / "api.db")
        p = finca_prueba(ident=None)
        code, self.p = self.request("POST", "/api/fincas", {"proyecto": p})
        self.assertEqual(code, 200)
        self.base = f"/api/fincas/{self.p['id']}/lecturas"

    def tearDown(self):
        self.server.server_close()
        self.tmp.cleanup()

    def request(self, method, path, data=None):
        raw = b"" if data is None else json.dumps(data).encode()
        first = f"{method} {path} HTTP/1.0\r\nHost: 127.0.0.1\r\n"
        headers = "Content-Type: application/json\r\nContent-Length: " + str(len(raw)) + "\r\n" if data is not None else ""

        class Socket:
            def __init__(self):
                self.output = bytearray()

            def makefile(self, *args):
                return io.BytesIO((first + headers + "\r\n").encode() + raw)

            def sendall(self, b):
                self.output.extend(b)
        sock = Socket()
        self.server.RequestHandlerClass(sock, ("127.0.0.1", 1234), self.server)
        head, body = bytes(sock.output).split(b"\r\n\r\n", 1)
        return int(head.split()[1]), json.loads(body)

    def test_subir_consultar_y_borrar_lecturas(self):
        zona = next(n for n in self.p["nodos"] if n["tipo"] == "zona")
        csv = f"fecha_hora;zona;humedad;litros\n2026-12-01 10:00;{zona['nombre']};21,5;0\n2026-12-01 11:00;{zona['id']};21,4;350\nmal;Z1;1;1\n"
        code, r = self.request("POST", self.base, {"csv": csv})
        self.assertEqual(code, 200, r)
        self.assertEqual((r["guardadas"], r["filas"], len(r["ignoradas"])), (4, 3, 1))
        code, r = self.request("POST", self.base, {"csv": csv})  # reenviar no duplica
        code, r = self.request("GET", self.base)
        self.assertEqual({(x["zona"], x["tipo"], x["n"], x["origen"][0]) for x in r["resumen"]},
                         {(zona["id"], "humedad", 2, "csv"), (zona["id"], "riego_l", 2, "csv")})
        code, r = self.request("POST", self.base, {"lecturas": [{"ts": "2026-12-01T12:00", "zona": zona["id"], "humedad": 22}]})
        self.assertEqual((code, r["guardadas"]), (200, 1))
        code, r = self.request("DELETE", self.base + "?origen=equipo")
        self.assertEqual((code, r["borradas"]), (200, 1))
        code, r = self.request("DELETE", self.base)
        self.assertEqual((code, r["borradas"], r["resumen"]), (200, 4, []))

    def test_calidad_guardada_catalogo_de_tags_e_historico(self):
        zona = next(n for n in self.p["nodos"] if n["tipo"] == "zona")["id"]
        hace = (datetime.now() - timedelta(hours=3)).replace(minute=0, second=0, microsecond=0)
        ts = [(hace + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M") for i in range(3)]
        code, r = self.request("POST", self.base, {"lecturas": [
            {"t": f"{zona}.humedad.pv", "v": 24.0, "ts": ts[0]}, {"t": f"{zona}.humedad.pv", "v": 95.0, "ts": ts[1]},
            {"t": f"{zona}.humedad.pv", "v": 23.5, "q": 1, "ts": ts[2]}]})
        self.assertEqual((code, r["guardadas"], len(r["anomalas"])), (200, 3, 2), r)
        code, r = self.request("GET", self.base)
        self.assertEqual([(x["n"], x["anomalas"], x["ultimo"]) for x in r["resumen"]], [(3, 2, 24.0)])
        code, t = self.request("GET", f"/api/fincas/{self.p['id']}/tags")
        self.assertEqual(code, 200)
        por_tag = {x["tag"]: x for x in t["tags"]}
        self.assertEqual({k: por_tag[f"{zona}.humedad.pv"]["ultimo"][k] for k in ("v", "q", "k", "ts")},
                         {"v": 23.5, "q": 1, "k": 0, "ts": ts[2]})
        self.assertTrue(por_tag[f"{zona}.humedad.pv"]["ultimo"]["recibido"].endswith("Z"))
        self.assertEqual(por_tag[f"{zona}.caudal.pv"]["ultimo"]["k"], 10)  # aún no hay lecturas: no inicializado
        self.assertEqual(por_tag[f"{zona}.riego.command"]["sentido"][:9], "escritura")
        code, h = self.request("GET", f"/api/fincas/{self.p['id']}/tags?tag={zona}.humedad.pv")
        self.assertEqual([(d["v"], d["q"], d["k"]) for d in h["datos"]], [(24.0, 0, 0), (95.0, 0, 30), (23.5, 1, 0)])
        self.assertEqual(self.request("GET", f"/api/fincas/{self.p['id']}/tags?tag={zona}.riego.total")[0], 404)
        self.assertEqual(self.request("GET", "/api/fincas/nadie/tags")[0], 404)
        # Los modelos solo leen las válidas; el histórico completo conserva las demás con su Q y K.
        repo = Repositorio(Path(self.tmp.name) / "api.db")
        self.assertEqual([f["valor"] for f in repo.lecturas(self.p["id"])], [24.0])
        self.assertEqual(len(repo.lecturas(self.p["id"], validas=False)), 3)

    def test_errores(self):
        self.assertEqual(self.request("POST", "/api/fincas/nadie/lecturas", {"csv": "ts;humedad\n"})[0], 404)
        self.assertEqual(self.request("GET", "/api/fincas/nadie/lecturas")[0], 404)
        self.assertEqual(self.request("POST", self.base, {"csv": "zona;humedad\nZ1;3\n"})[0], 400)
        self.assertEqual(self.request("POST", self.base, {"nada": 1})[0], 400)
        self.assertEqual(self.request("POST", self.base, {"csv": "ts;humedad\n2026-12-01 10:00;3\n", "origen": "simulado"})[0], 400)
        self.assertEqual(self.request("DELETE", self.base + "?origen=otro")[0], 400)
        self.assertEqual(self.request("POST", self.base + "/otra", {})[0], 404)

    def test_sensores_simulados_gemelo_y_calibracion_por_http(self):
        with mock.patch.object(clima, "prevision", return_value=clima_falso()):
            code, r = self.request("POST", self.base + "/simular", {})
            self.assertEqual(code, 200, r)
            self.assertGreater(r["guardadas"], 1000)
            self.assertEqual(len(r["simulacion"]["averias"]), 2)
            code, g = self.request("POST", "/api/gemelo/finca", {"proyecto": self.p})
            self.assertEqual(code, 200, g)
            self.assertTrue({"atasco", "agua_valvula_cerrada"} <= {a["tipo"] for a in g["alertas"]})
            code, c = self.request("POST", "/api/gemelo/calibrar", {"proyecto": self.p})
            self.assertEqual(code, 200, c)
            self.assertTrue(all(z["aplicable"] for z in c["zonas"]))
            sin_guardar = dict(self.p)
            sin_guardar.pop("id")
            self.assertEqual(self.request("POST", "/api/gemelo/calibrar", {"proyecto": sin_guardar})[0], 400)
        code, r = self.request("DELETE", self.base + "?origen=simulado")
        self.assertGreater(r["borradas"], 1000)


if __name__ == "__main__":
    unittest.main()
