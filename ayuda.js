/* Ayuda en contexto: un «?» junto a cada término técnico marcado con data-ayuda="clave" y un glosario completo.
   Funciona también con lo que se dibuja después (inspector, resultados, Gemelo): un observador decora lo nuevo. */
(()=>{
'use strict';
const GRUPOS=['Terreno y diseño','Agua y presión','Agua del cultivo','Gemelo y datos'];
// [grupo, título, explicación]. Frases cortas y en lenguaje llano; los valores son orientativos.
const TERMINOS={
 bloque:[0,'Bloque','Cuadrado de terreno con una sola altura. La finca se divide en bloques para describir el relieve sin medir punto a punto.'],
 altura_terreno:[0,'Altura del terreno','Altura del suelo respecto a la parte más baja de la finca. Cada metro que sube el agua le quita unos 0,1 bar de presión.'],
 altura_equipo:[0,'Altura del equipo','Lo que sobresale el equipo sobre el suelo, por ejemplo la boca de la bomba. Se suma a la altura del terreno.'],
 zona:[0,'Zona de riego','Parte de la finca con un mismo cultivo que riega a la vez. En el cálculo, todas las zonas activas riegan al mismo tiempo.'],
 punto_conexion:[0,'Punto de conexión','Lugar de la zona al que llega su tubería. Su altura es la que cuenta para la presión de la zona.'],
 union:[0,'Unión','Punto donde se juntan o se separan tuberías, como una T. Sirve para hacer ramales.'],
 diametro:[0,'Diámetro interior','Ancho por dentro de la tubería. Con el mismo caudal, una tubería más ancha pierde menos presión.'],
 bar:[1,'bar','Unidad de presión. 1 bar equivale a unos 10 m de altura de agua. Un gotero suele necesitar entre 1 y 2,5 bar.'],
 presion:[1,'Presión que necesitan los goteros','Mínimo para que los goteros den su caudal. Si llega menos, la zona riega mal.'],
 presion_maxima:[1,'Presión máxima','Por encima de este valor los goteros o las tuberías pueden fallar o regar de más.'],
 caudal:[1,'Caudal','Cantidad de agua por unidad de tiempo. 1 m³/h son 1.000 litros por hora, unos 16,7 litros por minuto.'],
 lamina:[1,'Lámina de riego (mm/h)','Altura de agua que recibe el suelo cada hora: caudal ÷ superficie. 1 mm equivale a 1 litro por m².'],
 superficie_mojada:[1,'Superficie mojada','Con goteo solo se moja el suelo cerca de cada gotero. Si la indicas, la lámina se calcula sobre esa parte.'],
 gotero_equivalente:[1,'Goteros de la zona','Los goteros de una zona se calculan juntos, como uno solo. Su caudal sube con la presión, como en los goteros no autocompensantes.'],
 deposito:[1,'Depósito','De donde sale el agua. La bomba la toma por la aspiración y la empuja hacia las zonas.'],
 reserva:[1,'Reserva','Agua que se deja siempre en el depósito por seguridad. La bomba para antes de tocarla.'],
 agua_maxima:[1,'Agua máxima por riego','Límite de agua que puede gastar un riego. Si se alcanza, el cálculo para la bomba.'],
 curva:[1,'Curva de la bomba','Relación entre el caudal que da la bomba y la altura a la que lo empuja: cuanto más caudal, menos presión. Las bombas A, B y C son curvas de ejemplo.'],
 kwh_m3:[1,'kWh/m³','Energía eléctrica gastada por cada metro cúbico de agua. Cuanto menor, más barata sale el agua.'],
 aspiracion:[1,'Aspiración','Tubería corta del depósito a la bomba. Se añade sola; aquí solo cambias su diámetro, su longitud y sus pérdidas.'],
 rugosidad:[1,'Rugosidad','Aspereza del interior de la tubería. El PE nuevo es muy liso (0,01 mm). Más rugosidad, más pérdida de presión.'],
 perdidas_k:[1,'Pérdidas locales (K)','Presión que se pierde en codos, válvulas y filtros. 0 si no hay accesorios; de 1 a 5 si hay varios.'],
 epanet:[1,'EPANET','Programa gratuito de la Agencia de Protección Ambiental de EE. UU. que calcula presiones y caudales en redes de tuberías. Lo usa el paso 4.'],
 escenario:[1,'Escenario del cálculo','Las zonas activas riegan a la vez durante los minutos indicados, con el agua del depósito.'],
 fao56:[2,'FAO-56','Guía de la FAO para calcular cuánta agua consume un cultivo según el clima y su etapa. Es la base del paso 5.'],
 et0:[2,'ET0','Agua que pierde en un día un césped de referencia por evaporación y transpiración, según el clima (mm/día). Es el punto de partida del consumo.'],
 etc:[2,'ETc · consumo del cultivo','Agua que gasta el cultivo: ET0 × su coeficiente Kc. Cambia con la etapa del cultivo.'],
 kc:[2,'Kc','Coeficiente del cultivo: cuánto consume frente al césped de referencia. Bajo al empezar y alto en plena producción.'],
 estres:[2,'Estrés hídrico (Ks)','Si el suelo se seca de más, la planta consume menos y sufre. Ks = 1 es sin estrés; por debajo de 0,95 se cuenta como estrés.'],
 agua_util:[2,'Agua útil (TAW y RAW)','TAW es el agua que el suelo guarda al alcance de las raíces. RAW es la parte que la planta usa sin esfuerzo: regar antes de gastarla evita el estrés.'],
 capacidad_campo:[2,'Capacidad de campo','Humedad del suelo un par de días después de un buen riego, cuando ya ha escurrido el sobrante.'],
 marchitez:[2,'Punto de marchitez','Humedad por debajo de la cual la planta ya no puede sacar agua del suelo.'],
 suelo:[2,'Textura del suelo','Arenoso, franco o arcilloso: cambia cuánta agua retiene. Si no lo sabes, deja franco.'],
 raices:[2,'Profundidad de raíces','Hasta dónde llegan las raíces que absorben agua. Si la dejas vacía, se usa el valor típico del cultivo.'],
 gemelo:[3,'Gemelo digital','Copia de tu finca en el ordenador unida a ella en los dos sentidos: recibe sus datos (clima, sondas, caudalímetros) para saber cómo está y prever qué pasará, y le devuelve decisiones (órdenes de riego).'],
 nivel_integracion:[3,'Modelo, sombra y gemelo digital','Tres grados de unión entre la finca y su copia (Kritzinger et al., 2018). Modelo digital: los datos se pasan a mano. Sombra digital: la finca envía sus datos sola y la copia la sigue. Gemelo digital: además, la copia actúa sobre la finca, también sola. El gemelo te dice en qué nivel está según los flujos de las últimas 24 h.'],
 gemelo_en_marcha:[3,'Gemelo en marcha','El gemelo trabaja solo: cada 15 minutos, y en cuanto un equipo envía lecturas, recalcula la finca con el clima y las lecturas, revisa su salud y sus alertas y replanifica los riegos. Lo que hace queda en el registro.'],
 modo_gemelo:[3,'Modo asesor y automático','En modo asesor el gemelo propone cada riego y una persona lo aprueba o lo rechaza. En modo automático lo aprueba él, salvo que un enclavamiento de seguridad lo retenga; también puede aplazar un riego si viene lluvia suficiente.'],
 orden_riego:[3,'Orden de riego','Riego concreto (zona, hora y minutos) que el gemelo envía al equipo de campo. Pasa por propuesta, aprobada, en el equipo, regando y ejecutada; o queda retenida, rechazada, anulada, caducada (pasó su hora sin enviarse), fallida o sin confirmar. Al ejecutarla, el equipo informa de los litros: si se alejan más de un 15 % de lo previsto, el gemelo avisa.'],
 enclavamiento:[3,'Enclavamiento de seguridad','Condición que impide enviar una orden aunque el gemelo la crea necesaria: posible fuga, agua con la válvula cerrada, presión muy fuera de rango o depósito insuficiente. La orden queda retenida hasta que se resuelve o una persona decide.'],
 salud_gemelo:[3,'Salud del gemelo','Cuánto se parece el gemelo a la finca. Con sonda, el gemelo predice cada día 24 h sin mirarla y compara con lo que mide después. «Sincronizado»: el error es pequeño. «Desviado»: el error o el sesgo pasan su límite y conviene ajustar el modelo. «Sin datos»: la sonda lleva horas callada.'],
 prediccion_24h:[3,'Error al predecir 24 h','Raíz del error cuadrático medio (RMSE) entre la humedad que el gemelo predijo un día antes, sin ver la sonda, y la que midió la sonda. El límite es el 10 % del tramo útil de la sonda (entre punto de marchitez y capacidad de campo).'],
 nis:[3,'NIS · consistencia del filtro','Sorpresa normalizada de cada lectura: el error al prever la hora siguiente al cuadrado, dividido por la varianza que el filtro esperaba. Si el filtro está bien ajustado su media ronda 1 y cae en el intervalo mostrado; por encima, el filtro se cree más preciso de lo que es.'],
 equipo_campo:[3,'Equipo de campo','Registrador o controlador de riego conectado al gemelo por su API, con una clave propia. Envía las lecturas, recoge las órdenes y confirma lo que ha regado. Si se da de baja, su clave deja de valer.'],
 finca_simulada:[3,'Finca simulada','Equipo virtual que hace de finca real para probar el gemelo en bucle cerrado. Habla con él solo por la API de equipos, su realidad no coincide con el modelo (consume menos, drena más despacio, su sonda marca de más) y esconde dos averías.'],
 registro_gemelo:[3,'Registro','Lista con fecha y hora de lo que hace el gemelo en marcha: puesta en marcha, órdenes y su estado, alertas nuevas y resueltas, cambios de salud, equipos y errores. Se descarga en CSV.'],
 sosa:[3,'SOSA/SSN (JSON-LD)','Formato estándar del W3C para describir sensores, observaciones y actuadores. El gemelo exporta en él la finca, sus sensores y válvulas, las últimas lecturas, sus propias estimaciones con su incertidumbre y los riegos ejecutados, para que otros programas puedan leerlos.'],
 calidad:[3,'Calidad del dato (V/Q/K)','Cada lectura se guarda con su valor (V), la calidad de la comunicación (Q: 0 bien, 1 fallo) y un código de coherencia (K: 0 correcto, 20 fallo del sensor, 30 por encima de su rango físico con un 10 % de margen, 40 por debajo). Todo queda en el histórico, pero el gemelo solo usa las lecturas con Q y K a 0.'],
 sonda:[3,'Sonda de humedad','Sensor enterrado que mide la humedad del suelo. Si subes sus lecturas en «Sensores», el gemelo corrige con ellas su estado del suelo.'],
 kalman:[3,'Filtro de Kalman','Forma de combinar el modelo y la sonda según lo fiable que sea cada uno: cada lectura acerca el estado simulado a la medida, más cuanto más incierto está el modelo. La banda de la gráfica es esa incertidumbre (±2σ).'],
 calibracion:[3,'Ajuste del modelo','Búsqueda de los parámetros (superficie mojada, consumo, drenaje y sesgo de la sonda) con los que el modelo reproduce mejor tus lecturas. Se ajusta con una parte de los días y se comprueba con el resto.'],
 factor_et0:[3,'Factor de ET0','Corrige el consumo del cultivo de las tablas: 1 es el valor de FAO-56; en invernadero o con plantas pequeñas suele ser menor (≈ 0,7).'],
 drenaje:[3,'Drenaje τ','Horas que tarda el agua que sobra por encima de la capacidad de campo en escurrir hacia abajo. Suelos arenosos, pocas horas; arcillosos, muchas.'],
 sesgo_sonda:[3,'Sesgo de la sonda','Diferencia fija entre lo que marca la sonda y la humedad real, por su instalación o su calibración de fábrica. El gemelo la descuenta de cada lectura.'],
 fuga:[3,'Fuga o gotero atascado','El gemelo compara el caudal que mide el caudalímetro con el que deberían dar los goteros de la zona: si pasa mucha más agua hay una fuga; si pasa mucha menos, goteros atascados o un filtro sucio.'],
 rmse:[3,'RMSE','Error típico entre lo que mide la sonda y lo que simula el modelo, en las mismas unidades. Cuanto menor, mejor.'],
 nse:[3,'NSE','Calidad del ajuste: 1 es perfecto, 0 equivale a usar la media y un valor negativo es peor que la media.'],
 kge:[3,'KGE','Combina correlación, sesgo y variabilidad en un número: 1 es perfecto; por encima de 0,5 se suele considerar bueno.'],
 alerta:[3,'Alerta','Aviso del gemelo sobre algo que requiere atención: estrés próximo, falta de caudal, depósito escaso, presión fuera de rango, helada… Las críticas piden actuar ya.'],
 agua_util:[2,'Agua útil en el suelo','Parte del agua que las raíces pueden aprovechar que aún queda en el suelo: 100 % recién regado, 0 % en el punto de marchitez.'],
 deposito_gemelo:[3,'Depósito en el gemelo','Nivel simulado hora a hora: baja con el riego de las zonas y se supone que se rellena hasta arriba cada noche (de 0 a 6 h).'],
 posicion_sol:[3,'Sol en la maqueta','En el gemelo el sol sale y se pone según la fecha, la hora y la ubicación de la finca; de noche la escena se oscurece. Las nubes y la lluvia siguen la previsión.'],
 revision:[3,'Revisión','Cada vez que guardas se crea una revisión numerada. Puedes recuperar una anterior en «Esta finca».'],
};
const el=(tag,attrs={},...children)=>{const node=document.createElement(tag);for(const [k,v]of Object.entries(attrs)){if(k==='text')node.textContent=v;else if(k.startsWith('on'))node.addEventListener(k.slice(2),v);else node.setAttribute(k,v)}node.append(...children);return node};

/* ---------- Burbuja con la explicación ---------- */
let pop=null,owner=null;
function closePop(){if(!pop)return;pop.remove();pop=null;if(owner?.isConnected)owner.setAttribute('aria-expanded','false');owner=null}
function openPop(button,key){
 const t=TERMINOS[key];if(!t)return;
 if(owner===button)return closePop();closePop();
 owner=button;button.setAttribute('aria-expanded','true');
 pop=el('div',{class:'ayuda-pop',role:'dialog','aria-label':t[1]},
  el('strong',{text:t[1]}),el('p',{text:t[2]}),
  el('div',{class:'ayuda-pop-foot'},el('button',{type:'button',class:'ghost',onclick(){closePop();glosario(key)}},'Ver en el glosario'),
   el('button',{type:'button',class:'ghost','aria-label':'Cerrar',onclick(){const b=owner;closePop();b?.focus()}},'×')));
 document.body.append(pop);
 const r=button.getBoundingClientRect(),w=pop.offsetWidth,h=pop.offsetHeight,below=r.bottom+8+h<innerHeight;
 pop.style.left=Math.max(8,Math.min(innerWidth-w-8,r.left-12))+'px';
 pop.style.top=(below?r.bottom+8:Math.max(8,r.top-h-8))+'px';
}
document.addEventListener('pointerdown',e=>{if(pop&&!pop.contains(e.target)&&e.target!==owner)closePop()},true);
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&pop){const b=owner;closePop();b?.focus()}});
addEventListener('scroll',e=>{if(pop&&!pop.contains(e.target))closePop()},true);
addEventListener('resize',closePop);

