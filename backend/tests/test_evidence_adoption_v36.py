"""Offline intent/adoption regressions; saved logs are not new model trials."""
from collections import Counter
from copy import deepcopy
from dataclasses import replace
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import app.graph as gm
from app.schemas import ExternalEvidence
from app.services.completion_policy import source_tier
from app.services.question_planning import validate_plan, retrieval_query, supplementary_query
from app.services.search_discovery import intent_identity
from app.services.semantic_selection import select_passages
from app.services.supplemental_research import plan_research
from app.services.tavily_search import classify_url
from app.services.web_corroboration import assess_web_candidates


def requirement(question='가람 장치는 안내실에서 가장 빠르게 움직이나요?'):
    return validate_plan(question, {'intents': [{'subject': '가람 장치', 'kind': 'relation',
        'keywords': ['움직'], 'search_keywords': ['움직'], 'condition_keywords': [],
        'discovery_queries': ['가람 장치 이동 속도', 'device speed rank']}]})[0]


def item(number=0, *, source_type='web', url=None):
    return ExternalEvidence(title='가람 장치 이동 설명',
        url=url or f'https://manual.example.org/page-{number}',
        text=f'가람 장치는 안내실에서 빠르게 움직이며 작동을 기록합니다. 사용 지침의 항목 번호는 {number}입니다.',
        score=.7, source_type=source_type)


def never(*args, **kwargs):
    pytest.fail('Unexpected model/search request in offline test')


def test_original_comparison_scope_survives_all_search_phases_without_fact_aliases():
    q='가람 장치는 안내실에서 가장 빠르게 움직이나요?'
    req=requirement(q); before=deepcopy(req)
    for query in (retrieval_query(req), retrieval_query(req,True),
                  plan_research(q,{'status':'missing'},set(),requirements=[req])[0]['query']):
        assert all(term in query for term in ('가람 장치','안내실에서','가장','움직'))
    assert req['plan_kind']=='relation'
    assert req['scope_terms']==['안내실에서','가장']
    assert req==before
    assert 'device speed rank' in retrieval_query(req,True)
    assert '가람 장치 이동 속도' in supplementary_query(req,'research')


@pytest.mark.parametrize('qualifier',['최대','최소','최저','최초','모든','항상','전혀'])
def test_copied_qualifiers_not_dropped_by_sparse_metadata(qualifier):
    q=f'새로운 장치는 {qualifier} 범위에서 작동하나요?'
    req=validate_plan(q,{'intents':[{'subject':'새로운 장치','kind':'relation','keywords':['작동']}]})[0]
    assert qualifier in req['scope_terms']
    assert qualifier in retrieval_query(req,True)
    assert all(term in q for term in req['scope_terms'])


def test_optional_hint_cannot_displace_base_when_query_budget_is_tight():
    req=requirement(); req['discovery_queries']=['x '*100,'y '*100]
    base='원문조건 '*70
    assert supplementary_query(req,'repair',base=base)==base


def test_scope_copy_does_not_mistake_compound_noun_for_superlative():
    q='장치는 가장자리에서 움직이나요?'
    req=validate_plan(q,{'intents':[{'subject':'장치','kind':'relation','keywords':['움직']}]})[0]
    assert '가장' not in req['scope_terms']
    assert '가장자리에서' not in req['scope_terms']  # Plain asserted location, not a comparison universe.


@pytest.mark.parametrize('q,subject,focus,proposed_location',[
    ('땅콩 열매는 나뭇가지에서 자라나요?','땅콩','열매','나뭇가지에서'),
    ('딸기 씨앗은 땅속에서 자라나요?','딸기','씨앗','땅속에서'),
    ('새로운 장치는 공중에서 작동하나요?','새로운 장치','작동','공중에서'),
])
def test_omitted_proposed_location_not_reinserted_into_neutral_search(q,subject,focus,proposed_location):
    req=validate_plan(q,{'intents':[{'subject':subject,'kind':'relation',
        'keywords':[focus],'search_keywords':[focus],'condition_keywords':[]}]})[0]
    assert proposed_location not in req['scope_terms']
    assert req['discovery_terms']==[focus]
    assert proposed_location not in retrieval_query(req)


@pytest.mark.parametrize('context',['밤하늘에서','실내에서','세계에서'])
def test_explicit_superlative_comparison_universe_still_copied(context):
    q=f'새로운 대상은 {context} 가장 밝은 물체인가요?'
    req=validate_plan(q,{'intents':[{'subject':'새로운 대상','kind':'relation',
        'keywords':['밝은','물체'],'search_keywords':['밝은','물체'],'condition_keywords':[]}]})[0]
    assert context in req['scope_terms']
    assert context in req['discovery_terms']
    assert context in retrieval_query(req,True)


