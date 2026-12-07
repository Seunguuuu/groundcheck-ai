"""Bound first-party rule/document windows for review, not factual verdicts."""
import re
from urllib.parse import unquote, urlsplit

from app.services.sport_rules_scope import bound_title, sport_names

# Publisher discovery, not a mapping from a question to an answer or section.
_SERIES={'WCAG':('w3.org',), 'RFC':('rfc-editor.org','ietf.org'), 'ISO':('iso.org',),
         'IEC':('iec.ch',), 'IEEE':('ieee.org',)}
_ID=re.compile(r'(?<![A-Z0-9])(WCAG|RFC|ISO|IEC|IEEE)\s*[- ]?\s*(\d+(?:[.:\-]\d+){0,3})(?![\d.:\-])',re.I)
_NUMBERED=r'\d+(?:\.\d+){1,4}'
_HEADING_WORD=r'(?:Success Criterion|Section|Clause|Rule|Article|Guideline)'
_LABELLED_HEADER=re.compile(_HEADING_WORD+r'\s+\d+(?:\.\d+){0,4}\b',re.I)
_NUMBERED_HEADER=re.compile(r'(?:(?:'+_HEADING_WORD+r')\s+)?'+_NUMBERED+r'\b',re.I)
_MARKDOWN_HEADING=re.compile(r'^(?:#{1,6}[ \t]+|\*\*|__)')
_GAP=re.compile(r'\[\s*(?:\.\.\.|…)\s*\]')
STANDARD_SCAN_CHARS=500_000
# Bounded whole sections, not cut prefixes. This raises only the inspection
# window; source/language gates still determine whether a quote reaches NLI.
STANDARD_CLAUSE_CHARS=3600
_LEVEL=re.compile(r'(?i:\b(?:level|grade|class|tier)\s+)([A-Z]{1,4}\d{0,2}|\d{1,2})(?![\w-])')
_Q_LEVEL=re.compile(r'(?<![A-Za-z0-9])([A-Z]{1,4}\d{0,2}|\d{1,2})\s*(?:등급|단계|클래스|레벨)|(?:등급|단계|클래스|레벨)\s*([A-Z]{1,4}\d{0,2}|\d{1,2})(?![A-Za-z0-9])')
_RATIO=re.compile(r'(?<![\d.])\d+(?:\.\d+)?\s*(?::|대)\s*\d+(?:\.\d+)?(?![\d.])')
_TARGETS={
    'normal-size text':r'일반\s*(?:크기(?:의)?\s*)?(?:텍스트|글자|문자)|(?:텍스트|글자|문자)가\s*일반\s*크기|(?:normal|regular|standard|small)[ -](?:size[d]?[ -]|scale[d]?[ -])?text',
    'large-scale text':r'큰\s*(?:크기(?:의)?\s*)?(?:텍스트|글자|문자)|(?:텍스트|글자|문자)가\s*큰\s*크기|large[ -](?:scale[ -]|size[d]?[ -])?text',
    'indoor':r'실내|\bindoors?\b', 'outdoor':r'실외|야외|\boutdoors?\b',
    'dry conditions':r'건조\s*(?:상태|조건|환경)|\bdry\s+(?:conditions?|environment)\b',
    'wet conditions':r'습윤\s*(?:상태|조건|환경)|\bwet\s+(?:conditions?|environment)\b',
    'input':r'입력\s*(?:단자|전압|전류)|\binput\s+(?:terminal|voltage|current)\b',
    'output':r'출력\s*(?:단자|전압|전류)|\boutput\s+(?:terminal|voltage|current)\b',
}
_OPPOSITE={'normal-size text':'large-scale text','large-scale text':'normal-size text',
           'indoor':'outdoor','outdoor':'indoor','dry conditions':'wet conditions','wet conditions':'dry conditions',
           'input':'output','output':'input'}
_NORMATIVE=r'\b(?:shall|must|at least|at most|no more than|required)\b'
_STOP={'official','standard','rules','english','original','reference','specification','minimum','level','where','first','that','when','both','game','winning','points','point','table','tennis'}


def standard_id(text):
    keys={(m[1].upper(),m[2]) for m in _ID.finditer(text)}
    return next(iter(keys)) if len(keys)==1 else None


def standard_domains(query):
    spec=standard_id(query)
    return _SERIES[spec[0]] if spec else ()


def standard_catalog_entry(query):
    """Return a publisher URL lead only. Never derive a clause or answer from it."""
    spec=standard_id(query)
    if not spec:return None
    family,identifier=spec
    if family=='WCAG' and re.fullmatch(r'2\.\d',identifier):
        return {'url':f"https://www.w3.org/TR/WCAG{identifier.replace('.','')}/",'title':f'WCAG {identifier}'}
    if family=='RFC' and re.fullmatch(r'[1-9]\d{0,4}',identifier):
        return {'url':f'https://www.rfc-editor.org/rfc/rfc{identifier}.html','title':f'RFC {identifier}'}
    # Some publishers use opaque product IDs. Do not guess their paths.
    return None


