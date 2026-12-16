# 프로토타입(index.html) → 실제 서비스 화면(web/index.html, app.css, app.js)
# 흉내 낸 데이터·타이머를 지우고 API 호출로 바꾼다. 화면 모양과 문구는 그대로 둔다.
import os, re, sys

SRC = sys.argv[1]
OUT = sys.argv[2]
html = open(SRC, encoding='utf-8').read()

def rep(s, old, new, n=1):
    c = s.count(old)
    if c != n:
        raise SystemExit(f'expected {n} got {c}: {old[:90]!r}')
    return s.replace(old, new)

def cut(s, start, end):
    a = s.index(start); b = s.index(end, a)
    return s[a:b]

css = html[html.index('<style>') + 7:html.index('</style>')]
body = html[html.index('<div class="shell">'):html.index('<script', html.index('<div class="shell">'))]
js = html[html.rindex('<script>') + 8:html.rindex('</script>')]

# ---------------- 화면 틀 ----------------
body = rep(body, '<span class="proto">프로토타입 · 예시 데이터</span>', '<span class="proto" id="conn">내 PC · 127.0.0.1</span>')
body = rep(body, '<span>SRS·PRD v1 기준 화면</span>', '<span id="ainame">AI 연결 확인 중…</span>')
head = html[:html.index('<style>')]
three = re.findall(r'<script src="[^"]+"></script>', html[:html.rindex('<script>')])

# ---------------- 스크립트 ----------------
pre = cut(js, '(function(){', 'var CATALOG=')
pre = rep(pre, 'var TODAY = Date.UTC(2026,10,28);', 'var TODAY = Date.now();')
pre = rep(pre, 'var rand=mulberry(424242);\nfunction pick(a){return a[Math.floor(rand()*a.length)];}\n', '')

core = cut(js, 'function byId', '/* ---- 수집과 처리 흐름 흉내 ---- */')
core = rep(core, "function needsCheck(i){return i.status==='done' && !i.aiExcluded && i.confidence<0.6;}",
           "function needsCheck(i){return i.status==='done' && !i.aiExcluded && i.confidence<0.6;}\n"
           "function live(){return items.filter(function(i){return !i.deleted && !i.superseded;});}")
core = rep(core, "function live(){return items.filter(function(i){return !i.deleted;});}\n", "")
core = rep(core, "function done(){return live().filter(function(i){return i.status==='done'||i.status==='waitai';});}",
           "function done(){return live().filter(function(i){return (i.status==='done'||i.status==='waitai') && !i.sameNameOf;});}")
core = rep(core, "function statusBadge(it){\n", "function statusBadge(it){\n  if(it.sameNameOf) return '<span class=\"badge b-warn\">같은 이름 확인</span>';\n")
core = rep(core, "var state={route:'inbox',inboxTab:'all',q:'',mode:'find',filters:{domain:{},type:'',fmt:'',period:''},selected:{},aiPaused:false,aiUsed:38,universeVersion:-1,dataVersion:0};",
           "var state={route:'inbox',inboxTab:'all',q:'',mode:'find',filters:{domain:{},type:'',fmt:'',period:''},selected:{},aiPaused:false,universeVersion:-1,dataVersion:0};")
core = rep(core, "function render(){\n  var r=state.route;", "function render(){\n  TODAY=Date.now(); var r=state.route;")
core = rep(core, "  if(i.status==='held'||needsCheck(i)) return 'check';", "  if(i.status==='held'||i.sameNameOf||needsCheck(i)) return 'check';")
core = rep(core, "function textOf(it){ return it.text || it.pages.map(", "function textOf(it){ return it.text || (it.pages||[]).map(")
core = rep(core, "['PDF','Word','Excel','PPT','한글 hwpx',", "['PDF','Word','Excel','PPT','한글 hwp·hwpx',")
core = rep(core, '<button class="btn" type="button" id="demo">예시 파일 넣어보기</button>', '')
core = rep(core, "    var showTrack=it.status!=='done' && it.status!=='held';", "    var showTrack=it.status!=='done' && it.status!=='held' && !it.sameNameOf;")
core = rep(core, "      (it.status==='held'?'<div class=\"hold\">",
           "      (it.sameNameOf?'<div class=\"hold\"><b>이름이 같은 자료가 이미 있어요.</b><span>내용이 달라요. 어떻게 저장할까요?</span><span style=\"margin-left:auto;display:flex;gap:6px;flex-wrap:wrap\"><button class=\"btn sm primary\" type=\"button\" data-same=\"version\" data-id2=\"'+it.id+'\">새 버전으로 묶기</button><button class=\"btn sm\" type=\"button\" data-same=\"separate\" data-id2=\"'+it.id+'\">별개 자료로 저장</button><button class=\"btn sm ghost\" type=\"button\" data-same=\"cancel\" data-id2=\"'+it.id+'\">취소</button></span></div>':'')+\n"
           "      (it.status==='held'?'<div class=\"hold\">")
# 여러 자료 처리 → API
core = rep(core, """    var k=this.value; if(!k) return; var arr=selItems(), n=0;
    arr.forEach(function(it){ if(it.domain!==k){ record(it,'카테고리',DOM[it.domain].name,DOM[k].name); it.domain=k; it.overrides.domain=true; it.confidence=1; n++; } });
    state.isel={}; state.dataVersion++; refreshIfInbox(); toast(n+'개를 '+DOM[k].name+'(으)로 옮겼습니다');""",
"""    var k=this.value; if(!k) return; var ids=selItems().map(function(i){return i.id;});
    api('POST','/api/items/bulk',{action:'domain',ids:ids,domain:k}).then(function(r){ state.isel={}; toast(r.count+'개를 '+DOM[k].name+'(으)로 옮겼습니다'); return reload(); });""")
