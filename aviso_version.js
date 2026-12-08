/* Aviso de versión. El servidor lo añade al final de /configuracion_riego.js, así que llega a todas las páginas.
   Si la página se quedó abierta mientras se abría otra versión del gemelo (por ejemplo, tras volver a lanzar
   Iniciar_Gemelo.cmd), su código ya no corresponde al servidor: se avisa y se ofrece recargar. */
(()=>{
 'use strict';
 const mine=window.RiegoConfig&&window.RiegoConfig.huella;
 if(!mine||!window.fetch)return;
 let shown=false;
 function show(estado){
  if(shown)return;shown=true;
  const bar=document.createElement('div');
  bar.className='version-banner';bar.setAttribute('role','alert');
  bar.style.cssText='position:sticky;top:0;z-index:10000;display:flex;gap:12px;align-items:center;justify-content:center;flex-wrap:wrap;padding:10px 16px;background:#fde68a;color:#422006;font:600 14px/1.4 system-ui,sans-serif;box-shadow:0 2px 8px rgba(0,0,0,.15)';
  const text=document.createElement('span');
  text.textContent='Se ha abierto otra versión del gemelo ('+(estado.version||'nueva')+') mientras esta página seguía abierta. Recarga para usarla: tus cambios sin guardar se recuperan del borrador.';
  const button=document.createElement('button');
  button.type='button';button.textContent='Recargar';
  button.style.cssText='border:1px solid #92400e;background:#fff7ed;color:#422006;border-radius:8px;padding:6px 14px;font:inherit;cursor:pointer';
  button.onclick=()=>location.reload();
  bar.append(text,button);document.body.prepend(bar);
 }
 async function check(){
  if(shown||document.hidden)return;
  try{
   const r=await fetch('/api/estado',{cache:'no-store'});if(!r.ok)return;
   const estado=await r.json();if(estado.huella&&estado.huella!==mine)show(estado);
  }catch{/* sin servidor: ya lo dirán las acciones que fallen */}
 }
 function start(){check();setInterval(check,60000);document.addEventListener('visibilitychange',check);window.addEventListener('focus',check)}
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start,{once:true});else start();
})();
