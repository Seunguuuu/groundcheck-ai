"""Offline proposal only. Not imported by the running v20.1 pipeline.

An unparsed event is not an event mismatch and not factual support. It may
reach a semantic relevance selector, but can NEVER bypass that selector/NLI.
"""
import re
from app.services.verification_policy import EVENTS, CALENDAR_YEAR, comparison_guard, classification_guard

MEMBERSHIP = r'가입(?!초청|신청|협상|절차|조건|요건|협정)|가맹|join(?:ed)?|accession'


def event_names(text):
    patterns={**EVENTS,'membership':MEMBERSHIP}
    return {'foundation' if name=='inauguration' else name for name,pattern in patterns.items()
        if re.search(pattern,text,re.I)}


def proposed_eligibility(claim,passage):
    original=comparison_guard(claim,passage)
    target=event_names(claim); observed=event_names(passage)
    if target and observed and not target & observed:
        return {'eligible_for_semantic_selection':False,'reason':'explicit_different_event',
            'needs_semantic_confirmation':False,'truth_label':None}
    # This proposal relaxes only the lexical "event not parsed" gate, never
    # language/quantity/subject/scope quality or an explicit event mismatch.
    unparsed=bool(original and original.startswith('요청 사건의 발생 연도')
        and not observed and re.search(CALENDAR_YEAR,passage))
    counter=bool(original and original.startswith('명시적 분류 핵심어 불일치'))
    return {'eligible_for_semantic_selection':original is None or unparsed or counter,
        'reason':'unparsed_event_requires_semantics' if unparsed else
            'classification_counterevidence_requires_semantics' if counter else original or 'lexically_comparable',
        'needs_semantic_confirmation':unparsed or counter,'post_nli_guard_required':counter,'truth_label':None}


def proposed_classification_policy(claim,passage,prediction):
    """Opposing positive classes can be counterevidence, never forced refutation.

    Negated or complex classifications remain explicitly outside this narrow
    lexical gate. Actual model scores must be retained separately by the caller.
    """
    if re.search(r'아니|않|없',claim+passage):
        return prediction,False
    mismatch=classification_guard(claim,passage)
    if mismatch and prediction.get('label')=='supported':
        return {'label':'neutral','confidence':0.,
            'probabilities':{'supported':0.,'refuted':0.,'neutral':1.}},True
    return prediction,False
