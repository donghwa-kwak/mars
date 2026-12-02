/* ================= 서버 연결(API·실시간) =================
   프로토타입의 흉내 낸 데이터와 타이머를 지우고, 모든 변경은 API로 보내며 화면은 서버가 알려 주는 대로 다시 그린다. */
var items=[], full={}, relatedCache={}, searchCache={}, answerCache={}, recState={opened:{}}, maxFileMb=500, firstLoad=true;
function api(method,url,body){
  var opt={method:method,headers:{}};
  if(body instanceof FormData) opt.body=body;
  else if(body!==undefined){ opt.headers['Content-Type']='application/json'; opt.body=JSON.stringify(body); }
  return fetch(url,opt).then(function(r){
    return r.text().then(function(t){
      var d=null; try{ d=t?JSON.parse(t):null; }catch(e){}
      if(!r.ok){ var msg=(d&&d.error)||('요청을 처리하지 못했어요 ('+r.status+')'); toast(msg); var err=new Error(msg); err.status=r.status; throw err; }
      return d;
    });
  },function(e){ toast('서버에 연결하지 못했어요. MARS가 켜져 있는지 확인해 주세요.'); throw e; });
}
function saveUrl(url){ var a=document.createElement('a'); a.href=url; a.download=''; document.body.appendChild(a); a.click(); a.remove(); }

/* 목록 다시 받기: 상태가 바뀐 자료는 알림으로 알려 준다 */
var reloading=null, reloadAgain=false;
function reload(){
  if(reloading){ reloadAgain=true; return reloading; }
  reloading=api('GET','/api/items').then(function(list){
    var prev={}; items.forEach(function(i){prev[i.id]=i;});
    /* 검색 결과는 검색되는 자료가 바뀔 때만 다시 받는다(AI 답변을 쓸데없이 다시 만들지 않게) */
    var sig=function(arr){ return arr.filter(function(i){return (i.status==='done'||i.status==='waitai')&&!i.sameNameOf;}).map(function(i){return i.id+':'+i.title+':'+i.domain+':'+i.type;}).join('|'); };
    var changedSearchable=sig(items)!==sig(list);
    items=list; state.dataVersion++;
    if(changedSearchable){ Object.keys(searchCache).forEach(function(k){ var A=searchCache[k].answer; delete searchCache[k]; if(A) answerCache[k]=A; }); }
    if(!firstLoad){
      var moved=list.filter(function(it){ var o=prev[it.id]; return o && o.status!==it.status && (it.status==='done'||it.status==='failed'||it.status==='waitai'); });
      /* 한꺼번에 많이 끝나면 알림 하나로 묶는다 */
      if(moved.length>3){
        var nd=moved.filter(function(i){return i.status==='done';}).length, nf=moved.filter(function(i){return i.status==='failed';}).length;
        toast(nd+'개를 정리했습니다'+(nf?' · 실패 '+nf+'개':''), nf?'실패 보기':'최근 자료', function(){ state.inboxTab=nf?'fail':'all'; go('inbox'); render(); });
        if(moved.some(function(i){return i.status==='waitai';})) state.aiPaused=true;
      } else moved.forEach(function(it){ announce(prev[it.id],it); });
      list.forEach(function(it){ var o=prev[it.id]; if(!o||o.translationStatus===it.translationStatus) return;
        if(it.translationStatus==='done') toast('\''+it.title+'\' 한국어 번역을 마쳤어요','번역 보기',function(){ openDrawer(it.id); drawerTab='tr'; });
        else if(it.translationStatus==='failed') toast('\''+it.title+'\' 번역을 마치지 못했어요: '+it.translationError);
      });
    }
    if(list.some(function(i){return ['queued','converting','indexing','analyzing'].indexOf(i.status)>=0 || ['queued','running','waiting'].indexOf(i.translationStatus)>=0;})) refreshOverview();
    firstLoad=false;
    if(state.route==='inbox'||state.route==='jobs') refreshIfInbox(); else updateCounts();
    if(state.route==='search' && state.q && changedSearchable) renderSearchKeep();
    if(drawerId && !closeGuard && byId(drawerId)){ delete full[drawerId]; fetchFull(drawerId).then(function(){ if(drawerId && !closeGuard && $('.drawer')) renderDrawer(); }); }
  }).finally(function(){ reloading=null; if(reloadAgain){ reloadAgain=false; reload(); } });
  return reloading;
}
function renderSearchKeep(){ var v=$('#view'), sc=v.scrollTop; renderSearch(v); v.scrollTop=sc; }
function announce(o,it){
  if(it.status==='done'){
    if(it.recovered) toast('\''+it.title+'\' 다시 시도에 성공했습니다','보기',function(){openDrawer(it.id);});
    else if(it.aiExcluded) toast('\''+it.title+'\' 저장 완료 · AI 분석 안 함','보기',function(){openDrawer(it.id);});
    else toast('\''+it.title+'\'을(를) '+DOM[it.domain].name+' › '+it.type+'(으)로 정리했습니다','보기',function(){openDrawer(it.id);});
  }else if(it.status==='failed') toast('\''+it.title+'\' '+it.error,'다시 시도',function(){retry(it.id);});
  else if(it.status==='waitai' && o.status!=='waitai') state.aiPaused=true;
}
function fetchFull(id){ return api('GET','/api/items/'+id).then(function(d){ full[id]=d; return d; }); }
function loadRelated(id){ return api('GET','/api/items/'+id+'/related').then(function(r){ relatedCache[id]=r; if(drawerId===id && !closeGuard && $('.drawer') && drawerTab!=='info') renderDrawer(); }); }
function patchItem(id,ch){ return api('PATCH','/api/items/'+id,ch).then(function(d){ full[id]=d; return reload().then(function(){ renderDrawer(); return d; }); }); }

