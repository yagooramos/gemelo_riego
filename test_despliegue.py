"""Pruebas del despliegue (0.19): copia de seguridad y restauración, y archivos de contenedor coherentes."""
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import unittest
from unittest import mock

import copia_seguridad
from servidor import Repositorio

RAIZ = Path(__file__).resolve().parent


class CopiaDeSeguridad(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "datos" / "riego.sqlite3"
        self.env = mock.patch.dict(os.environ, {"RIEGO_DB": str(self.db)})
        self.env.start()
        self.repo = Repositorio(self.db)
        self.repo.guardar_lecturas("f1", [{"zona": "Z1", "tipo": "humedad", "ts": "2026-12-08T10:00", "valor": 22.5}], "csv")

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_crear_listar_y_restaurar(self):
        copia = copia_seguridad.crear()
        self.assertEqual(copia.parent, self.db.parent / "copias")
        self.assertTrue(copia_seguridad.integra(copia))
        self.assertEqual(copia_seguridad.listar(), [copia])
        # Después de la copia llegan más lecturas; al restaurar se vuelve al estado de la copia.
        self.repo.guardar_lecturas("f1", [{"zona": "Z1", "tipo": "humedad", "ts": "2026-12-08T11:00", "valor": 23.0}], "csv")
        self.assertEqual(len(self.repo.lecturas("f1")), 2)
        with mock.patch.object(copia_seguridad, "servidor_abierto", return_value=False):
            previa = copia_seguridad.restaurar(copia)
        self.assertEqual([f["valor"] for f in self.repo.lecturas("f1")], [22.5])
        self.assertTrue(previa.name.startswith("antes_de_restaurar_"))
        self.assertEqual(len(Repositorio(previa).lecturas("f1")), 2)

    def test_no_restaura_con_el_servidor_abierto_ni_una_copia_rota(self):
        copia = copia_seguridad.crear()
        with mock.patch.object(copia_seguridad, "servidor_abierto", return_value=True), self.assertRaises(RuntimeError):
            copia_seguridad.restaurar(copia)
        rota = Path(self.tmp.name) / "rota.sqlite3"
        rota.write_bytes(b"esto no es una base de datos" * 100)
        with self.assertRaises((RuntimeError, sqlite3.DatabaseError)):
            copia_seguridad.restaurar(rota)
        self.assertEqual(copia_seguridad.main(["restaurar", str(Path(self.tmp.name) / "no_existe.sqlite3")]), 1)

    def test_migra_una_base_sin_calidad_vqk(self):
        vieja = Path(self.tmp.name) / "vieja.sqlite3"
        with sqlite3.connect(vieja) as db:
            db.execute("CREATE TABLE lecturas (finca TEXT, zona TEXT, tipo TEXT, ts TEXT, valor REAL, origen TEXT, PRIMARY KEY(finca, zona, tipo, ts))")
            db.execute("INSERT INTO lecturas VALUES ('f','Z1','humedad','2026-12-01T10:00',20,'csv')")
        db.close()
        repo = Repositorio(vieja)
        self.assertEqual(repo.lecturas("f", validas=False)[0] | {}, {"zona": "Z1", "tipo": "humedad", "ts": "2026-12-01T10:00",
                                                                    "valor": 20.0, "origen": "csv", "q": 0, "k": 0, "recibido": None})


class ArchivosDeDespliegue(unittest.TestCase):
    def test_contenedor_coherente_con_el_codigo(self):
        dockerfile = (RAIZ / "Dockerfile").read_text(encoding="utf-8")
        compose = (RAIZ / "compose.yaml").read_text(encoding="utf-8")
        ignorados = (RAIZ / ".dockerignore").read_text(encoding="utf-8").split()
        self.assertIn("requirements-lock.txt", dockerfile)
        self.assertIn("USER riego", dockerfile)
        self.assertIn("HEALTHCHECK", dockerfile)
        self.assertIn("127.0.0.1:8765:8765", compose)  # solo se publica en la propia máquina
        self.assertIn("/app/datos", compose)  # los datos viven en un volumen, no en la imagen
        self.assertIn("TZ", compose)  # el reloj del gemelo es la hora local de la finca
        for carpeta in ("datos", ".venv", "resultados"):
            self.assertIn(carpeta, ignorados)
        # Cada dependencia del servidor está fijada a una versión.
        lineas = [l for l in (RAIZ / "requirements-lock.txt").read_text(encoding="utf-8").splitlines() if l and not l.startswith("#")]
        self.assertTrue(lineas and all(re.fullmatch(r"[A-Za-z0-9_.\-\[\]]+==[\w.]+", l) for l in lineas), lineas)


if __name__ == "__main__":
    unittest.main()
