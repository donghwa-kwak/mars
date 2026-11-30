"""실행 중인 MARS에 대한 전체 흐름 점검(e2e 대신 쓰는 API 시나리오). AI_PROVIDER=fake에서 돌린다.
사용: docker compose exec app python /app/scripts/smoke.py   (또는 MARS_URL=http://127.0.0.1:8080 python scripts/smoke.py)"""
import io
import json
import os
import time
import urllib.request
import uuid
import zipfile

BASE = os.environ.get("MARS_URL", "http://127.0.0.1:8080")
TAG = uuid.uuid4().hex[:6]


def req(method, path, body=None, raw=False, headers=None):
    data = None
    h = dict(headers or {})
    if isinstance(body, (dict, list)):
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    elif isinstance(body, bytes):
        data = body
    r = urllib.request.urlopen(urllib.request.Request(BASE + path, data=data, method=method, headers=h), timeout=60)
    out = r.read()
    return out if raw else (json.loads(out) if out else None)


def upload(files):
    """files: [(이름, 내용, 상대경로)]"""
    b = "----mars" + uuid.uuid4().hex
    parts = []
    for name, content, _ in files:
        parts.append(f'--{b}\r\nContent-Disposition: form-data; name="files"; filename="{name}"\r\n'
                     f"Content-Type: application/octet-stream\r\n\r\n".encode() + content + b"\r\n")
    paths = json.dumps([p for _, _, p in files], ensure_ascii=False)
    parts.append(f'--{b}\r\nContent-Disposition: form-data; name="paths"\r\n\r\n{paths}\r\n'.encode())
    parts.append(f"--{b}--\r\n".encode())
    return req("POST", "/api/items", b"".join(parts), headers={"Content-Type": f"multipart/form-data; boundary={b}"})


def wait_done(ids, timeout=120):
    end = time.time() + timeout
    while time.time() < end:
        st = {i["id"]: i["status"] for i in req("GET", "/api/items")}
        if all(st.get(i) in ("done", "failed", "waitai", "held") for i in ids):
            return st
        time.sleep(1)
    raise AssertionError(f"정리가 끝나지 않음: {st}")


def check(cond, msg):
    print(("  ✓ " if cond else "  ✗ ") + msg)
    if not cond:
        raise SystemExit(1)


def main():
    print(f"MARS 점검: {BASE}  (표시 {TAG})")
    check(req("GET", "/api/health")["ok"], "서버가 켜져 있다")
    r = upload([(f"고객사 {TAG} 파일럿 회의록.md", f"# 고객사 {TAG} 파일럿 회의록\n\n결정 사항: 수원 지점부터 1월 오픈\n\n할 일: 지점 교육 자료 완성, 외주 개발 일정 확인".encode(), ""),
                (f"지점 교육 자료 {TAG}.txt", f"지점 교육 자료\n\n교육 일정: 수원 지점, 판교 지점 · 고객사 {TAG} 파일럿 대비\n\n외주 개발 일정 공유".encode(), f"폴더{TAG}/지점 교육 자료 {TAG}.txt"),
                (f"치과 영수증 {TAG}.md", f"# 치과 영수증\n\n밝은미소치과 크라운 450,000원 {TAG}".encode(), ""),
                (f"암호_{TAG}.pdf", b"%PDF-1.7\n/Encrypt 5 0 R\n", ""),
                (f".숨김{TAG}", b"x", f"폴더{TAG}/.숨김{TAG}")])
    check(len(r["created"]) == 4 and not r["rejected"], "4개를 올리고 숨김 파일은 뺐다")
    st = wait_done(r["created"])
    check(sorted(st[i] for i in r["created"]) == ["done", "done", "done", "failed"], "3개 완료, 암호 PDF는 실패")
    items = {i["id"]: i for i in req("GET", "/api/items")}
    failed = next(i for i in r["created"] if st[i] == "failed")
    check("암호" in items[failed]["error"], "실패 이유가 쉬운 말로 보인다")

    dup = upload([(f"다른이름{TAG}.md", f"# 고객사 {TAG} 파일럿 회의록\n\n결정 사항: 수원 지점부터 1월 오픈\n\n할 일: 지점 교육 자료 완성, 외주 개발 일정 확인".encode(), "")])
    check(len(dup["duplicates"]) == 1, "같은 내용은 중복으로 알려 준다")
    same = upload([(f"치과 영수증 {TAG}.md", f"# 치과 영수증\n\n크라운 2차 수정본 {TAG}".encode(), "")])
    check(len(same["sameName"]) == 1, "같은 이름·다른 내용은 묻는다")
    new_id = same["sameName"][0]["newId"]
    req("POST", f"/api/items/{new_id}/same-name", {"choice": "version"})
    wait_done([new_id])
    titles = [i["title"] for i in req("GET", "/api/items") if TAG in i["title"] and "치과" in i["title"]]
    check(len(titles) == 1, "새 버전으로 묶으면 목록에는 최신본만")

    res = req("GET", "/api/search?q=" + urllib.request.quote(f"수원 지점 {TAG}"))
    check(len(res["results"]) >= 2, f"검색 결과 {len(res['results'])}개")
    top = res["results"][0]
    check(top["snippet"] and top["terms"], "결과에 근거 문장과 강조 단어가 있다")
    rec = req("POST", "/api/recommend", {"q": "치과", "resultIds": [], "opened": [top["id"]]})
    check(isinstance(rec, list), f"연관성이 높은 자료 {len(rec)}개")
    ans = req("POST", "/api/answer", {"q": f"고객사 {TAG} 파일럿 결정 사항"})
    check(all(1 <= s["cite"] <= len(ans["sources"]) for s in ans["sentences"]), "AI 답변의 문장마다 출처가 있다")

    note = req("POST", "/api/notes", {"title": "", "text": f"# 할 일 {TAG}\n\n- [ ] 발표 준비"})
    wait_done([note["id"]])
    full = req("GET", f"/api/items/{note['id']}")
    edited = req("PUT", f"/api/items/{note['id']}/text", {"text": full["text"] + "\n- [x] 자료 조사", "base": 0})
    check(len(edited["versions"]) == 1, "메모를 고치면 이전 본문은 버전으로")
    req("PATCH", f"/api/items/{note['id']}", {"domain": "school", "tags": ["발표"]})
    check(req("GET", f"/api/items/{note['id']}")["overrides"].get("domain"), "고친 값은 ‘직접 수정’으로 남는다")

    ids = [i for i in r["created"] if st[i] == "done"][:2]
    z = req("GET", "/api/originals?ids=" + ",".join(ids), raw=True)
    check(len(zipfile.ZipFile(io.BytesIO(z)).namelist()) == 2, "여러 원본을 ZIP으로 내려받는다")
    ov = req("GET", "/api/overview")
    check("counts" in ov and ov["settings"]["modelAnalyze"] == "claude-sonnet-5-5", "진행 상황·설정(Pro 기본값)")

    cleanup = [i["id"] for i in req("GET", "/api/items") if TAG in i["title"]]
    req("POST", "/api/items/bulk", {"action": "trash", "ids": cleanup})
    check(all(TAG not in i["title"] for i in req("GET", "/api/items")), "점검 자료를 휴지통으로 보냈다")
    print("모든 점검 통과")


if __name__ == "__main__":
    main()
