/* Coordenadas locales y operaciones de diseño compartidas por la maqueta. */
((root)=>{
'use strict';
const R=6378137,EPS=1e-7;
function frame(poly){const lon=(Math.min(...poly.map(c=>c[0]))+Math.max(...poly.map(c=>c[0])))/2,lat=(Math.min(...poly.map(c=>c[1]))+Math.max(...poly.map(c=>c[1])))/2;return {origen:[lon,lat],escala:Math.cos(lat*Math.PI/180),x0:R*lon*Math.PI/180,y0:R*Math.log(Math.tan(Math.PI/4+lat*Math.PI/360))}}
function local(c,m){if(m.local_m)return [...c];return [(R*c[0]*Math.PI/180-m.x0)*m.escala,-(R*Math.log(Math.tan(Math.PI/4+c[1]*Math.PI/360))-m.y0)*m.escala]}
function geografica(x,z,m){if(m.local_m)return [x,z];return [(m.x0+x/m.escala)/R*180/Math.PI,(2*Math.atan(Math.exp((m.y0-z/m.escala)/R))-Math.PI/2)*180/Math.PI]}
function cross(a,b,c){return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])}
function onEdge(p,a,b){const size=Math.max(1,Math.hypot(b[0]-a[0],b[1]-a[1]));return Math.abs(cross(a,b,p))<EPS*size&&p[0]>=Math.min(a[0],b[0])-EPS&&p[0]<=Math.max(a[0],b[0])+EPS&&p[1]>=Math.min(a[1],b[1])-EPS&&p[1]<=Math.max(a[1],b[1])+EPS}
function contains(p,poly){let inside=false;for(let i=0,j=poly.length-1;i<poly.length;j=i++){
 const a=poly[j],b=poly[i];if(onEdge(p,a,b))return true;
 if((a[1]>p[1])!==(b[1]>p[1])&&p[0]<(b[0]-a[0])*(p[1]-a[1])/(b[1]-a[1])+a[0])inside=!inside;
}return inside}
function area(poly){let a=0;for(let i=0;i<poly.length;i++){const p=poly[i],q=poly[(i+1)%poly.length];a+=p[0]*q[1]-q[0]*p[1]}return Math.abs(a)/2}
function intersects(a,b,c,d){const a1=cross(a,b,c),a2=cross(a,b,d),b1=cross(c,d,a),b2=cross(c,d,b);return a1*a2<0&&b1*b2<0||onEdge(a,c,d)||onEdge(b,c,d)||onEdge(c,a,b)||onEdge(d,a,b)}
function simple(poly){if(poly.length<3||area(poly)<.2)return false;
 for(let i=0;i<poly.length;i++)for(let j=i+1;j<poly.length;j++){
  if(j===i+1||i===0&&j===poly.length-1)continue;
  if(intersects(poly[i],poly[(i+1)%poly.length],poly[j],poly[(j+1)%poly.length]))return false;
 }return true}
