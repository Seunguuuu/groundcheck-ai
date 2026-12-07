"""Find a bounded verbatim scope without discarding material source context."""
import re

from app.services.body_evidence_roles import auxiliary_scope
from app.services.evidence_trace import text_hash
from app.services.quantity_binding import bindings
from app.services.verification_policy import dated_events


METHOD = 'bounded-mixed-passage-v148'
_BOUNDARY = re.compile(r'(?<=[.!?。！？])\s+|\n+')
_SUBJECT_DATE = re.compile(
    r'(?P<subject>[가-힣A-Za-z][가-힣A-Za-z0-9 -]{0,39}?)(?:은|는|이|가)\s+'
    r'(?:1[0-9]{3}|20[0-9]{2})\s*년에\s+'
)
_EVENT_ENDINGS = (
    '창제|발명|반포|공포|설립|창건|건립|건국|중건|복원|재건|공고|공표|발표|발효|시행|'
    '체결|서명|발견|발굴|공개|출시|발사|착륙|개장|개관|개통|폐쇄|폐관|폐지|해체'
)
_EVENT_TAIL = re.compile(
    rf'(?:{_EVENT_ENDINGS})(?:되었다|됐다|되었습니다|하였습니다|하였다|했다|했습니다)[.。]'
)
_DISJOINT = {frozenset(pair) for pair in (
    ('creation', 'publication'), ('foundation', 'restoration'), ('foundation', 'dissolution'),
    ('opening', 'dissolution'), ('signature', 'enforcement'), ('research_publication', 'enforcement'),
    ('launch', 'landing'),
)}
_CONDITION = re.compile(
    r'다만|그러나|하지만|단[, ]|예외|제외|한해서|경우|조건|만약|에만\b|않|아니|없다|없었|금지|'
    r'추정|추측|가정|가능성|일부|최소|최대|예정|미정|연기|이전|이후|정정|잘못|무렵|즈음|'
    r'\b(?:except|unless|however|only|provided|if|not|excluding|instead)\b|[?？]',
    re.IGNORECASE,
)
_STRUCTURED = re.compile(r'\A\s*#{1,6}\s|^\s*[-*|>]|^\s*\d+\.\s|\x60|<[/!A-Za-z]', re.MULTILINE)
_QUOTED = re.compile(r'[“”‘’"「」『』«»]|라고\s|라는\s|에 따르면')
_COMPOUND_SUBJECT = re.compile(r'\b(?:및|또는|혹은|아니라)\b|(?:와|과)\s')


def _whole_event(text):
    head=_SUBJECT_DATE.match(text)
    if not head or not _EVENT_TAIL.fullmatch(text[head.end():]):
        return None
    subject=head['subject'].strip()
    if len(subject)<2 or _COMPOUND_SUBJECT.search(subject) or _CONDITION.search(subject):
        return None
    events=dated_events(text)
    return (subject,next(iter(events))) if len(events)==1 else None


def _whole_quantity(text):
    rows=bindings(text)
    if len(rows)==1 and rows[0]['text']==text and not _CONDITION.search(text):
        return rows[0]
    return None


def _units(text):
    offset=0
    ranges=[]
    for boundary in [*list(_BOUNDARY.finditer(text)),None]:
        tail=boundary.start() if boundary else len(text)
        section=text[offset:tail]
        left=offset+len(section)-len(section.lstrip())
        right=offset+len(section.rstrip())
        if left<right:
            ranges.append((left,right,text[left:right]))
        offset=boundary.end() if boundary else len(text)
    return ranges


def scope_mixed_passage(claim, text):
    """Trim only complete, explicitly out-of-scope *edge sentences*.

    Any non-demonstrably unrelated sentence is material; an internal gap,
    qualifier or unresolved conflict is retained and needs review. This is not
    a factual transform: no reconstruction, normalization or positive/value
    matching is allowed when choosing the range. Text offsets are characters.
    """
    if not 15<=len(text)<=4800 or len(claim)>160:
        return None
    claim=claim.strip()
    event,quantity=_whole_event(claim),_whole_quantity(claim)
    if not (event or quantity):
        return None
    events=dated_events(text) if event else set()
    possible_mixed = bool(event and event[1] in events and len(events)>1
        and re.search(rf'(?<![\w가-힣]){re.escape(event[0])}(?:은|는|이|가)\s',text))

    def receipt(start,end,status,reason,excluded=()):
        quote=text[start:end]
        return {'method':METHOD,'status':status,'reason':reason,'start':start,'end':end,
                'parent_sha256':text_hash(text),'quote_sha256':text_hash(quote),'excluded_ranges':list(excluded),
                'quote':quote,'truth_judgment':False}

    units=_units(text)
    if not 1<=len(units)<=40 or _STRUCTURED.search(text) or _QUOTED.search(text):
        return receipt(0,len(text),'held','protected_source_context') if possible_mixed else None
    tags=[]
    direct=[]
    for idx,(start,end,sentence) in enumerate(units):
        e=_whole_event(sentence) if event else None
        q=_whole_quantity(sentence) if quantity else None
        is_same=(e==event if event else (q and (q['owner'],q['attribute'])==(quantity['owner'],quantity['attribute'])))
        if is_same:
            direct.append(idx)
        if is_same or _CONDITION.search(sentence) or not sentence.endswith(('.', '。')):
            tags.append(None)
        elif separator:=auxiliary_scope(claim,sentence):
            tags.append(separator['code'])
        elif event and e and e[0]==event[0] and frozenset((event[1],e[1])) in _DISJOINT:
            tags.append('distinct_explicit_event')
        else:
            tags.append(None)
    if not direct:
        # A trusted compound mentioning target and another event may contain
        # a direct counter-claim. Keep the compound; do not downgrade it to
        # background just because no closed independent sentence was parsed.
        return receipt(0,len(text),'held','competing_event_unresolved') if possible_mixed else None
    elif not any(tags):
        return receipt(0,len(text),'held','competing_event_unresolved') if possible_mixed else None
    first,last=next(i for i,t in enumerate(tags) if not t),len(tags)-1-next(
        i for i,t in enumerate(reversed(tags)) if not t)
    start,end=units[first][0],units[last][1]
    excluded=[{'start':left,'end':right,'reason':tags[i]}
              for i,(left,right,_) in enumerate(units) if i<first or i>last]
    status,reason='excerpt','different_complete_edge_sentences'
    if any(tags[first:last+1]):
        status,reason='held','interior_scope_cannot_be_joined'
    elif _CONDITION.search(text[start:end]):
        status,reason='held','retained_condition_or_negation'
    elif len(direct)>1 and len({units[i][2] for i in direct})>1:
        status,reason='held','multiple_material_statements'
    elif len(direct)!=last-first+1:
        status,reason='held','retained_context_unresolved'
    return receipt(start,end,status,reason,excluded)