def _tokens(text):
    return {w.rstrip('s') for w in re.findall(r'[a-z]{3,}',text.lower()) if w not in _STOP and w.upper() not in _SERIES}


def requested_scope(question):
    levels=set(_LEVEL.findall(question)) | {a or b for a,b in _Q_LEVEL.findall(question)}
    levels.update(re.findall(r'(?<![\w-])A{2,3}(?![\w-])',question))
    targets={name for name,pattern in _TARGETS.items() if re.search(pattern,question,re.I)}
    return {'levels':sorted(levels),'targets':sorted(targets)}


def constrained_standard(question):
    scope=requested_scope(question)
    return bool(standard_id(question) and (scope['levels'] or scope['targets']))


def publisher_bound_query(question,query):
    spec=standard_id(question)
    if not spec or standard_id(query)==spec:return query
    # The planner can omit the edition or suggest a different one. Preserve
    # the explicit user's ID and retain the planner's non-identifier terms.
    return ' '.join((f'{spec[0]} {spec[1]} '+_ID.sub(' ',query)).split())


def scoped_search_query(question,query):
    query=publisher_bound_query(question,query)
    if not constrained_standard(question):return query
    scope=requested_scope(question)
    # Gradings and applicability are search selectors. The proposed answer is not.
    protected=[m.span() for m in _ID.finditer(query)]
    neutral=_RATIO.sub(lambda m:m[0] if any(a<=m.start() and m.end()<=b for a,b in protected) else ' ',query)
    if scope['levels']:
        neutral=_LEVEL.sub(' ',_Q_LEVEL.sub(' ',neutral))
        neutral=re.sub(r'(?<![\w-])A{2,3}(?![\w-])',' ',neutral)
    # Formatting is deliberately stable so the official search cache keys keep
    # distinct scopes separate (including when a planner omits a condition).
    return ' '.join((neutral+' '+' '.join('Level '+code for code in scope['levels'])+' '+' '.join(scope['targets'])).split())


def _display_text(text):
    # Used for matching only. The returned clause preserves raw line offsets.
    text=re.sub(r'(?<!!)\[([^\[\]\n]+)\]\((?:https://|/|#)[^\s()]+\)',r'\1',text)
    text=re.sub(r'(?<!\*)\*\*([^*\n]+)\*\*(?!\*)',r'\1',text)
    return re.sub(r'(?<!_)__([^_\n]+)__(?!_)',r'\1',text)


def _section_offsets(text):
    offset=0
    for raw_line in text.splitlines(keepends=True):
        if 0<len(raw_line)<=600:
            raw=raw_line.strip()
            heading=_MARKDOWN_HEADING.match(raw)
            plain=re.sub(r'^#{1,6}[ \t]+','',_display_text(raw)).strip()
            # Markdown numbered headings may be pure numbers; plain prose must
            # explicitly identify a clause. List/TOC entries are not boundaries.
            if _LABELLED_HEADER.match(plain) or (heading and _NUMBERED_HEADER.match(plain)):
                yield offset
        offset+=len(raw_line)


def _scope_passes(scope,span):
    # Publisher Markdown often links the terms and grade to definitions.
    span=_display_text(span)
    # Source grade must be explicit inside this same clause, not in the URL,
    # page title, cross-reference, or a neighbouring criterion.
    levels=set(re.findall(r'(?:\(|\[|^|\n)\s*(?:[-*]\s+)?(?i:(?:level|grade|class|tier)\s+)([A-Z]{1,4}\d{0,2}|\d{1,2})(?![\w-])',span))
    if scope['levels'] and (len(scope['levels'])!=1 or levels!=set(scope['levels'])):return False
    if not scope['targets']:return True
    # Match the applicable default rule, not a literal target appearing only
    # in an exception or a cross-reference later in the same section.
    start=re.search(_NORMATIVE,span,re.I)
    if not start:return False
    introduction=span[:start.start()]
    tail=re.split(r'(?<=[.!?])\s+|\b(?:except|unless|excluding)\b',span[start.start():],maxsplit=1,flags=re.I)[0]
    operative=introduction+tail
    # A default text rule can apply to normal-size text without naming it,
    # if the same intact clause specifies a contrasting large-text exception.
    for target in scope['targets']:
        if re.search(_TARGETS[_OPPOSITE[target]],operative,re.I):return False
        if re.search(_TARGETS[target],operative,re.I):continue
        if (target=='normal-size text' and re.search(r'\btext\s+and\s+images\s+of\s+text\b',introduction,re.I)
                and re.search(r'\bexcept\b',span[start.end():],re.I)
                and re.search(_TARGETS['large-scale text'],span[start.end():],re.I)):continue
        return False
    return True


