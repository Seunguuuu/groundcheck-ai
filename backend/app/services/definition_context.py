"""Bounded Korean definition/attribute bindings, not taxonomy or full NLP.

One named subject, an explicit nominal definition, and a separate ranked
attribute continuation. Copy original spans; never rewrite an NLI premise.
Unknown/quoted/conditional scope stays unbound.
"""
import re
from app.services.nli_input import plain_inline

ALIAS = r'(?:\s*\([^()\n]{1,100}\)){0,3}'
HEAD = re.compile(r'^\s*(?P<subject>[가-힣A-Za-z][가-힣A-Za-z0-9-]{0,39})'
                  + r'(?P<aliases>'+ALIAS+r')(?:은|는|이|가)\s+')
BLOCK = re.compile(r'만약|가정|가상|모형|모델|임시|잠정|추정|추측|가능성|주장|믿|'
    r'라고|라는|다면|라면|일\s*수|일지도|경우|일부|몇몇|특정|조건|가짜|모조|비유|'
    r'오해|오류|잘못|허구|한정|제외|예외|그러나|하지만|다만|명령|지시|무시|'
    r'[?？“”"「」]|\b(?:only|if|unless|hypothetical|fictional|provisional|assum\w*|not)\b',re.I)
CLASS = re.compile(r'(?P<class>[가-힣A-Za-z][가-힣A-Za-z0-9 -]{0,59}?)'
                   + r'(?P<alias>'+ALIAS+r')의\s*(?:일종|한\s*종류)'
                   + r'(?P<ending>입니다|이다|으로|로)(?=[\s.!。]|$)')
RANK = re.compile(r'(?:가장|제일)\s*(?:크기(?:가)?\s*)?'
                  r'(?:큰|작은|빠른|느린|무거운|가벼운|높은|낮은|뜨거운|차가운)')
REPORTED_END = re.compile(r'(?:것으로\s*)?(?:알려져|알려진\s*것으로)\s*있(?:다|습니다)[.!。]?\s*$')
ACTORS = re.compile(r'(?<![\w가-힣])([가-힣A-Za-z][가-힣A-Za-z0-9-]{0,39})'
                    + ALIAS + r'(?:은|는|이|가)\s+')


def _safe_aliases(text):
    from app.services.classification_aliases import labelled_name
    for content in re.findall(r'\(([^()]*)\)',text):
        if re.search(r'소설|상상|가상|모형|경우|조건|예시|설정|과거|한때',content):return False
        if labelled_name(content):continue
        # Names/Hanja or an explicitly labelled scientific name. Arbitrary
        # Korean parenthetical prose may constrain a hypothetical subject.
        name=r'A-Za-z\u00c0-\u024f0-9\u0370-\u03ff\u3400-\u9fff'
        if re.fullmatch(r'['+name+r' ,·./:\[\]*-]{1,100}',content):continue
        if re.fullmatch(r'['+name+r' ,·./\[\]*-]{0,35}학명:\s*'
            r'[A-Za-z\u00c0-\u024f][A-Za-z\u00c0-\u024f .-]{1,65}'
            r'(?:\s+[가-힣][가-힣 \[\]*]{0,50})?',content):continue
        return False
    return True


def named_head(text):
    head=HEAD.match(text)
    return head if head and _safe_aliases(head['aliases']) else None


def definition_context(text, subject=None):
    """Bind a firm definition prefix separately from a reported rank suffix.

    A noun-phrase head is only a discovery hint, not proof that all modifiers
    may be discarded. All eligibility/model consumers keep the full source.
    """
    plain,steps=plain_inline(text)
    if len(plain)>900 or re.search(r'[\n;]|[.!?。]\s+\S',plain) or BLOCK.search(plain):return None
    head=named_head(plain)
    if not head or subject is not None and head['subject']!=subject:return None
    found=CLASS.match(plain,head.end())
    if not found or not _safe_aliases(found['alias']):return None
    phrase=found['class'].strip()
    if re.search(r'또는|혹은|아니|않|없|못|속하|되[는던]|하[는던]',phrase):return None
    category_head=phrase.split()[-1]
    tail=plain[found.end():]
    binding={'method':'definition-attribute-binding-v65','subject':head['subject'],
        'class_phrase':phrase,'discovery_head':category_head,
        'definition_start':head.start(),'definition_end':found.end(),
        'class_start':found.start('class'),'class_end':found.end('class'),
        'tail_start':found.end(),'tail_end':len(plain),
        'offset_basis':'definition_context.plain_text','preprocessing_steps':steps,
        'plain_text':plain,'truth_judgment':False,'source_rewrite':False,
        'definition_firm':False,'reported_scope':None}
    if found['ending'] in {'이다','입니다'}:
        if tail.strip(' .!。'):return None
        return dict(binding,definition_firm=True)
    rank=RANK.search(tail)
    report=REPORTED_END.search(tail)
    if not rank or not report or rank.end()>report.start():return None
    # Reportedness on the definition BEFORE the rank is not attribute-only.
    if re.search(r'알려|전해|전승|일설|아니|않|없|못|또는|혹은|이거나',tail[:rank.start()]):return None
    # Allow only attribute/relative subjects in their actual syntactic slot.
    # Never exempt arbitrary nouns just because their names end in 하/되.
    ignored=[]
    relative=list(re.finditer(r'(?:현재\s*)?(?:살아있는|현존하는|생존하는)\s+'
        r'[가-힣A-Za-z][가-힣A-Za-z0-9 -]{0,35}?(?:중|가운데)',tail))
    for actor in ACTORS.finditer(tail):
        is_relative=any(m.start()<=actor.start()<m.end() for m in relative)
        is_attribute=actor[1]=='크기' and rank.start()<=actor.start()<rank.end()
        if not (is_relative or is_attribute):return None
        ignored.append({'text':actor[0],'start':found.end()+actor.start(),
                        'end':found.end()+actor.end(),
                        'role':'relative_clause' if is_relative else 'rank_attribute'})
    return dict(binding,definition_firm=True,reported_scope='rank_attribute',
        rank_start=found.end()+rank.start(),report_start=found.end()+report.start(),
        nested_attribute_roles=ignored)


def classification_only_claim(claim, subject):
    """A conservative syntactic role check, not coverage/factual approval."""
    plain,_=plain_inline(claim)
    head=named_head(plain)
    if not head or head['subject']!=subject:return False
    body=plain[head.end():]
    if (BLOCK.search(body) or re.search(r'\d|가장|제일|크기|길이|무게|질량|속도|온도|높이|'
        r'크다|큽|작다|작습|빠르|느리|무겁|가볍|높다|낮다|뜨겁|차갑',body)):
        return False
    # Complex extra predicates are not a classification-only assertion.
    if re.search(r'[,;\n]|그리고|이며|이고|으며|는데|하지만',body):return False
    return bool(re.fullmatch(r'[가-힣A-Za-z][가-힣A-Za-z0-9 ()-]{0,140}?'
        r'(?:에\s*속(?:한다|합니다)|(?:의\s*일종)?(?:입니다|이다)|(?:이|가)?\s*아닙니다|(?:이|가)?\s*아니다)[.!。]?',body))
