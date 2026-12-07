"""Offline language/dispatch checks, never actual model quality gold."""
from copy import deepcopy
from pathlib import Path
import json
import pytest
from app.services.attribute_alignment import bound_instrument, instrument_request, apply_attribute_alignment
from app.services.polarity_audit import audit_polarity, original_proposition

Q='누리 연구팀은 레이저로 금속활자를 제작했다'


@pytest.mark.parametrize('text',[
    '누리 연구팀은 금속활자 제작 방식으로 재료를 틀에 부어 만드는 주조 방식을 채용했습니다.',
    '금속 활자는 녹인 재료를 틀에 부어서 만들었다.',
    '금속 활자는 재료를 틀에 부어 만들었다.',
    '금속활자는 재료를 섞어서 만들었다.',
])
def test_manufacturing_paraphrases_keep_original_text(text):
    assert bound_instrument(text,instrument_request(Q))


@pytest.mark.parametrize('text',[
    '금속활자를 제작한 기계는 물로 작동합니다.',
    '금속활자는 물로 작동하는 기계입니다.',
    '금속활자의 제작에 앞서 기계를 물로 작동했다.',
])
def test_operation_still_does_not_prove_manufacturing(text):
    assert not bound_instrument(text,instrument_request(Q))


def evidence(text):
    return {'text':text,'source_url':'https://example.go.kr/method','source_type':'government'}


def predictor(label='supported'):
    return lambda p,h:{'label':label,'confidence':.99,'model':'offline-fixture',
        'probabilities':{key:.99 if key==label else .005 for key in ('supported','neutral','refuted')}}


def test_positive_elaboration_does_not_verify_no_and_absence_is_not_refutation():
    text='누리 연구팀은 금속활자를 틀에 부어서 만들었다.'
    verdicts=[{'claim':text,'label':'supported','confidence':.99,'evidence':evidence(text)}]
    before=deepcopy(verdicts)
    audit,_=audit_polarity(Q,'아니요. '+text,verdicts,predictor('refuted'))
    assert audit['requires_review'] and audit['status']=='unconfirmed'
    assert audit['comparisons'][0]['input_snapshot']['hypothesis']==Q
    assert not audit['comparisons'][0]['explicit_rebuttal_condition']
    assert verdicts==before


def test_explicit_negative_and_original_proposition_relation_required_together():
    text='누리 연구팀은 레이저로 금속활자를 제작하지 않았다.'
    v=[{'evidence':evidence(text)}]
    audit,_=audit_polarity(Q,'아니요. '+text,v,predictor('refuted'))
    assert not audit['requires_review'] and audit['status']=='confirmed_relation'
    audit,_=audit_polarity(Q,'아니요. '+text,v,predictor('neutral'))
    assert audit['requires_review']


def test_original_yes_question_is_not_replaced_by_elaboration():
    audit,_=audit_polarity('표본은 물체인가요?','예. 표본은 물체입니다.',
        [{'evidence':evidence('표본은 물체입니다.')}],predictor())
    assert audit['proposition']=='표본은 물체입니다'
    assert audit['normalization']=='question_ending_normalization'
    assert audit['status']=='confirmed_relation'


def test_cache_reuses_only_identical_premise_hypothesis_and_no_retries():
    calls=[]
    def run(p,h):calls.append((p,h));return predictor()(p,h)
    v=[{'evidence':evidence('표본은 물체입니다.')}]
    a,cache=audit_polarity('표본은 물체인가요?','예. 표본은 물체입니다.',v,run)
    b,_=audit_polarity('표본은 물체인가요?','예. 표본은 물체입니다.',v,run,cache)
    assert len(calls)==1 and a==b
    audit,_=audit_polarity('표본은 물체인가요?','예. 표본은 물체입니다.',v,
        lambda *a:(_ for _ in ()).throw(RuntimeError('fixture')))
    assert audit['requires_review'] and audit['status']=='processing_failed'


@pytest.mark.parametrize('recovers',[True,False])
def test_original_question_retries_identical_input_once(recovers):
    calls=[]
    def run(p,h):
        calls.append((p,h))
        if not recovers or len(calls)==1:raise TimeoutError()
        return predictor()(p,h)
    v=[{'evidence':evidence('표본은 물체입니다.')}]
    audit,cache=audit_polarity('표본은 물체인가요?','예. 표본은 물체입니다.',v,run)
    assert len(calls)==2 and calls[0]==calls[1]
    row=audit['comparisons'][0]
    receipt=(row.get('raw_prediction') or row)['retry']
    assert receipt['recovered'] is recovers and receipt['attempts']==2
    assert audit['status']==('confirmed_relation' if recovers else 'processing_failed')
    assert bool(cache) is recovers


def test_conflicting_sources_stay_reviewed_and_comparisons_are_bounded():
    calls=[]
    def run(p,h):calls.append(p);return predictor('supported' if '하나' in p else 'refuted')(p,h)
    v=[{'evidence':evidence(f'표본은 물체입니다. 출처 하나 기록 {i}')} for i in range(8)]
    audit,_=audit_polarity('표본은 물체인가요?','예. 표본은 물체입니다.',v,run)
    assert len(calls)==2
    v=[{'evidence':evidence('표본은 물체입니다. 출처 하나')},{'evidence':evidence('표본은 물체가 아닙니다. 출처 둘')}]
    audit,_=audit_polarity('표본은 물체인가요?','예. 표본은 물체입니다.',v,run)
    assert audit['status']=='conflict' and audit['requires_review']


@pytest.mark.parametrize('q',['표본은 물체가 아닌가요?','표본은 물체가 없나요?','언제 만들었나요?'])
def test_ambiguous_lead_fails_closed_without_inference(q):
    audit,_=audit_polarity(q,'예. 설명입니다.',[],lambda *a:pytest.fail('unexpected NLI'))
    assert audit['requires_review']


def test_no_lead_does_not_infer_hidden_polarity():
    audit,_=audit_polarity(Q,'확인되는 제작 방식은 원문에서 검토해야 합니다.',[],lambda *a:pytest.fail('unexpected NLI'))
    assert audit['status']=='unconfirmed' and audit['verified_direct_answer']=='unconfirmed'
    assert audit['independent_comparison'] and not audit['comparisons']


def test_gutenberg_saved_paraphrase_replay_preserves_raw_and_unresolved_value():
    path=Path(__file__).resolve().parents[2]/'test-results/v39-gutenberg-retry-20261106/D002R1.json'
    before=path.read_bytes(); r=json.loads(before); x=r['result']; req=instrument_request(r['question'])
    assert bound_instrument(x['answer'],req)
    assert bound_instrument(x['verdicts'][0]['evidence']['text'],req)
    c=apply_attribute_alignment(r['question'],x['answer'],deepcopy(x['answer_coverage']),x['verdicts'])
    assert c['attribute_alignment']['answer_binding_detected']
    assert 'asserted_value_not_addressed' in c['attribute_alignment']['reason_codes']
    assert path.read_bytes()==before
