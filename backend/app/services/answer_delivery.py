"""Response shape only: never choose yes/no, supply facts, or cut qualifiers."""
import re
from app.services.claim_coverage import audit_claim_coverage
from app.services.assertion_input import assertion_parts

POLAR_START=re.compile(r'^\s*(?:예|네|아니요|아니오)(?:[.!。,]|\s|$)')


def response_kind(question):
    if assertion_parts(question):
        return 'assertion'
    if re.search(r'아니면|또는|인가요\s*[,，]?\s*\S+.*인가요|입니까\s*[,，]?\s*\S+.*입니까',question):
        return 'choice'
    if re.search(r'(?<!\w)몇\s+(?!년\b)\S',question):return 'open'
    from app.services.past_question import past_polar_proposition
    if past_polar_proposition(question):return 'polar'
    from app.services.conditional_proposition import conditioned_question
    if conditioned_question(question):return 'polar'
    if re.search(r'언제|어느\s*해|몇\s*년|연도',question) and not re.search(r'몇\s*년\s*(?:동안|간|째)|\d{3,4}\s*년.*(?:인가요|했나요|됐나요|맞나요)',question):return 'year'
    if re.search(r'(?<![\w가-힣])(?:몇(?=\s|년|개|명|번|초|분|시간)|(?:얼마|무슨|무엇|뭐|뭔|어느|어떤|누구|어디|왜|어떻게|어째서)(?=\s|[?？]|인가|입니|이|을|를|에|서|의|야|죠|$))|알려\s*주세요',question):return 'open'
    if re.search(r'(?:나요|가요|니까|까요|맞죠|인지요)[?？.!。]*\s*$|(?:이야|이니|니|야|맞아|맞지|되나|있나|없나|하나|되니|아냐)\s*[?？]\s*$',question):
        return 'negative_polar' if re.search(r'아닌가요|않나요|없나요',question) else 'polar'
    return 'open'


def focus_instruction(question):
    """Shared answer shape without assuming sources or promising NLI checks."""
    kind=response_kind(question)
    lead={
        'assertion':'평서문으로 제시한 주장의 검증 요청입니다. 확인된 대상·사건·속성을 직접 설명하고, 잘못 제시된 내용은 근거에 따라 바로잡으세요. 예·아니요로 시작해도 되지만 그것만으로 답하지 마세요.',
        'polar':'직접 답할 수 있다면 첫 부분에 예 또는 아니요로 답하고, 이어 대상과 핵심 속성을 명시한 완결된 사실 문장 한 개를 쓰세요. 예/아니요만 쓰지 마세요.',
        'negative_polar':'부정 의문문의 예/아니요는 해석이 모호할 수 있으니, 대상이 실제로 어떤지 긍정·부정을 명시한 완결 문장으로 직접 답하세요.',
        'choice':'선택형 질문입니다. 예/아니요 대신 어떤 분류·선택지가 맞는지를 첫 문장에 명시하세요.',
        'year':'요청한 사건의 연도를 첫 문장에 직접 답하세요. 출생·서명 등 다른 사건의 날짜를 대신 쓰지 마세요.',
        'open':'요청한 값·단위·분류·이유를 첫 문장에 직접 답하세요. 관련 배경 소개로 답을 대신하지 마세요.',
    }[kind]
    return ('질문별 답변 형식: '+lead+' 핵심 답과 필요한 설명만 최대 두 사실 문장으로 작성하세요. '
        '질문이 여러 속성을 명시한 경우에만 속성별로 짧게 답하세요. 원문의 한자·학명·역사·연구 소개를 그대로 복사하지 마세요. '
        '질문에 답하거나 필요한 조건을 설명하는 데 쓰이지 않는 순위·장소·연도·추가 수치는 덧붙이지 마세요. '
        '유무·해당 여부만 물었으면 예·아니요와 최소 사실 설명으로 끝내고 요청하지 않은 정확한 횟수·거리·속도는 덧붙이지 마세요. '
        '최대·최소 여부를 묻는 질문에 답하려고 요청하지 않은 정확한 순위까지 덧붙이지 마세요. '
        '핵심 답이 맞다는 이유로 다른 속성을 추측하지 마세요. '
        '근거가 전해진다·추정된다·가능성이 있다·주장한다는 표현이면 해당 사실 문장 자체에서 같은 한정과 발화 주체를 유지하세요. '
        '다른 문장에 확인 불가 안내를 붙이는 것으로 앞 문장의 단정을 정당화하지 마세요. '
        '제작 수단을 물으면 발명 배경·착안 계기·연혁으로 답을 대신하지 말고, 확인한 수단과 확인하지 못한 부분만 간결하게 답하세요. '
        '제작 수단과 작동 원리처럼 서로 다른 행위의 속성을 바꿔 답하지 마세요. '
        '확인된 사실과 원래 주장에 대한 반박 가능 여부를 구분하세요. '
        '원래 주장에 대한 직접 반박이 미확정이면 단독 아니요를 붙이지 마세요. 확인된 사실을 먼저 설명하고 요청한 수단·값의 직접 확인 여부를 별도로 밝히세요. '
        '요청 속성의 직접 근거가 없으면 예·아니요로 단정하지 말고 그 부분은 확인하지 못했다고 별도로 밝히세요. '
        '관련된 다른 속성은 확인된 범위의 설명으로만 제시하고 원래 주장을 반박한 것으로 표현하지 마세요. '
        '수식어·조건·부정·단위를 삭제해 짧게 만들지 마세요. ')


