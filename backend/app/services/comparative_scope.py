"""Copy a narrow, explicit Korean comparison; never assert external facts."""
import re
from decimal import Decimal

from app.services.definition_context import BLOCK
from app.services.membership_context import TEMPORAL, source_sentences

_NOUN = r'[가-힣][가-힣 ]{0,30}?'
_PROPERTIES = {
    '끓는점': (r'높', r'낮'),
    '밀도': (r'높|크|무겁', r'낮|작|가볍'),
    '길이': (r'길', r'짧'),
    '높이': (r'높', r'낮'),
    '속도': (r'빠르', r'느리'),
    '지름': (r'크|길', r'작|짧'),
    '면적': (r'크|넓', r'작|좁'),
}
_SAME_CONDITION = re.compile(r'^(?:같은|동일(?:한)?)\s+(?P<axis>기압|압력|온도|질량|부피)에서\s+')
# Only wording aliases: never substitute one physical condition for another.
_PROPERTY_ALIASES = {'비등점':'끓는점','직경':'지름'}
_PROPERTY_SEARCH_TERMS = {name:alias for alias,name in _PROPERTY_ALIASES.items()}
_DIAMETER_BASIS = {'평균':'mean','적도':'equatorial','극':'polar'}
_UNBOUND_NAME = re.compile(r'(?:[은는이가을를]\s|와\s|과\s|및\s|또는|혹은|않|아니|이전|나중)')
_STEMS = '|'.join(p for pair in _PROPERTIES.values() for p in pair)
_VALUE = rf'(?P<stem>{_STEMS}|큽)(?:습니다|니다|다|기\s+때문에)'
_QUESTION = re.compile(
    rf'(?P<subject>{_NOUN})(?:은|는|이|가)\s+(?P<reference>{_NOUN})보다\s+'
    rf'(?:(?P<basis>{"|".join(_DIAMETER_BASIS)})\s*)?'
    rf'(?P<property>{"|".join([*_PROPERTIES,*_PROPERTY_ALIASES])})(?:가|이|는|은)\s+(?:더\s+)?(?:{_VALUE})[.]?'
)


def _direction(property_name, stem):
    stem = '크' if stem=='큽' else stem
    high, low = _PROPERTIES[property_name]
    if re.fullmatch(high, stem):
        return 'greater'
    if re.fullmatch(low, stem):
        return 'less'
    return None


def comparative_spec(question):
    match = _QUESTION.fullmatch(question.strip())
    if not match or '때문에' in match[0] or BLOCK.search(question):
        return None
    attribute = _PROPERTY_ALIASES.get(match['property'],match['property'])
    if match['basis'] and attribute!='지름':
        return None
    relation = _direction(attribute, match['stem'])
    if not relation:
        return None
    return {'subject':match['subject'],'reference':match['reference'],
            'property':attribute,'direction':relation,**({'basis':match['basis']} if match['basis'] else {})}


def pair_comparison_spec(question):
    spec = comparative_spec(question.strip().removesuffix('。'))
    if (spec and spec['property'] in {'지름','면적'} and spec['subject'] != spec['reference']
            and not any(_UNBOUND_NAME.search(spec[k]) or TEMPORAL.search(spec[k]) for k in ('subject','reference'))):
        return spec
    return None


def pair_comparison_search(question, requirement, phase):
    spec = pair_comparison_spec(question)
    if not spec or requirement.get('subject') != spec['subject'] or requirement.get('attribute') != 'planned_fact':
        return None
    attribute = _PROPERTY_SEARCH_TERMS.get(spec['property'],spec['property']) if phase=='research' else spec['property']
    suffix = {'initial':'비교','research':'크기 비교','repair':'비교 공식 원문'}[phase]
    basis=spec.get('basis')
    if not basis and spec['property']=='지름' and phase=='research':
        basis='적도'  # Discovery variant only, not a condition added to the claim.
    attribute=' '.join(filter(None,[basis,attribute]))
    return {'query':f"{spec['subject']} {spec['reference']} {attribute} {suffix}",
            'axis':'paired_comparison','phase':phase,'strategy':'copied-pair-comparison-v103',
            'discovery_basis':basis,'question_basis':spec.get('basis'),
            'truth_judgment':False,'additional_search_requests':0}


