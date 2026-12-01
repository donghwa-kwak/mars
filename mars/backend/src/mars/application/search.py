"""검색(키워드 + 의미, RRF), 연관성이 높은 자료, 자료 상세의 관련 자료, AI 답변(11장)."""
from __future__ import annotations

import math
import re
import time
from dataclasses import dataclass, field

from mars.domain.model import Item
from mars.domain.query import ParsedQuery, expand, parse_query
from mars.domain import policies as P

from .context import Ports
from .ports import AiCall, AiLimitReached, AiUnavailable

RRF_K = 60
SEMANTIC_MIN = 0.5           # 의미 검색만으로 찾을 때의 최소 유사도(bge-m3 기준)
MIN_SIM = 0.2                # 연관 자료로 보여 줄 최소 유사도(연관도 45%)
# 의미 유사도 기준(bge-m3, 자료의 ‘제목·태그·요약’ 조각끼리). 실제 자료 39개로 맞춤(2026-12-01):
# 같은 주제 짝은 중앙 0.65·최소 0.51, 관계없는 짝은 중앙 0.38
VEC_FLOOR = 0.40             # 이보다 낮으면 뜻이 비슷하지 않다고 본다
VEC_STRONG = 0.55            # 겹치는 단어가 없어도 이 정도면 ‘뜻이 비슷함’으로 추천
SINGLETON_WEIGHT = 0.3       # 한 자료에만 있는 단어의 무게(유사도에 보탬은 없고 긴 문서를 묽게 하므로 낮춘다)
DAY = 86_400_000
LOC_WORD = {"pdf": "쪽", "docx": "쪽", "hwp": "쪽", "pptx": "슬라이드", "xlsx": "시트", "csv": "시트", "jpg": "이미지",
            "url": "본문", "yt": "구간", "note": "문단", "md": "문단", "txt": "문단"}


@dataclass
class Filters:
    domains: list[str] = field(default_factory=list)
    doc_type: str = ""
    fmt: str = ""
    period_days: int = 0


@dataclass
class Result:
    item: Item
    score: float
    sem: bool
    terms: list[str]
    snippet: str
    loc: str


def _passes(it: Item, pq: ParsedQuery, f: Filters, now: int) -> bool:
    if not it.searchable:
        return False
    if pq.period:
        a = pq.period.start <= it.saved_at < pq.period.end
        b = it.doc_date is not None and pq.period.start <= it.doc_date < pq.period.end
        if not (a or b):
            return False
    if pq.formats and it.fmt not in pq.formats:
        return False
    if pq.domain and it.domain != pq.domain:
        return False
    if f.domains and it.domain not in f.domains:
        return False
    if f.doc_type and it.doc_type != f.doc_type:
        return False
    if f.fmt and it.fmt != f.fmt:
        return False
    if f.period_days and now - it.saved_at > f.period_days * DAY:
        return False
    return True


def best_snippet(it: Item, terms: list[str]) -> tuple[str, str]:
    best, best_score, best_page = None, -1.0, 0
    low_terms = [t.lower() for t in terms]
    pages = list(it.pages)
    if it.translation:   # 번역본에서 맞으면 번역 문단을 보여 준다
        pages.append([p.strip() for p in it.translation.split("\n\n") if p.strip()])
    for pi, page in enumerate(pages):
        for j, para in enumerate(page):
            if para == "TABLE":
                continue
            s = sum(1 for t in low_terms if t in para.lower()) - (0.5 if j == 0 else 0)
            if s > best_score:
                best, best_score, best_page = para, s, pi
    text = best or it.summary_long or it.summary_short or it.title
    if len(text) > 220:
        pos = min((text.lower().find(t) for t in low_terms if t in text.lower()), default=0)
        start = max(0, pos - 60)
        text = ("…" if start else "") + text[start:start + 200] + "…"
    w = LOC_WORD.get(it.fmt, "쪽")
    if it.translation and best_page == len(pages) - 1 and best_page >= len(it.pages):
        return text, "번역본"
    loc = f"{best_page + 1}{w}" if w in ("쪽", "슬라이드") else (f"시트 {best_page + 1}" if w == "시트" else w)
    return text, loc


