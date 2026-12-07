"""Evidence eligibility and bounded recovery policy. Never supplies factual answers."""
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit
from app.services.passage_quality import navigation_only,valid_markdown_table,valid_key_value_table,structural_nonbody,rhetorical_evidence_reason


def evidence_quality_reason(text, url='', kind='body', title=''):
    if kind not in {'body', 'abstract'}:
        return '제목·검색 요약·서지 메타데이터는 직접 근거가 아님'
    text = text.strip()
    from app.services.disambiguation import disambiguation_listing
    if disambiguation_listing(text):
        return '동음이의 후보 목록: 같은 이름의 대상 구분이 먼저 필요함'
    if reason := rhetorical_evidence_reason(text):
        return reason
    lines=[line.strip() for line in text.splitlines() if line.strip()]
    if lines and all(navigation_only(line) for line in lines):
        return '본문 없는 제목·이미지·목차·메뉴 묶음'
    if re.search(r'<(?:table|tr|td|th)\b|rowspan|colspan',text,re.I):
        return '복잡한 HTML 표: 열·행 대응을 검증할 수 없어 자동 사용 보류'
    if navigation_only(text) or any(navigation_only(line) and not structural_nonbody(line)
                                  for line in text.splitlines() if line.strip()):
        return '메뉴·바로가기·공유·푸터 UI는 사실 근거가 아님'
    if re.match(r'^(?:원본 주소|숨은 분류|분류:|전거 통제)',text):
        return '백과 관리·분류 정보는 본문 근거가 아님'
    if (text.startswith('|') and all(line.lstrip().startswith('|') for line in text.splitlines() if line.strip())
            and not (valid_markdown_table(text) or valid_key_value_table(text))):
        return '열 제목 없는 표 조각: 날짜·속성 대응을 확인할 수 없음'
    if len(text) < 8 or re.search(r'\b[A-Z]\.$', text) or text.endswith(('?', '？')):
        return '불완전한 문장·질문 제목 제외'
    if text == title.strip() and title:
        return '본문 없이 제목만 확보한 자료 제외'
    if re.match(r'^\[[^]]+\]', text) and ('…' in text or not re.search(r'입니다|이다|되었|있습니다', text)):
        return '기사 제목을 본문으로 사용하지 않음'
    host = (urlsplit(url).hostname or '').lower()
    if host in {'youtu.be', 'youtube.com', 'www.youtube.com'}:
        return '영상 설명·제목은 검증 가능한 본문으로 사용하지 않음'
    return None


def source_tier(item):
    """Source type is a heuristic, not proof of factual reliability."""
    url = item.get('source_url') or item.get('url') or ''
    host = (urlsplit(url).hostname or '').lower()
    if '/reporterView' in url or host.endswith(('a-ha.io', 'reddit.com', 'quora.com', 'youtube.com')):
        return 0
    if item.get('source_type') in {'government', 'academic'}:
        return 3
    if item.get('source_type') == 'encyclopedia':
        return 2
    if item.get('source_type') == 'news':
        return 1
    from app.services.publisher_registry import balanced_policy
    if balanced_policy():
        # Reclassify stored/other-adapter web rows too, using the SAME validated
        # URL classifier as fresh Tavily bodies. No network request here.
        from app.services.tavily_search import classify_url
        checked=classify_url(url)
        if checked:
            return {'government':3,'academic':3,'encyclopedia':2,'news':1}.get(checked[1],0)
    return 0


def effective_source_type(item):
    """Preserve declared types; normalize legacy web rows without mutating them."""
    kind=item.get('source_type')
    if kind not in {None,'web'} or source_tier(item)==0:
        return kind
    from app.services.tavily_search import classify_url
    checked=classify_url(item.get('source_url') or item.get('url') or '')
    return checked[1] if checked else kind


def source_rejection_reason(item):
    url=item.get('source_url') or item.get('url') or ''
    host=(urlsplit(url).hostname or '').lower()
    if '/reporterView' in url or host.endswith(('a-ha.io','reddit.com','quora.com','youtube.com')):
        return 'Q&A·이용자 기고·영상 자료: 단독 자동 판정 근거로 사용하지 않음'
    return '출처 유형 미검증: 신뢰할 수 있는 원출처를 추가 확보해야 함 (내용이 거짓이라는 뜻은 아님)'


def primary_body(item):
    """Only government/academic body can use the narrowly relaxed recall filters."""
    return (item.get('content_kind') == 'body' and source_tier(item) >= 3
            and effective_source_type(item) in {'government', 'academic'})


