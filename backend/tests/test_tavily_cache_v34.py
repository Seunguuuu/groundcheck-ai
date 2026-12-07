"""Cache/circuit/concurrency regressions. All provider and DNS calls are mocked."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier, Event, Lock
from urllib.error import HTTPError

import pytest

import app.services.tavily_search as module
from app.schemas import ExternalEvidence


@pytest.fixture(autouse=True)
def configured(monkeypatch):
    monkeypatch.setattr(module, 'settings', replace(module.settings,
        tavily_enabled=True, tavily_api_key='offline-fixture-key',
        tavily_search_depth='basic', tavily_max_pages=3))
    module.reset_provider_state()
    monkeypatch.setattr(module, '_post', lambda *a, **k: pytest.fail('No paid requests'))
    monkeypatch.setattr(module.socket, 'getaddrinfo', lambda *a, **k: pytest.fail('No DNS requests'))
    yield
    module.reset_provider_state()


def body_result(query='synthetic body'):
    return module.TavilyResult(items=[ExternalEvidence(title='synthetic source',
        url='https://example.gov/data', text=f'{query} is a synthetic original body paragraph.',
        score=.8, source_type='government', content_kind='body')],
        diagnostics={'provider':'tavily', 'search_requests':1, 'extract_requests':1,
                     'reported_credits':1.5, 'selected_sources':[{'url':'https://example.gov/data'}]})


def mocked_network(monkeypatch):
    calls=[]
    def network(query, top_k, excluded, depth, page_limit):
        calls.append((query, top_k, excluded, depth, page_limit))
        return body_result(query)
    monkeypatch.setattr(module, '_search_network', network)
    return calls


@pytest.mark.parametrize('code',[401,402,403,429,432,433])
def test_success_cache_precedes_provider_circuit(monkeypatch,code):
    calls=mocked_network(monkeypatch)
    original=module.search_tavily('cached synthetic question')
    module._record_failure(code)
    cached=module.search_tavily('cached synthetic question')
    missing=module.search_tavily('uncached synthetic question')
    assert len(calls)==1
    assert cached.items==original.items and cached.error is None
    assert cached.diagnostics['cache_hit'] is True
    assert cached.diagnostics['search_requests']==cached.diagnostics['extract_requests']==0
    assert cached.diagnostics['reported_credits']==0
    assert cached.diagnostics['original_usage']=={'search_requests':1,'extract_requests':1,'reported_credits':1.5}
    assert cached.diagnostics['fetched_at']==original.diagnostics['fetched_at']
    assert cached.diagnostics['cache_expires_at']==original.diagnostics['cache_expires_at']
    assert missing.error==f'HTTP {code}' and missing.diagnostics['circuit_open']
    assert module.provider_status()['http_status']==code  # hit is not a recovery probe
    assert 'offline-fixture-key' not in str(cached)


def test_ttl_is_since_fetch_not_clock_hour(monkeypatch):
    clock=[100.]
    wall=[3599.]
    monkeypatch.setattr(module.time,'monotonic',lambda:clock[0])
    monkeypatch.setattr(module.time,'time',lambda:wall[0])
    calls=mocked_network(monkeypatch)
    original=module.search_tavily('synthetic')
    clock[0]+=2;wall[0]+=2
    cached=module.search_tavily('synthetic')
    assert len(calls)==1 and cached.diagnostics['cache_age_seconds']==2
    assert cached.diagnostics['fetched_at']==original.diagnostics['fetched_at']
    clock[0]+=module.SEARCH_CACHE_TTL_SECONDS-2
    module._record_failure(402)
    stale=module.search_tavily('synthetic')
    assert not stale.items and stale.error=='HTTP 402' and len(calls)==1


def test_expired_cache_fetches_again_only_when_provider_allowed(monkeypatch):
    clock=[100.]
    monkeypatch.setattr(module.time,'monotonic',lambda:clock[0])
    calls=mocked_network(monkeypatch)
    module.search_tavily('synthetic')
    clock[0]+=module.SEARCH_CACHE_TTL_SECONDS+1
    result=module.search_tavily('synthetic')
    assert len(calls)==2 and result.items and not result.diagnostics['cache_hit']


@pytest.mark.parametrize('setting,value',[('tavily_enabled',False),('tavily_api_key',None)])
def test_disabled_or_missing_key_does_not_serve_cache(monkeypatch,setting,value):
    calls=mocked_network(monkeypatch)
    module.search_tavily('synthetic')
    monkeypatch.setattr(module,'settings',replace(module.settings,**{setting:value}))
    result=module.search_tavily('synthetic')
    assert result.diagnostics['status']=='not_configured' and not result.items
    assert len(calls)==1


def test_key_includes_depth_pages_topk_exclusions_and_account(monkeypatch):
    calls=mocked_network(monkeypatch)
    module.search_tavily('synthetic',2)
    module.search_tavily('synthetic',3)
    module.search_tavily('synthetic',2,exclude_domains=('example.com',))
    monkeypatch.setattr(module,'settings',replace(module.settings,tavily_search_depth='advanced'))
    module.search_tavily('synthetic',2)
    monkeypatch.setattr(module,'settings',replace(module.settings,tavily_max_pages=1))
    module.search_tavily('synthetic',2)
    monkeypatch.setattr(module,'settings',replace(module.settings,tavily_api_key='another-offline-key'))
    module.search_tavily('synthetic',2)
    assert len(calls)==6
    assert calls[2][2]==('example.com',) and calls[3][3]=='advanced' and calls[4][4]==1


def test_exclusion_normalization_and_trimmed_query_reuse_same_key(monkeypatch):
    calls=mocked_network(monkeypatch)
    module.search_tavily(' synthetic ',exclude_domains=('b.example.com','a.example.com','a.example.com','invalid'))
    hit=module.search_tavily('synthetic',exclude_domains=('a.example.com','b.example.com'))
    assert len(calls)==1 and hit.diagnostics['cache_hit']


@pytest.mark.parametrize('case',['empty','error','snippet','blank'])
def test_empty_failure_and_nonbody_results_are_not_success_cached(monkeypatch,case):
    calls=[]
    def network(*args):
        calls.append(args)
        if case=='empty':return module.TavilyResult(diagnostics={'search_requests':1})
        if case=='error':
            raise module._SearchFailure(module.TavilyResult(error='HTTP 500',diagnostics={'search_requests':1}))
        result=body_result()
        if case=='snippet':result.items[0].content_kind='snippet'
        else:result.items[0].text=' '
        return result
    monkeypatch.setattr(module,'_search_network',network)
    module.search_tavily('synthetic');module.search_tavily('synthetic')
    assert len(calls)==2 and not module._success_cache


def test_caller_mutations_cannot_corrupt_cached_evidence_or_diagnostics(monkeypatch):
    mocked_network(monkeypatch)
    original=module.search_tavily('synthetic')
    original.items[0].text='caller changed body'
    original.diagnostics['selected_sources'][0]['url']='changed'
    hit=module.search_tavily('synthetic')
    assert hit.items[0].text!='caller changed body'
    assert hit.diagnostics['selected_sources'][0]['url']=='https://example.gov/data'
    hit.items.clear();hit.diagnostics['original_usage']['reported_credits']=999
    again=module.search_tavily('synthetic')
    assert again.items and again.diagnostics['original_usage']['reported_credits']==1.5


def test_lru_and_byte_bounds(monkeypatch):
    monkeypatch.setattr(module,'SEARCH_CACHE_MAX_ENTRIES',2)
    calls=mocked_network(monkeypatch)
    for q in ('one','two','one','three','one','two'):module.search_tavily(q)
    assert [c[0] for c in calls]==['one','two','three','two']
    assert len(module._success_cache)==2
    module._search_cached.cache_clear()
    monkeypatch.setattr(module,'SEARCH_CACHE_MAX_BYTES',1)
    module.search_tavily('huge');module.search_tavily('huge')
    assert not module._success_cache and len(calls)==6


def test_same_key_concurrent_callers_share_one_request(monkeypatch):
    workers=6
    start=Barrier(workers)
    entered=Event();release=Event();counter_lock=Lock()
    calls=[]
    def network(*args):
        with counter_lock:calls.append(args)
        entered.set()
        assert release.wait(5)
        return body_result()
    monkeypatch.setattr(module,'_search_network',network)
    def search():
        start.wait(timeout=5)
        return module.search_tavily('same synthetic')
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures=[pool.submit(search) for _ in range(workers)]
        assert entered.wait(5)
        release.set()
        results=[f.result(timeout=5) for f in futures]
    assert len(calls)==1 and all(r.items for r in results)
    assert sum(r.diagnostics['search_requests'] for r in results)==1
    assert sum(r.diagnostics['extract_requests'] for r in results)==1
    assert sum(r.diagnostics['reported_credits'] for r in results)==1.5
    assert not module._search_flights


def test_cache_clear_does_not_reinsert_old_inflight_result(monkeypatch):
    entered=Event();release=Event()
    def network(*a):
        entered.set();assert release.wait(5);return body_result()
    monkeypatch.setattr(module,'_search_network',network)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(module.search_tavily,'synthetic')
        assert entered.wait(5)
        module._search_cached.cache_clear()
        release.set()
        assert future.result(timeout=5).items
    assert not module._success_cache and not module._search_flights


def test_real_transport_failure_is_not_cached(monkeypatch):
    calls=[]
    def post(*args):
        calls.append(args)
        raise HTTPError('https://api.tavily.com/search',500,'private provider text',{},None)
    monkeypatch.setattr(module,'_post',post)
    first=module.search_tavily('synthetic');second=module.search_tavily('synthetic')
    assert first.error==second.error=='HTTP 500' and len(calls)==2
    assert not module._success_cache and 'private provider text' not in str(first)
