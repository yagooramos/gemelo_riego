/* Recorrido del editor métrico y edición de cotas en planta. */
(()=>{
'use strict';
if(document.body.dataset.editor!=='local')return;
const $=id=>document.getElementById(id), E=window.FincaEditor, T=window.TerrenoLocal;
const number=new Intl.NumberFormat('es-ES',{useGrouping:'always',maximumFractionDigits:3});
const fmt=v=>number.format(v), svg=$('terrain-grid'), viewport=svg.parentElement;
const fields=['local-length','local-width','local-size'];
let terrain=null, shown=null, cells=[], selected=new Set(), drag=null, anchor=null, currentStep='';
const ns='http://www.w3.org/2000/svg';
function element(tag,attrs={},text){
 const node=document.createElementNS(ns,tag);
 for(const [key,value] of Object.entries(attrs))node.setAttribute(key,value);
 if(text!==undefined)node.textContent=text;
 return node;
}
function choose(next){
 for(const i of selected)if(!next.has(i))cells[i]?.setAttribute('aria-pressed','false');
 for(const i of next)if(!selected.has(i))cells[i]?.setAttribute('aria-pressed','true');
 selected=next;
 $('apply-elevation').disabled=!selected.size;
 $('terrain-selection').textContent=selected.size===1?'1 bloque seleccionado':fmt(selected.size)+' bloques seleccionados';
}
function render(t){
 svg.replaceChildren();$('terrain-legend').replaceChildren();cells=[];shown=t;
 if(!t){$('local-area').textContent='';$('local-grid-summary').textContent='';viewport.hidden=true;return}
 viewport.hidden=false;
 const {cols,rows}=T.grid(t), blocks=T.blocks(t,{cols,rows});
 const heights=[...new Set(t.cotas_m)].sort((a,b)=>a-b), low=heights[0],high=heights.at(-1);
 $('local-area').textContent=fmt(t.largo_m*t.ancho_m)+' m²';
 $('local-grid-summary').textContent=fmt(blocks.length)+(blocks.length===1?' bloque':' bloques')+' · '+cols+' columnas × '+rows+' filas';
 svg.setAttribute('viewBox','0 0 '+t.largo_m+' '+t.ancho_m);
 svg.style.setProperty('--terrain-ratio',t.largo_m/t.ancho_m);
 // Bloques de 44 px como mínimo solo al editar alturas (hay que poder tocarlos); la vista previa del asistente cabe entera.
 svg.style.setProperty('--terrain-min-width',terrain?Math.ceil(t.largo_m/t.bloque_m*44)+'px':'0px');
 const fragment=document.createDocumentFragment();
 for(const b of blocks){
  const w=b.x1-b.x0,h=b.y1-b.y0,label=fmt(b.z)+' m';
  const g=element('g',{'data-block':b.i,class:'terrain-block'});
  if(terrain){
   g.setAttribute('role','button');g.setAttribute('tabindex','0');
   g.setAttribute('aria-pressed',String(selected.has(b.i)));
   g.setAttribute('aria-label','Fila '+(b.row+1)+', columna '+(b.col+1)+', altura '+label);
  }
  g.append(element('title',{},'Fila '+(b.row+1)+' · Columna '+(b.col+1)+' · '+label),
    element('rect',{x:b.x0,y:b.y0,width:w,height:h,fill:T.color(b.z,low,high)}),
    element('text',{x:b.x0+w/2,y:b.y0+h/2,'font-size':Math.min(h*.29,w*1.35/label.length)},label));
  cells.push(g);fragment.append(g);
 }
 svg.append(fragment);
 for(const height of heights){
  const li=document.createElement('li'),chip=document.createElement('span');
  chip.style.background=T.color(height,low,high);chip.setAttribute('aria-hidden','true');
  li.append(chip,fmt(height)+' m');$('terrain-legend').append(li);
 }
}
/* ---------- Asistente «Crear finca nueva»: medidas, forma del terreno y riego ---------- */
const AGRO=window.RiegoConfig?.agronomia||{cultivos:{hortaliza:'Hortaliza'}};
let page=1,blockManual=false,zonesManual=false,planTimer=null,planSerial=0;
// Tarjetas «Llano / En pendiente / En bancales»: las usan el asistente y la forma rápida del paso 2.
function shapeControls(host,onChange){
 const name='forma-'+host.id,group=document.createElement('div'),opts=document.createElement('div');
 group.className='shape-cards';group.setAttribute('role','radiogroup');group.setAttribute('aria-label','Forma del terreno');
 for(const [value,title,sub,path] of [['llano','Llano','Todo a la misma altura','M2 17h20'],['pendiente','En pendiente','Sube poco a poco hacia un lado','M2 19 22 6'],['bancales','En bancales','Escalones planos','M2 19h6v-4h6v-4h6v-4h2']]){
  const label=document.createElement('label'),input=document.createElement('input'),icon=element('svg',{viewBox:'0 0 24 24','aria-hidden':'true'});
  label.className='shape-card';input.type='radio';input.name=name;input.value=value;input.checked=value==='llano';
  icon.append(element('path',{d:path}));
  const strong=document.createElement('strong'),small=document.createElement('small');strong.textContent=title;small.textContent=sub;
  label.append(input,icon,strong,small);group.append(label);
 }
 opts.className='shape-options';
 opts.innerHTML='<label data-para="pendiente bancales">Sube hacia<select data-k="sube"><option value="derecha">→ la derecha del plano</option><option value="izquierda">← la izquierda del plano</option><option value="arriba">↑ arriba del plano</option><option value="abajo">↓ abajo del plano</option></select></label>'+
  '<label data-para="pendiente">Desnivel total (m)<input data-k="desnivel" type="number" min="0.1" max="500" step="any" value="3" required></label>'+
  '<label data-para="bancales">Número de bancales<input data-k="bancales" type="number" min="2" max="6" step="1" value="3" required></label>'+
  '<label data-para="bancales">Altura de cada escalón (m)<input data-k="escalon" type="number" min="0.1" max="100" step="any" value="1.5" required></label>';
 host.replaceChildren(group,opts);
 const value=()=>{const o={forma:group.querySelector('input:checked').value};for(const field of opts.querySelectorAll('[data-k]'))o[field.dataset.k]=field.type==='number'?field.valueAsNumber:field.value;return o};
 const refresh=(notify=true)=>{const f=value().forma;for(const l of opts.querySelectorAll('[data-para]')){const on=l.dataset.para.split(' ').includes(f);l.hidden=!on;l.querySelector('input,select').disabled=!on}opts.hidden=f==='llano';if(notify)onChange?.()};
 group.addEventListener('change',refresh);opts.addEventListener('input',()=>onChange?.());opts.addEventListener('change',()=>onChange?.());refresh(false);
 return {value,valid:()=>[...opts.querySelectorAll('input:not(:disabled)')].every(i=>i.checkValidity())};
}
const wizardShape=shapeControls($('wizard-shape'),()=>preview());
for(const [key,text] of Object.entries(AGRO.cultivos))$('wizard-crop').append(new Option(text,key));
$('wizard-crop').value='hortaliza';
function wizardTerrain(){
 const t=T.flat(...fields.map(id=>$(id).valueAsNumber));
 if(page>=2&&wizardShape.valid())t.cotas_m=T.forma(t,wizardShape.value());
 return t;
}
const corner=()=>document.querySelector('[name="wizard-corner"]:checked').value;
function wizardRequest(t,draft){return {nombre:$('local-name').value.trim()||'Mi finca',terreno:t,zonas:$('wizard-zones').valueAsNumber,cultivo:$('wizard-crop').value,esquina:corner(),vista_previa:draft}}
function summaryItem(text,kind){const li=document.createElement('li');li.textContent=text;if(kind)li.className=kind;return li}
function drawLayout(p){
 svg.querySelector('.wizard-layout')?.remove();
 const size=Math.max(p.terreno.largo_m,p.terreno.ancho_m),g=element('g',{class:'wizard-layout','aria-hidden':'true'});
 for(const t of p.tuberias)g.append(element('polyline',{points:t.coordenadas.map(c=>c.join(',')).join(' '),class:'wl-pipe'}));
 for(const n of p.nodos){
  if(n.tipo==='zona'){
   g.append(element('polygon',{points:n.poligono.map(c=>c.join(',')).join(' '),class:'wl-zone'}),
    element('text',{x:n.coordenadas[0],y:n.coordenadas[1],class:'wl-label','font-size':size/26},n.nombre.split(' · ')[0]));
  }else g.append(element('circle',{cx:n.coordenadas[0],cy:n.coordenadas[1],r:size/70+.6,class:'wl-'+n.tipo}));
 }
 svg.append(g);
}
function schedulePlan(t){
 clearTimeout(planTimer);const serial=++planSerial;
 $('wizard-summary').replaceChildren(summaryItem('Preparando la propuesta…','muted'));
 planTimer=setTimeout(async()=>{
  try{
   const r=await E.api('/api/finca/diseno-basico',wizardRequest(t,true));if(serial!==planSerial||page!==3)return;
   drawLayout(r.proyecto);
   $('wizard-summary').replaceChildren(...r.resumen.map(x=>summaryItem(x)),...r.avisos.map(x=>summaryItem(x,'warn')),
    summaryItem('Al crearla se calcula la red para elegir la bomba que da la presión con margen gastando menos energía.','muted'));
  }catch(error){if(serial===planSerial)$('wizard-summary').replaceChildren(summaryItem(error.message,'error'))}
 },300);
}
function preview(){
 if(terrain)return;
 try{
  $('local-grid-error').hidden=true;const t=wizardTerrain(),{cols,rows}=T.grid(t);render(t);
  svg.classList.toggle('planning',page===3);
  $('local-block-note').textContent='La finca se divide en '+cols+' × '+rows+' bloques de '+fmt(t.bloque_m)+' m. Cada bloque tiene una sola altura.';
  $('wizard-next').disabled=page===2&&!wizardShape.valid();$('create-local-confirm').disabled=false;
  if(page===3)schedulePlan(t);
 }catch(error){
  render(null);$('local-grid-error').textContent=error.message;$('local-grid-error').hidden=false;
  $('wizard-next').disabled=$('create-local-confirm').disabled=true;
 }
}
function goPage(next){
 page=next;
 for(const f of document.querySelectorAll('#create-local .wizard-page'))f.hidden=Number(f.dataset.page)!==page;
 for(const li of document.querySelectorAll('.wizard-steps li')){const n=Number(li.dataset.page);if(n===page)li.setAttribute('aria-current','step');else li.removeAttribute('aria-current');li.classList.toggle('done',n<page)}
 $('wizard-back').hidden=page===1;$('wizard-next').hidden=page===3;$('create-local-confirm').hidden=$('wizard-self').hidden=page!==3;
 if(page===3&&!zonesManual){const area=$('local-length').valueAsNumber*$('local-width').valueAsNumber;$('wizard-zones').value=area<1500?1:area<6000?2:3}
 if(page!==3){clearTimeout(planTimer);planSerial++;svg.querySelector('.wizard-layout')?.remove()}
 preview();
}
function autoBlock(){
 if(blockManual)return;
 const L=$('local-length').valueAsNumber,W=$('local-width').valueAsNumber;
 if(L>=1&&W>=1&&L<=5000&&W<=5000)$('local-size').value=T.bloqueAuto(L,W);
}
async function createFarm(withDesign){
 const name=$('local-name').value.trim();
 if(!name){goPage(1);$('local-name').focus();E.notice('Pon un nombre a la finca.',true);return}
 let t;try{t=wizardTerrain()}catch(error){E.notice(error.message,true);return}
 const buttons=['wizard-back','create-local-confirm','wizard-self'].map($),label=$('create-local-confirm').textContent;
 for(const b of buttons)b.disabled=true;
 if(withDesign)$('create-local-confirm').textContent='Calculando la red…';
 try{
  const r=withDesign?await E.api('/api/finca/diseno-basico',wizardRequest(t,false)):null;
  if(!await E.createLocal(name,t,r?.proyecto))return;
  goPage(1);blockManual=zonesManual=false;
  if(await window.FincaModelApp.openFarm())requestAnimationFrame(()=>$('farm-model').scrollIntoView({block:'start'}));
  E.notice(r?['Finca creada.',...r.resumen,...r.avisos].join(' '):'Terreno listo. Añade el depósito, la bomba y las zonas con la barra de herramientas.');
 }catch(error){E.notice(error.message,true)}
 finally{for(const b of buttons)b.disabled=false;$('create-local-confirm').textContent=label}
}
$('wizard-back').onclick=()=>goPage(page-1);
$('wizard-self').onclick=()=>createFarm(false);
$('wizard-zones').addEventListener('input',()=>{zonesManual=true;if($('wizard-zones').checkValidity())preview()});
$('wizard-crop').addEventListener('change',preview);
for(const radio of document.querySelectorAll('[name="wizard-corner"]'))radio.addEventListener('change',preview);
$('local-name').addEventListener('change',()=>{if(page===3)preview()});
function selectBox(first,last,base){
 const {cols}=T.grid(terrain);
 const c1=first%cols,c2=last%cols,r1=Math.floor(first/cols),r2=Math.floor(last/cols);
 const result=new Set(base);
 for(let row=Math.min(r1,r2);row<=Math.max(r1,r2);row++){
  for(let col=Math.min(c1,c2);col<=Math.max(c1,c2);col++)result.add(row*cols+col);
 }
 choose(result);
}
function inputBlock(event){
 const rect=svg.getBoundingClientRect();
 return T.index(terrain,(event.clientX-rect.left)/rect.width*terrain.largo_m,(event.clientY-rect.top)/rect.height*terrain.ancho_m);
}
svg.addEventListener('pointerdown',event=>{
 if(!terrain||event.button!==0||drag)return;
 const cell=event.target.closest('[data-block]');if(!cell)return;
 const index=Number(cell.dataset.block),start=event.shiftKey&&anchor!==null?anchor:index;
 const additive=event.ctrlKey||event.metaKey,base=additive?new Set(selected):new Set();
 drag={id:event.pointerId,start,base,last:index};anchor=index;
 if(additive&&base.has(index)&&start===index){base.delete(index);choose(new Set(base))}
 else selectBox(start,index,base);
 cell.focus({preventScroll:true});svg.setPointerCapture(event.pointerId);event.preventDefault();
});
svg.addEventListener('pointermove',event=>{
 if(!drag||drag.id!==event.pointerId)return;
 const i=inputBlock(event);
 if(i!==null&&i!==drag.last){drag.last=i;selectBox(drag.start,i,drag.base)}
});
for(const event of ['pointerup','pointercancel','lostpointercapture'])svg.addEventListener(event,()=>{drag=null});
svg.addEventListener('keydown',event=>{
 if(!terrain)return;
 const cell=event.target.closest('[data-block]');if(!cell)return;
 const i=Number(cell.dataset.block),{cols,rows}=T.grid(terrain),col=i%cols,row=Math.floor(i/cols);
 const moves={ArrowLeft:col?i-1:i,ArrowRight:col<cols-1?i+1:i,ArrowUp:row?i-cols:i,ArrowDown:row<rows-1?i+cols:i};
 if(event.key in moves){event.preventDefault();const next=moves[event.key];if(event.shiftKey){anchor??=i;selectBox(anchor,next,[])}else anchor=next;cells[next].focus()}
 if(event.key==='Enter'||event.key===' '){event.preventDefault();const next=new Set(selected);if(next.has(i))next.delete(i);else next.add(i);anchor=i;choose(next)}
});
for(const id of fields)$(id).addEventListener('input',()=>{if(id==='local-size')blockManual=true;else autoBlock();preview()});
// Intro avanza de página; en la última crea la finca con su diseño básico.
$('create-local').onsubmit=event=>{
 event.preventDefault();
 if(page===3)return createFarm(true);
 if(page===1){
  if(!$('local-name').value.trim()){$('local-name').focus();E.notice('Pon un nombre a la finca.',true);return}
  for(const id of fields)if(!$(id).checkValidity()){$(id).closest('details')?.setAttribute('open','');$(id).reportValidity();return}
 }
 if(page===2&&!wizardShape.valid())return;
 goPage(page+1);
 document.querySelector('#create-local .wizard-page:not([hidden]) input, #create-local .wizard-page:not([hidden]) select')?.focus({preventScroll:true});
};
$('load-local-demo').onclick=async()=>{
 const button=$('load-local-demo');button.disabled=true;
 try{
  if(await E.openLocalProject(await E.api('/api/finca/ejemplo-local'))){
   E.notice('Copia del ejemplo abierta sin guardar: dos zonas y una red lista para calcular.');
   $('open-local-design').focus();
  }
 }catch(error){E.notice(error.message,true)}finally{button.disabled=false}
};
$('paint-terrain').onsubmit=event=>{
 event.preventDefault();
 const value=$('local-elevation').valueAsNumber;
 if(!terrain||!selected.size||![...selected].some(i=>terrain.cotas_m[i]!==value))return;
 const count=selected.size;
 const cotas_m=terrain.cotas_m.map((z,i)=>selected.has(i)?value:z);
 if(E.updateTerrain({...terrain,cotas_m}))E.notice('Altura de '+fmt(value)+' m asignada a '+count+(count===1?' bloque.':' bloques.'));
};
$('resize-local').onsubmit=event=>{
 event.preventDefault();if(!terrain)return;
 try{
  if(!E.commitInspector())return;
  const next=T.resize(terrain,$('resize-local-size').valueAsNumber,$('resize-local-length').valueAsNumber,$('resize-local-width').valueAsNumber);
  if(next.bloque_m===terrain.bloque_m&&next.largo_m===terrain.largo_m&&next.ancho_m===terrain.ancho_m)return;
  const obstacle=E.terrainObstacle(next);
  if(obstacle)throw Error('El nuevo límite deja fuera «'+obstacle+'». Mueve ese elemento antes de reducir la finca.');
  const summary=fmt(next.largo_m)+' × '+fmt(next.ancho_m)+' m · '+fmt(next.largo_m*next.ancho_m)+' m² · '+fmt(next.cotas_m.length)+' bloques.';
  window.FincaUX.confirm('Nuevas dimensiones: '+summary+' Los equipos conservan su posición. Puedes deshacer el cambio.',()=>{
   if(E.updateTerrain(next)){ $('resize-terrain').open=false;E.notice('Dimensiones de la finca actualizadas.')}
  });
 }catch(error){E.notice(error.message,true)}
};
$('undo-elevation').onclick=()=>E.historyStep();
// Paso 2 · forma rápida: sustituye todas las alturas en un solo paso que se puede deshacer.
const quickShape=shapeControls($('quick-shape-body'));
$('apply-shape').onclick=()=>{
 if(!terrain)return;
 if(!quickShape.valid()){E.notice('Revisa los datos de la forma: desnivel y alturas mayores que 0.',true);return}
 const cotas_m=T.forma(terrain,quickShape.value());
 if(cotas_m.every((z,i)=>z===terrain.cotas_m[i])){E.notice('El terreno ya tiene esta forma.');return}
 const apply=()=>{if(E.updateTerrain({...terrain,cotas_m})){$('quick-shape').open=false;E.notice('Forma aplicada a toda la finca. Puedes deshacerla con Deshacer.')}};
 if(terrain.cotas_m.some(z=>z!==0))window.FincaUX.confirm('Se sustituyen las alturas de todos los bloques por la nueva forma. Puedes deshacerlo.',apply,{title:'Cambiar la forma del terreno',ok:'Aplicar forma'});
 else apply();
};
// Paso 1 «Inicio»: Mis fincas y ejemplos sin cerrar la finca abierta.
$('step-create').onclick=()=>window.FincaInicio?window.FincaInicio.open():$('new-project').click();
// Menú libre: cualquier paso se puede pulsar. Sin finca abierta, se explica qué falta.
// Se escucha en el menú (fase de captura) para incluir también el paso «Gemelo», que se añade después.
$('local-steps').addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b||b.id==='step-create')return;
 window.FincaInicio?.close();
 if(!terrain){e.stopPropagation();E.notice('Primero abre una de tus fincas o crea una nueva en Inicio: los pasos 2 a 5 trabajan sobre ella.',true)}
},true);
for(const id of ['step-heights','edit-local-heights'])$(id).onclick=async()=>{if(await window.FincaModelApp.home())window.scrollTo({top:0})};
for(const id of ['step-design','open-local-design'])$(id).onclick=async()=>{
 if(!await window.FincaModelApp.openFarm())return;$('hydraulic-details').open=false;$('gemelo-details')&&($('gemelo-details').open=false);requestAnimationFrame(()=>$('farm-model').scrollIntoView({block:'start'}));
};
$('step-calculate').onclick=async()=>{
 if(document.body.dataset.workspace!=='model'&&!await window.FincaModelApp.openFarm())return;
 if(!E.commitInspector())return;
 $('hydraulic-details').open=true;sync(E.getDesignState().project);
 requestAnimationFrame(()=>{$('farm-model').scrollIntoView({block:'start'});$('calculate-farm').focus({preventScroll:true})});
};
$('hydraulic-details').addEventListener('toggle',()=>sync(E.getDesignState().project));
function sync(project){
 const next=project.terreno||null,prev=terrain;
 // Abrir otra finca desde cualquier sitio cierra el panel de Inicio.
 if(document.body.dataset.inicio&&prev&&next&&next!==prev&&JSON.stringify(next)!==JSON.stringify(prev))window.FincaInicio?.close();
 terrain=next;
 const creating=!terrain,model=document.body.dataset.workspace==='model';
 $('create-local').hidden=!creating;$('terrain-operations').hidden=creating;$('terrain-continue').hidden=creating;
 $('load-local-demo').hidden=!creating;
 $('terrain-title').textContent=creating?'Crear finca nueva':'Definir alturas · '+(project.nombre||'Mi finca');
 $('terrain-title').tabIndex=-1;
 $('terrain-intro').textContent=creating?'Tres pasos: medidas, forma del terreno y riego. Después podrás cambiarlo todo.':'Cada metro que sube el agua le quita unos 0,1 bar de presión; solo importan las diferencias de altura. Elige bloques con clic o arrastre (Ctrl o ⌘ para sumar bloques sueltos) y asígnales una altura.';
 if(creating||!prev)$('save-project').disabled=creating;
 $('export-project').disabled=creating;
 $('undo-elevation').disabled=!E.historyInfo().undo;if($('redo-elevation'))$('redo-elevation').disabled=!E.historyInfo().redo;
 $('terrain-stale').hidden=!E.getResult()||!E.info().stale;
 if(terrain!==shown){
  const differentGrid=prev?.largo_m!==next?.largo_m||prev?.ancho_m!==next?.ancho_m||prev?.bloque_m!==next?.bloque_m;
  if(differentGrid){choose(new Set());anchor=null;$('resize-local-size').value=terrain?.bloque_m??'';$('resize-local-length').value=terrain?.largo_m??'';$('resize-local-width').value=terrain?.ancho_m??''}
  if(terrain)render(terrain);else preview();
 }else if(!shown)preview();
 marks();
}
function marks(){
 const creating=!terrain,model=document.body.dataset.workspace==='model';
 const step=creating||document.body.dataset.inicio?'step-create':!model?'step-heights':$('gemelo-details')?.open?'step-monitor':$('hydraulic-details').open?'step-calculate':'step-design';
 currentStep=step;
 for(const id of ['step-create','step-heights','step-design','step-calculate','step-monitor']){
  if(!$(id))continue;
  $(id).disabled=false;
  if(id===step)$(id).setAttribute('aria-current','step');else $(id).removeAttribute('aria-current');
 }
}
window.FincaTerrenoEditor={sync,marks};
autoBlock();goPage(1);
})();
