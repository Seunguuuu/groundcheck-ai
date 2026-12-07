"""Question relevance recovery is search control, never truth or NLI success."""
from copy import deepcopy
from pathlib import Path
from dataclasses import replace
from types import SimpleNamespace
import json
import pytest
from app.schemas import ExternalEvidence
from app.services.classification_relevance import definition_recovery_search
from app.services.supplemental_research import plan_research
from app.services.question_planning import validate_plan
from app.services.search_discovery import intent_identity
from app.services.completion_policy import evidence_quality_reason
from app.services.passage_quality import content_runs

Q='가람은 누리인가요?'
ROOT=Path(__file__).resolve().parents[2]


def req():
    return validate_plan(Q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})[0]


def missing(r=None):
    return {'intent_key':intent_identity(r or req()),'status':'insufficient','selected':0,
        'availability':{'blocking':False,'explanatory_body_missing':False,'explanatory_body_passages':4},
        'semantic_relevance':{'status':'held','selected':0,'candidates':24}}


def test_irrelevant_prose_can_trigger_recovery_even_when_explanations_exist():
    row=missing();before=deepcopy(row)
    plans=[definition_recovery_search(Q,req(),[row],phase) for phase in ['research','repair']]
    assert all(p['trigger']=='no_question_relevant_passages' and not p['truth_judgment'] for p in plans)
    assert all(p['additional_search_requests']==0 for p in plans)
    assert plans[0]['query']!=plans[1]['query'] and row==before
    assert all('가람' in p['query'] and '누리' in p['query'] for p in plans)


@pytest.mark.parametrize('patch',[
    {'status':'source_policy_blocked'}, {'status':'conflict'}, {'selected':1},
    {'infrastructure_blocked':True}, {'availability':{'blocking':True,'explanatory_body_missing':True}},
    {'semantic_relevance':{'status':'failed','selected':0}},
    {'intent_key':'another-requirement'}, {'semantic_relevance':{'status':'selected','selected':1}},
])
def test_recovery_does_not_cross_failures_retained_evidence_or_requirements(patch):
    assert definition_recovery_search(Q,req(),[{**missing(),**patch}]) is None


def test_research_replaces_one_query_and_respects_attempted_set():
    coverage={'status':'missing','checks':[],'retrieval':[missing()]}
    plans=plan_research(Q,coverage,set(),[req()])
    assert len(plans)==1 and plans[0]['relevance_recovery']['trigger']=='no_question_relevant_passages'
    assert not plan_research(Q,coverage,{plans[0]['query']},[req()])


@pytest.mark.parametrize('caption',['가람 날개의 구조.','가람과 연관된 캐릭터','가람 캐릭터 목록'])
def test_noun_only_captions_are_not_evidence(caption):
    assert content_runs(caption)==[] and evidence_quality_reason(caption)


@pytest.mark.parametrize('fact',['가람 날개의 구조는 내부 골격으로 설명됩니다.',
    '가람과 연관된 캐릭터는 누리입니다.', '가람의 구조는 전원이 없으면 유지되지 않습니다.'])
def test_predicates_with_caption_words_conditions_and_negation_survive(fact):
    assert content_runs(fact)==[fact] and evidence_quality_reason(fact) is None


def test_archived_bat_missing_question_relevance_now_triggers_repair_without_mutation():
    path=ROOT/'test-results/v52-retest-two-20261107/N001.json'
    before=path.read_bytes();record=json.loads(before);coverage=record['result']['answer_coverage']
    intent=coverage['question_plan']['intents'][0]
    plan=definition_recovery_search(record['question'],intent,coverage['retrieval'])
    assert plan and plan['trigger']=='no_question_relevant_passages'
    assert plan['query']!='박쥐 조류 분류 관계 원문'
    assert all(s in plan['query'] for s in ['박쥐','조류','본문'])
    assert path.read_bytes()==before


def test_completed_cheetah_question_does_not_use_classification_recovery():
    path=ROOT/'test-results/v52-retest-two-20261107/N002.json'
    raw=path.read_bytes();record=json.loads(raw);c=record['result']['answer_coverage']
    assert not plan_research(record['question'],c,set(),c['question_plan']['intents'])
    assert path.read_bytes()==raw


def test_graph_repair_replaces_query_despite_unrelated_prose(monkeypatch):
    import app.graph as gm
    g=gm.VerificationGraph();calls=[]
    monkeypatch.setattr(gm,'settings',replace(gm.settings,web_validation_enabled=True))
    body='가람은 옛 이야기에서 상징으로 등장한 대상입니다.'
    item=ExternalEvidence(title='설명',url='https://example.org/a',text=body,score=.5)
    monkeypatch.setattr(gm,'search_external_sources',lambda query,**kw:calls.append(query) or SimpleNamespace(items=[item],error=None,diagnostics={}))
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda *args:[])
    state={'question':Q,'question_intents':[req()]}
    first=g._retrieve_question_evidence(state)
    assert first['question_retrieval'][0]['availability']['explanatory_body_missing'] is False
    second=g._retrieve_question_evidence({**state,**first,'repair_attempts':1})
    assert len(calls)==2 and calls[0]!=calls[1] and '정의 분류 설명 본문' in calls[1]
    assert not second['question_evidence'] and second['question_retrieval'][0]['classification_search']['trigger']=='no_question_relevant_passages'
    g.close()
