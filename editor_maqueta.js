/* Conexión de la maqueta con el mismo proyecto, inspector e hidráulica del mapa. */
(()=>{
'use strict';
const $=id=>document.getElementById(id),E=window.FincaEditor,G=window.FincaGeometria;
const localEditor=document.body.dataset.editor==='local';
const defaults={hortaliza:[1.2,.6],cereal:[.4,.2],frutal:[5,4],vinedo:[2.5,1],barbecho:[2,1]};
// Un único cultivo por zona (FAO-56); el aspecto 3D se deduce de él con RiegoConfig.aspecto_cultivo.
const AGRO=window.RiegoConfig?.agronomia||{cultivos:{hortaliza:'Hortaliza'},suelos:{}},ASPECT=window.RiegoConfig?.aspecto_cultivo||{};
const aspectOf=c=>ASPECT[c]||(c in defaults?c:'hortaliza');
const fill=(select,entries)=>select.replaceChildren(...entries.map(([v,t])=>new Option(t,v)));
fill($('farm-new-crop'),Object.entries(AGRO.cultivos));$('farm-new-crop').value='hortaliza';
let placement='drag',lastSelected=null;
const compact=matchMedia('(max-width:900px)');
let viewer=null,state=E.getDesignState(),view='map',building=false,pending=false,modelKey='',shownFarmId=null,historyKey='';
function stamp(p){return JSON.stringify([p.id||null,p.nombre,p.limite])}
function ensureViewer(){
 if(!viewer)viewer=window.FincaMaqueta.create($('farm3d-canvas'),{
  groundClick:E.groundClick,finish:E.finish,move:E.move,shapeOptions,shapePreview,createZone:E.addZone,notice:E.notice,
  nodeClick:id=>{if(state.project.nodos.some(n=>n.id===id)||state.mode==='select')E.nodeClick(id)}
 });return viewer;
}
function pageHeading(){
 document.body.dataset.workspace=view;
 if(localEditor){
  // Cabecera: el nombre de la finca abierta y sus medidas (el paso actual ya se ve en la barra de pasos).
  const t=state.project.terreno,zones=state.project.nodos.filter(n=>n.tipo==='zona').length,f=v=>Number(v).toLocaleString('es-ES',{maximumFractionDigits:1});
  document.querySelector('.heading h1').textContent=t?state.project.nombre:'Crear finca nueva';
  document.querySelector('.heading p').textContent=t?f(t.largo_m)+' × '+f(t.ancho_m)+' m · '+zones+(zones===1?' zona':' zonas'):'Medidas, terreno y riego';
  $('active-farm-title').textContent=state.project.nombre;
  return;
 }
 document.querySelector('.heading h1').textContent=view==='model'?'Diseña tu finca en 3D.':'Localiza y recorta tu finca.';
 document.querySelector('.heading p').textContent=view==='model'?state.project.nombre+' · Cultivos, tuberías y equipos.':'Guarda el terreno y abre su editor 3D desde Mis fincas.';
 $('active-farm-title').textContent=state.project.nombre;
}
function setView(next){
 if(next==='model'&&!state.project.maqueta){return localEditor?false:createModel()}
 try{
  viewer?.cancelInteraction();view=next;pageHeading();setPanel(next==='map'||!compact.matches&&designing());
  if(next==='model'){$('farm-model').hidden=false;document.querySelector('.map-section').hidden=true;ensureViewer().update(state);viewer.setActive(true);viewer.resize();if(shownFarmId!==(state.project.id||state.project.nombre)){viewer.view('general');shownFarmId=state.project.id||state.project.nombre}$('saved-projects').value=state.project.id||''}
  else{$('farm-model').hidden=true;document.querySelector('.map-section').hidden=false;viewer?.setActive(false);$('saved-projects').value=localEditor?(state.project.id||''):'';E.map?.resize()}
  E.setTool('select');$('view-map').setAttribute('aria-pressed',String(view==='map'));$('view-model').setAttribute('aria-pressed',String(view==='model'));return true;
 }catch(error){E.notice(error.message,true);view='map';pageHeading();$('farm-model').hidden=true;document.querySelector('.map-section').hidden=false;viewer?.setActive(false);return false}
}
async function home(){
 if(!E.commitInspector())return false;
 if(localEditor)return setView('map');
 E.setModelBusy(true);
 try{if(state.project.limite.length>=3&&state.dirty&&!await E.ensureSaved())return false;setView('map');E.notice('Página principal: localiza una finca, dibuja su recorte o abre una guardada desde Mis fincas.');return true}
 finally{E.setModelBusy(false)}
}
function outdated(p){if(p.terreno)return false;const m=p.maqueta;if(!m)return true;const points=p.nodos.flatMap(n=>[n.coordenadas,...(n.poligono||[])]).concat(p.tuberias.flatMap(t=>t.coordenadas));return JSON.stringify(m.limite_entrada)!==JSON.stringify(p.limite)||points.some(c=>G.height(...G.local(c,m.marco),m)===null)}
async function openFarm(){if(outdated(state.project))return createModel();if(!setView('model'))return false;return true}
async function createModel(){
 if(localEditor)return openFarm();
 if(building)return false;
 if(state.project.limite.length<3){pending=true;setView('map');E.setTool('limite');E.notice('Marca el contorno de la finca y pulsa «Terminar trazado». Después se guardará y abrirá en 3D.');$('map').scrollIntoView({block:'center',behavior:'smooth'});return false}
 if(!allowPolygon(state.project.limite,'limite'))return false;
 building=true;E.setModelBusy(true);const button=$('create-model');button.disabled=true;button.textContent='Guardando y preparando 3D…';$('model-update').disabled=true;
 try{
  if(!await E.ensureSaved())return false;
  const p=E.getDesignState().project,snapshot=stamp(p);
  E.notice('Preparando el modelo 3D de '+p.nombre+'…');
  const model=await E.api('/api/finca/maqueta',{proyecto:p,proveedor:$('elevation-source').value});
  if(!E.attachModel(model,snapshot)){E.notice('La finca cambió durante la generación. Vuelve a abrir su editor 3D.');return false}
  if(!await E.ensureSaved())return false;
  if(!setView('model'))return false;$('farm-model').scrollIntoView({block:'start',behavior:'smooth'});
  E.notice(model.estado==='estimado'?'Finca guardada y abierta en 3D. Añade cultivos, tuberías y equipos.':'Finca abierta sobre un plano provisional: faltan las alturas del terreno. Puedes organizar sus zonas y volver a consultar el terreno.');return true;
 }catch(error){E.notice(error.message,true);return false}
 finally{building=false;E.setModelBusy(false);button.disabled=false;button.textContent='Guardar finca y abrir 3D';$('model-update').disabled=false}
}
function boundaryFinished(){if(pending){pending=false;createModel()}}
function allowPolygon(points,type){
 const frame=state.project.maqueta?.marco||G.frame(points),poly=points.map(c=>G.local(c,frame));
 const normalized=poly.length>3&&Math.hypot(poly[0][0]-poly.at(-1)[0],poly[0][1]-poly.at(-1)[1])<.01?poly.slice(0,-1):poly;
 if(!G.simple(normalized)){E.notice('El contorno debe encerrar una superficie y no puede cruzarse consigo mismo.',true);return false}
 if(view==='model'&&type==='zona'){
  const outer=state.project.limite.map(c=>G.local(c,frame));
  if(!G.within(normalized,outer)){E.notice('Dibuja la zona de cultivo dentro del contorno de la finca.',true);return false}
 }return true;
}
function allowPoint(c,type){
 if(localEditor&&state.project.terreno){if(window.TerrenoLocal.index(state.project.terreno,...c)!==null)return true;E.notice('El punto debe quedar dentro de la finca.',true);return false}
 if(view!=='model'||!state.project.maqueta)return true;
 const model=state.project.maqueta,p=G.local(c,model.marco);
 if(G.height(...p,model)===null){E.notice('Ese punto está fuera del terreno generado. Actualiza la maqueta para ampliar el recorte.',true);return false}
 if(type==='zona'&&!G.contains(p,state.project.limite.map(c=>G.local(c,model.marco)))){E.notice('Marca los cultivos dentro del contorno de la finca.',true);return false}
 return true;
}
function cropDefaults(){const fao=$('farm-new-crop').value||'hortaliza',cultivo=aspectOf(fao),[row,plant]=defaults[cultivo];return {cultivo,agronomia:{cultivo:fao},separacion_filas_m:row,separacion_plantas_m:plant,orientacion_grados:0}}
function cropInspector(n,form,field){
 const frame=state.project.maqueta?.marco||G.frame(n.poligono),info=n.forma&&G.rectangleInfo(n.poligono.map(c=>G.local(c,frame)));
 if(info){
  const box=document.createElement('div');box.className='zone-size';box.innerHTML='<div class="zone-size-fields"></div>';
  form.append(box);const fields=box.querySelector('.zone-size-fields');
  for(const [label,key,value]of [['Ancho (m)','ancho_zona_m',info.width],['Largo (m)','largo_zona_m',info.depth],['Giro de la zona (°)','giro_zona_grados',info.angle]]){
   const input=field(label,key,Number(value.toFixed(3)),{min:key==='giro_zona_grados'?0:.5,max:key==='giro_zona_grados'?360:5000,step:'any'});input.required=true;fields.append(input.parentElement);
  }
  const area=document.createElement('output');area.className='zone-area';box.append(area);
  function measures(){const w=$('edit-ancho_zona_m').valueAsNumber,d=$('edit-largo_zona_m').valueAsNumber;area.textContent='Superficie · '+Number(w*d).toLocaleString('es-ES',{maximumFractionDigits:1})+' m²'}
  $('edit-ancho_zona_m').oninput=measures;$('edit-largo_zona_m').oninput=measures;measures();
 }
 const lab=document.createElement('label');lab.textContent='Cultivo';const select=document.createElement('select');select.id='edit-cultivo';select.dataset.key='cultivo';
 fill(select,Object.entries(AGRO.cultivos));select.value=n.agronomia?.cultivo||(n.cultivo in AGRO.cultivos?n.cultivo:'hortaliza');lab.append(select);form.append(lab);
 field('Separación entre filas (m)','separacion_filas_m',n.separacion_filas_m??1.2,{min:.2,max:30}).required=true;
 field('Separación entre plantas (m)','separacion_plantas_m',n.separacion_plantas_m??.6,{min:.1,max:30}).required=true;
 field('Orientación de las filas (°)','orientacion_grados',n.orientacion_grados??0,{min:0,max:360}).required=true;
 select.onchange=()=>{const [row,plant]=defaults[aspectOf(select.value)];$('edit-separacion_filas_m').value=row;$('edit-separacion_plantas_m').value=plant;const zr=$('edit-agr_zr');if(zr)zr.placeholder='Según el cultivo: '+(AGRO.zr?.[select.value]??'—')+' m'};
 // Necesidades de riego FAO-56: las usa el paso 5 (programa de 7 días y comparación de estrategias).
 const l=document.createElement('label');l.textContent='Suelo (textura)';l.dataset.ayuda='suelo';const soil=document.createElement('select');soil.id='edit-agr_suelo';soil.dataset.key='agr_suelo';
 fill(soil,Object.entries(AGRO.suelos));soil.value=n.agronomia?.suelo||'franco';l.append(soil);form.append(l);
 const a=n.agronomia||{},crop=select.value;
 field('Profundidad de raíces (m)','agr_zr',a.zr??'',{min:.1,max:3}).placeholder='Según el cultivo: '+(AGRO.zr?.[crop]??'—')+' m';
 field('Fecha de siembra o brotación','agr_siembra',a.inicio_cultivo??'',{type:'date'});
 const wet=field('Superficie mojada (m²)','agr_mojada',a.superficie_mojada_m2??'',{min:.1,max:1e6});wet.placeholder='Toda la zona';
 wet.parentElement.dataset.ayuda='superficie_mojada';const note=document.createElement('small');note.className='field-note';note.textContent='Opcional. Con goteo solo se moja una parte del suelo.';wet.parentElement.append(note);
}
// Propiedades: arriba lo básico de cada elemento; lo demás en secciones plegadas que recuerdan si las abriste.
const OPEN_KEY='riego.inspector.abierto';let openState={};try{openState=JSON.parse(localStorage.getItem(OPEN_KEY)||'{}')}catch{}
function organizeInspector(n,form,t=null){
 if(!n&&!t)return;
 const kind=n?n.tipo:'tuberia',take=key=>{const input=$('edit-'+key);return input?input.closest('label')||input.parentElement:null};
 let nudge=null;
 if(n){
  nudge=document.createElement('div');nudge.className='object-actions';const title=document.createElement('span');title.textContent='Mover 1 m sin arrastrar (vista en planta)';const buttons=document.createElement('div');nudge.append(title,buttons);
  for(const [direction,label,aria,dx,dz]of [['north','↑','Mover 1 m hacia arriba del plano',0,-1],['west','←','Mover 1 m hacia la izquierda',-1,0],['east','→','Mover 1 m hacia la derecha',1,0],['south','↓','Mover 1 m hacia abajo del plano',0,1]]){
   const button=document.createElement('button');button.type='button';button.dataset.nudge=direction;button.textContent=label;button.title=aria;button.setAttribute('aria-label',aria);
   button.onclick=()=>{const current=E.getProject().nodos.find(x=>x.id===n.id);if(!current)return;const frame=state.project.maqueta?.marco||G.frame([current.coordenadas]),p=G.local(current.coordenadas,frame);E.move(n.id,G.geografica(p[0]+dx,p[1]+dz,frame));document.querySelector('[data-nudge='+direction+']')?.focus({preventScroll:true})};
   buttons.append(button);
  }
 }
 const groups=[];
 if(n?.tipo==='zona'){
  const plants=document.createElement('p');plants.className='field-note';plants.textContent='La separación y la orientación de las plantas solo cambian el dibujo 3D.';
  groups.push(['Forma y tamaño',[form.querySelector('.zone-size'),$('place-emitter')]],
   ['Suelo y plantas',[...['agr_suelo','agr_zr','agr_siembra','agr_mojada','separacion_filas_m','separacion_plantas_m','orientacion_grados'].map(take),plants]]);
 }
 const advanced=[];
 if(n?.tipo==='zona')advanced.push(take('presion_bar'),take('presion_max_bar'),$('zone-hydraulics-note'));
 if(n?.tipo==='deposito')advanced.push(take('altura_deposito_m'));
 if(n?.tipo==='bomba')advanced.push(...['aspiracion_longitud_m','aspiracion_mm','aspiracion_k'].map(take));
 if(t)advanced.push(...['rugosidad_mm','perdidas_k','longitud_manual_m'].map(take),$('pipe-length-note'));
 if(n)advanced.push(...['lon','lat','cota_m','offset_m','datum'].map(take),nudge);
 groups.push(['Avanzado',advanced]);
 for(const [title,items]of groups){
  const list=items.filter(Boolean);if(!list.length)continue;
  const details=document.createElement('details'),summary=document.createElement('summary'),id=kind+':'+title;
  details.className='inspector-section';details.open=!!openState[id];summary.textContent=title;details.append(summary,...list);form.append(details);
  details.addEventListener('toggle',()=>{openState[id]=details.open;try{localStorage.setItem(OPEN_KEY,JSON.stringify(openState))}catch{}});
 }
}
// El panel de propiedades se abre automáticamente solo en «Diseñar el riego»; en Calcular y Gemelo queda plegado.
function designing(){return (document.body.dataset.view||'design')==='design'}
function setPanel(open){
 const model=view==='model';document.body.classList.toggle('panel-collapsed',model&&!open);
 $('toggle-properties').setAttribute('aria-expanded',String(open));$('farm-side-panel').inert=model&&!open;
 $('panel-backdrop').hidden=!(model&&open&&compact.matches);
 if(model&&open&&compact.matches){$('farm-side-panel').setAttribute('role','dialog');$('farm-side-panel').setAttribute('aria-modal','true');queueMicrotask(()=>$('close-properties').focus({preventScroll:true}))}
 else{$('farm-side-panel').removeAttribute('role');$('farm-side-panel').removeAttribute('aria-modal')}
 if(model&&!open&&$('farm-side-panel').contains(document.activeElement))$('toggle-properties').focus({preventScroll:true});
}
function shapeOptions(){return {angle:$('crop-angle').valueAsNumber||0,snap:$('crop-snap').checked?1:0,placement,width:$('crop-width').valueAsNumber,depth:$('crop-depth').valueAsNumber}}
function shapePreview(info){
 const el=$('drawing-measure');el.hidden=!info;
 if(info){el.classList.toggle('invalid',!info.valid);el.textContent=Number(info.width).toLocaleString('es-ES',{maximumFractionDigits:1})+' × '+Number(info.depth).toLocaleString('es-ES',{maximumFractionDigits:1})+' m · '+Number(info.width*info.depth).toLocaleString('es-ES',{maximumFractionDigits:1})+' m²'+(info.valid?'\nSuelta para crear la zona':'\nLa zona debe quedar dentro de la finca');if(placement==='fixed'&&info.valid)el.textContent=el.textContent.replace('Suelta para crear la zona','Pulsa para colocar la zona')}
}
function chooseTool(tool){if(!E.commitInspector())return false;
 viewer?.cancelInteraction();viewer?.freezeView();placement='drag';E.setTool(tool);if(tool==='emisor'&&compact.matches)setPanel(false);
 // En la finca local las zonas nuevas salen alineadas con sus lados; «Alinear con mi vista» sigue disponible.
 if(tool==='zona'){$('crop-angle').value=localEditor?0:Number((viewer?.drawingAngle()||0).toFixed(3));$('precise-crop').open=false}
}
function studioStatus(){
 const active=state.mode;
 const hints={emisor:'Pulsa dentro de la zona para colocar su punto de conexión. Esc cancela.',select:'Pulsa un elemento para ver y cambiar sus datos.',zona:placement==='fixed'?'Pulsa en el terreno para colocar el centro de la zona con las medidas indicadas.':'Arrastra de una esquina a la opuesta y suelta. Mantén Espacio para desplazarte al arrastrar.',duplicar:'Pulsa el centro donde quieres colocar la copia. Esc cancela.',tuberia:state.startNode?'Salida elegida. Pulsa la zona o el equipo de destino; los clics en el terreno marcan el recorrido.':'Pulsa la bomba, una unión o una zona para empezar. La tubería del depósito a la bomba es automática.',deposito:'Pulsa en el terreno para colocar el depósito.',bomba:'Pulsa en el terreno para colocar la bomba.',union:'Pulsa para añadir una unión entre tuberías.'};
 $('studio-tool-hint').textContent=hints[active]||hints.select;$('crop-options').hidden=state.mode!=='zona';$('cancel-model-tool').hidden=active==='select';
 const n=state.project.nodos.find(n=>n.id===state.selected),pipe=state.project.tuberias.find(t=>t.id===state.selected);
 if(active==='select'&&n?.tipo==='zona')$('studio-tool-hint').textContent='Arrastra la zona para moverla y sus esquinas para cambiar el tamaño.';
}
function sync(next){
 state=next;pageHeading();const m=state.project.maqueta;studioStatus();if(view==='model'&&state.selected&&state.selected!==lastSelected&&state.mode==='select')setPanel(true);lastSelected=state.selected;document.querySelectorAll('[data-farm-tool]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.farmTool===state.mode)));
 $('view-model').disabled=!m;
 if(!building)$('create-model').textContent='Guardar finca y abrir 3D';
 if(!m){$('model-status').textContent='Marca el contorno para generar tu maqueta.';if(view==='model')setView('map');modelKey='';return}
 const key=JSON.stringify(m),changed=key!==modelKey;modelKey=key;
 const points=state.project.nodos.flatMap(n=>[n.coordenadas,...(n.poligono||[])]).concat(state.project.tuberias.flatMap(t=>t.coordenadas));
 const outdated=JSON.stringify(m.limite_entrada)!==JSON.stringify(state.project.limite)||points.some(c=>G.height(...G.local(c,m.marco),m)===null);
 $('model-status').textContent=outdated?'Contorno o equipos fuera del recorte · actualiza la maqueta':m.estado==='estimado'?'Maqueta preparada · terreno guardado':'Plano provisional · faltan alturas';
 $('farm-model-source').textContent=m.estado==='estimado'?m.fuente+' · paso ≈ '+Number(m.paso_m).toLocaleString('es-ES',{maximumFractionDigits:1})+' m':'Plano provisional · sin relieve confirmado';
 if(localEditor){
  $('farm-model-source').textContent='Bloques de '+m.paso_m.toLocaleString('es-ES')+' m de lado';
  $('farm-model-note').textContent='Los escalones muestran las alturas de los bloques. En Propiedades puedes ajustar la altura de cada equipo respecto al suelo.';
 }
 $('farm-model-source').style.color=m.estado==='estimado'?'':'var(--amber)';
 if(!localEditor)$('farm-model-note').textContent=m.estado==='estimado'?'Terreno estimado de la finca. Equipos y plantación ilustrativos. Guarda la finca para conservar el terreno y el diseño.':(m.advertencias?.[0]||'Faltan las alturas del terreno. Se muestra un plano provisional para organizar el diseño.');
 const rows=state.result?.principal?.historial||[];const hk=state.result?.id||'';
 $('farm-model-time').hidden=!rows.length;
 if(hk!==historyKey){historyKey=hk;$('farm-time').max=Math.max(0,rows.length-1);$('farm-time').value=0}
 if(viewer)viewer.update(state)
 updateTime();
}
function updateTime(){const rows=state.result?.principal?.historial||[],index=Number($('farm-time').value),row=rows[index];
 if(row){$('farm-time-label').textContent=row.minuto+' min';$('farm-time-state').textContent='Depósito: '+Number(row.deposito_m3).toLocaleString('es-ES',{maximumFractionDigits:3})+' m³ · '+(row.bomba_activa?'Bomba en marcha':'Bomba parada')}
 viewer?.setTime(index);
}
$('create-model').onclick=createModel;$('model-update').onclick=createModel;$('go-home').onclick=home;$('view-map').onclick=home;$('view-model').onclick=openFarm;
document.querySelectorAll('[data-farm-tool]').forEach(b=>b.onclick=()=>chooseTool(b.dataset.farmTool));
$('finish-model-drawing').onclick=E.finish;
$('cancel-model-tool').onclick=()=>chooseTool('select');$('undo-model').onclick=()=>$('undo').click();
$('align-crop-view').onclick=()=>{viewer?.freezeView();$('crop-angle').value=Number((viewer?.drawingAngle()||0).toFixed(3));viewer?.cancelInteraction()};
$('toggle-properties').onclick=()=>setPanel(document.body.classList.contains('panel-collapsed'));
$('close-properties').onclick=$('panel-backdrop').onclick=()=>setPanel(false);
compact.addEventListener('change',()=>{if(view==='model')setPanel(!compact.matches&&designing())});
$('studio-help-toggle').onclick=()=>{const open=$('studio-help').hidden;$('studio-help').hidden=!open;$('studio-help-toggle').setAttribute('aria-expanded',String(open))};
$('place-sized-crop').onclick=()=>{
 for(const id of ['crop-width','crop-depth','crop-angle'])if(!$(id).disabled&&!$(id).reportValidity())return;
 viewer?.cancelInteraction();placement='fixed';$('precise-crop').open=false;sync(state);$('farm3d-canvas').scrollIntoView({block:'center',behavior:'smooth'});
};
for(const id of ['crop-angle','crop-snap','crop-width','crop-depth'])$(id).addEventListener('change',()=>viewer?.cancelInteraction());
document.addEventListener('keydown',event=>{
 if(view!=='model')return;
 if(compact.matches&&!document.body.classList.contains('panel-collapsed')){
  if(event.key==='Escape'){event.preventDefault();chooseTool('select');setPanel(false);return}
  if(event.key==='Tab'){
   const items=[...$('farm-side-panel').querySelectorAll('button,input,select,summary,a[href]')].filter(el=>!el.disabled&&!el.closest('[inert]')&&el.getClientRects().length),first=items[0],last=items.at(-1);
   if(!items.includes(document.activeElement)){event.preventDefault();first?.focus();return}
   if(event.shiftKey&&document.activeElement===first){event.preventDefault();last?.focus()}else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first?.focus()}
  }
 }
 if(event.target.closest('input,select,textarea,[contenteditable=true]'))return;
 if(event.key==='Escape'){event.preventDefault();chooseTool('select');if(compact.matches)setPanel(false);return}
  if(event.ctrlKey||event.metaKey||event.altKey)return;
 const key=event.key.toLowerCase();if(['v','r'].includes(key))event.preventDefault();
 if(key==='v')chooseTool('select');if(key==='r')chooseTool('zona')
});
$('model-exag').oninput=()=>{const value=Number($('model-exag').value);$('model-exag-label').textContent=value+'×';viewer?.setExaggeration(value)};
$('model-labels').onclick=()=>{const active=$('model-labels').getAttribute('aria-pressed')!=='true';$('model-labels').setAttribute('aria-pressed',String(active));$('farm3d-canvas').classList.toggle('hide-labels',!active)};
$('farm-time').oninput=updateTime;
$('export-farm-model').onclick=async()=>{if(!viewer)return;const b=$('export-farm-model');b.disabled=true;try{await viewer.exportModel();E.notice('Modelo GLB descargado con la geometría de tu finca y sus zonas.')}catch(error){E.notice('No se pudo exportar la maqueta: '+error.message,true)}finally{b.disabled=false}};
$('capture-farm-model').onclick=()=>viewer?.screenshot();
window.FincaModelApp={chooseTool,sync,home,openFarm,cropDefaults,cropInspector,organizeInspector,allowPoint,allowPolygon,boundaryFinished,
 info:()=>({view,building,...viewer?.info()}),screen:(c,lift=0)=>viewer?.screen(c,lift),setTelemetry:row=>viewer?.setTelemetry(row),setAmbiente:a=>viewer?.setAmbiente(a),setQuality:v=>viewer?.setQuality(v),getQuality:()=>viewer?.getQuality?.()||'alta',ambiente:()=>viewer?.ambiente?.(),viewCamera:kind=>viewer?.view(kind),cancelInteraction:()=>viewer?.cancelInteraction(),setPanel,
 setStyle:value=>viewer?.setStyle(value),getStyle:()=>viewer?.getStyle?.()||'realista'};
sync(state);
/* Calidad del dibujo (alta: hierba, nubes, lluvia y goteo; ligera: sin ellos). Se recuerda y baja sola si el equipo va lento. */
function paintQuality(v){for(const b of document.querySelectorAll('[data-calidad]'))b.setAttribute('aria-pressed',String(b.dataset.calidad===v))}
document.addEventListener('click',e=>{const b=e.target.closest?.('[data-calidad]');if(!b)return;window.FincaModelApp.setQuality(b.dataset.calidad);try{localStorage.setItem('riego.calidad3d',b.dataset.calidad)}catch{}paintQuality(b.dataset.calidad)});
document.addEventListener('calidad-automatica',e=>{paintQuality(e.detail);window.FincaEditor?.notice?.('La maqueta pasa a calidad ligera porque el dibujo iba lento. Puedes volver a «Alta» en las opciones de la vista.')});
window.addEventListener('vista-cambiada',()=>paintQuality(window.FincaModelApp.getQuality()));
document.addEventListener('toggle',e=>{if(e.target.id==='scene-options'||e.target.id==='gemelo-details')paintQuality(window.FincaModelApp.getQuality())},true);
})();
