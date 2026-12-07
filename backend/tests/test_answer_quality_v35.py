"""Synthetic/offline answer-quality regressions, not factual gold or accuracy.

Optional detail never inherits verification from a correct short answer.
Question-shape diagnostics must retain short facts, conditions and negation.
No provider calls, evidence downloads or changes to the historical 100 cases.
"""
from copy import deepcopy
import uuid

import pytest

from app.graph import VerificationGraph
from app.services.answer_delivery import answer_instruction, delivery_audit
from app.services.claim_coverage import audit_claim_coverage, complete_answer_claims
from app.services.response_delivery import response_delivery


CORE = '표본의 색은 청색입니다.'
QUESTION = '표본의 색은 무엇인가요?'


def verdict(claim, label='supported'):
    return {'claim':claim,'label':label,'confidence':.99,'verification_method':'nli',
        'probabilities':{key:.99 if key==label else .005 for key in ('supported','refuted','neutral')}}


@pytest.mark.parametrize('extra',[
    '이 표본은 전체 중 17위입니다.',
    '이 표본은 가상 지역에서 발견되었습니다.',
    '이 표본은 1789년에 공개되었습니다.',
])
def test_unsupported_optional_detail_cannot_borrow_core_verdict(extra):
    answer=CORE+' '+extra
    claims=complete_answer_claims(answer,[CORE])
    assert claims==[CORE,extra]
    graph=VerificationGraph.__new__(VerificationGraph)
    state={'question':QUESTION,'answer':answer,'claims':claims,
        'verdicts':[verdict(CORE),verdict(extra,'neutral')],'iteration':99,
        'answer_coverage':{'status':'answered','issues':[],
            'answer_delivery':delivery_audit(QUESTION,answer)}}
    before=deepcopy(state)
    assert audit_claim_coverage(answer,claims)['complete']
    assert graph._route_after_verification(state)=='human_review'
    assert state==before,'the gate must not delete the optional detail or forge its verdict'


def test_core_only_decomposition_cannot_erase_same_sentence_elaboration():
    answer='표본의 색은 청색이며 이 표본은 전체 중 17위입니다.'
    fragment='표본의 색은 청색'
    assert complete_answer_claims(answer,[fragment])==[answer]
    assert not audit_claim_coverage(answer,[fragment])['complete']


@pytest.mark.parametrize('answer',[
    '청색. 17개. 동쪽.',
    '7. 8. 9.',
    '해는 별. 달은 위성. ∞',
    '표본입니다. 표본입니다. 표본입니다.',
])
def test_short_or_repeated_elaborations_are_counted_without_a_retrieval_filter(answer):
    before=answer
    audit=delivery_audit(QUESTION,answer)
    assert audit['factual_span_count']==3
    assert audit['issues']
    assert audit['truth_judgment'] is False
    assert audit['all_factual_spans_require_verification'] is True
    assert answer==before


@pytest.mark.parametrize('answer',[
    '조건 가를 충족한 경우에만\n표본의 길이는 3.14 cm입니다.',
    '예. 표본은 3.14 cm입니다.',
    '일부 표본은 청색이지만 모든 표본이 청색인 것은 아닙니다.',
])
def test_necessary_conditions_decimals_and_negation_remain_one_intact_span(answer):
    audit=delivery_audit('표본은 청색인가요?',answer)
    assert audit['factual_span_count']==1
    assert audit['issues']==[]
    claims=complete_answer_claims(answer,[])
    assert audit_claim_coverage(answer,claims)['complete']
    assert '\n' not in answer or '\n' in claims[0]


def test_multi_attribute_request_is_not_blocked_by_single_question_limit():
    answer='표본의 색은 청색입니다. 표본의 길이는 17 cm입니다. 표본의 분류는 가형입니다.'
    assert delivery_audit('색과 길이와 분류를 각각 알려주세요.',answer,intent_count=3)['issues']==[]


def test_shape_pass_does_not_claim_the_two_sentences_are_factual():
    answer=CORE+' 이 표본은 전체 중 17위입니다.'
    audit=delivery_audit(QUESTION,answer)
    assert audit['issues']==[],'the shape checker must not invent a truth or scope label'
    assert audit['truth_judgment'] is False
    assert audit['factual_span_count']==2
    assert audit['all_factual_spans_require_verification'] is True


def test_instruction_discourages_unrequested_specifics_without_removing_conditions():
    instruction=answer_instruction(QUESTION)
    assert '질문에 답하거나 필요한 조건을 설명하는 데 쓰이지 않는' in instruction
    assert '핵심 답이 맞다는 이유로 다른 속성을 추측하지' in instruction
    assert '수식어·조건·부정·단위를 삭제해 짧게 만들지 마세요' in instruction
    assert '최종 답변의 모든 사실은 이후 NLI 검증 대상' in instruction
    assert CORE not in instruction,'no topic-specific answer is hardcoded'


def test_unverified_extra_detail_does_not_count_as_automatic_verification():
    draft={'status':'unverified','text':CORE+' 이 표본은 전체 중 17위입니다.',
        'origin':'llm_prior_knowledge','included_in_verification':False,'usable_as_evidence':False}
    before=deepcopy(draft)
    delivery=response_delivery('no_claims','근거 부족',[],{'reference_explanation':draft})
    assert delivery['unverified_draft_available']
    assert not delivery['automatic_verification_completed']
    assert not delivery['fact_answer_available']
    assert draft==before


def test_full_graph_preserves_core_and_reviews_unsubstantiated_extra_place(monkeypatch):
    graph=VerificationGraph()
    extra='이 표본은 가상 지역에서 발견되었습니다.'
    answer=CORE+' '+extra
    monkeypatch.setattr(graph.llm,'generate',lambda *args:answer)
    monkeypatch.setattr(graph.llm,'refine',lambda *args:answer)
    monkeypatch.setattr(graph.llm,'decompose',lambda *args:[CORE])
    seen=[]

    def predict(premise,hypothesis):
        seen.append(hypothesis)
        return verdict(hypothesis,'supported' if hypothesis==CORE else 'neutral')

    monkeypatch.setattr(graph.nli,'predict',predict)
    try:
        result=graph.invoke({'thread_id':str(uuid.uuid4()),'question':QUESTION,
            'document_text':CORE,'document_name':'SYNTHETIC ONLY'})
        assert result['status']=='needs_review'
        assert result['answer']==answer
        assert result['answer_coverage']['claim_coverage']['complete']
        assert [v['claim'] for v in result['verdicts']]==[CORE,extra]
        assert any(v['label']!='supported' for v in result['verdicts'] if v['claim']==extra)
        assert CORE in seen
    finally:
        graph.close()
