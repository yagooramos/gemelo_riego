/* Rediseño 0.11 del editor: recorrido por pasos, vistas Diseñar/Calcular, controles de escena,
   resultados en lenguaje llano, plantillas, autoconexión y guía rápida.
   Solo usa las API públicas de FincaEditor, FincaModelApp y FincaUX; el proyecto sigue en FincaEditor. */
(()=>{'use strict';
const E=window.FincaEditor,M=window.FincaModelApp,UX=window.FincaUX,C=window.FincaCore,$=id=>document.getElementById(id);
if(!E||!UX)return;
const local=document.body.dataset.editor==='local';
const num=(v,d=2)=>Number(v).toLocaleString('es-ES',{maximumFractionDigits:d,minimumFractionDigits:0});
const eur=v=>Number(v).toLocaleString('es-ES',{style:'currency',currency:'EUR',maximumFractionDigits:v<10?2:0});
function el(tag,props={},...children){const n=document.createElement(tag);for(const[k,v]of Object.entries(props)){if(k==='class')n.className=v;else if(k==='text')n.textContent=v;else if(k.startsWith('on'))n.addEventListener(k.slice(2),v);else if(v!==undefined&&v!==null&&v!==false)n.setAttribute(k,v===true?'':v)}for(const c of children.flat())if(c!=null)n.append(c);return n}
const store={get(k,d){try{const v=localStorage.getItem('riego.'+k);return v===null?d:JSON.parse(v)}catch{return d}},set(k,v){try{localStorage.setItem('riego.'+k,JSON.stringify(v))}catch{}}};

/* ---------- Tema ---------- */
function setTheme(t){document.documentElement.dataset.theme=t;try{localStorage.setItem('riego.tema',t)}catch{}}
$('theme-toggle')?.addEventListener('click',()=>setTheme(document.documentElement.dataset.theme==='claro'?'oscuro':'claro'));

/* ---------- Cajón «Esta finca» y guardado desde la cabecera ---------- */
const drawer=$('library-drawer');if(drawer)document.body.append(drawer);
function openLibrary(){if(!drawer.open)drawer.showModal();(local?$('farm-name'):$('farm-search'))?.focus()}
$('open-library')?.addEventListener('click',openLibrary);
$('close-library')?.addEventListener('click',()=>drawer.close());
drawer?.addEventListener('click',e=>{if(e.target===drawer)drawer.close()});
// Al abrir otra finca o crear una nueva, el cajón se cierra para mostrar el resultado.
for(const id of ['saved-projects']) $(id)?.addEventListener('change',()=>setTimeout(()=>drawer.open&&drawer.close(),50));
for(const id of ['new-project','go-home','import-project']) $(id)?.addEventListener('click',()=>setTimeout(()=>drawer.open&&!document.querySelector('dialog#action-dialog[open]')&&drawer.close(),50));
$('head-save')?.addEventListener('click',()=>$('save-project').click());
document.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'){e.preventDefault();$('save-project').click()}});
new MutationObserver(()=>{$('head-save').disabled=$('save-project').disabled}).observe($('save-project'),{attributes:true,attributeFilter:['disabled']});
function updateSaveState(){
 const s=E.getDesignState(),out=$('head-save-state');if(!out)return;
 const saved=!!s.project.id;
 out.dataset.state=s.dirty?'dirty':saved?'saved':'';
 // Sin números de revisión en la cabecera: las revisiones se consultan en «Esta finca».
 out.textContent=!saved&&s.project.terreno?'Copia sin guardar':s.dirty?'Cambios sin guardar':saved?'Guardado':'';
 $('head-save').disabled=$('save-project').disabled;
}

/* ---------- Pasos: la marca de hecho sale del estado real de la finca ---------- */
const stepIds=['step-create','step-heights','step-design','step-calculate','step-monitor'];
const STEP_NAMES={'step-create':'Inicio','step-heights':'Definir alturas','step-design':'Diseñar el riego','step-calculate':'Calcular','step-monitor':'Gemelo'};
function updateSteps(){
 const s=E.getDesignState(),p=s.project,has=!!(p.terreno||p.limite?.length>=3),checks=C.checks(p,true);
 const designed=has&&p.nodos.some(n=>n.tipo==='zona')&&checks.every(c=>c.ok||c.text.startsWith('Curva'));
 const done={'step-create':has,'step-heights':has,'step-design':designed,'step-calculate':!!s.result,'step-monitor':!!window.FincaGemelo?.info?.().calculado};
 stepIds.forEach((id,i)=>{const b=$(id);if(!b)return;b.classList.toggle('done',done[id]&&b.getAttribute('aria-current')!=='step');
  b.setAttribute('aria-label','Paso '+(i+1)+' · '+STEP_NAMES[id]+(b.getAttribute('aria-current')==='step'?' (paso actual)':done[id]?' (hecho)':''))});
}
new MutationObserver(updateSteps).observe($('local-steps')||document.body,{subtree:true,attributes:true,attributeFilter:['aria-current']});

/* ---------- Vistas Diseñar / Calcular ---------- */
const hydraulic=$('hydraulic-details');
// Un solo controlador de vista: Diseñar (3), Calcular (4) o Gemelo (5). Avisa con «vista-cambiada».
const compactView=matchMedia('(max-width:900px)');
function updateView(){
 const model=document.body.dataset.workspace==='model',gemelo=model&&$('gemelo-details')?.open;
 const view=gemelo?'gemelo':model&&hydraulic.open?'calc':'design';if(document.body.dataset.view===view)return;
 const before=document.body.dataset.view;document.body.dataset.view=view;
 // El panel de propiedades sirve para diseñar; en Calcular y Gemelo se pliega (se puede abrir con su botón).
 if(model&&before)M?.setPanel?.(view==='design'&&!compactView.matches);
 window.dispatchEvent(new Event('resize'));window.dispatchEvent(new CustomEvent('vista-cambiada',{detail:{vista:view}}));updateSteps();markGeoView();
}
/* «Fincas sobre el mapa» no tiene barra de pasos: Diseñar, Calcular y Gemelo se eligen en la cabecera de la maqueta. */
const geoViews=document.body.dataset.editor==='geografico'&&$('toggle-properties')?el('div',{class:'geo-views',role:'group','aria-label':'Vista de la maqueta'},
 ...[['design','Diseñar'],['calc','Calcular'],['gemelo','Gemelo']].map(([v,t])=>el('button',{type:'button','data-geo-view':v,'aria-pressed':'false',onclick:()=>goView(v)},t))):null;
if(geoViews)$('toggle-properties').before(geoViews);
function goView(v){
 if(v==='design'){hydraulic.open=false;if($('gemelo-details'))$('gemelo-details').open=false;return}
 if(v==='gemelo'){$('step-monitor')?.click();return}
 if(!E.commitInspector())return;
 hydraulic.open=true;requestAnimationFrame(()=>$('farm-model').scrollIntoView({block:'start'}));
}
function markGeoView(){geoViews?.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.geoView===(document.body.dataset.view||'design'))))}
markGeoView();
hydraulic.addEventListener('toggle',updateView);window.addEventListener('gemelo-toggle',updateView);
new MutationObserver(updateView).observe(document.body,{attributes:true,attributeFilter:['data-workspace']});
$('step-design')?.addEventListener('click',()=>{if(document.body.dataset.workspace==='model')hydraulic.open=false});
// Supuestos y advertencias técnicas agrupados en un desplegable.
const assumptions=el('details',{class:'assumptions',id:'assumptions'},el('summary',{text:'Supuestos, avisos y limitaciones del cálculo'}));
$('warnings')?.before(assumptions);assumptions.append($('warnings'),$('pump-note'));

