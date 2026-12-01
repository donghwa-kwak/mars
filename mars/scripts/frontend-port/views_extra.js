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
  h+='<div class="note">실패해도 원본 파일은 그대로 보관됩니다. 실패한 자료는 최근 자료의 ‘실패’ 칸에서 다시 시도하거나 파일을 바꿀 수 있어요.</div></div>';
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
