"""점검용 예시 파일을 실행 중인 MARS에 넣는다(올리기 API). 넣은 자료 id는 samples/_올린기록.json에 남겨 한 번에 지울 수 있게 한다.
사용: python load_samples.py <samples 폴더> [MARS 주소]   ·  지우기: python load_samples.py <samples 폴더> --remove"""
import json
import os
import sys
import time
import urllib.request
import uuid

ROOT = sys.argv[1]
BASE = next((a for a in sys.argv[2:] if a.startswith("http")), "http://127.0.0.1:8080")
LOG = os.path.join(ROOT, "_올린기록.json")


def call(method, path, body=None, ctype="application/json"):
    data = json.dumps(body).encode() if isinstance(body, (dict, list)) else body
    req = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": ctype} if data else {})
    with urllib.request.urlopen(req, timeout=120) as r:
        out = r.read()
    return json.loads(out) if out else None


def upload(files):
    """files: [(디스크 경로, 올릴 이름, 폴더 상대 경로 또는 "")]"""
    b = "----mars" + uuid.uuid4().hex
    body = b""
    for disk, name, _ in files:
        body += (f'--{b}\r\nContent-Disposition: form-data; name="files"; filename="{name}"\r\n'
                 "Content-Type: application/octet-stream\r\n\r\n").encode() + open(disk, "rb").read() + b"\r\n"
    body += (f'--{b}\r\nContent-Disposition: form-data; name="paths"\r\n\r\n'
             + json.dumps([r for _, _, r in files], ensure_ascii=False) + "\r\n").encode()
    body += f"--{b}--\r\n".encode()
    return call("POST", "/api/items", body, f"multipart/form-data; boundary={b}")


if "--remove" in sys.argv:
    ids = json.load(open(LOG, encoding="utf-8"))["ids"]
    print("휴지통으로:", call("POST", "/api/items/bulk", {"action": "trash", "ids": ids}))
    sys.exit()

ids, report = [], []
for cat in ["생활", "회사", "학교", "스크랩"]:
    d = os.path.join(ROOT, cat)
    files = [(os.path.join(d, f), f, "") for f in sorted(os.listdir(d))]
    r = upload(files)
    ids += r["created"]
    report.append(f"{cat}: {len(r['created'])}개 올림" + (f", 확인 필요 {len(r['sameName'])}" if r["sameName"] else "")
                  + (f", 중복 {len(r['duplicates'])}" if r["duplicates"] else "") + (f", 거부 {len(r['rejected'])}" if r["rejected"] else ""))
print("\n".join(report))

# 정리가 끝난 뒤 같은 이름·중복·폴더 올리기를 점검한다
end = time.time() + 600
while time.time() < end:
    st = {i["id"]: i["status"] for i in call("GET", "/api/items")}
    left = [i for i in ids if st.get(i) not in ("done", "failed", "held", "waitai")]
    print(f"  정리 중… 남은 {len(left)}개", flush=True)
    if not left:
        break
    time.sleep(10)

later = os.path.join(ROOT, "_나중에 올리기")
r = upload([(os.path.join(later, "보고서.docx"), "보고서.docx", "")])
ids += r["created"]
print("같은 이름(보고서.docx 2차 수정본):", "화면에서 고르도록 남김" if r["sameName"] else r)
r = upload([(os.path.join(later, "오사카 여행 일정표 복사본.md"), "오사카 여행 일정표 복사본.md", "")])
print("내용이 같은 파일:", "중복으로 알림" if r["duplicates"] else r)
fold = os.path.join(later, "폴더째", "학교 공지 모음")
r = upload([(os.path.join(fold, f), f, f"학교 공지 모음/{f}") for f in sorted(os.listdir(fold))])
ids += r["created"]
print("폴더째 올리기:", f"{len(r['created'])}개 올림(숨김 파일 .DS_Store 제외)")
ids.append(call("POST", "/api/items/paste", {"text": "https://youtu.be/dQw4w9WgXcQ"})["id"])
ids.append(call("POST", "/api/notes", {"title": "", "text": "# 다음 주 할 일\n\n- [ ] 고객사 A 파일럿 계획서 보내기\n- [ ] DB 기말 예상문제 정리\n- [x] 관리비 납부\n\n**메모:** 금요일 전까지 끝내기"})["id"])
print("붙여넣기(유튜브 링크)·새 메모: 2개")
json.dump({"at": time.strftime("%Y-%m-%d %H:%M"), "ids": ids}, open(LOG, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"모두 {len(ids)}개를 넣었습니다. 기록: {LOG}")
