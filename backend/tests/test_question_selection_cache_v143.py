from dataclasses import replace
from types import SimpleNamespace

import pytest

import app.graph as module
import app.services.official_facts as official
from app.schemas import ExternalEvidence
from app.services.question_planning import retrieval_query, validate_plan
from app.services.search_discovery import intent_identity
from app.services.web_retrieval import WebSearchResult


QUESTION = '가온교육관의 창건과 중건 연혁을 알려 주세요.'


def document(keyword, year, kind='government'):
    return ExternalEvidence(title=f'{keyword} 원문', url=f'https://example.org/{keyword}/{year}',
                            text=f'가온교육관은 {year}년에 {keyword}되었다.', score=.9,
                            source_type=kind)


@pytest.fixture
def retrieval(monkeypatch):
    rows = validate_plan(QUESTION, {'intents': [
        {'subject': '가온교육관', 'kind': 'year', 'keywords': [event],
         'search_keywords': [event], 'condition_keywords': []}
        for event in ('창건', '중건')
    ]})
    assert len(rows) == 2
    rows = [{**r, 'discovery_terms': ['연혁']} for r in rows]
    assert retrieval_query(rows[0]) == retrieval_query(rows[1])
    assert intent_identity(rows[0]) != intent_identity(rows[1])
    sources = [document('창건', 1991), document('중건', 2004)]
    searches = []
    selections = []

    def search(query, **options):
        searches.append((query, options))
        return WebSearchResult(sources)

    def select(_question, requirement, candidates, *_args, **_kwargs):
        keyword = requirement['focus_terms'][0]
        selections.append(keyword)
        return [p for p in candidates if keyword in p.title], {'status': 'selected'}

    monkeypatch.setattr(module, 'settings', replace(module.settings, web_validation_enabled=True))
    monkeypatch.setattr(module, 'lookup_planet_catalog', lambda *_: (None, None))
    monkeypatch.setattr(official, 'official_article', lambda *_: None)
    monkeypatch.setattr(module, 'recover_after_initial_search', lambda *_: None)
    monkeypatch.setattr(module, 'search_external_sources', search)
    monkeypatch.setattr(module, 'select_passages', select)
    graph = object.__new__(module.VerificationGraph)
    graph.llm = SimpleNamespace(select_question_sentences=None)
    return graph, rows, sources, searches, selections


def test_one_provider_query_is_reused_but_verification_evidence_keeps_intent(retrieval):
    graph, intents, sources, searches, selections = retrieval
    result = graph._retrieve_question_evidence({'question': QUESTION, 'question_intents': intents})

    assert selections == ['창건', '중건'] and len(searches) == 1
    audits = result['question_retrieval']
    assert [a['intent_key'] for a in audits] == [intent_identity(i) for i in intents]
    by_id = {e['id']: e['text'] for e in result['question_evidence']}
    assert [[by_id[i] for i in a['selected_evidence_ids']] for a in audits] == [
        [s.text] for s in sources]
    assert audits[1]['search_diagnostics']['reused_provider_input']
    assert not any(a.get('reused_question_selection') for a in audits)


def test_repair_reselects_for_the_right_role_and_transport(retrieval, monkeypatch):
    graph, intents, sources, searches, selections = retrieval
    # Force a reused rendered query (a discovery override can choose the same
    # text across phases). It never licenses reuse of the initial selection.
    monkeypatch.setattr(module, 'retrieval_query', lambda req, _repair=False: retrieval_query(req))
    state = {'question': QUESTION, 'question_intents': [intents[0]]}
    initial = graph._retrieve_question_evidence(state)
    assert initial['question_retrieval'][0]['query_role'] == 'initial-copied-intent'

    repair = graph._retrieve_question_evidence({**state, **initial, 'repair_attempts': 1})
    assert repair['question_retrieval'][0]['query_role'] == 'repair-discovery'
    assert repair['question_retrieval'][0]['search_diagnostics']['reused_provider_input']
    assert selections == ['창건', '창건'] and len(searches) == 1

    lead = document('창건', 1991, kind='web')
    new = document('창건', 1992)
    other_calls = []
    monkeypatch.setattr(module, 'stable_public_question', lambda *_: True)
    monkeypatch.setattr(module, 'search_other_publishers', lambda query, leads, **options:
                        other_calls.append((query, [p.url for p in leads])) or WebSearchResult([new]))
    transport_changed = graph._retrieve_question_evidence({
        **state, **repair, 'repair_attempts': 1,
        'web_lead_candidates': [{'intent_key': intent_identity(intents[0]), 'item': lead.model_dump()}],
    })
    assert len(other_calls) == 1 and len(searches) == 1
    assert [e['text'] for e in transport_changed['question_evidence']] == [new.text]
    assert transport_changed['question_retrieval'][0]['query_role'] == 'repair-discovery'
