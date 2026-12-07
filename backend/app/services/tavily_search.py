"""Broad search -> source/relevance priority -> extracted body (never AI answers).

Only the fixed Tavily endpoint is contacted locally; we do not fetch discovered
URLs, execute page code, bypass access controls or follow authenticated redirects.
Extraction is delegated to Tavily, not our own robots-aware web crawler.
"""
from dataclasses import dataclass, field
from collections import OrderedDict
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import math
import ipaddress
import re
import socket
import time
from threading import Event, Lock
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlsplit, urlunsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler

from app.config import settings
from app.schemas import ExternalEvidence
from app.services.reference_sources import needs_language_review
from app.services.retrieval import relevance_score, split_passages,requested_value_bonus,complete_prefix
from app.services.question_coverage import question_requirements, focus_score, focus_matches
from app.services.passage_quality import content_runs,valid_markdown_table
from app.services.publisher_registry import RESEARCH_PUBLISHERS, balanced_policy,registered_news_article
from app.services.sport_rules_scope import PUBLISHERS as SPORT_RULE_PUBLISHERS, SPORTS, bound_title, sport_names
from app.services.document_intent import document_role, document_rank, discovery_query, linked_files, links_only, requested_document


# Curated discovery policy, not a guarantee that a page is factually correct.
OFFICIAL = ("go.kr", "gov", "gov.uk", "gov.au", "europa.eu", "un.org",
            "unfccc.int", "nato.int", "who.int", "oecd.org", "worldbank.org",
            "imf.org", "olympics.com", "korean.go.kr", "korea.kr")
ACADEMIC = ("ac.kr", "edu", "ac.uk", "nature.com", "science.org",
            "pubmed.ncbi.nlm.nih.gov", "pmc.ncbi.nlm.nih.gov", "ebi.ac.uk")
# Concrete first-party discovery domains. These are publisher entry points,
# not entity-to-answer mappings or permission to bypass evidence checks.
OFFICIAL_DISCOVERY = ('nasa.gov', 'noaa.gov', 'nist.gov', 'epa.gov', 'usgs.gov',
                      'ons.gov.uk', 'ga.gov.au', 'abs.gov.au', 'act.gov.au', 'nca.gov.au',
                      'law.go.kr', 'history.go.kr')
# Agency/federation entry points for discovery only. Federation papers stay
# review-only; this registry does not promote their normal source tier.
SPACE_MISSION_PUBLISHERS = ('esa.int','nasa.gov','jaxa.jp','asc-csa.gc.ca','isro.gov.in')
OFFICIAL_REVIEW_DOMAINS = (*SPACE_MISSION_PUBLISHERS,*SPORT_RULE_PUBLISHERS,'bipm.org',
                           'w3.org','rfc-editor.org','ietf.org','iso.org','iec.ch','ieee.org')
OFFICIAL_RECALL_SUFFIX = ' 기관 본문 탐색'
_DOCUMENT_EXTENSIONS=re.compile(r'\.(?:pdf|docx?|odt|rtf|txt|pptx?|odp|xlsx?|ods|csv|tsv)$',re.I)
_DOCUMENT_MIMES={'application/pdf','application/msword','application/vnd.ms-powerpoint','application/vnd.ms-excel',
    'application/rtf','text/rtf','text/plain','text/csv','text/tab-separated-values',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'application/vnd.oasis.opendocument.text','application/vnd.oasis.opendocument.presentation',
    'application/vnd.oasis.opendocument.spreadsheet'}


def document_candidate(url,row):
    """Identify likely text documents; never fetch or execute file bytes locally."""
    parsed=urlsplit(url)
    location=unquote(parsed.path+'?'+parsed.query)
    if re.search(r'\.(?:zip|rar|7z|exe|msi|dmg|iso|apk|js|sh|ps1|bat|cmd|jar|dll|scr|bin)(?:$|[?&/])',location,re.I):
        return False
    mime=str(row.get('content_type') or row.get('mime_type') or '').split(';',1)[0].strip().lower()
    title=str(row.get('title') or '')
    return bool(_DOCUMENT_EXTENSIONS.search(unquote(parsed.path).rstrip('/')) or mime in _DOCUMENT_MIMES
        or re.search(r'\b(?:download|file|attachment|document)s?(?:id|name)?[=/]|[?&]atchFileId=',location,re.I)
        or re.search(r'\[(?:PDF|DOCX?|PPTX?|XLSX?|CSV|ODT|ODS)\]',title,re.I))


def document_link_candidates(query,rows):
    """One hop in returned HTML/Markdown; no local requests to candidate hosts."""
    known={row.get('url') for row in rows if isinstance(row,dict) and isinstance(row.get('url'),str)}
    leads=[]
    for row in rows[:6]:
        if not isinstance(row,dict) or not (parent:=classify_url(row.get('url',''))):continue
        for href,title in linked_files(parent[0],row.get('raw_content')):
            checked=classify_url(href)
            if (not checked or checked[0] in known or checked[2].removeprefix('www.')!=parent[2].removeprefix('www.')
                    or not _DOCUMENT_EXTENSIONS.search(unquote(urlsplit(checked[0]).path))
                    or re.search(r'(?:^|&)(?:url|redirect|next|target|return|callback)=',urlsplit(checked[0]).query,re.I)):
                continue
            role=document_role(query,checked[0],title,True)
            if role=='background' or (role!='matched_file' and relevance_score(query,title)<.05):continue
            known.add(checked[0])
            leads.append({'url':checked[0],'title':title,'score':.3,'linked_from':parent[0]})
            if len(leads)>=4:return leads
    return leads
NEWS = ("yna.co.kr", "reuters.com", "apnews.com", "bbc.com", "bbc.co.uk",
        "kbs.co.kr", "imnews.imbc.com", "news.sbs.co.kr")
ENCYCLOPEDIA = ("wikipedia.org", "britannica.com")
SOURCE_PRIORITY = {"government": .12, "academic": .10, "news": .08,
                   "encyclopedia": .06, "web": 0.}
_failure_lock=Lock()
_provider_failure={}
FOCUSED_SCOPE_REJECTION='기관 원문 후보의 대상·속성이 불충분해 추출 슬롯에서 제외'


def trusted_discovery_domains(*, primary_only=False):
    """Concrete publisher domains, not wildcard/public-suffix search filters.

    The approved transport comparison returned 400 for the wildcard payload
    and 200 for this concrete list. Classification suffixes remain unchanged;
    a domain filter is discovery policy, never a factual reliability verdict.
    """
    suffixes={'go.kr','gov','gov.uk','gov.au','ac.kr','edu','ac.uk'}
    research=tuple(RESEARCH_PUBLISHERS) if balanced_policy() else ()
    reference_domains=() if primary_only else ENCYCLOPEDIA
    return list(dict.fromkeys(d for d in (*OFFICIAL_DISCOVERY,*OFFICIAL,*ACADEMIC,*reference_domains,*research) if d not in suffixes))


