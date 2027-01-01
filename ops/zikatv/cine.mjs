import {suite} from './next.mjs';
import {getUniform} from './uniform-route.mjs';
const base='/antenne/cine-v2/';
export function tonight(c,now,offset=0){
 if(!c?.active||c.control?.version!==c.version)return null;
 const fmt=new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Paris',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}),day=new Date(Date.parse(fmt.format(now).slice(0,10)) + offset*86400000).toISOString().slice(0,10);
 for(const [i,e] of c.control.events.entries()){
 const start=c.epoch+e.tick/12.8,dt=fmt.format(start);
 if(start<=now||dt.slice(0,10)!==day||dt.slice(-5)<'18:00')continue;
 let t=0;
 for(const entry of e.sequence){
 const x=c.clips.find(z=>z.id===(entry.id||entry));if(!x||t>180)break;
 if(entry.cinema&&x.duration>900){
 if(c.control.events[i+1]?.tick<=e.tick+t*12800)break;
 const name=x.title.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().trim();
 const film=/^sita\b/.test(name)?'Sita':/^le pere noel contre les martiens\b/.test(name)?'Pere-Noel':/^charade\b/.test(name)?'Charade':/^(le|the) kid\b/.test(name)?'The-Kid':/^le banni\b/.test(name)?'Le-Banni':null;
 return film?{film,start,time:dt.slice(-5),date:new Intl.DateTimeFormat("fr-FR",{timeZone:"Europe/Paris",weekday:"long",day:"numeric",month:"long",year:"numeric"}).format(start).replace(" 1 "," 1er ")}:null;
 }
 if(!/seance|jingle|^ZikaTV$/i.test(x.title))break;
 t+=x.ticks.video/12800;
 }
 }
 return null
}
export async function cineRoute(env,path){
 const key=path.slice(base.length);
 const poster=key.match(/^(Pere-Noel|Charade|The-Kid|Le-Banni|Sita)\.(?:webp|poster)$/);
 if(poster){const o=await env.VIDEOS.get(base.slice(1)+poster[1]+'.html');if(!o)return new Response(null,{status:404});const match=(await o.text()).match(/\.photo\{[^}]*?url\((?:["'])?data:image\/(webp|jpeg);base64,([A-Za-z0-9+/=]+)(?:["'])?\)/);if(!match)return new Response(null,{status:404});return new Response(Uint8Array.from(atob(match[2]),c=>c.charCodeAt(0)),{headers:{'Content-Type':'image/'+match[1],'Cache-Control':'public,max-age=86400','X-Content-Type-Options':'nosniff'}})}
 if(key==='soir'){const now=Date.now(),cfg=(await getUniform(env))?.cfg;return Response.json({now,show:tonight(cfg,now),upcoming:[1,2,3].map(d=>tonight(cfg,now,d)).filter(Boolean)},{headers:{'Cache-Control':'no-store'}})}
 if(!/^(Pere-Noel|Charade|The-Kid|Le-Banni|Sita)\.html$/.test(key))return new Response(null,{status:404});
 const o=await env.VIDEOS.get(path.slice(1));if(!o)return new Response(null,{status:404});
 return new Response(await o.text(),{headers:{'Content-Type':'text/html;charset=utf-8','Cache-Control':'public,max-age=86400','Content-Security-Policy':"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; font-src data:; frame-ancestors 'self'"}})
}
function client(){
 const strip=document.querySelector('.partner-strip'),v=document.querySelector('#v');
 if(!strip||!v)return;
 const eq=document.createElement('div');eq.id='cineEq';eq.setAttribute('aria-hidden','true');
 [28,58,87,46,99,66,34,72,41].forEach((h,i)=>{const a=document.createElement('i');a.style.cssText='height:'+h+'%;animation-delay:-'+i*.23+'s';eq.append(a)});strip.append(eq);
 const films={'The-Kid':'The Kid','Sita':'Sita chante le blues','Le-Banni':'Le Banni','Pere-Noel':'Le Père Noël contre les Martiens','Charade':'Charade'};
 const card=document.createElement('div');card.id='cineRail';card.hidden=true;card.setAttribute('aria-label','Prochaine séance ZikaCinoche');
 const brand=document.createElement('div');brand.className='cine-brand';brand.textContent='Zika';const gold=document.createElement('b');gold.textContent='Cinoche';brand.append(gold);
 const details=document.createElement('div');details.className='cine-details';const title=document.createElement('strong'),when=document.createElement('span');details.append(title,when);
 const poster=document.createElement('img');poster.alt='';poster.decoding='async';card.append(brand,details,poster);strip.append(card);
 let data=null,received=0,last=-Infinity,active=null,shownAt=0,seq=0,cursor=0;
 const lastByKey=new Map(),assets=new Map();const key=s=>s.film+'@'+s.start;
 function preload(s){if(!films[s.film]||assets.has(s.film))return;const img=new Image();img.decoding='async';const state={img,ready:false};assets.set(s.film,state);img.onload=()=>state.ready=true;img.onerror=()=>{assets.delete(s.film)};img.src='/antenne/cine-v2/'+s.film+'.poster';}
 async function sync(){const n=++seq;try{const r=await fetch('/antenne/cine-v2/soir',{cache:'no-store'});if(!r.ok)return;const d=await r.json();if(seq===n&&Number.isFinite(d.now)){data=d;received=performance.now();[d.show,...(d.upcoming||[])].filter(Boolean).forEach(preload)}}catch{}}
 function stop(){if(!active)return;card.hidden=true;strip.classList.remove('cine-on');active=null}
 function tick(){
 const p=performance.now(),b=document.body,age=p-received,now=data?.now+age;
 const blocked=!data||age>125000||document.hidden||v.paused||v.readyState<2||!b.classList.contains('ztv-overlay-approved')||['ztv-film','ztv-bulletin','station-ident','ident-ready','casting','wait-start','hasNext','ztNotice','railNext'].some(c=>b.classList.contains(c))||strip.classList.contains('is-next')||getComputedStyle(strip).display==='none'||getComputedStyle(strip).visibility==='hidden';
 const all=[data?.show,...(data?.upcoming||[])].filter(s=>s&&films[s.film]&&s.start-now>45000);
 if(blocked){stop();return}
 if(active){if(p-shownAt>=16000||!all.some(s=>key(s)===active))stop();return}
 if(p<8000||p-last<90000)return;
 const today=all.find(s=>s===data.show),delta=today?today.start-now:Infinity,interval=(delta<=3600000?3:delta<=10800000?6:12)*60000;
 const eligible=s=>assets.get(s.film)?.ready;
 const due=(s,ms)=>s&&eligible(s)&&now-(lastByKey.get(key(s))??-Infinity)>=ms;
 let s=due(today,interval)?today:null;
 if(!s){const upcoming=all.filter(s=>s!==today);for(let i=0;i<upcoming.length;i++){const candidate=upcoming[(cursor+i)%upcoming.length];if(due(candidate,45*60000)){s=candidate;cursor=(cursor+i+1)%upcoming.length;break}}}
 if(!s)return;
 title.textContent=films[s.film];when.textContent=(s===today?'CE SOIR · ':'')+s.date+' · '+s.time.replace(':',' h ');
 poster.src=assets.get(s.film).img.src;
 active=key(s);shownAt=p;last=p;lastByKey.set(active,now);card.hidden=false;strip.classList.add('cine-on');
 }
 sync();setInterval(sync,60000);setInterval(tick,500);
}
export function dress(html){
return suite(html).replace(/function applyCinema\((info|x)\)\{/,(_,arg)=>_+"document.body.classList.toggle('ztv-baked',"+arg+"?.current?.logoBaked===true);").replace('</head>','<style>body.ztv-baked .tvbug>svg.ztv-art{visibility:hidden!important}</style></head>').replace('</body>',`<style>
#cineRail[hidden]{display:none!important}
#cineRail{position:absolute;inset:0 0 0 var(--clock-cell,0px);z-index:20;display:flex;align-items:center;gap:.22em;padding:0 .22em 0 .30em;overflow:hidden;color:white;background:linear-gradient(104deg,#321150,#211432 55%,#140f21);border-top:2px solid #eead65;pointer-events:none;animation:cineRailIn .38s ease-out both}
@keyframes cineRailIn{from{opacity:0;transform:translateX(1.5%)}to{opacity:1;transform:translateX(0)}}
#cineRail .cine-brand{flex:none;font:700 .31em/1 ZBarlowCondensed,ZikaAntenne,Arial,sans-serif;letter-spacing:-.02em;color:white;white-space:nowrap}
#cineRail .cine-brand b{color:#ffcb88}
#cineRail .cine-details{flex:1;min-width:0;display:flex;flex-direction:column;justify-content:center;gap:.04em}
#cineRail strong{font:700 .34em/1.05 ZBarlowCondensed,ZikaAntenne,Arial,sans-serif;white-space:normal;overflow:hidden;text-overflow:ellipsis;max-height:2.1em;color:white}
#cineRail .cine-details span{font:600 .18em/1.25 Arial,sans-serif;color:#ffd69d;white-space:normal;text-transform:uppercase}
#cineRail img{height:92%;width:1.55em;object-fit:contain;object-position:center;flex:none}
body .partner-strip.cine-on>.partner-title,body .partner-strip.cine-on>.partner-window,body .partner-strip.cine-on>#cineEq{visibility:hidden!important}
body.ztv-film #cineRail,body.ztv-bulletin #cineRail,body.station-ident #cineRail,body.hasNext #cineRail,body.ztNotice #cineRail,body:not(.ztv-overlay-approved) #cineRail{display:none!important}
@media(max-width:640px){#cineRail{gap:.12em;padding:0 .14em}#cineRail .cine-brand{font-size:.25em}#cineRail strong{font-size:.27em}#cineRail .cine-details span{font-size:.16em}#cineRail img{width:.9em}}
@media(prefers-reduced-motion:reduce){#cineRail{animation:none}}
#cineEq{display:none}
@media(min-width:751px) and (min-aspect-ratio:3/2){
body .partner-strip{height:calc(var(--ztv-h)*.8)!important;font-size:calc(var(--ztv-h)*.8)!important}
body .partner-strip .partner-title:after{display:none!important}
body .partner-strip:not(.is-next) #cineEq{position:absolute;display:flex;align-items:center;justify-content:space-between;right:.7vw;width:2.35vw;height:52%;top:24%}
#cineEq i{width:7%;border-radius:1vw;background:linear-gradient(#ffce76,#e98cff,#9131cb);animation:cineBeat .54s infinite alternate ease-in-out}
@keyframes cineBeat{to{transform:scaleY(.21)}}}
</style><script>(${client.toString()})()</script></body>`)
}
