"""Bind narrow factual propositions to explicit source predicates, not facts."""
import re

from app.services.reference_sources import subject_aliases

_NAME = r'[가-힣A-Za-z][가-힣A-Za-z -]{0,54}?'
_VALUE = r'[가-힣][가-힣 -]{0,35}?'
_END = r'인가요|입니까|입니다|이다'
_NUMBERS = {name: i for i, name in enumerate('첫 두 세 네 다섯 여섯 일곱 여덟 아홉 열'.split(), 1)}
_ORDINAL = r'(?:\d{1,2}\s*번\s*째|(?:첫|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*번\s*째)'


def proposition_scope(question):
    question = question.strip().rstrip('?？.!。')
    if match := re.fullmatch(rf'({_NAME})의\s+수도(?:는|가)\s+({_VALUE})(?:{_END})', question):
        return 'national_capital', *match.groups()
    if match := re.fullmatch(rf'({_NAME})(?:은|는|이|가)\s+현재\s+태양계의\s+({_ORDINAL})\s*행성(?:{_END})', question):
        return 'current_planet_status', match[1], _ordinal(match[2])
    return None


def _ordinal(value):
    number = re.match(r'\d+|[가-힣]+?(?=\s*번)', value)[0]
    return int(number) if number.isascii() else _NUMBERS[number]


def scoped_relation(scope, text):
    """Return the relation required of NLI, or None when the passage is indirect."""
    kind, subject, value = scope
    names = '|'.join(re.escape(s) for s in subject_aliases(subject))
    entity = rf'(?:{names})'
    # Only strip short name glosses; do not hide qualifications or source conflicts.
    plain = re.sub(r'\((?:[A-Za-z0-9 .,-]{1,70}|[\u3400-\u9fff]{1,20})\)', '', text)
    plain = re.sub(r'\s+', ' ', plain).strip()
    if re.search(r'만약|가정|추측|잘못\s*알려|오해|것\s*같|인\s*경우', plain):
        return None
    if kind == 'national_capital':
        sentence_start = r'(?:^|(?<=[.!。])\s+)'
        explicit = rf'{sentence_start}{entity}의\s+수도(?:는|가)\s+'
        # For a subject article, allow a freestanding "수도는 ..." after the
        # country's own lead, but not a fragment from a different article.
        lead = re.match(rf'^{entity}(?:\s+연방)?(?=\s|[(,은는이가])', plain)
        if re.search(r'옛\s*수도|과거|이전\s*수도|한때|임시\s*수도|복수\s*수도|공동\s*수도|(?:수도(?:는|가)\s*두\s*곳)', plain):
            return None
        predicate = rf'({_VALUE})(?:이고|이며|이다|입니다)(?=[\s,.。]|$)'
        found = re.findall(explicit+predicate, plain)
        if lead:
            sentences = re.split(r'(?<=[.!。])\s+', plain, maxsplit=3)
            # Admit an immediately following capital predicate or one after a
            # bounded geographic orientation sentence, not a new entity lead.
            for index in (1, 2):
                if index < len(sentences) and (index == 1 or re.match(
                        r'^(?:북|남|동|서)(?:동|서)?쪽에는\s+', sentences[1])):
                    candidate = re.match(r'수도(?:는|가)\s+'+predicate, sentences[index])
                    if candidate:
                        found.append(candidate[1])
        cities = {re.sub(r'\s+', '', city) for city in found
                  if not re.search(r'\s(?:그리고|및|또는|와|과)\s|(?:와|과)\s|아니', city)}
        if len(cities) == 1 and len(cities) == len(set(found)):
            return 'supported' if cities.pop() == re.sub(r'\s+', '', value) else 'refuted'
        return None
    found = re.search(rf'(?:태양계의\s+)?({_ORDINAL})\s*행성', plain)
    if not found or _ordinal(found[1]) != value or re.search(r'행성의\s*지위를\s*잃지', plain):
        return None
    # Explicit loss of status, not merely "was called a planet" or another class.
    lead = rf'(?:^|\s){entity}(?:은|는|이|가)\s+(?:한때\s+|과거\s+)?$'
    transition = r'[^.!。]{0,120}행성(?:의)?\s*지위를\s*잃(?:고|었)'
    tail = plain[found.end():]
    if re.fullmatch(r'[^.!。]{0,240}', plain.rstrip('.。')) and (
            re.search(lead, plain[:found.start()]) and re.match(rf'(?:이었으나|이었지만|으로\s*분류됐으나){transition}', tail)
            or re.match(rf'으로서\s+{entity}으로\s*불렸으나,?{transition}', tail)):
        return 'refuted'
    if re.match(rf'^{entity}(?:은|는|이|가)\s+현재\s+태양계의\s+{_ORDINAL}\s*행성(?:이다|입니다)[.。]?$', plain):
        return 'supported'
    return None