def provider_status():
    """Last observed availability, not a paid health probe or quota estimate."""
    with _failure_lock:
        remaining=max(0,int(_provider_failure.get('until',0)-time.monotonic()))
        if remaining:
            return {'availability':_provider_failure['availability'],
                'http_status':_provider_failure['http_status'],'retry_after_seconds':remaining}
    return {'availability':'not_probed','note':'최근 요청에서 확인된 장애 없음. 실제 잔여 한도 확인은 아님.'}


def _record_failure(code):
    kind={401:'authentication_error',402:'payment_required',403:'access_denied',429:'rate_limited',
        432:'quota_exhausted',433:'quota_exhausted'}.get(code)
    if kind:
        with _failure_lock:
            _provider_failure.update(availability=kind,http_status=code,
                until=time.monotonic()+(900 if code in {401,402,403,432,433} else 60))


def reset_provider_state():
    """Local/test reset; intentionally not exposed as a public API endpoint."""
    with _failure_lock:
        _provider_failure.clear()
    _search_cached.cache_clear()


@dataclass
class TavilyResult:
    items: list[ExternalEvidence] = field(default_factory=list)
    error: str | None = None
    diagnostics: dict = field(default_factory=dict)


class _SearchFailure(Exception):
    def __init__(self,result):
        self.result=result
        super().__init__('Search provider unavailable')


# Process-local successful BODY evidence only. TTL is measured from the fetch,
# not from a rounded clock hour; provider failures never extend it.
SEARCH_CACHE_TTL_SECONDS = 3600
SEARCH_CACHE_MAX_ENTRIES = 64
SEARCH_CACHE_MAX_BYTES = 32 * 1024 * 1024
_cache_lock = Lock()
_success_cache = OrderedDict()
_search_flights = {}
_success_cache_bytes = 0
_cache_generation = 0


@dataclass
class _SearchFlight:
    ready: Event = field(default_factory=Event)
    result: TavilyResult | None = None


def _clear_search_cache():
    global _success_cache_bytes, _cache_generation
    with _cache_lock:
        _success_cache.clear()
        _success_cache_bytes = 0
        # Existing owners still release their own waiters, but cannot refill a
        # cleared cache or remove a newer flight of the same key.
        _cache_generation += 1
        _search_flights.clear()


def _request_usage(result):
    return {key: result.diagnostics.get(key, 0)
            for key in ('search_requests', 'extract_requests', 'reported_credits')}


def _without_new_usage(result, *, cache_hit=False, age=0):
    copied = deepcopy(result)
    copied.diagnostics.update(original_usage=deepcopy(
        result.diagnostics.get('original_usage', _request_usage(result))),
        search_requests=0, extract_requests=0, reported_credits=0,
        cache_hit=cache_hit, cache_age_seconds=round(max(0, age), 3))
    if not cache_hit:
        copied.diagnostics['shared_in_flight'] = True
    return copied


def _cache_result(result, key, generation):
    global _success_cache_bytes
    if result.error or not result.items or any(
            item.content_kind != 'body' or not item.text.strip() for item in result.items):
        return
    snapshot = deepcopy(result)
    size = len(json.dumps({'items': [i.model_dump() for i in snapshot.items],
                           'diagnostics': snapshot.diagnostics},
                          ensure_ascii=False).encode('utf-8'))
    if size > SEARCH_CACHE_MAX_BYTES:
        return
    with _cache_lock:
        if generation != _cache_generation:
            return
        previous = _success_cache.pop(key, None)
        if previous:
            _success_cache_bytes -= previous[2]
        _success_cache[key] = (time.monotonic(), snapshot, size)
        _success_cache_bytes += size
        while (len(_success_cache) > SEARCH_CACHE_MAX_ENTRIES
               or _success_cache_bytes > SEARCH_CACHE_MAX_BYTES):
            _, removed = _success_cache.popitem(last=False)
            _success_cache_bytes -= removed[2]


def classify_url(url: str) -> tuple[str, str, str] | None:
    """Known hosts get a source tier; other public domains remain web candidates.

    Domain suffix is a priority heuristic, not publisher verification or truth.
    DNS public-IP validation happens separately before asking for extraction.
    """
    try:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower()
        if (parsed.scheme != "https" or parsed.username or parsed.password
                or parsed.port not in (None, 443) or not host or host.endswith(".")):
            return None
        host = host.encode("idna").decode("ascii")
        if ("." not in host or host.endswith((".local", ".internal", ".localhost", ".test", ".invalid"))
                or not re.fullmatch(r"[a-z0-9.-]+", host)
                or any(not label or len(label) > 63 or label.startswith("-") or label.endswith("-")
                       for label in host.split("."))):
            return None
        try:
            ipaddress.ip_address(host)
            return None  # Raw IP endpoints are never useful publisher identities.
        except ValueError:
            pass
        if re.search(r"(?:^|/)(?:login|signin|sign-in|oauth|admin|account)(?:/|$)", parsed.path, re.I):
            return None
        if re.search(r"(?:^|&)(?:token|api_key|apikey|password|session|access_token)=", parsed.query, re.I):
            return None
        clean = urlunsplit(("https", host, parsed.path or "/", parsed.query, ""))
        for domains, kind in ((ACADEMIC, "academic"), (OFFICIAL, "government"),
                              (NEWS, "news"), (ENCYCLOPEDIA, "encyclopedia")):
            if any(host == d or host.endswith("." + d) for d in domains):
                return clean, kind, host
        if registered_news_article(clean):return clean, 'news', host
        if balanced_policy() and any(host == d or host.endswith('.'+d) for d in RESEARCH_PUBLISHERS):
            return clean, "academic", host
        return clean, "web", host
    except (ValueError, TypeError, UnicodeError):
        pass
    return None


