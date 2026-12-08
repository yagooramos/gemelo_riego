"""Pruebas de «Hoy en tu finca»: estado actual de cada zona, depósito, lluvia que aplaza riegos y alertas."""
import json
import unittest
from unittest import mock

import alertas
import balance_hidrico as bh
import clima
import gemelo
from finca import validar_proyecto
from test_gemelo import clima_sintetico, horas


def zona(nombre="Zona 1", **extra):
    ts = horas(72, "2026-12-08T00:00")
    z = {"id": nombre.lower().replace(" ", "_"), "nombre": nombre, "serie": {"ts": ts},
         "hoy": {"horas_hasta_estres": None}, "recomendacion": {"caudal_suficiente": True, "horas_ventana": 14},
         "diagnostico": {"drenaje_tras_riego_mm": 0, "eficiencia_pct": 100}, "aplazable": None}
    for k, v in extra.items():
        z[k] = {**z[k], **v} if isinstance(z.get(k), dict) and isinstance(v, dict) else v
    return z


def resultado(*zonas, **extra):
    return {"ahora": 10, "zonas": list(zonas), **extra}


def tipos(lista):
    return [(a["nivel"], a["tipo"]) for a in lista]


class Alertas(unittest.TestCase):
    def test_sin_problemas_no_hay_alertas(self):
        self.assertEqual(alertas.evaluar(resultado(zona())), [])

    def test_estres_proximo_critico_o_aviso_segun_las_horas(self):
        r = resultado(zona("Zona 1", hoy={"horas_hasta_estres": 5}), zona("Zona 2", hoy={"horas_hasta_estres": 30}),
                      zona("Zona 3", hoy={"horas_hasta_estres": 60}), zona("Zona 4", hoy={"horas_hasta_estres": 0}))
        a = alertas.evaluar(r)
        self.assertEqual(tipos(a), [("critica", "estres_proximo"), ("critica", "estres_proximo"), ("aviso", "estres_proximo")])
        self.assertEqual(a[0]["zona"], "Zona 4")  # la que ya está en estrés va primero (antes en el tiempo)
        self.assertIn("ahora", a[0]["titulo"])
        self.assertEqual(a[1]["cuando_ts"], r["zonas"][0]["serie"]["ts"][15])
        self.assertEqual(a[2]["zona_id"], "zona_2")

    def test_caudal_insuficiente(self):
        a = alertas.evaluar(resultado(zona(recomendacion={"caudal_suficiente": False, "horas_dia_necesarias": 18.5})))
        self.assertEqual(tipos(a), [("aviso", "caudal_insuficiente")])
        self.assertIn("18.5 h", a[0]["detalle"])

    def test_lluvia_que_aplaza_el_riego(self):
        a = alertas.evaluar(resultado(zona(aplazable={"ts": "2026-12-09T06:00", "lluvia_mm": 12.4, "riego_mm": 8})))
        self.assertEqual(tipos(a), [("info", "lluvia_aplaza")])
        self.assertIn("12 mm", a[0]["detalle"])
        self.assertEqual(a[0]["cuando_ts"], "2026-12-09T06:00")

    def test_riego_excesivo_solo_con_drenaje_apreciable(self):
        poco = zona(diagnostico={"drenaje_tras_riego_mm": 0.5, "eficiencia_pct": 95})
        mucho = zona("Zona 2", diagnostico={"drenaje_tras_riego_mm": 9, "eficiencia_pct": 70})
        self.assertEqual(tipos(alertas.evaluar(resultado(poco, mucho))), [("aviso", "riego_excesivo")])

    def test_presion_fuera_de_rango_por_gravedad(self):
        z1, z2, z3 = zona("Zona 1"), zona("Zona 2"), zona("Zona 3")
        presiones = {"zona_1": {"min": 1.9, "max": 2.0, "requerida": 2, "max_admitida": 6},   # 5 % baja: aviso
                     "zona_2": {"min": 1.0, "max": 1.2, "requerida": 2, "max_admitida": 6},   # 50 % baja: crítica
                     "zona_3": {"min": 2.5, "max": 3.0, "requerida": 2, "max_admitida": 6}}   # dentro
        a = alertas.evaluar(resultado(z1, z2, z3), presiones)
        self.assertEqual(tipos(a), [("critica", "presion"), ("aviso", "presion")])
        self.assertIn("baja", a[0]["titulo"])

    def test_deposito_insuficiente_para_un_dia(self):
        dep = {"capacidad_m3": 10, "reserva_m3": 1, "diario_m3": {"2026-12-07": 50, "2026-12-08": 4, "2026-12-09": 9.5}}
        a = alertas.evaluar(resultado(zona(), deposito=dep))
        self.assertEqual(tipos(a), [("critica", "deposito")])  # el día pasado (50 m³) no cuenta
        self.assertIn("09/12", a[0]["detalle"])

    def test_calor_helada_y_prevision_guardada(self):
        temp = [20.0] * 72
        temp[30], temp[50], temp[2] = 38.0, -2.0, -9.0  # la helada pasada (índice 2) no cuenta
        a = alertas.evaluar(resultado(zona(), tiempo={"temp_c": temp}, clima={"copia_guardada": 5.2}))
        self.assertEqual(tipos(a), [("aviso", "helada"), ("info", "calor"), ("info", "prevision_guardada")])
        self.assertIn("-2 °C", a[0]["titulo"])

    def test_umbrales_de_la_configuracion(self):
        self.assertEqual(alertas.UMBRALES["calor_c"], 35)
        temp = [33.0] * 72
        self.assertEqual(alertas.evaluar(resultado(zona(), tiempo={"temp_c": temp})), [])
        self.assertEqual(tipos(alertas.evaluar(resultado(zona(), tiempo={"temp_c": temp}), umbrales={"calor_c": 32})),
                         [("info", "calor")])


