"""Audit an explicit yes/no against the original proposition, not its elaboration.

Bounded local NLI comparisons; no extra LLM/search request or answer rewriting.
Unknown question morphology, guarded sources and exceptions fail closed.
"""
import re
from hashlib import sha256
from app.services.assertion_input import assertion_parts, duration_assertion, duration_has_separate_ranges, duration_source_binding
from app.services.attribute_alignment import instrument_request
from app.services.evidence_trace import input_snapshot
from app.services.nli import safe_prediction
from app.services.verification_policy import comparison_guard
from app.services.completion_policy import source_tier, evidence_quality_reason
from app.services.relation_audit import audit_relations, event_year_comparison_scope
from app.services.evidence_access import evidence_payload
from app.services.classification_relevance import classification_evidence
from app.services.classification_admission import classification_admission
from app.services.question_semantics import question_routing,ranked_scope_evidence,element_symbol_spec,element_symbol_evidence
from app.services.official_facts import location_spec, location_passage
from app.services.specific_proposition import proposition_scope, scoped_relation
from app.services.conditional_proposition import conditioned_question,condition_matches,compound_passage
from app.services.statute_question_scope import exact_requested_paragraph


def original_proposition(question):
    if assertion_parts(question):
        return question.strip().rstrip('.!。 '), 'original_assertion'
    scoped=conditioned_question(question)
    # Preserve established normalization for ordinary and typed questions;
    # only rescue otherwise unrecognized endings/year-misclassified forms.
    if scoped and (len(scoped['parts'])>1 or re.search(r'언제나|(?:되나요|되는가요|됩니까|끝나나요|이기나요|열리나요)[?？]?\s*$',question)):
        return scoped['proposition'],scoped['method']
    from app.services.answer_delivery import response_kind
    if response_kind(question) in {'open','choice','year'}:
        return None,'not_a_single_polar_question'
    if re.search(r'아닌가요|않나요|없나요|아니면|또는|[,;\n]|그리고',question):
        return None, 'ambiguous_or_compound'
    from app.services.past_question import past_polar_proposition
    past=past_polar_proposition(question)
    if past:return past,'past_question_normalization_v79'
    # Limited inflection vocabulary, not an entity/answer dictionary. Preserve
    # the complete preceding scope and modifiers; unknown forms stay held.
    if re.search(r'얼마나|누가',question):return None,'not_a_single_polar_question'
    for ending,replacement in [('빠른가요','빠릅니다'),('느린가요','느립니다'),
            ('높은가요','높습니다'),('낮은가요','낮습니다'),('큰가요','큽니다'),
            ('작은가요','작습니다'),('뜨거운가요','뜨겁습니다'),('차가운가요','차갑습니다'),
            ('무거운가요','무겁습니다'),('가벼운가요','가볍습니다')]:
        match=re.fullmatch(r'(.{2,300}\s)'+ending+r'[?？]?\s*',question.strip())
        if match:return match[1]+replacement,'adjectival_question_normalization_v52'
    for ending,replacement in [('인가요','입니다'),('입니까','입니다'),('하나요','합니다'),('있나요','있습니다')]:
        match=re.fullmatch(r'(.{2,350})'+ending+r'[?？]?\s*',question.strip())
        if match:
            return match[1]+replacement,'question_ending_normalization'
    return None,'unassessed_question_form'


