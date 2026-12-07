"""Separate explanation of an effect from proof about its proposed cause."""
import re

from app.services.nli_input import plain_inline


_HEAD=r'[가-힣A-Za-z][가-힣A-Za-z0-9 -]{1,45}?'
_TAIL=r'(?:발생(?:한다|합니다|하나요)|생(?:긴다|깁니다|기나요)|일어(?:난다|납니다|나나요)|때문(?:이다|입니다|인가요))'
_UNSAFE=re.compile(r'또는|아니면|그리고|만약|가정|추정|가능성|일부|항상|오직|직접적으로만|라고|뿐|않을\s*수|다고|[^\w\s.!?。？-]')
_GENERIC_EFFECT=r'(?:(?:일반적인|통상적인)\s+)?'
_NOMINAL_CAUSE=re.compile(
    r'(?P<actor>[가-힣A-Za-z0-9 -]{2,40}?)(?:이|가)\s+'
    r'(?:(?P<object>[가-힣A-Za-z0-9 -]{1,35}?)(?:을|를)\s+)?'
    r'[가-힣]{2,}(?:기|는\s+것|한\s+것)')
_CAUSE_UNKNOWN_CONTEXT=re.compile(r'사실이\s*(?:아니|아닙)|틀린\s*(?:설명|주장)|오해(?:에|이다|입니다|다)|철회|가설에\s*따르면')


def proposed_cause(question):
    if not isinstance(question,str) or len(question)>180:return None
    match=re.fullmatch(rf'(?P<effect>{_HEAD})(?:은|는|이|가)\s+(?P<cause>{_HEAD})\s*(?:때문에\s*{_TAIL}|때문(?:이다|입니다|인가요))[.?!。？]?',question.strip())
    if not match or _UNSAFE.search(match['effect']) or _UNSAFE.search(match['cause']):return None
    effect,cause=match['effect'].strip(),match['cause'].strip()
    return {'effect':effect,'cause':cause} if len(effect)>2 and len(cause)>2 else None


def causal_evidence_role(scope,text):
    if not scope:return None
    plain,_=plain_inline(text)
    if len(plain)>1200 or _CAUSE_UNKNOWN_CONTEXT.search(plain):return None
    # This label selects an intact source window only. A generic head modifier
    # is a matching variant, never something to erase from the NLI premise.
    effect=_GENERIC_EFFECT+re.escape(scope['effect'])+r'(?:은|는|이|가)\s+'
    cause=re.escape(scope['cause'])+r'\s*'
    roles=set()
    for span in re.split(r'(?<=[.!?。])\s+|\n',plain.strip()):
        if _UNSAFE.search(span.rstrip('.!。')) or re.search(r'[?？]',span):continue
        span=re.sub(r'^(?:하지만|그러나)\s+', '', span)
        contrast=effect+cause+r'때문이\s+아니라\s+(?P<alternative>'+_HEAD+r')\s+때문에\s*'+_TAIL+r'[.!。]?'
        matched_contrast=re.fullmatch(contrast,span)
        if ((matched_contrast and matched_contrast['alternative'].strip()!=scope['cause'])
                or re.fullmatch(effect+cause+r'(?:때문[이가]?\s*(?:아니다|아닙니다)|때문에\s*(?:(?:발생|생기|일어나)\s*(?:하지|지)\s*않(?:는다|습니다)|(?:발생하는|생기는|일어나는)\s*것이\s*(?:아니다|아닙니다)))[.!。]?',span)):
            roles.add('direct_refutation')
        elif re.fullmatch(effect+cause+r'(?:때문에\s*'+_TAIL+r'|때문(?:이다|입니다))[.!。]?',span):
            roles.add('direct_support')
        elif re.fullmatch(effect+_HEAD+r'\s*(?:때문에\s*'+_TAIL+r'|때문(?:이다|입니다))[.!。]?',span):
            roles.add('other_cause_explanation')
    if {'direct_support','direct_refutation'}.issubset(roles):return 'opposing_causal_statements'
    return next((r for r in ('direct_refutation','direct_support','other_cause_explanation') if r in roles),None)


def causal_contrast_query(scope):
    """Broaden discovery only: keep the effect and copied cause terms, not a guessed cause."""
    actor,obj=_cause_arguments(scope)
    anchors=[actor]
    if obj and not re.search(rf'(?<![가-힣A-Za-z0-9]){re.escape(obj)}(?:의)?(?![가-힣A-Za-z0-9])',scope['effect']):
        anchors.append(obj)
    return f'"{scope["effect"]}" {" ".join(anchors)} 차이 구분 발생 원리 공식 원문'


def _cause_arguments(scope):
    cause=scope['cause']
    match=_NOMINAL_CAUSE.fullmatch(cause)
    return (match['actor'].strip(),(match['object'] or '').strip()) if match else (cause,'')


