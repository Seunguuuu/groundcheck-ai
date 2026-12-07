"""Provider JSON -> facts-only answer + question-bound limitation metadata.

No free-form limitation prose can be hidden from NLI. Limitation fields accept
only exact question substrings and bounded reason codes. Every fact stays in
the displayed answer and whole-answer claim accounting.
"""
import json
import re
from app.services.evidence_trace import text_hash

REASONS={'not_in_evidence','conflicting_evidence','ambiguous_scope'}
DIRECT={'yes','no','unconfirmed','not_applicable'}
_LEAD=re.compile(r'^(?:(예|네|아니요|아니오)(?:[,，.!。]+\s*|\s*$)|(예|아니요|아니오)\s+)')
EMPTY='확인 가능한 사실 답변이 없습니다.'
INVALID='구조화 답변 형식을 확인하지 못했습니다. 사람 검수가 필요합니다.'
INSTRUCTION=(
    '반드시 JSON 객체만 반환하세요: {"direct_answer":"unconfirmed","facts":["독립적인 사실 문장"],'
    '"limitations":[{"question_span":"질문에서 그대로 복사한 부분","reason":"not_in_evidence"}]}. '
    'facts에는 실제로 답할 사실 문장만 넣으세요. 부정·조건·수치·원문의 한정은 보존하세요. '
    'A가 아닌 B라는 표현은 A에 대한 부정과 B에 대한 분류를 각각 독립적인 facts로 작성하세요. '
    '전언·추정 한정이 두 주장에 걸리면 각각 유지하고, 분류 설명에 없는 부정을 새로 보충하지 마세요. '
    '알려져 있다·전해진다·추정된다·주장했다는 확실성 한정은 해당 facts 문장 안에 유지하세요. '
    '이런 한정이 있는 사실문을 확정형으로 바꾸거나 처리 한계 문장으로 옮겨 검증에서 제외하지 마세요. '
    'facts 문장은 예·아니요로 시작하지 마세요. 직접 응답 제안은 direct_answer에만 넣으세요. '
    'direct_answer는 yes, no, unconfirmed, not_applicable 중 하나이며 사실 검증 결과가 아닙니다. '
    '예·아니요 질문 또는 평서문 검증은 직접 근거가 없으면 unconfirmed, 기타 질문은 not_applicable입니다. '
    '예·아니요 대상에서 limitations가 하나라도 있으면 direct_answer를 unconfirmed로 하고 단정하지 마세요. '
    '질문의 최종 결론을 입증하지 못해도 근거가 직접 설명한 대상의 소속 등 부분 사실이 있으면 facts에 남기세요. '
    '부분 사실은 모든 문장이 NLI 대상이며, 다른 분류에 속한다는 사실만으로 질문 분류가 아니라는 결론을 만들지 마세요. '
    '이 경우 direct_answer는 unconfirmed, 미확정인 질문 구간은 limitations로 분리하세요. '
    '개방형·선택형 질문은 확인 한계가 있어도 direct_answer는 not_applicable입니다. '
    '확인하지 못했다는 처리 한계 문장을 facts에 섞지 마세요. '
    '미확정 부분은 limitations에 넣고 question_span은 질문의 연속된 원문 구간을 복사하세요. '
    'reason은 not_in_evidence, conflicting_evidence, ambiguous_scope 중 하나입니다. '
    'limitations에는 설명 문장이나 새 사실을 생성하지 마세요. 사실을 모르면 facts는 빈 배열, '
    '한계가 없으면 limitations는 빈 배열입니다. 둘 다 빈 배열로 만들지 마세요. '
    '한계 필드는 지지·모순·중립 사실 판정을 뜻하지 않습니다.')


def attribute_fact_instruction(question):
    from app.services.question_semantics import element_symbol_spec,ranked_nominal_spec
    from app.services.comparative_scope import pair_comparison_spec
    from app.services.unit_conversion import unit_conversion_spec
    if unit_conversion_spec(question):
        return ('단위 환산은 원문에 직접 적힌 같은 물리량·단위의 확인값을 facts 한 개의 긍정문으로 쓰세요. '
                '질문의 제안값을 별도 부정문으로 반복하지 마세요. 예·아니요 제안은 direct_answer에만 쓰고 '
                '같은 단위와 기준량의 직접 근거가 없으면 확인 한계로 남기세요. ')
    if pair_comparison_spec(question):
        return ('두 대상을 같은 기준으로 직접 비교한 원문이 있으면 기준마다 두 대상과 비교 속성이 들어간 독립된 문장을 하나씩 쓰세요. '
                '평균·적도·극 지름처럼 서로 다른 기준을 한 문장에 묶지 마세요. 질문이 기준을 명시하면 그 기준만 사용하세요. '
                '별개 자료의 조건을 임의로 합치거나 질문의 비교 방향을 그대로 따라 쓰지 마세요. '
                '직접 비교 근거가 없으면 한계를 남기세요. ')
    if element_symbol_spec(question):
        return ('원소 기호 질문은 근거에 직접 적힌 동일 원소와 기호(영문 대소문자 포함)를 '
                '한 개의 긍정형 사실 문장으로만 적으세요. 질문의 후보 기호를 반복해서 별도 부정 문장으로 만들지 마세요. '
                '직접 응답 제안은 direct_answer에만 쓰고, 원문에 직접 기호가 없으면 확인 한계로 남기세요. ')
    rank=ranked_nominal_spec(question)
    if rank and rank['axis']=='distance':
        return ('거리 순위를 답할 때 근거가 직접 말하는 비교 범위·기준점·대상을 문장에 보존하세요. '
                '순번만으로 거리 최상급을 새로 만들지 말고, 시점이 빠진 당시·한때의 설명을 현재 답에 붙이지 마세요. ')
    return ''