core = rep(core, """    var arr=selItems().filter(function(it){return it.status==='done'||it.status==='failed';});
    arr.forEach(function(it){ if(it.status==='failed') retry(it.id); else { it.status='queued'; runPipeline(it,0); } });
    state.isel={}; refreshIfInbox(); toast(arr.length+'개를 다시 분석합니다. 직접 고친 내용은 그대로 둡니다.');""",
"""    var ids=selItems().map(function(i){return i.id;});
    api('POST','/api/items/bulk',{action:'reanalyze',ids:ids}).then(function(r){ state.isel={}; toast(r.count+'개를 다시 분석합니다. 직접 고친 내용은 그대로 둡니다.'); return reload(); });""")
core = rep(core, """    var arr=selItems(); arr.forEach(function(it){ it.deleted=true; });
    state.isel={}; state.dataVersion++; render();
    toast(arr.length+'개를 삭제했습니다. 30일 안에는 되돌릴 수 있어요.','되돌리기',function(){ arr.forEach(function(it){ it.deleted=false; }); state.dataVersion++; render(); });""",
"""    var ids=selItems().map(function(i){return i.id;});
    api('POST','/api/items/bulk',{action:'trash',ids:ids}).then(function(r){ state.isel={};
      toast(r.count+'개를 삭제했습니다. 30일 안에는 되돌릴 수 있어요.','되돌리기',function(){ api('POST','/api/items/bulk',{action:'restore',ids:ids}).then(reload); });
      return reload(); });""")
core = rep(core, "  $('#demo').onclick=addDemoFiles;\n", "")
core = rep(core, "  if($('#retryall')) $('#retryall').onclick=function(){ var f=live().filter(function(i){return i.status==='failed';}); f.forEach(function(i){retry(i.id,true);}); toast(f.length+'건을 다시 시도합니다.'); };",
           "  if($('#retryall')) $('#retryall').onclick=function(){ api('POST','/api/items/retry-failed').then(function(r){ toast(r.count+'건을 다시 시도합니다.'); return reload(); }); };")
core = rep(core, "  $$('[data-hold]',v).forEach(function(b){b.onclick=function(){var it=byId(b.dataset.id2); if(b.dataset.hold==='ex'){it.aiExcluded=true;} it.status='queued'; refreshIfInbox(); runPipeline(it,0);};});",
           "  $$('[data-hold]',v).forEach(function(b){b.onclick=function(){ api('POST','/api/items/'+b.dataset.id2+'/sensitive',{exclude:b.dataset.hold==='ex'}).then(reload); };});\n"
           "  $$('[data-same]',v).forEach(function(b){b.onclick=function(){ resolveSame(b.dataset.id2,b.dataset.same); };});")
core = rep(core, "  if(tab==='all' && all.length>40) h+='<p class=\"vsub\" style=\"text-align:center\">최근 40개만 보여줍니다. 나머지는 검색이나 3D 지도에서 찾으세요.</p>';",
           "  if(tab==='all' && all.length>state.inboxLimit) h+='<p style=\"text-align:center\"><button class=\"btn\" type=\"button\" id=\"more\">40개 더 보기</button></p>';")
core = rep(core, "  var list=tab==='all'?all.slice(0,40):", "  state.inboxLimit=state.inboxLimit||40;\n  var list=tab==='all'?all.slice(0,state.inboxLimit):")
core = rep(core, "  $('#newnote').onclick=function(){openEditor(null);};",
           "  $('#newnote').onclick=function(){openEditor(null);};\n  if($('#more')) $('#more').onclick=function(){ state.inboxLimit+=40; renderInbox(v); };")

editor = cut(js, '/* ---- 메모 쓰기·편집 ---- */', '/* ---- 여러 자료 원본 한꺼번에 내려받기')
editor = rep(editor, "function openEditor(id){\n  var it=id?byId(id):null, orig=it?textOf(it):'', origTitle=it?it.title:'';",
             "function openEditor(id){\n  if(id && !(full[id] && full[id].text!=null)){ fetchFull(id).then(function(){ openEditor(id); }); return; }\n  var it=id?Object.assign({},byId(id),full[id]):null, orig=it?textOf(it):'', origTitle=it?it.title:'';")
editor = rep(editor, """    if(!it){
      var title=tt||titleFromText(text,'새 메모');
      var n=addItem({title:title,name:title+'.md',fmt:'note',size:text.length,source:'write',text:text,pages:pagesFromText(text),aiExcluded:$('#e-ex')&&$('#e-ex').checked,titleSet:!!tt});
      closeDrawer(true);
      toast('메모를 저장했습니다. 정리가 끝나면 검색할 수 있어요.','보기',function(){openDrawer(n.id);});
      if(state.route!=='inbox') go('inbox');
    }else{
      if(text!==orig){ record(it,'본문',orig.length+'자',text.length+'자'); it.versions=(it.versions||[]).concat([{text:orig}]); it.text=text; it.pages=pagesFromText(text); it.size=text.length; }
      if(tt && tt!==it.title){ record(it,'제목',it.title,tt); it.title=tt; it.overrides.title=true; }
      closeGuard=null;
      if(text!==orig){ it.status='indexing'; state.dataVersion++; refreshIfInbox(); runPipeline(it,1); toast('고친 내용을 저장했습니다. 다시 정리하는 중이에요.'); }
      else { state.dataVersion++; refreshIfInbox(); toast('저장했습니다'); }
      drawerTab='preview'; renderDrawer();
    }""",
"""    if(!it){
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
    }""")

