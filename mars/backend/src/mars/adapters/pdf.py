"""번역본 PDF 만들기(fpdf2). 글꼴을 PDF 안에 넣어 어느 PC에서 열어도 한글이 깨지지 않게 한다.
- 본문: 나눔고딕(한글·영문), 모자라는 글자는 IPA고딕(일본어 가나·한자) → DejaVu Sans(기호) 순으로 대신 쓴다.
- 마크다운은 화면 번역 탭처럼 제목·목록·문단·표·코드 정도만 나눠 그리고, 굵게·링크 같은 기호는 지운다."""
from __future__ import annotations

import os
import re

FONT_CANDIDATES = {
    "regular": ["/usr/share/fonts/truetype/nanum/NanumGothic.ttf"],
    "bold": ["/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf"],
    "ja": ["/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf", "/usr/share/fonts/truetype/fonts-japanese-gothic.ttf"],
    "symbols": ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"],
}
NAVY, GRAY, TEXT = (32, 79, 110), (107, 114, 128), (31, 41, 55)


def find_fonts() -> dict[str, str] | None:
    """필요한 글꼴 파일 경로. PDF_FONT_DIR가 있으면 그 폴더의 같은 이름 파일을 먼저 찾는다. 하나라도 없으면 None."""
    extra = os.environ.get("PDF_FONT_DIR", "").strip()
    found = {}
    for key, paths in FONT_CANDIDATES.items():
        cands = ([os.path.join(extra, os.path.basename(p)) for p in paths] if extra else []) + paths
        hit = next((p for p in cands if os.path.exists(p)), None)
        if not hit:
            return None
        found[key] = hit
    return found


def _inline(s: str) -> str:
    """굵게·기울임·코드·링크 표시를 지우고 글만 남긴다."""
    s = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", s)
    s = re.sub(r"(\*\*|__)(.+?)\1", r"\2", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?!\w)", r"\1", s)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = s.replace("<br>", " ").replace("<br/>", " ")
    return s.strip()


def blocks(markdown: str) -> list[tuple[str, str]]:
    """마크다운을 (종류, 글) 목록으로: h1·h2·h3, li(목록), tr(표 한 줄), code, p(문단), gap."""
    out: list[tuple[str, str]] = []
    para: list[str] = []
    in_code = False

    def flush():
        if para:
            out.append(("p", _inline(" ".join(para))))
            para.clear()

    for raw in markdown.replace("\r\n", "\n").split("\n"):
        line = raw.rstrip()
        if line.strip().startswith("```"):
            flush()
            in_code = not in_code
            continue
        if in_code:
            out.append(("code", line))
            continue
        s = line.strip()
        if not s:
            flush()
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", s)
        if m:
            flush()
            out.append((f"h{min(len(m.group(1)), 3)}", _inline(m.group(2))))
            continue
        if re.match(r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?$", s):    # 표 구분선
            continue
        if s.startswith("|") and s.endswith("|") and s.count("|") >= 2:
            flush()
            cells = [_inline(c) for c in s.strip("|").split("|")]
            out.append(("tr", "   ·   ".join(c for c in cells if c)))
            continue
        m = re.match(r"^([-*+]|\d+[.)])\s+(.*)$", s)
        if m:
            flush()
            mark = "•" if m.group(1) in "-*+" else m.group(1)
            out.append(("li", f"{mark} {_inline(m.group(2))}"))
            continue
        if re.match(r"^(-{3,}|\*{3,}|_{3,})$", s):
            flush()
            out.append(("gap", ""))
            continue
        para.append(s.lstrip("> ").strip())
    flush()
    return out


class FpdfWriter:
    def document(self, title: str, meta: list[str], markdown: str) -> bytes:
        from fpdf import FPDF

        fonts = find_fonts()
        if not fonts:
            raise RuntimeError("PDF용 한글 글꼴이 없습니다(도커 이미지를 다시 빌드하세요).")

        class Doc(FPDF):
            def footer(self):
                self.set_y(-12)
                self.set_font("body", size=8)
                self.set_text_color(*GRAY)
                self.cell(0, 6, f"MARS · 한국어 번역본 · {self.page_no()} / {{nb}}", align="C")

        pdf = Doc(format="A4")
        pdf.add_font("body", "", fonts["regular"])
        pdf.add_font("body", "B", fonts["bold"])
        pdf.add_font("ja", "", fonts["ja"])
        pdf.add_font("sym", "", fonts["symbols"])
        pdf.set_fallback_fonts(["ja", "sym"], exact_match=False)
        pdf.set_margins(20, 18, 20)
        pdf.set_auto_page_break(True, margin=18)
        pdf.set_title(title)
        pdf.set_creator("MARS")
        pdf.add_page()
        w = pdf.epw

        pdf.set_font("body", "B", 17)
        pdf.set_text_color(*NAVY)
        pdf.multi_cell(w, 9, title, align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1.5)
        pdf.set_font("body", size=9)
        pdf.set_text_color(*GRAY)
        for line in meta:
            pdf.multi_cell(w, 5, line, align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)
        pdf.set_draw_color(201, 214, 226)
        pdf.line(pdf.l_margin, pdf.get_y(), pdf.l_margin + w, pdf.get_y())
        pdf.ln(4)

        sizes = {"h1": 14, "h2": 12.5, "h3": 11.5}
        for kind, text in blocks(markdown):
            if kind in sizes:
                pdf.ln(2.5)
                pdf.set_font("body", "B", sizes[kind])
                pdf.set_text_color(*NAVY)
                pdf.multi_cell(w, sizes[kind] * 0.55, text, align="L", new_x="LMARGIN", new_y="NEXT")
                pdf.ln(1.2)
            elif kind == "li":
                pdf.set_font("body", size=10.5)
                pdf.set_text_color(*TEXT)
                pdf.set_x(pdf.l_margin + 4)
                pdf.multi_cell(w - 4, 6, text, align="L", new_x="LMARGIN", new_y="NEXT")
                pdf.ln(0.6)
            elif kind == "tr":
                pdf.set_font("body", size=9.5)
                pdf.set_text_color(*TEXT)
                pdf.set_fill_color(234, 241, 247)
                pdf.multi_cell(w, 5.6, text, fill=True, align="L", new_x="LMARGIN", new_y="NEXT")
                pdf.ln(0.4)
            elif kind == "code":
                pdf.set_font("body", size=9)
                pdf.set_text_color(*TEXT)
                pdf.set_fill_color(243, 244, 246)
                pdf.multi_cell(w, 5, text or " ", fill=True, align="L", new_x="LMARGIN", new_y="NEXT")
            elif kind == "gap":
                pdf.ln(3)
            else:
                pdf.set_font("body", size=10.5)
                pdf.set_text_color(*TEXT)
                pdf.multi_cell(w, 6.2, text, align="L", new_x="LMARGIN", new_y="NEXT")
                pdf.ln(2.2)
        return bytes(pdf.output())
