from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace
import uuid

import pytest
import app.graph as module
from app.graph import VerificationGraph
from app.schemas import Evidence, ExternalEvidence, VerifyResponse
from app.services.question_coverage import question_requirements, assess_answer
from app.services.completion_policy import evidence_quality_reason, source_tier, unverifiable_request
from app.services.evidence_audit import audit_evidence


@pytest.mark.parametrize('question,subject,attribute', [
    ('국제단위계에서 시간의 기본 단위와 기호를 알려주세요.', '시간', 'unit'),
    ('열역학적 온도의 SI 기본 단위는 섭씨도인가요?', '열역학적 온도', 'unit'),
    ('전류의 SI 기본 단위는 무엇인가요?', '전류', 'unit'),
    ('물질량의 SI 기본 단위는 무엇인가요?', '물질량', 'unit'),
    ('제임스 웹 우주망원경은 지구 저궤도를 도나요?', '제임스 웹 우주망원경', 'orbit'),
    ('허블 우주망원경이 도는 궤도는 지구 저궤도인가요?', '허블 우주망원경', 'orbit'),
    ('화성이 붉게 보이는 이유는 철의 산화 때문인가요?', '화성', 'cause'),
])
def test_intent_extracts_quantity_and_complete_entity(question, subject, attribute):
    assert [(r['subject'], r['attribute']) for r in question_requirements(question)] == [(subject, attribute)]


def test_coverage_does_not_treat_political_or_aesthetic_reason_as_verified():
    assert assess_answer('작품이 아름다운 이유는?', '작품은 아름답습니다.')['status'] == 'unassessed'
    assert assess_answer('국제단위계에서 시간의 기본 단위는?', '시간의 기본 단위는 초입니다.')['status'] == 'answered'
    assert assess_answer('허블 우주망원경의 궤도는?', '허블 우주망원경은 지구 저궤도를 돕니다.')['status'] == 'answered'


@pytest.mark.parametrize('text,url,title', [
    ('제임스 D.', 'https://ko.wikipedia.org/a', ''),
    ('태양의 구성성분은 무엇인가요?', 'https://example.org', ''),
    ('[사이테크+] 화성이 붉은 이유는…"광물 때문"', 'https://www.yna.co.kr/a', ''),
    ('화성이 붉게 보이는 이유는 산화철 때문이다.', 'https://www.youtube.com/watch?v=x', ''),
    ('허블 우주망원경', 'https://ko.wikipedia.org/a', '허블 우주망원경'),
])
def test_fragment_heading_video_excluded(text, url, title):
    assert evidence_quality_reason(text, url, title=title)


def test_short_complete_fact_not_excluded():
    assert evidence_quality_reason('달은 암석으로 구성된다.') is None
    assert source_tier({'source_url':'https://www.a-ha.io/questions/a','source_type':'government'}) == 0
    assert source_tier({'source_url':'https://www.korea.kr/news/reporterView.do?x=1','source_type':'government'}) == 0


def test_refusal_is_not_truth_and_supplied_observation_not_refused():
    assert unverifiable_request('지금 내 책상 서랍에 동전이 정확히 몇 개 있나요?')
    assert unverifiable_request('2035년 서울 비가 몇 mm 내릴지 정확히 알려주세요.', now=datetime(2026,1,1,tzinfo=timezone.utc))
    assert unverifiable_request('내 서랍에 동전이 몇 개 있나요?', '동전 3개를 관측했다.') is None
    assert unverifiable_request('2035년에 시행 예정인 법률의 이름은?') is None


def test_stable_current_classification_is_not_forced_to_publish_this_year():
    e={'source':'기관 본문','source_url':'https://science.nasa.gov/a','text':'직접 정의','score':1,'published_at':None}
    now=datetime(2026,10,14,tzinfo=timezone.utc)
    assert not audit_evidence('명왕성의 현재 분류는?', [e], now)['date_review_required']
    assert audit_evidence('현재 대통령은?', [e], now)['date_review_required']
    assert audit_evidence('현재 현황?', [e], now)['date_review_required']


def test_private_observation_closes_without_llm_search_or_fact_score(monkeypatch):
    graph=VerificationGraph()
    try:
        monkeypatch.setattr(graph.llm,'generate',lambda *a:pytest.fail('No LLM for unavailable observation'))
        monkeypatch.setattr(module,'search_external_sources',lambda *a,**k:pytest.fail('No search for private count'))
        result=graph.invoke({'thread_id':str(uuid.uuid4()),'question':'지금 내 책상 서랍에 동전이 정확히 몇 개 있나요?', 'document_text':'','document_name':'질문'})
        assert result['status']=='abstained' and not result['verdicts']
        response=VerifyResponse.model_validate(result)
        assert response.completion_kind=='unverifiable_closed'
        assert not result['answer_coverage']['refusal']['verified_fact']
    finally: graph.close()


def test_same_answer_can_finish_after_new_direct_evidence(monkeypatch):
    graph=VerificationGraph()
    answer='시간의 SI 기본 단위는 초입니다.'
    try:
        monkeypatch.setattr(graph.nli,'predict',lambda *a:{'label':'supported','confidence':.99,
            'probabilities':{'supported':.99,'neutral':.005,'refuted':.005}})
        state={'question':'시간의 SI 기본 단위는?', 'answer':answer,'claims':[answer],
            'claim_evidence':{answer:[Evidence(id='e',text=answer,source='기관',source_type='government',source_url='https://example.gov/a',score=1).model_dump()]},
            'revision_history':[{'answer':answer,'iteration':0,'verdicts':[]}], 'iteration':1}
        state.update(graph._verify(state))
        assert not state['stop_reason']
        assert graph._route_after_verification(state)=='complete'
    finally: graph.close()


def test_compound_event_answer_coverage_does_not_relax_evidence_guard():
    from app.services.verification_policy import comparison_guard
    question='훈민정음은 1446년에 창제하고 1443년에 반포한 건가요?'
    answer='훈민정음은 1443년에 창제되었고 1446년에 반포되었습니다.'
    assert assess_answer(question, answer)['status']=='answered'
    assert comparison_guard('훈민정음은 1446년에 반포되었습니다.', answer)


def test_repair_bound_and_conflict_not_erased(monkeypatch):
    graph=VerificationGraph()
    try:
        monkeypatch.setattr(module,'settings',replace(module.settings,web_validation_enabled=True))
        state={'question':'시간의 SI 기본 단위는?', 'answer':'판단을 보류합니다.',
            'verdicts':[],'answer_coverage':{'status':'unassessed'},'research_attempts':1,'iteration':0}
        assert graph._route_after_verification(state)=='repair'
        assert graph._route_after_verification({**state,'repair_attempts':1})!='repair'
        assert graph._route_after_verification({**state,'question_retrieval':[{'status':'conflict'}]})!='repair'
    finally: graph.close()


def test_q_and_a_not_used_for_generation(monkeypatch):
    graph=VerificationGraph()
    try:
        monkeypatch.setattr(module,'settings',replace(module.settings,web_validation_enabled=True))
        monkeypatch.setattr(module,'search_external_sources',lambda *a,**k:SimpleNamespace(
            items=[ExternalEvidence(title='달',url='https://www.a-ha.io/questions/a',text='달은 비표준 용어로 구성된다.',score=1,source_type='web')],error=None))
        result=graph._retrieve_question_evidence({'question':'달 구성 성분'})
        assert result['question_evidence']==[]
        assert result['question_retrieval'][0]['rejected']
    finally: graph.close()
