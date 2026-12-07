from dataclasses import dataclass, field
from concurrent.futures import ThreadPoolExecutor, as_completed
from html import unescape
from html.parser import HTMLParser
from functools import lru_cache
import json
import re
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen

from app.schemas import ExternalEvidence
from app.config import settings
from app.services.retrieval import relevance_score, split_atomic_claims, split_passages,requested_value_bonus
from app.services.verification_policy import comparison_guard
from app.services.question_coverage import question_requirements, focus_score, focus_matches
from app.services.tavily_search import search_tavily, document_candidate
from app.services.document_intent import document_rank, document_role, requested_document
from app.services.completion_policy import evidence_quality_reason, direct_claim_reason, primary_body
from app.services.wiki_transport import WikipediaTransport
from app.services.reference_sources import (
    NASA_PAGES, KOREAN_LANGUAGE_URL, academic_query, attribute_terms, claim_subject,
    contains_subject, contains_term, parse_europe_pmc, parse_reference_page, subject_aliases,
    relation_alignment, relation_compatible, needs_language_review,
)


@dataclass
class WebSearchResult:
    items: list[ExternalEvidence]
    error: str | None = None
    diagnostics: dict = field(default_factory=dict)


USER_AGENT = (
    "GroundCheck/0.3 graduation-project "
    "(evidence verification; local development)"
)
_wiki_transport=WikipediaTransport(interval=max(.2,settings.wikipedia_min_interval),
    ttl=max(0.,min(86400.,settings.wikipedia_cache_ttl)))


def _request_bytes(url: str, timeout: int = 12) -> bytes:
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=timeout) as response:
        data = response.read(2_000_001)
        if len(data) > 2_000_000:
            raise ValueError("External response exceeds 2 MB")
        return data


def _request_json(url: str, timeout: int = 12) -> dict[str, Any]:
    return json.loads(_request_bytes(url, timeout).decode("utf-8"))


def _clean_markup(text: str) -> str:
    without_tags = re.sub(r"<[^>]+>", " ", unescape(text))
    return re.sub(r"\s+", " ", without_tags).strip()


def wikipedia_search_query(claim: str) -> str:
    return claim_subject(claim) or claim


def expanded_retrieval_query(claim: str) -> str:
    additions: list[str] = []
    if re.search(r"만들|구성|재료|성분", claim):
        additions.extend(["구성", "성분", "재료", "암석", "광물"])
    if re.search(r"평평|둥글|구형|모양|형태", claim):
        additions.extend(["형태", "모양", "구형"])
    if re.search(r"창제|창작|발명", claim):
        additions.extend(["창제", "창작", "발명", "훈민정음", "한글"])
    return " ".join([claim, *additions, *subject_aliases(claim), *attribute_terms(claim)])


def retrieval_keywords_for_claim(claim: str) -> list[str]:
    keywords: list[str] = []
    if re.search(r"만들|구성|재료|성분", claim):
        keywords.extend(
            ["구성", "성분", "재료", "암석", "광물", "현무암", "용암", "금속"]
        )
    if re.search(r"평평|둥글|구형|모양|형태", claim):
        keywords.extend(["형태", "모양", "구형", "반지름", "지름"])
    if re.search(r"창제|창작|발명", claim):
        keywords.extend(["창제", "창작", "발명"])
    return list(dict.fromkeys([*keywords, *attribute_terms(claim)]))


def topic_relevance_score(claim: str, passage: str) -> float:
    """Rank alternative descriptions of an attribute, not only repeated words."""
    keywords = retrieval_keywords_for_claim(claim)
    return min(1.0, relevance_score(expanded_retrieval_query(claim), passage)
               + min(0.24, sum(contains_term(keyword, passage) for keyword in keywords) * 0.12)
               + relation_alignment(claim, passage))