def primary_pair_query(spec):
    """Find publisher documents with registered aliases, never translate evidence."""
    from app.services.reference_sources import SUBJECT_ALIASES
    names=(spec['subject'],spec['reference'])
    english=[next((v for v in SUBJECT_ALIASES.get(n,()) if re.fullmatch(r'[A-Za-z][A-Za-z -]{1,44}',v)),None)
             for n in names]
    basis=spec.get('basis') or ('평균' if spec['property']=='지름' else None)
    if all(english):
        attribute='diameter' if spec['property']=='지름' else 'surface area'
        return ' '.join(filter(None,[*english,_DIAMETER_BASIS.get(basis),attribute,'data comparison table']))
    return ' '.join(filter(None,[*names,basis,spec['property'],'비교표']))


def basis_in_scope(spec, text):
    expected=spec.get('basis')
    if not expected:
        return True
    found={name for name,alias in _DIAMETER_BASIS.items() if re.search(
        rf'{name}\s*(?:지름|직경)|\b{alias}\s+diameter\b',text,re.I)}
    return found=={expected}


def pair_comparison_relation(spec, source):
    """Check operand order and property; the caller must still run raw NLI."""
    from app.services.nli_input import plain_inline
    if len(source)>850 or BLOCK.search(source) or TEMPORAL.search(source):
        return None
    plain,_ = plain_inline(source)
    # Do not trim away competing statements, limitations or conditions.
    if re.search(r'않|아니|반면|반대|또는|혹은|다르게|따라|기준|에서는',plain):
        return None
    outcomes=[]
    for sentence in source_sentences(plain):
        row=pair_comparison_spec(sentence[0])
        if (not row or row['property']!=spec['property'] or row.get('basis')!=spec.get('basis')
                or {row['subject'],row['reference']}!={spec['subject'],spec['reference']}):
            continue
        same = (row['direction']==spec['direction']) == (row['subject']==spec['subject'])
        outcomes.append('supported' if same else 'refuted')
    # Multiple mentions can carry different scopes: leave them to review.
    terms='|'.join(map(re.escape,{spec['property'],_PROPERTY_SEARCH_TERMS.get(spec['property'],spec['property'])}))
    return outcomes[0] if len(outcomes)==1 and len(re.findall(terms,plain))==1 else None


def conditioned_comparison_spec(text):
    text = text.strip()
    condition = _SAME_CONDITION.match(text)
    if not condition or len(text) > 160:
        return None
    spec = comparative_spec(text[condition.end():].rstrip('。') if text.endswith('。') else text[condition.end():])
    if (not spec or spec['subject'] == spec['reference']
            or any(_UNBOUND_NAME.search(spec[k]) for k in ('subject','reference'))):
        return None
    return {**spec,'condition':condition[0].strip(),'condition_axis':condition['axis'],
            'body':text[condition.end():]}


def conditioned_comparison_search(question, requirement, phase):
    spec = conditioned_comparison_spec(question)
    if not spec or requirement.get('subject') != spec['subject'] or requirement.get('attribute') != 'planned_fact':
        return None
    suffix = {'initial':'비교','research':'비교','repair':'비교 공식 원문'}[phase]
    attribute = _PROPERTY_SEARCH_TERMS.get(spec['property'],spec['property']) if phase=='research' else spec['property']
    condition = spec['condition']
    if phase=='research':
        condition = re.sub(r'^(?:같은|동일(?:한)?)',lambda m:'동일' if m[0]=='같은' else '같은',condition)
    return {'query':f"{spec['subject']} {spec['reference']} {attribute} {condition} {suffix}",
            'axis':'conditioned_comparison','phase':phase,'strategy':'neutral-comparison-variants-v99',
            'truth_judgment':False,'additional_search_requests':0}


