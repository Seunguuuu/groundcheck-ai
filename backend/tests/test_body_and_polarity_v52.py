"""Offline regressions: no paid provider calls, no new human/model gold."""
import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import pytest
from app.schemas import ExternalEvidence
from app.services.passage_quality import content_runs,has_explanatory_body
from app.services.completion_policy import evidence_quality_reason
from app.services.polarity_audit import original_proposition,audit_polarity
from app.services.source_dimensions import source_dimension_audit
from app.services.evidence_trace import input_snapshot
from app.services.search_availability import availability
from app.services.classification_relevance import definition_recovery_search

ROOT=Path(__file__).resolve().parents[2]


@pytest.mark.parametrize('text', ['# 박쥐 부리 식물 군, 해양 포유류 png',
    '### [10.2.](#toc) 가람 캐릭터[[편집]](/edit/a?section=13)',
    '비상업적 용도, DMCA [DMCA report](/report)'])
def test_image_and_heading_metadata_is_not_body(text):
    assert content_runs(text)==[] and evidence_quality_reason(text)
    assert not has_explanatory_body(text)


def test_real_prose_about_images_or_licenses_survives_without_cross_gap_joining():
    a='가람 이미지는 동물의 형태를 설명하는 연구 자료입니다.'
    b='이 연구의 저작권 정책은 비상업적 이용을 허용합니다.'
    text=a+'\n## [2.](#toc) 특징[[편집]](/edit/a)\n'+b
    assert content_runs(text)==[a,b] and has_explanatory_body(text)


@pytest.mark.parametrize('q,expected',[
    ('가람은 육상 동물 중 가장 빠른가요?','가람은 육상 동물 중 가장 빠릅니다'),
    ('가람은 누리보다 높은가요?','가람은 누리보다 높습니다'),
    ('가람은 이 지역에서 가장 뜨거운가요?','가람은 이 지역에서 가장 뜨겁습니다'),
    ('가람은 가장 가벼운가요?','가람은 가장 가볍습니다')])
def test_adjectival_question_keeps_scope(q,expected):
    assert original_proposition(q)==(expected,'adjectival_question_normalization_v52')


@pytest.mark.parametrize('q',['누가 가장 빠른가요?','얼마나 빠른가요?',
    '가람은 빠르지 않나요?','가람은 빠른가요, 느린가요?', '가람은 신비로운가요?'])
def test_unknown_negative_open_or_compound_not_normalized(q):
    assert original_proposition(q)[0] is None


def test_speed_normalization_still_requires_real_predictor_and_preserves_neutral():
    q='가람은 육상 동물 중 가장 빠른가요?'
    e={'text':'가람은 가장 빠른 육상 동물입니다.','source_type':'government','source_url':'https://www.nasa.gov/fixture'}
    calls=[]
    def predictor(p,h):calls.append((p,h));return {'label':'neutral','confidence':.99}
    audit,_=audit_polarity(q,'가람은 가장 빠른 육상 동물입니다.',[{'evidence':e}],predictor,proposed_answer='yes')
    assert len(calls)==1 and calls[0][1]=='가람은 육상 동물 중 가장 빠릅니다'
    assert audit['requires_review'] and audit['comparisons'][0]['raw_prediction']['label']=='neutral'


def test_availability_separates_provider_success_from_usable_prose_and_repair_budget():
    row=ExternalEvidence(title='그림',url='https://example.org/a',text='# 가람 png',score=.5)
    search=SimpleNamespace(items=[row],error=None,diagnostics={})
    audit=availability(search,[])
    assert not audit['blocking'] and audit['body_passages']==1
    assert audit['explanatory_body_passages']==0 and audit['explanatory_body_missing']
    q='가람은 누리인가요?';req={'plan_kind':'classification'}
    plan=definition_recovery_search(q,req,[{'availability':audit}])
    assert plan and all(s in plan['query'] for s in ['가람','누리','본문'])
    assert plan['additional_search_requests']==0 and not plan['truth_judgment']
    assert definition_recovery_search(q,req,[{'availability':{**audit,'blocking':True}}]) is None


