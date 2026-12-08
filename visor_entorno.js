/* Entorno realista de la maqueta: cielo, luz, texturas procedurales, alrededores y equipos.
   Todo se genera en el navegador, sin imágenes ni servicios externos. */
(()=>{
'use strict';
const T=window.THREE3D;
if(!T)return;

/* Aleatorio reproducible: la misma finca se dibuja siempre igual. */
function random(seed=1){let a=seed>>>0;return()=>{a=a+0x6D2B79F5|0;let t=Math.imul(a^a>>>15,1|a);t=t+Math.imul(t^t>>>7,61|t)^t;return((t^t>>>14)>>>0)/4294967296}}
const textures=new Map();
function texture(key,size,draw,options={}){
 if(textures.has(key))return textures.get(key);
 const canvas=document.createElement('canvas');canvas.width=canvas.height=size;
 const g=canvas.getContext('2d');draw(g,size,random(key.length*7919+size));
 const tex=new T.CanvasTexture(canvas);
 tex.colorSpace=options.data?T.NoColorSpace:T.SRGBColorSpace;
 tex.wrapS=tex.wrapT=T.RepeatWrapping;tex.anisotropy=8;tex.needsUpdate=true;
 textures.set(key,tex);return tex;
}
/* Ruido de valor suave (0..1) para variaciones de tono a gran escala. */
function valueNoise(seed){const r=random(seed),n=256,grid=Array.from({length:n*n},()=>r());const at=(i,j)=>grid[((j%n+n)%n)*n+((i%n+n)%n)],s=t=>t*t*(3-2*t);
 return(x,y)=>{const i=Math.floor(x),j=Math.floor(y),fx=s(x-i),fy=s(y-j);return at(i,j)*(1-fx)*(1-fy)+at(i+1,j)*fx*(1-fy)+at(i,j+1)*(1-fx)*fy+at(i+1,j+1)*fx*fy}}
function speckle(g,s,r,count,colors,min=.5,max=2.2){for(let i=0;i<count;i++){g.fillStyle=colors[Math.floor(r()*colors.length)];const w=min+r()*(max-min);g.fillRect(r()*s,r()*s,w,w)}}
function blotches(g,s,r,count,colors,radius){for(let i=0;i<count;i++){const x=r()*s,y=r()*s,rad=radius*(.4+r());const grad=g.createRadialGradient(x,y,0,x,y,rad);grad.addColorStop(0,colors[Math.floor(r()*colors.length)]);grad.addColorStop(1,'rgba(0,0,0,0)');g.fillStyle=grad;
 for(const dx of [-s,0,s])for(const dy of [-s,0,s]){g.save();g.translate(dx,dy);g.fillRect(x-rad,y-rad,rad*2,rad*2);g.restore()}}}

/* Mapa de normales a partir del brillo de una textura (Sobel): da relieve a la hierba, los terrones o la piedra. */
const normals=new Map();
function normalOf(name,strength=2.2){
 const key=name+'|'+strength;if(normals.has(key))return normals.get(key);
 const src=TEX[name]().image,s=src.width,d=src.getContext('2d').getImageData(0,0,s,s).data,h=new Float32Array(s*s);
 for(let i=0;i<s*s;i++)h[i]=(d[i*4]*.3+d[i*4+1]*.59+d[i*4+2]*.11)/255;
 const out=document.createElement('canvas');out.width=out.height=s;const g=out.getContext('2d'),img=g.createImageData(s,s),o=img.data;
 const at=(x,y)=>h[((y+s)%s)*s+((x+s)%s)];
 for(let y=0;y<s;y++)for(let x=0;x<s;x++){
  const dx=at(x+1,y-1)+2*at(x+1,y)+at(x+1,y+1)-at(x-1,y-1)-2*at(x-1,y)-at(x-1,y+1);
  const dy=at(x-1,y+1)+2*at(x,y+1)+at(x+1,y+1)-at(x-1,y-1)-2*at(x,y-1)-at(x+1,y-1);
  const nx=-dx*strength,ny=dy*strength,l=Math.hypot(nx,ny,1),k=(y*s+x)*4;
  o[k]=(nx/l*.5+.5)*255;o[k+1]=(ny/l*.5+.5)*255;o[k+2]=(1/l*.5+.5)*255;o[k+3]=255}
 g.putImageData(img,0,0);
 const tex=new T.CanvasTexture(out);tex.colorSpace=T.NoColorSpace;tex.wrapS=tex.wrapT=T.RepeatWrapping;tex.anisotropy=8;tex.needsUpdate=true;
 normals.set(key,tex);return tex;
}
function tiled(name,rx,ry){const t=TEX[name]().clone();t.needsUpdate=true;t.repeat.set(rx,ry);
 const n=normalOf(name).clone();n.needsUpdate=true;n.repeat.set(rx,ry);n.userData={disposable:true};
 t.userData={disposable:true,normal:n};return t}
const TEX={
 /* Césped de secano: unos 6 m por repetición. */
 grass:()=>texture('grass',512,(g,s,r)=>{
  g.fillStyle='#6d8a43';g.fillRect(0,0,s,s);
  blotches(g,s,r,40,['rgba(140,150,70,.16)','rgba(70,105,45,.16)','rgba(160,140,80,.12)'],70);
  for(let i=0;i<9000;i++){const x=r()*s,y=r()*s,l=2+r()*5,a=-Math.PI/2+(r()-.5)*.9;
   g.strokeStyle=['#5b7a35','#7d9b4c','#8fa957','#4e6b2e','#9a9b5a','#6f8f3f'][Math.floor(r()*6)];g.lineWidth=.8+r()*.8;
   g.beginPath();g.moveTo(x,y);g.lineTo(x+Math.cos(a)*l,y+Math.sin(a)*l);g.stroke()}
 }),
 /* Prado exterior, algo más seco. */
 meadow:()=>texture('meadow',512,(g,s,r)=>{
  g.fillStyle='#7f8f4c';g.fillRect(0,0,s,s);
  blotches(g,s,r,60,['rgba(110,130,60,.16)','rgba(170,155,95,.14)','rgba(95,110,55,.14)'],90);
  for(let i=0;i<7000;i++){const x=r()*s,y=r()*s,l=2+r()*4,a=-Math.PI/2+(r()-.5);
   g.strokeStyle=['#727a40','#9b9a5c','#a8a066','#5f6d35','#b3a873'][Math.floor(r()*5)];g.lineWidth=.8;
   g.beginPath();g.moveTo(x,y);g.lineTo(x+Math.cos(a)*l,y+Math.sin(a)*l);g.stroke()}
 }),
 /* Tierra de labor con surcos horizontales: 8 surcos por repetición. */
 furrows:()=>texture('furrows',512,(g,s,r)=>{
  const rows=8,h=s/rows;
  for(let k=0;k<rows;k++){const grad=g.createLinearGradient(0,k*h,0,(k+1)*h);
   grad.addColorStop(0,'#5a3f27');grad.addColorStop(.3,'#8a6643');grad.addColorStop(.55,'#9b7650');grad.addColorStop(.8,'#6d4d31');grad.addColorStop(1,'#4f3621');
   g.fillStyle=grad;g.fillRect(0,k*h,s,h)}
  speckle(g,s,r,9000,['#3e2a19','#a7845c','#7b5a3a','#b79a74','#5b4029'],.6,2.4);
  for(let i=0;i<180;i++){g.fillStyle=['#c5b296','#8d8478','#d8cdb8'][Math.floor(r()*3)];g.beginPath();g.ellipse(r()*s,r()*s,1+r()*2.2,1+r()*1.6,r()*3,0,7);g.fill()}
 }),
 /* Tierra suelta para caminos y barbecho. */
 dirt:()=>texture('dirt',512,(g,s,r)=>{
  g.fillStyle='#a58a63';g.fillRect(0,0,s,s);
  blotches(g,s,r,50,['rgba(120,95,65,.45)','rgba(190,170,135,.4)','rgba(140,115,80,.35)'],60);
  speckle(g,s,r,14000,['#8a7050','#c2a983','#76603f','#d6c4a2','#9a7f5a'],.6,2.6);
  for(let i=0;i<400;i++){g.fillStyle=['#d9cdb4','#9d9283','#bfb09a','#7c7366'][Math.floor(r()*4)];g.beginPath();g.ellipse(r()*s,r()*s,1.2+r()*3,1+r()*2,r()*3,0,7);g.fill()}
 }),
 /* Muro de piedra seca de los bancales. Una repetición ≈ 1,5 m. */
 stone:()=>texture('stone',512,(g,s,r)=>{
  g.fillStyle='#4a4033';g.fillRect(0,0,s,s);
  let y=0;while(y<s){const h=34+r()*30;let x=-r()*40;
   while(x<s){const w=50+r()*70,tone=110+r()*70,warm=r()*25;
    g.fillStyle=`rgb(${tone+warm},${tone+warm*.6},${tone-10})`;
    g.beginPath();g.roundRect(x+3,y+3,w-6,h-6,10+r()*8);g.fill();
    g.fillStyle='rgba(255,255,255,.07)';g.beginPath();g.roundRect(x+6,y+5,w-14,(h-10)*.4,8);g.fill();
    g.fillStyle='rgba(0,0,0,.12)';g.beginPath();g.roundRect(x+6,y+h*.55,w-12,h*.35,8);g.fill();
    x+=w}
   y+=h}
  speckle(g,s,r,5000,['rgba(0,0,0,.18)','rgba(255,255,255,.12)','rgba(90,110,60,.25)'],.6,2);
 }),
 /* Chapa ondulada galvanizada del depósito. */
 corrugated:()=>texture('corrugated',256,(g,s,r)=>{
  const bands=16,w=s/bands;
  for(let k=0;k<bands;k++){const grad=g.createLinearGradient(k*w,0,(k+1)*w,0);
   grad.addColorStop(0,'#8c949a');grad.addColorStop(.25,'#d6dde1');grad.addColorStop(.5,'#b3bbc0');grad.addColorStop(.8,'#7b838a');grad.addColorStop(1,'#8c949a');
   g.fillStyle=grad;g.fillRect(k*w,0,w,s)}
  for(let y=0;y<s;y+=s/4){g.fillStyle='rgba(60,65,70,.5)';g.fillRect(0,y,s,1.5)}
  speckle(g,s,r,700,['rgba(120,90,60,.18)','rgba(255,255,255,.18)'],1,3);
 }),
 /* Rayas de agua que avanzan por las tuberías (canal alfa). */
 flow:()=>texture('flow',128,(g,s)=>{g.clearRect(0,0,s,s);for(let k=0;k<2;k++){const x=k*s/2,grad=g.createLinearGradient(x,0,x+s*.32,0);
  grad.addColorStop(0,'rgba(140,215,255,0)');grad.addColorStop(.6,'rgba(170,228,255,.95)');grad.addColorStop(1,'rgba(220,245,255,0)');g.fillStyle=grad;g.fillRect(x,0,s*.32,s)}}),
 /* Ondas suaves para la superficie del agua. */
 ripple:()=>texture('ripple',256,(g,s,r)=>{g.fillStyle='#808080';g.fillRect(0,0,s,s);blotches(g,s,r,90,['rgba(255,255,255,.22)','rgba(0,0,0,.2)'],26)}),
 concrete:()=>texture('concrete',256,(g,s,r)=>{
  g.fillStyle='#b9b5ac';g.fillRect(0,0,s,s);
  blotches(g,s,r,30,['rgba(150,145,135,.4)','rgba(210,205,195,.35)'],40);
  speckle(g,s,r,5000,['#a19d94','#cfcbc2','#8f8b83','#d9d6cf'],.5,1.6);
 }),
};

/* Cielo con degradado en una esfera; no recibe niebla. */
function sky(radius){
 const geo=new T.SphereGeometry(radius,32,16),pos=geo.getAttribute('position'),colors=[];
 const zenith=new T.Color('#3f7fc4'),mid=new T.Color('#8fbde6'),horizon=new T.Color('#e4ecef'),ground=new T.Color('#9a9a7c');
 const c=new T.Color();
 for(let i=0;i<pos.count;i++){const h=pos.getY(i)/radius;
  if(h>.35)c.copy(mid).lerp(zenith,Math.min(1,(h-.35)/.65));
  else if(h>0)c.copy(horizon).lerp(mid,h/.35);
  else c.copy(horizon).lerp(ground,Math.min(1,-h*6));
  colors.push(c.r,c.g,c.b)}
 geo.setAttribute('color',new T.Float32BufferAttribute(colors,3));
 const mesh=new T.Mesh(geo,new T.MeshBasicMaterial({vertexColors:true,side:T.BackSide,fog:false,depthWrite:false}));
 mesh.name='Cielo';mesh.renderOrder=-10;mesh.frustumCulled=false;return mesh;
}

/* Cielo físico (dispersión de Preetham, el `Sky` de Three.js) con una ganancia para la exposición de la escena. */
function physicalSky(){
 const dome=new T.Sky(),m=dome.material;
 m.uniforms.ganancia={value:.5};
 m.fragmentShader='uniform float ganancia;\n'+m.fragmentShader.replace('gl_FragColor = vec4( retColor, 1.0 );','gl_FragColor = vec4( retColor * ganancia, 1.0 );');
 Object.assign(m.uniforms.turbidity,{value:3});Object.assign(m.uniforms.rayleigh,{value:1.3});m.uniforms.mieCoefficient.value=.004;m.uniforms.mieDirectionalG.value=.8;
 return dome;
}
const smooth=(a,b,x)=>{const t=Math.max(0,Math.min(1,(x-a)/(b-a)));return t*t*(3-2*t)};
/* Iluminación y reflejos suaves para metales y agua. */
function setupScene(scene,renderer){
 renderer.toneMapping=T.ACESFilmicToneMapping;renderer.toneMappingExposure=1.05;
 renderer.shadowMap.type=T.PCFSoftShadowMap;
 try{const pmrem=new T.PMREMGenerator(renderer);scene.environment=pmrem.fromScene(new T.RoomEnvironment(),.04).texture;scene.environmentIntensity=.42;pmrem.dispose()}catch(error){/* Sin reflejos si el navegador no admite PMREM. */}
 scene.background=new T.Color('#cfe0ea');
 scene.fog=new T.Fog('#d9e5ea',400,2000);
 let dome;try{dome=physicalSky()}catch(error){dome=sky(1000)}
 dome.name='Cielo';dome.frustumCulled=false;dome.renderOrder=-10;scene.add(dome);
 const physical=!!dome.isSky,fogDay=new T.Color('#d9e5ea'),fogDusk=new T.Color('#e8c4a0'),fogNight=new T.Color('#101823'),fogCloud=new T.Color('#b4bcc1');
 return {dome,physical,
  fit(span,center){if(physical)dome.scale.setScalar(span*20);else dome.scale.setScalar(Math.max(600,span*14)/1000);dome.position.set(center.x,0,center.z);scene.fog.near=span*2.6;scene.fog.far=span*11},
  /* dir: vector unitario hacia el sol; nubes 0–100 %. Devuelve cuánto es de día (0 noche, 1 día) y la luz de ocaso. */
  cielo(dir,nubes=0){
   const el=Math.asin(Math.max(-1,Math.min(1,dir.y)))*180/Math.PI,c=Math.max(0,Math.min(1,nubes/100));
   const day=smooth(-7,6,el),dusk=Math.max(0,1-Math.abs(el-2)/9);
   if(physical){const u=dome.material.uniforms;u.sunPosition.value.copy(dir);u.turbidity.value=2.5+7*c;u.rayleigh.value=1.3+1.6*c;u.mieCoefficient.value=.004+.012*c;u.ganancia.value=.5*(1-.35*c)}
   scene.fog.color.copy(fogNight).lerp(fogDay,day).lerp(fogDusk,dusk*.55*(1-c)).lerp(fogCloud,c*.55*day);
   scene.background.copy(scene.fog.color);
   scene.environmentIntensity=.05+.37*day*(1-.3*c);
   return {el,day,dusk};
  }};
}

/* Posición del sol (algoritmo simplificado de la NOAA). ts: hora local «AAAA-MM-DDTHH:MM»; offset: segundos sobre UTC.
   Devuelve elevación sobre el horizonte y acimut desde el norte, en grados. */
function sol(lat,lon,ts,offset=0){
 const [d,t='12:00']=String(ts).split('T'),[Y,M,D]=d.split('-').map(Number),[h,mi]=t.split(':').map(Number);
 const utc=Date.UTC(Y,M-1,D,h,mi||0)-(offset||0)*1000,u=new Date(utc);
 const g=2*Math.PI/365*((utc-Date.UTC(u.getUTCFullYear(),0,1))/864e5);
 const eqt=229.18*(.000075+.001868*Math.cos(g)-.032077*Math.sin(g)-.014615*Math.cos(2*g)-.040849*Math.sin(2*g));
 const decl=.006918-.399912*Math.cos(g)+.070257*Math.sin(g)-.006758*Math.cos(2*g)+.000907*Math.sin(2*g)-.002697*Math.cos(3*g)+.00148*Math.sin(3*g);
 const tst=u.getUTCHours()*60+u.getUTCMinutes()+eqt+4*lon,ha=(tst/4-180)*Math.PI/180,phi=lat*Math.PI/180;
 const cz=Math.sin(phi)*Math.sin(decl)+Math.cos(phi)*Math.cos(decl)*Math.cos(ha),el=90-Math.acos(Math.max(-1,Math.min(1,cz)))*180/Math.PI;
 const az=(Math.atan2(Math.sin(ha),Math.cos(ha)*Math.sin(phi)-Math.tan(decl)*Math.cos(phi))*180/Math.PI+540)%360;
 return {elevacion:el,azimut:az};
}

/* Lluvia: trazos que caen en una caja sobre la finca; la cantidad sigue a los mm/h y se inclinan con el viento. */
function rain(max=4000){
 const pos=new Float32Array(max*6),geo=new T.BufferGeometry(),r=random(91),drops=new Float32Array(max*3);
 geo.setAttribute('position',new T.BufferAttribute(pos,3));geo.setDrawRange(0,0);
 const lines=new T.LineSegments(geo,new T.LineBasicMaterial({color:'#c4d6e2',transparent:true,opacity:.55,depthWrite:false,fog:true}));
 lines.name='Lluvia';lines.frustumCulled=false;lines.visible=false;
 let box=null,count=0;
 function place(i,top){drops[i*3]=box.x0+r()*(box.x1-box.x0);drops[i*3+1]=top?box.y1-r()*(box.y1-box.y0)*.1:box.y0+r()*(box.y1-box.y0);drops[i*3+2]=box.z0+r()*(box.z1-box.z0)}
 return {obj:lines,
  fit(b){box=b;for(let i=0;i<max;i++)place(i,false)},
  set(mm){count=!box||!(mm>.05)?0:Math.min(max,Math.round(500+mm*900));lines.visible=count>0;geo.setDrawRange(0,count*2);return count},
  count:()=>count,
  step(dt,wind=[0,0]){
   if(!count)return false;const v=Math.max(9,(box.y1-box.y0)*.9),len=v*.045,wx=wind[0],wz=wind[1];
   for(let i=0;i<count;i++){const k=i*3;drops[k+1]-=v*dt;drops[k]+=wx*dt;drops[k+2]+=wz*dt;if(drops[k+1]<box.y0)place(i,true);
    const p=i*6;pos[p]=drops[k];pos[p+1]=drops[k+1];pos[p+2]=drops[k+2];pos[p+3]=drops[k]-wx/v*len;pos[p+4]=drops[k+1]-len;pos[p+5]=drops[k+2]-wz/v*len}
   geo.attributes.position.needsUpdate=true;return true;
  }};
}

/* Nubes lejanas alrededor de la finca (no tapan la maqueta): su opacidad sigue a la nubosidad y se mueven con el viento. */
function clouds(count=12){
 const tex=texture('cloud',256,(g,s,r)=>{g.clearRect(0,0,s,s);for(let i=0;i<26;i++){const x=s*(.18+r()*.64),y=s*(.35+r()*.35),rad=s*(.08+r()*.16),grad=g.createRadialGradient(x,y,0,x,y,rad);
  grad.addColorStop(0,'rgba(255,255,255,.85)');grad.addColorStop(.6,'rgba(245,247,250,.45)');grad.addColorStop(1,'rgba(240,244,248,0)');g.fillStyle=grad;g.fillRect(x-rad,y-rad,rad*2,rad*2)}});
 const group=new T.Group(),r=random(37),mats=[];group.name='Nubes';group.visible=false;
 for(let i=0;i<count;i++){const m=new T.MeshBasicMaterial({map:tex,transparent:true,depthWrite:false,fog:false,opacity:0,side:T.DoubleSide});mats.push(m);
  const plane=new T.Mesh(new T.PlaneGeometry(1,.42),m);plane.userData={a:i/count*Math.PI*2+r()*.4,d:2.4+r()*1.6,h:.35+r()*.5,w:1.1+r()*1.1};group.add(plane)}
 let center=new T.Vector3(),span=100;const white=new T.Color('#ffffff'),grey=new T.Color('#69727d'),night=new T.Color('#1c2430'),tone=new T.Color();
 function layout(){for(const p of group.children){const u=p.userData;p.position.set(center.x+Math.cos(u.a)*u.d*span,u.h*span,center.z+Math.sin(u.a)*u.d*span);p.scale.set(u.w*span,u.w*span,1);p.lookAt(center.x,u.h*span,center.z)}}
 return {obj:group,
  fit(s,c){span=s;center.set(c.x,0,c.z);layout()},
  set(nubes,day){const c=Math.max(0,Math.min(1,nubes/100));group.visible=c>.05;tone.copy(night).lerp(white.clone().lerp(grey,c*.6),day);
   for(const m of mats){m.opacity=Math.pow(c,.8)*.9;m.color.copy(tone)}},
  step(dt,windSpeed){if(!group.visible)return false;for(const p of group.children)p.userData.a+=dt*windSpeed*.0015;layout();return windSpeed>0}};
}

/* Matas de hierba (dos planos cruzados con hojas recortadas) por el terreno libre. */
function tufts(group,points,heightAt,seed=5,scale=1){
 if(!points.length)return null;
 const tex=texture('tuft',128,(g,s,r)=>{g.clearRect(0,0,s,s);for(let i=0;i<70;i++){const x=s*(.2+r()*.6),tip=s*(.05+r()*.45),bend=(r()-.5)*s*.35;
  g.strokeStyle=['#5f7f36','#7d9b47','#93a95a','#4d6b2c','#a3a868'][Math.floor(r()*5)];g.lineWidth=1.4+r()*1.8;g.beginPath();g.moveTo(x,s);g.quadraticCurveTo(x+bend*.4,s*.6,x+bend,tip);g.stroke()}});
 const w=.7,h=.5,pos=[],uv=[],nor=[],idx=[];
 for(const a of [0,Math.PI/2]){const c=Math.cos(a)*w/2,z=Math.sin(a)*w/2,b=pos.length/3;
  pos.push(-c,0,-z,c,0,z,c,h,z,-c,h,-z);uv.push(0,0,1,0,1,1,0,1);for(let k=0;k<4;k++)nor.push(0,1,0);idx.push(b,b+1,b+2,b,b+2,b+3)}
 const geo=new T.BufferGeometry();geo.setAttribute('position',new T.Float32BufferAttribute(pos,3));geo.setAttribute('uv',new T.Float32BufferAttribute(uv,2));geo.setAttribute('normal',new T.Float32BufferAttribute(nor,3));geo.setIndex(idx);
 const mesh=new T.InstancedMesh(geo,new T.MeshStandardMaterial({map:tex,alphaTest:.45,side:T.DoubleSide,roughness:.95}),points.length),dummy=new T.Object3D(),color=new T.Color(),r=random(seed);
 points.forEach((p,i)=>{const s=(.7+r()*.8)*scale;dummy.position.set(p[0],heightAt(...p),p[1]);dummy.rotation.set(0,r()*6.3,0);dummy.scale.set(s,s*(.8+r()*.5),s);dummy.updateMatrix();mesh.setMatrixAt(i,dummy.matrix);
  color.setHSL(.2+r()*.06,.25+r()*.2,.62+r()*.25,T.SRGBColorSpace);mesh.setColorAt(i,color)});
 mesh.instanceMatrix.needsUpdate=true;mesh.instanceColor.needsUpdate=true;mesh.receiveShadow=true;mesh.name='Hierba';group.add(mesh);return mesh;
}

/* Materiales con textura en coordenadas del mundo (metros). */
const mats=new Map();
function mat(key,make){if(!mats.has(key))mats.set(key,make());return mats.get(key)}
/* Con una textura de `tiled` se añade su mapa de normales. */
function std(options){const n=options.map?.userData?.normal;return new T.MeshStandardMaterial({roughness:.9,metalness:0,...(n?{normalMap:n,normalScale:new T.Vector2(.7,.7)}:{}),...options})}

/* Alrededores: prado, caminos, parcelas vecinas y arbolado. No se exportan con la maqueta. */
function surroundings(group,{x0,z0,x1,z1,groundY,seed=7}){
 const r=random(seed),w=x1-x0,d=z1-z0,span=Math.max(w,d),size=span*28,cx=(x0+x1)/2,cz=(z0+z1)/2;
 const meadow=tiled('meadow',size/14,size/14);
 // Variación a gran escala para que no se note la repetición de la textura.
 const plane=new T.PlaneGeometry(size,size,96,96),pp=plane.getAttribute('position'),tones=[],tint=new T.Color(),noise=valueNoise(seed);
 for(let i=0;i<pp.count;i++){const v=noise(pp.getX(i)/45,pp.getY(i)/45)*.6+noise(pp.getX(i)/13,pp.getY(i)/13)*.4;tint.setRGB(.74+v*.26,.82+v*.22,.62+v*.18);tones.push(tint.r,tint.g,tint.b)}
 plane.setAttribute('color',new T.Float32BufferAttribute(tones,3));
 const ground=new T.Mesh(plane,std({map:meadow,vertexColors:true,polygonOffset:true,polygonOffsetFactor:4,polygonOffsetUnits:4}));
 ground.rotation.x=-Math.PI/2;ground.position.set(cx,groundY-.06,cz);ground.receiveShadow=true;ground.name='Prado';group.add(ground);
 /* Parcelas vecinas: rastrojo, labrado y verde. */
 const plots=[['#e6cf8f','dirt'],['#9a7552','furrows'],['#a9c27a','grass'],['#d9c08a','dirt'],['#8f6c4a','furrows']];
 const gap=Math.max(6,span*.08);
 const ring=[[x0-gap-w*.9,z0,w*.85,d],[x1+gap,z0-d*.3,w*.8,d*.75],[x0,z1+gap,w*.7,d*.8],[x0+w*.75,z1+gap,w*.55,d*.6],[x0-w*.6,z0-gap-d*.8,w*1.1,d*.7],[x1+gap,z0+d*.55,w*.6,d*.9]];
 ring.forEach(([px,pz,pw,pd],i)=>{const [color,kind]=plots[i%plots.length],tex=tiled(kind,pw/(kind==='furrows'?6:9),pd/(kind==='furrows'?6:9));
  const plot=new T.Mesh(new T.PlaneGeometry(pw,pd),std({map:tex,color,polygonOffset:true,polygonOffsetFactor:2,polygonOffsetUnits:2}));
  plot.rotation.x=-Math.PI/2;plot.rotation.z=(r()-.5)*.08;plot.position.set(px+pw/2,groundY-.04,pz+pd/2);plot.receiveShadow=true;group.add(plot)});
 /* Camino de tierra junto al lado norte de la finca. */
 const roadW=Math.max(3.5,span*.035),dirt=tiled('dirt',(w+gap*6)/6,roadW/6);
 const road=new T.Mesh(new T.PlaneGeometry(w+gap*6,roadW),std({map:dirt,color:'#f0e6d2',polygonOffset:true,polygonOffsetFactor:1,polygonOffsetUnits:1}));
 road.rotation.x=-Math.PI/2;road.position.set(cx,groundY-.03,z0-gap*.45-roadW/2);road.receiveShadow=true;road.name='Camino';group.add(road);
 /* Arbolado disperso fuera de la finca. */
 const count=Math.round(Math.min(220,Math.max(40,span*.9))),trunks=new T.InstancedMesh(new T.CylinderGeometry(.16,.24,1,6),std({color:'#5b4632'}),count);
 const crowns=new T.InstancedMesh(new T.SphereGeometry(1,9,7),std({color:'#ffffff',flatShading:true}),count*2);
 crowns.castShadow=trunks.castShadow=true;crowns.receiveShadow=true;
 const dummy=new T.Object3D(),color=new T.Color();let k=0,placed=0,tries=0;
 while(placed<count&&tries<count*20){tries++;
  const a=r()*Math.PI*2,dist=span*(.62+Math.pow(r(),1.6)*2.6),x=cx+Math.cos(a)*dist,z=cz+Math.sin(a)*dist;
  if(x>x0-gap*1.2&&x<x1+gap*1.2&&z>z0-gap*1.8-roadW&&z<z1+gap*1.2)continue;
  const h=5+r()*6,s=h*.4;
  dummy.position.set(x,groundY+h*.3,z);dummy.rotation.set(0,r()*6,0);dummy.scale.set(1,h*.6,1);dummy.updateMatrix();trunks.setMatrixAt(placed,dummy.matrix);
  for(let j=0;j<2;j++){dummy.position.set(x+(r()-.5)*s*.5,groundY+h*(.62+j*.18),z+(r()-.5)*s*.5);dummy.scale.set(s*(1-j*.3),s*(.85-j*.2),s*(1-j*.3));dummy.updateMatrix();crowns.setMatrixAt(k,dummy.matrix);
   color.setHSL(.22+r()*.1,.34+r()*.2,.2+r()*.1,T.SRGBColorSpace);crowns.setColorAt(k,color);k++}
  placed++}
 trunks.count=placed;crowns.count=k;trunks.instanceMatrix.needsUpdate=crowns.instanceMatrix.needsUpdate=true;if(crowns.instanceColor)crowns.instanceColor.needsUpdate=true;
 trunks.name='Arbolado';group.add(trunks,crowns);
}

/* Valla de postes de madera y alambre alrededor de un contorno. */
function fence(group,points,heightAt,{spacing=3,height=1.2}={}){
 const posts=[];let total=0;
 for(let i=0;i<points.length;i++){const a=points[i],b=points[(i+1)%points.length],len=Math.hypot(b[0]-a[0],b[1]-a[1]),n=Math.max(1,Math.round(len/spacing));
  for(let k=0;k<n;k++){const t=k/n;posts.push([a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t])}total+=len}
 if(!posts.length)return;
 const mesh=new T.InstancedMesh(new T.CylinderGeometry(.05,.065,height,6),std({color:'#7a6146'}),posts.length),dummy=new T.Object3D();
 posts.forEach((p,i)=>{dummy.position.set(p[0],heightAt(...p)+height/2,p[1]);dummy.updateMatrix();mesh.setMatrixAt(i,dummy.matrix)});
 mesh.castShadow=true;mesh.instanceMatrix.needsUpdate=true;mesh.name='Valla';group.add(mesh);
 const wire=[];for(const level of [.45,.85,1.1]){for(let i=0;i<posts.length;i++){const a=posts[i],b=posts[(i+1)%posts.length];wire.push(a[0],heightAt(...a)+level*height,a[1],b[0],heightAt(...b)+level*height,b[1])}}
 const geo=new T.BufferGeometry();geo.setAttribute('position',new T.Float32BufferAttribute(wire,3));
 group.add(new T.LineSegments(geo,new T.LineBasicMaterial({color:'#4b4f52',transparent:true,opacity:.7})));
}

/* Equipos. Cada función recibe el grupo del equipo y la escala visual. */
function addTo(parent,geo,material,x=0,y=0,z=0){const m=new T.Mesh(geo,material);m.position.set(x,y,z);m.castShadow=true;m.receiveShadow=true;parent.add(m);return m}
function tank(group,radius,height,unit){
 const concrete=tiled('concrete',radius,radius);
 addTo(group,new T.CylinderGeometry(radius+.35*unit,radius+.45*unit,.3*unit,40),std({map:concrete,color:'#ffffff'}),0,.15*unit,0);
 const sheet=tiled('corrugated',Math.max(4,Math.round(radius*6)),Math.max(1,height/1.2));
 const wall=addTo(group,new T.CylinderGeometry(radius,radius,height,64,1,true),new T.MeshStandardMaterial({map:sheet,color:'#ffffff',metalness:.75,roughness:.38,side:T.DoubleSide}),0,height/2+.3*unit,0);wall.name='Pared_del_deposito';
 const rimMat=new T.MeshStandardMaterial({color:'#c7ced2',metalness:.85,roughness:.3});
 for(const h of [.3*unit+.04,height+.3*unit]){const rim=addTo(group,new T.TorusGeometry(radius,.045*unit+.02,8,64),rimMat,0,h,0);rim.rotation.x=Math.PI/2}
 /* Escalera exterior. */
 const ladder=new T.Group();ladder.position.set(radius+.08*unit,.3*unit,0);group.add(ladder);
 const steel=new T.MeshStandardMaterial({color:'#9aa2a6',metalness:.8,roughness:.35});
 for(const s of [-1,1])addTo(ladder,new T.CylinderGeometry(.025*unit+.01,.025*unit+.01,height+.5*unit,6),steel,0,(height+.5*unit)/2,s*.22*unit);
 for(let yv=.3*unit;yv<height+.3*unit;yv+=.3*unit){const rung=addTo(ladder,new T.CylinderGeometry(.018*unit+.008,.018*unit+.008,.44*unit,5),steel,0,yv,0);rung.rotation.x=Math.PI/2}
}
function waterMaterial(){const n=normalOf('ripple',3).clone();n.needsUpdate=true;n.repeat.set(2,2);n.userData={disposable:true};
 return new T.MeshPhysicalMaterial({color:'#2f7f8f',roughness:.08,metalness:.05,transparent:true,opacity:.9,clearcoat:1,clearcoatRoughness:.05,normalMap:n,normalScale:new T.Vector2(.35,.35)})}
function pump(group,unit){
 const concrete=tiled('concrete',2,2);
 addTo(group,new T.BoxGeometry(unit*3.2,unit*.25,unit*2.2),std({map:concrete,color:'#ffffff'}),0,unit*.125,0);
 addTo(group,new T.BoxGeometry(unit*2.6,unit*.14,unit*.9),std({color:'#2b2f33',metalness:.5,roughness:.5}),0,unit*.32,0);
 const paint=new T.MeshStandardMaterial({color:'#1f5fa8',metalness:.35,roughness:.42});
 const motor=addTo(group,new T.CylinderGeometry(unit*.42,unit*.42,unit*1.3,28),paint,-unit*.45,unit*.82,0);motor.rotation.z=Math.PI/2;
 for(let k=0;k<9;k++){const fin=addTo(group,new T.TorusGeometry(unit*.43,unit*.025,4,28),paint,-unit*(1.0-k*.13),unit*.82,0);fin.rotation.y=Math.PI/2}
 const cap=addTo(group,new T.CylinderGeometry(unit*.36,unit*.4,unit*.2,24),new T.MeshStandardMaterial({color:'#1b4f8c',metalness:.4,roughness:.5}),-unit*1.2,unit*.82,0);cap.rotation.z=Math.PI/2;
 const iron=new T.MeshStandardMaterial({color:'#4c5257',metalness:.65,roughness:.45});
 const volute=addTo(group,new T.CylinderGeometry(unit*.5,unit*.5,unit*.45,28),iron,unit*.62,unit*.82,0);volute.rotation.z=Math.PI/2;
 addTo(group,new T.CylinderGeometry(unit*.14,unit*.14,unit*.7,16),iron,unit*.62,unit*1.35,0);
 const flange=addTo(group,new T.CylinderGeometry(unit*.24,unit*.24,unit*.06,16),iron,unit*.62,unit*1.7,0);
 const inlet=addTo(group,new T.CylinderGeometry(unit*.16,unit*.16,unit*.6,16),iron,unit*1.05,unit*.82,0);inlet.rotation.z=Math.PI/2;
 /* Cuadro eléctrico en su poste. */
 addTo(group,new T.BoxGeometry(unit*.08,unit*1.6,unit*.08),std({color:'#8a9196',metalness:.6,roughness:.4}),-unit*1.35,unit*.8,-unit*.85);
 addTo(group,new T.BoxGeometry(unit*.5,unit*.62,unit*.22),std({color:'#d8dcdc',metalness:.2,roughness:.5}),-unit*1.35,unit*1.45,-unit*.75);
 addTo(group,new T.BoxGeometry(unit*.08,unit*.08,unit*.02),std({color:'#2fb35a',emissive:'#1c7d3c',emissiveIntensity:.6}),-unit*1.25,unit*1.6,-unit*.63);
 /* Tejadillo de chapa sobre la bomba. */
 const roof=new T.MeshStandardMaterial({color:'#9aa3a8',metalness:.7,roughness:.4,side:T.DoubleSide});
 for(const [px,pz] of [[-1.5,-1],[1.5,-1],[-1.5,1],[1.5,1]])addTo(group,new T.CylinderGeometry(unit*.05,unit*.05,unit*2.3,6),steel(),px*unit,unit*1.15,pz*unit);
 const top=addTo(group,new T.BoxGeometry(unit*3.5,unit*.05,unit*2.5),roof,0,unit*2.33,0);top.rotation.x=.08;
 return {flange,volute};
}
function steel(){return mat('steel',()=>new T.MeshStandardMaterial({color:'#9aa2a6',metalness:.8,roughness:.35}))}
function valveBox(group,unit){
 addTo(group,new T.BoxGeometry(unit*.75,unit*.12,unit*.5),std({color:'#2e4a33',roughness:.7}),0,unit*.06,0);
 addTo(group,new T.BoxGeometry(unit*.6,unit*.02,unit*.36),std({color:'#3d6343',roughness:.6}),0,unit*.13,0);
}
function zoneValve(group,unit){
 valveBox(group,unit);
 const pvc=std({color:'#e9e7df',roughness:.5});
 addTo(group,new T.CylinderGeometry(unit*.06,unit*.06,unit*.6,10),pvc,0,unit*.42,0);
 const body=addTo(group,new T.CylinderGeometry(unit*.13,unit*.13,unit*.3,12),std({color:'#25282b',roughness:.5}),0,unit*.75,0);body.rotation.z=Math.PI/2;
 addTo(group,new T.CylinderGeometry(unit*.07,unit*.07,unit*.2,10),std({color:'#245ea6',roughness:.4}),0,unit*.95,0);
}
function union(group,unit){valveBox(group,unit);const wheel=addTo(group,new T.TorusGeometry(unit*.14,unit*.025,6,16),std({color:'#b5392f',roughness:.5}),0,unit*.3,0);wheel.rotation.x=Math.PI/2;addTo(group,new T.CylinderGeometry(unit*.025,unit*.025,unit*.18,6),steel(),0,unit*.2,0)}

/* Coordenadas de filas: agrupa las plantas por fila según la orientación. */
function rows(points,angle){
 const a=angle*Math.PI/180,c=Math.cos(a),s=Math.sin(a),map=new Map();
 for(const p of points){const v=Math.round((-p[0]*s+p[1]*c)*100),u=p[0]*c+p[1]*s;if(!map.has(v))map.set(v,[]);map.get(v).push([u,p])}
 return [...map.values()].map(row=>row.sort((a,b)=>a[0]-b[0]).map(x=>x[1]));
}

window.FincaEntorno={TEX,tiled,normalOf,random,setupScene,sol,rain,clouds,tufts,surroundings,fence,tank,pump,union,zoneValve,waterMaterial,rows,std};
})();
