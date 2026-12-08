"""Importación de posiciones y redirecciones, con red externa simulada."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError,URLError
from urllib.request import Request,urlopen

from localizacion import localizar,_redireccion,EnlaceNoDisponible
from servidor import crear_servidor

POINT="https://www.google.com/maps/place/Finca/@42.4,-8.6,14z/data=!8m2!3d42.43!4d-8.64"


class Interpretacion(unittest.TestCase):
    def test_coordenadas_y_cero_reales_sin_consultar_red(self):
        with patch("localizacion._redireccion") as network:
            for text in ["42.43, -8.64","42.43 -8.64","42.43; -8.64"]:
                self.assertEqual(localizar(text)["coordenadas"],[-8.64,42.43])
            self.assertEqual(localizar("0, 0")["coordenadas"],[0,0])
        network.assert_not_called()

    def test_punto_elegido_tiene_prioridad_sobre_la_camara(self):
        for url in [POINT,POINT+"?entry=ttu",POINT.replace("!","%21")]:
            r=localizar(url)
            self.assertEqual(r["coordenadas"],[-8.64,42.43])
            self.assertEqual(r["tipo"],"punto_google")

    def test_centro_compartido_se_identifica_y_zoom_se_acota(self):
        r=localizar("https://www.google.es/maps/@42.43,-8.64,15z")
        self.assertEqual(r["tipo"],"centro_google")
        self.assertEqual(r["zoom"],15)
        self.assertEqual(localizar("https://www.google.com/maps?center=42.43,-8.64&zoom=100")["zoom"],18)
        self.assertEqual(localizar("https://www.google.com/maps?ll=42.43,-8.64&zoom=NaN")["zoom"],17)

    def test_parametros_oficiales_y_enlaces_sin_esquema(self):
        for url in ["https://www.google.com/maps/search/?api=1&query=42.43%2C-8.64",
                    "https://maps.google.com/?q=42.43,+-8.64",
                    "www.google.es/maps?q=loc:42.43,-8.64",
                    "http://maps.google.com/?q=42.43,-8.64"]:
            self.assertEqual(localizar(url)["coordenadas"],[-8.64,42.43])

    def test_coordenadas_en_ruta_de_busqueda_y_en_parametro_data(self):
        for url in ["https://www.google.com/maps/search/42.43,+-8.64?entry=tts",
                    "https://www.google.com/maps/place/42.43%2C-8.64/",
                    "https://www.google.com/maps?data=!3d42.43!4d-8.64"]:
            self.assertEqual(localizar(url)["coordenadas"],[-8.64,42.43])

    def test_rechaza_destinos_ajenos_sin_hacer_peticiones(self):
        invalid=["https://127.0.0.1/maps/@42,-8,17z","https://google.com.example.org/maps/@42,-8,17z",
                 "https://www.google.com@127.0.0.1/maps/@42,-8,17z",
                 "https://usuario:clave@maps.app.goo.gl/abc","https://maps.app.goo.gl:8443/abc",
                 "file:///C:/Users/usuario","javascript:alert(1)","https://goo.gl/ajeno",
                 "https://www.google.com/search?q=42,-8"]
        with patch("localizacion._redireccion") as network:
            for url in invalid:
                with self.subTest(url=url),self.assertRaises(ValueError):localizar(url)
        network.assert_not_called()

    def test_entradas_invalidas_y_ausencia_de_punto_no_inventan_ubicacion(self):
        for text in [None,{},"","a"*8193,"Finca de ensayo","91,0","42,181",
                     "https://www.google.com/maps/search/?api=1&query=Vigo",
                     "https://www.google.com/maps/dir/Vigo/Madrid/@42,-8,14z"]:
            with self.subTest(text=str(text)[:90]),self.assertRaises(ValueError):localizar(text)

    def test_cadena_corta_trae_coordenadas_y_se_detiene_antes_de_la_pagina(self):
        with patch("localizacion._redireccion",side_effect=[(302,"https://maps.app.goo.gl/segundo"),(301,POINT)]) as network:
            r=localizar("https://goo.gl/maps/primero")
        self.assertTrue(r["enlace_corto"])
        self.assertEqual(r["coordenadas"],[-8.64,42.43])
        self.assertEqual(network.call_count,2)
        self.assertTrue(all(call.args[0].startswith(("https://goo.gl/maps/","https://maps.app.goo.gl/")) for call in network.call_args_list))

    def test_redireccion_a_otro_destino_se_rechaza_antes_de_consultarlo(self):
        for target in ["http://127.0.0.1/api/estado","https://example.com/?lat=42&lon=-8"]:
            with patch("localizacion._redireccion",return_value=(302,target)) as network:
                with self.assertRaises(ValueError):localizar("https://maps.app.goo.gl/ensayo")
                self.assertEqual(network.call_count,1)
        with patch("localizacion._redireccion",return_value=(302,"https://maps.app.goo.gl/ensayo")) as network:
            with self.assertRaisesRegex(ValueError,"bucle"):localizar("https://maps.app.goo.gl/ensayo")
            self.assertEqual(network.call_count,1)

    def test_enlace_caducado_sin_redireccion_y_demasiados_saltos(self):
        for response in [(404,None),(200,None),(302,None),(429,None)]:
            with patch("localizacion._redireccion",return_value=response),self.assertRaises(EnlaceNoDisponible):
                localizar("https://maps.app.goo.gl/ensayo")
        with patch("localizacion._redireccion",side_effect=[(302,f"https://maps.app.goo.gl/n{i}") for i in range(6)]) as network:
            with self.assertRaisesRegex(ValueError,"demasiadas"):localizar("https://maps.app.goo.gl/inicio")
            self.assertEqual(network.call_count,5)

    def test_error_de_conexion_tiene_mensaje_usable(self):
        with patch("localizacion.build_opener") as build:
            build.return_value.open.side_effect=URLError("sin conexión")
            with self.assertRaisesRegex(EnlaceNoDisponible,"coordenadas"):_redireccion("https://maps.app.goo.gl/ensayo",1)


class API(unittest.TestCase):
    def test_localizar_sin_modificar_fincas_y_errores_visibles(self):
        with tempfile.TemporaryDirectory() as tmp:
            server=crear_servidor(port=0,db_path=Path(tmp)/"test.db")
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            base=f"http://127.0.0.1:{server.server_port}"
            def post(value):
                return json.load(urlopen(Request(base+"/api/localizar",data=json.dumps({"entrada":value}).encode(),headers={"Content-Type":"application/json"})))
            try:
                self.assertEqual(post(POINT)["coordenadas"],[-8.64,42.43])
                with patch("localizacion._redireccion",return_value=(302,POINT)):
                    self.assertTrue(post("https://maps.app.goo.gl/ensayo")["enlace_corto"])
                with self.assertRaises(HTTPError) as error:post("https://example.com")
                self.assertEqual(error.exception.code,400)
                with patch("localizacion._redireccion",return_value=(404,None)):
                    with self.assertRaises(HTTPError) as error:post("https://maps.app.goo.gl/caducado")
                    self.assertEqual(error.exception.code,502)
                self.assertEqual(json.load(urlopen(base+"/api/fincas"))["datos"],[])
            finally:server.shutdown();server.server_close();thread.join()


if __name__=="__main__":unittest.main(verbosity=2)