def public_host(host: str) -> bool:
    """Fail closed on mixed public/private DNS answers; no direct page fetch."""
    try:
        addresses = {r[4][0] for r in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
        return bool(addresses) and all(ipaddress.ip_address(a).is_global for a in addresses)
    except (OSError, ValueError):
        return False


def discovery_document_hint(query, title, summary):
    """URL discovery ranking only; snippets never establish body evidence."""
    from app.services.foreign_comparison_review import discovery_pair
    from app.services.standards_review import discovery_unit
    if pair:=discovery_pair(query):
        if re.search(r'\b(?:fact\s*sheet|physical\s+(?:parameters|data)|comparison\s+table|comparison\s+chart)\b',title,re.I):
            from app.services.question_planning import literal_subject
            text=title+' '+summary
            return 'comparison_table_hint' if all(literal_subject(pair[k],text) for k in ('subject','reference')) else 'structured_data_hint'
    if discovery_unit(query) and re.search(
        r'\b(?:SI units?|international system of units|guide for the use of the SI|units? of (?:measurement|volume)|measurement standards?|SI brochure)\b',title,re.I):
        return 'measurement_standard_hint'
    return None


def focused_discovery(query, title, summary):
    """Rank URL metadata separately from later original-body admission."""
    from app.services.foreign_comparison_review import discovery_pair
    from app.services.standards_review import discovery_unit, discovery_unit_hits
    from app.services.question_planning import literal_subject
    text=title+' '+summary
    pair,units=discovery_pair(query),discovery_unit(query)
    if not (pair or units):return None
    hint=discovery_document_hint(query,title,summary)
    mismatched=False
    if pair:
        hits=sum(literal_subject(pair[k],text) for k in ('subject','reference'))
        if pair['property']=='지름':
            attribute=bool(re.search(r'\bdiameters?\b|지름|직경',text,re.I))
            bases={m[1].casefold() for m in re.finditer(r'\b(mean|equatorial|polar)\s+diameter\b',text,re.I)}
            requested=pair.get('discovery_basis')
            mismatched=bool(requested and bases and requested not in bases)
            matching=bool(requested and requested in bases)
        else:
            attribute=bool(re.search(r'\bsurface\s+area\b|면적',text,re.I))
            matching=False
        scope=(4 if matching else 3) if hits==2 and attribute and not mismatched else (
            2 if hits==1 and attribute and not mismatched else 0)
    else:
        hits=discovery_unit_hits(units,text)
        scope=3 if hits==2 else 2 if hits==1 else 0
    return {'scope':scope,'hint':hint,
            'heading_only':bool(hint and scope<3 and not mismatched),
            'different_discovery_basis':mismatched}


def select_candidates(rows: list, query: str, limit: int, *, trusted_only=False, primary_only=False,
                      allow_same_host=False, strict_documents=False) -> tuple[dict, list, list]:
    candidates, rejected = {}, []
    from app.services.question_planning import literal_subject
    anchor_match=re.match(r'^"([가-힣A-Za-z][가-힣A-Za-z -]{0,54})"\s+',query)
    anchor=anchor_match[1] if anchor_match else None
    capital_lookup=re.match(r'^national capital of ',query,re.I)
    document_priority={'comparison_table_hint':2,'structured_data_hint':1,'measurement_standard_hint':2,None:0}
    def priority(r):
        return (r[6].get('scope',0),not r[6].get('different_discovery_basis'),document_priority[r[5]],
                document_rank(query,r[4]['_document_role']),r[0])
    for row in rows:
        if not isinstance(row, dict):
            continue
        checked = classify_url(row.get("url", ""))
        if not checked:
            rejected.append("HTTPS·공개 도메인·로그인/인증정보 조건 불충족")
            continue
        url, kind, host = checked
        title=str(row.get('title',''));summary=str(row.get('content',''))
        role=document_role(query,url,title,document_candidate(url,row))
        if strict_documents and role in {'background','index'}:
            rejected.append('요청한 원문 대신 배경·목록 문서: 파일 추출 제외')
            continue
        if capital_lookup and re.search(r'\b(?:capital expendi\w+|capital investment|private new capital)\b',title+' '+summary,re.I):
            rejected.append('국가 수도 검색과 무관한 자본·투자 결과: 추출 후보 제외')
            continue
        if anchor and not literal_subject(anchor,title+' '+summary):
            rejected.append('명시한 검색 대상이 제목·요약에 없음: 추출 후보 제외')
            continue
        if primary_only and kind not in {'government','academic'}:
            rejected.append('기관 원문 재검색: 공식·학술 출처가 아닌 URL은 제외')
            continue
        if trusted_only and kind=='web':
            rejected.append('공식 원문 재검색: 미검증 웹 출처를 자동 승격하지 않음')
            continue
        local = relevance_score(query, title+' '+summary)
        try:
            provider = float(row.get("score", 0))
            provider = min(1., max(0., provider)) if math.isfinite(provider) else 0.
        except (ValueError, TypeError):
            provider = 0.
        # Lower only focused institution discovery (.05/.25 -> .035/.20),
        # never a trust tier, selected-passage rule, or NLI threshold.
        focused=focused_discovery(query,title,summary) if primary_only and kind in {'government','academic'} else None
        was_below_default=local<.05 and provider<.25
        lower_band=bool(focused and focused['scope'] and (local>=.035 or provider>=.20))
        heading_slot=bool(focused and focused['heading_only'])
        # Two operands (or both conversion units) belong in the same
        # original. Do not spend remaining slots just to fill the quota.
        if focused and focused['scope']<3 and not heading_slot:
            rejected.append(FOCUSED_SCOPE_REJECTION)
            continue
        if was_below_default and not (lower_band or heading_slot):
            rejected.append("검색 결과의 질문 관련성 부족")
            continue
        from app.services.attribute_search import attribute_priority
        # Snippet attribute matches guide URL discovery only; snippets never
        # become evidence, confidence, or an answer.
        rank = .65 * provider + .35 * local + SOURCE_PRIORITY[kind] + .4*attribute_priority(
            query,str(row.get('title',''))+' '+str(row.get('content','')))
        if anchor and literal_subject(anchor,title):rank+=.25
        hint=(focused or {}).get('hint')
        record = (rank, url, kind, host, {**row,'_document_role':role}, hint, focused or {}, was_below_default)
        if url not in candidates or priority(record)>priority(candidates[url]):
            candidates[url] = record
    selected, details, hosts, host_public = {}, [], set(), {}
    ranked=sorted(candidates.values(),key=lambda r:r[1])
    ranked.sort(key=priority,reverse=True)
    # A named subject's own article precedes a broad article that merely lists
    # it. This is relevance, not truth; both source bodies still need validation.
    if anchor:
        ranked.sort(key=lambda r:not literal_subject(anchor,str(r[4].get('title',''))))
    # Reserve a discovery slot for a relevant, already classified publisher if
    # available. Unknown publishers remain candidates, not auto-trusted sources.
    primary=next((r for r in ranked if r[2] in {'government','academic'} and
        relevance_score(query,str(r[4].get('title',''))+' '+str(r[4].get('content','')))>=.12
        and (not anchor or literal_subject(anchor,str(r[4].get('title',''))))),None)
    trusted=primary or next((r for r in ranked if r[2]!='web' and
        (not anchor or literal_subject(anchor,str(r[4].get('title',''))))),None)
    if any(r[6] for r in ranked):
        # Use at most one of the EXISTING extraction slots to inspect a
        # relevant table/standard heading with a thin snippet.
        direct=[r for r in ranked if r[6].get('scope',0)>=3]
        headings=[r for r in ranked if r[6].get('heading_only')]
        head_count=max(1,limit-1) if limit>1 and headings else limit
        leaders=direct[:head_count]
        # Try all heading candidates if DNS/host dedupe rejects the first.
        ordered=[*leaders,*headings,*[r for r in ranked if r not in leaders and r not in headings]]
    else:
        ordered=([trusted] if trusted else [])+[r for r in ranked if r is not trusted]
        # Source reservation must not displace a requested document with an
        # education/index page; the previous ordering remains for other queries.
        ordered.sort(key=lambda r:document_rank(query,r[4]['_document_role']),reverse=True)
    used_heading_slot=False
    for rank, url, kind, host, row, hint, scope, relaxed in ordered:
        heading_slot=bool(scope.get('heading_only'))
        if heading_slot and used_heading_slot:
            continue
        canonical_host=host.removeprefix('www.')
        if canonical_host in hosts and not allow_same_host:
            rejected.append('www 별칭을 포함한 동일 호스트: 추출 슬롯 중복 제외')
            continue  # Host diversity is not proof of independent authorship.
        if host not in host_public:
            host_public[host]=public_host(host)
        if not host_public[host]:
            rejected.append("공개 IP 확인 실패 또는 내부/예약 주소")
            continue
        hosts.add(canonical_host)
        used_heading_slot=used_heading_slot or heading_slot
        selected[url] = row
        details.append({"url": url, "source_type": kind, "rank": round(rank, 4),
            'document_role':row['_document_role'],
            'document_type_hint':hint,
            'focused_scope_rank':scope.get('scope'),
            'below_default_relevance':relaxed,
            'heading_only_slot':heading_slot,
            "reason": "비교표·표준 문서 제목 확인 · 기존 추출 슬롯에서 본문 확인" if heading_slot else
                "요청한 대상과 속성이 검색 결과에 나타남 · 원문 확인 전" if scope.get('scope',0)>=3 else
                "관련 공식·학술 원문의 추출 후보 자리 확보" if primary is not None and url==primary[1] else
                "질문 관련성 + 출처 유형 우선순위 + www 별칭을 제외한 호스트 다양성",
            'discovery_subject_match':('title' if literal_subject(anchor,str(row.get('title',''))) else 'summary') if anchor else 'unassessed'})
        if len(selected) >= limit:
            break
    return selected, rejected, details


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # Never forward the secret bearer token to another host.


def _post(endpoint: str, payload: dict) -> dict:
    if endpoint not in {"search", "extract"}:
        raise ValueError("Unknown Tavily endpoint")
    request = Request("https://api.tavily.com/" + endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": "Bearer " + settings.tavily_api_key,
                 "Content-Type": "application/json"}, method="POST")
    with build_opener(_NoRedirect()).open(request, timeout=22) as response:
        raw = response.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError("ResponseTooLarge")
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ValueError("InvalidProviderResponse")
        return result


