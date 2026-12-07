"""Prove that a whole candidate states a different relation, or abstain.

This only scopes comparisons. It never decides which text is true or changes
an NLI prediction. A shared topic, a different rank or a weak model output
are not reasons to discard a potential rebuttal.
"""
import re

from app.services.event_comparison_scope import dated_event_years
from app.services.nli_input import plain_inline
from app.services.quantity_binding import CONTEXT, bindings


# A whole single-subject/date/event assertion; no clauses, dates with a
# separate role, or ranges. Only allow disjoint event meanings we can justify.
_EVENT_SENTENCE = re.compile(
    r'(?P<subject>[가-힣A-Za-z][가-힣A-Za-z0-9 -]{0,39}?)(?:은|는|이|가)\s+'
    r'(?:1[0-9]{3}|20[0-9]{2})\s*년에\s+'
    r'(?:창건|중건|재건|복원|소실|전소|파괴|발표|공표|공고|시행|발효|발견|발굴|공개|출시)'
    r'(?:되었다|됐다|되었습니다|되었음|하였다|했다|했습니다|되다|하다)[.!。]?'
)
_DISTINCT_EVENTS = {
    frozenset(pair) for pair in (
        ('first_construction', 'reconstruction'),
        ('first_construction', 'destruction'),
        ('reconstruction', 'destruction'),
        ('announcement', 'effective_start'),
        ('discovery', 'public_release'),
    )
}


def _one_quantity(text):
    if CONTEXT.search(text):
        return None
    rows = bindings(text)
    return rows[0] if len(rows) == 1 and rows[0]['text'] == text else None


def _one_event(text):
    match = _EVENT_SENTENCE.fullmatch(text)
    if not match:
        return None
    subject = match['subject'].strip()
    if (len(subject) < 2 or re.search(r'(?<!\S)(?:및|또는|혹은|아니라)(?!\S)|(?:와|과)\s', subject)
            or CONTEXT.search(subject)):
        return None
    years = dated_event_years(text)
    if len(years) == 1:
        event, dates = next(iter(years.items()))
        if len(dates) == 1:
            return subject, event
    return None


def auxiliary_scope(claim, passage):
    """Return an auditable positive scope distinction; None is inconclusive."""
    left, right = (plain_inline(s)[0].strip() for s in (claim, passage))
    if not (left and right and len(left) <= 160 and len(right) <= 160):
        return None
    lq, rq = _one_quantity(left), _one_quantity(right)
    if (lq and rq and lq['owner'] == rq['owner'] and lq['dimension'] != rq['dimension']):
        return {'code': 'distinct_owned_quantity', 'subject': lq['owner'],
                'claim_scope': lq['attribute'], 'passage_scope': rq['attribute'],
                'message': '같은 대상의 다른 속성·단위를 설명하는 원문으로, 이 주장의 지지·반박 판정에는 사용하지 않았습니다.'}
    le, revent = _one_event(left), _one_event(right)
    if le and revent and le[0] == revent[0] and frozenset((le[1], revent[1])) in _DISTINCT_EVENTS:
        return {'code': 'distinct_dated_event', 'subject': le[0],
                'claim_scope': le[1], 'passage_scope': revent[1],
                'message': '같은 대상의 다른 사건 날짜를 설명하는 원문으로, 이 주장의 지지·반박 판정에는 사용하지 않았습니다.'}
    return None
