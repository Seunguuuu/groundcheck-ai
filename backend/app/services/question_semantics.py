"""Question-local routing and rank scope eligibility, not answer knowledge."""
import re
from hashlib import sha256
from app.services.nli_input import plain_inline

NOMINAL=re.compile(r'([가-힣A-Za-z][가-힣A-Za-z -]{0,54}?)(?:은|는|이|가)\s+'
    r'([가-힣A-Za-z][가-힣A-Za-z -]{0,99}?)(?:인가요|입니까|입니다|이다)[?？.!。]?')
AXES={
    '큰':('size',r'가장\s*(?:크|큰|작)'), '작은':('size',r'가장\s*(?:크|큰|작)'),
    '빠른':('speed',r'가장\s*(?:빠|느)'), '느린':('speed',r'가장\s*(?:빠|느)'),
    '무거운':('mass',r'가장\s*(?:무겁|무거|가볍|가벼)'), '가벼운':('mass',r'가장\s*(?:무겁|무거|가볍|가벼)'),
    '뜨거운':('temperature',r'가장\s*(?:뜨겁|뜨거|차갑|차가)'), '차가운':('temperature',r'가장\s*(?:뜨겁|뜨거|차갑|차가)'),
    '높은':('height',r'가장\s*(?:높|낮)'), '낮은':('height',r'가장\s*(?:높|낮)'),
}

_DISTANCE_SCOPE=(r'(?P<scope>[가-힣A-Za-z][가-힣A-Za-z -]{0,23}?)(?:에서는|에서|의)\s+'
    r'(?P<reference>[가-힣A-Za-z][가-힣A-Za-z -]{0,23}?)(?P<reference_particle>으로부터|로부터|에서)\s+')
_DISTANCE_VALUES={'먼':r'(?:먼|멀리\s+떨어진)','가까운':r'가까운'}
_SYMBOL_QUESTION=re.compile(r'(?P<subject>[가-힣A-Za-z][가-힣A-Za-z -]{0,32}?)의\s+'
    r'원소\s*기호(?:는|가)\s+(?P<value>[A-Z][a-z]?)(?:인가요|입니까|입니다|이다)[?？.!。]?')


def element_symbol_spec(question):
    """Copy a case-sensitive candidate; never look up or infer its value."""
    match=_SYMBOL_QUESTION.fullmatch(question.strip()) if isinstance(question,str) else None
    return match.groupdict() if match else None


def element_symbol_evidence(spec,text):
    plain,_=plain_inline(text)
    # Only direct element/property statements, not isotope notation, a question,
    # a table cell or an isolated appearance of the same letters.
    if re.search(r'만약|가정|가상|예시|기호였|당시|과거|이전|한때|추정|주장|일부|제외|아닌|아니다|[?？]|\b(?:if|fictional|formerly)\b',plain,re.I):
        return None
    subject=re.escape(spec['subject']);symbol=r'(?P<value>[A-Z][a-z]?)(?:\([^()\n]{1,80}\))?'
    name_note=r'\([^()\n]{1,120}\)'
    labelled_note=(r'\((?:(?:[一-龯]{1,8}[，,←]\s*)?(?:영어|독일어|라틴어|프랑스어|일본어):[^()\n]{1,120}'
        r'|[一-龯]{1,8})\)')
    atom_suffix=r'\s*원자\s*번호(?:는|가)\s*\d{1,3}'
    patterns=[subject+r'의\s+(?:원소\s*)?기호(?:는|가)\s+'+symbol+
        r'(?:이고'+atom_suffix+r')?\s*(?:이다|입니다|다)[.!。]?',
        subject+r'(?:'+name_note+r')?(?:은|는|이|가)\s+원소\s*기호가\s+'+symbol+
        r'(?:이고'+atom_suffix+r')?인\s+(?:화학\s+)?원소(?:이다|입니다)[.!。]?',
        subject+r'(?:'+labelled_note+r'\s+또는\s+[가-힣]{1,20}'+labelled_note+r'|'+name_note+r')?'+
        r'(?:은|는|이|가)\s+(?:[가-힣 ]{1,50}에\s+속하는\s+)?화학\s+원소로,?\s+(?:원소\s*)?기호는\s+'+
        symbol+r'(?:이고|이며,?|,)'+atom_suffix+r'(?:,\s*원자량은\s*\d+(?:\.\d+)?\s*g/mol)?(?:이다|입니다)[.!。]?',
        subject+r'(?:'+name_note+r')?(?:은|는|이|가)\s+원소\s*기호\s+'+symbol+
        r'로서\s+(?:[가-힣]{1,15}에\s+속하는\s+)?(?:[가-힣]{1,16}\s+)?(?:금속|원소)(?:이다|입니다)[.!。]?']
    match=next((m for pattern in patterns if (m:=re.fullmatch(pattern,plain.strip()))),None)
    if not match:return None
    return {'value':match['value'],'required_nli_label':'supported' if match['value']==spec['value'] else 'refuted',
        'truth_judgment':False}


