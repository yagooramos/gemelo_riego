"""Pruebas de geometría, balance de agua y EPANET real; sin red externa."""
import copy
from io import BytesIO
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from finca import longitud, perfil, validar_proyecto
from hidraulica import calcular_red, validar_bomba, CATALOGO
from servidor import Repositorio, crear_servidor
import terreno


def ejemplo():
    return {
        "nombre":"Prueba sintética", "limite":[],
        "nodos":[
            {"id":"D01","tipo":"deposito","nombre":"Depósito", "coordenadas":[-3.7,40.4],"cota_m":650,"datum":"LOCAL"},
            {"id":"B01","tipo":"bomba","nombre":"Bomba", "coordenadas":[-3.69995,40.4],"cota_m":650,"datum":"LOCAL"},
            *[{"id":f"Z0{i+1}","tipo":"zona","nombre":f"Zona {i+1}","coordenadas":[-3.699,40.4+i*.001],"cota_m":655+i*5,"datum":"LOCAL","caudal_m3h":1,"presion_bar":2,"presion_max_bar":6} for i in range(2)]
        ],
        "tuberias":[{"id":f"T0{i+1}","desde":"B01","hasta":f"Z0{i+1}","coordenadas":[[-3.69995,40.4],[-3.6996,40.4+i*.001],[-3.699,40.4+i*.001]],"diametro_mm":32,"rugosidad_mm":.01,"perdidas_k":1} for i in range(2)],
        "escenario":{"minutos":30,"capacidad_m3":10,"agua_m3":8,"reserva_m3":1,"presupuesto_m3":10,"altura_deposito_m":2}
    }


class Geometria(unittest.TestCase):
    def test_longitud_real_y_override_sin_alterar_trazado(self):
        p=ejemplo();p["tuberias"][0]["longitud_manual_m"]=250
        valid=validar_proyecto(p)
        self.assertAlmostEqual(longitud([[0,0],[.001,0]]),111.31949,places=3)
        self.assertEqual(valid["tuberias"][0]["longitud_calculo_m"],250)
        self.assertLess(valid["tuberias"][0]["longitud_mapa_m"],100)
        self.assertNotIn("longitud_calculo_m",p["tuberias"][0])

    def test_perfil_respeta_esquinas_y_distancia_acumulada(self):
        path=[[-3.7,40.4],[-3.7,40.401],[-3.699,40.401]]
        result=perfil(path)
        self.assertAlmostEqual(result[-1]["distancia_m"],longitud(path),places=2)
        self.assertTrue(any(longitud([x["coordenadas"],path[1]])<.001 for x in result))
        self.assertTrue(all(a["distancia_m"]<b["distancia_m"] for a,b in zip(result,result[1:])))

    def test_mover_equipo_actualiza_extremo_del_tramo(self):
        p=ejemplo();p["nodos"][2]["coordenadas"]=[-3.695,40.4]
        valid=validar_proyecto(p)
        self.assertEqual(valid["tuberias"][0]["coordenadas"][-1],[-3.695,40.4])
        self.assertGreater(valid["tuberias"][0]["longitud_calculo_m"],300)

    def test_rechaza_geometria_y_numeros_invalidos(self):
        for mutation in (
            lambda p:p["nodos"][0].update(cota_m=float("nan")),
            lambda p:p["tuberias"][0].update(diametro_mm=0),
            lambda p:p["nodos"][0].update(coordenadas=[3,95]),
            lambda p:p["nodos"][1].update(id="D01"),
            lambda p:p.update(escenario=[]),
            lambda p:p["nodos"][2].update(activa="no"),
        ):
            p=ejemplo();mutation(p)
            with self.assertRaises(ValueError):validar_proyecto(p)