# Bilingual matching vocabulary for discovery/review, not source outcomes or
# a question-specific translation. Unrecognized concepts fail closed.
_REVIEW_CONCEPTS={
    '위상':('phase','phases'), '그림자':('shadow','shadows'), '달':('moon','lunar'),
    '식물':('plant','plants'), '성장':('growth','grow','grows'),
    '온도':('temperature',), '습도':('humidity',), '압력':('pressure',),
    '냉각':('cooling',), '가열':('heating',), '마찰':('friction',),
    '조명':('light','lights','lighting','lamp','lamps'), '깜빡임':('flicker','flickers','flickering'),
    '센서':('sensor','sensors'), '오염':('contamination','contaminated'),
    '진동':('vibration','vibrations'), '균형':('balance',), '불균형':('imbalance',),
}
_STRUCTURAL_CONCEPTS={'변화','현상'}
_NOUN_PARTICLE=r'(?:의|은|는|이|가|을|를)'
_ENGLISH_CAUSE_LINK=r'(?:caused by|due to|the result of)'
_ENGLISH_CAUSE_ACTIVE=r'(?:causes?|produces?|leads? to|results? in)'
_ENGLISH_UNCERTAIN=re.compile(r'\b(?:not necessarily|might|may|could|if|unless|or|alleged|assumed|unconfirmed)\b',re.I)


def _review_groups(phrase):
    from app.services.reference_sources import SUBJECT_ALIASES
    registry={**SUBJECT_ALIASES,**_REVIEW_CONCEPTS}
    if options:=registry.get(phrase):
        groups=[[a for a in options if re.fullmatch(r'[A-Za-z][A-Za-z -]*',a)]]
        return groups if groups[0] else None
    groups=[]
    for token in phrase.split():
        if token in _STRUCTURAL_CONCEPTS:continue
        root=token if token in registry else re.sub(_NOUN_PARTICLE+r'$', '',token)
        if root in registry:
            options=[a for a in registry[root] if re.fullmatch(r'[A-Za-z][A-Za-z -]*',a)]
        elif re.fullmatch(r'[A-Za-z][A-Za-z-]*',token):
            options=[token]
        else:return None
        if not options:return None
        groups.append(options)
    return groups or None


def _matches_review_groups(groups, text):
    return all(any(re.search(r'(?<![A-Za-z0-9])'+re.escape(alias)+r'(?![A-Za-z0-9])',text,re.I)
                   for alias in group) for group in groups)


def _english_direct_shape(text, effect_groups, cause_groups, *, question):
    if _ENGLISH_UNCERTAIN.search(text):return None
    if question:
        passive=re.fullmatch(r'(?:is|are|was|were)\s+(.+?)\s+'+_ENGLISH_CAUSE_LINK+r'\s+(.+?)\?',text,re.I)
        active=re.fullmatch(r'(?:do|does|did)\s+(.+?)\s+'+_ENGLISH_CAUSE_ACTIVE+r'\s+(.+?)\?',text,re.I)
        if passive and _matches_review_groups(effect_groups,passive[1]) and _matches_review_groups(cause_groups,passive[2]):
            return True
        if active and _matches_review_groups(cause_groups,active[1]) and _matches_review_groups(effect_groups,active[2]):
            return True
        return None
    passive=re.fullmatch(r'(.+?)\s+(?:is|are|was|were)\s+(?:(not|never)\s+)?'+_ENGLISH_CAUSE_LINK+r'\s+(.+?)[.]',text,re.I)
    if passive:
        phrase,*alternatives=re.split(r'\bbut\b',passive[3],flags=re.I)
        if (not re.search(r"\b(?:not|never|cannot|no)\b",passive[1]+' '+phrase,re.I)
                and _matches_review_groups(effect_groups,passive[1]) and _matches_review_groups(cause_groups,phrase)
                and not any(_matches_review_groups(cause_groups,part) for part in alternatives)):
            return 'explicit_refutation' if passive[2] else 'explicit_support'
    return None


def _faq_plain(text):
    plain,_=plain_inline(text)
    # Links and heading syntax are matching aids only; the returned source
    # window remains an exact substring of the raw provider body.
    plain=re.sub(r'(?m)^[ \t]*#{1,6}[ \t]+','',plain)
    return re.sub(r'\[([^\[\]\r\n]+)\]\((?:#|/)[^\s()]+\)',r'\1',plain)