class Deposito(unittest.TestCase):
    def test_relleno_nocturno_y_balance(self):
        ts = horas(48, "2026-12-08T00:00")
        consumo = [0.0] * 48
        for k in (8, 9, 10, 32, 33):
            consumo[k] = 3.0
        d = gemelo.deposito(ts, consumo, {"capacidad_m3": 10, "agua_m3": 4, "reserva_m3": 1})
        self.assertEqual(d["serie_m3"][5], 10)  # lleno al acabar la noche
        self.assertEqual(d["serie_m3"][10], 1)
        self.assertEqual(d["falta_m3"], 0)
        self.assertAlmostEqual(d["inicial_m3"] + d["relleno_m3"] - d["consumo_m3"] + d["falta_m3"], d["final_m3"])
        self.assertEqual(d["diario_m3"], {"2026-12-08": 9.0, "2026-12-09": 6.0})

    def test_lo_que_falta_se_cuenta(self):
        ts = horas(12, "2026-12-08T08:00")
        d = gemelo.deposito(ts, [3.0] * 12, {"capacidad_m3": 10, "agua_m3": 10})
        self.assertEqual(min(d["serie_m3"]), 0)
        self.assertAlmostEqual(d["falta_m3"], 26)
        self.assertAlmostEqual(d["inicial_m3"] + d["relleno_m3"] - d["consumo_m3"] + d["falta_m3"], d["final_m3"])