/* ---------- Escena: controles flotantes, rueda cooperativa, lista de comprobación ---------- */
const scene=document.querySelector('.farm-scene');
let checklist;
if(scene){
 const right=el('div',{class:'scene-hud top-right'});
 const styleGroup=el('div',{class:'hud-group row-group',role:'group','aria-label':'Aspecto del terreno'});
 for(const [value,label,title] of [['realista','Realista','Vista realista con césped, muros de piedra y alrededores'],['cotas','Alturas','Colorea el terreno por altura para revisar los desniveles']]){
  styleGroup.append(el('button',{type:'button','data-style':value,'aria-pressed':String(value==='realista'),title,onclick(){M?.setStyle?.(value);for(const b of styleGroup.children)b.setAttribute('aria-pressed',String(b.dataset.style===value));store.set('estilo3d',value)}},label));
 }
 const cam=el('div',{class:'hud-group',role:'group','aria-label':'Cámara'},
  el('button',{type:'button',title:'Acercar','aria-label':'Acercar',onclick:()=>M?.viewCamera('in')},'+'),
  el('button',{type:'button',title:'Alejar','aria-label':'Alejar',onclick:()=>M?.viewCamera('out')},'−'),
  el('button',{type:'button',title:'Encuadrar toda la finca','aria-label':'Encuadrar toda la finca',onclick:()=>M?.viewCamera('general')},'⤢'),
  el('button',{type:'button',title:'Vista en planta','aria-label':'Vista en planta',onclick:()=>M?.viewCamera('planta')},'⊡'));
 right.append(styleGroup,cam);
 checklist=el('ul',{class:'scene-hud top-left check-list','aria-label':'Qué falta para calcular'});
 const hint=el('div',{class:'wheel-hint','aria-hidden':'true'},'Usa Ctrl + rueda para acercar · o pulsa en la escena');
 scene.append(right,checklist,hint);
 // Rueda cooperativa: la página se desplaza; el zoom necesita Ctrl o haber pulsado antes en la escena.
 let engaged=false,hintTimer;
 scene.addEventListener('pointerdown',()=>{engaged=true},true);
 scene.addEventListener('pointerleave',()=>{engaged=false});
 scene.addEventListener('wheel',e=>{
  if(e.ctrlKey||e.metaKey||engaged)return;
  e.stopPropagation();hint.classList.add('show');clearTimeout(hintTimer);hintTimer=setTimeout(()=>hint.classList.remove('show'),900);
 },{capture:true,passive:true});
 const saved=store.get('estilo3d','realista');if(saved!=='realista')setTimeout(()=>styleGroup.querySelector(`[data-style="${saved}"]`)?.click(),0);
}
function focusNode(id){if(E.select(id)){M?.setPanel(true);M?.viewCamera('focus')}}
let checkKey='';
function updateChecklist(){
 if(!checklist)return;const s=E.getDesignState(),p=s.project,n=t=>p.nodos.filter(x=>x.tipo===t);
 // Misma regla que la validación del cálculo (FincaCore.checks): conectada = alcanzable desde la bomba.
 const zones=n('zona'),unconnected=looseNodes(p);
 const tool=t=>document.querySelector(`[data-farm-tool="${t}"]`)?.click();
 const items=[
  {ok:n('deposito').length>0,text:'Depósito',go:()=>n('deposito')[0]?focusNode(n('deposito')[0].id):tool('deposito')},
  {ok:n('bomba').length>0,text:'Bomba',go:()=>n('bomba')[0]?focusNode(n('bomba')[0].id):tool('bomba')},
  {ok:zones.length>0,text:zones.length?zones.length+(zones.length===1?' zona':' zonas'):'Zonas',go:()=>zones[0]?focusNode(zones[0].id):tool('zona')},
  {ok:zones.length>0&&!unconnected.length,text:unconnected.length?unconnected.length+' sin conectar':'Conexiones',go:()=>unconnected.some(x=>x.tipo==='zona')&&n('bomba').length?connectAll():unconnected[0]?focusNode(unconnected[0].id):zones[0]?focusNode(zones[0].id):tool('zona')},
 ];
 const key=JSON.stringify(items.map(i=>[i.ok,i.text]));
 if(key===checkKey)return;checkKey=key;
 checklist.classList.toggle('all-ok',items.every(i=>i.ok));
 checklist.replaceChildren(...items.map(i=>el('li',{},el('button',{type:'button',class:'check-chip '+(i.ok?'ok':'pending'),title:i.ok?i.text+': listo':i.text+': pendiente, pulsa para resolverlo',onclick:i.go},el('span',{class:'dot','aria-hidden':'true'},i.ok?'✓':'!'),i.text))));
}

