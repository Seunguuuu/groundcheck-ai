import json
from dataclasses import replace
from types import SimpleNamespace

import pytest
from app.schemas import ExternalEvidence
from app.services.question_planning import validate_plan, retrieval_query
from app.services.passage_quality import content_runs
from app.services.semantic_selection import select_passages, InvalidSelectionOutput
from app.services.completion_policy import source_tier, source_rejection_reason, retrieval_failure_note
from app.services.llm import LLMService
from app.services import tavily_search


def plan(q, subject, kind, keywords):
    return validate_plan(q, {'intents':[{'subject':subject,'kind':kind,'keywords':keywords}]})[0]


@pytest.mark.parametrize('org', ['IMF','OECD','UNESCO','WTO','ABCD'])
def test_relation_object_is_question_local_and_survives_repair(org):
    q=f'대한민국은 {org}에 1986년에 가입했나요?'
    r=plan(q,'대한민국','year',['가입'])
    for repair in (False,True):
        query=retrieval_query(r,repair)
        assert org in query and '가입' in query and '1986' not in query
    assert retrieval_query(r,True).endswith('공식 원문')


def test_encoding_conditions_are_not_proposed_answer_values():
    q='각 채널이 12비트인 QRS 색상은 최대 몇 가지인가요?'
    r=plan(q,'QRS','quantity',['색상'])
    assert '12비트' in retrieval_query(r,True)
    assert validate_plan('기구는 1986년에 설립됐나요?',{'intents':[
        {'subject':'기구','kind':'year','keywords':['1986']}]})==[]


def test_korean_event_and_relation_terms_survive_repair():
    q='가상 연구자가 은하 거리와 후퇴 속도의 관계를 발표한 해는?'
    r=plan(q,'가상 연구자','year',['은하 거리','후퇴 속도','발표'])
    assert all(t in retrieval_query(r,True) for t in r['focus_terms'])


def test_boilerplate_removal_never_joins_noncontiguous_claims():
    text='가상대상은 연구 대상입니다.\nPDF로 다운로드\n가상대상은 1987년에 발견되었습니다.'
    runs=content_runs(text)
    assert len(runs)==2 and all(r in text for r in runs)
    q='가상대상의 발견 연도는?'; r=plan(q,'가상대상','year',['발견'])
    captured=[]
    selected,audit=select_passages(q,r,[ExternalEvidence(title='본문',url='https://example.org',text=text,score=.5)],
        lambda q,r,s:captured.extend(s) or [0])
    assert selected and all(s in text and 'PDF로 다운로드' not in s for s in captured)
    assert '1987' in captured[0]
    assert content_runs('1987 연구기구 설립')==['1987 연구기구 설립']


@pytest.mark.parametrize('text', ['목차\n1 개요\n2 역사\nPDF로 다운로드',
    '위키데이터 속성 P123을 사용하는 문서\n검색'])
def test_navigation_only_never_reaches_selector(text):
    q='가상대상은 무엇인가요?';r=plan(q,'가상대상','relation',[])
    selected,audit=select_passages(q,r,[ExternalEvidence(title='본문',url='https://example.org',text=text,score=.5)],
        lambda *a:pytest.fail('navigation reached model'), require_literal_subject=False)
    assert not selected and audit['status']=='no_candidates'


@pytest.mark.parametrize('raw', ['not json','{"selected_ids":[true]}','{"selected_ids":[99]}','{"wrong":[]}'])
def test_invalid_model_output_is_not_a_genuine_empty_selection(monkeypatch,raw):
    service=LLMService();service._model=object()
    monkeypatch.setattr(service,'_invoke',lambda *a,**kw:raw)
    with pytest.raises(InvalidSelectionOutput):
        service.select_question_sentences('질문',{},['원문 문장입니다.'])


def test_valid_empty_selection_is_still_allowed(monkeypatch):
    service=LLMService();service._model=object()
    monkeypatch.setattr(service,'_invoke',lambda *a,**kw:'{"selected_ids":[]}')
    assert service.select_question_sentences('질문',{},['원문 문장입니다.'])==[]


