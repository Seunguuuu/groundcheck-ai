"""Local focus safeguards, not factual gold, model quality or NLI evaluation."""
from copy import deepcopy
from types import SimpleNamespace
import json

import pytest

from app.schemas import Evidence
from app.services.answer_delivery import draft_delivery_audit, draft_instruction, focus_instruction
from app.services.llm import LLMService
from app.services.reference_explanation import attach_reference_explanation
from app.services.response_delivery import response_delivery


QUESTION='표본은 가장 큰 물체인가요?'
EXTRA='아니요. 다른 물체가 가장 크며 표본은 약 17번째로 큰 물체입니다.'


def state(question=QUESTION):
    return {'question':question,'answer':'검증 근거 부족','status':'no_claims',
        'verdicts':[],'question_evidence':[],'answer_coverage':{'status':'abstained'},'revision_history':[]}


@pytest.mark.parametrize('method',['generate','refine','common_knowledge_answer','reference_explanation'])
def test_all_generation_paths_share_focus_and_qualifier_instruction_without_extra_call(method):
    llm=LLMService.__new__(LLMService);llm._model=object();calls=[]
    def invoke(system,message,**kwargs):
        calls.append(system)
        if method=='common_knowledge_answer':
            return json.dumps({'eligible':True,'category':'stable_common_knowledge','text':'표본은 큰 물체입니다.'},ensure_ascii=False)
        if method=='reference_explanation':
            return json.dumps({'can_offer':True,'text':'표본은 큰 물체입니다.'},ensure_ascii=False)
        return '표본은 큰 물체입니다.'
    llm._invoke=invoke
    evidence=[Evidence(id='synthetic',source='SYNTHETIC ONLY',text='표본은 큰 물체입니다.',score=.9)]
    if method=='generate':llm.generate(QUESTION,evidence)
    elif method=='refine':llm.refine(QUESTION,'옛 답변',[],evidence)
    else:getattr(llm,method)(QUESTION)
    assert len(calls)==1
    assert focus_instruction(QUESTION) in calls[0]
    assert '수식어·조건·부정·단위를 삭제해 짧게 만들지 마세요' in calls[0]
    if method in {'common_knowledge_answer','reference_explanation'}:
        assert '외부 근거가 제공되지 않은' in calls[0]
        assert 'NLI를 실행한 답변이 아니며' in calls[0]
        assert '최종 답변의 모든 사실은 이후 NLI 검증 대상입니다' not in calls[0]
    else:
        assert '최종 답변의 모든 사실은 이후 NLI 검증 대상입니다' in calls[0]


@pytest.mark.parametrize('question,answer',[
    (QUESTION,EXTRA),
    ('표본의 크기는 어떤가요?','표본은 전체 중 17위입니다.'),
    ('표본은 큰 물체인가요?','표본은 크고 전체 중 17등입니다.'),
    ('표본은 큰 물체인가요?','표본의 순위는 17번째입니다.'),
    ('Is the sample the largest object?','No. The sample is ranked 17th.'),
    ('Is the sample large?','The sample is the 17th largest object.'),
])
def test_unrequested_numeric_rank_rejects_entire_fresh_draft_without_truth_judgment(question,answer):
    before=answer
    audit=draft_delivery_audit(question,answer)
    assert not audit['eligible'] and audit['issues']
    assert audit['truth_judgment'] is False and audit['nli_verified'] is False
    assert audit['policy']=='whole_response_reject_no_rewrite'
    assert answer==before


@pytest.mark.parametrize('question,answer',[
    ('표본의 순위는 몇 위인가요?','표본은 약 17위입니다.'),
    ('표본은 몇 번째로 큰 물체인가요?','표본은 약 17번째로 큰 물체입니다.'),
    ('표본이 1위인가요?','아니요. 표본은 약 17위입니다.'),
    ('첫 번째와 두 번째 표본의 크기를 비교하면?','첫 번째 표본은 두 번째보다 큽니다.'),
    ('What is the ranking of the sample?','The sample is ranked 17th.'),
    ('표본은 몇 개인가요?','표본은 네 개입니다.'),
    ('표본이 공개된 해는 언제인가요?','표본은 1789년에 공개되었습니다.'),
    ('물은 항상 100도에서 끓나요?','아니요. 물은 1기압에서 섭씨 100도에 끓으며 압력에 따라 끓는점이 달라집니다.'),
    ('표본의 등급은 무엇인가요?','표본은 17등급으로 분류됩니다.'),
    ('표본은 어떻게 나누나요?','표본을 3등분할 경우에만 길이가 같습니다.'),
    ('표본은 언제 관측되었나요?','표본은 실험이 시작된 3번째 해에 관측되었습니다.'),
    ('표본은 얼마나 밝은가요?','표본은 1등성입니다.'),
    ('표본은 3위성 체계인가요?','예. 표본은 3위성 체계입니다.'),
    ('표본의 가격은 얼마인가요?','표본의 가격은 100위안입니다.'),
    ('표본의 상태는 무엇인가요?','표본은 3위상 체계입니다.'),
    ('표본의 위치는 어디인가요?','표본은 북위 30도에 있습니다.'),
    ('표본을 어떻게 나누나요?','표본은 3등변 모양입니다.'),
])
def test_requested_ranks_quantities_years_grades_and_necessary_conditions_are_preserved(question,answer):
    before=answer
    audit=draft_delivery_audit(question,answer)
    assert audit['eligible'],audit['issues']
    assert answer==before
    assert audit['truth_judgment'] is False and audit['nli_verified'] is False


