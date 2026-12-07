"""Offline missing-source regression. No model/search calls or invented gold."""
from copy import deepcopy
import pytest
from app.services.evidence_access import evidence_payload
from app.services.attribute_alignment import apply_attribute_alignment, bound_instrument, instrument_request
from app.services.polarity_audit import audit_polarity
from app.services.question_planning import audited_plan

Q='에디슨은 레이저로 축음기를 제작했다'
BAD=[None,{}, {'text':None},{'text':''},{'text':'   '},[], 'bad', {'text':['bad']},
     {'text':'실제 원문','source_url':42}]


@pytest.mark.parametrize('value',BAD)
def test_invalid_evidence_stays_missing_and_unmodified(value):
    v={'claim':'에디슨의 제작 수단을 확인할 수 없습니다.','label':'neutral','confidence':0.,'evidence':value}
    before=deepcopy(v)
    c=apply_attribute_alignment(Q,v['claim'],{'status':'missing','issues':[]},[v])
    audit=c['attribute_alignment']
    assert audit['requires_review'] and audit['missing_evidence_count']==1
    assert not audit['evidence_binding_detected'] and audit['supported_claims']==[]
    assert 'missing_or_invalid_evidence' in audit['reason_codes']
    assert v==before
    assert evidence_payload(value) is None


def test_missing_key_and_supported_label_without_source_never_promote_fact():
    v={'claim':'원문 없는 주장','label':'supported','confidence':.999,'evidence':None}
    for row in (v,{k:x for k,x in v.items() if k!='evidence'}):
        c=apply_attribute_alignment(Q,row['claim'],{'status':'answered','issues':[]},[row])
        assert c['status']=='missing' and c['attribute_alignment']['supported_claims']==[]


def test_one_valid_and_one_missing_preserves_both_verdicts_and_partial_status():
    text='축음기는 다른 도구로 제작했다.'
    rows=[{'claim':text,'label':'supported','confidence':.99,'evidence':{'text':text}},
          {'claim':'원문 없는 주장','label':'neutral','confidence':0.,'evidence':None}]
    before=deepcopy(rows)
    c=apply_attribute_alignment(Q,text,{'status':'answered','issues':[]},rows)
    assert c['status']=='partial' and len(c['attribute_alignment']['supported_claims'])==1
    assert c['attribute_alignment']['missing_evidence_count']==1 and rows==before


@pytest.mark.parametrize('comparisons',[None,[],[None,'bad',{}],{'invalid':True}])
def test_polarity_missing_evidence_does_not_call_nli(comparisons):
    verdicts=[{'evidence':None,'comparison_items':comparisons}]
    audit,_=audit_polarity(Q,'아니요. 설명입니다.',verdicts,lambda *a:pytest.fail('unexpected NLI'))
    assert audit['requires_review'] and audit['comparisons']==[]


def test_valid_evidence_is_returned_verbatim_not_fabricated():
    item={'text':'관측기는 도구로 제작했다.','source_url':None,'extra':'original'}
    assert evidence_payload(item) is item
    assert bound_instrument(None,instrument_request(Q)) is False


def test_graph_verify_with_no_evidence_finishes_without_api_or_fake_prediction(monkeypatch):
    import app.graph as gm
    g=gm.VerificationGraph()
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda *a:[])
    monkeypatch.setattr(g.nli,'predict',lambda *a:pytest.fail('No NLI without source'))
    answer='축음기의 제작 수단을 확인할 수 없습니다.'
    result=g._verify({'question':Q,'answer':answer,'claims':[answer], 'claim_evidence':{},
        'question_intents':audited_plan(Q,{'intents':[]})})
    assert result['verdicts'][0]['evidence'] is None
    assert result['verdicts'][0]['verification_method']=='insufficient_evidence'
    assert result['verdicts'][0].get('relation_checks',[])==[]
    assert result['answer_coverage']['attribute_alignment']['requires_review']
    assert result['answer_coverage']['status']!='answered'
    g.close()