dl = cut(js, '/* ---- 여러 자료 원본 한꺼번에 내려받기', '/* 폴더 통째로 올리기')
dl = rep(dl, "  var total=rows.reduce(function(s,r){return s+r.size;},0), d=new Date(TODAY),",
         "  var total=rows.reduce(function(s,r){return s+r.size;},0), d=new Date(Date.now()+9*36e5),")
dl = rep(dl, "' 프로토타입이라 실제 파일은 내려받아지지 않아요.</div>'", "'</div>'")
dl = rep(dl, """    setTimeout(function(){
      closeDrawer(true);
      toast(way==='zip'? zipName+'('+fsize(Math.round(total*0.92))+') 내려받기를 시작했어요 · 프로토타입이라 실제 파일은 없어요' : arr.length+'개 파일 내려받기를 시작했어요 · 프로토타입이라 실제 파일은 없어요');
    }, REDUCE?50:900);""",
"""    var ids=arr.map(function(i){return i.id;});
    if(way==='zip' && ids.length>1) saveUrl('/api/originals?ids='+encodeURIComponent(ids.join(',')));
    else ids.forEach(function(id,k){ setTimeout(function(){ saveUrl('/api/items/'+id+'/original'); }, k*400); });
    setTimeout(function(){ closeDrawer(true); toast(way==='zip'&&ids.length>1? zipName+' 내려받기를 시작했어요' : ids.length+'개 파일 내려받기를 시작했어요'); }, 300);""")

uploads = cut(js, '/* 폴더 통째로 올리기', '/* ================= 검색 (FR-SRC) ================= */')
uploads = rep(uploads, """  toast('폴더에서 파일 '+fs.length+'개를 가져옵니다.');
  acceptFiles(fs);""", """  toast('폴더에서 파일 '+fs.length+'개를 가져옵니다.');
  acceptFiles(fs,true);""")
uploads = rep(uploads, """  if(cd.files && cd.files.length){ e.preventDefault(); var f=cd.files[0]; acceptFiles([{name:'붙여넣은 이미지 '+new Date().toLocaleTimeString('ko-KR')+'.png',size:f.size,type:f.type}]); return; }
  var txt=(cd.getData('text')||'').trim(); if(!txt) return;
  e.preventDefault();
  if(/^https?:\\/\\/\\S+$/.test(txt)){
    var yt=/youtu\\.?be/.test(txt);
    addItem({title:yt?'유튜브 영상 '+txt.replace(/^https?:\\/\\//,'').slice(0,28):txt.replace(/^https?:\\/\\//,'').slice(0,48),name:txt,fmt:yt?'yt':'url',size:0,source:'paste',pages:[[txt,'프로토타입에서는 페이지를 가져오지 않습니다. 실제 서비스에서는 본문과 스냅샷(유튜브는 자막)을 저장합니다.']]});
  }else{
    var title=txt.split('\\n')[0].slice(0,40);
    addItem({title:titleFromText(txt,'붙여넣은 메모'),name:title,fmt:'note',size:txt.length,source:'paste',text:txt,pages:pagesFromText(txt)});
  }
  if(state.route!=='inbox') toast('붙여넣은 내용을 저장했습니다.','최근 자료',function(){go('inbox');});""",
"""  if(cd.files && cd.files.length){ e.preventDefault(); var f=cd.files[0]; var nf=new File([f],'붙여넣은 이미지 '+new Date().toLocaleString('ko-KR').replace(/[:\\/]/g,'-')+'.png',{type:f.type}); acceptFiles([nf]); return; }
  var txt=(cd.getData('text')||'').trim(); if(!txt) return;
  e.preventDefault();
  api('POST','/api/items/paste',{text:txt}).then(function(){
    toast('붙여넣은 내용을 저장했습니다.', state.route!=='inbox'?'최근 자료':null, function(){go('inbox');});
    return reload();
  });""")

srch = cut(js, '/* ================= 검색 (FR-SRC) ================= */', 'function search(q){')
srch_hl = cut(js, '/* 한 번에 바꿔야 이미 넣은', 'function bestSnippet')
recs = cut(js, 'function renderRecs(q,res){', 'function markOpened')
recs = rep(recs, "function renderRecs(q,res){\n  var R=recommend(q,res); if(!R.length) return '';",
           "function renderRecs(q,R){\n  if(!R || !R.length) return '';")
recs = rep(recs, '<span class="ai-label">AI 분석 · 예시</span>', '<span class="ai-label">내용 분석</span>')
recs = rep(recs, "'<p class=\"rec-why\">\\''+esc(r.anchor.title)+'\\'", "'<p class=\"rec-why\">\\''+esc(r.anchorTitle)+'\\'")
recs = recs.replace("r.it.", "r.item.").replace("r.it,", "r.item,")
# 카드의 본문 발췌 줄은 빼고(사용자 요청: 근거 문장으로 충분), 제목·근거만 보여 준다
recs = rep(recs, "(r.line?'<p class=\"rec-line\">'+hl(r.line,r.words)+'</p>':'')+", "")
recs = rep(recs, "검색어와 직접 맞지 않아 목록에는 없던 자료예요.", "제목·본문에 함께 나오는 핵심 단어와 내용의 뜻으로 유사도를 재요.")
recs = rep(recs, "(r.inTitle?'제목·본문':'본문')+'에서 '+r.words.map(function(w){return '\\''+esc(w)+'\\'';}).join(', ')+' 내용이 비슷해요</p>'", "whyText(r)+'</p>'")
recs = rep(recs, "'<span class=\"lv '+(r.pct>=55?'h':'m')+'\">연관도 '+r.pct+'%</span>", "(r.inResults?'<span class=\"when\">검색 결과에도 있음</span>':'')+'<span class=\"lv '+(r.pct>=55?'h':'m')+'\">연관도 '+r.pct+'%</span>")

