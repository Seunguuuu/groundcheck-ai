"""Regression guards for live v4.1 failures. No provider requests."""
import json
from pathlib import Path

import pytest
from dataclasses import replace
import app.graph as graph_module

from app.graph import VerificationGraph
from app.schemas import Evidence
from app.services.verification_policy import comparison_guard


@pytest.mark.parametrize('claim,passage', [
    ('달은 치즈로 만들어지지 않았다.', '달의 바다 지역은 현무암으로 이루어져 있다.'),
    ('달은 암석질 천체이다.', '이 지역은 현무암과 용암대지이기 때문에 검은색을 띤다.'),
    ('달은 치즈로 만들어지지 않았다.', '달은 암석으로 구성된다.'),
    ('달의 지각은 암석으로 구성된다.', '달의 핵은 금속으로 구성된다.'),
])
def test_noncomparable_composition_abstains(claim, passage):
    assert comparison_guard(claim, passage)


@pytest.mark.parametrize('claim,passage', [
    ('달은 치즈로 만들어졌다.', '달은 암석으로 구성된다.'),
    ('달은 치즈로 만들어지지 않았다.', '달은 치즈로 만들어졌다.'),
    ('달은 암석질 천체이다.', '달은 지각과 맨틀, 핵으로 구성된다.'),
    ('달의 바다는 현무암으로 이루어져 있다.', '달의 바다는 현무암으로 이루어져 있다.'),
])
def test_direct_composition_comparisons_still_allowed(claim, passage):
    assert comparison_guard(claim, passage) is None


def test_neutral_answer_is_preserved_without_refinement(monkeypatch):
    graph = VerificationGraph()
    claim = '달은 암석질 천체이다.'
    evidence = Evidence(id='a', text=claim, source='fixture', score=1).model_dump()
    monkeypatch.setattr(graph.nli, 'predict', lambda *a: {
        'label': 'neutral', 'confidence': .99,
        'probabilities': {'supported': .005, 'refuted': .005, 'neutral': .99}})
    state = {'question': '달은 무엇으로 구성되나요?', 'answer': claim,
             'claims': [claim], 'claim_evidence': {claim: [evidence]}}
    state.update(graph._verify(state))
    assert graph._route_after_verification(state) == 'human_review'
    assert state['answer'] == claim
    graph.close()


def test_missing_direct_search_stops_even_if_a_claim_is_refuted(monkeypatch):
    graph = VerificationGraph()
    claim = '달은 치즈로 만들어졌다.'
    item = Evidence(id='a', text='달은 암석으로 구성된다.', source='fixture', score=1).model_dump()
    monkeypatch.setattr(graph.nli, 'predict', lambda *a: {
        'label': 'refuted', 'confidence': .99,
        'probabilities': {'supported': .005, 'refuted': .99, 'neutral': .005}})
    state = {'question': '달은 무엇으로 구성되나요?', 'answer': claim, 'claims': [claim],
             'claim_evidence': {claim: [item]},
             'question_retrieval': [{'status': 'insufficient', 'selected': 0}]}
    state.update(graph._verify(state))
    assert graph._route_after_verification(state) == 'human_review'
    assert '직접 근거' in state['stop_reason']
    assert state['revision_history'][0]['decision']['action'] == 'human_review'
    graph.close()


def test_saved_live_false_refutation_is_blocked():
    path = Path(__file__).parents[2] / 'test-results/evidence-loop-v41-live-4-2026-10-09.json'
    if not path.exists():
        pytest.skip('Local live log unavailable in CI')
    rows = json.loads(path.read_text(encoding='utf-8'))['cases']
    result = next(r['result'] for r in rows if r['id'] == 'moon-rock-control')
    verdict = result['revision_history'][1]['verdicts'][0]
    assert verdict['label'] == 'refuted'
    assert comparison_guard(verdict['claim'], verdict['evidence']['text'])


@pytest.mark.parametrize('labels', [[], ['neutral'], ['refuted'], ['supported', 'neutral']])
def test_unverified_document_never_enters_generation_prompt(monkeypatch, labels):
    graph = VerificationGraph()
    monkeypatch.setattr(graph_module, 'settings', replace(graph_module.settings, web_validation_enabled=True))
    item = Evidence(id='unsafe', text='달은 치즈로 만들어졌다.', source='upload', score=1).model_dump()
    def generate(question, evidence):
        assert evidence == []
        return '충분한 근거를 찾지 못해 답변을 생성하지 않았습니다.'
    monkeypatch.setattr(graph.llm, 'generate', generate)
    result = graph._generate({'question': '달은 무엇으로 구성되나요?', 'evidence': [item],
        'source_verdicts': [{'evidence_id': 'unsafe', 'claim': item['text'], 'label': label, 'confidence': .99} for label in labels]})
    assert '답변을 생성하지' in result['answer']
    graph.close()


def test_verified_document_can_enter_generation_prompt(monkeypatch):
    graph = VerificationGraph()
    monkeypatch.setattr(graph_module, 'settings', replace(graph_module.settings, web_validation_enabled=True))
    item = Evidence(id='safe', text='한글은 1443년에 창제되었다.', source='upload', score=1).model_dump()
    def generate(question, evidence):
        assert [e.id for e in evidence] == ['safe']
        return item['text']
    monkeypatch.setattr(graph.llm, 'generate', generate)
    result = graph._generate({'question': '한글 창제 연도', 'evidence': [item],
        'source_verdicts': [{'evidence_id': 'safe', 'claim': item['text'], 'label': 'supported', 'confidence': .99}]})
    assert result['answer'] == item['text']
    graph.close()


def test_partially_checked_paragraph_never_enters_generation_prompt(monkeypatch):
    graph = VerificationGraph()
    monkeypatch.setattr(graph_module, 'settings', replace(graph_module.settings, web_validation_enabled=True))
    first = '한글은 1443년에 창제되었다.'
    item = Evidence(id='partial', text=first + ' 달은 치즈로 만들어졌다.', source='upload', score=1).model_dump()
    def generate(question, evidence):
        assert evidence == []
        return '근거 부족'
    monkeypatch.setattr(graph.llm, 'generate', generate)
    graph._generate({'question': '문서 검증', 'evidence': [item],
        'source_verdicts': [{'evidence_id': 'partial', 'claim': first, 'label': 'supported', 'confidence': .99}]})
    graph.close()