def _credits(payload: dict) -> float:
    try:
        value = float(payload.get("usage", {}).get("credits", 0))
        return value if math.isfinite(value) and value >= 0 else 0
    except (ValueError, TypeError, AttributeError):
        return 0


def parse_bodies(payload: dict, discovered: dict, query: str, top_k: int, *, diagnostics=None, review_rank=None, clause_selector=None) -> list[ExternalEvidence]:
    from app.services.classification_relevance import subject_definition_text
    from app.services.classification_candidates import subject_relation_context
    from app.services.completion_policy import evidence_quality_reason
    from app.services.foreign_comparison_review import discovery_pair, comparison_binding
    from app.services.standards_review import discovery_unit, english_unit_review
    from app.services.structured_adoption import allowed_scoped_original
    from app.services.official_clause import standard_binding,STANDARD_SCAN_CHARS
    from app.services.causal_scope import foreign_causal_faq_windows
    pair=discovery_pair(query)
    unit_pair=discovery_unit(query)
    anchor=re.match(r'^"([가-힣A-Za-z][가-힣A-Za-z -]{0,54})"\s+',query)
    items = []
    seen = set()
    for row in payload.get("results", []):
        if not isinstance(row, dict):
            continue
        checked = classify_url(row.get("url", ""))
        # Fail closed on returned URLs not in the selected extraction batch.
        if not checked or checked[0] not in discovered or checked[0] in seen:
            continue
        url, kind, publisher = checked
        seen.add(url)
        body = row.get("raw_content")
        if not isinstance(body,str):continue
        title = str(discovered[url].get("title") or publisher)[:220]
        role=document_role(query,url,title,document_candidate(url,discovered[url]))
        if role=='background':
            continue
        def foreign_comparison(text):
            if (not (pair or unit_pair) or kind not in {'government','academic'} or
                    not allowed_scoped_original(text,url,title,comparison_table=bool(pair))):
                return None
            return comparison_binding(pair,text) if pair else english_unit_review(unit_pair,text)
        requirements = question_requirements(query)
        def short_primary_passage(text):
            return (kind in {'government','academic'} and len(text.strip())>=24
                and text.strip().endswith(('.', '。'))
                and not needs_language_review(query,text)
                and not evidence_quality_reason(text,url,'body',title)
                and any(focus_matches(req,text) for req in requirements))
        short_definition=(len(body.strip())<60 and bool(anchor) and kind!='web'
            and subject_definition_text(anchor[1],body)
            and not evidence_quality_reason(body,url,'body',title))
        if len(body.strip())<60 and not valid_markdown_table(body) and not short_definition and not short_primary_passage(body) and not foreign_comparison(body):
            continue  # Never fall back to `content`, title, or generated `answer`.
        # Preserve source text, split out of noncontiguous provider chunk markers.
        bounded_body=complete_prefix(body,100_000)
        # Inspect numbered sections before generic clipping/paragraph splitting.
        # Only an exact registered publisher document gets this wider scan.
        issuer_bound=bool(clause_selector and standard_binding(query,url,title))
        clause_body=complete_prefix(body,STANDARD_SCAN_CHARS) if issuer_bound else bounded_body
        gaps=r"\s*\[\s*(?:\.\.\.|…)\s*\]\s*"
        body_parts=re.split(gaps,clause_body,maxsplit=32)
        faq_review=[]
        if not issuer_bound and kind in {'government','academic'} and re.search(r'원인|인과|발생 원리|\bcaus(?:e|al|ed|es)\b',query,re.I):
            # Only untouched full provider bodies expose a reliable FAQ boundary.
            # Each question/answer stays contiguous and is re-bound to the
            # original question only later, on the review-only route.
            if bounded_body==body:
                faq_review=foreign_causal_faq_windows(body,limit=2)
        clause_checks=[]; clauses=[]
        for index,part in enumerate(body_parts[:14]):
            if not clause_selector:break
            details={}
            if issuer_bound:
                complete=index==len(body_parts)-1 and clause_body==body
                clause=clause_selector(query,url,title,part,terminal_complete=complete,diagnostics=details)
                clause_checks.append({**details,'terminal_complete':complete})
            else:
                clause=clause_selector(query,url,title,part)
            if clause and not evidence_quality_reason(clause,url,'body',title):
                clauses.append(clause)
        clauses=list(dict.fromkeys(clauses))
        ambiguous=issuer_bound and (len(clauses)>1 or any(row.get('status')=='ambiguous_sections' for row in clause_checks))
        if ambiguous:clauses=[]  # don't choose between disconnected matches
        clean_passages = [p for part in re.split(gaps, bounded_body)
                    for run in content_runs(part) for p in split_passages(run) if not links_only(p)]
        if issuer_bound:
            # Generic sentence splits can detach an exception or erase evidence
            # of clipping. Never let such children masquerade as intact clauses
            # during later ranking or revalidation. Ordinary background stays.
            clean_passages=[p for p in clean_passages if p in clauses or not clause_selector(query,url,title,p)]
        # Preserve up to two original definitions BEFORE the top-passage cut.
        # These are discovery context, not answers or inferred class exclusions.
        definitions=list(dict.fromkeys(s for s in clean_passages
            if anchor and kind!='web' and subject_definition_text(anchor[1],s)
            and not evidence_quality_reason(s,url,'body',title)))
        definitions.sort(key=len)
        # Only classification-oriented discovery with an explicit copied anchor.
        # Preserve whole paragraphs (including caveats); no sentence extraction
        # to create convenient proof, no added API request or body-budget growth.
        relations=list(dict.fromkeys(s for s in clean_passages
            if anchor and re.search(r'분류',query) and subject_relation_context(anchor[1],s)
            and not evidence_quality_reason(s,url,'body',title)))
        relations.sort(key=len)
        scoped_windows={p:b for p in clean_passages if (b:=foreign_comparison(p))}
        passages=[p for p in clean_passages if len(p.strip())>=30 or short_primary_passage(p) or p in scoped_windows]
        introductions=passages[:2]
        passages.sort(key=lambda p: 2 * max((focus_score(r, p) for r in requirements), default=0)
                      + relevance_score(query, p)+requested_value_bonus(query,p), reverse=True)
        # Keep the old introduction context as well as new definition slots.
        # Otherwise adding recall could silently evict scope/limitation prose.
        direct_primary=[p for p in passages if kind in {'government','academic'}
                        and not needs_language_review(query,p)
                        and not evidence_quality_reason(p,url,'body',title)
                        and any(focus_matches(req,p) for req in requirements)]
        foreign_windows=[(p,scoped_windows[p]) for p in passages if p in scoped_windows]
        foreign_windows.sort(key=lambda row:(row[1]['status'] in {'comparable_basis_and_unit','unit_pair_and_base_quantity'},
                                             row[1].get('subject_count',0)),reverse=True)
        reserved_foreign=[p for p,_ in foreign_windows[:2]]
        review_reserves=sorted(((score,p) for p in passages if (score:=review_rank(query,url,title,p)) is not None),
                               key=lambda row:row[0],reverse=True)[:2] if review_rank else []
        kept=list(dict.fromkeys([*clauses[:2],*faq_review,*(p for _,p in review_reserves),*reserved_foreign,*definitions[:2],*introductions,*relations[:2],*direct_primary[:2],*passages[:8]]))[:10]
        if isinstance(diagnostics,list):
            diagnostics.append({'url':url,'source_type':kind,'raw_body_sha256':hashlib.sha256(body.encode('utf-8')).hexdigest(),
                'raw_body_chars':len(body),'bounded_body_chars':len(bounded_body),
                'clean_passages':len(clean_passages),'length_eligible_passages':len(passages),'returned_passages':len(kept),
                'definition_windows_found':len(definitions),'definition_windows_reserved':len(definitions[:2]),
                'relation_windows_found':len(relations),'relation_windows_reserved':len(relations[:2]),
                'relation_priority_is_truth':False,'primary_direct_windows_reserved':len(direct_primary[:2]),
                'foreign_comparison_windows_reserved':len(reserved_foreign),
                **({'foreign_causal_faq_windows_reserved':len(faq_review)} if faq_review else {}),
                 **({'issuer_clause_scan':{'ambiguous':ambiguous,'selected_windows':len(clauses),
                     'parts_inspected':len(clause_checks),'scan_clipped':clause_body!=body,'parts':clause_checks}} if issuer_bound else {}),
                'short_body_definition_exception':bool(short_definition),
                'definition_subject':anchor[1] if anchor else None,'truth_judgment':False})
        for passage in kept:
            items.append(ExternalEvidence(title=title, url=url, text=passage,
                score=round(relevance_score(query, passage), 4), source_type=kind,
                publisher="Tavily 본문 · " + publisher, content_kind="body",
                published_at=discovered[url].get("published_date") or None,
                requires_language_review=passage in faq_review or needs_language_review(query, passage)))
        if len(seen) >= top_k:
            break
    return items


