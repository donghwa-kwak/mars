"""MARS 기능 점검용 예시 파일 만들기. 카테고리(생활·회사·학교·스크랩)별로 여러 형식과 점검 상황을 섞는다.
app 컨테이너 안에서 돌린다(openpyxl·python-pptx·Pillow가 있음). Word(docx)·한글(hwpx)·글자 PDF는 직접 만든다.
사용: python make_samples.py <출력 폴더> <한글 글꼴 ttf> [일본어 글꼴 ttc]"""
import io
import os
import sys
import zipfile
from xml.sax.saxutils import escape

OUT = sys.argv[1]
KO_FONT = sys.argv[2]
JA_FONT = sys.argv[3] if len(sys.argv) > 3 else KO_FONT


def path(*p):
    full = os.path.join(OUT, *p)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    return full


def write(rel, data):
    with open(path(*rel.split("/")), "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode("utf-8"))


# ---------------- 형식별 만들기 ----------------
def docx(paragraphs, table=None):
    """Word 최소 구성: 제목(Heading1)·문단·표."""
    body = []
    for i, p in enumerate(paragraphs):
        style = '<w:pPr><w:pStyle w:val="Heading1"/></w:pPr>' if i == 0 else ""
        body.append(f'<w:p>{style}<w:r><w:t xml:space="preserve">{escape(p)}</w:t></w:r></w:p>')
    if table:
        rows = "".join("<w:tr>" + "".join(f'<w:tc><w:p><w:r><w:t xml:space="preserve">{escape(str(c))}</w:t></w:r></w:p></w:tc>'
                                         for c in r) + "</w:tr>" for r in table)
        body.append(f"<w:tbl>{rows}</w:tbl>")
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
           + "".join(body) + "</w:body></w:document>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml", doc)
    return buf.getvalue()