/* ---------- Botones «?» junto a los términos marcados ---------- */
function decorar(root=document){
 const items=[...(root.matches?.('[data-ayuda]')?[root]:[]),...root.querySelectorAll('[data-ayuda]')];
 for(const node of items){
  const key=node.dataset.ayuda;if(!TERMINOS[key]||node.querySelector(':scope > .ayuda-btn, :scope > .ayuda-label > .ayuda-btn'))continue;
  const button=el('button',{type:'button',class:'ayuda-btn','aria-label':'¿Qué es '+TERMINOS[key][1].toLowerCase()+'?',title:'¿Qué es esto?','aria-expanded':'false',
   onclick(e){e.preventDefault();e.stopPropagation();openPop(button,key)}},'?');
  // En una etiqueta, el texto y el «?» se agrupan en una línea, antes del campo.
  const text=node.tagName==='LABEL'?[...node.childNodes].find(c=>c.nodeType===3&&c.textContent.trim()):null;
  if(text){const line=el('span',{class:'ayuda-label'});text.replaceWith(line);line.append(text,button)}
  else node.append(button);
 }
}
new MutationObserver(records=>{for(const r of records)for(const n of r.addedNodes)if(n.nodeType===1)decorar(n)}).observe(document.documentElement,{childList:true,subtree:true});