def retrieval_failure_note(rows, *, answer_available=False):
    """Explain the actual failed stage; never turn infrastructure failure into truth."""
    if any(r.get('status')=='planning_error' for r in rows):
        if answer_available:
            return '일부 질문 분석에 실패했습니다. 표시한 답변은 보존했으며, 확인하지 못한 범위는 사람이 검토해야 합니다.'
        return '질문 분석 API 처리에 실패하여 검색과 답변 생성을 중단했습니다. API 상태를 확인해 주세요. 근거 부족이나 거짓 판정이 아닙니다.'
    if any(r.get('infrastructure_blocked') for r in rows):
        if answer_available:
            return '외부 검색 오류로 일부 원문을 확인하지 못했습니다. 표시한 답변은 보존했으며 자동 검증 완료는 아닙니다.'
        return '외부 검색 API 오류로 원문 검색을 마치지 못했습니다. 요청 형식·권한·할당량을 확인해야 하며, 근거가 없거나 주장이 거짓이라는 판정은 아닙니다.'
    if any(r.get('semantic_relevance',{}).get('status')=='failed'
           for r in rows if r.get('semantic_relevance')):
        if answer_available:
            return '일부 관련 문장을 선별하지 못했습니다. 표시한 답변은 보존했으며, 근거와 답변 범위를 사람이 검토해야 합니다.'
        return '관련 문장 선택 처리에 실패하여 답변을 생성하지 않았습니다. API 오류 또는 응답 형식을 확인해야 합니다. 근거가 없다는 판정은 아닙니다.'
    if not answer_available and any(r.get('status')=='clause_scope_mismatch' for r in rows) and not any(r.get('selected') for r in rows):
        return '관련 자료는 찾았지만 요청한 등급과 적용 대상이 같은 표준 조항을 확인하지 못했습니다. 다른 조건의 수치로 답변하지 않았습니다.'
    if any(r.get('status')=='source_policy_blocked' and not r.get('recovered_by_primary_origin') for r in rows):
        if answer_available:
            return '답변은 표시했지만 출처를 충분히 검증하지 못했습니다. 신뢰할 수 있는 원출처를 확인하기 전에는 자동 검증 완료가 아닙니다.'
        return '관련 문장은 찾았지만 출처 유형을 검증하지 못해 답변을 생성하지 않았습니다. 신뢰할 수 있는 원출처가 필요합니다.'
    return ''


def direct_claim_reason(claim, text):
    from app.services.question_coverage import question_requirements, focus_matches
    from app.services.verification_policy import comparison_guard
    from app.services.reference_sources import contains_subject
    if not contains_subject(claim, text):
        return '다른 대상 또는 대상명이 없는 근거'
    if reason := comparison_guard(claim, text):
        return reason
    requirements = question_requirements(claim)
    if requirements and not any(focus_matches(r, text) for r in requirements):
        return '주장 속성을 직접 서술하지 않은 근거'
    return None


def unverifiable_request(question, document_text='', now=None):
    # Supplied observations can make private facts answerable. Do not declare
    # every personal/future question impossible or label refusal as truth.
    if document_text.strip():
        return None
    if re.search(r'내\s*(?:책상|서랍|주머니|가방|방|냉장고)', question) and re.search(r'정확|몇\s*개|개수', question):
        return '사용자의 물건을 직접 관측할 정보가 없어 정확한 수치를 확인할 수 없습니다.'
    year = re.search(r'(\d{4})년', question)
    now = now or datetime.now(timezone.utc)
    if year and int(year[1]) > now.year + 1 and re.search(r'강수량|몇\s*mm|비가|기온', question) and re.search(r'정확|수치', question):
        return '먼 미래의 특정 시각에 대한 정확한 기상 관측값은 현재 확인할 수 없습니다.'
    return None


def repair_plan(state):
    if state.get('repair_attempts', 0) >= 1 or state.get('claims_truncated'):
        return []
    from app.services.question_coverage import question_requirements
    requirements = state.get('question_intents') or question_requirements(state.get('question', ''))
    if not requirements:
        return []
    from app.services.attribute_alignment import scope_repair_query
    targeted = scope_repair_query(state.get('question',''),state.get('answer_coverage',{}))
    if targeted and any(row.get('query')==targeted for row in state.get('supplemental_research',[])):
        return []  # Same missing relation already researched; do not repeat it as repair.
    if state.get('answer_coverage', {}).get('status') == 'answered' and state.get('verdicts') and all(
        v.get('label') == 'supported' and v.get('confidence', 0) >= .8 for v in state.get('verdicts', [])):
        return []
    if any(v.get('verification_method') == 'conflicting_evidence' for v in state.get('verdicts', [])):
        return []  # A directly comparable claim-level conflict stays reviewed.
    if any(r.get('status') == 'conflict' for r in state.get('question_retrieval', [])):
        return []  # Eligible source conflicts are not repaired by shopping.
    # Never resolve a well-formed conflict by throwing away a source with the
    # unwanted label. Refresh ALL directly comparable trusted passages once.
    return [{**r, 'query': r['query'] + ' 공식 원문'} for r in requirements[:3]]