def select_external_passage(
    claim: str, item: ExternalEvidence, min_score: float = 0.18,
    *, allow_cross_language: bool = False,
) -> ExternalEvidence | None:
    if item.content_kind in {"metadata", "snippet"}:
        return None  # Titles and search snippets remain discovery links, not proof.
    if evidence_quality_reason(item.text, item.url, item.content_kind, item.title):
        return None
    if not allow_cross_language and (item.requires_language_review or needs_language_review(claim, item.text)):
        return None
    if min_score == .18 and not allow_cross_language and primary_body(item.model_dump()):
        min_score = .15 if re.search(r'수도|계절',claim) else .16
        # Still require explicit subject/attribute and comparison scope below.
    subject = wikipedia_search_query(claim)

    def matches_subject(text: str) -> bool:
        return contains_subject(claim, text)

    # Keep the original, short paragraph on an exact encyclopedia subject page
    # when an attribute is described across sentences (e.g. "이 지역" / "달의 바다").
    # A title alone, unrelated news, or a section heading never qualifies.
    keywords = retrieval_keywords_for_claim(claim)
    exact_subject_page = item.source_type == "encyclopedia" and item.title.strip() == subject
    sentences = [s for s in split_atomic_claims(item.text, limit=200)
                 if not re.fullmatch(r"\s*=+.*=+\s*", s)]
    if (exact_subject_page and keywords and 30 <= len(item.text) <= 1200
            and sentences and not matches_subject(sentences[0])
            and any(matches_subject(s) for s in sentences)
            and any(contains_term(keyword, item.text) for keyword in keywords)):
        score = topic_relevance_score(claim, item.text)
        if score >= min_score:
            return item.model_copy(update={"score": score})

    candidates = [s for s in sentences if matches_subject(s)
                  and relation_compatible(claim, s, item.publisher, item.content_kind)
                  and comparison_guard(claim, s, allow_cross_language=allow_cross_language) is None]
    # With an explicit attribute, an unrelated sentence about the same subject
    # must not be selected merely because its title or publisher looks reliable.
    if keywords:
        candidates = [s for s in candidates if any(contains_term(k, s) for k in keywords)]
    capital = next((r for r in question_requirements(claim) if r["attribute"] == "capital"), None)
    if capital:
        candidates = [s for s in candidates if focus_matches(capital, s)]
    requested = question_requirements(claim)
    if requested and not allow_cross_language:
        candidates = [s for s in candidates if direct_claim_reason(claim, s) is None]
    if not candidates:
        return None
    passage = max(candidates, key=lambda s: topic_relevance_score(claim, s) if keywords else relevance_score(claim, s))
    score = topic_relevance_score(claim, passage) if keywords else relevance_score(claim, passage)
    return item.model_copy(update={"text": passage, "score": score}) if score >= min_score else None


def parse_wikipedia_response(
    payload: dict[str, Any],
    claim: str,
    top_k: int,
) -> list[ExternalEvidence]:
    pages = payload.get("query", {}).get("pages", [])
    page_items = list(pages.values()) if isinstance(pages, dict) else list(pages)
    ranked_pages = sorted(
        page_items,
        key=lambda page: page.get("index", 10_000),
    )
    results: list[ExternalEvidence] = []
    for page in ranked_pages:
        extract = str(page.get("extract", "")).strip()
        url = str(page.get("fullurl", "")).strip()
        title = str(page.get("title", "Wikipedia")).strip()
        if not extract or not url:
            continue
        query = expanded_retrieval_query(claim)
        keywords = retrieval_keywords_for_claim(claim)
        passages = split_passages(extract)
        if not passages:
            continue
        ranked_passages = sorted(
            passages,
            key=lambda passage: (
                2 * max((focus_score(r, passage) for r in question_requirements(claim)), default=0)
                +
                relevance_score(query, passage)+requested_value_bonus(query,passage)
                + min(
                    0.45,
                    sum(keyword in passage for keyword in keywords) * 0.12,
                )
            ),
            reverse=True,
        )
        # Retain several original windows per page; a single keyword-heavy
        # paragraph must not hide a direct definition elsewhere in the article.
        # Keep a source introduction even when a false premise attracts later
        # keyword-heavy paragraphs. No paraphrasing or factual answer insertion.
        retained=list(dict.fromkeys([*ranked_passages[:8],*passages[:2]]))
        for passage in retained:
            score = min(1.0, relevance_score(query, passage)
                        + min(.45, sum(keyword in passage for keyword in keywords) * .12))
            results.append(ExternalEvidence(title=title, url=url, text=passage,
                score=round(score, 4), source_type="encyclopedia", publisher="한국어 위키백과"))
        if len({item.url for item in results}) >= top_k:
            break
    return results