class HoyEnLaFinca(unittest.TestCase):
    def finca(self, lluvia=None, temp=None):
        from demo_finca import plantilla_local
        p = plantilla_local("huerto")
        p["ubicacion"] = {"lat": 37.4, "lon": -5.9}
        ts = horas(24 * 21, "2026-11-20T00:00")
        filas = clima_sintetico(ts, 5, lluvia)
        for i, f in enumerate(filas):
            f["prevision"] = i >= 24 * 14
            f["nubes_pct"] = 80.0 if (lluvia or {}).get(i) else 10.0
            if temp:
                f["temp_c"] = temp(i)
        falso = {"horas": filas, "origen": "open-meteo", "atribucion": clima.ATRIBUCION, "utc_offset_s": 3600}
        with mock.patch.object(clima, "prevision", return_value=falso):
            return gemelo.finca(validar_proyecto(p))

    def test_estado_de_hoy_tiempo_y_deposito(self):
        r = self.finca()
        self.assertEqual(r["ahora"], 24 * 14 - 1)
        self.assertEqual(r["clima"]["utc_offset_s"], 3600)
        self.assertEqual(len(r["tiempo"]["nubes_pct"]), 24 * 21)
        self.assertEqual(r["tiempo"]["nubes_pct"][0], 10.0)
        z = r["zonas"][0]
        hoy = z["hoy"]
        self.assertEqual(hoy["ts"], z["serie"]["ts"][r["ahora"]])
        self.assertTrue(0 <= hoy["agua_util_pct"] <= 100)
        self.assertIn(hoy["estado"], ("bien", "regar_pronto", "estres"))
        if hoy["proximo_riego"]:
            pr = hoy["proximo_riego"]
            self.assertGreater(pr["mm"], 0)
            self.assertAlmostEqual(pr["minutos"], pr["mm"] / z["lamina_mm_h"] * 60, delta=1)
        self.assertEqual(z["etapas"], list(bh.CULTIVOS[z["cultivo"]]["etapas"]))
        d = r["deposito"]
        self.assertEqual(len(d["serie_m3"]), 24 * 21)
        riego_m3 = sum(sum(x["serie"]["riego"]) * x["area_m2"] / 1000 for x in r["zonas"])
        self.assertAlmostEqual(d["consumo_m3"], riego_m3, places=2)
        self.assertAlmostEqual(d["inicial_m3"] + d["relleno_m3"] - d["consumo_m3"] + d["falta_m3"], d["final_m3"], places=2)

    def test_lluvia_fuerte_tras_un_riego_permite_aplazarlo(self):
        base = self.finca()
        z = base["zonas"][0]
        ev = gemelo.evento_riego([dict(ts=t, riego=v) for t, v in zip(z["serie"]["ts"], z["serie"]["riego"])], base["ahora"])
        self.assertIsNotNone(ev, "el huerto debe regar en los próximos días")
        inicio = max(ev[0], base["ahora"] + 1)
        # 40 mm repartidos en las 6 horas siguientes al riego: sobra agua.
        r = self.finca({inicio + k: 40 / 6 for k in range(1, 7)})
        ap = r["zonas"][0]["aplazable"]
        self.assertGreater(ev[0], base["ahora"])
        self.assertEqual(ap["ts"], z["serie"]["ts"][ev[0]])
        self.assertGreaterEqual(ap["lluvia_mm"], 5)
        self.assertIn("lluvia_aplaza", [a["tipo"] for a in alertas.evaluar(r)])
        # Sin lluvia no se propone aplazar.
        self.assertIsNone(base["zonas"][0]["aplazable"])

    def test_helada_prevista(self):
        r = self.finca(temp=lambda i: -3.0 if i == 24 * 16 + 5 else 12.0)
        self.assertIn(("aviso", "helada"), tipos(alertas.evaluar(r)))


class ClimaNubes(unittest.TestCase):
    def test_nubes_y_desfase_horario_cuando_vienen(self):
        n = 3
        datos = {"timezone": "Europe/Madrid", "utc_offset_seconds": 3600,
                 "hourly": {"time": horas(n), "cloud_cover": [0, 50, 100], "temperature_2m": [10] * n}}
        s = clima._serie(datos, "open-meteo", "url")
        self.assertEqual([h["nubes_pct"] for h in s["horas"]], [0, 50, 100])
        self.assertEqual(s["utc_offset_s"], 3600)
        viejo = clima._serie({"hourly": {"time": horas(n)}}, "cache", "url")  # copia guardada antes de la 0.16
        self.assertEqual([h["nubes_pct"] for h in viejo["horas"]], [None] * n)
        self.assertIsNone(viejo["utc_offset_s"])

    def test_la_prevision_pide_nubes_y_el_historico_no(self):
        self.assertIn("cloud_cover", clima.HORARIAS_PREVISION)
        self.assertNotIn("cloud_cover", clima.HORARIAS)


if __name__ == "__main__":
    unittest.main()