@pytest.mark.parametrize('method',['common_knowledge_answer','reference_explanation'])
def test_attach_rejects_whole_draft_and_preserves_verified_fields_with_explainable_reason(method):
    original=state();before=deepcopy(original);calls=[]
    llm=SimpleNamespace(**{method:lambda q:calls.append(q) or EXTRA})
    result=attach_reference_explanation(original,llm)
    assert original==before and len(calls)==1
    assert {k:v for k,v in result.items() if k!='answer_coverage'}=={k:v for k,v in original.items() if k!='answer_coverage'}
    advisory=result['answer_coverage']['reference_explanation']
    audit=result['answer_coverage']['advisory_delivery_audit']
    assert advisory['status']=='unavailable' and advisory['text']==''
    assert not advisory['included_in_verification'] and not advisory['usable_as_evidence']
    assert audit['issues'] and not audit['eligible']
    assert EXTRA not in str(result),'do not leak rejected text as a usable fallback'
    delivered=response_delivery(result['status'],result['answer'],[],result['answer_coverage'])
    assert not delivered['unverified_draft_available'] and not delivered['fact_answer_available']
    assert not delivered['automatic_verification_completed']
    assert audit['terminal_rejection'] is True and len(audit['result_binding'])==64
    assert attach_reference_explanation(result,llm) is result
    assert len(calls)==1,'a policy rejection must not silently spend another call'


def test_shared_focus_does_not_force_yes_no_for_count_or_negative_questions():
    assert '예/아니요 대신' in focus_instruction('표본은 A형인가요 아니면 B형인가요?')
    assert '요청한 값·단위' in focus_instruction('표본은 몇 개인가요?')
    assert '부정 의문문의 예/아니요는 해석이 모호' in draft_instruction('표본은 큰 물체가 아닌가요?')


def test_fresh_eligible_draft_remains_unverified_and_does_not_supply_nli_evidence():
    llm=SimpleNamespace(common_knowledge_answer=lambda q:'아니요. 다른 물체가 가장 큽니다.')
    result=attach_reference_explanation(state(),llm)
    draft=result['answer_coverage']['reference_explanation']
    assert draft['status']=='unverified' and draft['text']=='아니요. 다른 물체가 가장 큽니다.'
    assert result['answer_coverage']['advisory_delivery_audit']['eligible']
    assert result['verdicts']==[] and result['question_evidence']==[]
    delivered=response_delivery(result['status'],result['answer'],[],result['answer_coverage'])
    assert delivered['unverified_draft_available']
    assert not delivered['fact_answer_available'] and not delivered['automatic_verification_completed']


def test_historical_saved_draft_is_not_rewritten_or_automatically_regenerated():
    original=state()
    original['answer_coverage']['reference_explanation']={'status':'unverified','text':EXTRA,
        'origin':'llm_prior_knowledge','included_in_verification':False,'usable_as_evidence':False}
    before=deepcopy(original)
    llm=SimpleNamespace(common_knowledge_answer=lambda q:pytest.fail('must not spend another provider call'))
    assert attach_reference_explanation(original,llm) is original
    assert original==before and 'advisory_delivery_audit' not in original['answer_coverage']


def test_numeric_currency_in_question_does_not_authorize_an_extra_rank():
    audit=draft_delivery_audit('표본의 가격은 100위안인가요?','표본의 가격은 100위안이며 판매 순위는 17위입니다.')
    assert not audit['eligible']


def test_grade_question_is_not_a_free_pass_to_append_ranking():
    audit=draft_delivery_audit('표본은 몇 등급인가요?','표본은 17등급이며 전체 중 3위입니다.')
    assert not audit['eligible']


def test_changed_question_does_not_inherit_terminal_rejection_for_old_result():
    calls=[]
    llm=SimpleNamespace(common_knowledge_answer=lambda q:calls.append(q) or (EXTRA if q==QUESTION else '표본은 약 17번째로 큰 물체입니다.'))
    rejected=attach_reference_explanation(state(),llm)
    changed={**rejected,'question':'표본은 몇 번째로 큰 물체인가요?'}
    updated=attach_reference_explanation(changed,llm)
    assert len(calls)==2
    assert updated['answer_coverage']['reference_explanation']['status']=='unverified'


def test_transient_generation_failure_does_not_masquerade_as_terminal_scope_rejection():
    calls=[]
    def failing(q):
        calls.append(q)
        raise RuntimeError('synthetic transport error')
    result=attach_reference_explanation(state(),SimpleNamespace(common_knowledge_answer=failing))
    assert result['answer_coverage']['reference_explanation']['status']=='unavailable'
    assert 'advisory_delivery_audit' not in result['answer_coverage']