class SearchItems:
    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self, q: str, f: Filters | None = None, limit: int = 60) -> tuple[ParsedQuery, list[Result]]:
        f = f or Filters()
        now = self.p.clock.now()
        pq = parse_query(q, now, self.p.tokenizer.nouns)
        items = {it.id: it for it in self.p.items.all() if _passes(it, pq, f, now)}
        if not pq.terms:
            ordered = sorted(items.values(), key=lambda i: -i.saved_at)[:limit]
            return pq, [Result(i, 1.0, False, [], *best_snippet(i, [])) for i in ordered]

        scores: dict[str, float] = {}
        lexical: set[str] = set()
        # 1) 키워드(형태소) 검색
        for rank, item_id in enumerate(self._rank_items(self.p.index.keyword(pq.terms, 200))):
            if item_id in items:
                scores[item_id] = scores.get(item_id, 0) + 1 / (RRF_K + rank)
                lexical.add(item_id)
        # 2) 비슷한 말(사전) 확장
        syn = [s for t in pq.terms for s in expand(t)]
        if syn:
            for rank, item_id in enumerate(self._rank_items(self.p.index.keyword(syn, 200))):
                if item_id in items:
                    scores[item_id] = scores.get(item_id, 0) + 0.5 / (RRF_K + rank)
        # 3) 의미 검색(임베딩)
        semantic: set[str] = set()
        if getattr(self.p.embedder, "meaningful", False):
            try:
                vec = self.p.embedder.embed([q])[0]
                hits = [h for h in self.p.index.semantic(vec, 100) if h.score >= SEMANTIC_MIN]
            except Exception:      # 의미 모델이 잠시 없어도 키워드 검색은 계속
                hits = []
            for rank, item_id in enumerate(self._rank_items(hits)):
                if item_id in items:
                    scores[item_id] = scores.get(item_id, 0) + 1 / (RRF_K + rank)
                    semantic.add(item_id)

        # 띄어 쓴 말이 여럿이면 절반 이상이 들어 있어야 한다(‘서비스’ 같은 흔한 말 하나만 맞는 자료는 뺀다)
        need = math.ceil(len(pq.groups) / 2) if len(pq.groups) >= 2 else 1
        out = []
        for item_id, sc in sorted(scores.items(), key=lambda kv: (-kv[1], -items[kv[0]].saved_at)):
            it = items[item_id]
            hay = (it.title + " " + " ".join(it.tags) + " " + it.summary_long + " " + P.body_of(it) + " "
                   + it.translation).lower()
            covered = sum(1 for g in pq.groups if any(t.lower() in hay for t in g))
            if covered < need and item_id not in semantic:
                continue
            matched = [t for t in pq.terms if t.lower() in hay] or [s for s in syn if s.lower() in hay]
            # 제목에 검색어가 들어 있으면 위로. 띄어 쓴 말 중 제목에 든 비율만큼(‘네트워크 접근통제’ 검색에서
            # 제목에 둘 다 있는 ‘제5장 네트워크 접근통제’가 ‘네트워크’만 있는 ‘제7장 무선네트워크 보안’보다 앞서게)
            if it.title and pq.groups:
                low = it.title.lower()
                in_title = sum(1 for g in pq.groups if any(t.lower() in low for t in g))
                sc += 0.03 * in_title / len(pq.groups)
            text, loc = best_snippet(it, matched or pq.terms)
            out.append(Result(it, sc, item_id not in lexical, matched, text, loc))
        out.sort(key=lambda r: (-r.score, -r.item.saved_at))
        return pq, out[:limit]

    @staticmethod
    def _rank_items(hits) -> list[str]:
        seen: list[str] = []
        for h in sorted(hits, key=lambda h: -h.score):
            if h.item_id not in seen:
                seen.append(h.item_id)
        return seen


# ---------------- 연관성이 높은 자료 ----------------
EN_STOP = set("the a an to of and or in on at by for from with as is are was were be been being this that these those it "
              "its into than then their our your we you they he she his her not no can will may must only also more most "
              "other such per via which who whom what when where how all any each both after before over under between "
              "about above below up down out off again further once here there".split())
FORM_WORDS = {"기사", "리스트", "목록", "보고서", "회의록", "계약서", "영수증", "청구서", "확인서", "안내문", "정리", "메모",
              "자료", "파일", "사진", "캡처", "글자", "이미지", "AI", "기준일", "항목별", "만들기", "신청", "방법", "소개", "조사",
              "설명", "요약", "게재일", "일시", "참석", "내용", "결과", "기간", "대상", "금액", "합계"}
DATE_UNIT = re.compile(r"^\d+(월|일|년|주차|장|시|분|만|억|원|개|명|번|차|박|쪽)$")


