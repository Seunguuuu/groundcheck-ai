"""General-web leads and bounded corroboration. Never proves independence/truth."""
import uuid
import re
from difflib import SequenceMatcher
from urllib.parse import urlsplit
from app.services.completion_policy import evidence_quality_reason, source_tier
from app.services.reference_sources import needs_language_review
from app.services.relation_audit import audit_relations
from app.services.verification_policy import comparison_guard
from app.services.evidence_trace import source_pair_snapshot
from app.services.classification_relevance import classification_terms, classification_evidence


def publisher_group(url):
    host=(urlsplit(url).hostname or '').lower().removeprefix('www.')
    parts=host.split('.')
    suffix='.'.join(parts[-2:])
    # Conservative platform/parent-domain grouping, not author verification.
    return '.'.join(parts[-3:]) if suffix in {'co.kr','ac.kr','go.kr','co.uk','ac.uk','com.au'} else suffix


def stable_public_question(question):
    return not re.search(r'의료|진단|처방|복용|치료|법률|소송|투자|매수|주가|환율|대통령|'
        r'최신|오늘|지금|최근|올해|현재|미래|예측|내\s|나의|저의|개인정보|비밀번호',question)


def citations(text):
    result=[]
    for line in text.splitlines():
        for match in re.finditer(r'\[([^]\n]{1,100})\]\((https://[^\s)]+)(?:\s+"[^"\n]*")?\)',line):
            if re.search(r'출처|원문|참고|출전|source|reference',line,re.I) or match[1].isdigit():
                result.append(match[2])
    return list(dict.fromkeys(result))[:8]


def citation_leads(items):
    # Citation labels are discovery hints, NEVER statements or evidence.
    from app.services.tavily_search import classify_url
    leads=[]
    for item in items:
        for url in citations(item.text):
            checked=classify_url(url)
            if checked and checked[1]!='web' and checked[0] not in [x['url'] for x in leads]:
                leads.append({'url':checked[0],'cited_by':item.url,'kind':checked[1]})
    return leads[:2]


def duplicate_or_derivative(left,right):
    if publisher_group(left.url)==publisher_group(right.url):return 'same_publisher_group'
    clean=lambda s:re.sub(r'\W+','',re.sub(r'https?://\S+','',s)).lower()
    a,b=clean(left.text),clean(right.text)
    if not a or not b or a in b or b in a or SequenceMatcher(None,a,b).ratio()>=.8:
        return 'duplicate_or_near_duplicate'
    lc,rc=set(citations(left.text)),set(citations(right.text))
    if lc&rc or right.url in lc or left.url in rc:return 'shared_citation_or_republication'
    return None


