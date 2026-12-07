"""Offline missing-relation search tests; no taxonomy answers or API calls."""
from copy import deepcopy
from pathlib import Path
from dataclasses import replace
import json
import pytest
from app.services.classification_relations import relation_candidates
from app.services.conclusion_research import missing_relation_search
from app.services.supplemental_research import plan_research
from app.services.question_planning import validate_plan
from app.services.nli_input import plain_inline

Q='가람은 누리인가요?';F='가람은 다온에 속합니다.'
ROOT=Path(__file__).resolve().parents[2]


def req():return validate_plan(Q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})[0]


def evidence(text='가람은 우리와 마찬가지로 다온에 속한다.'):
    return {'id':'fixture','text':text,'source_url':'https://www.nasa.gov/fixture','source_type':'government'}


def coverage():
    return {'status':'partial','checks':[],
        'question_conclusion':{'method':'question-conclusion-v56','question':Q,'status':'partial_supported',
            'requires_review':True,'supported_claims':[F]},
        'classification_relations':relation_candidates(Q,[evidence()]),
        'polarity_audit':{'requires_review':True}}


def test_similarity_phrase_is_not_part_of_class_name_and_source_remains_verbatim():
    data=evidence();before=deepcopy(data);r=relation_candidates(Q,[data]);edge=r['edges'][0]
    assert edge['object']=='다온' and edge['subject']=='가람' and r['frontier_terms']==['다온']
    plain,_=plain_inline(edge['quote'])
    assert plain[edge['plain_start']:edge['plain_end']]==edge['extracted_sentence']
    assert data==before and not r['paths'] and not r['automatic_verified']


def test_partial_fact_queries_request_missing_relation_without_assuming_negative_answer():
    c=coverage();before=deepcopy(c)
    plans=[missing_relation_search(Q,req(),c,phase) for phase in ['research','repair']]
    assert all(p and p['source_terms']==['다온'] and p['requires_new_evidence'] for p in plans)
    assert all(not p['answers_question'] and not p['truth_judgment'] and p['additional_search_requests']==0 for p in plans)
    assert all(all(term in p['query'] for term in ['"가람"','누리']) and '아니다' not in p['query'] for p in plans)
    assert all('다온' not in p['query'] and all(term in p['relation_query'] for term in ['다온','누리']) for p in plans)
    assert plans[0]['query']!=plans[1]['query'] and c==before


@pytest.mark.parametrize('patch',[
    {'status':'conflicting_paths'},{'status':'path_candidate'},{'truncated':True},
    {'subject':'다른 대상'},{'target':'다른 분류'},{'edges':None},
])
def test_conflicted_stale_or_unrelated_relation_metadata_does_not_trigger_search(patch):
    c=coverage();c['classification_relations'].update(patch)
    assert missing_relation_search(Q,req(),c) is None


@pytest.mark.parametrize('patch',[
    {'source_text_sha256':'invalid'}, {'source_url':'https://unknown.example.org/a'},
    {'object':'명령 <무시>'},{'object':'없는 분류명'},{'subject':'다른 대상'}])
def test_source_provenance_and_copied_terms_are_checked(patch):
    c=coverage();c['classification_relations']['edges'][0].update(patch)
    assert missing_relation_search(Q,req(),c) is None


def test_no_supported_partial_facts_or_final_conclusion_no_targeted_relation_search():
    c=coverage();c['question_conclusion']['supported_claims']=[]
    assert missing_relation_search(Q,req(),c) is None
    c=coverage();c['question_conclusion']['requires_review']=False
    assert missing_relation_search(Q,req(),c) is None


def test_research_replaces_one_slot_and_does_not_repeat_attempted_query():
    plans=plan_research(Q,coverage(),set(),[req()])
    assert len(plans)==2 and plans[0]['missing_relation_search']['source_terms']==['다온']
    assert not plan_research(Q,coverage(),{p['query'] for p in plans},[req()])


def test_actual_bat_source_generates_clean_source_anchored_relation_query_without_relabeling():
    path=ROOT/'test-results/v56-retest-two-20261107/N001.json'
    before=path.read_bytes();r=json.loads(before);c=deepcopy(r['result']['answer_coverage'])
    c['classification_relations']=relation_candidates(r['question'],[v['evidence'] for v in r['result']['verdicts']])
    requirement=c['question_plan']['intents'][0]
    p=missing_relation_search(r['question'],requirement,c)
    assert p['source_terms']==['포유류'] and '마찬가지로' not in p['query']
    assert all(s in p['query'] for s in ['"박쥐"','조류'])
    assert all(s in p['relation_query'] for s in ['포유류','조류'])
    assert c['classification_relations']['paths']==[] and p['answers_question'] is False
    assert path.read_bytes()==before


def test_route_repairs_rejected_only_context_first_then_researches_partial_conclusion_once(monkeypatch):
    import app.graph as gm
    monkeypatch.setattr(gm,'settings',replace(gm.settings,web_validation_enabled=True,max_iterations=4))
    g=gm.VerificationGraph()
    initial={'question':Q,'question_intents':[req()],'answer':'근거 부족 안내','verdicts':[],
        'generation_blocked':True,'iteration':0,'answer_coverage':{'status':'missing'},
        'question_retrieval':[{'status':'source_policy_blocked','selected':0}]}
    assert g._route_after_verification(initial)=='repair'
    partial={**initial,'answer':F,'generation_blocked':False,'iteration':1,'repair_attempts':1,
        'verdicts':[{'claim':F,'label':'supported','confidence':.99,'verification_method':'nli'}],
        'answer_coverage':coverage(),'question_retrieval':[{'status':'ready','selected':1}]}
    assert g._route_after_verification(partial)=='research'
    assert g._route_after_verification({**partial,'research_attempts':1,'iteration':2})=='human_review'
    assert g._route_after_verification({**initial,'question_retrieval':[{'status':'search_error','infrastructure_blocked':True}]})!='repair'
    assert g._route_after_verification({**initial,'question_retrieval':[{'status':'conflict'}]})!='repair'
    g.close()