/* ---------- Autoconexión de zonas a la bomba ---------- */
// Zonas y uniones que no llegan a la bomba: la misma regla que la validación del cálculo (FincaCore.checks).
function looseNodes(p){const checks=C.checks(p,true);return p.nodos.filter(x=>(x.tipo==='zona'||x.tipo==='union')&&checks.some(c=>!c.ok&&c.target===x.id&&c.text.startsWith('Conexión')))}
// «Conectar todo»: cada zona suelta recibe su tubería en «L» desde la bomba, todas en un solo paso de deshacer.
function connectAll(){
 if(!E.commitInspector())return false;
 const p=E.getProject(),pump=p.nodos.find(x=>x.tipo==='bomba');
 if(!pump){E.notice('Coloca primero la bomba para poder conectar las zonas.',true);return false}
 const zones=looseNodes(p).filter(x=>x.tipo==='zona');if(!zones.length)return false;
 const stamp=Date.now().toString(36).slice(-6),a=pump.coordenadas;
 zones.forEach((z,k)=>{const b=z.coordenadas,points=[[...a]];
  if(Math.abs(a[0]-b[0])>1e-9&&Math.abs(a[1]-b[1])>1e-9)points.push([b[0],a[1]]);points.push([...b]);
  p.tuberias.push({id:'T'+stamp+k,nombre:'Tubería a '+(z.nombre||z.id),desde:pump.id,hasta:z.id,coordenadas:points,diametro_mm:32,rugosidad_mm:.01,perdidas_k:0,longitud_manual_m:null})});
 if(!E.replaceProject(p))return false;
 E.notice(zones.length===1?'«'+(zones[0].nombre||'Zona')+'» conectada a la bomba. Puedes ajustar el recorrido arrastrando sus puntos.':zones.length+' zonas conectadas a la bomba. Puedes ajustar los recorridos arrastrando sus puntos.');
 return true;
}
function connectToPump(id){
 const p=E.getDesignState().project,pump=p.nodos.find(n=>n.tipo==='bomba'),z=p.nodos.find(n=>n.id===id);
 if(!pump){E.notice('Coloca primero la bomba para poder conectar la zona.',true);return}
 if(!z||!E.commitInspector())return;
 const before=p.tuberias.length;
 E.setTool('tuberia');E.nodeClick(pump.id);
 const a=pump.coordenadas,b=z.coordenadas;
 // Recorrido en «L» por los bordes, como se tiende una tubería real.
 if(Math.abs(a[0]-b[0])>1e-9&&Math.abs(a[1]-b[1])>1e-9)E.groundClick([b[0],a[1]]);
 E.nodeClick(z.id);E.setTool('select');E.select(z.id);
 if(E.getDesignState().project.tuberias.length>before)E.notice('«'+(z.nombre||'Zona')+'» conectada a la bomba. Puedes ajustar el recorrido arrastrando sus puntos.');
}
const quick=el('div',{class:'quick-actions',id:'quick-actions'});$('inspector-sub')?.after(quick);
let quickKey='';
function updateQuick(){
 const s=E.getDesignState(),p=s.project,n=p.nodos.find(x=>x.id===s.selected),pump=p.nodos.find(x=>x.tipo==='bomba');
 const connected=n&&p.tuberias.some(t=>t.hasta===n.id||t.desde===n.id);
 const key=JSON.stringify([n?.id,n?.tipo,connected,!!pump]);if(key===quickKey)return;quickKey=key;quick.replaceChildren();
 if(n&&['zona','union'].includes(n.tipo)&&!connected&&pump)quick.append(el('button',{type:'button',class:'primary',onclick:()=>connectToPump(n.id)},'Conectar con la bomba'));
 if(n)quick.append(el('button',{type:'button',onclick:()=>M?.viewCamera('focus')},'Centrar en la vista'));
}

