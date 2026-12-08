/* Ayuda al diseño, recuperación e informes. El proyecto sigue perteneciendo a FincaEditor. */
(()=>{'use strict';
const E=window.FincaEditor,C=window.FincaCore,$=id=>document.getElementById(id),fmt=(v,d=2)=>Number(v).toLocaleString('es-ES',{maximumFractionDigits:d});
let readinessKey='',historyFarm=null,historyFlight=0,dialogAction=null,dialogResolve=null,reportResult=null,reportProject=null,duplicate=null;
const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n};
function button(text,action){const b=el('button',text);b.type='button';b.onclick=action;return b}
function focusElement(id){if(E.select(id)){window.FincaModelApp?.setPanel(true);$('inspector-title').scrollIntoView({block:'nearest',behavior:'smooth'});$('inspector-title').tabIndex=-1;$('inspector-title').focus({preventScroll:true})}}
function sync(){
 const state=E.getDesignState(),p=state.project,n=p.nodos.find(x=>x.id===state.selected),hist=E.historyInfo();
 $('duplicate-zone').hidden=n?.tipo!=='zona';$('redo-model').disabled=!hist.redo;$('undo-model').disabled=!hist.undo;
 const checks=C.checks(p,!!$('pump-model').value),missing=checks.filter(x=>!x.ok),key=JSON.stringify(checks);
 if(key!==readinessKey){readinessKey=key;$('readiness-list').replaceChildren();for(const c of checks){const li=el('li',undefined,c.ok?'check-ok':'check-pending');li.append(el('span',(c.ok?'✓ ':'○ ')+c.text));if(!c.ok&&c.target)li.append(button('Revisar',()=>focusElement(c.target)));$('readiness-list').append(li)}$('readiness-summary').textContent=missing.length?'Qué falta para calcular ('+missing.length+')':'✓ Lista para calcular'}
 const map=document.body.dataset.workspace==='map';
 let text,action,label;const loose=window.FincaModerno?.looseNodes?.(p)||[];
 if(p.limite.length<3){text='Localiza la finca y marca al menos tres esquinas de su contorno.';label='Dibujar límite';action=()=>E.setTool('limite')}
 else if(map){text='El contorno está preparado. Guarda la finca para diseñar su instalación en 3D.';label='Abrir editor 3D';action=()=>$('create-model').click()}
 else if(!p.nodos.some(n=>n.tipo==='deposito')){text='Coloca el depósito: será el origen del agua de tu instalación.';label='Añadir depósito';action=()=>document.querySelector('[data-farm-tool="deposito"]').click()}
 else if(!p.nodos.some(n=>n.tipo==='bomba')){text='Coloca la bomba. Su aspiración desde el depósito se conecta automáticamente.';label='Añadir bomba';action=()=>document.querySelector('[data-farm-tool="bomba"]').click()}
 else if(!p.nodos.some(n=>n.tipo==='zona')){text='Dibuja una zona de riego: arrastra sobre el terreno de una esquina a la opuesta.';label='Añadir zona';action=()=>document.querySelector('[data-farm-tool="zona"]').click()}
 else if(loose.some(n=>n.tipo==='zona')){const k=loose.filter(n=>n.tipo==='zona').length;text=k===1?'«'+(loose.find(n=>n.tipo==='zona').nombre||'Una zona')+'» no está conectada a la bomba.':k+' zonas no están conectadas a la bomba.';label='Conectar todo';action=()=>window.FincaModerno?.connectAll()}
 else if(loose.length){text='«'+(loose[0].nombre||'Una unión')+'» no está conectada. Únela con la herramienta Tubería o bórrala.';label='Seleccionarla';action=()=>{if(E.select(loose[0].id))window.FincaModelApp?.setPanel(true)}}
 else if(missing.length){text='Falta algo para calcular: '+missing[0].text.charAt(0).toLowerCase()+missing[0].text.slice(1)+'.';label='Ver qué falta';action=showReadiness}
 else if(!state.result){text='Tu red está preparada. Comprueba si llega la presión necesaria a cada zona.';label='Ir a Calcular';action=openCalculation}
 else{text='Cálculo al día. En el Gemelo verás cuánta agua necesita cada cultivo y cuándo regar.';label='Ir al Gemelo';action=()=>$('step-monitor')?.click()}
 $('next-step-text').textContent=text;$('next-step-action').textContent=label;$('next-step-action').onclick=action;$('next-step-action').classList.toggle('primary',['Ir a Calcular','Ir al Gemelo'].includes(label));
 $('open-report').disabled=!state.result;$('pressure-legend').hidden=!state.result;
 if(state.result)drawCurve(state.result.principal);else $('pump-curve').hidden=true;
 const zones=p.nodos.filter(z=>z.tipo==='zona'&&z.poligono?.length>=3),overlap=zones.some((z,i)=>zones.slice(i+1).some(w=>C.overlaps(z.poligono,w.poligono)));$('overlap-note').hidden=!overlap;$('overlap-note').textContent='Hay zonas de cultivo superpuestas. Revisa si estás contando la misma superficie más de una vez.';
 filterElements();if(p.id!==historyFarm){historyFarm=p.id;historyFlight++;$('history-list').replaceChildren();$('revision-list').replaceChildren();if($('farm-history').open)refreshHistory()}
}
async function openCalculation(){
 if(!E.commitInspector())return;
 if(document.body.dataset.editor==='local'){$('step-calculate')?.click();return}
 // «Fincas sobre el mapa» no tiene barra de pasos: se abre directamente el panel de cálculo de la maqueta.
 if(document.body.dataset.workspace!=='model'&&!await window.FincaModelApp?.openFarm())return;
 $('hydraulic-details').open=true;requestAnimationFrame(()=>$('farm-model').scrollIntoView({block:'start'}));
}
function showReadiness(){openCalculation();$('readiness-details').open=true}
/* Diálogo de confirmación con título y botones propios. choose() devuelve 'ok', 'extra' o 'cancel'. */
function choose({title='Confirmar cambio',message='',ok='Continuar',extra=null,cancel='Cancelar',danger=false}={}){
 dialogResolve?.('cancel');
 $('action-dialog-title').textContent=title;$('action-dialog-message').textContent=message;
 $('confirm-dialog').textContent=ok;$('confirm-dialog').className=danger?'danger':'primary';$('cancel-dialog').textContent=cancel;
 $('extra-dialog').hidden=!extra;$('extra-dialog').textContent=extra||'';
 if(!$('action-dialog').open)$('action-dialog').showModal();$('cancel-dialog').focus();
 return new Promise(resolve=>{dialogResolve=resolve});
}
function finishDialog(value){const resolve=dialogResolve;dialogResolve=null;if($('action-dialog').open)$('action-dialog').close();resolve?.(value)}
function confirm(message,action,options={}){choose({message,...options}).then(value=>{if(value==='ok')return action?.()}).catch(e=>E.notice(e.message,true))}
function filterElements(){const q=$('element-search').value.toLocaleLowerCase('es');for(const b of $('elements').children)b.hidden=!b.textContent.toLocaleLowerCase('es').includes(q)}
function drawCurve(r){
 const svg=$('pump-curve-chart'),curve=r.curva_qh;if(!curve?.length){$('pump-curve').hidden=true;return}$('pump-curve').hidden=false;svg.replaceChildren();svg.setAttribute('viewBox','0 0 600 240');
 const maxQ=Math.max(r.caudal_inicial_m3h,...curve.map(p=>p[0]))*1.12,maxH=Math.max(r.altura_bomba_m,...curve.map(p=>p[1]))*1.12,x=q=>52+q/maxQ*520,y=h=>192-h/maxH*165;
 const add=(name,attrs,text)=>{const n=document.createElementNS('http://www.w3.org/2000/svg',name);for(const[k,v]of Object.entries(attrs))n.setAttribute(k,v);if(text!==undefined)n.textContent=text;svg.append(n)};
 for(let i=0;i<=4;i++){const q=maxQ*i/4,h=maxH*i/4;add('line',{x1:52,x2:572,y1:y(h),y2:y(h),class:'chart-grid'});add('text',{x:45,y:y(h)+4,'text-anchor':'end'},fmt(h,0));add('text',{x:x(q),y:211,'text-anchor':'middle'},fmt(q,1))}
 add('polyline',{points:curve.map(p=>[x(p[0]),y(p[1])].join(',')).join(' '),fill:'none',class:'chart-line','stroke-width':3});add('circle',{cx:x(r.caudal_inicial_m3h),cy:y(r.altura_bomba_m),r:6,class:'chart-point'});add('text',{x:52,y:17},'Altura (m)');add('text',{x:572,y:234,'text-anchor':'end'},'Caudal (m³/h)');add('text',{x:Math.min(435,x(r.caudal_inicial_m3h)+10),y:Math.max(32,y(r.altura_bomba_m)-12)},'Punto inicial');
}
async function refreshHistory(){
 const p=E.getProject(),token=++historyFlight;if(!p.id){$('history-list').textContent='Guarda la finca para consultar su historial.';return}
 $('refresh-history').disabled=true;$('history-list').textContent='Consultando historial…';
 try{const [runs,revisions]=await Promise.all([E.api('/api/fincas/'+encodeURIComponent(p.id)+'/ejecuciones'),E.api('/api/fincas/'+encodeURIComponent(p.id)+'/revisiones')]);if(token!==historyFlight)return;
 $('history-list').replaceChildren(el('h3','Últimos cálculos'));if(!runs.datos.length)$('history-list').append(el('p','Todavía no hay cálculos guardados.'));
 const TIPOS={hidraulica:'Cálculo hidráulico (paso 4)',ensayo:'Comparación de estrategias (paso 5)',gemelo:'Programa de 7 días (paso 5)'};
 for(const run of runs.datos){const row=el('div',undefined,'history-row');row.append(el('span',new Date(run.creado).toLocaleString('es-ES')+' · '+(TIPOS[run.tipo]||'Cálculo')),button('Abrir',async()=>{try{const r=await E.api('/api/ejecuciones/'+run.id);if(E.getProject().id!==p.id)return;$('library-drawer')?.close();
  if(r.ensayo){window.FincaEnsayo?.show(r);return}
  if(r.gemelo){window.FincaGemelo?.showSaved?.(r);return}
  if(E.restoreResult(r)){openCalculation();return}
  confirm('Este cálculo se hizo con una versión anterior del diseño, así que no se puede mostrar sobre la finca actual. Puedes ver su informe con las entradas de entonces.',()=>showReport(r,r.geometria),{title:'Cálculo de otra versión del diseño',ok:'Ver su informe'})}catch(e){E.notice(e.message,true)}}));$('history-list').append(row)}
 $('revision-list').replaceChildren(el('h3','Últimas revisiones'));
 for(const rev of revisions.datos.slice(0,10)){const row=el('div',undefined,'history-row');row.append(el('span','Revisión '+rev.revision+' · '+new Date(rev.creado).toLocaleString('es-ES')),button('Recuperar',()=>confirm('Se recuperará esta revisión como un cambio nuevo. Antes se guardará tu diseño actual; las revisiones anteriores se conservan.',async()=>{try{if(!await E.ensureSaved())return;const old=await E.api('/api/fincas/'+encodeURIComponent(p.id)+'/revisiones/'+rev.revision);if(E.getProject().id!==p.id)return;E.restoreProject(old);await E.saveProject();refreshHistory()}catch(e){E.notice(e.message,true)}})));$('revision-list').append(row)}
 }catch(e){if(token===historyFlight)$('history-list').textContent=e.message}finally{if(token===historyFlight)$('refresh-history').disabled=false}
}
function addTable(host,headers,rows){const table=el('table'),head=table.createTHead().insertRow();headers.forEach(h=>{const th=el('th',h);th.scope='col';head.append(th)});const body=table.createTBody();for(const row of rows){const tr=body.insertRow();row.forEach(v=>tr.insertCell().textContent=String(v))}host.append(table)}
function showReport(r=E.getResult(),project=r?.geometria){
 if(!r?.principal)return;reportResult=r;reportProject=project;const out=$('report-content'),p=project||E.getProject(),main=r.principal;out.replaceChildren(el('h1','Informe de riego · '+p.nombre),el('p','Cálculo '+(r.id||'sin identificador')+' · '+(r.producido_utc?new Date(r.producido_utc).toLocaleString('es-ES'):'fecha no disponible')),el('p','Estudio académico con resultados calculados. Las curvas de ensayo son sintéticas; el modelo no valida una instalación física.'));
 out.append(el('h2','Entradas del escenario'));addTable(out,['Parámetro','Valor'],[['Duración',p.escenario.minutos+' min'],['Agua inicial',fmt(p.escenario.agua_m3)+' m³'],['Reserva',fmt(p.escenario.reserva_m3)+' m³'],['Agua máxima por riego',fmt(p.escenario.presupuesto_m3)+' m³'],['Curva',main.bomba_nombre],['Procedencia',main.origen_curva],['Motor',r.origen||'EPANET 2.2']]);
 out.append(el('h2','Resultados'));addTable(out,['Indicador','Valor'],[['Agua suministrada',fmt(main.volumen_m3,3)+' m³'],['Energía estimada',fmt(main.energia_kwh,3)+' kWh'],['Consumo específico',fmt(main.consumo_especifico_kwh_m3,3)+' kWh/m³'],['Caudal inicial',fmt(main.caudal_inicial_m3h)+' m³/h'],['Parada por agua',main.proteccion_agua?'Sí':'No']]);
 out.append(el('h2','Zonas'));addTable(out,['Zona','Presión mín./máx. (bar)','Agua (m³)','Evaluación'],main.zonas.map(z=>[z.nombre,fmt(z.presion_min_bar)+' / '+fmt(z.presion_max_bar),fmt(z.volumen_m3,3),z.cumple?'En rango':'Revisar']));
 out.append(el('h2','Comparación de bombas'));addTable(out,['Curva','Agua (m³)','Energía (kWh)','Específico (kWh/m³)','Evaluación'],r.comparacion.map(b=>[b.bomba_nombre,b.estado==='error'?'—':fmt(b.volumen_m3,3),b.estado==='error'?'—':fmt(b.energia_kwh,3),b.estado==='error'?'—':fmt(b.consumo_especifico_kwh_m3,3),b.estado==='error'?b.error:b.cumple?'Completa el escenario':b.proteccion_agua?'Parada protegida':'Revisar']));
 out.append(el('h2','Advertencias y límites'));for(const text of [...main.advertencias,...main.avisos_motor,main.evaluacion,r.limitacion])if(text)out.append(el('p',text));out.append(el('h2','Procedencia de las alturas'));addTable(out,['Equipo','Altura (m)','Fuente','Referencia'],p.nodos.map(n=>[n.nombre,fmt(n.cota_m),n.fuente||'Sin fuente',n.datum||'Sin referencia']));
 if(p.terreno){
  const grid=window.TerrenoLocal.grid(p.terreno),geo=new Map(p.tuberias.map(t=>[t.id,t]));
  out.append(el('h2','Terreno en metros'),el('p',fmt(p.superficie_m2)+' m² · '+grid.cols+' × '+grid.rows+' bloques · lado de '+fmt(p.terreno.bloque_m)+' m'));
  addTable(out,['Equipo','Altura del bloque (m)','Altura sobre el suelo (m)','Elevación en EPANET (m)'],
   p.nodos.map(n=>[n.nombre,fmt(n.cota_m),fmt(n.offset_m||0),fmt(n.cota_m+(n.offset_m||0))]));
  const paths=main.tuberias.map(t=>{
   const def=geo.get(t.id);
   return [def?.nombre||t.id,fmt(def?.longitud_planta_m),fmt(t.longitud_m),def?.longitud_manual_m==null?'Estimada en planta':'Medida'];
  });
  const a=main.aspiracion;
  if(a)paths.unshift(['Aspiración',fmt(a.longitud_planta_m),fmt(a.longitud_m),a.medida?'Medida':'Estimada en línea recta']);
  out.append(el('h2','Longitudes de la red'));
  addTable(out,['Tramo','Planta (m)','Cálculo (m)','Origen'],paths);
 }
 if(!$('report-dialog').open)$('report-dialog').showModal();
}
window.FincaUX={sync,confirm,choose,showReadiness,showReport,refreshHistory};
E.restoreProject=old=>{if(!E.commitInspector())return false;return E.replaceProject(old)};
E.startDuplicate=()=>{if(!E.commitInspector())return;const s=E.getDesignState(),n=s.project.nodos.find(n=>n.id===s.selected);if(n?.tipo!=='zona')return;duplicate=structuredClone(n);E.setTool('duplicar');E.notice('Pulsa el centro donde quieres colocar la copia. Esc cancela.')};
E.placeDuplicate=c=>{if(!duplicate)return;const p=E.getDesignState().project,G=window.FincaGeometria,m=p.maqueta?.marco||G.frame(duplicate.poligono),from=G.local(duplicate.coordenadas,m),to=G.local(c,m),poly=duplicate.poligono.map(q=>{const a=G.local(q,m);return G.geografica(a[0]+to[0]-from[0],a[1]+to[1]-from[1],m)});if(!window.FincaModelApp.allowPolygon(poly,'zona'))return;const {id,coordenadas,cota_m,elevacion,fuente,datum,poligono,...props}=duplicate;E.addZone(poly,duplicate.forma||'rectangulo',{...props,nombre:duplicate.nombre+' · copia'});duplicate=null};
if(document.body.dataset.editor==='geografico')$('convert-local').onsubmit=event=>{
 event.preventDefault();
 if(!E.commitInspector())return;
 const proyecto=E.getProject(),bloque_m=$('convert-block').valueAsNumber;
 if(proyecto.limite.length<3){E.notice('Abre una finca con contorno para crear una copia.',true);return}
 confirm('Se descargará una copia rectangular para el Editor en metros. Las cotas se estimarán a partir del relieve guardado, o partirán de 0 m si falta cobertura.',async()=>{
  const copia=await E.api('/api/finca/copia-local',{proyecto,bloque_m});
  E.download('finca_en_metros.json',JSON.stringify(copia.proyecto,null,2));
  E.notice((copia.relieve_guardado?'Copia con cotas estimadas.':'Copia plana a 0 m.')+' Importa el archivo en el Editor en metros.');
 });
};
$('redo-model').onclick=()=>E.historyStep(true);$('redo-elevation')&&($('redo-elevation').onclick=()=>E.historyStep(true));$('duplicate-zone').onclick=E.startDuplicate;
$('element-search').oninput=filterElements;$('farm-search').oninput=()=>{const q=$('farm-search').value.toLocaleLowerCase('es');for(const o of $('saved-projects').options)o.hidden=!!o.value&&!o.textContent.toLocaleLowerCase('es').includes(q)};
$('refresh-history').onclick=refreshHistory;$('farm-history').ontoggle=()=>{if($('farm-history').open)refreshHistory()};
$('cancel-dialog').onclick=()=>finishDialog('cancel');$('extra-dialog').onclick=()=>finishDialog('extra');$('action-dialog').addEventListener('cancel',()=>{const resolve=dialogResolve;dialogResolve=null;resolve?.('cancel')});$('confirm-dialog').onclick=()=>finishDialog('ok');
$('open-report').onclick=()=>{if(E.commitInspector()&&E.getDesignState().result)showReport()};$('close-report').onclick=()=>$('report-dialog').close();$('print-report').onclick=()=>window.print();$('save-report').onclick=()=>E.download(E.fileName((reportProject||E.getProject()).nombre,'_informe.html'),'<!doctype html><html lang="es"><meta charset="utf-8"><title>Informe de riego</title><style>body{font:16px/1.5 system-ui;max-width:1000px;margin:40px auto;padding:20px;color:#163527}table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccc;padding:8px;text-align:left}h2{margin-top:30px}@media print{body{margin:0}table{break-inside:auto}tr{break-inside:avoid}}</style><body>'+$('report-content').outerHTML+'</body></html>','text/html');
document.addEventListener('keydown',e=>{if(e.target.closest('input,select,textarea,[contenteditable=true]')||document.querySelector('dialog[open]'))return;if(!(e.ctrlKey||e.metaKey)||e.altKey)return;const k=e.key.toLowerCase();if(k==='y'||e.shiftKey&&k==='z'){e.preventDefault();e.stopImmediatePropagation();E.historyStep(true)}else if(k==='z'){e.preventDefault();e.stopImmediatePropagation();E.historyStep()}},true);
sync();
})();
