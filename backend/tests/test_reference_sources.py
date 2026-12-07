from dataclasses import replace
from urllib.error import URLError

from app.schemas import ExternalEvidence
from app.services import web_retrieval as web
from app.services.reference_sources import (
    academic_query, contains_subject, parse_europe_pmc, parse_reference_page,
)


def test_reference_page_keeps_original_body_not_navigation():
    html = '<nav><p>The Sun is a planet in this unrelated navigation item.</p></nav><main><p>The Sun is a star at the center of our solar system.</p><script>fake body</script><p>Jupiter is a gas giant far from our planet.</p></main>'
    rows = parse_reference_page(html, '태양은 행성이다.', 'Sun Facts', 'https://science.nasa.gov/sun/facts/', 'NASA Science')
    assert len(rows) == 1
    assert rows[0].text == 'The Sun is a star at the center of our solar system.'
    assert rows[0].content_kind == 'body'
    assert rows[0].requires_language_review
    assert web.select_external_passage('태양은 행성이다.', rows[0]) is None
    selected = web.select_external_passage('태양은 행성이다.', rows[0], allow_cross_language=True)
    assert selected is not None and 'star' in selected.text


def test_korean_creation_does_not_select_proclamation_only():
    html = '<main><p>훈민정음은 세종이 1443년에 창제한 우리나라 글자를 이르는 말이다.</p><p>훈민정음은 1446년에 세종이 세상에 반포한 문자의 명칭이다.</p></main>'
    rows = parse_reference_page(html, '훈민정음은 1443년에 창제되었다.', '사전 설명', 'https://korean.go.kr/', '국립국어원')
    assert len(rows) == 1
    assert '1443' in rows[0].text and '1446' not in rows[0].text


def test_english_aliases_match_whole_words_and_singular():
    assert contains_subject('달은 암석으로 만들어졌다.', 'The Moon has a rocky surface.')
    assert not contains_subject('달은 암석으로 만들어졌다.', 'A honeymoon on a rocky coast.')
    assert not contains_subject('태양은 행성이다.', 'Sunday is a day of the week.')
    assert contains_subject('Antibiotics treat infections.', 'An antibiotic can treat bacterial infections.')


def test_reference_page_rejects_heading_only_and_wrong_subject():
    html = '<main><h1>Moon Facts</h1><p>Jupiter is composed primarily of hydrogen and helium.</p></main>'
    assert parse_reference_page(html, '달은 치즈로 만들어졌다.', 'Moon Facts', 'https://science.nasa.gov/moon/facts/', 'NASA') == []


def test_metadata_and_search_snippets_are_not_nli_evidence():
    for kind in ('metadata', 'snippet'):
        item = ExternalEvidence(title='달', url='https://example.org', text='달은 지구의 자연위성이다.', score=1., content_kind=kind)
        assert web.select_external_passage('달은 지구의 자연위성이다.', item) is None


def test_europe_pmc_requires_real_abstract_med_source_and_not_retracted():
    valid = {'source': 'MED', 'id': '123456', 'title': 'Antibiotic evidence',
             'abstractText': '<p>Antibiotics are used to treat bacterial infections. They have a specific mechanism that targets bacteria rather than human cells.</p>',
             'pubYear': '2025', 'journalInfo': {'journal': {'title': 'Test Journal'}}}
    items = [valid, {**valid, 'id': '1', 'abstractText': ''}, {**valid, 'id': '2', 'source': 'PPR'},
             {**valid, 'id': '3', 'isRetracted': 'Y'}, {**valid, 'id': '4', 'pubTypeList': {'pubType': ['Retracted Publication']}}]
    rows = parse_europe_pmc({'resultList': {'result': items}}, '항생제는 세균을 치료한다.', 5)
    assert len(rows) == 1
    assert rows[0].url == 'https://europepmc.org/article/MED/123456'
    assert rows[0].content_kind == 'abstract' and '<p>' not in rows[0].text
    assert web.select_external_passage('항생제는 세균을 치료한다.', rows[0]) is None
    assert web.select_external_passage('항생제는 세균을 치료한다.', rows[0], allow_cross_language=True) is not None


def test_academic_query_is_limited_and_does_not_invent_translation():
    assert academic_query('항생제는 바이러스를 치료한다.') == 'antibiotics AND virus AND treatment'
    assert academic_query('모르는주제에 대한 문장이다.') == ''
    assert ':' not in academic_query('antibiotics OR SRC:PPR')


def test_nasa_unsupported_subject_never_fetches(monkeypatch):
    monkeypatch.setattr(web, '_cached_public_text', lambda *a: (_ for _ in ()).throw(AssertionError('No fetch expected')))
    assert web.search_nasa('서울은 수도이다.').items == []


def test_nasa_network_failure_is_reported(monkeypatch):
    def failing(*a):
        raise URLError('offline')
    monkeypatch.setattr(web, '_cached_public_text', failing)
    result = web.search_nasa('달은 지구의 자연위성이다.')
    assert not result.items and result.error == 'URLError'