searchview = cut(js, 'function markOpened', '/* ================= 자료 상세 (FR-VIEW) ================= */')
drawer = cut(js, '/* ================= 자료 상세 (FR-VIEW) ================= */', 'function runPipelineKeep')
universe = cut(js, '/* ================= 자료 우주 (FR-3D) ================= */', '/* ================= 시작 ================= */')

# 검색 화면: 서버 결과로
searchview = rep(searchview, "    h+='<div class=\"suggest\">'", "    h+='<div id=\"histbox\">'+historyHtml(searchHist)+'</div>';\n    h+='<div class=\"suggest\">'")
searchview = rep(searchview, "v.innerHTML=h; $$('[data-q]',v).forEach(function(b){b.onclick=function(){setQuery(b.dataset.q);};}); return;", "v.innerHTML=h; $$('[data-q]',v).forEach(function(b){b.onclick=function(){setQuery(b.dataset.q);};}); renderHistBox(); loadHistory().then(function(){ if(state.route==='search' && !state.q) renderHistBox(); }); return;")
searchview = rep(searchview, "$$('[data-cite]',v).forEach(function(b){b.onclick=function(){openDrawer(b.dataset.cite);};});", "$$('[data-cite]',v).forEach(function(b){b.onclick=function(){ recordOpened(key,b.dataset.cite); openDrawer(b.dataset.cite);};});")
core = rep(core, "'<span class=\"fmt\">'+esc(FMT[it.fmt]||'파일')+'</span>'+\n      (it.source==='write'", "'<span class=\"fmt\">'+esc(FMT[it.fmt]||'파일')+'</span>'+langChip(it)+trBadge(it)+\n      (it.source==='write'")
core = rep(core, "h+='<span class=\"badge b-run\">정리 중 '+running+'개</span><span>보통 1분 안에 끝나요. 이 화면을 떠나도 계속 진행됩니다.</span>';", "h+='<span class=\"badge b-run\">정리 중 '+running+'개</span><span>'+etaText()+' 이 화면을 떠나도 계속 진행됩니다.</span>';")
searchview = rep(searchview, "<span class=\"fmt\">'+esc(FMT[it.fmt])+'</span><span class=\"when\">'+fdate(it.saved)+' 저장</span>", "<span class=\"fmt\">'+esc(FMT[it.fmt])+'</span>'+langChip(it)+'<span class=\"when\">'+fdate(it.saved)+' 저장</span>")
searchview = rep(searchview, "  var S=search(q), P=S.P, res=S.res;\n  var und=[]; if(P.f.period) und.push('기간 '+P.f.period.label); if(P.f.fmt) und.push('파일 형식 '+P.f.fmt.label); if(P.f.domain) und.push('카테고리 '+DOM[P.f.domain].name); if(P.toks.length) und.push('검색어 '+P.toks.join(', '));",
"""  var key=searchKey(q), S=searchCache[key];
  if(!S){ v.innerHTML='<div class="wrap"><div class="vhead"><h1 class="vt">"'+esc(q)+'"</h1></div><div class="empty">찾는 중…</div></div>'; runSearch(q,key).then(function(){ if(state.route==='search' && state.q===q) renderSearch($('#view')); }); return; }
  var res=S.res, und=S.understood, P={toks:S.terms};""")
searchview = rep(searchview, "  if(state.mode==='ans' && !state.aiPaused) h+=renderAnswer(q,res);", "  if(state.mode==='ans' && !state.aiPaused) h+='<div id=\"ans\">'+renderAnswer(q,key)+'</div>';")
# 검색한 자료가 먼저 보이게(사용자 요청): 연관 자료 카드는 위쪽 결과 3개 다음, 결과가 3개 이하면 목록 다음
searchview = rep(searchview, "  if(res.length) h+=renderRecs(q,res);\n", "")
searchview = rep(searchview, "    res.slice(0,30).forEach(function(r){\n",
                 "    var recsBox='<div id=\"recs\">'+(S.recs?renderRecs(q,S.recs):'')+'</div>';\n"
                 "    res.slice(0,30).forEach(function(r,ri){\n"
                 "      if(ri===3) h+='</div></section>'+recsBox+'<section class=\"card\"><div class=\"list\">';\n")
searchview = rep(searchview, "    });\n    h+='</div></section>';\n  }", "    });\n    h+='</div></section>'+(res.length<=3?recsBox:'');\n  }")
searchview = rep(searchview, "      var it=r.it, sn=bestSnippet(it,r.terms.length?r.terms:P.toks);", "      var it=r.it, sn={text:r.snippet,loc:r.loc};")
searchview = rep(searchview, "  $$('[data-open]',v).forEach(function(b){b.onclick=function(){ var id=b.dataset.open, sc=v.scrollTop; markOpened(q,id); renderSearch(v); v.scrollTop=sc; openDrawer(id); };});",
"""  $$('[data-open]',v).forEach(function(b){b.onclick=function(){ var id=b.dataset.open; markOpened(q,id); recordOpened(key,id); loadRecs(q,key); openDrawer(id); };});
  if(res.length && !S.recs) loadRecs(q,key);
  if(state.mode==='ans' && !state.aiPaused && !S.answer) loadAnswer(q,key);""")
