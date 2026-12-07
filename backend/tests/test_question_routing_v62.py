"""Shared question routing, source scope and naming-link adversarial tests."""
from pathlib import Path
from copy import deepcopy
import json
import pytest
from app.services.classification_relevance import classification_terms,classification_evidence
from app.services.polarity_audit import audit_polarity

ROOT=Path(__file__).resolve().parents[2]
RANK_Q='가람은 태양계에서 가장 큰 위성인가요?'
RANK_TEXT='가람은 태양계의 위성들 중 가장 크다.'
GROUP_TEXT='다온목 또는 마루목(Maru)은 누리의 한 목이며, 이 목에 속하는 동물들을 가람(Garam)이라고 한다.'


def verdict(text):return {'evidence':{'id':'fixture','text':text,'source_url':'https://www.nasa.gov/fixture','source_type':'government','score':1.}}


def test_copular_superlative_is_not_reparsed_as_a_class_name():
    assert classification_terms(RANK_Q) is None
    assert classification_terms('가람은 누리인가요?')==('가람','누리')


def test_ranked_original_proposition_is_checked_without_dropping_universe_or_property():
    calls=[]
    audit,_=audit_polarity(RANK_Q,RANK_TEXT,[verdict(RANK_TEXT)],
        lambda p,h:calls.append((p,h)) or {'label':'supported','confidence':.99},proposed_answer='yes')
    assert calls==[(RANK_TEXT,'가람은 태양계에서 가장 큰 위성입니다')]
    assert audit['status']=='confirmed_relation' and audit['question_routing']['kind']=='ranked_attribute'


@pytest.mark.parametrize('text',[
    '가람은 목성의 위성들 중 가장 크다.',
    '가람은 태양계에서 가장 큰 행성이다.',
    '가람은 태양계의 위성들 중 가장 밝다.',
    '다른가람은 태양계의 위성들 중 가장 크다.',
    '가람은 지역의 위성 중 가장 크다. 태양계의 위성도 연구한다.',
    '가람은 태양계의 작은 위성이다. 마루는 위성 중 가장 크다.',
    '가람은 태양계에서 연구한다, 마루는 위성 중 가장 크다.',
    '가람은 태양계의 위성 부품들 중 가장 크다.',
    '가람은 목성의 위성 중 가장 크며 태양계에서도 관찰한다.',
    '가람은 태양계의 위성들 중 가장 크다(hypothetical).',
    '“가람은 태양계의 위성들 중 가장 크다”라는 설명은 오해다.',
])
def test_rank_scope_mismatch_does_not_reach_nli(text):
    def never(*args):pytest.fail('Mismatched comparison universe/attribute must stay held')
    audit,_=audit_polarity(RANK_Q,'별도 사실',[verdict(text)],never,proposed_answer='yes')
    assert audit['requires_review'] and not audit['comparisons']


def test_explicit_group_definition_and_same_group_naming_can_reach_nli():
    parsed=classification_evidence('가람은 누리인가요?',GROUP_TEXT)
    assert parsed['direct'] and parsed['polarity']=='positive' and parsed['requires_nli']
    assert parsed['syntax']=='named-group-members-v62'
    assert parsed['text']==GROUP_TEXT and not parsed['truth_judgment']


@pytest.mark.parametrize('text',[
    GROUP_TEXT.replace('이 목에','이 과에'),
    GROUP_TEXT.replace('한 목이며','한 부품이며').replace('이 목에','이 부품에'),
    GROUP_TEXT.replace('가람(Garam)','다른가람(Garam)'),
    GROUP_TEXT.replace('누리의','다른분류의'),
    GROUP_TEXT.replace('한 목이며','한 목이라고 주장하며'),
    '만약 '+GROUP_TEXT,
    GROUP_TEXT+' 그러나 이 설명은 가상 모형에만 적용된다.',
    GROUP_TEXT.replace('동물들을','일부동물들을'),
    '연구팀은 '+GROUP_TEXT,
    '가람은 누리라고 주장한다.',
])
def test_naming_link_must_be_explicit_unqualified_and_same_group(text):
    assert not classification_evidence('가람은 누리인가요?',text)['direct']


@pytest.mark.parametrize('case_id',['N001','N002'])
def test_archived_v61_cases_can_be_evaluated_without_rewriting_sources_or_assuming_success(case_id):
    file=ROOT/f'test-results/v61-new-two-20261107/{case_id}.json'
    before=file.read_bytes();r=json.loads(before);s=r['result'];calls=[]
    def neutral(p,h):calls.append((p,h));return {'label':'neutral','confidence':.99}
    audit,_=audit_polarity(r['question'],s['answer'],deepcopy(s['verdicts']),neutral,proposed_answer='yes')
    assert len(calls)==1 and audit['eligible_candidate_count']==1 and audit['requires_review']
    assert calls[0][0]==s['verdicts'][0]['evidence']['text'] and file.read_bytes()==before