/* ---------- Glosario completo ---------- */
let dialog=null;
function glosario(key){
 if(!dialog){
  const search=el('input',{type:'search',placeholder:'Buscar un término','aria-label':'Buscar en el glosario'}),list=el('div',{class:'glosario-lista'});
  for(const [g,name]of GRUPOS.entries()){
   const section=el('section',{},el('h3',{text:name}));const dl=el('dl');
   for(const [k,[group,title,text]]of Object.entries(TERMINOS))if(group===g)dl.append(el('div',{id:'glosario-'+k,class:'glosario-item'},el('dt',{text:title}),el('dd',{text})));
   section.append(dl);list.append(section);
  }
  const empty=el('p',{class:'small muted',hidden:'',text:'No hay ningún término con ese nombre.'});
  search.addEventListener('input',()=>{const q=search.value.trim().toLowerCase();let shown=0;
   for(const item of list.querySelectorAll('.glosario-item')){const hit=!q||item.textContent.toLowerCase().includes(q);item.hidden=!hit;shown+=hit}
   for(const s of list.querySelectorAll('section'))s.hidden=![...s.querySelectorAll('.glosario-item')].some(i=>!i.hidden);empty.hidden=!!shown});
  dialog=el('dialog',{id:'glosario-dialog',class:'glosario','aria-labelledby':'glosario-title'},
   el('div',{class:'glosario-head'},el('h2',{id:'glosario-title',text:'Glosario'}),el('button',{type:'button',class:'ghost','aria-label':'Cerrar el glosario',onclick(){dialog.close()}},'×')),
   el('p',{class:'small muted',text:'Qué significa cada término del diseño, el cálculo y el gemelo.'}),search,empty,list);
  dialog.addEventListener('click',e=>{if(e.target===dialog)dialog.close()});
  document.body.append(dialog);
 }
 const search=dialog.querySelector('input');search.value='';search.dispatchEvent(new Event('input'));
 dialog.querySelectorAll('.glosario-item.destacado').forEach(i=>i.classList.remove('destacado'));
 if(!dialog.open)dialog.showModal();
 const target=key&&dialog.querySelector('#glosario-'+key);
 if(target){target.classList.add('destacado');target.scrollIntoView({block:'center'})}else search.focus();
}

