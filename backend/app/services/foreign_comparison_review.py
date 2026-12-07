"""Review-only structural bindings in complete English passages and tables."""
import re
from hashlib import sha256

from app.services.nli_input import plain_inline
from app.services.passage_quality import valid_markdown_table
from app.services.reference_sources import SUBJECT_ALIASES

_BASIS={'평균':'mean','적도':'equatorial','극':'polar'}
_UNIT=r'(?:(?:km|m|mi)(?:\^?[2²])?|kilomet(?:er|re)s?|met(?:er|re)s?|miles?)'
_VALUE=r'(?:[0-9]{1,3}(?:,[0-9]{3}){1,4}|[0-9]{1,12})(?:\.[0-9]{1,8})?'
_QUALIFIED=re.compile(r'\b(?:not|wrong|myth|hypothetical|simulated|if|unless|formerly|assumed|example|fictional)\b|[?？]|\[\.\.\.\]',re.I)
MAX_REVIEW_TABLE=24000
INLINE_REVIEW_LIMIT=4800


def _names(name):
    return [v for v in SUBJECT_ALIASES.get(name,()) if re.fullmatch(r'[A-Za-z][A-Za-z -]{1,44}',v)]


def discovery_pair(query):
    """Reserve bounded body slots for the exact bilingual discovery query."""
    if not query.endswith(' 기관 원문'):
        return None
    alias={english.casefold():name for name in SUBJECT_ALIASES for english in _names(name)}
    names='|'.join(map(re.escape,sorted(alias,key=len,reverse=True)))
    match=re.fullmatch(rf'({names}) ({names}) (?:(mean|equatorial|polar) )?(diameter|surface area) data(?: comparison table)? 기관 원문',query,re.I)
    if not match or match[1].casefold()==match[2].casefold():
        return None
    return {'subject':alias[match[1].casefold()],'reference':alias[match[2].casefold()],
            'property':'면적' if match[4].casefold()=='surface area' else '지름',
            'discovery_basis':match[3].casefold() if match[3] else None}


def _property(spec):
    return r'(?:(?P<basis>mean|equatorial|polar)\s+)?diameter' if spec['property']=='지름' else r'(?P<basis>surface)\s+area'


def _unit(value):
    if not value:
        return None
    value=value.casefold().replace('^','').replace('²','2')
    if re.fullmatch(r'kilomet(?:er|re)s?',value):return 'km'
    if re.fullmatch(r'met(?:er|re)s?',value):return 'm'
    if value in {'mile','miles'}:return 'mi'
    return value


def _reading(cell, header_unit, area):
    match=re.fullmatch(rf'({_VALUE})(?:\s*({_UNIT}))?',cell,re.I)
    if not match:return None
    unit=_unit(match[2])
    if header_unit and unit and header_unit!=unit:return None
    resolved=unit or header_unit
    return (match[1],resolved) if resolved and resolved.endswith('2')==area else None


def original_table_excerpt(text, row_positions):
    """Separate literal lines for display only; never form a new table."""
    if len(text)<=INLINE_REVIEW_LIMIT:
        return None
    lines=[(i,line) for i,line in enumerate(text.splitlines(),1) if line.strip()]
    chosen=sorted(set(row_positions))
    if not chosen or len(chosen)>4 or any(len(lines[i][1])>1100 for i in (0,*chosen)):
        return None
    span=lambda i:{'line':lines[i][0],'text':lines[i][1]}
    return {'header':span(0),'rows':[span(i) for i in chosen],
            'table_sha256':sha256(text.encode()).hexdigest(),'table_line_count':len(lines)}


def review_table_rows(plain, *, allow_blank_corner=False, allow_repeated_footer=False):
    lines=[line.strip() for line in plain.splitlines() if line.strip()]
    if allow_repeated_footer and len(lines)>=4 and lines[0].startswith('|') and lines[-1].startswith('|'):
        first,last=([cell.strip().casefold() for cell in line[1:-1].split('|')] for line in (lines[0],lines[-1]))
        # Real tables sometimes repeat the header as a footer. Accept only an
        # exact repeat at the end; the stored source is never rewritten.
        if first==last:
            lines=lines[:-1]
    if not valid_markdown_table('\n'.join(lines),allow_blank_corner=allow_blank_corner):
        return None
    rows=[[c.strip() for c in line[1:-1].split('|')] for line in lines]
    # A second divider may belong to an adjacent table flattened by extraction.
    if any(all(re.fullmatch(r':?-{3,}:?',cell) for cell in row) for row in rows[2:]):
        return None
    return rows


