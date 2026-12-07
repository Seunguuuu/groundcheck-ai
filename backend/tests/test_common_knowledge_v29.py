"""Synthetic contracts only; no live provider requests."""
from copy import deepcopy
from types import SimpleNamespace
import pytest
from app.services.common_knowledge import eligible_question,validate_answer
from app.services.reference_explanation import attach_reference_explanation
from app.services.response_delivery import response_delivery
from app.services.llm import LLMService

def state():
    return {'question':'표준 주사위의 마주 보는 면의 합은?', 'status':'no_claims',
        'answer':'근거 부족','verdicts':[],'answer_coverage':{},'document_text':''}

def fail(*a):
    pytest.fail('must not call a provider')

@pytest.mark.parametrize('q',['오늘 대통령은 누구?','복용량은 얼마?','내 계좌 잔액은?',
    '논문을 분석해줘','http://example.org 설명','x'*161,'단계별 비교해줘'])
def test_excluded_scope(q):
    assert not eligible_question(q)
    assert attach_reference_explanation({**state(),'question':q},SimpleNamespace(common_knowledge_answer=fail))['answer_coverage']=={}

def test_fallback_keeps_result_and_metrics_and_does_not_repeat():
    original=state();before=deepcopy(original);calls=[]
    llm=SimpleNamespace(common_knowledge_answer=lambda q:calls.append(q) or '표준 주사위의 마주 보는 면의 합은 7입니다.',reference_explanation=fail)
    result=attach_reference_explanation(original,llm)
    assert original==before
    assert result['answer']==original['answer'] and result['status']=='no_claims' and not result['verdicts']
    draft=result['answer_coverage']['reference_explanation']
    assert draft['delivery_mode']=='common_knowledge_fallback' and not draft['usable_as_evidence']
    delivery=response_delivery(result['status'],result['answer'],[],result['answer_coverage'])
    assert delivery['response_available'] and not delivery['fact_answer_available'] and not delivery['automatic_verification_completed']
    assert attach_reference_explanation(result,llm) is result and len(calls)==1

@pytest.mark.parametrize('patch',[{'status':'completed'}, {'document_text':'업로드 문서'},
    {'verdicts':[{'label':'refuted'}]}, {'answer_coverage':{'retrieval':[{'status':'conflict'}]}},
    {'answer_coverage':{'retrieval':[{'infrastructure_blocked':True}]}}])
def test_no_override_or_error_bypass(patch):
    original={**state(),**patch}
    assert attach_reference_explanation(original,SimpleNamespace(common_knowledge_answer=fail)) is original

def test_model_classification_and_answer_one_request():
    llm=LLMService.__new__(LLMService);llm._model=object();calls=[]
    llm._invoke=lambda *a,**kw:calls.append(a) or '{"eligible":true,"category":"stable_common_knowledge","text":"답변입니다."}'
    assert llm.common_knowledge_answer('물은 무엇인가요?')=='답변입니다.' and len(calls)==1
    llm._invoke=lambda *a,**kw:'{"eligible":false,"category":"excluded","text":"그럴듯한 답"}'
    assert llm.common_knowledge_answer('물은 무엇인가요?')==''

@pytest.mark.parametrize('value',[{},[],{'eligible':True,'category':'latest_news','text':'답'},
    {'eligible':True,'category':'stable_common_knowledge','text':33},
    {'eligible':True,'category':'stable_common_knowledge','text':'검증 완료'},
    {'eligible':True,'category':'stable_common_knowledge','text':'https://fake.example'}])
def test_invalid_output_rejected(value):
    assert validate_answer(value)==''
