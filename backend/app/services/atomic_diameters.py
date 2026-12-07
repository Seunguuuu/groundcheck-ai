"""Explicit numerical diameter statements; no conversions or source rewriting."""
import re
from decimal import Decimal

from app.services.comparative_scope import pair_comparison_spec
from app.services.definition_context import BLOCK
from app.services.membership_context import TEMPORAL
from app.services.nli_input import plain_inline

_BASIS=r'(?:적도|극|평균)'
_ATTRIBUTE=rf'{_BASIS}\s*(?:직경|지름)'
_NUMBER=r'(?:[0-9]{1,3}(?:,[0-9]{3}){1,3}|[0-9]{1,12})(?:\.[0-9]{1,8})?'
_READING=rf'{_ATTRIBUTE}\s*{_NUMBER}\s*(?:km|mi|m)'
_ITEM=re.compile(rf'(?P<label>(?P<basis>{_BASIS})\s*(?:직경|지름))\s*(?P<value>{_NUMBER})\s*(?P<unit>km|mi|m)')
_DIRECTION=r'큽니다|크다|작습니다|작다|깁니다|길다|짧습니다|짧다'


def _items(text):
    rows={}
    for m in _ITEM.finditer(text):
        if m['basis'] in rows:return {}
        rows[m['basis']]={'value':m['value'],'unit':m['unit'],'label':m['label']}
    return rows


def _direction_matches(direction,numbers):
    if direction.startswith(('크','큽','길','깁')):
        return numbers[0]>numbers[1]
    return numbers[0]<numbers[1]


def numeric_diameter_claim(question,fact):
    spec=pair_comparison_spec(question)
    if not spec or spec['property']!='지름' or len(fact)>500:
        return None
    for a,b in ((spec['subject'],spec['reference']),(spec['reference'],spec['subject'])):
        pattern=(rf'{re.escape(a)}의\s+(?P<left>{_READING}(?:\s*(?:와|과|,|및)\s*{_READING})?)'
                 rf'(?:는|은)\s+{re.escape(b)}의\s+(?P<right>{_READING}(?:\s*(?:와|과|,|및)\s*{_READING})?)'
                 rf'보다\s+(?P<direction>{_DIRECTION})[.。]?')
        if m:=re.fullmatch(pattern,fact.strip()):
            left,right=_items(m['left']),_items(m['right'])
            if left and list(left)==list(right) and all(left[k]['unit']==right[k]['unit'] for k in left):
                if spec.get('basis') and set(left)!={spec['basis']}:return None
                return {'left_name':a,'right_name':b,'left':left,'right':right,'direction':m['direction']}
    return None


def atomic_diameter_facts(question,fact):
    parsed=numeric_diameter_claim(question,fact)
    if not parsed or len(parsed['left'])!=2:
        return [fact]
    left,right=parsed['left'],parsed['right']
    def render(row):
        return f"{row['label']} {row['value']}{row['unit']}"
    return [f"{parsed['left_name']}의 {render(l)}는 {parsed['right_name']}의 {render(right[k])}보다 {parsed['direction']}."
            for k,l in left.items()]


def diameter_scope_held(question,claim):
    spec=pair_comparison_spec(question)
    return bool(spec and spec['property']=='지름' and
        len({m[0] for m in re.finditer(_BASIS+ r'(?=\s*(?:직경|지름))',claim)})>1)


def scoped_diameter_input(parsed,source):
    """One contiguous source, exact unit and named basis on both sides."""
    if len(parsed['left'])!=1 or len(source)>850 or BLOCK.search(source) or TEMPORAL.search(source):
        return None
    plain,_=plain_inline(source)
    if re.search(r'약|대략|아니|않|비유|반면|또는|이상|이하|\.\.\.|\n\s*\n',plain):
        return None
    basis=next(iter(parsed['left']))
    values=[]
    # Require two contiguous explicit rows. No matching a later occurrence
    # from another paragraph or stealing one entity's number for the other.
    rows=re.split(r'(?<=[.。])\s+|\n',plain.strip())
    if len(rows)!=2:return None
    for key in ('left','right'):
        name=parsed[f'{key}_name']
        groups=[m[1] for row in rows if (m:=re.fullmatch(
            rf'\s*{re.escape(name)}(?:의|은|는)?\s+({_READING}(?:\s*(?:와|과|,|및)\s*{_READING}){{0,2}})[.。]?\s*',row))]
        if not groups:
            groups=[f"{m[1]} {m[2]}{m[3]}" for row in rows if (m:=re.fullmatch(
                rf'\s*{re.escape(name)}의\s+({_ATTRIBUTE})(?:은|는|이|가)\s+({_NUMBER})\s*(km|mi|m)(?:입니다|이다)[.。]?\s*',row))]
        if len(groups)!=1 or not (item:=_items(groups[0]).get(basis)) or item['unit']!=parsed[key][basis]['unit']:
            return None
        values.append(item['value'])
    numbers=[Decimal(v.replace(',','')) for v in values]
    claimed=[Decimal(parsed[k][basis]['value'].replace(',','')) for k in ('left','right')]
    return {'basis':basis,'unit':parsed['left'][basis]['unit'],'raw_values':values,
            'values_match':numbers==claimed,'direction_matches':_direction_matches(parsed['direction'],numbers),'truth_judgment':False}