/* ---------- Resultados en lenguaje llano ---------- */
const summary=el('div',{class:'plain-summary',id:'plain-summary',hidden:true});
document.querySelector('.calc-actions')?.after(summary);
const prices=store.get('precios',{kwh:.18,m3:.45});
let summaryKey='',previous=null,lastShown=null;
// Con un decimal, 6,02 bar se leería «6 bar» junto a «necesita 2–6 bar»: si la zona falla por poco se muestran dos decimales.
const bar=(a,b,z)=>{const d=z&&!z.cumple&&Math.min(Math.abs(a-(z.requerida_bar??2)),Math.abs(b-(z.max_admitida_bar??6)))<.05?2:1;return Math.abs(a-b)<.05?num(a,d)+' bar':num(a,d)+'–'+num(b,d)+' bar'};
const zoneLight=z=>window.FincaCore.semaforoPresion(z);
function pressureBar(z){
 const lo=z.requerida_bar??2,hi=z.max_admitida_bar??6,top=Math.max(hi*1.25,z.presion_max_bar*1.1,1),pct=v=>Math.max(0,Math.min(100,v/top*100));
 return el('div',{class:'pressure-bar',title:'Rango admitido '+num(lo,1)+'–'+num(hi,1)+' bar'},
  el('span',{class:'range',style:`left:${pct(lo)}%;width:${pct(hi)-pct(lo)}%`}),
  el('span',{class:'mark',style:`left:calc(${pct(z.presion_min_bar)}% - 1px)`}),
  el('span',{class:'mark',style:`left:calc(${pct(z.presion_max_bar)}% - 1px);opacity:.5`}));
}
function renderSummary(){
 const s=E.getDesignState(),r=s.result;
 if(!r?.principal){summary.hidden=true;summaryKey='';return}
 const key=JSON.stringify([r.id,r.producido_utc,prices,s.project.bomba_seleccionada]);if(key===summaryKey)return;summaryKey=key;
 // «Frente al cálculo anterior» solo compara cálculos de la misma finca.
 const farm=s.project.id||s.project.nombre;if(lastShown&&lastShown.farm!==farm)previous=null;else if(lastShown&&lastShown.id!==r.id)previous=lastShown;lastShown={id:r.id,farm,energia:r.principal.energia_kwh,agua:r.principal.volumen_m3};
 const m=r.principal,zones=m.zonas||[],bad=zones.filter(z=>!z.cumple),lights=zones.map(zoneLight);
 const ok=m.cumple&&!bad.length;
 let title,text;
 const scenario='Escenario: '+zones.length+(zones.length===1?' zona abierta':' zonas abiertas a la vez')+' durante '+num(s.project.escenario.minutos,0)+' min.';
 if(ok&&!lights.includes('amber')){title=zones.length===1?'La presión llega bien a la zona':'La presión llega bien a las '+zones.length+' zonas';text='Todas reciben una presión dentro de su rango durante todo el riego.'}
 else if(ok){title='La presión llega, pero con poco margen';text='Alguna zona queda cerca de su límite de presión. Revisa las marcadas en ámbar.'}
 else if(m.proteccion_agua&&m.hidraulica_correcta){title='Se acaba el agua disponible antes de terminar';text='La bomba se detuvo para proteger la reserva o el agua máxima del riego. Aumenta el agua del depósito o reduce la duración.'}
 else{title=bad.length===1?'«'+bad[0].nombre+'» no recibe la presión necesaria':bad.length+' zonas no reciben la presión necesaria';text='Prueba otra bomba, una tubería más ancha o acerca la zona a la bomba.'}
 const toGemelo=el('button',{type:'button',class:'link-button',onclick:()=>$('step-monitor')?.click()},'¿Es suficiente agua para cada cultivo? Míralo en el Gemelo →');
 const verdict=el('div',{class:'verdict '+(ok?'ok':'warn')},el('div',{class:'big-icon','aria-hidden':'true'},ok?'✓':'!'),el('div',{},el('h3',{text:title}),el('p',{text:text+' '+scenario}),toGemelo));
 // Zonas con semáforo.
 const zoneCard=el('div',{class:'summary-card'},el('h4',{text:'Presión y agua en cada zona'}));
 const LIGHT_TEXT={green:'en rango',amber:'cerca del límite',red:'fuera de rango'};
 zones.forEach((z,i)=>{const node=s.project.nodos.find(n=>n.id===z.id),area=node?.agronomia?.superficie_mojada_m2||node?.superficie_m2,mmh=area?z.caudal_inicial_m3h*1000/area:null;
  zoneCard.append(el('div',{class:'zone-light'},
  el('span',{class:'light '+lights[i],role:'img','aria-label':LIGHT_TEXT[lights[i]]}),el('strong',{text:z.nombre}),
  lights[i]==='green'?el('span'):el('button',{type:'button',onclick:()=>{$('step-design')?.click();focusNode(z.id)}},'Revisar'),
  pressureBar(z),
  el('small',{text:bar(z.presion_min_bar,z.presion_max_bar,z)+' · necesita '+num(z.requerida_bar??2,1)+'–'+num(z.max_admitida_bar??6,1)+' bar · '+num(z.caudal_inicial_m3h,2)+' m³/h'+(mmh!=null?' ≈ '+num(mmh,1)+' mm/h'+(node?.agronomia?.superficie_mojada_m2?' sobre '+num(area,1)+' m² mojados':''):'')+' · '+num(z.volumen_m3,2)+' m³ en el riego'})))});
 // Coste del riego.
 const cost=m.energia_kwh*prices.kwh+m.volumen_m3*prices.m3;
 const kwh=el('input',{type:'number',min:'0',step:'.01',value:prices.kwh,'aria-label':'Precio de la electricidad en euros por kWh'}),m3=el('input',{type:'number',min:'0',step:'.01',value:prices.m3,'aria-label':'Precio del agua en euros por metro cúbico'});
 const onPrice=()=>{prices.kwh=Math.max(0,kwh.valueAsNumber||0);prices.m3=Math.max(0,m3.valueAsNumber||0);store.set('precios',prices);summaryKey='';renderSummary()};
 kwh.addEventListener('change',onPrice);m3.addEventListener('change',onPrice);
 const costCard=el('div',{class:'summary-card'},el('h4',{text:'Coste estimado de cada riego'}),
  el('div',{class:'cost-value',text:eur(cost)}),
  el('div',{class:'cost-sub',text:num(m.volumen_m3,2)+' m³ de agua y '+num(m.energia_kwh,2)+' kWh. Si repites este riego una vez al día: unos '+eur(cost*30)+' al mes.'}),
  el('div',{class:'cost-inputs'},el('label',{},'€/kWh',kwh),el('label',{},'€/m³ de agua',m3)));
 if(previous){const de=m.energia_kwh-previous.energia,dw=m.volumen_m3-previous.agua,b=(v,u)=>el('b',{class:Math.abs(v)<1e-6?'':v>0?'up':'down',text:(v>0?'+':'')+num(v,3)+' '+u});
  costCard.append(el('p',{class:'delta'},'Frente al cálculo anterior: ',b(de,'kWh'),' · ',b(dw,'m³')))}
 // Bomba recomendada.
 const options=(r.comparacion||[]).filter(b=>b.estado!=='error');
 // Entre las que cumplen, primero las que dejan margen de presión en todas las zonas (semáforo verde) y, de ellas,
 // la que gasta menos energía por m³ entregado. Es la misma regla que usa el asistente (asistente_finca.recomendar).
 const perM3=b=>b.consumo_especifico_kwh_m3??(b.volumen_m3?b.energia_kwh/b.volumen_m3:Infinity);
 const margin=b=>(b.zonas||[]).every(z=>C.semaforoPresion(z)==='green');
 const best=options.filter(b=>b.cumple).sort((a,b)=>(margin(b)-margin(a))||(perM3(a)-perM3(b)))[0];
 const reason=b=>{if(b.cumple)return margin(b)?'Cumple con margen':'Cumple, con poco margen';const out=(b.zonas||[]).find(z=>!z.cumple);if(out)return 'No cumple · '+(z=>z.presion_min_bar<(z.requerida_bar??2)?'le falta presión a «'+z.nombre+'»':'supera '+num(z.max_admitida_bar??6,1)+' bar en «'+z.nombre+'»')(out);return b.proteccion_agua?'Para antes de terminar: se acaba el agua':'No cumple'};
 const pumpCard=el('div',{class:'summary-card'},el('h4',{text:'¿Qué bomba conviene?'}));
 const list=el('div',{class:'pump-pick'});
 for(const b of options){const isBest=b===best,current=b.bomba_id===s.project.bomba_seleccionada||b.bomba_nombre===m.bomba_nombre;
  const row=el('div',{class:'pump-row'+(isBest?' best':'')},el('div',{},el('div',{text:b.bomba_nombre}),el('small',{class:'muted',text:reason(b)+' · '+num(b.energia_kwh,2)+' kWh · '+num(perM3(b),3)+' kWh/m³'})));
  if(isBest||current)row.append(el('span',{class:'tag'+(isBest?'':' muted-tag'),text:isBest&&current?'Recomendada · en uso':isBest?'Recomendada':'En uso'}));
  if(!current&&b.bomba_id&&[...$('pump-model').options].some(o=>o.value===b.bomba_id))row.append(el('button',{type:'button',onclick(){const sel=$('pump-model');sel.value=b.bomba_id;sel.dispatchEvent(new Event('change',{bubbles:true}));setTimeout(()=>$('calculate-farm').click(),60)}},'Usar y recalcular'));
  list.append(row)}
 if(!options.length)list.append(el('p',{class:'muted',text:'No hay otras curvas que comparar.'}));
 pumpCard.append(list,el('p',{class:'cost-sub',style:'margin-top:8px',text:'Recomendada: entre las que dan la presión con margen en todas las zonas, la que gasta menos energía por m³. Las bombas A, B y C son curvas de ejemplo.'}));
 summary.replaceChildren(verdict,el('div',{class:'summary-grid'},zoneCard,costCard,pumpCard));summary.hidden=false;
}
// Recalcular automáticamente si el usuario lo pide y el resultado queda desactualizado (opción junto a los datos del cálculo).
const autoBox=el('label',{class:'auto-recalc snap-choice'},el('input',{type:'checkbox',id:'auto-recalc',...(store.get('autocalculo',false)?{checked:true}:{}),onchange(e){store.set('autocalculo',e.target.checked)}}),'Recalcular automáticamente al cambiar el diseño');
document.querySelector('.calc-options-body')?.append(autoBox);
let autoSerial=-1,autoTimer;
function autoRecalc(){
 if(!store.get('autocalculo',false))return;const info=E.info();
 if(!info.stale||info.serial===autoSerial||!E.getResult())return;
 clearTimeout(autoTimer);autoTimer=setTimeout(()=>{const i=E.info(),btn=$('calculate-farm');if(!i.stale||btn.disabled||E.inspectorPending()||i.mode!=='select')return;autoSerial=i.serial;btn.click()},1500);
}

