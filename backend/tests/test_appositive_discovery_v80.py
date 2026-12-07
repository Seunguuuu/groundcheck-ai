"""Discovery-only copied apposition contexts. No paid calls or model gold."""
from copy import deepcopy
from pathlib import Path
import json
import pytest
from app.services.classification_relations import relation_candidates,appositive_membership_context
from app.services.classification_admission import classification_admission
from app.services.conclusion_research import missing_relation_search
from app.services.question_planning import validate_plan
from app.services.supplemental_research import plan_research

Q='가람은 누리류인가요?'
TEXT='가람(伽藍, 학명: Garam maru)은 이 지역의 움직이지 못하는 장치로, 다온과에 속하는 종류이다.'
URL='https://www.nasa.gov/fixture'
def evidence(text=TEXT):return {'id':'fixture','text':text,'source_url':URL,'source_type':'government'}
def req():return validate_plan(Q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})[0]
def coverage(q=Q,source=None):
    source=source or evidence()
    return {'status':'partial','checks':[],
        'question_conclusion':{'method':'question-conclusion-v56','question':q,
            'status':'partial_supported','requires_review':True,'supported_claims':['가람은 다온과에 속하는 종류입니다.']},
        'classification_relations':relation_candidates(q,[source]),
        'polarity_audit':{'status':'unconfirmed','requires_review':True}}

def test_copied_membership_is_only_a_search_frontier_with_whole_parent():
    item=evidence();before=deepcopy(item);a=relation_candidates(Q,[item])
    assert a['frontier_terms']==['다온과'] and not a['paths'] and not a['automatic_verified']
    assert a['edges'][0]['quote']==TEXT and a['edges'][0]['discovery_only']
    assert a['edges'][0]['relation']=='context_group' and item==before
    binding=a['edges'][0]['appositive_membership_context']
    assert TEXT[binding['class_start']:binding['class_end']]=='다온과'
    assert binding['copied_description']=='이 지역의 움직이지 못하는 장치로'

def test_search_plan_changes_direction_without_answer_or_new_request_permission():
    c=coverage();plan=missing_relation_search(Q,req(),c)
    assert plan and '다온과' in plan['source_terms'] and not plan['answers_question']
    assert plan['additional_search_requests']==0 and plan['source_provenance'][0]['discovery_only']
    plans=plan_research(Q,c,set(),[req()])
    assert len(plans)==2 and all(p['missing_relation_search'] for p in plans)
    assert plans[0]['query']==plan['query'] and plans[1]['query']==plan['relation_query']
    assert not classification_admission(Q,TEXT)['confirmation_eligible']

@pytest.mark.parametrize('text',[
    TEXT.replace('장치로,','장치로, 나래는'),
    TEXT.replace('다온과에 속하는','다온과에 속하지 않는'),
    TEXT.replace('종류이다.','부품이다.'),
    TEXT.replace('이 지역의','만약 이 지역의'),
    TEXT.replace('종류이다.','종류라고 추측된다.'),
    TEXT+' 그러나 이 분류는 잘못된 설명이다.',
    TEXT.replace('다온과','다온과 또는 마루과'),
    TEXT+' 이 분류는 철회되었다.',
    TEXT+' 이 설명은 정정되었다.',
    TEXT.replace('이 지역의','과거 이 지역의'),
])
def test_unbound_or_qualified_parent_cannot_add_frontier(text):
    assert not relation_candidates(Q,[evidence(text)])['frontier_terms']

@pytest.mark.parametrize('text',[
    '가람은 다온과에 속하는 종류이다.', # Existing finite parser, not apposition.
    '가람은 이 지역에서 움직이는 장치이다.',
    '가람은 다온으로 만들어졌다.',
    '가람은 다온과에 속하는 종류인가요?',
])
def test_no_guessing_membership_from_other_sentence_forms(text):
    assert appositive_membership_context(text) is None

def test_web_and_metadata_contexts_do_not_gain_trusted_frontiers():
    assert not relation_candidates(Q,[{**evidence(),'source_type':'web','source_url':'https://unknown.example.org/a'}])['edges']
    assert not relation_candidates(Q,[{**evidence(),'content_kind':'snippet'}])['edges']

def test_archived_ostrich_source_supplies_hint_but_no_class_exclusion():
    path=Path(__file__).resolve().parents[2]/'test-results/v79-new-two-20261109/N001.json'
    original=path.read_bytes();old=json.loads(original);r=old['result'];q=old['question']
    source=r['verdicts'][0]['evidence'];a=relation_candidates(q,[source])
    assert a['frontier_terms']==['타조과'] and not a['paths'] and not a['automatic_verified']
    assert a['edges'][0]['quote']==source['text'] and path.read_bytes()==original
    c=coverage(q,source);requirement=r['answer_coverage']['question_plan']['intents'][0]
    plan=missing_relation_search(q,requirement,c)
    assert plan and '타조과' in plan['source_terms'] and not plan['truth_judgment']
    assert not classification_admission(q,source['text'])['confirmation_eligible']