searchview = rep(searchview, """    var id=b.dataset.norel, it=byId(id), key=q+'|'+id; recState.dismissed[key]=true; renderSearch(v);
    toast('이 검색에서는 \\''+it.title+'\\'을(를) 연관 자료로 보여주지 않을게요','되돌리기',function(){ delete recState.dismissed[key]; if(state.route==='search') renderSearch($('#view')); });""",
"""    var id=b.dataset.norel, it=byId(id);
    api('POST','/api/recommend/dismiss',{q:q,id:id}).then(function(){ loadRecs(q,key); });
    toast('이 검색에서는 \\''+it.title+'\\'을(를) 연관 자료로 보여주지 않을게요','되돌리기',function(){ api('POST','/api/recommend/dismiss',{q:q,id:id,undo:true}).then(function(){ loadRecs(q,key); }); });""")
for a, b in [("state.filters.domain[c.dataset.fdom]=c.checked;renderSearch(v);", "state.filters.domain[c.dataset.fdom]=c.checked;renderSearch(v);"),]:
    pass
searchview = rep(searchview, "function renderAnswer(q,res){\n  var top=res.slice(0,3);\n  var h='<section class=\"card answer\"><div class=\"ai-label\">AI 답변 · 예시 · 저장된 자료만 근거로 함</div>';\n  if(!top.length){ return h+'<p>저장된 자료에서 찾지 못했습니다. 근거 없이 추측하지 않습니다.</p></section>'; }\n  h+='<p>저장된 자료 '+top.length+'개를 근거로 정리했습니다.</p><ul>';\n  top.forEach(function(r,i){ var sn=bestSnippet(r.it,r.terms); h+='<li>'+esc(sn.text)+' <button class=\"cite\" type=\"button\" data-cite=\"'+r.it.id+'\" aria-label=\"출처 '+(i+1)+' 열기\">'+(i+1)+'</button></li>'; });\n  h+='</ul><div class=\"srcs\">'+top.map(function(r,i){var sn=bestSnippet(r.it,r.terms);return '<button type=\"button\" data-cite=\"'+r.it.id+'\">['+(i+1)+'] '+esc(r.it.title)+' · '+esc(sn.loc)+'</button>';}).join('')+'</div></section>';\n  return h;\n}",
"""function renderAnswer(q,key){
  var A=(searchCache[key]||{}).answer;
  var h='<section class="card answer"><div class="ai-label">AI 답변 · 저장된 자료만 근거로 함</div>';
  if(!A) return h+'<p class="muted">자료를 읽고 답을 만드는 중…</p></section>';
  if(!A.sentences.length) return h+'<p>'+esc(A.note||'저장된 자료에서 찾지 못했습니다. 근거 없이 추측하지 않습니다.')+'</p></section>';
  h+='<p>저장된 자료 '+A.sources.length+'개를 근거로 정리했습니다.'+(A.note?' <span class="muted">'+esc(A.note)+'</span>':'')+'</p><ul>';
  A.sentences.forEach(function(s){ var src=A.sources[s.cite-1]; h+='<li>'+esc(s.text)+' <button class="cite" type="button" data-cite="'+src.id+'" aria-label="출처 '+s.cite+' 열기">'+s.cite+'</button></li>'; });
  h+='</ul><div class="srcs">'+A.sources.map(function(s,i){return '<button type="button" data-cite="'+s.id+'">['+(i+1)+'] '+esc(s.title)+' · '+esc(s.loc)+'</button>';}).join('')+'</div></section>';
  return h;
}""")
searchview = rep(searchview, '<div class="ai-label">AI 요약 · 예시 · ', '<div class="ai-label">AI 요약 · 저장해 둔 요약을 모음 · ')
searchview = rep(searchview, "  var list=ids.length? ids.map(byId).filter(Boolean) : res.slice(0,5).map(function(r){return r.it;});",
                 "  var list=ids.length? ids.map(byId).filter(Boolean) : res.slice(0,5).map(function(r){return r.it;}).filter(Boolean);")

# 자료 상세
drawer = rep(drawer, "function openDrawer(id){ if(closeGuard && !closeGuard()) return; closeGuard=null; drawerId=id; drawerTab='preview'; if(!$('#drawer-root').firstChild) lastFocus=document.activeElement; renderDrawer(); }",
             "function openDrawer(id){ if(closeGuard && !closeGuard()) return; closeGuard=null; drawerId=id; drawerTab='preview'; if(!$('#drawer-root').firstChild) lastFocus=document.activeElement; renderDrawer(); fetchFull(id).then(function(){ if(drawerId===id && !closeGuard) renderDrawer(); }); loadRelated(id); }")
