"""Offline wording diagnostics; no actual quality/gold or new provider calls."""
from copy import deepcopy
from pathlib import Path
import json
import pytest
from app.services.epistemic_scope import statement_role, wording_audit
from app.services.attribute_alignment import apply_attribute_alignment

Q='연구자는 레이저로 기록기를 제작했다'


def verdict(claim,text):
    return {'claim':claim,'label':'supported','confidence':.99,'evidence':{'text':text}}


@pytest.mark.parametrize('claim',[
    '레이저를 사용했는지 확인하지 못했습니다.',
    '레이저 사용 여부를 확인할 수 없습니다.',
    '레이저 사용 여부는 확인되지 않았습니다.',
    '레이저 사용 여부는 알 수 없습니다.',
    '레이저 사용에 대한 근거가 부족합니다.',
])
def test_limitations_are_not_fact_rebuttals(claim):
    assert statement_role(claim)=='limitation'
    v={'claim':claim,'label':'neutral','confidence':0.,'evidence':None}
    before=deepcopy(v)
    c=apply_attribute_alignment(Q,claim,{'status':'missing','issues':[]},[v])
    a=c['attribute_alignment']
    assert a['limitation_statements'][0]['reason']=='evidence_limitation'
    assert not a['unconfirmed_assertions'] and 'unconfirmed_rebuttal' not in a['reason_codes']
    assert a['requires_review'] and v==before


@pytest.mark.parametrize('claim',[
    '레이저로 제작하지 않았습니다.',
    '레이저가 아닌 도구로 제작했습니다.',
    '레이저로 제작하지 않았지만 세부사항은 확인하지 못했습니다.',
])
def test_negative_and_mixed_assertions_are_not_laundered_as_limitations(claim):
    assert statement_role(claim)!='limitation'


@pytest.mark.parametrize('source,claim,code',[
    ('기록기는 소리를 기록한 장치라고 전해진다.','기록기는 소리를 기록한 장치이다.','source_qualification_lost'),
    ('표본은 금속으로 추정된다.','표본은 금속이다.','source_qualification_lost'),
    ('연구자는 표본이 금속이라고 주장했다.','표본은 금속이다.','source_qualification_lost'),
])
def test_qualified_source_is_not_strengthened_by_high_nli(source,claim,code):
    v=verdict(claim,source); before=deepcopy(v)
    audit=wording_audit('표본의 성질은 무엇인가요?',[v])
    assert audit['requires_revision'] and code in [r['code'] for r in audit['findings']]
    assert v==before and not audit['truth_judgment']


def test_same_claim_retains_source_qualification_and_unrelated_firm_fact_not_held():
    claim='표본은 금속으로 추정된다.'
    assert not wording_audit('표본의 재료는 무엇인가요?',[verdict(claim,claim)])['requires_revision']
    claim='표본은 금속이다.'
    assert not wording_audit('표본의 재료는 무엇인가요?',[
        verdict(claim,'표본은 금속이다. 표본의 기원은 외부라고 추정된다.')])['requires_revision']


def test_reported_history_in_method_question_is_scope_feedback_not_false_label():
    claim='연구자는 음악에 착안하여 기록기를 발명했다고 전해진다.'
    audit=wording_audit(Q,[verdict(claim,claim)])
    assert [f['code'] for f in audit['findings']]==['unrequested_background']
    assert not wording_audit('기록기의 발명 계기는 무엇인가요?',[verdict(claim,claim)])['requires_revision']


def test_no_source_does_not_invent_qualifier_or_model_label():
    assert not wording_audit(Q,[{'claim':'확인하지 못했습니다.','evidence':None}])['requires_revision']


def test_saved_edison_replay_finds_wording_risk_and_reclassifies_limit_only():
    p=Path(__file__).resolve().parents[2]/'test-results/v41-two-20261106/T002.json'
    raw=p.read_bytes(); record=json.loads(raw); r=record['result']; old=deepcopy(r['verdicts'])
    a=wording_audit(record['question'],r['verdicts'])
    assert {'source_qualification_lost','unrequested_background'} <= {f['code'] for f in a['findings']}
    c=apply_attribute_alignment(record['question'],r['answer'],deepcopy(r['answer_coverage']),r['verdicts'])
    assert len(c['attribute_alignment']['limitation_statements'])==1
    assert not c['attribute_alignment']['unconfirmed_assertions']
    assert r['verdicts']==old and p.read_bytes()==raw


def test_refine_receives_wording_feedback_but_original_verdict_not_overwritten(monkeypatch):
    import app.graph as gm
    g=gm.VerificationGraph(); seen=[]
    monkeypatch.setattr(g.llm,'refine',lambda q,a,v,e:seen.extend(v) or a)
    v=verdict('표본은 금속이다.','표본은 금속으로 추정된다.'); before=deepcopy(v)
    audit=wording_audit('표본의 재료는 무엇인가요?',[v])
    result=g._refine({'question':'표본의 재료는 무엇인가요?','answer':v['claim'],'verdicts':[v],
        'answer_coverage':{'status':'answered','answer_quality':audit},'question_evidence':[]})
    assert seen[-1]['verification_method']=='wording_feedback_not_nli'
    assert v==before and result['answer']==v['claim']
    g.close()