class Hidraulica(unittest.TestCase):
    def calcular(self,p=None,**kw):return calcular_red(p or ejemplo(),**kw)["principal"]

    def test_epanet_real_balance_y_unidades_inp(self):
        r=self.calcular()
        self.assertEqual(r["motor"],"EPANET 2.2")
        self.assertGreater(r["caudal_inicial_m3h"],2)
        self.assertTrue(r["cumple"],r["advertencias"])
        self.assertAlmostEqual(r["volumen_m3"],r["historial"][0]["deposito_m3"]-r["historial"][-1]["deposito_m3"],places=4)
        self.assertAlmostEqual(r["volumen_m3"],sum(z["volumen_m3"] for z in r["zonas"]),places=4)
        import wntr
        with tempfile.TemporaryDirectory() as tmp:
            inp=Path(tmp)/"export.inp";inp.write_text(r["inp"],encoding="utf-8")
            wn=wntr.network.WaterNetworkModel(str(inp))
        self.assertAlmostEqual(wn.get_link("T01").diameter,.032)
        self.assertAlmostEqual(wn.get_link("T01").roughness,.00001)
        self.assertAlmostEqual(wn.get_curve("CURVA").points[1][0],4/3600)

    def test_elevacion_diametro_y_distancia_cambian_punto_de_trabajo(self):
        base=self.calcular()
        p=ejemplo()
        for n in p["nodos"][2:]:n["cota_m"]+=30
        elevated=self.calcular(p)
        self.assertLess(elevated["caudal_inicial_m3h"],base["caudal_inicial_m3h"])
        self.assertGreater(elevated["altura_bomba_m"],base["altura_bomba_m"])
        self.assertLess(elevated["zonas"][0]["presion_min_bar"],base["zonas"][0]["presion_min_bar"])
        p=ejemplo()
        for t in p["tuberias"]:t["diametro_mm"]=16
        self.assertLess(self.calcular(p)["caudal_inicial_m3h"],base["caudal_inicial_m3h"])
        p=ejemplo()
        for t in p["tuberias"]:t["longitud_manual_m"]=500
        self.assertLess(self.calcular(p)["caudal_inicial_m3h"],base["caudal_inicial_m3h"])

    def test_reserva_y_presupuesto_paran_sin_consumir_de_mas(self):
        for config,floor,max_use in (({"presupuesto_m3":.1},7.9,.1),({"agua_m3":1.1},1,.1)):
            p=ejemplo();p["escenario"].update(config)
            r=self.calcular(p)
            self.assertLessEqual(r["volumen_m3"],max_use+.0001)
            self.assertAlmostEqual(r["volumen_m3"],max_use,places=3)
            self.assertGreaterEqual(min(h["deposito_m3"] for h in r["historial"]),floor-.0001)
            self.assertFalse(r["historial"][-1]["bomba_activa"])
            self.assertLess(r["energia_kwh"],.1)
            self.assertTrue(any("se detiene" in s for s in r["advertencias"]))

    def test_comparacion_rechaza_sobrepresion_y_filtra_potencia(self):
        r=calcular_red(ejemplo(),comparar=True)
        self.assertEqual(len(r["comparacion"]),3)
        self.assertFalse(r["comparacion"][2]["cumple"])
        p=ejemplo();p["escenario"]["potencia_max_kw"]=.75
        r=calcular_red(p,bomba_id="demo_075",comparar=True)
        self.assertEqual([c["bomba_id"] for c in r["comparacion"]],["demo_075"])
        with self.assertRaisesRegex(ValueError,"supera el límite"):calcular_red(p)

    def test_potencia_nominal_igual_no_implica_misma_bomba(self):
        p=ejemplo();p["bomba_personalizada"]=dict(CATALOGO[0],p2_kw=1.5)
        own=self.calcular(p,bomba_id="personalizada")
        self.assertNotEqual(own["caudal_inicial_m3h"],self.calcular()["caudal_inicial_m3h"])
        p["bomba_personalizada"]["p2_kw"]=.02
        self.assertTrue(any("potencia de eje" in s for s in self.calcular(p,bomba_id="personalizada")["advertencias"]))

    def test_mas_de_dos_zonas_y_exclusion_de_zona_inactiva(self):
        p=ejemplo();n=copy.deepcopy(p["nodos"][2]);n.update(id="Z03",coordenadas=[-3.6988,40.4004]);p["nodos"].append(n)
        t=copy.deepcopy(p["tuberias"][0]);t.update(id="T03",hasta="Z03");p["tuberias"].append(t)
        self.assertEqual(len(self.calcular(p)["zonas"]),3)
        p["nodos"][3]["activa"]=False
        self.assertEqual([z["id"] for z in self.calcular(p)["zonas"]],["Z01","Z03"])

    def test_rechaza_cotas_desconocidas_mezcladas_red_aislada_y_sin_agua(self):
        for mutation in (
            lambda p:p["nodos"][2].update(cota_m=None),
            lambda p:p["nodos"][2].update(datum="MAPTERHORN"),
            lambda p:p["tuberias"].pop(),
            lambda p:p["escenario"].update(agua_m3=1),
            lambda p:p["escenario"].update(presupuesto_m3=0),
        ):
            p=ejemplo();mutation(p)
            with self.assertRaises(ValueError):self.calcular(p)

    def test_curva_invalida_no_se_acepta(self):
        for curve in ([[[0,40],[2,45],[4,0]]], [[[0,40],[0,30],[4,0]]], [[[1,40],[2,30],[4,0]]]):
            with self.assertRaises(ValueError):validar_bomba(dict(CATALOGO[0],curva=curve[0]))


