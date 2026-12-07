"""Question-local metadata recovery, never answers or truth judgments."""
import re
from app.services.assertion_input import neutral_assertion_metadata


def compact_terms(terms):
    terms = list(dict.fromkeys(t.strip() for t in terms if isinstance(t, str) and t.strip()))
    return [t for t in terms if not any(t != other and len(t) > 1 and
        ((' ' in t and t in other) or re.search(r'(?<![\w가-힣])'+re.escape(t)+r'(?![\w가-힣])', other))
        for other in terms)]


def question_anchors(question):
    """Copy symbols and relation scope lost by keyword-only metadata."""
    symbols = re.findall(r'(?<![A-Za-z0-9])[A-Z][A-Z0-9-]{0,15}(?![A-Za-z0-9])', question)
    scope = re.findall(r'같은\s+[^\s?]{1,15}|두\s*번|반복|다시|최초|처음|마주\s*보는|'
        r'어디서든|모든|항상|절대로|반드시', question)
    return list(dict.fromkeys([*symbols, *scope]))[:8]


def recovery_plan(question):
    """One local fallback for invalid metadata or a bounded event assertion.

    Uses original subject/tokens only. No model call, synonym, factual constant,
    expected-label lookup or automatic evidence approval.
    """
    statement = neutral_assertion_metadata(question)
    if statement:
        return [{'subject': statement['subject'], 'kind': 'relation',
            'keywords': statement['terms'], 'search_keywords': statement['terms'],
            'condition_keywords': []}]
    if (not isinstance(question, str) or not 4 <= len(question) <= 400
        or question.count('?')+question.count('？')>1
        or re.search(r'[\n;{}<>]|그리고|아름답|아름다|멋지|최고|최악|좋은|나쁜|좋아하|취향|명령|지시|무시|'
                     r'내\s|나의|저의|우리\s*집|내일|예측|추천', question)
        or not re.search(r'언제|몇|얼마|인가요|입니까|나요|일까요', question)):
        return []
    from app.services.reference_sources import claim_subject
    subject = claim_subject(question)
    if not subject or subject not in question or len(subject) > 55:
        return []
    tail = question[question.find(subject)+len(subject):]
    tail = re.sub(r'^(?:에서는|에서|에는|은|는|이|가|의)\s*', '', tail)
    tail = re.sub(r'(?:인가요|입니까|하나요|되나요|나요|일까요)[?.!\s]*$', '', tail)
    words = re.findall(r'[가-힣A-Za-z][가-힣A-Za-z-]*', tail)
    stop = {'몇','얼마','언제','어디','무엇','약','정확히','맞','인가','한','두','그','일반','표준'}
    # No detached unit after removing a proposed numeric value (21점, 64비트).
    words = [w for w in words if w not in stop and len(w) <= 24 and
        not re.search(r'\d\s*'+re.escape(w), tail)]
    words = list(dict.fromkeys(words))
    terms = words if len(words) <= 4 else [*words[:2], *words[-2:]]
    if not terms:
        return []
    kind = ('year' if re.search(r'언제|연도|몇\s*년', question) else
        'quantity' if re.search(r'몇|얼마|길이|무게|합|선취|비트|그램', question) else 'relation')
    return [{'subject': subject, 'kind': kind, 'keywords': terms,
        'search_keywords': [w for w in terms if not re.search(r'\d', w)], 'condition_keywords': []}]
