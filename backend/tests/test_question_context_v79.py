"""Offline regression for archived v78 failures. No real NLI/API inference."""
import json
from copy import deepcopy
from pathlib import Path
import pytest
from app.schemas import ExternalEvidence
from app.services.polarity_audit import original_proposition,audit_polarity
from app.services.answer_delivery import response_kind
from app.services.question_semantics import question_routing
from app.services.disambiguation import disambiguation_listing
from app.services.completion_policy import evidence_quality_reason
from app.services.semantic_selection import select_passages
from app.services.question_planning import validate_plan
from app.services.classification_relations import relation_candidates,classification_chain_context
from app.services.conclusion_research import missing_relation_search

ROOT=Path(__file__).resolve().parents[2]
RUN=ROOT/'test-results/v78-new-two-20261109'
def saved(id):return json.loads((RUN/f'{id}.json').read_bytes())
def req(q,subject,kind='classification'):
    return validate_plan(q,{'intents':[{'subject':subject,'kind':kind,'keywords':[]}]})[0]

@pytest.mark.parametrize('question,expected',[
    ('가람은 1987년에 일어났나요?','가람은 1987년에 일어났습니다'),
    ('가람은 1987년 이후에 발생했나요?','가람은 1987년 이후에 발생했습니다'),
    ('가람은 이 지역에서 설립됐나요?','가람은 이 지역에서 설립됐습니다'),
    ('가람은 1987년에 발표되었나요?','가람은 1987년에 발표되었습니다'),
    ('가람의 설립 연도는 1987년이었나요?','가람의 설립 연도는 1987년이었습니다'),
    ('가람은 다온류였나요?','가람은 다온류였습니다'),
    ('가람은 1987년에 막을 내렸나요?','가람은 1987년에 막을 내렸습니다'),
])
def test_past_normalization_keeps_the_copied_scope_and_tense(question,expected):
    value,method=original_proposition(question)
    assert value==expected
    if expected:
        assert method=='past_question_normalization_v79'
        assert response_kind(question)=='polar'
        assert question_routing(question)['kind']=='past_polar'

@pytest.mark.parametrize('question',[
    '가람은 언제 일어났나요?', '가람은 몇 년에 발생했나요?',
    '가람은 일어나지 않았나요?', '가람은 다온류가 아니었나요?',
    '가람은 그곳에 없었나요?', '가람은 성공하지 못했나요?',
    '만약 가람은 그때 발생했나요?', '가람이라면 그때 발생했나요?',
    '가람은 발생했나요, 발표됐나요?', '가람은 발생했나요 그리고 발표됐나요?',
    '왜 가람은 발생했나요?', '누가 가람을 발표했나요?',
    '가람은 발표를 안 했나요?', '가람은 성공을 못 했나요?',
    '가람은 어디에서 발생했나요?', '가람은 어떤 경우에 발생했나요?',
])
def test_ambiguous_negative_open_or_conditional_question_not_forced(question):
    assert original_proposition(question)[0] is None

@pytest.mark.parametrize('label',['neutral','supported','refuted'])
def test_archived_year_case_now_reaches_predictor_without_inventing_its_result(label):
    old=saved('N002');before=deepcopy(old);r=old['result'];q=old['question'];calls=[]
    def predictor(p,h):
        calls.append((p,h));return {'label':label,'confidence':.99}
    audit,_=audit_polarity(q,r['answer'],r['verdicts'],predictor,proposed_answer='yes')
    assert calls and all(h=='동학농민운동은 1894년에 일어났습니다' for p,h in calls)
    assert all(p==r['verdicts'][0]['evidence']['text'] for p,h in calls)
    assert audit['normalization']=='past_question_normalization_v79'
    assert audit['requires_review']==(label!='supported')
    assert audit['comparisons'][0]['raw_prediction']['label']==label and old==before

LIST='가람(伽藍)은 다온목에 속하는 동물이다.\n가람(伽藍)은 뇌에 속한 기관이다.\n가람(伽藍, garam)은 신화에 등장하는 동물이다.'
Q='가람은 누리류인가요?'

