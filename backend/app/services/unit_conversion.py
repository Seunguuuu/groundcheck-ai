"""Bind exact volume conversions to written values, not a conversion table."""
import re
from decimal import Decimal

from app.services.definition_context import BLOCK
from app.services.membership_context import TEMPORAL, source_sentences

_ALIASES = {
    '세제곱미터':'m³', 'm³':'m³', 'm3':'m³',
    '리터':'L', 'L':'L', 'l':'L', 'ℓ':'L',
    '밀리리터':'mL', 'mL':'mL', 'ml':'mL', '㎖':'mL',
    '세제곱센티미터':'cm³', 'cm³':'cm³', 'cm3':'cm³',
}
_UNIT = '|'.join(map(re.escape, sorted(_ALIASES,key=len,reverse=True)))
_NUM = r'(?:[0-9]{1,3}(?:,[0-9]{3}){1,2}|[0-9]{1,9})(?:\.[0-9]{1,8})?'
_COLUMN = re.compile(rf'(?:({_UNIT})\s*(?:환산|변환)?|(?:환산|변환)\s*\(({_UNIT})\))')
_CONVERSION = re.compile(
    rf'(?P<left>{_NUM})\s*(?P<left_unit>{_UNIT})(?:은|는|이|가|\s*=)\s*'
    rf'(?P<right>{_NUM})\s*(?P<right_unit>{_UNIT})(?:이다|입니다|와\s*같다|와\s*같습니다|에\s*해당한다|에\s*해당합니다)?'
)


def unit_conversion_spec(text):
    if not isinstance(text,str) or len(text)>130:
        return None
    body=text.strip().rstrip('.。')
    match=_CONVERSION.fullmatch(body)
    if not match or ('=' not in body and match.end('right_unit')==len(body)):
        return None
    units=tuple(_ALIASES[match[k]] for k in ('left_unit','right_unit'))
    values=tuple(Decimal(match[k].replace(',','')) for k in ('left','right'))
    if units[0]==units[1] or any(n<=0 for n in values):
        return None
    return {'units':units,'values':values,'subject':match['left_unit'],
            'target':match['right_unit'],'tail':body[match.start('right'):]}


def unit_conversion_relation(spec, source):
    """Compare exact same ordered units and left quantity (or equal reverse)."""
    from app.services.nli_input import plain_inline
    if len(source)>850 or BLOCK.search(source) or TEMPORAL.search(source):
        return None
    plain,_=plain_inline(source)
    if re.search(r'약\s*[0-9]|대략|정도|반면|이상|이하|또는|아니|않|≒|≈',plain):
        return None
    windows=list(source_sentences(plain))
    # Do not extract one equality from prose that offers competing numbers.
    if len(windows)!=1 or not (row:=unit_conversion_spec(windows[0][0])):
        return None
    units,values=row['units'],row['values']
    if units==spec['units'][::-1]:
        values=values[::-1]
        units=units[::-1]
    if units!=spec['units'] or values[0]!=spec['values'][0]:
        return None
    return 'supported' if values[1]==spec['values'][1] else 'refuted'


def unit_discovery_role(spec, text):
    """Find a visible row/column or both units, with no table verdict."""
    from app.services.nli_input import plain_inline
    from app.services.passage_quality import valid_markdown_table
    if valid_markdown_table(text):
        rows=[[plain_inline(c.strip())[0] for c in line.strip()[1:-1].split('|')]
              for line in text.strip().splitlines() if line.strip()]
        destinations=[i for i,h in enumerate(rows[0]) if (m:=_COLUMN.fullmatch(h))
                      and _ALIASES[m[1] or m[2]]==spec['units'][1]]
        start=[i for i,h in enumerate(rows[0]) if re.fullmatch(r'(?:기준\s*단위|변환\s*전|원래\s*단위|단위)(?:\s*\(From\))?',h,re.I)]
        if len(start)!=1 or len(destinations)!=1 or start==destinations:
            return 'off_scope'
        selected=[]
        for row in rows[2:]:
            match=re.fullmatch(rf'({_NUM})\s*({_UNIT})',row[start[0]])
            if match and _ALIASES[match[2]]==spec['units'][0] and Decimal(match[1].replace(',',''))==spec['values'][0]:
                selected.append(row[destinations[0]])
        return 'scoped_table' if len(selected)==1 and re.fullmatch(_NUM,selected[0]) else 'off_scope'
    plain,_=plain_inline(text)
    found={_ALIASES[m[1]] for m in re.finditer(rf'(?<![A-Za-z가-힣])({_UNIT})(?![A-Za-z])',plain)}
    return 'same_scope' if set(spec['units'])<=found else 'off_scope'
