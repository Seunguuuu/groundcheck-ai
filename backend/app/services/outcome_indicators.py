"""Per-question delivery diagnostics; unknown is not failure or zero."""

from app.services.response_delivery import response_delivery
from app.services.evidence_trace import text_hash


def _objects(value):
    return [item for item in value if isinstance(item,dict)] if isinstance(value,list) else []


def outcome_indicators(state):
    coverage=state.get('answer_coverage') or {}
    status=state.get('status')
    terminal=status in {'completed','needs_review','no_claims','abstained'}
    if not terminal:
        return {'method':'delivery-bottlenecks-v147','answer_missing':None,'direct_evidence_missing':None,
                'direct_evidence_state':'not_measured','review_answer_with_source':None}
    delivery=response_delivery(status,state.get('answer',''),_objects(state.get('verdicts')),coverage)
    presentation=coverage.get('answer_presentation') or {}
    rows=[*_objects(coverage.get('retrieval')),*_objects(coverage.get('supplemental_research'))]
    retained={(e.get('source_url'),e['text']) for e in _objects(state.get('question_evidence'))
              if e.get('source_url') and isinstance(e.get('text'),str) and e['text'].strip()}
    for v in _objects(state.get('verdicts')):
        for evidence in [v.get('evidence') or {},*(c.get('evidence') or {} for c in _objects(v.get('comparison_items')))]:
            if evidence.get('source_url') and isinstance(evidence.get('text'),str) and evidence['text'].strip():
                retained.add((evidence['source_url'],evidence['text']))
    review_original=any(
        r.get('verified_publisher_clause') is True and (r.get('url'),r.get('text')) in retained
        for row in rows for r in _objects(row.get('foreign_official_candidates')))
    styled=[*_objects(presentation.get('supported')),*_objects(presentation.get('review_direct_support')),
            *_objects((presentation.get('intent_partial_answer') or {}).get('quotes'))]
    if isinstance(presentation.get('recovered_quote'),dict):
        styled.append(presentation['recovered_quote'])
    linked=any(e.get('source_url') and e.get('quote') and (e['source_url'],e['quote']) in retained for e in styled)
    polarity=coverage.get('polarity_audit') or {}
    original=coverage.get('structured_original_adoption') or {}
    if polarity.get('status')=='confirmed_relation' and polarity.get('requires_review') is False:
        direct='question_relation_verified'
    elif original.get('adopted') is True and original.get('used_for_nli') is False and any(
        url==original.get('source_url') and text_hash(body)==original.get('source_sha256') for url,body in retained):
        direct='structured_original_attached'
    elif review_original:
        direct='issuer_original_review'
    elif any((e.get('source_url'),e.get('quote')) in retained
             for key in ('supported','review_direct_support') for e in _objects(presentation.get(key))):
        direct='direct_answer_source'
    elif not review_original and (
        any((s.get('clause_scope') or {}).get('matched_windows')==0
            for row in rows if (s:=row.get('official_primary_recall') or {}).get('status') not in {'search_error',None})
        or (coverage.get('verification_progress') or {}).get('bottleneck') in {
            'search_no_results','no_adopted_evidence','no_direct_evidence'}):
        direct='not_adopted'
    else:
        direct='not_measured'
    # A snippet found in search, a status notice, and an unverified
    # knowledge-only draft are not source-linked deliverables.
    return {'method':'delivery-bottlenecks-v147','answer_missing':not delivery['fact_answer_available'],
            'direct_evidence_missing':None if direct=='not_measured' else direct=='not_adopted',
            'direct_evidence_state':direct,
            'review_answer_with_source':status=='needs_review' and delivery['fact_answer_available']
                and (linked or review_original),
            'truth_judgment':False}
