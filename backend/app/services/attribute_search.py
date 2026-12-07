"""Attribute-focused discovery/ranking hints, never factual answers or labels."""
import re


# Lexical attribute vocabulary, not an entity->answer lookup. Opposing values
# and explicit negation get the same retrieval opportunity.
AXES = (
    ('temperature', r'뜨거|차가|추운|더운|온도|기온|hottest|coldest|temperature', '온도', r'온도|기온|섭씨|[℃℉]|temperature|hottest|coldest'),
    ('speed', r'빠른|빠르|느린|느리|속도|fastest|slowest|speed', '속도', r'속도|km/h|m/s|speed|fastest|slowest'),
    ('mass', r'무거|가벼|무게|질량|heaviest|lightest|mass|weight', '질량 무게', r'질량|무게|\bkg\b|mass|weight|heaviest|lightest'),
)


def requested_axis(question):
    if not re.search(r'가장|최고|최저|최대|최소|\b(?:hottest|coldest|fastest|slowest|heaviest|lightest)\b',question,re.I):return None
    matches=[row for row in AXES if re.search(row[1],question,re.I)]
    return matches[0] if len(matches)==1 else None


def attribute_priority(question,text):
    from app.services.question_semantics import element_symbol_spec,element_symbol_evidence,ranked_nominal_spec,ranked_scope_evidence
    symbol=element_symbol_spec(question)
    if symbol:return .65 if element_symbol_evidence(symbol,text) else 0.
    rank=ranked_nominal_spec(question)
    if rank and rank['axis']=='distance':return .65 if ranked_scope_evidence(rank,text)['eligible'] else 0.
    axis=requested_axis(question)
    if not axis or not re.search(axis[3],text,re.I):return 0.
    # Rank whether the requested attribute is discussed, not whether it agrees.
    return .65 if re.search(r'가장|최고|최저|최대|최소|보다|\b(?:most|least|hotter|colder|hottest|coldest|fastest|slowest|heaviest|lightest)\b',text,re.I) else .3


def focused_search(question,requirement,phase='initial'):
    from app.services.question_semantics import element_symbol_spec,ranked_nominal_spec
    symbol=element_symbol_spec(question)
    rank=ranked_nominal_spec(question)
    distance=rank if rank and rank['axis']=='distance' else None
    if spec:=symbol or distance:
        if requirement.get('subject')!=spec['subject'] and requirement.get('attribute')!='general':return None
        if symbol:
            # Discover the property independently of the proposed symbol. Keep
            # the unaltered question for passage selection and verification.
            suffix={'initial':'주기율표','repair':'공식 주기율표','research':'원소 정보 원문'}.get(phase,'주기율표')
            query=f"{symbol['subject']} 원소 기호 {suffix}"
        else:
            suffix={'initial':'거리 순위','repair':'현재 공식 자료','research':'거리 순위 원문'}.get(phase,'거리 순위')
            query=(f"{distance['subject']} {distance['scope_terms'][0]} {distance['reference']}{distance['reference_particle']} "
                f"가장 {distance['question_value']} {distance['cohort']} {suffix}")
        return {'query':query,'axis':'element_symbol' if symbol else 'distance','phase':phase,
            'strategy':'copied-attribute-discovery-v85','truth_judgment':False,'additional_search_requests':0}
    axis=requested_axis(question)
    if not axis or not requirement.get('subject'):return None
    # Copy all original scope and negation; never strip to an answer-shaped
    # entity/value guess, and never append memorized entities or source URLs.
    stem=re.sub(r'(?:인가요|입니까|일까요)[?？.!。]?$', '',question.strip()).strip()
    if not stem or len(stem)>250:return None
    suffix={'initial':'비교 근거 원문','research':'순위 비교 설명 원문','repair':'비교 범위 수치 근거 원문'}.get(phase,'비교 근거 원문')
    query=f'{stem} {axis[2]} {suffix}'
    return {'query':query,'axis':axis[0],'phase':phase,'strategy':'copied-scope-attribute-v51',
        'truth_judgment':False,'additional_search_requests':0}