def _search_network(query: str, top_k: int, excluded: tuple, depth: str, page_limit: int, *, skip_urls=()) -> TavilyResult:
    audit = {"provider": "tavily", "policy": "broad-priority-v1", "search_requests": 0, "extract_requests": 0,
             "reported_credits": 0, "allowed_urls": [], "rejected_urls": [],
             "failed_urls": [], "body_passages": 0,
             'extraction_policy':'full-body-markdown-clean-context-v23'}
    bundled_items=[]
    try:
        audit["search_requests"] = 1
        if query.endswith(OFFICIAL_RECALL_SUFFIX):
            return _official_recall_raw(query.removesuffix(OFFICIAL_RECALL_SUFFIX), min(top_k,page_limit), audit)
        # Reuse the existing bounded repair request, not an additional loop.
        primary_only=query.endswith(' 기관 원문')
        trusted_only=query.endswith(' 공식 원문') or primary_only
        provider_query = query.removesuffix(' 공식 원문').removesuffix(' 기관 원문').strip() if trusted_only else query
        doc_intent=requested_document(query)
        discovery={"query": discovery_query(provider_query or query), "topic": "general",
            "search_depth": depth,
            "max_results": 10, "include_answer": False, "include_raw_content": 'markdown' if doc_intent else False,
            "include_usage": True, "auto_parameters": False}
        if trusted_only:
            discovery['include_domains']=(['act.gov.au','nca.gov.au','australia.gov.au','studyaustralia.gov.au']
                if re.fullmatch(r'national capital of Australia',provider_query,re.I) else trusted_discovery_domains(primary_only=primary_only))
        if excluded:discovery['exclude_domains']=list(excluded)
        audit['excluded_publisher_groups']=list(excluded)
        audit['discovery_profile']='primary-publisher-retry' if primary_only else 'trusted-publisher-repair' if trusted_only else 'broad'
        audit['domain_filter_policy']='concrete-publisher-domains-v23.1' if trusted_only else 'none'
        audit['provider_query']=discovery['query'];audit['document_intent']=requested_document(query)
        search = _post("search", discovery)
        if excluded:
            search={**search,'results':[row for row in search.get('results',[]) if isinstance(row,dict) and
                (checked:=classify_url(row.get('url',''))) and not any(
                    checked[2]==domain or checked[2].endswith('.'+domain) for domain in excluded)]}
        audit["reported_credits"] += _credits(search)
        limit = min(top_k, page_limit)
        rows=search.get("results", [])
        links=document_link_candidates(query,rows)
        rows=[*rows,*links]
        audit['discovered_file_links']=len(links)
        audit['primary_pages_found']=len({parsed[0] for row in rows if isinstance(row,dict)
            and (parsed:=classify_url(row.get('url',''))) and parsed[1] in {'government','academic'}})
        if skip_urls:
            held=set(skip_urls)
            removed=set()
            kept=[]
            for row in rows:
                checked=classify_url(row.get('url','')) if isinstance(row,dict) else None
                if checked and checked[0] in held:
                    removed.add(checked[0])
                else:
                    kept.append(row)
            audit['previous_extract_failures_skipped']=sorted(removed)
            audit['extraction_recovery']='replace_failed_url_in_existing_batch'
            rows=kept
        discovered, rejected, details = select_candidates(rows, query, limit,trusted_only=trusted_only,primary_only=primary_only)
        audit["rejected_urls"] = rejected
        audit['focused_scope_rejections']=rejected.count(FOCUSED_SCOPE_REJECTION)
        audit["selected_sources"] = details
        audit["search_candidates"] = len(search.get("results", []))
        audit["allowed_urls"] = list(discovered)
        audit['primary_pages_with_body']=0 if not discovered else None
        if not discovered:
            return TavilyResult(diagnostics=audit)
        if doc_intent:
            bundled_items=parse_bodies(search,discovered,query,limit)
        present={item.url for item in bundled_items}
        pending={url:row for url,row in discovered.items() if url not in present}
        audit['bundled_body_pages']=len(present)
        audit['primary_pages_with_body']=len({i.url for i in bundled_items if i.source_type in {'government','academic'}})
        audit['body_passages']=len(bundled_items)
        if not pending:
            return TavilyResult(items=bundled_items,diagnostics=audit)
        audit['extract_requests']=1
        document_urls=[url for url,row in pending.items() if document_candidate(url,row)]
        # For ordinary search this is the existing extraction request, not a retry.
        audit['document_urls_in_extract']=document_urls
        audit['extract_depth']='advanced' if document_urls else 'basic'
        extracted = _post("extract", {"urls": list(pending), "extract_depth": audit['extract_depth'],
            "format": "markdown",
            "timeout": 12, "include_usage": True})
        audit["reported_credits"] += _credits(extracted)
        audit['body_truncated_urls']=[r.get('url') for r in extracted.get('results',[])
            if isinstance(r,dict) and len(str(r.get('raw_content') or ''))>100_000]
        audit['body_clip_boundary']='complete_sentence_or_paragraph'
        audit["failed_urls"] = [r.get("url") for r in extracted.get("failed_results", [])
            if isinstance(r, dict) and r.get("url") in discovered]
        audit['body_selection']=[]
        items = [*bundled_items,*parse_bodies(extracted, pending, query, limit,diagnostics=audit['body_selection'])]
        audit['primary_pages_with_body']=len({i.url for i in items if i.source_type in {'government','academic'}})
        audit["body_passages"] = len(items)
        return TavilyResult(items=items, diagnostics=audit)
    except HTTPError as error:
        # Don't read or expose error bodies; no unbounded retries on quota failures.
        _record_failure(error.code)
        audit.update(http_status=error.code,availability=provider_status().get('availability'))
        raise _SearchFailure(TavilyResult(items=bundled_items,error=f"HTTP {error.code}", diagnostics=audit)) from None
    except (URLError, TimeoutError, ValueError, TypeError) as error:
        raise _SearchFailure(TavilyResult(items=bundled_items,error=type(error).__name__, diagnostics=audit)) from None


