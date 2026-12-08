/* Reglas compartidas por la interfaz, sin acceso al DOM. */
((root,factory)=>{const config=typeof module==='object'&&module.exports?require('./configuracion_riego.json'):root.RiegoConfig;const api=factory(config);if(typeof module==='object'&&module.exports)module.exports=api;else root.FincaCore=api})(typeof window==='object'?window:globalThis,config=>{
'use strict';
if(!config)throw Error('Falta la configuración del servicio. Reinicia Iniciar_Gemelo.cmd y recarga.');
const LIMITES=config.limites;
const pick=(obj,keys)=>Object.fromEntries(keys.map(k=>[k,obj[k]??null]));
function hydraulicKey(p){
 const nodes=p.nodos.map(n=>({...pick(n,['id','tipo','coordenadas','cota_m','offset_m','datum']),...(n.tipo==='zona'?{activa:n.activa!==false,caudal_m3h:n.caudal_m3h??config.zona_defecto?.caudal_m3h??1,presion_bar:n.presion_bar??config.zona_defecto?.presion_bar??2,presion_max_bar:n.presion_max_bar??config.zona_defecto?.presion_max_bar??6}:{})}));
 const pipes=p.tuberias.map(t=>pick(t,['id','desde','hasta','coordenadas','diametro_mm','rugosidad_mm','perdidas_k','longitud_manual_m']));
 return JSON.stringify([p.terreno||null,nodes,pipes,p.escenario,p.bomba_seleccionada||config.bomba_defecto||'demo_150',p.bomba_personalizada||null]);
}
function checks(p,pumpAvailable=true){
 const pumps=p.nodos.filter(n=>n.tipo==='bomba'),tanks=p.nodos.filter(n=>n.tipo==='deposito'),zones=p.nodos.filter(n=>n.tipo==='zona'&&n.activa!==false),items=[];
 const add=(ok,text,target=null)=>items.push({ok:!!ok,text,target});
 add(p.limite.length>=3,p.terreno?'Cuadrícula de la finca definida':'Contorno de finca definido');add(tanks.length===1,'Un depósito',tanks[0]?.id);add(pumps.length===1,'Una bomba',pumps[0]?.id);add(zones.length>0,'Al menos una zona activa');
 const graph=new Map(p.nodos.filter(n=>n.tipo!=='deposito').map(n=>[n.id,[]]));
 for(const t of p.tuberias){graph.get(t.desde)?.push(t.hasta);graph.get(t.hasta)?.push(t.desde)}
 const seen=new Set(),todo=pumps.length?[pumps[0].id]:[];while(todo.length){const id=todo.pop();if(seen.has(id))continue;seen.add(id);todo.push(...(graph.get(id)||[]))}
 // En la finca local las alturas salen siempre de los bloques: no hace falta listarlas.
 const local=!!p.terreno;
 for(const n of p.nodos){if(!local)add(Number.isFinite(n.cota_m),'Altura del terreno de '+(n.nombre||n.id),n.id);if(n.tipo!=='deposito')add(seen.has(n.id),'Conexión de '+(n.nombre||n.id),n.id)}
 for(const z of zones){const D=config.zona_defecto||{caudal_m3h:1,presion_bar:2,presion_max_bar:6},q=z.caudal_m3h===undefined?D.caudal_m3h:z.caudal_m3h,nominal=z.presion_bar===undefined?D.presion_bar:z.presion_bar,maximum=z.presion_max_bar===undefined?D.presion_max_bar:z.presion_max_bar;add([q,nominal,maximum].every(Number.isFinite)&&q>0&&q<=500&&nominal>=.1&&nominal<=20&&maximum>=nominal&&maximum<=30,'Caudal y rango de presión de '+(z.nombre||z.id),z.id)}
 const datums=new Set(p.nodos.map(n=>n.datum));if(!local)add(datums.size===1&&![undefined,null,'','sin_definir'].some(d=>datums.has(d)),'Alturas con una referencia común');
 const s=p.escenario||{},number=(key,min,max=Infinity)=>Number.isFinite(s[key])&&s[key]>=min&&s[key]<=max;
 add(number('capacidad_m3',.01,100000)&&number('agua_m3',0,s.capacidad_m3)&&number('reserva_m3',0,s.capacidad_m3)&&s.agua_m3>s.reserva_m3,'Agua inicial por encima de la reserva y dentro de la capacidad',tanks[0]?.id);
 add(number('minutos',1,LIMITES.minutos)&&number('presupuesto_m3',.000001,100000),'Duración y agua máxima del riego válidas');add(pumpAvailable,'Curva de bomba disponible');
 return items;
}
/* Caudal inicial de una zona dibujada (m³/h): su superficie × la lámina de goteo del asistente, entre sus límites. */
function caudalSugerido(area){
 const a=config.asistente||{lamina_mm_h:4,caudal_min_m3h:.2,caudal_max_m3h:2.5};
 return Math.round(Math.min(Math.max(area*a.lamina_mm_h/1000,a.caudal_min_m3h),a.caudal_max_m3h)*100)/100;
}
function areaLocal(poly){let s=0;for(let i=0;i<poly.length;i++){const a=poly[i],b=poly[(i+1)%poly.length];s+=a[0]*b[1]-b[0]*a[1]}return Math.abs(s)/2}
function envelope(project,dirty,inspector=null){return {version:2,guardado_utc:new Date().toISOString(),dirty,project,inspector}}
function decodeDraft(text){const d=JSON.parse(text),p=d.version===2?d.project:d;if(!p||!Array.isArray(p.nodos)||!Array.isArray(p.tuberias)||!Array.isArray(p.limite)||!p.escenario||!p.nombre)throw Error('Borrador no válido');return {project:p,dirty:d.version===2?!!d.dirty:true,inspector:d.inspector||null,fecha:d.guardado_utc||null}}
function storageWrite(storage,key,value){try{storage.setItem(key,JSON.stringify(value));return true}catch{return false}}
function overlaps(a,b){
 const cross=(a,b,c)=>(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
 const inside=(p,poly)=>{let hit=false;for(let i=0,j=poly.length-1;i<poly.length;j=i++){const a=poly[i],b=poly[j];if(Math.abs(cross(a,b,p))<1e-12&&p[0]>=Math.min(a[0],b[0])-1e-12&&p[0]<=Math.max(a[0],b[0])+1e-12&&p[1]>=Math.min(a[1],b[1])-1e-12&&p[1]<=Math.max(a[1],b[1])+1e-12)return false;if((a[1]>p[1])!==(b[1]>p[1])&&p[0]<(b[0]-a[0])*(p[1]-a[1])/(b[1]-a[1])+a[0])hit=!hit}return hit};
 if(a.length<3||b.length<3)return false;
 for(let i=0;i<a.length;i++)for(let j=0;j<b.length;j++){const x=a[i],y=a[(i+1)%a.length],u=b[j],v=b[(j+1)%b.length];if(cross(x,y,u)*cross(x,y,v)<-1e-24&&cross(u,v,x)*cross(u,v,y)<-1e-24)return true}
 const center=p=>p.reduce((s,c)=>[s[0]+c[0]/p.length,s[1]+c[1]/p.length],[0,0]);
 return a.some(p=>inside(p,b))||b.some(p=>inside(p,a))||inside(center(a),b)||inside(center(b),a);
}
/* Humedad relativa 0–1 entre punto de marchitez y capacidad de campo: la misma escala en el 3D, el Gemelo y las estrategias. */
/* Semáforo de presión de una zona calculada, el mismo en el resumen, la leyenda y la maqueta 3D:
   red = fuera de su rango; amber = dentro pero a menos de un 10 % del mínimo o un 8 % del máximo; green = con margen. */
function semaforoPresion(z){
 if(!z||!z.cumple)return 'red';
 const lo=z.requerida_bar??config.zona_defecto?.presion_bar??2,hi=z.max_admitida_bar??config.zona_defecto?.presion_max_bar??6;
 return z.presion_min_bar<lo*1.1||z.presion_max_bar>hi*.92?'amber':'green';
}
function humedadRelativa(h,wp,fc){if(h==null||!Number.isFinite(h)||!(fc>wp))return null;return Math.max(0,Math.min(1,(h-wp)/(fc-wp)))}
return {LIMITES,hydraulicKey,checks,envelope,decodeDraft,storageWrite,overlaps,humedadRelativa,semaforoPresion,caudalSugerido,areaLocal};
});
