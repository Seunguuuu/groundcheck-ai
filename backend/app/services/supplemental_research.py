"""Bounded, attribute-first follow-up search. No factual answers are hardcoded."""
import re
from app.services.reference_sources import subject_aliases, contains_subject
from app.services.retrieval import split_atomic_claims

EXPANSIONS = {
    'count': ('개수 공식 자료', 'number count official facts'),
    'satellite_presence': ('자연위성 유무', 'natural moons satellites facts'),
    'unit': ('SI 기본 단위 공식', 'SI base unit official'),
    'orbit': ('공전 대상 공식 자료', 'orbit around sun facts'),
    'cause': ('원인 이유 연구 원문', 'cause reason scientific research'),
    'composition': ('전체 구성 성분 물질 구조', 'composition structure made of'),
    'creation': ('창제 완성 시기 기록', 'creation date'),
    'publication': ('반포 시기 기록', 'publication date'),
    'classification': ('분류 정의', 'classification definition'),
    'shape': ('형태 구조', 'shape structure'),
    'capital': ('수도 공식', 'capital official'),
}


def plan_research(question, coverage, attempted, requirements=None):
    from app.services.question_coverage import question_requirements
    from app.services.polarity_audit import original_proposition
    polarity=coverage.get('polarity_audit') or {}
    if (polarity.get('normalization')=='unassessed_question_form' and polarity.get('requires_review')
        and original_proposition(question)[0] is None):return []
    if (coverage.get('status') in {'partial','missing','abstained'} and polarity.get('status')=='unconfirmed'
            and not any(r.get('status') in {'conflict','planning_error','selection_error','search_error'} or r.get('infrastructure_blocked')
                        for r in coverage.get('retrieval',[]))):
        from app.services.causal_scope import causal_followup
        if causal:=causal_followup(question,requirements or question_requirements(question),attempted):return causal[:2]
    plan = []
    for req in (requirements or question_requirements(question)):
        if coverage.get('status') == 'answered':
            continue
        if any(c.get('subject') == req['subject'] and c.get('attribute') == req['attribute']
               and c.get('status') == 'answered' for c in coverage.get('checks', [])):
            continue
        if req['attribute']=='planned_fact':
            from app.services.comparative_scope import conditioned_comparison_search, pair_comparison_search
            if comparison := conditioned_comparison_search(question,req,'research'):
                if comparison['query'] not in attempted:
                    plan.append({**req,'query':comparison['query'],'conditioned_comparison_search':comparison})
                continue
            if comparison := pair_comparison_search(question,req,'research'):
                if comparison['query'] not in attempted:
                    plan.append({**req,'query':comparison['query'],'pair_comparison_search':comparison})
                continue
            from app.services.question_planning import supplementary_query
            from app.services.attribute_alignment import scope_repair_query, matches_scope_request
            targeted = scope_repair_query(question,coverage)
            request = coverage.get('attribute_alignment',{}).get('request',{})
            query=(targeted if targeted and matches_scope_request(req,request) else supplementary_query(req,'research')+' 설명 자료')
            if req.get('plan_kind')=='classification' and coverage.get('polarity_audit',{}).get('requires_review'):
                from app.services.classification_relevance import classification_search
                search=classification_search(question,req,'research',coverage.get('classification_relations'))
                query=search['query'] if search else query
            from app.services.attribute_search import focused_search
            focus=focused_search(question,req,'research')
            if focus and not (targeted and matches_scope_request(req,request)):
                query=focus['query']
            from app.services.classification_relevance import definition_recovery_search
            recovery=definition_recovery_search(question,req,coverage.get('retrieval',[]),'research')
            if recovery and not focus and not (targeted and matches_scope_request(req,request)):
                query=recovery['query']
            from app.services.conclusion_research import missing_relation_search,direct_negation_search
            missing=missing_relation_search(question,req,coverage,'research')
            if missing and not focus and not (targeted and matches_scope_request(req,request)):
                query=missing['query']
            from app.services.verification_contract import missing_attribute_query
            attribute=missing_attribute_query(question,req)
            if attribute and not any([missing,focus,recovery,targeted and matches_scope_request(req,request)]):
                query=attribute['query']
            from app.services.verification_contract import missing_atomic_relation_query
            atomic=missing_atomic_relation_query(question,coverage) if req.get('plan_kind')=='classification' else None
            if atomic and not any([missing,focus,recovery,targeted and matches_scope_request(req,request)]):query=atomic['query']
            if query not in attempted:
                plan.append({**req,'query':query,'relevance_recovery':recovery if recovery and query==recovery['query'] else None,
                    'missing_relation_search':missing if missing and query==missing['query'] else None,
                    'missing_atomic_relation':atomic if atomic and query==atomic['query'] else None,
                    'missing_attribute_search':attribute if attribute and query==attribute['query'] else None})
            if missing and query==missing['query']:
                counter=direct_negation_search(question,missing,coverage)
                secondary=counter['query'] if counter else missing['relation_query']
                if secondary not in attempted:
                    plan.append({**req,'query':secondary,'relevance_recovery':None,
                        'missing_relation_search':{**missing,'query':secondary,
                            'query_role':'original_membership_counterevidence' if counter else 'class_relation_discovery',
                            'discovery_only':True,**({'direct_negation_search':counter} if counter else {})}})
            continue
        ko, en = EXPANSIONS.get(req['attribute'], ('정의 공식 자료', 'official facts'))
        aliases = subject_aliases(req['subject'])
        english = next((a for a in aliases if re.fullmatch(r'[A-Za-z ]+', a)), None)
        for query in [f"{req['subject']} {ko}", f'{english} {en}' if english else None]:
            if query and query not in attempted:
                plan.append({**req, 'query': query})
    return plan[:2]


def english_composition_passage(req, item):
    # English official text may inform generation, never silently bypass the
    # existing cross-language NLI hold. Preserve original wording and URL.
    if req['attribute'] != 'composition' or item.source_type not in {'government', 'academic'}:
        return None
    if item.content_kind not in {'body', 'abstract'}:
        return None
    aliases = [a for a in subject_aliases(req['subject']) if re.fullmatch(r'[A-Za-z ]+', a)]
    for sentence in split_atomic_claims(item.text, limit=200):
        candidate = re.sub(r'^(?:And\s+)?like\s+[A-Za-z ]{1,30},\s*', '', sentence.strip(), flags=re.I)
        for alias in aliases:
            if (contains_subject(req['subject'], sentence) and re.search(
                rf'^(?:(?:The|Our)\s+)?{re.escape(alias)}(?:,\s*like\s+[A-Za-z ]{{1,30}},)?\s+(?:is\s+(?:(?:made|composed)\s+(?:of|up of)|a\s+(?:layered|rocky)\s+(?:world|body)|a\s+(?:(?:huge|hot|glowing)\s+){{0,3}}ball\s+of)|consists?\s+of|has\s+(?:a\s+)?(?:core|crust|mantle))\b', candidate, re.I)
                and not re.search(r'\b(?:thought|believed|myth|cheese|not|may|might)\b|\?', sentence, re.I)):
                return item.model_copy(update={'text': sentence, 'score': max(.18, item.score), 'requires_language_review': True})
    return None
