/* Gemelo digital: humedad medida en campo frente al balance hídrico FAO-56 con clima real.
   Paso 5 del editor. Dos fuentes: casos reales publicados (sonda + riego medido) y la finca
   del usuario con su ubicación, el clima de Open-Meteo y el caudal de cada zona. */
(()=>{'use strict';
const E=window.FincaEditor,$=id=>document.getElementById(id);
const fmt=(v,d=1)=>v==null||Number.isNaN(v)?'—':Number(v).toLocaleString('es-ES',{maximumFractionDigits:d,minimumFractionDigits:0});
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const SVGNS='http://www.w3.org/2000/svg';
const KS_ESTRES=window.RiegoConfig?.agronomia?.ks_estres??0.95; // por debajo, estrés hídrico (balance_hidrico.KS_ESTRES)
const fecha=ts=>{const d=new Date(ts.length<=16?ts+':00':ts);return d.toLocaleDateString('es-ES',{day:'numeric',month:'short'})};
const fechaHora=ts=>{const d=new Date(ts.length<=16?ts+':00':ts);return d.toLocaleString('es-ES',{day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit'})};

const section=document.createElement('details');section.id='gemelo-details';section.className='studio-accordion';
section.innerHTML=`<summary>Gemelo · cuánto y cuándo regar</summary>
<section class="calculation gemelo">
 <div class="calc-title"><div><div class="section-label">PASO 5 · GEMELO DIGITAL</div><h2 id="gemelo-heading">Programa de riego de los próximos 7 días</h2><p id="gemelo-lead" class="small muted gemelo-intro"></p></div><span id="gemelo-state" class="badge" hidden></span></div>
 <section id="gemelo-hoy" class="gemelo-hoy" hidden aria-labelledby="gemelo-hoy-title"><details open><summary><span id="gemelo-hoy-title" class="gemelo-hoy-title">Hoy en tu finca</span><span id="gemelo-hoy-resumen" class="small muted"></span></summary><div id="gemelo-hoy-body"></div></details></section>
 <div class="gemelo-tabs" role="tablist" aria-label="Herramientas del Gemelo"><button type="button" role="tab" id="gemelo-tab-finca" aria-controls="gemelo-panel-finca" aria-selected="true">Programa de 7 días</button><button type="button" role="tab" id="gemelo-tab-sensores" aria-controls="gemelo-panel-sensores" aria-selected="false">Sensores</button><button type="button" role="tab" id="gemelo-tab-operacion" aria-controls="gemelo-panel-operacion" aria-selected="false">En marcha</button><button type="button" role="tab" id="gemelo-tab-estrategias" aria-controls="gemelo-panel-estrategias" aria-selected="false">Comparar estrategias</button><button type="button" role="tab" id="gemelo-tab-caso" aria-controls="gemelo-panel-caso" aria-selected="false" hidden>Ejemplo con datos reales</button></div>
 <div id="gemelo-location" class="gemelo-location"><label>Ubicación de la finca (para el clima)<input id="gemelo-ubicacion" placeholder="Ej.: 42.43, -8.64 o un enlace de Google Maps"><small class="field-note">En Google Maps, pulsa sobre la finca y copia las coordenadas que aparecen.</small></label><button type="button" id="gemelo-locate">Fijar ubicación</button><p id="gemelo-ubicacion-state" class="small muted"></p></div>
 <div id="gemelo-panel-finca" role="tabpanel" aria-labelledby="gemelo-tab-finca">
  <form id="gemelo-finca-form" class="gemelo-form"><p id="gemelo-flow-source" class="small muted"></p><div class="row"><button type="submit" class="primary" id="gemelo-finca-run">Calcular el programa de 7 días</button></div></form>
 </div>
 <div id="gemelo-panel-sensores" role="tabpanel" aria-labelledby="gemelo-tab-sensores" hidden>
  <div class="sens">
   <p id="sens-estado" class="small muted"></p>
   <div id="sens-resumen" class="table-wrap"></div>
   <div class="row sens-acciones"><button type="button" id="sens-subir" class="primary">Subir lecturas (CSV)</button><input type="file" id="sens-archivo" accept=".csv,.txt,text/csv" hidden>
    <button type="button" id="sens-plantilla">Descargar plantilla</button><button type="button" id="sens-simular">Probar con sensores simulados</button><button type="button" id="sens-borrar">Borrar lecturas</button></div>
   <div id="sens-msg" class="sens-msg small" role="status" aria-live="polite"></div>
   <details id="sens-formato"><summary>Formato del archivo y conexión de equipos</summary><div id="sens-formato-texto" class="small"></div></details>
   <section class="sens-ajuste" aria-labelledby="sens-ajuste-titulo"><h3 id="sens-ajuste-titulo" data-ayuda="calibracion">Ajustar el modelo con las lecturas</h3>
    <p class="small muted">Busca la superficie mojada, el consumo del cultivo (factor de ET0), el drenaje del suelo y el sesgo de la sonda que mejor explican tus lecturas. Ajusta con los dos primeros tercios y comprueba el error con el último.</p>
    <div class="row"><button type="button" id="sens-calibrar">Ajustar el modelo</button></div><div id="sens-ajuste" class="table-wrap"></div></section>
  </div>
 </div>
 <div id="gemelo-panel-operacion" role="tabpanel" aria-labelledby="gemelo-tab-operacion" hidden></div>
 <div id="gemelo-panel-estrategias" role="tabpanel" aria-labelledby="gemelo-tab-estrategias" hidden></div>
 <div id="gemelo-panel-caso" role="tabpanel" aria-labelledby="gemelo-tab-caso" hidden>
 <form id="gemelo-caso-form" class="gemelo-form">
  <div class="calc-inputs"><label>Caso real<select id="gemelo-caso"></select></label><label>Sector<select id="gemelo-sector"></select></label>
  <label>Sincronización con la sonda<select id="gemelo-sync"></select></label></div>
  <details id="gemelo-params"><summary>Parámetros del suelo y del cultivo</summary>
   <div class="calc-inputs"><label>Cultivo<select id="gp-cultivo"></select></label><label>Suelo<select id="gp-suelo"></select></label>
   <label>Profundidad radicular Zr (m)<input id="gp-zr" type="number" min=".1" max="3" step=".05"></label><label>Fracción de agotamiento p<input id="gp-p" type="number" min=".1" max=".8" step=".05"></label>
   <label>Fracción mojada por goteo fw<input id="gp-fw" type="number" min=".05" max="1" step=".05"></label><label>Factor de ET0 (invernadero ≈ 0,7)<input id="gp-factor" type="number" min=".2" max="1.5" step=".05"></label>
   <label>Drenaje sobre capacidad de campo τ (h)<input id="gp-tau" type="number" min=".5" max="240" step=".5"></label><label>Superficie del bulbo húmedo (m²)<input id="gp-area" type="number" min=".1" step="any" placeholder="Identificar con los riegos"></label>
   <label>Inicio del cultivo<input id="gp-inicio" type="date"></label><label class="snap-choice"><input id="gp-lluvia" type="checkbox" checked>La lluvia llega al suelo (aire libre)</label></div>
   <div class="row"><button type="button" id="gemelo-reset">Valores de FAO-56</button></div>
   <p class="small muted">Valores por defecto de FAO-56 (tablas 11, 17, 19 y 22). La superficie del bulbo convierte los litros medidos en milímetros sobre el suelo húmedo que ve la sonda: si se deja vacía, se identifica con la subida de la sonda en los riegos de la primera mitad del periodo; la segunda mitad sirve de validación.</p>
  </details>
  <div class="row"><button type="submit" class="primary" id="gemelo-run">Simular y comparar con la sonda</button></div>
 </form>
 </div>
 <p id="gemelo-status" class="small" role="status" aria-live="polite"></p>
 <div id="gemelo-out" hidden>
  <div id="gemelo-tiles" class="metrics gemelo-tiles"></div>
  <div class="gemelo-chart-head"><h3 id="gemelo-chart-title">Humedad del suelo</h3><div class="gemelo-legend" id="gemelo-legend"></div></div>
  <div class="gemelo-chart" id="gemelo-chart-wrap"><svg id="gemelo-chart" role="img"></svg><div class="gemelo-tip" id="gemelo-tip" hidden></div></div>
  <div class="gemelo-chart-head"><h3>Agua que entra y que consume el cultivo (mm/día)</h3><div class="gemelo-legend" id="gemelo-legend2"></div></div>
  <div class="gemelo-chart small-chart" id="gemelo-chart2-wrap"><svg id="gemelo-chart2" role="img"></svg><div class="gemelo-tip" id="gemelo-tip2" hidden></div></div>
  <div class="gemelo-replay"><button type="button" id="gemelo-play" aria-pressed="false">▶ Reproducir</button><label>Velocidad<select id="gemelo-speed"><option value="24">1 día/s</option><option value="168" selected>1 semana/s</option><option value="720">1 mes/s</option></select></label>
   <label class="gemelo-slider">Instante <output id="gemelo-when">—</output><input id="gemelo-time" type="range" min="0" max="0" value="0"></label><label class="snap-choice"><input id="gemelo-3d" type="checkbox" checked>Mostrar en la maqueta 3D</label><div class="quality-choice" role="group" aria-label="Calidad del dibujo"><span>Calidad</span><button type="button" data-calidad="alta" aria-pressed="true">Alta</button><button type="button" data-calidad="ligera" aria-pressed="false">Ligera</button></div></div>
  <p id="gemelo-readout" class="gemelo-readout" role="status"></p>
  <div id="gemelo-compare" class="table-wrap"></div>
  <div id="gemelo-zones" class="table-wrap"></div>
  <details id="gemelo-balance-details"><summary>Balance de agua del periodo (mm)</summary><div id="gemelo-balance" class="table-wrap"></div></details>
  <details id="gemelo-table-details"><summary>Tabla diaria</summary><div id="gemelo-table" class="table-wrap gemelo-table"></div></details>
  <details class="download-menu"><summary>Descargar datos</summary><div class="row"><button type="button" id="gemelo-csv">Serie hora a hora (CSV, para Excel)</button><button type="button" id="gemelo-json">Resultado completo (JSON)</button></div></details>
  <div id="gemelo-source-note" class="gemelo-source-note small muted"></div>
 </div>
</section>`;
($('hydraulic-details')||$('profile-details')).after(section);

const S={mode:'finca',saved:{},casos:[],catalogo:null,data:null,finca:null,zona:null,index:0,timer:null,extra:{},defaults:null};
const status=(t,err)=>{$('gemelo-status').textContent=t||'';$('gemelo-status').classList.toggle('error',!!err)};

/* ---------- Navegación: paso 5 ---------- */
const nav=$('local-steps');
if(nav&&!$('step-monitor')){const b=document.createElement('button');b.id='step-monitor';b.type='button';b.innerHTML='<span class="step-num">5</span><span class="step-text">Gemelo</span>';nav.append(b)}
window.FincaEnsayo?.mount($('gemelo-panel-estrategias'));
window.FincaOperacion?.mount($('gemelo-panel-operacion'));
async function open(tab){
 if(document.body.dataset.workspace!=='model'&&!await window.FincaModelApp.openFarm())return;
 if(!E.commitInspector())return;
 $('hydraulic-details').open=false;const was=section.open;if(typeof tab==='string')S.want=tab;section.open=true;
 if(was&&S.want){setMode(S.want);S.want=null}
 requestAnimationFrame(()=>$('farm-model').scrollIntoView({block:'start'}));
}
$('step-monitor').onclick=()=>open();
$('hydraulic-details').addEventListener('toggle',()=>{if($('hydraulic-details').open)section.open=false});
$('step-design')?.addEventListener('click',()=>{section.open=false});
section.addEventListener('toggle',()=>{
 if(section.open){$('hydraulic-details').open=false;prepare();window.FincaOperacion?.seguir(true)}else{stop();clear3d();window.FincaEnsayo?.activate(false);window.FincaOperacion?.activate(false);window.FincaOperacion?.seguir(false)}
 window.FincaTerrenoEditor?.sync(E.getDesignState().project);window.dispatchEvent(new Event('gemelo-toggle'));
});

/* ---------- Fuente de datos ---------- */
const TABS={finca:['Programa de riego de los próximos 7 días','Calcula hora a hora cuánta agua gasta cada cultivo y cuánta queda en el suelo (método FAO-56), con el clima real de Open-Meteo (14 días pasados y 7 de previsión) y el caudal que llega a cada zona. Dice cuándo regar, cuánto y si el caudal basta.'],
 operacion:['El gemelo, conectado a tu finca','Pon el gemelo en marcha: se sincroniza solo con las lecturas que envían los equipos de la finca, vigila su propia salud, propone cada riego y lo envía al equipo de campo cuando lo apruebas (o él mismo, en modo automático). Todo queda registrado.'],
 sensores:['Sensores de tu finca','Conecta el gemelo con tu finca: sube las lecturas de tus sondas de humedad, caudalímetros y pluviómetro. El gemelo corrige con ellas el estado del suelo (filtro de Kalman), ajusta su modelo y avisa de fugas, goteros atascados y sondas que fallan.'],
 estrategias:['¿Regar por horario o por humedad?','Compara en tu finca un temporizador y un control por humedad del suelo durante un día, con el mismo depósito, la misma bomba y el mismo clima.'],
 caso:['El modelo, contrastado con una sonda de campo','Casos reales publicados: el modelo recibe el riego medido y su humedad se compara con la de la sonda. Sirve para ver cuánto se puede fiar del balance FAO-56.']};
function setMode(m){
 const changed=S.mode!==m;S.mode=m;
 for(const k of Object.keys(TABS)){$('gemelo-tab-'+k).setAttribute('aria-selected',String(k===m));$('gemelo-tab-'+k).tabIndex=k===m?0:-1;$('gemelo-panel-'+k).hidden=k!==m}
 $('gemelo-heading').textContent=TABS[m][0];$('gemelo-lead').textContent=TABS[m][1];$('gemelo-lead').dataset.ayuda=m==='estrategias'?'':m==='sensores'?'kalman':m==='operacion'?'gemelo':'fao56';$('gemelo-lead').querySelector('.ayuda-btn')?.remove();window.FincaAyuda?.decorar($('gemelo-lead'));$('gemelo-location').hidden=m==='caso'||m==='operacion';
 // «Mi finca» y «Sensores» comparten el resultado del gemelo: cambiar entre ellas no borra la maqueta.
 const familia=k=>k==='sensores'||k==='operacion'?'finca':k;
 if(changed&&familia(S.prev)!==familia(m)){stop();clear3d();S.others={}}S.prev=m;status('');
 window.FincaEnsayo?.activate(section.open&&m==='estrategias');
 window.FincaOperacion?.activate(section.open&&m==='operacion');
 if(m==='sensores')renderSensores();
 // Cada pestaña recuerda su último resultado y lo vuelve a dibujar al volver a ella.
 S.data=m==='caso'?S.saved.caso||null:null;S.finca=familia(m)==='finca'?S.saved.finca||null:null;
 if(S.data)renderCaso();else if(S.finca)renderFinca();else $('gemelo-out').hidden=true;
 if(m!=='caso'&&m!=='operacion')showLocation();
}
for(const k of Object.keys(TABS))$('gemelo-tab-'+k).onclick=()=>setMode(k);
$('gemelo-tab-finca').parentElement.addEventListener('keydown',e=>{const keys=Object.keys(TABS).filter(k=>!$('gemelo-tab-'+k).hidden),i=keys.indexOf(S.mode);if(e.key!=='ArrowRight'&&e.key!=='ArrowLeft')return;e.preventDefault();const next=keys[(i+(e.key==='ArrowRight'?1:keys.length-1))%keys.length];setMode(next);$('gemelo-tab-'+next).focus()});

function linked(){return (E.getProject().nodos||[]).filter(n=>n.tipo==='zona'&&n.agronomia?.gemelo)}
async function prepare(){
 try{
  if(!S.casos.length){const r=await E.api('/api/gemelo/casos');S.casos=r.casos;S.catalogo=r.catalogo;fillCatalog()}
  const p=E.getProject(),links=linked(),farm=p.id||p.nombre;
  if(S.farm!==farm){S.farm=farm;S.saved={};S.data=null;S.finca=null;S.first=true;S.lecturas=null;S.ajuste=null;sensMsg('');$('sens-ajuste').innerHTML=''}
  // La pestaña de datos reales solo aparece en fincas que son copia de un caso con sonda.
  const real=!!(p.gemelo_caso||links.length);$('gemelo-tab-caso').hidden=!real;if(!real&&(S.mode==='caso'||S.want==='caso')){S.want=null;S.mode='finca'}
  // Pestaña por defecto: el caso real si la finca es una copia de uno; si no, el programa de 7 días.
  if(S.first){S.first=false;if(p.gemelo_caso||links.length){$('gemelo-caso').value=p.gemelo_caso||links[0].agronomia.gemelo.caso;fillSectors();setMode('caso');run()}else{fillSectors();setMode('finca')}}
  else setMode(S.mode);
  renderHoy();autoRun();
  if(S.want){setMode(S.want);S.want=null}
 }catch(error){status(error.message,true)}
}
function option(sel,entries){sel.replaceChildren(...entries.map(([v,t])=>{const o=document.createElement('option');o.value=v;o.textContent=t;return o}))}
function fillCatalog(){
 option($('gemelo-caso'),S.casos.map(c=>[c.id,c.nombre]));
 option($('gemelo-sync'),Object.entries(S.catalogo.sincronizacion));$('gemelo-sync').value='tras_huecos';
 option($('gp-cultivo'),Object.entries(S.catalogo.cultivos));option($('gp-suelo'),Object.entries(S.catalogo.suelos));
}
function fillSectors(){const c=S.casos.find(x=>x.id===$('gemelo-caso').value);if(!c)return;option($('gemelo-sector'),c.sectores.map(s=>[s.id,s.nombre]));S.extra={};clearParams()}
$('gemelo-caso').onchange=()=>{fillSectors();run()};
$('gemelo-sector').onchange=()=>{S.extra={};clearParams();run()};
$('gemelo-sync').onchange=()=>run();
const PARAMS={'gp-cultivo':'cultivo','gp-suelo':'suelo','gp-zr':'zr','gp-p':'p','gp-fw':'fw','gp-factor':'factor_et0','gp-tau':'tau_drenaje_h','gp-area':'area_m2','gp-inicio':'inicio_cultivo'};
function clearParams(){for(const id in PARAMS)$(id).dataset.touched='';$('gp-lluvia').dataset.touched=''}
for(const id in PARAMS)$(id).addEventListener('change',()=>{$(id).dataset.touched='1'});
$('gp-lluvia').addEventListener('change',()=>{$('gp-lluvia').dataset.touched='1'});
function readParams(){
 const out={};for(const[id,k]of Object.entries(PARAMS)){const i=$(id);if(!i.dataset.touched||i.value==='')continue;out[k]=i.type==='number'?Number(i.value):i.value}
 if($('gp-lluvia').dataset.touched)out.lluvia=$('gp-lluvia').checked;
 out.sincronizacion=$('gemelo-sync').value;return out;
}
function showParams(p,area){
 for(const[id,k]of Object.entries(PARAMS)){const i=$(id);if(k==='area_m2'){i.placeholder='Identificada: '+fmt(area.m2,2)+' m²';if(area.origen!=='usuario')i.value='';else i.value=p[k];continue}
  i.value=p[k]??'';}
 $('gp-lluvia').checked=!!p.lluvia;
}
$('gemelo-reset').onclick=()=>{clearParams();run()};
$('gemelo-caso-form').onsubmit=e=>{e.preventDefault();run()};

async function run(){
 const caso=$('gemelo-caso').value,sector=$('gemelo-sector').value;if(!caso)return;
 stop();$('gemelo-run').disabled=true;status('Simulando el balance hídrico con los datos de campo y el clima real…');
 try{
  const d=await E.api('/api/gemelo/caso',{caso,sector,parametros:readParams(),paso:1});
  S.data=d;S.finca=null;S.saved.caso=d;showParams(d.parametros,d.area);renderCaso();status('');window.dispatchEvent(new Event('gemelo-calculado'));
  load3d(caso);
 }catch(error){status(error.message,true)}finally{$('gemelo-run').disabled=false}
}

/* ---------- Hoy en tu finca ---------- */
// Al abrir el paso 5 el programa se calcula solo si hay ubicación y el último resultado tiene más de 1 hora.
function autoRun(){
 const p=E.getProject(),r=S.saved.finca;if(!['finca','sensores','operacion'].includes(S.mode)||!section.open||$('gemelo-finca-run').disabled)return;
 if(!(p.nodos||[]).some(n=>n.tipo==='zona')||!(p.ubicacion||p.sistema_coordenadas!=='local_m'&&p.nodos?.length))return;
 if(r&&Date.now()-Date.parse(r.producido_utc||0)<3600e3)return;
 $('gemelo-finca-form').requestSubmit();
}
const ESTADO={bien:['✓','Bien'],regar_pronto:['💧','Regar pronto'],estres:['⚠','Con estrés']},NIVEL={critica:['⛔','Crítica'],aviso:['⚠','Aviso'],info:['ℹ','Para saber']};
function cuando(ts,ref){
 const d=new Date(ts+':00'),r=new Date(ref+':00'),dias=Math.round((new Date(ts.slice(0,10))-new Date(ref.slice(0,10)))/864e5),h=ts.slice(11,16);
 return dias===0?'hoy a las '+h:dias===1?'mañana a las '+h:dias===-1?'ayer a las '+h:d.toLocaleDateString('es-ES',{weekday:'long',day:'numeric'})+' a las '+h;
}
function cielo(r,i){
 const t=r.tiempo||{},ll=t.lluvia_mm?.[i],nb=t.nubes_pct?.[i],u=r.ubicacion,ts=r.zonas[0].serie.ts[i];
 const sol=window.FincaEntorno?.sol&&u?window.FincaEntorno.sol(u.lat,u.lon,ts,r.clima?.utc_offset_s??Math.round(u.lon/15)*3600).elevacion:10;
 if(ll>.1)return ['🌧','Lloviendo · '+fmt(ll,1)+' mm/h'];
 if(nb!=null&&nb>70)return ['☁','Nublado'];
 if(nb!=null&&nb>30)return [sol>0?'⛅':'☁','Algo nublado'];
 return sol>0?['☀','Despejado']:['🌙','Noche despejada'];
}
function sonda(z){const u=z.sensores?.ultima_humedad;if(!u)return '';const sim=z.sensores.origen?.includes('simulado');
 return `<small class="hoy-sonda"><span data-ayuda="sonda">Sonda</span>: ${fmt(u.valor,1)} % · ${u.hace_h===0?'esta hora':'hace '+u.hace_h+' h'}${sim?' · simulada':''}</small>`}
function alertaZona(id){const l=(S.saved.finca?.alertas||[]).filter(a=>a.zona_id===id&&a.nivel!=='info');return l.some(a=>a.nivel==='critica')?'critica':l.length?'aviso':''}
function badge(r){
 const b=$('step-monitor');if(!b)return;let el=b.querySelector('.step-badge');const graves=(r?.alertas||[]).filter(a=>a.nivel!=='info');
 if(!graves.length){el?.remove();return}
 if(!el){el=document.createElement('span');el.className='step-badge';b.append(el)}
 el.textContent=graves.length;el.dataset.nivel=graves.some(a=>a.nivel==='critica')?'critica':'aviso';el.setAttribute('aria-label',graves.length+(graves.length===1?' alerta':' alertas')+' del gemelo');el.title=el.getAttribute('aria-label');
}
function renderHoy(){
 const r=S.saved.finca,box=$('gemelo-hoy');badge(r);
 if(!r||!r.zonas?.[0]?.hoy){box.hidden=true;return}
 box.hidden=false;const i=r.ahora??Math.max(0,r.horas_prevision-1),ts=r.zonas[0].serie.ts[i],t=r.tiempo||{},[icono,texto]=cielo(r,i),d=r.deposito;
 const dv=d?.serie_m3?.[i],pct=d?Math.max(0,Math.min(100,100*dv/d.capacidad_m3)):null,alertas=r.alertas||[];
 const graves=alertas.filter(a=>a.nivel!=='info').length;
 const cuenta=(n,uno,varios)=>n?`${n} ${n===1?uno:varios}`:'',por=nv=>alertas.filter(a=>a.nivel===nv).length;
 const partes=[cuenta(por('critica'),'crítica','críticas'),cuenta(por('aviso'),'aviso','avisos'),cuenta(por('info'),'para saber','para saber')].filter(Boolean);
 $('gemelo-hoy-resumen').textContent=graves?' · '+partes.join(' · '):partes.length?' · todo en orden · '+partes.join(''):' · todo en orden';
 const ahora=`<div class="hoy-ahora"><div><span class="hoy-k">Ahora</span><strong>${esc(fechaHora(ts))}</strong></div>
  <div><span class="hoy-k">Tiempo</span><strong><span aria-hidden="true">${icono}</span> ${t.temp_c?.[i]!=null?fmt(t.temp_c[i],0)+' °C':'—'}</strong><small>${esc(texto)}</small></div>
  ${d?`<div><span class="hoy-k" data-ayuda="deposito_gemelo">Depósito</span><strong>${fmt(dv,1)} de ${fmt(d.capacidad_m3,0)} m³</strong><span class="hoy-bar" role="img" aria-label="Depósito al ${fmt(pct,0)} %"><i style="width:${pct}%"></i></span></div>`:''}${fichaOperacion(r)}</div>`;
 const zonas=`<div class="hoy-zonas">${r.zonas.map(z=>{const h=z.hoy,[ic,tx]=ESTADO[h.estado]||ESTADO.bien,pr=h.proximo_riego;
  return `<article class="hoy-zona" data-estado="${h.estado}"><header><strong>${esc(z.nombre)}</strong><span class="hoy-estado"><span aria-hidden="true">${ic}</span> ${tx}</span></header>
   <span class="hoy-k" data-ayuda="agua_util">Agua útil en el suelo</span><span class="hoy-bar" role="img" aria-label="Agua útil al ${fmt(h.agua_util_pct,0)} %"><i style="width:${h.agua_util_pct}%"></i></span><small>${fmt(h.agua_util_pct,0)} %${h.horas_hasta_estres!=null&&h.horas_hasta_estres>0?' · estrés en '+h.horas_hasta_estres+' h':''}</small>
   <p>Próximo riego: ${pr?(pr.en_curso?'<strong>regando ahora</strong>':'<strong>'+esc(cuando(pr.ts,ts))+'</strong>')+' · '+fmt(pr.minutos,0)+' min ('+fmt(pr.mm,1)+' mm)':'no hace falta en 7 días'}</p>${sonda(z)}</article>`}).join('')}</div>`;
 const lista=alertas.length?`<h4 data-ayuda="alerta">Alertas</h4><ul class="hoy-alertas">${alertas.map((a,k)=>{const [ic,nv]=NIVEL[a.nivel];
  return `<li data-nivel="${a.nivel}"><span class="hoy-nivel"><span aria-hidden="true">${ic}</span> ${nv}</span><div><strong>${esc(a.titulo)}</strong><span>${esc(a.detalle)}</span></div>${a.zona_id||a.cuando_ts?`<button type="button" data-alerta="${k}">Ver</button>`:''}</li>`}).join('')}</ul>`
  :'<p class="hoy-ok"><span aria-hidden="true">✓</span> Sin alertas: todo en orden para los próximos días.</p>';
 $('gemelo-hoy-body').innerHTML=ahora+zonas+lista;
 $('gemelo-hoy-body').querySelectorAll('[data-alerta]').forEach(b=>b.onclick=()=>verAlerta(alertas[+b.dataset.alerta]));
 $('gemelo-hoy-body').querySelector('[data-ver-operacion]')?.addEventListener('click',()=>setMode('operacion'));
 window.FincaAyuda?.decorar?.($('gemelo-hoy-body'));
}
// Ficha de «Hoy» con el gemelo en marcha: nivel de integración, modo, decisiones pendientes y siguiente riego.
function fichaOperacion(r){
 const o=window.FincaOperacion?.resumen?.()||r.operacion;if(!o||!E.getProject().id)return '';
 const nivel=o.nivel?.nombre||'Modelo digital',ref=o.ahora||r.zonas[0].serie.ts[r.ahora??0];
 const linea=o.activo?[o.modo==='automatico'?'automático':'asesor',o.por_decidir?`<strong>${o.por_decidir} por decidir</strong>`:'',
  o.proxima?`siguiente riego: ${esc(o.proxima.zona_nombre)} ${esc(window.FincaOperacion?.cuando?.(o.proxima.inicio,ref)||o.proxima.inicio)}`:''].filter(Boolean).join(' · '):'no se sincroniza solo';
 return `<div class="hoy-operacion"><span class="hoy-k" data-ayuda="nivel_integracion">Gemelo</span><strong>${o.activo?'<span class="op-punto" data-on="true" aria-hidden="true"></span>En marcha':'En pausa'} · ${esc(nivel)}</strong><small>${linea}</small><button type="button" data-ver-operacion>${o.activo?'Ver':'Poner en marcha'}</button></div>`;
}
function verAjuste(){setMode('sensores');$('sens-calibrar').scrollIntoView({block:'center',behavior:'smooth'});$('sens-calibrar').focus({preventScroll:true})}
// «Ver»: muestra la zona de la alerta en la maqueta y lleva el reproductor a la hora en que ocurre.
function verAlerta(a){
 if(a.tipo==='calibrar'||a.tipo==='desviacion')return verAjuste();
 if(!['finca','sensores','operacion'].includes(S.mode))setMode('finca');
 if(a.zona_id&&S.finca?.zonas.some(z=>z.id===a.zona_id)){S.zona=a.zona_id;stop();renderFinca();E.select?.(a.zona_id);window.FincaModelApp?.viewCamera?.('focus')}
 const s=current();if(s&&a.cuando_ts){const k=s.ts.indexOf(a.cuando_ts);if(k>=0){stop();S.index=k;if(!a.zona_id)setCursor(k)}}
 $('farm-model')?.scrollIntoView({block:'start',behavior:'smooth'});
}

/* ---------- Mi finca ---------- */
function presiones(){
 // Rango de presión de cada zona en el último cálculo vigente: el gemelo avisa si alguna queda fuera.
 const r=E.getResult(),info=E.info();if(!r?.principal||info.stale)return null;
 return Object.fromEntries(r.principal.zonas.map(z=>[z.id,{min:z.presion_min_bar,max:z.presion_max_bar,requerida:z.requerida_bar,max_admitida:z.max_admitida_bar}]));
}
function caudales(){
 // El mismo caudal en las dos herramientas: el de EPANET del último cálculo vigente o, si no hay, el nominal de cada zona.
 const r=E.getResult(),info=E.info();if(!r?.principal||info.stale)return null;
 return Object.fromEntries(r.principal.zonas.map(z=>[z.id,z.caudal_inicial_m3h]));
}
function showLocation(){
 const p=E.getProject(),u=p.ubicacion;
 $('gemelo-ubicacion-state').textContent=u?`Ubicación: ${fmt(u.lat,4)}, ${fmt(u.lon,4)}${u.lugar?' · '+u.lugar:''}. El clima se consulta en Open-Meteo para ese punto (también en «Comparar estrategias»).`:p.sistema_coordenadas!=='local_m'&&p.nodos?.length?'Se usará el centro de la finca sobre el mapa.':'Indica dónde está la finca: el modelo necesita su clima real.';
 if(u&&!$('gemelo-ubicacion').value)$('gemelo-ubicacion').value=`${u.lat}, ${u.lon}`;
 $('gemelo-flow-source').textContent=caudales()?'Caudal de cada zona: el calculado con EPANET en el paso 4.':'Caudal de cada zona: el nominal de sus propiedades (calcula en el paso 4 para usar el que llega de verdad con tu bomba).';
}
async function locate(){
 const text=$('gemelo-ubicacion').value.trim();if(!text)throw Error('Escribe unas coordenadas o pega un enlace de Google Maps');
 const r=await E.api('/api/localizar',{entrada:text});const [lon,lat]=r.coordenadas;
 const p=E.getProject();if(!E.replaceProject({...p,ubicacion:{lat:+lat.toFixed(6),lon:+lon.toFixed(6)}}))throw Error('Termina de editar las propiedades antes de fijar la ubicación');
 showLocation();return true;
}
$('gemelo-locate').onclick=async()=>{try{await locate();status('Ubicación fijada.');window.FincaEnsayo?.activate(section.open&&S.mode==='estrategias')}catch(error){status(error.message,true)}};
$('gemelo-finca-form').onsubmit=async e=>{
 e.preventDefault();$('gemelo-finca-run').disabled=true;stop();
 try{
  if(!E.getProject().ubicacion)await locate();
  status('Consultando el clima de Open-Meteo y simulando cada zona…');
  const r=await E.api('/api/gemelo/finca',{proyecto:E.getProject(),caudales:caudales(),presiones:presiones()});
  S.finca=r;S.data=null;S.saved.finca=r;S.zona=r.zonas[0].id;renderFinca();renderHoy();status(r.sin_contorno?.length?'Sin superficie, no se calculan: '+r.sin_contorno.join(', ')+'. Dibuja su contorno en el diseño.':'');window.dispatchEvent(new Event('gemelo-calculado'));
 }catch(error){status(error.message,true)}finally{$('gemelo-finca-run').disabled=false}
};

/* ---------- Sensores: lecturas de campo, ajuste del modelo y averías ---------- */
const ORIGEN={csv:'archivo',equipo:'equipo',simulado:'simulada'};
const fechaLocal=()=>{const d=new Date();return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0')};
const sensMsg=(html,err)=>{$('sens-msg').innerHTML=html||'';$('sens-msg').classList.toggle('error',!!err)};
const urlLecturas=p=>'/api/fincas/'+encodeURIComponent(p.id)+'/lecturas';
function ocupado(on){S.sensOcupado=on;for(const id of ['sens-subir','sens-simular','sens-borrar','sens-calibrar','sens-aplicar'])if($(id))$(id).disabled=on||!E.getProject().id}
function recalcular(){if(!$('gemelo-finca-run').disabled)$('gemelo-finca-form').requestSubmit()}
async function renderSensores(){
 const p=E.getProject(),guardada=!!p.id;ocupado(!!S.sensOcupado);
 $('sens-formato-texto').innerHTML=formatoHTML(p);
 if(!guardada){S.lecturas=null;$('sens-resumen').innerHTML='';$('sens-estado').innerHTML='Guarda la finca para poder añadirle lecturas: se guardan con ella. <button type="button" id="sens-guardar">Guardar la finca</button>';
  $('sens-guardar').onclick=async()=>{if(await E.saveProject())renderSensores()};return}
 try{const r=await E.api(urlLecturas(p));if(E.getProject().id!==p.id)return;S.lecturas=r.resumen;pintarResumen()}catch(error){sensMsg(esc(error.message),true)}
}
function pintarResumen(){
 const p=E.getProject(),res=S.lecturas||[],zonas=(p.nodos||[]).filter(n=>n.tipo==='zona');
 const sens=Object.fromEntries((S.saved.finca?.zonas||[]).map(z=>[z.id,z.sensores]));
 const valor=x=>x.tipo==='humedad'?fmt(x.ultimo,1)+' %':x.tipo==='lluvia_mm'?fmt(x.ultimo,1)+' mm':x.tipo==='caudal_l_h'?fmt(x.ultimo,0)+' L/h':fmt(x.ultimo,0)+' L';
 const celda=(zona,tipos)=>{const l=res.filter(x=>x.zona===zona&&tipos.includes(x.tipo));return l.length?l.map(x=>`${fmt(x.n,0)} lecturas · última ${valor(x)} <small class="muted">(${esc(fechaHora(x.hasta))})</small>`).join('<br>'):'<span class="muted">—</span>'};
 const origen=zona=>[...new Set(res.filter(x=>x.zona===zona).flatMap(x=>x.origen))].map(k=>`<span class="sens-origen" data-origen="${esc(k)}">${esc(ORIGEN[k]||k)}</span>`).join(' ')||'<span class="muted">—</span>';
 const estado=n=>{const s=sens[n.id],a=(s?.anomalias||[]).filter(x=>x.nivel!=='info'),cal=n.agronomia?.calibrada;
  const partes=a.map(x=>`<span class="sens-aviso" data-nivel="${x.nivel}"><span aria-hidden="true">${NIVEL[x.nivel][0]}</span> ${esc(x.titulo)}</span>`);
  if(s&&!a.length)partes.push('<span class="sens-ok"><span aria-hidden="true">✓</span> Sin averías</span>');
  if(cal)partes.push(`<small class="muted">Modelo ajustado el ${esc(cal.split('-').reverse().join('/'))}</small>`);
  return partes.join('<br>')||'<span class="muted">—</span>'};
 const filas=zonas.map(n=>`<tr><th scope="row">${esc(n.nombre||n.id)}</th><td>${celda(n.id,['humedad'])}</td><td>${celda(n.id,['riego_l','caudal_l_h'])}</td><td>${origen(n.id)}</td><td>${estado(n)}</td></tr>`);
 if(res.some(x=>x.zona===''))filas.push(`<tr><th scope="row">Pluviómetro <small class="muted">(toda la finca)</small></th><td colspan="2">${celda('',['lluvia_mm'])}</td><td>${origen('')}</td><td></td></tr>`);
 const total=res.reduce((a,x)=>a+x.n,0),simuladas=res.some(x=>x.origen.includes('simulado'));
 $('sens-estado').innerHTML=total?`${fmt(total,0)} lecturas guardadas. El gemelo las usa al calcular: el riego pasado es el medido y el estado del suelo se corrige con cada lectura de la sonda (<span data-ayuda="kalman">filtro de Kalman</span>).${simuladas?' <strong>Hay lecturas simuladas: no son de un sensor real.</strong>':''}`
  :'Aún no hay lecturas. Sube un archivo CSV de tus sensores o pulsa «Probar con sensores simulados» para ver cómo funciona.';
 $('sens-resumen').innerHTML=`<table><caption>Sensores de «${esc(p.nombre)}»</caption><thead><tr><th>Zona</th><th data-ayuda="sonda">Sonda de humedad</th><th>Caudalímetro</th><th>Origen</th><th>Estado</th></tr></thead><tbody>${filas.join('')}</tbody></table>`;
 window.FincaAyuda?.decorar?.($('sens-estado'));window.FincaAyuda?.decorar?.($('sens-resumen'));
}
function formatoHTML(p){
 const zonas=(p.nodos||[]).filter(n=>n.tipo==='zona').map(n=>esc(n.nombre||n.id)).join(', ')||'sus nombres';
 return `<p>Una fila por lectura, con columnas separadas por punto y coma (como guarda Excel en español) o por comas. La primera fila lleva los nombres:</p>
 <table class="sens-formato"><thead><tr><th>Columna</th><th>Qué es</th></tr></thead><tbody>
 <tr><td><code>fecha_hora</code></td><td>Hora local de la finca: 2026-12-07 14:00 o 07/12/2026 14:00. También en UTC, como 2026-12-07T13:00Z</td></tr>
 <tr><td><code>zona</code></td><td>Nombre o código de la zona (${zonas}). Vacía en el pluviómetro</td></tr>
 <tr><td><code>humedad</code></td><td>Humedad del suelo que mide la sonda, en % volumétrico</td></tr>
 <tr><td><code>litros</code></td><td>Agua que ha pasado por el caudalímetro desde la lectura anterior (o <code>contador</code>: la lectura acumulada)</td></tr>
 <tr><td><code>caudal</code></td><td>Caudal en ese momento, en L/h (opcional; afina la detección de fugas y atascos)</td></tr>
 <tr><td><code>lluvia</code></td><td>Milímetros del pluviómetro desde la lectura anterior</td></tr></tbody></table>
 <p>También vale una columna por sensor, como «humedad Zona 1» o «litros Zona 2». Una lectura de la misma hora que ya estaba la sustituye. Un valor imposible (humedad por encima del 66 %, litros negativos…) se guarda con su <span data-ayuda="calidad">calidad</span> marcada y el gemelo no lo usa.</p>
 ${p.id?`<p><strong>Equipos:</strong> un registrador o una placa (por ejemplo, un ESP32) puede enviar las lecturas en JSON mientras el gemelo está abierto en este ordenador (por seguridad no acepta otros equipos de la red):</p>
 <pre>POST http://${esc(location.host)}${esc(urlLecturas(p))}
{"lecturas": [{"ts": "2026-12-07T14:00", "zona": "Z1", "humedad": 23.4, "litros": 120}]}</pre>`:''}`;
}
async function enviarLecturas(body,nombre){
 const p=E.getProject();if(!p.id)return;
 if(!await E.ensureSaved())return sensMsg('Guarda los cambios de la finca antes de subir lecturas.',true);
 ocupado(true);sensMsg('Guardando las lecturas…');
 try{const r=await E.api(urlLecturas(p),body);S.lecturas=r.resumen;
  const ign=r.ignoradas.length?`<p>${r.ignoradas.length===1?'Una fila no se ha guardado':fmt(r.ignoradas.length,0)+' filas no se han guardado'}:</p><ul>${r.ignoradas.map(i=>`<li>${i.linea?'Línea '+i.linea+': ':''}${esc(i.motivo)}</li>`).join('')}</ul>`:'';
  const an=(r.anomalas||[]).length?`<p>${r.anomalas.length===1?'Una fila se guarda':fmt(r.anomalas.length,0)+' filas se guardan'} con <span data-ayuda="calidad">calidad</span> dudosa y el gemelo no las usa:</p><ul>${r.anomalas.map(i=>`<li>${i.linea?'Línea '+i.linea+': ':''}${esc(i.motivo)}</li>`).join('')}</ul>`:'';
  sensMsg(`<p><strong>${r.guardadas===1?'1 lectura guardada':fmt(r.guardadas,0)+' lecturas guardadas'}</strong> de ${esc(nombre)}.</p>${ign}${an}`,!r.guardadas);
  pintarResumen();if(r.guardadas)recalcular();
 }catch(error){sensMsg(esc(error.message),true)}finally{ocupado(false)}
}
$('sens-subir').onclick=()=>$('sens-archivo').click();
$('sens-archivo').onchange=async()=>{const f=$('sens-archivo').files[0];$('sens-archivo').value='';if(!f)return;
 if(f.size>1.9e6)return sensMsg('El archivo supera 1,9 MB: divídelo en partes (por ejemplo, uno por mes).',true);
 await enviarLecturas({csv:await f.text()},`«${f.name}»`)};
$('sens-plantilla').onclick=()=>{const p=E.getProject(),d=fechaLocal();
 const filas=['fecha_hora;zona;humedad;litros;caudal;lluvia',...(p.nodos||[]).filter(n=>n.tipo==='zona').map(n=>`${d} 08:00;${n.nombre||n.id};;;;`),`${d} 08:00;;;;;`];
 E.download?.(E.fileName(p.nombre,'_lecturas.csv'),'﻿'+filas.join('\r\n')+'\r\n','text/csv;charset=utf-8')};
$('sens-simular').onclick=async()=>{const p=E.getProject();if(!p.id)return;if(!await E.ensureSaved())return;
 ocupado(true);sensMsg('Creando lecturas simuladas de los últimos 10 días…');
 try{const r=await E.api(urlLecturas(p)+'/simular',{caudales:caudales()}),s=r.simulacion;S.lecturas=r.resumen;
  sensMsg(`<p><strong>${fmt(r.guardadas,0)} lecturas simuladas</strong> del ${esc(fechaHora(s.desde))} al ${esc(fechaHora(s.hasta))}: sonda de humedad y caudalímetro en cada zona, y un pluviómetro. <strong>No son de un sensor real</strong>; puedes borrarlas cuando quieras.</p>
   <p>${esc(s.campo)} Pulsa «Ajustar el modelo» para que el gemelo se acerque a ese campo.</p>
   ${s.averias.length?`<p>Averías escondidas para que el gemelo las encuentre (míralas en «Hoy en tu finca»):</p><ul>${s.averias.map(a=>`<li>${esc(a.zona)}: ${esc(a.detalle)}</li>`).join('')}</ul>`:''}`);
  S.ajuste=null;$('sens-ajuste').innerHTML='';pintarResumen();recalcular();
 }catch(error){sensMsg(esc(error.message),true)}finally{ocupado(false)}};
$('sens-borrar').onclick=async()=>{
 const p=E.getProject();if(!p.id)return;const n=(S.lecturas||[]).reduce((a,x)=>a+x.n,0);if(!n)return sensMsg('No hay lecturas que borrar.');
 const ok=window.FincaUX?.choose?await window.FincaUX.choose({title:'¿Borrar las lecturas?',message:`Se borrarán las ${fmt(n,0)} lecturas de «${p.nombre}». No se puede deshacer.`,ok:'Borrar lecturas',danger:true})==='ok':window.confirm('¿Borrar las lecturas?');
 if(!ok)return;ocupado(true);
 try{const r=await fetch(urlLecturas(p),{method:'DELETE'});const b=await r.json().catch(()=>({}));if(!r.ok)throw Error(b.error||'No se pudieron borrar las lecturas');
  S.lecturas=b.resumen||[];S.ajuste=null;$('sens-ajuste').innerHTML='';sensMsg(`${fmt(b.borradas,0)} lecturas borradas.`);pintarResumen();recalcular();
 }catch(error){sensMsg(esc(error.message),true)}finally{ocupado(false)}};
$('sens-calibrar').onclick=async()=>{const p=E.getProject();if(!p.id)return;if(!await E.ensureSaved())return;
 ocupado(true);$('sens-ajuste').innerHTML='<p class="small muted">Probando combinaciones de parámetros con tus lecturas…</p>';
 try{S.ajuste=await E.api('/api/gemelo/calibrar',{proyecto:E.getProject(),caudales:caudales()});pintarAjuste()}
 catch(error){$('sens-ajuste').innerHTML=`<p class="sens-error">${esc(error.message)}</p>`}finally{ocupado(false)}};
function pintarAjuste(){
 const r=S.ajuste;if(!r)return;
 const cambio=(a,b,d,u='')=>Math.abs(a-b)<1e-9?`${fmt(b,d)}${u}`:`${fmt(a,d)}${u} → <strong>${fmt(b,d)}${u}</strong>`;
 const filas=r.zonas.map(z=>{if(!z.antes)return `<tr><th scope="row">${esc(z.zona)}</th><td colspan="5" class="muted">${esc(z.motivo)}</td></tr>`;const a=z.antes,d=z.despues;
  return `<tr data-zona="${esc(z.zona_id)}"><th scope="row">${esc(z.zona)}</th><td>${cambio(a.superficie_mojada_m2,d.superficie_mojada_m2,0,' m²')}</td><td>${cambio(a.factor_et0,d.factor_et0,2)}</td><td>${cambio(a.tau_drenaje_h,d.tau_drenaje_h,1,' h')}${z.tau_distinguible?'':'<br><small class="muted">las lecturas no muestran drenaje</small>'}</td><td>${cambio(a.sesgo_sonda,d.sesgo_sonda,1,' pt')}</td>
   <td>${fmt(a.rmse,2)} → <strong>${fmt(d.rmse,2)}</strong> pt<br>${z.aplicable?`<span class="sens-ok"><span aria-hidden="true">✓</span> un ${fmt(z.mejora_pct,0)} % menos</span>`:`<small class="muted">${esc(z.motivo)}</small>`}</td></tr>`}).join('');
 const ok=r.zonas.filter(z=>z.aplicable);
 $('sens-ajuste').innerHTML=`<table><caption>Ajuste propuesto (antes → después)</caption><thead><tr><th>Zona</th><th data-ayuda="superficie_mojada">Superficie mojada</th><th data-ayuda="factor_et0">Consumo (factor de ET0)</th><th data-ayuda="drenaje">Drenaje τ</th><th data-ayuda="sesgo_sonda">Sesgo de la sonda</th><th data-ayuda="rmse">Error en la validación</th></tr></thead><tbody>${filas}</tbody></table>
  <p class="small muted">Son valores efectivos: con pocos días de datos, superficie, consumo y sesgo se compensan entre sí. Lo que cuenta es que, con ellos, el modelo siga a la sonda en días que no ha usado para ajustarse.</p>
  ${ok.length?`<div class="row"><button type="button" class="primary" id="sens-aplicar">Aplicar el ajuste a ${ok.length===1?esc(ok[0].zona):ok.length+' zonas'}</button></div>`:''}`;
 window.FincaAyuda?.decorar?.($('sens-ajuste'));
 if(ok.length)$('sens-aplicar').onclick=aplicarAjuste;
}
async function aplicarAjuste(){
 const r=S.ajuste,p=E.getProject(),hoy=fechaLocal();let n=0;
 for(const z of r.zonas.filter(z=>z.aplicable)){const nodo=p.nodos.find(x=>x.id===z.zona_id);if(!nodo)continue;const d=z.despues;n++;
  nodo.agronomia={...(nodo.agronomia||{}),superficie_mojada_m2:d.superficie_mojada_m2,factor_et0:d.factor_et0,tau_drenaje_h:d.tau_drenaje_h,sesgo_sonda:d.sesgo_sonda,calibrada:hoy}}
 if(!n||!E.replaceProject(p))return sensMsg('Termina de editar las propiedades antes de aplicar el ajuste.',true);
 await E.saveProject?.(true);S.ajuste=null;
 $('sens-ajuste').innerHTML=`<p class="sens-ok"><span aria-hidden="true">✓</span> Ajuste aplicado a ${n===1?'1 zona':n+' zonas'}: se guarda en sus propiedades de cultivo. Puedes deshacerlo con «Deshacer».</p>`;
 recalcular();
}
window.addEventListener('gemelo-calculado',()=>{if(S.mode==='sensores'&&S.lecturas)pintarResumen()});

/* ---------- Gráficas (SVG, un eje por gráfica) ---------- */
function svgEl(tag,attrs,parent){const n=document.createElementNS(SVGNS,tag);for(const k in attrs)n.setAttribute(k,attrs[k]);parent?.append(n);return n}
function niceTicks(lo,hi,n=4){const step=Math.pow(10,Math.floor(Math.log10((hi-lo)/n||1)));const m=[1,2,2.5,5,10].map(f=>f*step).find(s=>(hi-lo)/s<=n)||step*10;const out=[];for(let v=Math.ceil(lo/m)*m;v<=hi+1e-9;v+=m)out.push(+v.toFixed(6));return out}
function frame(svg,height){const w=Math.max(320,svg.parentElement.clientWidth||700);svg.setAttribute('viewBox',`0 0 ${w} ${height}`);svg.setAttribute('height',height);svg.replaceChildren();return {w,h:height,l:44,r:12,t:10,b:24}}
function timeAxis(svg,f,ts,x){
 const g=svgEl('g',{class:'axis'},svg);const n=ts.length,months=[];let last='';
 for(let i=0;i<n;i++){const k=ts[i].slice(0,7);if(k!==last){months.push(i);last=k}}
 const every=Math.max(1,Math.ceil(months.length/((f.w-f.l-f.r)/70)));
 months.forEach((i,k)=>{if(k%every)return;const d=new Date(ts[i].slice(0,10)+'T00:00');svgEl('text',{x:x(i),y:f.h-6,'text-anchor':'middle'},g).textContent=d.toLocaleDateString('es-ES',{month:'short',year:months.length>8?undefined:'2-digit'})});
 if(months.length<=1){const step=Math.max(1,Math.floor(n/6));for(let i=0;i<n;i+=step)svgEl('text',{x:x(i),y:f.h-6,'text-anchor':'middle'},g).textContent=fecha(ts[i])}
}
function yAxis(svg,f,ticks,y,unit){const g=svgEl('g',{class:'axis'},svg);for(const v of ticks){svgEl('line',{x1:f.l,x2:f.w-f.r,y1:y(v),y2:y(v),class:'grid'},g);svgEl('text',{x:f.l-6,y:y(v)+4,'text-anchor':'end'},g).textContent=fmt(v,1)}
 svgEl('text',{x:4,y:f.t+2,class:'unit'},g).textContent=unit}
function pathOf(vals,x,y){let d='',pen=false;for(let i=0;i<vals.length;i++){const v=vals[i];if(v==null){pen=false;continue}d+=(pen?'L':'M')+x(i).toFixed(1)+' '+y(v).toFixed(1);pen=true}return d}

let chartState=null;
function drawMain(){
 const sv=$('gemelo-chart'),s=current();if(!s)return;
 const f=frame(sv,300),n=s.ts.length,esc=s.escala;
 const banda=S.finca&&s.inc?.some(v=>v!=null);const vals=[...s.sim,...s.med.filter(v=>v!=null),...(banda?s.sim.map((v,i)=>v+(s.inc[i]||0)):[]),...(banda?s.sim.map((v,i)=>v-(s.inc[i]||0)):[])];let lo=Math.min(esc.pwp,...vals),hi=S.finca?Math.max(esc.fc+3,...vals):Math.max(esc.sp,...vals);lo=Math.max(0,Math.floor(lo/5)*5-5);hi=S.finca?Math.ceil(hi):Math.ceil(hi/5)*5+2;
 const x=i=>f.l+(f.w-f.l-f.r)*(n<2?0:i/(n-1)),y=v=>f.t+(f.h-f.t-f.b)*(1-(v-lo)/(hi-lo));
 // Franja de estrés (Ks por debajo de KS_ESTRES, el mismo umbral que usa el servidor) y previsión.
 const shade=svgEl('g',{},sv);let a=null;
 for(let i=0;i<=n;i++){const on=i<n&&s.ks[i]<KS_ESTRES;if(on&&a==null)a=i;if(!on&&a!=null){svgEl('rect',{x:x(a),y:f.t,width:Math.max(1,x(i-1)-x(a)),height:f.h-f.t-f.b,class:'stress'},shade);a=null}}
 if(s.futuro!=null&&s.futuro<n)svgEl('rect',{x:x(s.futuro),y:f.t,width:x(n-1)-x(s.futuro),height:f.h-f.t-f.b,class:'forecast'},shade);
 if(s.futuro!=null)svgEl('text',{x:Math.max(f.l+4,x(Math.max(0,s.futuro))-6),y:f.h-f.b-6,'text-anchor':'end',class:'past-label'},shade).textContent=s.cobertura?'← riego medido por el caudalímetro':'← riego supuesto por el modelo';
 yAxis(sv,f,niceTicks(lo,hi,5),y,s.unidad);
 // Umbrales agronómicos de la sonda.
 const th=svgEl('g',{class:'thresholds'},sv);
 const marks=S.finca?[['fc','Capacidad de campo'],['umbral','Umbral de riego'],['pwp','Marchitez']]:[['sp','Saturación'],['fc','Capacidad de campo'],['madp','Umbral de riego'],['pwp','Marchitez']];
 if(S.finca)esc.umbral=s.umbral;
 for(const[k,t]of marks){if(esc[k]==null||esc[k]>hi)continue;svgEl('line',{x1:f.l,x2:f.w-f.r,y1:y(esc[k]),y2:y(esc[k]),class:'th th-'+k},th);svgEl('text',{x:f.w-f.r-4,y:y(esc[k])-4,'text-anchor':'end'},th).textContent=t}
 if(s.corte!=null){const g=svgEl('g',{class:'divider'},sv);svgEl('line',{x1:x(s.corte),x2:x(s.corte),y1:f.t,y2:f.h-f.b},g);svgEl('text',{x:x(s.corte)-6,y:f.t+12,'text-anchor':'end'},g).textContent='calibración';svgEl('text',{x:x(s.corte)+6,y:f.t+12},g).textContent='validación'}
 if(banda){let d='';const idx=s.sim.map((_,i)=>i).filter(i=>s.inc[i]!=null);if(idx.length){d='M'+idx.map(i=>x(i).toFixed(1)+' '+y(s.sim[i]+s.inc[i]).toFixed(1)).join('L')+'L'+idx.reverse().map(i=>x(i).toFixed(1)+' '+y(s.sim[i]-s.inc[i]).toFixed(1)).join('L')+'Z';svgEl('path',{d,class:'band'},sv)}}
 svgEl('path',{d:pathOf(s.sim,x,y),class:'series s-model'},sv);
 if(s.med.some(v=>v!=null))svgEl('path',{d:pathOf(s.med,x,y),class:'series s-measure'},sv);
 if(!S.finca){const syncs=svgEl('g',{class:'syncs'},sv);s.sync.forEach((v,i)=>{if(v)svgEl('line',{x1:x(i),x2:x(i),y1:f.h-f.b,y2:f.h-f.b-6},syncs)})}
 timeAxis(sv,f,s.ts,x);
 const cursor=svgEl('line',{class:'cursor',y1:f.t,y2:f.h-f.b},sv);
 chartState={f,x,y,n,cursor};
 sv.setAttribute('aria-label',`Humedad de la sonda y del modelo del ${fechaHora(s.ts[0])} al ${fechaHora(s.ts[n-1])}`);
 const legend=[['s-measure','Medida de la sonda',s.med.some(v=>v!=null)],['s-model',S.finca?(banda?'Estado estimado (modelo + sonda)':'Humedad simulada (FAO-56)'):'Modelo FAO-56',true],['band','Incertidumbre del estado (±2σ)',banda],['stress','Estrés hídrico (Ks < '+fmt(KS_ESTRES,2)+')',true],['forecast','Previsión (7 días)',s.futuro!=null]];
 $('gemelo-legend').innerHTML=legend.filter(l=>l[2]).map(([c,t])=>`<span><i class="key ${c}"></i>${t}</span>`).join('');
 drawDaily();setCursor(S.index);
}
function daily(s){
 const out=[];let cur=null;
 s.ts.forEach((t,i)=>{const d=t.slice(0,10);if(!cur||cur.d!==d){cur={d,i,riego:0,lluvia:0,etc:0,et0:0,ks:1,dp:0,med:[],sim:[]};out.push(cur)}
  cur.riego+=s.riego[i];cur.lluvia+=s.lluvia[i];cur.etc+=s.etc[i];cur.et0+=s.et0[i];cur.dp+=s.dp[i];cur.ks=Math.min(cur.ks,s.ks[i]);if(s.med[i]!=null)cur.med.push(s.med[i]);cur.sim.push(s.sim[i])});
 return out;
}
function drawDaily(){
 const sv=$('gemelo-chart2'),s=current();const days=daily(s),f=frame(sv,170),n=days.length;
 // Eje acotado: con el riego expresado sobre el bulbo húmedo, unos pocos días muy altos aplastarían la ETc.
 const entradas=days.map(d=>d.riego+d.lluvia).filter(v=>v>0).sort((a,b)=>a-b),p90=entradas[Math.floor(entradas.length*.9)]||0;
 const hi=Math.max(1,...days.map(d=>d.etc*1.6),p90);const top=niceTicks(0,hi*1.05,4);const ymax=top[top.length-1]||hi;
 const bw=(f.w-f.l-f.r)/n,x=i=>f.l+bw*i,y=v=>f.t+(f.h-f.t-f.b)*(1-Math.min(v,ymax)/ymax);
 yAxis(sv,f,top,y,'mm');
 const g=svgEl('g',{},sv),gap=bw>4?1:0;let recortados=0;
  const pastDay=s.futuro!=null?s.ts[Math.min(s.futuro,s.ts.length-1)].slice(0,10):null;
  // Días pasados sin caudalímetro: su riego lo pone el modelo (con caudalímetro es el medido).
  const supuesto=d=>!!(pastDay&&d.d<pastDay&&!(s.cobertura&&d.d>=s.cobertura[0].slice(0,10)&&d.d<=s.cobertura[1].slice(0,10)));const supuestos=days.filter(d=>d.riego>0&&supuesto(d)).length;
 days.forEach((d,i)=>{let base=0;for(const[k,c]of[['riego','b-irrigation'],['lluvia','b-rain']]){const v=d[k];if(v<=0||base>=ymax)continue;const y0=y(base),y1=y(base+v);svgEl('rect',{x:x(i)+gap,y:y1+(base?1:0),width:Math.max(.6,bw-2*gap),height:Math.max(.5,y0-y1-(base?1:0)),class:'bar '+c+(k==='riego'&&supuesto(d)?' b-assumed':''),rx:bw>6?2:0},g);base+=v}
  if(base>ymax){recortados++;svgEl('path',{d:`M${x(i)+bw/2-3} ${f.t+5}l3 -5l3 5z`,class:'clip-mark'},g)}});
 S.recortados=recortados;
 svgEl('path',{d:pathOf(days.map(d=>d.etc),i=>x(i)+bw/2,y),class:'series s-etc'},sv);
 const ts=days.map(d=>d.d+'T00:00');timeAxis(sv,f,ts,i=>x(i)+bw/2);
 const cursor=svgEl('line',{class:'cursor',y1:f.t,y2:f.h-f.b},sv);
 sv.setAttribute('aria-label','Riego, lluvia y evapotranspiración del cultivo por día');
 $('gemelo-legend2').innerHTML='<span><i class="key b-irrigation"></i>Riego</span>'+(S.finca&&supuestos?'<span><i class="key b-irrigation b-assumed"></i>Riego pasado (supuesto por el modelo)</span>':'')+(S.finca&&s.cobertura?'<span class="muted">Riego pasado: el medido por el caudalímetro</span>':'')+'<span><i class="key b-rain"></i>Lluvia</span><span><i class="key s-etc"></i>ETc (cultivo)</span>'+(S.recortados?`<span class="muted">▲ ${S.recortados} ${S.recortados===1?'día':'días'} por encima de la escala (ver tabla)</span>`:'');
 S.days=days;S.dayChart={f,x,bw,cursor};
}
function hoverSetup(wrapId,tipId,toIndex,html){
 const wrap=$(wrapId),tip=$(tipId);
 wrap.onpointermove=e=>{const r=wrap.querySelector('svg').getBoundingClientRect();const i=toIndex((e.clientX-r.left)/r.width);if(i==null){tip.hidden=true;return}
  tip.innerHTML=html(i);tip.hidden=false;const left=Math.min(r.width-tip.offsetWidth-4,Math.max(4,e.clientX-r.left+12));tip.style.left=left+'px';tip.style.top='8px'};
 wrap.onpointerleave=()=>{tip.hidden=true};
 wrap.onclick=e=>{const r=wrap.querySelector('svg').getBoundingClientRect();const i=toIndex((e.clientX-r.left)/r.width);if(i!=null){stop();setCursor(wrapId==='gemelo-chart-wrap'?i:S.days[i].i)}};
}
hoverSetup('gemelo-chart-wrap','gemelo-tip',frac=>{if(!chartState)return null;const {f,n}=chartState,w=f.w;const px=frac*w;return Math.max(0,Math.min(n-1,Math.round((px-f.l)/(w-f.l-f.r)*(n-1))))},
 // Sin sonda (programa de 7 días) no se muestran ni su lectura ni los coeficientes del modelo.
 i=>{const s=current(),probe=s.med?.some(v=>v!=null);return `<strong>${fechaHora(s.ts[i])}</strong>${probe?`<span>Sonda: ${fmt(s.med[i])} ${s.unidadCorta}</span>`:''}<span>${S.finca&&s.inc?.[i]!=null?'Estado':'Modelo'}: ${fmt(s.sim[i])}${S.finca&&s.inc?.[i]!=null?' ± '+fmt(s.inc[i],1):''} ${s.unidadCorta}</span>${probe?`<span>Ks: ${fmt(s.ks[i],2)} · Kcb: ${fmt(s.kcb[i],2)}</span>`:''}`});
hoverSetup('gemelo-chart2-wrap','gemelo-tip2',frac=>{if(!S.dayChart)return null;const {f,bw}=S.dayChart,w=f.w;const i=Math.floor((frac*w-f.l)/bw);return i>=0&&i<S.days.length?i:null},
 i=>{const d=S.days[i];return `<strong>${fecha(d.d+'T00:00')}</strong><span>Riego: ${fmt(d.riego)} mm</span><span>Lluvia: ${fmt(d.lluvia)} mm</span><span>ETc: ${fmt(d.etc,2)} mm · ET0: ${fmt(d.et0,2)} mm</span>`});

/* ---------- Serie activa ---------- */
function current(){
 if(S.data){const d=S.data,s=d.serie;return {...s,escala:d.escala,corte:Math.floor(d.corte.indice/d.paso_horas),futuro:null,unidad:d.escala.unidad,unidadCorta:'% sonda'}}
 if(S.finca){const z=S.finca.zonas.find(z=>z.id===S.zona)||S.finca.zonas[0];return {...z.serie,escala:{...z.escala},umbral:z.umbral_pct,corte:null,futuro:S.finca.horas_prevision,unidad:'% vol.',unidadCorta:'% vol.',cobertura:z.sensores?.cobertura_riego||null}}
 return null;
}
function setCursor(i){
 const s=current();if(!s||!chartState)return;i=Math.max(0,Math.min(s.ts.length-1,i|0));S.index=i;
 const {x,cursor}=chartState;cursor.setAttribute('x1',x(i));cursor.setAttribute('x2',x(i));
 if(S.dayChart){const k=S.days.findIndex(d=>d.d===s.ts[i].slice(0,10));const cx=S.dayChart.x(k)+S.dayChart.bw/2;S.dayChart.cursor.setAttribute('x1',cx);S.dayChart.cursor.setAttribute('x2',cx)}
 $('gemelo-time').max=s.ts.length-1;$('gemelo-time').value=i;$('gemelo-when').textContent=fechaHora(s.ts[i]);
 const est=s.ks[i]<KS_ESTRES?' · el cultivo está en estrés hídrico':'';
 $('gemelo-readout').textContent=`${fechaHora(s.ts[i])} · ${S.data?`sonda ${fmt(s.med[i])} ${s.unidadCorta} · modelo ${fmt(s.sim[i])} ${s.unidadCorta}`:(s.med[i]!=null?`sonda ${fmt(s.med[i])} % vol. · estado ${fmt(s.sim[i])} ± ${fmt(s.inc[i],1)} % vol.`:`humedad ${fmt(s.sim[i])}${s.inc?.[i]!=null?' ± '+fmt(s.inc[i],1):''} % vol.`)} · el suelo ha perdido ${fmt(s.dr[i])} mm de los ${fmt(s.raw[i])} mm fáciles de extraer${est}${s.riego[i]>0?' · regando':''}`;
 push3d(i);
}
$('gemelo-time').oninput=e=>{stop();setCursor(+e.target.value)};
function stop(){if(S.timer){cancelAnimationFrame(S.timer);S.timer=null}$('gemelo-play').setAttribute('aria-pressed','false');$('gemelo-play').textContent='▶ Reproducir'}
$('gemelo-play').onclick=()=>{
 if(S.timer)return stop();const s=current();if(!s)return;if(S.index>=s.ts.length-1)S.index=0;
 $('gemelo-play').setAttribute('aria-pressed','true');$('gemelo-play').textContent='❚❚ Pausa';let last=performance.now(),acc=0;
 const tick=t=>{const horas=+$('gemelo-speed').value*(S.data?1/S.data.paso_horas:1);acc+=(t-last)/1000*horas;last=t;if(acc>=1){const k=Math.floor(acc);acc-=k;setCursor(S.index+k)}
  if(S.index>=s.ts.length-1)return stop();S.timer=requestAnimationFrame(tick)};
 S.timer=requestAnimationFrame(tick);
};

/* ---------- Maqueta 3D ---------- */
S.others={};
async function load3d(caso){
 S.others={};const links=linked().filter(n=>n.agronomia.gemelo.caso===caso);if(!links.length)return;
 const sel=$('gemelo-sector').value;
 await Promise.all(links.map(async n=>{const sec=String(n.agronomia.gemelo.sector);
  if(sec===sel){S.others[n.id]={serie:S.data.serie,escala:S.data.escala,nombre:n.nombre};return}
  try{const d=await E.api('/api/gemelo/caso',{caso,sector:sec,paso:1});S.others[n.id]={serie:d.serie,escala:d.escala,nombre:n.nombre}}catch{}
 }));
 push3d(S.index);
}
function push3d(i){
 if(!$('gemelo-3d').checked||!section.open||!window.FincaModelApp)return;
 const s=current();if(!s)return;const ts=s.ts[i],zonas={};let regando=false;
const mojado=(v,e)=>window.FincaCore.humedadRelativa(v,e.pwp,e.fc);
 if(S.data){for(const[id,o]of Object.entries(S.others)){const k=o.serie.ts.indexOf(ts);if(k<0)continue;const med=o.serie.med[k],sim=o.serie.sim[k];regando||=o.serie.riego[k]>0;
   const reg=o.serie.riego[k]>0;
   zonas[id]={humedad_pct:med??sim,mojado:mojado(med??sim,o.escala),texto:med==null?`modelo ${fmt(sim,0)} % · sin dato de sonda`:`sonda ${fmt(med,0)} % / modelo ${fmt(sim,0)} %`,ks:o.serie.ks?.[k],regando:reg}}}
 if(S.finca){for(const z of S.finca.zonas){const sim=z.serie.sim[i],reg=z.serie.riego[i]>0;regando||=reg;
   const med=z.serie.med?.[i];zonas[z.id]={humedad_pct:sim,mojado:mojado(sim,z.escala),texto:`${med!=null?'sonda '+fmt(med,0)+' % · gemelo ':'modelo '}${fmt(sim,0)} %${z.serie.ks[i]<KS_ESTRES?' · estrés':''}`,ks:z.serie.ks[i],regando:reg,crecimiento:crecimiento(z,ts),alerta:alertaZona(z.id)}}}
 if(!Object.keys(zonas).length)return;
 if(S.agua==null)S.agua=E.getDesignState().project.escenario?.agua_m3??4;
 // Depósito: en «Mi finca», el nivel simulado hora a hora (con el relleno nocturno); en los casos reales, el del diseño.
 const dep=S.finca?.deposito?.serie_m3?.[i];
 window.FincaModelApp.setTelemetry({deposito_m3:dep??S.agua,bomba_activa:regando,zonas});
 // Sol, nubes, lluvia y viento de esa hora en la ubicación de la finca.
 const src=S.data||S.finca,u=S.data?src.caso.ubicacion:src.ubicacion,t=src.tiempo||{};
 if(u)window.FincaModelApp.setAmbiente?.({ts,lat:u.lat,lon:u.lon,offset:src.clima?.utc_offset_s??Math.round(u.lon/15)*3600,nubes_pct:t.nubes_pct?.[i]??0,lluvia_mm:t.lluvia_mm?.[i]??0,viento_kmh:t.viento_kmh?.[i]??0,temp_c:t.temp_c?.[i]});
}
// Cultivos anuales: fracción de su crecimiento (0 al sembrar, 1 al acabar el desarrollo) según la fecha de siembra.
function crecimiento(z,ts){const ini=z.parametros?.inicio_cultivo,e=z.etapas;if(!ini||!e)return null;const d=(Date.parse(ts.slice(0,10))-Date.parse(String(ini).slice(0,10)))/864e5;return Math.max(0,Math.min(1,d/(e[0]+e[1])))}
function clear3d(){window.FincaModelApp?.setTelemetry(null);window.FincaModelApp?.setAmbiente?.(null)}
$('gemelo-3d').onchange=()=>{if($('gemelo-3d').checked)push3d(S.index);else clear3d()};

/* ---------- Resultados ---------- */
const tile=(label,value,hint,ayuda)=>`<div class="metric"><span${ayuda?` data-ayuda="${ayuda}"`:''}>${esc(label)}</span><strong>${value}</strong>${hint?`<small>${esc(hint)}</small>`:''}</div>`;
function metricRow(name,m){return `<tr><th scope="row">${esc(name)}</th><td>${fmt(m?.n,0)}</td><td>${fmt(m?.rmse,2)}</td><td>${fmt(m?.mae,2)}</td><td>${fmt(m?.sesgo,2)}</td><td>${fmt(m?.r2,2)}</td><td>${fmt(m?.nse,2)}</td><td>${fmt(m?.kge,2)}</td></tr>`}
function renderCaso(){
 const d=S.data,m=d.metricas,v=m.validacion,dg=d.diagnostico;
 $('gemelo-state').hidden=false;$('gemelo-state').textContent=d.caso.nombre;
 $('gemelo-chart-title').textContent=`Humedad del suelo · ${d.sector.nombre}`;
 $('gemelo-tiles').innerHTML=tile('RMSE en validación',fmt(v.rmse,1)+' pt','error típico frente a la sonda','rmse')+tile('NSE en validación',fmt(v.nse,2),'1 = perfecto · 0 = como la media','nse')+tile('KGE en validación',fmt(v.kge,2),'correlación, sesgo y variabilidad','kge')+
  (m.acierto_clases_pct!=null?tile('Acierto de estado',fmt(m.acierto_clases_pct,0)+' %','peligro / estrés / óptimo / exceso'):'')+
  tile('Agua aplicada',fmt(d.riego_total_l/1000,2)+' m³',`≈ ${fmt(dg.riego_mm/Math.max(1,dg.dias),1)} mm/día sobre el bulbo húmedo de ${fmt(d.area.m2,1)} m²`)+tile('Días con estrés',fmt(dg.dias_estres,0)+' de '+fmt(dg.dias,0),'según el modelo','estres');
 const c=d.comparativa;
 $('gemelo-compare').innerHTML=`<p class="small muted metrics-legend">Pulsa «?» en cada indicador para ver qué mide.</p><table><caption>Ajuste del modelo frente a la sonda (puntos de la sonda)</caption><thead><tr><th>Configuración</th><th>Horas</th><th data-ayuda="rmse">RMSE</th><th>MAE</th><th>Sesgo</th><th>R²</th><th data-ayuda="nse">NSE</th><th data-ayuda="kge">KGE</th></tr></thead><tbody>
  ${metricRow('Elegida · calibración',m.calibracion)}${metricRow('Elegida · validación',m.validacion)}${metricRow('Modelo libre · validación',c.nunca.validacion)}${metricRow('Gemelo sincronizado cada 24 h · validación',c.diaria.validacion)}</tbody></table>
  <p class="small muted">Modelo libre: solo recibe clima y riego, sin corregirse nunca con la sonda. Gemelo sincronizado: cada medianoche toma la lectura de la sonda como estado y predice las 24 h siguientes, como haría en explotación. Área del bulbo ${d.area.origen==='identificada'?`identificada con ${d.area.eventos} riegos de la calibración`:d.area.origen==='usuario'?'indicada por ti':'por defecto (no hubo riegos suficientes)'}.</p>`;
 $('gemelo-zones').innerHTML='';
 balanceTable(d.balance_mm);dailyTable();
 sourceNote(d.caso.fuente,d.caso.notas,d.clima,d.caso.ubicacion);
 $('gemelo-out').hidden=false;S.index=0;requestAnimationFrame(drawMain);
}
function renderFinca(){
 const r=S.finca,z=r.zonas.find(z=>z.id===S.zona)||r.zonas[0];
 $('gemelo-state').hidden=false;$('gemelo-state').textContent=r.clima?.copia_guardada!=null?'Clima: copia guardada de hace '+fmt(r.clima.copia_guardada,0)+' h':'Clima real · Open-Meteo';
 $('gemelo-chart-title').textContent=`Humedad del suelo simulada · ${z.nombre}`;
 const total=r.zonas.reduce((a,z)=>a+z.recomendacion.riego_m3_7d,0);
 const rz=z.recomendacion;
 $('gemelo-tiles').innerHTML=tile('Riego de '+z.nombre+' en 7 días',fmt(rz.riego_m3_7d,2)+' m³',fmt(rz.riego_mm_7d,0)+' mm · '+fmt(rz.horas_bomba_7d,1)+' h de riego')+tile('Consumo del cultivo (ETc)',fmt(rz.etc_mm_7d,1)+' mm','próximos 7 días','etc')+
  tile('Lluvia prevista',fmt(rz.lluvia_mm_7d,1)+' mm','próximos 7 días · Open-Meteo')+tile('Próximo riego',rz.siguiente_riego?fechaHora(rz.siguiente_riego):'No hace falta','cuando el suelo pierde el agua fácil de extraer')+tile('Todas las zonas',fmt(total,2)+' m³','riego previsto en 7 días');
 $('gemelo-compare').innerHTML='';
 $('gemelo-zones').innerHTML=`<table><caption>Programa propuesto para los próximos 7 días (pulsa una zona para verla)</caption><thead><tr><th>Zona</th><th>Cultivo</th><th>Lámina</th><th>Riego</th><th>Volumen</th><th>Horas de bomba</th><th>Próximo riego</th><th>Caudal</th></tr></thead><tbody>${r.zonas.map(x=>`<tr data-zona="${esc(x.id)}" class="${x.id===z.id?'selected':''}"><th scope="row">${esc(x.nombre)}</th><td>${esc(r.catalogo.cultivos[x.cultivo]||x.cultivo)}</td><td>${fmt(x.lamina_mm_h,2)} mm/h</td><td>${fmt(x.recomendacion.riego_mm_7d)} mm</td><td>${fmt(x.recomendacion.riego_m3_7d,2)} m³</td><td>${fmt(x.recomendacion.horas_bomba_7d)} h</td><td>${x.recomendacion.siguiente_riego?fechaHora(x.recomendacion.siguiente_riego):'—'}</td><td>${x.recomendacion.caudal_suficiente?'✓ Suficiente':`<span class="gemelo-warn">⚠ Insuficiente · harían falta ${fmt(x.recomendacion.horas_dia_necesarias,1)} h de riego al día (hay ${x.recomendacion.horas_ventana} h)</span>`}<small class="muted"> · ${fmt(x.caudal_m3h,2)} m³/h ${x.origen_caudal==='epanet'?'(EPANET)':'(nominal)'}</small></td></tr>`).join('')}</tbody></table>
 ${r.zonas.some(x=>!x.recomendacion.caudal_suficiente)?'<p class="pending-note">⚠ En alguna zona el caudal no basta: regando de '+r.ventana_riego[0]+' a '+r.ventana_riego[1]+' h el cultivo pasaría estrés o el suelo acabaría por debajo del umbral. Aumenta su caudal, revisa la superficie mojada en sus propiedades o divide el riego en más sectores.</p>':''}<p class="small muted">Lámina = caudal de la zona ÷ superficie mojada (o la de la zona si no se indica). El modelo riega entre las ${r.ventana_riego[0]} y las ${r.ventana_riego[1]} h cuando el suelo pierde el agua fácil de extraer (RAW) y para al volver a capacidad de campo. Estado inicial: capacidad de campo hace 14 días${r.lecturas?.zonas?'; donde hay sonda, el estado se corrige con sus lecturas':''}.</p>`;
 $('gemelo-zones').querySelectorAll('tr[data-zona]').forEach(tr=>tr.onclick=()=>{S.zona=tr.dataset.zona;renderFinca()});
 balanceTable(null);dailyTable();
 const lec=r.lecturas||{};
 sourceNote(null,lec.zonas?['Con lecturas de campo: el riego pasado es el medido por el caudalímetro y el estado del suelo se corrige con cada lectura de la sonda (filtro de Kalman). La banda muestra su incertidumbre, que crece en la previsión porque ya no hay lecturas.',r.clima?.lluvia_medida&&'La lluvia pasada es la del pluviómetro de la finca.',lec.origen?.includes('simulado')&&'Hay lecturas simuladas: no son de un sensor real.'].filter(Boolean)
  :['Simulación sin sonda: muestra el estado esperado del suelo y el riego que haría falta con el clima observado y previsto. Con sensores (pestaña «Sensores») el gemelo se corrige con tu finca.'],r.clima,r.ubicacion);
 $('gemelo-out').hidden=false;S.index=Math.max(0,r.horas_prevision-1);requestAnimationFrame(drawMain);
}
function balanceTable(b){
 if(!b){$('gemelo-balance-details').hidden=true;return}$('gemelo-balance-details').hidden=false;
 const rows=[['Lluvia',b.lluvia],['Riego',b.riego],['Evapotranspiración del cultivo',-b.etc],['Drenaje bajo las raíces',-b.dp],['Excedente lateral (bulbo saturado)',-b.escorrentia],['Corrección por sincronización con la sonda',b.sincronizado],['Variación del agua del suelo',-b.delta_almacen],['Cierre del balance',b.cierre]];
 $('gemelo-balance').innerHTML=`<table><thead><tr><th>Término</th><th>mm</th></tr></thead><tbody>${rows.map(([t,v])=>`<tr><th scope="row">${t}</th><td>${fmt(v,1)}</td></tr>`).join('')}</tbody></table><p class="small muted">Entradas positivas, salidas negativas. El cierre debe ser 0: comprueba que el modelo conserva el agua.</p>`;
}
function dailyTable(){
 const s=current(),days=daily(s),probe=s.med?.some(v=>v!=null);const avg=a=>{const v=a.filter(x=>x!=null);return v.length?v.reduce((x,y)=>x+y,0)/v.length:null};
 $('gemelo-table').innerHTML=`<table><thead><tr><th>Día</th>${probe?'<th>Sonda (media)</th>':''}<th>Modelo (media)</th><th>Riego mm</th><th>Lluvia mm</th><th data-ayuda="et0">ET0 mm</th><th data-ayuda="etc">ETc mm</th><th data-ayuda="estres">Ks mín.</th></tr></thead><tbody>${days.map(d=>`<tr><th scope="row">${d.d}</th>${probe?`<td>${fmt(avg(d.med))}</td>`:''}<td>${fmt(avg(d.sim))}</td><td>${fmt(d.riego)}</td><td>${fmt(d.lluvia)}</td><td>${fmt(d.et0,2)}</td><td>${fmt(d.etc,2)}</td><td>${fmt(d.ks,2)}</td></tr>`).join('')}</tbody></table>`;
}
function sourceNote(fuente,notas,clima,u){
 const parts=[];
 if(fuente)parts.push(`<p><strong>Datos de campo:</strong> <a href="${esc(fuente.url)}" target="_blank" rel="noopener">${esc(fuente.titulo)}</a> · DOI ${esc(fuente.doi)} · ${esc(fuente.licencia)}.</p><ul>${fuente.citas.map(c=>`<li>${esc(c)}</li>`).join('')}</ul>`);
 if(notas?.length)parts.push(`<ul>${notas.map(n=>`<li>${esc(n)}</li>`).join('')}</ul>`);
 if(u&&S.mode==='caso')parts.push(`<p>Ubicación: ${fmt(u.lat,4)}, ${fmt(u.lon,4)}${u.aproximada?' (aproximada)':''}.</p>`);
 if(clima)parts.push(`<p><a href="${esc(clima.atribucion.url)}" target="_blank" rel="noopener">${esc(clima.atribucion.texto)}</a> (${esc(clima.atribucion.licencia)}) · ET0 FAO-56 Penman-Monteith y precipitación horarias${clima.origen==='cache'?' · copia guardada':''}.</p>`);
 $('gemelo-source-note').innerHTML=parts.join('');
}
$('gemelo-csv').onclick=()=>{const s=current();if(!s)return;const keys=['ts','med','sim','et0','etc','riego','lluvia','dp','ks','kcb','ke','dr','raw','sync'];
 const cell=v=>typeof v==='number'?String(v).replace('.',','):'"'+String(v??'').replaceAll('"','""')+'"';
 const csv='\uFEFF'+[keys.join(';'),...s.ts.map((_,i)=>keys.map(k=>cell(s[k]?.[i]??'')).join(';'))].join('\r\n');E.download?.(S.data?'gemelo_'+S.data.caso.id+'_sector_'+S.data.sector.id+'.csv':E.fileName(E.getProject().nombre,'_programa_7_dias.csv'),csv,'text/csv;charset=utf-8')};
$('gemelo-json').onclick=()=>{const d=S.data||S.finca;if(d)E.download?.('gemelo_resultado.json',JSON.stringify(d),'application/json')};
window.addEventListener('resize',()=>{if(section.open&&!$('gemelo-out').hidden)drawMain()});

// Resultado de un ciclo del gemelo en marcha: pasa a «Hoy» y, si se está mirando, a las gráficas (sin cortar una reproducción).
function recibir(r){
 const p=E.getProject();if(!r?.zonas?.length||r.proyecto?.id&&r.proyecto.id!==p.id)return;
 S.saved.finca=r;if(!r.zonas.some(z=>z.id===S.zona))S.zona=r.zonas[0].id;
 if(section.open&&['finca','sensores','operacion'].includes(S.mode)&&!S.timer){S.finca=r;renderFinca()}
 renderHoy();if(S.mode==='sensores'&&section.open)renderSensores();window.dispatchEvent(new Event('gemelo-calculado'));
}
function showSaved(r){const p=E.getProject();if(S.farm!==(p.id||p.nombre)){S.farm=p.id||p.nombre;S.saved={};S.first=false}S.saved.finca=r;S.zona=r.zonas[0].id;renderHoy();open('finca')}
window.FincaGemelo={open,run,showSaved,recibir,verAjuste,hoy:()=>renderHoy(),hidraulica:()=>({caudales:caudales(),presiones:presiones()}),resultado:()=>S.saved.finca||null,instantes:()=>current()?.ts||[],info:()=>({abierto:section.open,modo:S.mode,calculado:!!(S.saved.finca||S.saved.caso),caso:S.data?.caso?.id||null,sector:S.data?.sector?.id||null,
 metricas:S.data?.metricas||null,indice:S.index,alertas:(S.saved.finca?.alertas||[]).map(a=>a.nivel+':'+a.tipo),hoy:!$('gemelo-hoy').hidden,puntos:current()?.ts.length||0,zonas3d:Object.keys(S.others),finca:S.finca?S.finca.zonas.map(z=>z.id):null,
 operacion:window.FincaOperacion?.info?.()||null,
 sensores:{lecturas:(S.lecturas||[]).reduce((a,x)=>a+x.n,0),kalman:(S.saved.finca?.zonas||[]).filter(z=>z.sensores?.kalman).map(z=>z.id),ajuste:S.ajuste?S.ajuste.zonas.map(z=>({id:z.zona_id,aplicable:z.aplicable,mejora:z.mejora_pct})):null,banda:!!$('gemelo-chart').querySelector('.band')}})};
})();
