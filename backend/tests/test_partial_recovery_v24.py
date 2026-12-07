"""Offline regressions: no provider calls, gold lookup or threshold relaxation."""
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from urllib.error import HTTPError
from dataclasses import replace
import pytest
from app.services.wiki_transport import WikipediaTransport
from app.services.search_availability import availability,reconcile_retained,overlapping_same_source
from app.services.relation_audit import audit_relations
from app.services.question_planning import validate_plan,retrieval_query
from app.services.semantic_selection import assess_classification_coverage
from app.services.question_coverage import assess_answer
from app.services.completion_policy import evidence_quality_reason
from app.services.passage_quality import content_runs
from app.schemas import ExternalEvidence
from app.services import web_retrieval as web


class Clock:
    def __init__(self):self.now=0.;self.waits=[]
    def time(self):return self.now
    def sleep(self,n):self.waits.append(n);self.now+=n


def test_transport_spacing_cache_and_copy():
    clock=Clock();calls=[]
    t=WikipediaTransport(interval=1,clock=clock.time,sleep=clock.sleep)
    def load():calls.append(1);return {'value':[]}
    first,_=t.get('a',load);first['value'].append('changed')
    second,meta=t.get('a',load)
    assert second=={'value':[]} and meta['cache_hit'] and len(calls)==1
    t.get('b',load);assert clock.waits==[1]


def test_simultaneous_identical_requests_are_coalesced():
    calls=[];t=WikipediaTransport(interval=0)
    def loader():calls.append(1);return {'ok':True}
    with ThreadPoolExecutor(4) as pool:
        values=list(pool.map(lambda _:t.get('same',loader),range(8)))
    assert len(calls)==1 and all(v[0]=={'ok':True} for v in values)


def test_long_retry_after_cooldown_does_not_block_or_repeat():
    clock=Clock();t=WikipediaTransport(clock=clock.time,sleep=clock.sleep);calls=[]
    t.get('cached',lambda:{'ok':1})
    def fail():calls.append(1);raise HTTPError('u',429,'fixture',{'Retry-After':'90'},None)
    with pytest.raises(HTTPError):t.get('failure',fail)
    with pytest.raises(HTTPError):t.get('other',fail)
    assert len(calls)==1 and sum(clock.waits)<=1
    assert t.get('cached',fail)[0]=={'ok':1}


def test_short_retry_is_bounded_and_http_date_supported():
    clock=Clock();t=WikipediaTransport(interval=0,clock=clock.time,sleep=clock.sleep,wall=lambda:0)
    calls=[]
    def load():
        calls.append(1)
        if len(calls)==1:raise HTTPError('u',429,'fixture',{'Retry-After':'2'},None)
        return {'ok':1}
    assert t.get('a',load)[0]=={'ok':1} and len(calls)==2
    assert clock.waits==[2]
    assert t.retry_seconds('Thu, 01 Jan 1970 00:00:03 GMT')==3
    assert t.retry_seconds('NaN')==2


def test_wiki_partial_success_is_not_discarded(monkeypatch):
    calls=[]
    monkeypatch.setattr(web,'wikipedia_search_query',lambda q:'합성대상')
    def load(url):
        calls.append(url)
        if len(calls)>1:raise HTTPError(url,429,'fixture',{'Retry-After':'60'},None)
        return {'query':{'pages':[{'title':'합성대상','fullurl':'https://example.org/test','extract':'합성대상은 테스트용 자료입니다.'}]}}
    monkeypatch.setattr(web,'_request_json',load)
    result=web.search_wikipedia('합성대상 분류',1)
    assert result.items and result.error=='HTTP 429'
    assert result.diagnostics['status']=='partial_success'
    assert [r['status'] for r in result.diagnostics['stages']]==['success','failed']


def test_optional_wiki_failure_does_not_block_tavily_body_even_if_not_selected():
    item=ExternalEvidence(title='자료',url='https://example.gov/data',text='직접 속성은 아직 없는 본문입니다.',score=.2)
    s=SimpleNamespace(items=[item],error=None,diagnostics={'active_providers':['wikipedia','tavily'],
        'source_errors':['wikipedia:HTTP 429']})
    audit=availability(s,[])
    assert audit['status']=='partial_success' and not audit['blocking']


@pytest.mark.parametrize('code',[400,401,402,403,422,429,432,433])
def test_primary_api_failure_still_fail_closed_without_evidence(code):
    s=SimpleNamespace(items=[],error=None,diagnostics={'source_errors':[f'tavily:HTTP {code}']})
    assert availability(s,[])['blocking']


def test_all_providers_failed_is_not_evidence_absence():
    s=SimpleNamespace(items=[],error='failed',diagnostics={'active_providers':['a','b'],
        'source_errors':['a:TimeoutError','b:HTTP 429']})
    assert availability(s,[])['status']=='unavailable'


