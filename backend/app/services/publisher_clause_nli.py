"""Scope admission for English issuer originals; never assigns an NLI label."""
from decimal import Decimal
from fractions import Fraction
import re
from urllib.parse import urlsplit

from app.services.evidence_trace import text_hash
from app.services.nli_input import plain_inline
from app.services.official_clause import requested_scope, standard_catalog_entry, standard_id
from app.services.official_recall import retained_publisher_clause
from app.services.reference_sources import needs_language_review


METHOD='issuer-clause-nli-v148'
_NUMBER=r'[0-9]{1,8}(?:\.[0-9]{1,8})?'
_RATIO=re.compile(rf'(?<![\w.:])({_NUMBER})\s*(?::|대)\s*({_NUMBER})(?![\d:]|\.\d)')
_PHYSICAL_UNITS={
    'voltage':r'V|mV|kV|볼트|밀리볼트|킬로볼트',
    'current':r'A|mA|kA|암페어|밀리암페어|킬로암페어',
    'temperature':r'°C|℃|섭씨(?:\s*도)?|도씨|°F|℉|화씨(?:\s*도)?',
    'distance':r'mm|cm|km|m|밀리미터|센티미터|킬로미터|미터',
}
_UNIT_ALIASES={'볼트':'v','밀리볼트':'mv','킬로볼트':'kv',
    '암페어':'a','밀리암페어':'ma','킬로암페어':'ka',
    '℃':'°c','섭씨':'°c','섭씨도':'°c','도씨':'°c','℉':'°f','화씨':'°f','화씨도':'°f',
    '밀리미터':'mm','센티미터':'cm','킬로미터':'km','미터':'m'}
_METRICS={
    'contrast_ratio':(r'대비율|대비\s*비율|명암\s*대비',r'\bcontrast\s+ratio\b'),
    'voltage':(r'전압',r'\bvoltage\b'),
    'current':(r'전류',r'\bcurrent\b'),
    'temperature':(r'온도',r'\btemperature\b'),
    'distance':(r'거리|간격',r'\b(?:distance|clearance)\b'),
}
# A Korean bound suffix must be a standalone term or have a recognised
# grammatical ending. A word like '이상적' isn't an inclusive minimum.
_KO_BOUND_END=r'(?=$|[\s.,;:!?。…)]|(?:이다|입니다|입니까|인가요|이어야|여야|이고|이며|이면|으로|로|를|을)(?=$|[^\w]))'
_OPERATORS={
    'minimum':(r'\b(?:at\s+least|not\s+less\s+than|minimum(?:\s+of)?)\s*$',r'최소\s*$',r'^\s*이상'+_KO_BOUND_END),
    'maximum':(r'\b(?:at\s+most|no\s+more\s+than|not\s+more\s+than|maximum(?:\s+of)?)\s*$',r'최대\s*$',r'^\s*이하'+_KO_BOUND_END),
}
# This parser recognises unsigned exact magnitudes only. Reject rather than
# accidentally stripping a sign, uncertainty marker or second comparator.
_UNEXACT_PREFIX=re.compile(r'(?:[-−﹣－–—+＋±∓~〜～≈≃≅≒<＜>＞=＝≤≥]|약|대략|대강|얼추)[\s\u200b\u2060\ufeff]*\Z')
_EXCEPT=re.compile(r'\b(?:except(?:ion(?:s)?)?|unless|excluding|exempt\w*)\b',re.I)
_UNRESOLVED_CONDITION=re.compile(r'\b(?:if|only|otherwise|when|provided|subject to|depending on)\b',re.I)
_KOREAN_CONDITION=re.compile(r'경우|조건|상황|일\s*때|예외|제외|아니|않|없|약\s*\d|미만|초과|무조건|항상|모든|상관\s*없이|관계\s*없이|로고|장식|비활성')
_KOREAN_CLAUSE_BREAK=re.compile(r'[;\n]|그리고|또한|뿐만\s*아니라|반면|(?:^|\s)단\s*,')
_NEAR_RESTRICTION=re.compile(r'\b(?:optional|should|may|recommended|typically|approximately|example)\b',re.I)
_KNOWN_CONDITIONS={
    'dry conditions':r'건조\s*조건',
    'wet conditions':r'습윤\s*조건',
    'normal-size text':r'(?:텍스트|글자|문자)가\s*일반\s*크기일\s*때|일반\s*크기(?:의)?\s*(?:텍스트|글자|문자)인\s*경우',
    'large-scale text':r'(?:텍스트|글자|문자)가\s*큰\s*크기일\s*때|큰\s*크기(?:의)?\s*(?:텍스트|글자|문자)인\s*경우',
}


