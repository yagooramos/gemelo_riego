"""Arranque: reutiliza el mismo gemelo, cierra una versión distinta y avisa si no puede."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest import mock

import arranque
import servidor
from configuracion import VERSION


class Arranque(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.anuncio = Path(self.tmp.name) / "servidor.json"
        self.patches = [mock.patch.object(arranque, "ESTADO_SERVIDOR", self.anuncio),
                        mock.patch.object(servidor, "ESTADO_SERVIDOR", self.anuncio)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def abrir(self, huella=None):
        server = servidor.crear_servidor(port=0, db_path=Path(self.tmp.name) / "a.db")
        servidor.anunciar(server, self.anuncio)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server, thread

    def test_reconoce_el_mismo_gemelo_y_lo_reutiliza(self):
        server, thread = self.abrir()
        try:
            estado = arranque.estado_servido(server.server_port)
            self.assertTrue(arranque.es_el_mismo(estado, servidor.HUELLA))
            self.assertFalse(arranque.es_el_mismo(estado, "otra-huella"))
            with mock.patch.object(arranque, "abrir_navegador") as navegador:
                self.assertEqual(arranque.main(["--puerto", str(server.server_port)]), 0)
            navegador.assert_called_once()
        finally:
            server.shutdown(); server.server_close()

    def test_cierra_una_version_con_otro_codigo_mediante_su_token(self):
        server, thread = self.abrir()
        port = server.server_port
        try:
            estado = arranque.estado_servido(port)
            datos = json.loads(self.anuncio.read_text(encoding="utf-8"))
            self.assertEqual((datos["pid"], datos["puerto"], datos["version"]), (estado["pid"], port, VERSION))
            with mock.patch("subprocess.run") as run:
                self.assertTrue(arranque.cerrar_anterior(port, {**estado, "huella": "vieja"}))
            run.assert_not_called()  # se cerró con /api/apagar, sin terminar el proceso
            thread.join(5)
            self.assertFalse(thread.is_alive())
        finally:
            server.server_close()

    def test_sin_token_termina_el_proceso_que_responde(self):
        server, thread = self.abrir()
        port = server.server_port
        self.anuncio.unlink()  # versión anterior a la 0.14: no deja token
        try:
            def taskkill(*args, **kwargs):
                server.shutdown()
                return mock.Mock(returncode=0)
            with mock.patch("subprocess.run", side_effect=taskkill) as run, mock.patch("os.kill", side_effect=lambda *a: server.shutdown()), \
                    mock.patch.object(arranque, "pid_en_puerto", return_value=999999):
                self.assertTrue(arranque.cerrar_anterior(port, {"version": "0.13.1"}))
        finally:
            server.server_close()

    def test_no_arranca_si_no_puede_cerrar_el_anterior(self):
        with mock.patch.object(arranque, "estado_servido", return_value={"version": "0.13.1", "estado": "ok"}), \
                mock.patch.object(arranque, "cerrar_anterior", return_value=False):
            self.assertEqual(arranque.main(["--puerto", "8799", "--sin-navegador"]), 1)


if __name__ == "__main__":
    unittest.main()
