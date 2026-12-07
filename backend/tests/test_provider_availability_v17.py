from dataclasses import replace
from urllib.error import HTTPError
import pytest
import app.services.tavily_search as module


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setattr(module,'settings',replace(module.settings,tavily_api_key='not-a-real-key',tavily_enabled=True))
    module.reset_provider_state()
    yield
    module.reset_provider_state()


def test_quota_failure_blocks_other_queries_without_billing_requests(monkeypatch):
    calls=[]
    def fail(*a):calls.append(a);raise HTTPError('https://api.tavily.com/search',432,'private-body',{},None)
    monkeypatch.setattr(module,'_post',fail)
    first=module.search_tavily('first')
    second=module.search_tavily('different')
    assert len(calls)==1
    assert first.error==second.error=='HTTP 432'
    assert second.diagnostics['circuit_open']
    assert second.diagnostics['search_requests']==0
    assert module.provider_status()['availability']=='quota_exhausted'
    assert 'private-body' not in str(second)


def test_transient_failure_is_not_cached_for_an_hour(monkeypatch):
    calls=[]
    def fail(*a):calls.append(a);raise HTTPError('https://api.tavily.com/search',500,'private',{},None)
    monkeypatch.setattr(module,'_post',fail)
    module.search_tavily('same')
    module.search_tavily('same')
    assert len(calls)==2


def test_circuit_expires_without_sleep_and_does_not_claim_quota_restored(monkeypatch):
    clock=[1000.]
    monkeypatch.setattr(module.time,'monotonic',lambda:clock[0])
    module._record_failure(432)
    assert module.provider_status()['availability']=='quota_exhausted'
    clock[0]+=901
    assert module.provider_status()['availability']=='not_probed'


def test_health_does_not_contact_paid_provider(monkeypatch):
    import app.main as main
    monkeypatch.setattr(module,'_post',lambda *a:(_ for _ in ()).throw(AssertionError('no paid call')))
    assert main.health()['web_search']['last_observed_status']['availability']=='not_probed'
