"""Question-local verification strategies. Never decides factual truth."""
import re
from hashlib import sha256
from app.services.question_semantics import quantified_nominal_spec,ranked_nominal_spec,element_symbol_spec
from app.services.past_question import past_polar_proposition


def nonclass_relation_kind(question):
    if not isinstance(question,str):return None
    from app.services.causal_scope import proposed_cause
    if proposed_cause(question):return 'cause'
    if re.search(r'(?<![가-힣])왜(?=\s)|(?:때문|원인)(?:인가요|입니까|입니다)[?？.!。]?$|원인(?:은|는|이|가)\s*(?:무엇|어떤)',question):return 'cause'
    if re.search(r'[가-힣A-Za-z]보다\s+(?:더\s+)?(?:큰|작은|높은|낮은|빠른|느린|무거운|가벼운|뜨거운|차가운)',question):return 'comparison'
    if re.search(r'(?:차이|차이점)(?:은|는|이|가)\s*(?:무엇|어떤)|비교해\s*주세요',question):return 'comparison'
    return None


def verification_contract(question,requirements=None):
    quantity=quantified_nominal_spec(question);rank=ranked_nominal_spec(question)
    relation=nonclass_relation_kind(question);past=past_polar_proposition(question)
    # Plans may guide discovery, but never override explicit source requirements
    # or grant confirmation rights. Unknown/compound forms stay bounded.
    if quantity or re.search(r'몇\s*(?:개|명|마리|권|대|척|채|가지|종|킬로미터|미터|그램|리터)|(?:개수|수량|길이|무게|질량).*(?:얼마|몇)',question):kind='quantity'
    elif rank or relation=='comparison':kind='comparison'
    elif element_symbol_spec(question):kind='element_symbol'
    elif relation=='cause':kind='cause'
    elif re.search(r'언제|몇\s*년|어느\s*해|\d{3,4}\s*년',question):kind='year'
    else:
        from app.services.classification_relevance import classification_terms
        kind='classification' if classification_terms(question) else 'other'
    requirements_by_kind={
        'quantity':['동일 대상·속성','수량·단위·근사 조건'],
        'year':['동일 사건·대상','발생·발표·복원 등 사건 구분','연도·시점 조건'],
        'cause':['원인 관계의 직접 설명','상관·동시 발생과 원인 구분'],
        'comparison':['비교 대상·범위','같은 속성·기준·시점'],
        'classification':['명시적 소속·비소속 또는 검증된 관계 경로'],
        'element_symbol':['동일 원소의 기호를 직접 명시한 원문','영문 대소문자 보존, 동위원소 표기와 구분'],
        'other':['질문에 대한 직접 근거','해석 불명확 시 사람 확인']}
    return {'method':'verification-contract-v83','question_sha256':sha256(question.encode()).hexdigest(),
        'kind':kind,'required_evidence':requirements_by_kind[kind],
        'truth_judgment':False,'automatic_completion_granted':False,
        'past_form_supported':bool(past),'source_policy_unchanged':True,
        'search_budget':2,'nli_threshold_unchanged':True}


def missing_attribute_query(question,requirement):
    """One replacement discovery query, preserving the entire original scope."""
    if requirement.get('attribute')!='planned_fact':return None
    if not isinstance(requirement.get('subject'),str) or requirement['subject'] not in question:return None
    contract=verification_contract(question,[requirement]);kind=contract['kind']
    suffix={'quantity':'수량 단위 조건 직접 설명 원문','year':'해당 사건 발생 시기 기록 원문',
        'cause':'원인 관계 직접 설명 연구 원문','comparison':'비교 대상 범위 동일 기준 원문'}.get(kind)
    if not suffix:return None
    query=question.strip().rstrip('?？')+' '+suffix
    if len(query)>380:return None
    from app.services.search_discovery import alternate_query,validate_discovery_queries
    hint=alternate_query(requirement,'research')
    valid=validate_discovery_queries(question,[hint]) if hint else []
    if valid and valid[0] not in query and len(query)+len(valid[0])+1<=380:
        query+=' '+valid[0]
    return {'method':'missing-attribute-query-v83','kind':kind,'query':query,
        'copied_question':question,'truth_judgment':False,'answers_question':False,
        'additional_search_requests':0}


def missing_atomic_relation_query(question,coverage):
    """Only a revalidated neutral proof leg may steer one existing search."""
    proof=coverage.get('relation_path_verification') or {}
    if (proof.get('method')!='atomic-source-relation-path-v83' or proof.get('status')!='unverified_leg'
        or proof.get('question_sha256')!=sha256(question.encode()).hexdigest()):return None
    rows=proof.get('comparisons')
    if not isinstance(rows,list) or not 1<=len(rows)<=6:return None
    if any(not isinstance(r,dict) or (r.get('raw_prediction') or {}).get('label') not in {'supported','neutral'}
        or (r.get('raw_prediction') or {}).get('requires_review') for r in rows):return None
    from app.services.classification_relations import relation_candidates
    from app.services.relation_path_verification import _hypothesis
    from app.services.evidence_trace import valid_input_snapshot
    from app.services.tavily_search import classify_url
    inputs=[]
    for row in rows:
        snapshot=row.get('input_snapshot');checked=classify_url(row.get('source_url') or '')
        if not valid_input_snapshot(snapshot) or not checked or checked[1] not in {'government','academic','encyclopedia'}:return None
        inputs.append({'text':snapshot['premise'],'source_url':row['source_url'],'source_type':checked[1]})
    fresh=relation_candidates(question,inputs)
    if fresh.get('truncated') or fresh.get('status')!='path_candidate':return None
    used={id for p in fresh['paths'] for id in p['edge_ids']}
    for row in rows:
        if row['raw_prediction']['label']!='neutral':continue
        edge=next((e for e in fresh['edges'] if e['id']==row.get('edge_id') and e['id'] in used),None)
        if not edge or _hypothesis(edge)!=row['input_snapshot']['hypothesis']:continue
        suffix={'member_of':'소속 관계 직접 설명 원문','subclass_of':'상하위 포함 관계 정의 원문',
            'disjoint_with':'배타 관계 직접 정의 원문'}.get(edge['relation'])
        if not suffix:continue
        query=f'"{edge["subject"]}" "{edge["object"]}" {suffix}'
        if len(query)>380:return None
        return {'method':'neutral-atomic-leg-discovery-v83','query':query,'edge_id':edge['id'],
            'source_url':edge['source_url'],'source_text_sha256':edge['source_text_sha256'],
            'truth_judgment':False,'answers_question':False,'additional_search_requests':0}
    return None