def select_question_passage(requirement: dict, item: ExternalEvidence) -> ExternalEvidence | None:
    """Select original text matching requested subject, attribute and scope.

    Unlike document contradiction detection, whole-object questions cannot be
    satisfied by a paragraph solely about one region. No synthetic paraphrases.
    """
    if item.content_kind in {"metadata", "snippet"} or item.requires_language_review:
        return None
    if evidence_quality_reason(item.text, item.url, item.content_kind, item.title):
        return None
    if needs_language_review(requirement["query"], item.text):
        return None
    candidates = [s for s in split_atomic_claims(item.text, limit=200)
                  if not evidence_quality_reason(s, item.url, item.content_kind)
                  and focus_matches(requirement, s)
                  and comparison_guard(requirement["query"], s) is None]
    if not candidates:
        return None
    passage = max(candidates, key=lambda s: topic_relevance_score(requirement["query"], s))
    return item.model_copy(update={"text": passage, "score": max(.18, topic_relevance_score(requirement["query"], passage))})


def question_passage_rejection_reason(requirement: dict, item: ExternalEvidence) -> str:
    if reason := evidence_quality_reason(item.text, item.url, item.content_kind, item.title):
        return reason
    if item.content_kind in {"metadata", "snippet"}:
        return "검색 요약·서지 메타데이터: 판정용 원문이 아님"
    if item.requires_language_review or needs_language_review(requirement["query"], item.text):
        return "교차언어 자동 판정 보류: 원문 언어 검토 필요"
    if not contains_subject(requirement["subject"], item.text):
        return "질문 대상이 원문에 명시되지 않음"
    candidates = [s for s in split_atomic_claims(item.text, limit=200) if focus_matches(requirement, s)]
    if not candidates:
        return "요청한 속성·연도·전체/부분 범위에 직접 답하는 문장 없음"
    return next((reason for s in candidates if (reason := comparison_guard(requirement["query"], s))),
                "직접 근거 채택 조건 미충족")