def test_enabled_provider_configuration_and_partial_failure(monkeypatch):
    monkeypatch.setattr(web, 'settings', replace(web.settings, external_sources='nasa,europe_pmc', specialized_reference_enabled=True))
    item = ExternalEvidence(title='Moon Facts', url='https://science.nasa.gov/moon/facts/', text='The Moon is the natural satellite of Earth.', score=.8, publisher='NASA Science')
    monkeypatch.setattr(web, 'search_nasa', lambda *a: web.WebSearchResult(items=[item]))
    monkeypatch.setattr(web, 'search_europe_pmc', lambda *a: web.WebSearchResult(items=[], error='TimeoutError'))
    monkeypatch.setattr(web, 'search_wikipedia', lambda *a: (_ for _ in ()).throw(AssertionError('Disabled provider called')))
    result = web.search_external_sources('달은 지구의 자연위성이다.')
    assert result.items == [item]


def test_empty_provider_configuration_is_safe(monkeypatch):
    monkeypatch.setattr(web, 'settings', replace(web.settings, external_sources=''))
    result = web.search_external_sources('달은 위성이다.')
    assert result.items == [] and result.error


def test_crossref_without_abstract_is_discovery_only():
    rows = web.parse_crossref_response({'message': {'items': [{'title': ['달은 지구의 자연위성이다.'], 'URL': 'https://doi.org/10.1/test'}]}}, '달은 지구의 자연위성이다.', 1)
    assert rows[0].content_kind == 'metadata'
    assert web.select_external_passage('달은 지구의 자연위성이다.', rows[0]) is None


def test_nasa_classification_ignores_incidental_subject_mention():
    html = '<main><p>It is moving towards Mars and will crash into the planet in the future.</p><p>Mars is the fourth planet from the Sun in our solar system.</p></main>'
    rows = parse_reference_page(html, '화성은 행성이다.', 'Mars Facts', 'https://science.nasa.gov/mars/facts/', 'NASA Science')
    assert len(rows) == 1 and rows[0].text.startswith('Mars is')


def test_dictionary_hyphenated_headword_and_creation_predicate():
    html = '<main><p>훈민-정음: 1443년에 세종이 창제한 우리나라 글자를 이르는 말.</p><p>세종이 훈민정음 창제의 취지를 밝힌 서문에 대한 해설이다.</p></main>'
    rows = parse_reference_page(html, '훈민정음은 1443년에 세종이 창제했다.', '설명', 'https://korean.go.kr/', '국립국어원')
    assert len(rows) == 1 and '1443' in rows[0].text
    selected = web.select_external_passage('훈민정음은 1443년에 세종이 창제했다.', rows[0])
    assert selected is not None and '1443' in selected.text


def test_treatment_claim_does_not_use_climate_abstract_sentence():
    item = ExternalEvidence(title='Antibiotic dynamics', url='https://europepmc.org/article/MED/123', text='Climatic variables were critical for bacterial and antibiotic dynamics.', score=.9, source_type='academic', content_kind='abstract')
    assert web.select_external_passage('항생제는 세균 감염을 치료한다.', item) is None


def test_same_language_english_abstract_is_available():
    item = ExternalEvidence(title='Study', url='https://europepmc.org/article/MED/123', text='Antibiotics can treat bacterial infections in susceptible patients.', score=.8, source_type='academic', content_kind='abstract')
    assert web.select_external_passage('Antibiotics treat bacterial infections.', item) is not None


def test_foreign_source_only_is_neutral_and_explained(monkeypatch):
    import app.graph as graph_module
    from app.graph import VerificationGraph
    from app.schemas import Evidence
    graph = VerificationGraph()
    monkeypatch.setattr(graph_module, 'settings', replace(graph_module.settings, web_validation_enabled=True))
    item = ExternalEvidence(title='Sun Facts', url='https://science.nasa.gov/sun/facts/', text='The Sun is a star at the center of our solar system.', score=.9, publisher='NASA Science', requires_language_review=True)
    monkeypatch.setattr(graph_module, 'search_external_sources', lambda *a, **k: web.WebSearchResult(items=[item]))
    monkeypatch.setattr(graph.nli, 'predict', lambda *a: (_ for _ in ()).throw(AssertionError('Cross-language auto NLI must not run')))
    doc = Evidence(id='upload', text='태양은 행성이다.', source='test.txt', score=1.)
    result = graph._validate_sources({'evidence': [doc.model_dump()]})
    verdict = result['source_verdicts'][0]
    assert verdict['label'] == 'neutral' and verdict['search_status'] == 'completed'
    assert '교차 언어' in verdict['explanation']
    assert len(verdict['external_evidence_items']) == 1
    assert result['correction_evidence'] == []
    graph.close()
