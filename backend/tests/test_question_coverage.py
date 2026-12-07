from dataclasses import replace
from types import SimpleNamespace

import pytest
import app.graph as graph_module
from app.graph import VerificationGraph
from app.schemas import ExternalEvidence, Evidence
from app.services.question_coverage import assess_answer, question_requirements
from app.services.web_retrieval import select_question_passage, parse_wikipedia_response


@pytest.mark.parametrize('answer,status', [
    ('달의 바다 지역은 현무암과 용암대지이다.', 'missing'),
    ('제공된 근거에는 달이 치즈로 만들어졌는지에 대한 정보가 없어 이를 확인할 수 없습니다. 달의 바다 지역은 현무암이다.', 'abstained'),
    ('아니요. 달은 암석으로 이루어진 천체입니다.', 'answered'),
    ('달은 치즈로 만들어졌습니다.', 'answered'),  # Coverage is NOT truth!
    ('달은 암석으로 이루어졌는지 불확실합니다.', 'abstained'),
    ('', 'missing'),
])
def test_whole_composition_coverage(answer, status):
    assert assess_answer('달은 치즈로 만들어졌나요?', answer)['status'] == status


def test_multi_event_missing_second_answer():
    question = '한글의 창제 연도와 훈민정음의 반포 연도를 구분하여 알려주세요.'
    requirements = question_requirements(question)
    assert [(r['subject'], r['attribute']) for r in requirements] == [('한글', 'creation'), ('훈민정음', 'publication')]
    assert assess_answer(question, '한글은 1443년에 창제되었습니다.')['status'] == 'partial'
    assert assess_answer(question, '한글은 1443년에 창제되었습니다. 훈민정음은 1446년에 반포되었습니다.')['status'] == 'answered'
    assert assess_answer(question, '한글은 세종대왕이 창제했습니다. 훈민정음은 반포되었습니다.')['status'] == 'missing'


def test_unknown_intent_is_not_claimed_as_passed():
    assert assess_answer('작품이 아름다운 이유는?', '작품이 아름답습니다.')['status'] == 'unassessed'


def test_elapsed_duration_is_not_creation_year():
    assert assess_answer('한글의 창제 연도를 알려주세요.',
        '한글은 창제된 이후 약 450년 동안 많은 시련을 겪었다.')['status'] == 'missing'


@pytest.mark.parametrize('text,kind,language', [
    ('달의 바다 지역은 현무암으로 구성된다.', 'body', False),
    ('달은 암석으로 구성된다.', 'snippet', False),
    ('달은 암석으로 구성된다.', 'metadata', False),
    ('The Moon is a rocky body in space.', 'body', True),
    ('한 달 동안 암석을 운반했다.', 'body', False),
])
def test_question_passage_rejects_wrong_scope_or_kind(text, kind, language):
    req = question_requirements('달은 치즈로 만들어졌나요?')[0]
    item = ExternalEvidence(title='달', url='https://example.org', text=text, score=1,
        content_kind=kind, requires_language_review=language)
    assert select_question_passage(req, item) is None


def test_partial_question_may_use_partial_evidence():
    req = question_requirements('달의 바다 지역은 무엇으로 구성되나요?')[0]
    item = ExternalEvidence(title='달', url='https://example.org', text='달의 바다 지역은 현무암으로 구성된다.', score=1)
    assert select_question_passage(req, item) is not None


def test_wikipedia_prefers_whole_composition_and_preserves_original():
    whole = '달은 암석질 천체로 구성되어 있다.'
    payload = {'query': {'pages': [{'title': '달', 'fullurl': 'https://example.org',
        'extract': '달의 바다 지역은 현무암과 용암, 암석과 금속, 광물로 구성되었다.\n\n' + whole}]}}
    item = parse_wikipedia_response(payload, '달 구성 성분', 1)[0]
    assert item.text == whole
    assert select_question_passage(question_requirements('달 구성 성분')[0], item).text == whole


def test_all_supported_but_unanswered_does_not_auto_complete(monkeypatch):
    graph = VerificationGraph()
    monkeypatch.setattr(graph.nli, 'predict', lambda *a: {'label': 'supported', 'confidence': .99,
        'probabilities': {'supported': .99, 'refuted': .005, 'neutral': .005}})
    claim = '달의 바다 지역은 현무암이다.'
    state = {'question': '달은 치즈로 만들어졌나요?', 'answer': claim, 'claims': [claim],
        'claim_evidence': {claim: [Evidence(id='a', text=claim, source='test', score=1).model_dump()]}}
    state.update(graph._verify(state))
    assert state['verdicts'][0]['label'] == 'supported'
    assert state['answer_coverage']['status'] == 'missing'
    assert graph._route_after_verification(state) == 'human_review'
    assert state['revision_history'][0]['answer_coverage'] == state['answer_coverage']
    state['question_evidence'] = [Evidence(id='b', text='달은 암석으로 구성된다.', source='external', score=1).model_dump()]
    assert graph._route_after_verification(state) == 'refine'
    state['iteration'] = 2
    assert graph._route_after_verification(state) == 'human_review'
    graph.close()


def test_question_search_is_bounded_cached_and_prompt_grounded(monkeypatch):
    graph = VerificationGraph()
    monkeypatch.setattr(graph_module, 'settings', replace(graph_module.settings, web_validation_enabled=True))
    calls = []
    def search(query, **kwargs):
        calls.append(query)
        return SimpleNamespace(items=[ExternalEvidence(title='달', url='https://example.org/moon',
            text='달은 암석으로 이루어져 있다.', score=1)], error=None)
    monkeypatch.setattr(graph_module, 'search_external_sources', search)
    state = {'question': '달은 치즈로 만들어졌나요?', 'evidence': []}
    state.update(graph._retrieve_question_evidence(state))
    state.update(graph._retrieve_question_evidence(state))
    assert calls == ['달 구성 성분']
    assert len(state['question_evidence']) == 1
    seen = []
    monkeypatch.setattr(graph.llm, 'generate', lambda q, e: seen.extend(e) or '달은 암석으로 이루어져 있다.')
    graph._generate(state)
    assert seen[0].source.endswith('(https://example.org/moon)')
    graph.close()
