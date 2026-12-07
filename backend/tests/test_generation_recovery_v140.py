from types import SimpleNamespace

import pytest

from app.graph import VerificationGraph
from app.services.answer_extraction import recover_generation
from app.services.answer_presentation import answer_presentation
from app.services.question_planning import validate_plan
from app.services.structured_answer import INVALID


Q='경복궁은 언제 창건되었나요?'
QUOTE='경복궁은 1395년에 창건되었습니다.'
SRC={'id':'original','source':'가상 출처 입력','source_url':'https://example.go.kr/source',
     'source_type':'government','text':QUOTE,'score':.9}


@pytest.mark.parametrize('draft',['',INVALID,'확인할 수 없습니다.'])
def test_empty_generation_uses_adopted_quote_and_local_comparison_only(draft):
    def unexpected(*_):pytest.fail('fallback must skip remote decomposition and retrieval')
    graph=object.__new__(VerificationGraph)
    graph.llm=SimpleNamespace(generate=lambda *_:draft,decompose=unexpected)
    graph.nli=SimpleNamespace(predict=lambda *_: {'label':'supported','confidence':.98,
        'probabilities':{'supported':.98,'refuted':.01,'neutral':.01}})
    intents=validate_plan(Q,{'intents':[{'subject':'경복궁','kind':'relation',
        'keywords':['창건'],'search_keywords':['창건'],'condition_keywords':[]}]})
    state={'question':Q,'question_intents':intents,
           'question_evidence':[SRC],'evidence':[]}
    update=graph._generate(state)
    state.update(update)
    assert state['answer']==QUOTE and state['answer_recovery']['requires_review']
    state.update(graph._decompose(state))
    assert state['claims']==[QUOTE]
    state.update(graph._retrieve_claim_evidence(state))
    assert state['claim_evidence']=={QUOTE:[SRC]}
    checked=graph._verify(state)
    assert checked['answer_coverage']['status']=='partial'
    assert graph._route_after_verification({**state,**checked})=='human_review'
    view=answer_presentation(QUOTE,[],{'answer_recovery':state['answer_recovery']})
    assert view['recovered_quote']['source_url']==SRC['source_url'] and not view['supported']


def test_transient_generation_failure_keeps_the_same_quote():
    def fail():raise TimeoutError('sensitive details')
    state={'question':Q,'question_intents':[{'subject':'경복궁','plan_kind':'event'}],'question_evidence':[SRC]}
    text,update=recover_generation(state,fail)
    assert text==QUOTE and update['answer_recovery']['trigger']=='provider_error'
    assert 'sensitive' not in str(update)


@pytest.mark.parametrize('evidence',[
    [], [{**SRC,'text':'다른 궁궐은 1721년에 완공되었습니다.'}],
    [{**SRC,'source_type':'web','source_url':'https://example.org/blog'}],
    [{**SRC,'text':'경복궁은 회원가입 후 메뉴 바로가기에서 확인할 수 있습니다.'}],
])
def test_fallback_never_counts_a_notice_or_ineligible_passage_as_an_answer(evidence):
    state={'question':Q,'question_intents':[{'subject':'경복궁','plan_kind':'event'}],'question_evidence':evidence}
    assert recover_generation(state,lambda:'')==('',{})
