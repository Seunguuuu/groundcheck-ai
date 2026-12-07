from copy import deepcopy
import json
from pathlib import Path

import pytest

from app.services.evidence_trace import input_snapshot
from app.services.symbol_value_verification import apply_symbol_value_confirmation


def sample():
    q='가람의 원소 기호는 A인가요?';a='가람의 원소 기호는 Ab이다.';h='가람의 원소 기호는 A입니다'
    source={'source_url':'https://www.nist.gov/fixture','text':a,'source_type':'government'}
    score={'label':'supported','confidence':.97,'probabilities':{'supported':.97,'neutral':.02,'refuted':.01}}
    fact={**score,'evidence':source,'claim':a,'verification_method':'nli','comparison_items':[{**score,'evidence':source}]}
    original={'status':'conflict','requires_review':True,'proposed_answer':'no','proposition':h,'comparisons':[
        {'source_url':source['source_url'],'input_snapshot':input_snapshot(a,h),
         'explicit_predicate_polarity_consistent':False,'raw_prediction':{**score,'model':'fixture-model'}}]}
    return q,a,[fact],[deepcopy(source)],original,'fixture-model'


def test_exact_value_proof_preserves_model_mistake_and_supports_separate_answer_direction():
    q,a,v,c,p,m=sample();before=deepcopy(p)
    result=apply_symbol_value_confirmation(q,a,v,c,p,m)
    assert result['verified_direct_answer']=='no' and not result['requires_review']
    assert result['comparisons']==p['comparisons'] and result['direct_nli_audit']==before and p==before
    assert result['symbol_value_proof']['additional_model_calls']==0


@pytest.mark.parametrize('change',['other_value','untrusted','unsupported_fact','unbound_snapshot','processing_error','proposed_yes','wrong_model','duplicate_original','review_flag','different_claim'])
def test_exact_value_does_not_override_other_conflicts_or_weak_evidence(change):
    q,a,v,c,p,m=sample();row=p['comparisons'][0]
    if change=='other_value':c.append({**c[0],'text':'가람의 원소 기호는 A이다.'})
    elif change=='untrusted':v[0]['evidence']['source_url']='https://example.com/fixture'
    elif change=='unsupported_fact':v[0]['comparison_items'][0]['confidence']=.5
    elif change=='unbound_snapshot':row['input_snapshot']['premise']='다른 본문'
    elif change=='processing_error':p['status']='processing_failed'
    elif change=='proposed_yes':p['proposed_answer']='yes'
    elif change=='wrong_model':row['raw_prediction']['model']='other'
    elif change=='duplicate_original':p['comparisons'].append(row)
    elif change=='review_flag':row['raw_prediction']['requires_review']=True
    elif change=='different_claim':a='가람의 원소 기호는 Ac이다.'
    assert apply_symbol_value_confirmation(q,a,v,c,p,m) is p


def test_archived_real_false_agreement_can_be_identified_without_provider_calls():
    path=Path(__file__).resolve().parents[2]/'test-results/v85-paired-20261111/N002.json'
    if not path.exists():pytest.skip('Archived live run not in this checkout')
    data=json.loads(path.read_bytes())['result'];coverage=data['answer_coverage'];original=coverage['polarity_audit']
    audit=apply_symbol_value_confirmation(data['question'],data['answer'],data['verdicts'],data['question_evidence'],
        original,coverage['execution_profile']['configured_nli_model'])
    assert original['comparisons'][0]['raw_prediction']['label']=='supported'
    assert audit['verified_direct_answer']=='no' and audit['direct_nli_audit']==original