/* ---- 올리기 ---- */
function acceptFiles(files,isFolder){
  var arr=Array.prototype.slice.call(files||[]); if(!arr.length) return;
  var ok=[];
  arr.forEach(function(f){
    if(f.size>maxFileMb*1048576){ toast('\''+f.name+'\'은(는) '+maxFileMb+'MB가 넘어 올릴 수 없습니다. 설정에서 최대 크기를 바꿀 수 있어요.'); return; }
    ok.push(f);
  });
  if(!ok.length) return;
  var batches=[], cur=[], size=0;
  ok.forEach(function(f){ if(cur.length>=20||size+f.size>200*1048576){ batches.push(cur); cur=[]; size=0; } cur.push(f); size+=f.size; });
  if(cur.length) batches.push(cur);
  var total={created:[],duplicates:[],rejected:[],sameName:[]};
  var chain=Promise.resolve();
  batches.forEach(function(b){ chain=chain.then(function(){
    var fd=new FormData(), paths=[];
    b.forEach(function(f){ fd.append('files',f,f.name); paths.push(isFolder?(f.webkitRelativePath||f.name):''); });
    fd.append('paths',JSON.stringify(paths));
    return api('POST','/api/items',fd).then(function(r){ ['created','duplicates','rejected','sameName'].forEach(function(k){ total[k]=total[k].concat(r[k]); }); });
  }); });
  chain.then(function(){
    total.duplicates.forEach(function(d){ toast('\''+d.name+'\'은(는) 이미 저장된 파일입니다.','저장된 자료 열기',function(){openDrawer(d.existingId);}); });
    total.rejected.forEach(function(d){ toast('\''+d.name+'\' '+d.reason); });
    var n=total.created.length-total.sameName.length;
    if(n>0 && state.route!=='inbox') toast(n+'개를 올렸습니다. 최근 자료에서 진행 상황을 볼 수 있어요.','최근 자료',function(){go('inbox');});
    if(state.route==='inbox') state.inboxTab='all';
    return reload().then(function(){ if(total.sameName.length) openSameName(total.sameName); });
  });
}
function retry(id){ return api('POST','/api/items/'+id+'/retry').then(reload); }
var replaceId=null;
function replaceFile(id){ replaceId=id; $('#replace').click(); }
$('#replace').onchange=function(e){
  var f=e.target.files&&e.target.files[0]; e.target.value=''; var id=replaceId; replaceId=null; if(!f||!id) return;
  var fd=new FormData(); fd.append('file',f,f.name);
  api('POST','/api/items/'+id+'/replace',fd).then(function(){ toast('파일을 바꿨습니다. 처음부터 다시 정리합니다.'); return reload(); });
};
function trashItem(it){
  if(!it) return;
  api('POST','/api/items/bulk',{action:'trash',ids:[it.id]}).then(function(){
    if(drawerId===it.id) closeDrawer(true);
    toast('삭제했습니다. 30일 안에는 되돌릴 수 있어요.','되돌리기',function(){ api('POST','/api/items/bulk',{action:'restore',ids:[it.id]}).then(reload); });
    return reload();
  });
}

