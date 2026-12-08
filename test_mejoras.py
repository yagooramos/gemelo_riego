"""Regresiones de edición, conservación de agua y adquisición sin red externa."""
from copy import deepcopy
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from finca import validar_proyecto
from riego_finca import MotorEnsayo, ejecutar, preparar
from servidor import Repositorio, crear_servidor
from test_finca import ejemplo


def diseno():
    p=ejemplo();p['id']='finca-prueba'
    for n in p['nodos']:
        if n['tipo']=='zona':
            x,y=n['coordenadas'];n['poligono']=[[x-.00005,y-.00005],[x+.00005,y-.00005],[x+.00005,y+.00005],[x-.00005,y+.00005]]
    return p


def setUpModule():
    # Las pruebas no consultan Open-Meteo: sin red, el laboratorio usa la ET0 de referencia.
    import clima
    global _SIN_RED
    _SIN_RED=patch.object(clima,'prevision',side_effect=clima.ClimaNoDisponible('sin red en las pruebas'));_SIN_RED.start()


def tearDownModule():
    _SIN_RED.stop()


class Ensayo(unittest.TestCase):
    def test_ejemplo_de_entrega_funciona_sin_cotas_externas(self):
        from demo_finca import ejemplo_sintetico
        from hidraulica import calcular_red
        with patch('terreno.descargar', side_effect=AssertionError('El ejemplo no debe usar Internet')):
            proyecto = ejemplo_sintetico()
            red = calcular_red(proyecto, 'demo_150', comparar=True)
            ensayo = ejecutar(proyecto, 'demo_150', {'minutos': 30})
        self.assertNotIn('id', proyecto)
        self.assertEqual(proyecto['maqueta']['proveedor'], 'sintetico')
        self.assertGreater(proyecto['maqueta']['cota_max_m'], proyecto['maqueta']['cota_min_m'])
        self.assertEqual(len(red['principal']['zonas']), 2)
        self.assertGreater(red['principal']['volumen_m3'], 0)
        self.assertTrue(all(s['habilitado'] for s in ensayo['sectores']))
        self.assertGreater(ensayo['modos']['horario']['resumen']['agua_m3'], 0)  # por humedad solo riega si el suelo baja del umbral FAO-56

    def test_fallo_del_sensor_para_el_control_por_humedad_pero_no_el_temporizador(self):
        r = ejecutar(diseno(), 'demo_150', {
            'minutos': 18, 'corte_inicio_min': 4, 'corte_duracion_min': 7, 'ruido_pp': 0,
        })
        for mode, data in r['modos'].items():
            rows = data['historial']
            self.assertEqual([row['minuto'] for row in rows if row['calidad'] == 1], list(range(4, 11)))
            for row in rows[4:11]:
                self.assertTrue(all(z['humedad_pct'] is None for z in row['zonas'].values()))
            self.assertTrue(all(z['humedad_pct'] is not None for z in rows[11]['zonas'].values()))
            self.assertAlmostEqual(data['resumen']['error_balance_deposito_m3'], 0, places=10)
        sensor = r['modos']['inteligente']['historial']
        self.assertTrue(all(row['riego_m3'] == 0 for row in sensor[4:12]))  # sin lectura no empieza ningún riego
        reloj = r['modos']['horario']['historial']
        self.assertGreater(sum(row['riego_m3'] for row in reloj[4:11]), 0)  # el temporizador no mira el sensor
        for inicio, duracion in ((0, 1), (12, 2), (1.5, 2)):
            with self.assertRaises(ValueError):
                preparar(diseno(), 'demo_150', {'minutos': 12, 'corte_inicio_min': inicio, 'corte_duracion_min': duracion})

    def test_balance_deposito_suelo_y_turnos_con_epanet_real(self):
        r=ejecutar(diseno(),'demo_150',{'minutos':120,'ruido_pp':0})
        self.assertEqual(len(r['sectores']),2)
        for mode,data in r['modos'].items():
            summary=data['resumen']
            self.assertAlmostEqual(summary['error_balance_deposito_m3'],0,places=10)
            self.assertAlmostEqual(summary['error_balance_suelo_m3'],0,places=10)
            self.assertLessEqual(summary['agua_m3'],7+1e-9)
            self.assertEqual(len(data['historial']),121)
            self.assertTrue(all(row['riego_m3']>=0 for row in data['historial']))
            self.assertTrue(all(row['zona_activa'] is None or isinstance(row['zona_activa'],str) for row in data['historial']))
            if mode=='inteligente':
                for sector in r['sectores']:
                    pulses=[row['minuto'] for row in data['historial'] if row['zona_activa']==sector['id']]
                    self.assertTrue(all(b-a>=6 for a,b in zip(pulses,pulses[1:])))

    def test_escasez_reserva_y_presupuesto_no_se_exceden(self):
        p,cfg,sectors=preparar(diseno(),'demo_150',{'minutos':480,'ruido_pp':0,'estado_inicial':'umbral'})
        p['escenario'].update(agua_m3=1.15,reserva_m3=1,presupuesto_m3=.06)
        m=MotorEnsayo(p,cfg,sectors)
        while m.step():pass
        for data in m.result()['modos'].values():
            self.assertLessEqual(data['resumen']['agua_m3'],.060000001)
            self.assertGreaterEqual(data['resumen']['deposito_final_m3'],1.089999999)

    def test_sin_senal_no_se_inventan_medidas_y_al_volver_se_riega(self):
        r = ejecutar(diseno(), 'demo_150', {'minutos': 12, 'estado_inicial': 'umbral', 'corte_inicio_min': 1, 'corte_duracion_min': 5})
        sensor = r['modos']['inteligente']['historial']
        self.assertTrue(all(row['calidad'] == 1 and all(z['humedad_pct'] is None and z['referencia_pct'] is not None for z in row['zonas'].values())
                            for row in sensor[1:6]))
        self.assertTrue(all(row['riego_m3'] == 0 for row in sensor[1:7]))
        self.assertGreater(r['modos']['inteligente']['resumen']['agua_m3'], 0)

    def test_semilla_reproduce_historial_y_no_modifica_el_diseno(self):
        p=diseno();before=deepcopy(p)
        prepared=preparar(p,'demo_150',{'minutos':15})
        a=MotorEnsayo(*prepared);b=MotorEnsayo(*prepared)
        while a.step():b.step()
        for mode in a.modes:
            ra=a.result()['modos'][mode]['historial'];rb=b.result()['modos'][mode]['historial']
            for row in ra+rb:row.pop('ts')
            self.assertEqual(ra,rb)
        self.assertEqual(p,before)

    def test_limites_y_superficie_rechazados_antes_de_resolver(self):
        for options in ({'umbral':40,'objetivo':30},{'capacidad_mm':10},{'estado_inicial':'lleno'},{'hora_inicio':24},{'minutos':1.5},{'ruido_pp':float('nan')},{'campo_inventado':1}):
            with self.assertRaises(ValueError):preparar(diseno(),'demo_150',options)
        p=diseno();p['nodos'][2]['poligono']=[]
        with self.assertRaises(ValueError):preparar(p,'demo_150')
        p=diseno();z=deepcopy(p['nodos'][2]);z['id']='Z03';p['nodos'].append(z)
        with self.assertRaises(ValueError):preparar(p,'demo_150')

    def test_suelo_y_umbrales_salen_de_fao56_segun_cultivo_y_suelo(self):
        import balance_hidrico as bh
        p=diseno()
        zonas=[n for n in p['nodos'] if n['tipo']=='zona']
        zonas[0]['agronomia']={'cultivo':'tomate','suelo':'arcilloso','zr':0.8}
        zonas[1]['agronomia']={'cultivo':'fresa','suelo':'arenoso'}
        _,cfg,sectors=preparar(p,'demo_150',{'minutos':30,'estado_inicial':'umbral'})
        a,b=sectors
        self.assertEqual((a['cultivo'],a['suelo'],b['cultivo'],b['suelo']),('tomate','arcilloso','fresa','arenoso'))
        self.assertAlmostEqual(a['taw_mm'],1000*(.36-.22)*.8,places=1)
        self.assertAlmostEqual(b['taw_mm'],1000*(.12-.045)*bh.CULTIVOS['fresa']['zr'],places=1)
        for s in sectors:
            self.assertAlmostEqual(s['capacidad_m3'],s['area_riego_m2']*s['taw_mm']/1000)
            self.assertEqual(s['area_riego_m2'],s['superficie_m2'])  # sin superficie mojada: toda la zona
            self.assertLess(s['theta_wp'],s['critico_pct']);self.assertLess(s['critico_pct'],s['umbral_pct'])
            self.assertLess(s['umbral_pct'],s['objetivo_pct']);self.assertLess(s['objetivo_pct'],s['theta_fc'])
            self.assertTrue(0.1<=s['p']<=0.8)
        self.assertGreater(a['taw_mm'],b['taw_mm'])
        self.assertEqual(cfg['clima']['origen'],'manual')  # sin clima: ET0 de referencia
        self.assertIn('Open-Meteo no está disponible',cfg['clima']['nota'])
        self.assertAlmostEqual(cfg['clima']['ubicacion']['lat'],sum(n['coordenadas'][1] for n in p['nodos'])/len(p['nodos']),places=5)

    def test_consumo_lluvia_y_drenaje_cierran_el_balance_con_clima_real(self):
        import clima
        from datetime import date,datetime,timedelta
        hoy=date.today();t0=datetime.combine(hoy-timedelta(days=14),datetime.min.time())
        horas=[{'ts':(t0+timedelta(hours=i)).strftime('%Y-%m-%dT%H:%M'),'et0_mm':.5 if 7<=(t0+timedelta(hours=i)).hour<19 else 0.,
                'lluvia_mm':30. if (t0+timedelta(hours=i)).date()==hoy and (t0+timedelta(hours=i)).hour==11 else 0.,
                'hr_pct':50.,'viento_kmh':8.,'temp_c':25.,'prevision':(t0+timedelta(hours=i)).date()>hoy} for i in range(24*21)]
        p=diseno();p['ubicacion']={'lat':40.35,'lon':18.08,'lugar':'Prueba'}
        with patch.object(clima,'prevision',return_value={'horas':horas,'origen':'open-meteo','atribucion':clima.ATRIBUCION}) as prev:
            r=ejecutar(p,'demo_150',{'minutos':180,'ruido_pp':0,'hora_inicio':10})
        prev.assert_called_once()
        self.assertEqual(r['configuracion']['clima']['origen'],'open-meteo');self.assertIsNone(r['configuracion']['clima']['nota'])
        self.assertEqual(r['inicio_reloj_simulado'],hoy.isoformat()+'T10:00')
        for data in r['modos'].values():
            res=data['resumen']
            self.assertAlmostEqual(res['error_balance_suelo_m3'],0,places=9)
            area=sum(s['superficie_m2'] for s in r['sectores'])
            self.assertAlmostEqual(res['lluvia_m3'],area*30/1000,places=6)  # 30 mm en la hora 11
            self.assertGreater(res['etc_m3'],0);self.assertGreater(res['drenaje_m3'],0)  # la lluvia supera la capacidad de campo
            self.assertEqual(data['historial'][90]['lluvia_mm_h'],30.)

    def test_caudal_y_presion_bajan_con_el_deposito_y_bloquean_si_no_llegan(self):
        from riego_finca import interpolar
        _,_,sectors=preparar(diseno(),'demo_150',{'minutos':240})
        for s in sectors:
            curva=s['curva'];self.assertGreater(len(curva),10)
            self.assertEqual(curva,sorted(curva))
            self.assertLessEqual(s['caudal_final_m3h'],s['caudal_m3h']+1e-9)
            self.assertLessEqual(s['presion_final_bar'],s['presion_bar']+1e-9)
            mid=(curva[0][0]+curva[-1][0])/2;q=interpolar(curva,mid)[0]
            self.assertTrue(curva[0][1]-1e-9<=q<=curva[-1][1]+1e-9)
        p,cfg,sectors=preparar(diseno(),'demo_150',{'minutos':20,'estado_inicial':'umbral','ruido_pp':0})
        for s in sectors:s['presion_requerida_bar']=s['presion_bar']+1
        m=MotorEnsayo(p,cfg,sectors)
        while m.step():pass
        data=m.result()['modos']['inteligente']
        self.assertEqual(data['resumen']['agua_m3'],0)
        self.assertIn('Presión insuficiente',data['historial'][1]['motivo'])

    def test_se_eligen_las_zonas_del_ensayo_hasta_doce(self):
        p=diseno();z=deepcopy(next(n for n in p['nodos'] if n['tipo']=='zona'));z['id']='Z03';p['nodos'].append(z)
        t=deepcopy(next(t for t in p['tuberias'] if t['hasta']=='Z01'));t.update(id='T_Z03',hasta='Z03');p['tuberias'].append(t)
        _,_,todas=preparar(p,'demo_150',{'minutos':5})  # sin elegir: todas las activas (ya no hay límite de dos)
        self.assertEqual([s['id'] for s in todas],['Z01','Z02','Z03'])
        r=ejecutar(p,'demo_150',{'minutos':60,'ruido_pp':0,'estado_inicial':'umbral'})
        for data in r['modos'].values():
            self.assertAlmostEqual(data['resumen']['error_balance_suelo_m3'],0,places=9)
        horario={row['zona_activa'] for row in r['modos']['horario']['historial'] if row['zona_activa']}
        self.assertEqual(horario,{'Z01','Z02','Z03'})  # 5 minutos por zona en cada hora
        q,cfg,sectors=preparar(p,'demo_150',{'minutos':5,'zonas':['Z02']})  # Z01 y Z03 no intervienen
        self.assertEqual([s['id'] for s in sectors],['Z02']);self.assertEqual(cfg['zonas'],['Z02'])
        self.assertEqual([n['id'] for n in q['nodos'] if n['tipo']=='zona' and n['activa']],['Z02'])
        q=deepcopy(p)
        for k in range(4,14):
            z=deepcopy(next(n for n in q['nodos'] if n['id']=='Z03'));z['id']=f'Z{k:02d}';q['nodos'].append(z)
            t=deepcopy(next(t for t in q['tuberias'] if t['hasta']=='Z03'));t.update(id=f'T_Z{k:02d}',hasta=z['id']);q['tuberias'].append(t)
        with self.assertRaisesRegex(ValueError,'hasta 12'):preparar(q,'demo_150')  # 13 zonas activas
        for zonas in (['Z02','Z02'],['NO'],'Z02',[2]):
            with self.assertRaises(ValueError):preparar(p,'demo_150',{'zonas':zonas})

    def test_temporizador_drena_lo_que_sobra_y_hay_conclusion(self):
        p = diseno()
        r = ejecutar(p, 'demo_150', {'minutos': 120, 'ruido_pp': 0, 'corte_inicio_min': 1, 'corte_duracion_min': 120})
        h, s = r['modos']['horario']['resumen'], r['modos']['inteligente']['resumen']
        self.assertEqual(s['agua_m3'], 0)  # sin sensor, el control por humedad no riega
        self.assertGreater(h['agua_m3'], 0)
        self.assertAlmostEqual(h['error_balance_suelo_m3'], 0, places=9)
        self.assertIsInstance(r['conclusion'], str)
        self.assertIn('temporizador', r['conclusion'])
        # Minutos por turno: con 30 min caben dos zonas por hora; con tres zonas no.
        _, cfg, _ = preparar(p, 'demo_150', {'minutos': 60, 'minutos_turno': 30})
        self.assertEqual(cfg['minutos_turno'], 30)
        z = deepcopy(next(n for n in p['nodos'] if n['tipo'] == 'zona')); z['id'] = 'Z03'; p['nodos'].append(z)
        t = deepcopy(next(t for t in p['tuberias'] if t['hasta'] == 'Z01')); t.update(id='T_Z03', hasta='Z03'); p['tuberias'].append(t)
        with self.assertRaisesRegex(ValueError, 'caben hasta 2 zonas'):
            preparar(p, 'demo_150', {'minutos': 60, 'minutos_turno': 30})
        for turno in (0, 61, 2.5):
            with self.assertRaises(ValueError):
                preparar(diseno(), 'demo_150', {'minutos_turno': turno})