def search_wikipedia(
    claim: str,
    top_k: int = 3,
    language: str = "ko",
) -> WebSearchResult:
    base_params = {
        "action": "query",
        "prop": "extracts|info",
        "inprop": "url",
        "explaintext": "1",
        "exchars": "50000",
        "format": "json",
        "formatversion": "2",
        "utf8": "1",
    }

    stages=[]
    def fetch(params: dict[str, str | int], stage) -> dict[str, Any]:
        query = urlencode(params)
        url = f"https://{language}.wikipedia.org/w/api.php?{query}"
        try:
            payload,meta=_wiki_transport.get(url,lambda:_request_json(url))
            stages.append({'stage':stage,'status':'success',**meta})
            return payload
        except (HTTPError,URLError,TimeoutError,json.JSONDecodeError) as error:
            stages.append({'stage':stage,'status':'failed','error_type':type(error).__name__,
                'http_status':getattr(error,'code',None),
                'retry_after':str((getattr(error,'headers',None) or {}).get('Retry-After',''))[:80]})
            raise

    exact_items=[]
    try:
        subject = wikipedia_search_query(claim)
        exact_payload = fetch(
            {
                **base_params,
                "titles": subject,
                "redirects": "1",
            },'exact_title'
        )
        exact_items = parse_wikipedia_response(exact_payload, claim, top_k)
        requirements = question_requirements(claim)
        # A matching title can be the wrong sense of a homonym. If the query
        # carries additional intent/context, always run the bounded contextual
        # search too; lexical overlap alone cannot justify an early return.
        bare_subject=re.sub(r'\s+','',claim)==re.sub(r'\s+','',subject)
        if bare_subject and exact_items and (any(select_question_passage(req, item)
                              for req in requirements for item in exact_items) if requirements
                            else any(select_external_passage(claim, item) for item in exact_items)):
            return WebSearchResult(items=exact_items,diagnostics={'status':'success','stages':stages})

        payload = fetch(
            {
                **base_params,
                "generator": "search",
                "gsrsearch": claim,
                "gsrlimit": max(1, min(top_k, 5)),
            },'context_search'
        )
        additional = parse_wikipedia_response(payload, claim, top_k)
        return WebSearchResult(items=list({(item.url, item.text): item for item in [*exact_items, *additional]}.values()),
            diagnostics={'status':'success','stages':stages})
    except HTTPError as error:
        return WebSearchResult(items=exact_items,error=f'HTTP {error.code}',diagnostics={'http_status':error.code,
            'status':'partial_success' if exact_items else 'failed','stages':stages})
    except (URLError, TimeoutError, json.JSONDecodeError) as error:
        return WebSearchResult(items=exact_items,error=error.__class__.__name__,
            diagnostics={'status':'partial_success' if exact_items else 'failed','stages':stages})


def _compact_search_query(claim: str, limit: int = 5) -> str:
    tokens = [
        token
        for token in re.findall(r"[\w가-힣]+", claim)
        if len(token) > 1
    ]
    return " ".join(tokens[:limit]) or claim


def parse_crossref_response(
    payload: dict[str, Any],
    claim: str,
    top_k: int,
) -> list[ExternalEvidence]:
    results: list[ExternalEvidence] = []
    for item in payload.get("message", {}).get("items", []):
        titles = item.get("title") or []
        title = _clean_markup(str(titles[0])) if titles else ""
        abstract = _clean_markup(str(item.get("abstract") or ""))
        if len(abstract) < 80:
            abstract = ""  # A missing/tiny abstract is discovery metadata only.
        container = item.get("container-title") or []
        journal = _clean_markup(str(container[0])) if container else ""
        date_parts = (
            item.get("published-print", {}).get("date-parts")
            or item.get("published-online", {}).get("date-parts")
            or item.get("issued", {}).get("date-parts")
            or []
        )
        year = str(date_parts[0][0]) if date_parts and date_parts[0] else ""
        doi = str(item.get("DOI", "")).strip()
        url = str(item.get("URL", "")).strip()
        if not url and doi:
            url = f"https://doi.org/{doi}"
        if not title or not url:
            continue
        metadata = " · ".join(part for part in [journal, year] if part)
        text = abstract or ". ".join(
            part
            for part in [
                title,
                abstract,
                f"학술지 및 발행연도: {metadata}" if metadata else "",
            ]
            if part
        )[:1800]
        try:
            provider_score = min(1.0, float(item.get("score", 0)) / 100)
        except (TypeError, ValueError):
            provider_score = 0.0
        results.append(
            ExternalEvidence(
                title=title,
                url=url,
                text=text,
                score=round(
                    max(relevance_score(claim, text), provider_score),
                    4,
                ),
                source_type="academic",
                publisher=journal or str(item.get("publisher", "Crossref")),
                published_at=year or None,
                content_kind="abstract" if abstract else "metadata",
                requires_language_review=bool(abstract) and needs_language_review(claim, text),
            )
        )
    results.sort(key=lambda item: item.score, reverse=True)
    return results[:top_k]


