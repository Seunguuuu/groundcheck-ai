"""Conservative original-span metadata, never a truth or evidence decision."""
import re
from decimal import Decimal

_NAME = r'[가-힣A-Za-z][가-힣A-Za-z0-9 ·-]{0,35}?'
_LEGACY = re.compile(rf'\s*({_NAME})(?:은|는|이|가)\s+(.+?)[.!。]?\s*')
_LEGACY_END = re.compile(r'(?:이다|입니다|했다|한다|하였다|합니다|했습니다|되었다|된다)$')
_ALIASED = re.compile(rf'({_NAME})\s*\([A-Z][A-Z0-9-]{{1,11}}\)(?:은|는|이|가)\s+(.+)')
_SHORT_NEGATION = re.compile(r'(?:지\s+않(?:는다|습니다|았다|았습니다)|(?:이|가)\s+아니(?:다|었다)|(?:이|가)\s+아닙니다)$')
_LOCATIVE_COMPARISON = re.compile(
    rf'({_NAME})에는\s+(({_NAME})보다\s+({_NAME})(?:이|가)\s+더\s+(?:많|적)(?:다|습니다))')
_DURATION = re.compile(
    rf'(?P<subject>{_NAME})(?:은|는|이|가)\s+'
    r'(?P<event>[가-힣A-Za-z0-9][가-힣A-Za-z0-9 -]{0,75}?(?:도는|하는|되는|끝나는|마치는|이동하는|완주하는|도착하는))\s+데\s+'
    r'(?:(?P<approx>약|대략)\s+)?(?P<value>\d{1,7}(?:\.\d{1,6})?)\s*'
    r'(?P<unit>초|분|시간|일|주|개월|달|년|해)(?:이|가)?\s+'
    r'걸(?:린다|립니다|렸다|렸습니다)')
_DURATION_CONDITIONS = re.compile(r'하루마다|매번|이상|이하|까지|부터|적어도|최대|최소|오직|반드시|항상')
_AMBIGUOUS_EXTENSION = re.compile(
    r'[,，、:：()\[\]…\x27‘’「」『』·]|(?<!\d)\.|\.(?!\d)|'
    r'또는|아니면|혹은|뿐만\s*아니라|으면서|으며|지만|하고|\S+고\s+|'
    r'라고|라는|다고|다며|\S+면\s+|가능성|추정|추측|일\s*수|인\s*경우|가정|'
    r'(?:누구|무엇|어디|언제|어떻게|왜)(?:은|는|이|가|을|를|에|에서)?\s+')


def assertion_parts(text):
    if not isinstance(text, str) or not 4 <= len(text) <= 400:
        return None
    if re.search(r'[\n;{}<>?？"“”]|그리고|명령|지시|무시|추천|예측|취향|좋아|아름|멋지|최고|최악|내일|소설|가상|만약|생각|믿음|소문', text):
        return None
    from app.services.causal_scope import proposed_cause
    if (cause:=proposed_cause(text)) and not re.search(r'(?:나요|가요)[.!。]?\s*$',text):
        rest=re.match(r'\s*'+re.escape(cause['effect'])+r'(?:은|는|이|가)\s+(.+)',text)
        if rest:return _parts(cause['effect'],rest[1].rstrip('.!。 '),verification_only=True)
    from app.services.comparative_scope import comparative_spec, conditioned_comparison_spec
    from app.services.unit_conversion import unit_conversion_spec
    if conversion := unit_conversion_spec(text):
        return _parts(conversion['subject'],conversion['tail'],verification_only=True)
    if comparison := conditioned_comparison_spec(text):
        body = _LEGACY.fullmatch(comparison['body'])
        if body:
            return _parts(comparison['subject'],body[2].rstrip('.!。 '),verification_only=True)
    match = _LEGACY.fullmatch(text)
    if match:
        subject, tail = match[1].strip(), match[2].rstrip('.!。 ')
        if comparative_spec(text) or _LEGACY_END.search(tail):
            return _parts(subject, tail)
    # These additional shapes only admit the intact original sentence for
    # comparison. Keep them separate from the older search-hint recovery.
    original = text.strip()
    plain = original[:-1] if original.endswith(('.', '。')) else original
    if any(mark in plain for mark in ('!', '。')):
        return None
    if match := _ALIASED.fullmatch(plain):
        if not _AMBIGUOUS_EXTENSION.search(match[2]) and (_LEGACY_END.search(match[2]) or _SHORT_NEGATION.search(match[2])):
            return _parts(match[1], match[2], verification_only=True)
        return None
    if _AMBIGUOUS_EXTENSION.search(plain):
        return None
    if match := _duration_match(plain):
        return _parts(match['subject'],plain[match.start('event'):],verification_only=True)
    if match := _LOCATIVE_COMPARISON.fullmatch(plain):
        if match[3] != match[4]:
            return _parts(match[1], match[2], verification_only=True)
    if (match := _LEGACY.fullmatch(plain)) and _SHORT_NEGATION.search(match[2]):
        return _parts(match[1], match[2], verification_only=True)
    return None