/* ---------- Menú «?» de la cabecera: guía rápida y glosario ---------- */
function helpMenu(button){
 let menu=null;
 const close=()=>{menu?.remove();menu=null;button.setAttribute('aria-expanded','false')};
 const tour=!!document.getElementById('start-tour');if(tour){button.setAttribute('aria-haspopup','menu');button.setAttribute('aria-expanded','false')}button.title=tour?'Ayuda: guía rápida y glosario':'Glosario de términos';
 button.addEventListener('click',e=>{
  e.stopPropagation();if(menu)return close();
  // Sin guía rápida (portada) el menú tendría una sola opción: se abre el glosario directamente.
  if(!window.FincaModerno?.startTour)return glosario();
  const item=(text,action)=>el('button',{type:'button',role:'menuitem',onclick(){close();action()}},text);
  menu=el('div',{class:'ayuda-menu',role:'menu'},
   ...(window.FincaModerno?.startTour?[item('Guía rápida de los pasos',()=>window.FincaModerno.startTour())]:[]),
   item('Glosario de términos',()=>glosario()));
  document.body.append(menu);const r=button.getBoundingClientRect();
  menu.style.top=r.bottom+6+'px';menu.style.left=Math.max(8,Math.min(innerWidth-menu.offsetWidth-8,r.right-menu.offsetWidth))+'px';
  menu.querySelector('button').focus();
 });
 document.addEventListener('pointerdown',e=>{if(menu&&!menu.contains(e.target)&&e.target!==button&&!button.contains(e.target))close()});
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&menu){close();button.focus()}});
}
function init(){decorar();const b=document.getElementById('start-tour')||document.getElementById('open-glossary');if(b)helpMenu(b)}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
window.FincaAyuda={TERMINOS,GRUPOS,decorar,glosario,cerrar:closePop};
})();
