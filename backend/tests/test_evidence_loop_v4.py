"""Deterministic policy tests: no live models, secrets, or paid requests."""
from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace
import uuid

import pytest
import app.graph as graph_module
import app.services.web_retrieval as web
from app.graph import VerificationGraph
from app.schemas import Evidence, ExternalEvidence
from app.services.question_coverage import assess_answer
from app.services.evaluation import summarize
from app.services.verification_policy import comparison_guard


def prediction(label):
    return {"label": label, "confidence": .99,
            "probabilities": {k: .99 if k == label else .005 for k in ("supported", "refuted", "neutral")}}


def test_multiple_windows_same_url_survive_search(monkeypatch):
    monkeypatch.setattr(web, 'settings', replace(web.settings, external_sources='wikipedia'))
    texts = ['달은 지구의 위성이다.', '달은 암석질 천체이다.']
    monkeypatch.setattr(web, 'search_wikipedia', lambda *a: web.WebSearchResult(items=[
        ExternalEvidence(title='달', url='https://example.org/moon', text=t, score=.7) for t in [*texts, texts[0]]]))
    result = web.search_external_sources('달 구성 성분', 2)
    assert {r.text for r in result.items} == set(texts)


def test_encyclopedia_retains_bounded_original_windows():
    texts = ['달은 지구의 자연위성이다.', '달의 바다 지역은 현무암이다.', '달은 암석질 천체로 이루어져 있다.', '달에 관한 다른 문장이다.']
    payload = {'query': {'pages': [{'title': '달', 'fullurl': 'https://example.org/moon', 'extract': '\n\n'.join(texts)}]}}
    items = web.parse_wikipedia_response(payload, '달 구성 성분', 1)
    assert len(items) == 4  # v25: top eight + two introductions, no early top-three loss.
    assert items[0].text == texts[2]
    assert all(item.text in texts for item in items)


@pytest.mark.parametrize('answer,status', [
    ('달은 지각과 맨틀, 핵으로 구성된다.', 'answered'),
    ('달의 지각은 암석으로 구성된다.', 'missing'),
    ('달은 바다 지역이 현무암으로 구성되어 있다.', 'missing'),
])
def test_explicit_whole_definition_vs_partial(answer, status):
    assert assess_answer('달은 무엇으로 구성되나요?', answer)['status'] == status


def test_question_conflict_is_cached_and_never_arbitrated_by_generator(monkeypatch):
    graph = VerificationGraph()
    monkeypatch.setattr(graph_module, 'settings', replace(graph_module.settings, web_validation_enabled=True))
    calls = []
    def search(*a, **kw):
        calls.append(a)
        return SimpleNamespace(items=[ExternalEvidence(title='달', url=f'https://example.org/{i}', text=t, score=.9)
            for i, t in enumerate(['달은 암석으로 구성된다.', '달은 치즈로 구성된다.'])], error=None)
    monkeypatch.setattr(graph_module, 'search_external_sources', search)
    monkeypatch.setattr(graph.nli, 'predict', lambda *a: prediction('refuted'))
    monkeypatch.setattr(graph.llm, 'generate', lambda *a: pytest.fail('Conflict must not reach generation'))
    monkeypatch.setattr(graph.llm, 'decompose', lambda *a: pytest.fail('Known hold does not need paid decomposition'))
    state = {'question': '달은 무엇으로 구성되나요?', 'evidence': []}
    state.update(graph._retrieve_question_evidence(state))
    state.update(graph._retrieve_question_evidence(state))
    assert len(calls) == 1
    assert state['question_evidence'] == []
    assert state['question_retrieval'][0]['status'] == 'conflict'
    assert len(state['question_retrieval'][0]['conflicting_evidence']) == 2
    state.update(graph._generate(state))
    state.update(graph._decompose(state))
    state.update(graph._verify(state))
    assert not state['claims']
    assert '충돌' in state['stop_reason']
    assert state['answer_coverage']['retrieval'][0]['status'] == 'conflict'
    graph.close()


