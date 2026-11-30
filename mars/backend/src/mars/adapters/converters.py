"""문서 변환기: 원본 → 표준 문서(쪽 → 문단). 형식별로 나누고, 무거운 라이브러리는 필요할 때만 불러온다."""
from __future__ import annotations

import csv
import io
import re
import struct
import zipfile
import zlib
from xml.etree import ElementTree as ET

from mars.application.ports import ConversionError, Representation

MAX_PARAS_PER_PAGE = 80


def _paras(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n|\r\n\s*\r\n", text) if p.strip()]


def _pages_from_markdown(md: str) -> list[list[str]]:
    # MarkItDown은 쪽 구분을 넣지 않는 경우가 많아, 폼피드나 ‘## Slide/Sheet’ 머리를 쪽 경계로 쓴다
    parts = re.split(r"\f|\n(?=<!-- Slide number: \d+ -->)|\n(?=## (?:Sheet|Slide)\b)", md)
    pages = []
    for part in parts:
        ps = _paras(part)
        for i in range(0, len(ps), MAX_PARAS_PER_PAGE):
            pages.append(ps[i:i + MAX_PARAS_PER_PAGE])
    return [p for p in pages if p]


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp949", "utf-16"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


# ---------------- 한글 ----------------
def hwpx_text(data: bytes) -> list[list[str]]:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise ConversionError("corrupt", "한글(hwpx) 파일이 손상됐습니다") from e
    names = sorted(n for n in z.namelist() if re.match(r"Contents/section\d+\.xml$", n))
    if not names:
        if any("encrypt" in n.lower() for n in z.namelist()) or "META-INF/manifest.xml" in z.namelist() and \
                b"encryption" in z.read("META-INF/manifest.xml"):
            raise ConversionError("encrypted", "암호")
        raise ConversionError("corrupt", "본문을 찾지 못했습니다")
    pages = []
    for n in names:
        try:
            root = ET.fromstring(z.read(n))
        except ET.ParseError as e:
            raise ConversionError("encrypted", "암호") from e   # 암호 걸린 hwpx는 본문이 암호화돼 XML이 아니다
        paras = []
        for p in root.iter():
            if p.tag.endswith("}p"):
                t = "".join(x.text or "" for x in p.iter() if x.tag.endswith("}t"))
                if t.strip():
                    paras.append(t.strip())
        if paras:
            pages.append(paras)
    return pages


HWPTAG_PARA_TEXT = 67


def hwp5_text(data: bytes) -> list[list[str]]:
    """HWP 5.0(구형 한글) 본문 읽기: OLE 안 BodyText/SectionN 레코드에서 문단 글자(태그 67)를 꺼낸다."""
    import olefile
    if not olefile.isOleFile(io.BytesIO(data)):
        raise ConversionError("corrupt", "한글(hwp) 파일 형식이 아닙니다")
    ole = olefile.OleFileIO(io.BytesIO(data))
    header = ole.openstream("FileHeader").read()
    flags = struct.unpack("<I", header[36:40])[0]
    if flags & 0x02:
        raise ConversionError("encrypted", "암호")
    compressed = bool(flags & 0x01)
    if flags & 0x04:   # 배포용 문서는 본문이 암호화돼 있다
        raise ConversionError("encrypted", "배포용 문서")
    sections = sorted((e for e in ole.listdir() if len(e) == 2 and e[0] == "BodyText"),
                      key=lambda e: int(re.sub(r"\D", "", e[1]) or 0))
    pages = []
    for sec in sections:
        raw = ole.openstream(sec).read()
        if compressed:
            try:
                raw = zlib.decompress(raw, -15)
            except zlib.error as e:
                raise ConversionError("corrupt", "본문 압축을 풀지 못했습니다") from e
        paras, pos = [], 0
        while pos + 4 <= len(raw):
            h = struct.unpack("<I", raw[pos:pos + 4])[0]
            tag, size = h & 0x3FF, (h >> 20) & 0xFFF
            pos += 4
            if size == 0xFFF:
                size = struct.unpack("<I", raw[pos:pos + 4])[0]
                pos += 4
            body = raw[pos:pos + size]
            pos += size
            if tag == HWPTAG_PARA_TEXT:
                paras.append(_hwp_para(body))
        paras = [p for p in paras if p.strip()]
        if paras:
            pages.append(paras)
    return pages


def _hwp_para(body: bytes) -> str:
    out, i = [], 0
    n = len(body) // 2
    chars = struct.unpack(f"<{n}H", body[:n * 2])
    while i < n:
        c = chars[i]
        if c < 32:
            # 확장 컨트롤(1~23 중 일부)은 8글자 폭을 차지한다
            if c in (1, 2, 3, 11, 12, 14, 15, 16, 17, 18, 21, 22, 23):
                i += 8
                continue
            if c in (10, 13):
                out.append("\n")
            elif c == 9:
                out.append("\t")
                i += 8
                continue
            i += 1
            continue
        out.append(chr(c))
        i += 1
    return "".join(out).strip()


# ---------------- 변환기 ----------------
class Converter:
    """형식별 변환. pdf·docx·xlsx·pptx는 MarkItDown, hwp·hwpx는 직접 읽는다."""

    def __init__(self, fetch_url: bool = True) -> None:
        self._mid = None
        self._fetch = fetch_url

    def convert(self, data: bytes, fmt: str, name: str) -> Representation:
        if fmt in ("md", "txt", "note"):
            return Representation([_paras(_decode(data)) or ["(빈 파일)"]])
        if fmt == "csv":
            rows = list(csv.reader(io.StringIO(_decode(data))))
            return Representation([[" | ".join(r) for r in rows[:2000] if any(c.strip() for c in r)] or ["(빈 표)"]])
        if fmt == "hwp":
            pages = hwpx_text(data) if data[:2] == b"PK" else hwp5_text(data)
            if not pages:
                raise ConversionError("corrupt", "본문이 비어 있습니다")
            return Representation(pages)
        if fmt == "jpg":
            return Representation([], images=[data])
        if fmt == "url":
            return self._url(data.decode(errors="replace"))
        if fmt == "yt":
            url = data.decode(errors="replace")
            return Representation([[url, "유튜브 링크를 저장했습니다. 자막 가져오기는 2단계에서 지원합니다."]])
        if fmt in ("pdf", "docx", "xlsx", "pptx"):
            return self._office(data, fmt, name)
        raise ConversionError("unsupported", "아직 읽을 수 없는 형식")

    def _office(self, data: bytes, fmt: str, name: str) -> Representation:
        if fmt == "pdf":
            if b"/Encrypt" in data[:4096] or b"/Encrypt" in data[-4096:]:
                raise ConversionError("encrypted", "암호")
            if not data.startswith(b"%PDF"):
                raise ConversionError("corrupt", "PDF 형식이 아닙니다")
        elif data[:2] != b"PK":
            if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
                raise ConversionError("encrypted", "암호")   # 암호 걸린 OOXML은 OLE 컨테이너다
            raise ConversionError("corrupt", "파일이 손상됐습니다")
        try:
            if self._mid is None:
                from markitdown import MarkItDown
                self._mid = MarkItDown()
            res = self._mid.convert_stream(io.BytesIO(data), file_extension="." + fmt)
            md = res.text_content or ""
        except ConversionError:
            raise
        except Exception as e:
            raise ConversionError("corrupt", f"읽기 실패: {type(e).__name__}") from e
        pages = _pages_from_markdown(md)
        images: list[bytes] = []
        if fmt == "pdf" and sum(len(p) for page in pages for p in page) < 40:
            images = _pdf_page_images(data)    # 글자가 거의 없으면 스캔본: AI가 페이지 이미지를 읽는다
        return Representation(pages, images=images)

    def _url(self, url: str) -> Representation:
        if not self._fetch:
            return Representation([[url]])
        try:
            import trafilatura
            html = trafilatura.fetch_url(url)
            text = trafilatura.extract(html or "", include_comments=False) or ""
            meta = trafilatura.extract_metadata(html or "") if html else None
            title = (meta.title if meta and meta.title else "") or ""
        except Exception as e:
            raise ConversionError("temporary", f"페이지를 가져오지 못했습니다: {type(e).__name__}") from e
        if not text:
            raise ConversionError("temporary", "페이지 본문을 가져오지 못했습니다")
        return Representation([[url] + _paras(text)[:MAX_PARAS_PER_PAGE]], title_hint=title)


def _pdf_page_images(data: bytes, max_pages: int = 5) -> list[bytes]:
    try:
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(data)
        out = []
        for i in range(min(len(pdf), max_pages)):
            img = pdf[i].render(scale=1.5).to_pil()
            buf = io.BytesIO()
            img.convert("RGB").save(buf, format="JPEG", quality=80)
            out.append(buf.getvalue())
        return out
    except Exception:
        return []
