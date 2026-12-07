import math
import re
import uuid

from app.schemas import Evidence
from app.services.passage_quality import content_runs,table_segments


def complete_prefix(text: str, limit: int) -> str:
    """Never turn an artificial body limit into an affirmative sentence prefix."""
    if len(text)<=limit:
        return text
    prefix=text[:limit]
    boundaries=list(re.finditer(r'(?<=[.!?。])\s+|\n{2,}',prefix))
    return prefix[:boundaries[-1].start()].rstrip() if boundaries else ''


def split_passages(text: str, chunk_size: int = 600, overlap: int = 80) -> list[str]:
    cleaned = re.sub(r"\r", "", text).strip()
    paragraphs = [part.strip() for run in content_runs(cleaned) for segment,table in table_segments(run)
                  for part in ([segment] if table else re.split(r"\n{2,}",segment)) if part.strip()]
    passages: list[str] = []
    for paragraph in paragraphs:
        if paragraph.lstrip().startswith('|'):
            passages.append(paragraph)  # Never detach a row from its column headers.
            continue
        if len(paragraph) <= chunk_size:
            passages.append(paragraph)
            continue
        # Character cuts can detach a negation/date from its predicate. Keep
        # whole sentence spans; an oversized single sentence remains intact
        # for the existing downstream token-limit/review guard, never cropped.
        ranges=[];start=0
        for boundary in re.finditer(r'(?<=[.!?。])\s+|\n+',paragraph):
            raw=paragraph[start:boundary.start()]
            if raw.strip():ranges.append((start+len(raw)-len(raw.lstrip()),boundary.start()-len(raw)+len(raw.rstrip())))
            start=boundary.end()
        raw=paragraph[start:]
        if raw.strip():ranges.append((start+len(raw)-len(raw.lstrip()),len(paragraph)-len(raw)+len(raw.rstrip())))
        current=[]
        for span in ranges:
            if current and span[1]-current[0][0]>chunk_size:
                passages.append(paragraph[current[0][0]:current[-1][1]])
                tail=[]
                for old in reversed(current):
                    if current[-1][1]-old[0]>overlap:break
                    tail.insert(0,old)
                current=tail if tail and span[1]-tail[0][0]<=chunk_size else []
            current.append(span)
            if span[1]-span[0]>chunk_size:
                passages.append(paragraph[span[0]:span[1]])
                current=[]
        if current:passages.append(paragraph[current[0][0]:current[-1][1]])
    return passages


def split_atomic_claims(text: str, limit: int = 5) -> list[str]:
    claims = [
        item.strip()
        # A final '다' alone is not a sentence boundary: 바다/보다 also end in 다.
        for item in re.split(r"(?<=[.!?])\s+|\n+", text.strip())
        if len(item.strip()) > 5
    ]
    return claims[:limit]


def _tokens(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[\w가-힣]+", text.lower())
        if len(token) > 1
    }


def _character_ngrams(text: str, size: int = 2) -> set[str]:
    normalized = re.sub(r"[^\w가-힣]+", "", text.lower())
    if len(normalized) < size:
        return {normalized} if normalized else set()
    return {
        normalized[index : index + size]
        for index in range(len(normalized) - size + 1)
    }


def relevance_score(query: str, passage: str) -> float:
    query_tokens = _tokens(query)
    passage_tokens = _tokens(passage)
    shared_tokens = len(query_tokens & passage_tokens)
    lexical = shared_tokens / max(
        1, math.sqrt(len(query_tokens) * len(passage_tokens))
    )

    query_ngrams = _character_ngrams(query)
    passage_ngrams = _character_ngrams(passage)
    shared_ngrams = len(query_ngrams & passage_ngrams)
    character = shared_ngrams / max(
        1, math.sqrt(len(query_ngrams) * len(passage_ngrams))
    )

    number_bonus = (
        0.08
        if re.search(r"\d", query) and re.search(r"\d", passage)
        else 0
    )
    return min(1.0, lexical * 0.65 + character * 0.35 + number_bonus)


def requested_value_bonus(query: str, passage: str, kind: str | None = None) -> float:
    """Rank requested value TYPES, never agreement with an asserted value.

    Any year gets the same bonus: a different year can be counterevidence.
    These are retrieval weights, not confidence or factual/NLI judgments.
    """
    # Access dates and bibliographic stubs are not dated factual assertions.
    # Do not delete dates from real prose or alter source text sent to NLI.
    if re.fullmatch(r'\s*(?:\[\d+\]\s*)?\d{4}년\s*\d{1,2}월\s*\d{1,2}일\s*'
                    r'(?:에\s*)?(?:확인|열람|접속)(?:함|했다|하였습니다)?[.。]?\s*', passage):
        return 0.
    from app.services.attribute_search import attribute_priority
    attribute_bonus=attribute_priority(query,passage)
    if attribute_bonus:return attribute_bonus
    if kind=='year' or re.search(r'연도|어느\s*해|몇\s*년|언제|\d{3,4}\s*년',query):
        if not re.search(r'(?<!\d)\d{3,4}\s*년|\(\d{4}\)',passage):
            return 0.
        from app.services.verification_policy import EVENTS
        targets=[p for p in EVENTS.values() if re.search(p,query,re.I)]
        return .5 if not targets or any(re.search(p,passage,re.I) for p in targets) else .1
    if kind=='quantity' or re.search(r'몇|얼마|개수|용량|길이|높이|무게|\d+\s*(?:미터|비트|바이트|kg|km|%)',query):
        return .25 if re.search(r'\d',passage) else 0.
    return 0.


def retrieve(
    question: str,
    document_text: str,
    source: str,
    top_k: int = 5,
) -> list[Evidence]:
    ranked: list[tuple[float, str]] = []
    for passage in split_passages(document_text):
        ranked.append((relevance_score(question, passage), passage))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return [
        Evidence(
            id=str(uuid.uuid4()),
            text=passage,
            source=source,
            score=round(score, 4),
        )
        for score, passage in ranked[:top_k]
    ]
