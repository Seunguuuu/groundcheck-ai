"""Reconcile an exact unsupported-claim notice without changing provider output."""
import re

from app.services.assertion_input import assertion_parts
from app.services.completion_policy import source_tier
from app.services.evidence_access import evidence_payload
from app.services.evidence_trace import valid_input_snapshot

_MEMBERSHIP = re.compile(r'[가-힣A-Za-z][가-힣A-Za-z0-9-]{0,39}?에\s+속(?:한다|합니다)')


def recheck_membership_limitation(question, structure, polarity, verdicts, question_evidence, *,
                                  answer_covered, coverage_status, nli_mode):
    """One whole membership predicate, a confirmed raw rebuttal, and supported facts."""
    limits = structure['limitations']
    direct = structure['direct_answer']
    parts = assertion_parts(question)
    # This notice and question coverage are independent. Clearing the former
    # must neither require nor manufacture an "answered" coverage result.
    if (nli_mode != 'transformers' or not answer_covered or coverage_status not in {'answered','partial','missing'}
        or structure['system_notice'] or direct['inconsistent'] or direct['proposed'] != 'unconfirmed'
        or len(limits) != 1 or limits[0]['reason'] != 'not_in_evidence'
        or not parts or not _MEMBERSHIP.fullmatch(parts['tail'])
        or limits[0]['question_span'] != parts['tail']):
        return None
    if (not verdicts or any(v.get('verification_method') != 'nli' or v.get('label') != 'supported'
            or v.get('confidence',0) < .8 or v.get('human_reviewed') or v.get('human_decision') is not None for v in verdicts)):
        return None
    hypothesis = question.strip().rstrip('.!。 ')
    if (polarity.get('method') != 'original-proposition-polarity-v47'
        or polarity.get('status') != 'confirmed_relation' or polarity.get('requires_review') is not False
        or polarity.get('normalization') != 'original_assertion' or polarity.get('proposition') != hypothesis
        or polarity.get('verified_direct_answer') != 'no' or polarity.get('expected_relation') != 'refuted'
        or polarity.get('independent_comparison') is not True):
        return None
    candidates = [*question_evidence]
    for v in verdicts:
        candidates.append(v.get('evidence'))
        candidates.extend(row.get('evidence') for row in v.get('comparison_items', []))
    trusted = {(item.get('source_url'), item.get('text')) for candidate in candidates
               if (item := evidence_payload(candidate)) and item.get('source_url') and source_tier(item) >= 2}
    for row in polarity.get('comparisons', []):
        snapshot = row.get('input_snapshot')
        raw = row.get('raw_prediction') or {}
        confidence = raw.get('confidence')
        if (not valid_input_snapshot(snapshot) or snapshot['hypothesis'] != hypothesis
            or (row.get('source_url'), snapshot['premise']) not in trusted
            or raw.get('label') != 'refuted' or raw.get('requires_review')
            or type(confidence) not in {int,float} or not .8 <= confidence <= 1
            or row.get('explicit_rebuttal_condition') is not True
            or row.get('explicit_predicate_polarity_consistent') is not True):
            continue
        return {'method':'exact-membership-limitation-recheck-v96','resolved':[dict(limits[0])],
                'remaining':[],'source_url':row['source_url'],'comparison_input_sha256':snapshot['input_sha256'],
                'truth_judgment':False,'provider_payload_rewritten':False,'automatic_completion_granted':False}
    return None
