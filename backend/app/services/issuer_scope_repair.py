"""Restore one omitted target in a sole, source-bound publisher draft.

This deterministic edit adds a qualifier from the question, never replaces the
draft's number, predicate, or polarity, and never authorizes completion.
"""

import re

from app.services.claim_coverage import answer_span_inventory
from app.services.evidence_trace import text_hash
from app.services.official_clause import _TARGETS, requested_scope, standard_id
from app.services.publisher_clause_nli import _outside_scope_condition, admit_issuer_claims
from app.services.structured_answer import validated_structure


METHOD = 'issuer-draft-scope-repair-v149'
_UNSAFE_DRAFT = re.compile(
    r'[,，;；\r\n<>`*“”"「」!?？！]|또는|그리고|또한|하지만|그러나|다만|제외|예외|않|아니|없|아닌|별도|'
    r'모든|모두|전체|전부|일체|일부|가리지\s*않|막론|무관|불문|관계\s*없이|상관\s*없이|'
    r'누구나|언제나|항상|무조건|이든|든지|경우|조건|상황|일\s*때|(?:이며|이고|이거나|되며|되고)\s|'
    r'\b(?:all|any|every|regardless|except|unless|without|not|otherwise|only)\b', re.I,
)
_UNPARSED_TARGET = {
    'normal-size text': r'크기|글꼴|폰트|대형|소형|인쇄(?:용|물)',
    'large-scale text': r'크기|글꼴|폰트|대형|소형|인쇄(?:용|물)',
    'indoor': r'내부|외부|건물\s*안|건물\s*밖|옥내|옥외|외기',
    'outdoor': r'내부|외부|건물\s*안|건물\s*밖|옥내|옥외|외기',
    'dry conditions': r'수분|습기|습도|물기|젖|마른|우천',
    'wet conditions': r'수분|습기|습도|물기|젖|마른|우천',
    'input': r'입력|출력|단자|부하',
    'output': r'입력|출력|단자|부하',
}


def _target_qualifier(question, target):
    """Extract exact question text, adding only a grammatical postposition."""
    matches = list(re.finditer(_TARGETS[target], question, re.I))
    if len(matches) != 1:
        return None
    m = matches[0]
    start, end = m.span()
    raw = question[start:end]
    if tail := re.match(r'\s*(?:일\s*때|인\s*경우)', question[end:]):
        end += tail.end()
        raw = question[start:end]
        insertion = raw + ', '
    elif re.match(r'(?:텍스트|글자|문자)가', raw):
        # A subject plus adjective without an ending is not a usable phrase.
        return None
    else:
        insertion = raw + '에 대해, '
    return {'text':raw, 'start':start, 'end':end, 'inserted_prefix':insertion}


def _atomic_draft(draft):
    if not 18 <= len(draft) <= 650 or _UNSAFE_DRAFT.search(draft):
        return False
    spans = answer_span_inventory(draft)
    return not spans['excluded'] and len(spans['required']) == 1 and spans['required'][0]['text'] == draft


def repair_issuer_scope(state, draft):
    """Return a same-meaning scoped draft plus receipt, or the intact input.

    This is only an omitted applicability qualifier repair. A changed edition,
    grade, operator, unit, value, explicit target, or a second targeted edit
    must remain visible to the existing review workflow.
    """
    question = state.get('question', '')
    if (not isinstance(draft, str) or not draft or state.get('issuer_scope_repair')
            or state.get('answer_recovery') or state.get('answer_mode') == 'source_quote'
            or state.get('document_text') or state.get('refusal_reason') or state.get('generation_blocked')):
        return draft, None
    expected = requested_scope(question)
    if not standard_id(question) or len(expected['targets']) != 1 or len(expected['levels']) > 1:
        return draft, None
    observed = requested_scope(draft)
    if observed == expected:
        return draft, None  # v148 admission will assess already-scoped drafts.
    packet = admit_issuer_claims({**state, 'claims':[draft]})
    if not packet or not packet[2]:
        return draft, None  # Cannot re-scope a draft without this exact issuer.
    _, _, source = packet
    original = str(draft)
    context = {'method':METHOD, 'before':original, 'before_sha256':text_hash(original),
               'question_sha256':text_hash(question), 'source_id':source['id'],
               'source_url':source['source_url'], 'source_sha256':text_hash(source['text']),
               'expected_scope':expected, 'before_scope':observed,
               'requires_review':True, 'changes_completion_policy':False,
               'paid_api_calls':0, 'nli_executed':False, 'truth_judgment':False}

    def hold(reason):
        return draft, {**context, 'status':'review_required', 'reason':reason,
                       'after':original, 'after_sha256':context['before_sha256']}

    if standard_id(draft) != standard_id(question) or observed['levels'] != expected['levels']:
        return hold('draft_edition_or_grade_not_identical')
    if observed['targets']:
        return hold('draft_has_different_applicability')
    if (_outside_scope_condition(question, expected) or any(
        row.get('comparison_uncertain') or row.get('infrastructure_blocked') or
        row.get('status') in {'conflict', 'search_error', 'processing_error', 'selection_error', 'planning_error'}
        for key in ('question_retrieval','supplemental_research') for row in state.get(key, [])
    )):
        return hold('question_or_source_scope_unresolved')
    if 'answer_structure' in state and state['answer_structure'] is not None:
        structure = validated_structure(question, draft, state['answer_structure'])
        if (not structure or structure['limitations'] or structure['facts'] != [draft]
                or structure['direct_answer']['inconsistent']):
            return hold('draft_structure_has_uncertainty')
    target = expected['targets'][0]
    if not _atomic_draft(draft) or re.search(_UNPARSED_TARGET[target], draft):
        return hold('draft_is_not_a_single_unqualified_relation')
    qualifier = _target_qualifier(question, target)
    if not qualifier:
        return hold('question_qualifier_not_extractable')
    candidate = qualifier['inserted_prefix'] + original
    spans = answer_span_inventory(candidate)
    if spans['excluded'] or len(spans['required']) != 1 or spans['required'][0]['text'] != candidate:
        return hold('repair_does_not_form_one_intact_fact')
    verified = admit_issuer_claims({**state, 'claims':[candidate]})
    admission = verified[0].get(candidate) if verified else None
    if not admission or admission.get('status') != 'admitted':
        return hold('issuer_scope_or_limit_not_admitted')
    if admission['value_concordance'] != 'aligned':
        return hold('draft_value_differs_from_operative_limit')
    return candidate, {**context, 'status':'repaired', 'reason':'omitted_applicability_restored',
                       'after':candidate, 'after_sha256':text_hash(candidate), 'qualifier':qualifier,
                       'after_scope':requested_scope(candidate), 'unchanged_draft_suffix':True,
                       'operative_limit':admission['operative_limit'],
                       'exception_policy':admission['exception_policy'],
                       'exception_count':admission['exception_count']}
