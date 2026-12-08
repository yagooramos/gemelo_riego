/* Editor de fincas. La red hidráulica se calcula exclusivamente en el servicio. */
(() => {
'use strict';
const $=id=>document.getElementById(id), clone=x=>structuredClone(x);
const num=(x,n=1)=>Number(x).toLocaleString('es-ES',{minimumFractionDigits:n,maximumFractionDigits:n});
const uid=prefix=>prefix+crypto.randomUUID().replaceAll('-','').slice(0,10);
const localEditor=document.body.dataset.editor==='local', Terrain=window.TerrenoLocal;
const draftKey=localEditor?'riego-finca-metros-borrador':'riego-finca-borrador';
const isLocal=project=>project.sistema_coordenadas==='local_m';
const blank=()=>({nombre:'Mi finca',nodos:[],tuberias:[],limite:[],escenario:clone(window.RiegoConfig.escenario)});
let p=blank(), selected=null, mode='select', draft=[], startNode=null, undo=[], markers=[], handles=[];
let loaded=false, serial=0, result=null, stale=true, profileData=null, profilePipe=null, pumps=[], busy=false;
let dirty=false,projectEpoch=0,saveFlight=null,navigating=false,modelBusy=false;
let redo=[],inspectorBaseline='',applying=false,autosaveTimer=null,autosavePaused=false,resultKey=null,pendingDraftInspector=null;
const Core=window.FincaCore;let validatedGeometryKey=null;
const geometryKey=p=>JSON.stringify([p.limite,p.nodos.map(n=>[n.id,n.coordenadas]),p.tuberias.map(t=>[t.id,t.coordenadas,t.longitud_manual_m])]);
function validatedMeasures(v){validatedGeometryKey=geometryKey(v);if(geometryKey(p)!==validatedGeometryKey)return;p.superficie_m2=v.superficie_m2;for(const t of p.tuberias){const source=v.tuberias.find(x=>x.id===t.id);if(source){t.longitud_mapa_m=source.longitud_mapa_m;t.longitud_calculo_m=source.longitud_calculo_m}}}
const sources=['pipes','zones','boundary','draft'];
// Fuentes separadas para que el sombreado y el terreno gestionen sus teselas.
const demSpec={type:'raster-dem',tiles:[location.origin+'/api/terreno/tiles/{z}/{x}/{y}.webp'],tileSize:512,encoding:'terrarium',maxzoom:16,attribution:'Terreno © <a href="https://mapterhorn.com/attribution/">Mapterhorn y fuentes</a> · respaldo <a href="https://github.com/tilezen/joerd/blob/master/docs/attribution.md">Mapzen/AWS y proveedores</a>'};
const map=localEditor?null:new maplibregl.Map({container:'map',center:[-5.9,41.3],zoom:5.6,maxZoom:18,
 style:{version:8,sources:{
  plano:{type:'raster',tiles:['https://www.ign.es/wmts/ign-base?SERVICE=WMTS&VERSION=1.0.0&REQUEST=GetTile&LAYER=IGNBaseTodo&STYLE=default&FORMAT=image/jpeg&TILEMATRIXSET=GoogleMapsCompatible&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}'],tileSize:256,attribution:'© <a href="https://www.ign.es">IGN / SCNE</a>'},
  foto:{type:'raster',tiles:['https://www.ign.es/wmts/pnoa-ma?SERVICE=WMTS&VERSION=1.0.0&REQUEST=GetTile&LAYER=OI.OrthoimageCoverage&STYLE=default&FORMAT=image/jpeg&TILEMATRIXSET=GoogleMapsCompatible&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}'],tileSize:256,attribution:'PNOA · CC BY 4.0 IGN / SCNE'},
  dem:demSpec, shade:clone(demSpec)
 },layers:[{id:'background',type:'background',paint:{'background-color':'#879579'}},
 {id:'plano',type:'raster',source:'plano',paint:{'raster-opacity':.85}},
 {id:'foto',type:'raster',source:'foto',layout:{visibility:'none'}},
 {id:'hillshade',type:'hillshade',source:'shade',paint:{'hillshade-exaggeration':.5,'hillshade-shadow-color':'#163527','hillshade-highlight-color':'#f4f0c6'}}],terrain:{source:'dem',exaggeration:1}},
 attributionControl:true,maxTileCacheSize:120});
if(map){map.addControl(new maplibregl.NavigationControl(),'top-right');map.addControl(new maplibregl.ScaleControl({unit:'metric'}));}
let noticeTimer=null;
const notice=(text,error=false)=>{const box=$('notice');if(!box)return;clearTimeout(noticeTimer);($('notice-text')||box).textContent=text;box.classList.toggle('error',error);box.hidden=!text;box.setAttribute('role',error?'alert':'status');if(text&&!error)noticeTimer=setTimeout(()=>{box.hidden=true},6500)};
$('notice-close')?.addEventListener('click',()=>{clearTimeout(noticeTimer);$('notice').hidden=true});
const BOMBA_DEFECTO=window.RiegoConfig.bomba_defecto||'demo_150',ZONA_DEFECTO=window.RiegoConfig.zona_defecto||{caudal_m3h:1,presion_bar:2,presion_max_bar:6};
const fileName=(text,ext)=>(String(text||'finca').normalize('NFD').replace(/\p{Diacritic}/gu,'').replace(/[^\w\- ]+/g,'').trim().replace(/\s+/g,'_').slice(0,60)||'finca')+ext;
const feature=(geometry,properties={})=>({type:'Feature',geometry,properties});
const fc=features=>({type:'FeatureCollection',features});
const closed=points=>points.length?[...points,points[0]]:[];
const distance=(a,b)=>localEditor?Math.hypot(b[0]-a[0],b[1]-a[1]):new maplibregl.LngLat(...a).distanceTo(new maplibregl.LngLat(...b));
const length=points=>points.slice(1).reduce((s,b,i)=>s+distance(points[i],b),0);
function area(points){if(localEditor)return window.FincaGeometria.area(points);let s=0;for(let i=0;i<points.length;i++){const a=points[i],b=points[(i+1)%points.length];s+=(b[0]-a[0])*Math.PI/180*(2+Math.sin(a[1]*Math.PI/180)+Math.sin(b[1]*Math.PI/180))}return Math.abs(s*6371008.8**2/2)}
async function api(path,data){
 const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),path.includes('maqueta')?120000:90000);
 try{const r=await fetch(path,{...(data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}),signal:controller.signal});let body;try{body=await r.json()}catch{throw Error('El servicio no ha devuelto una respuesta válida. Comprueba que sigue abierto.')}if(!r.ok)throw Error(body.error||'No se pudo completar la operación');return body}
 catch(error){if(error.name==='AbortError')throw Error('Se agotó el tiempo de espera. Comprueba el servicio antes de repetir; una operación enviada puede haberse completado.');if(error instanceof TypeError)throw Error('No se pudo contactar con el servicio. Mantén abierto Iniciar_Gemelo.cmd y vuelve a intentarlo.');throw error}finally{clearTimeout(timeout)}
}
function inspectorValues(){return [...$('inspector-form').querySelectorAll('input,select')].filter(i=>!i.readOnly).map(i=>({id:i.id,value:i.value,checked:i.checked}))}
function refreshInspectorValues(){
 const previous=JSON.parse(inspectorBaseline||'[]'), values=inspectorValues();
 const edits=values.filter((value,index)=>JSON.stringify(value)!==JSON.stringify(previous[index]));
 const focused=document.activeElement?.id, form=$('inspector-form');
 const expanded=new Set([...form.querySelectorAll('details')].filter(el=>el.open).map(el=>el.querySelector('summary')?.textContent));
 renderInspector();
 for(const group of form.querySelectorAll('details')){
  group.open=expanded.has(group.querySelector('summary')?.textContent);
 }
 for(const edit of edits){
  const field=$(edit.id);
  if(field){field.value=edit.value;field.checked=edit.checked;}
 }
 if(edits.length){$(focused)?.focus({preventScroll:true});persistDraft();window.FincaUX?.sync()}
}
function inspectorPending(){return !!selected&&JSON.stringify(inspectorValues())!==inspectorBaseline}
function commitInspector(){if(applying||!inspectorPending())return true;return applyElement()===true}
function commitSettings(){
 const inputs=['duration','water-budget','power-limit'];if(inputs.some(id=>!$(id).reportValidity())){notice('Revisa la duración, el agua máxima del riego y el filtro de potencia.',true);return false}
 const values={minutos:Number($('duration').value),presupuesto_m3:Number($('water-budget').value),potencia_max_kw:$('power-limit').value===''?null:Number($('power-limit').value)},pump=$('pump-model').value||p.bomba_seleccionada||BOMBA_DEFECTO;
 if(Object.entries(values).some(([k,v])=>(p.escenario[k]??null)!==v)||(p.bomba_seleccionada||BOMBA_DEFECTO)!==pump){before();Object.assign(p.escenario,values);p.bomba_seleccionada=pump;changed()}return true;
}
function persistDraft(){
 const values=inspectorPending()?{selected,values:inspectorValues()}:null;
 let ok=false;try{ok=Core.storageWrite(localStorage,draftKey,Core.envelope(p,dirty,values))}catch{}
 const status=$('draft-state');if(status){status.textContent=ok?(dirty?'Los cambios sin guardar se conservan en este navegador si lo cierras.':''):'Este navegador no deja guardar un borrador: pulsa Guardar o exporta tu diseño para no perder cambios.';status.classList.toggle('error',!ok)}return ok;
}
function scheduleSave(){clearTimeout(autosaveTimer);if(p.id&&!autosavePaused)autosaveTimer=setTimeout(()=>{if(dirty&&!inspectorPending()&&mode==='select'&&!busy&&!navigating&&!modelBusy)saveProject(true)},5000)}
function before(){undo.push(clone(p));redo=[];if(undo.length>30)undo.shift()}
function sceneProject(){return p.terreno?{...p,maqueta:Terrain.model(p.terreno)}:p}
function syncLocalHeights(){
 if(!p.terreno)return;
 for(const n of p.nodos){
  n.cota_m=Terrain.cota(p.terreno,...n.coordenadas);
  n.fuente='Bloque de terreno';n.datum='LOCAL';
 }
}
function changed(markDirty=true){
 syncLocalHeights();
 if(markDirty)dirty=true;serial++;const invalid=!result||Core.hydraulicKey(p)!==resultKey;
 stale=invalid;if(invalid){profileData=null;profilePipe=null;$('apply-profile').disabled=true;$('profile-chart').replaceChildren();$('warnings').replaceChildren();$('water-history').hidden=true;for(const id of ['metrics','zone-results','pump-results'])$(id).classList.add('stale');$('download-inp').disabled=true;$('download-result').disabled=true}else renderResults();
 $('project-state').textContent=p.id?'Revisión '+p.revision+' · '+(dirty?'cambios sin guardar':'guardada'):(dirty?'Sin guardar · con cambios':'Copia sin guardar');tankSummary();persistDraft();draw();if(markDirty)scheduleSave();
}
function node(id){return p.nodos.find(n=>n.id===id)}
function pipe(id){return p.tuberias.find(n=>n.id===id)}
function syncEnds(n){for(const t of p.tuberias){if(t.desde===n.id)t.coordenadas[0]=[...n.coordenadas];if(t.hasta===n.id)t.coordenadas[t.coordenadas.length-1]=[...n.coordenadas]}}
function listButton(text,id){const b=document.createElement('button');b.type='button';b.textContent=text;b.dataset.element=id;b.classList.toggle('selected',selected===id);b.onclick=()=>select(id);return b}
function draw(){window.FincaEnsayo?.syncOverlay();window.FincaUX?.sync();drawingControls();window.FincaModelApp?.sync({project:sceneProject(),selected,mode,draft,startNode,result:stale?null:result,dirty});
 window.FincaTerrenoEditor?.sync(p);
 if(!loaded)return;
 if(map){
 for(const key of sources)if(!map.getSource(key))return;
 const zr=new Map(!stale&&result?result.principal.zonas.map(z=>[z.id,z]):[]);
 map.getSource('zones').setData(fc(p.nodos.filter(n=>n.tipo==='zona'&&n.poligono?.length>=3).map(n=>feature({type:'Polygon',coordinates:[closed(n.poligono)]},{id:n.id,color:zr.has(n.id)?(zr.get(n.id).cumple?'#76c696':'#ebad63'):'#8bc991',selected:n.id===selected?1:0}))));
 map.getSource('pipes').setData(fc(p.tuberias.map(t=>{const pts=clone(t.coordenadas);if(node(t.desde))pts[0]=node(t.desde).coordenadas;if(node(t.hasta))pts[pts.length-1]=node(t.hasta).coordenadas;return feature({type:'LineString',coordinates:pts},{id:t.id,selected:t.id===selected?1:0})})));
 map.getSource('boundary').setData(fc(p.limite.length>=3?[feature({type:'Polygon',coordinates:[closed(p.limite)]})]:[]));
 map.getSource('draft').setData(fc(draft.length>=2?[feature({type:'LineString',coordinates:draft})]:[]));
 markers.forEach(m=>m.remove());markers=[];
 for(const n of p.nodos){const el=document.createElement('button');el.className='equipment '+n.tipo+(selected===n.id?' selected':'');el.type='button';el.title=n.nombre;el.setAttribute('aria-label',n.nombre||n.id);el.dataset.node=n.id;el.textContent=n.tipo==='bomba'?'B':n.tipo==='deposito'?'D':n.tipo==='zona'?'Z':'';
  if(n.tipo!=='union'){const lab=document.createElement('span');lab.className='equipment-label';lab.textContent=n.nombre;el.append(lab)}
  el.addEventListener('click',e=>{e.stopPropagation();clickedNode(n.id)});
  const m=new maplibregl.Marker({element:el,draggable:mode==='select',opacityWhenCovered:1}).setLngLat(n.coordenadas).addTo(map);
  m.on('dragstart',before);m.on('dragend',()=>moveElement(n.id,m.getLngLat().toArray(),null,false));markers.push(m);
 }
 drawHandles();}
 $('elements').replaceChildren(...p.nodos.map(n=>listButton((n.tipo==='deposito'?'◉ ':n.tipo==='bomba'?'◆ ':n.tipo==='zona'?'▧ ':'● ')+(n.nombre||n.id),n.id)),...p.tuberias.map(t=>listButton('⌁ '+(t.nombre||t.id),t.id)));
 const measured=validatedGeometryKey===geometryKey(p),knownArea=measured&&Number.isFinite(p.superficie_m2);$('area-value').textContent=p.limite.length>=3?(knownArea?'':'≈ ')+num((knownArea?p.superficie_m2:area(p.limite))/10000,3)+' ha':'Finca sin delimitar';
 $('length-value').textContent=(measured?'':'≈ ')+num(p.tuberias.reduce((a,t)=>a+(t.longitud_manual_m??(measured?t.longitud_calculo_m:null)??length(t.coordenadas)),0),0)+' m de tuberías';$('node-value').textContent=p.nodos.length+' equipos';
}
function drawHandles(){handles.forEach(m=>m.remove());handles=[];if(mode!=='select')return;
 const n=node(selected),t=pipe(selected);const points=n?.poligono||t?.coordenadas;if(!points)return;
 points.forEach((point,index)=>{if(t&&(index===0||index===points.length-1))return;const el=document.createElement('div');el.className='vertex';el.title='Arrastrar vértice';const m=new maplibregl.Marker({element:el,draggable:true}).setLngLat(point).addTo(map);m.on('dragstart',before);m.on('dragend',()=>moveElement(selected,m.getLngLat().toArray(),index,false));handles.push(m)});
}
function drawingControls(){
 const tracing=mode==='limite';$('boundary-guide').hidden=!tracing;$('finish-drawing').disabled=!tracing||draft.length<3;$('undo-boundary-point').disabled=!draft.length;
 if(tracing)$('boundary-progress').textContent=draft.length===0?'Marca la primera esquina. Puedes mover o girar el mapa.':draft.length<3?draft.length+' punto'+(draft.length===1?'':'s')+' · añade '+(3-draft.length)+' para cerrar el contorno.':draft.length+' puntos · termina el contorno o sigue añadiendo esquinas.';
}
$('undo-boundary-point').onclick=()=>{if(mode==='limite'&&draft.length){draft.pop();draw()}};
$('cancel-boundary').onclick=()=>{setTool('select');notice('Trazado cancelado. La finca conserva su contorno anterior.')};
function setTool(tool){if(!commitInspector())return false;if(tool==='limite'&&localEditor)return false;if(tool==='limite')map.stop();mode=tool;draft=[];startNode=null;document.querySelectorAll('[data-tool]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.tool===tool)));const tips={select:'Selecciona un equipo o tramo. Arrastra los equipos o los vértices para editar.',limite:'Marca el contorno de la finca. Termina con doble clic o con el botón.',zona:'Dibuja el contorno de la zona de riego y termina el trazado.',bomba:'Pulsa en el mapa para colocar la bomba. Solo una por proyecto.',deposito:'Pulsa para colocar el depósito. Su aspiración a la bomba se calcula por separado.',union:'Coloca una unión para conectar varios ramales.',tuberia:'Pulsa un equipo de salida (bomba, unión o zona), marca el recorrido y pulsa el equipo de llegada.'};$('tool-hint').textContent=tool==='select'&&document.body.dataset.workspace==='map'?'Explora el terreno. Pulsa Dibujar límite para marcar o cambiar su contorno.':tips[tool];if(map)map.getCanvas().style.cursor=tool==='select'?'grab':'crosshair';draw();return true}
function clickedNode(id){if(!commitInspector())return;if(mode==='tuberia'){const n=node(id);if(n.tipo==='deposito'){notice('Configura la aspiración en la bomba; la red dibujada empieza en su salida.',true);return}if(!startNode){startNode=id;draft=[clone(n.coordenadas)];notice('Marca los puntos del recorrido y pulsa otro equipo para conectar.');draw()}else if(startNode!==id){before();p.tuberias.push({id:uid('T'),nombre:'Tubería '+(p.tuberias.length+1),desde:startNode,hasta:id,coordenadas:[...draft,clone(n.coordenadas)],diametro_mm:32,rugosidad_mm:.01,perdidas_k:0,longitud_manual_m:null});const chosen=p.tuberias.at(-1).id;changed();setTool('select');select(chosen);notice('Tubería conectada. Puedes editar su diámetro, longitud y recorrido.')}}else{setTool('select');select(id)}}
function addNode(type,c,poly,extra={}){if(!commitInspector())return;const existing=(type==='deposito'||type==='bomba')&&p.nodos.find(n=>n.tipo===type);if(existing){setTool('select');select(existing.id);notice((type==='deposito'?'Ya hay un depósito':'Ya hay una bomba')+' en la finca: lo he seleccionado. Arrástralo para moverlo.');return}before();const id=uid(type==='zona'?'Z':type==='bomba'?'B':type==='deposito'?'D':'U');const n={id,tipo:type,nombre:type==='zona'?'Zona '+(p.nodos.filter(n=>n.tipo==='zona').length+1):type==='bomba'?'Bomba':type==='deposito'?'Depósito':'Unión '+(p.nodos.filter(n=>n.tipo==='union').length+1),coordenadas:c,cota_m:null,offset_m:0,fuente:'Pendiente de consultar',datum:'LOCAL'};
 if(type==='zona')Object.assign(n,{...window.FincaModelApp?.cropDefaults(),...extra,poligono:poly||[],caudal_m3h:extra.caudal_m3h??(localEditor&&poly?.length>2?Core.caudalSugerido(Core.areaLocal(poly)):ZONA_DEFECTO.caudal_m3h),presion_bar:extra.presion_bar??ZONA_DEFECTO.presion_bar,presion_max_bar:extra.presion_max_bar??ZONA_DEFECTO.presion_max_bar,activa:extra.activa??true});p.nodos.push(n);changed();setTool('select');select(id);fetchNode(id)}
function finish(){
 if(mode==='limite'||mode==='zona'){
  const points=clone(draft);if(points.length>1&&distance(points.at(-1),points.at(-2))<.1)points.pop();if(points.length>2&&distance(points[0],points.at(-1))<.1)points.pop();
  if(points.length<3){notice('Marca al menos tres puntos.',true);return}
  if(!window.FincaModelApp?.allowPolygon(points,mode))return;
  if(mode==='limite'){before();p.limite=points;changed();setTool('select');notice('Contorno preparado. Pulsa Guardar finca y abrir 3D para continuar.');window.FincaModelApp?.boundaryFinished()}
  else{const center=[points.reduce((a,b)=>a+b[0],0)/points.length,points.reduce((a,b)=>a+b[1],0)/points.length];addNode('zona',center,points)}
 }else if(mode==='tuberia')notice('Para terminar una tubería, pulsa su equipo de llegada.',true);
}
function groundClick(c){
 if(mode==='select')return;
 if(mode==='emisor'){
  const n=node(selected),G=window.FincaGeometria;
  if(!n?.poligono||!G.contains(c,n.poligono)){notice('Pulsa dentro de la zona para colocar su punto de conexión.',true);return}
  before();n.coordenadas=c;syncEnds(n);changed();setTool('select');select(n.id);
  notice('Punto de conexión colocado. Altura del terreno: '+num(n.cota_m)+' m.');return;
 }
 if(mode==='duplicar'){window.FincaEditor.placeDuplicate?.(c);return}
 if(!window.FincaModelApp?.allowPoint(c,mode))return;
 if(['bomba','deposito','union'].includes(mode)){addNode(mode,c);return}
 if(mode==='tuberia'&&!startNode){notice('Empieza pulsando el equipo del que sale la tubería.',true);return}
 if(draft.length<190){draft.push(c);draw()}
}
function zoneFrame(n){return sceneProject().maqueta?.marco||window.FincaGeometria.frame(n.poligono)}
function moveElement(id,c,vertex=null,record=true){
 if(!commitInspector())return false;
 const n=node(id),t=pipe(id);if(!n&&!t)return;
 const G=window.FincaGeometria;let poly=n?.poligono?.length>=3?clone(n.poligono):null;
 if(poly&&n.forma&&G.rectangleInfo(poly.map(c=>G.local(c,zoneFrame(n))))){
  const frame=zoneFrame(n),local=poly.map(c=>G.local(c,frame));
  if(vertex!==null){const resized=G.resizeRectangle(local,vertex,G.local(c,frame),false);if(!resized)return;poly=resized.map(c=>G.geografica(...c,frame))}
  else{const old=G.local(n.coordenadas,frame),next=G.local(c,frame);poly=local.map(a=>G.geografica(a[0]+next[0]-old[0],a[1]+next[1]-old[1],frame))}
 }else if(vertex!==null){if(poly)poly[vertex]=c}
 else if(n&&poly){const dx=c[0]-n.coordenadas[0],dy=c[1]-n.coordenadas[1];poly=poly.map(a=>[a[0]+dx,a[1]+dy])}
 if(poly&&!window.FincaModelApp?.allowPolygon(poly,'zona')){draw();return}
 if(n&&!window.FincaModelApp?.allowPoint(c,'equipo')){draw();return}
 if(t&&localEditor&&!window.FincaModelApp?.allowPoint(c,'equipo')){draw();return false}
 if(n&&poly&&vertex!==null&&localEditor&&!G.contains(n.coordenadas,poly)){notice('La nueva forma debe contener el punto de conexión. Muévelo antes de cambiar sus bordes.',true);draw();return false}
 if(record)before();
 if(vertex!==null){if(n&&poly){if(n.forma)n.forma='rectangulo';n.poligono=poly;if(!localEditor)n.coordenadas=[poly.reduce((a,p)=>a+p[0],0)/poly.length,poly.reduce((a,p)=>a+p[1],0)/poly.length]}else if(t)t.coordenadas[vertex]=c}
 else if(n){n.coordenadas=c;if(poly)n.poligono=poly}
 if(n){if(n.cota_m!==null)n.cota_anterior={valor:n.cota_m,fuente:n.fuente,datum:n.datum};n.cota_m=null;n.cota_version=(n.cota_version||0)+1;n.fuente='Posición nueva; pendiente';syncEnds(n)}
 changed();select(id);if(n)fetchNode(id);
}
function addZone(points,shape='rectangulo',extra={}){if(!commitInspector())return false;
 if(shape!=='rectangulo'||!window.FincaModelApp?.allowPolygon(points,'zona'))return false;
 const center=[points.reduce((a,c)=>a+c[0],0)/4,points.reduce((a,c)=>a+c[1],0)/4];
 addNode('zona',center,points,{...extra,forma:shape});notice('Zona creada. Puedes moverla o ajustar sus medidas y giro en Propiedades.');return true;
}
map?.on('load',()=>{loaded=true;for(const key of sources)map.addSource(key,{type:'geojson',data:fc([])});
 map.addLayer({id:'boundary-fill',type:'fill',source:'boundary',paint:{'fill-color':'#d1e4b8','fill-opacity':.06}});
 map.addLayer({id:'boundary-line',type:'line',source:'boundary',paint:{'line-color':'#ebdfaa','line-width':2,'line-dasharray':[4,2]}});
 map.addLayer({id:'zones-fill',type:'fill',source:'zones',paint:{'fill-color':['get','color'],'fill-opacity':.3}});
 map.addLayer({id:'zones-line',type:'line',source:'zones',paint:{'line-color':['get','color'],'line-width':['case',['==',['get','selected'],1],4,2]}});
 map.addLayer({id:'pipes-line',type:'line',source:'pipes',paint:{'line-color':['case',['==',['get','selected'],1],'#ffd99a','#80d8f4'],'line-width':['case',['==',['get','selected'],1],6,4]}});
 map.addLayer({id:'draft-line',type:'line',source:'draft',paint:{'line-color':'#fff0b2','line-width':3,'line-dasharray':[2,2]}});
 restoreDraft();
});
function restoreDraft(){
 try{const saved=localStorage.getItem(draftKey);if(saved){const d=Core.decodeDraft(saved);p=d.project;dirty=d.dirty;if(!dirty)validatedMeasures(p);pendingDraftInspector=d.inspector;fillSettings();fit();notice(d.dirty||d.inspector?'Cambios recuperados del borrador local'+(d.fecha?' del '+new Date(d.fecha).toLocaleString('es-ES'):'')+'. Guarda para conservarlos.':p.id?'Se ha abierto tu última finca, «'+p.nombre+'».':'');if(pendingDraftInspector&&p.nodos.concat(p.tuberias).some(x=>x.id===pendingDraftInspector.selected)){selected=pendingDraftInspector.selected;renderInspector();for(const v of pendingDraftInspector.values){const i=$(v.id);if(i){i.value=v.value;if(i.type==='checkbox')i.checked=v.checked}}}}}catch(e){notice('No se pudo recuperar el borrador local. Tus fincas guardadas siguen en el servicio.',true)}syncLocalHeights();draw();refreshProjects();
}
if(localEditor)document.addEventListener('DOMContentLoaded',async()=>{
 loaded=true;restoreDraft();
 const params=new URLSearchParams(location.search),id=params.get('finca');
 if(id){
  if(p.id!==id&&!await loadFarm(id))return;
  if(['diseno','gemelo'].includes(params.get('vista')))await window.FincaModelApp?.openFarm();
 }else if(params.has('nueva'))$('new-project').click();  // un clic de verdad: así «Mis fincas» sabe que se pidió el formulario
 else if(params.has('ejemplo'))await window.FincaModerno?.openExample('ejemplo');
 else if(params.has('plantilla'))await window.FincaModerno?.openExample(params.get('plantilla'));
 if(id||params.has('nueva')||params.has('ejemplo')||params.has('plantilla'))history.replaceState(null,'','/finca');
},{once:true});
if(document.body.dataset.editor)for(const link of [document.querySelector('.brand')].filter(Boolean))link.onclick=async event=>{
 if(event.button!==0||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
 event.preventDefault();
 if(await leaveCurrent())location.assign('/');
};
let mapErrors=0;map?.on('error',e=>{if($('basemap').value!=='local'&&++mapErrors===1){$('map-state').textContent='Alguna capa no está disponible';console.warn('Fuente de mapa no disponible:',e.error?.message)}});
map?.on('mousemove',e=>{$('map-pointer').textContent=e.lngLat.lat.toFixed(5)+', '+e.lngLat.lng.toFixed(5)});
map?.on('click',e=>{if(!loaded||e.originalEvent.target.closest('.maplibregl-marker'))return;
 if(mode==='select'){const hit=map.queryRenderedFeatures(e.point,{layers:['pipes-line','zones-fill']})[0];if(hit)select(hit.properties.id);return}
 groundClick(e.lngLat.toArray());
});
map?.on('dblclick',e=>{if(mode==='limite'||mode==='zona'){e.preventDefault();if(draft.length>1&&distance(draft.at(-1),draft.at(-2))<.1)draft.pop();finish()}});
document.addEventListener('keydown',e=>{if(['INPUT','SELECT','TEXTAREA'].includes(e.target.tagName))return;if(e.key==='Escape')setTool('select');if(e.key==='Enter'&&!(document.body.dataset.workspace==='model'&&mode==='zona'))finish()});
document.querySelectorAll('[data-tool]').forEach(b=>b.onclick=()=>setTool(b.dataset.tool));$('finish-drawing').onclick=finish;
function historyStep(forward=false){if(!commitInspector())return;const source=forward?redo:undo,target=forward?undo:redo;if(!source.length)return;window.FincaModelApp?.cancelInteraction?.();target.push(clone(p));const identity={id:p.id,revision:p.revision};p=source.pop();if(identity.id)Object.assign(p,identity);selected=null;draft=[];startNode=null;fillSettings();changed();renderInspector();notice(forward?'Cambio rehecho.':'Cambio deshecho.')}
$('undo').onclick=()=>historyStep();
function field(label,key,value,{min,max,step='any',type='number',readOnly=false,ayuda=null}={}){const lab=document.createElement('label');lab.textContent=label;if(ayuda)lab.dataset.ayuda=ayuda;const input=document.createElement('input');input.id='edit-'+key;input.dataset.key=key;input.type=type;if(type==='checkbox')input.checked=!!value;else input.value=value??'';if(min!==undefined)input.min=min;if(max!==undefined)input.max=max;if(type==='number')input.step=step;input.readOnly=readOnly;lab.append(input);$('inspector-form').append(lab);return input}
function select(id){if(!commitInspector())return false;selected=id;profileData=null;profilePipe=null;$('apply-profile').disabled=true;$('fetch-profile').disabled=!pipe(id);$('profile-title').textContent=pipe(id)?(pipe(id).nombre||id):'Selecciona una tubería.';$('profile-chart').replaceChildren();draw();renderInspector();return true}
function renderInspector(){const n=node(selected),t=pipe(selected),f=$('inspector-form');f.replaceChildren();$('delete-element').hidden=!(n||t);$('inspector-result').textContent='';
 if(!n&&!t){const empty=!p.nodos.length;$('inspector-title').textContent=empty?'Aún no hay elementos':'Ningún elemento seleccionado';$('inspector-sub').textContent=empty?'Añádelos con la barra de herramientas de la maqueta.':'Selecciona un elemento en la maqueta o en la lista para ver sus datos.';inspectorBaseline=JSON.stringify(inspectorValues());window.FincaUX?.sync();return}
 const x=n||t;$('inspector-title').textContent=x.nombre||x.id;$('inspector-sub').textContent=inspectorSubtitle(n,t);
 field('Nombre','nombre',x.nombre,{type:'text'});
 if(n){
  const prefix=n.tipo==='zona'?'Punto de conexión · ':'Posición · ';
  field(localEditor?prefix+'X (m)':'Longitud (°)','lon',n.coordenadas[0],{min:localEditor?0:-180,max:localEditor?p.terreno.largo_m:180,ayuda:n.tipo==='zona'?'punto_conexion':null});
  field(localEditor?prefix+'Y (m)':'Latitud (°)','lat',n.coordenadas[1],{min:localEditor?0:-80,max:localEditor?p.terreno.ancho_m:80});
  const ground=field('Altura del terreno (m)','cota_m',n.cota_m,{min:-500,max:9000,readOnly:localEditor,ayuda:'altura_terreno'});
  const offset=field('Altura del equipo sobre el suelo (m)','offset_m',n.offset_m??0,{min:-500,max:500,ayuda:'altura_equipo'});
  if(localEditor){
   const elevation=document.createElement('output');
   elevation.className='field-note';offset.parentElement.append(elevation);
   const preview=()=>{
    const z=Terrain.cota(p.terreno,$('edit-lon').valueAsNumber,$('edit-lat').valueAsNumber);
    ground.value=z??'';
    elevation.textContent=z===null?'':'Altura total para el cálculo: '+num(z+(offset.valueAsNumber||0),2)+' m (terreno + equipo)';
   };
   for(const input of [$('edit-lon'),$('edit-lat'),offset])input.addEventListener('input',preview);
   elevation.textContent='Altura total para el cálculo: '+num(n.cota_m+(n.offset_m||0),2)+' m (terreno + equipo)';
  }
  const lab=document.createElement('label');lab.textContent='Referencia de las alturas';const s=document.createElement('select');s.id='edit-datum';for(const [v,text]of [['LOCAL','Referencia local manual'],['IGN_MDT05','IGN MDT05'],['MAPTERHORN','Mapterhorn']]){const o=document.createElement('option');o.value=v;o.textContent=text;s.append(o)}s.value=n.datum||'LOCAL';lab.append(s);if(!localEditor)f.append(lab);
  if(n.tipo==='zona'&&localEditor){
   const b=document.createElement('button');b.type='button';b.id='place-emitter';b.textContent='Colocar el punto de conexión en la vista';
   b.onclick=()=>window.FincaModelApp?.chooseTool('emisor');f.append(b);
  }
  if(n.tipo==='zona'){window.FincaModelApp?.cropInspector(n,f,field);const q=field('Caudal de la zona (m³/h)','caudal_m3h',n.caudal_m3h??ZONA_DEFECTO.caudal_m3h,{min:.001,max:500,ayuda:'caudal'});zoneFlowNote(n,q);field('Presión que necesitan los goteros (bar)','presion_bar',n.presion_bar??ZONA_DEFECTO.presion_bar,{min:.1,max:20,ayuda:'presion'});field('Presión máxima de los goteros (bar)','presion_max_bar',n.presion_max_bar??ZONA_DEFECTO.presion_max_bar,{min:.1,max:30,ayuda:'presion_maxima'});field('Riega en este cálculo','activa',n.activa??true,{type:'checkbox'});const note=document.createElement('p');note.className='field-note';note.id='zone-hydraulics-note';note.dataset.ayuda='gotero_equivalente';note.textContent='Los goteros de la zona se calculan juntos: su caudal crece con la presión (no autocompensantes).';f.append(note)}
  if(n.tipo==='deposito'){for(const [key,label,min,max]of [['capacidad_m3','Capacidad (m³)',.01,100000],['agua_m3','Agua al empezar (m³)',0,100000],['reserva_m3','Reserva que no se usa (m³)',0,100000],['altura_deposito_m','Altura del agua con el depósito lleno (m)',.1,50]])field(label,key,p.escenario[key],{min,max,ayuda:key==='reserva_m3'?'reserva':null})}
  if(n.tipo==='bomba'){
   pumpModelField(f);
   const tank=p.nodos.find(item=>item.tipo==='deposito');
   if(localEditor){
    const l=field('Longitud de aspiración medida (m; opcional)','aspiracion_longitud_m',p.escenario.aspiracion_longitud_m,{min:.05,max:100000});
    if(tank){const note=document.createElement('small');note.textContent='En línea recta, estimación en planta: '+num(distance(tank.coordenadas,n.coordenadas),1)+' m.';l.parentElement.append(note)}
   }
   field('Diámetro interior de aspiración (mm)','aspiracion_mm',p.escenario.aspiracion_mm??50,{min:10,max:1000,ayuda:'aspiracion'});field('Pérdidas locales de aspiración K','aspiracion_k',p.escenario.aspiracion_k??2,{min:0,max:10000,ayuda:'perdidas_k'})}
 }else{const d=field('Diámetro interior (mm)','diametro_mm',t.diametro_mm,{min:5,max:1000,ayuda:'diametro'});const hint=document.createElement('small');hint.className='field-note';hint.textContent='Tubería de goteo de PE: de 16 a 63 mm. Si dudas, 32 mm.';d.parentElement.append(hint);field('Rugosidad absoluta (mm)','rugosidad_mm',t.rugosidad_mm??.01,{min:.0001,max:10,ayuda:'rugosidad'});field('Pérdidas locales K','perdidas_k',t.perdidas_k??0,{min:0,max:10000,ayuda:'perdidas_k'});field('Longitud medida (m; opcional)','longitud_manual_m',t.longitud_manual_m,{min:.05,max:100000});const note=document.createElement('p');note.className='field-note';note.id='pipe-length-note';note.textContent=(localEditor?'Recorrido en planta (estimación) · ':'Recorrido en mapa ≈ ')+num(length(t.coordenadas),1)+' m. Vacía la longitud medida para usar el trazado. Los extremos siguen a sus equipos.';f.append(note)}
 window.FincaModelApp?.organizeInspector(n,f,t);
 if(result&&!stale){const z=result.principal.zonas.find(z=>z.id===selected),tr=result.principal.tuberias.find(t=>t.id===selected);if(z)$('inspector-result').textContent=num(z.presion_min_bar,2)+'–'+num(z.presion_max_bar,2)+' bar · '+num(z.caudal_inicial_m3h,2)+' m³/h';if(tr)$('inspector-result').textContent=num(tr.longitud_m,1)+' m · '+num(tr.caudal_m3h,2)+' m³/h · pérdida '+num(tr.perdida_m,2)+' m'}
 inspectorBaseline=JSON.stringify(inspectorValues());window.FincaUX?.sync();
}
$('inspector-form').onsubmit=e=>{e.preventDefault();applyElement()};
function applyElement(){
 const invalid=$('inspector-form').querySelector(':invalid');if(invalid){for(let ancestor=invalid.parentElement;ancestor;ancestor=ancestor.parentElement)if(ancestor.tagName==='DETAILS')ancestor.open=true;window.FincaModelApp?.setPanel?.(true)}
 if(!$('inspector-form').reportValidity()){notice('Revisa los campos señalados en Propiedades antes de continuar.',true);return false;}
 const n=node(selected),t=pipe(selected);if(!n&&!t)return false;
 const values={};$('inspector-form').querySelectorAll('input,select[data-key]').forEach(i=>values[i.dataset.key]=i.type==='checkbox'?i.checked:i.type==='number'?(i.value===''?null:i.valueAsNumber):i.value);
 if(n&&(!Number.isFinite(values.lon)||!Number.isFinite(values.lat))){notice('Introduce coordenadas válidas.',true);return}
 const moved=n&&(n.coordenadas[0]!==values.lon||n.coordenadas[1]!==values.lat),manual=n&&!localEditor&&(n.cota_m!==values.cota_m||n.datum!==$('edit-datum').value);
 let poly=n?.poligono?.length>=3?clone(n.poligono):null;
 if(n&&poly){
  const G=window.FincaGeometria,frame=zoneFrame(n);
  if(n.forma&&values.ancho_zona_m!==undefined){
   const oldShape=G.rectangleInfo(poly.map(c=>G.local(c,frame)));
   const center=localEditor?oldShape.center:G.local([values.lon,values.lat],frame);
   const shape=G.rectangle(center,values.ancho_zona_m,values.largo_zona_m,values.giro_zona_grados);
   if(!shape){notice('Introduce medidas válidas: el lado mínimo es 0,5 m.',true);return}poly=shape.map(c=>G.geografica(...c,frame));
  }else if(moved&&!localEditor){const old=G.local(n.coordenadas,frame),next=G.local([values.lon,values.lat],frame);poly=poly.map(c=>{const q=G.local(c,frame);return G.geografica(q[0]+next[0]-old[0],q[1]+next[1]-old[1],frame)})}
  if(localEditor&&!G.contains([values.lon,values.lat],poly)){notice('Coloca el punto de conexión dentro de su zona.',true);return false}
  if(!window.FincaModelApp?.allowPolygon(poly,'zona'))return;
 }
 if(moved&&!window.FincaModelApp?.allowPoint([values.lon,values.lat],'equipo'))return;
 before();const x=n||t;x.nombre=String(values.nombre||x.id).slice(0,80);
 if(n){
  n.coordenadas=[values.lon,values.lat];if(poly){n.poligono=poly;if(n.forma)n.forma='rectangulo'}
  if(manual||moved)n.cota_version=(n.cota_version||0)+1;
  n.cota_m=moved&&!manual?null:values.cota_m;
  if(manual)n.fuente='Manual · por contrastar';else if(moved)n.fuente='Posición nueva; pendiente';
  n.offset_m=values.offset_m??0;n.datum=localEditor?'LOCAL':$('edit-datum').value;
  for(const key of ['caudal_m3h','presion_bar','presion_max_bar','activa','separacion_filas_m','separacion_plantas_m','orientacion_grados'])if(key in values)n[key]=values[key];
  if('cultivo' in values){const aspect=window.RiegoConfig.aspecto_cultivo||{};n.agronomia={...(n.agronomia||{}),cultivo:values.cultivo};n.cultivo=aspect[values.cultivo]||'hortaliza'}
  if(['agr_suelo','agr_zr','agr_siembra','agr_mojada'].some(k=>k in values)){const a={...(n.agronomia||{})};for(const [key,field]of [['agr_suelo','suelo'],['agr_zr','zr'],['agr_siembra','inicio_cultivo'],['agr_mojada','superficie_mojada_m2']])if(key in values){const v=values[key];if(v!==null&&v!=='')a[field]=v;else delete a[field]}if(Object.keys(a).length)n.agronomia=a;else delete n.agronomia}
  for(const key of ['capacidad_m3','agua_m3','reserva_m3','altura_deposito_m','aspiracion_mm','aspiracion_k','aspiracion_longitud_m'])if(key in values)p.escenario[key]=values[key];
  syncEnds(n);if(moved&&!manual)fetchNode(n.id);
 }else for(const key of ['diametro_mm','rugosidad_mm','perdidas_k','longitud_manual_m'])t[key]=values[key];
 applying=true;try{changed();renderInspector()}finally{applying=false}return true;
}
// Los cambios de Propiedades se aplican solos al salir de cada campo: un paso de deshacer por cambio.
// Se espera a que el foco pase al campo siguiente para devolvérselo tras redibujar el panel, con su selección:
// al llegar con Tab el texto queda seleccionado y lo que se escriba lo sustituye, no se añade detrás.
$('inspector-form').addEventListener('change',event=>{
 if(!event.target.dataset?.key)return;
 setTimeout(()=>{
  if(!inspectorPending())return;
  const active=document.activeElement,id=active?.id,panel=$('farm-side-panel'),top=panel?.scrollTop;
  let range=null;try{if(typeof active?.selectionStart==='number')range=[active.selectionStart,active.selectionEnd,active.selectionDirection]}catch{}
  if(applyElement()&&id&&$(id)&&$(id)!==document.activeElement){
   const next=$(id);next.focus({preventScroll:true});
   // Los campos numéricos no dejan leer la selección: se selecciona su valor, como hace Tab.
   try{if(range)next.setSelectionRange(...range);else if(next.type==='number')next.select()}catch{}
  }
  if(panel)panel.scrollTop=top;
 },0);
});
function inspectorSubtitle(n,t){
 const nameOf=id=>{const x=node(id);return x?(x.nombre||x.id):id};
 if(t)return nameOf(t.desde)+' → '+nameOf(t.hasta)+' · '+num(length(t.coordenadas),1)+' m';
 if(!localEditor)return (n.fuente||'Altura sin origen')+' · '+(n.datum||'Sin referencia');
 if(n.tipo==='zona'){const crop=window.RiegoConfig.agronomia?.cultivos?.[n.agronomia?.cultivo]||'';return 'Zona de riego'+(crop?' · '+crop:'')+' · '+num(Core.areaLocal(n.poligono),0)+' m²'}
 if(n.tipo==='deposito')return 'Depósito · '+num(p.escenario.capacidad_m3??10,1)+' m³';
 if(n.tipo==='bomba')return 'Bomba · '+($('pump-model').selectedOptions[0]?.textContent||'');
 return 'Unión de tuberías';
}
// Nota viva bajo el caudal: lámina en mm/h sobre la superficie (o la superficie mojada) y litros por hora.
function zoneFlowNote(n,input){
 const note=document.createElement('small');note.className='field-note';input.parentElement.append(note);
 const area=()=>{const wet=$('edit-agr_mojada')?.valueAsNumber,w=$('edit-ancho_zona_m')?.valueAsNumber,d=$('edit-largo_zona_m')?.valueAsNumber;
  return Number.isFinite(wet)&&wet>0?[wet,'mojados']:Number.isFinite(w*d)&&w*d>0?[w*d,'']:[localEditor&&n.poligono?.length>2?Core.areaLocal(n.poligono):n.superficie_m2,'']};
 const update=()=>{const q=input.valueAsNumber,[a,kind]=area();note.textContent=Number.isFinite(q)&&a>0?'≈ '+num(q/a*1000,q/a*1000<1?2:1)+' mm/h sobre '+num(a,0)+' m²'+(kind?' '+kind:'')+' · '+num(q*1000,0)+' L/h':''};
 input.addEventListener('input',update);queueMicrotask(()=>{update();for(const id of ['edit-agr_mojada','edit-ancho_zona_m','edit-largo_zona_m'])$(id)?.addEventListener('input',update)});
}
// En la bomba, el mismo selector de modelo que el paso 4 (sincronizado) y lo que da su curva.
function pumpModelField(f){
 const lab=document.createElement('label');lab.textContent='Modelo de bomba';lab.dataset.ayuda='curva';
 const s=$('pump-model').cloneNode(true);s.id='edit-pump-model';s.removeAttribute('data-key');s.value=$('pump-model').value;
 s.onchange=event=>{event.stopPropagation();$('pump-model').value=s.value;$('pump-model').dispatchEvent(new Event('change'));renderInspector()};
 lab.append(s);f.append(lab);
 const b=pumps.find(x=>x.id===s.value);
 if(b?.curva?.length>2){const [q,h]=b.curva[1],note=document.createElement('small');note.className='field-note';note.textContent='Da unos '+num(q,1)+' m³/h a '+num(h,0)+' m de altura (≈ '+num(h/10.2,1)+' bar). Puedes compararlas en «Calcular».';lab.append(note)}
}
function deleteSelected(){if(!commitInspector())return;before();if(node(selected)){p.nodos=p.nodos.filter(n=>n.id!==selected);p.tuberias=p.tuberias.filter(t=>t.desde!==selected&&t.hasta!==selected)}else p.tuberias=p.tuberias.filter(t=>t.id!==selected);selected=null;changed();renderInspector();notice('Elemento eliminado. Puedes recuperarlo con Deshacer.')}
$('delete-element').onclick=()=>{const n=node(selected),count=n?p.tuberias.filter(t=>t.desde===selected||t.hasta===selected).length:0;if(count&&window.FincaUX)window.FincaUX.confirm('Eliminar '+(n.nombre||n.id)+' también elimina '+count+' tubería(s). Podrás recuperarlas con Deshacer.',deleteSelected);else deleteSelected()};
async function fetchNode(id){if(localEditor)return;const n=node(id);if(!n)return;const c=clone(n.coordenadas),v=n.cota_version||0,epoch=projectEpoch;try{const r=await api('/api/elevaciones',{puntos:[c],proveedor:$('elevation-source').value});if(epoch!==projectEpoch||!node(id)||JSON.stringify(node(id).coordenadas)!==JSON.stringify(c)||(node(id).cota_version||0)!==v)return;const item=r.datos[0];if(item.cota_m!==null){Object.assign(node(id),{cota_m:item.cota_m,fuente:item.fuente,datum:item.datum,elevacion:item});changed();if(selected===id)refreshInspectorValues();notice((item.estado==='sintetica'?'Cota sintética: ':'Cota estimada: ')+num(item.cota_m,1)+' m. Puedes corregirla en el inspector.')}else notice('No hay cota disponible. Cambia la fuente o introduce una medida manual.',true)}catch(e){if(epoch===projectEpoch)notice('No se pudo consultar el terreno: '+e.message,true)}}
$('fetch-elevations').onclick=async()=>{if(localEditor)return;const list=p.nodos.filter(n=>!String(n.fuente).startsWith('Manual'));if(!list.length){notice('No hay equipos pendientes; se conservan las cotas manuales.');return}const button=$('fetch-elevations');button.disabled=true;const stamp=serial;let count=0;before();try{for(let i=0;i<list.length;i+=40){const batch=list.slice(i,i+40);notice('Consultando cotas '+(i+1)+'–'+Math.min(list.length,i+40)+'…');const r=await api('/api/elevaciones',{puntos:batch.map(n=>n.coordenadas),proveedor:$('elevation-source').value});if(serial!==stamp){notice('El diseño cambió. Repite la consulta para actualizar las cotas.',true);return}r.datos.forEach((z,k)=>{if(z.cota_m!==null){Object.assign(batch[k],{cota_m:z.cota_m,fuente:z.fuente,datum:z.datum,elevacion:z});count++}})}changed();refreshInspectorValues();notice(count+' cotas recibidas. Las manuales se han conservado.')}catch(e){notice(e.message,true)}finally{button.disabled=false}};
function fillSettings(){$('elevation-source').value=p.maqueta?.proveedor||'ign';$('farm-name').value=p.nombre;tankSummary();$('duration').value=p.escenario.minutos??30;$('water-budget').value=p.escenario.presupuesto_m3??10;$('power-limit').value=p.escenario.potencia_max_kw??'';loadPumps(true)}
function tankSummary(){const out=$('tank-summary');if(!out)return;const e=p.escenario||{},tank=p.nodos.find(n=>n.tipo==='deposito');out.textContent=tank?'Depósito: '+num(e.agua_m3??0,1)+' m³ de agua al empezar · reserva que no se usa '+num(e.reserva_m3??0,1)+' m³ · capacidad '+num(e.capacidad_m3??0,1)+' m³ (se cambia seleccionando el depósito).':'Coloca un depósito en el diseño: es el origen del agua.'}
async function loadPumps(restore=false){try{if(!pumps.length)pumps=(await api('/api/bombas')).datos;const old=restore?(p.bomba_seleccionada||BOMBA_DEFECTO):($('pump-model').value||p.bomba_seleccionada||BOMBA_DEFECTO);const list=[...pumps,...(p.bomba_personalizada?[{...p.bomba_personalizada,id:'personalizada'}]:[])];const limit=$('power-limit').value===''?Infinity:Number($('power-limit').value);$('pump-model').replaceChildren();for(const pump of list.filter(b=>b.p2_kw<=limit)){const o=document.createElement('option');o.value=pump.id;o.textContent=pump.nombre;$('pump-model').append(o)}if([...$('pump-model').options].some(o=>o.value===old))$('pump-model').value=old;$('calculate-farm').disabled=!$('pump-model').value||busy;window.FincaUX?.sync();if(!$('pump-model').value)notice('No hay curvas disponibles dentro del límite de potencia. Importa otra curva o cambia el filtro.',true)}catch(e){notice(e.message,true)}}
$('farm-name').onchange=()=>{before();p.nombre=$('farm-name').value||'Mi finca';changed()};
for(const key of ['duration','water-budget','power-limit','pump-model'])$(key).onchange=()=>{if(!commitInspector())return;before();p.escenario.minutos=Number($('duration').value);p.escenario.presupuesto_m3=Number($('water-budget').value);p.escenario.potencia_max_kw=$('power-limit').value===''?null:Number($('power-limit').value);p.bomba_seleccionada=$('pump-model').value;changed();if(key==='power-limit')loadPumps();window.FincaUX?.sync()};
function libraryLock(){const busy=navigating||modelBusy;$('saved-projects').disabled=busy||$('saved-projects').options.length<2;$('new-project').disabled=busy;$('farm-name').disabled=navigating;document.querySelector('.workspace').inert=navigating;document.querySelector('.left-panel').inert=navigating;$('editor-inspector').inert=navigating}
async function refreshProjects(){
 try{const r=await api(localEditor?'/api/fincas?sistema=local_m':document.body.dataset.editor==='geografico'?'/api/fincas?sistema=geografico':'/api/fincas');$('saved-projects').replaceChildren();const option=document.createElement('option');option.value='';option.textContent=r.datos.length?'Elige una finca…':'Todavía no hay fincas';$('saved-projects').append(option);
 for(const item of r.datos){const o=document.createElement('option');o.value=item.id;o.textContent=item.nombre;$('saved-projects').append(o)}
 $('farm-count').textContent=r.datos.length;$('farm-library-hint').textContent=r.datos.length?'Elige una finca para abrirla.':localEditor?'Crea y guarda tu primera finca.':'Localiza y guarda tu primera finca desde la página principal.';
 if((localEditor||document.body.dataset.workspace==='model')&&p.id)$('saved-projects').value=p.id;libraryLock();
 }catch(error){notice(error.message,true)}
}
async function doSave(quiet=false){
 if(localEditor&&!p.terreno)return false;
 if(!commitInspector()||!commitSettings())return false;clearTimeout(autosaveTimer);const button=$('save-project'),stamp=serial,epoch=projectEpoch;button.disabled=true;$('project-state').textContent='Guardando en el servicio…';
 try{const r=await api('/api/fincas',{proyecto:clone(p),revision_base:p.revision??null});
  if(epoch!==projectEpoch)return false;
  if(serial===stamp){p=r;validatedMeasures(r);dirty=false;$('project-state').textContent='Guardada · revisión '+r.revision;draw()}
  else{p.id=r.id;p.revision=r.revision;dirty=true;$('project-state').textContent='Revisión '+r.revision+' · hay cambios más recientes'}
  persistDraft();await refreshProjects();if(!quiet)notice(dirty?'Se guardó una revisión. Hay cambios más recientes pendientes.':'Finca guardada.');return true;
 }catch(error){autosavePaused=true;$('project-state').textContent='No se ha confirmado el guardado. Revisa el aviso.';notice(error.message,true);if(error.message.includes('otra sesión'))$('reload-project').hidden=false;return false}
 finally{button.disabled=false}
}
function saveProject(quiet=false){if(saveFlight)return saveFlight;saveFlight=doSave(quiet).finally(()=>{saveFlight=null});return saveFlight}
async function ensureSaved(){if(!commitInspector())return false;for(let i=0;i<4;i++){if(p.id&&!dirty)return true;if(!await saveProject())return false}notice('El diseño sigue cambiando. Termina de editar y pulsa Guardar cambios.',true);return false}
async function leaveCurrent(){if(!commitInspector())return false;if(draft.length){notice('Termina o cancela el trazado antes de cambiar de finca.',true);return false}
 if(p.limite.length<3||!dirty)return true;
 if(p.id&&!autosavePaused)return ensureSaved();
 const choice=await window.FincaUX?.choose({title:p.id?'Hay cambios sin guardar':'«'+p.nombre+'» no está guardada',message:p.id?'¿Guardas los cambios de «'+p.nombre+'» antes de salir?':'Es una copia nueva. Si la descartas no aparecerá en «Mis fincas».',ok:'Guardar',extra:'Descartar',cancel:'Cancelar'});
 if(choice==='ok')return ensureSaved();if(choice==='extra'){dirty=false;try{localStorage.removeItem(draftKey)}catch{}clearTimeout(noticeTimer);$('notice').hidden=true;return true}return false}
async function loadFarm(id,force=false){
 if(navigating||modelBusy||!id)return false;if(!force&&!commitInspector())return false;navigating=true;libraryLock();
 try{
  if(force){if(dirty||inspectorPending()){const draftCopy=clone(p);if(inspectorPending())draftCopy.propiedades_pendientes={selected,values:inspectorValues()};download('borrador_finca.json',JSON.stringify(draftCopy,null,2))}}
  else if(!await leaveCurrent())return false;
  const next=await api('/api/fincas/'+encodeURIComponent(id));if(isLocal(next)!==localEditor)throw Error('Abre la finca en el editor de su sistema de coordenadas.');projectEpoch++;undo=[];redo=[];autosavePaused=false;p=next;validatedMeasures(next);if(next.maqueta?.proveedor==='sintetico'){$('basemap').value='local';if(loaded)applyBasemap();}selected=null;draft=[];startNode=null;result=null;dirty=false;fillSettings();setTool('select');changed(false);renderInspector();fit();$('project-state').textContent='Abierta · revisión '+p.revision;$('reload-project').hidden=true;
  if(localEditor)await window.FincaModelApp?.home();else await window.FincaModelApp?.openFarm();await refreshProjects();for(const n of p.nodos)if(n.cota_m===null)fetchNode(n.id);restoreLast(p.id,projectEpoch);return true;
 }catch(error){notice(error.message,true);return false}
 finally{navigating=false;libraryLock();$('saved-projects').value=(localEditor||document.body.dataset.workspace==='model')?(p.id||''):''}
}
async function restoreLast(id,epoch){
 try{const runs=(await api('/api/fincas/'+encodeURIComponent(id)+'/ejecuciones')).datos.filter(r=>r.tipo==='hidraulica');if(!runs.length||epoch!==projectEpoch||result)return;
  const r=await api('/api/ejecuciones/'+runs[0].id);if(epoch!==projectEpoch||result||!r?.principal||!r.geometria)return;
  result=r;resultKey=Core.hydraulicKey(r.geometria);stale=Core.hydraulicKey(p)!==resultKey;if(stale)result=null;else{renderResults();draw()}
 }catch{}
}
async function deleteFarm(id=p.id,name=p.nombre){
 if(!id){notice('Esta copia todavía no está guardada: no hay nada que eliminar.',true);return false}
 const choice=await window.FincaUX?.choose({title:'Eliminar «'+name+'»',message:'La finca desaparecerá de «Mis fincas». Sus revisiones y cálculos se conservan en la base de datos local por si necesitas recuperarlos.',ok:'Eliminar finca',cancel:'Cancelar',danger:true});
 if(choice!=='ok')return false;
 const r=await fetch('/api/fincas/'+encodeURIComponent(id),{method:'DELETE'});let body={};try{body=await r.json()}catch{}
 if(!r.ok){notice(body.error||'No se pudo eliminar la finca.',true);return false}
 if(p.id===id){clearTimeout(autosaveTimer);projectEpoch++;undo=[];redo=[];p=blank();selected=null;draft=[];startNode=null;result=null;dirty=false;try{localStorage.removeItem(draftKey)}catch{}fillSettings();setTool('select');changed(false);renderInspector();await window.FincaModelApp?.home()}
 await refreshProjects();notice('«'+name+'» eliminada de «Mis fincas».');return true;
}
$('delete-farm')?.addEventListener('click',()=>{$('library-drawer')?.close();deleteFarm()});
$('save-project').onclick=()=>{autosavePaused=false;saveProject()};
$('saved-projects').onchange=()=>loadFarm($('saved-projects').value);
$('reload-project').onclick=()=>p.id&&loadFarm(p.id,true);
$('new-project').onclick=async()=>{if(navigating||modelBusy||!commitInspector())return;navigating=true;libraryLock();try{if(!await leaveCurrent())return;projectEpoch++;undo=[];redo=[];autosavePaused=false;p=blank();selected=null;draft=[];startNode=null;result=null;dirty=false;fillSettings();setTool('select');changed(false);renderInspector();window.FincaModelApp?.home();$('saved-projects').value='';if(!localEditor)notice('Nueva finca. Localiza el terreno y dibuja su recorte.');else{clearTimeout(noticeTimer);$('notice').hidden=true}}finally{navigating=false;libraryLock()}};
function fit(){if(!map)return;const points=[...p.nodos.map(n=>n.coordenadas),...p.limite];if(!points.length)return;const b=new maplibregl.LngLatBounds();points.forEach(c=>b.extend(c));map.fitBounds(b,{padding:70,maxZoom:17,duration:500,bearing:map.getBearing(),pitch:map.getPitch()})}
$('fit-project').onclick=fit;
let locationRequest=0,locationMarker=null;
function googleView(){if(!map)return;
 const center=map.getCenter();
 const params=new URLSearchParams({api:'1',map_action:'map',center:center.lat.toFixed(7)+','+center.lng.toFixed(7),zoom:String(Math.max(3,Math.min(21,Math.round(map.getZoom())))),basemap:'satellite'});
 $('google-current').href='https://www.google.com/maps/@?'+params;
}
map?.on('moveend',googleView);googleView();
$('google-search-form').addEventListener('submit',()=>notice('Google Maps se abre en otra pestaña. Selecciona la finca, copia su enlace desde Compartir y pégalo aquí.'));
async function locateFromLink(){
 const text=$('location').value.trim();if(!text)return;
 const request=++locationRequest,button=$('import-location');
 button.disabled=true;button.textContent='Localizando…';$('location-result').textContent='';
 notice('Comprobando la ubicación compartida…');
 try{
  const data=await api('/api/localizar',{entrada:text});
  if(request!==locationRequest)return;
  if($('location').value.trim()!==text){notice('El enlace cambió durante la consulta. Pulsa Localizar para buscar la nueva ubicación.');return}
  const [lon,lat]=data.coordenadas;
  if(locationMarker)locationMarker.remove();
  const dot=document.createElement('div');dot.className='location-pin';dot.setAttribute('aria-hidden','true');
  locationMarker=new maplibregl.Marker({element:dot,opacityWhenCovered:1}).setLngLat([lon,lat]).addTo(map);
  map.flyTo({center:[lon,lat],zoom:data.zoom});
  const explanation=data.tipo==='centro_google'?'Centro del mapa compartido; comprueba la posición de la finca.':'Ubicación localizada. Ya puedes dibujar tu finca.';
  $('location-result').textContent=lat.toFixed(7)+', '+lon.toFixed(7)+(data.enlace_corto?' · enlace corto resuelto':'');
  notice(explanation);
 }catch(error){if(request===locationRequest)notice(error.message,true)}
 finally{if(request===locationRequest){button.disabled=false;button.textContent='Localizar finca aquí'}}
}
$('search-form').onsubmit=e=>{e.preventDefault();locateFromLink()};
$('location').addEventListener('input',()=>{$('location-result').textContent=''});
$('paste-location').onclick=async()=>{
 try{if(!navigator.clipboard?.readText)throw Error();const value=await navigator.clipboard.readText();if(!value.trim()){notice('El portapapeles está vacío. Copia primero el enlace desde Google Maps.',true);return}$('location').value=value;$('search-form').requestSubmit()}
 catch(error){$('location').focus();notice('Pega el enlace en la casilla con Ctrl+V y pulsa «Localizar finca aquí».',true)}
};
$('copy-location').onclick=async()=>{
 const center=map.getCenter(),text=center.lat.toFixed(7)+', '+center.lng.toFixed(7);
 try{await navigator.clipboard.writeText(text);notice('Coordenadas del centro copiadas: '+text)}
 catch(error){notice('Coordenadas del centro: '+text)}
};
$('locate-me').onclick=()=>{if(!navigator.geolocation){notice('Este navegador no ofrece ubicación.',true);return}navigator.geolocation.getCurrentPosition(pos=>{map.flyTo({center:[pos.coords.longitude,pos.coords.latitude],zoom:16})},()=>notice('No se pudo obtener la ubicación. Puedes introducir coordenadas.',true))};
function applyBasemap(){if(!map)return;
 const value=$('basemap').value, offline=value==='local';
 if(value==='osm'&&!map.getSource('osm')){
  map.addSource('osm',{type:'raster',tiles:['https://tile.openstreetmap.org/{z}/{x}/{y}.png'],tileSize:256,maxzoom:19,attribution:'© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>'});
  map.addLayer({id:'osm',type:'raster',source:'osm'},'hillshade');
 }
 for(const id of ['plano','foto','osm','hillshade']){
  if(!map.getLayer(id))continue;
  const visible=id==='plano'?value==='relieve':id==='hillshade'?!offline:id===value;
  map.setLayoutProperty(id,'visibility',visible?'visible':'none');
 }
 map.setTerrain(offline?null:{source:'dem',exaggeration:Number($('exaggeration').value)});
 $('exaggeration').disabled=offline;
 $('map-state').textContent=offline?'Plano sin conexión · contornos y equipos':'Mapa y relieve · cotas según la fuente elegida';
}
$('basemap').onchange=applyBasemap;
$('toggle-3d').onclick=()=>{const active=$('toggle-3d').getAttribute('aria-pressed')!=='true';$('toggle-3d').setAttribute('aria-pressed',String(active));map.easeTo({pitch:active?58:0,duration:700});$('map-state').textContent=active?'Relieve 3D · cotas de cálculo independientes':'Relieve real · diseño propio'};
$('exaggeration').oninput=()=>{map.stop();const ex=Number($('exaggeration').value);$('exaggeration-label').textContent=ex+'×';map.setTerrain({source:'dem',exaggeration:ex});const elevation=map.queryTerrainElevation(map.getCenter());if(elevation!==null)map.jumpTo({elevation})};$('north').onclick=()=>map.easeTo({bearing:0});
function download(name,text,type='application/json'){const u=URL.createObjectURL(new Blob([text],{type}));const a=document.createElement('a');a.href=u;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(u),1500)}
$('export-project').onclick=()=>{if(commitInspector())download(fileName(p.nombre,'.json'),JSON.stringify(p,null,2))};$('import-project').onclick=()=>$('project-file').click();
$('project-file').onchange=async()=>{try{const file=$('project-file').files[0];if(!file)return;if(file.size>2000000)throw Error('El diseño supera 2 MB');const d=JSON.parse(await file.text());if(!Array.isArray(d.nodos)||!Array.isArray(d.tuberias)||!d.escenario)throw Error('Importa un diseño de finca exportado por este editor');const validated=await api('/api/finca/validar',{proyecto:d});if(isLocal(validated)!==localEditor)throw Error(localEditor?'Importa este diseño desde Fincas geográficas.':'Importa este diseño desde Editor en metros.');if(localEditor){if(await openLocalProject(validated)){dirty=true;changed(false);notice('Diseño importado como una finca nueva. Guárdalo para conservarlo.')}return}if(!await leaveCurrent())return;projectEpoch++;undo=[];redo=[];autosavePaused=false;p={...blank(),...validated};delete p.id;delete p.revision;selected=null;fillSettings();changed();renderInspector();fit();notice('Diseño importado como una finca nueva. Guarda para conservarlo.')}catch(e){notice(e.message,true)}finally{$('project-file').value=''}};
$('import-pump').onclick=()=>$('pump-file').click();$('pump-file').onchange=async()=>{try{const file=$('pump-file').files[0];if(!file)return;if(file.size>200000)throw Error('La curva supera 200 kB');const b=JSON.parse(await file.text());if(!b.nombre||!b.origen||!Array.isArray(b.curva)||b.curva.length<3||!b.p2_kw||!b.eta_bomba||!b.eta_motor)throw Error('Formato: nombre, origen, p2_kw, eta_bomba, eta_motor y curva [[m³/h,m],…]. Consulta ejemplos/FORMATO_BOMBA.json en el proyecto.');before();p.bomba_personalizada=b;p.bomba_seleccionada='personalizada';$('power-limit').value='';p.escenario.potencia_max_kw=null;changed();await loadPumps();$('pump-model').value='personalizada';$('pump-note').textContent='Curva aportada: '+b.origen+'. Rendimientos y unidades sujetos a comprobación.';notice('Curva incorporada. El servicio validará sus puntos al calcular.')}catch(e){notice(e.message,true)}finally{$('pump-file').value=''}};
$('calculate-farm').onclick=async()=>{if(busy||!commitInspector()||!commitSettings())return;const pending=Core.checks(p,!!$('pump-model').value).filter(x=>!x.ok);if(pending.length){$('hydraulic-details').open=true;window.FincaUX?.showReadiness();notice('Completa los puntos pendientes antes de calcular.',true);return}busy=true;$('calculate-farm').disabled=true;const stamp=Core.hydraulicKey(p),epoch=projectEpoch;notice('EPANET está calculando el escenario y las curvas de bomba…');const firstSave=!p.id;try{if(!await ensureSaved())return;const calculationKey=Core.hydraulicKey(p);const r=await api('/api/finca/calcular',{proyecto:p,bomba_id:$('pump-model').value,comparar:true});if(epoch!==projectEpoch||Core.hydraulicKey(p)!==calculationKey){notice('El diseño cambió durante el cálculo. Repite para evaluar la versión actual.',true);return}result=r;resultKey=calculationKey;validatedMeasures(r.geometria);for(const n of r.geometria.nodos){const current=node(n.id);if(current)current.superficie_m2=n.superficie_m2}stale=false;renderResults();draw();refreshInspectorValues();notice('Cálculo terminado con EPANET 2.2.'+(firstSave?' Para conservar el resultado, la finca se guardó en «Mis fincas» como «'+p.nombre+'».':''))}catch(e){notice(e.message,true)}finally{busy=false;$('calculate-farm').disabled=!$('pump-model').value}};
function drawWater(){
 const svg=$('water-chart');svg.replaceChildren();if(!result||stale)return;
 const r=result.principal,rows=r.historial,w=Math.max(240,svg.clientWidth),h=170,l=48,right=w-16,top=18,bottom=138;
 const initial=rows[0].deposito_m3,maximum=Math.max(initial*1.08,.01),duration=rows.at(-1).minuto||1;
 const limit=Math.max(r.reserva_m3,initial-(p.escenario.presupuesto_m3??10));
 const x=t=>l+t/duration*(right-l),y=v=>bottom-v/maximum*(bottom-top);
 svg.setAttribute('viewBox',`0 0 ${w} ${h}`);
 const el=(name,attrs,text)=>{const a=document.createElementNS('http://www.w3.org/2000/svg',name);Object.entries(attrs).forEach(([k,v])=>a.setAttribute(k,v));if(text!==undefined)a.textContent=text;svg.append(a);return a};
 for(const v of [0,initial/2,initial]){el('line',{x1:l,x2:right,y1:y(v),y2:y(v),class:'chart-grid'});el('text',{x:l-7,y:y(v)+4,'text-anchor':'end',class:'chart-text'},num(v,1))}
 el('line',{x1:l,x2:right,y1:y(limit),y2:y(limit),class:'chart-limit','stroke-dasharray':'5 4'});
 el('polyline',{points:rows.map(d=>x(d.minuto)+','+y(d.deposito_m3)).join(' '),fill:'none',class:'chart-line','stroke-width':2.5});
 el('text',{x:l,y:163,class:'chart-text'},'0 min');el('text',{x:right,y:163,'text-anchor':'end',class:'chart-text'},num(duration,0)+' min');
 $('water-note').textContent='Agua en el depósito (m³) · al final: '+num(rows.at(-1).deposito_m3,2)+' m³. Línea discontinua: la bomba para al llegar a '+num(limit,2)+' m³ (la reserva que no se usa o el agua máxima del riego).';
}
new ResizeObserver(drawWater).observe($('water-chart'));
function table(headers,rows){const t=document.createElement('table'),thead=t.createTHead().insertRow();headers.forEach(h=>{const th=document.createElement('th');th.scope='col';th.textContent=h;thead.append(th)});const body=t.createTBody();rows.forEach(row=>{const tr=body.insertRow();row.forEach(x=>{const td=tr.insertCell();td.textContent=x})});return t}
function renderResults(){const r=result.principal;window.FincaUX?.sync();for(const id of ['metrics','zone-results','pump-results'])$(id).classList.remove('stale');$('metrics').replaceChildren();for(const [label,value]of [['Caudal inicial',num(r.caudal_inicial_m3h,2)+' m³/h'],['Altura de bomba',num(r.altura_bomba_m,1)+' m'],['Agua suministrada',num(r.volumen_m3,3)+' m³'],['Energía estimada',num(r.energia_kwh,3)+' kWh'],['Potencia máxima de eje',num(r.potencia_eje_max_kw,2)+' kW'],['Consumo específico',num(r.consumo_especifico_kwh_m3??0,3)+' kWh/m³']]){const div=document.createElement('div');div.className='metric';const s=document.createElement('span');s.textContent=label;const v=document.createElement('strong');v.textContent=value;div.append(s,v);$('metrics').append(div)}
 $('warnings').replaceChildren();for(const text of [...r.advertencias,...r.avisos_motor,r.evaluacion]){const note=document.createElement('p');note.textContent=text;$('warnings').append(note)}
 $('zone-results').replaceChildren(table(['Zona','Presión mínima / máxima','Caudal inicial','Agua','Evaluación'],r.zonas.map(z=>[z.nombre,num(z.presion_min_bar,2)+' / '+num(z.presion_max_bar,2)+' bar',num(z.caudal_inicial_m3h,2)+' m³/h',num(z.volumen_m3,3)+' m³',z.cumple?'En rango':'Fuera de rango'])));
 $('pump-results').replaceChildren(table(['Bomba','Agua entregada','Energía','kWh/m³','Evaluación'],result.comparacion.map(b=>[b.bomba_nombre,b.estado==='error'?'—':num(b.volumen_m3,3)+' m³',b.estado==='error'?'—':num(b.energia_kwh,3)+' kWh',b.consumo_especifico_kwh_m3==null?'—':num(b.consumo_especifico_kwh_m3,3),b.estado==='error'?b.error:b.cumple?'Completa el escenario':b.proteccion_agua&&b.hidraulica_correcta?'Parada protegida':'Revisar límites'])));
 $('water-history').hidden=false;drawWater();$('download-inp').disabled=false;$('download-result').disabled=false;
}
$('download-inp').onclick=()=>{if(result&&!stale)download(fileName(p.nombre,'_red.inp'),result.principal.inp,'text/plain')};$('download-result').onclick=()=>{if(result&&!stale)download(fileName(p.nombre,'_calculo.json'),JSON.stringify(result,null,2))};
$('fetch-profile').onclick=async()=>{if(localEditor||!commitInspector())return;const t=pipe(selected);if(!t)return;const stamp=serial;$('fetch-profile').disabled=true;try{notice('Consultando el perfil de la fuente seleccionada…');const r=await api('/api/perfil',{coordenadas:t.coordenadas,proveedor:$('elevation-source').value});if(serial!==stamp||selected!==t.id)return;profileData=r.datos;profilePipe=t.id;drawProfile();$('apply-profile').disabled=profileData.some(x=>x.cota_m===null);$('profile-note').textContent=($('elevation-source').value==='sintetico'?'Perfil sintético. ':'Perfil estimado. ')+profileData.filter(x=>x.cota_m!==null).length+' de '+profileData.length+' alturas disponibles. Incorporarlo crea nodos intermedios; revisa su referencia vertical.';notice('Perfil consultado. Las cotas no son un levantamiento topográfico.')}catch(e){notice(e.message,true)}finally{$('fetch-profile').disabled=!pipe(selected)}};
function drawProfile(){const svg=$('profile-chart');svg.replaceChildren();if(!profileData?.length)return;const valid=profileData.filter(d=>d.cota_m!==null);if(!valid.length)return;const w=Math.max(240,svg.clientWidth),h=180,l=45,r=w-15,top=20,bottom=145;svg.setAttribute('viewBox',`0 0 ${w} ${h}`);let lo=Math.min(...valid.map(x=>x.cota_m)),hi=Math.max(...valid.map(x=>x.cota_m));if(hi-lo<1){lo-=.5;hi+=.5}const xmax=profileData.at(-1).distancia_m||1,x=d=>l+d/xmax*(r-l),y=z=>bottom-(z-lo)/(hi-lo)*(bottom-top);const el=(name,attrs,text)=>{const a=document.createElementNS('http://www.w3.org/2000/svg',name);Object.entries(attrs).forEach(([k,v])=>a.setAttribute(k,v));if(text!==undefined)a.textContent=text;return a};for(const v of [lo,(lo+hi)/2,hi]){svg.append(el('line',{x1:l,x2:r,y1:y(v),y2:y(v),class:'chart-grid'}));svg.append(el('text',{x:l-7,y:y(v)+4,'text-anchor':'end',class:'chart-text'},num(v,1)))}let segment=[];const flush=()=>{if(segment.length)svg.append(el('polyline',{points:segment.join(' '),fill:'none',class:'chart-line','stroke-width':2}));segment=[]};for(const d of profileData){if(d.cota_m===null)flush();else segment.push(x(d.distancia_m)+','+y(d.cota_m))}flush();svg.append(el('text',{x:l,y:172,class:'chart-text'},'0 m'));svg.append(el('text',{x:r,y:172,'text-anchor':'end',class:'chart-text'},num(xmax,0)+' m'))}
new ResizeObserver(drawProfile).observe($('profile-chart'));
$('apply-profile').onclick=()=>{const t=pipe(profilePipe);if(!t||!profileData||profileData.some(d=>d.cota_m===null))return;if(p.nodos.length+profileData.length-2>150){notice('El perfil supera el límite de equipos de esta versión.',true);return}const datum=profileData[0].datum;if(p.nodos.some(n=>n.datum!==datum)){notice('Las cotas del perfil y del proyecto deben tener la misma referencia. Revisa las cotas antes de incorporarlo.',true);return}before();const seq=[t.desde];for(const point of profileData.slice(1,-1)){const id=uid('U');p.nodos.push({id,tipo:'union',nombre:'Perfil '+(p.nodos.filter(n=>n.tipo==='union').length+1),coordenadas:point.coordenadas,cota_m:point.cota_m,offset_m:0,fuente:point.fuente,datum:point.datum,elevacion:point});seq.push(id)}seq.push(t.hasta);const cuts=[];for(let i=0;i<seq.length-1;i++){cuts.push({...clone(t),id:uid('T'),nombre:t.nombre+' · '+(i+1),desde:seq[i],hasta:seq[i+1],coordenadas:[node(seq[i]).coordenadas,node(seq[i+1]).coordenadas],longitud_manual_m:t.longitud_manual_m==null?null:t.longitud_manual_m*(profileData[i+1].distancia_m-profileData[i].distancia_m)/profileData.at(-1).distancia_m,perdidas_k:i===0?t.perdidas_k:0})}p.tuberias=p.tuberias.filter(s=>s.id!==t.id).concat(cuts);selected=null;profileData=null;changed();renderInspector();$('apply-profile').disabled=true;notice('Perfil incorporado como nodos hidráulicos. Recalcula la red.')};
async function loadDemo(){
 if(navigating||modelBusy||busy||!commitInspector())return;
 navigating=true;libraryLock();$('load-demo').disabled=true;
 try{
  if(!await leaveCurrent())return;
  notice('Preparando la finca sintética…');
  const example=await api('/api/finca/ejemplo');
  await loadPumps();
  projectEpoch++;undo=[];redo=[];autosavePaused=false;
  p=example;validatedMeasures(p);selected=null;result=null;startNode=null;draft=[];
  fillSettings();
  $('basemap').value='local';
  if(loaded)applyBasemap();
  setTool('select');changed();renderInspector();fit();
  if(await window.FincaModelApp?.openFarm()){
   $('farm-model').scrollIntoView({block:'start'});
   notice('Ejemplo listo. Puedes calcular la red o comparar estrategias en el laboratorio de la finca.');
  }
 }catch(error){notice(error.message,true)}
 finally{navigating=false;libraryLock();$('load-demo').disabled=false}
}
$('load-demo').onclick=loadDemo;
fillSettings();
$('inspector-form').addEventListener('input',()=>{persistDraft();window.FincaUX?.sync()});$('inspector-form').addEventListener('change',()=>{persistDraft();window.FincaUX?.sync()});
window.addEventListener('beforeunload',e=>{if((dirty&&p.limite.length>=3)||inspectorPending()||draft.length){persistDraft();e.preventDefault();e.returnValue=''}});
async function openLocalProject(next){
 if(!localEditor||navigating||modelBusy||busy)return false;
 navigating=true;libraryLock();
 try{
  if(!await leaveCurrent())return false;
  projectEpoch++;undo=[];redo=[];autosavePaused=false;
  const fresh=blank();p={...fresh,...clone(next),escenario:{...fresh.escenario,...next.escenario}};delete p.id;delete p.revision;
  validatedGeometryKey=null;selected=null;result=null;draft=[];startNode=null;dirty=false;
  fillSettings();setTool('select');changed(false);renderInspector();
  await window.FincaModelApp?.home();
  return true;
 }finally{navigating=false;libraryLock()}
}
async function createLocal(name,terrain,design=null){
 // Una finca creada con el asistente se guarda enseguida para que aparezca en «Mis fincas».
 // «design» es el diseño básico del servidor (depósito, bomba, zonas y tuberías); sin él, solo el terreno.
 const base={nombre:name,formato:'2.0',sistema_coordenadas:'local_m',terreno:terrain,limite:Terrain.bounds(terrain),superficie_m2:terrain.largo_m*terrain.ancho_m};
 if(!await openLocalProject(design?{...design,nombre:name}:base))return false;
 dirty=true;await saveProject(true);return true;
}
function terrainObstacle(terrain){
 const outside=point=>Terrain.index(terrain,...point)===null;
 const n=p.nodos.find(item=>outside(item.coordenadas)||item.poligono?.some(outside));
 if(n)return n.nombre||n.id;
 const t=p.tuberias.find(item=>item.coordenadas.some(outside));
 return t?(t.nombre||t.id):null;
}
function updateTerrain(terrain){
 if(!p.terreno||!commitInspector())return false;
 const obstacle=terrainObstacle(terrain);
 if(obstacle){notice('El nuevo límite deja fuera «'+obstacle+'». Mueve ese elemento antes de reducir la finca.',true);return false}
 before();p.terreno=terrain;p.limite=Terrain.bounds(terrain);p.superficie_m2=terrain.largo_m*terrain.ancho_m;
 changed();renderInspector();return true;
}
// Acceso de comprobación y consulta del estado; no sustituye los controles de la interfaz.
window.FincaEditor={replaceProject:old=>{if(!commitInspector())return false;before();const identity={id:p.id,revision:p.revision};p={...clone(old),...identity};selected=null;draft=[];projectEpoch++;fillSettings();changed();renderInspector();return true},api,commitInspector,inspectorPending,persistDraft,hydraulicKey:()=>Core.hydraulicKey(p),historyStep,historyInfo:()=>({undo:undo.length,redo:redo.length}),deleteSelected,download,
 restoreResult:r=>{if(!commitInspector())return false;result=r;resultKey=Core.hydraulicKey(r.geometria);stale=Core.hydraulicKey(p)!==resultKey;if(!stale){renderResults();draw();renderInspector()}return !stale},
 getProject:()=>clone(p),getResult:()=>result,select,setTool,map,groundClick,nodeClick:clickedNode,move:moveElement,finish,notice,deleteFarm,fileName,
 openLocalProject,createLocal,updateTerrain,terrainObstacle,
 getDesignState:()=>({project:sceneProject(),selected,mode,draft,result:stale?null:result,dirty,stale,startNode}),
 addZone,saveProject,ensureSaved,loadFarm,refreshProjects,leaveCurrent,setModelBusy:value=>{modelBusy=value;libraryLock()},
 attachModel:(model,stamp)=>{if(stamp!==JSON.stringify([p.id||null,p.nombre,p.limite]))return false;before();p.maqueta=model;changed();return true},info:()=>({serial,stale,mode,loaded})};
})();