def test_dimension_diagnostic_does_not_override_values_or_nli_conflict():
    left='가람은 시속 120km로 가장 빠른 육상 동물입니다.'
    right='가람은 최고 시속 93~104km로 가장 빠른 육상 동물입니다.'
    pair={'input_snapshot':input_snapshot(left,right),'forward':{'label':'refuted','confidence':.98}}
    rows=[{'comparisons':[pair]}];before=deepcopy(rows)
    audit=source_dimension_audit('가람은 가장 빠른가요?',rows,rows)
    assert len(audit['pairs'])==1 and audit['status']=='source_values_need_review'
    p=audit['pairs'][0]
    assert p['rank_cue_in_both'] and p['numeric_expressions_differ']
    assert p['left_values']==['시속 120km'] and p['right_values']==['시속 93~104km']
    assert p['semantic_agreement'] is None and not p['measurement_conditions_verified']
    assert rows==before and not audit['changes_completion_policy'] and not audit['automatic_verified']


def test_distance_is_not_speed_and_invalid_snapshots_fail_closed():
    pair={'input_snapshot':input_snapshot('가람은 가장 빠르고 거리는 120km입니다.','가람의 거리는 100km입니다.')}
    rows=[None,{}, {'comparisons':None},{'comparisons':[None,pair,{'input_snapshot':{}}]}]
    assert source_dimension_audit('가람은 가장 빠른가요?',rows,[])['pairs']==[]


def test_archived_bat_heading_candidates_now_filtered_without_touching_record():
    path=ROOT/'test-results/v51-new-two-20261107/N001.json';before=path.read_bytes();r=json.loads(before)
    candidates=r['result']['answer_coverage']['retrieval'][0]['semantic_relevance']['candidate_manifest']
    assert len(candidates)==9 and all(content_runs(c['text'])==[] for c in candidates)
    assert path.read_bytes()==before


def test_archived_cheetah_records_rank_and_numeric_difference_without_new_nli():
    path=ROOT/'test-results/v51-new-two-20261107/N002.json';before=path.read_bytes();r=json.loads(before)
    c=r['result']['answer_coverage']
    audit=source_dimension_audit(r['question'],c['retrieval'],c['supplemental_research'])
    assert audit['status']=='source_values_need_review' and len(audit['pairs'])==1
    assert audit['pairs'][0]['rank_cue_in_both'] and audit['pairs'][0]['numeric_expressions_differ']
    assert original_proposition(r['question'])[0]=='치타는 육상 동물 중 가장 빠릅니다'
    assert path.read_bytes()==before


def test_graph_replaces_repair_slot_after_non_prose_without_paid_calls(monkeypatch):
    from dataclasses import replace
    from app.services.question_planning import validate_plan
    import app.graph as gm
    q='가람은 누리인가요?'
    req=validate_plan(q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})[0]
    row=ExternalEvidence(title='그림',url='https://example.org/a',text='# 가람 png',score=.5)
    calls=[];g=gm.VerificationGraph()
    monkeypatch.setattr(gm,'settings',replace(gm.settings,web_validation_enabled=True))
    monkeypatch.setattr(gm,'search_external_sources',lambda query,**kw:calls.append(query) or SimpleNamespace(items=[row],error=None,diagnostics={}))
    def never(*args):pytest.fail('No provider calls expected for pure headings')
    monkeypatch.setattr(g.llm,'select_question_sentences',never)
    initial=g._retrieve_question_evidence({'question':q,'question_intents':[req]})
    result=g._retrieve_question_evidence({**initial,'question':q,'repair_attempts':1})
    assert len(calls)==2 and '정의 분류 설명 본문' in calls[1]
    assert not result['question_evidence']
    assert result['question_retrieval'][0]['classification_search']['additional_search_requests']==0
    g.close()