/* ---- 같은 이름 확인 창(FR-ING-12) ---- */
function resolveSame(id,choice){
  return api('POST','/api/items/'+id+'/same-name',{choice:choice}).then(function(){
    toast(choice==='version'?'새 버전으로 묶었습니다. 목록에는 최신본만 보여요.':choice==='separate'?'별개 자료로 저장했습니다.':'올리기를 취소했습니다.');
    return reload();
  });
}
function openSameName(list){
  list=list.slice(); if(!list.length) return;
  var cur=list[0], rest=list.length-1, old=byId(cur.existingId)||{}, neu=byId(cur.newId)||{};
  lastFocus=document.activeElement; drawerId=null;
  var h='<div class="scrim" id="scrim"></div><div class="modal" role="dialog" aria-modal="true" aria-labelledby="sntitle">'+
    '<div class="mhead"><div><div class="eyebrow">같은 이름 확인</div><h2 id="sntitle">\''+esc(cur.name)+'\'와(과) 이름이 같은 자료가 이미 있어요</h2></div><button class="btn ghost" type="button" id="snclose" aria-label="닫기">✕</button></div>'+
    '<div class="mbody"><ul class="dllist">'+
      '<li><span class="fmt">기존</span><span class="t">'+esc(old.title||cur.name)+'</span><span class="when">'+(old.saved?fdate(old.saved):'')+' · '+fsize(old.size||0)+'</span></li>'+
      '<li><span class="fmt">새 파일</span><span class="t">'+esc(neu.title||cur.name)+'</span><span class="when">지금 · '+fsize(neu.size||0)+'</span></li></ul>'+
    '<div class="note">새 버전으로 묶으면 목록과 검색에는 최신본만 보이고, 이전본은 자료 상세의 ‘버전’에서 볼 수 있어요. 창을 닫으면 최근 자료의 ‘확인 필요’에 남아 나중에 고를 수 있어요.</div>'+
    (rest?'<label class="switch"><input type="checkbox" id="snall"> 나머지 '+rest+'개도 같게</label>':'')+
    '<div style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn primary" type="button" data-sn="version">새 버전으로 묶기</button><button class="btn" type="button" data-sn="separate">별개 자료로 저장</button><button class="btn ghost" type="button" data-sn="cancel">취소</button></div>'+
    '</div></div>';
  var root=$('#drawer-root'); root.innerHTML=h;
  $('#scrim').onclick=function(){closeDrawer(true);}; $('#snclose').onclick=function(){closeDrawer(true);};
  $$('[data-sn]',root).forEach(function(b){ b.onclick=function(){
    var all=$('#snall')&&$('#snall').checked, todo=all?list:[cur], choice=b.dataset.sn;
    closeDrawer(true);
    todo.reduce(function(p,x){ return p.then(function(){ return api('POST','/api/items/'+x.newId+'/same-name',{choice:choice}); }); },Promise.resolve())
      .then(function(){ toast(todo.length+'개를 '+(choice==='version'?'새 버전으로 묶었습니다':choice==='separate'?'별개 자료로 저장했습니다':'취소했습니다')); return reload(); })
      .then(function(){ var left=list.filter(function(x){return todo.indexOf(x)<0;}); if(left.length) openSameName(left); });
  }; });
  $('[data-sn]',root).focus();
}