drawer = re.sub(r"function relatedOf\(it\)\{.*?\n\}\n", "", drawer, count=1, flags=re.S)
drawer = rep(drawer, "[['preview','미리보기'],['text','텍스트'],['info','정보 수정']].map(", "drawerTabs(it).map(")
drawer = rep(drawer, "  h+='<div class=\"dtabs\" role=\"tablist\">'", "  h+=translationBox(it);\n  h+='<div class=\"dtabs\" role=\"tablist\">'")
drawer = rep(drawer, "  if(drawerTab==='preview'){", "  if(drawerTab==='tr' && !it.translation) drawerTab='preview';\n  if(drawerTab==='tr'){ h+=translationTab(it); }\n  else if(drawerTab==='preview'){")
drawer = rep(drawer, "  $$('[data-dt]',root).forEach(function(b){b.onclick=function(){drawerTab=b.dataset.dt;renderDrawer();};});", "  $$('[data-dt]',root).forEach(function(b){b.onclick=function(){drawerTab=b.dataset.dt;renderDrawer();};});\n  bindTranslation(it,root);")
drawer = rep(drawer, "function renderPreview(it){\n", "function renderPreview(it){\n  if(!it.pages) return '<div class=\"empty\">불러오는 중…</div>';\n")
drawer = rep(drawer, "  if(it.fmt==='jpg') return '<div class=\"imgph\">'+esc(it.title)+'<br><small>(이미지 미리보기 자리)</small></div><div class=\"md\">'+esc([].concat.apply([],it.pages).join('\\n'))+'</div>';",
             "  if(it.fmt==='jpg') return '<div class=\"paper\" style=\"padding:8px\"><img src=\"/api/items/'+it.id+'/original?inline=1\" alt=\"'+esc(it.title)+'\" style=\"max-width:100%;border-radius:8px;display:block\"></div><div class=\"md\">'+esc([].concat.apply([],it.pages||[]).join('\\n'))+'</div>';")
drawer = rep(drawer, """  if(it.fmt==='xlsx'||it.fmt==='csv'){
    var rows=[['월','매출(만 원)','신규 고객','이탈률']]; for(var m=1;m<=8;m++) rows.push([m+'월',String(3200+m*170),String(140+m*9),(4.9-m*.1).toFixed(1)+'%']);
    return '<div class="paper"><h4>'+esc(it.title)+' · 시트 1</h4><div class="scrollx"><table>'+rows.map(function(r,i){return '<tr>'+r.map(function(c){return i?'<td>'+c+'</td>':'<th>'+c+'</th>';}).join('')+'</tr>';}).join('')+'</table></div></div>';
  }
""", """  if(it.fmt==='pdf') return '<div class="paper" style="padding:0;overflow:hidden"><iframe title="'+esc(it.title)+' 원본" src="/api/items/'+it.id+'/original?inline=1" style="width:100%;height:60vh;border:0"></iframe></div>';
  if(it.fmt==='xlsx'||it.fmt==='csv'){
    return it.pages.map(function(pg,i){ var rows=pg.filter(function(p){return /\\|/.test(p);}).slice(0,60).map(function(p){return p.replace(/^\\||\\|$/g,'').split('|').map(function(c){return c.trim();});}).filter(function(r){return !r.every(function(c){return /^-+$/.test(c);});});
      return '<div class="paper"><h4>'+esc(it.title)+' · 시트 '+(i+1)+'</h4>'+(rows.length?'<div class="scrollx"><table>'+rows.map(function(r,k){return '<tr>'+r.map(function(c){return k?'<td>'+esc(c)+'</td>':'<th>'+esc(c)+'</th>';}).join('')+'</tr>';}).join('')+'</table></div>':pg.map(function(p){return '<p>'+esc(p)+'</p>';}).join(''))+'</div>'; }).join('');
  }
""")
drawer = rep(drawer, "  var it=byId(drawerId); if(!it){closeDrawer();return;}", "  var base=byId(drawerId); if(!base){closeDrawer();return;}\n  var it=Object.assign({},base,full[drawerId]||{});")
drawer = rep(drawer, "    h+='<div style=\"display:flex;gap:8px;flex-wrap:wrap\"><button class=\"btn\" type=\"button\" id=\"dl\">원본 내려받기</button><span class=\"note\">프로토타입이라 실제 파일은 내려받아지지 않습니다.</span></div>';",
             "    h+='<div style=\"display:flex;gap:8px;flex-wrap:wrap\"><button class=\"btn\" type=\"button\" id=\"dl\">원본 내려받기</button>'+(it.nVersions?'<span class=\"note\">이전 버전 '+it.nVersions+'개 보관 중</span>':'')+'</div>';")
drawer = rep(drawer, "    var md=isText(it)?textOf(it):'# '+it.title+'\\n\\n'+it.pages.map(", "    var md=isText(it)?textOf(it):'# '+it.title+'\\n\\n'+(it.pages||[]).map(")
drawer = rep(drawer, "<dt>AI 모델</dt><dd>'+(it.aiExcluded?'사용 안 함':'claude-opus-5-5')+'</dd></dl>';",
             "<dt>AI 모델</dt><dd>'+(it.aiExcluded?'사용 안 함':esc(it.model||'—'))+'</dd><dt>원본 파일</dt><dd>'+esc(it.raw||'—')+'</dd></dl>';")
drawer = rep(drawer, "{upload:'파일 올리기',paste:'붙여넣기',kakao:'카톡 대화',folder:'자동 가져오기 폴더',write:'직접 작성'}",
             "{upload:'파일 올리기',paste:'붙여넣기',kakao:'카톡 대화',folder:'폴더 통째로 올리기',write:'직접 작성'}")
