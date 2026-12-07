"""Keep a question's explicit condition and prefer comparable source spans."""
import re


_ENDING={'되는가요':'된다','되나요':'된다','하나요':'한다','인가요':'이다','입니까':'이다',
         '있나요':'있다','맞나요':'맞다','됩니까':'된다','합니까':'한다','끝나나요':'끝난다',
         '이기나요':'이긴다','열리나요':'열린다','유지되나요':'유지된다','발생하나요':'발생한다'}
_MARK=re.compile(r'때까지(?:는)?|경우(?:에도|에는|에)?|때(?:에도|에는)?(?=[\s,])|'
                 r'져도(?=[\s,])|되어도(?=[\s,])|해도(?=[\s,])|(?:으면|이면|라면|하면|되면|지면)(?=[\s,])')
_OPEN=re.compile(r'(?<!\w)(?:몇|언제|누구|누가|무엇|왜|어떻게|얼마|어디|어느)'
                 r'(?:에서|부터|까지|에게|로|에|의|가|를|를요|인가요)?(?!\w)|'
                 r'몇\s*(?:년|분|시간|일|번|점|명)|얼마나|아니면|또는|않나요|아닌가요|없나요|[;\n]')
_REF=re.compile(r'^[가-힣]{2,40}\s+제\d+조(?:의\d+)?(?:\s*제\d+항)?(?:에\s*따르면|에서는|에서|은|는)\s*')
_NUMBER=re.compile(r'(?<![\d.])\d+(?:\.\d+)?\s*(?:시간|분|초|세|년|점|개월|일|개|%|bar|v|mb|gb)?',re.I)
_NEG=re.compile(r'없|아니|않|제외|금지|못')
_BOUND=re.compile(r'이상|이하|초과|미만|[<>≤≥]')
_ALTERNATIVE=re.compile(r'거나\s+|,\s*')
_DISJUNCTION=re.compile(r'거나\s|혹은|또는|아니면')
_LINK=re.compile(r'^[\s,]+(?:(?:그리고|또한|동시에)\s+)?')
_EDITION=re.compile(r'\b(?:\d{4}\s*년\s*판|\d+(?:\.\d+)*\s*판|(?:버전|판본|[vV])\s*\d+(?:\.\d+)*)(?!\d)')
_APPLICABILITY=re.compile(r'(?:개정|시행|변경|발효)\s*(?:이전|이후|전|후)|(?:제외|예외|단서|다만|불구하고)')


def conditioned_question(question):
    text=question.strip().rstrip('?？').strip()
    if _OPEN.search(text) or not 6<=len(text)<=350:return None
    markers=list(_MARK.finditer(text))
    if not 1<=len(markers)<=3:return None
    parts=[]; start=0
    for mark in markers:
        head=text[start:mark.start()]
        head=(_REF if not start else _LINK).sub('',head).strip()
        if len(head)<3 or re.search(r'[,]|그리고|또한',head):return None
        parts.append({'condition':head,'marker':mark[0]})
        start=mark.end()
    tail=re.sub(r'^\s*,\s*','',text[start:]).strip()
    if len(tail)<4 or re.search(r'[,]|그리고|또한',tail) or _DISJUNCTION.search(text):return None
    if len(parts)>1 and (not re.search(r'[,]|그리고|동시에|또한',text[:start]) or
                        any('때까지' in part['marker'] or part['marker'].endswith('도') for part in parts)):
        return None  # An unmarked/nested condition or overlapping exception stays held.
    ending=next((x for x in _ENDING if text.endswith(x)),None)
    if not ending:return None
    proposition=text[:-len(ending)]+_ENDING[ending]
    return {'method':'condition-preserving-v126' if len(parts)==1 else 'compound-conditions-v127',
        'proposition':proposition,**parts[0],'parts':parts,'truth_judgment':False}


def _tokens(text):
    return [s.lower() for s in re.findall(r'[가-힣]+|[a-zA-Z]+',text) if s not in {'때','경우','되는','있는'}]


def _matches_in_order(parts, sentence):
    start=0
    for part in parts:
        match=_MARK.search(sentence,start)
        if not match:return False
        candidate=_LINK.sub('',sentence[start:match.start()]).strip()
        if (_DISJUNCTION.search(candidate) or ',' in candidate or
                not _single_matches(part,candidate+' '+match[0]+' 대상',compound=True)):
            return False
        start=match.end()
    # Do not splice an unasked third condition or an attached proviso into the proof.
    return not (_MARK.search(sentence,start) or _APPLICABILITY.search(sentence,start) or _DISJUNCTION.search(sentence,start))


def condition_matches(scope,text):
    """Match scope, never assign a truth label from lexical overlap."""
    parts=scope.get('parts') or [scope]
    if len(parts)>1:return compound_passage(scope,text) is not None
    return _single_matches(parts[0],text)


def compound_passage(scope,text):
    parts=scope.get('parts') or []
    if len(parts)<2:return None
    sentences=re.split(r'(?<=[.!?。])\s+|\n',text)
    matches=[i for i,s in enumerate(sentences) if _matches_in_order(parts,s)]
    if len(matches)!=1:return None
    i=matches[0]
    if any(_APPLICABILITY.search(s) for s in sentences[max(0,i-1):i]+sentences[i+1:i+2]):return None
    return sentences[i].strip()


def _single_matches(scope,text,*,compound=False):
    left=scope['condition']
    # A shortened stem is used for search eligibility, not to rewrite the
    # premise. Keep distinctions such as 가벼워 vs 무거워 and 확정 vs 미확정.
    def stem(token):
        return re.sub(r'(?:될|된|되|진|인|한|일|을|를|이|가|은|는)$','',token)
    def stems(text):return [s for t in _tokens(text) if (s:=stem(t))]
    terms=stems(left)
    if not terms:return False
    pivot=terms[-1]
    nums={re.sub(r'\s+','',m[0]).lower() for m in _NUMBER.finditer(left)}
    for span in re.split(r'(?<=[.!?。])\s+|\n',text):
        for m in _MARK.finditer(span):
            context=span[max(0,m.start()-130):m.start()].strip()
            candidate=_ALTERNATIVE.split(context)[-1]
            cterms=stems(candidate)
            if not cterms or cterms[-1]!=pivot:continue
            if bool(_NEG.search(left))!=bool(_NEG.search(candidate)):continue
            if nums!={re.sub(r'\s+','',n[0]).lower() for n in _NUMBER.finditer(candidate)}:continue
            if _BOUND.findall(left)!=_BOUND.findall(candidate):continue
            def tags(pattern, value):return [re.sub(r'\s+','',v.lower()) for v in pattern.findall(value)]
            if tags(_EDITION,left)!=tags(_EDITION,candidate) or tags(_APPLICABILITY,left)!=tags(_APPLICABILITY,candidate):continue
            # At least one context anchor besides the predicate, when present.
            if len(terms)>1 and not (set(terms[:-1]) & set(stems(context)[:-1])):continue
            if compound and not set(terms[:-1]).issubset(cterms[:-1]):continue
            if ('때까지' in scope['marker'])!=('때까지' in m[0]):continue
            return True
    return False
