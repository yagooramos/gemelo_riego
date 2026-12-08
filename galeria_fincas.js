/* Galería «Mis fincas»: tarjeta para crear, fincas guardadas y ejemplos, cada una con su maqueta
   3D girando (miniaturas_3d.js). Sin WebGL, cada tarjeta muestra un plano dibujado en SVG.
   Se usa en la portada (modo «enlaces») y en el paso 1 del editor (modo «editor», con acciones). */
(()=>{
'use strict';
const fmt=new Intl.NumberFormat('es-ES',{useGrouping:'always',maximumFractionDigits:2});
const date=new Intl.DateTimeFormat('es-ES',{dateStyle:'medium'});
const CROP_NAMES={hortaliza:'Hortalizas',cereal:'Cereal',frutal:'Frutales',vinedo:'Viñedo',barbecho:'Sin plantar'};
const cropName=c=>window.RiegoConfig?.agronomia?.cultivos?.[c]||CROP_NAMES[c]||c;
const CROP_FILL={hortaliza:'#6f9a45',cereal:'#c9b65a',frutal:'#3f7d3f',vinedo:'#5f8f3f',barbecho:'#9b8a66'};
const key=s=>(s||'').normalize('NFD').replace(/\p{Diacritic}/gu,'').toLocaleLowerCase('es');
function el(tag,props={},...children){
 const n=document.createElement(tag);
 for(const [k,v] of Object.entries(props)){if(k==='class')n.className=v;else if(k==='text')n.textContent=v;else if(k.startsWith('on'))n.addEventListener(k.slice(2),v);else if(v!=null&&v!==false)n.setAttribute(k,v===true?'':v)}
 for(const c of children.flat())if(c!=null)n.append(c);
 return n;
}
/* Confirmación con título y botones propios (la portada no tiene el diálogo del editor). */
function ask(title,message,ok){
 return new Promise(resolve=>{
  const d=el('dialog',{class:'mf-dialog','aria-labelledby':'mf-dialog-title'},el('h2',{id:'mf-dialog-title',text:title}),el('p',{text:message}),
   el('div',{class:'row'},el('button',{type:'button',onclick:()=>{d.close();resolve(false)}},'Cancelar'),el('button',{type:'button',class:'danger',onclick:()=>{d.close();resolve(true)}},ok)));
  d.addEventListener('cancel',()=>resolve(false));d.addEventListener('close',()=>setTimeout(()=>d.remove(),0));document.body.append(d);d.showModal();
 });
}
async function removeFarm(f){
 if(!await ask('Eliminar «'+f.nombre+'»','La finca desaparecerá de «Mis fincas». Sus revisiones y cálculos se conservan en la base de datos local.','Eliminar finca'))return false;
 const r=await fetch('/api/fincas/'+encodeURIComponent(f.id),{method:'DELETE'});if(r.ok)return true;
 let body={};try{body=await r.json()}catch{}alert(body.error||'No se pudo eliminar la finca.');return false;
}
function hash(s){let h=2166136261;for(const ch of String(s))h=Math.imul(h^ch.charCodeAt(0),16777619);return (h>>>0)%100000+1}

/* Plano de respaldo: bloques coloreados por cota, cultivos y equipos. */
function plan(model){
 const t=model.terreno||{},L=t.largo_m||1,W=t.ancho_m||1,b=t.bloque_m||Math.max(L,W),cols=Math.ceil(L/b-1e-10),z=t.cotas_m||[];
 const lo=Math.min(...z,0),hi=Math.max(...z,0),ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');
 svg.setAttribute('viewBox',`${-L*.06} ${-W*.06} ${L*1.12} ${W*1.12}`);svg.setAttribute('class','mf-plan');svg.setAttribute('aria-hidden','true');
 let s=`<rect x="${-L*.02}" y="${-W*.02}" width="${L*1.04}" height="${W*1.04}" rx="${Math.max(L,W)*.02}" fill="#5a4330"/>`;
 z.forEach((v,i)=>{const x=(i%cols)*b,y=Math.floor(i/cols)*b,h=hi===lo?.4:(v-lo)/(hi-lo);s+=`<rect x="${x}" y="${y}" width="${Math.min(b,L-x)}" height="${Math.min(b,W-y)}" fill="hsl(${92-h*20} ${38+h*8}% ${40+h*16}%)"/>`});
 for(const n of model.nodos||[]){
  if(n.tipo==='zona'&&n.poligono)s+=`<polygon points="${n.poligono.map(p=>p.join(',')).join(' ')}" fill="${CROP_FILL[n.cultivo]||CROP_FILL.hortaliza}" stroke="#3b2a1a" stroke-width="${Math.max(L,W)*.006}"/>`;
 }
 for(const p of model.tuberias||[])s+=`<polyline points="${p.coordenadas.map(c=>c.join(',')).join(' ')}" fill="none" stroke="#111" stroke-width="${Math.max(L,W)*.008}"/>`;
 for(const n of model.nodos||[]){
  if(n.tipo==='deposito')s+=`<circle cx="${n.coordenadas[0]}" cy="${n.coordenadas[1]}" r="${Math.max(L,W)*.03}" fill="#c3cacd" stroke="#6b7478"/>`;
  if(n.tipo==='bomba')s+=`<rect x="${n.coordenadas[0]-Math.max(L,W)*.022}" y="${n.coordenadas[1]-Math.max(L,W)*.016}" width="${Math.max(L,W)*.044}" height="${Math.max(L,W)*.032}" fill="#1f5fa8"/>`;
 }
 svg.innerHTML=s;return svg;
}
function scene(item){
 const box=el('div',{class:'mf-scene'});
 box.append(plan(item.modelo));
 if(window.FincaMiniaturas?.supported()){
  const canvas=el('canvas',{class:'mf-canvas','aria-hidden':'true'});box.append(canvas);
  box._attach=()=>window.FincaMiniaturas.attach(canvas,item.modelo,{seed:hash(item.id)});
 }else box.classList.add('no3d');
 return box;
}
function details(item){
 const parts=[];
 if(item.largo_m!=null&&item.ancho_m!=null)parts.push(fmt.format(item.largo_m)+' × '+fmt.format(item.ancho_m)+' m');
 const area=item.superficie_m2??(item.largo_m*item.ancho_m);if(Number.isFinite(area))parts.push(fmt.format(area)+' m²');
 return parts.join(' · ');
}
function crops(item){
 if(!item.zonas)return 'Sin zonas todavía';
 return item.cultivos.map(cropName).join(', ')+' · '+item.zonas+(item.zonas===1?' zona':' zonas');
}

/* opciones: {modo:'enlaces'|'editor', listaId, onOpen(id), onCreate(), onExample(id), onDelete(id,nombre)} */
async function render(host,opciones={}){
 const editor=opciones.modo==='editor';
 window.FincaMiniaturas?.detachAll(host);
 host.replaceChildren(el('p',{class:'mf-status muted',role:'status',text:'Cargando tus fincas…'}));
 let data;
 try{const r=await fetch('/api/fincas/miniaturas');if(!r.ok)throw Error();data=await r.json()}
 catch{host.replaceChildren(el('p',{class:'mf-status muted',role:'status',text:'No se pudieron cargar las fincas. Recarga la página para volver a intentarlo.'}));return null}
 const action=(props,content,fn)=>editor
  ?el('button',{type:'button',...props,onclick:async e=>{const b=e.currentTarget;if(b.disabled)return;b.disabled=true;b.classList.add('busy');try{await fn()}finally{b.disabled=false;b.classList.remove('busy')}}},content)
  :el('a',props,content);

 const search=el('input',{type:'search',class:'mf-search',placeholder:'Buscar finca…','aria-label':'Buscar finca por nombre'});
 const order=el('select',{class:'mf-order','aria-label':'Ordenar fincas'},el('option',{value:'recientes',text:'Más recientes'}),el('option',{value:'nombre',text:'Por nombre'}));
 const total=el('span',{class:'badge mf-total',text:data.fincas.length?String(data.fincas.length):''});
 const head=el('div',{class:'mf-head'},el('div',{},el('h2',{class:'mf-title'},'Mis fincas ',total),el('p',{class:'muted small',text:data.fincas.length?'Pulsa una finca para abrirla en 3D.':'Todavía no tienes fincas guardadas. Crea la primera o parte de un ejemplo.'})),
  data.fincas.length>1?el('div',{class:'mf-tools'},search,order):null);
 const list=el('ul',{class:'mf-grid',id:opciones.listaId||null,'aria-label':'Fincas guardadas'});
 const status=el('p',{class:'mf-status muted',role:'status'});

 const create=el('li',{class:'mf-item'},action({class:'mf-card mf-new',href:editor?null:'/finca?nueva=1','data-action':'crear'},
  [el('span',{class:'mf-plus','aria-hidden':'true',text:'+'}),el('strong',{text:'Crear finca nueva'}),el('small',{class:'muted',text:'Medidas, forma del terreno y riego en 3 pasos.'})],()=>opciones.onCreate?.()));

 const farmItems=data.fincas.map(f=>{
  const url='/finca?finca='+encodeURIComponent(f.id);
  const box=scene(f);
  const card=action({class:'mf-card','data-farm-id':f.id,href:editor?null:url+'&vista=diseno','aria-label':'Abrir '+f.nombre+' en «Diseñar el riego»'},
   [box,el('span',{class:'mf-state '+f.estado,text:f.estado_texto}),el('strong',{class:'mf-name',text:f.nombre}),el('small',{text:details(f)}),el('small',{class:'muted',text:crops(f)}),
    f.actualizado&&Number.isFinite(new Date(f.actualizado).getTime())?el('small',{class:'muted',text:'Editada el '+date.format(new Date(f.actualizado))}):null],()=>opciones.onOpen?.(f.id));
  const li=el('li',{class:'mf-item farm-card','data-name':key(f.nombre),'data-time':f.actualizado||''},card);
  const extra=el('div',{class:'mf-secondary-row'});
  if(!editor)extra.append(el('a',{class:'mf-secondary',href:url,text:'Editar alturas'}));
  extra.append(el('button',{type:'button',class:'mf-secondary mf-delete','aria-label':'Eliminar '+f.nombre,onclick:async e=>{e.stopPropagation();const ok=opciones.onDelete?await opciones.onDelete(f.id,f.nombre):await removeFarm(f);if(ok)render(host,opciones)}},'Eliminar'));
  li.append(extra);
  li._box=box;return li;
 });
 function fill(){
  const q=key(search.value.trim());
  const items=farmItems.filter(li=>li.dataset.name.includes(q));
  if(order.value==='nombre')items.sort((a,b)=>a.dataset.name.localeCompare(b.dataset.name,'es'));
  list.replaceChildren(create,...items);
  status.textContent=q&&!items.length?'No hay fincas con ese nombre.':'';
 }
 search.addEventListener('input',fill);order.addEventListener('change',fill);fill();

 const examples=el('ul',{class:'mf-grid mf-examples','aria-label':'Fincas de ejemplo'});
 for(const x of data.ejemplos){
  const box=scene(x);
  const href=x.id==='ejemplo'?'/finca?ejemplo=1':'/finca?plantilla='+encodeURIComponent(x.id);
  const li=el('li',{class:'mf-item'},action({class:'mf-card','data-example-id':x.id,href:editor?null:href,'aria-label':'Abrir una copia de '+x.nombre},
   [box,el('span',{class:'mf-state ejemplo',text:'Ejemplo'}),el('strong',{class:'mf-name',text:x.nombre}),el('small',{text:x.descripcion}),el('small',{class:'muted',text:crops(x)})],()=>opciones.onExample?.(x.id)));
  li._box=box;examples.append(li);
 }
 host.replaceChildren(el('section',{class:'mf-gallery','aria-label':'Mis fincas'},head,list,status,
  el('div',{class:'mf-head mf-sub'},el('div',{},el('h3',{text:'Ejemplos para empezar'}),el('p',{class:'muted small',text:'Se abre una copia: el ejemplo original no cambia.'}))),examples));
 for(const li of [...farmItems,...examples.children])li._box?._attach?.();
 return data;
}
window.FincaGaleria={render};
})();
