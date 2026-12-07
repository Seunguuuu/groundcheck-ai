"""Source-anchored missing-relation discovery, not a reasoning/truth shortcut."""
import re
import math
from app.services.classification_relevance import classification_terms
from app.services.tavily_search import classify_url
from app.services.evidence_trace import text_hash
from app.services.nli_input import plain_inline


def _quality_blocked_source_hint(question,coverage,edge,checked):
    """Revalidate source+diagnostic, not the unreliable generated assertion.

    This grants bounded discovery only. No model score/human label can turn
    a source hint into a verified answer or silently clear a wording hold.
    """
    from app.services.structured_answer import validated_structure
    from app.services.epistemic_scope import wording_audit
    from app.services.classification_relations import relation_candidates
    structure=coverage.get('structured_answer') or {}
    if not isinstance(structure,dict):return False
    facts=structure.get('facts')
    if not isinstance(facts,list) or not facts or any(not isinstance(f,str) for f in facts):return False
    if not validated_structure(question,' '.join(facts),structure):return False
    quote=edge['quote'];url=edge['source_url']
    if len(quote)>8000:return False
    fresh=relation_candidates(question,[{'id':edge.get('evidence_id'),'text':quote,
        'source_url':url,'source_type':checked[1]}])
    keys=('id','subject','relation','object','source_url','source_text_sha256')
    if fresh.get('truncated') or not any(all(e.get(k)==edge.get(k) for k in keys) for e in fresh['edges']):return False
    quality=coverage.get('answer_quality') or {}
    if not isinstance(quality,dict):return False
    findings=quality.get('findings')
    if (quality.get('requires_revision') is not True or not isinstance(findings,list) or not findings
        or any(not isinstance(f,dict) or f.get('code')!='source_qualification_lost' for f in findings)):return False
    for finding in findings[:20]:
        text=finding.get('source_text');claim=finding.get('claim')
        if (claim not in facts or finding.get('source_url')!=url or not isinstance(text,str)
                or not text or plain_inline(text)[0] not in plain_inline(quote)[0]):continue
        audit=wording_audit(question,[{'claim':claim,'evidence':{'text':quote,'source_url':url}}])
        if any(f['code']=='source_qualification_lost' for f in audit['findings']):return True
    return False