/* ---- 검색 ---- */
function searchKey(q){ return q+'|'+JSON.stringify(state.filters); }
function runSearch(q,key){
  var f=state.filters, doms=Object.keys(f.domain).filter(function(k){return f.domain[k];});
  var url='/api/search?q='+encodeURIComponent(q)+'&domains='+doms.join(',')+'&type='+encodeURIComponent(f.type||'')+'&fmt='+(f.fmt||'')+'&period='+(f.period||0)+'&record=1';
  return api('GET',url).then(function(d){
    searchCache[key]={historyId:d.historyId,answer:answerCache[key],understood:d.understood,terms:d.terms,res:d.results.map(function(r){ return {it:byId(r.id),score:r.score,sem:r.sem,terms:r.terms,snippet:r.snippet,loc:r.loc}; }).filter(function(r){return r.it;})};
  });
}
function loadRecs(q,key){
  var S=searchCache[key]; if(!S) return;
  var top=S.res.slice(0,8);
  api('POST','/api/recommend',{q:q,resultIds:top.map(function(r){return r.it.id;}),scores:top.map(function(r){return r.score;}),opened:recState.opened[q]||[]}).then(function(R){
    S.recs=R.map(function(r){ r.item=byId(r.id); return r; }).filter(function(r){return r.item;});
    if(state.route==='search' && state.q===q && searchKey(q)===key) renderSearchKeep();
  });
}
function loadAnswer(q,key){
  var S=searchCache[key]; if(!S||S.answerLoading) return; S.answerLoading=true;
  api('POST','/api/answer',{q:q}).then(function(A){ S.answer=A; if(state.route==='search' && state.q===q) renderSearchKeep(); },function(){ S.answer={sentences:[],sources:[],note:'AI 답변을 만들지 못했어요.'}; });
}

/* ---- 실시간 ---- */
var reloadTimer=null;
function soon(){ clearTimeout(reloadTimer); reloadTimer=setTimeout(reload,250); }
function connect(){
  var es=new EventSource('/api/events');
  es.onopen=function(){ var b=$('#conn'); if(b){ b.textContent='내 PC · 127.0.0.1'; b.style.color=''; } };
  es.onmessage=function(m){
    var ev; try{ ev=JSON.parse(m.data); }catch(e){ return; }
    if(ev.kind==='item.changed'||ev.kind==='items.changed') soon();
    else if(ev.kind==='ai.paused'){ state.aiPaused=true; updateCounts(); if(state.route==='jobs') renderJobs($('#view')); }
    else if(ev.kind==='ai.resumed'){ state.aiPaused=false; updateCounts(); if(state.route==='jobs') renderJobs($('#view')); }
  };
  es.onerror=function(){ var b=$('#conn'); if(b){ b.textContent='연결이 끊겨 다시 연결하는 중'; b.style.color='var(--warn)'; } };
}

