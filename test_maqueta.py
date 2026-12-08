"""Terreno de la maqueta, edición geográfica y persistencia del diseño 3D."""
import copy
from io import BytesIO
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.request import Request,urlopen

from finca import validar_proyecto,longitud
from hidraulica import calcular_red
from maqueta import generar,validar_maqueta,marco_local,a_local,a_geografica,muestrear,_grupo_ign,_grupo_global
from servidor import Repositorio,crear_servidor
from test_finca import ejemplo


def finca():
    p=ejemplo();p['limite']=[[-3.7003,40.3996],[-3.6983,40.3996],[-3.6983,40.4014],[-3.7003,40.4014]]
    return p


def plano(p=None,missing=False):
    with patch('maqueta.muestrear',side_effect=lambda points,provider:([None if missing else 590+i*.001 for i in range(len(points))],[])):
        return generar(p or finca())


class Malla(unittest.TestCase):
    def test_marco_ida_vuelta_y_escala_local(self):
        m=marco_local(finca()['limite'])
        for c in finca()['limite']:
            self.assertLess(longitud([c,a_geografica(*a_local(c,m),m)]),.0001)
        a,b=finca()['limite'][:2];la,lb=a_local(a,m),a_local(b,m)
        self.assertAlmostEqual(((lb[0]-la[0])**2+(lb[1]-la[1])**2)**.5/longitud([a,b]),1,delta=.004)

    def test_malla_alturas_y_metadatos_son_coherentes(self):
        m=plano();validar_maqueta(m)
        self.assertEqual(m['puntos_totales'],1089)
        self.assertEqual(m['cota_base_m'],590)
        self.assertEqual(m['cota_max_m'],591.088)
        self.assertEqual(m['estado'],'estimado')
        self.assertLess(a_geografica(m['limites_m'][0],m['limites_m'][1],m['marco'])[0],-3.7003)

    def test_sin_alturas_guarda_nulos_y_no_modifica_cotas_de_equipos(self):
        p=finca();p['nodos'][0]['cota_m']=None
        m=plano(p,missing=True);validar_maqueta(m)
        self.assertEqual(m['estado'],'plano_provisional')
        self.assertTrue(all(v is None for v in m['cotas_m']))
        self.assertIsNone(m['cota_base_m']);self.assertIsNone(p['nodos'][0]['cota_m'])

    def test_bomba_exterior_al_contorno_se_incluye_en_el_recorte(self):
        p=finca();p['nodos'][1]['coordenadas']=[-3.701,40.4]
        p['tuberias'][0]['coordenadas'].insert(1,[-3.7015,40.4001])
        m=plano(p);x,z=a_local(p['nodos'][1]['coordenadas'],m['marco'])
        self.assertTrue(m['limites_m'][0]<x<m['limites_m'][2])
        self.assertEqual(m['limite_entrada'],p['limite'])
        x,z=a_local([-3.7015,40.4001],m['marco'])
        self.assertTrue(m['limites_m'][0]<x<m['limites_m'][2])

    def test_contornos_invalidos_y_recorte_excesivo_se_rechazan(self):
        for border in [[],[[0,0],[0,1],[1,1]],[[0,0],[.001,.001],[.001,0],[0,.001]]]:
            p=finca();p['limite']=border
            with self.assertRaises(ValueError),patch('maqueta.muestrear') as sample:generar(p)
            sample.assert_not_called()

    def test_consultas_agrupadas_y_fallos_conservan_ausencias(self):
        points=[[-3.6999+i*.00001,40.4001] for i in range(50)]
        with patch('maqueta._grupo_ign',side_effect=lambda items,key:[(index,500) for index,c in items]) as get:
            values,errors=muestrear(points,'ign')
        self.assertEqual(get.call_count,1);self.assertEqual(values,[500]*50);self.assertFalse(errors)
        with patch('maqueta._grupo_ign',side_effect=OSError('fuente no disponible')):
            values,errors=muestrear(points,'ign')
        self.assertTrue(all(v is None for v in values));self.assertEqual(len(errors),1)

    def test_muestreo_raster_proyectado_y_nodata(self):
        import numpy as np
        import rasterio
        from rasterio.transform import from_origin
        from pyproj import Transformer
        tx=Transformer.from_crs('EPSG:3857','EPSG:4326',always_xy=True)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'modelo.tif'
            with rasterio.open(path,'w',driver='GTiff',height=2,width=2,count=1,dtype='int16',crs='EPSG:3857',transform=from_origin(0,200,100,100),nodata=-9999) as ds:
                ds.write(np.array([[0,10],[-9999,30]],dtype='int16'),1)
            items=[(0,list(tx.transform(50,150))),(1,list(tx.transform(50,50))),(2,list(tx.transform(150,50)))]
            with patch('terreno.mdt_ign',return_value=path):r=_grupo_ign(items,(0,0))
        self.assertEqual(r,[(0,0),(1,None),(2,30)])

    def test_fuente_global_usa_terrarium_sin_respaldo_visual(self):
        from PIL import Image
        from maqueta import _tesela_punto
        b=BytesIO();Image.new('RGB',(2,2),(129,3,128)).save(b,format='PNG')
        c=[-3.7,40.4];key=_tesela_punto(c)[:2]
        with patch('terreno.tesela',return_value=b.getvalue()) as get:
            self.assertEqual(_grupo_global([(0,c)],key),[(0,259.5)])
        self.assertEqual(get.call_args.args[0],14)