class AnswerText(str):
    def __new__(cls,text,structure):
        value=super().__new__(cls,text);value.structure=structure;return value


def build_structure(question,payload,*,atomic_split=False):
    if not isinstance(payload,dict) or set(payload) not in ({'facts','limitations'},{'facts','limitations','direct_answer'}):raise ValueError('schema')
    facts,limits=payload['facts'],payload['limitations']
    if (not isinstance(facts,list) or len(facts)>20 or not isinstance(limits,list) or len(limits)>5
        or not facts and not limits):raise ValueError('counts')
    if any(not isinstance(s,str) or s!=s.strip() or not 2<=len(s)<=2000 for s in facts):raise ValueError('fact')
    if len(set(facts))!=len(facts) or sum(map(len,facts))>12000:raise ValueError('facts')
    for row in limits:
        if (not isinstance(row,dict) or set(row)!={'question_span','reason'}
            or not isinstance(row['question_span'],str) or not row['question_span'].strip()
            or row['question_span'] not in question or row['reason'] not in REASONS):raise ValueError('limitation')
    provider_facts=list(facts);facts=[];removed=[];proposals=set()
    for index,text in enumerate(provider_facts):
        lead=_LEAD.match(text)
        if lead:
            proposals.add('no' if (lead[1] or lead[2]) in {'아니요','아니오'} else 'yes')
            remainder=text[lead.end():]
            removed.append({'fact_index':index,'start':0,'end':lead.end(),
                'original':text,'removed':text[:lead.end()],'remainder':remainder})
            if remainder:facts.append(remainder)
        else:facts.append(text)
    from app.services.answer_delivery import response_kind
    applicable=response_kind(question) in {'polar','negative_polar','assertion'}
    proposed=payload.get('direct_answer',next(iter(proposals)) if len(proposals)==1 else
        'unconfirmed' if applicable or proposals else 'not_applicable')
    if not isinstance(proposed,str) or proposed not in DIRECT:raise ValueError('direct_answer')
    inconsistent=bool(len(proposals)>1 or proposals and (proposed not in proposals))
    effective=('unconfirmed' if inconsistent or applicable and proposed=='not_applicable'
        or limits and (applicable or proposed in {'yes','no','unconfirmed'}) else proposed)
    from app.services.atomic_classification import atomic_classification_facts
    from app.services.atomic_diameters import atomic_diameter_facts
    atomic=[];expansions=[]
    for index,fact in enumerate(facts):
        parts=atomic_diameter_facts(question,fact) if atomic_split else [fact]
        method='generated-diameter-atomicity-v109'
        if parts==[fact] and atomic_split:
            parts=atomic_classification_facts(fact)
            method='generated-classification-atomicity-v69'
        if parts!=[fact]:expansions.append({'fact_index':index,'original':fact,'facts':parts,
            'method':method,'source_premise_changed':False,'truth_judgment':False})
        atomic.extend(parts)
    facts=list(dict.fromkeys(atomic))
    if len(facts)>20:raise ValueError('atomic_fact_budget')
    answer=' '.join(facts) if facts else EMPTY
    spans=[];offset=0
    for text in facts:
        spans.append({'start':offset,'end':offset+len(text),'text':text});offset+=len(text)+1
    return answer,{'method':'facts-and-question-limitations-v47','status':'validated',
        'facts':list(facts),'fact_spans':spans,'limitations':[dict(r) for r in limits],
        'question_sha256':text_hash(question),'answer_sha256':text_hash(answer),
        'nli_target':'all_facts_only','limitations_are_verified':False,
        'provider_payload':json.loads(json.dumps(payload,ensure_ascii=False)),
        'provider_payload_sha256':text_hash(json.dumps(payload,ensure_ascii=False,sort_keys=True)),
        'removed_response_particles':removed,
        **({'atomic_expansions':expansions} if atomic_split else {}),
        'direct_answer':{'proposed':proposed,'effective_proposal':effective,
            'inconsistent':inconsistent,'assertion_displayed':False,
            'requires_verification':applicable or proposed in {'yes','no','unconfirmed'},
            'note':'모델의 제안입니다. 원명제·직접 근거 검사 전 예·아니요를 답변 본문에 표시하지 않습니다.'},
        'system_notice':not bool(facts)}


def parse_answer(question,raw,cleaner):
    parsed=False
    try:
        payload=json.loads(raw);parsed=True
        answer,data=build_structure(question,payload,atomic_split=True)
        if any(cleaner(s)!=s for s in data['facts']):raise ValueError('nonbody')
        return AnswerText(answer,data)
    except (ValueError,TypeError,KeyError):
        # Never display malformed JSON as a fact answer, or silently treat it as
        # a valid structured response. Plain legacy prose still goes through NLI.
        text=cleaner(raw) if not parsed and isinstance(raw,str) and not raw.lstrip().startswith(('{','[','```')) else INVALID
        lead=_LEAD.match(text)
        if lead:text=text[lead.end():] or INVALID
        return AnswerText(text,{'method':'facts-and-question-limitations-v47','status':'invalid',
            'unvalidated_response':raw if isinstance(raw,str) else None,
            'answer_sha256':text_hash(text),'system_notice':text==INVALID,'limitations_are_verified':False})


def structure_of(answer):
    return getattr(answer,'structure',None)


def validated_structure(question,answer,data):
    if not isinstance(data,dict) or data.get('status')!='validated':return None
    try:
        expected,rebuilt=build_structure(question,data['provider_payload'],atomic_split='atomic_expansions' in data)
        return rebuilt if expected==answer and rebuilt==data else None
    except (ValueError,TypeError,KeyError):return None