def test_original_span_qualifiers_not_truth_or_predicted_class():
    q='새로운 광물은 광산에서 가장 단단한 금속인가요?'
    req=validate_plan(q,{'intents':[{'subject':'새로운 광물','kind':'classification','keywords':['금속'],
        'search_keywords':[],'condition_keywords':[]} ]})[0]
    assert req['plan_kind']=='classification'
    assert req['scope_terms']==['광산에서','가장']
    assert '가장' in retrieval_query(req)
    assert '금속' not in req['discovery_terms']  # No proposed class inserted by the scope repair.


def test_proposed_numeric_answer_not_reintroduced_by_query_combining():
    q='가람 장치는 12345킬로미터를 반드시 이동하나요?'
    req=validate_plan(q,{'intents':[{'subject':'가람 장치','kind':'relation','keywords':['이동'],
        'discovery_queries':['가람 장치 99999킬로미터','device 99999 miles']}]})[0]
    assert '12345' not in retrieval_query(req,True)
    assert '99999' not in retrieval_query(req,True)
    assert '반드시' in retrieval_query(req,True)


def test_selected_ids_identify_exact_original_candidates_and_failure_empty():
    q='가람 장치는 안내실에서 가장 빠르게 움직이나요?'; req=requirement(q)
    text=item().text
    chosen,audit=select_passages(q,req,[item()],lambda *a:[0],require_literal_subject=False)
    assert audit['selected_ids']==[0]
    assert chosen[0].text==audit['candidate_manifest'][0]['text']
    assert chosen[0].text in text
    failed,audit=select_passages(q,req,[item()],lambda *a:[999],require_literal_subject=False)
    assert not failed and audit['selected_ids']==[] and audit['status']=='failed'


def test_english_trusted_page_still_held_without_guessing_subject_alias():
    q='가람 장치는 안내실에서 가장 빠르게 움직이나요?'; req=requirement(q)
    english=ExternalEvidence(title='Unseen device speed',url='https://en.wikipedia.org/wiki/Synthetic_device',
        text='The unseen device is an imaginary mechanism described in a demonstration document. It operates at an unspecified speed.',
        score=.8,source_type='encyclopedia')
    chosen,audit=select_passages(q,req,[english],never,require_literal_subject=False)
    assert not chosen
    assert '교차언어' in audit['prefiltered'][0]['reason']


def test_one_publisher_five_passages_never_becomes_two_sources():
    q='가람 장치는 어떻게 움직이나요?'
    paragraphs=[item(i,url='https://manual.example.org/shared') for i in range(5)]
    accepted,audit=assess_web_candidates(q,paragraphs,never)
    assert not accepted and audit['candidate_pages']==1
    assert audit['status']=='insufficient_sources'


def test_supplemental_lead_is_saved_for_existing_repair_request(monkeypatch):
    # Legacy strict mode retains the original two-publisher repair behavior.
    monkeypatch.setattr(gm,'balanced_policy',lambda:False)
    q='가람 장치는 안내실에서 가장 빠르게 움직이나요?'; req=requirement(q)
    g=gm.VerificationGraph()
    calls=[]
    monkeypatch.setattr(gm,'settings',replace(gm.settings,web_validation_enabled=True))
    monkeypatch.setattr(gm,'search_external_sources',lambda query,**kw:
        calls.append(('research',query)) or SimpleNamespace(items=[item()],error=None,diagnostics={}))
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda q,r,s:[0])
    monkeypatch.setattr(g.llm,'generate',never)
    monkeypatch.setattr(g.nli,'compare_sources',never)
    state={'question':q,'question_intents':[req], 'answer':'보류 안내',
           'answer_coverage':{'status':'missing'},'question_evidence':[], 'generation_blocked':True}
    research=g._research(state)
    assert research['web_lead_candidates']
    audit=research['supplemental_research'][0]['adoption_audit']
    assert audit['semantic_selected_count']==1 and audit['adopted_count']==0
    assert audit['candidates'][0]['reason']=='source_policy_held'
    assert audit['web_corroboration_status']=='insufficient_sources'
    assert audit['web_candidate_pages']==1
    assert research['answer']==state['answer'] and not research['question_evidence']
    def repair_search(query,leads):
        calls.append(('repair-other-publisher',query))
        assert len(leads)==1 and source_tier(leads[0].model_dump())==0
        assert intent_identity(req)==research['web_lead_candidates'][0]['intent_key']
        return SimpleNamespace(items=[],error=None,diagnostics={'purpose':'other-publisher-corroboration'})
    monkeypatch.setattr(gm,'search_external_sources',never)
    monkeypatch.setattr(gm,'search_other_publishers',repair_search)
    retrieved=g._retrieve_question_evidence({**state,**research,'repair_attempts':1})
    assert [call[0] for call in calls]==['research','repair-other-publisher']
    assert not retrieved['question_evidence']
    assert '가장' in calls[1][1] and '안내실에서' in calls[1][1]
    g.close()