def standard_binding(query,url,title):
    spec=standard_id(query)
    parsed=urlsplit(url)
    if not spec or parsed.scheme!='https' or not any(parsed.hostname==d or (parsed.hostname or '').endswith('.'+d) for d in _SERIES[spec[0]]):return False
    path=unquote(parsed.path).lower()
    if re.search(r'/blog/|/news/|/understanding/|/techniques/|/drafts?/',path):return False
    series,number=spec
    declared={ (m[1].upper(),m[2]) for m in _ID.finditer(title) if m[1].upper()==series }
    if declared and declared!={spec}:return False
    # A version in the title plus a published document path, or the exact ID
    # in a canonical path (e.g. /TR/WCAG22/ or /rfc/rfc9110).
    expected=number.replace('.','') if series=='WCAG' else number
    path_ids=set(re.findall(r'(?<![a-z0-9])'+series.lower()+r'[- ]?(\d+(?:[.:\-]\d{1,7}){0,3})(?=/|\.html?$|$|-[0-9]{8}/)',path))
    if series in {'WCAG','RFC'} and not path_ids:return False  # these publishers encode the ID in their published document URLs
    if not path_ids and re.search(r'\b(?:guidance on|guide to|companion to|implementation guide|overview|tutorial|quick reference)\b',title,re.I):return False
    return bool(re.search(r'/(?:tr|rfc|doc|standard|standards|publications?)/',path) and
        (not path_ids or path_ids=={expected}) and (path_ids or declared))


def official_window(query,url,title,text,*,question=None,terminal_complete=True,diagnostics=None):
    """Return one verbatim body span. Unsupported scopes remain review-only."""
    if not isinstance(text,str) or not 24<=len(text)<=STANDARD_SCAN_CHARS:return None
    if standard_binding(query,url,title):
        audit=diagnostics if isinstance(diagnostics,dict) else {}
        audit['method']='official-clause-window-v145'
        terms=_tokens(query)
        scope=requested_scope(question or query)
        scoped=bool(scope['levels'] or scope['targets'])
        if not terms:return None
        starts=list(_section_offsets(text))
        spans=[]
        counters={'headings':len(starts),'oversized_sections':0,'incomplete_sections':0,
            'scope_rejected':0,'topic_rejected':0,'normative_rejected':0}
        for s,e in zip(starts,[*starts[1:],len(text)]):
            if (e==len(text) and not terminal_complete) or _GAP.search(text,s,e):
                counters['incomplete_sections']+=1
                continue
            if e-s>STANDARD_CLAUSE_CHARS:
                counters['oversized_sections']+=1
                continue
            spans.append(text[s:e].strip())
        if not starts and terminal_complete and not _GAP.search(text) and len(text)<=1600 and re.search(_NORMATIVE,text,re.I) and (not scoped or len(text.splitlines())==1):
            spans=[text.strip()]
        candidates={}
        for span in spans:
            plain=_display_text(span)
            hits=terms & _tokens(plain)
            if len(hits)<min(2,len(terms)):
                counters['topic_rejected']+=1
            elif not re.search(_NORMATIVE,plain,re.I) or not re.search(r'[.)]\s*$' if scoped else r'[.;)]\s*$',plain):
                counters['normative_rejected']+=1
            elif not _scope_passes(scope,span):
                counters['scope_rejected']+=1
            else:
                candidates[span]=len(hits)
        ordered=sorted(candidates,key=candidates.get,reverse=True)
        tied=len(ordered)>1 and candidates[ordered[0]]==candidates[ordered[1]]
        audit.update(counters,matching_sections=len(ordered),
            status='ambiguous_sections' if tied else 'matched' if ordered else 'no_matching_section')
        if not ordered or tied:return None
        return ordered[0]
    # Reuse the existing publisher-to-sport check. A sports site is not a
    # publisher for another sport merely because its title resembles it.
    if len(text)>3500 or len(sport_names(query))!=1 or 'official rules' not in query.lower() or not bound_title(query,url,title):return None
    if not re.search(r'\b(?:statutes|handbook|rules|laws|regulations)\b',re.sub(r'[_-]',' ',title+' '+urlsplit(url).path),re.I):return None
    sections=re.split(r'(?<![\d.])\d+(?:\.\d+){1,4}\s+(?=[A-Z])',text)
    spans=[part for s in sections for part in re.split(r'(?<=[.!?])\s+(?=(?:[A-Z]|\d))',s)]
    strong=[span.strip() for span in spans if re.search(r'\b(?:unless|except|when|if|provided)\b',span,re.I)
        and re.search(r'\b(?:shall|must|required)\b',span,re.I) and re.search(r'\.\s*$',span)
        and (re.search(r'\b(?:score|scoring|points?)\b',query,re.I) and len(re.findall(r'\b(?:point|points)\b',span,re.I))>=2
             or len(_tokens(query)&_tokens(span))>=2)]
    return strong[0] if len(strong)==1 else None
