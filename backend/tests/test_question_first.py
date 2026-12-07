"""Question-only API and graph regression tests. All model/search calls mocked."""
from dataclasses import replace
from types import SimpleNamespace
import uuid

import pytest
from fastapi.testclient import TestClient
import app.main as api
import app.graph as graph_module
from app.graph import VerificationGraph
from app.schemas import ExternalEvidence


def prediction(*args):
    return {'label': 'supported', 'confidence': .99,
            'probabilities': {'supported': .99, 'refuted': .005, 'neutral': .005}}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(api.repository, 'initialize', lambda: None)
    monkeypatch.setattr(api.repository, 'enabled', False)
    with TestClient(api.app) as client:
        yield client


def test_question_only_api_accepts_missing_document(client, monkeypatch):
    def invoke(state):
        assert state['document_text'] == ''
        assert state['document_name'] == '질문 기반 외부 근거 검증'
        return {**state, 'status': 'no_claims', 'answer': '근거 부족', 'verdicts': []}
    monkeypatch.setattr(api.verification_graph, 'invoke', invoke)
    result = client.post('/verify', json={'question': '달 구성 성분'})
    assert result.status_code == 200
    assert result.json()['source_verdicts'] == []


def test_blank_question_rejected(client):
    assert client.post('/verify', json={'question': '   '}).status_code == 422
    assert client.post('/verify', json={}).status_code == 422


def test_unknown_optional_document_still_rejected(client):
    assert client.post('/verify', json={'question': '달 구성 성분', 'document_id': str(uuid.uuid4())}).status_code == 404


def test_question_only_full_graph_uses_external_not_invented_document(monkeypatch):
    graph = VerificationGraph()
    monkeypatch.setattr(graph_module, 'settings', replace(graph_module.settings, web_validation_enabled=True))
    correct = '한글은 1443년에 창제되었다.'
    monkeypatch.setattr(graph_module, 'search_external_sources', lambda *a, **k: SimpleNamespace(
        items=[ExternalEvidence(title='테스트 원문', url='https://example.org/fixture', text=correct, score=1)], error=None))
    monkeypatch.setattr(graph.nli, 'predict', prediction)
    def generate(question, evidence):
        assert evidence and all('https://example.org/fixture' in item.source for item in evidence)
        return correct
    monkeypatch.setattr(graph.llm, 'generate', generate)
    monkeypatch.setattr(graph.llm, 'decompose', lambda answer: [answer])
    result = graph.invoke({'thread_id': str(uuid.uuid4()), 'question': '한글 창제 연도',
        'document_text': '', 'document_name': '질문 기반 외부 근거 검증'})
    assert result['status'] == 'completed'
    assert result['answer'] == correct
    assert result['source_verdicts'] == []
    assert result['question_evidence']
    graph.close()


def test_question_only_without_external_evidence_abstains(monkeypatch):
    graph = VerificationGraph()
    monkeypatch.setattr(graph_module, 'settings', replace(graph_module.settings, web_validation_enabled=True))
    monkeypatch.setattr(graph_module, 'search_external_sources', lambda *a, **k: SimpleNamespace(items=[], error=None))
    result = graph.invoke({'thread_id': str(uuid.uuid4()), 'question': '달은 무엇으로 구성되나요?',
        'document_text': '', 'document_name': '질문 기반 외부 근거 검증'})
    assert result['status'] == 'no_claims'
    assert '답변을 생성하지' in result['answer']
    assert result['answer_coverage']['status'] == 'abstained'
    graph.close()


def test_general_question_search_is_audited_but_not_auto_completed(monkeypatch):
    graph = VerificationGraph()
    monkeypatch.setattr(graph_module, 'settings', replace(graph_module.settings, web_validation_enabled=True))
    answer = '광합성은 빛 에너지를 이용하는 과정이다.'
    calls = []
    def search(query, **kwargs):
        calls.append(query)
        return SimpleNamespace(items=[ExternalEvidence(title='테스트', url='https://example.org/fixture', text=answer, score=1)], error=None)
    monkeypatch.setattr(graph_module, 'search_external_sources', search)
    monkeypatch.setattr(graph.nli, 'predict', prediction)
    monkeypatch.setattr(graph.llm, 'generate', lambda *a: answer)
    monkeypatch.setattr(graph.llm, 'decompose', lambda text: [text])
    result = graph.invoke({'thread_id': str(uuid.uuid4()), 'question': '광합성은 무엇인가요?',
        'document_text': '', 'document_name': '질문 기반 외부 근거 검증'})
    assert calls[0] == '광합성은 무엇인가요?'
    assert result['question_evidence']
    assert result['answer_coverage']['status'] == 'unassessed'
    assert result['status'] == 'needs_review'
    graph.close()
