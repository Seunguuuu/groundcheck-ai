"""Offline scope diagnostics, not new model runs or factual gold labels."""
from copy import deepcopy
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import pytest
from app.services.attribute_alignment import instrument_request, bound_instrument, apply_attribute_alignment, scope_repair_query
from app.services.question_planning import audited_plan
from app.services.supplemental_research import plan_research
from app.services.completion_policy import repair_plan

Q='가람 연구팀은 미지 광선으로 관측기를 제작했다'


def coverage():
    req=audited_plan(Q,{'intents':[]})[0]
    return {'status':'answered','issues':[], 'checks':[{**req,'status':'answered'}]}


@pytest.mark.parametrize('text',[
    '관측기는 물로 제작했다.',
    '가람 연구팀은 관측기를 다른 도구로 제작하였다.',
    '관측기 제작에는 다른 도구를 사용했다.',
    '관측기는 다른 도구에 의해 제작되었습니다.',
])
def test_direct_event_means_bindings_are_not_a_truth_judgment(text):
    assert bound_instrument(text,instrument_request(Q))


@pytest.mark.parametrize('text',[
    '가람 연구팀이 제작한 관측기는 물로 작동한다.',
    '관측기는 미지 광선이 아닌 물에 의해 작동되는 기계이다.',
    '관측기는 물로 작동한다. 이후 제작했다.',
    '관측기의 제작에 앞서 다른 도구를 사용했다.',
    '다른 기계는 물로 제작했다.',
    '관측기는 움직이는 기계이다.',
])
def test_related_property_or_other_object_does_not_answer_requested_instrument(text):
    assert not bound_instrument(text,instrument_request(Q))


def test_supported_unrelated_fact_never_overrides_missing_requested_attribute():
    claim='가람 연구팀이 제작한 관측기는 물로 작동한다.'
    verdicts=[{'claim':claim,'label':'supported','confidence':.99,'evidence':{'text':claim}}]
    original=deepcopy(verdicts)
    c=apply_attribute_alignment(Q,claim,coverage(),verdicts)
    assert c['status']=='partial' and c['checks'][0]['status']=='missing'
    assert c['attribute_alignment']['requires_review']
    assert c['attribute_alignment']['supported_claims'][0]['claim']==claim
    assert not c['attribute_alignment']['truth_judgment']
    assert verdicts==original


def test_unconfirmed_rebuttal_stays_separate_and_query_targets_missing_event():
    claim='관측기는 미지 광선이 아닌 물로 작동한다.'
    verdicts=[{'claim':claim,'label':'neutral','confidence':.53,'evidence':{'text':'관측기는 물로 작동한다.'}}]
    c=apply_attribute_alignment(Q,claim,coverage(),verdicts)
    assert c['status']=='missing'
    assert c['attribute_alignment']['unconfirmed_assertions'][0]['reason']=='unconfirmed_rebuttal'
    query=scope_repair_query(Q,c)
    assert all(t in query for t in ('가람 연구팀','관측기','제작','수단'))
    assert '미지 광선' not in query and '물' not in query
    req=audited_plan(Q,{'intents':[]})
    research=plan_research(Q,c,set(),requirements=req)
    assert len(research)==1 and research[0]['query']==query
    assert not plan_research(Q,c,{query},requirements=req)
    assert repair_plan({'question':Q,'answer_coverage':c,'question_intents':req,'verdicts':verdicts})


def test_direct_answer_and_direct_evidence_are_both_required():
    answer='관측기는 물로 제작했다.'
    v={'claim':answer,'label':'supported','confidence':.99,'evidence':{'text':answer}}
    # A positive alternative method does not resolve an omitted proposed value.
    c=apply_attribute_alignment(Q,answer,coverage(),[v])
    assert c['attribute_alignment']['answer_binding_detected']
    assert c['attribute_alignment']['evidence_binding_detected']
    assert 'asserted_value_not_addressed' in c['attribute_alignment']['reason_codes']
    c=apply_attribute_alignment(Q.replace('미지 광선','물'),answer,coverage(),[v])
    assert c['status']=='answered' and not c['attribute_alignment']['requires_review']
    assert not scope_repair_query(Q,c)
    v['evidence']['text']='관측기는 물로 작동한다.'
    c=apply_attribute_alignment(Q,answer,coverage(),[v])
    assert c['status']!='answered'
    assert 'requested_event_instrument_not_explicit_in_evidence' in c['attribute_alignment']['reason_codes']


@pytest.mark.parametrize('q',[
    '국제우주정거장은 지구 주위를 공전하나요?',
    '새 장치는 왜 작동하나요?',
    '누리 탐사대는 동굴을 발견했다',
    '내 장치는 광선으로 부품을 작동했다',
])
def test_unsupported_or_unrelated_question_is_not_reclassified(q):
    assert instrument_request(q) is None
    c=coverage(); before=deepcopy(c)
    assert apply_attribute_alignment(q,'원문 답변',c,[])==before


def test_saved_live_n002_replay_holds_scope_without_claiming_new_model_success():
    p=Path(__file__).resolve().parents[2]/'test-results/v37-new-two-20261105/N002.json'
    data=p.read_bytes(); record=json.loads(data); r=record['result']; old=deepcopy(r['verdicts'])
    c=apply_attribute_alignment(record['question'],r['answer'],deepcopy(r['answer_coverage']),r['verdicts'])
    assert c['status']=='partial'
    assert len(c['attribute_alignment']['supported_claims'])==1
    assert len(c['attribute_alignment']['unconfirmed_assertions'])==1
    assert not c['attribute_alignment']['evidence_binding_detected']
    assert r['verdicts']==old and hashlib.sha256(p.read_bytes()).digest()==hashlib.sha256(data).digest()


def test_scope_gap_enters_existing_bounded_research_route(monkeypatch):
    import app.graph as gm
    monkeypatch.setattr(gm,'settings',replace(gm.settings,web_validation_enabled=True,max_iterations=3))
    answer='가람 연구팀이 제작한 관측기는 물로 작동한다.'
    verdicts=[{'claim':answer,'label':'supported','confidence':.99,'evidence':{'text':answer}}]
    c=apply_attribute_alignment(Q,answer,coverage(),verdicts)
    g=gm.VerificationGraph()
    state={'question':Q,'answer':answer,'verdicts':verdicts,'answer_coverage':c,
        'question_intents':audited_plan(Q,{'intents':[]}), 'iteration':0}
    assert g._route_after_verification(state)=='research'
    state.update(research_attempts=1,repair_attempts=1,iteration=3)
    assert g._route_after_verification(state)=='human_review'
    g.close()
