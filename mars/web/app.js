(function(){
"use strict";
var $=function(s,r){return (r||document).querySelector(s);};
var $$=function(s,r){return Array.prototype.slice.call((r||document).querySelectorAll(s));};
var REDUCE = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
var TODAY = Date.now();
function esc(s){return String(s==null?'':s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
function pad(n){return String(n).padStart(2,'0');}
function fdate(t){var d=new Date(t);return d.getUTCFullYear()+'.'+pad(d.getUTCMonth()+1)+'.'+pad(d.getUTCDate());}
function rel(t){var d=Math.floor((TODAY-t)/864e5); if(t>=TODAY) return '방금'; if(d<=0) return '오늘'; if(d===1) return '어제'; if(d<7) return d+'일 전'; return fdate(t).slice(2);}
function fsize(b){if(b<1024) return b+'B'; if(b<1048576) return (b/1024).toFixed(0)+'KB'; return (b/1048576).toFixed(1)+'MB';}
function mulberry(seed){return function(){seed|=0;seed=seed+0x6D2B79F5|0;var t=Math.imul(seed^seed>>>15,1|seed);t=t+Math.imul(t^t>>>7,61|t)^t;return((t^t>>>14)>>>0)/4294967296;};}

/* ================= 분류 체계 (SRS 9장) ================= */
var DOMAINS=[{key:'life',name:'생활',css:'var(--d-life)',hex:'#F2B45A'},{key:'work',name:'회사',css:'var(--d-work)',hex:'#6FA8FF'},{key:'school',name:'학교',css:'var(--d-school)',hex:'#7DD3A6'},{key:'etc',name:'스크랩',css:'var(--d-etc)',hex:'#C6A0F2'}];
var DOM={}; DOMAINS.forEach(function(d){DOM[d.key]=d;});
var DOC_TYPES=['계약서','영수증·청구서','증명서·증권','건강·의료','여행·예약','금융·세금','회의록','보고서','기획·제안서','공문·품의','매뉴얼·가이드','데이터·표','발표자료','강의자료','과제','시험','학사·행정','논문·참고문헌','기사','영상','SNS 캡처','사진 기록','아이디어·메모','서식·양식','기타'];
var FMT={pdf:'PDF',docx:'Word',xlsx:'Excel',csv:'CSV',pptx:'PPT',hwp:'한글',jpg:'이미지',url:'웹페이지',yt:'유튜브',note:'메모',md:'Markdown',txt:'TXT',zip:'ZIP',audio:'음성',file:'파일'};
var LOCW={pdf:'쪽',docx:'쪽',hwp:'쪽',pptx:'슬라이드',xlsx:'시트',csv:'시트',jpg:'이미지',url:'본문',yt:'구간',note:'문단',md:'문단',txt:'문단',file:'본문',zip:'본문',audio:'구간'};


function byId(id){for(var i=0;i<items.length;i++) if(items[i].id===id) return items[i]; return null;}
function done(){return live().filter(function(i){return (i.status==='done'||i.status==='waitai') && !i.sameNameOf;});}
function needsCheck(i){return i.status==='done' && !i.aiExcluded && i.confidence<0.6;}
function live(){return items.filter(function(i){return !i.deleted && !i.superseded;});}

/* ================= 공통 UI ================= */
function toast(msg,actLabel,act){
  var t=document.createElement('div'); t.className='toast'; t.innerHTML='<span>'+esc(msg)+'</span>'+(actLabel?'<button type="button">'+esc(actLabel)+'</button>':'');
  if(actLabel) t.querySelector('button').onclick=function(){act();t.remove();};
  $('#toasts').appendChild(t); setTimeout(function(){t.remove();},4800);
}
function domChip(k){var d=DOM[k];return '<span class="chip dom" style="--c:'+d.css+'">'+esc(d.name)+'</span>';}
var ST={queued:['대기','b-mute'],converting:['파일 읽는 중','b-run'],indexing:['검색 준비 중','b-run'],analyzing:['AI 분석 중','b-run'],waitai:['AI 대기 중 · 검색은 가능','b-warn'],held:['확인 필요','b-warn'],failed:['실패','b-crit'],done:['완료','b-ok']};
function statusBadge(it){
  if(it.sameNameOf) return '<span class="badge b-warn">같은 이름 확인</span>';
  if(it.retrying && ['queued','converting','indexing','analyzing'].indexOf(it.status)>=0) return '<span class="badge b-run">다시 시도 중</span>';
  if(it.recovered && it.status==='done') return '<span class="badge b-ok">다시 시도 성공</span>';
  if(it.status==='done' && it.aiExcluded) return '<span class="badge b-mute">AI 분석 안 함</span>';
  if(needsCheck(it)) return '<span class="badge b-warn">분류 확인 필요</span>';
  var s=ST[it.status]; return '<span class="badge '+s[1]+'">'+s[0]+'</span>';
}
function thumb(it){return '<div class="thumb" style="--c:'+DOM[it.domain].css+'" aria-hidden="true">'+esc(FMT[it.fmt]||'파일')+'</div>';}
function updateCounts(){
  var n=live().filter(function(i){return i.status!=='done'||needsCheck(i);}).length;
  $('#c-inbox').textContent=n||'';
  $('#c-jobs').hidden=!(live().some(function(i){return i.status==='failed';})||state.aiPaused);
  renderTree();
}
/* ---- 왼쪽 메뉴: 카테고리 → 문서 종류 → 파일 목록 ---- */
var treeKey='';
function renderTree(force){
  var box=$('#tree-list'); if(!box) return;
  state.treeOpen=state.treeOpen||{};
  var q=(state.treeQ||'').trim().toLowerCase();
  var key=state.dataVersion+'|'+q+'|'+live().length+'|'+done().length;
  if(!force && key===treeKey) return; treeKey=key;
  var data=done().slice().sort(function(a,b){return b.saved-a.saved;});
  var h='';
  DOMAINS.forEach(function(d){
    var list=data.filter(function(i){return i.domain===d.key;});
    var shown=q?list.filter(function(i){return i.title.toLowerCase().indexOf(q)>=0||i.type.toLowerCase().indexOf(q)>=0;}):list;
    if(q && !shown.length) return;
    var types={}; shown.forEach(function(i){(types[i.type]=types[i.type]||[]).push(i);});
    var tk=Object.keys(types).sort(function(a,b){return types[b].length-types[a].length||a.localeCompare(b,'ko');});
    var dOpen=q?true:!!state.treeOpen[d.key];
    h+='<details class="tdom" data-k="'+d.key+'"'+(dOpen?' open':'')+'><summary><span class="dot" style="--c:'+d.css+'"></span>'+esc(d.name)+'<span class="n">'+(q?shown.length+' / ':'')+list.length+'</span></summary>';
    tk.forEach(function(t){
      var k=d.key+'|'+t, open=q?true:!!state.treeOpen[k];
      h+='<details class="ttype" data-k="'+esc(k)+'"'+(open?' open':'')+'><summary>'+esc(t)+'<span class="n">'+types[t].length+'</span></summary><ul>'+
        types[t].map(function(i){return '<li><button type="button" data-open="'+i.id+'" title="'+esc(i.title)+' · '+fdate(i.saved)+'"'+(i.id===drawerId?' aria-current="true"':'')+'><span class="ff">'+esc(FMT[i.fmt]||'파일')+'</span><span class="t">'+(q?hl(i.title,[q]):esc(i.title))+'</span></button></li>';}).join('')+
        '</ul></details>';
    });
    h+='</details>';
  });
  if(!h) h='<div class="empty-t">"'+esc(q)+'"와(과) 맞는 파일이 없어요</div>';
  var st=box.scrollTop; box.innerHTML=h; box.scrollTop=st;
  $$('details',box).forEach(function(dt){ dt.addEventListener('toggle',function(){ if(!(state.treeQ||'').trim()) state.treeOpen[dt.dataset.k]=dt.open; }); });
}
/* 열려 있는 자료를 트리에서 표시(다시 그리지 않고 표시만 바꿈) */
function markTree(){ $$('#tree-list [data-open]').forEach(function(b){ if(b.dataset.open===drawerId) b.setAttribute('aria-current','true'); else b.removeAttribute('aria-current'); }); }
$('#tree-list').addEventListener('click',function(e){ var b=e.target.closest('[data-open]'); if(b) openDrawer(b.dataset.open); });
$('#tree-fold').addEventListener('click',function(){ state.treeOpen={}; renderTree(true); });

/* ================= 라우팅 ================= */
var state={route:'inbox',inboxTab:'all',q:'',mode:'find',filters:{domain:{},type:'',fmt:'',period:''},selected:{},aiPaused:false,universeVersion:-1,dataVersion:0};
var ROUTES=['inbox','search','universe','jobs','prefs'];
function go(r){ if(ROUTES.indexOf(r)<0) r='inbox'; if(location.hash!=='#'+r) location.hash=r; else render(); }
function routeFromHash(){var h=(location.hash||'').slice(1); return ROUTES.indexOf(h)>=0?h:'inbox';}
window.addEventListener('hashchange',function(){state.route=routeFromHash();render();});
$$('.nav').forEach(function(b){b.addEventListener('click',function(){go(b.dataset.go);});});

function render(){
  TODAY=Date.now(); var r=state.route;
  $$('.nav').forEach(function(b){ if(b.dataset.go===r) b.setAttribute('aria-current','page'); else b.removeAttribute('aria-current'); });
  var v=$('#view'); v.className='view'+(r==='universe'?' full':'');
  if(r!=='universe') uniHide();
  if(r==='inbox') renderInbox(v);
  else if(r==='search') renderSearch(v);
  else if(r==='universe') renderUniverse(v);
  else if(r==='jobs') renderJobs(v);
  else renderPrefs(v);
  updateCounts();
}

/* ================= 최근 자료: 정리 단계 한눈에 보기 ================= */
var STAGES=[['queued','대기','mute'],['converting','파일 읽기','run'],['indexing','검색 준비','run'],['analyzing','AI 분석','run'],['done','오늘 완료','ok']];
var TRACK=['파일 읽기','검색 준비','AI 분석','완료'];
function stageOf(i){
  if(i.status==='failed') return 'fail';
  if(i.status==='held'||i.sameNameOf||needsCheck(i)) return 'check';
  if(i.status==='waitai') return 'analyzing';
  if(i.status==='done') return i.saved>=TODAY-864e5 ? 'done' : 'old';
  return i.status;
}
function trackHtml(it){
  var cur={queued:-1,converting:0,indexing:1,analyzing:2,waitai:2}[it.status];
  var failAt=it.status==='failed'?({converting:0,indexing:1,analyzing:2}[it.failStage]||0):-1;
  var lis=TRACK.map(function(label,k){
    var cls='todo', txt=label;
    if(it.status==='done') cls='ok';
    else if(failAt>=0){ cls=k<failAt?'ok':k===failAt?'fail':'todo'; if(k===failAt) txt=label+' 실패'; }
    else if(cur!=null){ if(k<cur) cls='ok'; else if(k===cur){ cls=it.status==='waitai'?'wait':'cur'; if(it.status==='waitai') txt='AI 대기'; } }
    return '<li class="'+cls+'"><i></i><span>'+txt+'</span></li>';
  }).join('');
  return '<ol class="track" aria-label="정리 단계">'+lis+'</ol>';
}
function renderInbox(v){
  var all=live().slice().sort(function(a,b){return b.saved-a.saved;});
  var S={queued:[],converting:[],indexing:[],analyzing:[],done:[],check:[],fail:[]};
  all.forEach(function(i){ var s=stageOf(i); if(S[s]) S[s].push(i); });
  var tab=state.inboxTab; if(tab!=='all' && !S[tab]) tab=state.inboxTab='all';
  /* 실패 목록에서는 다시 시도 중이거나 방금 성공한 자료도 그 자리에 남겨 결과까지 보이게 한다 */
  state.inboxLimit=state.inboxLimit||40;
  var list=tab==='all'?all.slice(0,state.inboxLimit):tab==='fail'?all.filter(function(i){return i.status==='failed'||i.retrying||i.recovered;}):S[tab];
  var running=S.queued.length+S.converting.length+S.indexing.length+S.analyzing.length;
  var h='<div class="wrap">';
  h+='<div class="vhead"><div><h1 class="vt">최근 자료 및 자료 추가</h1><p class="vsub">올린 자료가 어디까지 정리됐는지 한눈에 보고, 실패한 자료는 여기서 바로 다시 시도합니다.</p></div></div>';
  h+='<section class="drop" id="dz"><div class="ic"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 16V4M7 9l5-5 5 5"/><path d="M4 16v4h16v-4"/></svg></div>'+
     '<div style="min-width:0"><h2>아무 파일이나 끌어다 놓으세요</h2><p>화면 어디에 놓아도 됩니다. 여러 파일을 한 번에 끌어와도 되고, 파일 고르기 창에서는 <b>Ctrl</b>·<b>Shift</b>로 여러 개를 고를 수 있어요. <b>Ctrl+V</b>로 스크린샷·글·링크도 바로 저장됩니다.</p>'+
     '<div class="fmts">'+['PDF','Word','Excel','PPT','한글 hwp·hwpx','이미지','스캔본','MD·TXT','URL','유튜브','카톡 대화'].map(function(f){return '<span class="fmt">'+f+'</span>';}).join('')+'</div></div>'+
     '<div class="acts"><button class="btn primary" type="button" id="newnote">새 메모 쓰기</button><button class="btn" type="button" id="pick">파일 여러 개 고르기</button><button class="btn" type="button" id="pickdir">폴더 통째로</button></div></section>';
  /* 정리 단계 막대 */
  h+='<section class="card flow" aria-label="정리 단계"><div class="flow-row">';
  STAGES.forEach(function(s,i){
    if(i) h+='<span class="arrow" aria-hidden="true">→</span>';
    h+='<button type="button" class="stage '+s[2]+'" data-tab="'+s[0]+'" aria-pressed="'+(tab===s[0])+'"><b>'+S[s[0]].length+'</b><span>'+s[1]+'</span></button>';
  });
  h+='<span class="flow-sep" aria-hidden="true"></span>';
  h+='<button type="button" class="stage warn" data-tab="check" aria-pressed="'+(tab==='check')+'"><b>'+S.check.length+'</b><span>확인 필요</span></button>';
  h+='<button type="button" class="stage crit" data-tab="fail" aria-pressed="'+(tab==='fail')+'"><b>'+S.fail.length+'</b><span>실패</span></button>';
  h+='</div><div class="flow-foot">';
  if(running) h+='<span class="badge b-run">정리 중 '+running+'개</span><span>'+etaText()+' 이 화면을 떠나도 계속 진행됩니다.</span>';
  else h+='<span class="badge b-ok">대기 중인 자료 없음</span><span>넣은 자료가 모두 정리됐어요.</span>';
  if(state.aiPaused) h+='<span class="badge b-warn">AI 사용량 한도로 AI 분석만 멈춤 · 검색은 가능</span>';
  if(S.fail.length) h+='<button class="btn sm" type="button" id="retryall">실패 '+S.fail.length+'건 모두 다시 시도</button>';
  if(tab!=='all') h+='<button class="btn ghost sm" type="button" data-tab="all" style="margin-left:auto">전체 보기</button>';
  h+='</div></section>';
  var title={all:'최근 순 · 전체 '+all.length+'개',queued:'대기 중',converting:'파일 읽는 중',indexing:'검색 준비 중',analyzing:'AI 분석 중',done:'오늘 완료',check:'확인이 필요한 자료',fail:'실패한 자료'}[tab];
  h+='<div class="vhead"><h2 style="margin:0;font-size:15px">'+esc(title)+'</h2>'+(tab==='fail'&&S.fail.length?'<span class="when">원본은 그대로 보관돼 있어요</span>':'')+'</div>';
  /* 여러 자료 선택: 체크박스, 이 목록 전체 선택, Shift 범위 선택 */
  state.isel=state.isel||{};
  Object.keys(state.isel).forEach(function(id){ var x=byId(id); if(!x||x.deleted) delete state.isel[id]; });
  var nSel=Object.keys(state.isel).length, allOn=list.length>0 && list.every(function(i){return state.isel[i.id];});
  h+='<section class="card"><div class="listhead"><label class="selall"><input type="checkbox" class="isel" id="selall"'+(allOn?' checked':'')+(list.length?'':' disabled')+'> 이 목록 전체 선택</label>'+
     '<span>'+(nSel?'<b>'+nSel+'개 선택됨</b> · 아래 막대에서 한꺼번에 처리하세요':'체크박스로 여러 자료를 고르세요 · <b>Shift</b>를 누른 채 누르면 그 사이를 한 번에 선택')+'</span></div><div class="list">';
  if(!list.length) h+='<div class="empty">'+(tab==='fail'?'실패한 자료가 없습니다.':tab==='check'?'확인할 자료가 없습니다.':'이 단계에 있는 자료가 없습니다.')+'</div>';
  list.forEach(function(it){
    var showTrack=it.status!=='done' && it.status!=='held' && !it.sameNameOf;
    h+='<div class="irow'+(state.isel[it.id]?' sel':'')+'" data-id="'+it.id+'"><input type="checkbox" class="isel" data-isel="'+it.id+'" aria-label="'+esc(it.title)+' 선택"'+(state.isel[it.id]?' checked':'')+'>'+thumb(it)+'<div style="min-width:0">'+
      '<button class="ititle" type="button" data-open="'+it.id+'">'+esc(it.title)+'</button>'+
      '<div class="imeta">'+(it.status==='done'||it.status==='waitai'?domChip(it.domain)+'<span>'+esc(it.type)+'</span>':'')+'<span class="fmt">'+esc(FMT[it.fmt]||'파일')+'</span>'+langChip(it)+trBadge(it)+
      (it.source==='write'?'<span class="chip">직접 작성</span>':'')+
      (it.status==='done'? it.tags.slice(0,3).map(function(t){return '<span class="chip">'+esc(t)+'</span>';}).join(''):'')+'</div>'+
      (showTrack?trackHtml(it):'')+
      (it.status==='done'&&it.summaryShort?'<p class="isum">'+esc(it.summaryShort)+'</p>':'')+
      '</div><div class="iside">'+statusBadge(it)+'<span class="when">'+rel(it.saved)+'</span>'+
      (needsCheck(it)?'<button class="btn sm" type="button" data-open="'+it.id+'">분류 확인하기</button>':'')+
      (isText(it)&&it.status==='done'?'<button class="btn sm" type="button" data-edit="'+it.id+'">편집</button>':'')+
      '</div>'+
      (it.status==='failed'?'<div class="failbox"><div><b>'+esc(it.error)+'</b><small>'+(it.attempts||1)+'번 시도함 · '+(it.failPlan==='encrypted'?'같은 파일로는 다시 실패해요. 암호를 푼 파일로 바꿔 주세요.':'일시적인 문제면 다시 시도로 해결돼요.')+'</small></div>'+
        '<span class="acts2"><button class="btn sm '+(it.failPlan==='encrypted'?'':'primary')+'" type="button" data-retry="'+it.id+'">다시 시도</button><button class="btn sm '+(it.failPlan==='encrypted'?'primary':'')+'" type="button" data-replace="'+it.id+'">파일 바꾸기</button><button class="btn sm ghost" type="button" data-del="'+it.id+'">삭제</button></span></div>':'')+
      (it.sameNameOf?'<div class="hold"><b>이름이 같은 자료가 이미 있어요.</b><span>내용이 달라요. 어떻게 저장할까요?</span><span style="margin-left:auto;display:flex;gap:6px;flex-wrap:wrap"><button class="btn sm primary" type="button" data-same="version" data-id2="'+it.id+'">새 버전으로 묶기</button><button class="btn sm" type="button" data-same="separate" data-id2="'+it.id+'">별개 자료로 저장</button><button class="btn sm ghost" type="button" data-same="cancel" data-id2="'+it.id+'">취소</button></span></div>':'')+
      (it.status==='held'?'<div class="hold"><b>민감한 정보가 보일 수 있습니다.</b><span>파일 이름에 개인정보로 보이는 단어가 있어요. AI 분석에서 제외할까요?</span><span style="margin-left:auto;display:flex;gap:6px"><button class="btn sm primary" type="button" data-hold="ex" data-id2="'+it.id+'">AI 분석 제외</button><button class="btn sm" type="button" data-hold="go" data-id2="'+it.id+'">그대로 분석</button></span></div>':'')+
      '</div>';
  });
  h+='</div></section>';
  if(tab==='all' && all.length>state.inboxLimit) h+='<p style="text-align:center"><button class="btn" type="button" id="more">40개 더 보기</button></p>';
  if(nSel) h+='<div class="selbar" id="bulkbar" role="region" aria-label="선택한 자료 처리"><b>'+nSel+'개 선택</b>'+
     '<label class="sr" for="bulkdom">카테고리 바꾸기</label><select id="bulkdom"><option value="">카테고리 바꾸기…</option>'+DOMAINS.map(function(d){return '<option value="'+d.key+'">'+d.name+'(으)로 옮기기</option>';}).join('')+'</select>'+
     '<button class="btn sm" type="button" id="bulkdl">원본 내려받기</button><button class="btn sm" type="button" id="bulkre">다시 분석</button><button class="btn sm" type="button" id="bulkdel">삭제</button>'+
     '<button class="btn sm" type="button" id="bulkclear" style="background:none;color:inherit;border-color:transparent;margin-left:auto">선택 해제</button></div>';
  h+='</div>';
  var sc=v.scrollTop, focusId=document.activeElement&&document.activeElement.dataset?document.activeElement.dataset.isel:null;
  v.innerHTML=h; v.scrollTop=sc;
  if(focusId){ var fe=$('[data-isel="'+focusId+'"]',v); if(fe) fe.focus(); }
  /* 선택 */
  function selItems(){ return Object.keys(state.isel).map(byId).filter(function(x){return x && !x.deleted;}); }
  $$('[data-isel]',v).forEach(function(c){ c.addEventListener('click',function(e){
    var id=c.dataset.isel, on=c.checked;
    if(e.shiftKey && state.iselLast){
      var ids=list.map(function(i){return i.id;}), a=ids.indexOf(state.iselLast), b=ids.indexOf(id);
      if(a>=0 && b>=0){ for(var k=Math.min(a,b);k<=Math.max(a,b);k++){ if(on) state.isel[ids[k]]=true; else delete state.isel[ids[k]]; } }
    }
    if(on) state.isel[id]=true; else delete state.isel[id];
    state.iselLast=id; renderInbox(v);
  }); });
  if($('#selall')) $('#selall').onchange=function(){ var on=this.checked; list.forEach(function(i){ if(on) state.isel[i.id]=true; else delete state.isel[i.id]; }); renderInbox(v); };
  if($('#bulkclear')) $('#bulkclear').onclick=function(){ state.isel={}; renderInbox(v); };
  if($('#bulkdl')) $('#bulkdl').onclick=function(){ openDownload(selItems()); };
  if($('#bulkdom')) $('#bulkdom').onchange=function(){
    var k=this.value; if(!k) return; var ids=selItems().map(function(i){return i.id;});
    api('POST','/api/items/bulk',{action:'domain',ids:ids,domain:k}).then(function(r){ state.isel={}; toast(r.count+'개를 '+DOM[k].name+'(으)로 옮겼습니다'); return reload(); });
  };
  if($('#bulkre')) $('#bulkre').onclick=function(){
    var ids=selItems().map(function(i){return i.id;});
    api('POST','/api/items/bulk',{action:'reanalyze',ids:ids}).then(function(r){ state.isel={}; toast(r.count+'개를 다시 분석합니다. 직접 고친 내용은 그대로 둡니다.'); return reload(); });
  };
  if($('#bulkdel')) $('#bulkdel').onclick=function(){
    var ids=selItems().map(function(i){return i.id;});
    api('POST','/api/items/bulk',{action:'trash',ids:ids}).then(function(r){ state.isel={};
      toast(r.count+'개를 삭제했습니다. 30일 안에는 되돌릴 수 있어요.','되돌리기',function(){ api('POST','/api/items/bulk',{action:'restore',ids:ids}).then(reload); });
      return reload(); });
  };
  $('#pick').onclick=function(){$('#file').click();};
  $('#pickdir').onclick=function(){$('#folder').click();};
  $('#newnote').onclick=function(){openEditor(null);};
  if($('#more')) $('#more').onclick=function(){ state.inboxLimit+=40; renderInbox(v); };
  if($('#retryall')) $('#retryall').onclick=function(){ api('POST','/api/items/retry-failed').then(function(r){ toast(r.count+'건을 다시 시도합니다.'); return reload(); }); };
  $$('[data-tab]',v).forEach(function(b){b.onclick=function(){state.inboxTab=(state.inboxTab===b.dataset.tab?'all':b.dataset.tab); if(state.inboxTab!=='fail') items.forEach(function(i){i.recovered=false;}); renderInbox(v);};});
  $$('[data-open]',v).forEach(function(b){b.onclick=function(){openDrawer(b.dataset.open);};});
  $$('[data-edit]',v).forEach(function(b){b.onclick=function(){openEditor(b.dataset.edit);};});
  $$('[data-retry]',v).forEach(function(b){b.onclick=function(){retry(b.dataset.retry);};});
  $$('[data-replace]',v).forEach(function(b){b.onclick=function(){replaceFile(b.dataset.replace);};});
  $$('[data-del]',v).forEach(function(b){b.onclick=function(){trashItem(byId(b.dataset.del));};});
  $$('[data-hold]',v).forEach(function(b){b.onclick=function(){ api('POST','/api/items/'+b.dataset.id2+'/sensitive',{exclude:b.dataset.hold==='ex'}).then(reload); };});
  $$('[data-same]',v).forEach(function(b){b.onclick=function(){ resolveSame(b.dataset.id2,b.dataset.same); };});
  var dz=$('#dz');
  dz.addEventListener('dragover',function(e){e.preventDefault();dz.classList.add('over');});
  dz.addEventListener('dragleave',function(){dz.classList.remove('over');});
}
function refreshIfInbox(){ if(state.route==='inbox') renderInbox($('#view')); else if(state.route==='jobs') renderJobs($('#view')); updateCounts(); }

/* ---- 텍스트 자료(메모·MD·TXT) ---- */
var TEXTFMT={note:1,md:1,txt:1};
function isText(it){return !!TEXTFMT[it.fmt];}
function textOf(it){ return it.text || (it.pages||[]).map(function(p){return p.join('\n\n');}).join('\n\n'); }
function pagesFromText(t){ var paras=String(t).split(/\n{2,}/).map(function(s){return s.trim();}).filter(Boolean); return [paras.length?paras:['(빈 메모)']]; }
function titleFromText(t,fallback){ var m=String(t).match(/^\s*#{1,3}\s+(.+)$/m); if(m) return m[1].trim().slice(0,60); var first=String(t).trim().split('\n')[0]||''; first=first.replace(/^[#>\-*\s]+|\[[ xX]\]\s*/g,'').trim(); return (first||fallback||'새 메모').slice(0,40); }
function plainOf(t){ return String(t).replace(/^\s*#{1,3}\s+.*$/m,'').replace(/^\s*>\s?/gm,'').replace(/\[([^\]]+)\]\([^)]+\)/g,'$1').replace(/[#*`]|\[[ xX]\]/g,'').replace(/^\s*[-]\s+/gm,'').replace(/\s+/g,' ').trim(); }
function mdInline(s){ return esc(s).replace(/\*\*(.+?)\*\*/g,'<b>$1</b>').replace(/`([^`]+)`/g,'<code>$1</code>').replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g,'<a href="$2" target="_blank" rel="noopener">$1</a>'); }
function mdToHtml(t){
  var out=[],list=null,para=[];
  function fp(){ if(para.length){ out.push('<p>'+para.map(mdInline).join('<br>')+'</p>'); para=[]; } }
  function fl(){ if(list){ out.push('<'+list.t+'>'+list.items.map(function(x){return '<li'+(x.c!==null?' class="task'+(x.c?' done':'')+'"':'')+'>'+(x.c!==null?'<span class="box" aria-hidden="true">'+(x.c?'✓':'')+'</span>':'')+mdInline(x.s)+'</li>';}).join('')+'</'+list.t+'>'); list=null; } }
  String(t).split('\n').forEach(function(line){ var m;
    if(/^\s*$/.test(line)){ fp(); fl(); return; }
    if((m=line.match(/^(#{1,3})\s+(.*)$/))){ fp(); fl(); var n=m[1].length+3; out.push('<h'+n+'>'+mdInline(m[2])+'</h'+n+'>'); return; }
    if((m=line.match(/^\s*[-*]\s+(\[( |x|X)\]\s+)?(.*)$/))){ fp(); if(!list||list.t!=='ul'){ fl(); list={t:'ul',items:[]}; } list.items.push({s:m[3],c:m[1]?(m[2].toLowerCase()==='x'):null}); return; }
    if((m=line.match(/^\s*\d+[.)]\s+(.*)$/))){ fp(); if(!list||list.t!=='ol'){ fl(); list={t:'ol',items:[]}; } list.items.push({s:m[1],c:null}); return; }
    if((m=line.match(/^>\s?(.*)$/))){ fp(); fl(); out.push('<blockquote>'+mdInline(m[1])+'</blockquote>'); return; }
    fl(); para.push(line);
  });
  fp(); fl(); return out.join('')||'<p class="muted">(빈 메모)</p>';
}


/* ---- 메모 쓰기·편집 ---- */
var closeGuard=null;
function openEditor(id){
  if(id && !(full[id] && full[id].text!=null)){ fetchFull(id).then(function(){ openEditor(id); }); return; }
  var it=id?Object.assign({},byId(id),full[id]):null, orig=it?textOf(it):'', origTitle=it?it.title:'';
  var mode='write';
  lastFocus=document.activeElement; drawerId=it?it.id:null;
  var h='<div class="scrim" id="scrim"></div><aside class="drawer" role="dialog" aria-modal="true" aria-labelledby="etitle">'+
    '<div class="dhead"><div class="t"><div class="eyebrow">'+(it?'메모 편집 · '+esc(FMT[it.fmt]):'새 메모')+'</div><h2 id="etitle">'+(it?esc(it.title):'메모 쓰기')+'</h2></div><button class="btn ghost" type="button" id="eclose" aria-label="닫기">✕</button></div>'+
    '<div class="dtabs" role="tablist"><button role="tab" type="button" data-em="write" aria-selected="true">쓰기</button><button role="tab" type="button" data-em="view" aria-selected="false">미리보기</button></div>'+
    '<div class="dbody">'+
    '<label class="sr" for="e-title">제목</label><input class="etitle" id="e-title" type="text" placeholder="제목 (비워두면 첫 줄을 제목으로 써요)" value="'+esc(it?it.title:'')+'">'+
    '<label class="sr" for="e-text">내용</label><textarea class="etext" id="e-text" placeholder="자유롭게 적어보세요.&#10;&#10;# 제목   - 목록   - [ ] 할 일   **굵게**">'+esc(orig)+'</textarea>'+
    '<div class="mdv paper" id="e-view" hidden></div>'+
    '<div class="ehint"><span># 제목</span><span>- 목록</span><span>- [ ] 할 일</span><span>**굵게**</span><span>Ctrl+S 저장</span></div>'+
    (it && it.fmt!=='note'?'<div class="note">원본 '+esc(FMT[it.fmt])+' 파일은 그대로 보관하고, 고친 내용은 새 버전으로 저장합니다.</div>':'')+
    (it?'':'<label class="switch"><input type="checkbox" id="e-ex"> AI 분석 안 함 (이 메모는 밖으로 보내지 않음)</label>')+
    '<div class="unsaved" id="e-unsaved" hidden><span>저장하지 않은 내용이 있어요.</span><button class="btn sm" type="button" id="e-discard">저장 안 하고 닫기</button><button class="btn sm primary" type="button" id="e-keep">계속 쓰기</button></div>'+
    '<div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center"><button class="btn primary" type="button" id="e-save">'+(it?'고친 내용 저장':'메모 저장')+'</button><button class="btn" type="button" id="e-cancel">취소</button><span class="when" id="e-count" style="margin-left:auto"></span></div>'+
    '</div></aside>';
  var root=$('#drawer-root'); root.innerHTML=h;
  var ta=$('#e-text'), ti=$('#e-title');
  function count(){ $('#e-count').textContent=ta.value.length+'자'; }
  function dirty(){ return ta.value!==orig || ti.value.trim()!==origTitle; }
  closeGuard=function(){ if(!dirty()) return true; $('#e-unsaved').hidden=false; $('#e-keep').focus(); return false; };
  function setMode(m){ mode=m; $$('[data-em]',root).forEach(function(b){b.setAttribute('aria-selected',String(b.dataset.em===m));}); ta.hidden=m!=='write'; $('#e-view').hidden=m!=='view'; if(m==='view') $('#e-view').innerHTML=mdToHtml(ta.value); else ta.focus(); }
  $$('[data-em]',root).forEach(function(b){b.onclick=function(){setMode(b.dataset.em);};});
  ta.addEventListener('input',function(){ count(); $('#e-unsaved').hidden=true; });
  ti.addEventListener('input',function(){ $('#e-unsaved').hidden=true; });
  /* Tab 들여쓰기 대신 기본 동작 유지(접근성), Ctrl/Cmd+S 저장 */
  root.addEventListener('keydown',function(e){ if((e.ctrlKey||e.metaKey) && (e.key==='s'||e.key==='S'||e.key==='Enter')){ e.preventDefault(); save(); } });
  $('#scrim').onclick=function(){closeDrawer();}; $('#eclose').onclick=function(){closeDrawer();}; $('#e-cancel').onclick=function(){closeDrawer();};
  $('#e-discard').onclick=function(){ closeDrawer(true); };
  $('#e-keep').onclick=function(){ $('#e-unsaved').hidden=true; ta.focus(); };
  function save(){
    var text=ta.value.replace(/\s+$/,''), tt=ti.value.trim();
    if(!text.trim() && !tt){ toast('빈 메모는 저장하지 않았어요. 내용을 적어주세요.'); ta.focus(); return; }
    if(!it){
      api('POST','/api/notes',{title:tt,text:text,aiExcluded:!!($('#e-ex')&&$('#e-ex').checked)}).then(function(n){
        closeDrawer(true);
        toast('메모를 저장했습니다. 정리가 끝나면 검색할 수 있어요.','보기',function(){openDrawer(n.id);});
        if(state.route!=='inbox') go('inbox');
        return reload();
      });
    }else{
      if(text===orig && (!tt || tt===it.title)){ closeGuard=null; toast('바뀐 내용이 없습니다'); drawerTab='preview'; renderDrawer(); return; }
      api('PUT','/api/items/'+it.id+'/text',{title:tt,text:text,base:it.nVersions||0}).then(function(r){
        full[it.id]=r; closeGuard=null;
        toast(text!==orig?'고친 내용을 저장했습니다. 다시 정리하는 중이에요.':'저장했습니다');
        drawerTab='preview'; renderDrawer(); return reload();
      },function(e){ if(e.status===409){ delete full[it.id]; } });
    }
  }
  $('#e-save').onclick=save;
  count(); (it?ta:ti).focus();
  if(it){ ta.focus(); ta.setSelectionRange(ta.value.length,ta.value.length); }
}
$('#btn-add').onclick=function(){$('#file').click();};
$('#btn-note').onclick=function(){openEditor(null);};

/* ---- 여러 자료 원본 한꺼번에 내려받기 ----
   실제 서비스: app이 고른 자료의 원본(SHA-256 파일)을 원래 이름으로 ZIP에 담아 내려준다(GET /api/originals.zip?ids=…).
   프로토타입: 원본 파일이 없고 미리보기 화면은 내려받기를 막으므로, 무엇이 어떤 이름으로 담기는지까지만 보여준다. */
var EXT={pdf:'pdf',docx:'docx',xlsx:'xlsx',csv:'csv',pptx:'pptx',hwp:'hwp',jpg:'jpg',md:'md',txt:'txt',note:'md',zip:'zip',audio:'m4a',url:'html',yt:'html',file:'bin'};
function originalName(it){ var r=it.raw||''; if(/\.[A-Za-z0-9]{1,6}$/.test(r) && !/^https?:/i.test(r)) return r; return it.title.replace(/[\\/:*?"<>|]/g,'_')+'.'+(EXT[it.fmt]||'bin'); }
function openDownload(arr){
  arr=(arr||[]).filter(function(i){return i && !i.deleted;});
  if(!arr.length){ toast('내려받을 자료를 먼저 골라 주세요.'); return; }
  if(closeGuard && !closeGuard()) return;
  lastFocus=document.activeElement; drawerId=null;
  /* 같은 이름이 겹치면 (2), (3)을 붙여 ZIP 안에서 덮어쓰지 않게 한다 */
  var seen={}, rows=arr.map(function(it){ var n=originalName(it), base=n.replace(/(\.[^.]+)$/,''), ext=(n.match(/(\.[^.]+)$/)||['',''])[1], k=n.toLowerCase(), c=seen[k]=(seen[k]||0)+1; return {it:it,name:c>1?base+' ('+c+')'+ext:n,size:it.size||0,link:it.fmt==='url'||it.fmt==='yt'}; });
  var total=rows.reduce(function(s,r){return s+r.size;},0), d=new Date(Date.now()+9*36e5), stamp=d.getUTCFullYear()+pad(d.getUTCMonth()+1)+pad(d.getUTCDate());
  var zipName='MARS_원본_'+arr.length+'개_'+stamp+'.zip', links=rows.filter(function(r){return r.link;}).length;
  var h='<div class="scrim" id="scrim"></div><div class="modal" role="dialog" aria-modal="true" aria-labelledby="dltitle">'+
    '<div class="mhead"><div><div class="eyebrow">원본 내려받기</div><h2 id="dltitle">'+arr.length+'개 자료의 원본</h2></div><button class="btn ghost" type="button" id="dlclose" aria-label="닫기">✕</button></div>'+
    '<div class="mbody"><fieldset class="dlway"><legend class="sr">내려받는 방식</legend>'+
      '<label class="radio"><input type="radio" name="dlway" value="zip" checked><span><b>ZIP 파일 하나로</b><small>'+esc(zipName)+' · 약 '+fsize(Math.round(total*0.92))+'</small></span></label>'+
      '<label class="radio"><input type="radio" name="dlway" value="each"><span><b>파일마다 따로</b><small>'+arr.length+'개 파일 · 합계 '+fsize(total)+' · 브라우저가 여러 파일 받기를 물어볼 수 있어요</small></span></label>'+
    '</fieldset>'+
    '<div class="sect"><h3>담기는 파일</h3><ul class="dllist">'+rows.map(function(r){return '<li><span class="fmt">'+esc(FMT[r.it.fmt]||'파일')+'</span><span class="t" title="'+esc(r.name)+'">'+esc(r.name)+'</span><span class="when">'+(r.size?fsize(r.size):'—')+'</span></li>';}).join('')+'</ul></div>'+
    '<div class="note">넣은 그대로의 원본을 원래 파일 이름으로 내려받아요. 이름이 겹치면 (2)를 붙입니다.'+(links?' 웹페이지·유튜브 '+links+'개는 저장해 둔 페이지(HTML)로 담겨요.':'')+'</div>'+
    '<div style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn primary" type="button" id="dlgo">내려받기</button><button class="btn" type="button" id="dlcancel">취소</button></div>'+
    '</div></div>';
  var root=$('#drawer-root'); root.innerHTML=h;
  $('#scrim').onclick=function(){closeDrawer();}; $('#dlclose').onclick=function(){closeDrawer();}; $('#dlcancel').onclick=function(){closeDrawer();};
  $('#dlgo').focus();
  $('#dlgo').onclick=function(){
    var way=($('input[name=dlway]:checked')||{}).value, b=this;
    b.disabled=true; b.textContent=way==='zip'?'ZIP으로 묶는 중…':'준비하는 중…';
    var ids=arr.map(function(i){return i.id;});
    if(way==='zip' && ids.length>1) saveUrl('/api/originals?ids='+encodeURIComponent(ids.join(',')));
    else ids.forEach(function(id,k){ setTimeout(function(){ saveUrl('/api/items/'+id+'/original'); }, k*400); });
    setTimeout(function(){ closeDrawer(true); toast(way==='zip'&&ids.length>1? zipName+' 내려받기를 시작했어요' : ids.length+'개 파일 내려받기를 시작했어요'); }, 300);
  };
}

/* 폴더 통째로 올리기: 숨김 파일(.으로 시작)은 빼고 한꺼번에 */
$('#folder').onchange=function(e){
  var fs=Array.prototype.slice.call(e.target.files||[]).filter(function(f){ return !/(^|\/)\./.test(f.webkitRelativePath||f.name); });
  e.target.value='';
  if(!fs.length){ toast('폴더에 올릴 파일이 없어요.'); return; }
  toast('폴더에서 파일 '+fs.length+'개를 가져옵니다.');
  acceptFiles(fs,true);
};
$('#file').onchange=function(e){acceptFiles(e.target.files); e.target.value='';};
/* 화면 어디에나 드롭 (FR-ING-01) */
var dragDepth=0;
window.addEventListener('dragenter',function(e){ if(e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types||[],'Files')>=0){ dragDepth++; $('#dropov').hidden=false; } });
window.addEventListener('dragleave',function(){ dragDepth=Math.max(0,dragDepth-1); if(!dragDepth) $('#dropov').hidden=true; });
window.addEventListener('dragover',function(e){ e.preventDefault(); });
window.addEventListener('drop',function(e){ e.preventDefault(); dragDepth=0; $('#dropov').hidden=true; if(e.dataTransfer && e.dataTransfer.files.length) acceptFiles(e.dataTransfer.files); });
/* 붙여넣기 (FR-ING-02) */
document.addEventListener('paste',function(e){
  var t=e.target; if(t && (t.tagName==='INPUT'||t.tagName==='TEXTAREA'||t.isContentEditable)) return;
  var cd=e.clipboardData; if(!cd) return;
  if(cd.files && cd.files.length){ e.preventDefault(); var f=cd.files[0]; var nf=new File([f],'붙여넣은 이미지 '+new Date().toLocaleString('ko-KR').replace(/[:\/]/g,'-')+'.png',{type:f.type}); acceptFiles([nf]); return; }
  var txt=(cd.getData('text')||'').trim(); if(!txt) return;
  e.preventDefault();
  api('POST','/api/items/paste',{text:txt}).then(function(){
    toast('붙여넣은 내용을 저장했습니다.', state.route!=='inbox'?'최근 자료 및 자료 추가':null, function(){go('inbox');});
    return reload();
  });
});


/* 한 번에 바꿔야 이미 넣은 <mark> 태그 안의 글자(예: a)가 다시 바뀌지 않는다 */
function hl(text,terms){
  var list=(terms||[]).filter(function(t){return t && String(t).length>=2;}).map(function(t){return esc(t).replace(/[.*+?^${}()|[\]\\]/g,'\\$&');}).sort(function(a,b){return b.length-a.length;});
  if(!list.length) return esc(text);
  var re=new RegExp('('+list.join('|')+')','gi');
  return esc(text).replace(re,'<mark>$1</mark>');
}

function renderRecs(q,R){
  if(!R || !R.length) return '';
  var anyOpened=R.some(function(r){return r.fromOpened;});
  var h='<section class="card recs" aria-label="연관성이 높은 자료"><div class="recs-head"><b>연관성이 높은 자료 '+R.length+'개</b><span class="ai-label">내용 분석</span>'+
    '<span class="sub">'+(anyOpened?'방금 열어본 자료':'검색한 자료')+'와 제목·본문 내용이 비슷한 순서대로 보여줘요. 제목·본문에 함께 나오는 핵심 단어와 내용의 뜻으로 유사도를 재요.</span></div><ol class="recs-grid">';
  R.forEach(function(r,i){
    h+='<li class="rec"><div class="rec-top"><span class="rank" aria-label="'+(i+1)+'위">'+(i+1)+'</span>'+domChip(r.item.domain)+'<span class="when">'+esc(r.item.type)+'</span>'+
      (r.inResults?'<span class="when">검색 결과에도 있음</span>':'')+'<span class="lv '+(r.pct>=55?'h':'m')+'">연관도 '+r.pct+'%</span></div>'+
      '<div class="meter sm" aria-hidden="true"><i style="width:'+r.pct+'%"></i></div>'+
      '<button class="ititle" type="button" data-open="'+r.item.id+'">'+hl(r.item.title,r.words)+'</button>'+
      '<p class="rec-why">\''+esc(r.anchorTitle)+'\'와(과) '+whyText(r)+'</p>'+
      
      '<div class="rec-act"><button class="btn sm" type="button" data-open="'+r.item.id+'">열기</button><button class="btn sm ghost" type="button" data-norel="'+r.item.id+'">관련 없음</button></div></li>';
  });
  return h+'</ol></section>';
}

function markOpened(q,id){
  var a=recState.opened[q]=(recState.opened[q]||[]).filter(function(x){return x!==id;});
  a.unshift(id); if(a.length>3) a.length=3;
}
function renderSearch(v){
  var q=state.q;
  var h='<div class="wrap">';
  if(!q){
    h+='<div><h1 class="vt">무엇을 찾고 있나요?</h1><p class="vsub">파일 이름을 몰라도 됩니다. 기억나는 내용, 시기, 형식을 섞어서 물어보세요.</p></div>';
    h+='<div id="histbox">'+historyHtml(searchHist)+'</div>';
    h+='<div class="suggest">'+['지난달 고객사 미팅에서 정한 거','환전','확정일자','실손보험','DB 인덱스','pgvector','연말정산 공제','오사카 여행','치과 비용'].map(function(s){return '<button type="button" data-q="'+esc(s)+'">'+esc(s)+'</button>';}).join('')+'</div>';
    h+='<div class="note">입력한 단어뿐 아니라 뜻이 비슷한 자료도 함께 찾습니다. AI 사용 한도에 걸려도 검색은 계속 됩니다.</div></div>';
    v.innerHTML=h; $$('[data-q]',v).forEach(function(b){b.onclick=function(){setQuery(b.dataset.q);};}); renderHistBox(); loadHistory().then(function(){ if(state.route==='search' && !state.q) renderHistBox(); }); return;
  }
  var key=searchKey(q), S=searchCache[key];
  if(!S){ v.innerHTML='<div class="wrap"><div class="vhead"><h1 class="vt">"'+esc(q)+'"</h1></div><div class="empty">찾는 중…</div></div>'; runSearch(q,key).then(function(){ if(state.route==='search' && state.q===q) renderSearch($('#view')); }); return; }
  var res=S.res, und=S.understood, P={toks:S.terms};
  h+='<div class="vhead"><div><h1 class="vt">"'+esc(q)+'"</h1><div class="understood" style="margin-top:6px"><span>이렇게 이해했어요</span>'+und.map(function(u){return '<span class="chip">'+esc(u)+'</span>';}).join('')+'<span>· '+res.length+'개 자료</span></div></div>'+
     '<div class="modes" role="group" aria-label="결과 보기">'+[['find','목록'],['sum','요약'],['ans','AI 답변']].map(function(m){return '<button type="button" data-mode="'+m[0]+'" aria-pressed="'+(state.mode===m[0])+'">'+m[1]+'</button>';}).join('')+'</div></div>';
  h+='<div class="sgrid"><aside class="facets" aria-label="필터">';
  var cnt={}; DOMAINS.forEach(function(d){cnt[d.key]=0;}); res.forEach(function(r){cnt[r.it.domain]++;});
  h+='<div class="facet"><h3>카테고리</h3>'+DOMAINS.map(function(d){return '<label><input type="checkbox" data-fdom="'+d.key+'" '+(state.filters.domain[d.key]?'checked':'')+'> <span class="chip dom" style="--c:'+d.css+'">'+d.name+'</span><span class="n">'+cnt[d.key]+'</span></label>';}).join('')+'</div>';
  h+='<div class="facet"><h3>문서 종류</h3><select id="ftype"><option value="">전체</option>'+DOC_TYPES.map(function(t){return '<option'+(state.filters.type===t?' selected':'')+'>'+t+'</option>';}).join('')+'</select></div>';
  h+='<div class="facet"><h3>파일 형식</h3><select id="ffmt"><option value="">전체</option>'+['pdf','docx','xlsx','pptx','hwp','jpg','url','yt','md'].map(function(f){return '<option value="'+f+'"'+(state.filters.fmt===f?' selected':'')+'>'+FMT[f]+'</option>';}).join('')+'</select></div>';
  h+='<div class="facet"><h3>저장한 날짜</h3><select id="fper"><option value="">전체</option><option value="7"'+(state.filters.period==='7'?' selected':'')+'>최근 7일</option><option value="30"'+(state.filters.period==='30'?' selected':'')+'>최근 30일</option><option value="365"'+(state.filters.period==='365'?' selected':'')+'>최근 1년</option></select></div>';
  h+='</aside><div style="min-width:0;display:flex;flex-direction:column;gap:14px">';
  if(state.aiPaused && state.mode!=='find') h+='<div class="banner"><b>AI 한도에 도달했습니다.</b> 요약과 AI 답변은 한도가 풀리면 다시 됩니다. 검색 목록은 그대로 볼 수 있어요.</div>';
  if(state.mode==='ans' && !state.aiPaused) h+='<div id="ans">'+renderAnswer(q,key)+'</div>';
  if(state.mode==='sum' && !state.aiPaused) h+=renderSummary(res);
  if(!res.length){
    h+='<section class="card"><div class="empty"><b style="color:var(--fg)">저장된 자료에서 찾지 못했습니다.</b><br>다른 표현으로 물어보거나 필터를 풀어보세요. 추측해서 답하지 않습니다.</div></section>';
  }else{
    h+='<section class="card"><div class="list">';
    var recsBox='<div id="recs">'+(S.recs?renderRecs(q,S.recs):'')+'</div>';
    res.slice(0,30).forEach(function(r,ri){
      if(ri===3) h+='</div></section>'+recsBox+'<section class="card"><div class="list">';
      var it=r.it, sn={text:r.snippet,loc:r.loc};
      h+='<div class="res"><input type="checkbox" aria-label="요약에 포함" data-sel="'+it.id+'" '+(state.selected[it.id]?'checked':'')+'><div style="min-width:0">'+
        '<div class="rt"><button class="ititle" type="button" data-open="'+it.id+'">'+hl(it.title,r.terms)+'</button>'+(r.sem?'<span class="why">뜻이 비슷해서 찾음</span>':'')+'</div>'+
        '<div class="imeta">'+domChip(it.domain)+'<span>'+esc(it.type)+'</span><span class="fmt">'+esc(FMT[it.fmt])+'</span>'+langChip(it)+'<span class="when">'+fdate(it.saved)+' 저장</span></div>'+
        '<p class="snip"><span class="loc">'+esc(sn.loc)+'</span>'+hl(sn.text,r.terms)+'</p></div></div>';
    });
    h+='</div></section>'+(res.length<=3?recsBox:'');
  }
  var nsel=Object.keys(state.selected).filter(function(k){return state.selected[k];}).length;
  if(nsel) h+='<div class="selbar"><span>'+nsel+'개 선택</span><button class="btn sm" type="button" id="sumsel">선택한 자료 요약</button><button class="btn sm" type="button" id="dlsel">원본 내려받기</button><button class="btn sm" type="button" id="clrsel" style="background:none;color:inherit;border-color:transparent">선택 해제</button></div>';
  h+='</div></div></div>';
  v.innerHTML=h;
  $$('[data-mode]',v).forEach(function(b){b.onclick=function(){state.mode=b.dataset.mode;renderSearch(v);};});
  /* 결과나 추천을 열면 그 자료를 기준으로 추천을 다시 계산한다 */
  $$('[data-open]',v).forEach(function(b){b.onclick=function(){ var id=b.dataset.open; markOpened(q,id); recordOpened(key,id); loadRecs(q,key); openDrawer(id); };});
  if(res.length && !S.recs) loadRecs(q,key);
  if(state.mode==='ans' && !state.aiPaused && !S.answer) loadAnswer(q,key);
  $$('[data-norel]',v).forEach(function(b){b.onclick=function(){
    var id=b.dataset.norel, it=byId(id);
    api('POST','/api/recommend/dismiss',{q:q,id:id}).then(function(){ loadRecs(q,key); });
    toast('이 검색에서는 \''+it.title+'\'을(를) 연관 자료로 보여주지 않을게요','되돌리기',function(){ api('POST','/api/recommend/dismiss',{q:q,id:id,undo:true}).then(function(){ loadRecs(q,key); }); });
  };});
  $$('[data-cite]',v).forEach(function(b){b.onclick=function(){ recordOpened(key,b.dataset.cite); openDrawer(b.dataset.cite);};});
  $$('[data-fdom]',v).forEach(function(c){c.onchange=function(){state.filters.domain[c.dataset.fdom]=c.checked;renderSearch(v);};});
  $('#ftype').onchange=function(){state.filters.type=this.value;renderSearch(v);};
  $('#ffmt').onchange=function(){state.filters.fmt=this.value;renderSearch(v);};
  $('#fper').onchange=function(){state.filters.period=this.value;renderSearch(v);};
  $$('[data-sel]',v).forEach(function(c){c.onchange=function(){state.selected[c.dataset.sel]=c.checked;renderSearch(v);};});
  if($('#sumsel')) $('#sumsel').onclick=function(){state.mode='sum';renderSearch(v);v.scrollTop=0;};
  if($('#clrsel')) $('#clrsel').onclick=function(){state.selected={};renderSearch(v);};
  if($('#dlsel')) $('#dlsel').onclick=function(){ openDownload(Object.keys(state.selected).filter(function(k){return state.selected[k];}).map(byId)); };
}
function renderAnswer(q,key){
  var A=(searchCache[key]||{}).answer;
  var h='<section class="card answer"><div class="ai-label">AI 답변 · 저장된 자료만 근거로 함</div>';
  if(!A) return h+'<p class="muted">자료를 읽고 답을 만드는 중…</p></section>';
  if(!A.sentences.length) return h+'<p>'+esc(A.note||'저장된 자료에서 찾지 못했습니다. 근거 없이 추측하지 않습니다.')+'</p></section>';
  h+='<p>저장된 자료 '+A.sources.length+'개를 근거로 정리했습니다.'+(A.note?' <span class="muted">'+esc(A.note)+'</span>':'')+'</p><ul>';
  A.sentences.forEach(function(s){ var src=A.sources[s.cite-1]; h+='<li>'+esc(s.text)+' <button class="cite" type="button" data-cite="'+src.id+'" aria-label="출처 '+s.cite+' 열기">'+s.cite+'</button></li>'; });
  h+='</ul><div class="srcs">'+A.sources.map(function(s,i){return '<button type="button" data-cite="'+s.id+'">['+(i+1)+'] '+esc(s.title)+' · '+esc(s.loc)+'</button>';}).join('')+'</div></section>';
  return h;
}
function renderSummary(res){
  var ids=Object.keys(state.selected).filter(function(k){return state.selected[k];});
  var list=ids.length? ids.map(byId).filter(Boolean) : res.slice(0,5).map(function(r){return r.it;}).filter(Boolean);
  var h='<section class="card answer"><div class="ai-label">AI 요약 · 저장해 둔 요약을 모음 · '+(ids.length?'선택한 ':'상위 ')+list.length+'개 자료</div>';
  if(!list.length) return h+'<p>요약할 자료가 없습니다.</p></section>';
  var byType={}; list.forEach(function(it){(byType[it.type]=byType[it.type]||[]).push(it);});
  h+='<p>'+Object.keys(byType).map(function(t){return t+' '+byType[t].length+'개';}).join(', ')+'를 묶어 요약했습니다.</p><ul>';
  list.forEach(function(it){ h+='<li><b>'+esc(it.title)+'</b>: '+esc(it.summaryShort)+' <button class="cite" type="button" data-cite="'+it.id+'">원문</button></li>'; });
  h+='</ul></section>'; return h;
}
function setQuery(q){ state.q=q; $('#gq').value=q; state.selected={}; if(state.route!=='search') go('search'); else renderSearch($('#view')); }
$('#gform').addEventListener('submit',function(e){e.preventDefault(); setQuery($('#gq').value.trim());});
document.addEventListener('keydown',function(e){
  var t=e.target, typing=t && (t.tagName==='INPUT'||t.tagName==='TEXTAREA'||t.tagName==='SELECT');
  if(e.key==='/' && !typing){ e.preventDefault(); $('#gq').focus(); }
  if(e.key==='Escape' && $('#drawer-root').firstChild){ closeDrawer(); }
});


/* ================= 자료 상세 (FR-VIEW) ================= */
var drawerTab='preview', drawerId=null, lastFocus=null;
function openDrawer(id){ if(closeGuard && !closeGuard()) return; closeGuard=null; drawerId=id; drawerTab='preview'; if(!$('#drawer-root').firstChild) lastFocus=document.activeElement; renderDrawer(); fetchFull(id).then(function(){ if(drawerId===id && !closeGuard) renderDrawer(); }); loadRelated(id); }
function closeDrawer(force){ if(!force && closeGuard && !closeGuard()) return; closeGuard=null; $('#drawer-root').innerHTML=''; drawerId=null; markTree(); if(lastFocus && lastFocus.focus && document.body.contains(lastFocus)) lastFocus.focus(); }
function renderPreview(it){
  if(!it.pages) return '<div class="empty">불러오는 중…</div>';
  if(isText(it)) return '<div class="paper mdv">'+mdToHtml(textOf(it))+'</div>';
  if(it.fmt==='jpg') return '<div class="paper" style="padding:8px"><img src="/api/items/'+it.id+'/original?inline=1" alt="'+esc(it.title)+'" style="max-width:100%;border-radius:8px;display:block"></div><div class="md">'+esc([].concat.apply([],it.pages||[]).join('\n'))+'</div>';
  if(it.fmt==='pdf') return '<div class="paper" style="padding:0;overflow:hidden"><iframe title="'+esc(it.title)+' 원본" src="/api/items/'+it.id+'/original?inline=1" style="width:100%;height:60vh;border:0"></iframe></div>';
  if(it.fmt==='xlsx'||it.fmt==='csv'){
    return it.pages.map(function(pg,i){ var rows=pg.filter(function(p){return /\|/.test(p);}).slice(0,60).map(function(p){return p.replace(/^\||\|$/g,'').split('|').map(function(c){return c.trim();});}).filter(function(r){return !r.every(function(c){return /^-+$/.test(c);});});
      return '<div class="paper"><h4>'+esc(it.title)+' · 시트 '+(i+1)+'</h4>'+(rows.length?'<div class="scrollx"><table>'+rows.map(function(r,k){return '<tr>'+r.map(function(c){return k?'<td>'+esc(c)+'</td>':'<th>'+esc(c)+'</th>';}).join('')+'</tr>';}).join('')+'</table></div>':pg.map(function(p){return '<p>'+esc(p)+'</p>';}).join(''))+'</div>'; }).join('');
  }
  if(it.fmt==='url'||it.fmt==='yt') return '<div class="paper"><h4>'+esc(it.title)+'</h4>'+it.pages[0].slice(1).map(function(p){return '<p>'+esc(p)+'</p>';}).join('')+'<p class="pg">'+(it.fmt==='yt'?'자막 기반 요약':'저장해 둔 페이지 스냅샷')+'</p></div>';
  return it.pages.map(function(pg,i){ return '<div class="paper">'+(i===0?'<h4>'+esc(pg[0])+'</h4>':'')+pg.slice(i===0?1:0).map(function(p){return p==='TABLE'?'':'<p>'+esc(p)+'</p>';}).join('')+'<div class="pg">— '+(i+1)+' / '+it.pages.length+' —</div></div>'; }).join('');
}
function renderDrawer(){
  var base=byId(drawerId); if(!base){closeDrawer();return;}
  var it=Object.assign({},base,full[drawerId]||{});
  var dom=DOM[it.domain];
  var h='<div class="scrim" id="scrim"></div><aside class="drawer" role="dialog" aria-modal="true" aria-labelledby="dtitle">';
  h+='<div class="dhead"><div class="t"><div class="imeta">'+domChip(it.domain)+'<span>'+esc(it.type)+'</span><span class="fmt">'+esc(FMT[it.fmt])+'</span>'+statusBadge(it)+'</div><h2 id="dtitle">'+esc(it.title)+'</h2></div>'+
     (isText(it)?'<button class="btn" type="button" id="dedit"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 20h4L19 9l-4-4L4 16z"/></svg>편집</button>':'')+
     '<button class="btn ghost" type="button" id="dclose" aria-label="닫기">✕</button></div>';
  if(it.status==='failed') h+='<div class="failbox" style="margin:0 20px 8px"><div><b>'+esc(it.error)+'</b><small>'+(it.attempts||1)+'번 시도함 · 원본은 그대로 보관돼 있어요</small></div><span class="acts2"><button class="btn sm" type="button" id="dretry">다시 시도</button><button class="btn sm" type="button" id="dreplace">파일 바꾸기</button></span></div>';
  h+=translationBox(it);
  h+='<div class="dtabs" role="tablist">'+drawerTabs(it).map(function(t){return '<button role="tab" type="button" data-dt="'+t[0]+'" aria-selected="'+(drawerTab===t[0])+'">'+t[1]+'</button>';}).join('')+'</div>';
  h+='<div class="dbody">';
  if(drawerTab==='tr' && !it.translation) drawerTab='preview';
  if(drawerTab==='tr'){ h+=translationTab(it); }
  else if(drawerTab==='preview'){
    h+='<div class="ai-label">AI 요약'+((it.overrides||{}).summaryShort?' · 직접 수정함':'')+'</div><p style="margin:-10px 0 0;line-height:1.7">'+esc(it.summaryLong||it.summaryShort||'아직 분석 중입니다.')+'</p>';
    h+=renderPreview(it);
    h+='<div style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn" type="button" id="dl">원본 내려받기</button>'+(it.nVersions?'<span class="note">이전 버전 '+it.nVersions+'개 보관 중</span>':'')+'</div>';
  }else if(drawerTab==='text'){
    var md=isText(it)?textOf(it):'# '+it.title+'\n\n'+(it.pages||[]).map(function(pg,i){return '<!-- '+(LOCW[it.fmt]==='슬라이드'?'슬라이드':LOCW[it.fmt]==='시트'?'시트':'페이지')+' '+(i+1)+' -->\n'+pg.filter(function(p){return p!=='TABLE';}).join('\n\n');}).join('\n\n');
    h+='<div class="note">어떤 파일이든 글자를 뽑아 이렇게 저장합니다. 검색은 이 텍스트를 문단 단위로 찾습니다.</div><div class="md">'+esc(md)+'</div>';
  }else{
    var ov=function(k){return it.overrides[k]?'<span class="ovr">직접 수정</span>':'';};
    h+='<form class="form" id="dform">'+
      '<label for="f-title">제목'+ov('title')+'</label><input type="text" id="f-title" value="'+esc(it.title)+'">'+
      '<label for="f-dom">카테고리'+ov('domain')+'</label><select id="f-dom">'+DOMAINS.map(function(d){return '<option value="'+d.key+'"'+(d.key===it.domain?' selected':'')+'>'+d.name+'</option>';}).join('')+'</select>'+
      '<label for="f-type">문서 종류'+ov('type')+'</label><select id="f-type">'+DOC_TYPES.map(function(t){return '<option'+(t===it.type?' selected':'')+'>'+t+'</option>';}).join('')+'</select>'+
      '<label for="f-tag">태그'+ov('tags')+'</label><div class="tagedit" id="tagbox">'+it.tags.map(function(t,i){return '<span class="chip">'+esc(t)+'<button type="button" data-rmtag="'+i+'" aria-label="'+esc(t)+' 태그 빼기">×</button></span>';}).join('')+'<input id="f-tag" placeholder="태그 추가 후 Enter"></div>'+
      '<label for="f-sum">요약'+ov('summaryShort')+'</label><textarea id="f-sum">'+esc(it.summaryShort)+'</textarea>'+
      '<label>AI 분석</label><label class="switch" style="color:var(--fg)"><input type="checkbox" id="f-ex" '+(it.aiExcluded?'checked':'')+'> AI 분석 안 함 (이 자료는 밖으로 보내지 않음)</label>'+
      '</form>';
    h+='<div style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn primary" type="button" id="dsave">저장</button><button class="btn" type="button" id="dre">다시 분석</button><button class="btn danger" type="button" id="dtrash" style="margin-left:auto">삭제</button></div>';
    h+='<div class="note">직접 고친 내용은 AI가 다시 분석해도 바뀌지 않습니다.</div>';
    h+='<dl class="kv"><dt>저장일</dt><dd>'+fdate(it.saved)+'</dd><dt>문서 작성일</dt><dd>'+(it.docDate?fdate(it.docDate)+' (AI 추정)':'—')+'</dd><dt>크기</dt><dd>'+fsize(it.size)+'</dd><dt>AI 확신도</dt><dd>'+(it.confidence?Math.round(it.confidence*100)+'%':'—')+'</dd><dt>추가 방법</dt><dd>'+({upload:'파일 올리기',paste:'붙여넣기',kakao:'카톡 대화',folder:'폴더 통째로 올리기',write:'직접 작성'}[it.source]||it.source)+'</dd><dt>AI 모델</dt><dd>'+(it.aiExcluded?'사용 안 함':esc(it.model||'—'))+'</dd><dt>원본 파일</dt><dd>'+esc(it.raw||'—')+'</dd></dl>';
    h+='<div class="sect"><h3>고친 기록</h3><div class="hist">'+((it.history||[]).length?it.history.slice().reverse().map(function(x){return '<div><b>'+esc(x.field)+'</b> '+esc(x.before)+' → '+esc(x.after)+' · 나 · '+fdate(x.at)+' '+new Date(x.at).toTimeString().slice(0,5)+'</div>';}).join(''):'<div>아직 고친 적이 없습니다.</div>')+'</div></div>';
  }
  var R=relatedCache[it.id]||[];
  if(R.length) h+='<div class="sect"><h3>관련 자료</h3><div class="rel">'+R.map(function(x){return '<button type="button" data-rel="'+x.item.id+'"><span class="chip dom" style="--c:'+DOM[x.item.domain].css+'">'+esc(DOM[x.item.domain].name)+'</span><span>'+esc(x.item.title)+'</span><small>'+esc(x.why)+'</small></button>';}).join('')+'</div></div>';
  h+='</div></aside>';
  var root=$('#drawer-root'); root.innerHTML=h; markTree();
  $('#scrim').onclick=closeDrawer; $('#dclose').onclick=closeDrawer; $('#dclose').focus();
  $$('[data-dt]',root).forEach(function(b){b.onclick=function(){drawerTab=b.dataset.dt;renderDrawer();};});
  bindTranslation(it,root);
  $$('[data-rel]',root).forEach(function(b){b.onclick=function(){openDrawer(b.dataset.rel);};});
  if($('#dl')) $('#dl').onclick=function(){ openDownload([it]); };
  if($('#dedit')) $('#dedit').onclick=function(){ openEditor(it.id); };
  if($('#dretry')) $('#dretry').onclick=function(){ retry(it.id); };
  if($('#dreplace')) $('#dreplace').onclick=function(){ replaceFile(it.id); };
  if(drawerTab==='info'){
    $('#f-tag').addEventListener('keydown',function(e){ if(e.key==='Enter'){ e.preventDefault(); var v=this.value.trim(); if(v && it.tags.indexOf(v)<0) patchItem(it.id,{tags:it.tags.concat([v])}).then(function(){ $('#f-tag').focus(); }); } });
    $$('[data-rmtag]',root).forEach(function(b){b.onclick=function(){var t=it.tags.slice(); t.splice(+b.dataset.rmtag,1); patchItem(it.id,{tags:t});};});
    $('#dsave').onclick=function(){
      var ch={};
      [['title',$('#f-title').value.trim()],['domain',$('#f-dom').value],['type',$('#f-type').value],['summaryShort',$('#f-sum').value.trim()]].forEach(function(f){ if(f[1] && it[f[0]]!==f[1]) ch[f[0]]=f[1]; });
      var ex=$('#f-ex').checked; if(ex!==it.aiExcluded) ch.aiExcluded=ex;
      if(!Object.keys(ch).length){ toast('바뀐 내용이 없습니다'); return; }
      patchItem(it.id,ch).then(function(){ toast('저장했습니다'); });
    };
    $('#dre').onclick=function(){ api('POST','/api/items/bulk',{action:'reanalyze',ids:[it.id]}).then(function(){ closeDrawer(); toast('\''+it.title+'\'을(를) 다시 분석합니다. 직접 고친 내용은 그대로 둡니다.'); return reload(); }); };
    $('#dtrash').onclick=function(){ trashItem(base); };
  }
}

/* ================= 자료 우주 (FR-3D) ================= */
var U=null;
function uniHide(){ if(U){ U.active=false; if(U.root.parentNode) U.root.parentNode.removeChild(U.root); } }
function renderUniverse(v){
  v.innerHTML='';
  if(!window.THREE || !THREE.OrbitControls){ v.innerHTML='<div class="empty" style="padding:60px">3D 라이브러리를 불러오지 못했습니다. 새로고침해 주세요.</div>'; return; }
  if(!U){ try{ U=createUniverse(); }catch(e){ v.innerHTML='<div class="empty" style="padding:60px">이 브라우저에서는 WebGL을 쓸 수 없어 3D 화면을 표시하지 못했습니다.</div>'; U=null; return; } }
  v.appendChild(U.root); U.active=true;
  if(state.universeVersion!==state.dataVersion){ U.build(); state.universeVersion=state.dataVersion; }
  U.resize(); U.start();
}
function createUniverse(){
  var root=document.createElement('div'); root.id='uni';
  root.innerHTML='<div class="uui"><div class="ubar"><h1 class="hit">3D 지도</h1><div class="useg uglass hit" role="group" aria-label="보기 방식"><button type="button" data-uv="space" aria-pressed="true">3D</button><button type="button" data-uv="map" aria-pressed="false">2D</button><button type="button" data-uv="time" aria-pressed="false">날짜순</button></div><button type="button" class="ubtn hit" id="uspin" aria-pressed="true">자동 회전</button><button type="button" class="ubtn hit" id="ulist" aria-pressed="true" aria-controls="upanel">목록</button></div>'+
    '<div class="ustage"><nav class="ucrumb uglass hit" id="ucrumb" aria-label="현재 위치"></nav><aside class="upanel uglass hit" id="upanel"><div class="ph"><div><div class="e" id="ueb"></div><h2 id="uti"></h2></div><button type="button" class="ux" id="uclose" aria-label="목록 닫기">✕</button></div><div class="pb" id="ubody"></div></aside></div></div><div id="utip" hidden></div>';
  var renderer=new THREE.WebGLRenderer({antialias:true});
  renderer.setPixelRatio(Math.min(window.devicePixelRatio||1,2)); renderer.setClearColor(0x0A0F1E,1);
  root.insertBefore(renderer.domElement,root.firstChild);
  var scene=new THREE.Scene(); scene.fog=new THREE.FogExp2(0x0A0F1E,0.0021);
  var camera=new THREE.PerspectiveCamera(50,1,0.1,3000);
  var controls=new THREE.OrbitControls(camera,renderer.domElement);
  controls.enableDamping=true; controls.dampingFactor=0.08; controls.minDistance=3; controls.maxDistance=650; controls.autoRotateSpeed=0.55;
  var srand=mulberry(7);
  var GOLD=Math.PI*(3-Math.sqrt(5));
  function fib(i,n){ if(n===1) return new THREE.Vector3(0,1,0); var y=1-(i+0.5)/n*2,r=Math.sqrt(1-y*y),p=i*GOLD; return new THREE.Vector3(Math.cos(p)*r,y,Math.sin(p)*r); }
  (function(){ var g=new THREE.BufferGeometry(),N=1400,p=new Float32Array(N*3); for(var i=0;i<N;i++){ var q=fib(i,N).multiplyScalar(700+srand()*500); p[i*3]=q.x;p[i*3+1]=q.y;p[i*3+2]=q.z; } g.setAttribute('position',new THREE.BufferAttribute(p,3)); scene.add(new THREE.Points(g,new THREE.PointsMaterial({color:0x8090b8,size:1.6,sizeAttenuation:false,fog:false,transparent:true,opacity:.55}))); })();
  function canvasTex(draw){ var c=document.createElement('canvas'); c.width=c.height=128; draw(c.getContext('2d')); return new THREE.CanvasTexture(c); }
  var HALO=canvasTex(function(x){var g=x.createRadialGradient(64,64,0,64,64,64);g.addColorStop(0,'rgba(255,255,255,1)');g.addColorStop(.25,'rgba(255,255,255,.35)');g.addColorStop(1,'rgba(255,255,255,0)');x.fillStyle=g;x.fillRect(0,0,128,128);});
  var RING=canvasTex(function(x){x.strokeStyle='rgba(255,255,255,.95)';x.lineWidth=4;x.beginPath();x.arc(64,64,56,0,Math.PI*2);x.stroke();});
  var FONT='"IBM Plex Sans KR","Apple SD Gothic Neo","Malgun Gothic",sans-serif';
  function label(text,css,h,weight){ var c=document.createElement('canvas'),x=c.getContext('2d'),fs=64; x.font=weight+' '+fs+'px '+FONT; var w=Math.ceil(x.measureText(text).width)+36; c.width=w;c.height=fs+30; x.font=weight+' '+fs+'px '+FONT; x.textBaseline='middle'; x.shadowColor='rgba(0,0,0,.95)'; x.shadowBlur=12; x.fillStyle=css; x.fillText(text,18,c.height/2); var t=new THREE.CanvasTexture(c); t.minFilter=THREE.LinearFilter; var s=new THREE.Sprite(new THREE.SpriteMaterial({map:t,transparent:true,depthWrite:false,depthTest:false})); s.userData.w=h*w/c.height; s.userData.h=h; s.renderOrder=10; return s; }
  var SPHERE=new THREE.SphereGeometry(1,20,14), RAD=[3.2,4.4,1.9,0.78], HS=[30,34,8,2.6], HO=[.5,.6,.45,.5], LH=[5,6.2,2.5,1.15];
  var group=null, nodes=[], docs=[], pairs=[], treePos, treeCol, tree, relE, relPos, ring=new THREE.Sprite(new THREE.SpriteMaterial({map:RING,transparent:true,depthWrite:false,depthTest:false})), timeG=null;
  ring.renderOrder=11; ring.visible=false; scene.add(ring);
  var view='space', focus=null, autoSpin=!REDUCE, layoutTween=null, camTween=null, running=false, D0=Date.UTC(2025,2,1), D1=TODAY;
  var DEF={space:{p:new THREE.Vector3(0,95,215),t:new THREE.Vector3()},map:{p:new THREE.Vector3(0,290,.01),t:new THREE.Vector3()},time:{p:new THREE.Vector3(-10,72,180),t:new THREE.Vector3(-18,0,0)}};
  var DIST={space:[0,66,25,9],map:[0,105,40,14],time:[0,150,72,13]};
  function timeX(t){return -100+(Math.min(Math.max(t,D0),D1)-D0)/(D1-D0)*215;}
  function laneZ(i){return -48+i*32;}
  function isAnc(a,b){for(var p=b.parent;p;p=p.parent){if(p===a)return true;}return false;}
  function descDocs(n){return n.level===3?[n]:docs.filter(function(d){return isAnc(n,d);});}
  function add(o){o.children=[];o.layouts={};o.pos=new THREE.Vector3();o.from=new THREE.Vector3();o.alpha=1;o.at=1;nodes.push(o);if(o.parent)o.parent.children.push(o);return o;}
  function build(){
    if(group){ scene.remove(group); group.traverse(function(o){ if(o.material){ if(o.material.map && o.material.map!==HALO && o.material.map!==RING) o.material.map.dispose(); o.material.dispose(); } if(o.geometry && o.geometry!==SPHERE) o.geometry.dispose(); }); }
    group=new THREE.Group(); scene.add(group); nodes=[]; pairs=[];
    var rootN=add({level:0,name:'나의 자료',hex:'#ffffff'});
    var data=done();
    DOMAINS.forEach(function(d,i){
      var list=data.filter(function(it){return it.domain===d.key;}); if(!list.length) return;
      var dn=add({level:1,name:d.name,hex:d.hex,parent:rootN,di:i});
      var types=[]; list.forEach(function(it){ if(types.indexOf(it.type)<0) types.push(it.type); });
      types.forEach(function(tn){ var tnode=add({level:2,name:tn,hex:d.hex,parent:dn}); list.filter(function(it){return it.type===tn;}).forEach(function(it){ add({level:3,name:it.title,hex:d.hex,parent:tnode,item:it}); }); });
    });
    docs=nodes.filter(function(n){return n.level===3;});
    docs.forEach(function(a){ a.related=docs.filter(function(b){return b!==a && a.item.tags.some(function(t){return b.item.tags.indexOf(t)>=0;});}).map(function(b){return {n:b,s:a.item.tags.filter(function(t){return b.item.tags.indexOf(t)>=0;}).length+(b.parent!==a.parent?.6:0)};}).sort(function(x,y){return y.s-x.s;}).slice(0,4).map(function(x){return x.n;}); });
    rootN.layouts={space:new THREE.Vector3(),map:new THREE.Vector3(),time:new THREE.Vector3(-172,0,0)};
    var doms=rootN.children;
    doms.forEach(function(d,i){
      var a=d.di/4*Math.PI*2+Math.PI/4;
      d.layouts={space:new THREE.Vector3(Math.cos(a)*72,(d.di%2?16:-16),Math.sin(a)*72),map:new THREE.Vector3(Math.cos(a)*84,0,Math.sin(a)*84),time:new THREE.Vector3(-150,0,laneZ(d.di))};
      var m=d.children.length;
      d.children.forEach(function(t,j){
        var ta=a+j/m*Math.PI*2, off=j-(m-1)/2;
        t.layouts={space:d.layouts.space.clone().add(fib(j,m).multiplyScalar(24)),map:d.layouts.map.clone().add(new THREE.Vector3(Math.cos(ta)*28,0,Math.sin(ta)*28)),time:new THREE.Vector3(-128,off*3.4,laneZ(d.di))};
        var n=t.children.length;
        t.children.forEach(function(doc,k){ var da=k/n*Math.PI*2+ta, dr=5+(k%2)*1.9;
          doc.layouts={space:t.layouts.space.clone().add(fib(k,n).multiplyScalar(3.6+n*.35)),map:t.layouts.map.clone().add(new THREE.Vector3(Math.cos(da)*dr,0,Math.sin(da)*dr)),time:new THREE.Vector3(timeX(doc.item.saved),off*3.4,laneZ(d.di)+((k%3)-1)*2.2)}; });
      });
    });
    nodes.forEach(function(n){
      n.pos.copy(n.layouts[view]); n.r=RAD[n.level];
      var col=n.level===0?new THREE.Color(0xffffff):new THREE.Color(n.hex); if(n.level===2) col.lerp(new THREE.Color(0xffffff),.35);
      n.mesh=new THREE.Mesh(SPHERE,new THREE.MeshBasicMaterial({color:col,transparent:true})); n.mesh.scale.setScalar(n.r);
      n.halo=new THREE.Sprite(new THREE.SpriteMaterial({map:HALO,color:col,transparent:true,opacity:HO[n.level],depthWrite:false,blending:THREE.AdditiveBlending})); n.halo.scale.setScalar(HS[n.level]/n.r); n.mesh.add(n.halo);
      var lc=n.level===3?'#E7EBF6':n.level===0?'#ffffff':'#'+new THREE.Color(n.hex).lerp(new THREE.Color(0xffffff),.15).getHexString();
      n.label=label(n.name,lc,LH[n.level],n.level<2?700:500); n.label.scale.set(n.label.userData.w/n.r,n.label.userData.h/n.r,1); n.label.position.y=(n.r+n.label.userData.h*.85)/n.r; n.label.visible=n.level<3; n.mesh.add(n.label);
      n.mesh.position.copy(n.pos); group.add(n.mesh);
      if(n.parent) pairs.push([n.parent,n]);
    });
    var g=new THREE.BufferGeometry(); treePos=new Float32Array(pairs.length*6); treeCol=new Float32Array(pairs.length*6);
    g.setAttribute('position',new THREE.BufferAttribute(treePos,3)); g.setAttribute('color',new THREE.BufferAttribute(treeCol,3));
    tree=new THREE.LineSegments(g,new THREE.LineBasicMaterial({vertexColors:true,transparent:true,depthWrite:false,blending:THREE.AdditiveBlending})); group.add(tree);
    var g2=new THREE.BufferGeometry(); relPos=new Float32Array(24); g2.setAttribute('position',new THREE.BufferAttribute(relPos,3)); g2.setDrawRange(0,0);
    relE=new THREE.LineSegments(g2,new THREE.LineBasicMaterial({color:0xffffff,transparent:true,opacity:.85,depthWrite:false})); group.add(relE);
    timeG=new THREE.Group(); var y=-16,z=70;
    var ag=new THREE.BufferGeometry(); ag.setAttribute('position',new THREE.BufferAttribute(new Float32Array([timeX(D0),y,z,timeX(D1),y,z]),3)); timeG.add(new THREE.LineSegments(ag,new THREE.LineBasicMaterial({color:0x8f99b8})));
    for(var yr=2025,mo=2;;){ var t=Date.UTC(yr,mo,1); if(t>D1) break; var lb=label(yr+'.'+pad(mo+1),'#8F99B8',2.6,500); lb.scale.set(lb.userData.w,lb.userData.h,1); lb.position.set(timeX(t),y-3,z); timeG.add(lb); mo+=3; if(mo>11){mo-=12;yr++;} }
    timeG.visible=view==='time'; group.add(timeG);
    focus=nodes[0]; emphasis(); panel(); crumbs();
    if(!REDUCE && !U_intro){ U_intro=true; camera.position.set(0,190,460); controls.target.set(0,0,0); flyTo(focus,2200); }
    else { camera.position.copy(DEF[view].p); controls.target.copy(DEF[view].t); }
  }
  var U_intro=false;
  function ease(k){return k<.5?4*k*k*k:1-Math.pow(-2*k+2,3)/2;}
  function fpoint(n){ if(n.level===0) return DEF[view].t.clone(); if(view==='time'&&n.level<3){ var ds=descDocs(n),c=new THREE.Vector3(); ds.forEach(function(d){c.add(d.layouts.time);}); return c.multiplyScalar(1/ds.length);} return n.layouts[view].clone(); }
  function flyTo(n,dur){ var t=fpoint(n),p; if(n.level===0) p=DEF[view].p.clone(); else { var dir=view==='map'?new THREE.Vector3(0,1,.002):camera.position.clone().sub(controls.target); if(dir.lengthSq()<1e-6) dir.set(0,.45,1); dir.normalize(); p=t.clone().add(dir.multiplyScalar(DIST[view][n.level])); } camTween={t0:performance.now(),dur:REDUCE?0:(dur||1100),fp:camera.position.clone(),tp:p,ft:controls.target.clone(),tt:t}; }
  function emphasis(){
    var relN=focus.level===3?focus.related:[];
    nodes.forEach(function(n){ var a=1;
      if(focus.level===1||focus.level===2) a=(n===focus||isAnc(focus,n)||isAnc(n,focus))?1:.16;
      else if(focus.level===3){ if(n===focus||isAnc(n,focus)||relN.indexOf(n)>=0) a=1; else if(n.parent===focus.parent) a=.7; else a=.12; }
      n.at=a; if(REDUCE) n.alpha=a;
      if(n.level===3) n.label.visible=(focus.level===2&&n.parent===focus)||(focus.level===3&&(n.parent===focus.parent||relN.indexOf(n)>=0));
    });
    relE.geometry.setDrawRange(0,relN.length*2); ring.visible=focus.level>0;
  }
  function uesc(s){return esc(s);}
  function urow(n,sub,right){return '<button class="urow" type="button" data-un="'+nodes.indexOf(n)+'" style="--c:'+n.hex+'"><i></i><span>'+uesc(n.name)+(sub?' <small>· '+uesc(sub)+'</small>':'')+'</span><small>'+uesc(right==null?'':right)+'</small></button>';}
  function panel(){
    var eb=root.querySelector('#ueb'), ti=root.querySelector('#uti'), bd=root.querySelector('#ubody'), h='';
    if(focus.level===0){ eb.textContent='전체 보기'; ti.textContent='저장한 자료 '+docs.length+'개'; h='<p>점 하나가 자료 하나입니다. 큰 점은 카테고리, 중간 점은 문서 종류이고, 누르면 그 안으로 들어갑니다.</p>'+focus.children.map(function(d){return urow(d,d.children.length+'개 종류',descDocs(d).length);}).join(''); }
    else if(focus.level===1){ eb.textContent='카테고리'; ti.textContent=focus.name+' · '+descDocs(focus).length+'개'; h=focus.children.map(function(t){return urow(t,null,t.children.length);}).join(''); }
    else if(focus.level===2){ eb.textContent=focus.parent.name+' › 문서 종류'; ti.textContent=focus.name+' · '+focus.children.length+'개'; h=focus.children.slice().sort(function(a,b){return b.item.saved-a.item.saved;}).map(function(d){return urow(d,null,FMT[d.item.fmt]);}).join(''); }
    else { var it=focus.item; eb.textContent=focus.parent.parent.name+' › '+focus.parent.name; ti.textContent=it.title;
      h='<p>'+uesc(it.summaryShort)+'</p><p style="font-family:var(--mono);font-size:12px;color:#8F99B8">'+FMT[it.fmt]+' · '+fdate(it.saved)+' 저장 · '+uesc(it.tags.join(', '))+'</p><button class="uopen" type="button" id="uopen">자세히 보기</button>'+(focus.related.length?'<p style="color:#8F99B8;font-size:12px;margin-top:4px">관련 자료 (흰 선)</p>'+focus.related.map(function(r){return urow(r,null,r.parent.parent.name);}).join(''):''); }
    bd.innerHTML=h;
    var o=root.querySelector('#uopen'); if(o) o.onclick=function(){openDrawer(focus.item.id);};
  }
  function crumbs(){ var p=[]; for(var c=focus;c;c=c.parent) p.unshift(c); root.querySelector('#ucrumb').innerHTML=p.map(function(n,i){return (i?'<span aria-hidden="true">›</span>':'')+'<button type="button" data-un="'+nodes.indexOf(n)+'">'+uesc(n.level===0?'전체':n.name)+'</button>';}).join(''); }
  function focusNode(n){ focus=n; emphasis(); panel(); crumbs(); flyTo(n); }
  root.addEventListener('click',function(e){ var b=e.target.closest('[data-un]'); if(b) focusNode(nodes[+b.dataset.un]); });
  root.querySelectorAll('[data-uv]').forEach(function(b){ b.onclick=function(){ setView(b.dataset.uv); }; });
  var spin=root.querySelector('#uspin'); spin.setAttribute('aria-pressed',String(autoSpin)); spin.onclick=function(){autoSpin=!autoSpin; spin.setAttribute('aria-pressed',String(autoSpin));};
  /* 목록 패널 열기/닫기: 3D 지도를 가리지 않게. 휴대폰 폭에서는 닫힌 채로 시작 */
  var upanel=root.querySelector('#upanel'), ulist=root.querySelector('#ulist');
  function setList(open){ upanel.hidden=!open; ulist.setAttribute('aria-pressed',String(open)); }
  setList(!(window.matchMedia && matchMedia('(max-width:720px)').matches));
  ulist.onclick=function(){ setList(upanel.hidden); };
  root.querySelector('#uclose').onclick=function(){ setList(false); ulist.focus(); };
  function setView(v){ if(v===view) return; view=v; nodes.forEach(function(n){n.from.copy(n.pos);}); layoutTween={t0:performance.now(),dur:REDUCE?0:1200};
    root.querySelectorAll('[data-uv]').forEach(function(b){b.setAttribute('aria-pressed',String(b.dataset.uv===v));});
    if(v==='map'){ controls.enableRotate=false; controls.mouseButtons={LEFT:THREE.MOUSE.PAN,MIDDLE:THREE.MOUSE.DOLLY,RIGHT:THREE.MOUSE.PAN}; controls.touches={ONE:THREE.TOUCH.PAN,TWO:THREE.TOUCH.DOLLY_PAN}; }
    else { controls.enableRotate=true; controls.mouseButtons={LEFT:THREE.MOUSE.ROTATE,MIDDLE:THREE.MOUSE.DOLLY,RIGHT:THREE.MOUSE.PAN}; controls.touches={ONE:THREE.TOUCH.ROTATE,TWO:THREE.TOUCH.DOLLY_PAN}; }
    if(timeG) timeG.visible=v==='time'; spin.disabled=v!=='space'; flyTo(focus,1300); }
  var tip=root.querySelector('#utip'), down=null, cv=renderer.domElement;
  function pickAt(cx,cy){ var r=cv.getBoundingClientRect(),x=cx-r.left,y=cy-r.top,f=r.height/2/Math.tan(camera.fov*Math.PI/360),v=new THREE.Vector3(),best=null,bs=1e9;
    nodes.forEach(function(n){ v.copy(n.pos).project(camera); if(v.z>1) return; var sx=(v.x+1)/2*r.width, sy=(1-v.y)/2*r.height, dist=camera.position.distanceTo(n.pos), pr=Math.max(11,n.r*f/dist+5), d=Math.hypot(sx-x,sy-y), s=d/pr+(n.alpha>.4?0:.5); if(d<pr&&s<bs){bs=s;best=n;} }); return best; }
  cv.addEventListener('pointerdown',function(e){down={x:e.clientX,y:e.clientY,t:performance.now()};});
  cv.addEventListener('pointerup',function(e){ if(!down) return; var m=Math.hypot(e.clientX-down.x,e.clientY-down.y),dt=performance.now()-down.t; down=null; if(m<6&&dt<600){ var n=pickAt(e.clientX,e.clientY); if(n) focusNode(n); } });
  cv.addEventListener('pointermove',function(e){ if(e.pointerType!=='mouse'||down){tip.hidden=true;return;} var n=pickAt(e.clientX,e.clientY); if(!n){tip.hidden=true;cv.style.cursor='';return;} cv.style.cursor='pointer';
    var sub=n.level===3?n.parent.parent.name+' · '+n.parent.name+' · '+FMT[n.item.fmt]+' · '+fdate(n.item.saved):'자료 '+descDocs(n).length+'개';
    tip.innerHTML=uesc(n.name)+'<small>'+uesc(sub)+'</small>'; tip.hidden=false; var r=root.getBoundingClientRect(),tx=e.clientX-r.left+14,ty=e.clientY-r.top+14; if(tx+tip.offsetWidth>r.width-8) tx-=tip.offsetWidth+28; if(ty+tip.offsetHeight>r.height-8) ty-=tip.offsetHeight+28; tip.style.left=tx+'px'; tip.style.top=ty+'px'; });
  cv.addEventListener('pointerleave',function(){tip.hidden=true;});
  controls.addEventListener('start',function(){camTween=null;});
  document.addEventListener('keydown',function(e){ if(!api.active||e.key!=='Escape'||$('#drawer-root').firstChild) return; if(focus&&focus.parent) focusNode(focus.parent); });
  var tmp=new THREE.Color();
  function frame(){
    if(!api.active){ running=false; return; }
    var t=performance.now();
    if(layoutTween){ var k=layoutTween.dur?Math.min(1,(t-layoutTween.t0)/layoutTween.dur):1,e=ease(k); nodes.forEach(function(n){n.pos.lerpVectors(n.from,n.layouts[view],e);}); if(k>=1) layoutTween=null; }
    if(camTween){ var kc=camTween.dur?Math.min(1,(t-camTween.t0)/camTween.dur):1,ec=ease(kc); camera.position.lerpVectors(camTween.fp,camTween.tp,ec); controls.target.lerpVectors(camTween.ft,camTween.tt,ec); if(kc>=1) camTween=null; }
    controls.autoRotate=autoSpin&&view==='space'&&!camTween; controls.update();
    nodes.forEach(function(n){ if(!REDUCE) n.alpha+=(n.at-n.alpha)*.14; n.mesh.position.copy(n.pos); n.mesh.material.opacity=.15+.85*n.alpha; n.halo.material.opacity=HO[n.level]*n.alpha; n.label.material.opacity=Math.min(1,n.alpha*1.1); });
    var ek=view==='time'?.35:1;
    pairs.forEach(function(p,j){ var a=p[0],b=p[1],o=j*6; treePos[o]=a.pos.x;treePos[o+1]=a.pos.y;treePos[o+2]=a.pos.z;treePos[o+3]=b.pos.x;treePos[o+4]=b.pos.y;treePos[o+5]=b.pos.z;
      tmp.set(b.hex).multiplyScalar((b.level===1?.42:b.level===2?.32:.24)*ek*Math.min(a.alpha,b.alpha)); treeCol[o]=tmp.r;treeCol[o+1]=tmp.g;treeCol[o+2]=tmp.b;treeCol[o+3]=tmp.r;treeCol[o+4]=tmp.g;treeCol[o+5]=tmp.b; });
    tree.geometry.attributes.position.needsUpdate=true; tree.geometry.attributes.color.needsUpdate=true; tree.geometry.computeBoundingSphere();
    if(focus.level===3){ focus.related.forEach(function(r,q){var o=q*6;relPos[o]=focus.pos.x;relPos[o+1]=focus.pos.y;relPos[o+2]=focus.pos.z;relPos[o+3]=r.pos.x;relPos[o+4]=r.pos.y;relPos[o+5]=r.pos.z;}); relE.geometry.attributes.position.needsUpdate=true; relE.geometry.computeBoundingSphere(); }
    if(ring.visible){ ring.position.copy(focus.pos); ring.scale.setScalar(focus.r*3.4*(REDUCE?1:1+Math.sin(t/380)*.07)); }
    renderer.render(scene,camera); requestAnimationFrame(frame);
  }
  function resize(){ var w=root.clientWidth,h=root.clientHeight; if(!w||!h) return; renderer.setSize(w,h,false); cv.style.width=w+'px'; cv.style.height=h+'px'; camera.aspect=w/h; camera.updateProjectionMatrix(); }
  window.addEventListener('resize',function(){ if(api.active) resize(); });
  var api={root:root,active:false,build:build,resize:resize,start:function(){ if(!running){ running=true; requestAnimationFrame(frame); } }};
  return api;
}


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
        toast(nd+'개를 정리했습니다'+(nf?' · 실패 '+nf+'개':''), nf?'실패 보기':'최근 자료 및 자료 추가', function(){ state.inboxTab=nf?'fail':'all'; go('inbox'); render(); });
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
    if(n>0 && state.route!=='inbox') toast(n+'개를 올렸습니다. ‘최근 자료 및 자료 추가’에서 진행 상황을 볼 수 있어요.','최근 자료 및 자료 추가',function(){go('inbox');});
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
    '<div class="note">새 버전으로 묶으면 목록과 검색에는 최신본만 보이고, 이전본은 자료 상세의 ‘버전’에서 볼 수 있어요. 창을 닫으면 ‘최근 자료 및 자료 추가’의 ‘확인 필요’에 남아 나중에 고를 수 있어요.</div>'+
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

/* ================= 진행 상황 (FR-ADM-02) ================= */
var overview=null;
function loadOverview(){ return api('GET','/api/overview').then(function(o){ overview=o; state.aiPaused=o.ai.paused; maxFileMb=o.settings.maxFileMb; var n=$('#ainame'); if(n) n.textContent='AI: '+o.ai.name; return o; }); }
function tstr(ms){ var d=new Date(ms); return fdate(ms)+' '+pad(d.getHours())+':'+pad(d.getMinutes()); }
function renderJobs(v){
  if(!overview || v.dataset.ov!==String(state.dataVersion)){ v.dataset.ov=String(state.dataVersion); loadOverview().then(function(){ if(state.route==='jobs') renderJobsNow($('#view')); }); }
  renderJobsNow(v);
}
function renderJobsNow(v){
  var L=live(); var c={wait:0,run:0,fail:0,today:0};
  L.forEach(function(i){ if(i.status==='queued'||i.status==='waitai'||i.status==='held') c.wait++; else if(['converting','indexing','analyzing'].indexOf(i.status)>=0) c.run++; else if(i.status==='failed') c.fail++; if(i.status==='done' && TODAY-i.saved<864e5) c.today++; });
  var O=overview||{ai:{name:'…',calls5h:0,failed5h:0,recent:[]},settings:{modelAnalyze:'claude-sonnet-5-5',concurrency:1}};
  var h='<div class="wrap"><div class="vhead"><div><h1 class="vt">진행 상황</h1><p class="vsub">자료 정리가 어디까지 됐는지와 AI 사용 현황입니다. AI가 멈춰도 업로드와 검색은 계속됩니다.</p></div></div>';
  if(state.aiPaused) h+='<div class="banner"><b style="color:var(--warn)">AI 한도에 도달해 분석을 멈췄습니다.</b><span>새 자료도 검색에는 바로 나옵니다.'+(O.ai.pausedUntil?' '+tstr(O.ai.pausedUntil)+'에 자동으로 다시 시작합니다.':'')+'</span><button class="btn sm" type="button" id="resume" style="margin-left:auto">지금 다시 시도</button></div>';
  h+='<div class="tiles">'+[[c.wait,'대기'],[c.run,'처리 중'],[c.fail,'실패'],[c.today,'오늘 완료']].map(function(t,i){return '<div class="card tile"><b style="'+(i===2&&t[0]?'color:var(--crit)':'')+'">'+t[0]+'</b><span>'+t[1]+'</span></div>';}).join('')+'</div>';
  /* 구독의 남은 사용량(%)은 알 수 없어, 최근 5시간 호출 수와 마지막 한도 시각을 보여 준다(설계서 12.6) */
  h+='<section class="card" style="padding:18px;display:flex;flex-direction:column;gap:10px"><div class="vhead"><div><div class="eyebrow">'+esc(O.ai.name)+' · 최근 5시간</div><b style="font-size:20px;font-family:var(--mono)">'+O.ai.calls5h+'회</b> <span class="vsub" style="display:inline">AI 호출'+(O.ai.failed5h?' · 실패 '+O.ai.failed5h+'회':'')+'</span></div>'+
     '<span class="vsub">'+(O.ai.lastLimitAt?'마지막 한도 도달: '+tstr(O.ai.lastLimitAt):'한도에 걸린 적 없음')+'</span></div>'+
     '<div class="imeta"><span>처리 순서: 검색 요청 → 새 자료 → 다시 분석</span><span>· 한 번에 '+O.settings.concurrency+'개씩</span><span>· 모델 '+esc(O.settings.modelAnalyze)+'</span></div></section>';
  var recent=L.filter(function(i){return i.status!=='done'||TODAY-i.saved<864e5*2;}).sort(function(a,b){return b.saved-a.saved;}).slice(0,12);
  h+='<section class="card"><div class="scrollx"><table class="tbl"><thead><tr><th>자료</th><th>하는 일</th><th>상태</th><th class="num">크기</th><th></th></tr></thead><tbody>'+
    (recent.length?recent.map(function(i){var stage={queued:'대기',converting:'파일 읽기',indexing:'검색 준비',analyzing:'AI 분석',waitai:'AI 분석',held:'확인',failed:({indexing:'검색 준비',analyzing:'AI 분석'}[i.failStage]||'파일 읽기'),done:'완료'}[i.status];
      return '<tr><td><button class="ititle" type="button" data-open="'+i.id+'" style="font-size:13.5px">'+esc(i.title)+'</button>'+(i.error?'<div style="color:var(--crit);font-size:12.5px">'+esc(i.error)+'</div>':'')+'</td><td>'+stage+'</td><td>'+statusBadge(i)+'</td><td class="num">'+fsize(i.size)+'</td><td>'+(i.status==='failed'?'<button class="btn sm" type="button" data-retry="'+i.id+'">다시 시도</button>':'')+'</td></tr>';}).join(''):'<tr><td colspan="5" class="empty">최근 작업이 없습니다.</td></tr>')+
    '</tbody></table></div></section>';
  if(O.ai.recent && O.ai.recent.length) h+='<section class="card"><div class="scrollx"><table class="tbl"><thead><tr><th>AI 호출 시각</th><th>할 일</th><th>모델</th><th class="num">걸린 시간</th><th>결과</th></tr></thead><tbody>'+
    O.ai.recent.map(function(r){ return '<tr><td>'+tstr(r.at)+'</td><td>'+({analyze:'자료 분석',answer:'AI 답변'}[r.task]||esc(r.task))+'</td><td>'+esc(r.model)+'</td><td class="num">'+(r.ms/1000).toFixed(1)+'초</td><td>'+(r.ok?'<span class="badge b-ok">성공</span>':'<span class="badge b-warn">'+(r.note==='limit'?'한도':'실패')+'</span>')+'</td></tr>'; }).join('')+'</tbody></table></div></section>';
  h+='<div class="note">실패해도 원본 파일은 그대로 보관됩니다. 실패한 자료는 ‘최근 자료 및 자료 추가’의 ‘실패’ 칸에서 다시 시도하거나 파일을 바꿀 수 있어요.</div></div>';
  v.innerHTML=h;
  $$('[data-open]',v).forEach(function(b){b.onclick=function(){openDrawer(b.dataset.open);};});
  $$('[data-retry]',v).forEach(function(b){b.onclick=function(){retry(b.dataset.retry);};});
  if($('#resume')) $('#resume').onclick=function(){ var b=this; b.disabled=true; b.textContent='확인하는 중…'; api('POST','/api/ai/probe').then(function(r){ toast(r.ok?'AI 분석을 다시 시작했습니다.':'아직 한도가 풀리지 않았어요.'); return loadOverview(); }).then(function(){ renderJobsNow($('#view')); }); };
}

/* ================= 설정 (FR-ADM-03) ================= */
function renderPrefs(v){
  v.innerHTML='<div class="wrap"><div class="empty">설정을 불러오는 중…</div></div>';
  api('GET','/api/settings').then(function(s){ if(state.route==='prefs') renderPrefsNow($('#view'),s); });
}
function renderPrefsNow(v,s){
  var models=[['claude-sonnet-5-5','Sonnet 5.5 (기본 · 사용량을 아낌)'],['claude-opus-5-5','Opus 5.5 (더 꼼꼼함 · 사용량이 많이 듦)']];
  var sel=function(id,val){return '<select id="'+id+'">'+models.map(function(m){return '<option value="'+m[0]+'"'+(m[0]===val?' selected':'')+'>'+m[1]+'</option>';}).join('')+'</select>';};
  var h='<div class="wrap"><div class="vhead"><div><h1 class="vt">설정</h1><p class="vsub">내 PC의 MARS에 저장됩니다.</p></div><button class="btn primary" type="button" id="psave">저장</button></div><div class="pgrid">';
  h+='<section class="card psec"><h2>AI 연결</h2><p>Claude 구독(Pro)으로만 분석합니다. API 키는 쓰지 않아 별도 요금이 나오지 않습니다.</p><dl class="kv"><dt>지금 연결</dt><dd>'+esc(overview?overview.ai.name:'…')+'</dd></dl></section>';
  h+='<section class="card psec"><h2>AI 모델</h2><p>Pro 요금제는 사용량이 적어 Sonnet 5.5를 기본으로 씁니다.</p>'+
     '<div class="prow"><label for="m1">자료 분석</label>'+sel('m1',s.modelAnalyze)+'</div><div class="prow"><label for="m2">AI 답변</label>'+sel('m2',s.modelAnswer)+'</div>'+
     '<div class="prow"><label for="conc">한 번에 처리</label><input id="conc" type="number" min="1" max="4" value="'+s.concurrency+'"></div><div class="prow"><label for="maxmb">최대 파일 크기(MB)</label><input id="maxmb" type="number" min="1" max="2000" value="'+s.maxFileMb+'"></div>'+
     '<p class="note" style="margin:0">한 번에 처리하는 수는 worker를 다시 켜면 적용됩니다.</p></section>';
  h+='<section class="card psec"><h2>검색 기록</h2><p>최근 검색 30개와 그 검색에서 열어 본 자료를 내 PC에만 저장합니다. 검색창을 누르거나 검색 첫 화면에서 다시 열 수 있어요.</p>'+
     '<label class="switch" style="color:var(--fg)"><input type="checkbox" id="hsave" '+(s.saveSearchHistory?'checked':'')+'> 검색 기록 저장</label>'+
     '<div><button class="btn sm" type="button" id="hwipe">검색 기록 모두 지우기</button></div></section>';
  h+='<section class="card psec"><h2>백업</h2><p>자료는 OneDrive 밖(C:\\mars\\data)에 저장하고, 백업만 OneDrive로 복사합니다.</p>'+
     '<dl class="kv"><dt>백업 방법</dt><dd>PowerShell에서 scripts\\backup.ps1 실행</dd><dt>복원 방법</dt><dd>README의 ‘백업과 복원’</dd></dl></section>';
  h+='<section class="card psec" style="grid-column:1 / -1"><h2>문서 종류</h2><p>AI는 이 '+DOC_TYPES.length+'개 중 하나를 고릅니다. 카테고리(생활·회사·학교·스크랩)는 바뀌지 않습니다.</p><div class="fmts">'+DOC_TYPES.map(function(t){return '<span class="chip">'+esc(t)+'</span>';}).join('')+'</div></section>';
  h+='</div></div>';
  v.innerHTML=h;
  $('#hwipe').onclick=function(){ api('DELETE','/api/searches').then(loadHistory).then(function(){ toast('검색 기록을 모두 지웠어요.'); }); };
  $('#psave').onclick=function(){
    api('PUT','/api/settings',{modelAnalyze:$('#m1').value,modelAnswer:$('#m2').value,concurrency:+$('#conc').value||1,maxFileMb:+$('#maxmb').value||500,saveSearchHistory:$('#hsave').checked})
      .then(function(r){ maxFileMb=r.maxFileMb; toast('설정을 저장했습니다.'); });
  };
}

/* ================= 시작 ================= */
state.route=routeFromHash();
render();
loadOverview().catch(function(){});
reload().then(function(){ render(); });
connect();

})();
