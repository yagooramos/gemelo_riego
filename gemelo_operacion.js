/* Gemelo en marcha (0.18): el gemelo conectado a la finca. Nivel de integración (modelo, sombra o gemelo digital),
   puesta en marcha y modo, salud, órdenes de riego, equipos de campo con su clave, finca simulada, registro y
   exportación en formato estándar (W3C SOSA/SSN).
   gemelo.js monta este panel en su pestaña «En marcha» y avisa con FincaOperacion.activate() y seguir(). */
(()=>{'use strict';
const E=window.FincaEditor,$=id=>document.getElementById(id);
const fmt=(v,d=1)=>v==null||Number.isNaN(v)?'—':Number(v).toLocaleString('es-ES',{maximumFractionDigits:d,minimumFractionDigits:0});
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const fechaHora=ts=>ts?new Date(ts.length<=16?ts+':00':ts).toLocaleString('es-ES',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}):'—';
function hace(ts,ref){
 if(!ts)return 'nunca';const m=Math.round((Date.parse(ref||new Date().toISOString())-Date.parse(ts))/60000);
 return m<1?'ahora mismo':m<60?`hace ${m} min`:m<48*60?`hace ${Math.round(m/60)} h`:`hace ${Math.round(m/1440)} días`;
}
function cuando(ts,ref){
 const d=new Date(ts.length<=16?ts+':00':ts),r=ref?new Date(ref):new Date(),h=d.toLocaleTimeString('es-ES',{hour:'2-digit',minute:'2-digit'});
 const dias=Math.round((new Date(d.toDateString())-new Date(r.toDateString()))/864e5);
 return dias===0?'hoy a las '+h:dias===1?'mañana a las '+h:dias===-1?'ayer a las '+h:d.toLocaleDateString('es-ES',{weekday:'short',day:'numeric',month:'short'})+' a las '+h;
}
const ESTADOS={propuesta:['❔','Por decidir'],retenida:['✋','Retenida'],aprobada:['✓','Aprobada'],enviada:['📡','En el equipo'],en_curso:['💧','Regando'],
 ejecutada:['✔','Ejecutada'],fallida:['✖','Fallida'],rechazada:['–','Rechazada'],anulada:['–','Anulada'],caducada:['⌛','Caducada'],sin_confirmar:['❓','Sin confirmar']};
const VIVAS=['propuesta','retenida','aprobada','enviada','en_curso'];
const SALUD={sincronizado:['✓','Sincronizado'],desviado:['⚠','Desviado'],sin_datos:['⌛','Sin datos']};
const CONSISTENCIA={consistente:'consistente',optimista:'optimista: se cree más preciso de lo que es',conservador:'conservador: banda más ancha de lo necesario'};
const NIVEL_EV={critica:'⛔',aviso:'⚠',info:'·'};
const FILTROS={todo:['Todo',()=>true],ordenes:['Órdenes',e=>['orden','aplazado'].includes(e.tipo)],alertas:['Alertas y salud',e=>['alerta','alerta_resuelta','salud','error'].includes(e.tipo)],
 equipos:['Equipos y lecturas',e=>['equipo','lecturas','finca_simulada'].includes(e.tipo)],gemelo:['Puesta en marcha',e=>['gemelo_activado','gemelo_pausado','modo'].includes(e.tipo)]};

const panel=document.createElement('div');panel.className='op';
panel.innerHTML=`
<p id="op-guardar" class="small muted" hidden></p>
<div id="op-cuerpo">
<section class="op-bloque op-nivel" aria-labelledby="op-nivel-titulo">
 <h3 id="op-nivel-titulo" data-ayuda="nivel_integracion">Nivel de integración con la finca</h3>
 <ol class="op-escalera" id="op-escalera"><li data-nivel="modelo"><strong>Modelo digital</strong><small>datos a mano</small></li><li data-nivel="sombra"><strong>Sombra digital</strong><small>la finca informa sola</small></li><li data-nivel="gemelo"><strong>Gemelo digital</strong><small>la finca informa y el gemelo actúa</small></li></ol>
 <div class="op-flujos" id="op-flujos"></div>
 <p id="op-nivel-texto" class="small"></p>
</section>
<section class="op-bloque op-control" aria-labelledby="op-control-titulo">
 <h3 id="op-control-titulo" data-ayuda="gemelo_en_marcha">Gemelo en marcha</h3>
 <div id="op-estado" class="op-estado"></div>
 <div class="op-botones">
  <fieldset class="op-modo"><legend class="hoy-k" data-ayuda="modo_gemelo">Modo</legend>
   <label><input type="radio" name="op-modo" value="asesor" checked> Asesor <small>propone y tú apruebas</small></label>
   <label><input type="radio" name="op-modo" value="automatico"> Automático <small>aprueba él con sus enclavamientos</small></label></fieldset>
  <div class="row"><button type="button" id="op-activar" class="primary">Poner en marcha</button><button type="button" id="op-sincronizar">Sincronizar ahora</button></div>
 </div>
 <div id="op-msg" class="op-msg small" role="status" aria-live="polite"></div>
</section>
<section class="op-bloque op-simulada" aria-labelledby="op-sim-titulo">
 <h3 id="op-sim-titulo" data-ayuda="finca_simulada">Probar con una finca simulada</h3>
 <p class="small muted">Un equipo de campo virtual hace de finca: envía cada hora sus sondas, caudalímetros y pluviómetro (al conectarse, con 10 días de historial) y riega con las órdenes del gemelo, como un controlador de verdad. Su «realidad» no coincide con el modelo y esconde dos averías: el gemelo tiene que descubrirlas. Al encenderla se borran las lecturas simuladas anteriores.</p>
 <div class="row"><button type="button" id="op-simulada">Encender la finca simulada</button></div>
 <p id="op-simulada-estado" class="small" role="status"></p>
</section>
<section class="op-bloque" aria-labelledby="op-salud-titulo">
 <h3 id="op-salud-titulo" data-ayuda="salud_gemelo">Salud del gemelo: ¿se parece a la finca?</h3>
 <div id="op-salud" class="table-wrap"></div>
</section>
<section class="op-bloque" aria-labelledby="op-ordenes-titulo">
 <h3 id="op-ordenes-titulo" data-ayuda="orden_riego">Órdenes de riego</h3>
 <p id="op-ordenes-nota" class="small muted"></p>
 <div id="op-ordenes" class="table-wrap"></div>
 <form id="op-regar" class="op-regar"><label>Zona<select id="op-regar-zona"></select></label><label>Minutos<input id="op-regar-min" type="number" min="1" max="240" step="1" value="15"></label><button type="submit" id="op-regar-boton">Regar ahora</button></form>
</section>
<section class="op-bloque" aria-labelledby="op-equipos-titulo">
 <h3 id="op-equipos-titulo" data-ayuda="equipo_campo">Equipos de campo</h3>
 <div id="op-equipos" class="table-wrap"></div>
 <form id="op-alta" class="op-regar"><label>Nombre del equipo<input id="op-alta-nombre" maxlength="60" placeholder="Ej.: Controlador del cabezal"></label><button type="submit" id="op-alta-boton">Añadir equipo</button></form>
 <div id="op-clave" class="op-clave" hidden></div>
 <details id="op-api"><summary>Cómo se conecta un equipo (API)</summary><div id="op-api-texto" class="small"></div></details>
</section>
<section class="op-bloque" aria-labelledby="op-registro-titulo">
 <h3 id="op-registro-titulo" data-ayuda="registro_gemelo">Registro</h3>
 <div class="row op-registro-acciones"><label>Mostrar<select id="op-filtro">${Object.entries(FILTROS).map(([k,[t]])=>`<option value="${k}">${t}</option>`).join('')}</select></label>
  <a id="op-csv" class="button" download>Descargar el registro (CSV)</a><a id="op-sosa" class="button" download data-ayuda="sosa">Exportar en formato estándar (SOSA/SSN)</a></div>
 <ol id="op-eventos" class="op-eventos"></ol>
</section>
</div>`;

const O={estado:null,pid:null,tab:false,seguido:false,timer:null,ciclo:null,ocupado:false,todas:false};
const url=pid=>'/api/fincas/'+encodeURIComponent(pid)+'/gemelo';
const msg=(html,err)=>{$('op-msg').innerHTML=html||'';$('op-msg').classList.toggle('error',!!err)};
const modoElegido=()=>panel.querySelector('input[name="op-modo"]:checked').value;

async function cargar(){
 const p=E.getProject();if(!p.id)return;
 const pid=p.id,r=await E.api(url(pid));if(E.getProject().id!==pid)return;
 O.estado=r;await nuevoCiclo();pintar();
}
// Cuando el ciclo de fondo ha recalculado el gemelo, «Hoy en tu finca» y las gráficas pasan a su resultado.
async function nuevoCiclo(){
 const c=O.estado?.ciclo;if(!c?.resultado||c.ts===O.ciclo)return;
 const previo=O.ciclo;O.ciclo=c.ts;const actual=window.FincaGemelo?.resultado();
 if(previo===null&&actual&&Date.parse(actual.producido_utc||0)>=Date.parse(c.resultado))return;
 try{const r=await E.api(url(O.pid)+'/resultado');if(E.getProject().id===O.pid)window.FincaGemelo?.recibir(r)}catch{}
}
async function accion(nombre,datos={}){
 if(O.ocupado)return null;O.ocupado=true;botones();
 try{const r=await E.api(url(O.pid),{accion:nombre,...datos});O.estado=r;await nuevoCiclo();pintar();programar();return r}
 catch(error){msg(esc(error.message),true);return null}
 finally{O.ocupado=false;botones()}
}
function botones(){
 const e=O.estado,activo=!!e?.activo;
 for(const id of ['op-activar','op-sincronizar','op-simulada','op-regar-boton','op-alta-boton'])$(id).disabled=O.ocupado||!O.pid;
 $('op-sincronizar').disabled||=!activo;$('op-regar-boton').disabled||=!activo;
}

/* ---------- Dibujo ---------- */
function pintar(){
 const e=O.estado;if(!e)return;
 const n=e.nivel;
 for(const li of $('op-escalera').children){const k=li.dataset.nivel;li.classList.toggle('actual',k===n.id);li.toggleAttribute('aria-current',k===n.id)}
 const flujo=(on,texto,detalle)=>`<span class="op-flujo" data-on="${on}"><span aria-hidden="true">${on?'●':'○'}</span> ${texto}<small>${on?detalle:'sin flujo automático'}</small></span>`;
 $('op-flujos').innerHTML=flujo(n.entrada,'Finca → gemelo','lecturas de un equipo en las últimas 24 h')+flujo(n.salida,'Gemelo → finca','órdenes recogidas por un equipo en las últimas 24 h');
 $('op-nivel-texto').innerHTML=`<strong>${esc(n.nombre)}${n.simulado?' <span class="sens-origen" data-origen="simulado">con finca simulada</span>':''}.</strong> ${esc(n.detalle)}${n.siguiente?` <span class="muted">Para subir de nivel: ${esc(n.siguiente)}</span>`:''}`;
 // Estado y modo.
 const c=e.ciclo||{};
 $('op-estado').innerHTML=`<div><span class="hoy-k">Estado</span><strong>${e.activo?'<span class="op-punto" data-on="true" aria-hidden="true"></span>En marcha':'En pausa'}</strong><small>${e.activo?`se sincroniza cada ${e.periodo_min} min y al llegar lecturas`:'no se sincroniza ni envía órdenes'}</small></div>
  <div><span class="hoy-k">Modo</span><strong>${esc(e.modos[e.modo]||e.modo)}</strong><small>${e.modo==='automatico'?'aprueba sus órdenes si pasan los enclavamientos':'cada orden espera tu aprobación'}</small></div>
  <div><span class="hoy-k">Último ciclo</span><strong>${c.ts?esc(hace(c.ts,e.ahora)):'—'}</strong><small>${c.ts?esc(fechaHora(c.ts))+' · '+esc({usuario:'pedido por ti',lecturas:'al llegar lecturas',periodico:'periódico'}[c.motivo]||c.motivo||''):'aún no ha hecho ninguno'}</small></div>`
  +(c.error?`<p class="op-error" role="alert"><span aria-hidden="true">⚠</span> El último ciclo no se completó: ${esc(c.error)}</p>`:'');
 $('op-activar').textContent=e.activo?'Pausar':'Poner en marcha';$('op-activar').classList.toggle('primary',!e.activo);
 panel.querySelector(`input[name="op-modo"][value="${e.modo}"]`).checked=true;
 pintarSimulada();pintarSalud();pintarOrdenes();pintarZonas();pintarEquipos();pintarEventos();botones();
 window.FincaGemelo?.hoy?.();
}
function pintarSimulada(){
 const s=O.estado.finca_simulada;$('op-simulada').textContent=s?'Apagar la finca simulada':'Encender la finca simulada';
 if(!s){$('op-simulada-estado').textContent=O.estado.equipos.some(x=>x.simulado)?'La finca simulada se detuvo al cerrar el gemelo: vuelve a encenderla para seguir.':'';return}
 const o=s.ordenes||{};
 $('op-simulada-estado').innerHTML=`<span class="op-punto" data-on="${s.estado==='en_marcha'}" aria-hidden="true"></span>${s.estado==='en_marcha'?'Conectada':'Arrancando'} · ${fmt(s.lecturas,0)} lecturas enviadas${s.hasta?' (hasta '+esc(fechaHora(s.hasta))+')':''} · riegos: ${fmt(o.ejecutada||0,0)} hechos${o.en_curso?', '+o.en_curso+' en curso':''}${o.pendiente?', '+o.pendiente+' esperando su hora':''}${s.error?`<br><span class="op-error">⚠ ${esc(s.error)}</span>`:''}`;
}
function pintarSalud(){
 const r=window.FincaGemelo?.resultado(),zonas=(r?.zonas||[]).filter(z=>z.salud);
 if(!zonas.length){$('op-salud').innerHTML=`<p class="small muted">${r?'Ninguna zona tiene sonda de humedad: sin lecturas, el gemelo es un modelo y no hay con qué comparar su predicción.':'Calcula el programa o pon el gemelo en marcha para ver su salud.'} Conecta un equipo, sube lecturas en «Sensores» o enciende la finca simulada.</p>`;return}
 const fila=z=>{const s=z.salud,[ic,tx]=SALUD[s.estado]||['',s.estado];
  const deriva=s.deriva==='seca_de_mas'?' · el modelo seca el suelo de más':s.deriva==='seca_de_menos'?' · el modelo seca el suelo de menos':'';
  return `<tr data-estado="${s.estado}"><th scope="row">${esc(z.nombre)}</th><td class="op-salud-estado"><span aria-hidden="true">${ic}</span> ${tx}</td>
   <td>${fmt(s.rmse_24h,2)} <small class="muted">puntos (límite ${fmt(s.limite_24h,2)}${s.dias_24h?', '+s.dias_24h+' días':''})</small></td>
   <td>${s.sesgo_24h==null?'—':(s.sesgo_24h>0?'+':'')+fmt(s.sesgo_24h,2)} <small class="muted">(límite ±${fmt(s.limite_sesgo,2)})${deriva}</small></td>
   <td>${fmt(s.rmse_1h,2)}</td><td>${s.nis==null?'—':fmt(s.nis,2)+` <small class="muted">[${fmt(s.nis_intervalo[0],2)}–${fmt(s.nis_intervalo[1],2)}] ${esc(CONSISTENCIA[s.consistencia]||'')}</small>`}</td>
   <td>${s.ultima_lectura_h===0?'esta hora':'hace '+s.ultima_lectura_h+' h'}</td></tr>`};
 const desviada=zonas.some(z=>z.salud.estado==='desviado');
 $('op-salud').innerHTML=`<table class="op-tabla"><thead><tr><th>Zona</th><th>Estado</th><th data-ayuda="prediccion_24h">Error al predecir 24 h</th><th>Sesgo a 24 h</th><th data-ayuda="rmse">Error a 1 h</th><th data-ayuda="nis">Consistencia (NIS)</th><th>Última lectura</th></tr></thead><tbody>${zonas.map(fila).join('')}</tbody></table>
  ${desviada?'<p class="small"><span aria-hidden="true">⚠</span> Alguna zona se ha desviado: su modelo se equivoca siempre hacia el mismo lado. <button type="button" id="op-ir-ajuste">Ajustar el modelo con las lecturas</button></p>':''}`;
 $('op-ir-ajuste')?.addEventListener('click',()=>window.FincaGemelo?.verAjuste?.());
}
function pintarOrdenes(){
 const e=O.estado,lista=e.ordenes||[],vivas=lista.filter(o=>VIVAS.includes(o.estado)),fin=lista.filter(o=>!VIVAS.includes(o.estado));
 const decidir=vivas.filter(o=>['propuesta','retenida'].includes(o.estado)).length;
 $('op-ordenes-nota').textContent=!e.activo?'Con el gemelo en pausa no se proponen ni se envían órdenes.':
  (decidir?`${decidir} ${decidir===1?'orden espera':'órdenes esperan'} tu decisión. `:'')+`El gemelo propone el siguiente riego de cada zona de las próximas ${e.horizonte_h} h; el equipo recoge cada orden aprobada 2 h antes de su hora y confirma al regar.`;
 const muestra=O.todas?fin:fin.slice(0,8);
 if(!lista.length){$('op-ordenes').innerHTML='<p class="small muted">Aún no hay órdenes.</p>';return}
 const detalle=o=>{const r=o.resultado||{},partes=[];
  if(o.origen==='usuario')partes.push('Riego manual.');else if(o.motivo)partes.push(esc(o.motivo));
  if(o.estado==='retenida'&&o.retencion?.length)partes.push(`<strong class="op-retenida">${esc(o.retencion.join(' '))}</strong>`);
  if(r.litros!=null)partes.push(`Pasaron ${fmt(r.litros,0)} L${r.cumplimiento_pct!=null?` (<strong class="${Math.abs(r.cumplimiento_pct-100)>15?'op-error':''}">${fmt(r.cumplimiento_pct,0)} %</strong> de lo previsto)`:''}.`);
  const ultimo=o.historial?.at(-1);if(ultimo?.nota&&!['propuesta','retenida'].includes(o.estado)&&!(r.litros!=null))partes.push(`<small class="muted">${esc(ultimo.nota)}</small>`);
  return partes.join(' ')};
 const acciones=o=>['propuesta','retenida'].includes(o.estado)?`<button type="button" data-orden="${o.id}" data-decision="aprobar" class="primary">Aprobar</button><button type="button" data-orden="${o.id}" data-decision="rechazar">Rechazar</button>`
  :['aprobada','enviada','en_curso'].includes(o.estado)?`<button type="button" data-orden="${o.id}" data-decision="anular">Anular</button>`:'';
 const fila=o=>{const [ic,tx]=ESTADOS[o.estado]||['',o.estado];
  return `<tr data-estado="${o.estado}"><th scope="row">${esc(o.zona_nombre)}</th><td>${esc(cuando(o.inicio,e.ahora))}</td><td>${fmt(o.minutos,0)} min</td><td>${fmt(o.litros,0)} L <small class="muted">${fmt(o.mm,1)} mm</small></td>
   <td class="op-orden-estado"><span aria-hidden="true">${ic}</span> ${tx}</td><td class="op-detalle">${detalle(o)}</td><td class="op-acciones">${acciones(o)}</td></tr>`};
 $('op-ordenes').innerHTML=`<table class="op-tabla"><thead><tr><th>Zona</th><th>Cuándo</th><th>Duración</th><th>Agua</th><th>Estado</th><th>Detalle</th><th><span class="visually-hidden">Acciones</span></th></tr></thead>
  <tbody>${vivas.map(fila).join('')}${muestra.length&&vivas.length?'<tr class="op-separador"><td colspan="7">Terminadas</td></tr>':''}${muestra.map(fila).join('')}</tbody></table>
  ${fin.length>8?`<button type="button" id="op-todas" class="ghost">${O.todas?'Ver solo las últimas':'Ver todas las terminadas ('+fin.length+')'}</button>`:''}`;
 $('op-ordenes').querySelectorAll('[data-orden]').forEach(b=>b.onclick=async()=>{
  const r=await accion('orden',{id:b.dataset.orden,decision:b.dataset.decision});
  if(r)msg({aprobar:'Orden aprobada: el equipo la recogerá antes de su hora.',rechazar:'Orden rechazada.',anular:'Orden anulada: si ya la tenía el equipo, la cancelará en su próxima conexión.'}[b.dataset.decision])});
 $('op-todas')?.addEventListener('click',()=>{O.todas=!O.todas;pintarOrdenes()});
}
// Zonas para el riego manual.
function pintarZonas(){
 const sel=$('op-regar-zona'),zonas=(E.getProject().nodos||[]).filter(n=>n.tipo==='zona'),v=sel.value;
 sel.replaceChildren(...zonas.map(z=>{const op=document.createElement('option');op.value=z.id;op.textContent=z.nombre||z.id;return op}));
 if(zonas.some(z=>z.id===v))sel.value=v;
}
function pintarEquipos(){
 const e=O.estado,lista=e.equipos||[];
 $('op-equipos').innerHTML=lista.length?`<table class="op-tabla"><thead><tr><th>Equipo</th><th>Último contacto</th><th>Últimas lecturas</th><th>Últimas órdenes recogidas</th><th><span class="visually-hidden">Acciones</span></th></tr></thead><tbody>
  ${lista.map(q=>`<tr><th scope="row">${esc(q.nombre)}${q.simulado?' <span class="sens-origen" data-origen="simulado">simulado</span>':''}<br><small class="muted">desde ${esc(fechaHora(q.creado))}</small></th><td>${esc(hace(q.contacto,e.ahora))}</td><td>${esc(hace(q.lecturas_ts,e.ahora))}</td><td>${esc(hace(q.ordenes_ts,e.ahora))}</td>
   <td>${q.simulado?'':`<button type="button" data-baja="${q.id}">Dar de baja</button>`}</td></tr>`).join('')}</tbody></table>`
  :'<p class="small muted">Ningún equipo conectado. Añade uno para que envíe las lecturas de la finca y recoja las órdenes del gemelo, o enciende la finca simulada.</p>';
 $('op-equipos').querySelectorAll('[data-baja]').forEach(b=>b.onclick=async()=>{
  const q=lista.find(x=>x.id===b.dataset.baja);if(!confirm(`¿Dar de baja «${q.nombre}»? Su clave dejará de valer y el equipo no podrá enviar lecturas ni recoger órdenes.`))return;
  if(await accion('quitar_equipo',{id:q.id}))msg(`«${esc(q.nombre)}» dado de baja.`)});
}
function pintarEventos(){
 const e=O.estado,f=FILTROS[$('op-filtro').value]?.[1]||(()=>true),lista=(e.eventos||[]).filter(f).slice(0,60);
 $('op-eventos').innerHTML=lista.length?lista.map(x=>`<li data-nivel="${x.nivel}"><time datetime="${esc(x.ts)}">${esc(fechaHora(x.ts))}</time><span class="op-ev-nivel" aria-label="${x.nivel}">${NIVEL_EV[x.nivel]||'·'}</span><span>${esc(x.texto)}</span></li>`).join('')
  :'<li class="muted">Sin eventos.</li>';
 $('op-csv').href=url(O.pid)+'/eventos';$('op-sosa').href='/api/fincas/'+encodeURIComponent(O.pid)+'/sosa';
}
function apiHTML(){
 const base=location.origin;
 return `<p>Cada equipo se identifica con su clave en la cabecera <code>Authorization: Bearer gdr_…</code> y habla con el gemelo en JSON:</p>
 <table class="op-tabla"><tbody>
 <tr><th scope="row"><code>GET /api/equipo/config</code></th><td>Sus zonas (superficie y caudal) y la ubicación de la finca.</td></tr>
 <tr><th scope="row"><code>POST /api/equipo/lecturas</code></th><td>Lecturas horarias con la hora local: <code>{"lecturas":[{"ts":"2026-12-08T10:00","zona":"Z1","humedad":21.5,"litros":120,"caudal":980},{"ts":"2026-12-08T10:00","lluvia":0.4}]}</code>. También acepta <code>{"csv":"…"}</code> con el formato de «Sensores».</td></tr>
 <tr><th scope="row"><code>GET /api/equipo/ordenes</code></th><td>Órdenes vigentes (las aprobadas, 2 h antes de su hora). Si una desaparece de la lista, se ha anulado: el equipo debe cancelarla.</td></tr>
 <tr><th scope="row"><code>POST /api/equipo/ordenes/&lt;id&gt;</code></th><td>Lo que ha pasado: <code>{"estado":"en_curso"}</code>, <code>{"estado":"ejecutada","litros":1180}</code> o <code>{"estado":"fallida","nota":"…"}</code>.</td></tr></tbody></table>
 <p>Ejemplo con curl:</p><pre>curl -H "Authorization: Bearer gdr_…" ${esc(base)}/api/equipo/ordenes</pre>
 <p>Para probarlo desde otra consola, el emulador de equipo de la carpeta del gemelo habla exactamente esta API:</p><pre>python campo_virtual.py --url ${esc(base)} --clave gdr_…</pre>
 <p class="muted">Para un equipo de otra máquina, abre el gemelo con <code>python servidor.py --host 0.0.0.0</code> en una red de confianza: la clave es su única protección.</p>`;
}

/* ---------- Acciones ---------- */
panel.querySelector('#op-activar').onclick=async()=>{
 const e=O.estado;if(!e)return;
 if(e.activo){if(await accion('pausar'))msg('Gemelo en pausa: deja de sincronizarse solo y no envía órdenes.');return}
 if(!await E.ensureSaved())return;
 const h=window.FincaGemelo?.hidraulica?.()||{};
 if(await accion('activar',{modo:modoElegido(),caudales:h.caudales,presiones:h.presiones}))
  msg(`En marcha en modo ${modoElegido()==='automatico'?'automático':'asesor'}. Usa la última versión guardada de la finca${h.caudales?' y los caudales calculados con EPANET':''}.`);
};
panel.querySelectorAll('input[name="op-modo"]').forEach(i=>i.onchange=async()=>{
 if(!O.estado?.activo)return;
 if(await accion('modo',{modo:modoElegido()}))msg(modoElegido()==='automatico'?'Modo automático: el gemelo aprueba las órdenes que pasan sus enclavamientos de seguridad.':'Modo asesor: cada orden espera tu aprobación.');
});
panel.querySelector('#op-sincronizar').onclick=async()=>{msg('Sincronizando: clima, lecturas y gemelo…');if(await accion('sincronizar'))msg('Gemelo sincronizado con la finca.')};
panel.querySelector('#op-simulada').onclick=async()=>{
 const on=!O.estado?.finca_simulada;
 if(on&&!await E.ensureSaved())return;
 if(on)msg('Encendiendo la finca simulada: envía 10 días de historial y el gemelo se sincroniza con ellos…');
 const r=await accion('finca_simulada',on?{encender:true,modo:O.estado?.activo?undefined:modoElegido()}:{encender:false});
 if(r)msg(on?'Finca simulada conectada. En unos segundos el gemelo tendrá sus lecturas.':'Finca simulada apagada.');
};
panel.querySelector('#op-regar').onsubmit=async ev=>{
 ev.preventDefault();const zona=$('op-regar-zona').value,min=+$('op-regar-min').value;
 const r=await accion('regar',{zona,minutos:min});
 if(r)msg(`Orden de riego manual creada (${fmt(min,0)} min): el equipo la recogerá en su próxima conexión.`);
};
panel.querySelector('#op-alta').onsubmit=async ev=>{
 ev.preventDefault();const r=await accion('equipo',{nombre:$('op-alta-nombre').value});if(!r)return;
 $('op-alta-nombre').value='';const box=$('op-clave');box.hidden=false;
 box.innerHTML=`<p><strong>Clave de «${esc(r.equipo.nombre)}».</strong> Cópiala ahora y guárdala en el equipo: el gemelo solo guarda su huella y no podrá volver a mostrarla.</p>
  <div class="row"><code id="op-clave-texto">${esc(r.clave)}</code><button type="button" id="op-copiar">Copiar</button><button type="button" id="op-clave-ok" class="ghost">Hecho</button></div>`;
 $('op-copiar').onclick=async()=>{try{await navigator.clipboard.writeText(r.clave);$('op-copiar').textContent='Copiada'}catch{const s=getSelection(),rg=document.createRange();rg.selectNodeContents($('op-clave-texto'));s.removeAllRanges();s.addRange(rg)}};
 $('op-clave-ok').onclick=()=>{box.hidden=true;box.innerHTML=''};
 $('op-api').open=true;
};
panel.querySelector('#op-filtro').onchange=()=>pintarEventos();

/* ---------- Seguimiento ---------- */
// Con la pestaña abierta se consulta a menudo; con el gemelo en marcha y el paso 5 abierto, de vez en cuando (para «Hoy»).
function programar(){
 clearTimeout(O.timer);O.timer=null;if(!O.seguido||!O.pid)return;
 const e=O.estado,cada=O.tab?(e?.finca_simulada?4000:10000):e?.activo?30000:0;if(!cada)return;
 O.timer=setTimeout(async()=>{if(document.hidden){programar();return}try{await cargar()}catch{}programar()},cada);
}
async function preparar(){
 const p=E.getProject();
 if(!p.id){O.pid=null;O.estado=null;$('op-cuerpo').hidden=true;$('op-guardar').hidden=false;
  $('op-guardar').innerHTML='Guarda la finca para poner su gemelo en marcha: los equipos, las órdenes y el registro se guardan con ella. <button type="button" id="op-guardar-boton">Guardar la finca</button>';
  $('op-guardar-boton').onclick=async()=>{if(await E.saveProject())preparar()};return}
 $('op-cuerpo').hidden=false;$('op-guardar').hidden=true;
 if(O.pid!==p.id){O.pid=p.id;O.estado=null;O.ciclo=null;O.todas=false;msg('');$('op-clave').hidden=true;$('op-clave').innerHTML='';$('op-api-texto').innerHTML=apiHTML()}
 try{await cargar()}catch(error){msg(esc(error.message),true)}
 programar();
}
function activate(on){O.tab=on;if(on)preparar();else programar()}
function seguir(on){O.seguido=on;if(on&&!O.tab&&E.getProject().id)preparar();else programar()}
function resumen(){
 const e=O.estado;if(!e||E.getProject().id!==O.pid)return null;
 const vivas=(e.ordenes||[]).filter(o=>VIVAS.includes(o.estado)),proxima=vivas.filter(o=>['aprobada','enviada','en_curso'].includes(o.estado)).sort((a,b)=>a.inicio.localeCompare(b.inicio))[0];
 return {activo:e.activo,modo:e.modo,nivel:e.nivel,ahora:e.ahora,por_decidir:vivas.filter(o=>['propuesta','retenida'].includes(o.estado)).length,proxima:proxima||null,finca_simulada:!!e.finca_simulada};
}
function mount(host){host.append(panel);window.FincaAyuda?.decorar?.(panel)}
window.FincaOperacion={mount,activate,seguir,resumen,cuando,recargar:()=>O.pid&&cargar(),
 info:()=>({pid:O.pid,activo:!!O.estado?.activo,modo:O.estado?.modo||null,nivel:O.estado?.nivel?.id||null,simulada:O.estado?.finca_simulada||null,
  ordenes:(O.estado?.ordenes||[]).map(o=>o.estado+':'+o.zona),equipos:(O.estado?.equipos||[]).length,eventos:(O.estado?.eventos||[]).map(e=>e.tipo),ciclo:O.estado?.ciclo?.ts||null,
  salud:[...document.querySelectorAll('#op-salud tr[data-estado]')].map(t=>t.dataset.estado)})};
})();