/* ---- 최근 검색 기록(FR-SRC-17·18): 실수로 닫아도 방금 검색한 것과 열어 본 자료를 바로 다시 꺼낸다 ---- */
var searchHist=[];
function loadHistory(){ return api('GET','/api/searches?limit=10').then(function(h){ searchHist=h||[]; return searchHist; }); }
function recordOpened(key,id){
  var S=searchCache[key];
  if(S && S.historyId) api('POST','/api/searches/'+S.historyId+'/opened',{itemId:id}).then(loadHistory);
}
function histFilters(f){
  var out=[];
  (f.domain||[]).forEach(function(k){ if(DOM[k]) out.push(DOM[k].name); });
  if(f.type) out.push(f.type);
  if(f.fmt) out.push(FMT[f.fmt]||f.fmt);
  if(f.period) out.push('최근 '+f.period+'일');
  return out.map(function(x){return '<span class="chip">'+esc(x)+'</span>';}).join('');
}
function historyHtml(list){
  if(!list.length) return '';
  return '<section class="card hist" aria-label="최근 검색"><div class="hist-head"><b>최근 검색</b><span class="sub">실수로 닫았어도 여기서 바로 다시 열 수 있어요. 검색어를 누르면 그때 결과를, 자료를 누르면 그 자료를 엽니다.</span>'+
    '<button class="btn ghost sm" type="button" id="hclear">모두 지우기</button></div><ul class="hist-list">'+
    list.map(function(r){
      return '<li><div class="hrow"><button class="hq" type="button" data-hq="'+r.id+'"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M3 12a9 9 0 1 0 3-6.7"/><path d="M3 4v5h5"/><path d="M12 7v5l3 2"/></svg>'+esc(r.q)+'</button>'+
        histFilters(r.filters)+'<span class="when">'+rel(r.at)+' · '+r.count+'개 자료</span>'+
        '<button class="hx" type="button" data-hdel="'+r.id+'" aria-label="\''+esc(r.q)+'\' 기록 지우기">✕</button></div>'+
        (r.opened.length?'<div class="hopen"><span>열어 본 자료</span>'+r.opened.map(function(o){return '<button type="button" data-hopen="'+o.id+'"><span class="fmt">'+esc(FMT[o.fmt]||'파일')+'</span>'+esc(o.title)+'</button>';}).join('')+'</div>':'')+
        '</li>';
    }).join('')+'</ul></section>';
}
function rerunHistory(r){
  var f=r.filters||{}, dom={};
  (f.domain||[]).forEach(function(k){dom[k]=true;});
  state.filters={domain:dom,type:f.type||'',fmt:f.fmt||'',period:f.period?String(f.period):''};
  setQuery(r.q);
}
function bindHistory(root,after){
  $$('[data-hq]',root).forEach(function(b){ b.onmousedown=function(e){e.preventDefault();}; b.onclick=function(){ var r=searchHist.filter(function(x){return x.id===b.dataset.hq;})[0]; if(r){ hideGhist(); rerunHistory(r); } }; });
  $$('[data-hopen]',root).forEach(function(b){ b.onmousedown=function(e){e.preventDefault();}; b.onclick=function(){ hideGhist(); if(byId(b.dataset.hopen)) openDrawer(b.dataset.hopen); else toast('삭제되었거나 아직 불러오지 못한 자료예요.'); }; });
  $$('[data-hdel]',root).forEach(function(b){ b.onmousedown=function(e){e.preventDefault();}; b.onclick=function(){ api('DELETE','/api/searches/'+b.dataset.hdel).then(loadHistory).then(after); }; });
  var c=$('#hclear',root); if(c) c.onclick=function(){ api('DELETE','/api/searches').then(loadHistory).then(function(){ toast('검색 기록을 모두 지웠어요.'); after(); }); };
}
function renderHistBox(){
  var b=$('#histbox'); if(!b) return;
  b.innerHTML=historyHtml(searchHist); bindHistory(b,renderHistBox);
}
/* 위쪽 검색창을 누르면 최근 검색을 바로 보여 준다 */
var ghist=document.createElement('div'); ghist.className='ghist'; ghist.id='ghist'; ghist.hidden=true; ghist.setAttribute('role','listbox'); ghist.setAttribute('aria-label','최근 검색');
$('#gform').appendChild(ghist);
function hideGhist(){ ghist.hidden=true; }
function showGhist(){
  var t=$('#gq').value.trim().toLowerCase();
  var list=searchHist.filter(function(r){ return !t || r.q.toLowerCase().indexOf(t)>=0; }).slice(0,6);
  if(!list.length){ hideGhist(); return; }
  ghist.innerHTML='<div class="gh-head">최근 검색</div>'+list.map(function(r){
    return '<div class="gh-row"><button type="button" class="hq" data-hq="'+r.id+'">'+hl(r.q,t?[t]:[])+'</button><span class="when">'+rel(r.at)+'</span>'+
      (r.opened[0]?'<button type="button" class="gh-open" data-hopen="'+r.opened[0].id+'" title="마지막으로 열어 본 자료 바로 열기">'+esc(r.opened[0].title)+'</button>':'')+'</div>';
  }).join('');
  bindHistory(ghist,showGhist); ghist.hidden=false;
}
$('#gq').addEventListener('focus',function(){ loadHistory().then(function(){ if(document.activeElement===$('#gq')) showGhist(); }); });
$('#gq').addEventListener('input',showGhist);
$('#gq').addEventListener('blur',function(){ setTimeout(hideGhist,120); });
$('#gq').addEventListener('keydown',function(e){ if(e.key==='Escape') hideGhist(); });
$('#gform').addEventListener('submit',hideGhist);

/* ---- 처리 대기 시간 ---- */
function fmtSec(s){
  s=Math.max(0,Math.round(s||0));
  if(s<60) return s+'초';
  if(s<3600){ var m=Math.floor(s/60), r=s%60; return m+'분'+(r&&m<10?' '+r+'초':''); }
  var h=Math.floor(s/3600), mm=Math.round((s%3600)/60); return h+'시간'+(mm?' '+mm+'분':'');
}
function etaText(){
  var e=overview&&overview.eta;
  if(!e||!e.queue) return '곧 끝나요.';
  return '남은 시간 약 '+fmtSec(e.seconds)+' (자료 하나에 약 '+fmtSec(e.perItem)+').';
}
var ovAt=0;
function refreshOverview(){
  if(Date.now()-ovAt<3000) return; ovAt=Date.now();
  loadOverview().then(function(){ if(state.route==='inbox') refreshIfInbox(); });
}

