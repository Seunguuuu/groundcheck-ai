"""Nominal classification forms: eligibility only, never factual answer rules."""
from copy import deepcopy
from pathlib import Path
import json
import pytest
from app.services.classification_relevance import classification_evidence
from app.services.polarity_audit import audit_polarity

Q='가람은 누리인가요?'


def evidence(text):
    return {'evidence':{'id':'fixture','text':text,'source_url':'https://www.nasa.gov/fixture',
        'source_type':'government','score':1.}}


@pytest.mark.parametrize('text,polarity',[
    ('가람은 다온에 속하는 누리입니다.','positive'),
    ('가람은 다온에 속하는 누리이다.','positive'),
    ('가람은 분류학적으로 다온(Daon) > 마루(Maru)에 속하는 누리입니다.','positive'),
    ('가람(別名)은 다온 > 마루 > 바른에 속하는 누리입니다.','positive'),
    ('가람은 다온에 속하는 누리가 아닙니다.','negative'),
    ('가람은 다온에 속하는 누리는 아니다.','negative'),
    ('가람은 분류학적으로 누리입니다.','positive'),
    ('가람은 분류학적으로 누리에 속하지 않습니다.','negative'),
])
def test_terminal_classification_with_nominal_context_reaches_eligibility(text,polarity):
    parsed=classification_evidence(Q,text)
    assert parsed['direct'] and parsed['polarity']==polarity
    assert parsed['text']==text[parsed['start']:parsed['end']]


@pytest.mark.parametrize('text',[
    '가람은 다온에 속하는 마루입니다.',
    '다른가람은 다온에 속하는 누리입니다.',
    '가람의 부품은 다온에 속하는 누리입니다.',
    '가람은 다온에 속하는 누리의 부품입니다.',
    '가람은 다온에 속하는 누리와 비슷합니다.',
    '가람은 다온에 속하는 누리를 관찰합니다.',
    '가람은 다온에 속하는 누리일 수 있습니다.',
    '가람은 다온에 속하는 누리라고 주장합니다.',
    '만약 가람은 다온에 속하는 누리입니다.',
    '가람은 다온에 속하는 누리입니다. 그러나 이 분류는 실제 대상에 적용되지 않습니다.',
    '가람은 다온에 속하는 누리인가요?',
    '가람은 모형에서 다온에 속하는 누리입니다.',
    '가람은 일부 지역에서 다온에 속하는 누리입니다.',
    '가람은 다온에 속하지 않는 누리입니다.',
    '가람은 다온 > 마루에 속하는 누리의 일종을 흉내냅니다.',
    '가람은 다온(모형에서만 적용)에 속하는 누리입니다.',
    '가람(가상의 예시)은 다온에 속하는 누리입니다.',
    '가람은 다온에 속하는 누리(임시 분류)입니다.',
    '가람은 다온(only in model)에 속하는 누리입니다.',
    '가람은 다온(hypothetical)에 속하는 누리입니다.',
    '가람은 다온에 속하는 누리(provisional)입니다.',
])
def test_extended_grammar_does_not_guess_other_categories_scope_or_attribution(text):
    assert not classification_evidence(Q,text)['direct']


@pytest.mark.parametrize('label,confidence,proposed,confirmed',[
    ('supported',.99,'yes',True),('neutral',.99,'yes',False),
    ('supported',.7,'yes',False),('refuted',.99,'no',False),
])
def test_explicit_nominal_form_still_requires_independent_nli(label,confidence,proposed,confirmed):
    text='가람은 다온에 속하는 누리입니다.';calls=[]
    def predictor(p,h):calls.append((p,h));return {'label':label,'confidence':confidence}
    audit,_=audit_polarity(Q,text,[evidence(text)],predictor,proposed_answer=proposed)
    assert calls==[(text,'가람은 누리입니다')]
    assert (audit['status']=='confirmed_relation')==confirmed
    assert audit['requires_review'] is not confirmed and not audit['truth_judgment']


def test_archived_seahorse_raw_pair_becomes_eligible_without_changing_original():
    path=Path(__file__).resolve().parents[2]/'test-results/v60-new-two-20261107/N001.json'
    raw=path.read_bytes();saved=json.loads(raw);result=saved['result']
    assert result['answer_coverage']['polarity_audit']['comparisons']==[]
    text=result['verdicts'][0]['evidence']['text'];calls=[]
    def predictor(p,h):calls.append((p,h));return {'label':'neutral','confidence':.9}
    audit,_=audit_polarity(saved['question'],result['answer'],deepcopy(result['verdicts']),predictor,proposed_answer='yes')
    assert calls==[(text,'해마는 어류입니다')]
    assert audit['eligible_candidate_count']==1 and audit['requires_review']
    assert audit['comparisons'][0]['input_snapshot']['premise']==text and path.read_bytes()==raw


@pytest.mark.parametrize('rawlabel,proposed,confirmed',[
    ('refuted','no',True),('supported','no',False),('refuted','yes',False),
])
def test_terminal_negative_cue_cannot_be_inverted_by_nli_or_proposal(rawlabel,proposed,confirmed):
    text='가람은 다온에 속하는 누리가 아닙니다.'
    audit,_=audit_polarity(Q,text,[evidence(text)],lambda *a:{'label':rawlabel,'confidence':.99},proposed_answer=proposed)
    assert (audit['status']=='confirmed_relation')==confirmed


def test_multiple_sentences_and_long_unbounded_nominal_context_do_not_enter_new_form():
    assert not classification_evidence(Q,'가람은 '+('다온 > '*50)+'마루에 속하는 누리입니다.')['direct']
    assert not classification_evidence(Q,'가람은 다온에 속하는 누리입니다. 다른 대상은 마루입니다.')['direct']


def test_graph_can_complete_nominal_case_only_after_both_mock_nli_comparisons(monkeypatch):
    import app.graph as gm
    from app.services.question_planning import validate_plan
    from app.services.structured_answer import build_structure
    g=gm.VerificationGraph();calls=[]
    fact='가람은 다온에 속하는 누리입니다.'
    answer,structure=build_structure(Q,{'facts':[fact],'limitations':[],'direct_answer':'yes'})
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda *a:[0])
    def predictor(p,h):
        calls.append((p,h));return {'label':'supported','confidence':.99,
            'probabilities':{'supported':.99,'neutral':.005,'refuted':.005}}
    monkeypatch.setattr(g.nli,'predict',predictor)
    source={**evidence(fact)['evidence'],'source':'offline fixture'}
    state={'question':Q,'answer':answer,'answer_structure':structure,'claims':[fact],
        'question_intents':validate_plan(Q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]}),
        'claim_evidence':{fact:[source]},'iteration':0}
    try:
        result=g._verify(state)
        assert calls==[(fact,fact),(fact,'가람은 누리입니다')]
        assert result['answer_coverage']['polarity_audit']['status']=='confirmed_relation'
        assert g._route_after_verification({**state,**result})=='complete'
    finally:g.close()
