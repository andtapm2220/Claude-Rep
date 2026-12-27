// Recorre Google Maps por punto y rubro sobre las calles de una zona. Guarda nombre, rubro, dirección, nota y ubicación; no guarda teléfonos.
// Uso: python uyustus.py mapa eloysalmon && node uyustus_google.js eloysalmon [páginas a la vez=4]. Retoma donde quedó. Se detiene si Google pide verificación.
const {chromium}=require('playwright'),fs=require('fs');const Z=/^[a-z]/.test(process.argv[2]||'')?process.argv.splice(2,1)[0]:'uyustus',D=__dirname+`/datos/${Z}/`;
const P=JSON.parse(fs.readFileSync(D+'puntos.json')),T=fs.readFileSync(__dirname+`/${Z}_rubros.txt`,'utf8').trim().split('\n');
const N=+process.argv[2]||4,LIM=+process.argv[3]||1e9,OUT=D+'google.jsonl';
const lugar=i=>P[i].map(x=>x.toFixed(4)).join();
const hecho=new Set(fs.existsSync(OUT)?fs.readFileSync(OUT,'utf8').trim().split('\n').filter(Boolean).map(l=>{const r=JSON.parse(l);return r.p+'|'+r.t}):[]);
const cola=[];T.forEach(t=>P.forEach((p,i)=>{if(!hecho.has(lugar(i)+'|'+t))cola.push([i,t])}));cola.splice(LIM);let parar=false,n=0;
(async()=>{const b=await chromium.launch();await Promise.all([...Array(N)].map(async()=>{
 const p=await b.newPage({locale:'es-BO'});await p.route('**/*',r=>['image','media','font'].includes(r.request().resourceType())?r.abort():r.continue());
 while(cola.length&&!parar){const [i,t]=cola.shift();try{
  await p.goto(`https://www.google.com/maps/search/${encodeURIComponent(t)}/@${P[i][0].toFixed(5)},${P[i][1].toFixed(5)},19z?hl=es`,{timeout:40000,waitUntil:'domcontentloaded'});
  if(/\/sorry\//.test(p.url())){parar=true;console.log('Google pidio verificacion: me detengo');break}
  await p.waitForSelector('a.hfpxzc,h1',{timeout:12000}).catch(()=>{});
  let a=0;for(let k=0;k<8;k++){const c=await p.locator('a.hfpxzc').count();await p.evaluate(()=>{const f=document.querySelector('div[role=feed]');if(f)f.scrollTop=f.scrollHeight});await p.waitForTimeout(1100);if(k&&c===a)break;a=c}
  const r=await p.evaluate(()=>[...document.querySelectorAll('a.hfpxzc')].map(e=>({n:e.getAttribute('aria-label'),h:e.href,x:(e.closest('.Nv2PK')||e.parentElement).innerText})));
  const f=r.map(e=>{const g=e.h.match(/!3d(-?[\d.]+)!4d(-?[\d.]+)/)||[],id=(e.h.match(/!1s(0x[0-9a-f]+:0x[0-9a-f]+)/)||[])[1];
   const l=e.x.split('\n').map(s=>s.trim()).filter(Boolean),m=l.find(s=>s.includes(' · ')&&!/abre|cierra|cerrado|abierto/i.test(s))||'';
   return{id,nombre:e.n,lat:+g[1],lon:+g[2],ficha:m,nota:(l.find(s=>/^\d,\d/.test(s))||'').slice(0,12),cerrado:/cerrado (permanente|temporal)/i.test(e.x)}});
  fs.appendFileSync(OUT,JSON.stringify({p:lugar(i),t,n:f.length,fin:/final de la lista/i.test(await p.innerText('body')),r:f})+'\n');n++;
 }catch(e){console.log(i,t,e.message.slice(0,120))}}}));await b.close();console.log(n,'busquedas; faltan',cola.length)})()
