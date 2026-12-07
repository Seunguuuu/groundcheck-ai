"""Reuse proven inputs, not labels, and record where verification stopped."""
import json
import re
from copy import deepcopy

from app.schemas import Evidence
from app.services.completion_policy import evidence_quality_reason, source_tier
from app.services.evidence_trace import selected_fragment, text_hash, valid_input_snapshot
from app.services.nli import safe_prediction


def body_prediction(cache,premise,claim,predictor,*,require_probabilities=False):
    key=text_hash(json.dumps([premise,claim],ensure_ascii=False))
    if key in cache:return deepcopy(cache[key]),True
    prediction=safe_prediction(predictor,premise,claim,require_probabilities=require_probabilities)
    if (prediction.get('label') in {'supported','refuted','neutral'} and not prediction.get('requires_review')
            and not prediction.get('input_limit_exceeded') and len(cache)<256):
        cache[key]=deepcopy(prediction)
    return prediction,False


def polarity_anchors(polarity, sources, *, allow_draft_disagreement=False):
    if polarity.get('status')=='confirmed_relation' and polarity.get('requires_review') is False:
        direction=polarity.get('verified_direct_answer')
    elif allow_draft_disagreement and polarity.get('status')=='draft_disagreement' and polarity.get('draft_disagreement') is True:
        direction=polarity.get('evidence_supported_direct_answer')
    else:return []
    label={'yes':'supported','no':'refuted'}.get(direction)
    if not label:return []
    anchors=[]
    for row in polarity.get('comparisons',[]):
        raw=row.get('raw_prediction') or {}; snap=row.get('input_snapshot') or {}
        confidence=raw.get('confidence')
        if (raw.get('label')!=label or raw.get('requires_review') or type(confidence) not in (int,float)
                or not .8<=confidence<=1 or not row.get('explicit_rebuttal_condition')
                or not row.get('explicit_predicate_polarity_consistent') or not valid_input_snapshot(snap)
                or snap['hypothesis']!=polarity.get('proposition') or not row.get('source_id') or not row.get('source_url')):
            continue
        for parent in sources:
            if (parent.get('id')==row['source_id'] and parent.get('source_url')==row['source_url']
                    and snap['premise'] in parent['text'] and source_tier(parent)>=1
                    and not evidence_quality_reason(snap['premise'],row['source_url'])):
                evidence=selected_fragment(Evidence.model_validate(parent),snap['premise']).model_dump()
                if not any(e['id']==evidence['id'] for e in anchors):anchors.append(evidence)
                break
    return anchors[:2]


def evidence_first(anchors, other):
    seen=set(); result=[]
    for evidence in [*anchors,*other]:
        key=(evidence.get('source_url'),evidence['text'])
        if key not in seen:
            result.append(evidence);seen.add(key)
    return result


def revision_identity(answer,sources,history):
    answer_key=text_hash(re.sub(r'\s+',' ',answer).strip())
    material=sorted({(e.get('source_url') or '',text_hash(e['text'])) for e in sources
        if isinstance(e.get('text'),str)})
    evidence_key=text_hash(json.dumps(material))
    previous=[(s.get('answer_coverage') or {}).get('verification_progress',{}).get('revision',{}) for s in history]
    repeated=any(p.get('answer_key')==answer_key for p in previous)
    return {'answer_key':answer_key,'evidence_key':evidence_key,
        'answer_changed':None if not previous else previous[-1].get('answer_key')!=answer_key,
        'answer_seen_before':repeated,
        'same_answer_and_evidence':any(p.get('answer_key')==answer_key and p.get('evidence_key')==evidence_key for p in previous)}


def followthrough_audit(anchors,verdicts,body_support,*,allow_preview,answer):
    shown=[]
    for verdict in verdicts:
        e=verdict.get('evidence') or {}; text=e.get('text') or ''
        if (allow_preview and verdict.get('claim') and verdict['claim'] in answer
                and verdict.get('verification_method')=='nli' and not verdict.get('human_reviewed')
                and not verdict.get('evidence_conflict') and body_support(verdict) and text
                and any(e.get('source_url')==a['source_url'] and text in a['text'] for a in anchors)):
            shown.append({'claim':verdict['claim'],'source_url':e['source_url'],'evidence_text':text})
    return {'method':'verified-source-followthrough-v127','anchor_evidence_ids':[e['id'] for e in anchors],
        'anchor_used_body':bool(shown),'verified_body_excerpt':shown[:8],
        'total_body_claims':len(verdicts),'changes_completion_policy':False}


def _body_processing_failed(verdict):
    return any((row.get('raw_prediction') or {}).get('processing_failed')
        or ((row.get('statute_exception_recheck') or {}).get('prediction') or {}).get('processing_failed')
        for row in verdict.get('relation_checks',[]))


def nli_processing_failed(state, verdicts):
    coverage=state.get('answer_coverage') or {}
    polarity=coverage.get('polarity_audit') or {}
    return (
        any(row.get('status')=='processing_failed' for row in polarity.get('comparisons',[]))
        or any((row.get('raw_prediction') or {}).get('processing_failed')
            for row in (coverage.get('relation_path_verification') or {}).get('comparisons',[]))
        or any(_body_processing_failed(verdict) for verdict in verdicts)
        or any(verdict.get('nli_processing_failed') for verdict in state.get('source_verdicts',[]))
        or any(row.get('processing_failed') for key in ('question_retrieval','supplemental_research')
            for search in state.get(key,[]) for row in search.get('comparisons',[]))
    )


