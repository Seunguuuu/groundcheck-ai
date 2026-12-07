"""Review-only English unit definitions and standards document discovery."""
import re
from decimal import Decimal

from app.services.foreign_comparison_review import MAX_REVIEW_TABLE, INLINE_REVIEW_LIMIT, original_table_excerpt, review_table_rows
from app.services.nli_input import plain_inline
from app.services.passage_quality import valid_markdown_table

UNIT_TERMS={'m³':'cubic metre','cm³':'cubic centimetre','L':'litre','mL':'millilitre'}
_UNITS={
    'm³':r'(?:cubic met(?:re|er)s?|m(?:³|\^?3))',
    'cm³':r'(?:cubic centimet(?:re|er)s?|cm(?:³|\^?3))',
    'L':r'(?:lit(?:re|er)s?|[Ll]|ℓ)',
    'mL':r'(?:millilit(?:re|er)s?|m[Ll])',
}
_NUM=r'(?:[0-9]{1,3}(?:,[0-9]{3}){1,3}|[0-9]{1,12})(?:\.[0-9]{1,8})?'
_QTY=re.compile(rf'(?P<value>{_NUM})\s*(?P<unit>{"|".join(_UNITS.values())})',re.I)
_EQUATION=re.compile(r'\s*(?:=|(?:is\s+)?equal\s+to|corresponds\s+to|is\s+equivalent\s+to)\s*',re.I)


def discovery_unit(query):
    if not re.search(r'\bSI volume (?:conversion|unit definition standard) 기관 원문$',query):
        return None
    prefix=query.split(' SI volume ',1)[0]
    return next(((a,b) for a,left in UNIT_TERMS.items() for b,right in UNIT_TERMS.items()
                 if a!=b and prefix==f'{left} {right}'),None)


def discovery_unit_hits(units,text):
    """Find visible unit names, not answers or parsed conversion values."""
    spellings={'L':r'(?i:lit(?:re|er)s?)|[Ll]|ℓ','mL':r'(?i:millilit(?:re|er)s?)|m[Ll]'}
    return sum(bool(re.search(rf'(?<![A-Za-z])(?:{spellings.get(name,_UNITS[name])})(?![A-Za-z0-9])',
                              text,re.I if name in {'m³','cm³'} else 0)) for name in units)


def _canonical(unit):
    if re.fullmatch(r'[A-Za-zℓ]{1,2}(?:³|\^?3)?',unit):
        return next((name for name,p in _UNITS.items() if re.fullmatch(p,unit)),None)
    return next((name for name,p in _UNITS.items() if re.fullmatch(p,unit,re.I)),None)


def _quantity(text):
    text=re.sub(r'(?<=[mc])\^\{3\}', '³',text)
    if (m:=_QTY.fullmatch(text.strip())) and (unit:=_canonical(m['unit'])):
        return unit,Decimal(m['value'].replace(',',''))
    return None


def english_unit_review(units,text,basis=None):
    """No unit arithmetic: recognize explicit association for human review."""
    if len(text)>MAX_REVIEW_TABLE:
        return None
    plain,_=plain_inline(text)
    if re.search(r'\b(?:not|approx(?:imately)?|if|hypothetical|estimate)\b|[?？]|\[\.\.\.\]',plain,re.I):
        return None
    lines=[line for line in plain.splitlines() if line.strip()]
    explicit_rows=[]
    for i,line in enumerate(lines):
        if '|' not in line:continue
        cells=[x.strip() for x in line.strip().strip('|').split('|')]
        if len(cells)==2 and cells[1].startswith('='):
            explicit_rows.append((i,cells[0],cells[1][1:].strip()))
    kind='equation_rows' if explicit_rows else 'table' if valid_markdown_table(text) else 'paragraph'
    findings,positions=[],[]
    if kind=='equation_rows':
        for i,left,right in explicit_rows:
            a,b=_quantity(left),_quantity(right)
            if not a or not b:continue
            if (a[0],b[0])==units[::-1]:a,b=b,a
            if (a[0],b[0])==units and (basis is None or a[1]==basis):
                findings.append((a[1],b[1]));positions.append(i)
    elif kind=='table':
        if not (rows:=review_table_rows(plain)):return None
        left=[i for i,h in enumerate(rows[0]) if re.fullmatch(r'(?:from|from unit|source unit|input unit)',h,re.I)]
        right=[i for i,h in enumerate(rows[0]) if (m:=re.fullmatch(r'(?:in |to )?(.+)',h,re.I)) and _canonical(m[1])==units[1]]
        if len(left)!=1 or len(right)!=1 or left==right:return None
        for i,row in enumerate(rows[2:],2):
            a=_quantity(row[left[0]])
            if a and a[0]==units[0] and (basis is None or a[1]==basis) and re.fullmatch(_NUM,row[right[0]]):
                findings.append((a[1],Decimal(row[right[0]].replace(',',''))))
                positions.append(i)
    elif len(plain)<=1200:
        for sentence in re.split(r'(?<=[.!])\s+|\n+',plain):
            parts=_EQUATION.split(sentence.strip().removesuffix('.'))
            if len(parts)!=2:continue
            readings=[_quantity(s) for s in parts]
            if not all(readings):continue
            if tuple(r[0] for r in readings)==units[::-1]:readings.reverse()
            if tuple(r[0] for r in readings)==units and (basis is None or readings[0][1]==basis):
                findings.append(tuple(r[1] for r in readings))
    if len(set(findings))!=1 or (kind in {'table','equation_rows'} and len(positions)!=1):return None
    if any(v<=0 for v in findings[0]):return None
    excerpt=original_table_excerpt(text,positions) if kind=='table' else None
    if len(text)>INLINE_REVIEW_LIMIT and not excerpt:return None
    return {'method':'english-unit-definition-v108','status':'unit_pair_and_base_quantity','format':kind,
            'units':list(units),'source_values':[format(v,'f') for v in findings[0]],
            'truth_judgment':False,**({'table_excerpt':excerpt} if excerpt else {})}
