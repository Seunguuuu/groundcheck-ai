"""Synthetic policy tests: no paid API or measured real-model accuracy."""
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
from uuid import UUID
import pytest
from app.schemas import ExternalEvidence
from app.services.web_corroboration import (assess_web_candidates,publisher_group,
    citation_leads,duplicate_or_derivative,provisional_matches)
from app.services.completion_policy import source_tier
from app.services.evidence_trace import valid_input_snapshot
from app.services.question_planning import validate_plan
from app.services.response_delivery import response_delivery

Q='가람 장치는 어떻게 작동하나요?'
A='가람 장치는 작동할 때 손잡이를 회전시켜 내부 톱니바퀴를 움직이는 기계식 도구입니다.'
B='손잡이를 돌리면 내부 기어가 움직이며 가람 장치가 작동합니다. 이 도구는 전동 모터 없이 기계적인 힘을 사용합니다.'
C='회전 손잡이로 힘을 전달하는 장치가 가람 장치이며 내부 기어의 움직임을 이용하여 작동하는 방식입니다.'
def item(text=A,url='https://writer.example.org/a',**kwargs):
    return ExternalEvidence(title='장치 작동 설명',url=url,text=text,score=.8,source_type='web',**kwargs)
def agree(*args):
    p={'label':'supported','confidence':.97,'probabilities':{'supported':.97,'neutral':.02,'refuted':.01},'model':'offline-fixture'}
    return {'forward':p,'reverse':p,'conflict':False,'directional_disagreement':False}
def never(*a):pytest.fail('comparison must not run')


def test_two_distinct_nonduplicate_pages_remain_web_tier_and_require_review():
    candidates=[item(),item(B,'https://manual.other.net/b')];before=deepcopy(candidates)
    approved,audit=assess_web_candidates(Q,candidates,agree)
    assert len(approved)==2 and audit['status']=='consistent_review'
    assert audit['requires_human_review'] and audit['independence']=='heuristic_not_verified'
    assert not audit['automatic_verified'] and all(source_tier(e)==0 for e in approved)
    assert all(str(UUID(e['id']))==e['id'] for e in approved)
    assert candidates==before and valid_input_snapshot(audit['comparisons'][0]['input_snapshot'])


def test_one_blog_or_community_is_not_auto_approved():
    assert not assess_web_candidates(Q,[item()],never)[0]
    approved,audit=assess_web_candidates(Q,[item(),item(B,'https://www.reddit.com/r/example')],never)
    assert not approved and audit['rejected'][0]['reason']=='community_lead_only'


@pytest.mark.parametrize('url',['https://another.example.org/b','https://blog.writer.example.org/b'])
def test_same_parent_publisher_is_not_independent(url):
    approved,audit=assess_web_candidates(Q,[item(),item(B,url)],never)
    assert not approved and audit['status']=='dependency_hold'


def test_copied_text_on_different_domains_does_not_count_twice():
    approved,audit=assess_web_candidates(Q,[item(),item(A,'https://copy.other.net/b')],never)
    assert not approved and audit['status']=='dependency_hold'


def test_shared_reference_and_direct_republication_hold():
    citation='\n출처: [1](https://www.nasa.gov/example)'
    assert duplicate_or_derivative(item(A+citation),item(B+citation,'https://manual.other.net/b'))=='shared_citation_or_republication'


def test_same_page_incompatible_contexts_not_silently_dropped():
    approved,audit=assess_web_candidates(Q,[item(),item('가람 장치는 손잡이가 아닌 전기로만 움직이는 장치라는 기록이 있습니다.'),
        item(B,'https://manual.other.net/b')],never)
    assert not approved and audit['status']=='within_page_context_hold'


def test_neutral_direction_does_not_become_corroboration():
    def neutral(*a):return {**agree(),'reverse':{'label':'neutral','confidence':.99}}
    approved,audit=assess_web_candidates(Q,[item(),item(B,'https://manual.other.net/b')],neutral)
    assert not approved and audit['status']=='inconclusive'