def _official_recall_failed(row):
    recall=row.get('official_primary_recall') or {}
    if not isinstance(recall,dict):return False
    tavily=recall.get('tavily') or {}
    http=tavily.get('http_status') if isinstance(tavily,dict) else None
    return recall.get('status')=='search_error' or type(http) is int and 400<=http<600


def progress_audit(state,coverage,verdicts,revision,decision):
    retrieval=[*coverage.get('retrieval',[]),*coverage.get('supplemental_research',[])]
    polarity=coverage.get('polarity_audit') or {}
    comparisons=polarity.get('comparisons',[])
    source_count=len(state.get('question_evidence',[]))
    def scope_hold(v):
        return (v.get('verification_method')=='insufficient_evidence' and not _body_processing_failed(v)
                and any(r.get('held') for r in v.get('relation_checks',[])))
    claims={'total':len(verdicts),'supported':sum(v.get('label')=='supported' and v.get('verification_method')=='nli' for v in verdicts),
        'refuted':sum(v.get('label')=='refuted' and v.get('verification_method')=='nli' for v in verdicts),
        'neutral':sum(v.get('label')=='neutral' and v.get('verification_method')=='nli' for v in verdicts),
        'insufficient_evidence':sum(v.get('verification_method')=='insufficient_evidence' and not _body_processing_failed(v)
                                    and not scope_hold(v) for v in verdicts)}
    if scope_count:=sum(scope_hold(v) for v in verdicts):
        claims['scope_or_input_hold']=scope_count
    if failed_count:=sum(_body_processing_failed(v) for v in verdicts):
        claims['processing_failed']=failed_count
    candidate_rows=[r for r in retrieval if type(r.get('candidates')) is int
                    and r.get('status') in {'ready','insufficient','source_policy_blocked','clause_scope_mismatch',
                                            'new_evidence','no_new_evidence'}]
    causal_rows=[r for r in candidate_rows if r.get('primary_origin_trigger')=='causal_direct_origin']
    official_recall_failed=any(_official_recall_failed(row) for row in retrieval)
    no_adopted_source=not source_count and not any(v.get('evidence') for v in verdicts)
    direct_relation_missing=bool(causal_rows and not causal_rows[-1].get('direct_primary_count')
        and (source_count or any(r['candidates']>0 for r in causal_rows)))
    if state.get('refusal_reason'):reason='out_of_scope'
    elif nli_processing_failed({**state,'answer_coverage':coverage},verdicts):reason='nli_processing_error'
    elif decision=='complete' and source_count and verdicts:reason='none'
    elif any(r.get('infrastructure_blocked') or r.get('status') in {'planning_error','selection_error','search_error','processing_error'} for r in retrieval):
        reason='processing_or_provider_error'
    elif any(r.get('status')=='conflict' for r in retrieval) or polarity.get('status')=='conflict' or any(v.get('verification_method')=='conflicting_evidence' for v in verdicts):reason='evidence_conflict'
    elif official_recall_failed and no_adopted_source:reason='processing_or_provider_error'
    elif polarity.get('status')=='draft_disagreement':reason='draft_disagreement'
    elif any((s.get('causal_scope') or {}).get('method')=='foreign-causal-original-v145'
        for r in retrieval for s in r.get('foreign_official_candidates',[])) and polarity.get('requires_review'):
        reason='official_source_language_review'
    elif direct_relation_missing:reason='no_direct_evidence'
    elif state.get('provisional_evidence') or any(r.get('status')=='source_policy_blocked' for r in retrieval) and not source_count:reason='source_policy_review'
    elif not source_count and candidate_rows and all(r['candidates']==0 for r in candidate_rows) and not any(v.get('evidence') for v in verdicts):
        reason='search_no_results'
    elif not source_count and any(r.get('status')=='clause_scope_mismatch' or
            ((s:=(r.get('official_primary_recall') or {}).get('clause_scope') or {}).get('rejected_windows') and not s.get('matched_windows')) for r in retrieval):reason='scope_mismatch'
    elif not source_count and not any(v.get('evidence') for v in verdicts):
        reason='no_direct_evidence' if any(r['candidates']>0 for r in candidate_rows) else 'no_adopted_evidence'
    elif (not comparisons and polarity.get('requires_review') and
          ((polarity.get('condition_scope') or {}).get('unmatched_candidate_count') or polarity.get('direct_evidence_rejections'))):reason='scope_mismatch'
    elif claims.get('scope_or_input_hold') or polarity.get('status') in {'input_diagnostic_review','predicate_scope_conflict'}:reason='scope_or_input_hold'
    elif polarity.get('requires_review') and any((r.get('raw_prediction') or {}).get('label')=='neutral' for r in comparisons):reason='nli_neutral'
    elif polarity.get('status')=='confirmed_relation' and decision!='complete':reason='body_recheck_required'
    elif claims['neutral']:reason='nli_neutral'
    elif decision=='complete' and verdicts:reason='none'
    else:reason='other_review'
    return {'method':'verification-progress-v127','bottleneck':reason,'route':decision,
        'search_observation':{'reported_searches':len(candidate_rows),'has_candidates':any(r['candidates']>0 for r in candidate_rows),
            'direct_original_retry':bool(causal_rows),
            **({'official_recall_error':True} if official_recall_failed else {})},
        'adopted_question_passages':source_count,'original_question_nli_comparisons':sum(bool(r.get('raw_prediction')) for r in comparisons),
        'body_claims':claims,'revision':revision,'ground_truth_metric':False}