def test_aliased_homonym_listing_cannot_become_single_subject_evidence():
    assert disambiguation_listing(LIST) and evidence_quality_reason(LIST)
    data=ExternalEvidence(title='가람',url='https://www.nasa.gov/fixture',text=LIST,source_type='government',score=.8)
    rows,audit=select_passages(Q,req(Q,'가람'),[data],lambda *a:pytest.fail('Listing children must not reach selector'))
    assert not rows and audit['prefiltered'] and data.text==LIST

@pytest.mark.parametrize('text',[
    '가람은 다온목에 속하는 동물이다.',
    '가람은 다온목에 속하는 동물이다. 가람은 작은 동물이다. 가람은 숲에 사는 동물이다.',
    '가람(伽藍)은 다온목에 속하는 동물이다.\n나래(娜來)는 뇌에 속한 기관이다.\n마루(馬樓)는 신화에 등장하는 동물이다.',
    '가람(伽藍)은 다온목에 속하는 동물이다.\n가람(伽藍)은 다온목에 속하는 동물이다.\n가람(伽藍)은 다온목에 속하는 동물이다.',
])
def test_plain_explanatory_prose_is_not_a_disambiguation_listing(text):
    assert not disambiguation_listing(text)

def test_archived_homonym_source_is_blocked_before_new_polarity_comparison():
    r=saved('N001')['result'];pool=r['answer_coverage']['polarity_audit']['comparisons']
    ambiguous=next(x['input_snapshot']['premise'] for x in pool if '\n' in x['input_snapshot']['premise'])
    assert disambiguation_listing(ambiguous)
    calls=[]
    audit,_=audit_polarity('해마는 포유류인가요?',r['answer'],[],lambda *a:calls.append(a),
        proposed_answer='no',evidence_candidates=[{'text':ambiguous,'source_type':'encyclopedia','source_url':'https://ko.wikipedia.org/wiki/fixture'}])
    assert not calls and audit['requires_review']

CHAIN='가람은 분류학적으로 다온문(Daon) > 나래강(Narae) > 마루과(Maru)에 속하는 누리류입니다.'

def test_explicit_chain_is_only_a_copied_search_hint_not_transitive_proof():
    text=CHAIN;e={'id':'fixture','text':text,'source_url':'https://www.nasa.gov/fixture','source_type':'government'}
    q='가람은 소리류인가요?';before=deepcopy(e)
    a=relation_candidates(q,[e])
    assert a['frontier_terms']==['누리류'] and not a['paths'] and not a['automatic_verified']
    assert a['edges'][0]['relation']=='context_group' and a['edges'][0]['discovery_only']
    assert a['edges'][0]['quote']==text and e==before
    assert not a['edges'][0]['classification_chain_context']['subclass_edges_inferred']
    coverage={'question_conclusion':{'method':'question-conclusion-v56','question':q,
        'status':'partial_supported','requires_review':True,'supported_claims':['가람은 누리류입니다.']},
        'classification_relations':a,'polarity_audit':{'requires_review':True}}
    plan=missing_relation_search(q,req(q,'가람'),coverage)
    assert plan and plan['source_terms']==['누리류'] and not plan['answers_question'] and not plan['truth_judgment']

@pytest.mark.parametrize('text',[
    CHAIN.replace('분류학적으로','만약'),
    CHAIN.replace('속하는','속하지 않는'),
    CHAIN+' 그러나 이 분류는 잘못된 설명이다.',
    CHAIN.replace('입니다.','일 가능성이 있습니다.'),
])
def test_qualified_chain_cannot_supply_a_discovery_edge(text):
    a=relation_candidates('가람은 소리류인가요?',[{'text':text,'source_url':'https://www.nasa.gov/fixture','source_type':'government'}])
    assert not a['edges'] and not a['frontier_terms']

def test_archived_chain_supplies_frontier_without_changing_old_verdict():
    old=saved('N001');before=deepcopy(old);r=old['result']
    e=r['verdicts'][0]['evidence'];a=relation_candidates(old['question'],[e])
    assert a['frontier_terms']==['어류'] and not a['paths'] and not a['automatic_verified']
    assert a['edges'][0]['quote']==e['text'] and old==before