def test_claim_conflict_goes_to_review_without_refining(monkeypatch):
    graph = VerificationGraph()
    claim = '달은 암석으로 구성된다.'
    entries = [Evidence(id=str(i), text=t, source='fixture', score=1).model_dump()
        for i, t in enumerate([claim, '달은 치즈로 구성된다.'])]
    monkeypatch.setattr(graph.nli, 'predict', lambda text, _: prediction('supported' if '암석' in text else 'refuted'))
    state = {'question': '달은 무엇으로 구성되나요?', 'answer': claim, 'claims': [claim], 'claim_evidence': {claim: entries}}
    state.update(graph._verify(state))
    assert state['verdicts'][0]['verification_method'] == 'conflicting_evidence'
    assert state['revision_history'][0]['decision']['action'] == 'human_review'
    assert graph._route_after_verification(state) == 'human_review'
    graph.close()


def test_empty_evidence_does_not_spend_a_refinement(monkeypatch):
    graph = VerificationGraph()
    state = {'question': '달은 무엇으로 구성되나요?', 'answer': '달은 치즈로 구성된다.',
             'claims': ['달은 치즈로 구성된다.'], 'claim_evidence': {}}
    state.update(graph._verify(state))
    assert graph._route_after_verification(state) == 'human_review'
    graph.close()


def test_alternating_answers_stop_cycle(monkeypatch):
    graph = VerificationGraph()
    monkeypatch.setattr(graph.nli, 'predict', lambda *a: prediction('neutral'))
    answer = '달은 암석질 천체이다.'
    item = Evidence(id='a', text=answer, source='fixture', score=1).model_dump()
    state = {'answer': answer, 'claims': [answer], 'claim_evidence': {answer: [item]},
        'iteration': 2, 'revision_history': [{'answer': answer}, {'answer': '다른 답변입니다.'}]}
    state.update(graph._verify(state))
    assert '순환' in state['stop_reason']
    assert graph._route_after_verification(state) == 'human_review'
    graph.close()


def test_search_error_and_exclusions_are_auditable(monkeypatch):
    graph = VerificationGraph()
    monkeypatch.setattr(graph_module, 'settings', replace(graph_module.settings, web_validation_enabled=True))
    monkeypatch.setattr(graph_module, 'search_external_sources', lambda *a, **kw: SimpleNamespace(items=[
        ExternalEvidence(title='검색 요약', url='https://example.org', text='달은 암석이다.', score=1, content_kind='snippet')], error='TimeoutError'))
    result = graph._retrieve_question_evidence({'question': '달은 무엇으로 구성되나요?'})
    audit = result['question_retrieval'][0]
    assert audit['status'] == 'search_error' and audit['selected'] == 0
    assert audit['rejected'][0]['title'] == '검색 요약'
    graph.close()


def test_thirty_cases_are_unrun_and_mirrored_for_ui():
    root = Path(__file__).parents[2]
    source = (root / 'examples/regression-30.json').read_bytes()
    assert source == (root / 'public/evaluation/regression-30.json').read_bytes()
    rows = json.loads(source)
    report = summarize(rows)
    assert report['planned'] == 30
    assert report['error_cases'] == report['control_cases'] == 12
    assert report['insufficient_cases'] == 6
    assert report['executed'] == report['judged'] == 0
    assert report['safe_abstention_rate_judged'] is None


def test_human_metrics_distinguish_injected_errors_and_actual_llm_fixes():
    rows = [
        {'id': 'a', 'kind': 'error', 'result': {'status': 'completed'}, 'human_outcome': 'correct', 'human_initial_outcome': 'correct'},
        {'id': 'b', 'kind': 'error', 'result': {'status': 'completed'}, 'human_outcome': 'correct', 'human_initial_outcome': 'incorrect'},
        {'id': 'c', 'kind': 'control', 'result': {'status': 'completed'}, 'human_outcome': 'incorrect'},
        {'id': 'd', 'kind': 'insufficient', 'result': {'status': 'no_claims'}, 'human_outcome': 'abstained'},
        {'id': 'e', 'kind': 'insufficient', 'result': {'status': 'completed'}, 'human_outcome': 'incorrect'},
        {'id': 'f', 'kind': 'insufficient'},
    ]
    report = summarize(rows)
    assert report['corrected'] == 2 and report['demonstrated_fixes'] == 1
    assert report['safe_abstention_rate_judged'] == .5
    assert report['unsafe_completion_rate_judged'] == .5
    assert report['complete'] is False


def test_invalid_initial_grade_is_rejected():
    with pytest.raises(ValueError, match='initial'):
        summarize([{'id': 'a', 'kind': 'error', 'human_initial_outcome': 'supported'}])