class Terreno(unittest.TestCase):
    def test_fallo_remoto_es_nulo_y_cota_cero_es_valida(self):
        with patch.object(terreno,"elevacion_ign",side_effect=OSError("sin conexión")):
            r=terreno.consultar([[-3.7,40.4]])[0]
        self.assertIsNone(r["cota_m"])
        self.assertEqual(r["estado"],"sin_dato")
        with patch.object(terreno,"elevacion_ign",return_value={"cota_m":0,"fuente":"Prueba","datum":"IGN_MDT05"}):
            self.assertEqual(terreno.consultar([[0,0]])[0]["cota_m"],0)

    def test_terrarium_decodifica_unidades_y_no_depende_zoom_visual(self):
        from PIL import Image
        b=BytesIO();Image.new("RGB",(2,2),(129,3,128)).save(b,format="PNG")
        with patch.object(terreno,"tesela",return_value=b.getvalue()) as get:
            r=terreno.elevacion_global(-3.7,40.4)
        self.assertEqual(r["cota_m"],259.5)
        self.assertEqual(get.call_args.args[0],14)

    def test_respaldo_visual_conserva_rgb_y_no_inventa_alturas(self):
        from PIL import Image
        b=BytesIO();Image.new("RGB",(256,256),(129,3,128)).save(b,format="PNG")
        with tempfile.TemporaryDirectory() as tmp, patch.object(terreno,"ROOT",Path(tmp)), patch.object(terreno,"tesela",side_effect=OSError("no disponible")), patch.object(terreno,"descargar",return_value=b.getvalue()):
            raw=terreno.tesela_visual(16,32000,24000)
            self.assertEqual(Image.open(BytesIO(raw)).getpixel((100,100)),(129,3,128))
        with tempfile.TemporaryDirectory() as tmp, patch.object(terreno,"ROOT",Path(tmp)), patch.object(terreno,"tesela",side_effect=OSError("no disponible")), patch.object(terreno,"descargar",side_effect=OSError("tampoco disponible")):
            with self.assertRaises(OSError):terreno.tesela_visual(6,29,23)

    def test_raster_crs_lat_lon_y_nodata(self):
        import numpy as np
        import rasterio
        from rasterio.transform import from_origin
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"mdt.tif"
            with rasterio.open(path,"w",driver="GTiff",height=2,width=2,count=1,dtype="int16",crs="EPSG:4326",transform=from_origin(1,3,.5,.5),nodata=-9999) as ds:
                ds.write(np.array([[100,200],[-9999,400]],dtype="int16"),1)
            with patch.object(terreno,"mdt_ign",return_value=path):
                self.assertEqual(terreno.elevacion_ign(1.25,2.75)["cota_m"],100)
                self.assertEqual(terreno.elevacion_ign(1.75,2.25)["cota_m"],400)
                with self.assertRaises(ValueError):terreno.elevacion_ign(1.25,2.25)


class GuardadoYAPI(unittest.TestCase):
    def test_catalogo_incluye_todas_las_fincas_sin_recorte_a_200(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo=Repositorio(Path(tmp)/"fincas.db")
            with repo.connect() as db:
                db.executemany("INSERT INTO fincas (id,nombre,revision,actualizado,proyecto) VALUES (?,?,?,?,?)",
                               [(str(i),f"Finca {i}",1,f"2026-11-14T00:00:00.{i:06}+00:00","{}") for i in range(205)])
            catalogo=repo.listar_fincas()
            self.assertEqual(len(catalogo),205)
            self.assertEqual({p["id"] for p in catalogo},{str(i) for i in range(205)})
            self.assertEqual(set(catalogo[0]),{"id","nombre","revision","actualizado"})

    def test_revisiones_persisten_y_no_pisan_otra_sesion(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"fincas.db";repo=Repositorio(path)
            p=repo.guardar_finca(ejemplo());p["nombre"]="Editada"
            q=repo.guardar_finca(p,1)
            self.assertEqual(q["revision"],2)
            with self.assertRaises(ValueError):repo.guardar_finca(p,1)
            self.assertEqual(Repositorio(path).leer_finca(q["id"])["nombre"],"Editada")
            with repo.connect() as db:self.assertEqual(db.execute("SELECT COUNT(*) FROM revisiones_finca").fetchone()[0],2)

    def test_api_calculo_exportacion_archivo_y_cotas_sin_dato(self):
        with tempfile.TemporaryDirectory() as tmp:
            server=crear_servidor(port=0,db_path=Path(tmp)/"test.db")
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            base=f"http://127.0.0.1:{server.server_port}"
            def post(route,data):
                return json.load(urlopen(Request(base+route,data=json.dumps(data).encode(),headers={"Content-Type":"application/json"})))
            try:
                self.assertIn(b"Mis fincas",urlopen(base+"/").read())
                self.assertIn(b"finca.js",urlopen(base+"/finca").read())
                p=post("/api/fincas",{"proyecto":ejemplo()})
                self.assertEqual(json.load(urlopen(base+"/api/fincas/"+p["id"]))["revision"],1)
                r=post("/api/finca/calcular",{"proyecto":p,"comparar":True})
                archived=json.load(urlopen(base+"/api/ejecuciones/"+r["id"]))
                self.assertEqual(archived["principal"]["inp"],r["principal"]["inp"])
                with self.assertRaises(HTTPError) as error:urlopen(base+"/api/ejecuciones/"+r["id"]+"/tags")
                self.assertEqual(error.exception.code,404)  # las «tags» del prototipo se archivaron en la 0.14
                with patch.object(terreno,"elevacion_ign",side_effect=OSError("sin dato")):
                    self.assertIsNone(post("/api/elevaciones",{"puntos":[[-3.7,40.4]]})["datos"][0]["cota_m"])
                with self.assertRaises(HTTPError) as error:post("/api/finca/calcular",{"proyecto":{"nombre":"Vacía"}})
                self.assertEqual(error.exception.code,400)
            finally:
                server.shutdown();server.server_close();thread.join()


if __name__=="__main__":unittest.main(verbosity=2)