def answer_instruction(question):
    return (focus_instruction(question)+
        '필요한 부연도 제공된 근거가 직접 뒷받침하는 내용만 쓰세요. '
        '근거가 부족하거나 충돌하면 예/아니요를 추측하지 말고 무엇을 확인하지 못했는지 밝히세요. '
        '최종 답변의 모든 사실은 이후 NLI 검증 대상입니다. ')


def draft_instruction(question):
    return (focus_instruction(question)+
        '이 경로는 외부 근거가 제공되지 않은 LLM 사전 지식의 미검증 보조 답변입니다. '
        'NLI를 실행한 답변이 아니며 검증 완료·출처 확인·검증 점수에 포함된다고 표현하지 마세요. '
        '확실하지 않은 세부 사항은 추측하지 말고 작성 자체를 거절하세요. '
        '출처·URL·인용을 만들어내지 마세요. ')


# Detect only explicit numeric ranking, not arbitrary extra numbers. In
# particular, temperatures, calendar years, quantities and grade/class units
# must not be erased merely because they are absent from the question.
# Require a rank ending/particle, rather than matching the start of 위안,
# 위상, 위도, 위성, 등급, 등분, 등변 or 등성 measurement/class words.
_RANK_END = r'(?=$|[\s.,!?。！？,，:;()\[\]]|입|이|인|으|로|를|에|의|였|가|와|냐|야|죠|보다|까지|쯤|정도|권)'
_RANK_REQUEST = re.compile(
    r'순위|등수|서열|순서|몇\s*(?:(?:위|등)'+_RANK_END+r'|번째|째)|'
    r'\d+(?:\.\d+)?\s*(?:(?:위|등)'+_RANK_END+r'|번째|째)|'
    r'(?:첫|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*번째|'
    r'\b(?:rank|ranking|ranked|ordinal|position)\b', re.I)
_NUMERIC_RANK = re.compile(r'\d+(?:,\d{3})*(?:\.\d+)?\s*(?:위|등)'+_RANK_END)
_RANK_ORDINAL = re.compile(
    r'\d+\s*(?:번째|째)(?:\s*로)?\s*(?:가장\s*)?'
    r'(?:밝|어두|크|큰|작|높|낮|빠|느|많|적|넓|좁|길|짧|뜨겁|차갑|무겁|가볍|오래|흔|희귀)|'
    r'순위\s*(?:는|가|상|약)?\s*\d+\s*(?:번째|째)|'
    r'\b(?:rank(?:ed)?\s*#?\s*\d+(?:st|nd|rd|th)?|\d+(?:st|nd|rd|th)\s+(?:brightest|largest|smallest|highest|lowest|fastest|slowest|longest|shortest))\b', re.I)


def draft_delivery_audit(question, answer):
    """Conservative whole-response eligibility; never judge or rewrite facts.

    A known extra-ranking pattern is rejected in full rather than clipping a
    clause that might carry negation, units or conditions. A clean result is
    not a semantic scope proof, NLI result, or factual-accuracy certificate.
    """
    shape=delivery_audit(question,answer)
    issues=list(shape['issues'])
    if question.strip() and not _RANK_REQUEST.search(question) and (
            _NUMERIC_RANK.search(answer) or _RANK_ORDINAL.search(answer)):
        issues.append('질문에서 요청하지 않은 수치 순위가 보조 답변에 포함되어 전체 초안을 표시하지 않았습니다. 거짓 판정은 아닙니다.')
    return {'method':'advisory-focus-v36','eligible':not issues,'issues':issues,
        'truth_judgment':False,'nli_verified':False,'factual_span_count':shape['factual_span_count'],
        'policy':'whole_response_reject_no_rewrite',
        'note':'일부 명시적 형식·수치 순위만 점검한 보조답변 표시 조건입니다. 통과해도 의미 충족·사실 정확성·NLI 검증을 보장하지 않습니다.'}


def delivery_audit(question,answer,intent_count=1):
    kind=response_kind(question);issues=[]
    stripped=answer.strip()
    facts_count=audit_claim_coverage(stripped,[])['required_spans']
    if not question.strip():return {'method':'answer-delivery-v35','kind':kind,'issues':[],
        'truth_judgment':False,'factual_span_count':facts_count,'all_factual_spans_require_verification':True}
    if re.fullmatch(r'(?:예|네|아니요|아니오)[.!。\s]*',stripped):issues.append('예·아니요만 있고 검증할 사실 설명이 없음')
    if kind in {'choice','year','open'} and POLAR_START.match(stripped):issues.append('선택·값을 묻는 질문에 예·아니요로 시작함: 직접 답변 여부 재검토')
    extra_numeric=bool(kind=='polar' and re.search(r'\d',stripped) and not re.search(
            r'\d|몇|언제|얼마|연도|조건|단위|속도|주기|거리|온도|압력|기압|무게|길이|시간|비율|때문|이유',question))
    # Share the source-span rules used by verification. The old retrieval
    # splitter dropped <=5-character facts and cut at every newline, hiding
    # short elaborations while counting an intact condition as extra prose.
    # No truncation or rewriting: every retained fact still needs NLI checks.
    if intent_count<=1 and (facts_count>2 or len(stripped)>450):issues.append('단일 질문에 과도하게 긴 원문·부수 설명이 남음')
    return {'method':'answer-delivery-v35','kind':kind,'issues':issues,'truth_judgment':False,
        'additional_numeric_detail':extra_numeric,
        'factual_span_count':facts_count,'all_factual_spans_require_verification':True,
        'note':'문장 형식·길이의 보수적 검사이며 사실 정확도·질문 의미 충족을 확정하지 않습니다.'}