function segmentInside(a,b,outer){
 if(!contains(a,outer)||!contains(b,outer))return false;
 const r=[b[0]-a[0],b[1]-a[1]],ts=[0,1];
 for(let i=0;i<outer.length;i++){
  const c=outer[i],d=outer[(i+1)%outer.length],s=[d[0]-c[0],d[1]-c[1]],den=r[0]*s[1]-r[1]*s[0];
  if(Math.abs(den)<EPS)continue;
  const q=[c[0]-a[0],c[1]-a[1]],t=(q[0]*s[1]-q[1]*s[0])/den,u=(q[0]*r[1]-q[1]*r[0])/den;
  if(t>=0&&t<=1&&u>=0&&u<=1)ts.push(t);
 }
 ts.sort((a,b)=>a-b);for(let i=1;i<ts.length;i++){const t=(ts[i-1]+ts[i])/2;if(!contains([a[0]+r[0]*t,a[1]+r[1]*t],outer))return false}return true;
}
function within(poly,outer){return simple(poly)&&poly.every((a,i)=>segmentInside(a,poly[(i+1)%poly.length],outer))}
function height(x,z,m){
 if(m.terreno_local){
  const t=m.terreno_local;
  if(x < -EPS||z < -EPS||x > t.largo_m+EPS||z > t.ancho_m+EPS)return null;
  return root.TerrenoLocal.cota(t,Math.min(t.largo_m,Math.max(0,x)),Math.min(t.ancho_m,Math.max(0,z)))-m.cota_base_m;
 }
 const [x0,z0,x1,z1]=m.limites_m;
 if(x<x0-EPS||z<z0-EPS||x>x1+EPS||z>z1+EPS)return null;
 if(m.estado!=='estimado')return 0;
 const u=Math.max(0,Math.min(m.n-1,(x-x0)/(x1-x0)*(m.n-1))),v=Math.max(0,Math.min(m.n-1,(z-z0)/(z1-z0)*(m.n-1)));
 const i=Math.min(m.n-2,Math.floor(u)),j=Math.min(m.n-2,Math.floor(v)),du=u-i,dv=v-j;
 const h=m.cotas_m,k=j*m.n+i;
 return (h[k]*(1-du)*(1-dv)+h[k+1]*du*(1-dv)+h[k+m.n]*(1-du)*dv+h[k+m.n+1]*du*dv)-m.cota_base_m;
}
/* Relieve suave del terreno por bloques, solo para dibujar (la hidráulica usa la altura del bloque).
   En cada esquina se agrupan los bloques que la rodean por saltos pequeños (≤ 0,35 × bloque) y cada bloque toma la
   media de su grupo: las pendientes quedan continuas y los saltos mayores siguen siendo escalones de bancal.
   Devuelve, por bloque, las alturas de sus esquinas [x0y0, x0y1, x1y0, x1y1] en metros. */
