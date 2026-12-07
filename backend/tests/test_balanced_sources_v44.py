"""Offline publisher/adoption tests; no provider calls or factual gold labels."""
from copy import deepcopy
from dataclasses import replace
import pytest
import app.config as config
import app.graph as gm
from app.schemas import ExternalEvidence
from app.services.publisher_registry import policy_summary
from app.services.tavily_search import classify_url
from app.services.completion_policy import source_tier, effective_source_type, evidence_quality_reason
from app.services.web_corroboration import assess_web_candidates


@pytest.fixture(autouse=True)
def balanced(monkeypatch):
    monkeypatch.setattr(config,'settings',replace(config.settings,source_policy_mode='balanced'))


@pytest.mark.parametrize('url',[
    'https://astro.kasi.re.kr/learning/pageView/5064',
    'https://www.kist.re.kr/research', 'https://www.etri.re.kr/about',
    'https://www.kisti.re.kr/research', 'https://www.kbsi.re.kr/research',
])
def test_balanced_institution_routes_legacy_web_and_fresh_urls_consistently(url):
    row={'source_type':'web','source_url':url};before=deepcopy(row)
    assert classify_url(url)[1]=='academic'
    assert source_tier(row)==3 and effective_source_type(row)=='academic'
    assert row==before and not policy_summary()['publisher_classification_is_truth']


@pytest.mark.parametrize('url',[
    'https://kasi.re.kr.attacker.com/a','https://notkasi.re.kr/a',
    'https://random.re.kr/a','https://random.or.kr/a',
    'https://random.org/a','https://unknown.example.org/a',
])
def test_research_suffix_and_lookalikes_are_not_official(url):
    assert classify_url(url)[1]=='web'
    assert source_tier({'source_type':'web','url':url})==0


@pytest.mark.parametrize('mode',['strict','typo'])
def test_strict_or_unknown_configuration_does_not_relax_policy(mode,monkeypatch):
    monkeypatch.setattr(config,'settings',replace(config.settings,source_policy_mode=mode))
    assert source_tier({'source_type':'web','url':'https://astro.kasi.re.kr/a'})==0
    assert classify_url('https://astro.kasi.re.kr/a')[1]=='web'
    assert policy_summary()['mode']=='strict'


def web(**kw):
    return ExternalEvidence(title='장치 설명',url='https://manual.example.org/a',
        text='가람 장치는 손잡이의 회전력을 내부 톱니바퀴로 전달하는 기계식 장치입니다.',
        score=.8,source_type='web',**kw)


def never(*args):
    pytest.fail('single source is not a cross-source comparison')


def test_one_selected_body_is_review_candidate_not_cross_source_agreement():
    item=web();before=deepcopy(item)
    accepted,audit=assess_web_candidates('가람 장치는 어떻게 움직이나요?',[item],never,allow_single=True)
    assert len(accepted)==1 and source_tier(accepted[0])==0
    assert audit['status']=='single_source_review' and not audit['cross_source_compared']
    assert audit['requires_human_review'] and not audit['automatic_verified']
    assert audit['comparisons']==[] and item==before
    assert not assess_web_candidates('가람 장치는 어떻게 움직이나요?',[item],never)[0]


@pytest.mark.parametrize('kind',['snippet','metadata'])
def test_known_publisher_never_turns_snippet_into_body(kind):
    assert evidence_quality_reason('가람 장치는 기계식 장치입니다.',
        'https://astro.kasi.re.kr/a',kind)


@pytest.mark.parametrize('url',['https://www.reddit.com/r/a','https://www.quora.com/a',
    'https://www.youtube.com/watch?v=1'])
def test_single_community_or_video_is_not_review_evidence(url):
    item=web().model_copy(update={'url':url})
    assert not assess_web_candidates('가람 장치는 어떻게 움직이나요?',[item],never,allow_single=True)[0]


def test_single_sensitive_or_navigation_only_source_stays_excluded():
    assert not assess_web_candidates('복용할 약은?', [web()],never,allow_single=True)[0]
    item=web().model_copy(update={'text':'메뉴 바로가기 공유하기 로그인'})
    assert not assess_web_candidates('가람 장치는?', [item],never,allow_single=True)[0]


def test_actual_archived_kasi_rejection_is_now_eligible_without_rewriting_log():
    import json
    from pathlib import Path
    file=Path(__file__).resolve().parents[2]/'test-results/v43-two-20261106/L001.json'
    raw=file.read_bytes();result=json.loads(raw)['result']
    rejected=[p for r in result['answer_coverage']['retrieval'] for p in r.get('rejected',[])
        if 'astro.kasi.re.kr' in p['url']]
    assert rejected and source_tier({'url':rejected[0]['url'],'source_type':'web'})==3
    assert file.read_bytes()==raw  # Routing replay is NOT a new live answer.


def test_graph_single_web_is_retrievable_but_cannot_auto_complete(monkeypatch):
    from types import SimpleNamespace
    from app.services.question_planning import validate_plan
    question='가람 장치는 어떻게 움직이나요?'
    req=validate_plan(question,{'intents':[{'subject':'가람 장치','kind':'relation',
        'keywords':['움직'],'search_keywords':['움직'],'condition_keywords':[]}]})[0]
    g=gm.VerificationGraph()
    monkeypatch.setattr(gm,'settings',replace(gm.settings,web_validation_enabled=True))
    monkeypatch.setattr(gm,'balanced_policy',lambda:True)
    monkeypatch.setattr(gm,'search_external_sources',lambda *a,**k:
        SimpleNamespace(items=[web()],error=None,diagnostics={}))
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda *a:[0])
    monkeypatch.setattr(g.nli,'compare_sources',never)
    result=g._retrieve_question_evidence({'question':question,'question_intents':[req]})
    assert len(result['question_evidence'])==1 and result['provisional_evidence']
    assert result['question_retrieval'][0]['web_corroboration']['status']=='single_source_review'
    assert g._route_after_verification({**result,'verdicts':[{'label':'supported'}]})=='human_review'
    g.close()
