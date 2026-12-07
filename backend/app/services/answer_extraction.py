"""Presentation eligibility for extractive fallback; never truth labels."""
import re


def direct_named_subject(subject, text, kind, question=''):
    """Recognize explicit definition heads, not incidental lists or guessed aliases."""
    from app.services.reference_sources import SUBJECT_ALIASES
    raw_names = [name for name in [subject, *SUBJECT_ALIASES.get(subject, ())] if name]
    names = {re.sub(r'\s+', '', name).casefold() for name in raw_names}
    # Parentheses may contain commas, but an external comma/list is not a
    # definition. Only explicit '또는' alternatives share the subject slot.
    head = r'[^()（）,.!?\n:;]{1,55}?(?:\([^()\n]{0,120}\))?'
    attribute = r'(?:의[^.!?\n]{1,30})?' if kind == 'quantity' else ''
    discourse = r'(?:제공된\s+근거에\s+따르면\s+)?'
    pattern = rf'(?:^|(?<=[.!。])\s+){discourse}(?P<head>{head}(?:\s+또는\s+{head})*){attribute}(?:은|는|이|가)\s'
    for match in re.finditer(pattern, text):
        for alternative in re.split(r'\s+또는\s+', match['head']):
            # Compare entire names, never substrings (e.g. 물 vs 민물).
            title = re.sub(r'\([^()]*\)', '', alternative).strip()
            if re.sub(r'\s+', '', title).casefold() in names:
                return True
            # A restricted name is eligible only when its FULL wording also
            # occurs in the question. Never drop a restriction to equate names.
            # The original quote and all modifiers still go unchanged to NLI.
            compact = re.sub(r'\s+', '', title).casefold()
            if not question or re.search(r'모든|일부|대부분|항상|오직|아닌|제외', title):
                continue
            title_pattern = r'\s*'.join(re.escape(char) for char in compact)
            if not re.search(rf'(?<![\w가-힣]){title_pattern}(?:은|는|이|가|의|을|를|에서|인가요)?(?=[\W]|$)', question, re.I):
                continue
            for name in raw_names:
                name_pattern = r'\s*'.join(re.escape(part) for part in name.split())
                if re.search(rf'(?<![\w가-힣]){name_pattern}$', title, re.I):
                    return True
    return False


def quote_quality_reason(text):
    text=text.strip()
    if len(text)>500 or text.count('\n')>4:
        return '인용 답변으로 과도하게 긴 문맥·목록'
    if text.count('|')>=2 or re.search(r'action=edit|redlink=|\[편집\]|\[\.\.\.\]',text):
        return '표·편집 링크·추출 표식이 남은 원문'
    if re.search(r'메뉴 바로가기|본문 바로가기|실시간 검색|인기 항목|회원가입|로그인',text):
        return '페이지 탐색·인기 검색 등 본문 외 요소 혼입'
    if re.match(r'^(?:이들|그들|그녀|그|이것|그것|이는|이러한 것)(?:은|는|이|가|의|을|를|에|도|\s)',text):
        return '명시적 선행 대상 없이 시작하는 지시 표현'
    if not re.search(r'[.!。][\]）)\s]*$',text):
        return '완결된 서술문이 아닌 인용 후보'
    if not re.search(r'(?:다|요)[.!。](?:[\]）)\s]|$)',text):
        return '술어 없이 생략된 정의·목록은 직접 인용하지 않음'
    return None


def choose_quote(items, requirement=None, *, question=''):
    """Only model-selected, self-contained verbatim text; prefer brevity."""
    from app.services.question_planning import literal_subject
    eligible=[item for item in items if quote_quality_reason(item.text) is None]
    if requirement:
        subject=requirement['subject']
        eligible=[item for item in eligible if literal_subject(subject,item.text)
                  or direct_named_subject(subject,item.text,requirement.get('plan_kind'),question)]
        if requirement.get('plan_kind') in {'classification','quantity'}:
            # A news report merely mentioning a class in an apposition is not a
            # direct classification answer. No dictionary of correct classes.
            eligible=[item for item in eligible if direct_named_subject(
                subject,item.text,requirement['plan_kind'],question)]
    return min(eligible,key=lambda item:len(item.text)) if eligible else None


def recover_generation(state, generate):
    """Return one relevant adopted passage as a review-only answer if generation fails."""
    from app.schemas import Evidence
    from app.services.claim_coverage import answer_span_inventory
    from app.services.completion_policy import evidence_quality_reason, source_tier
    from app.services.structured_answer import INVALID, structure_of
    from app.services.web_corroboration import stable_public_question

    failure=None
    try:
        answer=generate()
    except Exception as exc:
        if not (isinstance(exc,(TimeoutError,ConnectionError)) or
                type(exc).__module__.startswith('google.genai.')
                and type(exc).__name__ in {'APIError','ClientError','ServerError'}):
            raise
        failure=exc
        answer=''
    structure=structure_of(answer) or {}
    empty=(not isinstance(answer,str) or not answer.strip() or answer==INVALID or
           structure.get('system_notice') or not answer_span_inventory(answer)['required'])
    if not empty:return answer,{}
    from app.services.official_recall import retained_publisher_clause
    if clause:=retained_publisher_clause(state):
        return clause['text'],{'answer_mode':'source_quote','answer_source_ids':[clause['id']],
            'quoted_claims':[clause['text']],'answer_recovery':{'method':'issuer-clause-review-v145',
                'trigger':'provider_error' if failure is not None else 'no_factual_draft',
                'source_id':clause['id'],'source_url':clause['source_url'],'quote':clause['text'],'requires_review':True}}
    intents=state.get('question_intents') or []
    sources=[]
    if (not state.get('refusal_reason') and len(intents)==1 and intents[0].get('subject')
            and stable_public_question(state.get('question',''))
            and not any(r.get('status')=='conflict' or r.get('comparison_uncertain')
                for r in state.get('question_retrieval',[]))):
        sources=[Evidence.model_validate(e) for e in state.get('question_evidence',[])
                 if e.get('source_url') and source_tier(e)>=2
                 and not evidence_quality_reason(e['text'],e['source_url'])
                 and answer_span_inventory(e['text'])['required']]
    quote=choose_quote(sources,intents[0] if sources else None,question=state.get('question',''))
    if quote is None:
        if failure is not None:raise failure
        return answer if isinstance(answer,str) else '',{}
    return quote.text,{'answer_mode':'source_quote','answer_source_ids':[quote.id],'quoted_claims':[quote.text],
        'answer_recovery':{'method':'adopted-passage-review-v140',
            'trigger':'provider_error' if failure is not None else 'no_factual_draft',
            'source_id':quote.id,'source_url':quote.source_url,'quote':quote.text,'requires_review':True}}