const smoothCache=new WeakMap();
function esquinas(t){
 if(smoothCache.has(t))return smoothCache.get(t);
 const {cols,rows}=root.TerrenoLocal.grid(t),lim=.35*t.bloque_m,H=(c,r)=>c<0||r<0||c>=cols||r>=rows?null:t.cotas_m[r*cols+c];
 const memo=new Map();
 function corner(ci,ri){
  const key=ci*100003+ri;if(memo.has(key))return memo.get(key);
  const hs=[H(ci-1,ri-1),H(ci,ri-1),H(ci-1,ri),H(ci,ri)].filter(v=>v!==null).sort((a,b)=>a-b),groups=[[hs[0]]];
  for(let k=1;k<hs.length;k++){if(hs[k]-hs[k-1]<=lim+EPS)groups.at(-1).push(hs[k]);else groups.push([hs[k]])}
  const value=h=>{const g=groups.find(g=>g.includes(h));return g.reduce((a,b)=>a+b,0)/g.length};memo.set(key,value);return value;
 }
 const out=[];
 for(let r=0;r<rows;r++)for(let c=0;c<cols;c++){const h=t.cotas_m[r*cols+c];out.push([corner(c,r)(h),corner(c,r+1)(h),corner(c+1,r)(h),corner(c+1,r+1)(h)])}
 smoothCache.set(t,out);return out;
}
/* Altura dibujada en (x, z): sigue los dos triángulos de cada bloque (diagonal x0y1–x1y0), como la malla del terreno. */
function alturaVisual(x,z,m){
 if(!m.terreno_local)return height(x,z,m);
 const t=m.terreno_local;
 if(x < -EPS||z < -EPS||x > t.largo_m+EPS||z > t.ancho_m+EPS)return null;
 const {cols,rows}=root.TerrenoLocal.grid(t),b=t.bloque_m;
 x=Math.min(t.largo_m,Math.max(0,x));z=Math.min(t.ancho_m,Math.max(0,z));
 const c=Math.min(cols-1,Math.floor(x/b)),r=Math.min(rows-1,Math.floor(z/b)),x0=c*b,z0=r*b,x1=Math.min(t.largo_m,x0+b),z1=Math.min(t.ancho_m,z0+b);
 const [ha,hb,hc,hd]=esquinas(t)[r*cols+c],u=(x-x0)/(x1-x0||1),v=(z-z0)/(z1-z0||1);
 const h=u+v<=1?ha+u*(hc-ha)+v*(hb-ha):hd+(1-u)*(hb-hd)+(1-v)*(hc-hd);
 return h-m.cota_base_m;
}
function planting(poly,rowSpacing,plantSpacing,angle=0,limit=900){
 const a=angle*Math.PI/180,c=Math.cos(a),s=Math.sin(a),rot=poly.map(p=>[p[0]*c+p[1]*s,-p[0]*s+p[1]*c]);
 const xs=rot.map(p=>p[0]),zs=rot.map(p=>p[1]),xmin=Math.min(...xs),xmax=Math.max(...xs),zmin=Math.min(...zs),zmax=Math.max(...zs);
 const potential=Math.max(1,(xmax-xmin)/plantSpacing+2)*Math.max(1,(zmax-zmin)/rowSpacing+2),stride=Math.max(1,Math.ceil(Math.sqrt(potential/limit)));
 const dx=plantSpacing*stride,dz=rowSpacing*stride,result=[];
 for(let v=Math.ceil(zmin/dz)*dz;v<=zmax;v+=dz)for(let u=Math.ceil(xmin/dx)*dx;u<=xmax;u+=dx){
  const p=[u*c-v*s,u*s+v*c];if(contains(p,poly))result.push(p);if(result.length>=limit)return {points:result,stride};
 }return {points:result,stride};
}
// Formas medidas sobre el plano local: el relieve no cambia sus proporciones.
function rectangle(center,width,depth,angle=0){
 if(![...center,width,depth,angle].every(Number.isFinite)||width<.5||depth<.5)return null;
 const a=angle*Math.PI/180,c=Math.cos(a),s=Math.sin(a);
 return [[-1,-1],[1,-1],[1,1],[-1,1]].map(([u,v])=>[center[0]+u*width*c/2+v*depth*s/2,center[1]-u*width*s/2+v*depth*c/2]);
}
function rectangleFromDrag(start,end,{angle=0,square=false,snap=0}={}){
 const a=angle*Math.PI/180,c=Math.cos(a),s=Math.sin(a),dx=end[0]-start[0],dz=end[1]-start[1];
 let u=dx*c-dz*s,v=dx*s+dz*c;
 if(snap>0){u=Math.round(u/snap)*snap;v=Math.round(v/snap)*snap}
 if(square){const side=Math.max(Math.abs(u),Math.abs(v));u=(u<0?-1:1)*side;v=(v<0?-1:1)*side}
 return rectangle([start[0]+(u*c+v*s)/2,start[1]+(-u*s+v*c)/2],Math.abs(u),Math.abs(v),angle);
}
function rectangleInfo(poly){
 if(poly?.length!==4)return null;
 const [p,q,r,t]=poly,u=[q[0]-p[0],q[1]-p[1]],v=[t[0]-p[0],t[1]-p[1]],width=Math.hypot(...u),depth=Math.hypot(...v);
 if(width<.49||depth<.49||Math.abs(u[0]*v[0]+u[1]*v[1])>width*depth*1e-5||Math.hypot(r[0]-q[0]-v[0],r[1]-q[1]-v[1])>Math.max(width,depth)*1e-5)return null;
 return {center:[(p[0]+r[0])/2,(p[1]+r[1])/2],width,depth,angle:(Math.atan2(-u[1],u[0])*180/Math.PI+360)%360,square:Math.abs(width-depth)<Math.max(width,depth)*1e-5};
}
function resizeRectangle(poly,index,point,square=false,snap=0){
 const info=rectangleInfo(poly);if(!info||index<0||index>3)return null;
 return rectangleFromDrag(poly[(index+2)%4],point,{angle:info.angle,square,snap});
}
const api={frame,local,geografica,contains,area,simple,within,segmentInside,height,esquinas,alturaVisual,planting,rectangle,rectangleFromDrag,rectangleInfo,resizeRectangle};
if(typeof module!=='undefined'&&module.exports)module.exports=api;
root.FincaGeometria=api;
})(globalThis);
