"""Synthetic/metamorphic tests: no expected factual answers from the 100 set."""
import pytest
from dataclasses import replace
from types import SimpleNamespace
from app.services.verification_policy import comparison_guard
from app.services.completion_policy import evidence_quality_reason
from app.services.passage_quality import content_runs
from app.services.llm import LLMService
from app.schemas import Evidence, ExternalEvidence


@pytest.mark.parametrize('claim,event',[
    ('연구자는 2001년에 연구 결과를 발표했다.','1990년에 태어났다'),
    ('단체는 2001년에 출범했다.','2020년에 해체되었다'),
    ('국가는 2001년에 기구에 가입했다.','1990년에 정부를 수립했다'),
    ('탐사선은 2001년에 착륙했다.','1990년에 발사되었다'),
    ('조약은 2001년에 발효되었다.','1990년에 서명되었다'),
    ('시설은 2001년에 개관했다.','1990년에 복원되었다'),
])
def test_different_event_cannot_be_a_counterexample(claim,event):
    assert comparison_guard(claim,f'대상은 {event}.') is not None


@pytest.mark.parametrize('verb',['발표','가입','출범','착륙','발사','발효','개관','출생'])
def test_same_event_different_year_is_not_filtered_to_manufacture_support(verb):
    assert comparison_guard(f'가상대상은 2001년에 {verb}했다.',f'가상대상은 2002년에 {verb}했다.') is None


def test_foundation_and_inauguration_can_be_compared():
    assert comparison_guard('가상단체는 2001년에 출범했다.','가상단체는 2001년에 설립되었다.') is None


def test_long_single_event_sentence_keeps_its_date():
    sentence='연구자는 2001년에 '+('가상 입자의 거동과 에너지 변화를 관측하고 '*5)+'연구 결과를 발표했다.'
    assert comparison_guard('연구자는 2001년에 연구 결과를 발표했다.',sentence) is None
    assert comparison_guard('연구자는 2001년에 연구 결과를 발표했다.',
        '연구자는 1990년에 태어났으며 이후 연구 결과를 발표했다.') is not None


def test_question_actor_is_copied_when_planner_subject_is_relation_object():
    from app.services.question_planning import validate_plan,retrieval_query
    q='가상 연구자는 입자의 관계를 발표한 해가 언제인가요?'
    r=validate_plan(q,{'intents':[{'subject':'입자의 관계','kind':'year','keywords':['발표']}]})[0]
    assert '가상 연구자' in retrieval_query(r,True)
    q='표본국은 1986년에 XYZ에 가입했나요?'
    r=validate_plan(q,{'intents':[{'subject':'XYZ','kind':'year','keywords':['가입']}]})[0]
    assert '표본국' in retrieval_query(r) and '1986' not in retrieval_query(r)


def test_categories_and_headerless_table_not_proof():
    assert evidence_quality_reason('원본 주소 ""\n분류:\n2001년 설립된 단체')
    assert evidence_quality_reason('| 국가 | 1990년 | 2001년 | 2002년 |')
    assert evidence_quality_reason('| 국가 | 가입일 |\n| --- | --- |\n| 표본국 | 2001년 |') is None
    assert evidence_quality_reason('| 표 조각 |\n가상단체는 2001년에 설립되었다.') is None
    text='가상단체는 2001년에 설립되었다.\n원본 주소 ""\n분류:\n2001년 설립된 단체'
    assert content_runs(text)==['가상단체는 2001년에 설립되었다.']


@pytest.mark.parametrize('raw',['["대상은 2099년에 설립됐다."]','[123]','["대상은 설립되지 않았다."]'])
def test_decomposition_cannot_invent_dates_or_negation(monkeypatch,raw):
    llm=LLMService();llm._model=object()
    monkeypatch.setattr(llm,'_invoke',lambda *a,**kw:raw)
    answer='대상은 2001년에 설립되었다.'
    assert llm.decompose(answer)==[answer]


def test_supplemental_search_cannot_bypass_same_semantic_gate(monkeypatch):
    import app.graph as module
    from app.graph import VerificationGraph
    graph=VerificationGraph()
    monkeypatch.setattr(module,'settings',replace(module.settings,web_validation_enabled=True))
    claim='가상대상은 2001년에 발표했다.'
    bad=ExternalEvidence(title='자료',url='https://example.gov/a',text='가상대상은 1990년에 태어났다.',score=.9)
    monkeypatch.setattr(module,'search_external_sources',lambda *a,**kw:SimpleNamespace(items=[bad],diagnostics={'source_errors':[]},error=None))
    # Simulate an overly permissive legacy lexical selector. The common semantic
    # stage and comparison guard must still prevent this result entering NLI.
    monkeypatch.setattr(module,'select_external_passage',lambda *a,**kw:bad)
    monkeypatch.setattr(graph.llm,'select_question_sentences',lambda *a:[])
    state={'question':'가상대상이 발표한 해는?','claims':[claim],
        'question_intents':[{'attribute':'planned_fact'}]}
    found=graph._retrieve_claim_evidence(state)
    assert found['claim_evidence'][claim]==[]
    assert found['claim_retrieval'][0]['search_diagnostics']=={'source_errors':[]}
    graph.close()


def test_genuine_counterevidence_is_retained_before_nli(monkeypatch):
    import app.graph as module
    from app.graph import VerificationGraph
    graph=VerificationGraph()
    monkeypatch.setattr(module,'settings',replace(module.settings,web_validation_enabled=True))
    claim='가상대상은 2001년에 발표했다.'
    counter=ExternalEvidence(title='자료',url='https://example.gov/a',text='가상대상은 2002년에 발표했다.',score=.9)
    monkeypatch.setattr(module,'search_external_sources',lambda *a,**kw:SimpleNamespace(items=[counter],diagnostics={},error=None))
    monkeypatch.setattr(module,'select_external_passage',lambda *a,**kw:counter)
    monkeypatch.setattr(graph.llm,'select_question_sentences',lambda q,r,s:list(range(len(s))))
    found=graph._retrieve_claim_evidence({'question':'가상대상의 발표 연도는?',
        'claims':[claim],'question_intents':[{'attribute':'planned_fact'}]})
    assert any(e['text']==counter.text for e in found['claim_evidence'][claim])
    graph.close()
