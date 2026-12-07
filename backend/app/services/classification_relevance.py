"""Copied question predicate priority; NOT a taxonomy or truth classifier."""
import re
from app.services.nli_input import plain_inline
from app.services.question_semantics import ranked_nominal_spec,quantified_nominal_spec,element_symbol_spec


def _qualified_subject(question):
    # A bounded habitat modifier is discovery context, never an altered claim.
    return re.fullmatch(r'(?P<subject>(?P<setting>[가-힣][가-힣 ]{0,24}?)(?:에서|에)\s*'
        r'(?:사는|서식하는|자라는|거주하는|분포하는)\s+(?P<head>[가-힣]{2,20}))'
        r'(?:은|는|이|가)\s+(?P<target>[가-힣A-Za-z][가-힣A-Za-z -]{0,29}?)(?:인가요|입니까|입니다|이다)[?？.!。]?',question.strip())


def classification_terms(question):
    from app.services.answer_delivery import response_kind
    from app.services.official_facts import location_spec
    from app.services.specific_proposition import proposition_scope
    if location_spec(question) or proposition_scope(question):return None
    if response_kind(question) not in {'polar','negative_polar','assertion'}:return None
    if ranked_nominal_spec(question):return None
    if quantified_nominal_spec(question):return None
    if element_symbol_spec(question):return None
    from app.services.verification_contract import nonclass_relation_kind
    if nonclass_relation_kind(question):return None
    if re.search(r'그리고|아니면|또는|[,;\n]',question):return None
    if qualified:=_qualified_subject(question):return qualified['subject'],qualified['target']
    match=re.fullmatch(r'([가-힣A-Za-z][가-힣A-Za-z -]{0,54}?)(?:은|는|이|가)\s+'
        r'([가-힣A-Za-z][가-힣A-Za-z -]{0,29}?)(?:인가요|입니까|입니다|이다)[?？.!。]?',question.strip())
    return match.groups() if match else None


def classification_evidence(question,text):
    """Explicit predicate syntax only. A polarity cue is NOT a truth label."""
    terms=classification_terms(question)
    if not terms:return None
    subject,target=terms
    plain,_=plain_inline(text)
    named=named_group_evidence(plain,subject,target)
    if named:return named
    if re.search(r'만약|가정|추정|추측|믿|주장|가능성|것\s*같|라고|다면|라면|인\s*경우',plain):
        return {'direct':False,'polarity':'unknown'}
    pattern=(r'(?:^\s*|(?<=[.!?。])\s+|\n+)'+re.escape(subject)+r'(?:\([^()\n]{1,100}\))?'
        r'(?:은|는|이|가)\s+'+re.escape(target)+
        r'(?:이|가)?\s*(?P<predicate>아니다|아닙니다|아닌|아니라|입니다|이다|'
        r'에\s*속하지\s*않(?:는다|습니다)|에\s*속(?:한다|합니다)|'
        r'으로\s*분류되지\s*않(?:는다|습니다)|으로\s*분류(?:된다|됩니다))(?=[.!。,\s]|$)')
    match=re.search(pattern,plain,re.I)
    if not match:
        return nominal_classification_evidence(plain,subject,target) or {'direct':False,'polarity':'unknown'}
    negative=bool(re.search(r'아니다|아닙|아닌|아니라|않',match['predicate']))
    return {'direct':True,'polarity':'negative' if negative else 'positive',
        'start':match.start(),'end':match.end(),'text':plain[match.start():match.end()],
        'offset_basis':'inline_markdown_plain_text'}


def nominal_classification_evidence(plain,subject,target):
    """Bounded nominal context with an explicit terminal requested class.

    No arbitrary wildcard between subject and class, no taxonomy knowledge or
    inferred class exclusion. Full-window match retains qualifications rather
    than searching out a convenient clause. NLI still receives the WHOLE source.
    """
    if len(plain)>512:return None
    if re.search(r'\b(?:only|if|unless|hypothetical|fictional|temporary|provisional|assum\w*|not)\b',plain,re.I):
        return None
    # Name glosses only. Korean prose in parentheses may restrict scope or
    # describe a hypothetical example; do not silently treat it as a name.
    alias=r'(?:\([A-Za-z0-9\u0370-\u03ff\u3400-\u9fff ,·./:-]{1,100}\))?'
    label=rf'[가-힣A-Za-z][가-힣A-Za-z0-9-]{{0,39}}{alias}'
    chain=rf'{label}(?:\s*>\s*{label}){{0,6}}'
    head=rf'\s*{re.escape(subject)}{alias}(?:은|는|이|가)\s+'
    requested=rf'{re.escape(target)}{alias}'
    copula=r'(?:은|는|이|가)?\s*(?P<predicate>아니다|아닙니다|입니다|이다)'
    direct=r'(?:이|가)?\s*(?P<predicate>아니다|아닙니다|입니다|이다|에\s*속하지\s*않(?:는다|습니다)|에\s*속(?:한다|합니다)|으로\s*분류되지\s*않(?:는다|습니다)|으로\s*분류(?:된다|됩니다))'
    forms=[('nominal-membership-tail-v61',head+rf'(?:분류학적으로\s+)?{chain}에\s*속하는\s+'+requested+copula),
        ('taxonomic-prefixed-predicate-v61',head+r'분류학적으로\s+'+requested+direct)]
    for syntax,pattern in forms:
        match=re.fullmatch(pattern+r'[.!。]?\s*',plain)
        if not match:continue
        negative=bool(re.search(r'아니다|아닙|않',match['predicate']))
        return {'direct':True,'polarity':'negative' if negative else 'positive',
            'start':match.start(),'end':match.end(),'text':plain[match.start():match.end()],
            'offset_basis':'inline_markdown_plain_text','syntax':syntax,
            'truth_judgment':False,'requires_nli':True}
    return None


