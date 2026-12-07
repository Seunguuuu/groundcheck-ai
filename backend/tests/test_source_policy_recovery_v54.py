"""Stage-aware offline regression: source rejection != discovery rejection."""
from pathlib import Path
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
import json
import pytest
from app.schemas import ExternalEvidence
from app.services.classification_relevance import definition_recovery_search
from app.services.question_planning import validate_plan
from app.services.search_discovery import intent_identity
from app.services.supplemental_research import plan_research
from app.services.web_corroboration import assess_web_candidates,search_other_publishers

Q='가람은 누리인가요?'
ROOT=Path(__file__).resolve().parents[2]


def req():return validate_plan(Q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})[0]


def blocked():
    return {'intent_key':intent_identity(req()),'status':'source_policy_blocked','selected':0,
        'availability':{'blocking':False,'explanatory_body_missing':False},
        'semantic_relevance':{'status':'selected','selected':1},
        'web_corroboration':{'status':'insufficient_sources','rejected':[{'reason':'community_lead_only'}]}}


def never(*args):pytest.fail('No network or NLI expected')


def test_selected_but_no_admissible_source_triggers_discovery_not_adoption():
    row=blocked();before=deepcopy(row)
    result=definition_recovery_search(Q,req(),[row])
    assert result['trigger']=='source_policy_no_admissible_evidence'
    assert result['source_policy_unchanged'] and result['additional_search_requests']==0 and not result['truth_judgment']
    assert row==before
    item=ExternalEvidence(title='질문',url='https://www.a-ha.io/questions/fixture',text='가람은 누리가 아닙니다. 가람은 다온에 속하는 장치입니다.',score=.8,source_type='web')
    admitted,audit=assess_web_candidates(Q,[item],never,allow_single=True)
    assert not admitted and audit['rejected'][0]['reason']=='community_lead_only'


@pytest.mark.parametrize('patch',[
    {'selected':1}, {'infrastructure_blocked':True}, {'availability':{'blocking':True}},
    {'semantic_relevance':{'status':'failed','selected':1}},
    {'web_corroboration':{'status':'failed'}}, {'web_corroboration':{'status':'conflict'}},
    {'intent_key':'different-requirement'}, {'status':'conflict'}, {'status':'selection_error'},
])
def test_errors_conflicts_and_other_requirements_do_not_enable_discovery(patch):
    assert definition_recovery_search(Q,req(),[{**blocked(),**patch}]) is None


def test_new_source_research_has_one_slot_and_attempted_query_is_not_replanned():
    coverage={'status':'missing','checks':[],'retrieval':[blocked()]}
    result=plan_research(Q,coverage,set(),[req()])
    assert len(result)==1 and result[0]['relevance_recovery']['source_policy_unchanged']
    assert not plan_research(Q,coverage,{result[0]['query']},[req()])


def test_actual_bat_initial_source_policy_block_is_now_handled_without_mutating_record():
    path=ROOT/'test-results/v53-retest-two-20261107/N001.json'
    before=path.read_bytes();record=json.loads(before)
    initial=record['result']['revision_history'][0]['answer_coverage']
    requirement=initial['question_plan']['intents'][0]
    assert initial['retrieval'][0]['status']=='source_policy_blocked'
    assert initial['retrieval'][0]['semantic_relevance']['selected']==1
    result=definition_recovery_search(record['question'],requirement,initial['retrieval'],'research')
    assert result and result['trigger']=='source_policy_no_admissible_evidence'
    assert all(s in result['query'] for s in ['박쥐','조류','원출처'])
    assert path.read_bytes()==before


def test_other_publisher_adapter_keeps_excluding_rejected_publisher(monkeypatch):
    import app.services.tavily_search as module
    calls=[]
    monkeypatch.setattr(module,'search_tavily',lambda q,n,**kw:calls.append((q,n,kw)) or module.TavilyResult())
    item=ExternalEvidence(title='질문',url='https://www.a-ha.io/questions/fixture',text='가람은 누리가 아닙니다.',score=.5,source_type='web')
    result=search_other_publishers('가람 누리 정의 분류 원출처 설명',[item])
    assert len(calls)==1 and calls[0][2]['exclude_domains']==['a-ha.io']
    assert result.diagnostics['excluded_publisher_groups']==['a-ha.io']


