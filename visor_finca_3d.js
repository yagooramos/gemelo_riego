/* Maqueta georreferenciada de la finca. Three.js local, sin servicios 3D de pago. */
(()=>{
'use strict';
const T=window.THREE3D,G=window.FincaGeometria;
/* Semáforo de presión (FincaCore.semaforoPresion): tono del suelo en la vista simple, tinte sobre los surcos y borde. */
const LIGHTS={green:{simple:'#51774b',tint:'#c9e6b5',border:'#6fbf73'},amber:{simple:'#8a7a32',tint:'#f3dc8c',border:'#e0b23a'},red:{simple:'#9d4a39',tint:'#f2a58e',border:'#d9534f'}};
const CROPS={hortaliza:{name:'Hortalizas',soil:'#71573b',leaf:'#579546'},cereal:{name:'Cereal',soil:'#7c6747',leaf:'#c0b75e'},frutal:{name:'Frutales',soil:'#786646',leaf:'#467b48'},vinedo:{name:'Viñedo',soil:'#79634b',leaf:'#6a9149'},barbecho:{name:'Sin plantar',soil:'#8b7655',leaf:'#899264'}};
const fmt=(v,d=1)=>Number(v).toLocaleString('es-ES',{maximumFractionDigits:d});
function create(host,bridge){
 let renderer;
 try{renderer=new T.WebGLRenderer({antialias:true,alpha:false,preserveDrawingBuffer:true})}
 catch(error){throw Error('No se ha podido activar la maqueta 3D en este navegador. El mapa sigue disponible.')}
 renderer.setPixelRatio(Math.min(devicePixelRatio||1,1.5));renderer.outputColorSpace=T.SRGBColorSpace;
 renderer.toneMapping=T.ACESFilmicToneMapping;renderer.toneMappingExposure=1.2;
 renderer.shadowMap.enabled=true;renderer.shadowMap.type=T.PCFSoftShadowMap;renderer.shadowMap.autoUpdate=false;
 const canvas=renderer.domElement;canvas.tabIndex=0;canvas.setAttribute('aria-label','Maqueta editable. Pulsa con el izquierdo para seleccionar, arrastra el fondo con el izquierdo para desplazarte y arrastra con el derecho para girar.');host.append(canvas);
 const labelLayer=document.createElement('div');labelLayer.id='farm3d-labels';labelLayer.className='farm3d-labels';host.append(labelLayer);
 const scene=new T.Scene();scene.background=new T.Color('#132825');
 const ENV=window.FincaEntorno,sky=ENV?ENV.setupScene(scene,renderer):null;
 // Tiempo del gemelo: lluvia sobre la finca y nubes lejanas (no se exportan con la maqueta).
 const rainFx=ENV?ENV.rain():null,cloudFx=ENV?ENV.clouds():null;if(rainFx)scene.add(rainFx.obj);if(cloudFx)scene.add(cloudFx.obj);
 // Alrededores (prado, caminos, arbolado): ambientación que no se exporta con la maqueta.
 const world=new T.Group(),land=new T.Group(),content=new T.Group(),overlays=new T.Group(),surround=new T.Group(),decor=new T.Group();surround.name='Alrededores';decor.name='Hierba';world.add(surround,land,decor,content,overlays);scene.add(world);
 world.name='Maqueta_de_la_finca';
 const camera=new T.PerspectiveCamera(40,1,.1,10000),orbit=new T.OrbitControls(camera,host);
 orbit.enableDamping=true;orbit.dampingFactor=.13;orbit.maxPolarAngle=Math.PI*.43;orbit.screenSpacePanning=false;orbit.panSpeed=.85;orbit.zoomSpeed=.85;
 const mouseActions={rotate:orbit.mouseButtons.LEFT,pan:orbit.mouseButtons.RIGHT};
 orbit.mouseButtons.LEFT=mouseActions.pan;orbit.mouseButtons.RIGHT=mouseActions.rotate;
 // OrbitControls r182: un dedo desplaza y dos combinan zoom y giro.
 orbit.touches.ONE=1;orbit.touches.TWO=3;orbit.listenToKeyEvents(canvas);
 const hemi=ENV?new T.HemisphereLight('#dcecff','#6b5a3e',1.35):new T.HemisphereLight('#e6f5e5','#5d6043',2.5);scene.add(hemi);
 const HEMI={day:new T.Color(hemi.color),night:new T.Color('#2b3b5c'),groundDay:new T.Color(hemi.groundColor),groundNight:new T.Color('#191712')};
 const SUN={warm:new T.Color('#ffb36b'),day:new T.Color('#fff1d6'),moon:new T.Color('#9fb4dc')};
 const sun=new T.DirectionalLight('#fff1d6',ENV?3.2:3);sun.castShadow=true;sun.shadow.mapSize.set(2048,2048);sun.shadow.normalBias=.06;sun.shadow.bias=-.0004;scene.add(sun);scene.add(sun.target);
 let style='realista',zoneSoils=[],gauge=null;
 const ray=new T.Raycaster(),pointer=new T.Vector2();
 let state=null,model=null,terrainMesh=null,active=false,labels=[],nodeGroups=new Map(),pickTargets=[],span=100,relief=0,unit=1;
 let telemetryRow=null;let landKey='',contentKey='',overlayKey='',renderNeeded=true,drag=null,down=null,rotor=null,water=null,waterHeight=1,waterBase=0,historyIndex=0,historyId=null,plantCount=0;
 let cameraInitialized=false;
 // Gemelo vivo: ambiente (sol, nubes, lluvia), plantas por zona, agua en las tuberías y calidad del dibujo.
 let ambient=null,lightInfo={el:35,day:1,dusk:0},zonePlants=new Map(),flowPipes=[],flowActive=false,dripActive=false,tankTarget=null,tankLevel=null,animating=false,wind=[0,0];
 let quality=(()=>{try{const v=localStorage.getItem('riego.calidad3d');if(v==='alta'||v==='ligera')return v}catch{}return matchMedia('(max-width: 767px)').matches?'ligera':'alta'})(),autoQuality=false;const stats={sum:0,n:0};host.dataset.calidad=quality;
 let exag=1,cameraTween=null,shapeGesture=null,shapeFootprint=null,spaceHeld=false;
 const preview=new T.Group();world.add(preview);
 const reducedMotion=matchMedia('(prefers-reduced-motion:reduce)');
 const material=(color,extra={})=>new T.MeshStandardMaterial({color,roughness:.77,...extra});
 function addMesh(geo,mat,parent=content){const mesh=new T.Mesh(geo,mat);mesh.castShadow=true;mesh.receiveShadow=true;parent.add(mesh);return mesh}
 function box(w,h,d,x,y,z,mat,parent){const a=addMesh(new T.BoxGeometry(w,h,d),mat,parent);a.position.set(x,y,z);return a}
 function cylinder(r,h,x,y,z,mat,parent,segments=18){const a=addMesh(new T.CylinderGeometry(r,r,h,segments),mat,parent);a.position.set(x,y,z);return a}
 function clear(group){const geos=new Set(),mats=new Set();group.traverse(o=>{if(o.geometry)geos.add(o.geometry);for(const mat of Array.isArray(o.material)?o.material:[o.material])if(mat)mats.add(mat)});group.clear();geos.forEach(g=>g.dispose());mats.forEach(m=>{for(const t of [m.map,m.normalMap])if(t?.userData?.disposable)t.dispose();m.dispose()})}
 // Altura dibujada: en el terreno por bloques, el relieve suave (G.alturaVisual); la validez sigue usando G.height.
 function y(x,z){return ((model.terreno_local?G.alturaVisual(x,z,model):G.height(x,z,model))??0)*exag}
 function p3(c,offset=0){const [x,z]=G.local(c,model.marco);return new T.Vector3(x,y(x,z)+offset,z)}
 function line(points,color,parent,width=.18){if(points.length<2)return;const curve=new T.CatmullRomCurve3(points,false,'catmullrom',0);return addMesh(new T.TubeGeometry(curve,Math.min(500,Math.max(2,points.length-1)*4),width,6,false),material(color),parent)}
 function label(text,position,id=null){const el=document.createElement(id?'button':'span');el.className='farm3d-label';el.textContent=text;if(id){
  el.type='button';el.dataset.farmNode=id;
  el.addEventListener('pointerdown',event=>{if(event.button===0)event.stopPropagation()});
  el.onclick=e=>{e.stopPropagation();bridge.nodeClick(id)};
 }labelLayer.append(el);labels.push({el,position,baseText:text,id})}
 function buildBlockLand(t){
  const real=!!ENV&&style==='realista',m=model,bottom=-Math.max(1,span*.035),{cols,rows}=window.TerrenoLocal.grid(t);
  const altitude=z=>(z-m.cota_base_m)*exag,rnd=ENV?ENV.random(cols*131+rows*17):Math.random,corners=G.esquinas(t);
  // Malla con vértices compartidos: las pendientes se ven continuas y con sombreado suave; los saltos de bancal
  // (más de 0,35 × bloque) quedan como escalón con su muro de piedra.
  const verts=[],uvs=[],colors=[],index=[],shared=new Map(),walls=[],wallUv=[],edges=[];
  function vertex(x,zv,h){const key=x.toFixed(3)+','+zv.toFixed(3)+','+h.toFixed(4);if(shared.has(key))return shared.get(key);
   const a=altitude(h),ratio=relief?(h-m.cota_base_m)/relief:.35,tone=real?new T.Color().setHSL(.16+rnd()*.03,.18+rnd()*.12,.82+rnd()*.12,T.SRGBColorSpace):new T.Color().setHSL((172-140*ratio)/360,.32,.35+.27*ratio,T.SRGBColorSpace);
   verts.push(x,a,zv);uvs.push(x/6,zv/6);colors.push(tone.r,tone.g,tone.b);shared.set(key,verts.length/3-1);return verts.length/3-1}
  function quadWall(a,b,c,d){for(const v of [a,b,c,b,d,c]){walls.push(...v);wallUv.push((v[0]+v[2])/1.6,v[1]/1.6)}}
  const blocks=window.TerrenoLocal.blocks(t);
  for(const block of blocks){
   const {i,col,row,x0,x1,y0,y1}=block,[ha,hb,hc,hd]=corners[i];
   const a=vertex(x0,y0,ha),b=vertex(x0,y1,hb),c=vertex(x1,y0,hc),d=vertex(x1,y1,hd);index.push(a,b,c,b,d,c);
   // Lados: [extremo 1, extremo 2, alturas propias en ese lado, vecino, alturas del vecino en esas esquinas]
   const sides=[
    [[x0,y0],[x1,y0],[ha,hc],row?i-cols:null,n=>[n[1],n[3]]],
    [[x1,y0],[x1,y1],[hc,hd],col<cols-1?i+1:null,n=>[n[0],n[1]]],
    [[x1,y1],[x0,y1],[hd,hb],row<rows-1?i+cols:null,n=>[n[2],n[0]]],
    [[x0,y1],[x0,y0],[hb,ha],col?i-1:null,n=>[n[3],n[2]]]
   ];
   for(const [[ax,ay],[bx,by],[h1,h2],neighbor,pick] of sides){
    const [l1,l2]=neighbor===null?[null,null]:pick(corners[neighbor]);
    const A1=altitude(h1),A2=altitude(h2),L1=neighbor===null?bottom:Math.min(A1,altitude(l1)),L2=neighbor===null?bottom:Math.min(A2,altitude(l2));
    const step=A1-L1>.005||A2-L2>.005;
    if(step)quadWall([ax,A1,ay],[ax,L1,ay],[bx,A2,by],[bx,L2,by]);
    if(real?step&&neighbor!==null:neighbor===null||altitude(l1)+altitude(l2)<=A1+A2+1e-6)edges.push(ax,A1+.012,ay,bx,A2+.012,by);
   }
  }
  quadWall([0,bottom,0],[t.largo_m,bottom,0],[0,bottom,t.ancho_m],[t.largo_m,bottom,t.ancho_m]);
  const geo=new T.BufferGeometry();
  geo.setAttribute('position',new T.Float32BufferAttribute(verts,3));geo.setAttribute('uv',new T.Float32BufferAttribute(uvs,2));
  geo.setAttribute('color',new T.Float32BufferAttribute(colors,3));geo.setIndex(index);geo.computeVertexNormals();
  terrainMesh=addMesh(geo,new T.MeshStandardMaterial({vertexColors:true,roughness:1,side:T.DoubleSide,map:real?ENV.TEX.grass():null,normalMap:real?ENV.normalOf('grass'):null,normalScale:new T.Vector2(.8,.8)}),land);
  terrainMesh.name='Terreno_escalonado_en_metros';terrainMesh.castShadow=false;
  const wallGeo=new T.BufferGeometry();wallGeo.setAttribute('position',new T.Float32BufferAttribute(walls,3));wallGeo.setAttribute('uv',new T.Float32BufferAttribute(wallUv,2));wallGeo.computeVertexNormals();
  const wallMesh=addMesh(wallGeo,new T.MeshStandardMaterial({color:real?'#e2d8c6':'#796345',roughness:.95,side:T.DoubleSide,map:real?ENV.TEX.stone():null,normalMap:real?ENV.normalOf('stone',3):null}),land);wallMesh.name='Muros_de_bancal';
  const grid=new T.BufferGeometry();grid.setAttribute('position',new T.Float32BufferAttribute(edges,3));
  land.add(new T.LineSegments(grid,new T.LineBasicMaterial({color:real?'#3a3126':'#395647',transparent:true,opacity:real?.55:.65})));
  if(real){
   const minimum=Math.min(...t.cotas_m.map(altitude)),inset=.25;
   ENV.surroundings(surround,{x0:0,z0:0,x1:t.largo_m,z1:t.ancho_m,groundY:Math.min(0,minimum),seed:cols*7+rows});
   ENV.fence(surround,[[inset,inset],[t.largo_m-inset,inset],[t.largo_m-inset,t.ancho_m-inset],[inset,t.ancho_m-inset]],(x,z)=>y(x,z));
  }
  world.userData={sistema_coordenadas:'local_m',cota_base_m:m.cota_base_m,unidades:'metros',
   tamano_bloque_m:t.bloque_m,exageracion_visual:exag};
 }
 function buildLand(){
  clear(land);clear(surround);
  if(model.terreno_local){buildBlockLand(model.terreno_local);return}
  const real=!!ENV&&style==='realista',m=model,n=m.n,[x0,z0,x1,z1]=m.limites_m,verts=[],uvs=[],colors=[],indices=[];
  const border=state.project.limite.map(c=>G.local(c,m.marco)),inside=new T.Color(real?'#f2f0e0':'#8c9d6a'),outside=new T.Color(real?'#e8dcc0':'#b6b398');
  for(let j=0;j<n;j++)for(let i=0;i<n;i++){
   const x=x0+i/(n-1)*(x1-x0),z=z0+j/(n-1)*(z1-z0),h=y(x,z);verts.push(x,h,z);uvs.push(x/6,z/6);
   const col=(G.contains([x,z],border)?inside:outside).clone().multiplyScalar(.94+(relief?h/(relief*exag)*.1:0));colors.push(col.r,col.g,col.b);
  }
  for(let j=0;j<n-1;j++)for(let i=0;i<n-1;i++){const a=j*n+i;indices.push(a,a+n,a+1,a+1,a+n,a+n+1)}
  const geo=new T.BufferGeometry();geo.setAttribute('position',new T.Float32BufferAttribute(verts,3));geo.setAttribute('uv',new T.Float32BufferAttribute(uvs,2));geo.setAttribute('color',new T.Float32BufferAttribute(colors,3));geo.setIndex(indices);geo.computeVertexNormals();
  terrainMesh=addMesh(geo,new T.MeshStandardMaterial({vertexColors:true,roughness:1,map:real?ENV.TEX.grass():null,normalMap:real?ENV.normalOf('grass'):null,normalScale:new T.Vector2(.8,.8)}),land);terrainMesh.name='Relieve_estimado_de_la_finca';terrainMesh.castShadow=false;
  const bottom=-Math.max(3,span*.035),edge=[];
  for(let i=0;i<n;i++)edge.push([x0+i/(n-1)*(x1-x0),z0]);
  for(let j=1;j<n;j++)edge.push([x1,z0+j/(n-1)*(z1-z0)]);
  for(let i=n-2;i>=0;i--)edge.push([x0+i/(n-1)*(x1-x0),z1]);
  for(let j=n-2;j>0;j--)edge.push([x0,z0+j/(n-1)*(z1-z0)]);
  const sides=[];for(let i=0;i<edge.length;i++){const a=edge[i],b=edge[(i+1)%edge.length];sides.push(a[0],y(...a),a[1],a[0],bottom,a[1],b[0],bottom,b[1],a[0],y(...a),a[1],b[0],bottom,b[1],b[0],y(...b),b[1])}
  const sideGeo=new T.BufferGeometry();sideGeo.setAttribute('position',new T.Float32BufferAttribute(sides,3));sideGeo.computeVertexNormals();addMesh(sideGeo,material('#76634b',{side:T.DoubleSide}),land);
  box(x1-x0,.8,z1-z0,(x0+x1)/2,bottom-.4,(z0+z1)/2,material('#453f32'),land);
  const borderPoints=state.project.limite.map(c=>p3(c,.18));borderPoints.push(borderPoints[0].clone());line(borderPoints,'#e9dab0',land,Math.max(.1,span*.0008));
  const fence=material('#a9956d'),fenceH=Math.max(1,unit*.85);
  for(let i=0;i<border.length;i++){
   const a=border[i],b=border[(i+1)%border.length],len=Math.hypot(b[0]-a[0],b[1]-a[1]),count=Math.min(32,Math.ceil(len/Math.max(8,span/25)));
   for(let k=0;k<count;k++){const t=k/count,x=a[0]+(b[0]-a[0])*t,z=a[1]+(b[1]-a[1])*t;box(.12*unit,fenceH,.12*unit,x,y(x,z)+fenceH/2,z,fence,land)}
  }
  const northX=x1-span*.07,northZ=z0+span*.09,northY=y(northX,northZ)+unit;
  line([new T.Vector3(northX,northY,northZ),new T.Vector3(northX,northY,northZ-span*.05)],'#e9dab0',land,unit*.08);const arrow=addMesh(new T.ConeGeometry(span*.012,span*.025,8),material('#e9dab0'),land);arrow.rotation.x=-Math.PI/2;arrow.position.set(northX,northY,northZ-span*.065);
  world.userData={origen_geografico:m.marco.origen,cota_base_m:m.cota_base_m,referencia_terreno:m.datum,estado:m.estado,unidades:'metros locales',equipos:'Geometría conceptual; escala visual de equipos y plantación simplificada',exageracion_visual:exag};
 }
 function limitPolygon(poly,axis,bound,sign){
  const result=[];
  for(let i=0;i<poly.length;i++){
   const a=poly[i],b=poly[(i+1)%poly.length],aIn=(a[axis]-bound)*sign>=0,bIn=(b[axis]-bound)*sign>=0;
   if(aIn)result.push(a);
   if(aIn!==bIn){
    const f=(bound-a[axis])/(b[axis]-a[axis]);
    result.push([a[0]+(b[0]-a[0])*f,a[1]+(b[1]-a[1])*f]);
   }
  }
  return result;
 }
 function patch(poly,color,group,anchor,offset=.16,surface=null){
  const flat=new T.ShapeGeometry(new T.Shape(poly.map(p=>new T.Vector2(...p)))),positions=flat.getAttribute('position'),faces=flat.index.array,vertices=[],step=Math.max(2,model.paso_m*.8);
  // Las coordenadas de textura siguen la orientación de las filas del cultivo.
  const sa=surface?Math.sin(surface.angle*Math.PI/180):0,ca=surface?Math.cos(surface.angle*Math.PI/180):1,period=surface?.period||8;
  function tri(a,b,c,depth=0){
   if(depth<6&&Math.max(Math.hypot(a[0]-b[0],a[1]-b[1]),Math.hypot(c[0]-b[0],c[1]-b[1]),Math.hypot(a[0]-c[0],a[1]-c[1]))>step){const ab=[(a[0]+b[0])/2,(a[1]+b[1])/2],bc=[(b[0]+c[0])/2,(b[1]+c[1])/2],ca=[(c[0]+a[0])/2,(c[1]+a[1])/2];tri(a,ab,ca,depth+1);tri(ab,b,bc,depth+1);tri(ca,bc,c,depth+1);tri(ab,bc,ca,depth+1);return}
   const points=(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])>0?[a,c,b]:[a,b,c];
   for(const p of points)vertices.push(p[0]-anchor.x,y(...p)+offset-anchor.y,p[1]-anchor.z);
  }
  const t=model.terreno_local;
  for(let i=0;i<faces.length;i+=3){
   const points=[faces[i],faces[i+1],faces[i+2]].map(k=>[positions.getX(k),positions.getY(k)]);
   if(!t){tri(...points);continue}
   const [minX,maxX]=[Math.min(...points.map(p=>p[0])),Math.max(...points.map(p=>p[0]))];
   const [minY,maxY]=[Math.min(...points.map(p=>p[1])),Math.max(...points.map(p=>p[1]))];
   const {cols,rows}=window.TerrenoLocal.grid(t),size=t.bloque_m;
   for(let row=Math.max(0,Math.floor(minY/size));row<=Math.min(rows-1,Math.floor(maxY/size));row++){
    for(let col=Math.max(0,Math.floor(minX/size));col<=Math.min(cols-1,Math.floor(maxX/size));col++){
     const x=col*size,z=row*size;
     let clip=limitPolygon(points,0,x,1);clip=limitPolygon(clip,0,Math.min(x+size,t.largo_m),-1);
     clip=limitPolygon(clip,1,z,1);clip=limitPolygon(clip,1,Math.min(z+size,t.ancho_m),-1);
     const h=(t.cotas_m[row*cols+col]-model.cota_base_m)*exag+offset-anchor.y;
     for(let j=1;j<clip.length-1;j++){
      for(const p of [clip[0],clip[j],clip[j+1]])vertices.push(p[0]-anchor.x,h,p[1]-anchor.z);
     }
    }
   }
  }
  flat.dispose();
  const geo=new T.BufferGeometry();geo.setAttribute('position',new T.Float32BufferAttribute(vertices,3));
  if(surface){const uv=[];for(let k=0;k<vertices.length;k+=3){const x=vertices[k]+anchor.x,z=vertices[k+2]+anchor.z;uv.push((x*ca+z*sa)/period,(-x*sa+z*ca)/period)}geo.setAttribute('uv',new T.Float32BufferAttribute(uv,2))}
  geo.computeVertexNormals();return addMesh(geo,material(color,{side:T.DoubleSide,...(surface?{map:surface.map,roughness:1}:{})}),group);
 }
 function zoneLight(id){const z=state.result?.principal?.zonas?.find(z=>z.id===id);return z?(window.FincaCore?.semaforoPresion?.(z)||(z.cumple?'green':'red')):null}
 function plantZone(n,group,anchor){
  const crop=CROPS[n.cultivo||'hortaliza']||CROPS.hortaliza,poly=(n.poligono||[]).map(c=>G.local(c,model.marco));if(poly.length<3)return;
  if(ENV)return plantZoneReal(n,group,anchor,poly,crop);
  const light=zoneLight(n.id);patch(poly,light?LIGHTS[light].simple:crop.soil,group,anchor);
  if(!model.terreno_local){const border=poly.map(p=>new T.Vector3(p[0]-anchor.x,y(...p)+.25-anchor.y,p[1]-anchor.z));border.push(border[0].clone());line(border,'#d4c69b',group,Math.max(.1,unit*.08));}
  if(n.cultivo==='barbecho')return;
  const count=state.project.nodos.filter(x=>x.tipo==='zona').length;
  const planting=G.planting(poly,n.separacion_filas_m??1.2,n.separacion_plantas_m??.6,n.orientacion_grados??0,Math.min(900,Math.max(40,Math.floor(12000/count))));
  const points=planting.points.filter(p=>G.height(...p,model)!==null);plantCount+=points.length;if(!points.length)return;
  const dummy=new T.Object3D(),style=n.cultivo||'hortaliza';let leafGeo,leafScale,leafHeight;
  if(style==='frutal'){leafGeo=new T.SphereGeometry(1,7,5);leafScale=[1.35,1.5,1.35];leafHeight=2.8}
  else if(style==='cereal'){leafGeo=new T.ConeGeometry(.18,1.1,4);leafScale=[1,1,1];leafHeight=.8}
  else if(style==='vinedo'){leafGeo=new T.SphereGeometry(.6,5,4);leafScale=[1,.7,.7];leafHeight=1.3}
  else{leafGeo=new T.SphereGeometry(.3,6,4);leafScale=[1,.7,1];leafHeight=.4}
  const leaves=new T.InstancedMesh(leafGeo,material(crop.leaf),points.length);leaves.name='Cultivo_'+style;leaves.castShadow=true;group.add(leaves);
  let trunks=null;if(style==='frutal'||style==='vinedo'){trunks=new T.InstancedMesh(new T.CylinderGeometry(.1,.13,leafHeight,5),material('#8b6d43'),points.length);group.add(trunks)}
  const angle=(n.orientacion_grados??0)*Math.PI/180;
  points.forEach((p,i)=>{
   dummy.position.set(p[0]-anchor.x,y(...p)+.18+leafHeight-anchor.y,p[1]-anchor.z);dummy.rotation.set(0,angle+(i%7)*.13,0);dummy.scale.set(...leafScale);dummy.updateMatrix();leaves.setMatrixAt(i,dummy.matrix);
   if(trunks){dummy.position.y=y(...p)+.18+leafHeight/2-anchor.y;dummy.scale.set(1,1,1);dummy.updateMatrix();trunks.setMatrixAt(i,dummy.matrix)}
  });leaves.instanceMatrix.needsUpdate=true;if(trunks)trunks.instanceMatrix.needsUpdate=true;
  group.userData.muestra_plantas=points.length;group.userData.salto_visual=planting.stride;
 }
 function plantZoneReal(n,group,anchor,poly,crop){
  const light=zoneLight(n.id),style=n.cultivo||'hortaliza';
  const rowSpacing=n.separacion_filas_m??1.2,plantSpacing=n.separacion_plantas_m??.6,angle=n.orientacion_grados??0;
  // Suelo labrado con surcos; tras calcular, el tono sigue el semáforo de presión (verde, ámbar o rojo).
  const neutral=style==='barbecho'?'#f4ead6':'#ffffff',tint=light?LIGHTS[light].tint:neutral;
  const soil=patch(poly,tint,group,anchor,.07,{map:style==='barbecho'?ENV.TEX.dirt():ENV.TEX.furrows(),angle,period:style==='barbecho'?6:Math.max(.6,Math.min(rowSpacing,3))*8});
  soil.receiveShadow=true;soil.castShadow=false;Object.assign(soil.material,{polygonOffset:true,polygonOffsetFactor:-2,polygonOffsetUnits:-2});soil.userData.base=new T.Color(tint);zoneSoils.push({mesh:soil,id:n.id,neutral:new T.Color(neutral)});
  const border=poly.map(p=>new T.Vector3(p[0]-anchor.x,y(...p)+.1-anchor.y,p[1]-anchor.z));border.push(border[0].clone());line(border,light?LIGHTS[light].border:'#cdbb8f',group,Math.max(.04,unit*.035));
  if(style==='barbecho')return;
  const count=state.project.nodos.filter(x=>x.tipo==='zona').length;
  const planting=G.planting(poly,rowSpacing,plantSpacing,angle,Math.min(1400,Math.max(60,Math.floor(16000/count))));
  const points=planting.points.filter(p=>G.height(...p,model)!==null);plantCount+=points.length;if(!points.length)return;
  const rnd=ENV.random([...n.id].reduce((a,c)=>a*31+c.charCodeAt(0),7)),dummy=new T.Object3D(),color=new T.Color(),yaw=-angle*Math.PI/180;
  const ground=p=>y(...p)+.07-anchor.y,stride=planting.stride;
  const local=(p,dx=0,dz=0)=>[p[0]-anchor.x+dx,p[1]-anchor.z+dz];
  const leafMat=new T.MeshStandardMaterial({color:'#ffffff',roughness:.85,flatShading:true});
  function instanced(geo,mat,total,name){const mesh=new T.InstancedMesh(geo,mat,total);mesh.name=name;mesh.castShadow=true;mesh.receiveShadow=true;group.add(mesh);return mesh}
  function set(mesh,i,x,yy,z,sx,sy,sz,ry=0,col=null){dummy.position.set(x,yy,z);dummy.rotation.set(0,ry,0);dummy.scale.set(sx,sy,sz);dummy.updateMatrix();mesh.setMatrixAt(i,dummy.matrix);if(col)mesh.setColorAt(i,col)}
  function done(...meshes){for(const m of meshes){m.instanceMatrix.needsUpdate=true;if(m.instanceColor)m.instanceColor.needsUpdate=true}}
  if(style==='hortaliza'){
   const leaves=instanced(new T.SphereGeometry(.3,8,6),leafMat,points.length*2,'Cultivo_hortaliza');let k=0;
   for(const p of points){const g=ground(p),[x,z]=local(p,(rnd()-.5)*.12,(rnd()-.5)*.12),s=.75+rnd()*.5;
    color.setHSL(.23+rnd()*.07,.48+rnd()*.2,.27+rnd()*.12,T.SRGBColorSpace);set(leaves,k++,x,g+.1*s,z,s,s*.55,s,rnd()*6,color);
    color.offsetHSL(.01,.04,.08);set(leaves,k++,x,g+.18*s,z,s*.55,s*.45,s*.55,rnd()*6,color)}
   done(leaves);
  }else if(style==='cereal'){
   const blades=instanced(new T.ConeGeometry(.07,.8,5),new T.MeshStandardMaterial({color:'#ffffff',roughness:.9}),points.length*5,'Cultivo_cereal');let k=0;
   for(const p of points)for(let j=0;j<5;j++){const g=ground(p),[x,z]=local(p,(rnd()-.5)*plantSpacing*stride*.9,(rnd()-.5)*rowSpacing*stride*.6),s=.8+rnd()*.45;
    color.setHSL(.11+rnd()*.03,.5+rnd()*.15,.55+rnd()*.12,T.SRGBColorSpace);dummy.rotation.set((rnd()-.5)*.25,0,(rnd()-.5)*.25);
    dummy.position.set(x,g+.4*s,z);dummy.scale.set(1,s,1);dummy.updateMatrix();blades.setMatrixAt(k,dummy.matrix);blades.setColorAt(k++,color)}
   done(blades);
  }else if(style==='frutal'){
   const trunks=instanced(new T.CylinderGeometry(.09,.15,1,7),new T.MeshStandardMaterial({color:'#6a5038',roughness:.95}),points.length,'Troncos');
   const crowns=instanced(new T.SphereGeometry(1,10,8),leafMat,points.length*3,'Cultivo_frutal');let k=0;
   points.forEach((p,i)=>{const g=ground(p),[x,z]=local(p),s=.8+rnd()*.4,r=Math.min(1.5,plantSpacing*stride*.42)*s;
    set(trunks,i,x,g+.6*s,z,1,1.2*s,1,rnd()*6);
    for(let j=0;j<3;j++){color.setHSL(.25+rnd()*.06,.38+rnd()*.15,.22+rnd()*.08+j*.035,T.SRGBColorSpace);
     set(crowns,k++,x+(rnd()-.5)*r*.7,g+1.25*s+r*(.55+j*.25),z+(rnd()-.5)*r*.7,r*(1-j*.22),r*(.78-j*.12),r*(1-j*.22),rnd()*6,color)}});
   done(trunks,crowns);
  }else if(style==='vinedo'){
   const trunks=instanced(new T.CylinderGeometry(.04,.07,1,6),new T.MeshStandardMaterial({color:'#5d4532',roughness:.95}),points.length,'Cepas');
   const hedge=instanced(new T.SphereGeometry(1,9,6),leafMat,points.length,'Cultivo_vinedo');
   points.forEach((p,i)=>{const g=ground(p),[x,z]=local(p),s=.85+rnd()*.3;
    set(trunks,i,x,g+.45,z,1,.9,1);color.setHSL(.22+rnd()*.06,.42+rnd()*.15,.26+rnd()*.09,T.SRGBColorSpace);
    set(hedge,i,x,g+1.2,z,Math.max(.45,plantSpacing*stride*.62)*s,.42*s,.32*s,yaw,color)});
   done(trunks,hedge);
  }
  // Líneas de goteo (y alambres de la espaldera en el viñedo) a lo largo de cada fila.
  const drip=[],wires=[],posts=[];
  for(const row of ENV.rows(points,angle)){
   for(let i=1;i<row.length;i++){const a=row[i-1],b=row[i],[ax,az]=local(a),[bx,bz]=local(b);
    if(Math.hypot(b[0]-a[0],b[1]-a[1])>plantSpacing*stride*1.6)continue;
    drip.push(ax,ground(a)+.02,az,bx,ground(b)+.02,bz);
    if(style==='vinedo')for(const h of [.95,1.45])wires.push(ax,ground(a)+h,az,bx,ground(b)+h,bz)}
   if(style==='vinedo')row.forEach((p,i)=>{if(i%4===0||i===row.length-1)posts.push(p)});
  }
  if(drip.length){const geo=new T.BufferGeometry();geo.setAttribute('position',new T.Float32BufferAttribute(drip,3));const l=new T.LineSegments(geo,new T.LineBasicMaterial({color:'#141516'}));l.name='Lineas_de_goteo';group.add(l)}
  if(wires.length){const geo=new T.BufferGeometry();geo.setAttribute('position',new T.Float32BufferAttribute(wires,3));group.add(new T.LineSegments(geo,new T.LineBasicMaterial({color:'#8a8f92',transparent:true,opacity:.8})))}
  if(posts.length){const m=instanced(new T.CylinderGeometry(.045,.055,1.8,6),new T.MeshStandardMaterial({color:'#7d6a52',roughness:.9}),posts.length,'Postes');posts.forEach((p,i)=>{const [x,z]=local(p);set(m,i,x,ground(p)+.9,z,1,1,1)});done(m)}
  registerPlants(n.id,group,anchor,style==='hortaliza'||style==='cereal',points,Math.min(plantSpacing,rowSpacing)*stride);
  group.userData.muestra_plantas=points.length;group.userData.salto_visual=planting.stride;
 }
 function buildContent(){
  clear(content);labelLayer.replaceChildren();labels=[];nodeGroups=new Map();pickTargets=[];rotor=null;water=null;gauge=null;plantCount=0;zoneSoils=[];zonePlants=new Map();flowPipes=[];tankLevel=null;
  const nodes=state.project.nodos,lookup=new Map(nodes.map(n=>[n.id,n]));
  for(const n of nodes){
   const pos=p3(n.coordenadas,model.terreno_local?(n.offset_m||0):Math.max(0,n.offset_m||0));if(G.height(pos.x,pos.z,model)===null)continue;
   const group=new T.Group();group.name=n.nombre||n.id;group.userData={id:n.id,tipo:n.tipo,...(n.tipo==='zona'?{tags:['humedad.pv','riego.acum','caudal.pv','riego.command'].map(t=>n.id+'.'+t)}:{})};group.position.copy(pos);content.add(group);nodeGroups.set(n.id,group);pickTargets.push(group);
   let labelY=unit*1.4;
   if(ENV){
    if(n.tipo==='zona'){
     plantZone(n,group,pos);
     const endpoint=new T.Group();endpoint.userData.endpoint=true;group.add(endpoint);ENV.zoneValve(endpoint,unit);labelY=unit*2.2;
    }else if(n.tipo==='deposito'){
     const cfg=state.project.escenario||{},depth=cfg.altura_deposito_m||2,capacity=cfg.capacidad_m3||10;
     const radius=Math.sqrt(capacity/depth/Math.PI)*unit,h=depth*unit;
     ENV.tank(group,radius,h,unit);
     waterHeight=h*.97;waterBase=.3*unit;water=cylinder(radius*.985,waterHeight,0,waterHeight/2+waterBase,0,ENV.waterMaterial(),group,48);water.name='Agua_del_deposito';water.castShadow=false;
     // Indicador de nivel exterior: tubo transparente con el agua dentro.
     const glass=cylinder(unit*.06,waterHeight,-radius-unit*.08,waterHeight/2+waterBase,0,new T.MeshStandardMaterial({color:'#dfeff2',transparent:true,opacity:.35,roughness:.1}),group,10);glass.castShadow=false;
     gauge=cylinder(unit*.045,waterHeight,-radius-unit*.08,waterHeight/2+waterBase,0,new T.MeshStandardMaterial({color:'#2a86b8',roughness:.2}),group,10);gauge.castShadow=false;
     labelY=h+unit*1.4;
    }else if(n.tipo==='bomba'){
     ENV.pump(group,unit);
     rotor=new T.Group();rotor.position.set(-unit*1.33,unit*.82,0);group.add(rotor);
     for(let i=0;i<4;i++){const blade=box(unit*.03,unit*.6,unit*.09,0,0,0,material('#d6dadc',{metalness:.5}),rotor);blade.rotation.x=i*Math.PI/4}
     labelY=unit*3;
    }else{ENV.union(group,unit);labelY=unit*1.2}
   }else if(n.tipo==='zona'){
    plantZone(n,group,pos);
    const endpoint=new T.Group();endpoint.userData.endpoint=true;group.add(endpoint);
    cylinder(unit*.12,unit*1.3,0,unit*.65,0,material('#c9d4bb'),endpoint);
    box(unit*.55,unit*.5,unit*.25,0,unit*1.35,0,material('#e2ae59'),endpoint);
    box(unit*.32,unit*.14,unit*.04,0,unit*1.42,unit*.15,material('#24413c'),endpoint);labelY=unit*2.5;
   }else if(n.tipo==='deposito'){
    const cfg=state.project.escenario||{},depth=cfg.altura_deposito_m||2,capacity=cfg.capacidad_m3||10;
    const radius=Math.sqrt(capacity/depth/Math.PI)*unit,h=depth*unit;
    cylinder(radius+.2*unit,.3*unit,0,.15*unit,0,material('#817d6a'),group);
    cylinder(radius,h,0,h/2+.3*unit,0,material('#bedcd4',{transparent:true,opacity:.25,depthWrite:false,side:T.DoubleSide}),group);
    waterHeight=h;waterBase=.3*unit;water=cylinder(radius*.94,h,0,h/2+waterBase,0,material('#399fba',{transparent:true,opacity:.84,roughness:.25}),group);water.name='Agua_del_deposito';
    const rim=addMesh(new T.TorusGeometry(radius,.08*unit,6,24),material('#b8c7bd',{metalness:.4}),group);rim.rotation.x=Math.PI/2;rim.position.y=h+.3*unit;
    labelY=h+unit*1.2;
   }else if(n.tipo==='bomba'){
    box(unit*2.8,unit*.35,unit*1.9,0,unit*.18,0,material('#65746e'),group);
    const body=cylinder(unit*.55,unit*1.8,0,unit*.95,0,material('#4d9c88',{metalness:.35}),group);body.rotation.z=Math.PI/2;
    for(let k=0;k<5;k++)box(unit*.08,unit*1.1,unit*1.1,unit*(-.65+k*.27),unit*.95,0,material('#367e70'),group);
    rotor=new T.Group();rotor.position.set(unit*1.05,unit*.95,0);group.add(rotor);
    for(let i=0;i<4;i++){const spoke=box(unit*.08,unit*.85,unit*.1,0,0,0,material('#c6d2c7'),rotor);spoke.rotation.x=i*Math.PI/4}
    const cover=addMesh(new T.TorusGeometry(unit*.55,unit*.07,6,20),material('#d6c6a0'),group);cover.rotation.y=Math.PI/2;cover.position.copy(rotor.position);labelY=unit*2.8;
   }else{
    const sphere=addMesh(new T.SphereGeometry(unit*.35,10,8),material('#acc9ba'),group);sphere.position.y=unit*.4;labelY=unit*1.4;
   }
   
   const prefix=n.tipo==='deposito'?'◉ ':n.tipo==='bomba'?'◆ ':n.tipo==='zona'?'▧ ':'● ';
   if(n.tipo!=='deposito'){const target=new T.Mesh(new T.SphereGeometry(unit*.85,8,6),material('#000000',{transparent:true,opacity:0,depthWrite:false}));target.position.y=unit;target.userData.endpoint=true;group.add(target)}
   label(prefix+(n.nombre||n.id),pos.clone().add(new T.Vector3(0,labelY,0)),n.id);
  }
  for(const pipe of state.project.tuberias){
   const group=new T.Group();group.name=pipe.nombre||pipe.id;group.userData={id:pipe.id,tipo:'tuberia'};content.add(group);pickTargets.push(group);
   const coords=pipe.coordenadas.map(c=>[...c]);if(lookup.has(pipe.desde))coords[0]=lookup.get(pipe.desde).coordenadas;if(lookup.has(pipe.hasta))coords[coords.length-1]=lookup.get(pipe.hasta).coordenadas;
   const path=[];for(let i=1;i<coords.length;i++){
    const a=G.local(coords[i-1],model.marco),b=G.local(coords[i],model.marco),cuts=Math.min(80,Math.max(1,Math.ceil(Math.hypot(b[0]-a[0],b[1]-a[1])/Math.max(3,model.paso_m/2))));
    for(let k=i===1?0:1;k<=cuts;k++){const t=k/cuts,x=a[0]+(b[0]-a[0])*t,z=a[1]+(b[1]-a[1])*t;path.push(new T.Vector3(x,y(x,z)+(ENV?.14:.35),z))}
   }
   if(model.terreno_local){path[0].y+=(lookup.get(pipe.desde)?.offset_m||0);path.at(-1).y+=(lookup.get(pipe.hasta)?.offset_m||0)}
   const tube=line(path,ENV?(state.result?'#2b6f99':'#25292c'):state.result?'#70cde6':'#7197a1',group,Math.max((pipe.diametro_mm||32)/2000,unit*(ENV?.08:.11)));
   if(ENV&&tube){tube.material.roughness=.45;tube.material.metalness=.05;
    // Agua en movimiento: un tubo algo mayor con rayas que avanzan, visible cuando el agua pasa por esta tubería.
    const par=tube.geometry.parameters,tex=ENV.TEX.flow().clone();tex.needsUpdate=true;tex.userData={disposable:true};tex.repeat.set(Math.max(1,par.path.getLength()/Math.max(1.5,unit*2.5)),1);
    const flow=new T.Mesh(new T.TubeGeometry(par.path,par.tubularSegments,par.radius*1.45,8,false),new T.MeshBasicMaterial({map:tex,transparent:true,depthWrite:false,color:'#ffffff'}));
    flow.name='Agua_en_movimiento';flow.visible=false;flow.renderOrder=2;group.add(flow);flowPipes.push({id:pipe.id,mesh:flow,tex,dir:1})}
  }
  const tank=nodes.find(n=>n.tipo==='deposito'),pump=nodes.find(n=>n.tipo==='bomba');
  if(tank&&pump){const a=p3(tank.coordenadas,.5*unit+(model.terreno_local?(tank.offset_m||0):0)),b=p3(pump.coordenadas,.5*unit+(model.terreno_local?(pump.offset_m||0):0));const points=[],distance=a.distanceTo(b),dash=unit*.6;for(let offset=0;offset<distance;offset+=dash*1.5){points.push(a.clone().lerp(b,offset/distance),a.clone().lerp(b,Math.min(distance,offset+dash)/distance))}const geo=new T.BufferGeometry().setFromPoints(points),mat=new T.LineBasicMaterial({color:'#8ab8cc'});const suction=new T.LineSegments(geo,mat);suction.name='Aspiración automática';content.add(suction)}
  const border=state.project.limite.map(c=>G.local(c,model.marco));
  if(border.length&&!model.terreno_local){const a=border[0],x=a[0]*.85,z=a[1]*.85,h=y(x,z);cylinder(unit*.09,unit*4,x,h+unit*2,z,material('#bfc7b8'),content);box(unit*.6,unit*.6,unit*.35,x,h+unit*3,z,material('#e8e0b8'),content);const cups=new T.Group();cups.position.set(x,h+unit*4,z);content.add(cups);for(let i=0;i<3;i++){const angle=i*2*Math.PI/3;line([new T.Vector3(0,0,0),new T.Vector3(Math.cos(angle)*unit*.7,0,Math.sin(angle)*unit*.7)],'#ced6c5',cups,unit*.035);const cup=addMesh(new T.SphereGeometry(unit*.15,6,5),material('#d2c09e'),cups);cup.position.set(Math.cos(angle)*unit*.7,0,Math.sin(angle)*unit*.7)}}
  if(!model.terreno_local)label('N',new T.Vector3(model.limites_m[2]-span*.07,y(model.limites_m[2]-span*.07,model.limites_m[1]+span*.09)+unit*2,model.limites_m[1]+span*.04));
  grass();updateWater();
 }
 function buildOverlays(){
  clear(overlays);const n=state.project.nodos.find(n=>n.id===state.selected),pipe=state.project.tuberias.find(n=>n.id===state.selected);
  if(state.mode==='select'){
   if(n?.poligono?.length){const points=n.poligono.map(c=>p3(c,.4));points.push(points[0].clone());line(points,'#ffdf9e',overlays,unit*.09)}
   if(n){const pos=p3(n.coordenadas,.35),ring=addMesh(new T.TorusGeometry(unit*.9,unit*.07,5,28),material('#ffdf9e',{emissive:'#49391e'}),overlays);ring.rotation.x=Math.PI/2;ring.position.copy(pos)}
   if(pipe)line(pipe.coordenadas.map(c=>p3(c,.5)),'#ffdf9e',overlays,unit*.15);
   const points=n?.poligono||pipe?.coordenadas||[];
   points.forEach((c,i)=>{if(pipe&&(i===0||i===points.length-1))return;const pos=p3(c,.6),handle=box(unit*.5,unit*.5,unit*.5,pos.x,pos.y,pos.z,material('#f1d39a'),overlays);handle.userData={vertex:i,id:state.selected,handle:true}});
  }
  const draft=state.draft.map(c=>p3(c,.5));if(draft.length>1)line(draft,'#ffdf9e',overlays,unit*.1);
  for(const p of draft){const a=addMesh(new T.SphereGeometry(unit*.22,7,5),material('#ffe4af'),overlays);a.position.copy(p)}
 }
 /* Sol, luna y cielo: con `ambient` (hora y tiempo del gemelo) el sol sale según la fecha y la ubicación;
    sin él, la tarde fija del editor. En las fincas locales el «fondo» de la vista en planta hace de norte. */
 const sunDir=new T.Vector3();
 function applySun(){
  if(!model)return;
  const b=model.limites_m,cx=(b[0]+b[2])/2,cz=(b[1]+b[3])/2;
  if(ambient&&ENV){const p=ENV.sol(ambient.lat,ambient.lon,ambient.ts,ambient.offset||0),e=p.elevacion*Math.PI/180,a=p.azimut*Math.PI/180;sunDir.set(Math.sin(a)*Math.cos(e),Math.sin(e),-Math.cos(a)*Math.cos(e)).normalize()}
  else sunDir.set(-.55,.85,.4).normalize();
  const nubes=ambient?.nubes_pct||0,c=nubes/100;
  lightInfo=sky?.cielo?sky.cielo(sunDir,nubes):{el:Math.asin(sunDir.y)*180/Math.PI,day:1,dusk:0};
  const night=lightInfo.day<.35,dir=night?new T.Vector3(-sunDir.x,.8,-sunDir.z).normalize():sunDir.clone();
  if(dir.y<.12){dir.y=.12;dir.normalize()}
  sun.position.set(cx+dir.x*span*1.1,dir.y*span*1.1+relief*exag,cz+dir.z*span*1.1);sun.target.position.set(cx,0,cz);sun.target.updateMatrixWorld();
  if(ENV){
   sun.color.copy(night?SUN.moon:SUN.warm.clone().lerp(SUN.day,Math.max(0,Math.min(1,lightInfo.el/25))));
   // De noche, luz de luna suficiente para leer la finca; con el cielo cubierto, luz más gris y difusa.
   sun.intensity=night?.55:3.2*Math.max(.12,lightInfo.day)*(1-.7*c);
   hemi.intensity=(.4+.95*lightInfo.day)*(1-.3*c*lightInfo.day);hemi.color.copy(HEMI.night).lerp(HEMI.day,lightInfo.day);hemi.groundColor.copy(HEMI.groundNight).lerp(HEMI.groundDay,lightInfo.day);
   renderer.toneMappingExposure=1.05-.1*(1-lightInfo.day)-.12*c*lightInfo.day;
  }
  cloudFx?.set(quality==='alta'&&ambient?nubes:0,lightInfo.day);
  rainFx?.set(quality==='alta'&&ambient?ambient.lluvia_mm||0:0);
  const v=(ambient?.viento_kmh||0)/3.6;wind=[v*.8,v*.3];
  host.dataset.sol=lightInfo.el.toFixed(1);
  sun.shadow.needsUpdate=true;renderer.shadowMap.needsUpdate=true;renderNeeded=true;
 }
 /* Plantas que reaccionan: crecen con su etapa (cultivos anuales), se aplastan y se inclinan con el estrés hídrico y
    pasan del verde al amarillo paja y al marrón. Se recomponen las matrices de instancia a partir de las originales. */
 const STRAW=new T.Color('#c8b25a'),BROWN=new T.Color('#7a5a34');
 function registerPlants(id,group,anchor,annual,points,spacing){
  const canopy=group.children.filter(o=>o.isInstancedMesh&&/^Cultivo_/.test(o.name)).map(mesh=>{
   const base=mesh.instanceMatrix.array.slice(),ground=new Float32Array(mesh.count);
   for(let i=0;i<mesh.count;i++)ground[i]=annual?y(base[i*16+12]+anchor.x,base[i*16+14]+anchor.z)+.07-anchor.y:base[i*16+13];
   return {mesh,base,ground,colors:mesh.instanceColor?mesh.instanceColor.array.slice():null}});
  // Manchas de suelo húmedo al pie de una muestra de plantas y destellos de goteo mientras se riega.
  const step=Math.max(1,Math.ceil(points.length/600)),sample=points.filter((p,i)=>i%step===0),radius=Math.max(.15,spacing*.42);
  const disc=new T.CircleGeometry(1,14);disc.rotateX(-Math.PI/2);
  const wetMat=new T.MeshStandardMaterial({color:'#2a1b10',roughness:1,transparent:true,opacity:0,depthWrite:false,polygonOffset:true,polygonOffsetFactor:-4,polygonOffsetUnits:-4});
  const wet=new T.InstancedMesh(disc,wetMat,sample.length),d=new T.Object3D();wet.name='Suelo_humedo';wet.visible=false;
  sample.forEach((p,i)=>{d.position.set(p[0]-anchor.x,y(...p)+.085-anchor.y,p[1]-anchor.z);d.scale.set(radius,1,radius);d.updateMatrix();wet.setMatrixAt(i,d.matrix)});
  wet.instanceMatrix.needsUpdate=true;group.add(wet);
  const dripSample=sample.filter((p,i)=>i%2===0).slice(0,300),pos=[];for(const p of dripSample)pos.push(p[0]-anchor.x,y(...p)+.16-anchor.y,p[1]-anchor.z);
  const dripGeo=new T.BufferGeometry();dripGeo.setAttribute('position',new T.Float32BufferAttribute(pos,3));
  const drip=new T.Points(dripGeo,new T.PointsMaterial({color:'#dff4ff',size:Math.max(.12,unit*.14),transparent:true,opacity:.7,depthWrite:false}));drip.name='Goteo';drip.visible=false;group.add(drip);
  zonePlants.set(id,{canopy,annual,wet,wetBase:wet.instanceMatrix.array.slice(),drip,ks:1,g:1,f:1,wetScale:1,tint:0});
 }
 function shapePlants(e,ks,g){
  const wil=.8+.2*ks,f=(e.annual?.35+.65*g:1)*wil,gh=e.annual?.5+.5*g:1,tilt=(1-ks)*.22;
  const a=Math.max(0,Math.min(1,(.95-ks)/.35)),b=Math.max(0,Math.min(1,(.6-ks)/.4));
  for(const c of e.canopy){const arr=c.mesh.instanceMatrix.array,base=c.base;
   for(let i=0;i<c.mesh.count;i++){const o=i*16,gy=c.ground[i];
    for(let k=0;k<16;k++)arr[o+k]=base[o+k];
    arr[o+1]*=f;arr[o+5]*=f;arr[o+9]*=f;arr[o+13]=gy+f*(base[o+13]-gy);
    arr[o]*=gh;arr[o+4]*=gh;arr[o+8]*=gh;arr[o+2]*=gh;arr[o+6]*=gh;arr[o+10]*=gh;
    if(tilt>.005){const t=(i%2?1:-1)*tilt;arr[o]+=t*arr[o+1];arr[o+4]+=t*arr[o+5];arr[o+8]+=t*arr[o+9];arr[o+12]+=t*(arr[o+13]-gy)}
   }
   c.mesh.instanceMatrix.needsUpdate=true;
   if(c.colors){const col=c.mesh.instanceColor.array,src=c.colors;
    for(let k=0;k<col.length;k+=3){let r=src[k],gg=src[k+1],bb=src[k+2];r+=(STRAW.r-r)*a;gg+=(STRAW.g-gg)*a;bb+=(STRAW.b-bb)*a;r+=(BROWN.r-r)*b;gg+=(BROWN.g-gg)*b;bb+=(BROWN.b-bb)*b;col[k]=r;col[k+1]=gg;col[k+2]=bb}
    c.mesh.instanceColor.needsUpdate=true}
  }
  e.ks=ks;e.g=g;e.f=f;e.tint=a+b;
 }
 function wetSoil(e,mojado,regando){
  const show=mojado!=null||regando;e.wet.visible=show;if(!show)return;
  const m=Math.max(0,Math.min(1,mojado??.5)),scale=regando?1.15:.45+.55*m;
  e.wet.material.opacity=.1+.45*m;
  if(Math.abs(scale-e.wetScale)>.03){const arr=e.wet.instanceMatrix.array,base=e.wetBase;
   for(let i=0;i<e.wet.count;i++){const o=i*16;for(let k=0;k<16;k++)arr[o+k]=base[o+k];arr[o]*=scale;arr[o+2]*=scale;arr[o+8]*=scale;arr[o+10]*=scale}
   e.wet.instanceMatrix.needsUpdate=true;e.wetScale=scale}
 }
 /* Tuberías por las que pasa el agua: camino desde la bomba hasta cada zona que riega (búsqueda en anchura). */
 function pipesTo(zones){
  const pump=state.project.nodos.find(n=>n.tipo==='bomba');if(!pump||!zones.length)return new Map();
  const adj=new Map();for(const p of state.project.tuberias){for(const [a,b,d] of [[p.desde,p.hasta,1],[p.hasta,p.desde,-1]]){if(!adj.has(a))adj.set(a,[]);adj.get(a).push([b,p.id,d])}}
  const parent=new Map([[pump.id,null]]),queue=[pump.id];
  while(queue.length){const n=queue.shift();for(const [m,pid,d] of adj.get(n)||[])if(!parent.has(m)){parent.set(m,[n,pid,d]);queue.push(m)}}
  const used=new Map();for(const z of zones){let k=z;while(parent.get(k)){const [prev,pid,d]=parent.get(k);used.set(pid,d);k=prev}}
  return used;
 }
 function setTank(level){tankLevel=level;if(!water)return;water.scale.y=level;water.position.y=waterBase+waterHeight*level/2;if(gauge){gauge.scale.y=level;gauge.position.y=waterBase+waterHeight*level/2}}
 /* Hierba por el terreno libre: fuera de las zonas y lejos de los equipos. */
 function grass(){
  clear(decor);if(!ENV||style!=='realista'||quality!=='alta')return;
  const local=!!model.terreno_local,[x0,z0,x1,z1]=local?[0,0,model.terreno_local.largo_m,model.terreno_local.ancho_m]:model.limites_m;
  const border=local?null:state.project.limite.map(c=>G.local(c,model.marco)),zones=state.project.nodos.filter(n=>n.tipo==='zona'&&n.poligono?.length>2).map(n=>n.poligono.map(c=>G.local(c,model.marco)));
  const nodes=state.project.nodos.map(n=>G.local(n.coordenadas,model.marco)),area=(x1-x0)*(z1-z0),want=Math.min(2500,Math.round(area/5)),r=ENV.random(Math.round(area)+zones.length),pts=[];
  for(let k=0;k<want*3&&pts.length<want;k++){const p=[x0+r()*(x1-x0),z0+r()*(z1-z0)];
   if(G.height(...p,model)===null||border&&!G.contains(p,border)||zones.some(z=>G.contains(p,z))||nodes.some(q=>Math.hypot(q[0]-p[0],q[1]-p[1])<unit*2.5))continue;pts.push(p)}
  ENV.tufts(decor,pts,(x,z)=>y(x,z)-.02,Math.round(area),Math.max(1,unit*.7));
 }
 function updateWater(){
  if(!state)return;
  const cfg=state.project.escenario||{},rows=state.result?.principal?.historial,row=telemetryRow||rows?.[Math.min(historyIndex,rows.length-1)],vol=row?.deposito_m3??(cfg.agua_m3??8);
  // El nivel del depósito va hacia su valor con suavidad (frame); sin animaciones, de golpe.
  if(water){tankTarget=Math.max(.001,Math.min(1,vol/(cfg.capacidad_m3||10)));if(tankLevel===null||reducedMotion.matches)setTank(tankTarget)}
  // Suelo más oscuro cuanto más húmedo; se riega la zona activa del instante. Con la humedad superpuesta
  // (Gemelo o Comparar estrategias) el suelo parte de un tono neutro para no mezclarla con el semáforo de presión.
  for(const soil of zoneSoils){const zone=row?.zonas?.[soil.id],h=zone?.humedad_pct,wet=zone?.mojado!=null?zone.mojado:h==null?(row?.bomba_activa?.25:0):Math.max(0,Math.min(1,(h-15)/45));soil.mesh.material.color.copy(telemetryRow&&soil.neutral?soil.neutral:soil.mesh.userData.base).multiplyScalar(1-.38*wet)}
  // Plantas, suelo húmedo, goteo y agua en las tuberías. Sin indicación por zona, con la bomba en marcha riegan todas.
  const regando=[];
  for(const [id,e] of zonePlants){const z=row?.zonas?.[id],reg=!!(z&&(z.regando??(telemetryRow?false:row?.bomba_activa)));if(reg)regando.push(id);
   const ks=telemetryRow&&z?.ks!=null?z.ks:1,g=telemetryRow&&z?.crecimiento!=null?z.crecimiento:1;
   if(Math.abs(ks-e.ks)>.02||Math.abs(g-e.g)>.02||(ks===1&&e.ks!==1)||(g===1&&e.g!==1))shapePlants(e,ks,g);
   wetSoil(e,telemetryRow?z?.mojado??null:null,reg);e.drip.visible=reg&&quality==='alta'}
  if(row?.bomba_activa&&!regando.length&&!telemetryRow)for(const n of state.project.nodos)if(n.tipo==='zona')regando.push(n.id);
  const used=row?.bomba_activa||regando.length?pipesTo(regando):new Map();
  for(const p of flowPipes){const d=used.get(p.id);p.mesh.visible=!!d;p.dir=d||1}
  flowActive=used.size>0;dripActive=regando.length>0&&quality==='alta';
  // Etiquetas: humedad si hay superposición; presión calculada en los demás pasos (no en el Gemelo sin superposición).
  const view=document.body.dataset.view;
  for(const item of labels){const zone=row?.zonas?.[item.id];let extra='';
   if(zone)extra=zone.texto||(zone.humedad_pct!=null?fmt(zone.humedad_pct,1)+' %':telemetryRow?'sin señal':zone.presion_bar!=null&&view!=='gemelo'?fmt(zone.presion_bar,1)+' bar':'');
   item.el.textContent=item.baseText+(extra?' · '+extra:'');item.el.dataset.alerta=zone?.alerta||'';item.el.classList.toggle('connection-origin',state.mode==='tuberia'&&state.startNode===item.id);item.el.classList.toggle('connection-target',state.mode==='tuberia'&&state.startNode!==item.id&&state.project.nodos.some(n=>n.id===item.id&&n.tipo!=='deposito'))}
  host.dataset.water=String(vol);host.dataset.pumping=String(!!row?.bomba_activa);renderNeeded=true;
 }
 window.addEventListener('vista-cambiada',()=>{if(state)updateWater()});
 function animateCamera(target,position){
  if(reducedMotion.matches){cameraTween=null;orbit.target.copy(target);camera.position.copy(position);camera.lookAt(target);orbit.update();renderNeeded=true;return}
  cameraTween={start:performance.now(),target:target.clone(),position:position.clone(),fromTarget:orbit.target.clone(),fromPosition:camera.position.clone()};renderNeeded=true;
 }
 function view(kind='general'){
  if(!model)return;
  if(kind==='in'||kind==='out'){const position=camera.position.clone().sub(orbit.target).multiplyScalar(kind==='in'?.8:1.25).add(orbit.target);animateCamera(orbit.target,position);return}
  if(kind==='focus'){
   const n=state.project.nodos.find(n=>n.id===state.selected);if(!n)return;
   const p=p3(n.coordenadas);let distance=unit*17;
   if(n.poligono?.length){const pts=n.poligono.map(c=>G.local(c,model.marco));distance=Math.max(20,...pts.map(a=>Math.hypot(a[0]-p.x,a[1]-p.z)))*2}
   distance=Math.max(distance,orbit.minDistance);animateCamera(p,p.clone().add(new T.Vector3(distance*.55,distance*.65,distance*.75)));return;
  }
  const b=model.limites_m,cx=(b[0]+b[2])/2,cz=(b[1]+b[3])/2,h=y(cx,cz),target=new T.Vector3(cx,h*.5,cz);
  const scale=span/Math.min(1.3,camera.aspect||1)*1.15,position=new T.Vector3();
  if(kind==='planta'){const heading=camera.position.clone().sub(orbit.target);heading.y=0;if(heading.lengthSq()<1e-10)heading.set(0,0,1);heading.normalize();position.set(cx+heading.x*.01,h+scale*1.75,cz+heading.z*.01)}
  else if(kind==='frente')position.set(cx,h+scale*.6,cz+scale*1.7);
  else position.set(cx+scale*1.05,h+scale*1.05,cz+scale*1.25);
  animateCamera(target,position);
 }
 function freezeView(){
  cameraTween=null;const position=camera.position.clone(),target=orbit.target.clone(),damping=orbit.enableDamping;
  orbit.enableDamping=false;orbit.update();camera.position.copy(position);orbit.target.copy(target);orbit.update();orbit.enableDamping=damping;renderNeeded=true;
 }
 function drawingAngle(){camera.updateMatrixWorld();const e=camera.matrixWorld.elements;return (Math.atan2(-e[2],e[0])*180/Math.PI+360)%360}
 function updateCursor(){
  host.dataset.tool=state?.mode||'select';
  canvas.style.cursor=state?.mode==='select'||spaceHeld?'grab':'crosshair';
 }
 function resize(){const w=host.clientWidth,h=host.clientHeight;if(!w||!h)return;renderer.setSize(w,h,false);camera.aspect=w/h;camera.updateProjectionMatrix();renderNeeded=true}
 new ResizeObserver(resize).observe(host);orbit.addEventListener('change',()=>{renderNeeded=true});
 function update(next){
  if(state&&state.mode!==next.mode&&(drag||shapeGesture))cancelInteraction(false);state=next;model=state.project.maqueta;if(!model)return;
  const newLand=JSON.stringify([model,state.project.limite,exag,style]),first=!cameraInitialized;span=Math.max(model.limites_m[2]-model.limites_m[0],model.limites_m[3]-model.limites_m[1]);relief=model.estado==='estimado'?model.cota_max_m-model.cota_min_m:0;unit=Math.min(10,Math.max(.7,span/130));
  if(newLand!==landKey){landKey=newLand;buildLand();contentKey='';overlayKey='';
   const b=model.limites_m,cx=(b[0]+b[2])/2,cz=(b[1]+b[3])/2;
   // Sin gemelo, sol de media tarde: sombras largas que leen bien el relieve y los bancales (applySun).
   sky?.fit(span,{x:cx,z:cz});cloudFx?.fit(span,{x:cx,z:cz});
   rainFx?.fit({x0:cx-span*.75,x1:cx+span*.75,z0:cz-span*.75,z1:cz+span*.75,y0:-relief*exag-1,y1:span*.5+relief*exag});
   Object.assign(sun.shadow.camera,{left:-span*.8,right:span*.8,top:span*.8,bottom:-span*.8,near:1,far:span*4+relief*exag});sun.shadow.camera.updateProjectionMatrix();camera.far=span*25+1000;camera.updateProjectionMatrix();orbit.minDistance=Math.max(span*.12,relief*exag*4);orbit.maxDistance=Math.max(span*8,orbit.minDistance*2)}
  const key=JSON.stringify([state.project.nodos,state.project.tuberias,state.project.escenario,state.result?.id||null]);
  if(key!==contentKey){contentKey=key;buildContent();overlayKey=''}
  const ov=JSON.stringify([state.selected,state.mode,state.draft]);if(ov!==overlayKey){overlayKey=ov;buildOverlays()}
  const id=state.result?.id||null;if(id!==historyId){historyId=id;historyIndex=0}updateWater();applySun();
  if(first){cameraInitialized=true;resize();view()}
  updateCursor();sun.shadow.needsUpdate=true;renderer.shadowMap.needsUpdate=true;renderNeeded=true;
  host.dataset.ready='true';host.dataset.plants=String(plantCount);
 }
 function atEvent(event){world.updateMatrixWorld(true);const r=canvas.getBoundingClientRect();pointer.set((event.clientX-r.left)/r.width*2-1,-(event.clientY-r.top)/r.height*2+1);camera.updateMatrixWorld();ray.setFromCamera(pointer,camera)}
 function terrainHit(event){atEvent(event);return ray.intersectObject(terrainMesh,false)[0]?.point||null}
 function picked(event,endpointsOnly=false){atEvent(event);const hits=ray.intersectObjects([...overlays.children,...pickTargets],true);for(const hit of hits){let object=hit.object,endpoint=false;while(object&&object!==world){if(object.userData.endpoint)endpoint=true;if(object.userData.id){if(endpointsOnly&&object.userData.tipo==='tuberia')break;return {...object.userData,object}}object=object.parent}}return null}
 function clearPreview(){clear(preview);shapeFootprint=null;bridge.shapePreview?.(null);renderNeeded=true}
 function previewRectangle(poly){
  clearPreview();if(!poly)return null;const info=G.rectangleInfo(poly);if(!info)return null;
  const outer=state.project.limite.map(c=>G.local(c,model.marco)),valid=G.within(poly,outer)&&poly.every(c=>G.height(...c,model)!==null);
  const color=valid?'#a5e6b1':'#f3a39a',fill=patch(poly,color,preview,new T.Vector3(),.32);fill.material.transparent=true;fill.material.opacity=.26;fill.material.depthWrite=false;fill.castShadow=false;
  const points=poly.map(c=>new T.Vector3(c[0],y(...c)+.65,c[1]));points.push(points[0].clone());line(points,color,preview,Math.max(.12,unit*.09));
  shapeFootprint={...info,valid,poly};bridge.shapePreview?.(shapeFootprint);renderNeeded=true;return shapeFootprint;
 }
 function rectangleAt(point,options,event){
  if(options.placement==='fixed')return G.rectangle(point,options.width,options.depth,options.angle);
  return G.rectangleFromDrag(shapeGesture.start,point,{...options,square:false});
 }
 function cancelInteraction(redraw=true){
  const id=shapeGesture?.pointerId||drag?.pointerId;
  if(id!==undefined&&host.hasPointerCapture(id))host.releasePointerCapture(id);
  shapeGesture=null;if(drag?.group)drag.group.position.copy(drag.original);drag=null;down=null;orbit.enabled=true;clearPreview();
  if(redraw&&state){contentKey='';overlayKey='';update(state)}
 }
 function commitRectangle(poly,options,event){
  const footprint=poly&&previewRectangle(poly);
  if(!footprint){clearPreview();bridge.notice?.('Arrastra para dar tamaño a la zona. El lado mínimo es 0,5 m.',true);return}
  const {valid}=footprint;clearPreview();
  if(!valid){bridge.notice?.('La zona debe quedar dentro del contorno de la finca. Prueba una zona más pequeña o cambia su posición.',true);return}
  bridge.createZone(poly.map(c=>G.geografica(...c,model.marco)),'rectangulo');
 }
 host.addEventListener('pointerdown',event=>{
  if(!state||!active)return;cameraTween=null;
  if(event.button===2&&!down)clearPreview();
  if(event.button!==0||event.target.closest('button[data-farm-node]'))return;
  if(down&&down.pointerId!==event.pointerId){cancelInteraction();return}
  canvas.focus({preventScroll:true});down={x:event.clientX,y:event.clientY,pointerId:event.pointerId};
  if(state.mode==='zona'&&!spaceHeld){
   event.preventDefault();event.stopImmediatePropagation();const ground=terrainHit(event);if(!ground){down=null;return}
   const options=bridge.shapeOptions();orbit.enabled=false;host.setPointerCapture(event.pointerId);
   shapeGesture={start:[ground.x,ground.z],options,pointerId:event.pointerId};
   if(options.placement==='fixed')previewRectangle(rectangleAt([ground.x,ground.z],options,event));return;
  }
  if(state.mode!=='select'||event.shiftKey||event.ctrlKey||event.metaKey||spaceHeld)return;
  const hit=picked(event),n=state.project.nodos.find(n=>n.id===hit?.id),ground=terrainHit(event);
  if(hit&&ground&&(hit.handle||n&&(n.tipo!=='zona'||state.selected===n.id))){
   event.stopImmediatePropagation();orbit.enabled=false;host.setPointerCapture(event.pointerId);
   drag={hit,ground:ground.clone(),moved:false,delta:new T.Vector3(),pointerId:event.pointerId,group:hit.handle?hit.object:nodeGroups.get(hit.id),original:(hit.handle?hit.object:nodeGroups.get(hit.id)).position.clone()};
  }
 },true);
 host.addEventListener('pointermove',event=>{
  if(!state||!active)return;
  if(shapeGesture){event.stopImmediatePropagation();const ground=terrainHit(event);if(ground)previewRectangle(rectangleAt([ground.x,ground.z],shapeGesture.options,event));return}
  if(state.mode==='zona'&&bridge.shapeOptions().placement==='fixed'&&!down&&!event.buttons){const ground=terrainHit(event);if(ground){const o=bridge.shapeOptions();previewRectangle(G.rectangle([ground.x,ground.z],o.width,o.depth,o.angle))}return}
  if(!drag)return;event.stopImmediatePropagation();const p=terrainHit(event);if(!p)return;
  if(Math.hypot(event.clientX-down.x,event.clientY-down.y)>4)drag.moved=true;
  drag.delta.copy(p).sub(drag.ground);drag.group.position.copy(drag.original).add(drag.delta);
  const n=state.project.nodos.find(n=>n.id===drag.hit.id);
  if(n?.forma&&drag.hit.handle){const local=n.poligono.map(c=>G.local(c,model.marco)),old=local[drag.hit.vertex];previewRectangle(G.resizeRectangle(local,drag.hit.vertex,[old[0]+drag.delta.x,old[1]+drag.delta.z],false))}
  renderNeeded=true;
 },true);
 host.addEventListener('pointerup',event=>{
  if(!state||!down||event.button!==0||event.pointerId!==down.pointerId)return;
  if(shapeGesture){
   event.stopImmediatePropagation();const session=shapeGesture,p=terrainHit(event),poly=p?rectangleAt([p.x,p.z],session.options,event):null;
   shapeGesture=null;down=null;orbit.enabled=true;if(host.hasPointerCapture(event.pointerId))host.releasePointerCapture(event.pointerId);
   commitRectangle(poly,session.options,event);return;
  }
  const old=drag;drag=null;clearPreview();
  if(old){event.stopImmediatePropagation();orbit.enabled=true;if(host.hasPointerCapture(event.pointerId))host.releasePointerCapture(event.pointerId);
   if(old.moved){const n=state.project.nodos.find(n=>n.id===old.hit.id),pipe=state.project.tuberias.find(p=>p.id===old.hit.id);const coord=old.hit.handle?(n?.poligono||pipe?.coordenadas)[old.hit.vertex]:n.coordenadas;const start=G.local(coord,model.marco),c=G.geografica(start[0]+old.delta.x,start[1]+old.delta.z,model.marco);bridge.move(old.hit.id,c,old.hit.handle?old.hit.vertex:null)}
   else bridge.nodeClick(old.hit.id);down=null;if(old.moved)contentKey='';overlayKey='';update(state);return;
  }
  if(Math.hypot(event.clientX-down.x,event.clientY-down.y)<5&&!spaceHeld&&state.mode!=='zona'){
   const hit=picked(event,state.mode==='tuberia');
   if(hit&&(state.mode==='select'||state.mode==='tuberia'&&state.project.nodos.some(n=>n.id===hit.id)))bridge.nodeClick(hit.id);
   else{const p=terrainHit(event);if(p)bridge.groundClick(G.geografica(p.x,p.z,model.marco))}
  }down=null;
 },true);
 host.addEventListener('pointercancel',()=>cancelInteraction());
 host.addEventListener('lostpointercapture',event=>{if(shapeGesture?.pointerId===event.pointerId||drag?.pointerId===event.pointerId)cancelInteraction()});
 host.addEventListener('pointerleave',()=>{if(!down)clearPreview()});
 host.addEventListener('contextmenu',event=>event.preventDefault());
 host.addEventListener('wheel',()=>{cameraTween=null},{capture:true,passive:true});
 canvas.addEventListener('keydown',event=>{if(event.code==='Space'){event.preventDefault();spaceHeld=true;updateCursor()}});
 document.addEventListener('keyup',event=>{if(event.code==='Space'){spaceHeld=false;updateCursor()}});
 window.addEventListener('blur',()=>{spaceHeld=false;cancelInteraction();updateCursor()});
 function drawLabels(){
  const w=host.clientWidth,h=host.clientHeight,occupied=[];
  // Prioridad al solaparse: seleccionado, después los destinos válidos de la herramienta activa (p. ej. la bomba al trazar una tubería).
  const rank=item=>(item.id===state.selected?2:0)+(item.el.classList.contains('connection-target')?1:0);
  const ordered=[...labels].sort((a,b)=>rank(b)-rank(a));
  for(const item of ordered){const p=item.position.clone();if(drag&&item.id===drag.hit.id)p.add(drag.delta);p.project(camera);const visible=p.z<=1&&p.x>=-1&&p.x<=1&&p.y>=-1&&p.y<=1;item.el.hidden=!visible;if(!visible)continue;
   const x=(p.x+1)*w/2,y=(-p.y+1)*h/2;item.el.style.transform=`translate(-50%,-100%) translate(${x}px,${y}px)`;
   const rect={x:x-item.el.offsetWidth/2,y:y-item.el.offsetHeight,w:item.el.offsetWidth,h:item.el.offsetHeight};
   if(rank(item)<2&&occupied.some(r=>rect.x<r.x+r.w+4&&rect.x+rect.w+4>r.x&&rect.y<r.y+r.h+3&&rect.y+rect.h+3>r.y)){item.el.hidden=true;continue}occupied.push(rect);
  }
 }
 let previous=0;function frame(t){requestAnimationFrame(frame);if(!active||!model||!host.clientWidth)return;const dt=Math.min(.05,(t-previous)/1000||0);previous=t;
  if(cameraTween){const k=Math.min(1,(t-cameraTween.start)/260),e=1-Math.pow(1-k,3);orbit.target.lerpVectors(cameraTween.fromTarget,cameraTween.target,e);camera.position.lerpVectors(cameraTween.fromPosition,cameraTween.position,e);renderNeeded=true;if(k===1)cameraTween=null}
  orbit.update();
  const on=host.dataset.pumping==='true';if(rotor&&on){rotor.rotation.x+=dt*4;renderNeeded=true}
  if(water&&tankTarget!==null&&tankLevel!==null&&Math.abs(tankTarget-tankLevel)>.0005){setTank(tankLevel+(tankTarget-tankLevel)*(1-Math.exp(-dt/.4)));renderNeeded=true}
  // Lluvia, agua por las tuberías, goteo y ondas: se dibuja sin parar solo mientras algo se mueve.
  animating=false;
  if(!reducedMotion.matches){
   if(rainFx?.step(dt,wind))animating=true;
   cloudFx?.step(dt,Math.hypot(...wind));
   if(flowActive){for(const p of flowPipes)if(p.mesh.visible)p.tex.offset.x-=dt*1.1*p.dir;animating=true}
   if(dripActive){const k=.45+.35*Math.sin(t/140);for(const e of zonePlants.values())if(e.drip.visible){e.drip.material.opacity=k;e.drip.position.y=-.06*((t/600)%1)}animating=true}
   if(water&&on&&water.material.normalMap){water.material.normalMap.offset.x+=dt*.04;water.material.normalMap.offset.y+=dt*.025;animating=true}
  }
  if(animating){renderNeeded=true;stats.sum+=dt;stats.n++;
   // Calidad automática: si el dibujo va lento (más de 40 ms por fotograma durante 3 s), se pasa a «ligera».
   if(stats.sum>3){if(quality==='alta'&&stats.sum/stats.n>.04){autoQuality=true;setQuality('ligera');host.dispatchEvent(new CustomEvent('calidad-automatica',{detail:'ligera',bubbles:true}))}stats.sum=0;stats.n=0}}
  if(renderNeeded){renderer.render(scene,camera);drawLabels();renderNeeded=false}
 }requestAnimationFrame(frame);
 function setQuality(v){
  if(!['alta','ligera'].includes(v)||v===quality)return;quality=v;host.dataset.calidad=v;
  const size=v==='alta'?2048:1024;sun.shadow.mapSize.set(size,size);sun.shadow.map?.dispose();sun.shadow.map=null;
  if(state){contentKey='';update(state)}
 }
 function setAmbiente(a){ambient=a&&Number.isFinite(+a.lat)&&Number.isFinite(+a.lon)&&a.ts?a:null;applySun()}
 function leafInfo(){const out={};for(const [id,e] of zonePlants){const c=e.canopy[0];let r=0,g=0,b=0,n=0;if(c?.mesh.instanceColor){const a=c.mesh.instanceColor.array;for(let k=0;k<a.length;k+=3){r+=a[k];g+=a[k+1];b+=a[k+2];n++}}
  out[id]={rojo:n?+(r/n).toFixed(3):null,verde:n?+(g/n).toFixed(3):null,azul:n?+(b/n).toFixed(3):null,escala:+e.f.toFixed(3),ks:e.ks,suelo_humedo:e.wet.visible?+e.wet.material.opacity.toFixed(2):0,goteo:e.drip.visible}}return out}
 function download(name,blob){const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),2000)}
 function exportModel(){
  const snapshot=new T.Group();snapshot.name='Finca';snapshot.userData=structuredClone(world.userData);snapshot.add(land.clone(true),content.clone(true));
  return new Promise((resolve,reject)=>new T.GLTFExporter().parse(snapshot,data=>{download('finca_riego.glb',new Blob([data],{type:'model/gltf-binary'}));resolve()},reject,{binary:true,onlyVisible:true}));
 }
 function screenshot(){renderer.render(scene,camera);canvas.toBlob(blob=>{if(blob)download('maqueta_finca.png',blob)},'image/png')}
 function screen(c,lift=0){const p=p3(c,lift);camera.updateMatrixWorld();p.project(camera);return {x:(p.x+1)*host.clientWidth/2,y:(-p.y+1)*host.clientHeight/2,visible:p.z<1&&Math.abs(p.x)<1&&Math.abs(p.y)<1}}
 return {update,view,resize,freezeView,drawingAngle,cancelInteraction,setActive(value){active=value;if(!value){cameraTween=null;cancelInteraction(false)}if(value){resize();renderNeeded=true}},
  setExaggeration(v){freezeView();exag=v;landKey='';update(state)},
  setStyle(v){if(v===style||!['realista','cotas'].includes(v))return;style=v;landKey='';contentKey='';if(state)update(state)},getStyle:()=>style,
  setTelemetry(row){telemetryRow=row;updateWater()},setTime(index){historyIndex=index;updateWater()},exportModel,screenshot,screen,
  setAmbiente,setQuality,getQuality:()=>quality,
  ambiente:()=>({sol:+lightInfo.el.toFixed(1),dia:+lightInfo.day.toFixed(2),lluvia:rainFx?.count()||0,nubes:!!cloudFx?.obj.visible,
   tuberias_con_agua:flowPipes.filter(p=>p.mesh.visible).map(p=>p.id),plantas:leafInfo(),deposito:tankLevel,objetivo_deposito:tankTarget,
   calidad:quality,calidad_automatica:autoQuality,animando:animating,hierba:decor.children[0]?.count||0}),
  info:()=>({ready:!!model,active,plants:plantCount,selected:state?.selected,mode:state?.mode,terrain:model?.estado,grid:model?.n,geometries:renderer.info.memory.geometries,unit,exaggeration:exag,water:Number(host.dataset.water),pumping:host.dataset.pumping==='true',camera:camera.position.toArray(),target:orbit.target.toArray(),cameraAnimating:!!cameraTween,preview:shapeFootprint?{width:shapeFootprint.width,depth:shapeFootprint.depth,valid:shapeFootprint.valid}:null})};
}
window.FincaMaqueta={create};
})();