/* ---------- Informe: resumen para el agricultor al principio ---------- */
const showReport=UX.showReport;
UX.showReport=(...args)=>{showReport(...args);const out=$('report-content'),r=args[0]||E.getResult();if(!out||!r?.principal)return;
 const m=r.principal,cost=m.energia_kwh*prices.kwh+m.volumen_m3*prices.m3,bad=m.zonas.filter(z=>!z.cumple);
 const box=el('section',{style:'border:2px solid #16a34a;border-radius:12px;padding:14px 18px;margin:16px 0;background:#f0fdf4;color:#14221c'},
  el('h2',{style:'margin-top:0',text:'Resumen'}),
  el('p',{text:bad.length?'Hay '+bad.length+' zona(s) que no reciben la presión necesaria: '+bad.map(z=>z.nombre).join(', ')+'.':'Todas las zonas reciben una presión dentro de su rango.'}),
  el('p',{text:'Bomba: '+m.bomba_nombre+'. Agua por riego: '+num(m.volumen_m3,2)+' m³. Energía: '+num(m.energia_kwh,2)+' kWh. Coste estimado: '+eur(cost)+' por riego ('+num(prices.kwh,2)+' €/kWh, '+num(prices.m3,2)+' €/m³).'}));
 out.querySelector('h1')?.nextElementSibling?.after(box);
};