def test_retained_status_requires_same_requirement_and_accepted_ids():
    rows=[{'query':'합성대상 속성 공식 원문','status':'search_error','selected':0,'infrastructure_blocked':True}]
    previous=[{'query':'합성대상 속성','selected_evidence_ids':['ok'],'comparison_uncertain':True}]
    result=reconcile_retained(rows,previous,[{'id':'ok'}])[0]
    assert result['status']=='ready' and not result['infrastructure_blocked'] and result['comparison_uncertain']
    different=[{'query':'다른 속성','status':'search_error','selected':0,'infrastructure_blocked':True}]
    assert reconcile_retained(different,previous,[{'id':'ok'}])[0]['infrastructure_blocked']
    conflict=[{'query':'합성대상 속성','status':'conflict','selected':0}]
    assert reconcile_retained(conflict,previous,[{'id':'ok'}])[0]['status']=='conflict'


def test_distinct_vehicle_dates_are_not_mixed_but_same_vehicle_conflict_remains():
    source='가람 1호는 2001년에 발사됐다. 가람 2호는 2002년에 발사됐다.'
    assert not audit_relations(source,'가람 1호는 2001년에 발사됐다.')['requires_review']
    assert audit_relations('가람 1호는 2002년에 발사됐다.','가람 1호는 2001년에 발사됐다.')['requires_review']


def test_count_attributes_not_mixed_and_real_mismatch_still_held():
    assert not audit_relations('합성도형의 면은 4개입니다.','합성도형의 모서리의 수는 6개입니다.')['requires_review']
    assert audit_relations('합성도형의 면은 4개입니다.','합성도형의 면은 6개입니다.')['requires_review']
    from app.services.relation_audit import quantities
    assert quantities('[모서리](https://example.org/edge)의 수는 6개입니다.')[0]['attribute']=='모서리'


def test_source_overlap_is_not_a_new_support_vote():
    a={'source_url':'https://example.org/a','text':'합성대상은 일정한 속성을 설명하기 위한 테스트 자료입니다.'}
    b={**a,'text':a['text']+' 추가 정보는 다른 속성을 설명합니다.'}
    assert overlapping_same_source(a,b)
    assert not overlapping_same_source(a,{**b,'source_url':'https://example.org/b'})


@pytest.mark.parametrize('text',['=== 배경 ===','![사진](https://example.org/a.png)',
    '* [1 발생](#발생)','![태극기](../flag.png)이 누리집은 대한민국 공식 전자정부 누리집입니다.'])
def test_structural_nonbody_is_not_a_candidate(text):
    assert evidence_quality_reason(text)
    assert content_runs(text)==[]


def test_heading_removal_preserves_exact_original_body():
    body='합성대상은 맥락과 수식어를 보존해야 하는 실제 본문입니다.'
    assert content_runs('=== 배경 ===\n'+body)==[body]
    assert evidence_quality_reason(body) is None


def test_requested_property_survives_discovery_but_proposed_value_does_not():
    q='합성대상은 다른 물질의 연소를 돕는 연료인가요?'
    r=validate_plan(q,{'intents':[{'subject':'합성대상','kind':'classification','keywords':['연소','연료'],
        'search_keywords':['연소'],'condition_keywords':[]}]})[0]
    assert '연소' in retrieval_query(r) and '연료' not in retrieval_query(r)
    q='합성주소 길이는 64비트인가요?'
    r=validate_plan(q,{'intents':[{'subject':'합성주소','kind':'quantity','keywords':['길이','64비트'],
        'search_keywords':['길이'],'condition_keywords':[]}]})[0]
    assert '64' not in retrieval_query(r)


def test_invented_search_terms_are_rejected():
    assert not validate_plan('합성대상의 크기는 얼마인가요?',{'intents':[{'subject':'합성대상','kind':'quantity',
        'keywords':['크기'],'search_keywords':['없는단어'],'condition_keywords':[]}]})


def test_universal_coverage_not_overwritten_by_lexical_keyword_test():
    q='합성대상은 항상 파란색인가요?'
    r=validate_plan(q,{'intents':[{'subject':'합성대상','kind':'classification','keywords':['파란색']}]})
    answer='합성대상은 붉은색입니다.'
    assert assess_classification_coverage(q,answer,assess_answer(q,answer,r),lambda *a:[0])['status']=='answered'
    assert assess_classification_coverage(q,answer,assess_answer(q,answer,r),lambda *a:[])['status']=='missing'


def test_claim_particles_trimmed_but_fact_negation_preserved():
    from app.services.llm import factual_claim_spans
    answer='아니요. 합성대상은 식물성 섬유가 아닙니다.'
    assert factual_claim_spans(answer,[answer])==['합성대상은 식물성 섬유가 아닙니다.']
    meta='합성대상이 어떤 분류인지 주어진 근거에서는 확인하지 못했습니다.'
    assert factual_claim_spans(meta,[meta])==[]
    assert factual_claim_spans(answer,['합성대상은 단백질입니다.'])==[]


def test_nonbody_cluster_is_rejected_without_rejecting_real_body():
    assert evidence_quality_reason('* [1 개요](#개요)\n* [2 역사](#역사)')
    assert evidence_quality_reason('=== 분류 ===\n합성대상은 베타형입니다.') is None
