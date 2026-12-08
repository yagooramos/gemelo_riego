/* Geometría de la cuadrícula métrica. Los índices avanzan por filas desde (0, 0). */
((root)=>{
'use strict';
const marco={local_m:true}, models=new WeakMap();
function layout(largo,ancho,bloque){
 if(![largo,ancho,bloque].every(Number.isFinite)||largo<1||ancho<1||bloque<.5||Math.max(largo,ancho,bloque)>5000)throw Error('Introduce lados de 1 a 5.000 m y un bloque de 0,5 a 5.000 m.');
 const cols=Math.ceil(largo/bloque-1e-10),rows=Math.ceil(ancho/bloque-1e-10);
 if(cols*rows>1600)throw Error('Usa un bloque más grande. El máximo es de 1.600 bloques.');
 return {cols,rows};
}
function grid(t){return layout(t.largo_m,t.ancho_m,t.bloque_m)}
function flat(largo_m,ancho_m,bloque_m){
 const {cols,rows}=layout(largo_m,ancho_m,bloque_m);
 return {largo_m,ancho_m,bloque_m,cotas_m:Array(cols*rows).fill(0)};
}
function bounds(t){return [[0,0],[t.largo_m,0],[t.largo_m,t.ancho_m],[0,t.ancho_m]]}
function index(t,x,y,g=grid(t)){
 if(!Number.isFinite(x)||!Number.isFinite(y)||x<0||y<0||x>t.largo_m||y>t.ancho_m)return null;
 return Math.min(g.rows-1,Math.floor(y/t.bloque_m+1e-10))*g.cols+Math.min(g.cols-1,Math.floor(x/t.bloque_m+1e-10));
}
function cota(t,x,y){const i=index(t,x,y);return i===null?null:t.cotas_m[i]}
function blocks(t,g=grid(t)){
 return t.cotas_m.map((z,i)=>{
  const col=i%g.cols,row=Math.floor(i/g.cols),x0=col*t.bloque_m,y0=row*t.bloque_m;
  return {i,col,row,z,x0,y0,x1:Math.min(t.largo_m,x0+t.bloque_m),y1:Math.min(t.ancho_m,y0+t.bloque_m)};
 });
}
function resize(t,size,largo=t.largo_m,ancho=t.ancho_m){
 const next=flat(largo,ancho,size), previous=grid(t);
 next.cotas_m=blocks(next).map(b=>{
  if(size===t.bloque_m){
   return b.col<previous.cols&&b.row<previous.rows?t.cotas_m[b.row*previous.cols+b.col]:0;
  }
  return cota(t,(b.x0+b.x1)/2,(b.y0+b.y1)/2)??0;
 });
 return next;
}
// Bloque automático: un valor redondo que deja unos 8–12 bloques en el lado largo (máximo 1.600 en total).
function bloqueAuto(largo,ancho){
 const long=Math.max(largo,ancho);
 for(const b of [1,2,5,10,20,25,50,100,200,500,1000,5000])if(long/b<=12+1e-9&&Math.ceil(largo/b-1e-10)*Math.ceil(ancho/b-1e-10)<=1600)return b;
 return 5000;
}
// Formas rápidas del terreno: llano, pendiente uniforme o bancales. Lo más bajo queda a 0 m.
// «sube» es la dirección en la vista en planta: arriba, abajo, izquierda o derecha.
function forma(t,o={}){
 const g=grid(t),tipo=o.forma||'llano';
 if(tipo==='llano')return t.cotas_m.map(()=>0);
 const horizontal=o.sube==='derecha'||o.sube==='izquierda',n=horizontal?g.cols:g.rows;
 const pos=i=>{const k=horizontal?i%g.cols:Math.floor(i/g.cols);return o.sube==='derecha'||o.sube==='abajo'?k:n-1-k};
 const round=v=>Math.round(v*100)/100;
 if(tipo==='pendiente'){const d=Number(o.desnivel)||0;return t.cotas_m.map((_,i)=>n>1?round(d*pos(i)/(n-1)):0)}
 const steps=Math.max(1,Math.min(n,Math.round(Number(o.bancales)||1))),h=Number(o.escalon)||0;
 return t.cotas_m.map((_,i)=>round(Math.min(steps-1,Math.floor(pos(i)*steps/n))*h));
}
function color(z,lo,hi){
 const h=hi===lo?.35:(z-lo)/(hi-lo);
 return 'hsl('+(172-140*h)+' 32% '+(35+27*h)+'%)';
}
function model(t){
 if(!models.has(t))models.set(t,{marco,terreno_local:t,limite_entrada:bounds(t),
  limites_m:[0,0,t.largo_m,t.ancho_m],cota_base_m:Math.min(...t.cotas_m),cota_min_m:Math.min(...t.cotas_m),
  cota_max_m:Math.max(...t.cotas_m),paso_m:t.bloque_m,estado:'estimado',fuente:'Cotas de bloques',proveedor:'manual_local'});
 return models.get(t);
}
const api={grid,flat,bounds,index,cota,blocks,resize,color,model,bloqueAuto,forma};
if(typeof module==='object'&&module.exports)module.exports=api;else root.TerrenoLocal=api;
})(typeof window==='object'?window:globalThis);