def comparison_binding(spec, text):
    """Return scope diagnostics only. Do not compare values or create evidence."""
    if len(text)>MAX_REVIEW_TABLE:
        return None
    table_options={'allow_blank_corner':True,'allow_repeated_footer':True}
    raw_rows=review_table_rows(text,**table_options) if text.lstrip().startswith('|') else None
    # Unrelated question-marked labels (e.g. Ring System?) do not invalidate
    # an explicit different row. Target labels and exact numeric cells still
    # must match completely; other caveats are never stripped.
    if _QUALIFIED.search(text.replace('?','').replace('？','') if raw_rows else text):
        return None
    plain,_=plain_inline(text)
    # Relative Markdown links are common in public fact sheets. Only their
    # visible labels are used to bind columns; raw source text stays unchanged.
    plain=re.sub(r'\[([^\[\]\n]{1,70})\]\(((?!//)[A-Za-z0-9_./#-]{1,140})\)',r'\1',plain)
    subject,reference=spec['subject'],spec['reference']
    groups=[_names(subject),_names(reference)]
    if not all(groups) or {v.casefold() for v in groups[0]} & {v.casefold() for v in groups[1]}:
        return None
    prop=_property(spec)
    basis_required=_BASIS.get(spec.get('basis'))
    area=spec['property']=='면적'
    rows_by_name=[[],[]]
    relevant_rows=set()
    kind='table' if raw_rows else 'paragraph'
    def append(index,label,value,header_unit=None):
        basis=label['basis'].casefold() if label['basis'] else 'unspecified'
        rows_by_name[index].append((basis,_reading(value,header_unit,area)))
    if kind=='table':
        if not (rows:=review_table_rows(plain,**table_options)) or len(rows)!=len(raw_rows) or len(rows[0])!=len(raw_rows[0]):
            return None
        label_pattern=re.compile(rf'{prop}(?:\s*(?:\((?P<u>{_UNIT})\)|\[(?P<v>{_UNIT})\]))?',re.I)
        for index,names in enumerate(groups):
            is_name=lambda value: value.casefold() in {n.casefold() for n in names}
            # Entity columns/property rows or entity rows/property columns.
            for column in range(1,len(rows[0])):
                if is_name(rows[0][column]):
                    for position,row in enumerate(rows[2:],2):
                        if label:=label_pattern.fullmatch(row[0]):
                            append(index,label,row[column],_unit(label['u'] or label['v']))
                            relevant_rows.add(position)
                if label:=label_pattern.fullmatch(rows[0][column]):
                    for position,row in enumerate(rows[2:],2):
                        if is_name(row[0]):
                            append(index,label,row[column],_unit(label['u'] or label['v']))
                            relevant_rows.add(position)
    elif len(plain)<=1200 and not re.search(r'\n\s*\n',plain):
        for index,names in enumerate(groups):
            name='|'.join(map(re.escape,names))
            for sentence in re.split(r'(?<=[.!])\s+|\n+',plain):
                pattern=(rf'\s*(?:{name})(?:[’\x27]s\s+|\s+has\s+(?:(?:a|an)\s+)?){prop}'
                    rf'\s+(?:is|of|measures)\s+(?:about\s+|approximately\s+)?(?P<reading>{_VALUE}\s*{_UNIT})\.?\s*')
                if match:=re.fullmatch(pattern,sentence,re.I):
                    append(index,match,match['reading'])
    if not any(rows_by_name):
        return None
    bases=sorted({basis for rows in rows_by_name for basis,_ in rows})
    matches=[]; readings=[]
    for basis in bases:
        if basis_required and basis_required!=basis:continue
        left,right=([value for axis,value in rows if axis==basis] for rows in rows_by_name)
        if len(left)==len(right)==1 and left[0] and right[0] and left[0][1]==right[0][1]:
            matches.append({'basis':basis,'unit':left[0][1]})
            readings.append({'basis':basis,'unit':left[0][1],'values':[left[0][0],right[0][0]]})
    excerpt=original_table_excerpt(text,relevant_rows) if kind=='table' else None
    if len(text)>INLINE_REVIEW_LIMIT and not excerpt:
        return None
    return {'method':'english-comparison-bindings-v107','status':'comparable_basis_and_unit' if matches else 'scope_or_unit_held',
            'format':kind,'requested_basis':basis_required,'basis_units':matches,'observed_bases':bases,
            'subject_count':sum(bool(rows) for rows in rows_by_name),'truth_judgment':False,
            'source_readings':readings,
            **({'table_excerpt':excerpt} if excerpt else {})}