@dataclass
class Rec:
    item: Item
    pct: int
    words: list[str]
    in_title: bool
    anchor: Item
    from_opened: bool
    line: str
    in_results: bool = False
    semantic: bool = False      # 겹치는 단어보다 뜻(의미 모델)으로 이어진 자료


class _Corpus:
    """자료마다 단어 가중치(TF-IDF) 벡터. 제목 ×3, AI가 붙인 태그·요약 ×2, 본문 ×1.
    한 자료에만 있는 단어는 유사도에 보탬이 안 되면서 긴 문서의 점수만 묽게 만들므로 무게를 낮춘다."""

    def __init__(self, p: Ports, items: list[Item]):
        self.p = p
        self.items = items
        self.tokens: dict[str, list[str]] = {}
        self.title_tokens: dict[str, list[str]] = {}
        self.ai_tokens: dict[str, list[str]] = {}
        df: dict[str, int] = {}
        type_tf: dict[str, dict[str, int]] = {}
        in_title: set[str] = set()
        for it in items:
            toks = self._usable_words(p.index.item_tokens(it.id) or p.tokenizer.nouns(it.title + " " + P.body_of(it)))
            tt = self._usable_words(p.tokenizer.nouns(it.title))
            at = self._usable_words(p.tokenizer.nouns(" ".join(it.tags) + " " + it.summary_long))
            self.tokens[it.id], self.title_tokens[it.id], self.ai_tokens[it.id] = toks, tt, at
            for w in set(toks) | set(tt) | set(at):
                df[w] = df.get(w, 0) + 1
                d = type_tf.setdefault(it.doc_type, {})
                d[w] = d.get(w, 0) + 1
            in_title.update(tt)
        self.df, self.type_tf, self.in_title, self.n = df, type_tf, in_title, max(1, len(items))
        # 너무 흔한 단어의 기준: 자료가 적으면 60%, 많으면 10% 넘게 나오는 단어
        self.max_df = self.common_limit(self.n)
        self._vec: dict[str, dict[str, float]] = {}

    @staticmethod
    def common_limit(n: int) -> float:
        """이보다 많은 자료에 나오는 단어는 ‘너무 흔함’. 자료가 적으면 60%, 많으면 25%(최소 6개).
        (10%로 하면 보안 강의 묶음의 ‘보안·인증’처럼 주제어가 빠져 같은 강의끼리 놓쳤다.)"""
        return max(2.0, min(n * 0.6, max(6.0, n * 0.25)))

    @staticmethod
    def _usable_words(words: list[str]) -> list[str]:
        # 영어 기능어(the·to·on…)와 소문자 두 글자 말은 빼고, DB·AP 같은 대문자 약어는 남긴다
        return [w for w in words if len(w) >= 2 and w not in FORM_WORDS and not DATE_UNIT.match(w)
                and not re.fullmatch(r"[\d,.%]+", w) and w.lower() not in EN_STOP
                and not (w.isascii() and w.islower() and len(w) < 3)]

    def usable(self, w: str, it: Item) -> bool:
        n = self.df.get(w, 0)
        same_type = self.type_tf.get(it.doc_type, {}).get(w, 0)
        # 한 자료에만 있는 단어, 너무 흔한 단어, 같은 종류 문서마다 나오는 양식 단어는 뺀다
        return 1 <= n <= self.max_df and not (same_type >= 3 and w not in self.in_title)

    def vec(self, it: Item) -> dict[str, float]:
        if it.id in self._vec:
            return self._vec[it.id]
        tf: dict[str, float] = {}
        for w in self.title_tokens.get(it.id, []):
            tf[w] = tf.get(w, 0) + 2
        for w in self.ai_tokens.get(it.id, []):
            tf[w] = tf.get(w, 0) + 1
        for w in self.tokens.get(it.id, []):
            tf[w] = tf.get(w, 0) + 1
        v = {w: (1 + math.log(c)) * math.log((self.n + 1) / self.df.get(w, 1)) * (SINGLETON_WEIGHT if self.df.get(w, 0) < 2 else 1.0)
             for w, c in tf.items() if self.usable(w, it)}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        v = {w: x / norm for w, x in v.items()}
        self._vec[it.id] = v
        return v


