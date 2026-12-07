"""Offline routing and source-linked parsing regression, not live accuracy."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import json
import pytest
from app.services.classification_relations import relation_candidates
from app.services.conclusion_research import missing_relation_search
from app.services.question_planning import validate_plan
from app.services.nli_input import plain_inline

Q='가람은 누리인가요?'
BODY='가람은 다온 가운데 마루에 속하는 대상의 총칭이다.'


def requirement():
    return validate_plan(Q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})[0]


def evidence(text=BODY):
    return {'id':'fixture','text':text,'source_url':'https://www.nasa.gov/fixture','source_type':'government'}


def initial():
    return {'question':Q,'question_intents':[requirement()],'answer':'근거 부족 안내',
        'verdicts':[],'generation_blocked':True,'iteration':0,'answer_coverage':{'status':'missing'},
        'question_retrieval':[{'status':'insufficient','selected':0,
            'availability':{'blocking':False,'explanatory_body_missing':False},
            'semantic_relevance':{'status':'held','selected':0,'candidates':24}}]}


def test_compound_definition_separates_membership_and_context_without_inference():
    item=evidence();before=deepcopy(item);audit=relation_candidates(Q,[item])
    assert [(e['relation'],e['object']) for e in audit['edges']]==[
        ('member_of','마루'),('context_group','다온')]
    assert audit['frontier_terms']==['마루','다온'] and not audit['paths']
    for edge in audit['edges']:
        plain,_=plain_inline(edge['quote'])
        assert plain[edge['plain_start']:edge['plain_end']]==edge['extracted_sentence']
        assert edge['discovery_only']==(edge['relation']=='context_group')
    assert item==before and not audit['truth_judgment']
    # Context cannot itself become a positive membership path.
    assert not relation_candidates('가람은 다온인가요?',[item])['paths']
    assert relation_candidates('가람은 마루인가요?',[item])['paths'][0]['relation']=='positive_path_candidate'


@pytest.mark.parametrize('prefix',['만약 ','가정하자면 ','누군가는 주장했다. '])
def test_unsafe_group_definition_is_not_adopted(prefix):
    # Separate attributed prose is not silently joined to a factual definition.
    text=(prefix+BODY) if prefix!='누군가는 주장했다. ' else '가람은 다온 가운데 마루에 속하는 대상이라고 주장했다.'
    assert not relation_candidates(Q,[evidence(text)])['edges']


def test_context_terms_only_drive_bounded_discovery_with_provenance():
    relations=relation_candidates(Q,[evidence()])
    coverage={'question_conclusion':{'method':'question-conclusion-v56','question':Q,
        'status':'partial_supported','requires_review':True,'supported_claims':['가람은 마루에 속한다.']},
        'classification_relations':relations}
    before=deepcopy(coverage);plan=missing_relation_search(Q,requirement(),coverage)
    assert plan['source_terms']==['마루','다온'] and plan['additional_search_requests']==0
    assert plan['source_provenance'][1]['discovery_only'] is True
    assert not plan['truth_judgment'] and not plan['answers_question'] and coverage==before
    coverage['classification_relations']['edges'][1]['source_text_sha256']='invalid'
    assert missing_relation_search(Q,requirement(),coverage)['source_terms']==['마루']


@pytest.mark.parametrize('selection',['held','no_candidates'])
def test_zero_selection_repairs_first_without_consuming_research(monkeypatch,selection):
    import app.graph as gm
    monkeypatch.setattr(gm,'settings',replace(gm.settings,web_validation_enabled=True,max_iterations=4))
    g=gm.VerificationGraph()
    try:
        state=initial();state['question_retrieval'][0]['semantic_relevance']['status']=selection
        before=deepcopy(state)
        assert g._route_after_verification(state)=='repair' and state==before
        assert g._route_after_verification({**state,'repair_attempts':1})!='repair'
        assert g._route_after_verification({**state,'iteration':4})!='repair'
    finally:g.close()


@pytest.mark.parametrize('patch',[
    {'infrastructure_blocked':True}, {'status':'selection_error'},
    {'status':'conflict'}, {'semantic_relevance':{'status':'failed','selected':0}},
])
def test_failures_and_conflicts_are_not_promoted_to_priority_repair(monkeypatch,patch):
    import app.graph as gm
    monkeypatch.setattr(gm,'settings',replace(gm.settings,web_validation_enabled=True,max_iterations=4))
    g=gm.VerificationGraph()
    try:
        state=initial();state['question_retrieval'][0].update(patch)
        # For selector failure, mark the processing failure as production does.
        if patch.get('semantic_relevance',{}).get('status')=='failed':
            state['question_retrieval'][0]['status']='selection_error'
        assert g._route_after_verification(state)!='repair'
    finally:g.close()


def test_archived_v57_source_now_yields_specific_and_context_terms_without_modifying_record():
    path=Path(__file__).resolve().parents[2]/'test-results/v57-retest-two-20261107/N001.json'
    raw=path.read_bytes();record=json.loads(raw);result=record['result']
    audit=relation_candidates(record['question'],[v['evidence'] for v in result['verdicts']])
    assert [(e['relation'],e['object']) for e in audit['edges']]==[
        ('member_of','박쥐목'),('context_group','포유류')]
    coverage=deepcopy(result['answer_coverage']);coverage['classification_relations']=audit
    plan=missing_relation_search(record['question'],coverage['question_plan']['intents'][0],coverage)
    assert plan['source_terms']==['박쥐목','포유류'] and not audit['paths']
    assert path.read_bytes()==raw