/* ---------- Paso 1: «Mis fincas» con maquetas 3D ---------- */
async function loadTemplate(type){
 try{const data=await E.api('/api/finca/plantilla-local?tipo='+encodeURIComponent(type));return await E.openLocalProject(data)}
 catch(error){E.notice(error.message,true)}return false;
}
let formMode=new URLSearchParams(location.search).has('nueva'),viaStep=false,galleryShown=false,wasCreating=false;
const galleryHost=local&&$('create-local')?el('div',{id:'farm-gallery'}):null;
async function openSaved(id){
 if(!await E.loadFarm(id))return;
 if(await M?.openFarm())$('farm-model').scrollIntoView({block:'start'});
}
/* Un ejemplo se abre siempre igual (portada, galería o Inicio): copia sin guardar, directamente en «Diseñar el riego». */
async function openExample(id){
 const ok=id==='ejemplo'?(await $('load-local-demo').onclick(),!!E.getProject().terreno):await loadTemplate(id);
 if(!ok)return false;
 if(await M?.openFarm())$('farm-model').scrollIntoView({block:'start'});
 E.notice('Copia de «'+E.getProject().nombre+'» abierta sin guardar: el ejemplo original no cambia. Pulsa Guardar si quieres conservarla en «Mis fincas».');
 return true;
}
function updateGallery(){
 if(!galleryHost)return;
 const creating=!$('create-local').hidden;
 if(wasCreating&&!creating)formMode=false;
 wasCreating=creating;
 const show=creating&&!formMode;
 $('local-terrain').classList.toggle('gallery-mode',show);
 const back=$('back-to-gallery');if(back)back.hidden=!creating||show;
 if(show&&!galleryShown){galleryShown=true;window.FincaGaleria?.render(galleryHost,{modo:'editor',onOpen:openSaved,onExample:openExample,onDelete:(id,name)=>E.deleteFarm(id,name),onCreate(){formMode=true;updateGallery();$('local-name').focus();$('local-name').select()}})}
 if(!show&&galleryShown){galleryShown=false;window.FincaMiniaturas?.detachAll(galleryHost)}
}
if(galleryHost){
 $('local-terrain').prepend(galleryHost);
 $('create-local').before(el('button',{type:'button',class:'ghost',id:'back-to-gallery',onclick(){formMode=false;updateGallery()}},'← Volver a Mis fincas'));
 // «Nueva finca» del cajón va directa al formulario; el paso 1 «Inicio» muestra la galería.
 // Antes de pedir el formulario se actualiza el estado actual: si se acaba de restaurar un borrador, un estado viejo lo anularía.
$('new-project').addEventListener('click',()=>{updateGallery();formMode=!viaStep;viaStep=false;setTimeout(updateGallery,0)},true);
 new MutationObserver(updateGallery).observe($('create-local'),{attributes:true,attributeFilter:['hidden']});
 updateGallery();
}