def test_third_source_conflict_not_discarded_to_keep_agreeing_pair():
    calls=[]
    def compare(*a):
        calls.append(a)
        return agree() if len(calls)==1 else {**agree(),'conflict':True}
    approved,audit=assess_web_candidates(Q,[item(),item(B,'https://manual.other.net/b'),item(C,'https://third.example.info/c')],compare)
    assert not approved and audit['status']=='conflict' and len(calls)==2


@pytest.mark.parametrize('q',['현재 환율은 얼마인가요?','내 계좌 투자 판단을 알려주세요.','약 복용 용량은 얼마인가요?'])
def test_sensitive_or_volatile_scope_never_promoted(q):
    assert assess_web_candidates(q,[item(),item(B,'https://manual.other.net/b')],never)[1]['status']=='restricted_question'


def test_provisional_scope_requires_exact_original_url_and_contiguous_text():
    seeds,_=assess_web_candidates(Q,[item(),item(B,'https://manual.other.net/b')],agree)
    assert provisional_matches(seeds[0],seeds)
    assert not provisional_matches({**seeds[0],'text':A+' 추가 생성 문장'},seeds)
    assert not provisional_matches({**seeds[0],'source_url':'https://evil.example.com/a'},seeds)


def test_citation_labels_only_create_known_public_publisher_hints():
    candidates=[item(A+'\n출처: [기관 자료](https://www.nasa.gov/data)\n참고: [내부](https://127.0.0.1/a)\n출처: [블로그](https://unknown.example.net/a)')]
    assert citation_leads(candidates)==[{'url':'https://www.nasa.gov/data','cited_by':candidates[0].url,'kind':'government'}]


def test_origin_extraction_revalidates_dns_and_discards_snippet(monkeypatch):
    import app.services.tavily_search as module
    monkeypatch.setattr(module,'settings',replace(module.settings,tavily_enabled=True,tavily_api_key='fixture'))
    module.reset_provider_state();calls=[]
    monkeypatch.setattr(module,'public_host',lambda host:host=='www.nasa.gov')
    def post(endpoint,payload):
        calls.append((endpoint,payload));assert payload['urls']==['https://www.nasa.gov/data']
        return {'results':[{'url':payload['urls'][0],'content':'summary is not evidence','raw_content':A+' '+B}], 'usage':{'credits':1}}
    monkeypatch.setattr(module,'_post',post)
    r=module.extract_cited_origins(Q,[{'url':'https://www.nasa.gov/data'},{'url':'https://internal.gov/a'}])
    assert len(calls)==1 and calls[0][0]=='extract' and r.items and r.items[0].text==A+' '+B
    assert r.diagnostics['extract_requests']==1
    module.reset_provider_state()


def test_no_key_no_origin_api_request(monkeypatch):
    import app.services.tavily_search as module
    monkeypatch.setattr(module,'settings',replace(module.settings,tavily_api_key=None))
    monkeypatch.setattr(module,'_post',never)
    assert not module.extract_cited_origins(Q,[{'url':'https://www.nasa.gov/data'}]).items


def test_review_scope_delivery_never_reports_automatic_verified():
    coverage={'web_corroboration':{'requires_human_review':True}}
    assert response_delivery('needs_review',A,[{}],coverage)['kind']=='provisional_web_answer'
    assert not response_delivery('completed',A,[{}],coverage)['automatic_verification_completed']


def test_graph_generates_then_full_nli_but_never_auto_completes_web_pair(monkeypatch):
    import app.graph as module
    g=module.VerificationGraph()
    monkeypatch.setattr(module,'settings',replace(module.settings,web_validation_enabled=True))
    plan=validate_plan(Q,{'intents':[{'subject':'가람 장치','kind':'relation','keywords':['작동']}]})
    monkeypatch.setattr(g.llm,'plan_question',lambda q:plan)
    monkeypatch.setattr(module,'search_external_sources',lambda *a,**k:SimpleNamespace(items=[item(),item(B,'https://manual.other.net/b')],error=None))
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda q,r,s:list(range(len(s))))
    monkeypatch.setattr(g.llm,'generate',lambda q,e:'가람 장치는 손잡이를 돌려 작동합니다.')
    monkeypatch.setattr(g.llm,'decompose',lambda text:[text])
    calls=[]
    monkeypatch.setattr(g.nli,'compare_sources',lambda *a:calls.append(a) or agree())
    monkeypatch.setattr(g.nli,'predict',lambda *a:agree()['forward'])
    result=g.invoke({'thread_id':'v28-fixture','question':Q,'document_text':'','document_name':'fixture'})
    assert result['status']=='needs_review' and result['verdicts']
    assert result['answer_coverage']['web_corroboration']['requires_human_review']
    assert all(v['verification_method']=='nli' for v in result['verdicts'])
    assert len(calls)==1  # Bounded original pair reused, no source-pair repeat.
    g.close()


