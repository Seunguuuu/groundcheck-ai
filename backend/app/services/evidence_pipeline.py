"""Common, read-only accounting across sources and verification methods."""
from app.services.completion_policy import source_tier
from app.services.evidence_trace import text_hash
from app.services.response_delivery import response_delivery
from app.services.verdict_provenance import annotate_verdicts
from app.services.outcome_indicators import outcome_indicators


def _rows(value):
    return [row for row in value if isinstance(row,dict)] if isinstance(value,list) else []


def _count(value):
    return value if type(value) is int and value>=0 else None


def _primary(value):
    try:
        return source_tier(value)>=3
    except (ValueError,TypeError):
        return False


def _attempt(row,stage):
    catalog=row.get('official_catalog_lookup') or {}
    counts=row.get('search_stage_counts') or {}
    diagnostics=row.get('search_diagnostics') or row.get('diagnostics') or {}
    tavily=(diagnostics.get('providers') or {}).get('tavily') or {}
    availability=row.get('availability') or {}
    table_count=_count(catalog.get('table_count'))
    # A catalog fallback row includes the catalog probe AND a normal search.
    # Split them to avoid counting a provider page as a catalog table.
    entries=[]
    if catalog:
        entries.append({'stage':stage,'route':'official_catalog','status':catalog.get('status'),
            'tavily_candidate_urls':None,'catalog_tables':table_count,'body_windows':table_count,
            'adopted_windows':_count(row.get('selected')) if catalog.get('status')=='adopted' else 0})
        if catalog.get('status')=='adopted' and not diagnostics:return entries
    evidence=row.get('evidence')
    entries.append({'stage':stage,'route':'source_search','status':row.get('status'),
        'tavily_candidate_urls':_count(tavily.get('search_candidates')),'catalog_tables':None,
        'body_windows':_count(availability.get('body_passages')),
        'adopted_windows':_count(counts.get('adopted_windows',row.get('selected',len(evidence) if isinstance(evidence,list) else None)))})
    recall=row.get('official_primary_recall') or {}
    if recall.get('method')=='official-primary-recall-v115':
        raw=recall.get('tavily') or {}
        files=raw.get('document_fallback') or {}
        entries.append({'stage':stage,'route':'official_body_recall','status':recall.get('status'),
            'tavily_candidate_urls':_count(raw.get('search_candidates')),'catalog_tables':None,
            'body_windows':_count(raw.get('body_passages')),'adopted_windows':_count(recall.get('adopted_windows')),
            'review_windows':_count(recall.get('retained_review_windows')),
            **({'file_extract':{'status':files.get('status'),'requested':len(files.get('candidate_urls') or []),
                              'body_pages':_count(files.get('body_pages'))}} if files else {})})
    return entries


def _attached(state):
    rows=_rows(state.get('question_evidence'))
    rows.extend(v['evidence'] for v in _rows(state.get('verdicts')) if isinstance(v.get('evidence'),dict))
    # DB replays and supplementary rounds can share the same original with
    # different transient IDs. Keep one source/visible passage per final run.
    unique={}
    for e in rows:
        text=e.get('text')
        if isinstance(text,str) and text.strip():
            key=(e.get('source_url') or e.get('source',''),text_hash(text))
            unique[key]=e
    return list(unique.values())


def _bottlenecks(coverage, attempts, attached, neural, verdicts, delivery):
    """Independent diagnostic signals, never inferred from the final badge."""
    recall=[a for a in attempts if a['route']=='official_body_recall']
    body=[a['body_windows'] for a in recall]
    if any(_primary(e) for e in attached):
        original='primary_attached'
    elif any((a.get('review_windows') or 0)>0 for a in recall):
        original='primary_review_only'
    elif any((n or 0)>0 for n in body):
        original='primary_body_without_direct_passage'
    elif any(a['status']=='search_error' for a in recall):
        original='primary_search_error'
    elif body and all(n==0 for n in body):
        original='primary_body_missing'
    else:
        original='not_measured'
    counts={label:sum(v['label']==label for v in neural) for label in ('supported','refuted','neutral')}
    # Raw pair predictions are not represented by an aggregate neutral or by
    # a synthetic input-limit result. Keep both numbers distinct.
    raw_neutral=0; raw_pairs=0
    for verdict in verdicts:
        for row in _rows(verdict.get('relation_checks')):
            raw=row.get('raw_prediction') or {}
            if raw.get('processing_failed') or raw.get('input_limit_exceeded') or raw.get('label') not in counts:
                continue
            raw_pairs+=1
            raw_neutral+=raw['label']=='neutral'
    polarity=coverage.get('polarity_audit') or {}
    return {'official_original':original,'nli_labels':counts,
            'raw_neutral_pairs':raw_neutral,'raw_pairs':raw_pairs,
            'source_policy_hold':delivery['web_corroboration_requires_review'],
            'question_polarity_hold':polarity.get('requires_review') is True,
            'comparison_missing':sum(v.get('verification_method')=='insufficient_evidence' for v in verdicts),
            'truth_judgment':False}