def conditioned_comparison_evidence(spec, text):
    """Require one explicit scoped comparison in its parent, in either direction."""
    if conditioned_comparison_table(spec,text):
        return True
    from app.services.nli_input import plain_inline
    plain,_ = plain_inline(text)
    if len(plain)>1200 or BLOCK.search(plain) or TEMPORAL.search(plain):
        return False
    if re.search(r'않|아니|반대|반면|또는|혹은|일반화|취소',plain):
        return False
    # Do not infer the condition from unrelated sentences, or silently pick a
    # comparison out of a parent discussing several values of this property.
    names=[spec['property']]
    if alias:=_PROPERTY_SEARCH_TERMS.get(spec['property']):
        names.append(alias)
    attributes='|'.join(map(re.escape,names))
    if len(re.findall(rf'(?:{attributes})(?:은|는|이|가)\s+',plain)) != 1:
        return False
    axis=re.escape(spec['condition_axis'])
    conditions = rf'(?:같은|동일(?:한)?)\s+{axis}에서\s+(?:비교했다|비교하였다|비교했습니다|측정했다|측정하였다|측정했습니다)[.。]?'
    left,right=map(re.escape,(spec['subject'],spec['reference']))
    pair=rf'(?:(?:{left})(?:와|과)\s+{right}|(?:{right})(?:와|과)\s+{left})'
    sentences=source_sentences(plain)
    for i,sentence in enumerate(sentences):
        parsed = conditioned_comparison_spec(sentence[0])
        if parsed and parsed['condition_axis'] != spec['condition_axis']:
            continue
        if not parsed and i:
            previous = sentences[i-1]
            # Only inherit an explicit condition for the exact two named
            # operands from an immediately preceding sentence in the same paragraph.
            start = sentence.start()+len(sentence[0])-len(sentence[0].lstrip())
            gap = plain[previous.end():start]
            lead = re.fullmatch(rf'{pair}(?:을|를|은|는)\s+{conditions}',previous[0].strip())
            if lead and not re.search(r'\n\s*\n',gap):
                parsed=comparative_spec(sentence[0].strip().rstrip('。'))
        if (parsed and parsed['property'] == spec['property'] and parsed.get('basis')==spec.get('basis')
                and {parsed['subject'],parsed['reference']} == {spec['subject'],spec['reference']}):
            return True
    return False


def conditioned_comparison_table(spec, text):
    """Bind exact rows, columns and units; candidate only, never an NLI label."""
    from app.services.passage_quality import valid_markdown_table
    if (spec['condition_axis'] not in {'압력','기압'} or spec['property']!='끓는점'
        or len(text)>1000 or not valid_markdown_table(text)):
        return False
    lines=text.strip().splitlines()
    if len(lines)!=4:
        return False  # No merging/filling rows or guessing which trials to use.
    header,_,left,right=[[x.strip() for x in line.strip()[1:-1].split('|')] for line in lines]
    if len(header)!=3 or len(set(header))!=3:
        return False
    sample=pressure=boiling=None
    for i,name in enumerate(header):
        if name in {'시료','물질','시료명','용액'}:
            sample=i
        elif re.fullmatch(r'(?:기압|압력)(?:\s*\((?:atm|kPa|Pa|bar|mmHg)\))?',name,re.I):
            pressure=i
        elif re.fullmatch(r'(?:끓는점|비등점)(?:\s*\((?:°C|℃|섭씨|K|°F|℉)\))?',name,re.I):
            boiling=i
    if None in (sample,pressure,boiling) or {left[sample],right[sample]}!={spec['subject'],spec['reference']}:
        return False

    def quantities(column, units, aliases):
        header_match=re.search(r'\(([^()]+)\)$',header[column])
        common=header_match[1].casefold() if header_match else None
        common=aliases.get(common,common)
        result=[]
        for row in (left,right):
            value=re.fullmatch(rf'(-?\d{{1,7}}(?:\.\d{{1,7}})?)\s*({units})?',row[column],re.I)
            if not value:
                return []
            unit=value[2].casefold() if value[2] else common
            unit=aliases.get(unit,unit)
            if not unit or (common and unit!=common):
                return []
            result.append((Decimal(value[1]),unit))
        return result

    conditions=quantities(pressure,r'atm|kPa|Pa|bar|mmHg',{})
    readings=quantities(boiling,r'°C|℃|섭씨|K|°F|℉',{'℃':'°c','섭씨':'°c','℉':'°f'})
    return bool(conditions and readings and conditions[0]==conditions[1] and conditions[0][0]>0
                and readings[0][1]==readings[1][1])