def _concepts(words) -> list[list[str]]:
    """서로 포함되는 말(수강신청·수강·신청, 한강로·한강)을 한 개념으로 묶는다. 긴 말이 대표."""
    groups: list[list[str]] = []
    for w in sorted(words, key=len, reverse=True):
        for g in groups:
            if any(w in x or x in w for x in g):
                g.append(w)
                break
        else:
            groups.append([w])
    return groups


def _cos(a: dict[str, float], b: dict[str, float]) -> float:
    """코사인 유사도. 형태소 분석기가 복합어와 그 부분을 함께 내므로 한 개념은 한 번만 센다
    (‘수강신청’ 한 단어가 수강신청·수강·신청 세 번으로 세어져 관계없는 자료가 이어졌다)."""
    if len(a) > len(b):
        a, b = b, a
    shared = [w for w in a if w in b]
    return sum(max(a[w] * b[w] for w in g) for g in _concepts(shared))


def _evidence(cv: dict[str, float], av: dict[str, float], n: int = 3) -> list[str]:
    """근거 단어: 겹치는 개념을 기여가 큰 순서로, 개념마다 대표 말 하나."""
    groups = _concepts([w for w in cv if w in av])
    ranked = sorted(groups, key=lambda g: -max(cv[w] * av[w] for w in g))
    return [max(g, key=lambda w: (cv[w] * av[w], len(w))) for g in ranked[:n]]


def _vcos(a: list[float] | None, b: list[float] | None) -> float:
    if not a or not b:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


class Recommend:
    """검색한 자료(와 방금 열어본 자료)와 제목·본문이 비슷한 자료를 연관도 순으로(FR-SRC-11~16)."""

    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self, key: str, result_ids: list[str], opened_ids: list[str], scores: list[float] | None = None,
                limit: int = 4, exclude: set[str] | None = None) -> list[Rec]:
        items = [i for i in self.p.items.all() if i.searchable]
        by_id = {i.id: i for i in items}
        corpus = _Corpus(self.p, items)
        # 기준 자료: 방금 열어본 자료가 있으면 그것(최근 3개), 없으면 검색 1위.
        # 기준이 아닌 검색 결과는 그대로 후보로 남겨, 기준 자료와 내용이 비슷한 순서로 다시 보여 준다.
        anchors: list[tuple[Item, float, bool]] = [(by_id[i], 1.0, True) for i in opened_ids[:3] if i in by_id]
        if not anchors:
            first = next((rid for rid in result_ids if rid in by_id), None)
            if first:
                anchors.append((by_id[first], 1.0, False))
        if not anchors:
            return []
        intent: dict[str, float] = {}
        for it, w, _ in anchors:
            for t, x in corpus.vec(it).items():
                intent[t] = intent.get(t, 0) + x * w
        n2 = math.sqrt(sum(x * x for x in intent.values())) or 1.0
        intent = {t: x / n2 for t, x in intent.items()}
        meaningful = getattr(self.p.embedder, "meaningful", False)
        anchor_vecs = {it.id: self.p.index.item_vector(it.id) for it, _, _ in anchors} if meaningful else {}
        # 기준 자료만 빼고, 검색 결과에 이미 있는 자료도 비슷하면 추천한다(자료가 적으면 관련 자료가 모두 결과에 있으므로)
        skip = {a[0].id for a in anchors} | (exclude or set()) | self.p.feedback.dismissed(key)
        in_results = set(result_ids)
        out = []
        for c in items:
            if c.id in skip:
                continue
            cv = corpus.vec(c)
            sim = _cos(cv, intent)
            best_v = 0.0
            if meaningful:
                v = self.p.index.item_vector(c.id)
                best_v = max((_vcos(v, av) for av in anchor_vecs.values()), default=0)
                sim = 0.6 * sim + 0.4 * max(0.0, (best_v - VEC_FLOOR) / (1 - VEC_FLOOR))
            strong_meaning = meaningful and best_v >= VEC_STRONG
            if sim < MIN_SIM and not strong_meaning:
                continue
            best = max(((_cos(cv, corpus.vec(a[0])), a) for a in anchors), key=lambda x: x[0])
            anchor = best[1]
            av = corpus.vec(anchor[0])
            words = _evidence(cv, av)
            # 근거: 서로 다른 개념 2개 이상이 겹치거나, 의미 모델이 뜻이 아주 비슷하다고 볼 때
            # (언어가 다르거나 같은 뜻을 다른 말로 쓴 자료: 영어 회의록 ↔ 한국어 회의록, 장학금 ↔ 졸업요건)
            semantic = len(words) < 2 or sim < MIN_SIM
            if semantic and not strong_meaning:
                continue
            if semantic:   # 뜻으로만 이어진 자료의 점수: 기준(VEC_STRONG)이면 연관도 45%, 완전히 같으면 71%
                sim = max(sim, MIN_SIM + 0.3 * (best_v - VEC_STRONG) / (1 - VEC_STRONG))
            out.append((sim, c, anchor, words, semantic))
        out.sort(key=lambda x: -x[0])
        recs = []
        for sim, c, anchor, words, semantic in out[:limit]:
            body = P.body_of(c)
            line = ""
            for para in re.split(r"\n+", body):
                if any(w in para for w in words):
                    line = re.sub(r"^[#>\-*\s]+|\[[ xX]\]\s*", "", para)
                    break
            if len(line) > 70:
                line = line[:68] + "…"
            recs.append(Rec(c, min(99, round(math.sqrt(sim) * 100)), words, any(w in c.title for w in words),
                            anchor[0], anchor[2], line, c.id in in_results, semantic))
        return recs


