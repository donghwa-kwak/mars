"""업무 규칙: 파일 형식, 민감한 이름, 같은 이름, 내려받기 이름, 메모 본문."""
from __future__ import annotations

import re

from .model import Item

_EXT_FMT = {
    "pdf": "pdf", "docx": "docx", "doc": "docx", "xlsx": "xlsx", "xls": "xlsx", "csv": "csv", "pptx": "pptx",
    "ppt": "pptx", "hwp": "hwp", "hwpx": "hwp", "jpg": "jpg", "jpeg": "jpg", "png": "jpg", "webp": "jpg",
    "heic": "jpg", "gif": "jpg", "txt": "txt", "md": "md", "markdown": "md", "zip": "zip", "mp3": "audio",
    "m4a": "audio", "mp4": "audio", "wav": "audio",
}
_FMT_EXT = {"pdf": "pdf", "docx": "docx", "xlsx": "xlsx", "csv": "csv", "pptx": "pptx", "hwp": "hwp", "jpg": "jpg",
            "md": "md", "txt": "txt", "note": "md", "zip": "zip", "audio": "m4a", "url": "html", "yt": "html",
            "file": "bin"}

SENSITIVE_NAME = re.compile(r"주민|신분증|여권|통장|카드번호|등본")
MAX_TITLE = 60


def fmt_of(name: str, mime: str = "") -> str:
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext in _EXT_FMT:
        return _EXT_FMT[ext]
    if mime.startswith("image/"):
        return "jpg"
    if mime == "text/markdown":
        return "md"
    if mime == "text/plain":
        return "txt"
    return "file"


def title_of_filename(name: str) -> str:
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    stem = base.rsplit(".", 1)[0] if "." in base else base
    return (stem.strip() or "이름 없는 파일")[:MAX_TITLE]


def is_hidden_path(path: str) -> bool:
    """폴더 올리기에서 숨김 파일(.으로 시작하는 이름이나 폴더)은 뺀다."""
    return any(part.startswith(".") for part in path.replace("\\", "/").split("/") if part)


def is_sensitive_name(name: str) -> bool:
    return bool(SENSITIVE_NAME.search(name))


def is_same_name_candidate(new_name: str, new_sha: str, existing: Item) -> bool:
    """이름은 같고 내용이 다르면 묻는다(FR-ING-12). 내용까지 같으면 중복이다."""
    return (not existing.deleted and existing.superseded_by is None and existing.original_name != ""
            and existing.original_name.lower() == new_name.lower() and existing.sha256 != new_sha)


def separate_title(title: str, taken: set[str]) -> str:
    """별개 자료로 저장할 때 제목 뒤에 (2), (3)…"""
    n = 2
    while f"{title} ({n})" in taken:
        n += 1
    return f"{title} ({n})"


_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def download_name(item: Item) -> str:
    """원본을 내려받을 때의 파일 이름. 경로 문자를 지운다."""
    raw = item.original_name
    if raw and re.search(r"\.[A-Za-z0-9]{1,6}$", raw) and not re.match(r"^https?:", raw, re.I):
        name = raw.replace("\\", "/").rsplit("/", 1)[-1]
    else:
        name = f"{item.title}.{_FMT_EXT.get(item.fmt, 'bin')}"
    name = _BAD.sub("_", name).strip(" .") or "file.bin"
    return name[:150]


def unique_names(names: list[str]) -> list[str]:
    """ZIP 안에서 같은 이름이 겹치면 (2), (3)을 붙인다(대소문자 무시)."""
    seen: dict[str, int] = {}
    out = []
    for n in names:
        k = n.lower()
        seen[k] = seen.get(k, 0) + 1
        if seen[k] == 1:
            out.append(n)
        else:
            m = re.match(r"^(.*?)(\.[^.]+)?$", n)
            base, ext = (m.group(1), m.group(2) or "") if m else (n, "")
            out.append(f"{base} ({seen[k]}){ext}")
    return out


# ---- 메모 본문 ----
def pages_from_text(text: str) -> list[list[str]]:
    paras = [p.strip() for p in re.split(r"\n{2,}", text or "") if p.strip()]
    return [paras or ["(빈 메모)"]]


def title_from_text(text: str, fallback: str = "새 메모") -> str:
    m = re.search(r"^\s*#{1,3}\s+(.+)$", text or "", re.M)
    if m:
        return m.group(1).strip()[:MAX_TITLE]
    first = (text or "").strip().split("\n")[0] if (text or "").strip() else ""
    first = re.sub(r"^[#>\-*\s]+|\[[ xX]\]\s*", "", first).strip()
    return (first or fallback)[:40]


def plain_of(text: str) -> str:
    t = re.sub(r"^\s*#{1,3}\s+.*$", "", text or "", count=1, flags=re.M)
    t = re.sub(r"^\s*>\s?", "", t, flags=re.M)
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)
    t = re.sub(r"[#*`]|\[[ xX]\]", "", t)
    t = re.sub(r"^\s*-\s+", "", t, flags=re.M)
    return re.sub(r"\s+", " ", t).strip()


def body_of(item: Item) -> str:
    if item.is_text and item.text:
        return item.text
    return "\n".join(p for page in item.pages for p in page if p != "TABLE")
