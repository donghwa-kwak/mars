"""자료의 언어 알아보기(AI 없이 글자 종류로). 한글이 글자의 20% 이상이면 한국어로 본다
(영어 용어가 많은 한국어 강의 자료도 한국어로 판단되게)."""
from __future__ import annotations

import re

LANG_LABEL = {"ko": "한국어", "en": "영어", "ja": "일본어", "zh": "중국어", "other": "외국어"}

_HANGUL = re.compile(r"[가-힣]")
_KANA = re.compile(r"[぀-ヿ]")
_HAN = re.compile(r"[一-鿿]")
_LATIN = re.compile(r"[A-Za-z]")


def lang_of(text: str, sample: int = 20000) -> str:
    t = (text or "")[:sample]
    hangul, kana, han, latin = (len(r.findall(t)) for r in (_HANGUL, _KANA, _HAN, _LATIN))
    letters = hangul + kana + han + latin
    if letters < 10:
        return ""            # 글자가 거의 없음(사진·숫자뿐인 표 등)
    if hangul / letters >= 0.2:
        return "ko"
    if kana / letters >= 0.05:
        return "ja"
    if han / letters >= 0.3:
        return "zh"
    if latin / letters >= 0.6:
        return "en"
    return "other"


def is_foreign(lang: str) -> bool:
    return lang not in ("", "ko")