def hwpx(paragraphs):
    """한글(hwpx) 최소 구성: Contents/section0.xml의 문단."""
    ps = "".join(f'<hp:p><hp:run><hp:t>{escape(p)}</hp:t></hp:run></hp:p>' for p in paragraphs)
    sec = ('<?xml version="1.0" encoding="UTF-8"?><hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" '
           'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph">' + ps + "</hs:sec>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("mimetype", "application/hwp+zip")
        z.writestr("Contents/section0.xml", sec)
    return buf.getvalue()


def xlsx(sheets):
    import openpyxl
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def pptx(slides):
    from pptx import Presentation
    prs = Presentation()
    for title, bullets in slides:
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = title
        tf = s.placeholders[1].text_frame
        tf.text = bullets[0]
        for b in bullets[1:]:
            tf.add_paragraph().text = b
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def text_pdf(lines):
    """영문 글자 PDF(Helvetica). 글자를 뽑을 수 있는 PDF 경로를 점검한다."""
    content = "BT /F1 11 Tf 56 790 Td 14 TL " + " ".join(
        "(" + l.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") Tj T*" for l in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            f"<< /Length {len(content)} >>\nstream\n{content}\nendstream"]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    out += f"trailer\n<< /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


def image(lines, font=KO_FONT, size=(760, 0), title_size=30, body_size=22, bg="white", fmt="PNG", accent=None):
    """한국어·일본어 글자가 든 사진·캡처·스캔본(AI 이미지 판독 점검)."""
    from PIL import Image, ImageDraw, ImageFont
    h = size[1] or 80 + len(lines) * (body_size + 18)
    img = Image.new("RGB", (size[0], h), bg)
    d = ImageDraw.Draw(img)
    ft, fb = ImageFont.truetype(font, title_size), ImageFont.truetype(font, body_size)
    if accent:
        d.rectangle([0, 0, size[0], 64], fill=accent)
    y = 18
    for i, line in enumerate(lines):
        d.text((28, y), line, fill="white" if (accent and i == 0) else "black", font=ft if i == 0 else fb)
        y += (title_size if i == 0 else body_size) + 18 + (10 if i == 0 else 0)
    buf = io.BytesIO()
    img.save(buf, fmt, quality=88) if fmt == "JPEG" else img.save(buf, fmt)
    return buf.getvalue()


def scanned_pdf(pages):
    """글자 없이 이미지로만 된 PDF(스캔본). AI가 페이지 이미지를 읽는 경로를 점검한다."""
    from PIL import Image
    imgs = [Image.open(io.BytesIO(image(p, size=(800, 1050), bg="#f7f5ef"))).convert("RGB") for p in pages]
    buf = io.BytesIO()
    imgs[0].save(buf, "PDF", save_all=True, append_images=imgs[1:], resolution=100)
    return buf.getvalue()


# ================= 생활 =================
write("생활/관리비 고지서 11월.png", image(["관리비 고지서 (2026년 11월분)", "단지: 마포 한강로 아파트 102동 1504호",
      "일반관리비 82,400원 · 전기 46,210원 · 수도 18,900원", "난방 38,700원 · 경비·청소 31,000원", "합계 217,210원", "납부 마감: 2026.12.25 · 자동이체 국민은행"], accent="#2f6f8f"))
write("생활/전세 계약서.docx", docx(["전세 계약서", "임대인 김OO · 임차인 홍길동 · 소재지: 서울 마포구 한강로 12, 102동 1504호",
      "보증금 3억 원. 계약 기간 2025년 3월 15일부터 2027년 3월 14일까지(2년).", "특약: 만료 1개월 전까지 갱신 여부를 서면으로 알린다. 전입신고와 확정일자는 잔금일에 한다.",
      "전세보증보험(주택도시보증공사) 가입에 임대인이 협조한다."],
      table=[["항목", "금액", "날짜"], ["계약금", "30,000,000원", "2025-02-20"], ["잔금", "270,000,000원", "2025-03-15"]]))
write("생활/건강검진 결과표 2026.pdf", scanned_pdf([["건강검진 결과 통보서", "검진일: 2026년 9월 18일 · 기관: 마포 국민건강센터",
      "혈압 118/76 (정상) · 공복 혈당 98 mg/dL (정상)", "총콜레스테롤 238 mg/dL (경계) · LDL 158 mg/dL", "판정: 이상지질혈증 의심, 3개월 뒤 재검 권장",
      "생활 습관: 주 3회 유산소 운동, 포화지방 줄이기"]]))
write("생활/가계부 2026.xlsx", xlsx({"10월": [["날짜", "항목", "분류", "금액"], ["2026-10-03", "마트 장보기", "식비", 84300], ["2026-10-11", "관리비", "주거", 209800],
      ["2026-10-20", "치과 신경치료", "의료", 182000], ["2026-10-28", "통신비", "고정비", 55000]],
      "11월": [["날짜", "항목", "분류", "금액"], ["2026-11-06", "치과 크라운", "의료", 450000], ["2026-11-16", "엔화 환전 10만 엔", "여행", 912400],
               ["2026-11-25", "관리비", "주거", 217210], ["2026-11-27", "넷플릭스", "구독", 17000]]}))
write("생활/오사카 여행 일정표.md", "# 오사카 여행 일정표\n\n- 12/19 인천 → 간사이 공항, 난바 숙소 체크인\n- 12/20 ~ 12/22 교토 아라시야마 료칸 2박\n- 12/23 유니버설 스튜디오 재팬(익스프레스 패스 4)\n- 12/24 오사카성 → 귀국\n\n**준비물:** 여권, 엔화 10만 엔, 여행자 보험 증권\n")
write("생활/京都 旅館 予約確認書.txt", "予約確認書\n\nご予約番号：KY-2026-12-4471\n宿泊施設：嵐山 花のや旅館（京都府京都市右京区）\nチェックイン：2026年12月20日（日）15:00以降\nチェックアウト：2026年12月22日（火）11:00まで\n宿泊人数：大人2名・2泊\n料金：合計 88,000円（税込・夕朝食付き）\n\nご案内\n・露天風呂は23時まで、貸切風呂は事前予約制です。\n・夕食は懐石料理で、18:00または19:30からお選びいただけます。\n・キャンセル料：3日前から50%、前日80%、当日100%。\n")
write("생활/치과 크라운 영수증.jpg", image(["밝은미소치과 진료비 영수증", "진료일 2026.11.06 · 환자 홍길동", "크라운(지르코니아) 1개 450,000원",
      "신경치료 2회차 포함 · 비급여", "카드 결제 VISA ****6411 · 승인 70815532"], fmt="JPEG"))
write("생활/실손보험 청구 내역.txt", "실손보험 청구 내역\n\n청구일: 2026-11-22\n청구 항목: 밝은미소치과 신경치료·크라운\n청구 금액: 632,000원\n지급 예정 금액: 412,000원 (비급여 자기부담 제외)\n지급 예정일: 2026-12-02\n")
write("생활/연말정산 의료비 공제 메모.md", "# 연말정산 의료비 공제 메모\n\n- 밝은미소치과 신경치료·크라운 632,000원\n- 실손보험 지급액 412,000원은 의료비 공제에서 빼야 함\n- [ ] 병원 영수증 모아서 국세청 간소화 자료와 비교\n- [x] 건강검진 비용은 회사 지원\n")

# ================= 회사 =================
write("회사/주간 회의록 11-24.docx", docx(["주간 회의록 (2026.11.24)", "참석: 김서연 팀장, 이준호, 박민지, 홍길동",
      "안건 1. 고객사 A 파일럿 진행 상황 공유 · 안건 2. 4분기 예산 조정",
      "결정 사항: 수원 지점부터 2027년 1월 6일 오픈, 지점 교육은 12월 둘째 주에 진행한다.",
      "할 일: 이준호 – 외주 개발 일정 확인(12/2), 박민지 – 지점 교육 자료 완성(12/9), 홍길동 – 보안 검토 서류 제출(11/29)"]))
write("회사/3분기 실적 보고서.pptx", pptx([("3분기 실적 보고", ["매출 41억 2천만 원 (전년 대비 12% 증가)", "신규 고객 1,840명 · 이탈률 4.1%", "영업이익률 9.8%"]),
      ("채널별 성과", ["숏폼 광고 전환율 2.1%", "인플루언서 협업 영상 전환율이 자체 제작의 2.4배", "검색 광고 비용 15% 절감"]),
      ("4분기 계획", ["고객사 A 파일럿(수원·강남·판교)", "온보딩 단순화로 이탈률 3%대 목표", "연말 이벤트 예산 1억 2천만 원"])]))
write("회사/월별 매출.csv", "월,매출(만원),신규고객,이탈률\n2026-07,13200,580,4.3%\n2026-08,13850,610,4.1%\n2026-09,14150,650,3.9%\n2026-10,14920,702,3.8%\n2026-11,15340,731,3.7%\n")
write("회사/고객사 A 파일럿 계획서.hwpx", hwpx(["고객사 A 파일럿 계획서", "기간: 2027.01 ~ 2027.03 · 대상: 강남, 판교, 수원 3개 지점",
      "목표: 지점별 업무 시간 20% 절감, 직원 만족도 4.0 이상", "일정: 12월 지점 교육 → 1월 6일 수원 지점 오픈 → 3월 결과 보고",
      "위험: 고객사 보안 검토 지연, 외주 개발 일정 지연"]))
write("회사/Partner review meeting minutes.md", "# Q4 Partner Review Meeting — Minutes\n\nDate: 2026-11-18 14:00 (KST) · Attendees: J. Miller (Acme), S. Park, H. Lee\n\n## Decisions\n- Launch the pilot in **Suwon** on January 6, 2027; Gangnam and Pangyo follow in February.\n- Budget approved: USD 48,000 for Q1 (incl. 10% contingency).\n- Security review must be completed by 2026-12-05.\n\n## Action items\n| Owner | Task | Due |\n|---|---|---|\n| S. Park | Send training materials to branch managers | Dec 9 |\n| H. Lee | Confirm vendor schedule with Hanbit Soft | Dec 2 |\n| J. Miller | Share API credentials for the staging environment | Nov 28 |\n\nNext meeting: 2026-12-10 10:30.\n")
write("회사/Vendor quotation - Hanbit Soft.pdf", text_pdf(["QUOTATION No. HS-2026-1128", "Supplier: Hanbit Soft Co., Ltd.  Client: (Pilot project for Customer A)",
      "Date: 2026-11-28   Valid until: 2026-12-31", "", "1. Branch web screens (12 pages) ............ KRW 9,000,000",
      "2. Integration with Customer A system ......... KRW 6,500,000", "3. Maintenance for 3 months .................. KRW 3,500,000",
      "Total (VAT excluded) ......................... KRW 19,000,000", "", "Schedule: design Dec 1-12, development Dec 15 - Jan 3, open Jan 6, 2027."]))
write("회사/보고서.docx", docx(["보고서 (1차 초안)", "고객 만족도 조사 결과 초안입니다.", "응답자 312명, 만족도 평균 3.8점.", "개선 의견: 앱 로그인 단계가 길다."]))
write("회사/신분증 사본.jpg", image(["(시험용 가짜 이미지) 신분증 사본", "이 파일은 민감한 이름 확인 기능을 점검하기 위한 가짜입니다.", "실제 개인정보가 없습니다."], fmt="JPEG"))
write("회사/암호_공문.pdf", b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R /Encrypt 2 0 R >>\n%%EOF\n")
write("회사/손상된_견적서.docx", b"PK\x03\x04" + b"\x00" * 30 + b"this zip is broken on purpose")

# ================= 학교 =================
write("학교/운영체제 5장 강의노트.pptx", pptx([("운영체제 5장: CPU 스케줄링", ["선점·비선점 스케줄링", "FCFS, SJF, 라운드 로빈, 우선순위", "평균 대기 시간 비교"]),
      ("라운드 로빈", ["시간 할당량(quantum)이 작으면 문맥 교환이 잦아진다", "응답 시간이 짧아 대화형 시스템에 적합"]),
      ("기아 상태와 에이징", ["우선순위 스케줄링의 기아 문제", "에이징으로 오래 기다린 프로세스의 우선순위를 높인다"])]))
write("학교/DB 정규화 과제.docx", docx(["DB 정규화 과제 보고서", "과목: 데이터베이스 · 제출 기한: 2026.10.29 23:59",
      "수강신청 테이블(학번, 이름, 과목코드, 과목명, 교수)을 제3정규형과 BCNF까지 분해한다.",
      "함수 종속: 학번 → 이름, 과목코드 → 과목명·교수. 부분 함수 종속을 없애 학생·과목·수강 테이블로 나눈다."],
      table=[["테이블", "기본키", "속성"], ["학생", "학번", "이름"], ["과목", "과목코드", "과목명, 교수"], ["수강", "학번+과목코드", "성적"]]))
write("학교/DB 중간고사 기출 정리.md", "# DB 중간고사 기출 정리\n\n1. 정규화 단계 판별 (제1정규형 ~ BCNF)\n2. B-트리 인덱스 탐색 횟수 계산\n3. 조인 결과 행 개수 계산\n\n> 작년 기출에서 BCNF 분해 문제가 2번 나옴\n")
write("학교/수강신청 안내문.hwpx", hwpx(["2027학년도 1학기 수강신청 안내", "수강신청 기간: 2027년 2월 10일(수) 10:00 ~ 2월 12일(금) 17:00",
      "학점 상한: 직전 학기 평점 3.5 이상이면 21학점, 그 외 18학점", "장바구니 신청: 2월 3일 ~ 2월 5일 · 정정 기간: 3월 2일 ~ 3월 6일",
      "문의: 학사지원팀 (02-123-4567)"]))
write("학교/통계학 성적표.xlsx", xlsx({"성적": [["학번", "중간", "기말", "과제", "합계", "학점"], ["20231001", 82, 88, 95, 87.3, "A"],
      ["20231002", 71, 75, 90, 76.4, "B+"], ["20231003", 64, 70, 85, 70.1, "B"], ["20231004", 90, 93, 100, 93.1, "A+"]]}))
write("학교/장학금 신청서 스캔.png", image(["2027학년도 1학기 국가장학금 신청서", "성명: 홍길동 · 학번 20231001 · 컴퓨터공학과",
      "신청 유형: 국가장학금 Ⅰ유형 · Ⅱ유형", "가구원 동의 완료 · 서류 제출 기한 2027.01.15", "신청일 2026.11.30 · 서명: 홍길동"], bg="#fbfaf4"))
write("학교/Transformer paper summary.pdf", text_pdf(["Attention Is All You Need - reading summary", "Vaswani et al., NeurIPS 2017",
      "", "The Transformer replaces recurrence with self-attention.", "Multi-head attention lets the model attend to different positions.",
      "Positional encoding adds order information to token embeddings.", "Results: 28.4 BLEU on WMT 2014 English-to-German translation.",
      "Training took 3.5 days on 8 P100 GPUs.", "", "Questions for the seminar on 2026-12-08:",
      "1. Why is scaled dot-product attention divided by sqrt(d_k)?", "2. How does the decoder prevent attending to future tokens?"]))

# ================= 스크랩 =================
write("스크랩/AI 에이전트 시장 전망 기사.md", "# AI 에이전트 시장 전망 기사\n\n2027년 기업용 AI 에이전트 시장은 2025년보다 3배 커질 전망이다.\n\n- 고객 상담과 문서 정리 업무에서 도입이 가장 빠르다\n- 개인용 자료 검색 도구도 늘고 있다(RAG·벡터 검색)\n- 개인정보 보호를 위해 내 PC에서 돌리는 방식이 주목받는다\n")
write("스크랩/성수동 카페 추천 캡처.png", image(["@cafe_daily · 성수동 카페 BEST 3", "1. 어니언 성수 – 빵이 맛있는 폐공장 카페", "2. 대림창고 – 넓은 공간, 전시 같이 보기",
      "3. 블루보틀 성수 – 핸드드립 추천", "좋아요 1,284개 · 저장 312회"], accent="#a0522d"))
write("스크랩/블로그 글감.txt", "블로그 글감\n\n- Docker로 집 PC에 개인 자료 검색엔진 띄우기\n- 한국어 검색이 어려운 이유: 조사와 형태소\n- Three.js로 내 자료를 3D 지도로 보기\n- 구독형 AI를 내 서비스에 연결할 때 주의할 점\n")
write("스크랩/Information security policy.md", "\n\n".join(
    f"## Section {i}: Access control policy {i}\n\nRule {i}.1: Users must authenticate with MFA before accessing system S-{i:03d}. "
    f"Sessions expire after {10 + i} minutes of inactivity. Rule {i}.2: Logs are retained for {90 + i} days and reviewed weekly by the security team. "
    f"Exceptions require approval from the CISO and are valid for at most {i} days." for i in range(1, 26)))

# ================= 나중에 올려 같은 이름·중복을 점검할 파일 =================
write("_나중에 올리기/보고서.docx", docx(["보고서 (2차 수정본)", "고객 만족도 조사 결과 최종본입니다.", "응답자 318명, 만족도 평균 3.9점.",
      "개선 의견: 앱 로그인 단계를 2단계로 줄이기로 결정."]))
write("_나중에 올리기/오사카 여행 일정표 복사본.md", open(path("생활", "오사카 여행 일정표.md"), "rb").read())
write("_나중에 올리기/폴더째/학교 공지 모음/졸업요건 안내.md", "# 졸업요건 안내\n\n- 총 130학점 이상, 전공 66학점 이상\n- 졸업작품 발표: 2027년 11월\n- 영어 인증: TOEIC 700점 이상\n")
write("_나중에 올리기/폴더째/학교 공지 모음/.DS_Store", b"\x00\x00\x00\x01Bud1 hidden file")
print("만든 파일:", sum(len(f) for _, _, f in os.walk(OUT)))
