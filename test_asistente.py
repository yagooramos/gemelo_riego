"""Asistente «Crear finca nueva»: diseño básico de depósito, bomba, zonas y tuberías listo para calcular."""
import json
import math
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import asistente_finca as A
from finca import red_conectada
from hidraulica import calcular_red


def terreno(largo, ancho, bloque, altura=lambda c, r: 0):
    cols, rows = math.ceil(largo / bloque), math.ceil(ancho / bloque)
    return {"largo_m": largo, "ancho_m": ancho, "bloque_m": bloque,
            "cotas_m": [altura(c, r) for r in range(rows) for c in range(cols)]}


def pedir(t, zonas=2, cultivo="tomate", esquina="arriba-izquierda", vista_previa=False):
    return A.diseno_basico({"nombre": "Mi finca", "terreno": t, "zonas": zonas, "cultivo": cultivo,
                            "esquina": esquina, "vista_previa": vista_previa})


def dentro(punto, t):
    return -1e-9 <= punto[0] <= t["largo_m"] + 1e-9 and -1e-9 <= punto[1] <= t["ancho_m"] + 1e-9


def caja(poligono):
    xs, ys = [p[0] for p in poligono], [p[1] for p in poligono]
    return min(xs), min(ys), max(xs), max(ys)


class Distribucion(unittest.TestCase):
    def test_zonas_dentro_sin_solaparse_y_red_conectada_en_las_cuatro_esquinas(self):
        t = terreno(100, 60, 10)
        for esquina in A.ESQUINAS:
            with self.subTest(esquina=esquina):
                p = pedir(t, 3, esquina=esquina, vista_previa=True)["proyecto"]
                red_conectada(p)
                zonas = [n for n in p["nodos"] if n["tipo"] == "zona"]
                self.assertEqual(len(zonas), 3)
                cajas = [caja(z["poligono"]) for z in zonas]
                for z in zonas:
                    self.assertTrue(all(dentro(c, t) for c in z["poligono"]))
                    self.assertEqual(z["agronomia"]["cultivo"], "tomate")
                    self.assertEqual(z["cultivo"], "hortaliza")  # aspecto 3D deducido del cultivo
                for i, a in enumerate(cajas):
                    for b in cajas[i + 1:]:
                        self.assertTrue(a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])
                # El depósito y la bomba quedan junto a la esquina elegida.
                deposito = next(n for n in p["nodos"] if n["tipo"] == "deposito")["coordenadas"]
                self.assertEqual(deposito[0] < 50, esquina.endswith("izquierda"))
                self.assertEqual(deposito[1] < 30, esquina.startswith("arriba"))

    def test_finca_mas_ancha_que_larga_reparte_las_zonas_por_el_lado_largo(self):
        t = terreno(60, 200, 10)
        zonas = [n for n in pedir(t, 4, vista_previa=True)["proyecto"]["nodos"] if n["tipo"] == "zona"]
        ys = sorted(caja(z["poligono"])[1] for z in zonas)
        self.assertEqual(len(set(ys)), 4)  # una tras otra a lo largo del eje y

    def test_finca_estrecha_reduce_zonas_y_avisa(self):
        r = pedir(terreno(20, 10, 2), 6, vista_previa=True)
        self.assertLess(r["zonas"], 6)
        self.assertTrue(any("solo admite" in a for a in r["avisos"]))

    def test_finca_diminuta_pide_dibujar_a_mano(self):
        with self.assertRaisesRegex(ValueError, "Prefiero dibujarlo yo"):
            pedir(terreno(6, 5, 1), 1, vista_previa=True)

    def test_caudal_y_diametro_segun_superficie(self):
        self.assertEqual(A.caudal_zona(100, 1), max(A.ASISTENTE["caudal_min_m3h"], .4))
        self.assertEqual(A.caudal_zona(100000, 1), A.ASISTENTE["caudal_max_m3h"])
        self.assertLessEqual(A.caudal_zona(5000, 6) * 6, A.ASISTENTE["caudal_total_max_m3h"] + 1e-9)
        self.assertEqual(A.diametro(.2), 25)
        self.assertGreater(A.diametro(2.5), 25)

    def test_datos_erroneos(self):
        t = terreno(100, 60, 10)
        for cambio in [{"nombre": ""}, {"zonas": 0}, {"zonas": 7}, {"zonas": 2.5}, {"cultivo": "kiwi"}, {"esquina": "centro"},
                       {"terreno": {**t, "cotas_m": [0]}}]:
            with self.subTest(cambio=cambio), self.assertRaises(ValueError):
                A.diseno_basico({"nombre": "Mi finca", "terreno": t, "zonas": 2, "cultivo": "tomate", "vista_previa": True, **cambio})

    def test_vista_previa_no_ejecuta_epanet(self):
        with patch("hidraulica.calcular_red", side_effect=AssertionError("no debe calcular")):
            r = pedir(terreno(100, 60, 10), 2, vista_previa=True)
        self.assertIsNone(r["bomba_id"])