def is_official_review_url(url):
    checked=classify_url(url)
    return bool(checked and (checked[1] in {'government','academic'} or any(
        checked[2]==domain or checked[2].endswith('.'+domain) for domain in OFFICIAL_REVIEW_DOMAINS)))


def official_discovery_scope(query):
    """Route a limited request to the publishers responsible for the topic.

    When no authority can be inferred, retain the broad institutional pool.
    This scopes discovery only; the original broad search remains untouched.
    """
    if (re.search(r'\b(?:comet|asteroid|spacecraft|satellite|planet|lunar|orbiter|space probe)\b|혜성|소행성|우주선|인공위성',query,re.I)
            and re.search(r'\b(?:land\w*|launch\w*|mission|flyby|enter\w*)\b|착륙|발사|탐사|접근',query,re.I)):
        return 'mission-agencies', list(SPACE_MISSION_PUBLISHERS)
    if 'official rules' in query.lower() and len(sports:=sport_names(query))==1:
        return 'sport-rule-publishers',list(SPORTS[next(iter(sports))][1])
    from app.services.official_clause import standard_domains
    if domains:=standard_domains(query):return 'named-standard-publishers',list(domains)
    return 'broad-institutions',list(dict.fromkeys([*OFFICIAL_REVIEW_DOMAINS,*trusted_discovery_domains(primary_only=True)]))


