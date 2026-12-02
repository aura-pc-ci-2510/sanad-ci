/* Aura <-> Sanad link. One file, no dependencies, ES5 style like the rest of Aura.
   Aura keeps its UI. Sanad (running on this PC at 127.0.0.1:8765) becomes the brain:
   - Aura's existing "custom server" provider points at Sanad's OpenAI-compatible endpoint
     (customUrl = http://127.0.0.1:8765/v1, customModel = sanad or sanad:<environment>, customKey = pairing token).
   - Sanad runs its own tools, environments and memory. When a tool needs permission, Sanad waits and this file
     shows an approval card inside Aura (once / always / deny).
   - Aura's fetchT has a 20 s limit, so requests to Sanad get a longer one (a model or an approval can take longer).
     The same wrapper adds the token header (Aura's provfix.js drops the custom key before it reaches the request).
   Load after pc.js. Nothing else in Aura is modified except one button row entry and the sw.js file list. */
(function(){
'use strict';
var BASE='http://127.0.0.1:8765';
var LONG_MS=330000;
function ls(k){try{return localStorage.getItem(k);}catch(e){return null;}}
function lsSet(k,v){try{localStorage.setItem(k,v);}catch(e){}}
function $(id){return document.getElementById(id);}
function toast(t){try{if(window.pcToast){window.pcToast(t);}}catch(e){}}
function isSanad(){var u=(ls('customUrl')||'').replace(/\/+$/,'');return ls('aiProvider')==='custom'&&u.indexOf(BASE)===0;}
function token(){return (ls('customKey')||'').trim();}
function authHdr(t){return {'Authorization':'Bearer '+(t||token())};}

/* 1. longer timeout for Sanad requests only */
if(typeof window.fetchT==='function'&&!window.fetchT.__sanad){
  var prev=window.fetchT;
  var w=function(url,opts,ms){
    if(String(url).indexOf(BASE)===0){
      ms=Math.max(ms||0,LONG_MS);
      /* provfix.js wraps chatOAI and drops its 4th argument (the key), so Aura's custom-server key never
         arrives. Add the pairing token here for requests to Sanad only. */
      opts=opts||{};var h=opts.headers=opts.headers||{};
      if(!h.Authorization&&!h.authorization&&token()){h.Authorization='Bearer '+token();}
    }
    return prev.call(this,url,opts,ms);
  };
  w.__sanad=1;w.__stopWrapped=prev.__stopWrapped;
  window.fetchT=w;
}

/* 2. styles (same tokens as Aura's dark theme) */
var st=document.createElement('style');
st.textContent=
'#sanadAp{position:fixed;left:50%;transform:translateX(-50%);bottom:84px;width:min(560px,94vw);z-index:70;display:none;direction:rtl}'+
'#sanadAp .c{background:#111a2b;border:1px solid #4f8cff;border-radius:16px;padding:12px 14px;margin-top:8px;box-shadow:0 12px 34px rgba(0,0,0,.6);color:#e3e3e3}'+
'#sanadAp b{display:block;margin-bottom:4px}'+
'#sanadAp code{display:block;direction:ltr;text-align:left;white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px;margin:6px 0;color:#cbd5e1;max-height:140px;overflow:auto}'+
'#sanadAp button,#sanadPanel button{border:0;border-radius:12px;padding:8px 16px;margin-inline-end:6px;font-size:14px;cursor:pointer;background:#3b5bdb;color:#fff}'+
'#sanadAp button.n,#sanadPanel button.n{background:#1b2436;color:#cbd5e1;border:1px solid #24314a}'+
'#sanadPanel{position:fixed;inset:0;background:rgba(2,6,23,.72);display:none;z-index:65;align-items:flex-start;justify-content:center;padding-top:10vh;direction:rtl}'+
'#sanadPanel .box{width:min(480px,92vw);background:#111a2b;border:1px solid #24314a;border-radius:16px;padding:16px;color:#e3e3e3}'+
'#sanadPanel input,#sanadPanel select{width:100%;padding:10px;margin:6px 0;border:1px solid #3c4043;border-radius:12px;background:#131314;color:#e3e3e3;font-size:14px}'+
'#sanadPanel .s{font-size:13px;color:#94a3b8;margin:4px 0}';
document.head.appendChild(st);

/* 3. approval card */
var ap=document.createElement('div');ap.id='sanadAp';document.body.appendChild(ap);
var shown='';
function answer(id,a){
  fetch(BASE+'/api/approve',{method:'POST',headers:Object.assign({'Content-Type':'application/json'},authHdr()),body:JSON.stringify({id:id,answer:a})}).catch(function(){});
}
function renderPending(items){
  var key=items.map(function(i){return i.id;}).join(',');
  if(key===shown){return;}
  shown=key;ap.innerHTML='';ap.style.display=items.length?'block':'none';
  items.forEach(function(i){
    var c=document.createElement('div');c.className='c';
    var t=document.createElement('b');t.textContent='سند يطلب إذنك: '+i.tool+' ('+i.risk+')';
    var code=document.createElement('code');code.textContent=JSON.stringify(i.args,null,1);
    c.appendChild(t);c.appendChild(code);
    [['once','مرة واحدة',''],['always','دائما',''],['deny','امنع','n']].forEach(function(x){
      var b=document.createElement('button');b.textContent=x[1];if(x[2]){b.className=x[2];}
      b.onclick=function(){answer(i.id,x[0]);c.remove();shown='';};
      c.appendChild(b);
    });
    ap.appendChild(c);
  });
}
var polling=false;
function poll(){
  if(!isSanad()||polling){return;}
  polling=true;
  fetch(BASE+'/api/pending',{headers:authHdr()}).then(function(r){return r.ok?r.json():[];}).then(renderPending).catch(function(){}).then(function(){polling=false;});
}
setInterval(poll,1000);

/* 4. connect panel */
var panel=document.createElement('div');panel.id='sanadPanel';
panel.innerHTML='<div class="box"><b>ربط أورا بسند</b><div class="s" id="sanadSt">...</div>'+
 '<div class="s">الصق مفتاح الربط من الملف الذي يعرض مساره سند عند التشغيل (يبقى على جهازك فقط).</div>'+
 '<input id="sanadTok" type="password" dir="ltr" autocomplete="off" placeholder="pairing token">'+
 '<select id="sanadEnv"></select>'+
 '<div><button id="sanadGo">ربط</button><button id="sanadOff" class="n">فصل</button><button id="sanadX" class="n">إغلاق</button></div></div>';
document.body.appendChild(panel);
function setSt(t){$('sanadSt').textContent=t;}
function health(){
  return fetch(BASE+'/api/health').then(function(r){return r.json();}).then(function(j){setSt('سند يعمل (الإصدار '+j.version+')'+(isSanad()?' · مربوط':''));return true;}).catch(function(){setSt('سند غير مشغل. شغله بالأمر: python -m sanad');return false;});
}
function loadEnvs(){
  var t=($('sanadTok').value||token()).trim();if(!t){return;}
  fetch(BASE+'/v1/models',{headers:authHdr(t)}).then(function(r){if(!r.ok){throw new Error(r.status);}return r.json();}).then(function(j){
    var s=$('sanadEnv');s.innerHTML='';
    j.data.forEach(function(m){var o=document.createElement('option');o.value=m.id;o.textContent=m.id==='sanad'?'البيئة النشطة (sanad)':m.id.slice(6);if(m.id===ls('customModel')){o.selected=true;}s.appendChild(o);});
  }).catch(function(e){setSt('المفتاح غير مقبول ('+e.message+')');});
}
function openPanel(){panel.style.display='flex';$('sanadTok').value='';health().then(function(ok){if(ok){loadEnvs();}});}
$('sanadX').onclick=function(){panel.style.display='none';};
$('sanadTok').oninput=loadEnvs;
$('sanadGo').onclick=function(){
  var t=($('sanadTok').value||token()).trim();
  if(!t){setSt('الصق المفتاح أولا');return;}
  if(ls('aiProvider')!=='custom'||!isSanad()){lsSet('sanadPrevProvider',ls('aiProvider')||'gemini');}
  lsSet('aiProvider','custom');lsSet('customUrl',BASE+'/v1');lsSet('customKey',t);lsSet('customModel',$('sanadEnv').value||'sanad');
  ['customUrl','customKey','customModel'].forEach(function(id){var e=$(id);if(e){e.value=ls(id);}});
  var sel=$('provider');if(sel){sel.value='custom';}
  toast('تم الربط بسند');panel.style.display='none';
};
$('sanadOff').onclick=function(){
  lsSet('aiProvider',ls('sanadPrevProvider')||'gemini');
  var sel=$('provider');if(sel){sel.value=ls('aiProvider');}
  toast('تم الفصل عن سند');panel.style.display='none';ap.style.display='none';
};
window.sanadOpen=openPanel;

/* 5. button in Aura's tool row */
var bar=$('pcBar');
if(bar){var b=document.createElement('button');b.type='button';b.id='sanadBtn';b.textContent='سند';b.onclick=openPanel;bar.insertBefore(b,bar.firstChild);}
})();