def _audit(status, reason=None, **extra):
    return {'method':METHOD,'status':status,**({'reason':reason} if reason else {}),
            'changes_completion_policy':False,**extra}


def _limit(text, metric, english):
    if metric=='contrast_ratio':
        matches=list(_RATIO.finditer(text))
    else:
        units=_PHYSICAL_UNITS[metric]
        matches=list(re.finditer(rf'(?<![\w.])({_NUMBER})\s*({units})(?![A-Za-z0-9])',text,re.I))
    if len(matches)!=1:return None
    match=matches[0]
    before,after=text[:match.start()],text[match.end():]
    if _UNEXACT_PREFIX.search(before):
        return None
    operator=[name for name,(en,ko,ko_suffix) in _OPERATORS.items()
              if (re.search(en,before,re.I) if english else re.search(ko,before) or re.match(ko_suffix,after))]
    if len(operator)!=1:return None
    value=Decimal(match[1])
    if metric=='contrast_ratio':
        denom=Decimal(match[2])
        if not denom or not value:return None
        quantity=str(Fraction(value)/Fraction(denom))
        unit='ratio'
    else:
        raw_unit=''.join(match[2].lower().split())
        unit=_UNIT_ALIASES.get(raw_unit,raw_unit)
        quantity=format(value.normalize(),'f')
    return {'operator':operator[0],'unit':unit,'value':quantity,'raw':match[0]}


def _same_registered_path(left,right):
    a,b=urlsplit(left),urlsplit(right)
    # Drop a trailing slash/section fragment only, never use a redirect or
    # accept an arbitrary path, encoded user info, query, or different host.
    return (a.scheme=='https' and a.netloc==b.netloc and not a.query and
            a.path.rstrip('/')==b.path.rstrip('/'))


def _outside_scope_condition(text,scope):
    for target in scope['targets']:
        if target in _KNOWN_CONDITIONS:
            text=re.sub(_KNOWN_CONDITIONS[target],' ',text)
    return _KOREAN_CONDITION.search(text)


def _operative_rule(line, window, levels):
    if re.search(r'\b(?:shall|must|required)\b',line,re.I):
        return True
    # The labelled and graded success-criterion form is normative even if
    # the edited prose says "has" rather than "shall". Do not promote
    # observations merely because their paragraph includes "at least".
    return (bool(levels) and bool(re.match(r'^(?:#{1,6}\s+)?Success Criterion\s+\d',window,re.I))
            and bool(re.search(r'\b(?:has|have)\b',line,re.I)))