def named_group_evidence(plain,subject,target):
    """Same-window explicit subclass + same-unit naming, before attribution hold.

    The exact naming construction is not a free exemption for '이라고'.
    No graph/world-knowledge inference or invented negative class is allowed.
    """
    if len(plain)>512 or re.search(r'만약|가정|추정|추측|가능성|믿|주장|다면|라면|인\s*경우|\b(?:only|if|unless|hypothetical|fictional|provisional|not)\b',plain,re.I):return None
    alias=r'(?:\([A-Za-z0-9\u0370-\u03ff\u3400-\u9fff ,·./:-]{1,100}\))?'
    name=r'[가-힣A-Za-z][가-힣A-Za-z0-9-]{0,39}'
    unit=r'분류군|분류|부류|계열|문|강|목|과|속|종'
    pattern=(rf'\s*(?P<group>{name}){alias}(?:\s+또는\s+{name}{alias}){{0,2}}(?:은|는|이|가)\s+'
        +re.escape(target)+rf'의\s+한\s+(?P<unit>{unit})(?:이며|이고),?\s*이\s+(?P=unit)에\s+속하는\s+'
        rf'(?P<members>[가-힣A-Za-z]{{1,14}})(?:을|를)\s+(?P<binding>{re.escape(subject)}{alias}(?:이)?라고\s*(?:한다|합니다))[.!。]?\s*')
    match=re.fullmatch(pattern,plain)
    if not match or re.search(r'일부|몇|특정|만',match['members']) or '라고' in plain[:match.start('binding')]:return None
    return {'direct':True,'polarity':'positive','syntax':'named-group-members-v62',
        'text':plain[match.start():match.end()],'start':match.start(),'end':match.end(),
        'offset_basis':'inline_markdown_plain_text','group':match['group'],'group_unit':match['unit'],
        'explicit_naming':match['binding'],'truth_judgment':False,'requires_nli':True}


def direct_classification_statement(question,text):
    found=classification_evidence(question,text)
    return found['direct'] if found is not None else None


def classification_query(question):
    terms=classification_terms(question)
    if terms and (qualified:=_qualified_subject(question)):
        return f"{qualified['head']} {qualified['setting'].strip()} 분류 정의 원문"
    return ' '.join(terms)+' 분류 여부 직접 설명 원문' if terms else None


def classification_search(question,requirement,phase='initial',relations=None):
    """Replace one existing search slot; never guess the answer or its negation."""
    if requirement.get('plan_kind')!='classification' and requirement.get('attribute')!='classification':return None
    terms=classification_terms(question)
    if not terms:return None
    qualified=_qualified_subject(question)
    copied=([qualified['head'],qualified['setting'].strip()] if qualified else
        [*terms,*[x for x in requirement.get('scope_terms',[]) if isinstance(x,str) and x in question]])
    frontier=(relations or {}).get('frontier_terms',[])
    if phase=='research':
        copied += [x for x in frontier[:1] if isinstance(x,str) and re.fullmatch(r'[가-힣A-Za-z][가-힣A-Za-z0-9 -]{0,39}',x)]
    suffix={'initial':'분류 관계','research':'분류 차이 관계','repair':'분류 관계 원문'}.get(phase,'분류 관계')
    query=' '.join(dict.fromkeys([*copied,suffix]))
    if len(query)>380:return None
    return {'query':query,'strategy':'copied-subject-and-target-v48',
        'phase':phase,'copied_question_terms':list(terms),
        **({'discovery_subject':qualified['head'],'discovery_qualifier':qualified['setting'].strip(),
            'verification_subject_unchanged':True} if qualified else {}),
        'frontier_is_unverified_discovery_hint':bool(phase=='research' and frontier),
        'truth_judgment':False,'additional_search_requests':0}