def test_adoption_audit_distinguishes_seen_and_trusted_adopted(monkeypatch):
    q='가람 장치는 안내실에서 가장 빠르게 움직이나요?'; req=requirement(q)
    old=item(0,source_type='government',url='https://example.go.kr/old')
    fresh=item(1,source_type='government',url='https://example.go.kr/new')
    evidence={'id':'saved','text':old.text,'source':'saved source','source_url':old.url,
              'source_type':'government','score':.7}
    g=gm.VerificationGraph()
    monkeypatch.setattr(gm,'search_external_sources',lambda *a,**kw:SimpleNamespace(items=[old,fresh],error=None,diagnostics={}))
    # Explicit selected originals; this is not a model correctness test.
    monkeypatch.setattr(gm,'select_passages',lambda *a,**kw:([old,fresh],{'status':'selected','selected':2,'selected_ids':[0,1]}))
    monkeypatch.setattr(g.llm,'generate',lambda *a:'가람 장치는 안내실에서 움직입니다.')
    monkeypatch.setattr(g.nli,'compare_sources',lambda *a:{'conflict':False,'directional_disagreement':False})
    result=g._research({'question':q,'question_intents':[req],'answer':'보류 안내',
                       'answer_coverage':{'status':'missing'},'question_evidence':[evidence]})
    audit=result['supplemental_research'][0]['adoption_audit']
    assert audit['adopted_count']==1
    assert [r['reason'] for r in audit['candidates']]==['already_seen','adopted']
    assert audit['candidates'][1]['evidence_id'] in {e['id'] for e in result['question_evidence']}
    g.close()


def test_saved_p001_body_replay_only_diagnoses_policy_not_new_model_success(monkeypatch):
    path=Path(__file__).resolve().parents[2]/'test-results/v35-live-two-20261104/P001.json'
    original_bytes=path.read_bytes(); saved=json.loads(original_bytes.decode('utf-8-sig'))
    q=saved['question']; old=saved['result']['answer_coverage']['question_plan']['intents'][0]
    # Rebuild metadata from copied question terms, not an answer dictionary.
    req=validate_plan(q,{'intents':[{'subject':old['subject'],'kind':old['plan_kind'],
        'keywords':old['focus_terms'],'search_keywords':old['discovery_terms'],
        'condition_keywords':[],'discovery_queries':old['discovery_queries']}]})[0]
    candidate_manifest=saved['result']['answer_coverage']['supplemental_research'][0]['semantic_relevance']['candidate_manifest']
    web_rows=[r for r in candidate_manifest if classify_url(r['url'])[1]=='web']
    assert web_rows
    page=web_rows[0]['url']
    bodies=[ExternalEvidence(title=r['title'],url=r['url'],text=r['text'],score=.7,source_type='web')
            for r in web_rows if r['url']==page]
    g=gm.VerificationGraph(); search_calls=[]
    monkeypatch.setattr(gm,'search_external_sources',lambda query,**kw:
        search_calls.append(query) or SimpleNamespace(items=bodies,error=None,diagnostics={'offline_saved_body_replay':True}))
    # Historic selected IDs were not saved. This selector is deliberately an
    # explicit fixture, not a reconstruction of the original model's choices.
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda q,r,s:list(range(min(5,len(s)))))
    monkeypatch.setattr(g.llm,'generate',never)
    monkeypatch.setattr(g.nli,'compare_sources',never)
    result=g._research({'question':q,'question_intents':[req], 'answer':saved['result']['answer'],
        'answer_coverage':{'status':'missing'},'question_evidence':[],'generation_blocked':True})
    audit=result['supplemental_research'][0]['adoption_audit']
    assert audit['semantic_selected_count']==5 and audit['adopted_count']==0
    # v50: related blog comparisons are leads, not direct proposition evidence.
    assert audit['web_candidate_pages']==0
    assert all(row['reason']=='classification_not_direct'
        for row in result['supplemental_research'][0]['web_corroboration']['rejected'])
    assert Counter(row['reason'] for row in audit['candidates'])=={'source_policy_held':5}
    assert len(search_calls)==1 and '가장' in search_calls[0] and '밤하늘에서' in search_calls[0]
    assert not result['question_evidence']
    assert hashlib.sha256(path.read_bytes()).digest()==hashlib.sha256(original_bytes).digest()
    g.close()