def foreign_causal_faq_windows(raw_text, *, limit=6):
    """Reserve contiguous review-only FAQ windows before Markdown line filtering."""
    if not isinstance(raw_text,str) or not raw_text or type(limit) is not int or limit<1:return []
    prefix=raw_text
    if len(prefix)>100_000:
        prefix=prefix[:100_000].rpartition('\n')[0]  # no early truncated answer line
    lines=prefix.splitlines(keepends=True)
    offsets=[0]
    for line in lines:offsets.append(offsets[-1]+len(line))
    windows=[]

    def next_paragraph(index):
        beginning=index
        while index<len(lines) and not lines[index].strip():index+=1
        if index==len(lines) or index-beginning>2:return None
        start=index
        def boundary(line):
            return (not line.strip() or re.match(r'\s*(?:#{1,6}[ \t]|[-*+][ \t]|!\[|\|)',line)
                    or _faq_plain(line).rstrip().endswith('?'))
        while index<len(lines) and lines[index].strip() and index-start<5:
            if boundary(lines[index]):break
            index+=1
        if index<len(lines) and index-start==5 and not boundary(lines[index]):return None
        return (prefix[offsets[start]:offsets[index]].strip(),index) if index>start else None

    for index,line in enumerate(lines):
        headline=_faq_plain(line).strip()
        if (not 15<=len(headline)<=200 or _ENGLISH_UNCERTAIN.search(headline)
                or not (re.fullmatch(r'(?:is|are|was|were)\s+.+?\s+'+_ENGLISH_CAUSE_LINK+r'\s+.+?\?',headline,re.I)
                        or re.fullmatch(r'(?:do|does|did)\s+.+?\s+'+_ENGLISH_CAUSE_ACTIVE+r'\s+.+?\?',headline,re.I))):
            continue
        paragraph=next_paragraph(index+1)
        if not paragraph:continue
        body,end=paragraph
        reply=re.fullmatch(r'(?:yes|no)[.!](?:\s+(.*))?',_faq_plain(body).strip(),flags=re.I|re.S)
        if not reply:continue
        explanation=reply[1]
        if not explanation:
            extra=next_paragraph(end)
            if not extra:continue
            explanation,end=extra
        raw=prefix[offsets[index]:offsets[end]].strip()
        if not (24<=len(explanation)<=850 and len(raw)<=1200 and re.search(r'[.!]$',explanation.strip())
                and not _ENGLISH_UNCERTAIN.search(explanation)):
            continue
        if raw not in windows:windows.append(raw)
        if len(windows)>=min(limit,8):break
    return windows


def foreign_causal_review(question, item):
    """Identify a bounded foreign original for a person, never automatically for NLI."""
    from app.services.completion_policy import evidence_quality_reason, primary_body
    from app.services.reference_sources import needs_language_review
    scope=proposed_cause(question)
    text=item.get('text','')
    if (not scope or not isinstance(text,str) or not 24<=len(text)<=1200
            or not item.get('url') or not primary_body(item) or not needs_language_review(question,text)):
        return None
    actor,_=_cause_arguments(scope)
    effect_groups,cause_groups=_review_groups(scope['effect']),_review_groups(actor)
    if not effect_groups or not cause_groups:return None
    # Different anchor roles must bind different concepts in the source.
    if {a.casefold() for group in effect_groups for a in group}=={a.casefold() for group in cause_groups for a in group}:
        return None
    plain=_faq_plain(text).strip()
    sentences=[s.strip() for s in re.split(r'(?<=[.!?])\s+|\n+',plain) if s.strip()]
    forms=set()
    def reject_body(body):
        return evidence_quality_reason(body,item['url'],item.get('content_kind','body'),item.get('title',''))
    # The ordinary source filter correctly rejects bare questions. This one
    # review-only path binds an actual adjacent answer before showing the
    # unchanged question heading together with its explanatory body.
    if len(sentences)>=3 and plain.count('?')==1 and _english_direct_shape(sentences[0],effect_groups,cause_groups,question=True):
        reply=re.fullmatch(r'(yes|no)[.!]',sentences[1],re.I)
        if reply and len(sentences[2])>=24 and not _ENGLISH_UNCERTAIN.search(sentences[2]) and not reject_body(' '.join(sentences[1:])):
            forms.add('explicit_support' if reply[1].casefold()=='yes' else 'explicit_refutation')
    if not forms and reject_body(text):return None
    for sentence in sentences:
        if form:=_english_direct_shape(sentence,effect_groups,cause_groups,question=False):
            forms.add(form)
    if len(forms)!=1:return None
    return {'url':item['url'],'title':item.get('title',''),'text':text,
            'status':'needs_language_review','used_for_nli':False,
            'causal_scope':{'method':'foreign-causal-original-v145','candidate_statement':next(iter(forms)),
                            'translation_is_not_evidence':True,'truth_judgment':False}}


def causal_followup(question,requirements,attempted):
    scope=proposed_cause(question)
    if not scope:return []
    from app.services.web_corroboration import stable_public_question
    if not stable_public_question(question):return []
    req=next((r for r in requirements if r.get('plan_kind')=='relation' and r.get('subject') and r['subject'] in scope['effect']),None)
    if not req:return []
    effect,cause=scope['effect'],scope['cause']
    routes=[('proposed_cause_comparison',f'"{effect}" "{cause}" 원인 여부 원인 아니다 구분 설명'),
            ('effect_mechanism',f'"{effect}" 발생 원리 원인 설명 공식 원문')]
    return [{**req,'query':q,'causal_search':{'method':'split-cause-discovery-v135','role':role,
        'search_is_evidence':False}} for role,q in routes if q not in attempted]