def evidence_pipeline(state):
    coverage=state.get('answer_coverage') or {}
    attempts=[attempt for label,key in [('initial','retrieval'),('supplemental','supplemental_research')]
              for row in _rows(coverage.get(key)) for attempt in _attempt(row,label)]
    verdicts=_rows(state.get('verdicts'))
    attached=_attached(state)
    receipt=coverage.get('structured_original_adoption') or {}
    structured=bool(receipt.get('adopted') is True and receipt.get('used_for_nli') is False and
        any(e.get('source_url')==receipt.get('source_url') and text_hash(e['text'])==receipt.get('source_sha256')
            for e in attached))
    delivery=response_delivery(state.get('status'),state.get('answer',''),verdicts,coverage)
    neural=[]; comparisons=[]
    if any(v.get('human_reviewed') or v.get('human_decision') for v in verdicts):
        verdicts=annotate_verdicts(state)['verdicts']
    for v in verdicts:
        original=v.get('automatic_verdict')
        if not isinstance(original,dict):
            original={} if v.get('human_reviewed') else v
        if original.get('verification_method')=='nli' and original.get('label') in {'supported','refuted','neutral'}:
            neural.append(original)
            human=v.get('human_decision') or {}
            if human.get('label') in {'supported','refuted','neutral'}:
                comparisons.append(original['label']==human['label'])
    attached_to_answer=sum(isinstance(v.get('evidence'),dict) and
        isinstance(v['evidence'].get('text'),str) and bool(v['evidence']['text'].strip()) for v in verdicts)
    return {'method':'common-evidence-pipeline-v114','attempts':attempts,
        'admission':{'retained_windows':len(attached),'primary_windows':sum(_primary(e) for e in attached),
                     'answer_claims_with_source':attached_to_answer,'structured_original_adopted':structured},
        'delivery':{'fact_answer_available':delivery['fact_answer_available'],
                    'answer_has_attached_source':delivery['fact_answer_available'] and attached_to_answer>0,
                    'unverified_draft':delivery['unverified_draft_available']},
        'verification':{'nli_claims':len(neural),'structured_only':structured and not neural,
                        'automatic_completion':delivery['automatic_verification_completed']},
        'bottlenecks':_bottlenecks(coverage,attempts,attached,neural,verdicts,delivery),
        'outcomes':outcome_indicators(state),
        'human_nli_agreement':{'matched':sum(comparisons),'comparable':len(comparisons),
                               'rate':sum(comparisons)/len(comparisons) if comparisons else None},
        'truth_judgment':False}


def attach_evidence_pipeline(state, *, require_record=False):
    coverage=state.get('answer_coverage') or {}
    if require_record and 'evidence_pipeline' not in coverage:
        return state  # Historical runs have no retroactively invented stage counts.
    return {**state,'answer_coverage':{**coverage,'evidence_pipeline':evidence_pipeline(state)}}


def cohort_stage_metrics(audits):
    """Do not make past unknown measurements false or combine different units."""
    audits=list(audits)
    def rate(values):
        values=[v for v in values if v is not None]
        return {'yes':sum(values),'measured':len(values),
                'rate':sum(values)/len(values) if values else None}
    def body(audit):
        counts=[a['body_windows'] for a in audit['attempts']]
        if any(n is not None and n>0 for n in counts):return True
        return False if counts and all(n==0 for n in counts) else None
    n=sum(a['human_nli_agreement']['comparable'] for a in audits)
    m=sum(a['human_nli_agreement']['matched'] for a in audits)
    return {'cases':len(audits),'original_body_recovery':rate(body(a) for a in audits),
            'retained_evidence':rate(a['admission']['retained_windows']>0 for a in audits),
            'source_linked_answer':rate(a['delivery']['answer_has_attached_source'] for a in audits),
            'answer_missing':rate((a.get('outcomes') or {}).get('answer_missing') for a in audits),
            'direct_evidence_missing':rate((a.get('outcomes') or {}).get('direct_evidence_missing') for a in audits),
            'review_answer_with_source':rate((a.get('outcomes') or {}).get('review_answer_with_source') for a in audits),
            'automatic_completion':rate(a['verification']['automatic_completion'] for a in audits),
            'human_nli_agreement':{'matched':m,'comparable':n,'rate':m/n if n else None}}