def comparative_source(spec, text):
    """Extract one direction without rewriting or discarding the parent context."""
    if len(text)>850 or BLOCK.search(text) or TEMPORAL.search(text):
        return None
    if re.search(r'아니|않|없|반대|반면|같거나|혹은|또는|하고는|이상|이하',text):
        return None
    subject, attribute = map(re.escape,(spec['subject'],spec['property']))
    attribute=(re.escape(spec['basis'])+r'\s*'+attribute) if spec.get('basis') else attribute
    reference = re.escape(spec['reference'])
    # A short form is only an alignment candidate, never equivalent evidence
    # that proves the omitted state qualification.
    alternate = re.fullmatch(r'액체\s+상태의\s+('+_NOUN+r')', spec['reference'])
    reference = rf'(?:{reference}|{re.escape(alternate[1])})' if alternate else reference
    matchers = (
        re.compile(rf'^\s*(?P<anaphora>이\s+)?{subject}(?:은|는|이|가)\s+(?P<ref>{reference})보다\s+'
                   rf'{attribute}(?:가|이|는|은)\s+(?:더\s+)?(?:{_VALUE})(?=[\s,.]|$)'),
        re.compile(rf'(?:^|{attribute}(?:을|를)\s+비교하면\s+)\s*(?P<ref>{reference})보다\s+{subject}의\s+'
                   rf'{attribute}(?:가|이|는|은)\s+(?:더\s+)?(?:{_VALUE})(?=[\s,.]|$)'),
    )
    sentences = source_sentences(text)
    if len(sentences)>5:
        return None
    windows=[]
    for i, sentence in enumerate(sentences):
        for pattern in matchers:
            match = pattern.search(sentence[0])
            if not match:
                continue
            anaphora=bool(match.groupdict().get('anaphora'))
            if anaphora and (i != 1 or not re.match(
                    rf'^상압에서\s+{subject}\s+[A-Za-z][A-Za-z0-9-]{{0,7}}(?:은|는|이|가)\s+', sentences[0][0])):
                continue
            # A mid-sentence comparison must stay anchored to the same subject.
            if match.start() and not re.match(rf'^\s*{subject}(?:은|는|이|가)\s+',sentence[0]):
                continue
            core=match[0].strip()
            start=sentence.start()+match.start()+len(match[0])-len(match[0].lstrip())
            direction=_direction(spec['property'],match['stem'])
            if not direction:
                continue
            windows.append({'text':core,'start':start,'end':start+len(core),'direction':direction,
                'narrowed_context':anaphora or match['ref']!=spec['reference'] or bool(match.start()),
                'offset_basis':'original_source_text'})
    # An unbound mention of the same comparison, an explicit counterexample,
    # or another result in the parent is not safe to explain away.
    if len(windows)!=1 or len(re.findall(rf'{attribute}(?:가|이|는|은)\s+',text))!=1:
        return None
    return windows[0]
