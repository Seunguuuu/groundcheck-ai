"""Original-question regression, not an accuracy benchmark or human gold set."""
from copy import deepcopy
from pathlib import Path
import json
import pytest
from app.services.classification_admission import classification_admission
from app.services.polarity_audit import audit_polarity

Q='가람은 누리인가요?'
ROOT=Path(__file__).resolve().parents[2]


def verdict(text, source_type='government'):
    return {'evidence':{'id':'fixture','text':text,'source_type':source_type,
                        'source_url':'https://www.nasa.gov/fixture','score':1.}}


@pytest.mark.parametrize('text',[
    '가람 (별칭)(Garam)은 지역에서 발견된 천체이며 누리 중 하나이다.',
    '가람은 학계에서 정리한 여러 대상 가운데 누리의 일종이다.',
    '가람은 지역에서 발견된 누리이다.',
    '가람은 비교적 잘 알려진 누리에 속합니다.',
])
def test_unknown_wording_reaches_original_nli_without_rewriting(text):
    gate=classification_admission(Q,text)
    assert gate['eligible'] and gate['confirmation_eligible'] and not gate['truth_judgment']
    calls=[]
    audit,_=audit_polarity(Q,'별도 사실',[verdict(text)],
        lambda p,h:calls.append((p,h)) or {'label':'supported','confidence':.99},proposed_answer='yes')
    assert calls==[(text,'가람은 누리입니다')]
    assert audit['status']=='confirmed_relation'


@pytest.mark.parametrize('text',[
    '다른가람은 지역에서 발견된 누리이다.',
    '가람의 부품은 지역에서 발견된 누리이다.',
    '가람은 마루이며 다온은 누리 중 하나이다.',
    '가람은 마루이며 다하는 누리 중 하나이다.',
    '가람은 마루이다. 다온은 누리 중 하나이다.',
    '만약 가람은 지역에서 발견된 누리이다.',
    '가람은 지역에서 발견된 누리라고 주장한다.',
    '가람은 일부 지역에서 누리 중 하나이다.',
    '가람(가상의 예시)은 지역에서 발견된 누리이다.',
    '가람은 모형에서 누리 중 하나이다.',
    '가람은 마루 또는 누리이다.',
    '가람은 마루이거나 누리이다.',
    '가람은 지역에서 발견된 가짜 누리이다.',
    '가람은 지역에서 발견된 누리일 수 있다.',
    '가람은 누리이다. 그러나 이 분류는 오해이다.',
    '가람은 누리 중 하나이다. 그러나 실제 분류에는 적용되지 않는다.',
    '“가람은 누리 중 하나이다”라는 설명은 오해다.',
])
def test_unsafe_context_never_gets_new_confirmation_permission(text):
    gate=classification_admission(Q,text)
    assert not gate['confirmation_eligible']
    audit,_=audit_polarity(Q,'별도 사실',[verdict(text)],
        lambda *a:{'label':'supported','confidence':.9999},proposed_answer='yes')
    assert audit['requires_review']


@pytest.mark.parametrize('text',[
    '가람은 누리를 관찰합니다.',
    '가람은 누리의 먹이이다.',
    '가람은 마루입니다.',
    '가람은 누리와 비슷한 동물이다.',
    '가람은 다온에 속하지 않는 누리 중 하나이다.',
])
@pytest.mark.parametrize('proposed,label',[('yes','supported'),('no','refuted')])
def test_observation_only_comparison_cannot_confirm_even_with_overconfident_nli(text,proposed,label):
    calls=[]
    audit,_=audit_polarity(Q,'별도 사실',[verdict(text)],
        lambda p,h:calls.append((p,h)) or {'label':label,'confidence':.9999},proposed_answer=proposed)
    assert audit['requires_review']
    assert not classification_admission(Q,text)['confirmation_eligible']
    # Existing comparison/quality guards may reject a negative relative clause
    # even before admission; that safety rejection remains valid.
    if calls:
        assert not audit['comparisons'][0]['classification_admission']['confirmation_eligible']


@pytest.mark.parametrize('prediction',[
    {'label':'neutral','confidence':.99}, {'label':'supported','confidence':.7},
    {'label':'supported','confidence':.99,'requires_review':True},
    {'label':'refuted','confidence':.99},
])
def test_context_admission_is_not_a_truth_label(prediction):
    audit,_=audit_polarity(Q,'別',[verdict('가람은 지역에서 발견된 누리 중 하나이다.')],
        lambda *a:prediction,proposed_answer='yes')
    assert len(audit['comparisons'])==1 and audit['requires_review']


