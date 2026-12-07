import json
from types import SimpleNamespace
from dataclasses import replace
import pytest
from app.services.question_planning import validate_plan, planned_focus
from app.services.question_coverage import assess_answer
from app.services.web_retrieval import select_question_passage
from app.services.llm import LLMService
from app.schemas import ExternalEvidence
from app.graph import VerificationGraph
import app.graph as graph_module


def plan(question,subject,kind,keywords):
    return validate_plan(question,{'intents':[{'subject':subject,'kind':kind,'keywords':keywords}]})


def test_plan_is_question_metadata_not_fact_answer():
    q='연구기구는 어느 해에 설립되었나요?'
    p=plan(q,'연구기구','year',['설립'])
    assert p[0]['query']=='연구기구 설립'
    assert planned_focus(p[0],'연구기구는 1987년에 설립되었다.')
    assert not planned_focus(p[0],'연구기구는 1987년 동안 운영한다.')
    assert not planned_focus(p[0],'다른기구는 1987년에 설립되었다.')


@pytest.mark.parametrize('value',[
 {'intents':[{'subject':'질문 밖 단체','kind':'year','keywords':['설립']}]},
 {'intents':[{'subject':'연구기구','kind':'year','keywords':['1987']}]},
 {'intents':[{'subject':'연구기구','kind':'year','keywords':['설립'],'answer':'1987년'}]},
 {'intents':[{'subject':'연구기구','kind':'truth','keywords':['설립']}]},
 {'intents':[], 'answer':'정답'},
])
def test_rejects_invented_subject_values_answers_or_fields(value):
    assert validate_plan('연구기구는 어느 해에 설립되었나요?',value)==[]


def test_unknown_class_and_bare_particle_noun_preserved():
    p=plan('수은은 금속인가요?','수은','classification',['금속'])[0]
    assert planned_focus(p,'수은은 상온에서 액체인 금속이다.')
    assert not planned_focus(p,'수는 자연수와 정수로 분류된다.')
    assert not planned_focus(p,'수은을 사용하는 장비는 금속으로 만든다.')
    assert assess_answer('수은은 금속인가요?','수은은 금속입니다.',[p])['status']=='answered'
    assert assess_answer('수은은 금속인가요?','수은의 분류는 불확실합니다.',[p])['status']=='abstained'


def test_competing_taxon_can_be_retrieved_without_inventing_correct_class():
    q='새로운생물은 어류인가요?'
    p=plan(q,'새로운생물','classification',['어류'])[0]
    assert not planned_focus(p,'새로운생물은 연체동물이다.')
    item=ExternalEvidence(title='자료',url='https://example.org/body',text='새로운생물은 연체동물이다.',score=.5)
    from app.services.semantic_selection import select_passages
    selected,audit=select_passages(q,p,[item],lambda q,r,s:[0])
    assert selected[0].text==item.text
    assert audit['truth_judgment'] is False
    assert select_question_passage(p,item.model_copy(update={'content_kind':'snippet'})) is None


def test_universal_answer_does_not_pass_from_bare_example():
    q='모든 금속은 자석에 붙나요?'
    p=plan(q,'금속','relation',['자석'])
    assert p[0]['universal_question']
    assert assess_answer(q,'금속은 자석에 붙습니다.',p)['status']=='missing'


def test_competing_rock_subclass_with_parenthesized_name():
    p=plan('현무암은 변성암인가요?','현무암','classification',['변성암'])[0]
    assert not planned_focus(p,'현무암(玄武巖, 영어: basalt)은 회색~흑색의 분출 화산암이다.')
    assert not planned_focus(p,'현무암은 흑색이다.')


def test_subjective_question_stays_unassessed_even_if_model_supplies_plan():
    assert plan('작품이 아름다운 이유는?','작품','relation',['이유'])==[]


def test_question_plan_called_with_question_only(monkeypatch):
    service=LLMService(); service._model=object()
    seen=[]
    def invoke(system,message,**kw):
        seen.append(json.loads(message))
        return json.dumps({'intents':[{'subject':'연구기구','kind':'year','keywords':['설립']}]})
    monkeypatch.setattr(service,'_invoke',invoke)
    assert service.plan_question('연구기구는 언제 설립됐나요?')
    assert seen==[{'question':'연구기구는 언제 설립됐나요?'}]


def test_graph_stores_plan_and_reuses_it_without_api_or_answer_leak(monkeypatch):
    graph=VerificationGraph()
    monkeypatch.setattr(graph_module,'settings',replace(graph_module.settings,web_validation_enabled=True))
    q='연구기구는 언제 설립됐나요?'
    calls=[]
    monkeypatch.setattr(graph.llm,'plan_question',lambda question:calls.append(question) or plan(q,'연구기구','year',['설립']))
    monkeypatch.setattr(graph.llm,'select_question_sentences',lambda *a:[0])
    monkeypatch.setattr(graph_module,'search_external_sources',lambda *a,**kw:SimpleNamespace(items=[ExternalEvidence(
        title='연구기구',url='https://example.org',text='연구기구는 1987년에 설립되었다.',score=.5)],error=None))
    state={'question':q,'document_text':'','evidence':[]}
    state.update(graph._retrieve_question_evidence(state))
    assert state['question_evidence']
    state.update(graph._retrieve_question_evidence(state))
    assert calls==[q]
    assert state['question_plan_audit']['status']=='validated'
    graph.close()