def test_full_mocked_graph_corrects_and_reverifies_without_api(monkeypatch):
    graph = VerificationGraph()
    monkeypatch.setattr(graph_module, 'settings', replace(graph_module.settings, web_validation_enabled=True))
    correct = '달은 암석으로 구성된다.'
    wrong = '달은 치즈로 구성된다.'
    external = ExternalEvidence(title='가짜 네트워크 테스트 원문', url='https://example.org/fixture', text=correct, score=1)
    monkeypatch.setattr(graph_module, 'search_external_sources', lambda *a, **kw: SimpleNamespace(items=[external], error=None))
    monkeypatch.setattr(graph.nli, 'predict', lambda premise, hypothesis: prediction('refuted' if '치즈' in hypothesis else 'supported'))
    monkeypatch.setattr(graph.llm, 'generate', lambda *a: wrong)
    monkeypatch.setattr(graph.llm, 'decompose', lambda answer: [answer])
    def refine(question, answer, verdicts, evidence):
        assert correct in [item.text for item in evidence]
        assert wrong not in [item.text for item in evidence]
        return correct
    monkeypatch.setattr(graph.llm, 'refine', refine)
    result = graph.invoke({'thread_id': str(uuid.uuid4()), 'question': '달은 무엇으로 구성되나요?',
        'document_text': wrong, 'document_name': 'MOCK ONLY'})
    assert result['status'] == 'completed' and result['iteration'] == 1
    assert result['initial_answer'] == wrong and result['answer'] == correct
    assert [step['decision']['action'] for step in result['revision_history']] == ['refine', 'complete']
    assert result['verdicts'][0]['label'] == 'supported'
    assert result['source_verdicts'][0]['label'] == 'refuted'
    assert result['answer_coverage']['retrieval'][0]['status'] == 'ready'
    graph.close()


def test_wikipedia_falls_back_when_exact_page_lacks_direct_attribute(monkeypatch):
    calls = []
    def fetch(url):
        calls.append(url)
        text = '달의 바다 지역은 현무암으로 구성된다.' if len(calls) == 1 else '달은 암석으로 구성된다.'
        return {'query': {'pages': [{'title': '달', 'fullurl': f'https://example.org/{len(calls)}', 'extract': text}]}}
    monkeypatch.setattr(web, '_request_json', fetch)
    result = web.search_wikipedia('달 구성 성분', 2)
    assert len(calls) == 2 and 'gsrsearch=' in calls[1]
    assert any('달은 암석' in item.text for item in result.items)


@pytest.mark.parametrize('passage', [
    '1444년 2월 최만리 등 집현전 내 훈민정음 반포에 반대하는 학자들은 반대상소를 올렸다.',
    '훈민정음 반포 기념식은 2026년에 열렸다.',
    '한글은 창제된 이후 약 450년 동안 많은 시련을 겪었다.',
])
def test_live_discovered_incidental_dates_are_excluded(passage):
    claim = '한글은 1443년에 창제되었다.' if '한글' in passage else '훈민정음은 1446년에 반포되었다.'
    assert comparison_guard(claim, passage)


def test_parenthesized_calendar_year_is_supported():
    text = '훈민-정음은 조선 세종 28년(1446)에 훈민정음 28자를 세상에 반포할 때에 찍어 낸 판각 원본이다.'
    assert comparison_guard('훈민정음은 1446년에 반포되었다.', text) is None


def test_saved_live_conflicts_are_removed_by_policy_replay():
    # Replay uses saved model outputs, NOT fresh inference or API calls. It does
    # not establish live accuracy of the final patch.
    from app.services.verification_policy import aggregate_predictions
    path = Path(__file__).parents[2] / 'test-results/evidence-loop-v4-live-2-2026-10-09.json'
    if not path.exists():
        pytest.skip('Local live log unavailable in CI')
    result = json.loads(path.read_text(encoding='utf-8'))['cases'][0]['result']
    for verdict in result['verdicts']:
        candidates = [(item, Evidence.model_validate(item['evidence'])) for item in verdict['comparison_items']
                      if comparison_guard(verdict['claim'], item['evidence']['text']) is None]
        assert candidates
        _, _, conflict = aggregate_predictions(candidates)
        assert conflict is False