def nominal_parts(question):
    if not isinstance(question,str) or len(question)>350 or re.search(r'그리고|아니면|또는|[,;\n]',question):return None
    match=NOMINAL.fullmatch(question.strip())
    return match.groups() if match else None


def quantified_nominal_spec(question):
    """Recognize a copied count predicate, not its truth or numeric value.

    Native number words followed by count units must not be sent through a
    taxonomy admission policy merely because they end in '인가요'. No class
    names, entity facts or answer values are provided by this recognizer.
    """
    if not isinstance(question,str) or len(question)>350 or re.search(r'그리고|아니면|또는|[,;\n]',question):return None
    value=r'(?:\d+(?:\.\d+)?|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|열한|열두|스무|스물|서른|마흔|백|천)'
    unit=r'(?:개|명|마리|권|대|척|채|켤레|쌍|번|회|가지)'
    match=re.fullmatch(r'(?P<subject>[가-힣A-Za-z][가-힣A-Za-z0-9 -]{0,54}?)(?:은|는|이|가)\s+'
        r'(?P<predicate>(?:(?:정확히|총|약|대략|최소|최대|적어도|많아야|모두)\s*)?'
        +value+r'\s*'+unit+r'(?:\s*(?:이상|이하|미만|초과|정도))?)'
        r'(?:인가요|입니까|입니다|이다)[?？.!。]?',question.strip())
    return {'subject':match['subject'],'copied_predicate':match['predicate'],
        'truth_judgment':False,'numeric_value_inferred':False} if match else None


def ranked_nominal_spec(question):
    parts=nominal_parts(question)
    if not parts:return None
    subject,predicate=parts
    distance=re.fullmatch(_DISTANCE_SCOPE+r'가장\s+(?P<value>먼|가까운)\s+(?P<cohort>[가-힣A-Za-z]{1,20})',predicate)
    if distance:
        return {'subject':subject,'cohort':distance['cohort'],'scope_terms':[distance['scope']],
            'reference':distance['reference'],'reference_particle':distance['reference_particle'],
            'axis':'distance','question_value':distance['value'],
            'requires_current_cue':False}
    match=re.fullmatch(r'(?P<prefix>.{0,65}?)가장\s+(?P<value>'+ '|'.join(AXES)+r')\s+'
        r'(?P<cohort>[가-힣A-Za-z][가-힣A-Za-z -]{0,29})',predicate)
    if not match:return None
    prefix=match['prefix'].strip();scopes=[];current=False
    if prefix:
        scope=re.fullmatch(r'(?:(현존하는|현재)\s+)?([가-힣A-Za-z][가-힣A-Za-z -]{0,29}?)(?:에서는|에서|중에서|중)',prefix)
        if not scope:return None
        current=bool(scope[1]);scopes=[scope[2]]
    axis,source_pattern=AXES[match['value']]
    return {'subject':subject,'cohort':match['cohort'],'scope_terms':scopes,
        'axis':axis,'question_value':match['value'],'source_pattern':source_pattern,
        'requires_current_cue':current}


def question_routing(question,requirements=None):
    rank=ranked_nominal_spec(question)
    quantity=quantified_nominal_spec(question)
    symbol=element_symbol_spec(question)
    from app.services.verification_contract import nonclass_relation_kind
    relation=nonclass_relation_kind(question)
    from app.services.past_question import past_polar_proposition
    past=past_polar_proposition(question)
    rows=requirements if isinstance(requirements,list) else []
    planned=sorted({r['plan_kind'] for r in rows[:3] if isinstance(r,dict)
        and r.get('plan_kind') in {'classification','relation','quantity','year'}
        and isinstance(r.get('subject'),str) and r['subject'] in question})
    return {'method':'question-routing-v62','question_sha256':sha256(question.encode()).hexdigest(),
        'kind':'ranked_attribute' if rank else 'quantified_nominal' if quantity else 'element_symbol' if symbol else relation if relation else 'nominal_classification' if nominal_parts(question) else 'past_polar' if past else 'other',
        'planned_kinds':planned,'rank_scope':rank,'truth_judgment':False,
        'policy':'question-local-rank-scope' if rank else 'existing-predicate-policy',
        'plan_alignment':'rank_overrides_nominal_label' if rank and 'classification' in planned else
            'recorded' if planned else 'not_supplied'}


