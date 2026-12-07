"""Direct negative evidence/discovery regressions, not factual accuracy labels."""
from copy import deepcopy
from pathlib import Path
import json
import pytest
from app.services.classification_admission import classification_admission
from app.services.polarity_audit import audit_polarity
from app.services.supplemental_research import plan_research

Q='가람은 누리인가요?'
ROOT=Path(__file__).resolve().parents[2]


@pytest.mark.parametrize('text',[
    '가람은 누리가 아니고 다온입니다.',
    '가람은 누리가 아니며 다온이다.',
    '가람은 누리에 속하지 않고 다온에 속합니다.',
    '가람은 누리에 속하지 않으며 다온에 속한다.',
    '가람은 누리로 분류되지 않고 다온으로 분류된다.',
    '가람은 누리로 분류되지 않으며 다온으로 분류됩니다.',
    '가람은 누리(Nuri)에 속하지 않고 다온(Daon)에 속합니다.',
])
def test_same_subject_explicit_negative_link_can_reach_original_nli(text):
    gate=classification_admission(Q,text)
    assert gate['confirmation_eligible'] and gate['polarity']=='negative'
    role=gate['contrast_relation']
    assert role['plain_text'][role['negative_class_start']:role['negative_class_end']]=='누리'
    assert not role['truth_judgment'] and not role['source_rewritten']
    calls=[]
    audit,_=audit_polarity(Q,'아니요.',[{'evidence':{'text':text,'source_type':'government',
        'source_url':'https://www.nasa.gov/fixture'}}],lambda p,h:calls.append((p,h)) or
        {'label':'refuted','confidence':.99},proposed_answer='no')
    assert calls==[(text,'가람은 누리입니다')]
    assert audit['status']=='confirmed_relation'


@pytest.mark.parametrize('text',[
    '만약 가람은 누리에 속하지 않고 다온에 속한다.',
    '가람은 누리에 속하지 않고 다온에 속한다고 주장한다.',
    '가람은 누리에 속하지 않고 다온에 속할 수 있다.',
    '가람은 누리에 속하지 않고 다온에 속한다. 이 분류는 철회되었다.',
    '가람의 부품은 누리에 속하지 않고 다온에 속한다.',
    '가람은 다온이며 마루는 누리에 속하지 않고 다온에 속한다.',
    '가람은 다온에 속한다.',
    '가람은 누리와 달리 다온에 속한다.',
    '가람은 누리의 모형이 아니고 다온입니다.',
])
def test_qualifiers_actor_changes_and_different_classes_are_not_negative_proof(text):
    assert not classification_admission(Q,text)['confirmation_eligible']


@pytest.mark.parametrize('text',[
    '가람은 누리가 아니라 누리입니다.',
    '가람은 누리에 속하지 않고 누리에 속합니다.',
    '가람은 누리가 아니라 누리입니다. 별칭은 따로 있다.',
    '가람은 누리가 아니라 누리(Nuri)입니다.',
])
def test_self_opposing_contrast_stays_held(text):
    gate=classification_admission(Q,text)
    assert not gate['confirmation_eligible']


@pytest.mark.parametrize('raw',[
    {'label':'neutral','confidence':.99}, {'label':'refuted','confidence':.4},
    {'label':'supported','confidence':.99}, {'label':'refuted','confidence':.99,'requires_review':True},
])
def test_negative_syntax_never_replaces_actual_nli_or_overrides_its_hold(raw):
    text='가람은 누리에 속하지 않고 다온에 속한다.'
    audit,_=audit_polarity(Q,'아니요.',[{'evidence':{'text':text,'source_type':'government',
        'source_url':'https://www.nasa.gov/fixture'}}],lambda *args:deepcopy(raw),proposed_answer='no')
    assert audit['requires_review'] and audit['verified_direct_answer']=='unconfirmed'


def actual():
    r=json.loads((ROOT/'test-results/v73-retest-two-20261108/N001.json').read_bytes())
    return r['question'],deepcopy(r['result']['answer_coverage'])


def test_actual_unconfirmed_refutation_replaces_bridge_with_original_subject_counter_search():
    question,c=actual();before=deepcopy(c);req=c['question_plan']['intents'][0]
    plans=plan_research(question,c,set(),[req])
    assert len(plans)==2
    second=plans[1]['missing_relation_search']
    assert second['query_role']=='original_membership_counterevidence'
    assert all(term in plans[1]['query'] for term in ['카멜레온','양서류'])
    assert second['direct_negation_search']['model_signal_is_truth'] is False
    assert second['answers_question'] is False and second['additional_search_requests']==0
    assert not plan_research(question,c,{p['query'] for p in plans},[req])
    assert c==before


@pytest.mark.parametrize('damage',['hash','hypothesis','source','neutral','low','nan','review','confirmation','quality'])
def test_untrusted_or_inapplicable_refutation_never_steers_counter_search(damage):
    question,c=actual();row=c['polarity_audit']['comparisons'][0]
    if damage=='hash':row['input_snapshot']['input_sha256']='bad'
    if damage=='hypothesis':
        from app.services.evidence_trace import input_snapshot
        row['input_snapshot']=input_snapshot(row['input_snapshot']['premise'],'다른 명제입니다')
    if damage=='source':row['source_url']='https://unknown.example.org/x'
    if damage=='neutral':row['raw_prediction']['label']='neutral'
    if damage=='low':row['raw_prediction']['confidence']=.4
    if damage=='nan':row['raw_prediction']['confidence']=float('nan')
    if damage=='review':row['raw_prediction']['requires_review']=True
    if damage=='confirmation':row['classification_admission']['confirmation_eligible']=True
    if damage=='quality':c['answer_quality']['requires_revision']=True
    plans=plan_research(question,c,set(),[c['question_plan']['intents'][0]])
    assert not any((p.get('missing_relation_search') or {}).get('query_role')=='original_membership_counterevidence' for p in plans)