drawer = rep(drawer, "(it.history.length?it.history.slice().reverse().map(function(x){return '<div><b>'+esc(x.field)+'</b> '+esc(x.from)+' → '+esc(x.to)+' · 나 · '+esc(x.at)+'</div>';}).join(''):",
             "((it.history||[]).length?it.history.slice().reverse().map(function(x){return '<div><b>'+esc(x.field)+'</b> '+esc(x.before)+' → '+esc(x.after)+' · 나 · '+fdate(x.at)+' '+new Date(x.at).toTimeString().slice(0,5)+'</div>';}).join(''):")
drawer = rep(drawer, "  var R=relatedOf(it);\n  if(R.length) h+='<div class=\"sect\"><h3>관련 자료</h3><div class=\"rel\">'+R.map(function(x){return '<button type=\"button\" data-rel=\"'+x.o.id+'\"><span class=\"chip dom\" style=\"--c:'+DOM[x.o.domain].css+'\">'+esc(DOM[x.o.domain].name)+'</span><span>'+esc(x.o.title)+'</span><small>공통 태그: '+esc(x.s.join(', '))+'</small></button>';}).join('')+'</div></div>';",
             "  var R=relatedCache[it.id]||[];\n  if(R.length) h+='<div class=\"sect\"><h3>관련 자료</h3><div class=\"rel\">'+R.map(function(x){return '<button type=\"button\" data-rel=\"'+x.item.id+'\"><span class=\"chip dom\" style=\"--c:'+DOM[x.item.domain].css+'\">'+esc(DOM[x.item.domain].name)+'</span><span>'+esc(x.item.title)+'</span><small>'+esc(x.why)+'</small></button>';}).join('')+'</div></div>';")
drawer = rep(drawer, "  if($('#dretry')) $('#dretry').onclick=function(){ retry(it.id); renderDrawer(); };", "  if($('#dretry')) $('#dretry').onclick=function(){ retry(it.id); };")
drawer = rep(drawer, """    $('#f-tag').addEventListener('keydown',function(e){ if(e.key==='Enter'){ e.preventDefault(); var v=this.value.trim(); if(v && it.tags.indexOf(v)<0){ record(it,'태그',it.tags.join(', '),it.tags.concat([v]).join(', ')); it.tags.push(v); it.overrides.tags=true; state.dataVersion++; } renderDrawer(); $('#f-tag').focus(); } });
    $$('[data-rmtag]',root).forEach(function(b){b.onclick=function(){var i=+b.dataset.rmtag; var before=it.tags.join(', '); it.tags.splice(i,1); record(it,'태그',before,it.tags.join(', ')); it.overrides.tags=true; state.dataVersion++; renderDrawer();};});""",
"""    $('#f-tag').addEventListener('keydown',function(e){ if(e.key==='Enter'){ e.preventDefault(); var v=this.value.trim(); if(v && it.tags.indexOf(v)<0) patchItem(it.id,{tags:it.tags.concat([v])}).then(function(){ $('#f-tag').focus(); }); } });
    $$('[data-rmtag]',root).forEach(function(b){b.onclick=function(){var t=it.tags.slice(); t.splice(+b.dataset.rmtag,1); patchItem(it.id,{tags:t});};});""")
drawer = rep(drawer, """      var ch=0;
      [['title','제목',$('#f-title').value.trim()],['domain','카테고리',$('#f-dom').value],['type','문서 종류',$('#f-type').value],['summaryShort','요약',$('#f-sum').value.trim()]].forEach(function(f){
        if(f[2] && it[f[0]]!==f[2]){ record(it,f[1],f[0]==='domain'?DOM[it.domain].name:it[f[0]],f[0]==='domain'?DOM[f[2]].name:f[2]); it[f[0]]=f[2]; it.overrides[f[0]]=true; if(f[0]==='summaryShort') it.summaryLong=f[2]; ch++; }
      });
      var ex=$('#f-ex').checked; if(ex!==it.aiExcluded){ record(it,'AI 분석',it.aiExcluded?'제외':'포함',ex?'제외':'포함'); it.aiExcluded=ex; ch++; }
      if(ch && (it.overrides.domain||it.overrides.type)) it.confidence=1;
      state.dataVersion++; renderDrawer(); refreshIfInbox(); if(state.route==='search') renderSearch($('#view'));
      toast(ch?'저장했습니다':'바뀐 내용이 없습니다');""",
"""      var ch={};
      [['title',$('#f-title').value.trim()],['domain',$('#f-dom').value],['type',$('#f-type').value],['summaryShort',$('#f-sum').value.trim()]].forEach(function(f){ if(f[1] && it[f[0]]!==f[1]) ch[f[0]]=f[1]; });
      var ex=$('#f-ex').checked; if(ex!==it.aiExcluded) ch.aiExcluded=ex;
      if(!Object.keys(ch).length){ toast('바뀐 내용이 없습니다'); return; }
      patchItem(it.id,ch).then(function(){ toast('저장했습니다'); });""")
drawer = rep(drawer, "    $('#dre').onclick=function(){ it.status='queued'; closeDrawer(); refreshIfInbox(); runPipeline(it,0); toast('\\''+it.title+'\\'을(를) 다시 분석합니다. 직접 고친 내용은 그대로 둡니다.'); };",
             "    $('#dre').onclick=function(){ api('POST','/api/items/bulk',{action:'reanalyze',ids:[it.id]}).then(function(){ closeDrawer(); toast('\\''+it.title+'\\'을(를) 다시 분석합니다. 직접 고친 내용은 그대로 둡니다.'); return reload(); }); };")