def admit_issuer_claims(state):
    """Evaluate a retained sole issuer original against each generated claim.

    Return None outside this lane so the ordinary source/claim route is
    unchanged; an explicit refusal applies only to this already-review lane.
    Scope metadata does not replace NLI or change the provisional source type.
    """
    question=state.get('question','')
    entry=standard_catalog_entry(question)
    if not entry or state.get('document_text') or state.get('generation_blocked'):
        return None
    claims=state.get('claims',[])
    audits={}
    admissions={}
    receipts=[r for row in state.get('question_retrieval',[]) for r in row.get('foreign_official_candidates',[])
              if r.get('verified_publisher_clause') is True and r.get('used_for_nli') is False]
    if not receipts or not claims:return None
    try:
        source=retained_publisher_clause(state)
    except (KeyError,TypeError,ValueError):
        source=None
    reason='unbound_or_incomplete_original'
    if source and _same_registered_path(source['source_url'],entry['url']):
        source_id=source.get('id')
        if (not source_id or not any(e.get('id')==source_id and e.get('text')==source['text']
                                    and e.get('source_url')==source['source_url']
                                    for e in state.get('provisional_evidence',[]))):
            return None  # Not a review-only issuer on this version of the pipeline.
        retained=[*state.get('evidence',[]),*state.get('correction_evidence',[]),*state.get('question_evidence',[])]
        if any((e.get('source_url'),e.get('text'))!=(source['source_url'],source['text']) for e in retained):
            return None  # Preserve ordinary multi-source comparison/adoption.
        relevant=[r for r in receipts if r.get('url')==source['source_url'] and r.get('text')==source['text']]
        if relevant:
            reason=None
    if reason:
        # Do not swallow ordinary sources merely because an ignored receipt
        # also appears in retrieval history.
        if state.get('question_evidence'):return None
        return admissions,{claim:_audit('not_admitted',reason) for claim in claims},None
    raw=source['text']
    plain=plain_inline(raw)[0]
    first_exception=_EXCEPT.search(plain)
    operative=plain[:first_exception.start()] if first_exception else plain
    scope=requested_scope(question)
    edition=standard_id(question)
    asked_ops=({'minimum'} if re.search(r'최소|이상',question) else set()) | (
        {'maximum'} if re.search(r'최대|이하',question) else set())
    metrics=[name for name,(ko,en) in _METRICS.items() if re.search(ko,question)
             and re.search(en,operative,re.I)]
    for claim in claims:
        candidate=plain_inline(claim)[0]
        claim_scope=requested_scope(candidate)
        if claim.strip()==raw.strip() or state.get('answer_mode')=='source_quote':
            reason='not_independent_claim'
        elif (not needs_language_review(candidate,raw) or standard_id(candidate)!=edition or claim_scope!=scope
              or not any(scope.values()) or any(len(v)>1 for v in scope.values())):
            reason='edition_grade_or_target_unresolved'
        elif len(metrics)!=1 or not re.search(_METRICS[metrics[0]][0],candidate):
            reason='attribute_not_bound'
        elif (_outside_scope_condition(candidate,scope) or _KOREAN_CLAUSE_BREAK.search(candidate) or _UNRESOLVED_CONDITION.search(operative)
              or _NEAR_RESTRICTION.search(operative) or
                first_exception and _outside_scope_condition(question,scope)):
            reason='unresolved_condition_or_exception'
        else:
            metric=metrics[0]
            # The clause may contain several independently scoped limits.
            # Compare only when a single operative sentence contains both the
            # declared attribute and a single number attached to its operator.
            rules=[sentence for sentence in re.split(r'\n|(?<=[.!?])\s+(?=[A-Z])',operative)
                   if re.search(_METRICS[metric][1],sentence,re.I) and _limit(sentence,metric,True)
                   and _operative_rule(sentence,plain,scope['levels'])]
            claim_bound=_limit(candidate,metric,False)
            bound=(_limit(rules[0],metric,True) if len(rules)==1 and _limit(operative,metric,True) else None)
            if (not claim_bound or not bound or (claim_bound['unit'],claim_bound['operator'])!=(bound['unit'],bound['operator'])
                or asked_ops and asked_ops!={bound['operator']}):
                reason='unit_operator_or_competing_limits_unresolved'
            else:
                reason=None
                audits[claim]=admissions[claim]=_audit('admitted',
                    evidence_id=source_id,source_url=source['source_url'],original_sha256=text_hash(raw),
                    scope={'edition':' '.join(edition),**scope,'metric':metric,'unit':bound['unit'],'operator':bound['operator']},
                    exception_policy='full_original_with_exceptions_review_only' if first_exception else 'no_explicit_exception_found',
                    exception_count=len(list(_EXCEPT.finditer(plain))),
                    value_concordance='aligned' if bound['value']==claim_bound['value'] else 'different',
                    operative_limit={'source_raw':bound['raw'],'claim_raw':claim_bound['raw'],
                                     'source_normalized':bound['value'],'claim_normalized':claim_bound['value']},
                    nli_input_is_original=True)
        if reason:audits[claim]=_audit('not_admitted',reason)
    return admissions,audits,source
