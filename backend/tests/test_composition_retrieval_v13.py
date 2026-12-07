import pytest
from app.schemas import ExternalEvidence
from app.services.supplemental_research import english_composition_passage, plan_research


def item(text):
    return ExternalEvidence(title='Sun Facts', url='https://science.nasa.gov/sun/facts/',
        text=text, score=.2, source_type='government', publisher='NASA Science', content_kind='body')


def test_original_whole_composition_preserves_language_hold():
    source = item('The Sun is a huge ball of hydrogen and helium held together by its own gravity.')
    passage = english_composition_passage({'subject':'태양','attribute':'composition'}, source)
    assert passage.text == source.text and passage.url == source.url
    assert passage.requires_language_review is True


@pytest.mark.parametrize('text', [
    'The core of the Sun is a ball of iron.',
    'The Sun might be a ball of hydrogen.',
    'Is the Sun a ball of cheese?',
    'The Sun is not a ball of rock.',
    'The Sun composition structure hydrogen helium',
])
def test_incidental_uncertain_heading_not_whole_composition(text):
    assert english_composition_passage({'subject':'태양','attribute':'composition'}, item(text)) is None


def test_followup_query_does_not_assume_rock_composition():
    queries = plan_research('태양은 무엇으로 구성되어 있나요?', {'status':'abstained'}, set())
    assert queries and all('암석' not in q['query'] and '광물' not in q['query'] for q in queries)


def test_nasa_composition_direct_definition_survives_top_k(monkeypatch):
    from app.services import web_retrieval as web
    monkeypatch.setattr(web, '_cached_public_text', lambda *args: '<main><p>The Sun core has iron, minerals, basalt and rock.</p><p>The Sun is a huge ball of hydrogen and helium held together by its own gravity.</p></main>')
    result = web.search_nasa('태양 구성 성분', top_k=1)
    assert len(result.items) == 1 and 'huge ball' in result.items[0].text
