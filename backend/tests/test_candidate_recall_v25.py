"""Offline regressions. No answer dictionaries, API calls, or changed NLI gates."""
from app.services.question_planning import validate_plan, audited_plan, copied_span
from app.services.semantic_selection import diverse_page_windows
from app.services.retrieval import requested_value_bonus


def test_spacing_is_original_span_not_invented_synonym():
    q = '주사위의 마주 보는 면의 합은 얼마인가요?'
    p = validate_plan(q, {'intents': [{'subject': '주사위', 'kind': 'quantity',
        'keywords': ['마주보는', '합']}]})
    assert p[0]['focus_terms'] == ['마주 보는', '합']
    assert copied_span(q, '마주 보는 쪽') == '마주 보는 쪽'
    assert not validate_plan(q, {'intents': [{'subject': '주사위', 'kind': 'quantity',
        'keywords': ['정답7']}]})


def test_actor_does_not_duplicate_subject_with_false_proposed_context():
    q = '땅콩 열매는 나뭇가지에서 자라나요?'
    p = validate_plan(q, {'intents': [{'subject': '땅콩', 'kind': 'relation',
        'keywords': ['열매'], 'search_keywords': ['열매'], 'condition_keywords': []}]})
    assert p[0]['discovery_terms'] == ['열매']


def test_numeric_entity_is_not_numeric_proposed_answer():
    q = '16진수 A의 값은 10인가요?'
    p = validate_plan(q, {'intents': [{'subject': '16진수', 'kind': 'quantity',
        'keywords': ['16진수', '값'], 'search_keywords': ['16진수', '값'], 'condition_keywords': []}]})
    assert p
    assert '10' not in p[0]['query']


def test_audit_distinguishes_intentional_empty_from_invalid_copy():
    assert audited_plan('질문', {'intents': []}).audit['reason'] == 'planner_returned_empty'
    assert audited_plan('질문', {'intents': [{'answer': '정답'}]}).audit['status'] == 'invalid_metadata'
    a = audited_plan('질문', {'intents': []})
    b = audited_plan('질문', {'broken': []})
    assert a.audit != b.audit  # No shared mutable last-plan state.


def test_nested_windows_deferred_not_deleted_or_joined():
    parent = '가' * 100
    child = '가' * 95
    other = '별도의 속성에 대한 원문 설명입니다.'
    rows = [('page', parent), ('page', child), ('page', other)]
    ranks = {parent: 3, child: 2, other: 1}
    result, deferred = diverse_page_windows(rows, ranks.get)
    assert [text for _, text in result] == [parent, other, child]
    assert set(result) == set(rows)
    assert deferred == 1


def test_access_date_not_factual_year_bonus_but_real_event_preserved():
    assert requested_value_bonus('기관 설립 연도', '2025년 3월 2일 확인함.') == 0
    assert requested_value_bonus('기관 설립 연도', '기관은 1987년에 설립되었다.') > 0
    assert requested_value_bonus('기관 설립 연도', '기관은 1991년에 설립되었다.') > 0


def test_both_adapters_keep_more_than_three_but_bounded_original_passages(monkeypatch):
    from app.services import web_retrieval as wiki, tavily_search as tavily
    monkeypatch.setattr(tavily.socket, 'getaddrinfo', lambda *a, **k:
        [(2, 1, 6, '', ('93.184.216.34', 443))])
    paragraphs = [f'연구기구의 속성{i}에 대한 독립적인 원문 설명이며 충분한 길이의 본문 문장이다.' for i in range(15)]
    body = '\n\n'.join(paragraphs)
    url = 'https://www.nasa.gov/original'
    a = wiki.parse_wikipedia_response({'query': {'pages': [
        {'title': '연구기구', 'fullurl': url, 'extract': body}]}}, '연구기구 속성', 1)
    b = tavily.parse_bodies({'results': [{'url': url, 'raw_content': body}]},
        {url: {'title': '연구기구'}}, '연구기구 속성', 1)
    for items in (a, b):
        assert 3 < len(items) <= 10
        assert all(item.text in body for item in items)
        assert all(item.content_kind == 'body' for item in items)


def test_invalid_planner_metadata_is_audited_without_provider_payload(monkeypatch):
    from app.services.llm import LLMService
    service = LLMService()
    service._model = object()
    monkeypatch.setattr(service, '_invoke', lambda *a, **k: '{not-json SECRET_PAYLOAD')
    result = service.plan_question('물체의 길이는 얼마인가요?')
    assert result and result.audit['recovered']  # v26: copied-question fallback, no extra call.
    assert result.audit['original_reason'] == 'invalid_json'
    assert 'SECRET' not in str(result.audit)
