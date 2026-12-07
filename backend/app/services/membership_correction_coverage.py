"""Verify that a supported correction answers the same membership claim."""
import re

from app.services.assertion_input import assertion_parts
from app.services.completion_policy import source_tier
from app.services.evidence_trace import valid_input_snapshot
from app.services.question_coverage import ATTRIBUTES

_CLASS = r'[가-힣A-Za-z][가-힣A-Za-z0-9-]{0,39}'
_ORIGINAL = re.compile(rf'(?P<category>{_CLASS})에\s+속(?:한다|합니다)')
_CORRECTION = re.compile(rf'(?:(?P<parent>{_CLASS})의\s+하위\s+분류인\s+)?'
                         rf'(?P<category>{_CLASS})에\s+속(?:한다|합니다)')


def apply_membership_correction_coverage(question, answer, coverage, verdicts):
    """Grant question coverage only; all final-answer/source guards still run."""
    audit = coverage.get('structured_limitation_audit', {})
    if (audit.get('method') != 'exact-membership-limitation-recheck-v96'
        or audit.get('remaining') != [] or coverage.get('response_limitations')
        or coverage.get('status') != 'missing' or coverage.get('claim_coverage',{}).get('complete') is not True):
        return coverage
    q = assertion_parts(question)
    a = assertion_parts(answer)
    if not q or not a or q['subject'] != a['subject']:
        return coverage
    original = _ORIGINAL.fullmatch(q['tail'])
    correction = _CORRECTION.fullmatch(a['tail'])
    if not original or not correction or original['category'] in (correction['parent'],correction['category']):
        return coverage
    checks = coverage.get('checks',[])
    if len(checks) != 1 or len(verdicts) != 1:
        return coverage
    check, verdict = checks[0], verdicts[0]
    if (check.get('attribute') != 'planned_fact' or check.get('plan_kind') != 'classification'
        or check.get('subject') != q['subject'] or check.get('status') != 'missing'
        or any(check.get(key) for key in ('requires_year','scope_terms','universal_question'))
        or check.get('semantic_relevance',{}).get('status') == 'failed'
        or verdict.get('claim','').strip().rstrip('.!。 ') != answer.strip().rstrip('.!。 ')
        or verdict.get('verification_method') != 'nli' or verdict.get('label') != 'supported'
        or verdict.get('confidence',0) < .8):
        return coverage
    # A supported but unrelated quote from the same publisher isn't enough.
    # Link the exact raw rebuttal window to the actual NLI support premise.
    evidence = verdict.get('evidence') or {}
    if not evidence.get('source_url') or source_tier(evidence) < 2 or evidence['source_url'] != audit.get('source_url'):
        return coverage
    polarity = coverage.get('polarity_audit',{})
    snapshot = next((row.get('input_snapshot') for row in polarity.get('comparisons',[])
                     if row.get('source_url') == audit['source_url']
                     and (row.get('input_snapshot') or {}).get('input_sha256') == audit.get('comparison_input_sha256')),None)
    if not valid_input_snapshot(snapshot) or not snapshot['premise'] or snapshot['premise'] not in evidence.get('text',''):
        return coverage
    names = [q['subject'],correction['parent'],correction['category']]
    if any(name and not re.search(rf'(?<!\w){re.escape(name)}(?:은|는|이|가|의|을|를|에|와|과)?(?!\w)',
                                 snapshot['premise']) for name in names):
        return coverage
    issue = f'{q["subject"]} · {ATTRIBUTES["planned_fact"][1]}: 질문 범위에 직접 답하는 문장이 없습니다.'
    if issue not in coverage.get('issues',[]):
        return coverage
    diagnostic={'method':'nli-anchored-membership-correction-v97','original_claim':snapshot['hypothesis'],
                'corrected_claim':verdict['claim'],'source_url':audit['source_url'],
                'comparison_input_sha256':snapshot['input_sha256'],
                'truth_judgment':False,'automatic_completion_granted':False}
    return {**coverage,'status':'answered','checks':[{**check,'status':'answered','matched_text':answer,
             'coverage_source':diagnostic['method']}],
            'issues':[message for message in coverage['issues'] if message != issue],
            'membership_correction_coverage':diagnostic}
