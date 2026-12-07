"""Record the real local model output separately from scoped publisher-rule policy."""
from app.services.evidence_trace import text_hash


def bound_issuer_pair(admission, evidence):
    """A scope admission cannot be reused for another passage or search quote."""
    if not isinstance(admission, dict):
        return None
    return admission if (
        admission.get('method') == 'issuer-clause-nli-v148'
        and admission.get('status') == 'admitted'
        and admission.get('nli_input_is_original') is True
        and admission.get('changes_completion_policy') is False
        and admission.get('value_concordance') in {'aligned', 'different'}
        and evidence.source_url and evidence.source_url == admission.get('source_url')
        and evidence.id == admission.get('evidence_id')
        and text_hash(evidence.text) == admission.get('original_sha256')
    ) else None


def audit_issuer_prediction(prediction, admission):
    """Never invent a neural result, a refutation, or full answer completion."""
    if not admission:
        return None
    if prediction.get('processing_failed'):
        status = 'nli_processing_failed'
    elif prediction.get('input_limit_exceeded') or prediction.get('requires_review'):
        status = 'nli_input_or_scope_hold'
    elif admission.get('value_concordance') == 'different':
        status = 'operative_value_disagreement'
    elif prediction.get('label') != 'supported' or prediction.get('confidence', 0) < .8:
        status = 'nli_relation_not_confirmed'
    else:
        status = 'body_relation_supported'
    return {**admission, 'comparison_status': status, 'held': status != 'body_relation_supported',
            'automatic_completion_promoted': False, 'truth_judgment': False}