class Recuperacion(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'),'Node no está instalado')
    def test_guardado_y_edicion_en_dom_minimo(self):
        run=subprocess.run(['node','comprobaciones/test_editor_estado.cjs'],cwd=Path(__file__).parent,capture_output=True,text=True,check=False)
        self.assertEqual(run.returncode,0,run.stderr)

    def test_historial_filtrado_y_revision_anterior_inmutable(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo=Repositorio(Path(tmp)/'test.db');p=repo.guardar_finca(diseno());old=deepcopy(p)
            p['nombre']='Modificada';p=repo.guardar_finca(p,p['revision'])
            self.assertEqual(repo.leer_revision(p['id'],1),old)
            restored=repo.leer_revision(p['id'],1);restored['revision']=p['revision'];saved=repo.guardar_finca(restored,p['revision'])
            self.assertEqual(saved['revision'],3);self.assertEqual(saved['nombre'],old['nombre'])
            repo.guardar('uno',{'proyecto':p},{'principal':{}})
            repo.guardar('otro',{'proyecto':{'id':'otra-finca'}},{'principal':{}})
            self.assertEqual([r['id'] for r in repo.historial_finca(p['id'])],['uno'])

    def test_visor_solo_usa_constructores_del_three_incluido(self):
        import re
        raiz=Path(__file__).parent
        bundle=(raiz/'vendor'/'three-bundle-r182.js').read_text(encoding='utf-8')
        exportados=set(re.findall(r'([A-Za-z0-9_]+):\(\)=>',re.search(r'pd\(Z_,\{(.*?)\}\)',bundle).group(1)))
        for nombre in ('visor_finca_3d.js','visor_entorno.js','miniaturas_3d.js'):
            usados=set(re.findall(r'new T\.([A-Za-z][A-Za-z0-9_]*)',(raiz/nombre).read_text(encoding='utf-8')))
            self.assertTrue(usados)
            self.assertEqual(usados-exportados,set(),nombre)

    @unittest.skipUnless(shutil.which('node'),'Node no está instalado')
    def test_reglas_interfaz_fingerprint_borrador_y_almacenamiento(self):
        script=r"""
const assert=require('node:assert/strict'),C=require('./finca_core.js');
const fs=require('node:fs'),vm=require('node:vm'),context={console};
vm.runInNewContext(fs.readFileSync('vendor/three-bundle-r182.js','utf8'),context);
const viewer=fs.readFileSync('visor_finca_3d.js','utf8')+fs.readFileSync('visor_entorno.js','utf8')+fs.readFileSync('miniaturas_3d.js','utf8');
for(const match of viewer.matchAll(/new T\.([A-Za-z][A-Za-z0-9_]*)/g))assert.equal(typeof context.THREE3D[match[1]],'function','Constructor exportado: '+match[1]);

const p=JSON.parse(process.argv[1]),key=C.hydraulicKey(p);
p.nombre='Otro';p.nodos[2].nombre='Zona nueva';p.nodos[2].cultivo='frutal';p.maqueta={estado:'plano'};
assert.equal(C.hydraulicKey(p),key);
p.nodos[2].caudal_m3h=7;assert.notEqual(C.hydraulicKey(p),key);
const decoded=C.decodeDraft(JSON.stringify(C.envelope(p,false,{selected:'Z01',values:[]})));
assert.equal(decoded.dirty,false);assert.equal(decoded.inspector.selected,'Z01');
assert.equal(C.storageWrite({setItem(){throw Error('cuota')}},'borrador',p),false);
const a=[[0,0],[2,0],[2,2],[0,2]],b=[[2,0],[3,0],[3,2],[2,2]],c=[[1,1],[3,1],[3,3],[1,3]];
assert.equal(C.overlaps(a,b),false);assert.equal(C.overlaps(a,c),true);assert.equal(C.overlaps(a,a),true);
assert(C.checks(p).some(x=>!x.ok&&x.text.includes('Contorno')));
console.log('Reglas de interfaz: correctas');
"""
        run=subprocess.run(['node','-e',script,json.dumps(diseno())],cwd=Path(__file__).parent,capture_output=True,text=True,check=False)
        self.assertEqual(run.returncode,0,run.stderr)


class APIEnMemoria(unittest.TestCase):
    """Ejecuta el manejador HTTP real sin depender de permisos de sockets cliente."""
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.server=crear_servidor(port=0,db_path=Path(self.tmp.name)/'api.db')

    def tearDown(self):self.server.server_close();self.tmp.cleanup()

    def request(self,path,data=None):
        raw=b'' if data is None else json.dumps(data).encode()
        first=('GET' if data is None else 'POST')+' '+path+' HTTP/1.0\r\nHost: 127.0.0.1\r\n'
        headers='Content-Type: application/json\r\nContent-Length: '+str(len(raw))+'\r\n' if data is not None else ''
        class Socket:
            def __init__(self):self.output=bytearray()
            def makefile(self,*args):return io.BytesIO((first+headers+'\r\n').encode()+raw)
            def sendall(self,b):self.output.extend(b)
        sock=Socket();self.server.RequestHandlerClass(sock,('127.0.0.1',1234),self.server)
        head,body=bytes(sock.output).split(b'\r\n\r\n',1)
        return int(head.split()[1]),json.loads(body)

    def test_plantillas_de_finca_listas_para_calcular(self):
        code,listado=self.request('/api/finca/plantillas');self.assertEqual(code,200)
        tipos=[t['id'] for t in listado['datos']];self.assertEqual(tipos,['huerto','frutales','vinedo','arnesano'])
        for tipo in tipos:
            with self.subTest(tipo=tipo):
                code,p=self.request('/api/finca/plantilla-local?tipo='+tipo);self.assertEqual(code,200,p)
                zonas=[n for n in p['nodos'] if n['tipo']=='zona'];self.assertTrue(zonas)
                destinos={t['hasta'] for t in p['tuberias']};self.assertTrue(all(z['id'] in destinos for z in zonas))
                code,r=self.request('/api/finca/calcular',{'proyecto':p,'bomba_id':p['bomba_seleccionada']});self.assertEqual(code,200,r)
                self.assertEqual(len(r['principal']['zonas']),len(zonas))
                if tipo=='arnesano':self.assertTrue(all(z['cumple'] for z in r['principal']['zonas']))
        code,error=self.request('/api/finca/plantilla-local?tipo=inexistente');self.assertEqual(code,404)

    def test_miniaturas_de_mis_fincas_con_estado_y_ejemplos(self):
        from demo_finca import plantilla_local
        huerto=plantilla_local('huerto');huerto['nombre']='Huerto calculado'
        code,huerto=self.request('/api/fincas',{'proyecto':huerto});self.assertEqual(code,200,huerto)
        code,r=self.request('/api/finca/calcular',{'proyecto':huerto,'bomba_id':'demo_150'});self.assertEqual(code,200,r)
        vina=plantilla_local('vinedo');vina['nombre']='Viña a medias';vina['tuberias']=vina['tuberias'][:1]
        code,vina=self.request('/api/fincas',{'proyecto':vina});self.assertEqual(code,200,vina)
        vacia=plantilla_local('huerto');vacia.update(nombre='Parcela vacía',nodos=[],tuberias=[])
        code,vacia=self.request('/api/fincas',{'proyecto':vacia});self.assertEqual(code,200,vacia)
        self.request('/api/fincas',{'proyecto':diseno()})  # geográfica: no aparece en la galería en metros
        code,data=self.request('/api/fincas/miniaturas');self.assertEqual(code,200,data)
        fincas={f['nombre']:f for f in data['fincas']}
        self.assertEqual(set(fincas),{'Huerto calculado','Viña a medias','Parcela vacía'})
        self.assertEqual((fincas['Huerto calculado']['estado'],fincas['Huerto calculado']['estado_texto']),('calculada','Calculada'))
        self.assertEqual((fincas['Viña a medias']['estado'],fincas['Viña a medias']['estado_texto']),('pendiente','1 zona sin conectar'))
        self.assertEqual(fincas['Parcela vacía']['estado'],'vacia')
        modelo=fincas['Viña a medias']['modelo']
        self.assertEqual(modelo['terreno']['cotas_m'],vina['terreno']['cotas_m'])
        self.assertTrue(all(set(n)<= {'id','tipo','coordenadas','poligono','cultivo','separacion_filas_m','separacion_plantas_m','orientacion_grados'} for n in modelo['nodos']))
        self.assertEqual(fincas['Viña a medias']['cultivos'],['vinedo'])
        # Guardar un cambio después del cálculo deja la tarjeta como pendiente de recalcular.
        huerto['nombre']='Huerto cambiado'
        code,huerto=self.request('/api/fincas',{'proyecto':huerto,'revision_base':huerto['revision']});self.assertEqual(code,200,huerto)
        code,data=self.request('/api/fincas/miniaturas')
        self.assertEqual(next(f for f in data['fincas'] if f['id']==huerto['id'])['estado'],'lista')
        self.assertEqual([e['id'] for e in data['ejemplos']],['ejemplo','huerto','frutales','vinedo','arnesano'])
        self.assertTrue(all(e['ejemplo'] and e['modelo']['nodos'] and e['estado']=='lista' for e in data['ejemplos']))

    def test_archivos_del_rediseno_se_sirven(self):
        for ruta in ('/finca_moderno.js','/finca_moderno.css','/visor_entorno.js','/miniaturas_3d.js','/galeria_fincas.js','/galeria_fincas.css','/gemelo.js','/gemelo.css'):
            raw=b'GET '+ruta.encode()+b' HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n'
            class Socket:
                def __init__(self):self.output=bytearray()
                def makefile(self,*args):return io.BytesIO(raw)
                def sendall(self,b):self.output.extend(b)
            sock=Socket();self.server.RequestHandlerClass(sock,('127.0.0.1',1234),self.server)
            self.assertIn(b' 200 ',bytes(sock.output).split(b'\r\n',1)[0],ruta)

    def test_guardado_historial_revision_y_calculo_por_http(self):
        code,p=self.request('/api/fincas',{'proyecto':diseno()});self.assertEqual(code,200)
        code,r=self.request('/api/finca/calcular',{'proyecto':p,'bomba_id':'demo_150','comparar':True});self.assertEqual(code,200,r)
        self.assertIn('curva_qh',r['principal']);self.assertIn('zonas',r['principal']['historial'][0])
        code,history=self.request('/api/fincas/'+p['id']+'/ejecuciones');self.assertEqual(history['datos'][0]['id'],r['id'])
        code,old=self.request('/api/fincas/'+p['id']+'/revisiones/1');self.assertEqual(old['nombre'],p['nombre'])
        code,result=self.request('/api/finca/ensayar',{'proyecto':p,'bomba_id':'demo_150','opciones':{'minutos':2}});self.assertEqual(code,200,result);self.assertTrue(result['ensayo'])
        self.assertIn('conclusion',result)
        code,history=self.request('/api/fincas/'+p['id']+'/ejecuciones')
        self.assertEqual([h['tipo'] for h in history['datos']],['ensayo','hidraulica'])
        # Rutas del prototipo archivado en la 0.14.
        for ruta in ('/api/ejecuciones/'+result['id']+'/tags','/api/modelos/validacion','/panel_riego.html'):
            code,_=self.request(ruta);self.assertEqual(code,404,ruta)

    def test_rutas_del_ensayo_en_vivo_retiradas(self):
        code,r=self.request('/api/ensayos',{'proyecto':diseno(),'opciones':{'minutos':10}});self.assertEqual(code,404)
        code,r=self.request('/api/simular',{'escenario':'referencia'});self.assertEqual(code,404)
        code,_=self.request('/api/ensayos/no-existe');self.assertEqual(code,404)


if __name__=='__main__':unittest.main()
