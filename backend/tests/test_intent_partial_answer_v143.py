from types import SimpleNamespace

import pytest

from app.graph import VerificationGraph
from app.services.intent_partial_answer import intent_partial_answer
from app.services.search_discovery import intent_identity


Q='유물의 발견 연도와 공개 연도를 각각 알려 주세요.'
DISCOVERY='유물은 2018년에 발견되었다.'
RELEASE='유물은 2019년에 공개되었다.'
REQ_A={'subject':'유물','attribute':'planned_fact','plan_kind':'year','focus_terms':['발견']}
REQ_B={'subject':'유물','attribute':'planned_fact','plan_kind':'year','focus_terms':['공개']}


def example():
    def item(id_,text):
        return {'id':id_,'text':text,'source':id_,'source_url':f'https://example.go.kr/{id_}',
                'source_type':'government','score':.94}
    usable=item('a',DISCOVERY)
    disputed=item('b',RELEASE)
    return {'question':Q,'question_intents':[REQ_A,REQ_B], 'evidence':[],
        'question_retrieval':[
            {'status':'ready','query':'연혁','intent_key':intent_identity(REQ_A),'selected_evidence_ids':['a']},
            {'status':'conflict','query':'연혁','intent_key':intent_identity(REQ_B),'conflicting_evidence':[disputed]}],
        'question_evidence':[usable,disputed]}


def test_one_intent_conflict_keeps_other_original_without_provider():
    state=example()
    graph=object.__new__(VerificationGraph)
    graph.llm=SimpleNamespace()
    graph.nli=SimpleNamespace(predict=lambda *_: {'label':'supported','confidence':.98,
        'probabilities':{'supported':.98,'refuted':.01,'neutral':.01}})
    state.update(graph._generate(state))
    assert state['answer']==DISCOVERY and not state['generation_blocked']
    state.update(graph._decompose(state))
    state.update(graph._retrieve_claim_evidence(state))
    assert state['claims']==[DISCOVERY]
    assert [e['id'] for e in state['claim_evidence'][DISCOVERY]]==['a']
    checked=graph._verify(state)
    assert graph._route_after_verification({**state,**checked})=='human_review'
    assert checked['answer_coverage']['status']=='partial'
    view=checked['answer_coverage']['answer_presentation']['intent_partial_answer']
    assert view['quotes'][0]['quote']==DISCOVERY and view['held_intents'][0]['intent_key']==intent_identity(REQ_B)


@pytest.mark.parametrize('mode',['unbound_conflict','shared_fact','untrusted','non_direct'])
def test_unsafe_partial_is_not_created(mode):
    state=example()
    if mode=='unbound_conflict':state['question_retrieval'][1].pop('intent_key')
    if mode=='shared_fact':state['question_retrieval'][1]['conflicting_evidence'].append(state['question_evidence'][0])
    if mode=='untrusted':state['question_evidence'][0].update(source_type='web',source_url='https://example.org/blog')
    if mode=='non_direct':state['question_evidence'][0]['text']='유물은 2018년에 공개되었다.'
    assert intent_partial_answer(state) is None
