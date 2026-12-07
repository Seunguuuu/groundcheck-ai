from copy import deepcopy
import pytest
from app.services.evidence_trace import input_snapshot
from app.services.nli_diagnostic_set import fingerprint
from app.services.observed_nli_scoring import score_observed


def fixture():
    pairs=[]
    for p,h in [('가람은 누리에 속합니다.','가람은 누리에 속합니다.'),('가람은 누리에 속하지 않습니다.','가람은 누리에 속합니다.')]:
        snap=input_snapshot(p,h);pairs.append({'id':'pair-'+snap['input_sha256'][:20],'input_snapshot':snap})
    spec={'id':'offline-fixture','revision':'pinned','role':'synthetic_model'}
    plan={'schema':'observed-nli-diagnostics-v46','dataset_role':'synthetic_unit_fixture','pairs':pairs,'models':[spec]}
    plan['plan_sha256']=fingerprint(plan)
    review={'plan_sha256':plan['plan_sha256'],'reviewer_id':'A','review_status':'in_progress','pairs':[
        {'id':p['id'],'input_sha256':p['input_snapshot']['input_sha256'],'premise':p['input_snapshot']['premise'],
            'hypothesis':p['input_snapshot']['hypothesis'],'human_label':None,'category':None} for p in pairs]}
    report={'plan_sha256':plan['plan_sha256'],'model':spec,'status':'finished','pairs':[
        {'id':p['id'],'premise':p['input_snapshot']['premise'],'hypothesis':p['input_snapshot']['hypothesis'],
            'prediction':{'label':'supported','confidence':.99,'probabilities':{'supported':.99,'refuted':.005,'neutral':.005}}} for p in pairs]}
    return plan,review,[report]


def test_no_human_review_never_becomes_zero_accuracy_or_model_gold():
    plan,review,reports=fixture();before=deepcopy(reports)
    result=score_observed(plan,review,reports)
    assert result['completed_reviews']==0 and result['models'][0]['a_model_agreement'] is None
    assert result['selected_model'] is None and result['reviewer_count']==0 and result['review_protocol']=='single_A' and reports==before


def test_confirmed_single_A_compares_only_exact_frozen_inputs_without_B():
    plan,review,reports=fixture();review['review_status']='confirmed'
    for row,label in zip(review['pairs'],['supported','refuted']):row['human_label']=label
    result=score_observed(plan,review,reports);model=result['models'][0]
    assert model['n']==2 and model['a_model_agreement']==.5 and model['false_support_rate']==1.
    assert result['reviewer_count']==1 and result['selected_model'] is None and not result['production_model_changed']


def test_unreviewable_excluded_not_counted_as_neutral_or_correct():
    plan,review,reports=fixture();review['review_status']='confirmed'
    review['pairs'][0]['human_label']='supported';review['pairs'][1]['human_label']='unreviewable'
    result=score_observed(plan,review,reports)
    assert result['unreviewable_pairs']==1 and result['models'][0]['n']==1


@pytest.mark.parametrize('change',['review_text','model_text','duplicate','wrong_plan','false_confirm'])
def test_identity_or_confirmation_errors_fail_closed(change):
    plan,review,reports=fixture()
    if change=='review_text':review['pairs'][0]['premise']='변경된 전제'
    if change=='model_text':reports[0]['pairs'][0]['hypothesis']='변경된 가설'
    if change=='duplicate':review['pairs'][1]=review['pairs'][0]
    if change=='wrong_plan':reports[0]['plan_sha256']='0'*64
    if change=='false_confirm':review['review_status']='confirmed'
    with pytest.raises(ValueError):score_observed(plan,review,reports)