def missing_relation_search(question,requirement,coverage,phase='research'):
    terms=classification_terms(question)
    if not terms or requirement.get('plan_kind')!='classification':return None
    partial=coverage.get('question_conclusion') or {}
    relations=coverage.get('classification_relations') or {}
    supported_partial=partial.get('status')=='partial_supported' and bool(partial.get('supported_claims'))
    source_discovery=partial.get('status')=='no_supported_facts' and not partial.get('supported_claims')
    if (partial.get('method')!='question-conclusion-v56' or partial.get('question')!=question
        or not (supported_partial or source_discovery) or partial.get('requires_review') is not True
        or relations.get('status')!='missing_relation'
        or relations.get('truncated') or relations.get('subject')!=terms[0] or relations.get('target')!=terms[1]):return None
    if ((coverage.get('polarity_audit') or {}).get('status') in {'conflict','processing_failed','input_diagnostic_review'}
        or any(r.get('status') in {'conflict','planning_error','selection_error'} or r.get('infrastructure_blocked')
            or (r.get('availability') or {}).get('blocking') for r in coverage.get('retrieval',[]) if isinstance(r,dict))):return None
    provenance=[];hints=[]
    edges=relations.get('edges')
    if not isinstance(edges,list):return None
    for edge in edges[:32]:
        if not isinstance(edge,dict):continue
        obj=edge.get('object');quote=edge.get('quote');url=edge.get('source_url')
        if (edge.get('subject')!=terms[0] or edge.get('relation') not in {'member_of','subclass_of','context_group'}
            or not isinstance(obj,str) or not re.fullmatch(r'[가-힣A-Za-z][가-힣A-Za-z0-9 -]{0,39}',obj)
            or obj in terms or not isinstance(quote,str) or obj not in quote or terms[0] not in quote
            or edge.get('source_text_sha256')!=text_hash(quote)):continue
        checked=classify_url(url) if isinstance(url,str) else None
        if not checked or checked[1]=='web':continue
        if source_discovery and not _quality_blocked_source_hint(question,coverage,edge,checked):continue
        from app.services.classification_relations import apposition_search_head
        copula=apposition_search_head(edge)
        # The copular noun can be a more useful relation-search anchor than a
        # narrow family/name. It remains modified source context, NEVER a
        # claim that the entity belongs to every unmodified noun phrase.
        choices=[(copula['text'],'copied_copula_head')] if copula else []
        choices.append((obj,'copied_relation_object'))
        for term,role in choices:
            if term in hints or term in terms:continue
            hints.append(term)
            provenance.append({'edge_id':edge.get('id'),'source_url':url,
                'source_text_sha256':edge.get('source_text_sha256'),'copied_term':term,
                'relation':edge.get('relation'),'discovery_only':edge.get('relation')=='context_group',
                'search_anchor_role':role,**({'copula_span':copula} if role=='copied_copula_head' else {})})
            if len(hints)>=2:break
        if len(hints)>=2:break
    if not hints:return None
    scope=[x for x in requirement.get('scope_terms',[]) if isinstance(x,str) and x in question]
    # First look for the ORIGINAL subject's requested membership, without
    # forcing the already-known alternative class into every search result.
    # A second, neutral class-pair query discovers a missing bridge only; it
    # is never itself disjointness evidence or a composed NLI premise.
    historical=any(((r.get('classification_admission') or {}).get('reported_class_context') or {}).get('historical_parent_context')
        for r in (coverage.get('polarity_audit') or {}).get('comparisons',[]) if isinstance(r,dict))
    suffix=('현재 분류 과거 분류 여부 정정 설명 원문' if historical else
        '분류 여부 소속 직접 설명 원문' if phase=='research' else '소속 비소속 직접 진술 근거 원문')
    query=' '.join(dict.fromkeys([f'"{terms[0]}"',terms[1],*scope,suffix]))
    relation_query=' '.join([f'"{hints[0]}"',f'"{terms[1]}"','분류 포함 배타 관계 차이 설명 원문'])
    if max(len(query),len(relation_query))>380:return None
    return {'query':query,'strategy':'missing-classification-relation-v57','phase':phase,
        'question_subject':terms[0],'question_target':terms[1],'source_terms':hints,
        'source_provenance':provenance,'requires_new_evidence':True,
        'answers_question':False,'truth_judgment':False,'additional_search_requests':0,
        'query_role':'original_membership','relation_query':relation_query,
        'missing_relation_focus':'temporal_correction' if historical else 'requested_membership',
        'relation_query_role':'class_relation_discovery','relation_discovery_only':True,
        'membership_directions':'positive_and_negative','search_direction_is_answer':False,
        'query_budget':2,'synthetic_premise_allowed':False,
        'discovery_gate':'quality_blocked_source_revalidated' if source_discovery else 'supported_partial_answer',
        'answer_quality_bypassed_for_discovery_only':bool(source_discovery),
        'completion_policy_unchanged':True}


def relation_search_scope(question,requirement,coverage):
    """Select class-pair context as class-pair context, not as original proof.

    Revalidate the original source-linked plan before using its copied hint.
    Never trust a caller-supplied discovery flag to change selection scope.
    """
    plan=missing_relation_search(question,requirement,coverage,'research')
    if not plan or requirement.get('query')!=plan['relation_query']:
        return None
    subject=plan['source_terms'][0];target=plan['question_target']
    final=ord(subject[-1])
    particle='은' if 0xac00<=final<=0xd7a3 and (final-0xac00)%28 else '는'
    paired_question=f'{subject}{particle} {target}인가요?'
    from app.services.question_planning import validate_plan
    req=validate_plan(paired_question,{'intents':[{'subject':subject,'kind':'classification','keywords':[]}]})[0]
    return {'method':'class-relation-selection-v64','question':paired_question,'requirement':req,
        'original_question':question,'discovery_only':True,'answers_original_question':False,
        'truth_judgment':False,'synthetic_premise_allowed':False,
        'source_provenance':plan['source_provenance']}