def test_planner_classification_label_is_normalized_for_explicit_rank_but_cannot_exempt_membership():
    from app.services.question_planning import validate_plan
    plan=validate_plan(RANK_Q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})
    assert plan[0]['plan_kind']=='relation' and plan[0]['planner_kind']=='classification'
    assert plan[0]['question_semantics']['kind']=='ranked_attribute'
    audit,_=audit_polarity(RANK_Q,RANK_TEXT,[verdict(RANK_TEXT)],lambda *a:{'label':'supported','confidence':.99},
        proposed_answer='yes',requirements=plan)
    assert audit['question_routing']['kind']==plan[0]['question_semantics']['kind']
    assert audit['question_routing']['question_sha256']==plan[0]['question_semantics']['question_sha256']
    # v63 admits same-subject alternative facts for observation, but even an
    # overconfident refutation cannot infer class-disjointness from metadata.
    held,_=audit_polarity('가람은 누리인가요?','가람은 마루입니다.',[verdict('가람은 마루입니다.')],
        lambda *a:{'label':'refuted','confidence':.99},
        proposed_answer='no',requirements=[{'subject':'가람','plan_kind':'relation','question_semantics':{'kind':'ranked_attribute'}}])
    assert held['requires_review'] and len(held['comparisons'])==1
    assert not held['comparisons'][0]['classification_admission']['confirmation_eligible']


@pytest.mark.parametrize('text',[
    '가람은 태양계에서 가장 큰 위성이다.',
    '가람은 태양계의 위성들 중 가장 작다.',
])
def test_rank_scope_keeps_both_syntactic_orders_and_opposite_size_for_nli(text):
    calls=[]
    audit,_=audit_polarity(RANK_Q,text,[verdict(text)],lambda p,h:calls.append((p,h)) or
        {'label':'neutral','confidence':.99},proposed_answer='yes')
    assert calls==[(text,'가람은 태양계에서 가장 큰 위성입니다')] and audit['requires_review']


@pytest.mark.parametrize('patch',[
    {'label':'neutral','confidence':.99},{'label':'supported','confidence':.6},
    {'label':'refuted','confidence':.99},
])
def test_naming_link_is_not_confirmation_without_original_nli_support(patch):
    audit,_=audit_polarity('가람은 누리인가요?',GROUP_TEXT,[verdict(GROUP_TEXT)],lambda *a:patch,proposed_answer='yes')
    assert len(audit['comparisons'])==1 and audit['requires_review']


def test_naming_link_never_proves_a_negative_classification_by_itself():
    audit,_=audit_polarity('가람은 누리인가요?',GROUP_TEXT,[verdict(GROUP_TEXT)],
        lambda *a:{'label':'refuted','confidence':.99},proposed_answer='no')
    assert audit['requires_review'] and audit['comparisons'][0]['explicit_predicate_polarity_consistent'] is False


@pytest.mark.parametrize('case_id',['N001','N002'])
def test_archived_graph_path_can_complete_only_after_mock_original_proposition_nli(monkeypatch,case_id):
    import app.graph as gm
    from app.services.structured_answer import build_structure
    r=json.loads((ROOT/f'test-results/v61-new-two-20261107/{case_id}.json').read_bytes());saved=r['result']
    fact=saved['answer'];answer,structure=build_structure(r['question'],{'facts':[fact],'limitations':[],'direct_answer':'yes'})
    source=saved['verdicts'][0]['evidence'];g=gm.VerificationGraph();calls=[]
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda *a:[0])
    def predictor(p,h):
        calls.append((p,h));return {'label':'supported','confidence':.99,
            'probabilities':{'supported':.99,'neutral':.005,'refuted':.005}}
    monkeypatch.setattr(g.nli,'predict',predictor)
    state={'question':r['question'],'answer':answer,'answer_structure':structure,'claims':[fact],
        'question_intents':saved['answer_coverage']['question_plan']['intents'],
        'claim_evidence':{fact:[source]},'iteration':0}
    try:
        result=g._verify(state)
        assert len(calls)==2 and calls[-1][1]==saved['answer_coverage']['polarity_audit']['proposition']
        assert result['answer_coverage']['polarity_audit']['status']=='confirmed_relation'
        assert g._route_after_verification({**state,**result})=='complete'
    finally:g.close()