class Proyecto(unittest.TestCase):
    def test_formas_de_cultivo_se_conservan_y_etiquetas_invalidas_se_rechazan(self):
        p=finca();m=marco_local(p['limite'])
        p['nodos'][2].update(forma='cuadrado',poligono=[a_geografica(x,z,m) for x,z in [(-10,-10),(10,-10),(10,10),(-10,10)]])
        with tempfile.TemporaryDirectory() as tmp:
            repo=Repositorio(Path(tmp)/'finca.db');saved=repo.guardar_finca(p)
            self.assertEqual(repo.leer_finca(saved['id'])['nodos'][2]['forma'],'cuadrado')
            self.assertEqual(repo.leer_finca(saved['id'])['nodos'][2]['poligono'],p['nodos'][2]['poligono'])
        p['nodos'][2]['forma']='triangulo'
        with self.assertRaises(ValueError):validar_proyecto(p)

    def test_diseno_y_terreno_se_reabren_identicos(self):
        p=finca();p['maqueta']=plano(p)
        p['nodos'][2].update(cultivo='frutal',separacion_filas_m=6,separacion_plantas_m=4,orientacion_grados=35)
        with tempfile.TemporaryDirectory() as tmp:
            repo=Repositorio(Path(tmp)/'finca.db');saved=repo.guardar_finca(p);loaded=repo.leer_finca(saved['id'])
        self.assertEqual(loaded['maqueta'],p['maqueta']);self.assertEqual(loaded['nodos'][2]['cultivo'],'frutal')

    def test_modelos_manipulados_y_cultivos_invalidos_se_rechazan(self):
        p=finca();p['maqueta']=plano(p)
        for mutate in [lambda p:p['maqueta']['cotas_m'].pop(),lambda p:p['maqueta'].update(cota_base_m=0),lambda p:p['maqueta'].update(estado='plano_provisional'),lambda p:p['maqueta']['marco'].update(x0=0),lambda p:p['nodos'][2].update(cultivo='inexistente'),lambda p:p['nodos'][2].update(separacion_filas_m=0)]:
            q=copy.deepcopy(p);mutate(q)
            with self.assertRaises(ValueError):validar_proyecto(q)

    def test_maqueta_y_cultivo_visual_no_alteran_el_calculo_hidraulico(self):
        p=finca();before=calcular_red(p)['principal'];p['maqueta']=plano(p)
        p['nodos'][2].update(cultivo='vinedo',separacion_filas_m=3,separacion_plantas_m=1.5)
        after=calcular_red(p)['principal']
        for key in ['caudal_inicial_m3h','altura_bomba_m','volumen_m3','energia_kwh']:self.assertEqual(before[key],after[key])

    def test_api_genera_modelo_y_admite_su_guardado(self):
        with tempfile.TemporaryDirectory() as tmp:
            s=crear_servidor(port=0,db_path=Path(tmp)/'test.db');threading.Thread(target=s.serve_forever,daemon=True).start()
            def post(route,data):return json.load(urlopen(Request(f'http://127.0.0.1:{s.server_port}'+route,data=json.dumps(data).encode(),headers={'Content-Type':'application/json'})))
            try:
                p=finca()
                with patch('maqueta.muestrear',side_effect=lambda points,provider:([590]*len(points),[])):
                    m=post('/api/finca/maqueta',{'proyecto':p})
                p['maqueta']=m;r=post('/api/fincas',{'proyecto':p});self.assertEqual(r['maqueta']['cota_base_m'],590)
            finally:s.shutdown();s.server_close()