def test_source_tier_and_nli_failure_are_still_fail_closed():
    calls=[]
    untrusted=verdict('가람은 지역에서 발견된 누리 중 하나이다.','web')
    untrusted['evidence']['source_url']='https://example.org/untyped-fixture'
    audit,_=audit_polarity(Q,'別',[untrusted],
        lambda *a:calls.append(a),proposed_answer='yes')
    assert not calls and audit['requires_review']
    def fail(*args):raise RuntimeError('offline fixture')
    audit,_=audit_polarity(Q,'別',[verdict('가람은 지역에서 발견된 누리 중 하나이다.')],fail,proposed_answer='yes')
    assert audit['status']=='processing_failed' and audit['requires_review']


def test_bound_candidates_take_budget_before_observation_only():
    candidates=[verdict('가람은 마루입니다.'),verdict('가람은 다온입니다.'),
                verdict('가람은 지역에서 발견된 누리 중 하나이다.')]
    calls=[]
    audit,_=audit_polarity(Q,'別',candidates,lambda p,h:calls.append(p) or
        {'label':'supported' if '누리' in p else 'neutral','confidence':.99},proposed_answer='yes')
    assert len(calls)==2 and '누리' in calls[0]
    assert audit['omitted_candidate_count']==1 and audit['status']=='confirmed_relation'


@pytest.mark.parametrize('case_id,proposed,can_confirm', [('N001','no',False),('N002','yes',True)])
def test_v62_new_cases_are_frozen_regressions_not_relabelled_results(case_id,proposed,can_confirm):
    path=ROOT/f'test-results/v62-new-two-20261107/{case_id}.json'
    before=path.read_bytes();record=json.loads(before);s=record['result'];calls=[]
    audit,_=audit_polarity(record['question'],s['answer'],deepcopy(s['verdicts']),
        lambda p,h:calls.append((p,h)) or {'label':'refuted' if proposed=='no' else 'supported','confidence':.99},
        proposed_answer=proposed)
    assert len(calls)==1 and (audit['status']=='confirmed_relation')==can_confirm
    assert calls[0][0]==s['verdicts'][0]['evidence']['text']
    assert path.read_bytes()==before


@pytest.mark.parametrize('case_id,proposed,complete',[('N001','no',False),('N002','yes',True)])
def test_graph_adoption_separates_original_question_proof_from_answer_support(monkeypatch,case_id,proposed,complete):
    import app.graph as gm
    from app.services.structured_answer import build_structure
    record=json.loads((ROOT/f'test-results/v62-new-two-20261107/{case_id}.json').read_bytes())
    saved=record['result'];fact=saved['answer'];original=saved['answer_coverage']['polarity_audit']['proposition']
    answer,structure=build_structure(record['question'],{'facts':[fact],'limitations':[],'direct_answer':proposed})
    graph=gm.VerificationGraph();calls=[]
    monkeypatch.setattr(graph.llm,'select_question_sentences',lambda *a:[0])
    def predictor(p,h):
        calls.append((p,h));label='refuted' if h==original and proposed=='no' else 'supported'
        return {'label':label,'confidence':.99,
                'probabilities':{k:.99 if k==label else .005 for k in ['supported','refuted','neutral']}}
    monkeypatch.setattr(graph.nli,'predict',predictor)
    state={'question':record['question'],'answer':answer,'answer_structure':structure,'claims':[fact],
        'question_intents':saved['answer_coverage']['question_plan']['intents'],
        'claim_evidence':{fact:[saved['verdicts'][0]['evidence']]},'iteration':0}
    # Replay the actual selector's recorded eligibility; omitting this changes
    # the fixture into an unselected-evidence scenario before original NLI.
    state['semantic_claim_evidence']={fact:[check['evidence_id'] for check in
        saved['verdicts'][0].get('relation_checks',[]) if check.get('semantic_eligibility_confirmed')]}
    try:
        result=graph._verify(state)
        # Identical normalized fact/original inputs may reuse the raw NLI
        # cache. Admission must still be recorded independently of cache use.
        assert 1<=len(calls)<=2 and calls[-1][1]==original
        assert len(result['answer_coverage']['polarity_audit']['comparisons'])==1
        assert (graph._route_after_verification({**state,**result})=='complete')==complete, {
            'coverage':result['answer_coverage']['status'], 'issues':result['answer_coverage'].get('issues'),
            'scope':result['answer_coverage'].get('scope_issues'),
            'polarity':result['answer_coverage']['polarity_audit']['status'],
            'labels':[v['label'] for v in result['verdicts']],
            'delivery':result['answer_coverage'].get('answer_delivery')}
        assert result['answer_coverage']['polarity_audit']['requires_review'] is not complete
    finally:
        graph.close()