/* ---- 외국어 자료 번역(원할 때만) ---- */
var LANG={en:'영어',ja:'일본어',zh:'중국어',other:'외국어'};
function isForeign(it){ return !!(it && it.lang && it.lang!=='ko' && LANG[it.lang]); }
function langChip(it){ return isForeign(it)?'<span class="chip" title="'+LANG[it.lang]+'로 된 자료">'+LANG[it.lang]+'</span>':''; }
function trBadge(it){
  var st=it.translationStatus, pr=it.translationProgress||[];
  if(st==='queued') return '<span class="badge b-run">번역 대기</span>';
  if(st==='running') return '<span class="badge b-run">번역 중 '+(pr[0]||0)+'/'+(pr[1]||'?')+'</span>';
  if(st==='waiting') return '<span class="badge b-warn">번역 잠시 멈춤</span>';
  if(st==='done') return '<span class="chip">번역됨</span>';
  return '';
}
function drawerTabs(it){
  var t=[['preview','미리보기'],['text','텍스트']];
  if(it.translation) t.push(['tr','번역']);
  t.push(['info','정보 수정']);
  return t;
}
function translationTab(it){
  return '<div class="note">'+(LANG[it.lang]||'외국어')+' 원문을 Claude('+esc(it.translationModel||'')+')가 한국어로 옮겼어요'+(it.translatedAt?' · '+fdate(it.translatedAt):'')+'. 원문은 ‘미리보기’에 그대로 있어요.</div>'+
    '<div class="paper mdv trtext">'+mdToHtml(it.translation)+'</div>'+
    '<div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">'+
      '<a class="btn sm primary trsave" data-fmt="PDF" href="/api/items/'+encodeURIComponent(it.id)+'/translation/download?fmt=pdf" download style="text-decoration:none">PDF로 저장</a>'+
      '<a class="btn sm trsave" data-fmt="TXT" href="/api/items/'+encodeURIComponent(it.id)+'/translation/download?fmt=txt" download style="text-decoration:none">TXT로 저장</a>'+
      '<button class="btn sm" type="button" id="trcopy">번역 복사</button><button class="btn sm ghost" type="button" id="trdel">번역본 지우기</button></div>'+
    '<p class="sub" style="margin:6px 0 0">저장 버튼을 누르면 브라우저의 <b>다운로드</b> 폴더에 저장돼요. PDF는 보거나 제출할 때, TXT는 다른 곳에 붙여 넣을 때 좋아요. 원문은 MARS에 그대로 있어요.</p>';
}
function translationBox(it){
  var st=it.translationStatus, pr=it.translationProgress||[0,0], pct=pr[1]?Math.round(pr[0]/pr[1]*100):0;
  if(st==='queued'||st==='running'||st==='waiting'){
    return '<div class="trbox" aria-live="polite"><div class="row"><b>'+(st==='queued'?'번역 대기 중':st==='waiting'?'AI 한도로 번역을 잠시 멈췄어요':'한국어로 번역 중 '+pr[0]+'/'+pr[1]+' 조각')+'</b>'+
      '<button class="btn sm ghost" type="button" id="trcancel" style="margin-left:auto"'+(st==='running'?' disabled title="지금 조각이 끝난 뒤 취소할 수 있어요"':'')+'>취소</button></div>'+
      '<div class="meter" aria-hidden="true"><i style="width:'+pct+'%"></i></div><span class="sub" id="treta">남은 시간을 계산하는 중…</span></div>';
  }
  if(st==='failed') return '<div class="trbox"><div class="row"><b>번역을 마치지 못했어요</b><span class="sub">'+esc(it.translationError||'')+'</span><button class="btn sm" type="button" id="trgo" style="margin-left:auto">다시 번역</button></div></div>';
  if(st==='done' && drawerTab!=='tr') return '<div class="trbox"><div class="row"><b>한국어 번역본이 있어요</b><span class="sub">원문은 그대로 두고 따로 보관해요. 번역본으로도 한국어 검색이 돼요.</span><button class="btn sm" type="button" data-dt="tr" style="margin-left:auto">번역 보기</button></div></div>';
  if(isForeign(it) && !st && (it.status==='done'||it.status==='waitai'))
    return '<div class="trbox" id="trbox"><div class="row"><b>이 자료는 '+LANG[it.lang]+'로 되어 있어요</b><span class="sub">원하면 Claude로 한국어 번역본을 만들어 함께 보관해요. 원문은 그대로예요.</span><button class="btn sm primary" type="button" id="trgo" style="margin-left:auto">한국어로 번역</button></div></div>';
  return '';
}
function bindTranslation(it,root){
  var go=$('#trgo',root);
  if(go) go.onclick=function(){
    go.disabled=true; go.textContent='예상 시간 계산 중…';
    api('GET','/api/items/'+it.id+'/translation/estimate').then(function(e){
      var box=$('#trbox',root)||go.closest('.trbox');
      var wait=e.queueAhead?' · 앞에 대기 '+e.queueAhead+'개(약 '+fmtSec(e.waitSeconds)+')':'';
      box.innerHTML='<div class="row"><b>약 '+e.chars.toLocaleString('ko-KR')+'자 · '+e.chunks+'조각으로 나눠 번역해요</b></div>'+
        '<span class="sub">예상 시간: 번역 약 '+fmtSec(e.seconds)+wait+' → 다 되면 알려 드려요. 그동안 다른 일을 해도 돼요.</span>'+
        (e.needsConfirm?'<span class="sub" style="color:var(--warn)">긴 자료라 Claude 구독 사용량을 꽤 써요. 한도에 걸리면 멈췄다가 이어서 번역해요.</span>':'')+
        '<div class="row"><button class="btn sm primary" type="button" id="trstart">번역 시작</button><button class="btn sm ghost" type="button" id="trno">취소</button></div>';
      $('#trno',box).onclick=function(){ renderDrawer(); };
      $('#trstart',box).onclick=function(){ this.disabled=true; api('POST','/api/items/'+it.id+'/translate').then(function(){ toast('번역을 시작했어요. 다 되면 알려 드릴게요.'); return reload(); }); };
    },function(){ go.disabled=false; go.textContent='한국어로 번역'; });
  };
  var cancel=$('#trcancel',root);
  if(cancel) cancel.onclick=function(){ api('DELETE','/api/items/'+it.id+'/translation').then(function(){ toast('번역을 취소했어요.'); return reload(); }); };
  var del=$('#trdel',root);
  if(del) del.onclick=function(){ api('DELETE','/api/items/'+it.id+'/translation').then(function(){ drawerTab='preview'; toast('번역본을 지웠어요. 원문은 그대로예요.'); return reload(); }); };
  $$('.trsave',root).forEach(function(a){ a.onclick=function(){ toast('번역본을 '+a.getAttribute('data-fmt')+' 파일로 다운로드 폴더에 저장해요. 브라우저의 다운로드 목록에서도 열 수 있어요.'); }; });
  var copy=$('#trcopy',root);
  if(copy) copy.onclick=function(){ try{ navigator.clipboard.writeText(it.translation).then(function(){ toast('번역을 복사했어요.'); }); }catch(e){ toast('복사하지 못했어요.'); } };
  $$('.trbox [data-dt]',root).forEach(function(b){ b.onclick=function(){ drawerTab='tr'; renderDrawer(); }; });
  var eta=$('#treta',root);
  if(eta) api('GET','/api/items/'+it.id+'/translation/estimate').then(function(e){
    var el=$('#treta'); if(!el) return;
    if(it.translationStatus==='waiting') el.textContent='한도가 풀리면 남은 '+((e.progress||[])[1]-(e.progress||[])[0])+'조각을 이어서 번역해요 · 약 '+fmtSec(e.remainingSeconds)+' 뒤 끝날 예정';
    else el.textContent='남은 시간 약 '+fmtSec(e.remainingSeconds)+(e.queueAhead?' · 앞에 대기 '+e.queueAhead+'개':'');
  });
}

/* 연관 자료의 근거 문장: 겹치는 핵심 단어, 또는 언어·표현이 달라도 뜻이 비슷함(의미 검색) */
function whyText(r){
  var ws=r.words.map(function(w){return '\''+esc(w)+'\'';}).join(', ');
  if(r.semantic) return '내용의 뜻이 비슷해요'+(ws?' (겹치는 말 '+ws+')':' (언어나 표현이 달라도 의미로 비교)');
  return (r.inTitle?'제목·본문':'본문')+'에서 '+ws+' 내용이 비슷해요';
}