class GeometriaNavegador(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'),'Node no está disponible')
    def test_rectangulos_girados_y_cuadrados_conservan_medidas_en_cualquier_sentido(self):
        js=r'''
const g=require('./geometria_finca.js'),a=require('node:assert/strict');
for(const angle of [0,27,90,179,270])for(const end of [[25,10],[-25,10],[-25,-10],[25,-10]]){
 const p=g.rectangleFromDrag([0,0],end,{angle,snap:1}),i=g.rectangleInfo(p);
 a.ok(g.simple(p));a.ok(i);a.ok(Math.abs(g.area(p)-i.width*i.depth)<1e-6);
 a.ok(Math.abs(i.width-Math.round(i.width))<1e-6);
 const square=g.rectangleFromDrag([0,0],end,{angle,square:true,snap:1}),s=g.rectangleInfo(square);
 a.ok(s.square);a.ok(Math.abs(s.width-s.depth)<1e-6);
}
a.equal(g.rectangleFromDrag([1,1],[1.1,1.1]),null);
a.equal(g.rectangle([0,0],-2,3),null);a.equal(g.rectangle([0,0],NaN,3),null);
'''
        r=subprocess.run(['node','-e',js],cwd=Path(__file__).parent,text=True,capture_output=True)
        self.assertEqual(r.returncode,0,r.stderr)

    @unittest.skipUnless(shutil.which('node'),'Node no está disponible')
    def test_redimensionar_mantiene_angulos_y_la_esquina_opuesta(self):
        js=r'''
const g=require('./geometria_finca.js'),a=require('node:assert/strict');
for(const angle of [0,37,135])for(let corner=0;corner<4;corner++){
 const p=g.rectangle([30,-12],20,20,angle),opposite=p[(corner+2)%4],moved=[p[corner][0]+5,p[corner][1]+3];
 for(const square of [false,true]){
  const next=g.resizeRectangle(p,corner,moved,square),i=g.rectangleInfo(next);
  a.ok(i&&g.simple(next));a.ok(next.some(c=>Math.hypot(c[0]-opposite[0],c[1]-opposite[1])<1e-6));
  if(square)a.ok(i.square);
 }
}
const f=g.frame([[-3.7,40.4],[-3.69,40.41]]),p=g.rectangle([0,0],40,24,37);
const roundtrip=p.map(c=>g.local(g.geografica(...c,f),f));a.ok(g.rectangleInfo(roundtrip));
a.equal(g.rectangleInfo([[0,0],[5,0],[4,3],[0,3]]),null);
'''
        r=subprocess.run(['node','-e',js],cwd=Path(__file__).parent,text=True,capture_output=True)
        self.assertEqual(r.returncode,0,r.stderr)

    @unittest.skipUnless(shutil.which('node'),'Node no está disponible')
    def test_concavidad_filas_rotadas_limites_y_altura_interpolada(self):
        js=r'''
const g=require('./geometria_finca.js'),a=require('node:assert/strict');
const outer=[[0,0],[10,0],[10,10],[7,10],[7,3],[3,3],[3,10],[0,10]];
a.equal(g.simple(outer),true);a.equal(g.contains([0,5],outer),true);
a.equal(g.within([[1,7],[9,7],[9,9],[1,9]],outer),false);
a.equal(g.within([[.5,.5],[2,.5],[2,2],[.5,2]],outer),true);
a.equal(g.simple([[0,0],[10,10],[10,0],[0,10]]),false);
for(const angle of [0,35,90]){const p=g.planting(outer,.3,.2,angle,100);a.ok(p.points.length<=100&&p.points.length>0);a.ok(p.points.every(c=>g.contains(c,outer)))}
const m={n:2,limites_m:[0,0,10,10],estado:'estimado',cota_base_m:100,cotas_m:[100,110,120,130]};
a.equal(g.height(5,5,m),15);a.equal(g.height(-1,5,m),null);
const f=g.frame([[-3.7,40.4],[-3.69,40.41]]),c=[-3.698,40.405],r=g.geografica(...g.local(c,f),f);
a.ok(Math.abs(r[0]-c[0])<1e-10&&Math.abs(r[1]-c[1])<1e-10);
console.log('geometria correcta');'''
        result=subprocess.run(['node','-e',js],cwd=Path(__file__).parent,text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)



class EstructuraMaqueta(unittest.TestCase):
    """Maqueta digital (0.19): árbol activo → sistema → equipo → componente, con marcas únicas y vínculo con los tags."""

    def test_arbol_con_marcas_unicas_y_cada_tag_en_un_elemento(self):
        import estructura_finca, lecturas
        from demo_finca import plantilla_local
        from hidraulica import CATALOGO
        p = plantilla_local('frutales'); p['id'] = 'f1'; p['revision'] = 3
        zona = next(n for n in p['nodos'] if n['tipo'] == 'zona')
        zona['agronomia'] = dict(zona.get('agronomia') or {}, calibrada='2026-12-08', factor_et0=0.86, sesgo_sonda=1.0)
        a = estructura_finca.estructura(p, equipos=[{'id': 'e1', 'nombre': 'Registrador', 'simulado': False,
                                                     'creado': '2026-12-08T10:00', 'lecturas_ts': '2026-12-08T11:00'}], catalogo_bombas=CATALOGO)
        todos = list(estructura_finca.elementos(a))
        marcas = [e['id'] for e in todos]
        self.assertEqual(len(marcas), len(set(marcas)))
        self.assertEqual([h['id'] for h in a['raiz']['hijos']], ['FINCA.AGUA', 'FINCA.RED', 'FINCA.RIEGO', 'FINCA.MET', 'FINCA.CAMPO'])
        # Cada nodo y tubería del diseño es un equipo de la maqueta, con el id que lleva su nodo en el .glb.
        ids = {e['id'] for e in todos if e['nivel'] == 'equipo'}
        self.assertTrue({n['id'] for n in p['nodos']} | {t['id'] for t in p['tuberias']} <= ids)
        # Cada tag del catálogo cuelga de un único componente y empieza por la marca de su equipo.
        colgados = [t for e in todos for t in e['tags']]
        self.assertEqual(sorted(colgados), sorted(t['tag'] for t in lecturas.catalogo([(n['id'], n['nombre']) for n in p['nodos'] if n['tipo'] == 'zona'])))
        for e in todos:
            for t in e['tags']:
                self.assertTrue(e['id'].startswith(t.split('.')[0]), (e['id'], t))
        z = next(e for e in todos if e['id'] == zona['id'])
        self.assertEqual(z['configuracion']['estado'], 'as-built')
        self.assertEqual(z['configuracion']['parametros_ajustados'], {'factor_et0': 0.86, 'sesgo_sonda': 1.0})
        self.assertEqual(next(e for e in todos if e['id'] == zona['id'] + '.SH')['configuracion']['numero_serie'], 'TBD')
        self.assertEqual(next(e for e in todos if e['id'] == 'EQ.e1')['configuracion']['estado'], 'as-built')

    def test_ruta_de_la_maqueta(self):
        from demo_finca import plantilla_local
        with tempfile.TemporaryDirectory() as tmp:
            server = crear_servidor(port=0, db_path=Path(tmp) / 'm.db')
            threading.Thread(target=server.serve_forever, daemon=True).start()
            base = f'http://127.0.0.1:{server.server_port}'
            try:
                req = Request(base + '/api/fincas', data=json.dumps({'proyecto': plantilla_local('huerto')}).encode(),
                              headers={'Content-Type': 'application/json'}, method='POST')
                fid = json.loads(urlopen(req).read())['id']
                a = json.loads(urlopen(base + f'/api/fincas/{fid}/maqueta').read())
                self.assertEqual(a['raiz']['id'], 'FINCA')
                self.assertEqual(a['raiz']['atributos']['id_finca'], fid)
                with self.assertRaises(Exception):
                    urlopen(base + '/api/fincas/nadie/maqueta')
            finally:
                server.shutdown(); server.server_close()


if __name__=='__main__':unittest.main(verbosity=2)
