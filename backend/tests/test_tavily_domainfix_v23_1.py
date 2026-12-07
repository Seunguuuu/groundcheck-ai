"""Offline regressions for the observed 400 request profile; no API calls."""
from dataclasses import replace
from types import SimpleNamespace
import pytest
from app.services.tavily_search import trusted_discovery_domains
from app.services.completion_policy import retrieval_failure_note
from app.services.reference_explanation import attach_reference_explanation
from app.graph import VerificationGraph
from app.services.question_planning import validate_plan
from app.schemas import ExternalEvidence
import app.graph as gm


def test_transport_filter_is_concrete_but_publisher_classification_is_not_weakened():
    domains=trusted_discovery_domains()
    assert 'who.int' in domains and 'wikipedia.org' in domains
    assert not any('*' in d for d in domains)
    assert not set(domains)&{'gov','edu','go.kr','gov.uk','gov.au','ac.kr','ac.uk'}
    assert len(domains)==len(set(domains))
    assert {'nasa.gov','nca.gov.au','law.go.kr'} <= set(domains)


def test_relevant_primary_result_is_reserved_but_irrelevant_one_is_not(monkeypatch):
    from app.services import tavily_search as tavily
    monkeypatch.setattr(tavily,'public_host',lambda _host:True)
    wiki={'url':'https://ko.wikipedia.org/wiki/example','title':'명왕성 왜행성', 'content':'명왕성 왜행성 분류','score':.99}
    official={'url':'https://science.nasa.gov/example','title':'명왕성', 'content':'명왕성 왜행성 분류','score':.35}
    selected,_,details=tavily.select_candidates([wiki,official],'"명왕성" 왜행성 분류',1)
    assert list(selected)==[official['url']]
    assert details[0]['source_type']=='government'
    unrelated={**official,'title':'태양','content':'태양 흑점','score':.99}
    selected,_,_=tavily.select_candidates([wiki,unrelated],'"명왕성" 왜행성 분류',1)
    assert list(selected)==[wiki['url']]


def test_short_complete_government_body_can_enter_but_snippet_and_unrelated_cannot():
    from app.services.tavily_search import parse_bodies
    query='대한민국의 수도는 어디인가요?'
    text='대한민국의 수도는 서울특별시로 공식 지정되어 있다.'
    url='https://www.korea.kr/example'
    def extract(row, target=url):
        return parse_bodies({'results':[{'url':target,**row}]},{target:{'title':'국가 정보','content':text}},query,1)
    assert [item.text for item in extract({'raw_content':text})]==[text]
    assert not extract({'content':text})
    assert not extract({'raw_content':text},'https://example.com/info')
    assert not extract({'raw_content':text.replace('대한민국','오스트리아')})


@pytest.mark.parametrize('code',[400,401,402,403,422,429,432,433])
def test_provider_request_failure_is_not_reported_as_evidence_absence(monkeypatch,code):
    g=VerificationGraph();monkeypatch.setattr(gm,'settings',replace(gm.settings,web_validation_enabled=True))
    q='가상대상은 알파형인가요?'
    intents=validate_plan(q,{'intents':[{'subject':'가상대상','kind':'classification','keywords':['알파형']}]})
    monkeypatch.setattr(gm,'search_external_sources',lambda *a,**kw:SimpleNamespace(items=[],error=None,
        diagnostics={'source_errors':[f'tavily:HTTP {code}']}))
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda *a:pytest.fail('No candidates: do not call a model'))
    try:
        result=g._retrieve_question_evidence({'question':q,'question_intents':intents,'evidence':[]})
        row=result['question_retrieval'][0]
        assert row['status']=='search_error' and row['infrastructure_blocked']
        note=retrieval_failure_note([row]);assert 'API 오류' in note and '거짓이라는 판정은 아닙니다' in note
        final={'question':q,'verdicts':[],'answer_coverage':{'retrieval':[row]}}
        service=SimpleNamespace(reference_explanation=lambda *a:pytest.fail('No extra LLM after API error'))
        assert attach_reference_explanation(final,service) is final
        assert g._route_after_verification({'question':q,'verdicts':[],'question_retrieval':[row]})=='complete'
    finally:g.close()


def test_healthy_direct_source_can_survive_an_unrelated_provider_error(monkeypatch):
    g=VerificationGraph();q='가상대상은 알파형인가요?'
    intents=validate_plan(q,{'intents':[{'subject':'가상대상','kind':'classification','keywords':['알파형']}]})
    monkeypatch.setattr(gm,'settings',replace(gm.settings,web_validation_enabled=True))
    evidence=ExternalEvidence(title='공식 자료',url='https://example.gov/data',text='가상대상은 베타형입니다.',score=.8,source_type='government')
    monkeypatch.setattr(gm,'search_external_sources',lambda *a,**kw:SimpleNamespace(items=[evidence],error=None,
        diagnostics={'source_errors':['tavily:HTTP 400']}))
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda *a:[0])
    try:
        result=g._retrieve_question_evidence({'question':q,'question_intents':intents,'evidence':[]})
        row=result['question_retrieval'][0]
        assert row['status']=='ready' and not row['infrastructure_blocked']
        assert len(result['question_evidence'])==1
    finally:g.close()