def assess_web_candidates(question,items,compare, *, allow_single=False):
    """Only semantically selected original passages may enter here.

    Agreement -> provisional Evidence + mandatory human review, not promotion
    of source_tier or independent verification. No majority/label shopping.
    """
    audit={'policy':'web-corroboration-review-v28','status':'insufficient_sources',
        'independence':'heuristic_not_verified','requires_human_review':True,
        'automatic_verified':False,'sources':[],'comparisons':[],'rejected':[]}
    if not stable_public_question(question):audit['status']='restricted_question';return [],audit
    pages={};variants={}
    classification=classification_terms(question)
    for item in items:
        if source_tier(item.model_dump())!=0:continue
        from app.services.tavily_search import classify_url
        if not classify_url(item.url):continue
        host=(urlsplit(item.url).hostname or '').lower()
        if host.endswith(('reddit.com','quora.com','a-ha.io','youtube.com','youtu.be')) or '/reporterView' in item.url:
            audit['rejected'].append({'url':item.url,'reason':'community_lead_only'});continue
        if reason := evidence_quality_reason(item.text,item.url,item.content_kind,item.title):
            audit['rejected'].append({'url':item.url,'reason':reason});continue
        if classification and not classification_evidence(question,item.text)['direct']:
            audit['rejected'].append({'url':item.url,'reason':'classification_not_direct',
                'note':'친척·구조 비교나 연관 설명은 분류 명제의 직접 근거가 아님'});continue
        if needs_language_review(question,item.text) or not 24<=len(item.text)<=900:continue
        variants.setdefault(item.url,[]).append(item.text)
        old=pages.get(item.url)
        if old is None or len(item.text)>len(old.text):pages[item.url]=item
    audit['candidate_pages']=len(pages)
    if len(pages)>4:audit['status']='comparison_budget_hold';return [],audit
    rows=list(pages.values())
    if not rows:return [],audit
    if classification and len(rows)<2:
        audit.update(status='independent_source_required',cross_source_compared=False,
            note='분류 명제를 단일 미검증 웹 원문만으로 답변하지 않습니다. 다른 발행처의 직접 근거가 필요합니다.')
        return [],audit
    if len(rows)<2 and not allow_single:return [],audit
    if any(any(text not in item.text for text in variants[url]) for url,item in pages.items()):
        audit['status']='within_page_context_hold';return [],audit
    def evidence(item):
        return {'id':str(uuid.uuid5(uuid.NAMESPACE_URL,item.url+'\n'+item.text)),
            'text':item.text,'source':f'웹 교차 대조 후보: {item.title} ({item.url})','source_url':item.url,
            'source_type':'web','publisher':item.publisher,'published_at':item.published_at,'score':item.score}
    audit['sources']=[{'url':r.url,'publisher_group':publisher_group(r.url)} for r in rows]
    if len(rows)==1:
        audit.update(status='single_source_review',cross_source_compared=False,
            note='본문 1곳을 검수용 답변 근거 후보로 사용했습니다. 출처 신뢰도·독립성·사실 진실은 미확정이며 교차 대조 일치나 자동 검증 완료가 아닙니다.')
        return [evidence(rows[0])],audit
    for i,left in enumerate(rows):
        for right in rows[i+1:]:
            reason=duplicate_or_derivative(left,right)
            if reason:audit.update(status='dependency_hold');audit['rejected'].append({'url':right.url,'reason':reason});return [],audit
            if audit_relations(left.text,right.text)['requires_review'] or comparison_guard(left.text,right.text):
                audit['status']='relation_hold';return [],audit
            try:result=compare(left.text,right.text)
            except Exception as error:
                from app.services.semantic_selection import safe_error_audit
                audit.update(status='failed',**safe_error_audit(error));return [],audit
            audit['comparisons'].append({**source_pair_snapshot(evidence(left),evidence(right)),**result})
            if result.get('conflict'):
                audit['status']='conflict';return [],audit
            if result.get('directional_disagreement') or any(
                result.get(direction,{}).get('label')!='supported' or
                result.get(direction,{}).get('confidence',0)<.9 for direction in ('forward','reverse')):
                audit['status']='inconclusive';return [],audit
    audit['status']='consistent_review'
    audit['note']='복제·인용 점검 및 양방향 NLI 일치 후보입니다. 저자·출처 독립성과 사실 진실은 미확정이며 사람 검수가 필요합니다.'
    return [evidence(r) for r in rows],audit


def provisional_matches(item,seeds):
    data=item if isinstance(item,dict) else item.model_dump()
    return any(data.get('source_url')==s.get('source_url') and bool(data.get('text')) and
        data['text'] in s['text'] for s in seeds)


def search_other_publishers(query,lead_items, *, skip_urls=()):
    """Replace, not add to, one planned research search. Never echo a guessed answer."""
    from app.services.tavily_search import search_tavily
    from app.services.web_retrieval import WebSearchResult
    groups=sorted({publisher_group(x.url) for x in lead_items})[:4]
    result=search_tavily(query,2,exclude_domains=groups,**({'skip_urls':skip_urls} if skip_urls else {}))
    return WebSearchResult(items=result.items,error=result.error,diagnostics={
        'active_providers':['tavily'],'providers':{'tavily':result.diagnostics},
        'source_errors':['tavily:'+result.error] if result.error else [],
        'purpose':'other-publisher-corroboration','excluded_publisher_groups':groups})
