"""Bounded syntax regressions. No paid calls, taxonomy answers, or new gold labels."""
from copy import deepcopy
from pathlib import Path
import json
import pytest
from app.services.classification_admission import classification_admission
from app.services.classification_aliases import alias_guard_scope
from app.services.polarity_audit import audit_polarity
from app.services.question_planning import validate_plan
from app.services.supplemental_research import plan_research
from app.services.classification_relations import relation_candidates
from app.services.conclusion_research import missing_relation_search

ROOT=Path(__file__).resolve().parents[2]
Q='가람은 누리류인가요?'


@pytest.mark.parametrize('subject,target,body',[
    ('가람','누리류','다온목에 속하는 누리류의 동물이다.'),
    ('마루','다온군','다온군의 생물입니다.'),
    ('이든','새봄과','새봄과의 식물이다.'),
])
def test_taxonomic_modifier_is_bound_without_a_named_answer_dictionary(subject,target,body):
    question=f'{subject}은 {target}인가요?';text=f'{subject}은 {body}'
    gate=classification_admission(question,text)
    assert gate['confirmation_eligible'] and gate['polarity']=='positive'
    role=gate['taxonomic_nominal']
    assert role['plain_text'][role['class_start']:role['class_end']]==target
    assert role['requires_nli'] and not role['truth_judgment'] and not role['source_rewritten']


@pytest.mark.parametrize('body',[
    '누리류의 먹이이다.','누리류의 사진이다.','누리류의 부품이다.','누리류의 동물 모형이다.',
    '누리류의 동물로 알려져 있다.','누리류의 동물일 수 있다.',
    '누리류의 동물이다. 하지만 이 분류는 잘못되었다.',
    '누리류의 동물이라고 주장한다.','누리류의 일부 동물이다.',
    '누리류의 동물이 아니다.','다온의 누리류의 동물이다.',
    '다온이며 마루는 누리류의 동물이다.',
])
def test_possession_parts_reporting_and_qualifiers_never_gain_nominal_permission(body):
    gate=classification_admission(Q,'가람은 '+body)
    assert not gate['confirmation_eligible']


def test_arbitrary_possessor_is_not_a_taxonomic_class():
    assert not classification_admission('가람은 사람인가요?','가람은 사람의 동물이다.')['confirmation_eligible']


@pytest.mark.parametrize('alias',[
    '(영어: Garam 또는 Garamus)','(학명: Garamus major)',
    '(프랑스어: Garam 혹은 Garamus)',
])
def test_labelled_name_alternatives_are_not_body_disjunctions(alias):
    text='가람'+alias+'은 누리류이다.'
    gate=classification_admission(Q,text)
    assert gate['confirmation_eligible']
    _,scope=alias_guard_scope(text)
    assert scope['metadata_spans'] and not scope['nli_premise_changed']
    for span in scope['metadata_spans']:assert text[span['start']:span['end']]==span['text']
    calls=[]
    audit,_=audit_polarity(Q,'예.',[{'evidence':{'text':text,'source_type':'government',
        'source_url':'https://www.nasa.gov/fixture'}}],
        lambda p,h:calls.append((p,h)) or {'label':'supported','confidence':.99},proposed_answer='yes')
    assert calls==[(text,'가람은 누리류입니다')]
    assert audit['status']=='confirmed_relation'


@pytest.mark.parametrize('text',[
    '가람(영어: Garam 또는 Garamus)은 누리류 또는 다온류이다.',
    '만약 가람(영어: Garam 또는 Garamus)은 누리류이다.',
    '가람(영어: hypothetical Garam)은 누리류이다.',
    '가람(영어: Garam if needed)은 누리류이다.',
    '가람(영어: 모형)은 누리류이다.',
    '가람(가상의 예시)은 누리류이다.',
    '가람(영어: Garam 또는 Garamus)은 누리류이다. 이 분류는 철회되었다.',
])
def test_alias_mask_does_not_remove_actual_body_conditions(text):
    assert not classification_admission(Q,text)['confirmation_eligible']


def test_actual_pangolin_replay_uses_archived_predictions_not_new_inference():
    path=ROOT/'test-results/v72-paid-retest-two-20261108/N002.json'
    before=path.read_bytes();r=json.loads(before);saved=r['result'];c=saved['answer_coverage']
    lookup={(p['input_snapshot']['premise'],p['input_snapshot']['hypothesis']):p['raw_prediction']
        for p in c['polarity_audit']['comparisons']}
    candidates=[{'text':p,'source_url':next(iter(saved['verdicts']))['evidence']['source_url'],
        'source_type':'encyclopedia'} for p,h in lookup]
    calls=[]
    def predict(p,h):calls.append((p,h));return deepcopy(lookup[p,h])
    audit,_=audit_polarity(r['question'],saved['answer'],deepcopy(saved['verdicts']),predict,
        proposed_answer='yes',evidence_candidates=candidates)
    assert audit['status']=='confirmed_relation' and audit['verified_direct_answer']=='yes'
    assert len(calls)==2 and path.read_bytes()==before
    assert audit['comparisons'][0]['classification_admission']['confirmation_eligible']
    # The longer parent also contains unrelated taxonomy counts; keep its
    # old observation-only role instead of broadening permission to all prose.
    assert not audit['comparisons'][1]['classification_admission']['confirmation_eligible']


def test_actual_chameleon_alias_can_be_observed_but_cannot_prove_class_exclusion():
    path=ROOT/'test-results/v72-paid-retest-two-20261108/N001.json'
    before=path.read_bytes();r=json.loads(before);text=r['result']['verdicts'][0]['evidence']['text']
    gate=classification_admission(r['question'],text)
    assert gate['eligible'] and not gate['confirmation_eligible']
    assert gate['alias_scope']['metadata_spans']
    assert path.read_bytes()==before


def test_repair_queries_seek_both_membership_directions_without_extra_slots():
    question='가람은 누리인가요?'
    req=validate_plan(question,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})[0]
    item={'text':'가람은 다온에 속합니다.','source_url':'https://www.nasa.gov/fixture','source_type':'government'}
    coverage={'status':'partial','question_conclusion':{'method':'question-conclusion-v56','question':question,
        'status':'partial_supported','requires_review':True,'supported_claims':['가람은 다온에 속합니다.']},
        'classification_relations':relation_candidates(question,[item]),'polarity_audit':{'requires_review':True}}
    before=deepcopy(coverage);plan=missing_relation_search(question,req,coverage,'repair')
    assert '소속 비소속' in plan['query'] and '배타 관계' in plan['relation_query']
    assert plan['query_budget']==2 and plan['additional_search_requests']==0
    assert not plan['answers_question'] and not plan['synthetic_premise_allowed']
    queries=plan_research(question,coverage,set(),[req])
    assert len(queries)==2 and not plan_research(question,coverage,{p['query'] for p in queries},[req])
    assert coverage==before