class RelatedOf:
    """자료 상세의 관련 자료 5개: 같은 버전 묶음 + 내용이 비슷한 자료."""

    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self, item_id: str) -> list[tuple[Item, str]]:
        it = self.p.items.get(item_id)
        if not it:
            return []
        out: list[tuple[Item, str]] = []
        if it.version_group_id:
            for x in self.p.items.all():
                if x.id != it.id and x.version_group_id == it.version_group_id and not x.deleted:
                    out.append((x, "같은 문서의 다른 버전"))
        for r in Recommend(self.p).execute(f"item:{item_id}", [], [item_id], limit=5,
                                           exclude={x.id for x, _ in out}):
            out.append((r.item, ("뜻이 비슷한 내용" + (" · " + ", ".join(r.words) if r.words else "")) if r.semantic
                             else "비슷한 내용: " + ", ".join(r.words)))
        return out[:5]


class DismissRecommendation:
    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self, key: str, item_id: str, undo: bool = False) -> None:
        (self.p.feedback.undismiss if undo else self.p.feedback.dismiss)(key, item_id)


@dataclass
class Answer:
    sentences: list[tuple[str, int]]   # (문장, 출처 번호 1부터)
    sources: list[tuple[Item, str]]    # (자료, 위치)
    by_ai: bool
    note: str = ""


class AnswerQuestion:
    """저장된 자료만 근거로 답한다. AI를 못 쓰면 근거 문장을 그대로 보여준다."""

    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self, q: str, results: list[Result]) -> Answer:
        top = results[:5]
        if not top:
            return Answer([], [], False, "저장된 자료에서 찾지 못했습니다. 근거 없이 추측하지 않습니다.")
        sources = [(r.item, r.loc) for r in top]
        s = self.p.settings.load()
        now = self.p.clock.now()
        if not (s.ai_paused_until and now < s.ai_paused_until):
            ctx = [(r.item.title, f"{r.snippet}\n{r.item.summary_long}") for r in top]
            started = time.monotonic()
            try:
                text = self.p.ai.answer(q, ctx, s.model_answer)
                self.p.ai_log.add(AiCall(now, "answer", s.model_answer, int((time.monotonic() - started) * 1000), True))
                sentences = _parse_cited(text, len(top))
                if sentences:
                    return Answer(sentences, sources, True)
            except AiLimitReached as e:
                s.ai_paused_until, s.last_limit_at = e.resume_at or now + 30 * 60_000, now
                self.p.settings.save(s)
                self.p.events.publish("ai.paused", {"until": s.ai_paused_until})
            except AiUnavailable:
                pass
        return Answer([(r.snippet, i + 1) for i, r in enumerate(top[:3])], sources[:3], False,
                      "AI를 지금 쓸 수 없어 자료의 해당 부분을 그대로 보여드려요.")


def _parse_cited(text: str, n: int) -> list[tuple[str, int]]:
    out = []
    for line in text.splitlines():
        line = line.strip().lstrip("-•* ").strip()
        if not line:
            continue
        m = re.search(r"\[(\d+)\]\s*\.?$", line)
        if not m:
            continue   # 출처 없는 문장은 버린다(NFR: 모든 문장은 출처를 가진다)
        k = int(m.group(1))
        if 1 <= k <= n:
            out.append((line[:m.start()].strip(), k))
    return out