def test_sequential_graph_initial_rejection_then_other_source_research(monkeypatch):
    import app.graph as gm
    g=gm.VerificationGraph();calls=[]
    community='가람은 누리가 아닙니다. 가람은 다온에 속하는 장치입니다.'
    original=ExternalEvidence(title='질문',url='https://www.a-ha.io/questions/fixture',text=community,score=.8,source_type='web')
    official='가람은 누리가 아닙니다. 이 분류는 가람의 장치 유형에 대한 공식 설명입니다.'
    replacement=ExternalEvidence(title='공식 설명',url='https://www.nasa.gov/fixture',text=official,score=.8,source_type='government')
    monkeypatch.setattr(gm,'settings',replace(gm.settings,web_validation_enabled=True))
    monkeypatch.setattr(gm,'balanced_policy',lambda:True)
    monkeypatch.setattr(gm,'search_external_sources',lambda query,**kw:calls.append(('initial',query)) or SimpleNamespace(items=[original],error=None,diagnostics={}))
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda q,r,spans:[0])
    monkeypatch.setattr(g.nli,'compare_sources',never)
    monkeypatch.setattr(g.llm,'generate',lambda q,e:'가람은 누리가 아닙니다.')
    base={'question':Q,'question_intents':[req()],'answer':'근거 부족 안내'}
    first=g._retrieve_question_evidence(base)
    row=first['question_retrieval'][0]
    assert row['status']=='source_policy_blocked' and row['semantic_relevance']['selected']==1
    assert not first['question_evidence'] and not first['provisional_evidence']
    def other(query,leads):
        calls.append(('other',query))
        assert len(leads)==1 and leads[0].url==original.url
        assert all(t in query for t in ['가람','누리','원출처'])
        return SimpleNamespace(items=[replacement],error=None,diagnostics={})
    monkeypatch.setattr(gm,'search_other_publishers',other)
    coverage={'status':'missing','checks':[],'retrieval':first['question_retrieval']}
    result=g._research({**base,**first,'answer_coverage':coverage})
    assert [c[0] for c in calls]==['initial','other']
    assert [e['source_url'] for e in result['question_evidence']]==[replacement.url]
    assert not result['provisional_evidence']
    assert result['supplemental_research'][0]['relevance_recovery']['trigger']=='source_policy_no_admissible_evidence'
    assert row['status']=='source_policy_blocked' and row['selected']==0
    g.close()


def test_research_returning_another_community_does_not_generate_or_adopt(monkeypatch):
    import app.graph as gm
    g=gm.VerificationGraph();calls=[]
    original=ExternalEvidence(title='질문',url='https://www.a-ha.io/questions/fixture',
        text='가람은 누리가 아닙니다. 가람은 다온에 속하는 장치입니다.',score=.8,source_type='web')
    monkeypatch.setattr(gm,'settings',replace(gm.settings,web_validation_enabled=True))
    monkeypatch.setattr(gm,'balanced_policy',lambda:True)
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda *args:[0])
    monkeypatch.setattr(g.llm,'generate',never)
    monkeypatch.setattr(g.nli,'compare_sources',never)
    monkeypatch.setattr(gm,'search_other_publishers',lambda query,leads:calls.append(query) or SimpleNamespace(items=[original],error=None,diagnostics={}))
    state={'question':Q,'question_intents':[req()],'answer':'근거 부족 안내',
        'question_evidence':[],'web_lead_candidates':[{'intent_key':intent_identity(req()),'item':original.model_dump()}],
        'answer_coverage':{'status':'missing','checks':[],'retrieval':[blocked()]}}
    result=g._research(state)
    assert len(calls)==1 and not result['question_evidence'] and not result['provisional_evidence']
    assert result['answer']==state['answer']
    assert result['supplemental_research'][0]['web_corroboration']['rejected'][0]['reason']=='community_lead_only'
    g.close()