class Bomba(unittest.TestCase):
    def test_bomba_elegida_cumple_en_llano_pendiente_y_bancales(self):
        casos = [("huerto llano", terreno(40, 30, 5), 1, "hortaliza"),
                 ("llano", terreno(100, 60, 10), 3, "tomate"),
                 ("pendiente", terreno(150, 60, 10, lambda c, r: c * 5 / 14), 2, "vinedo"),
                 ("bancales", terreno(120, 80, 10, lambda c, r: (c // 4) * 1.5), 3, "frutal")]
        for nombre, t, zonas, cultivo in casos:
            with self.subTest(nombre):
                r = pedir(t, zonas, cultivo)
                self.assertFalse(r["avisos"] and any("Ninguna bomba" in a for a in r["avisos"]), r["avisos"])
                principal = calcular_red(r["proyecto"], r["bomba_id"])["principal"]
                self.assertTrue(principal["cumple"])
                self.assertTrue(all(A.con_margen(z) for z in principal["zonas"]), principal["zonas"])  # semáforo verde
                self.assertEqual(r["proyecto"]["bomba_seleccionada"], r["bomba_id"])
                self.assertTrue(any("elegida calculando la red" in x for x in r["resumen"]))

    def test_recomendar_misma_regla_que_el_editor(self):
        comparacion = [
            {"bomba_id": "a", "estado": "calculado", "cumple": False, "consumo_especifico_kwh_m3": .1, "zonas": [{"cumple": False}]},
            {"bomba_id": "b", "estado": "calculado", "cumple": True, "consumo_especifico_kwh_m3": .3, "zonas": []},
            {"bomba_id": "c", "estado": "calculado", "cumple": True, "energia_kwh": .2, "volumen_m3": 1, "zonas": []},
            {"bomba_id": "d", "estado": "error", "cumple": False},
        ]
        self.assertEqual(A.recomendar(comparacion), (comparacion[2], True))
        # Una bomba que cumple con poco margen pierde frente a otra con margen, aunque gaste menos.
        justa = {"bomba_id": "e", "estado": "calculado", "cumple": True, "consumo_especifico_kwh_m3": .05,
                 "zonas": [{"cumple": True, "presion_min_bar": 2.05, "presion_max_bar": 2.1, "requerida_bar": 2, "max_admitida_bar": 6}]}
        holgada = {"bomba_id": "f", "estado": "calculado", "cumple": True, "consumo_especifico_kwh_m3": .4,
                   "zonas": [{"cumple": True, "presion_min_bar": 3, "presion_max_bar": 3.1, "requerida_bar": 2, "max_admitida_bar": 6}]}
        self.assertEqual(A.recomendar([justa, holgada]), (holgada, True))
        self.assertEqual(A.recomendar([justa]), (justa, True))
        ninguna = [dict(b, cumple=False) for b in comparacion[:3]]
        ninguna[1]["zonas"] = [{"cumple": False}, {"cumple": False}]
        self.assertEqual(A.recomendar(ninguna)[0]["bomba_id"], "c")
        self.assertEqual(A.recomendar([comparacion[3]]), (None, False))


class Ruta(unittest.TestCase):
    def test_ruta_diseno_basico(self):
        from servidor import crear_servidor
        with tempfile.TemporaryDirectory() as tmp:
            server = crear_servidor(port=0, db_path=Path(tmp) / "test.db")
            thread = threading.Thread(target=server.serve_forever, daemon=True);thread.start()
            base = f"http://127.0.0.1:{server.server_port}"

            def post(data):
                return json.load(urlopen(Request(base + "/api/finca/diseno-basico", data=json.dumps(data).encode(),
                                                 headers={"Content-Type": "application/json"})))
            try:
                datos = {"nombre": "Mi finca", "terreno": terreno(100, 60, 10), "zonas": 2, "cultivo": "fresa"}
                previa = post({**datos, "vista_previa": True})
                self.assertIsNone(previa["bomba_id"])
                r = post(datos)
                self.assertIn(r["bomba_id"], {"demo_075", "demo_150", "demo_220"})
                guardada = json.load(urlopen(Request(base + "/api/fincas", data=json.dumps({"proyecto": r["proyecto"]}).encode(),
                                                     headers={"Content-Type": "application/json"})))
                self.assertEqual(len([n for n in guardada["nodos"] if n["tipo"] == "zona"]), 2)
                self.assertEqual(guardada["revision"], 1)
                with self.assertRaises(HTTPError) as error:
                    post({**datos, "zonas": 9})
                self.assertEqual(error.exception.code, 400)
            finally:
                server.shutdown();server.server_close();thread.join()


if __name__ == "__main__":
    unittest.main()
