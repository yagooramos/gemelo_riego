'use strict';
/* Portada: «Mis fincas» con maquetas 3D (galeria_fincas.js), crear finca y ejemplos. */
document.getElementById('theme-toggle')?.addEventListener('click',()=>{const t=document.documentElement.dataset.theme==='claro'?'oscuro':'claro';document.documentElement.dataset.theme=t;try{localStorage.setItem('riego.tema',t)}catch{}});
(async()=>{
 const data=await window.FincaGaleria.render(document.getElementById('farm-gallery-home'),{modo:'enlaces',listaId:'dashboard-list'});
 // «Continuar donde lo dejé» solo aparece si hay algo que continuar: fincas guardadas o un borrador.
 let draft=false;try{draft=!!localStorage.getItem('riego-finca-metros-borrador')}catch{}
 const button=document.getElementById('continue-last');if(button)button.hidden=!(draft||data?.fincas?.length);
})();
