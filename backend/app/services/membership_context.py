"""Source role bindings, not a taxonomy or an answer dictionary.

Bind an explicit subject to the object of 속하다, regardless of whether that
relation is finite or modifies a nominal predicate. Elliptical reported class
descriptions are discovery/observation only and never direct conclusion proof.
"""
import re
from app.services.nli_input import plain_inline
from app.services.definition_context import named_head, ALIAS, _safe_aliases, BLOCK

TEMPORAL=re.compile(r'과거|옛날|당시|예전|한때|오인|오해|이전에는|분류되었|분류됐')
PART=re.compile(r'의|부품|부분|일부|구성품|조각|소유물|그림|사진|모형|모델|복제|별명|이름|명칭|기호|표현|먹이|관찰용|연구용|설명용|사본')
NOUN=r'[가-힣A-Za-z][가-힣A-Za-z0-9 -]{0,49}?'
MEMBER=re.compile(r'(?P<class>'+NOUN+r')(?P<alias>'+ALIAS+r')에\s*'
    r'(?P<verb>속하지\s*않(?:습니다|는다|는)|속합니다|속한다|속하는)(?=[\s.!。]|$)')
OTHER_TOPIC=re.compile(r'(?:[,，]|그리고|이며|이고|했으며|했고|하며)\s*'
    r'([가-힣A-Za-z][가-힣A-Za-z0-9-]{0,39})'+ALIAS+r'(?:은|는)\s+')
REPORTED=re.compile(r'\s*(?P<class>[가-힣A-Za-z][가-힣A-Za-z0-9 -]{0,69}?)(?:으로|로)\s*'
    r'알려져\s*(?:있(?:으며|습니다|다)|있고|있어|있다)(?=[\s,.!。]|$)')


def source_sentences(plain, *, split_semicolons=False):
    # Keep a decimal point inside its original number, while returning real
    # Match spans into the unchanged source (no reconstructed excerpts).
    separators='.!?。;' if split_semicolons else '.!?。'
    return list(re.finditer(r'(?:[^'+separators+r'\n]|(?<=\d)\.(?=\d))+['+separators+r']?',plain))


def membership_context(text,subject=None):
    plain,steps=plain_inline(text)
    if len(plain)>1600 or BLOCK.search(plain) or TEMPORAL.search(plain):return None
    sentences=source_sentences(plain)
    if not sentences or len(sentences)>3:return None
    sentence=sentences[0];value=sentence[0];head=named_head(value)
    if not head or subject is not None and head['subject']!=subject:return None
    member=MEMBER.match(value,head.end())
    if not member or not _safe_aliases(member['alias']):return None
    category=member['class'].strip()
    # No unparsed subordinate clause/possessor before the membership object.
    if re.search(r'의|와\s|또는|혹은|[은는이가을를]\s|속하|아니|않|없|못',category):return None
    verb=member['verb'];negative='않' in verb
    tail=value[member.end():].strip()
    relative=verb.endswith('는')
    if relative:
        description=re.fullmatch(r'(?P<noun>[가-힣A-Za-z][가-힣A-Za-z0-9 -]{0,59}?)(?:입니다|이다)[.!。]?\s*',tail)
        if not description or PART.search(description['noun']):return None
        if re.search(r'아니|않|없|못|[은는이가을를]\s|(?:와|과)\s|하[는던]|되[는던]|속하|또는|혹은',description['noun']):return None
    elif tail.strip(' .!。'):
        return None
    # Retain qualifications/retractions from the parent window. A harmless
    # alias sentence may follow; an unresolved negative continuation may not.
    remaining=plain[sentence.end():]
    if re.search(r'아니|않|없|못|부정|철회|반박',remaining):return None
    return {'method':'membership-role-binding-v66','subject':head['subject'],
        'class_phrase':category,'polarity':'negative' if negative else 'positive',
        'form':'relative_membership' if relative else 'finite_membership',
        'class_start':member.start('class'),
        'class_end':member.end('class')-(len(member['class'])-len(member['class'].rstrip())),
        'predicate_start':member.start('verb'),'predicate_end':member.end('verb'),
        'predicate_text':member['verb'],'sentence_start':sentence.start(),'sentence_end':sentence.end(),
        'plain_text':plain,'offset_basis':'membership_context.plain_text',
        'preprocessing_steps':steps,'subject_explicit':True,'confirmation_candidate':True,
        'truth_judgment':False,'requires_nli':True,'synthetic_premise_allowed':False}


def reported_class_context(text,subject=None):
    """One-hop antecedent binding for discovery only. No source text edits."""
    plain,steps=plain_inline(text)
    sentences=source_sentences(plain)
    if len(plain)>1200 or not 2<=len(sentences)<=3:return None
    first,second=sentences[:2];head=named_head(first[0])
    if not head or subject is not None and head['subject']!=subject:return None
    if BLOCK.search(first[0]) or TEMPORAL.search(first[0]) or OTHER_TOPIC.search(first[0]):return None
    # Do not jump over a new subject or invent that the next sentence's actor
    # is the previous entity. Only a directly adjacent omitted-subject clause.
    if named_head(second[0]):return None
    reported=REPORTED.match(second[0])
    if not reported:return None
    phrase=reported['class'].strip()
    if (BLOCK.search(phrase) or TEMPORAL.search(phrase)
        or re.search(r'아니|않|없|못|[은는이가을를]\s|또는|혹은',phrase)):return None
    hint=phrase.split()[-1]
    return {'method':'reported-class-context-v66','subject':head['subject'],
        'class_phrase':phrase,'discovery_head':hint,'subject_inherited':True,
        'antecedent_start':first.start()+head.start(),'antecedent_end':first.start()+head.end(),
        'clause_start':second.start(),'clause_end':second.end(),
        'class_start':second.start()+reported.start('class'),
        'class_end':second.start()+reported.end('class')-(len(reported['class'])-len(reported['class'].rstrip())),
        'plain_text':plain,'offset_basis':'reported_class_context.plain_text','preprocessing_steps':steps,
        'reported':True,'historical_parent_context':bool(TEMPORAL.search(plain)),
        'discovery_only':True,'confirmation_candidate':False,'truth_judgment':False,
        'requires_nli':True,'synthetic_premise_allowed':False}


def collective_definition_context(text,subject=None):
    """Copied head of an explicit collective-name definition: discovery only."""
    plain,steps=plain_inline(text)
    if len(plain)>500 or BLOCK.search(plain) or TEMPORAL.search(plain):return None
    head=named_head(plain)
    if not head or subject is not None and head['subject']!=subject:return None
    found=re.fullmatch(r'(?P<class>'+NOUN+r')의\s*총칭(?:이다|입니다)[.!。]?\s*',plain[head.end():])
    if not found or re.search(r'아니|않|없|못|속하|또는|혹은|의',found['class']):return None
    phrase=found['class'].strip()
    return {'method':'collective-definition-context-v68','subject':head['subject'],
        'class_phrase':phrase,'discovery_head':phrase.split()[-1],
        'plain_text':plain,'offset_basis':'collective_definition_context.plain_text',
        'class_start':head.end()+found.start('class'),'class_end':head.end()+found.end('class'),
        'preprocessing_steps':steps,'discovery_only':True,'confirmation_candidate':False,
        'truth_judgment':False,'synthetic_premise_allowed':False}