def _official_recall_raw(query, limit, audit):
    from app.services.official_review_rank import review_rank
    from app.services.official_clause import official_window,constrained_standard,standard_binding,standard_catalog_entry
    catalog=standard_catalog_entry(query)
    strict=constrained_standard(query) or bool(catalog)
    def scoped_rank(query,url,title,text):
        if official_window(query,url,title,text):return 4+relevance_score(query,text)
        if strict:return None
        context=bound_title(query,url,title)
        return review_rank(query,context,text) if context is not None else None
    scope,domains=official_discovery_scope(query)
    provider_query=discovery_query(query)
    data=_post('search',{'query':provider_query,'topic':'general','search_depth':'basic','max_results':10,
        'include_domains':domains,'include_raw_content':'markdown','include_answer':False,
        'include_usage':True,'auto_parameters':False})
    rows=[r for r in data.get('results',[])[:10] if isinstance(r,dict)]
    def within_scope(row):
        url=row.get('url','')
        if not is_official_review_url(url):return False
        checked=classify_url(url)
        return scope=='broad-institutions' or any(checked[2]==d or checked[2].endswith('.'+d) for d in domains)
    official=[r for r in rows if within_scope(r)]
    linked=[r for r in document_link_candidates(query,official) if within_scope(r)]
    raw_rows=[r for r in official if isinstance(r.get('raw_content'),str) and r['raw_content'].strip()]
    # Check all bounded documents before limiting hosts; a first page with
    # missing/irrelevant prose must not hide a second document on that host.
    discovered,rejected,details=select_candidates(raw_rows,query,10,allow_same_host=True)
    clause_diagnostics=[]
    parsed=parse_bodies({'results':raw_rows},discovered,query,10,
        diagnostics=clause_diagnostics,review_rank=scoped_rank,clause_selector=official_window)
    by_url={}
    for item in parsed:
        by_url.setdefault(item.url,[]).append(item)
    def rank(url):
        return max((score for item in by_url[url] if (score:=scoped_rank(query,url,item.title,item.text)) is not None),default=-1)
    bundled_pages=len(by_url)
    file_audit={'status':'not_needed','candidate_urls':[],'body_pages':0}
    catalog_audit={'url':catalog['url'],'status':'not_needed','url_is_evidence':False} if catalog else None
    credits=_credits(data)
    error_name=None
    if not any(rank(url)>=0 for url in by_url):
        file_rows=[row for row in [*official,*linked] if (checked:=classify_url(row.get('url',''))) and
            (standard_binding(query,checked[0],str(row.get('title') or '')) if strict else
             document_candidate(checked[0],row) and bound_title(query,checked[0],str(row.get('title') or '')) is not None)]
        # A file on the same host may carry the only usable text. Check at most
        # two relevant safe URLs, with one additional batched provider request.
        reserved={}
        if catalog and (checked:=classify_url(catalog['url'])) and within_scope(catalog) and standard_binding(query,checked[0],catalog['title']):
            if public_host(checked[2]):
                # Use the already returned spelling when it differs only in the
                # trailing slash. Keep one slot for the approved publisher lead.
                match=next((r for r in file_rows if (actual:=classify_url(r.get('url','')))
                            and actual[0].rstrip('/')==checked[0].rstrip('/')),None)
                url=classify_url(match['url'])[0] if match else checked[0]
                reserved[url]={**(match or catalog),'url':url}
                catalog_audit.update(status='included_in_existing_extract_batch',requested_url=url,
                                     discovered_in_search=bool(match))
            else:
                catalog_audit['status']='public_host_check_failed'
        remaining=[row for row in file_rows if classify_url(row['url'])[0].rstrip('/') not in {url.rstrip('/') for url in reserved}]
        discovered_files,file_rejected,_=select_candidates(remaining,query,2-len(reserved),allow_same_host=True,
            strict_documents=not strict) if remaining else ({},[],[])
        file_candidates={**reserved,**discovered_files}
        file_audit['routing_rejections']=file_rejected
        if file_candidates:
            file_audit.update(status='no_usable_body',candidate_urls=list(file_candidates))
            audit['extract_requests']=1
            try:
                extracted=_post('extract',{'urls':list(file_candidates),'extract_depth':'advanced',
                    'format':'markdown','timeout':16,'include_usage':True})
                credits+=_credits(extracted)
                # Tavily may normalize the trailing slash on the requested
                # catalog URL. Never accept a different host, path or edition.
                extraction_candidates=dict(file_candidates)
                for row in extracted.get('results',[]):
                    if isinstance(row,dict) and (returned:=classify_url(row.get('url',''))):
                        for req,metadata in reserved.items():
                            if returned[0].rstrip('/')==req.rstrip('/'):
                                extraction_candidates[returned[0]]=metadata
                file_items=parse_bodies(extracted,extraction_candidates,query,2,
                    diagnostics=clause_diagnostics,review_rank=scoped_rank,clause_selector=official_window)
                recovered={}
                for item in file_items:
                    recovered.setdefault(item.url,[]).append(item)
                for url,parts in recovered.items():
                    existing={item.text for item in by_url.get(url,[])}
                    by_url[url]=[*by_url.get(url,[]),*(item for item in parts if item.text not in existing)]
                if recovered:file_audit.update(status='body_recovered',body_pages=len(recovered))
                file_audit['failed_urls']=[row['url'] for row in extracted.get('failed_results',[])
                    if isinstance(row,dict) and row.get('url') in file_candidates]
            except HTTPError as error:
                _record_failure(error.code)
                file_audit.update(status='extract_error',http_status=error.code)
                error_name=f'HTTP {error.code}'
            except (URLError,TimeoutError,ValueError,TypeError) as error:
                file_audit.update(status='extract_error',error=type(error).__name__)
                error_name=type(error).__name__
        else:
            file_audit['status']='no_eligible_file'
    def canonical(url):
        return strict and any(standard_binding(query,url,item.title) for item in by_url[url])
    ranks={url:rank(url) for url in by_url}
    winners=[]; hosts=set()
    for url in sorted(by_url,key=lambda u:(canonical(u),ranks[u]),reverse=True):
        host=classify_url(url)[2].removeprefix('www.')
        if host not in hosts:
            winners.append(url);hosts.add(host)
        if len(winners)>=limit:break
    items=[item for url in winners for item in (sorted(by_url[url],key=lambda item:
        scoped_rank(query,url,item.title,item.text) or -1,reverse=True) if canonical(url) else by_url[url])]
    audit.update(discovery_profile='bounded-official-raw-v121',authority_scope=scope,authority_domains=domains,
        provider_query=provider_query,document_intent=requested_document(query),discovered_file_links=len(linked),
        extraction_policy='bundled-raw-markdown-plus-bounded-document-extract',document_fallback=file_audit,
        search_candidates=len(rows),primary_pages_found=len({r.get('url') for r in official}),
        primary_pages_with_body=len(by_url),body_passages=len(items),
        bundled_body_urls=len(raw_rows),bundled_body_pages=bundled_pages,final_body_urls=winners,
        allowed_urls=list(discovered),rejected_urls=rejected,selected_sources=details,
        reported_credits=credits,**({'canonical_catalog':catalog_audit} if catalog_audit else {}),
        **({'canonical_urls_with_body':[u for u in by_url if canonical(u)],
            'canonical_urls_retained':[u for u in winners if canonical(u)],
             'canonical_urls_with_matching_clause':[u for u in by_url if canonical(u) and ranks[u]>=0],
             'canonical_clause_scans':[{'url':row['url'],**row['issuer_clause_scan']}
                for row in clause_diagnostics if 'issuer_clause_scan' in row]} if strict else {}))
    return TavilyResult(items=items,error=error_name if not items else None,diagnostics=audit)