def test_provider_error_is_safe_and_distinct_from_insufficiency():
    class ProviderError(Exception): code=429
    def fail(*a): raise ProviderError('secret-key-must-not-be-logged')
    q='가상대상은 무엇인가요?';r=plan(q,'가상대상','relation',[])
    _,audit=select_passages(q,r,[ExternalEvidence(title='본문',url='https://example.org',text='가상대상은 연구 대상입니다.',score=.5)],fail)
    assert audit['status']=='failed' and audit['http_status']==429 and audit['retryable']
    assert 'secret-key' not in json.dumps(audit)
    assert '근거가 없다는 판정은 아닙니다' in retrieval_failure_note([{'semantic_relevance':audit}])


def test_unknown_publisher_is_not_auto_promoted():
    item={'source_url':'https://unregistered.example.org/article','source_type':'web'}
    assert source_tier(item)==0
    assert '거짓이라는 뜻은 아님' in source_rejection_reason(item)
    assert 'Q&A' in source_rejection_reason({'url':'https://www.quora.com/topic'})


def test_discovery_reserves_a_trusted_slot_without_trusting_unknowns(monkeypatch):
    monkeypatch.setattr(tavily_search,'public_host',lambda host:True)
    rows=[{'url':'https://unknown.example.org/a','title':'표본 연구','content':'표본 연구','score':.99},
        {'url':'https://another.example.org/a','title':'표본 연구','content':'표본 연구','score':.98},
        {'url':'https://www.who.int/a','title':'표본 연구','content':'표본 연구','score':.3}]
    selected,_,details=tavily_search.select_candidates(rows,'표본 연구',2)
    assert 'https://www.who.int/a' in selected
    assert {d['source_type'] for d in details}=={'government','web'}


def test_graph_selection_failure_has_specific_status_and_visible_answer(monkeypatch):
    import app.graph as module
    from app.graph import VerificationGraph
    graph=VerificationGraph()
    monkeypatch.setattr(module,'settings',replace(module.settings,web_validation_enabled=True))
    q='연구기구는 어느 해 설립됐나요?';r=plan(q,'연구기구','year',['설립'])
    monkeypatch.setattr(graph.llm,'plan_question',lambda q:[r])
    monkeypatch.setattr(module,'search_external_sources',lambda *a,**kw:SimpleNamespace(
        items=[ExternalEvidence(title='본문',url='https://example.gov',text='연구기구는 1987년에 설립되었다.',score=.8)],error=None))
    def fail(*a): raise InvalidSelectionOutput()
    monkeypatch.setattr(graph.llm,'select_question_sentences',fail)
    state={'question':q,'document_text':'','evidence':[]}
    state.update(graph._retrieve_question_evidence(state))
    assert state['question_retrieval'][0]['status']=='selection_error'
    assert '처리에 실패' in graph._generate(state)['answer']
    graph.close()


def test_planning_provider_error_prevents_search_and_followup_calls(monkeypatch):
    import app.graph as module
    from app.graph import VerificationGraph
    from app.services.reference_explanation import attach_reference_explanation
    graph=VerificationGraph()
    monkeypatch.setattr(module,'settings',replace(module.settings,web_validation_enabled=True))
    class ClientError(Exception): code=402
    def fail(q): raise ClientError('private provider message')
    monkeypatch.setattr(graph.llm,'plan_question',fail)
    monkeypatch.setattr(module,'search_external_sources',lambda *a,**kw:pytest.fail('paid search after failure'))
    state={'question':'연구기구는 언제 설립됐나요?','document_text':'','evidence':[]}
    state.update(graph._retrieve_question_evidence(state))
    row=state['question_retrieval'][0]
    assert row['status']=='planning_error' and row['processing_error']['http_status']==402
    assert 'private' not in json.dumps(row)
    state.update(graph._generate(state))
    assert '질문 분석 API' in state['answer'] and state['generation_blocked']
    assert graph._route_after_verification({**state,'verdicts':[]})=='complete'
    monkeypatch.setattr(graph.llm,'reference_explanation',lambda *a:pytest.fail('extra paid explanation'))
    result={'question':state['question'],'answer_coverage':{'retrieval':[row]}}
    assert attach_reference_explanation(result,graph.llm)==result
    graph.close()