def ranked_scope_evidence(spec,text):
    """Require copied comparison universe/cohort and property in one sentence."""
    from app.services.question_planning import literal_subject
    plain,_=plain_inline(text)
    if re.search(r'만약|가정|추정|추측|가능성|라고|라는|믿|주장|다면|라면|[?？]|\b(?:only|if|unless|hypothetical|fictional|temporary|provisional|assum\w*|not)\b',plain,re.I):
        return {'eligible':False,'reason':'conditional_or_attributed_rank','truth_judgment':False}
    if spec['axis']=='distance':
        # An old superlative, a rank measured from another reference, or an
        # ordinal without a distance statement must not establish this claim.
        if not re.search(r'당시|과거|이전|한때|시절|가상|\d{3,4}\s*년|였|었다',plain):
            scope=re.escape(spec['scope_terms'][0])+r'(?:에서는|에서|의)\s+'
            reference=re.escape(spec['reference'])+r'(?:으로부터|로부터|에서)\s+'
            subject=re.escape(spec['subject'])+r'(?:은|는|이|가)\s+(?:현재\s+)?'
            cohort=re.escape(spec['cohort']);tail=r'가장\s+'+_DISTANCE_VALUES[spec['question_value']]+r'\s+'+cohort
            ending=r'\s*(?P<ending>이다|입니다|이\s*아니다|이\s*아닙니다)[.!。]?'
            verb=r'(?:멀다|멉니다|멀리\s+떨어져\s+있(?:다|습니다))' if spec['question_value']=='먼' else r'(?:가깝다|가깝습니다)'
            patterns=[subject+scope+reference+tail+ending,
                scope+subject+reference+r'(?:\d{1,2}\s*번째에\s*위치하여\s+)?'+tail+ending,
                r'(?:앞에서\s+언급했듯이\s+)?'+subject+scope+cohort+r'\s*(?:중에서|중|가운데)\s+'+
                reference+r'가장\s+'+verb+r'[.!。]?']
            direct=next((m for pattern in patterns if (m:=re.fullmatch(pattern,plain.strip()))),None)
            if direct:
                ending_text=direct.groupdict().get('ending','')
                return {'eligible':True,'reason':'copied_distance_reference_scope_present','truth_judgment':False,
                    'axis':'distance','reference':spec['reference'],'scope_terms':spec['scope_terms'],
                    'cohort':spec['cohort'],'requires_nli':True,
                    'required_nli_label':'refuted' if '아니' in ending_text or '아닙' in ending_text else 'supported'}
        return {'eligible':False,'reason':'distance_subject_scope_reference_or_tense_missing','truth_judgment':False}
    for match in list(re.finditer(r'[^.!?。;\n]+[.!?。]?',plain))[:12]:
        clause=match[0]
        actors=re.findall(r'(?<![\w가-힣])([가-힣A-Za-z][가-힣A-Za-z0-9-]{0,39})(?:\([^()\n]{1,100}\))?(?:은|는|이|가)\s+',clause)
        if len(set(actors))>1:continue  # Do not attach another actor's rank.
        cohort=re.escape(spec['cohort'])+r'(?:들)?'
        scope=''.join(r'(?<![\w가-힣])'+re.escape(t)+r'(?:의|에서는|에서)?\s*'
            for t in spec['scope_terms'] if t!=spec['cohort'])
        before=scope+cohort+r'\s*(?:중에서|중|가운데)\s*'+spec['source_pattern']
        adjectives='|'.join(k for k,v in AXES.items() if v[0]==spec['axis'])
        after=scope+r'가장\s+(?:'+adjectives+r')\s+'+cohort+r'(?=\s|[.!。]|이다|입니다|다|이|가)'
        if (not literal_subject(spec['subject'],clause) or not re.search(spec['source_pattern'],clause)
                or not all(_term(t,clause) for t in [*spec['scope_terms'],spec['cohort']])
                or not (re.search(before,clause) or re.search(after,clause))
                or spec['requires_current_cue'] and not re.search(r'현재|현존',clause)):continue
        return {'eligible':True,'reason':'copied_rank_scope_present','truth_judgment':False,
            'plain_start':match.start(),'plain_end':match.end(),'offset_basis':'inline_markdown_plain_text',
            'axis':spec['axis'],'scope_terms':spec['scope_terms'],'cohort':spec['cohort'],'requires_nli':True}
    return {'eligible':False,'reason':'rank_subject_property_or_universe_missing','truth_judgment':False}


def _term(term,text):
    return bool(re.search(r'(?<![\w가-힣])'+re.escape(term)+
        r'(?:들)?(?:입니다|이다|의|에서는|에서|중|은|는|이|가|을|를|인|으로|로)?(?=[\W]|$)',text))
