"""Cuadrícula local, compatibilidad y modelo hidráulico con EPANET."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from demo_finca import ejemplo_local, ejemplo_sintetico
from finca import validar_proyecto
from hidraulica import calcular_red
from riego_finca import ejecutar
from servidor import Repositorio
from terreno_local import copia_desde_geografica, dimensiones


class TerrenoLocal(unittest.TestCase):
    def test_dimensiones_y_bordes_parciales(self):
        p = ejemplo_local()
        self.assertEqual(p["superficie_m2"], 6000)
        self.assertEqual(dimensiones(p["terreno"])[3:], (5, 3))
        self.assertEqual(len(p["terreno"]["cotas_m"]), 15)
        self.assertEqual([n["superficie_m2"] for n in p["nodos"] if n["tipo"] == "zona"], [740, 667])
        p["terreno"]["largo_m"] = 99
        p["terreno"]["ancho_m"] = 60.5
        p["terreno"]["cotas_m"] += [1, 2, 3, 4, 5]
        p["nodos"][0]["coordenadas"] = [99, 60.5]
        nueva = validar_proyecto(p)
        self.assertEqual(nueva["superficie_m2"], 5989.5)
        self.assertEqual(nueva["nodos"][0]["cota_m"], 5)

    def test_cota_heredada_y_ajuste_al_mover(self):
        p = ejemplo_local()
        zona = p["nodos"][2]
        zona["coordenadas"] = [30, 24]
        zona["cota_m"] = 500
        q = validar_proyecto(p)
        self.assertEqual(q["nodos"][2]["cota_m"], 0)
        self.assertEqual(q["nodos"][2]["offset_m"], .5)
        self.assertEqual(q["tuberias"][0]["coordenadas"][-1], [30, 24])
        self.assertEqual(q["nodos"][2]["poligono"], zona["poligono"])
        zona["coordenadas"] = [99, 24]
        with self.assertRaisesRegex(ValueError, "dentro de su zona"):
            validar_proyecto(p)

    def test_epanet_usa_elevacion_y_longitudes_declaradas(self):
        p = ejemplo_local()
        base = calcular_red(p)["principal"]
        self.assertEqual(base["aspiracion"]["longitud_m"], 6)
        self.assertEqual([t["longitud_m"] for t in base["tuberias"]], [48, 107])
        p["terreno"]["cotas_m"][7] = 6
        alta = calcular_red(p)["principal"]
        self.assertLess(alta["zonas"][0]["presion_min_bar"], base["zonas"][0]["presion_min_bar"])
        p["tuberias"][0]["longitud_manual_m"] = 65
        p["escenario"]["aspiracion_longitud_m"] = 9
        red = calcular_red(p)
        self.assertEqual(red["geometria"]["tuberias"][0]["longitud_planta_m"], 48)
        self.assertEqual(red["principal"]["tuberias"][0]["longitud_m"], 65)
        self.assertEqual(red["principal"]["aspiracion"], {"longitud_m": 9, "longitud_planta_m": 6, "medida": True})
        inp = red["principal"]["inp"]
        z1 = next(line for line in inp.splitlines() if line.split()[:1] == ["Z1"])
        self.assertAlmostEqual(float(z1.split()[1]), 6.5)

    def test_guardar_reabrir_y_catalogo_geografico(self):
        p = ejemplo_local()
        p["terreno"]["cotas_m"][7] = 6
        with tempfile.TemporaryDirectory() as tmp:
            repo = Repositorio(Path(tmp) / "fincas.db")
            local = repo.guardar_finca(p)
            geo = repo.guardar_finca(ejemplo_sintetico())
            # Recrea un registro guardado antes de que existiera el campo de coordenadas.
            with repo.connect() as db:
                db.execute("UPDATE fincas SET proyecto=json_remove(proyecto,'$.sistema_coordenadas') WHERE id=?", (geo["id"],))
            self.assertEqual(repo.listar_fincas("geografico")[0]["id"], geo["id"])
            self.assertEqual(repo.listar_fincas("local_m")[0]["id"], local["id"])
            recuperada = Repositorio(repo.path).leer_finca(local["id"])
            self.assertEqual(recuperada["terreno"], p["terreno"])
            self.assertEqual(recuperada["nodos"][2]["cota_m"], 6)
            self.assertEqual(recuperada["formato"], "2.0")

    def test_conversion_explicita_produce_copia_con_identidad_nueva(self):
        p = ejemplo_sintetico()
        p.update(id="guardada", revision=2)
        original = deepcopy(p)
        copia, relieve = copia_desde_geografica(p, 20)
        self.assertEqual(p, original)
        self.assertEqual(copia["sistema_coordenadas"], "local_m")
        self.assertNotIn("id", copia)
        self.assertNotIn("revision", copia)
        self.assertTrue(relieve)
        self.assertGreater(max(copia["terreno"]["cotas_m"]), min(copia["terreno"]["cotas_m"]))
        p.pop("maqueta")
        plana, relieve = copia_desde_geografica(p, 20)
        self.assertFalse(relieve)
        self.assertEqual(set(plana["terreno"]["cotas_m"]), {0})

    def test_laboratorio_del_ejemplo_sin_servicios_externos(self):
        with patch("terreno.descargar", side_effect=AssertionError("Sin Internet")):
            ensayo = ejecutar(ejemplo_local(), "demo_150", {"minutos": 8})
        self.assertEqual(len(ensayo["sectores"]), 2)
        self.assertTrue(all(s["habilitado"] for s in ensayo["sectores"]))