def audit_polarity(question, answer, verdicts, predictor, cache=None, *, proposed_answer=None,requirements=None,evidence_candidates=None,official_statute=None):
    lead=re.match(r'^\s*(예|네|아니요|아니오)(?=[\s.!。,])',answer)
    if proposed_answer is not None and (not isinstance(proposed_answer,str) or proposed_answer not in {'yes','no','unconfirmed','not_applicable'}):
        proposed_answer='unconfirmed'
    hypothesis,normalization=original_proposition(question)
    from app.services.answer_delivery import response_kind
    if not hypothesis and not lead and proposed_answer not in {'yes','no'} and response_kind(question) in {'open','choice','year'}:
        return {'method':'original-proposition-polarity-v47','status':'not_applicable','requires_review':False,
                'truth_judgment':False,'comparisons':[],'assertion_displayed':False,'normalization':normalization,
                'independent_comparison':False,'verified_direct_answer':'unconfirmed'},dict(cache or {})
    # Model abstention is not a veto on examining the original proposition.
    # No direction is assumed until eligible raw NLI comparisons agree.
    independent=proposed_answer in {'unconfirmed','not_applicable'} or not lead and proposed_answer is None
    if independent and not hypothesis:
        return {'method':'original-proposition-polarity-v47','status':'not_applicable',
                'requires_review':proposed_answer=='unconfirmed','truth_judgment':False,'comparisons':[],
                'assertion_displayed':False,'normalization':normalization,
                'independent_comparison':True,'verified_direct_answer':'unconfirmed',
                'note':'단일 원명제로 안전하게 바꿀 수 없는 질문은 예·아니요로 강제하지 않습니다.'},dict(cache or {})
    routing=question_routing(question,requirements)
    location=location_spec(question)
    duration=duration_assertion(hypothesis) if normalization=='original_assertion' else None
    typed=proposition_scope(question)
    from app.services.comparative_scope import (conditioned_comparison_spec, conditioned_comparison_evidence,
        pair_comparison_spec, pair_comparison_relation)
    from app.services.unit_conversion import unit_conversion_spec, unit_conversion_relation
    comparison=conditioned_comparison_spec(question)
    pair=pair_comparison_spec(question)
    conversion=unit_conversion_spec(question)
    exact_kind='paired_comparison' if pair else 'unit_conversion' if conversion else None
    bound_scope=location or typed or exact_kind
    def scope_label(text):
        if pair:return pair_comparison_relation(pair,text)
        if conversion:return unit_conversion_relation(conversion,text)
        return location_passage(location,text) if location else scoped_relation(typed,text) if typed else None
    def admission_for(text):
        return None if bound_scope else classification_admission(question,text)
    symbol=element_symbol_spec(question)
    lead_text='' if independent else ('아니요' if proposed_answer=='no' else '예') if proposed_answer in {'yes','no'} else lead[1]
    expected=None if independent else 'refuted' if lead_text in {'아니요','아니오'} else 'supported'
    audit={'method':'original-proposition-polarity-v47','status':'unconfirmed','requires_review':True,
        'lead':lead_text,'proposed_answer':proposed_answer,'assertion_displayed':bool(lead),'expected_relation':expected,'proposition':hypothesis,
        'normalization':normalization,'comparisons':[],'truth_judgment':False,'question_routing':routing,
        'independent_comparison':independent,'verified_direct_answer':'unconfirmed',
        'note':'별도 원명제–근거 NLI 점검입니다. 대체 사실 지지가 예·아니요를 자동 입증하지 않습니다.'}
    cache=dict(cache or {})
    if not hypothesis:
        return audit,cache
    from app.services.causal_scope import proposed_cause,causal_evidence_role
    cause_scope=proposed_cause(question)
    if cause_scope:audit['causal_scope']={**cause_scope,'truth_judgment':False}
    condition=conditioned_question(question)
    strict_condition=normalization in {'condition-preserving-v126','compound-conditions-v127'}
    if condition:
        audit['condition_scope']={k:v for k,v in condition.items() if k!='proposition'}
    pool={};ineligible=[]; condition_rejections=set()
    # Question evidence can be examined even if generation/decomposition did
    # not produce a claim for it. This creates no answer-fact verdict or score.
    extra=evidence_candidates if isinstance(evidence_candidates,list) else []
    candidates=[*verdicts,*[{'evidence':e} for e in extra[:32]]]
    for verdict in candidates:
        comparisons=verdict.get('comparison_items')
        comparisons=comparisons if isinstance(comparisons,list) else []
        for value in [verdict.get('evidence'),*[c.get('evidence') for c in comparisons if isinstance(c,dict)]]:
            item=evidence_payload(value)
            if item is None:continue
            text=item.get('text','');url=item.get('source_url') or ''
            paragraph=exact_requested_paragraph(question,item,official_statute) if condition else None
            if paragraph and condition_matches(condition,paragraph):
                text=paragraph
                item={**item,'text':text,'conditional_exact_paragraph':True}
            matches=bool(condition and condition_matches(condition,text))
            if strict_condition and not matches:
                condition_rejections.add((url,text))
                continue
            if matches:item={**item,'conditional_scope_matched':True}
            if normalization=='compound-conditions-v127':
                text=compound_passage(condition,text)
                item={**item,'text':text}
            tier=source_tier(item)
            if tier<1 or evidence_quality_reason(text,url) or comparison_guard(hypothesis,text) is not None:
                continue
            relation=audit_relations(hypothesis,text)
            event_scope=(event_year_comparison_scope(hypothesis,text,relation)
                         if tier>=3 and not (condition or comparison or duration or bound_scope or symbol)
                         else None)
            if relation['requires_review'] and (event_scope or {}).get('required_nli_label')!='refuted':continue
            if event_scope:item={**item,'event_year_scope':event_scope}
            if comparison and not conditioned_comparison_evidence(comparison,text):continue
            if duration and not duration_source_binding(duration,text):continue
            role=causal_evidence_role(cause_scope,text)
            if cause_scope and role not in {'direct_refutation','direct_support','opposing_causal_statements'}:
                if len(ineligible)<12 and not any(e['source_url']==url and e['input_snapshot']['premise']==text for e in ineligible):
                    ineligible.append({'source_url':url,'input_snapshot':input_snapshot(text,hypothesis),
                        'reason':'alternative_cause_is_not_refutation' if role=='other_cause_explanation' else 'causal_scope_not_direct',
                        'nli_evaluated':False})
                continue
            if role=='opposing_causal_statements':
                audit['causal_scope']['source_has_opposing_statements']=True
                continue
            if role:item={**item,'causal_evidence_role':role}
            admission=admission_for(text)
            ranked=ranked_scope_evidence(routing['rank_scope'],text) if routing['rank_scope'] else None
            symbol_scope=element_symbol_evidence(symbol,text) if symbol else None
            if (bound_scope and scope_label(text) is None) or (admission is not None and not admission['eligible']) or ranked and not ranked['eligible'] or symbol and not symbol_scope:
                key=(url,text)
                if key not in {(p['source_url'],p['input_snapshot']['premise']) for p in ineligible} and len(ineligible)<12:
                    ineligible.append({'source_url':url,'input_snapshot':input_snapshot(text,hypothesis),
                        'reason':f'{exact_kind}_scope_not_direct' if exact_kind else 'location_scope_not_direct' if location else f'{typed[0]}_scope_not_direct' if typed else 'ranked_attribute_scope_not_direct' if ranked else 'element_symbol_scope_not_direct' if symbol else 'requested_class_predicate_not_direct',
                        'scope_diagnostic':ranked,'classification_admission':admission,'nli_evaluated':False})
                continue
            pool.setdefault((url,text),item)
    audit['direct_evidence_rejections']=ineligible
    if condition:audit['condition_scope']['unmatched_candidate_count']=len(condition_rejections)
    audit['eligible_candidate_count']=len(pool)
    audit['model_comparison_limit']=2
    audit['omitted_candidate_count']=max(0,len(pool)-2)
    request=instrument_request(question)
    # Directly bound relations take the bounded budget before observation-only
    # candidates; source order must not starve actual original-question proof.
    ordered=sorted(pool.items(),key=lambda row:(
        not row[1].get('conditional_exact_paragraph',False),not row[1].get('conditional_scope_matched',False),
        (admission_for(row[0][1]) or {}).get('priority',0)))
    # Repeated supporting candidates must not starve an explicitly opposing
    # same-subject predicate outside the two-comparison budget. Syntax chooses
    # diversity, not truth: both full sources still require raw NLI.
    representatives={}
    for row in ordered:
        admission=admission_for(row[0][1])
        if row[1].get('causal_evidence_role'):
            representatives.setdefault(row[1]['causal_evidence_role'],row)
        elif admission and admission['confirmation_eligible'] and admission['polarity'] in {'positive','negative'}:
            representatives.setdefault(admission['polarity'],row)
        elif bound_scope:
            representatives.setdefault(scope_label(row[0][1]),row)
        elif event_scope:=row[1].get('event_year_scope'):
            representatives.setdefault(event_scope['required_nli_label'],row)
    diverse=len(representatives)==2
    selected=list(representatives.values()) if diverse else ordered[:2]
    audit['candidate_selection']={'method':'direct-polarity-diversity-v72',
        'opposing_polarities_represented':diverse,'additional_model_calls':0,
        'selection_is_truth_judgment':False}
    for (_,text),item in selected:
        key=sha256((hypothesis+'\0'+text).encode()).hexdigest()
        raw=cache[key] if key in cache else safe_prediction(predictor,text,hypothesis,require_probabilities=False)
        if raw.get('processing_failed'):
            audit['comparisons'].append({'status':'processing_failed','error_type':raw['error_type'],
                'input_snapshot':input_snapshot(text,hypothesis),'source_url':item.get('source_url'),'source_id':item.get('id'),
                **({'retry':raw['retry']} if raw.get('retry') else {})})
            continue
        if not raw.get('requires_review'):
            cache[key]=raw
        # For an instrumental rebuttal, another possible method alone does not
        # exclude the original method. Require explicit negative evidence too.
        row_expected=raw['label']
        explicit_rebuttal=(not request or row_expected!='refuted' or
            request['proposed_value'] in text and bool(re.search(r'아니|아닌|아닙|않|없|못',text)))
        scoped=None if bound_scope else classification_evidence(question,text)
        admission=admission_for(text)
        polarity_consistent=(admission is None or admission['confirmation_eligible']
            and admission['polarity']==('negative' if row_expected=='refuted' else 'positive'))
        ranked=ranked_scope_evidence(routing['rank_scope'],text) if routing['rank_scope'] else None
        symbol_scope=element_symbol_evidence(symbol,text) if symbol else None
        scoped_label=(ranked or symbol_scope or {}).get('required_nli_label')
        if scoped_label:polarity_consistent=polarity_consistent and raw['label']==scoped_label
        direct_label=scope_label(text)
        if direct_label:polarity_consistent=polarity_consistent and raw['label']==direct_label
        causal_role=item.get('causal_evidence_role')
        if causal_role and raw['label'] in {'supported','refuted'}:
            polarity_consistent=polarity_consistent and raw['label']==('refuted' if causal_role=='direct_refutation' else 'supported')
        event_scope=item.get('event_year_scope')
        if event_scope and raw['label'] in {'supported','refuted'}:
            polarity_consistent=polarity_consistent and raw['label']==event_scope['required_nli_label']
        duration_evidence=duration_source_binding(duration,text) if duration else None
        duration_conflict=bool(duration_evidence and duration_has_separate_ranges(duration,duration_evidence))
        if duration_conflict and raw['label']=='supported':
            polarity_consistent=False
        audit['comparisons'].append({'input_snapshot':input_snapshot(text,hypothesis),
            'raw_prediction':raw,'source_url':item.get('source_url'),'source_id':item.get('id'),
            'explicit_rebuttal_condition':explicit_rebuttal,'classification_scope':scoped,
            **({'causal_evidence_role':causal_role} if causal_role else {}),
            **({'event_year_scope':event_scope} if event_scope else {}),
            'classification_admission':admission,
            'ranked_scope':ranked,'element_symbol_scope':symbol_scope,'location_expected_relation':direct_label if location else None,
            'typed_scope':{'kind':exact_kind or typed[0],'required_nli_label':direct_label} if exact_kind or typed else None,
            'duration_support_veto':duration_conflict and raw['label']=='supported',
            **({'conditional_scope_matched':True,'conditional_exact_paragraph':bool(item.get('conditional_exact_paragraph'))}
               if item.get('conditional_scope_matched') else {}),
            'explicit_predicate_polarity_consistent':polarity_consistent})
    rows=audit['comparisons']
    signals={r['raw_prediction']['label'] for r in rows
        if r.get('raw_prediction',{}).get('label') in {'supported','refuted'}
        and r['raw_prediction']['confidence']>=.8 and r.get('explicit_rebuttal_condition')
        and r.get('explicit_predicate_polarity_consistent') and not r['raw_prediction'].get('requires_review')}
    proposed_relation=expected
    evidence_relation=next(iter(signals)) if len(signals)==1 else None
    if independent:expected=evidence_relation
    conflict=bool((audit.get('causal_scope') or {}).get('source_has_opposing_statements')) or len(signals)>1
    failed=any(r.get('status')=='processing_failed' for r in rows)
    scope_conflict=any(r.get('explicit_predicate_polarity_consistent') is False
        and (r.get('raw_prediction') or {}).get('label') in {'supported','refuted'}
        and r['raw_prediction']['confidence']>=.8 and not r['raw_prediction'].get('requires_review')
        and (r.get('classification_admission') or {}).get('confirmation_eligible',True) for r in rows)
    diagnostic_review=any(r.get('raw_prediction',{}).get('requires_review') for r in rows)
    evidence_ready=bool(evidence_relation and not (conflict or failed or scope_conflict or diagnostic_review))
    confirmed=evidence_ready and expected==evidence_relation
    draft_disagreement=bool(evidence_ready and proposed_relation and proposed_relation!=evidence_relation)
    audit.update(status='confirmed_relation' if confirmed else 'conflict' if conflict else
        'predicate_scope_conflict' if scope_conflict else 'processing_failed' if failed else
        'input_diagnostic_review' if diagnostic_review else 'draft_disagreement' if draft_disagreement else 'unconfirmed',
        requires_review=not confirmed,
        expected_relation=expected,
        evidence_relation=evidence_relation if evidence_ready else None,
        evidence_supported_direct_answer=('no' if evidence_relation=='refuted' else 'yes') if evidence_ready else 'unconfirmed',
        draft_disagreement=draft_disagreement,
        verified_direct_answer=('no' if expected=='refuted' else 'yes') if confirmed else 'unconfirmed')
    if independent and confirmed:
        audit['lead']='아니요' if expected=='refuted' else '예'
    if independent:
        audit['note']='LLM 제안과 독립적으로 원명제를 대조했습니다. 비교 실행은 결론 확정이 아니며 구조화된 한계·출처 정책은 별도로 유지됩니다.'
    elif draft_disagreement:
        audit['note']='원문 대조 결과가 초안의 예·아니요 제안과 다릅니다. 출처끼리 충돌한 것으로 보지 않으며 초안을 다시 검토합니다.'
    return audit,cache
