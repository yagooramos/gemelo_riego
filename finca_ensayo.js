/* Paso 5 · «Comparar estrategias»: temporizador frente a control por humedad en la finca del editor.
   El servicio simula todo el periodo de una vez (EPANET + FAO-56); aquí solo se muestra y se reproduce.
   gemelo.js monta este panel en su pestaña y avisa con FincaEnsayo.activate(). */
(()=>{'use strict';
const E=window.FincaEditor,$=id=>document.getElementById(id),cfg=window.RiegoConfig.ensayo,LIM=window.RiegoConfig.limites;
const fmt=(v,d=2)=>v==null||Number.isNaN(v)?'—':Number(v).toLocaleString('es-ES',{maximumFractionDigits:d});
const MAX_ZONES=LIM.zonas_ensayo||12;
const panel=document.createElement('div');panel.id='ensayo-details';panel.className='ensayo-panel';
panel.innerHTML=`<p class="small muted">Compara un <strong>temporizador</strong> (unos minutos de cada hora por zona) con un <strong>control por <span data-ayuda="sonda">humedad</span></strong> (solo riega cuando el suelo baja de su umbral), con el mismo clima, depósito y bomba.</p>
<p id="ensayo-inherit" class="small inherit-line"></p><p id="ensayo-source" class="small muted"></p>
<form id="ensayo-form"><fieldset id="ensayo-zones" class="ensayo-zones"><legend>Zonas que se simulan (hasta ${MAX_ZONES}, se riegan de una en una)</legend><div id="ensayo-zone-list" class="row"></div></fieldset>
<div class="calc-inputs"><label>Duración (horas)<input id="ensayo-hours" type="number" min="1" max="${Math.floor(LIM.minutos_ensayo/60)}" step="1" required></label><label>Empieza a las (hora local, hoy)<input id="ensayo-hour" type="number" min="0" max="23" step="1" required></label><label>Minutos por zona y hora (temporizador)<input id="ensayo-turn" type="number" min="1" max="60" step="1" required></label><label>Humedad del suelo al empezar<select id="ensayo-initial"><option value="balance">La calculada con el clima de los últimos 14 días</option><option value="umbral">Justo por debajo del umbral de riego</option></select></label><label id="ensayo-et0-label">ET0 de referencia (mm/día; sin ubicación)<input id="ensayo-et0" type="number" min="0" max="15" step="any" required></label></div>
<details id="ensayo-advanced"><summary>Opciones avanzadas · sensor y reproducibilidad</summary><div class="calc-inputs"><label>Ruido del sensor (puntos de % vol.)<input id="ensayo-noise" type="number" min="0" max="2" step="any" required></label><label>Semilla del ruido<input id="ensayo-seed" type="number" min="0" max="1000000" step="1" required></label><label>Fallo del sensor: empieza en el minuto<input id="ensayo-cut-start" type="number" min="0" max="${LIM.minutos_ensayo}" step="1" required></label><label>Fallo del sensor: minutos sin señal (0 = sin fallo)<input id="ensayo-cut-duration" type="number" min="0" max="${LIM.minutos_ensayo}" step="1" required></label></div><p class="small muted">Sin señal, el control por humedad no inicia riegos (no inventa medidas); el temporizador sigue igual porque no usa el sensor.</p></details>
<div class="row"><button id="ensayo-batch" type="submit" class="primary">Simular y comparar</button></div></form>
<p id="ensayo-status" role="status" aria-live="polite"></p>
<div id="ensayo-output" hidden><div class="ensayo-head"><h3 id="ensayo-title"></h3><span id="ensayo-stale" class="badge stale-badge" hidden>Resultado desactualizado · vuelve a simular</span></div>
<p id="ensayo-conclusion" class="ensayo-conclusion"></p>
<div id="ensayo-comparison" class="table-wrap"></div>
<div class="row ensayo-view"><label>Estrategia en la gráfica<select id="ensayo-mode"><option value="inteligente">Control por humedad</option><option value="horario">Temporizador</option></select></label><label>Zona destacada<select id="ensayo-focus"></select></label><button type="button" id="ensayo-play" aria-pressed="false">▶ Reproducir</button></div>
<label class="ensayo-slider">Hora <output id="ensayo-minute">—</output><input id="ensayo-time" type="range" min="0" max="0" value="0" step="1"></label>
<div id="ensayo-readings" class="metrics"></div><p id="ensayo-reason" class="small"></p>
<div class="ensayo-chart-wrap" id="ensayo-chart-wrap"><svg id="ensayo-chart" role="img" aria-label="Humedad del suelo de las zonas durante la simulación"></svg><div class="gemelo-tip" id="ensayo-tip" hidden></div></div>
<div id="ensayo-legend" class="ensayo-legend"></div>
<p class="small muted">Humedad en % vol. Línea continua: sensor simulado; discontinua: predicción a un minuto. Banda de color: entre el umbral de riego y la capacidad de campo de la zona destacada. Franjas ámbar: minutos sin señal del sensor.</p>
<label class="snap-choice"><input id="ensayo-3d" type="checkbox">Mostrar esta simulación en la maqueta 3D</label><p id="ensayo-3d-state" class="small muted"></p>
<div id="ensayo-sectors" class="table-wrap"></div>
<details><summary>Detalles técnicos</summary><p id="ensayo-validation" class="small muted"></p></details>
<details><summary>Supuestos y límites</summary><ul id="ensayo-limits"></ul></details>
<details class="download-menu"><summary>Descargar datos</summary><div class="row"><button type="button" id="ensayo-csv">Historial (CSV, para Excel)</button><button type="button" id="ensayo-json">Resultado completo (JSON)</button></div></details></div>`;
const FIELDS=[['hour','hora_inicio'],['turn','minutos_turno'],['initial','estado_inicial'],['et0','et0_mm_dia'],['noise','ruido_pp'],['seed','semilla'],['cut-start','corte_inicio_min'],['cut-duration','corte_duracion_min']];
function fillForm(c){for(const [id,key]of FIELDS)$('ensayo-'+id).value=c[key]??cfg[key]??'';$('ensayo-hours').value=Math.round((c.minutos??cfg.minutos)/60)}
let result=null,busy=false,requestId=0,active=false,chosenZones=null,playTimer=null,stamp=null,matchCache={serial:-1,value:false};
/* Clave de vigencia: diseño hidráulico, contorno, cultivo y suelo de las zonas, ubicación y bomba. */
const signature=p=>window.FincaCore.hydraulicKey(p)+'|'+JSON.stringify([p.nodos.filter(n=>n.tipo==='zona').map(n=>[n.id,n.poligono,n.agronomia||null]),p.ubicacion||null]);
function matches(){const serial=E.info().serial;if(matchCache.serial!==serial)matchCache={serial,value:!!result&&stamp===signature(E.getProject())};return matchCache.value}
function zoneList(){const host=$('ensayo-zone-list'),zones=(E.getProject().nodos||[]).filter(n=>n.tipo==='zona'),ids=zones.map(z=>z.id);
 if(!chosenZones?.length||chosenZones.some(id=>!ids.includes(id))){const act=zones.filter(z=>z.activa!==false);chosenZones=(act.length?act:zones).slice(0,MAX_ZONES).map(z=>z.id)}
 host.replaceChildren(...zones.map(z=>{const l=document.createElement('label');l.className='snap-choice';const i=document.createElement('input');i.type='checkbox';i.value=z.id;i.checked=chosenZones.includes(z.id);
  i.onchange=()=>{chosenZones=[...host.querySelectorAll('input:checked')].map(x=>x.value);zoneLimit()};l.append(i,' '+(z.nombre||z.id));return l}));
 if(!zones.length)host.textContent='Dibuja una zona en «Diseñar el riego» para poder simularla.';zoneLimit()}
function zoneLimit(){const turn=$('ensayo-turn').valueAsNumber||cfg.minutos_turno||5,max=Math.min(MAX_ZONES,Math.floor(60/turn));for(const i of $('ensayo-zone-list').querySelectorAll('input'))i.disabled=busy||(!i.checked&&chosenZones.length>=max)}
function options(){return {minutos:$('ensayo-hours').valueAsNumber*60,hora_inicio:$('ensayo-hour').valueAsNumber,minutos_turno:$('ensayo-turn').valueAsNumber,zonas:chosenZones||[],estado_inicial:$('ensayo-initial').value,et0_mm_dia:$('ensayo-et0').valueAsNumber,ruido_pp:$('ensayo-noise').valueAsNumber,semilla:$('ensayo-seed').valueAsNumber,corte_inicio_min:$('ensayo-cut-start').valueAsNumber,corte_duracion_min:$('ensayo-cut-duration').valueAsNumber}}
function located(p){return p.ubicacion||(p.sistema_coordenadas!=='local_m'&&p.nodos?.length?{lugar:'el centro de la finca'}:null)}
function context(){
 const p=E.getProject(),c=result?.configuracion?.clima,u=c?c.ubicacion:located(p);
 $('ensayo-source').textContent=c?(c.nota||'Clima horario de '+(u?.lugar||'la ubicación de la finca')+' · '+(c.atribucion?c.atribucion.texto+' ('+c.atribucion.licencia+')':'Open-Meteo')+'.'):u?'Usará el clima horario de '+(u.lugar||'la ubicación de la finca')+' (Open-Meteo): ET0 y lluvia reales de hoy.':'La finca no tiene ubicación: se usará la ET0 de referencia, sin lluvia. Fíjala arriba para usar su clima real.';
 $('ensayo-et0-label').hidden=!!(u&&!c?.nota);
 const pump=$('pump-model')?.selectedOptions?.[0]?.textContent||'la bomba elegida',e=p.escenario||{};
 $('ensayo-inherit').textContent='Usa lo del paso 4: '+pump+' · depósito con '+fmt(e.agua_m3,1)+' m³ al empezar y '+fmt(e.reserva_m3,1)+' m³ de reserva que no se usa. Cultivo, suelo y caudal de cada zona salen de sus propiedades.';
}
function lock(value){for(const n of $('ensayo-form').querySelectorAll('input,button,select'))n.disabled=value;zoneLimit();$('ensayo-batch').setAttribute('aria-busy',String(value))}
async function start(){
 if(busy||!E.commitInspector()||!$('ensayo-form').reportValidity())return;
 zoneList();if(!chosenZones.length){$('ensayo-status').textContent='Elige al menos una zona.';return}
 const config=options();
 if(config.corte_duracion_min&&(config.corte_inicio_min<1||config.corte_inicio_min+config.corte_duracion_min-1>config.minutos)){$('ensayo-status').textContent='El fallo del sensor debe empezar a partir del minuto 1 y terminar dentro de la simulación.';$('ensayo-advanced').open=true;return}
 if(window.FincaCore.checks(E.getProject(),!!$('pump-model').value).some(x=>!x.ok)){$('ensayo-status').textContent='Antes hay que completar la red: revisa «Qué falta para calcular» en el paso 4.';return}
 busy=true;lock(true);stop();const token=++requestId,t0=performance.now();
 const tick=()=>{$('ensayo-status').textContent='Simulando con EPANET y FAO-56… '+Math.round((performance.now()-t0)/1000)+' s'};tick();const clock=setInterval(tick,1000);
 try{if(!await E.ensureSaved()){$('ensayo-status').textContent='Guarda la finca (o corrige el aviso del guardado) y vuelve a simular.';return}
  const p=E.getProject(),key=signature(p),data=await E.api('/api/finca/ensayar',{proyecto:p,bomba_id:$('pump-model').value,opciones:config});if(token!==requestId)return;
  show(data,key);$('ensayo-status').textContent='Simulación terminada en '+Math.round((performance.now()-t0)/1000)+' s y guardada en el historial de la finca.';window.FincaUX?.refreshHistory();
 }catch(e){$('ensayo-status').textContent=e.message}finally{clearInterval(clock);busy=false;lock(false)}
}
function table(id,headers,rows){const out=$(id);out.replaceChildren();const t=document.createElement('table'),head=t.createTHead().insertRow();for(const text of headers){const th=document.createElement('th');th.scope='col';th.textContent=text;head.append(th)}const body=t.createTBody();for(const row of rows){const tr=body.insertRow();row.forEach((value,i)=>{const c=i?tr.insertCell():document.createElement('th');if(!i){c.scope='row';tr.append(c)}c.textContent=value})}out.append(t)}
const clock=m=>{if(!result?.inicio_reloj_simulado)return m+' min';const d=new Date(result.inicio_reloj_simulado+':00');d.setMinutes(d.getMinutes()+m);return d.toLocaleTimeString('es-ES',{hour:'2-digit',minute:'2-digit'})};
function show(data,key=null){
 window.FincaGemelo?.open?.('estrategias');
 result=data;stamp=key||signature(data.geometria);matchCache.serial=-1;fillForm(data.configuracion);
 $('ensayo-output').hidden=false;$('ensayo-title').textContent=(data.geometria.nombre||'Finca')+' · '+fmt(data.minuto/60,1)+' h desde las '+clock(0);
 $('ensayo-conclusion').textContent=data.conclusion||'';
 const a=data.modos.horario.resumen,b=data.modos.inteligente.resumen;
 table('ensayo-comparison',['','Temporizador','Por humedad'],[['Agua utilizada (m³)',fmt(a.agua_m3,2),fmt(b.agua_m3,2)],['Consumo del cultivo, ETc (m³)',fmt(a.etc_m3,2),fmt(b.etc_m3,2)],['Lluvia (m³)',fmt(a.lluvia_m3,2),fmt(b.lluvia_m3,2)],['Agua que drena bajo las raíces (m³)',fmt(a.drenaje_m3,2),fmt(b.drenaje_m3,2)],['Energía (kWh)',fmt(a.energia_kwh,2),fmt(b.energia_kwh,2)],['Tiempo con el suelo en rango (%)',fmt(a.tiempo_en_rango_pct,0),fmt(b.tiempo_en_rango_pct,0)],['Tiempo en estado crítico (%)',fmt(a.tiempo_critico_pct,0),fmt(b.tiempo_critico_pct,0)],['Agua en el depósito al final (m³)',fmt(a.deposito_final_m3,2),fmt(b.deposito_final_m3,2)]]);
 table('ensayo-sectors',['Zona','Cultivo · suelo','Agua útil (mm)','Riega entre (% vol.)','Caudal (m³/h) al empezar → al final','Presión (bar) al empezar → al final','Humedad final (% vol.) temporizador / humedad','Estado'],
  data.sectores.map(s=>[s.nombre,s.cultivo_nombre+' · '+s.suelo_nombre+' · raíces '+fmt(s.zr_m)+' m',fmt(s.taw_mm,0)+' (fácil: '+fmt(s.raw_mm,0)+')',fmt(s.umbral_pct,1)+' → '+fmt(s.objetivo_pct,1),fmt(s.caudal_m3h,3)+' → '+fmt(s.caudal_final_m3h,3),fmt(s.presion_bar,2)+' → '+fmt(s.presion_final_bar,2),fmt(a.humedades_finales[s.id],1)+' / '+fmt(b.humedades_finales[s.id],1),s.habilitado?'Puede regar':(s.motivo_bloqueo||s.advertencias.join('; '))]));
 const f=x=>fmt(x,3);$('ensayo-validation').textContent='Error medio del predictor a un minuto: '+f(b.mae_observacion_pp)+' puntos de % vol. (por humedad) y '+f(a.mae_observacion_pp)+' (temporizador). Cierre del balance del depósito: '+f(Math.abs(b.error_balance_deposito_m3))+' m³; del suelo: '+f(Math.abs(b.error_balance_suelo_m3))+' m³ (deben ser 0). '+data.origen+'.';
 $('ensayo-limits').replaceChildren(...data.limitaciones.map(text=>{const li=document.createElement('li');li.textContent=text;return li}));
 $('ensayo-time').max=data.minuto;$('ensayo-time').value=0;focusOptions();context();render();
}
function render(){
 if(!result)return;const mode=$('ensayo-mode').value,rows=result.modos[mode].historial,row=rows[Math.min(+$('ensayo-time').value,rows.length-1)];
 $('ensayo-minute').textContent=clock(row.minuto)+' · minuto '+row.minuto;$('ensayo-stale').hidden=matches();
 $('ensayo-readings').replaceChildren();for(const [label,value]of [['Depósito',fmt(row.deposito_m3,2)+' m³'],['Agua usada',fmt(row.agua_acumulada_m3,2)+' m³'],...result.sectores.map(s=>[s.nombre,row.zonas[s.id].humedad_pct==null?'Sin señal':fmt(row.zonas[s.id].humedad_pct,1)+' % vol.']),...(row.et0_mm_h!=null?[['ET0 · lluvia',fmt(row.et0_mm_h,2)+' · '+fmt(row.lluvia_mm_h,1)+' mm/h']]:[])]){const d=document.createElement('div');d.className='metric';const name=document.createElement('span'),v=document.createElement('strong');name.textContent=label;v.textContent=value;d.append(name,v);$('ensayo-readings').append(d)}
 $('ensayo-reason').textContent=row.motivo+(row.zona_activa?' · '+result.sectores.find(s=>s.id===row.zona_activa)?.nombre:'');
 draw(rows,row.minuto);syncOverlay(row);
}
function syncOverlay(row){
 if(!result)return;const ok=matches(),show3d=$('ensayo-3d').checked&&active&&ok;
 if(!row)row=result.modos[$('ensayo-mode').value].historial[Math.min(+$('ensayo-time').value,result.minuto)];
 const zonas=Object.fromEntries(Object.entries(row.zonas).map(([id,z])=>{const s=result.sectores.find(x=>x.id===id);return [id,{...(z.humedad_pct!=null?{...z,mojado:window.FincaCore.humedadRelativa(z.humedad_pct,s.theta_wp,s.theta_fc),texto:fmt(z.humedad_pct,1)+' % vol.'}:z),regando:row.zona_activa===id}]}));
 if(active)window.FincaModelApp?.setTelemetry(show3d?{...row,zonas,bomba_activa:row.riego_m3>0}:null);
 $('ensayo-3d-state').textContent=$('ensayo-3d').checked&&!ok?'El diseño ha cambiado desde esta simulación: la maqueta no la muestra.':'';
}
// Paleta categórica validada (la misma del gemelo): un color fijo por zona, nunca más de cinco.
const PALETTE={oscuro:['#338ced','#e76624','#00a888','#9887ef','#d28e05'],claro:['#257de0','#f47230','#00b894','#6a4ce2','#f2a600']};
function focusOptions(){const sel=$('ensayo-focus'),old=sel.value,n=result.sectores.length;sel.replaceChildren();
 if(n<=5)sel.append(new Option('Todas las zonas','todos'));for(const s of result.sectores)sel.append(new Option(s.nombre,s.id));
 sel.value=[...sel.options].some(o=>o.value===old)?old:sel.options[0].value;sel.closest('label').hidden=n<2}
let chart=null;
function draw(rows,minute){
 const svg=$('ensayo-chart'),ns='http://www.w3.org/2000/svg',L=48,W=730,x=t=>L+t/Math.max(1,result.minuto)*W;
 const lo=Math.floor(Math.min(...result.sectores.map(s=>s.theta_wp))/5)*5,hi=Math.ceil((Math.max(...result.sectores.map(s=>s.theta_fc))+3)/5)*5,y=h=>205-(h-lo)/(hi-lo)*180;
 svg.replaceChildren();svg.setAttribute('viewBox','0 0 790 240');
 const add=(tag,attrs,text)=>{const n=document.createElementNS(ns,tag);Object.entries(attrs).forEach(([k,v])=>n.setAttribute(k,v));if(text!==undefined)n.textContent=text;svg.append(n);return n};
 const pal=PALETTE[document.documentElement.dataset.theme==='claro'?'claro':'oscuro'],focus=$('ensayo-focus').value||'todos';
 const color=s=>{const i=result.sectores.indexOf(s);return focus==='todos'||s.id===focus?pal[i%5]:null},shown=result.sectores.filter(color);
 if(shown.length<=2)shown.forEach(s=>add('rect',{x:L,y:y(s.theta_fc),width:W,height:y(s.umbral_pct)-y(s.theta_fc),fill:color(s),'fill-opacity':.1}));
 let start=null;for(let i=0;i<=rows.length;i++){const row=rows[i];if(row?.calidad===1){if(start===null)start=row.minuto;continue}if(start!==null){const left=x(Math.max(0,start-.5)),right=x(row?row.minuto-.5:result.minuto);add('rect',{x:left,y:25,width:right-left,height:180,class:'signal-gap'});start=null}}
 const step=(hi-lo)/5;for(let k=0;k<=5;k++){const h=lo+k*step;add('line',{x1:L,x2:L+W,y1:y(h),y2:y(h),class:'chart-grid'});add('text',{x:L-6,y:y(h)+4,'text-anchor':'end',class:'chart-text'},fmt(h,0)+' %')}
 const every=result.minuto>720?240:result.minuto>240?120:60;for(let m=0;m<=result.minuto;m+=every)add('text',{x:x(m),y:226,'text-anchor':m===0?'start':m+every>result.minuto?'end':'middle',class:'chart-text'},clock(m));
 const line=(s,key,attrs)=>{let seg=[];const flush=()=>{if(seg.length)add('polyline',{points:seg.join(' '),fill:'none',...attrs});seg=[]};for(const r of rows){const v=r.zonas[s.id]?.[key];if(v==null)flush();else seg.push(x(r.minuto)+','+y(v))}flush()};
 for(const s of result.sectores)if(!color(s))line(s,'humedad_pct',{'stroke-width':1,class:'chart-context'});
 for(const s of shown){line(s,'prediccion_pct',{stroke:color(s),'stroke-width':2,'stroke-dasharray':'5 4',opacity:.55});line(s,'humedad_pct',{stroke:color(s),'stroke-width':2})}
 add('line',{x1:x(minute),x2:x(minute),y1:25,y2:205,class:'chart-cursor'});
 const legend=$('ensayo-legend');legend.replaceChildren(...shown.map(s=>{const it=document.createElement('span'),k=document.createElement('i');k.style.background=color(s);it.append(k,s.nombre);return it}));
 if(shown.length<result.sectores.length){const it=document.createElement('span'),k=document.createElement('i');k.className='other';it.append(k,(result.sectores.length-shown.length)+' zona(s) más, en gris');legend.append(it)}
 chart={x,L,W,rows,shown};
}
// Cruz y ficha al pasar el ratón; un clic fija la hora.
function minuteAt(e){const r=panel.querySelector('#ensayo-chart').getBoundingClientRect(),px=(e.clientX-r.left)/r.width*790;return Math.max(0,Math.min(result.minuto,Math.round((px-chart.L)/chart.W*result.minuto)))}
panel.querySelector('#ensayo-chart-wrap').addEventListener('pointermove',e=>{if(!result||!chart)return;const m=minuteAt(e),row=chart.rows[Math.min(m,chart.rows.length-1)],tip=panel.querySelector('#ensayo-tip');
 tip.replaceChildren(...[clock(m)+' · minuto '+m,...chart.shown.map(s=>s.nombre+': '+(row.zonas[s.id].humedad_pct==null?'sin señal':fmt(row.zonas[s.id].humedad_pct,1)+' % vol.')),row.zona_activa?'Regando: '+result.sectores.find(s=>s.id===row.zona_activa)?.nombre:'Sin riego'].map((t,i)=>{const n=document.createElement(i?'span':'strong');n.textContent=t;return n}));
 tip.hidden=false;const box=e.currentTarget.getBoundingClientRect();tip.style.left=Math.min(box.width-tip.offsetWidth-4,Math.max(4,e.clientX-box.left+12))+'px';tip.style.top='8px'});
panel.querySelector('#ensayo-chart-wrap').addEventListener('pointerleave',()=>{panel.querySelector('#ensayo-tip').hidden=true});
panel.querySelector('#ensayo-chart-wrap').addEventListener('click',e=>{if(!result||!chart)return;stop();$('ensayo-time').value=minuteAt(e);render()});
new MutationObserver(()=>{if(result&&active)render()}).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
// «Reproducir»: anima en el navegador el resultado ya calculado (unos 20 s para todo el periodo).
function stop(){clearInterval(playTimer);playTimer=null;const b=$('ensayo-play');if(b){b.setAttribute('aria-pressed','false');b.textContent='▶ Reproducir'}}
function play(){if(playTimer)return stop();if(!result)return;const t=$('ensayo-time');if(+t.value>=result.minuto)t.value=0;const b=$('ensayo-play');b.setAttribute('aria-pressed','true');b.textContent='❚❚ Pausa';const per=Math.max(1,Math.round(result.minuto/200));
 playTimer=setInterval(()=>{t.value=Math.min(result.minuto,+t.value+per);render();if(+t.value>=result.minuto)stop()},100)}
const csvCell=v=>typeof v==='number'?String(v).replace('.',','):'"'+String(v??'').replaceAll('"','""')+'"';
function bind(){
 fillForm(cfg);
 $('ensayo-form').onsubmit=e=>{e.preventDefault();start()};$('ensayo-turn').addEventListener('input',zoneLimit);
 $('ensayo-mode').onchange=render;$('ensayo-focus').onchange=render;$('ensayo-time').oninput=()=>{stop();render()};$('ensayo-play').onclick=play;
 $('ensayo-json').onclick=()=>result&&E.download(E.fileName(result.geometria.nombre,'_estrategias.json'),JSON.stringify(result,null,2));
 $('ensayo-csv').onclick=()=>{if(!result)return;const mode=$('ensayo-mode').value,headers=['minuto','hora_local','deposito_m3','riego_m3','zona_regando','motivo','sin_senal',...result.sectores.flatMap(s=>[s.nombre+' humedad % vol.',s.nombre+' prediccion % vol.'])];
  const rows=result.modos[mode].historial.map(r=>[r.minuto,clock(r.minuto),r.deposito_m3,r.riego_m3,r.zona_activa?result.sectores.find(s=>s.id===r.zona_activa)?.nombre:'',r.motivo,r.calidad===1?'sí':'no',...result.sectores.flatMap(s=>[r.zonas[s.id].humedad_pct,r.zonas[s.id].prediccion_pct])]);
  E.download(E.fileName(result.geometria.nombre,'_estrategias_'+mode+'.csv'),'﻿'+[headers,...rows].map(row=>row.map(csvCell).join(';')).join('\r\n'),'text/csv;charset=utf-8')};
 $('ensayo-3d').onchange=()=>syncOverlay();$('farm-time')?.addEventListener('input',()=>{$('ensayo-3d').checked=false;syncOverlay()});
}
function activate(on){active=on;if(on){context();zoneList();if(result)render()}else{stop();if($('ensayo-3d')?.checked)window.FincaModelApp?.setTelemetry(null)}}
function mount(host){host.append(panel);bind();context();zoneList()}
window.FincaEnsayo={mount,activate,show,syncOverlay:()=>active&&syncOverlay(),data:()=>result,info:()=>({minute:result?.minuto,vigente:!!result&&matches()})};
})();