/* ---------- Paso 1 «Inicio»: Mis fincas sin cerrar la finca abierta ---------- */
const inicioHost=galleryHost?el('section',{id:'inicio-panel','aria-labelledby':'inicio-title'}):null;
if(inicioHost){inicioHost.hidden=true;document.querySelector('.workspace').prepend(inicioHost)}
function closeInicio(){
 if(!inicioHost||!document.body.dataset.inicio)return;
 delete document.body.dataset.inicio;inicioHost.hidden=true;window.FincaMiniaturas?.detachAll(inicioHost);inicioHost.replaceChildren();
 window.FincaTerrenoEditor?.marks();
}
function openInicio(){
 if(!inicioHost)return $('new-project').click();
 // Sin finca abierta, la galería del paso de creación ya es el inicio.
 if(!E.getProject().terreno){closeInicio();formMode=false;updateGallery();window.FincaModelApp?.home();return}
 if(document.body.dataset.inicio||!E.commitInspector())return;
 const p=E.getProject(),grid=el('div',{class:'inicio-grid'});
 inicioHost.replaceChildren(el('div',{class:'terrain-head'},el('div',{},el('h2',{id:'inicio-title',tabindex:'-1',text:'Inicio'}),
  el('p',{class:'small muted',text:'«'+p.nombre+'» sigue abierta. Vuelve a ella con los pasos del menú o abre otra finca.'})),
  el('button',{type:'button',class:'primary',onclick(){$('step-design').click()}},'Volver a «'+p.nombre+'»')),grid);
 document.body.dataset.inicio='1';inicioHost.hidden=false;
 window.FincaGaleria?.render(grid,{modo:'editor',onOpen(id){closeInicio();openSaved(id)},onExample(id){closeInicio();openExample(id)},onDelete:async(id,name)=>{const ok=await E.deleteFarm(id,name);if(ok&&!E.getProject().terreno)closeInicio();return ok},
  async onCreate(){closeInicio();formMode=true;await $('new-project').onclick();updateGallery();if(!E.getProject().terreno){$('local-name').focus();$('local-name').select()}}});
 window.FincaTerrenoEditor?.marks();window.scrollTo({top:0});inicioHost.querySelector('h2').focus?.({preventScroll:true});
}
window.FincaInicio={open:openInicio,close:closeInicio};

