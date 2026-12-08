"""Pruebas del gemelo digital: modelo FAO-56, datos reales, clima de Open-Meteo y API."""
from datetime import date, datetime, timedelta
import io
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import balance_hidrico as bh
import clima
import datos_reales
import gemelo
from finca import validar_proyecto
from servidor import crear_servidor


def horas(n, inicio="2025-06-01T00:00"):
    t0 = datetime.fromisoformat(inicio)
    return [(t0 + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M") for i in range(n)]


def clima_sintetico(ts, et0_dia=5.0, lluvia=None):
    """ET0 repartida de 6 a 18 h y lluvia opcional {índice: mm}."""
    filas = []
    for i, t in enumerate(ts):
        h = int(t[11:13])
        filas.append({"ts": t, "et0_mm": et0_dia / 12 if 6 <= h < 18 else 0.0, "lluvia_mm": (lluvia or {}).get(i, 0.0),
                      "hr_pct": 45.0, "viento_kmh": 2 / 0.748 * 3.6, "temp_c": 25.0})
    return filas


class ModeloFAO56(unittest.TestCase):
    def test_curva_kcb_por_etapas(self):
        ini, med, fin = bh.CULTIVOS["tomate"]["kcb"]
        li, ld, lm, lf = bh.CULTIVOS["tomate"]["etapas"]
        self.assertEqual(bh.kcb_etapa("tomate", 0), ini)
        self.assertAlmostEqual(bh.kcb_etapa("tomate", li + ld / 2), (ini + med) / 2)
        self.assertEqual(bh.kcb_etapa("tomate", li + ld + 1), med)
        self.assertAlmostEqual(bh.kcb_etapa("tomate", li + ld + lm + lf), fin)
        self.assertEqual(bh.kcb_etapa("tomate", 999), fin)

    def test_coeficientes_de_estres_y_evaporacion(self):
        self.assertEqual(bh.ks(10, 100, 40), 1.0)
        self.assertAlmostEqual(bh.ks(70, 100, 40), 0.5)  # (100−70)/(100−40)
        self.assertEqual(bh.ks(100, 100, 40), 0.0)
        self.assertEqual(bh.kr(5, 20, 8), 1.0)
        self.assertAlmostEqual(bh.kr(14, 20, 8), 0.5)
        self.assertEqual(bh.ajuste_clima(2, 45, 3), 0.0)  # clima de referencia de FAO-56
        self.assertGreater(bh.ajuste_clima(4, 20, 2), 0)

    def test_capacidad_del_suelo(self):
        p = bh.parametros({"cultivo": "tomate"}, suelo="franco", zr=1.0)
        taw, tew, rew = bh.capacidad(p)
        self.assertAlmostEqual(taw, 130.0)  # 1000·(0,25−0,12)·1 m
        self.assertAlmostEqual(tew, 1000 * (0.25 - 0.06) * 0.1)
        self.assertEqual(rew, 9)

    def test_escala_de_la_sonda_es_reversible(self):
        e = bh.Escala({"pwp": 20, "fc": 60, "sp": 80}, 90)
        for lectura in (20, 35, 60, 70, 80):
            self.assertAlmostEqual(e.sonda(e.agua(lectura)), lectura)
        self.assertEqual(e.agua(60), 0)
        self.assertAlmostEqual(e.agua(20), -90)
        self.assertAlmostEqual(e.xsat, 45)
        with self.assertRaises(ValueError):
            bh.Escala({"pwp": 60, "fc": 20, "sp": 80}, 90)

    def test_el_balance_de_masa_cierra_con_riego_lluvia_y_sincronizacion(self):
        ts = horas(24 * 20)
        riego = [6.0 if i % 72 == 8 else 0.0 for i in range(len(ts))]
        humedad = [None] * len(ts)
        humedad[0], humedad[200], humedad[400] = 50, 45, 58
        p = bh.parametros({"cultivo": "tomate"}, sincronizacion="tras_huecos", hueco_h=24)
        r = bh.simular(ts, clima_sintetico(ts, 6, {100: 15.0, 101: 10.0}), riego, humedad, {"pwp": 20, "fc": 60, "sp": 80}, p)
        b = r["balance_mm"]
        self.assertAlmostEqual(b["cierre"], 0, places=6)
        self.assertAlmostEqual(b["riego"], sum(riego))
        self.assertAlmostEqual(b["lluvia"], 25)
        self.assertNotEqual(b["sincronizado"], 0)
        self.assertEqual(sum(x["sync"] for x in r["pasos"]), 2)

    def test_sin_agua_el_suelo_se_seca_sin_pasar_de_marchitez_y_el_cultivo_sufre(self):
        ts = horas(24 * 60)
        p = bh.parametros({"cultivo": "tomate"}, sincronizacion="nunca", inicio_cultivo="2025-04-01")
        r = bh.simular(ts, clima_sintetico(ts, 7), None, None, None, p)
        dr = [x["dr"] for x in r["pasos"]]
        self.assertTrue(all(b >= a - 1e-9 for a, b in zip(dr, dr[1:])))  # solo se seca
        self.assertLessEqual(max(dr), r["suelo"]["taw_mm"] + 1e-9)
        self.assertLess(r["pasos"][-1]["ks"], 0.5)
        self.assertAlmostEqual(r["balance_mm"]["cierre"], 0, places=6)

    def test_programa_riega_al_agotar_raw_y_solo_en_su_ventana(self):
        ts = horas(24 * 30)
        p = bh.parametros({"cultivo": "hortaliza"}, sincronizacion="nunca", inicio_cultivo="2025-04-01")
        r = bh.simular(ts, clima_sintetico(ts, 6), None, None, None, p, programa={"mm_h": 4, "ventana": (6, 20)})
        riegos = [x for x in r["pasos"] if x["riego"] > 0]
        self.assertTrue(riegos)
        self.assertTrue(all(6 <= int(x["ts"][11:13]) < 20 for x in riegos))
        self.assertTrue(all(x["riego"] == 4 for x in riegos))
        self.assertGreater(min(x["ks"] for x in r["pasos"]), 0.85)  # el programa evita el estrés fuerte

    def test_el_agua_sobre_capacidad_de_campo_drena_con_su_constante(self):
        ts = horas(48)
        for tau in (2, 24):
            p = bh.parametros({"cultivo": "barbecho"}, sincronizacion="nunca", tau_drenaje_h=tau)
            riego = [20.0] + [0.0] * 47
            r = bh.simular(ts, clima_sintetico(ts, 0), riego, None, {"pwp": 20, "fc": 60, "sp": 80}, p)
            exceso = r["pasos"][12]["exceso"]
            self.assertAlmostEqual(r["balance_mm"]["cierre"], 0, places=6)
            if tau == 2:
                rapido = exceso
            else:
                self.assertGreater(exceso, rapido)

    def test_parametros_validados(self):
        with self.assertRaises(ValueError):
            bh.parametros({}, cultivo="patata")
        with self.assertRaises(ValueError):
            bh.parametros({}, suelo="lava")
        with self.assertRaises(ValueError):
            bh.parametros({}, zr=9)
        with self.assertRaises(ValueError):
            bh.parametros({}, sincronizacion="siempre")
        maceta = bh.parametros({"cultivo": "tomate", "sustrato": "maceta"})
        self.assertEqual((maceta["suelo"], maceta["zr"]), ("sustrato", 0.3))

    def test_metricas_calculadas_a_mano(self):
        m = bh.metricas([1, 2, 3, None], [1, 2, 3, 9])
        self.assertEqual((m["n"], m["rmse"], m["nse"], m["kge"], m["sesgo"]), (3, 0.0, 1.0, 1.0, 0.0))
        m = bh.metricas([1, 2, 3, 4], [2, 3, 4, 5])
        self.assertEqual((m["rmse"], m["mae"], m["sesgo"], m["r2"]), (1.0, 1.0, 1.0, 1.0))
        self.assertAlmostEqual(m["nse"], 1 - 4 / 5)
        self.assertEqual(bh.metricas([1], [1]), {"n": 1})

    def test_area_del_bulbo_identificada_con_la_subida_de_la_sonda(self):
        p = bh.parametros({"cultivo": "tomate"}, suelo="franco", zr=1.0)  # TAW = 130 mm
        escala = {"pwp": 20, "fc": 60, "sp": 80}
        ts = horas(40)
        litros = [0.0] * 40
        humedad = [None] * 40
        for k, inicio in enumerate((2, 12, 22)):
            litros[inicio] = 13.0
            humedad[inicio - 1], humedad[inicio + 1] = 40, 44  # +4 puntos = 13 mm
        area, n = bh.estimar_area(ts, litros, humedad, escala, p)
        self.assertEqual(n, 3)
        self.assertAlmostEqual(area, 1.0)
        humedad[13] = 85  # un riego que satura la sonda no cuenta
        self.assertEqual(bh.estimar_area(ts, litros, humedad, escala, p)[1], 2)
        self.assertEqual(bh.estimar_area(ts, litros, humedad, escala, p, hasta=10)[0], None)


class DatosReales(unittest.TestCase):
    def test_contador_acumulado_a_litros_por_hora(self):
        t = datetime(2022, 7, 12)
        serie = [(t, 100), (t + timedelta(minutes=5), 160), (t + timedelta(minutes=50), 200),
                 (t + timedelta(hours=1, minutes=5), 0), (t + timedelta(hours=1, minutes=10), 30), (t + timedelta(hours=1, minutes=15), 90000)]
        por_hora = datos_reales.litros_por_hora(serie)
        self.assertEqual(por_hora[t], 100)
        self.assertEqual(por_hora[t + timedelta(hours=1)], 30)  # reinicio y salto absurdo ignorados

    def test_escala_estimada_ordenada_y_marcada(self):
        e = datos_reales.escala_estimada([70 + (i % 10) for i in range(200)] + [None])
        self.assertTrue(e["pwp"] < e["madp"] < e["fc"] < e["sp"])
        self.assertTrue(e["estimada"])

    def test_casos_incluidos_con_fuente_y_series_alineadas(self):
        casos = {c["id"]: c for c in datos_reales.casos()}
        self.assertEqual(set(casos), {"arnesano", "paraguay"})
        a = casos["arnesano"]
        self.assertEqual(len(a["sectores"]), 5)
        self.assertEqual(a["fuente"]["licencia"], "CC BY 4.0")
        self.assertIn("10.17632/c837v6p8ph", a["fuente"]["doi"])
        self.assertFalse(a["ubicacion"]["aproximada"])
        self.assertTrue(casos["paraguay"]["ubicacion"]["aproximada"])
        self.assertTrue(casos["paraguay"]["sectores"][0]["escala"]["estimada"])
        for caso in casos:
            d = datos_reales.cargar(caso)
            for serie in d["series"].values():
                self.assertEqual(len(serie["humedad"]), len(d["horas"]))
                self.assertEqual(len(serie["riego_l"]), len(d["horas"]))
            self.assertGreater(sum(sum(s["riego_l"]) for s in d["series"].values()), 1000)
        with self.assertRaises(KeyError):
            datos_reales.cargar("../servidor")


class ClimaOpenMeteo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.patches = [mock.patch.object(clima, "CACHE", base / "cache"), mock.patch.object(clima, "CACHE_INCLUIDA", base / "incluida")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def respuesta(self, n=48):
        ts = horas(n, "2025-05-01T00:00")
        return json.dumps({"latitude": 40.35, "longitude": 18.08, "elevation": 29, "timezone": "Europe/Rome",
                           "hourly": {"time": ts, "et0_fao_evapotranspiration": [0.2] * n, "precipitation": [0.0] * n,
                                      "relative_humidity_2m": [60] * n, "wind_speed_10m": [7.2] * n, "temperature_2m": [20] * n}}).encode()

    def test_consulta_horaria_y_cache(self):
        with mock.patch.object(clima, "_descargar", return_value=self.respuesta()) as descarga:
            serie = clima.historico(40.349306, 18.081556, "2025-05-01", "2025-05-02", "Europe/Rome")
            otra = clima.historico(40.349306, 18.081556, "2025-05-01", "2025-05-02", "Europe/Rome")
        self.assertEqual(descarga.call_count, 1)
        url = descarga.call_args[0][0]
        self.assertTrue(url.startswith(clima.ARCHIVO))
        for texto in ("et0_fao_evapotranspiration", "precipitation", "timezone=Europe%2FRome", "latitude=40.3493"):
            self.assertIn(texto, url)
        self.assertEqual((serie["origen"], otra["origen"]), ("open-meteo", "cache"))
        self.assertEqual(len(serie["horas"]), 48)
        self.assertEqual(serie["horas"][0]["et0_mm"], 0.2)
        self.assertIn("Open-Meteo", serie["atribucion"]["texto"])
        dias = clima.diario(serie["horas"])
        self.assertAlmostEqual(dias[0]["et0_mm"], 4.8)
        self.assertAlmostEqual(dias[0]["u2_ms"], 2 * 0.748)

    def test_sin_red_ni_cache_no_inventa_datos(self):
        with mock.patch.object(clima, "_descargar", side_effect=OSError("sin red")):
            with self.assertRaises(clima.ClimaNoDisponible):
                clima.historico(40, 18, "2025-05-01", "2025-05-02")

    def test_rangos(self):
        with self.assertRaises(ValueError):
            clima.historico(95, 18, "2025-05-01", "2025-05-02")
        with self.assertRaises(ValueError):
            clima.historico(40, 18, "2025-05-02", "2025-05-01")
        with self.assertRaises(ValueError):
            clima.historico(40, 18, date.today().isoformat(), (date.today() + timedelta(days=3)).isoformat())


class Gemelo(unittest.TestCase):
    def test_caso_real_sin_red_con_calibracion_y_validacion(self):
        with mock.patch.object(clima, "_descargar", side_effect=AssertionError("no debe descargar")):
            r = gemelo.caso("arnesano", "1")
        self.assertEqual(r["clima"]["origen"], "cache")
        self.assertEqual(r["area"]["origen"], "identificada")
        self.assertGreater(r["area"]["eventos"], 10)
        m = r["metricas"]
        self.assertAlmostEqual(m["calibracion"]["n"], m["validacion"]["n"], delta=1)
        self.assertIn("kge", m["validacion"])
        self.assertIsNotNone(m["acierto_clases_pct"])
        self.assertEqual(set(r["comparativa"]), {"nunca", "diaria", "kalman"})
        # El gemelo sincronizado cada 24 h ajusta mejor que el modelo libre; el filtro de Kalman con la misma lectura
        # diaria, también, y queda cerca de la sustitución directa (aporta además la incertidumbre).
        c = {k: v["validacion"]["rmse"] for k, v in r["comparativa"].items()}
        self.assertLess(c["diaria"], c["nunca"])
        self.assertLess(c["kalman"], c["nunca"])
        self.assertLess(c["kalman"], 1.1 * c["diaria"])
        self.assertAlmostEqual(r["balance_mm"]["cierre"], 0, places=4)
        self.assertEqual(len(r["serie"]["ts"]), len(datos_reales.cargar("arnesano")["horas"]))
        self.assertEqual(set(r["serie"]), set(gemelo.COLUMNAS))
        reducido = gemelo.caso("arnesano", "1", {"area_m2": 5}, paso=6)
        self.assertEqual(reducido["area"], {"m2": 5.0, "origen": "usuario", "eventos": None})
        self.assertEqual(len(reducido["serie"]["ts"]), math.ceil(len(r["serie"]["ts"]) / 6))
        with self.assertRaises(ValueError):
            gemelo.caso("arnesano", "9")

    def test_finca_del_usuario_con_clima_y_programa(self):
        from demo_finca import plantilla_local
        p = plantilla_local("huerto")
        with self.assertRaises(ValueError):
            gemelo.finca(p)
        p["ubicacion"] = {"lat": 37.4, "lon": -5.9}
        ts = horas(24 * 21, "2026-11-20T00:00")
        falso = {"horas": [dict(f, prevision=i >= 24 * 14) for i, f in enumerate(clima_sintetico(ts, 5))],
                 "origen": "open-meteo", "atribucion": clima.ATRIBUCION}
        with mock.patch.object(clima, "prevision", return_value=falso):
            r = gemelo.finca(validar_proyecto(p))
        self.assertEqual(r["horas_prevision"], 24 * 14)
        z = r["zonas"][0]
        self.assertEqual(z["area_m2"], 408.0)
        self.assertAlmostEqual(z["lamina_mm_h"], 1.2 / 408 * 1000, places=3)
        rec = z["recomendacion"]
        self.assertGreater(rec["etc_mm_7d"], 0)
        self.assertGreater(rec["riego_mm_7d"], 0)
        self.assertAlmostEqual(rec["riego_m3_7d"], rec["riego_mm_7d"] * 408 / 1000, places=1)
        # El veredicto sale de la simulación: con días de estrés el caudal no es suficiente.
        if rec["dias_estres_7d"]:
            self.assertFalse(rec["caudal_suficiente"])
        self.assertGreater(rec["horas_dia_necesarias"], 0)
        self.assertEqual(z["origen_caudal"], "nominal")
        self.assertIsNotNone(z["umbral_pct"])
        self.assertTrue(z["escala"]["pwp"] < z["umbral_pct"] < z["escala"]["fc"])
        # Con el caudal calculado por EPANET y una superficie mojada menor, la lámina cambia en proporción.
        q = json.loads(json.dumps(validar_proyecto(p)))
        zona = next(n for n in q["nodos"] if n["tipo"] == "zona")
        zona["agronomia"]["superficie_mojada_m2"] = 102
        with mock.patch.object(clima, "prevision", return_value=falso):
            r2 = gemelo.finca(q, caudales={zona["id"]: 2.4})
        z2 = r2["zonas"][0]
        self.assertEqual(z2["origen_caudal"], "epanet")
        self.assertEqual(z2["area_m2"], 102.0)
        self.assertAlmostEqual(z2["lamina_mm_h"], 2.4 / 102 * 1000, places=3)
        # Un caudal holgado (23,5 mm/h) no sale «insuficiente» por la hora en que el programa decide regar,
        # en la que Ks apenas baja de 1: el estrés se cuenta por debajo de bh.KS_ESTRES.
        self.assertTrue(z2["recomendacion"]["caudal_suficiente"], z2["recomendacion"])
        self.assertEqual(z2["recomendacion"]["dias_estres_7d"], 0)

    def test_validacion_de_ubicacion_y_agronomia(self):
        from demo_finca import plantilla_local
        p = plantilla_local("arnesano")
        self.assertEqual(p["gemelo_caso"], "arnesano")
        self.assertEqual([n["agronomia"]["gemelo"]["sector"] for n in p["nodos"] if n["tipo"] == "zona"], list("12345"))
        malos = [("ubicacion", {"lat": 120, "lon": 0}), ("gemelo_caso", "marte")]
        for clave, valor in malos:
            with self.subTest(clave=clave), self.assertRaises(ValueError):
                validar_proyecto({**p, clave: valor})
        for agr in ({"cultivo": "patata"}, {"suelo": "lava"}, {"zr": 7}, {"inicio_cultivo": "ayer"}, {"gemelo": {"caso": "x", "sector": "1"}}):
            q = json.loads(json.dumps(p))
            q["nodos"][2]["agronomia"] = agr
            with self.subTest(agr=agr), self.assertRaises(ValueError):
                validar_proyecto(q)


class APIGemelo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.server = crear_servidor(port=0, db_path=Path(self.tmp.name) / "api.db")

    def tearDown(self):
        self.server.server_close()
        self.tmp.cleanup()

    def request(self, path, data=None):
        raw = b"" if data is None else json.dumps(data).encode()
        first = ("GET" if data is None else "POST") + " " + path + " HTTP/1.0\r\nHost: 127.0.0.1\r\n"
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

    def test_casos_y_simulacion_por_http(self):
        code, data = self.request("/api/gemelo/casos")
        self.assertEqual(code, 200)
        self.assertEqual({c["id"] for c in data["casos"]}, {"arnesano", "paraguay"})
        self.assertIn("tomate", data["catalogo"]["cultivos"])
        code, r = self.request("/api/gemelo/caso", {"caso": "paraguay", "sector": "1", "parametros": {"suelo": "franco_arenoso"}, "paso": 3})
        self.assertEqual(code, 200, r)
        self.assertEqual(r["parametros"]["suelo"], "franco_arenoso")
        self.assertEqual(r["paso_horas"], 3)
        code, r = self.request("/api/gemelo/caso", {"caso": "inexistente"})
        self.assertEqual(code, 404)
        code, r = self.request("/api/gemelo/caso", {"caso": "arnesano", "parametros": {"zr": 50}})
        self.assertEqual(code, 400)
        code, r = self.request("/api/clima?lat=200&lon=0&inicio=2025-01-01&fin=2025-01-02")
        self.assertEqual(code, 400)

    def test_finca_guardada_como_gemelo_sin_marcarla_calculada(self):
        from demo_finca import plantilla_local
        p = plantilla_local("huerto")
        p["ubicacion"] = {"lat": 37.4, "lon": -5.9}
        code, p = self.request("/api/fincas", {"proyecto": p})
        self.assertEqual(code, 200)
        ts = horas(24 * 21, "2026-11-20T00:00")
        falso = {"horas": [dict(f, prevision=i >= 24 * 14) for i, f in enumerate(clima_sintetico(ts, 5))],
                 "origen": "cache", "atribucion": clima.ATRIBUCION}
        zona = next(n for n in p["nodos"] if n["tipo"] == "zona")
        presiones = {zona["id"]: {"min": 1.0, "max": 1.1, "requerida": 2, "max_admitida": 6}}
        with mock.patch.object(clima, "prevision", return_value=falso):
            code, r = self.request("/api/gemelo/finca", {"proyecto": p, "presiones": presiones})
        self.assertEqual(code, 200, r)
        self.assertTrue(r["gemelo"])
        # «Hoy en tu finca»: las alertas llegan con la respuesta, la de presión con la zona afectada.
        self.assertIn(("critica", "presion", zona["id"]), [(a["nivel"], a["tipo"], a["zona_id"]) for a in r["alertas"]])
        self.assertIn("deposito", r)
        code, hist = self.request(f"/api/fincas/{p['id']}/ejecuciones")
        self.assertEqual([h["tipo"] for h in hist["datos"]], ["gemelo"])
        code, mini = self.request("/api/fincas/miniaturas")
        self.assertEqual(mini["fincas"][0]["estado"], "lista")  # el gemelo no cuenta como cálculo hidráulico
        with mock.patch.object(clima, "prevision", side_effect=clima.ClimaNoDisponible("sin red")):
            code, r = self.request("/api/gemelo/finca", {"proyecto": p})
        self.assertEqual(code, 502)


if __name__ == "__main__":
    unittest.main()