def search_crossref(claim: str, top_k: int = 1) -> WebSearchResult:
    params = urlencode(
        {
            "query.bibliographic": claim,
            "rows": max(3, min(top_k * 3, 10)),
            "select": (
                "DOI,URL,title,abstract,container-title,publisher,"
                "published-print,published-online,issued"
            ),
        }
    )
    try:
        payload = _request_json(f"https://api.crossref.org/works?{params}")
        return WebSearchResult(
            items=parse_crossref_response(payload, claim, top_k)
        )
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as error:
        return WebSearchResult(items=[], error=error.__class__.__name__)


class _KoreaSearchParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.current_href: str | None = None
        self.current_text: list[str] = []
        self.links: list[tuple[str, str]] = []

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        if tag != "a" or self.current_href is not None:
            return
        href = dict(attrs).get("href") or ""
        if "/news/" in href and "newsId=" in href:
            self.current_href = href
            self.current_text = []

    def handle_data(self, data: str) -> None:
        if self.current_href is not None:
            self.current_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag != "a" or self.current_href is None:
            return
        text = re.sub(r"\s+", " ", "".join(self.current_text)).strip()
        if text:
            self.links.append((self.current_href, text))
        self.current_href = None
        self.current_text = []


def parse_korea_search_response(
    html: str,
    claim: str,
    top_k: int,
) -> list[ExternalEvidence]:
    parser = _KoreaSearchParser()
    parser.feed(html)
    grouped: dict[str, list[str]] = {}
    for href, text in parser.links:
        values = grouped.setdefault(href, [])
        if text not in values:
            values.append(text)

    results: list[ExternalEvidence] = []
    for href, texts in grouped.items():
        useful = [text for text in texts if len(text) >= 8]
        if not useful:
            continue
        title = min(useful, key=len)
        summary = max(useful, key=len)
        text = title if title == summary else f"{title}. {summary}"
        results.append(
            ExternalEvidence(
                title=title[:180],
                url=urljoin("https://www.korea.kr", href),
                text=text[:1800],
                score=round(relevance_score(claim, text), 4),
                source_type="government",
                publisher="대한민국 정책브리핑",
                content_kind="snippet",
            )
        )
    results.sort(key=lambda item: item.score, reverse=True)
    return results[:top_k]


