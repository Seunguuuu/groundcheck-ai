"""Bounded Korean instrumental-claim diagnostics; never a truth classifier.

Only original actor/object/event spans are used. No entity/answer dictionaries,
NLI relabelling, generated evidence, or automatic prose surgery.
"""
import re
from app.services.assertion_input import neutral_assertion_metadata
from app.services.retrieval import split_atomic_claims
from app.services.evidence_access import evidence_payload


def instrument_request(question):
    parts = neutral_assertion_metadata(question)
    if not parts:
        return None
    event = parts['terms'][-1]
    match = re.fullmatch(r'(.{1,60}?)(?:으로|로)\s+([가-힣A-Za-z][가-힣A-Za-z-]{1,23})(?:을|를)\s+'
        + re.escape(event) + r'(?:했다|한다|하였다|합니다|했습니다|되었다|된다)', parts['tail'])
    if not match:
        return None
    return {'subject':parts['subject'], 'actor':parts['subject'], 'object':match[2], 'event':event,
            'proposed_value':match[1], 'requested_attribute':'instrument'}


def matches_scope_request(requirement, request):
    """Connect copied actor OR object only within the same requested event.

    Not an entity alias: actor and object retain their distinct roles.
    """
    return (requirement.get('attribute')=='planned_fact'
        and requirement.get('subject') in {request.get('subject'),request.get('object')}
        and request.get('event') in [*requirement.get('focus_terms',[]),
                                   *requirement.get('discovery_terms',[])])


def bound_instrument(text, request):
    """Recognize narrow direct event/means forms, not inferred semantic truth.

    A relative clause 'X가 제작한 Y는 ...로 작동한다' must not bind the
    means of operation to fabrication. Unsupported grammar stays unassessed.
    """
    if not isinstance(text,str) or not text.strip():
        return False
    event = re.escape(request['event'])
    for sentence in split_atomic_claims(text, 200):
        object_pattern=r'\s*'.join(re.escape(c) for c in request['object'] if not c.isspace())
        if not re.search(object_pattern,sentence):
            continue
        # Instrument immediately followed by the requested event. Do not skip
        # an intervening predicate or a sentence boundary to find the event.
        if re.search(r'(?:으로|로|에\s*의해)\s*'+event+r'(?:했|하였|하|되|된|됩)', sentence):
            return True
        # Explicit nominal event slot with a value used in that event.
        if re.search(event+r'(?:에|에는|에서|\s*과정에서)\s+(?!앞서|앞선|이전|이후|전후)[^.!?。\n]{1,55}'
                r'(?:을|를)\s*(?:사용|이용|활용)', sentence):
            return True
        # Linguistic manufacture forms, not an entity/expected-answer table.
        # A relative '제작한 ... 작동한다' never satisfies these constructions.
        if request['event'] in {'제작','제조'}:
            if re.search(event+r'\s*(?:방식|방법|수단)(?:으로|은|는|으로는)\s+[^.!?。\n]{1,150}'
                    r'(?:방식|방법|공정)(?:을|를)\s*(?:채용|사용|이용|적용)',sentence):
                return True
            if re.search(r'(?:에|으로|로|을|를)\s+[가-힣 ]{1,60}(?:아|어|여|해)(?:서)?\s*(?:만들|제작|제조)',sentence):
                return True
    return False


def apply_attribute_alignment(question, answer, coverage, verdicts):
    """Coverage hold only; preserve raw/applied NLI and original answer text."""
    request = instrument_request(question)
    if not request:
        return coverage
    answer_bound = bound_instrument(answer, request)
    evidence_rows=[(v,evidence_payload(v.get('evidence'))) for v in verdicts]
    evidence_bound = any(bound_instrument(item['text'],request) for _,item in evidence_rows if item is not None)
    missing_count=sum(item is None for _,item in evidence_rows)
    reasons = []
    if missing_count:
        reasons.append('missing_or_invalid_evidence')
    if not answer_bound:
        reasons.append('requested_event_instrument_not_explicit_in_answer')
    if not evidence_bound:
        reasons.append('requested_event_instrument_not_explicit_in_evidence')
    if request['proposed_value'] not in answer:
        reasons.append('asserted_value_not_addressed')
    from app.services.epistemic_scope import statement_role
    from app.services.claim_coverage import answer_span_inventory
    unconfirmed = []; limitations=[{'claim':s['text'],'reason':'evidence_limitation'}
        for s in answer_span_inventory(answer)['excluded'] if s['reason']=='limitation_notice']
    for v in verdicts:
        claim = v.get('claim','')
        if request['proposed_value'] in claim and statement_role(claim)=='limitation':
            if not any(s['claim']==claim for s in limitations):
                limitations.append({'claim':claim,'reason':'evidence_limitation'})
            continue
        if (request['proposed_value'] in claim and re.search(r'아니|아닌|아닙|않|없|못',claim)
                and (v.get('label')!='supported' or v.get('confidence',0)<.8)):
            unconfirmed.append({'claim':claim,'model_label':v.get('label'),
                                'reason':'unconfirmed_rebuttal'})
    if unconfirmed:
        reasons.append('unconfirmed_rebuttal')
    audit = {'method':'event-instrument-scope-v38','request':request,
        'answer_binding_detected':answer_bound,'evidence_binding_detected':evidence_bound,
        'requires_review':bool(reasons),'reason_codes':reasons,'truth_judgment':False,
        'unconfirmed_assertions':unconfirmed,'limitation_statements':limitations,'missing_evidence_count':missing_count,
        'supported_claims':[{'claim':v['claim'],'source_url':item.get('source_url')}
            for v,item in evidence_rows if item is not None and v.get('label')=='supported' and v.get('confidence',0)>=.8],
        'note':'요청한 행위와 수단의 좁은 문법적 연결 검사입니다. 미검출은 거짓 판정이 아니며, 검출도 사실 보증이 아닙니다.'}
    coverage['attribute_alignment'] = audit
    if reasons:
        coverage['status'] = 'partial' if audit['supported_claims'] else 'missing'
        issue = f"{request['event']} 수단의 직접 근거가 미확정입니다. 다른 행위의 원리·속성으로 대체하거나 원문에 없는 부정을 확정하지 마세요."
        coverage['issues'] = list(dict.fromkeys([*coverage.get('issues',[]),issue]))
        for check in coverage.get('checks',[]):
            if matches_scope_request(check,request):
                check.update(status='missing', attribute_issue_codes=reasons)
    return coverage


def scope_repair_query(question, coverage):
    audit = coverage.get('attribute_alignment',{})
    request = instrument_request(question)
    if not request or not audit.get('requires_review'):
        return None
    # Keep missing event/object, never insert a guessed replacement value or
    # make the proposed instrument mandatory. Replaces an existing query slot.
    return ' '.join([request['subject'],request['object'],request['event'],'수단 방법 원문'])