def test_cited_origin_is_reselected_and_only_one_lookup_per_state(monkeypatch):
    import app.graph as module
    g=module.VerificationGraph()
    monkeypatch.setattr(module,'settings',replace(module.settings,web_validation_enabled=True))
    p=validate_plan(Q,{'intents':[{'subject':'가람 장치','kind':'relation','keywords':['작동']}]})
    monkeypatch.setattr(g.llm,'plan_question',lambda q:p)
    blog=item(A+'\n출처: [기관 자료](https://www.nasa.gov/data)')
    monkeypatch.setattr(module,'search_external_sources',lambda *a,**k:SimpleNamespace(items=[blog],error=None))
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda q,r,s:list(range(len(s))))
    origin=ExternalEvidence(title='기관 원문',url='https://www.nasa.gov/data',text=B,score=.8,source_type='government')
    calls=[]
    monkeypatch.setattr(module,'extract_cited_origins',lambda *a:calls.append(a) or
        SimpleNamespace(items=[origin],error=None,diagnostics={'extract_requests':1,'body_passages':1}))
    s={'question':Q,'evidence':[]}
    s.update(g._retrieve_question_evidence(s))
    assert s['origin_lookup_done'] and len(calls)==1
    assert s['question_evidence'] and all(e['source_url']==origin.url for e in s['question_evidence'])
    assert not s['provisional_evidence']  # Blog link itself was never promoted.
    s.update(g._retrieve_question_evidence({**s,'repair_attempts':1}))
    assert len(calls)==1
    g.close()


def test_failed_corroboration_comparison_is_processing_error_not_agreement():
    def broken(*a):raise RuntimeError('secret internal provider body')
    approved,audit=assess_web_candidates(Q,[item(),item(B,'https://manual.other.net/b')],broken)
    assert not approved and audit['status']=='failed' and 'secret' not in str(audit)


def test_other_publisher_search_uses_exclude_domains_without_echoing_source_claim(monkeypatch):
    import app.services.tavily_search as module
    from app.services.web_corroboration import search_other_publishers
    calls=[]
    monkeypatch.setattr(module,'search_tavily',lambda q,n,**kw:calls.append((q,kw)) or module.TavilyResult())
    result=search_other_publishers('작동 원리',[item(),item(B,'https://other.writer.example.org/b')])
    assert calls==[('작동 원리',{'exclude_domains':['example.org']})]
    assert result.diagnostics['purpose']=='other-publisher-corroboration'


def test_vendor_exclusion_revalidated_before_extraction(monkeypatch):
    import app.services.tavily_search as module
    monkeypatch.setattr(module,'settings',replace(module.settings,tavily_enabled=True,tavily_api_key='fixture'))
    monkeypatch.setattr(module,'public_host',lambda h:True);module.reset_provider_state();calls=[]
    def post(endpoint,payload):
        calls.append((endpoint,payload))
        if endpoint=='search':
            assert payload['exclude_domains']==['example.org']
            return {'results':[{'url':'https://writer.example.org/a','title':'작동 원리','content':A,'score':.9},
                {'url':'https://manual.other.net/b','title':'작동 원리','content':B,'score':.9}]}
        assert payload['urls']==['https://manual.other.net/b']
        return {'results':[{'url':payload['urls'][0],'raw_content':B}]}
    monkeypatch.setattr(module,'_post',post)
    r=module.search_tavily('장치 작동',2,exclude_domains=['example.org'])
    assert r.items and len(calls)==2
    module.reset_provider_state()