def _parts(subject, tail, *, verification_only=False):
    subject = subject.strip()
    if subject in {'나', '너', '저', '우리', '그', '그녀', '이것', '그것'} or re.match(r'(?:내|나의|저의|우리)\s', subject):
        return None
    parts = {'subject':subject, 'tail':tail}
    return dict(parts, verification_only=True) if verification_only else parts


def _duration_match(text):
    if _AMBIGUOUS_EXTENSION.search(text) or _DURATION_CONDITIONS.search(text):
        return None
    return _DURATION.fullmatch(text)


def duration_assertion(question):
    match=_duration_match(question.strip().rstrip('.。'))
    if not match or not _parts(match['subject'],match['event']):
        return None
    return match.groupdict()


def duration_source_binding(spec, source):
    """A number must refer to the same subject and event in the same sentence."""
    from app.services.membership_context import source_sentences
    from app.services.nli_input import plain_inline
    plain,_=plain_inline(source)
    subject=re.escape(spec['subject'])
    lead=rf'^(?:현재\s+)?{subject}(?:은|는|이|가)\s+'
    orbit=re.fullmatch(r'(.{1,40}?)(?:을|를)\s+한\s+바퀴\s+도는',spec['event'])
    period=(r'(?:(?P<approx>약|대략)\s+)?(?P<value>\d{1,7}(?:\.\d{1,6})?)\s*'
            r'(?P<unit>초|분|시간|일|주|개월|달|년|해)(?:을|를)?\s*주기')
    matches=[]
    for span in source_sentences(plain):
        sentence=span[0].strip()
        if len(sentence)>500 or not re.match(lead,sentence):
            continue
        if _AMBIGUOUS_EXTENSION.search(sentence.rstrip('.。')) or re.search(r'아니|않|추정|가정',sentence):
            continue
        copied_duration=_duration_match(sentence.rstrip('.。'))
        if copied_duration and copied_duration['event']==spec['event']:
            matches.append(copied_duration.groupdict())
        if orbit and (found:=re.match(
                lead+rf'{re.escape(orbit[1])}(?:을|를|으로부터|의\s+주위를)\s+[^.!。]{{0,130}}?(?<![\w.])'
                +period+r'(?:로)?\s+공전\s*(?:한다|합니다)[.。]?$',sentence)):
            matches.append(found.groupdict())
    return matches[0] if len(matches)==1 else None


def duration_has_separate_ranges(question, source):
    """A conservative veto, not numerical truth or an inferred refutation."""
    units={'초':(1,1),'분':(60,60),'시간':(3600,3600),'일':(86400,86400),'주':(604800,604800),
           '개월':(2419200,2678400),'달':(2419200,2678400),'년':(31536000,31622400),'해':(31536000,31622400)}
    def bounds(item):
        value=Decimal(item['value'])
        lower,upper=units[item['unit']]
        # Comparison veto only. Use generous padding for rounded numbers;
        # overlap is not evidence that the values are equivalent.
        return value*lower*Decimal('.8'),value*upper*Decimal('1.2')
    a,b=bounds(question),bounds(source)
    return a[1]<b[0] or b[1]<a[0]


def neutral_assertion_metadata(text):
    """Recover only a simple actor/object/event, dropping asserted instruments.

    All search words are copied. No weapon, person, date or expected label
    dictionaries. Other constructions are left for the model, not guessed.
    """
    parts = assertion_parts(text)
    if not parts or parts.get('verification_only'):
        return None
    tail = parts['tail']
    event = re.search(r'(?<![가-힣])([가-힣]{2,12})(?:했다|한다|하였다|합니다|했습니다|되었다|된다)$', tail)
    if not event or re.search(r'않|못|아니|없이|만으로|항상|모든|반드시|전혀|오직|\d', tail):
        return None  # Do not strip a condition or negate it by normalization.
    objects = re.findall(r'(?<![\w가-힣])([가-힣A-Za-z][가-힣A-Za-z-]{1,23})(?:을|를)(?=\s)', tail)
    terms = list(dict.fromkeys([*objects[:2], event[1]]))
    if not objects:
        return None  # A bare subject/predicate is too broad for empty-plan recovery.
    return {**parts, 'terms': terms}
