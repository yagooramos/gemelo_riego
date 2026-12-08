/* Maquetas 3D en miniatura para «Mis fincas».
   - Un único WebGLRenderer, fuera del documento, pinta todas las tarjetas por turnos y copia
     cada imagen a su <canvas> 2D. Así no se agota el límite de contextos WebGL del navegador.
   - Solo se dibujan las tarjetas visibles; todo se para con la pestaña oculta. Si se pide
     reducir el movimiento, la maqueta queda quieta y solo gira al pasar el ratón.
   - La escena es ligera: terreno por bloques con sus cotas, cultivos con plantas simplificadas,
     depósito, bomba y tuberías. Reutiliza las texturas procedurales de visor_entorno.js. */
(()=>{
'use strict';
const T=window.THREE3D,ENV=window.FincaEntorno;
const CROPS={
 hortaliza:{soil:'#c9a47c',leaf:'#6cbf4a',rows:.9,plants:.5},
 cereal:{soil:'#d2b98e',leaf:'#c9b65a',rows:.5,plants:.5},
 frutal:{soil:'#c8ad84',leaf:'#4f9a45',rows:5,plants:4},
 vinedo:{soil:'#cba888',leaf:'#79a84a',rows:2.5,plants:1.2},
 barbecho:{soil:'#d6c09a',leaf:'#8d9563',rows:0,plants:0}
};
const MAX_PLANTS=170,FPS=30,BASE=-.55;
const reduce=matchMedia('(prefers-reduced-motion: reduce)');
const cards=new Map();
let renderer=null,failed=false,raf=0,lastTick=0,lastDraw=0,size=[0,0],frames=0;

function supported(){
 if(!T||!ENV||failed)return false;
 try{const c=document.createElement('canvas');return !!(c.getContext('webgl2')||c.getContext('webgl'))}catch{return false}
}
function getRenderer(){
 if(renderer||failed)return renderer;
 try{
  renderer=new T.WebGLRenderer({antialias:true,alpha:true,powerPreference:'low-power'});
  renderer.setPixelRatio(1);renderer.outputColorSpace=T.SRGBColorSpace;
  renderer.toneMapping=T.ACESFilmicToneMapping;renderer.toneMappingExposure=1.08;
  renderer.shadowMap.enabled=true;renderer.shadowMap.type=T.PCFSoftShadowMap;
  // Las luces y el terreno no se mueven: cada sombra se calcula una vez por maqueta.
  renderer.shadowMap.autoUpdate=false;
  renderer.domElement.addEventListener('webglcontextlost',e=>{e.preventDefault();for(const c of cards.values())fallback(c)});
 }catch{failed=true;renderer=null}
 return renderer;
}
function fallback(c){c.failed=true;c.canvas.closest('.mf-scene')?.classList.add('no3d')}

/* ---------- Geometría ---------- */
function grid(t){
 if(!t||!(t.largo_m>0)||!(t.ancho_m>0)||!(t.bloque_m>0))return null;
 const cols=Math.ceil(t.largo_m/t.bloque_m-1e-10),rows=Math.ceil(t.ancho_m/t.bloque_m-1e-10),z=t.cotas_m||[];
 const at=(c,r)=>Number.isFinite(z[r*cols+c])?z[r*cols+c]:0;
 return {...t,cols,rows,at,
  height(x,y){return at(Math.min(cols-1,Math.max(0,Math.floor(x/t.bloque_m+1e-10))),Math.min(rows-1,Math.max(0,Math.floor(y/t.bloque_m+1e-10))))}};
}
function buffer(){return {pos:[],nor:[],uv:[],idx:[]}}
function quad(b,pts,n,uvs){
 const i=b.pos.length/3;
 for(let k=0;k<4;k++){b.pos.push(...pts[k]);b.nor.push(...n);b.uv.push(...uvs[k])}
 b.idx.push(i,i+1,i+2,i,i+2,i+3);
}
function mesh(b,material){
 const g=new T.BufferGeometry();
 g.setAttribute('position',new T.Float32BufferAttribute(b.pos,3));g.setAttribute('normal',new T.Float32BufferAttribute(b.nor,3));
 g.setAttribute('uv',new T.Float32BufferAttribute(b.uv,2));g.setIndex(b.idx);
 const m=new T.Mesh(g,material);m.castShadow=m.receiveShadow=true;return m;
}
/* Recorte de un polígono convexo o simple por un rectángulo (Sutherland–Hodgman). */
function clip(poly,x0,y0,x1,y1){
 const edges=[[p=>p[0]>=x0,(a,b)=>cut(a,b,0,x0)],[p=>p[0]<=x1,(a,b)=>cut(a,b,0,x1)],[p=>p[1]>=y0,(a,b)=>cut(a,b,1,y0)],[p=>p[1]<=y1,(a,b)=>cut(a,b,1,y1)]];
 function cut(a,b,axis,v){const t=(v-a[axis])/(b[axis]-a[axis]);return [a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t]}
 let out=poly;
 for(const [inside,inter] of edges){
  const input=out;out=[];
  for(let i=0;i<input.length;i++){
   const a=input[(i+input.length-1)%input.length],b=input[i];
   if(inside(b)){if(!inside(a))out.push(inter(a,b));out.push(b)}else if(inside(a))out.push(inter(a,b));
  }
  if(!out.length)break;
 }
 return out;
}
function inPolygon(x,y,poly){
 let inside=false;
 for(let i=0,j=poly.length-1;i<poly.length;j=i++){const [xi,yi]=poly[i],[xj,yj]=poly[j];if((yi>y)!==(yj>y)&&x<(xj-xi)*(y-yi)/(yj-yi)+xi)inside=!inside}
 return inside;
}
function signed(poly){let s=0;for(let i=0;i<poly.length;i++){const a=poly[i],b=poly[(i+1)%poly.length];s+=a[0]*b[1]-b[0]*a[1]}return s/2}
function area(poly){return Math.abs(signed(poly))}

/* ---------- Escena ---------- */
function build(model,seed){
 const t=grid(model.terreno);if(!t)throw Error('Finca sin terreno');
 const L=t.largo_m,W=t.ancho_m,S=10/Math.max(L,W);
 const zs=t.cotas_m?.length?t.cotas_m.filter(Number.isFinite):[0],zmin=Math.min(...zs),zmax=Math.max(...zs),rel=zmax-zmin;
 // Relieve exagerado hasta ×3, sin superar 2,2 unidades de altura total.
 const ez=Math.min(3*S,rel>0?2.2/rel:3*S),H=(x,y)=>(t.height(x,y)-zmin)*ez;
 const scene=new T.Scene(),group=new T.Group();scene.add(group);
 const rnd=ENV.random(seed);

 /* Terreno: tapas de césped por bloque, muros de piedra entre bancales y laterales de tierra. */
 const top=buffer(),walls=buffer(),skirt=buffer();
 for(let r=0;r<t.rows;r++)for(let c=0;c<t.cols;c++){
  const x0=c*t.bloque_m,x1=Math.min(L,x0+t.bloque_m),y0=r*t.bloque_m,y1=Math.min(W,y0+t.bloque_m),h=(t.at(c,r)-zmin)*ez;
  const X0=x0*S,X1=x1*S,Y0=y0*S,Y1=y1*S;
  quad(top,[[X0,h,Y0],[X0,h,Y1],[X1,h,Y1],[X1,h,Y0]],[0,1,0],[[x0/6,y0/6],[x0/6,y1/6],[x1/6,y1/6],[x1/6,y0/6]]);
  const sides=[[c>0,c-1,r,[[X0,Y1],[X0,Y0]],[-1,0,0],y1-y0],[c<t.cols-1,c+1,r,[[X1,Y0],[X1,Y1]],[1,0,0],y1-y0],
               [r>0,c,r-1,[[X0,Y0],[X1,Y0]],[0,0,-1],x1-x0],[r<t.rows-1,c,r+1,[[X1,Y1],[X0,Y1]],[0,0,1],x1-x0]];
  for(const [inner,nc,nr,[[ax,ay],[bx,by]],n,len] of sides){
   const low=inner?(t.at(nc,nr)-zmin)*ez:BASE;if(low>=h-1e-6)continue;
   const v0=low/S/3,v1=h/S/3;
   quad(inner?walls:skirt,[[ax,low,ay],[bx,low,by],[bx,h,by],[ax,h,ay]],n,[[0,v0],[len/3,v0],[len/3,v1],[0,v1]]);
  }
 }
 const grassTint=new T.Color().setHSL(.2+rnd()*.04,.42,.92,T.SRGBColorSpace);
 group.add(mesh(top,ENV.std({map:ENV.tiled('grass',1,1),color:grassTint,side:T.DoubleSide})));
 if(walls.idx.length)group.add(mesh(walls,ENV.std({map:ENV.tiled('stone',1,1),color:'#d8d2c4',side:T.DoubleSide})));
 group.add(mesh(skirt,ENV.std({map:ENV.tiled('dirt',1,1),color:'#f0c896',emissive:'#3a2414',side:T.DoubleSide})));
 const bottom=new T.Mesh(new T.PlaneGeometry(L*S,W*S),ENV.std({color:'#6b5038'}));bottom.rotation.x=Math.PI/2;bottom.position.set(L*S/2,BASE,W*S/2);group.add(bottom);

 /* Cultivos: tierra labrada recortada por bloque y plantas instanciadas. */
 const nodes=model.nodos||[];
 for(const n of nodes.filter(n=>n.tipo==='zona'&&n.poligono?.length>=3)){
  const crop=CROPS[n.cultivo]||CROPS.hortaliza,poly=n.poligono,a=(n.orientacion_grados||0)*Math.PI/180,ca=Math.cos(a),sa=Math.sin(a);
  const soil=buffer();
  for(let r=0;r<t.rows;r++)for(let c=0;c<t.cols;c++){
   const x0=c*t.bloque_m,y0=r*t.bloque_m,piece=clip(poly,x0,y0,Math.min(L,x0+t.bloque_m),Math.min(W,y0+t.bloque_m));
   if(piece.length<3)continue;
   // Mismo sentido de giro que las tapas del terreno, para que la cara visible sea la delantera.
   if(signed(piece)>0)piece.reverse();
   const h=(t.at(c,r)-zmin)*ez+.012,i0=soil.pos.length/3;
   for(const [x,y] of piece){soil.pos.push(x*S,h,y*S);soil.nor.push(0,1,0);soil.uv.push((x*ca+y*sa)/2.5,(-x*sa+y*ca)/2.5)}
   for(let k=1;k<piece.length-1;k++)soil.idx.push(i0,i0+k,i0+k+1);
  }
  if(soil.idx.length){const m=mesh(soil,ENV.std({map:ENV.tiled('furrows',1,1),color:crop.soil,side:T.DoubleSide}));m.castShadow=false;group.add(m)}
  if(!crop.rows)continue;
  plants(group,n,crop,poly,{S,H,ca,sa,rnd});
 }

 /* Tuberías: polietileno negro sobre el terreno. */
 for(const p of model.tuberias||[]){
  const pts=[];const c=p.coordenadas||[];
  for(let i=0;i<c.length;i++){
   if(i){const [ax,ay]=c[i-1],[bx,by]=c[i],steps=Math.max(1,Math.ceil(Math.hypot(bx-ax,by-ay)/(t.bloque_m/3)));
    for(let k=1;k<=steps;k++){const x=ax+(bx-ax)*k/steps,y=ay+(by-ay)*k/steps;pts.push(new T.Vector3(x*S,H(x,y)+.035,y*S))}}
   else pts.push(new T.Vector3(c[0][0]*S,H(c[0][0],c[0][1])+.035,c[0][1]*S));
  }
  if(pts.length>1)group.add(new T.Line(new T.BufferGeometry().setFromPoints(pts),new T.LineBasicMaterial({color:'#151515'})));
 }

 /* Equipos a escala exagerada para que se distingan en la tarjeta. */
 const k=Math.min(4,Math.max(1.2,Math.max(L,W)/35));
 for(const n of nodes){
  if(!['deposito','bomba','union'].includes(n.tipo)||!n.coordenadas)continue;
  const g=new T.Group(),[x,y]=n.coordenadas;
  if(n.tipo==='deposito')ENV.tank(g,1.4,2,1);else if(n.tipo==='bomba')ENV.pump(g,1);else ENV.union(g,1);
  if(n.tipo==='deposito'){const water=new T.Mesh(new T.CylinderGeometry(1.36,1.36,.04,32),ENV.waterMaterial());water.position.y=1.9;g.add(water)}
  g.scale.setScalar(S*k);g.position.set(x*S,H(x,y),y*S);g.traverse(o=>{if(o.isMesh)o.castShadow=true});group.add(g);
 }

 /* Luz de mañana: cielo y suelo, y un sol con sombras suaves. */
 const cx=L*S/2,cz=W*S/2;
 scene.add(new T.HemisphereLight('#eef6ff','#6b5a40',1.35));
 const sun=new T.DirectionalLight('#fff1dc',2.2);sun.position.set(cx-7,11,cz-5);sun.target.position.set(cx,0,cz);
 sun.castShadow=true;sun.shadow.mapSize.set(1024,1024);sun.shadow.bias=-.0006;sun.shadow.normalBias=.02;
 Object.assign(sun.shadow.camera,{left:-8,right:8,top:8,bottom:-8,near:1,far:40});
 scene.add(sun,sun.target);
 const radius=.5*Math.hypot(L*S,W*S);
 return {scene,center:new T.Vector3(cx,(rel*ez)/3,cz),radius};
}
function plants(group,n,crop,poly,{S,H,ca,sa,rnd}){
 const zoneArea=area(poly);
 let rs=n.separacion_filas_m||crop.rows,ps=n.separacion_plantas_m||crop.plants;
 const count=zoneArea/(rs*ps);if(count>MAX_PLANTS){const f=Math.sqrt(count/MAX_PLANTS);rs*=f;ps*=f}
 // Rejilla en el sistema girado de las filas.
 const proj=poly.map(([x,y])=>[x*ca+y*sa,-x*sa+y*ca]);
 const u0=Math.min(...proj.map(p=>p[0])),u1=Math.max(...proj.map(p=>p[0])),v0=Math.min(...proj.map(p=>p[1])),v1=Math.max(...proj.map(p=>p[1]));
 const spots=[];
 for(let v=v0+rs/2;v<v1;v+=rs)for(let u=u0+ps/2;u<u1;u+=ps){
  const x=u*ca-v*sa,y=u*sa+v*ca;if(inPolygon(x,y,poly))spots.push([x,y]);
 }
 if(!spots.length)return;
 const m=Math.min(rs,ps),leaf=new T.Color(crop.leaf),tmp=new T.Object3D(),col=new T.Color();
 const style=n.cultivo in CROPS?n.cultivo:'hortaliza';
 let geo,height=0,scale=[1,1,1],yaw=0;
 if(style==='frutal'){geo=new T.SphereGeometry(.42*m,10,8);height=.42*ps;scale=[1,.85,1]}
 else if(style==='vinedo'){geo=new T.BoxGeometry(ps*.96,.42*rs,.24*rs);height=.21*rs;yaw=-Math.atan2(sa,ca)}
 else if(style==='cereal'){geo=new T.ConeGeometry(.38*m,1.1*m,5);height=.55*m}
 else{geo=new T.SphereGeometry(.4*m,8,6);height=.12*m;scale=[1,.62,1]}
 const crown=new T.InstancedMesh(geo,new T.MeshLambertMaterial({color:'#ffffff'}),spots.length);crown.castShadow=true;
 let trunk=null;
 if(style==='frutal'){trunk=new T.InstancedMesh(new T.CylinderGeometry(.05*ps,.07*ps,.45*ps,6),new T.MeshLambertMaterial({color:'#5b412b'}),spots.length);trunk.castShadow=true}
 spots.forEach(([x,y],i)=>{
  const h=H(x,y)+.012,j=.9+rnd()*.22,X=x*S,Y=y*S;
  tmp.position.set(X,h+height*S*j,Y);tmp.rotation.set(0,yaw||rnd()*Math.PI*2,0);tmp.scale.set(scale[0]*S*j,scale[1]*S*j,scale[2]*S*j);tmp.updateMatrix();crown.setMatrixAt(i,tmp.matrix);
  col.copy(leaf).offsetHSL((rnd()-.5)*.04,(rnd()-.5)*.1,(rnd()-.5)*.1);crown.setColorAt(i,col);
  if(trunk){tmp.position.set(X,h+.225*ps*S,Y);tmp.rotation.set(0,0,0);tmp.scale.setScalar(S);tmp.updateMatrix();trunk.setMatrixAt(i,tmp.matrix)}
 });
 group.add(crown);if(trunk)group.add(trunk);
}
function dispose(c){
 c.scene?.traverse(o=>{
  o.geometry?.dispose();
  for(const m of [o.material].flat().filter(Boolean)){if(m.map?.userData?.disposable)m.map.dispose();m.dispose()}
  if(o.isLight&&o.shadow?.map)o.shadow.map.dispose();
 });
 c.scene=null;
}

/* ---------- Bucle de dibujo ---------- */
function schedule(){if(!raf&&!document.hidden)raf=requestAnimationFrame(tick)}
function draw(c,r){
 const w=c.canvas.clientWidth,h=c.canvas.clientHeight;if(!w||!h)return;
 const dpr=Math.min(2,window.devicePixelRatio||1),W=Math.round(w*dpr),Hh=Math.round(h*dpr);
 if(!c.scene){
  try{Object.assign(c,build(c.model,c.seed));c.camera=new T.PerspectiveCamera(30,1,.05,200);c.shadow=false}
  catch(error){console.warn('Miniatura sin 3D:',error.message);fallback(c);return}
 }
 if(c.canvas.width!==W||c.canvas.height!==Hh){c.canvas.width=W;c.canvas.height=Hh}
 if(size[0]!==W||size[1]!==Hh){r.setSize(W,Hh,false);size=[W,Hh]}
 const aspect=W/Hh,fov=30*Math.PI/180,fit=c.radius/Math.sin(fov/2)*(aspect<1.25?1.25/aspect:1)*.88,e=.6;
 c.camera.aspect=aspect;c.camera.updateProjectionMatrix();
 c.camera.position.set(c.center.x+fit*Math.cos(e)*Math.cos(c.angle),c.center.y+fit*Math.sin(e),c.center.z+fit*Math.cos(e)*Math.sin(c.angle));
 c.camera.lookAt(c.center);
 if(!c.shadow){r.shadowMap.needsUpdate=true;c.shadow=true}
 r.render(c.scene,c.camera);
 c.ctx.clearRect(0,0,W,Hh);c.ctx.drawImage(r.domElement,0,0);
 c.frames++;frames++;c.canvas.closest('.mf-scene')?.classList.add('ready');
}
function tick(now){
 raf=0;const dt=Math.min(.1,(now-(lastTick||now))/1000);lastTick=now;
 const visible=[...cards.values()].filter(c=>c.visible&&!c.failed);
 if(!visible.length||document.hidden){lastTick=0;return}
 const r=getRenderer();if(!r){for(const c of cards.values())fallback(c);return}
 const still=reduce.matches,due=now-lastDraw>=1000/FPS-2;
 let again=false;
 for(const c of visible){
  const moving=!still||c.hover;
  if(moving){c.angle+=dt*(c.hover?.9:.22);again=true}
  if(due&&(moving||c.dirty)){draw(c,r);c.dirty=false}
  else if(c.dirty)again=true;
 }
 if(due)lastDraw=now;
 if(again)schedule();
}
const io='IntersectionObserver' in window?new IntersectionObserver(entries=>{
 for(const e of entries){const c=cards.get(e.target);if(c){c.visible=e.isIntersecting;if(c.visible)c.dirty=true}}
 schedule();
},{rootMargin:'120px'}):null;
document.addEventListener('visibilitychange',()=>{lastTick=0;schedule()});
reduce.addEventListener?.('change',schedule);

/* ---------- API ---------- */
function attach(canvas,model,{seed=1}={}){
 detach(canvas);
 const c={canvas,ctx:canvas.getContext('2d'),model,seed,angle:.7+((seed*2654435761)>>>0)%628/100,visible:!io,dirty:true,hover:false,frames:0};
 const card=canvas.closest('.mf-card')||canvas;
 c.enter=()=>{c.hover=true;schedule()};c.leave=()=>{c.hover=false;schedule()};
 card.addEventListener('pointerenter',c.enter);card.addEventListener('pointerleave',c.leave);
 card.addEventListener('focus',c.enter);card.addEventListener('blur',c.leave);
 c.card=card;cards.set(canvas,c);io?.observe(canvas);schedule();
 return c;
}
function detach(canvas){
 const c=cards.get(canvas);if(!c)return;
 io?.unobserve(canvas);for(const [ev,fn] of [['pointerenter',c.enter],['pointerleave',c.leave],['focus',c.enter],['blur',c.leave]])c.card.removeEventListener(ev,fn);
 dispose(c);cards.delete(canvas);
}
function detachAll(root=document){for(const canvas of [...cards.keys()])if(root.contains(canvas))detach(canvas)}
function info(){return {tarjetas:cards.size,visibles:[...cards.values()].filter(c=>c.visible).length,dibujadas:[...cards.values()].filter(c=>c.frames>0).length,fotogramas:frames,webgl:!!renderer}}
window.FincaMiniaturas={supported,attach,detach,detachAll,info};
})();