def direct_negation_search(question,missing_plan,coverage):
    """A checked refutation hint replaces a search slot, never confirms truth."""
    from app.services.evidence_trace import valid_input_snapshot
    from app.services.polarity_audit import original_proposition
    from app.services.classification_admission import classification_admission
    terms=classification_terms(question)
    if (not terms or not missing_plan or missing_plan.get('strategy')!='missing-classification-relation-v57'
        or missing_plan.get('question_subject')!=terms[0] or missing_plan.get('question_target')!=terms[1]
        or missing_plan.get('discovery_gate')!='supported_partial_answer'
        or (coverage.get('answer_quality') or {}).get('requires_revision')):return None
    audit=coverage.get('polarity_audit') or {}
    if audit.get('status')!='unconfirmed' or audit.get('requires_review') is not True:return None
    hypothesis,_=original_proposition(question)
    allowed={p.get('source_url') for p in missing_plan.get('source_provenance',[]) if isinstance(p,dict)}
    for row in audit.get('comparisons',[])[:12]:
        if not isinstance(row,dict):continue
        snapshot=row.get('input_snapshot');raw=row.get('raw_prediction') or {}
        if (not valid_input_snapshot(snapshot) or snapshot['hypothesis']!=hypothesis
            or row.get('source_url') not in allowed or not classify_url(row.get('source_url') or '')
            or raw.get('label')!='refuted' or raw.get('requires_review')
            or type(raw.get('confidence')) not in {float,int} or not math.isfinite(raw['confidence'])
            or not .8<=raw['confidence']<=1
            or (row.get('classification_admission') or {}).get('confirmation_eligible') is not False):continue
        fresh=classification_admission(question,snapshot['premise'])
        if not fresh or not fresh['eligible'] or fresh['confirmation_eligible']:continue
        query=f'"{terms[0]}" "{terms[1]}" 아니다 아니라 속하지 분류 원문'
        if len(query)>380:return None
        return {'method':'direct-negation-discovery-v74','query':query,
            'source_url':row['source_url'],'input_sha256':snapshot['input_sha256'],
            'raw_label':'refuted','model_signal_is_truth':False,'answers_question':False,
            'requires_new_evidence':True,'additional_search_requests':0,'synthetic_premise_allowed':False}
    return None


def comparable_relation_context(left,right):
    """Different class/subject descriptions aren't opposing source claims."""
    if not any(row.get('context_role')=='class_relation_discovery' for row in (left,right)):
        return True
    from app.services.verification_policy import comparison_guard
    return (comparison_guard(left['text'],right['text'],require_subject=True) is None
            and comparison_guard(right['text'],left['text'],require_subject=True) is None)


def redirect_stagnant_relation_search(question,requirement,coverage,previous_rows,attempted):
    """Replace an existing second slot after an empty first relation search.

    A fresh source-validated plan is mandatory. No new search slot, inferred
    disjointness, source blacklisting or permission to confirm the answer.
    """
    plan=missing_relation_search(question,requirement,coverage,'research')
    counter=direct_negation_search(question,plan,coverage) if plan else None
    if not plan or not counter or requirement.get('query')!=counter['query']:return None
    metadata=requirement.get('missing_relation_search')
    if (plan['relation_query'] in attempted or not isinstance(metadata,dict)
        or metadata.get('query_role')!='original_membership_counterevidence'):
        return None
    previous=next((row for row in reversed(previous_rows) if isinstance(row,dict) and row.get('query')==plan['query']),None)
    if not previous:return None
    semantic=previous.get('semantic_relevance') or {};available=previous.get('availability') or {}
    adoption=previous.get('adoption_audit') or {}
    web=previous.get('web_corroboration') or {}
    if not all(isinstance(value,dict) for value in (semantic,available,adoption,web)):return None
    if (previous.get('status')!='no_new_evidence' or available.get('blocking') is not False
        or previous.get('infrastructure_blocked') or semantic.get('status') not in {'held','no_candidates'}
        or semantic.get('selected')!=0 or adoption.get('adopted_count')!=0
        or web.get('status') in {'failed','conflict'}):return None
    missing={**plan,'query':plan['relation_query'],'query_role':'class_relation_discovery','discovery_only':True}
    return {**requirement,'query':plan['relation_query'],'missing_relation_search':missing,
        'search_redirect':{'method':'stagnant-relation-redirect-v77','from_query':counter['query'],
            'to_query':plan['relation_query'],'trigger_query':previous['query'],
            'reason':'no_new_evidence_after_original_membership_search','source_provenance':plan['source_provenance'],
            'additional_search_requests':0,'truth_judgment':False,'answers_original_question':False,
            'synthetic_premise_allowed':False,'completion_policy_unchanged':True}}