def _blocked_result():
    state=provider_status()
    if state['availability']!='not_probed':
        return TavilyResult(error=f"HTTP {state['http_status']}",diagnostics={
            'provider':'tavily',**state,'circuit_open':True,'search_requests':0,'extract_requests':0,
            'reported_credits':0,'body_passages':0,'cache_hit':False,
            'note':'외부 서비스 장애가 확인되어 추가 유료 요청을 일시 중단했습니다.'})
    return None


def _search_cached(query: str, top_k: int, hour: int | None = None, excluded: tuple = (), *, skip_urls=()) -> TavilyResult:
    """Success cache before circuit breaker, with one owner per concurrent key.

    ``hour`` is a private legacy argument, no longer a cache boundary. Explicit
    monotonic TTL prevents stale hits and needless refetch at the hour boundary.
    """
    global _success_cache_bytes
    depth = settings.tavily_search_depth if settings.tavily_search_depth in {'basic', 'advanced'} else 'basic'
    page_limit = max(1, min(settings.tavily_max_pages, 3))
    # Account/settings changes cannot reuse a different request's evidence.
    # The credential fingerprint is internal and is never put in diagnostics.
    account = hashlib.sha256((settings.tavily_api_key or '').encode('utf-8')).digest()
    key = (query, top_k, excluded, depth, page_limit, account, skip_urls)
    with _cache_lock:
        now = time.monotonic()
        for old_key, entry in list(_success_cache.items()):
            if now - entry[0] >= SEARCH_CACHE_TTL_SECONDS or now < entry[0]:
                _success_cache.pop(old_key)
                _success_cache_bytes -= entry[2]
        cached = _success_cache.get(key)
        if cached:
            _success_cache.move_to_end(key)
            return _without_new_usage(cached[1], cache_hit=True, age=now-cached[0])
        flight = _search_flights.get(key)
        owner = flight is None
        generation = _cache_generation
        if owner:
            flight = _SearchFlight()
            _search_flights[key] = flight

    if not owner:
        # No second paid request on an impatient concurrent caller. The owner
        # may still complete; a local wait timeout is not evidence absence.
        if not flight.ready.wait(60):
            return TavilyResult(error='SearchInProgress', diagnostics={
                'provider':'tavily','shared_in_flight':True,'search_requests':0,
                'extract_requests':0,'reported_credits':0,'cache_hit':False})
        return _without_new_usage(flight.result)

    result = None
    try:
        result = _blocked_result()
        if result is None:
            try:
                options={'skip_urls':skip_urls} if skip_urls else {}
                result = _search_network(query, top_k, excluded, depth, page_limit, **options)
            except _SearchFailure as error:
                result = error.result
            fetched_at = time.time()
            result.diagnostics.update(cache_hit=False,
                original_usage=_request_usage(result),
                fetched_at=datetime.fromtimestamp(fetched_at, timezone.utc).isoformat(),
                cache_ttl_seconds=SEARCH_CACHE_TTL_SECONDS)
            if result.items and not result.error:
                result.diagnostics['cache_expires_at'] = datetime.fromtimestamp(
                    fetched_at + SEARCH_CACHE_TTL_SECONDS, timezone.utc).isoformat()
                _cache_result(result, key, generation)
        return deepcopy(result)
    finally:
        with _cache_lock:
            flight.result = deepcopy(result) if result is not None else TavilyResult(
                error='SearchInterrupted', diagnostics={'provider':'tavily',
                'search_requests':0,'extract_requests':0,'reported_credits':0})
            if _search_flights.get(key) is flight:
                _search_flights.pop(key)
            flight.ready.set()


# Keep the existing local/test reset hook without caching exceptions or misses.
_search_cached.cache_clear = _clear_search_cache


def search_tavily(query: str, top_k: int = 2, *, exclude_domains=(), skip_urls=()) -> TavilyResult:
    if not settings.tavily_enabled or not settings.tavily_api_key:
        return TavilyResult(diagnostics={"provider": "tavily", "status": "not_configured"})
    excluded=tuple(sorted({d for d in exclude_domains if isinstance(d,str) and
        re.fullmatch(r'[a-z0-9-]+(?:\.[a-z0-9-]+)+',d)}))[:4]
    clean=tuple(sorted({row[0] for url in skip_urls if isinstance(url,str) and (row:=classify_url(url))}))[:6]
    return _search_cached(query.strip()[:1200], max(1, min(top_k, 3)), excluded=excluded,skip_urls=clean)


def extract_cited_origins(query, leads):
    """One bounded extraction batch; links themselves never count as evidence."""
    audit={'provider':'tavily','purpose':'cited-origin','extract_requests':0,'reported_credits':0,
        'allowed_urls':[],'body_passages':0}
    if not settings.tavily_enabled or not settings.tavily_api_key:
        return TavilyResult(diagnostics={**audit,'status':'not_configured'})
    state=provider_status()
    if state['availability']!='not_probed':
        return TavilyResult(error=f"HTTP {state['http_status']}",diagnostics={**audit,**state,'circuit_open':True})
    discovered={}
    for lead in leads[:2]:
        checked=classify_url(lead.get('url',''))
        if not checked or checked[1]=='web':continue
        url,kind,host=checked
        if re.search(r'(?:^|&)(?:url|redirect|next|target|return|callback)=',urlsplit(url).query,re.I):continue
        if public_host(host):discovered[url]={'title':host}
    if not discovered:return TavilyResult(diagnostics=audit)
    audit['allowed_urls']=list(discovered);audit['extract_requests']=1
    try:
        depth='advanced' if any(document_candidate(url,row) for url,row in discovered.items()) else 'basic'
        audit['extract_depth']=depth
        raw=_post('extract',{'urls':list(discovered),'extract_depth':depth,'format':'markdown',
            'timeout':12,'include_usage':True})
        audit['reported_credits']=_credits(raw)
        items=parse_bodies(raw,discovered,query,2);audit['body_passages']=len(items)
        return TavilyResult(items=items,diagnostics=audit)
    except HTTPError as error:
        _record_failure(error.code)
        return TavilyResult(error=f'HTTP {error.code}',diagnostics={**audit,'http_status':error.code})
    except (URLError,TimeoutError,ValueError,TypeError) as error:
        return TavilyResult(error=type(error).__name__,diagnostics=audit)