def definition_recovery_search(question,requirement,previous_rows,phase='repair'):
    """Replace a search slot when prose exists but question relevance is absent.

    A source-policy rejection can motivate OTHER-source discovery, never its
    adoption. Provider failures, processing errors and conflicts remain blocked.
    """
    from app.services.search_discovery import intent_identity
    terms=classification_terms(question)
    if not terms or requirement.get('plan_kind')!='classification':return None
    trigger=None
    for row in previous_rows:
        if not isinstance(row,dict):continue
        if row.get('intent_key') and row['intent_key']!=intent_identity(requirement):continue
        available=row.get('availability') or {}
        selection=row.get('semantic_relevance') or {}
        if not isinstance(available,dict) or not isinstance(selection,dict):continue
        if (available.get('blocking') is not False or row.get('infrastructure_blocked')
                or row.get('status') in {'conflict','planning_error','selection_error','search_error'}
                or selection.get('status')=='failed' or row.get('selected',0)!=0):continue
        web=row.get('web_corroboration') or {}
        if isinstance(web,dict) and web.get('status') in {'failed','conflict'}:continue
        if row.get('status')=='source_policy_blocked':
            if selection.get('status')=='selected' and type(selection.get('selected')) is int and selection['selected']>0:
                trigger='source_policy_no_admissible_evidence';break
            continue
        if selection.get('status') in {'held','no_candidates'} and selection.get('selected',0)==0:
            trigger='no_question_relevant_passages';break
        if available.get('explanatory_body_missing') is True:
            trigger='no_explanatory_body';break
    if not trigger:return None
    qualified=_qualified_subject(question)
    discovery_subject=qualified['head'] if qualified else terms[0]
    scope=([qualified['setting'].strip()] if qualified else
        [x for x in requirement.get('scope_terms',[]) if isinstance(x,str) and x in question])
    suffix='정의 분류 원출처 설명' if phase=='research' else '정의 분류 설명 본문'
    # Exact subject emphasis is discovery metadata, not a quoted evidence claim.
    query=' '.join(dict.fromkeys([f'"{discovery_subject}"',*([] if qualified else [terms[1]]),*scope,suffix]))
    if len(query)>380:return None
    return {'query':query,'phase':phase,'trigger':trigger,
        'strategy':'admissible-evidence-recovery-v54','source_policy_unchanged':True,
        'discovery_subject':discovery_subject,'discovery_subject_is_answer':False,
        **({'discovery_qualifier':qualified['setting'].strip(),'verification_subject_unchanged':True} if qualified else {}),
        'truth_judgment':False,'additional_search_requests':0}


def direct_classification_priority(question,requirement,text):
    if requirement.get('plan_kind')!='classification':return 0.
    # Narrow single yes/no form only. Unknown/compound forms keep old ranking.
    return .4 if direct_classification_statement(question,text) else 0.


def subject_definition_context(question,text):
    """Conservative definition syntax for context retention, NOT entailment.

    A subject's definition may help subsequent research but never proves that
    another category is excluded. No knowledge dictionary or taxonomy inference.
    """
    terms=classification_terms(question)
    if not terms:return False
    if direct_classification_statement(question,text):return True
    if qualified:=_qualified_subject(question):
        # This only reserves a candidate; never approves the classification.
        if qualified['setting'].strip() not in text and not re.search(r'(?:분류학적으로|(?:목|과|속|문|강)에\s*속)',text):return False
        return subject_definition_text(qualified['head'],text) or subject_definition_paragraph(qualified['head'],text)
    return subject_definition_text(terms[0],text) or subject_definition_paragraph(terms[0],text)


def subject_definition_paragraph(subject,text):
    """Keep a complete definition-led paragraph as DISCOVERY context.

    Follow-on prose must not cause a source-typed definition to disappear from
    the bounded selector pool. Never return an extracted first sentence: the
    whole original paragraph still goes through source, scope and NLI checks.
    This grants no requested-class membership, exclusion or completion right.
    """
    from app.services.membership_context import source_sentences
    plain,_=plain_inline(text)
    if len(plain)>900:return False
    sentences=source_sentences(plain)
    if not 2<=len(sentences)<=3:return False
    if not subject_definition_text(subject,sentences[0][0].strip()):return False
    # A contextual correction/qualification cannot be treated as ordinary
    # definition continuation. Keep it in normal selection, not this reserve.
    if re.search(r'그러나|하지만|다만|반면|정정|철회|잘못|오류|과거|예전|당시|'
                 r'만약|가정|추정|추측|가능성|라고|다면|라면|[?？]',plain):return False
    return True


def subject_definition_text(subject,text):
    """Copied subject + bounded declarative definition, never a truth label."""
    if not isinstance(subject,str) or not re.fullmatch(r'[가-힣A-Za-z][가-힣A-Za-z -]{0,54}',subject):return False
    plain,_=plain_inline(text)
    if re.search(r'만약|가정|추정|추측|믿|주장|가능성|라고|다면|라면|[?？]',plain):return False
    return bool(re.fullmatch(r'\s*'+re.escape(subject)+r'(?:\([^()\n]{1,100}\))?(?:은|는|이|가)\s+[^\n.!?。]{2,250}(?:이다|입니다|속한다|속합니다|분류된다|분류됩니다)[.。]?',plain))
