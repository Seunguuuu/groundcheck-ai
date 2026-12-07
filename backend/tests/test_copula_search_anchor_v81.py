"""Copied lexical heads for discovery only, not taxonomy/exclusion claims."""
from copy import deepcopy
from pathlib import Path
import json
import pytest
from app.services.classification_relations import relation_candidates,apposition_search_head
from app.services.conclusion_research import missing_relation_search
from app.services.question_planning import validate_plan
from app.services.supplemental_research import plan_research

Q='가람은 누리류인가요?'
TEXT='가람은 이 지역의 움직이지 못하는 장치로, 다온과에 속하는 종류이다.'
def setup(text=TEXT,q=Q,subject='가람'):
    evidence={'id':'fixture','text':text,'source_url':'https://www.nasa.gov/fixture','source_type':'government'}
    relations=relation_candidates(q,[evidence])
    requirement=validate_plan(q,{'intents':[{'subject':subject,'kind':'classification','keywords':[]}]})[0]
    coverage={'status':'partial','checks':[],
        'question_conclusion':{'method':'question-conclusion-v56','question':q,'status':'partial_supported',
            'requires_review':True,'supported_claims':['확인된 사실 문장']},
        'classification_relations':relations,'polarity_audit':{'status':'unconfirmed','requires_review':True}}
    return relations,requirement,coverage

def test_modified_nominal_head_is_a_copied_query_hint_with_parent_retained():
    relations,req,coverage=setup();before=deepcopy(coverage);edge=relations['edges'][0]
    head=apposition_search_head(edge)
    assert head['text']=='장치' and edge['extracted_sentence'][head['start']:head['end']]=='장치'
    plan=missing_relation_search(Q,req,coverage)
    assert plan['source_terms']==['장치','다온과'] and '"장치"' in plan['relation_query']
    assert edge['quote']==TEXT and not relations['paths'] and not relations['automatic_verified']
    assert not plan['answers_question'] and not plan['synthetic_premise_allowed']
    assert coverage==before and plan['source_provenance'][0]['search_anchor_role']=='copied_copula_head'

@pytest.mark.parametrize('ending,word',[
    ('기계로','기계'),('장치로','장치'),('구조물로','구조물'),('대상으로','대상'),
])
def test_particle_is_not_accidentally_included_in_copied_head(ending,word):
    relations,req,c=setup(TEXT.replace('장치로',ending))
    assert apposition_search_head(relations['edges'][0])['text']==word

def test_untrusted_hint_metadata_is_ignored_and_source_is_reparsed():
    relations,req,c=setup();edge=relations['edges'][0]
    edge['appositive_membership_context']['copula_head']['text']='정답사전'
    assert apposition_search_head(edge)['text']=='장치'
    assert missing_relation_search(Q,req,c)['source_terms']==['장치','다온과']

@pytest.mark.parametrize('change',[
    {'subject':'나래'}, {'object':'마루과'}, {'extracted_sentence':'다른 문장이다.'},
    {'source_text_sha256':'0'*64}, {'relation':'member_of'},
])
def test_wrong_source_binding_cannot_steer_new_copular_anchor(change):
    relations,_,_=setup();edge={**relations['edges'][0],**change}
    assert apposition_search_head(edge) is None

def test_query_anchor_does_not_grant_source_or_model_permissions():
    relations,req,c=setup();plans=plan_research(Q,c,set(),[req])
    assert len(plans)==2 and '"장치"' in plans[1]['query']
    assert all(not p['missing_relation_search']['answers_question'] for p in plans)
    c['polarity_audit']['status']='conflict'
    assert missing_relation_search(Q,req,c) is None

def test_actual_v80_record_changes_relation_search_only_and_remains_unconfirmed():
    path=Path(__file__).resolve().parents[2]/'test-results/v80-retest-one-20261109/N001.json'
    raw=path.read_bytes();old=json.loads(raw);r=old['result'];q=old['question']
    c=deepcopy(r['answer_coverage']);c['classification_relations']=relation_candidates(q,[r['verdicts'][0]['evidence']])
    req=r['answer_coverage']['question_plan']['intents'][0];plan=missing_relation_search(q,req,c)
    assert plan['source_terms']==['새','타조과'] and '"새" "포유류"' in plan['relation_query']
    assert not c['classification_relations']['paths'] and not plan['answers_question']
    assert r['answer_coverage']['polarity_audit']['status']=='unconfirmed' and path.read_bytes()==raw