/* ---------- Guía rápida ---------- */
const tourSteps=[
 {sel:'#local-steps',ws:'any',title:'Cinco pasos',text:'Inicio (tus fincas), alturas del terreno, diseño del riego, cálculo de la presión en cada zona y Gemelo (cuánto y cuándo regar con el clima real). Puedes saltar a cualquier paso.'},
 {sel:'#create-local',ws:'map',title:'Crea tu finca',text:'Indica las medidas, la forma del terreno y cuántas zonas quieres regar: se prepara un diseño básico listo para calcular.'},
 {sel:'.next-step',ws:'model',title:'Siguiente paso',text:'Esta banda te dice siempre qué hacer a continuación, con un botón para hacerlo.'},
 {sel:'.studio-toolbar',ws:'model',title:'Añade o cambia la instalación',text:'Coloca el depósito y la bomba, dibuja zonas arrastrando sobre el terreno y únelas con tuberías.'},
 {sel:'#farm-side-panel',ws:'model',title:'Propiedades',text:'Al seleccionar un elemento ves sus datos. Arriba, lo básico; lo técnico está plegado en «Avanzado». Pulsa «?» si no conoces un término.'},
 {sel:'#head-save',ws:'any',title:'Guarda tu trabajo',text:'Tus fincas se guardan solas cada pocos segundos y con Ctrl+S. Las copias de ejemplo no: pulsa Guardar para conservarlas. En «Esta finca» puedes renombrarla, exportarla o eliminarla.'},
 {sel:'#step-calculate',ws:'model',title:'Calcula',text:'Comprueba si llega la presión necesaria a cada zona, qué bomba conviene y cuánto cuesta cada riego.'},
];
let tour=null;
function startTour(){
 const ws=document.body.dataset.workspace,steps=tourSteps.filter(s=>(s.ws==='any'||s.ws===ws)&&document.querySelector(s.sel)?.offsetParent!==null);
 if(!steps.length)return;endTour();
 const layer=el('div',{class:'tour-layer'}),ring=el('div',{class:'tour-ring'}),card=el('div',{class:'tour-card',role:'dialog','aria-modal':'false','aria-labelledby':'tour-title'});
 layer.append(ring,card);document.body.append(layer);let i=0;
 function place(){const s=steps[i],t=document.querySelector(s.sel);t.scrollIntoView({block:'nearest'});const r=t.getBoundingClientRect(),pad=6;
  Object.assign(ring.style,{left:r.left-pad+'px',top:r.top-pad+'px',width:r.width+pad*2+'px',height:Math.min(r.height+pad*2,innerHeight-r.top+pad)+'px'});
  card.replaceChildren(el('h3',{id:'tour-title',text:s.title}),el('p',{text:s.text}),el('div',{class:'tour-foot'},el('span',{class:'count',text:(i+1)+' de '+steps.length}),el('div',{class:'row'},el('button',{type:'button',class:'ghost',onclick:endTour},'Saltar'),el('button',{type:'button',class:'primary',onclick(){i++;if(i>=steps.length)endTour();else place()}},i===steps.length-1?'Entendido':'Siguiente'))));
  const cw=card.offsetWidth,ch=card.offsetHeight,below=r.bottom+14+ch<innerHeight;
  card.style.top=Math.max(12,Math.min(innerHeight-ch-12,below?r.bottom+14:r.top-ch-14))+'px';card.style.left=Math.max(12,Math.min(innerWidth-cw-12,r.left))+'px';
  card.querySelector('button.primary').focus()}
 tour={layer,place:()=>place()};place();
}
function endTour(){tour?.layer.remove();tour=null;store.set('guia_vista',true)}
addEventListener('resize',()=>tour?.place());
addEventListener('keydown',e=>{if(e.key==='Escape'&&tour)endTour()});
new MutationObserver(()=>{if(document.body.dataset.workspace==='model'&&!store.get('guia_vista',false))setTimeout(startTour,900)}).observe(document.body,{attributes:true,attributeFilter:['data-workspace']});

/* ---------- Sincronización con el editor ---------- */
const sync=UX.sync;
UX.sync=(...args)=>{sync(...args);try{updateSaveState();updateChecklist();updateQuick();renderSummary();autoRecalc();updateView();updateSteps()}catch(error){console.error(error)}};
$('toggle-properties')?.setAttribute('title','Mostrar u ocultar el panel de propiedades');
window.addEventListener('gemelo-calculado',updateSteps);
window.FincaModerno={loadTemplate,openExample,connectToPump,connectAll,looseNodes,startTour,setTheme};
UX.sync();updateSteps();updateView();
})();
