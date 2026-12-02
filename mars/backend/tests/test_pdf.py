"""PDF 어댑터: 한글·일본어가 섞인 번역본을 글꼴을 넣은 PDF로 만든다(도커 이미지의 글꼴 필요)."""
import pytest

fpdf = pytest.importorskip("fpdf")
pdfium = pytest.importorskip("pypdfium2")

from mars.adapters.pdf import FpdfWriter, find_fonts  # noqa: E402

if not find_fonts():
    pytest.skip("한글 글꼴이 없는 환경(도커 이미지 밖)", allow_module_level=True)

MD = """# 회의록 번역

결정: 2027년 1월 6일 수원에서 **시범 운영**을 시작한다. 원문 표현 「露天風呂」와 かな도 그대로 둔다.

## 할 일

- 보안 검토: 2026-12-05까지
- 담당자: Kim · Lee

| 항목 | 금액 |
|---|---|
| 숙박 | 45,000엔 |

```
code block 그대로
```
"""


def text_of(data: bytes) -> tuple[int, str]:
    doc = pdfium.PdfDocument(data)
    return len(doc), "\n".join(doc[i].get_textpage().get_text_range() for i in range(len(doc)))


def test_한글과_일본어가_글자로_들어간_PDF():
    data = FpdfWriter().document("Partner review minutes", ["원문: minutes.md (영어)", "번역: Claude · 2026-12-02"], MD)
    assert data.startswith(b"%PDF")
    pages, text = text_of(data)
    assert pages == 1
    for s in ["회의록 번역", "시범 운영", "露天風呂", "かな", "보안 검토", "45,000엔", "원문: minutes.md (영어)"]:
        assert s in text, s
    assert "**" not in text and "|---|" not in text               # 마크다운 기호는 지운다


def test_긴_번역본은_여러_쪽으로_나눈다():
    long_md = "\n\n".join(f"{i}번째 문단입니다. " + "한국어 문장이 길게 이어집니다. " * 20 for i in range(40))
    pages, text = text_of(FpdfWriter().document("긴 자료", [], long_md))
    assert pages >= 3 and "39번째 문단입니다" in text
