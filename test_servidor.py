"""Servidor 0.14: errores en castellano, apagado con token, borrado de fincas, versión servida y puerto exclusivo."""
from contextlib import closing
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest import mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import servidor
from configuracion import VERSION
from servidor import Repositorio, crear_servidor


class Peticiones(unittest.TestCase):
    """Usa el manejador HTTP real sin sockets cliente (como APIEnMemoria)."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.server = crear_servidor(port=0, db_path=Path(self.tmp.name) / "api.db")

    def tearDown(self):
        self.server.server_close()
        self.tmp.cleanup()

    def request(self, path, data=None, method=None, headers=None, client="127.0.0.1"):
        raw = b"" if data is None else json.dumps(data).encode()
        method = method or ("GET" if data is None else "POST")
        cabeceras = {"Host": "127.0.0.1", **({"Content-Type": "application/json", "Content-Length": str(len(raw))} if data is not None else {}), **(headers or {})}
        first = f"{method} {path} HTTP/1.0\r\n" + "".join(f"{k}: {v}\r\n" for k, v in cabeceras.items()) + "\r\n"

        class Socket:
            def __init__(self):
                self.output = bytearray()

            def makefile(self, *args):
                return io.BytesIO(first.encode() + raw)

            def sendall(self, b):
                self.output.extend(b)
        sock = Socket()
        self.server.RequestHandlerClass(sock, (client, 1234), self.server)
        head, body = bytes(sock.output).split(b"\r\n\r\n", 1)
        try:
            body = json.loads(body)
        except ValueError:
            pass
        return int(head.split()[1]), body

    def test_estado_con_huella_pid_y_carpeta(self):
        code, estado = self.request("/api/estado")
        self.assertEqual(code, 200)
        self.assertEqual(estado["version"], VERSION)
        self.assertEqual(estado["huella"], servidor.HUELLA)
        self.assertEqual(estado["pid"], os.getpid())
        self.assertEqual(Path(estado["carpeta"]), servidor.ROOT)

    def test_errores_de_get_y_post_en_json_y_en_castellano(self):
        with mock.patch("demo_finca.ejemplo_local", side_effect=RuntimeError("boom interno")):
            code, r = self.request("/api/finca/ejemplo-local")
        self.assertEqual(code, 500)
        self.assertIn("Error interno", r["error"])
        self.assertNotIn("boom", r["error"])
        self.assertIn("boom interno", (Path(self.tmp.name) / "servidor.log").read_text(encoding="utf-8"))
        first = "POST /api/fincas HTTP/1.0\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\nContent-Length: 5\r\n\r\n{nop}"

        class Socket:
            output = bytearray()
            def makefile(self, *a): return io.BytesIO(first.encode())
            def sendall(self, b): self.output.extend(b)
        sock = Socket()
        self.server.RequestHandlerClass(sock, ("127.0.0.1", 1), self.server)
        self.assertIn("no es JSON válido", bytes(sock.output).decode("utf-8"))
        code, r = self.request("/api/gemelo/caso", {"caso": "arnesano", "paso": "x"})
        self.assertEqual((code, r["error"]), (400, "El paso debe ser un número entero de horas"))
        code, r = self.request("/api/fincas", {"proyecto": [1, 2]})
        self.assertEqual(code, 400)
        self.assertNotIn("object", r["error"])

    def test_configuracion_lleva_huella_y_aviso_de_version(self):
        code, js = self.request("/configuracion_riego.js")
        self.assertEqual(code, 200)
        self.assertIn(servidor.HUELLA.encode(), js)
        self.assertIn(b"version-banner", js)  # aviso si la página es de otra versión del servidor

    def test_host_ajeno_rechazado(self):
        code, _ = self.request("/api/estado", headers={"Host": "atacante.example:8765"})
        self.assertEqual(code, 403)
        code, _ = self.request("/api/estado", headers={"Host": "localhost:8765"})
        self.assertEqual(code, 200)

    def test_version_sustituida_en_las_paginas(self):
        for ruta in ("/", "/finca"):
            code, html = self.request(ruta)
            self.assertEqual(code, 200)
            self.assertNotIn(b"__VERSION__", html)
            self.assertIn(f"?v={VERSION}".encode(), html)
        code, _ = self.request("/panel_riego.html")
        self.assertEqual(code, 404)  # el prototipo está archivado

    def test_apagar_exige_token_y_origen_local(self):
        code, _ = self.request("/api/apagar", {}, headers={"X-Gemelo-Token": "x"})
        self.assertEqual(code, 403)  # sin token anunciado no se puede apagar
        self.server.token = "secreto"
        with mock.patch.object(self.server, "shutdown") as shutdown:
            code, _ = self.request("/api/apagar", {}, headers={"X-Gemelo-Token": "otro"})
            self.assertEqual(code, 403)
            code, _ = self.request("/api/apagar", {}, headers={"X-Gemelo-Token": "secreto"}, client="10.0.0.5")
            self.assertEqual(code, 403)
            code, r = self.request("/api/apagar", {}, headers={"X-Gemelo-Token": "secreto"})
            self.assertEqual((code, r["estado"]), (200, "cerrando"))
            for _ in range(50):
                if shutdown.called:
                    break
                threading.Event().wait(0.02)
            shutdown.assert_called_once()

    def test_eliminar_finca_la_oculta_y_conserva_sus_revisiones(self):
        from demo_finca import plantilla_local
        code, p = self.request("/api/fincas", {"proyecto": plantilla_local("huerto")})
        self.assertEqual(code, 200)
        code, r = self.request("/api/fincas/" + p["id"], method="DELETE", headers={"Origin": "http://otra.web"})
        self.assertEqual(code, 403)
        code, r = self.request("/api/fincas/" + p["id"], method="DELETE")
        self.assertEqual((code, r["eliminada"]), (200, p["id"]))
        code, mini = self.request("/api/fincas/miniaturas")
        self.assertEqual(mini["fincas"], [])
        code, lista = self.request("/api/fincas")
        self.assertEqual(lista["datos"], [])
        code, rev = self.request(f"/api/fincas/{p['id']}/revisiones/1")
        self.assertEqual(code, 200)
        code, r = self.request("/api/fincas/" + p["id"], method="DELETE")
        self.assertEqual(code, 404)

    def test_guardar_sin_cambios_no_crea_revision(self):
        from demo_finca import plantilla_local
        code, p = self.request("/api/fincas", {"proyecto": plantilla_local("huerto")})
        code, q = self.request("/api/fincas", {"proyecto": p, "revision_base": p["revision"]})
        self.assertEqual(q["revision"], 1)
        code, revs = self.request(f"/api/fincas/{p['id']}/revisiones")
        self.assertEqual(len(revs["datos"]), 1)
        q["nombre"] = "Otro nombre"
        code, r = self.request("/api/fincas", {"proyecto": q, "revision_base": 1})
        self.assertEqual(r["revision"], 2)
        code, r = self.request("/api/fincas", {"proyecto": q, "revision_base": 1})
        self.assertEqual(code, 409)  # otra sesión ya guardó la revisión 2


class BaseDeDatos(unittest.TestCase):
    def test_migra_una_base_anterior_y_hace_copia(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "antigua.db"
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("CREATE TABLE ejecuciones (id TEXT PRIMARY KEY, creado TEXT, peticion TEXT, resultado TEXT)")
                db.execute("CREATE TABLE fincas (id TEXT PRIMARY KEY, nombre TEXT, revision INTEGER, actualizado TEXT, proyecto TEXT)")
                db.execute("INSERT INTO ejecuciones VALUES ('a','2026','{\"proyecto\":{\"id\":\"f\"}}','{\"ensayo\":true}')")
                db.execute("INSERT INTO ejecuciones VALUES ('b','2027','{\"proyecto\":{\"id\":\"f\"}}','{\"principal\":{}}')")
            repo = Repositorio(path)
            self.assertEqual([(h["id"], h["tipo"]) for h in repo.historial_finca("f")], [("b", "hidraulica"), ("a", "ensayo")])
            copia = Path(tmp) / "copia.db"
            repo.copia(copia)
            self.assertEqual(Repositorio(copia).leer("a"), {"ensayo": True})


class Puerto(unittest.TestCase):
    def test_un_segundo_servidor_no_puede_abrir_el_mismo_puerto(self):
        with tempfile.TemporaryDirectory() as tmp:
            primero = crear_servidor(port=0, db_path=Path(tmp) / "a.db")
            try:
                with self.assertRaises(OSError):
                    crear_servidor(port=primero.server_port, db_path=Path(tmp) / "b.db")
            finally:
                primero.server_close()

    def test_rutas_de_archivos_internos_no_se_sirven(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = crear_servidor(port=0, db_path=Path(tmp) / "a.db")
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                with self.assertRaises(HTTPError) as cm:
                    urlopen(f"http://127.0.0.1:{server.server_port}/datos/ejecuciones.sqlite3")
                self.assertEqual(cm.exception.code, 404)
                r = urlopen(Request(f"http://127.0.0.1:{server.server_port}/api/estado"))
                self.assertEqual(r.headers["X-Gemelo-Version"], VERSION)
            finally:
                server.shutdown(); server.server_close()


class Ejemplos(unittest.TestCase):
    def test_cada_ejemplo_cumple_con_su_bomba(self):
        """Un ejemplo recién abierto debe calcular «La presión llega bien» sin tocar nada."""
        import warnings
        import miniaturas
        from demo_finca import ejemplo_local, plantilla_local
        from hidraulica import calcular_red
        warnings.filterwarnings("ignore", category=UserWarning)
        for item in miniaturas.ejemplos():
            with self.subTest(ejemplo=item["id"]):
                p = ejemplo_local() if item["id"] == "ejemplo" else plantilla_local(item["id"])
                r = calcular_red(p, p["bomba_seleccionada"], False)["principal"]
                self.assertTrue(r["cumple"], [(z["nombre"], z["presion_min_bar"], z["presion_max_bar"]) for z in r["zonas"]])


if __name__ == "__main__":
    unittest.main()
