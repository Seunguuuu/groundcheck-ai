"""Source discovery routing tests: every provider is stubbed, no API use."""
from dataclasses import replace
import pytest
from app.schemas import ExternalEvidence
import app.services.web_retrieval as web


def row(url='https://example.org/new', text='새로운대상은 베타류입니다.'):
    return ExternalEvidence(title='새로운 자료',url=url,text=text,score=.7)


def configure(monkeypatch, specialized=False, sources='wikipedia,nasa,korean_language'):
    monkeypatch.setattr(web,'settings',replace(web.settings,external_sources=sources,
        specialized_reference_enabled=specialized,tavily_enabled=False,tavily_api_key=None))
    monkeypatch.setattr(web,'search_nasa',lambda *a:pytest.fail('Fixed page route called'))
    monkeypatch.setattr(web,'search_korean_language',lambda *a:pytest.fail('Fixed page route called'))


@pytest.mark.parametrize('query',['달 구성 성분','훈민정음 창제 연도','미등록연구시설 개관 시기'])
def test_general_mode_never_routes_known_or_unseen_entities_to_fixed_pages(monkeypatch,query):
    configure(monkeypatch)
    seen=[]
    monkeypatch.setattr(web,'search_wikipedia',lambda q,k:(seen.append(q) or web.WebSearchResult(items=[row()])))
    result=web.search_external_sources(query)
    assert seen==[query]
    assert result.diagnostics['active_providers']==['wikipedia']
    assert result.diagnostics['disabled_specialized_providers']==['korean_language','nasa']
    assert result.diagnostics['retrieval_profile']=='general'


def test_general_web_can_still_discover_official_nasa_page(monkeypatch):
    configure(monkeypatch,sources='nasa,korean_language')
    monkeypatch.setattr(web,'settings',replace(web.settings,tavily_enabled=True,tavily_api_key='test-not-a-real-key'))
    nasa=row('https://science.nasa.gov/example','원문을 그대로 보존한다.')
    seen=[]
    monkeypatch.setattr(web,'search_tavily',lambda q,k:(seen.append(q) or web.WebSearchResult(items=[nasa])))
    result=web.search_external_sources('새로운 대상 속성')
    assert seen==['새로운 대상 속성'] and result.items==[nasa]
    assert result.diagnostics['active_providers']==['tavily']


def test_legacy_routes_require_explicit_opt_in_and_are_logged(monkeypatch):
    configure(monkeypatch,True,sources='nasa')
    called=[]
    monkeypatch.setattr(web,'search_nasa',lambda q,k:(called.append(q) or web.WebSearchResult(items=[row()])))
    result=web.search_external_sources('달 구성 성분')
    assert called==['달 구성 성분']
    assert result.diagnostics['retrieval_profile']=='legacy_specialized'
    assert result.diagnostics['active_providers']==['nasa']


def test_no_general_provider_does_not_silently_fall_back_to_specialized(monkeypatch):
    configure(monkeypatch,sources='nasa,korean_language')
    result=web.search_external_sources('한글 창제 연도')
    assert not result.items and result.error
    assert result.diagnostics['active_providers']==[]


def test_tied_ranking_is_deterministic_not_thread_completion_order(monkeypatch):
    configure(monkeypatch,sources='wikipedia')
    rows=[row('https://example.org/z'),row('https://example.org/a')]
    monkeypatch.setattr(web,'search_wikipedia',lambda *a:web.WebSearchResult(items=rows))
    first=web.search_external_sources('새로운 질문').items
    rows.reverse()
    second=web.search_external_sources('새로운 질문').items
    assert [r.url for r in first]==[r.url for r in second]==sorted(r.url for r in rows)