def search_korea_policy(claim: str, top_k: int = 1) -> WebSearchResult:
    params = urlencode(
        {
            "keyword": _compact_search_query(claim),
            "sort": "date",
            "scnt": "1",
            "srchFlag": "Y",
        }
    )
    try:
        raw = _request_bytes(
            f"https://www.korea.kr/totalSearch.do?{params}",
            timeout=8,
        )
        html = raw.decode("utf-8", errors="replace")
        links = parse_korea_search_response(html, claim, top_k)
        results = []
        for link in links:
            parsed = urlsplit(link.url)
            if parsed.scheme != "https" or parsed.netloc != "www.korea.kr" or not parsed.path.startswith("/news/"):
                continue
            try:
                article = _cached_public_text(link.url, int(time.time() // 3600))
                results.extend(parse_reference_page(article, claim, link.title, link.url, link.publisher, 1) or [link])
            except (HTTPError, URLError, TimeoutError, ValueError):
                results.append(link)  # Discovery only; not passed to NLI.
        return WebSearchResult(items=results)
    except (HTTPError, URLError, TimeoutError, UnicodeError) as error:
        return WebSearchResult(items=[], error=error.__class__.__name__)


def parse_gdelt_response(
    payload: dict[str, Any],
    claim: str,
    top_k: int,
) -> list[ExternalEvidence]:
    results: list[ExternalEvidence] = []
    for article in payload.get("articles", []):
        title = _clean_markup(str(article.get("title", "")))
        url = str(article.get("url", "")).strip()
        domain = str(article.get("domain", "")).strip()
        published_at = str(article.get("seendate", "")).strip() or None
        if not title or not url:
            continue
        text = ". ".join(
            part
            for part in [
                title,
                f"보도 매체: {domain}" if domain else "",
                f"수집 시각: {published_at}" if published_at else "",
            ]
            if part
        )
        results.append(
            ExternalEvidence(
                title=title,
                url=url,
                text=text,
                score=round(relevance_score(claim, text), 4),
                source_type="news",
                publisher=domain or "GDELT",
                published_at=published_at,
                content_kind="metadata",
            )
        )
    results.sort(key=lambda item: item.score, reverse=True)
    return results[:top_k]


def search_gdelt_news(claim: str, top_k: int = 1) -> WebSearchResult:
    params = urlencode(
        {
            "query": _compact_search_query(claim),
            "mode": "artlist",
            "maxrecords": max(1, min(top_k * 3, 10)),
            "format": "json",
        }
    )
    try:
        payload = _request_json(
            f"https://api.gdeltproject.org/api/v2/doc/doc?{params}",
            timeout=6,
        )
        return WebSearchResult(
            items=parse_gdelt_response(payload, claim, top_k)
        )
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as error:
        return WebSearchResult(items=[], error=error.__class__.__name__)


@lru_cache(maxsize=64)
def _cached_public_text(url: str, hour: int) -> str:
    return _request_bytes(url, timeout=8).decode("utf-8", errors="replace")


def search_nasa(claim: str, top_k: int = 1) -> WebSearchResult:
    subject = claim_subject(claim)
    key = subject if subject in NASA_PAGES else next((k for k in NASA_PAGES if subject.lower() in [a.lower() for a in subject_aliases(k)]), None)
    if key is None:
        return WebSearchResult(items=[])
    page, title = NASA_PAGES[key]
    if key == '달' and re.search(r'구성|성분|재료|compos|made of|structure', claim, re.I):
        page, title = 'moon/composition/', 'Moon Composition'
    url = "https://science.nasa.gov/" + page
    try:
        html = _cached_public_text(url, int(time.time() // 3600))
        composition = bool(re.search(r'구성|성분|재료|compos|made of|structure', claim, re.I))
        rows = parse_reference_page(html, claim, title, url, "NASA Science", max(top_k, 8) if composition else top_k)
        if composition:
            from app.services.supplemental_research import english_composition_passage
            requirement = {'subject': key, 'attribute': 'composition'}
            # Rank original whole-object definitions before incidental material
            # mentions. No translation or factual answer is generated here.
            rows.sort(key=lambda row: english_composition_passage(requirement, row) is not None, reverse=True)
        if page == 'moon/composition/':
            # Prefer a whole-object definition; preserve its original paragraph
            # and original source, then include material details as context.
            rows.sort(key=lambda row: bool(re.search(r'\bMoon(?:,\s*like\s+Earth,)?\s+(?:is\s+a\s+layered|consists)', row.text, re.I)), reverse=True)
            if top_k >= 2 and rows:
                material = next((r for r in rows[1:] if re.search(r'Minerals forming the lunar crust', r.text, re.I)), None)
                if material is not None:
                    rows = [rows[0], material, *[r for r in rows[1:] if r is not material]]
        return WebSearchResult(items=rows[:top_k])
    except (HTTPError, URLError, TimeoutError, ValueError) as error:
        return WebSearchResult(items=[], error=error.__class__.__name__)


def search_korean_language(claim: str, top_k: int = 1) -> WebSearchResult:
    if not re.search(r"훈민정음|한글|세종", claim):
        return WebSearchResult(items=[])
    try:
        html = _cached_public_text(KOREAN_LANGUAGE_URL, int(time.time() // 3600))
        return WebSearchResult(items=parse_reference_page(html, claim, "훈민정음 사전 설명", KOREAN_LANGUAGE_URL, "국립국어원", top_k))
    except (HTTPError, URLError, TimeoutError, ValueError) as error:
        return WebSearchResult(items=[], error=error.__class__.__name__)


def search_europe_pmc(claim: str, top_k: int = 1) -> WebSearchResult:
    query = academic_query(claim)
    if not query:
        return WebSearchResult(items=[])
    params = urlencode({"query": f"({query}) AND SRC:MED AND HAS_ABSTRACT:Y", "resultType": "core", "format": "json", "pageSize": max(3, min(top_k * 5, 10))})
    try:
        payload = json.loads(_cached_public_text("https://www.ebi.ac.uk/europepmc/webservices/rest/search?" + params, int(time.time() // 3600)))
        return WebSearchResult(items=parse_europe_pmc(payload, claim, top_k))
    except (HTTPError, URLError, TimeoutError, ValueError) as error:
        return WebSearchResult(items=[], error=error.__class__.__name__)


def search_external_sources(
    claim: str,
    top_k_per_source: int = 1,
    *,
    skip_tavily_urls=(),
) -> WebSearchResult:
    searchers = {
        "wikipedia": search_wikipedia,
        "government": search_korea_policy,
        "academic": search_crossref,
        "news": search_gdelt_news,
        "nasa": search_nasa,
        "korean_language": search_korean_language,
        "europe_pmc": search_europe_pmc,
    }
    enabled = {name.strip() for name in settings.external_sources.split(",") if name.strip()}
    specialized = {'nasa', 'korean_language'}
    disabled_specialized = sorted(enabled & specialized) if not settings.specialized_reference_enabled else []
    searchers = {name: searcher for name, searcher in searchers.items()
                if name in enabled and name not in disabled_specialized}
    if settings.tavily_enabled and settings.tavily_api_key:
        searchers["tavily"] = (lambda query,k:search_tavily(query,k,skip_urls=skip_tavily_urls)) if skip_tavily_urls else search_tavily
    routing = {'retrieval_profile': 'legacy_specialized' if settings.specialized_reference_enabled else 'general',
               'specialized_reference_enabled': settings.specialized_reference_enabled,
               'disabled_specialized_providers': disabled_specialized,
               'active_providers': sorted(searchers), 'query': claim,
               'ranking_policy': 'relevance-desc-url-text-v1' if not requested_document(claim) else 'original-document-role-then-relevance-v121'}
    if not searchers:
        return WebSearchResult(items=[], error="No external sources configured", diagnostics=routing)
    items: list[ExternalEvidence] = []
    errors: list[str] = []
    diagnostics = {}
    with ThreadPoolExecutor(max_workers=len(searchers)) as executor:
        futures = {
            executor.submit(searcher, claim, top_k_per_source): name
            for name, searcher in searchers.items()
        }
        for future in as_completed(futures):
            name = futures[future]
            try:
                result = future.result()
            except Exception as error:
                errors.append(f"{name}:{error.__class__.__name__}")
                diagnostics[name]={'outcome':'failed','returned_items':0,'error_type':type(error).__name__}
                continue
            items.extend(result.items)
            diagnostics[name]={**(getattr(result,'diagnostics',None) or {}),
                'outcome':'partial_success' if result.error and result.items else
                          'failed' if result.error else 'success' if result.items else 'empty',
                'returned_items':len(result.items)}
            if result.error:
                errors.append(f"{name}:{result.error}")

    deduplicated: dict[tuple[str, str], ExternalEvidence] = {}
    for item in items:
        key = (item.url, item.text)
        existing = deduplicated.get(key)
        if existing is None or item.score > existing.score:
            deduplicated[key] = item
    ranked = sorted(
        deduplicated.values(),
        key=lambda item: (-document_rank(claim,document_role(claim,item.url,item.title,document_candidate(item.url,{}))),
                          -item.score, item.url, item.text),
    )
    return WebSearchResult(
        items=ranked,
        error=", ".join(errors) if errors and not ranked else None,
        diagnostics={**routing, "providers": diagnostics, "source_errors": errors},
    )