drawer = rep(drawer, "    $('#dtrash').onclick=function(){ trashItem(it); };", "    $('#dtrash').onclick=function(){ trashItem(base); };")
drawer = drawer.replace("it.overrides.summaryShort", "(it.overrides||{}).summaryShort")

HIST_CSS = """
/* 번역 */
.trbox{margin:0 20px 8px;padding:12px 14px;border:1px solid var(--line);border-radius:12px;background:color-mix(in srgb,var(--accent) 8%,transparent);display:flex;flex-direction:column;gap:8px;font-size:13.5px}
.trbox .row{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.trbox .sub{color:var(--muted);font-size:12.5px}
.trbox .meter{height:6px}
.trtext{line-height:1.75}

/* 최근 검색 기록 */
.gsearch{position:relative}
.ghist{position:absolute;top:calc(100% + 6px);left:0;right:0;z-index:45;background:var(--surface);border:1px solid var(--line);border-radius:12px;box-shadow:var(--shadow);padding:6px;display:flex;flex-direction:column;gap:2px}
.gh-head{font-size:11.5px;color:var(--muted);padding:4px 8px}
.gh-row{display:flex;align-items:center;gap:8px;padding:2px 4px;border-radius:8px;min-width:0}
.gh-row:hover{background:var(--surface-2,rgba(127,127,127,.08))}
.gh-row .hq{flex:1;min-width:0;text-align:left;background:none;border:0;color:inherit;font:inherit;padding:6px 4px;cursor:pointer;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.gh-open{max-width:45%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:12px;border:1px solid var(--line);background:none;color:var(--muted);border-radius:999px;padding:3px 9px;cursor:pointer}
.hist{padding:16px 18px;display:flex;flex-direction:column;gap:10px}
.hist-head{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap}
.hist-head .sub{color:var(--muted);font-size:12.5px;flex:1;min-width:200px}
.hist-list{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:8px}
.hist-list li{border-top:1px solid var(--line);padding-top:8px}
.hist-list li:first-child{border-top:0;padding-top:0}
.hrow{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.hrow .hq{display:inline-flex;align-items:center;gap:6px;background:none;border:0;color:var(--fg);font:inherit;font-weight:600;cursor:pointer;padding:2px 0}
.hrow .hq:hover{text-decoration:underline}
.hx{margin-left:auto;background:none;border:0;color:var(--muted);cursor:pointer;font-size:13px;padding:2px 6px;border-radius:6px}
.hx:hover{color:var(--fg)}
.hopen{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-top:6px;font-size:12px;color:var(--muted)}
.hopen button{display:inline-flex;align-items:center;gap:6px;border:1px solid var(--line);background:none;color:var(--fg);border-radius:999px;padding:3px 10px;cursor:pointer;font-size:12.5px;max-width:100%}
"""

parts = [pre, core, editor, dl, uploads, srch_hl, recs, searchview, drawer, universe]
data = open(os.path.join(os.path.dirname(__file__), 'data_layer.js'), encoding='utf-8').read()
views = open(os.path.join(os.path.dirname(__file__), 'views_extra.js'), encoding='utf-8').read()
out = '\n'.join(parts) + '\n' + data + '\n' + views + '\n})();\n'
# 남은 흉내 함수 이름 확인
for bad in ['runPipeline(', 'addItem(', 'record(', 'classify(', 'search(q)', 'recommend(', 'bestSnippet(', 'relatedOf(']:
    if bad in out:
        idx = out.index(bad)
        raise SystemExit(f'남은 흉내 코드: {bad} …{out[max(0,idx-120):idx+60]}')
# 화면 이름: ‘최근 자료’ → ‘최근 자료 및 자료 추가’(자료를 올리는 곳이기도 해서). 주석 줄은 그대로 둔다.
INBOX_NAME = '최근 자료 및 자료 추가'
body = rep(body, '최근 자료<span class="cnt" id="c-inbox">', INBOX_NAME + '<span class="cnt" id="c-inbox">')
def _rename(line):
    if line.lstrip().startswith('/*'):
        return line
    # 한 번에 바꾼다(바꾼 글을 다시 바꾸지 않게). 문장 속(…에서/…의)은 따옴표로 묶는다.
    return re.sub(r'최근 자료(에서|의)?', lambda m: f'‘{INBOX_NAME}’{m.group(1)}' if m.group(1) else INBOX_NAME, line)
out = '\n'.join(_rename(l) for l in out.split('\n'))
os.makedirs(OUT, exist_ok=True)
open(os.path.join(OUT, 'app.js'), 'w', encoding='utf-8').write(out)
open(os.path.join(OUT, 'app.css'), 'w', encoding='utf-8').write(css.strip() + '\n[hidden]{display:none!important}\n.muted{color:var(--muted)}\n' + HIST_CSS)
import hashlib
ver = hashlib.sha1((css + out).encode()).hexdigest()[:8]   # 고칠 때마다 브라우저가 새 파일을 받게
title = 'MARS · 생성형 AI 기반 개인 자료 자동 분류·검색 시스템'
page = ('<!doctype html>\n<html lang="ko">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        f'<title>{title}</title>\n<link rel="stylesheet" href="app.css?v={ver}">\n</head>\n<body>\n' + body.strip() + '\n'
        + '\n'.join(three) + f'\n<script src="app.js?v={ver}"></script>\n</body>\n</html>\n')
open(os.path.join(OUT, 'index.html'), 'w', encoding='utf-8').write(page)
print('ok', len(out))
