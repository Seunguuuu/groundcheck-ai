"""Offline role routing, measured timing, and scope diagnostics; no paid calls."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import json
import pytest
from app.services.attribute_alignment import instrument_request, matches_scope_request, apply_attribute_alignment, scope_repair_query
from app.services.question_planning import audited_plan
from app.services.supplemental_research import plan_research
from app.services.completion_policy import repair_plan
from app.services.answer_delivery import delivery_audit
from app.services.processing_timing import timed_node

Q='가람 연구팀은 미지 광선으로 관측기를 제작했다'


def object_plan():
    return audited_plan(Q,{'intents':[{'subject':'관측기','kind':'relation','keywords':['제작'],
                                     'search_keywords':['제작']}]})


@pytest.mark.parametrize('subject,event,expected',[
    ('가람 연구팀','제작',True),('관측기','제작',True),
    ('다른 기계','제작',False),('관측기','작동',False),('가람 연구팀','발견',False),
])
def test_role_matching_is_not_an_entity_alias_or_other_event(subject,event,expected):
    req={'subject':subject,'attribute':'planned_fact','focus_terms':[event]}
    assert matches_scope_request(req,instrument_request(Q)) is expected


def test_object_subject_check_is_held_and_targeted_research_runs_once():
    req=object_plan()
    claim='가람 연구팀이 제작한 관측기는 물로 작동한다.'
    verdicts=[{'claim':claim,'label':'supported','confidence':.99,'evidence':{'text':claim}}]
    c=apply_attribute_alignment(Q,claim,{'status':'answered','issues':[],
        'checks':[{**req[0],'status':'answered'}]},verdicts)
    assert c['checks'][0]['status']=='missing'
    query=scope_repair_query(Q,c)
    assert plan_research(Q,c,set(),requirements=req)[0]['query']==query
    assert '미지 광선' not in query and '수단' in query
    state={'question':Q,'question_intents':req,'answer_coverage':c,'verdicts':verdicts,
           'supplemental_research':[{'query':query,'status':'no_new_evidence'}]}
    assert not repair_plan(state)


def test_graph_repair_search_uses_actor_object_event_even_when_subject_is_object(monkeypatch):
    import app.graph as gm
    monkeypatch.setattr(gm,'settings',replace(gm.settings,web_validation_enabled=True))
    req=object_plan(); request=instrument_request(Q)
    c={'attribute_alignment':{'requires_review':True,'request':request}}
    calls=[]; g=gm.VerificationGraph()
    monkeypatch.setattr(gm,'search_external_sources',lambda query,**kw:
        calls.append(query) or SimpleNamespace(items=[],diagnostics={},error=None))
    result=g._retrieve_question_evidence({'question':Q,'question_intents':req,
        'answer_coverage':c,'repair_attempts':1})
    assert calls==[scope_repair_query(Q,c)]
    assert result['question_retrieval'][0]['query']==calls[0]
    g.close()


def test_actual_v38_object_plan_replay_is_not_a_new_live_result():
    p=Path(__file__).resolve().parents[2]/'test-results/v38-two-20261105/N002.json'
    before=p.read_bytes(); r=json.loads(before); x=r['result']; req=x['answer_coverage']['question_plan']['intents']
    c=apply_attribute_alignment(r['question'],x['answer'],deepcopy(x['answer_coverage']),x['verdicts'])
    assert req[0]['subject']=='자격루' and c['attribute_alignment']['request']['actor']=='장영실'
    planned=plan_research(r['question'],c,set(),requirements=req)
    assert planned and planned[0]['query']=='장영실 자격루 제작 수단 방법 원문'
    assert p.read_bytes()==before


def test_timing_is_request_local_and_does_not_mutate_original_update(monkeypatch):
    import app.services.processing_timing as timing
    ticks=iter([10.,10.125,20.,20.5]); monkeypatch.setattr(timing,'perf_counter',lambda:next(ticks))
    update={'answer':'unchanged'}; state={'iteration':2,'stage_timings':[]}; original=deepcopy(state)
    first=timed_node('generate',lambda s:update)(state)
    second=timed_node('verify',lambda s:update)(state)
    assert first['stage_timings']==[{'stage':'generate','iteration':2,'elapsed_ms':125.}]
    assert second['stage_timings'][0]['elapsed_ms']==500.
    assert update=={'answer':'unchanged'} and state==original


def test_timing_does_not_retry_failed_provider():
    calls=[]
    def fail(state):
        calls.append(1); raise RuntimeError('fixture failure')
    with pytest.raises(RuntimeError):timed_node('generate',fail)({})
    assert calls==[1]


@pytest.mark.parametrize('q,answer,flag',[
    ('정거장은 지구를 공전하나요?','예. 정거장은 하루에 15.7바퀴 공전합니다.',True),
    ('정거장은 지구를 공전하나요?','예. 정거장은 지구를 공전합니다.',False),
    ('물은 항상 100도에서 끓나요?','물은 1기압에서 100도에서 끓습니다.',False),
    ('표본의 길이는 몇 cm인가요?','표본의 길이는 3.14 cm입니다.',False),
    ('일식은 궤도 때문에 매달 일어나나요?','두 궤도면은 5도 기울어져 있습니다.',False),
])
def test_numeric_detail_is_a_review_signal_not_rewriting_or_falsehood(q,answer,flag):
    audit=delivery_audit(q,answer)
    assert audit['additional_numeric_detail'] is flag
    assert not audit['truth_judgment']
