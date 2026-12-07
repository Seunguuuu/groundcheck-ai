from copy import deepcopy
from pathlib import Path
import json
import pytest
from scripts.score_nli_observed_v71 import score

ROOT=Path(__file__).resolve().parents[2];BASE=ROOT/'outputs/v70-nli-model-comparison-20261107'


def inputs():
    plan=json.loads((BASE/'plan/frozen-plan.json').read_bytes())
    review=json.loads((BASE/'plan/reviewer-A-observed-blind.json').read_bytes())
    reports=[json.loads((BASE/f'models/{s["role"]}.json').read_bytes()) for s in plan['models']]
    return plan,review,reports


def test_real_pending_A_review_does_not_create_scores_or_human_labels():
    p,r,m=inputs();before=deepcopy(r);result=score(p,r,m)
    assert result['completed_human_labels']==0 and not result['review_confirmed']
    assert all(x['A_agreement'] is None and x['scored_n']==0 for x in result['models'])
    assert r==before and result['selected_model'] is None


@pytest.mark.parametrize('damage',['incomplete_confirm','missing_id','duplicate','altered_text','altered_hash','model_identity','prediction_text','invalid_probs'])
def test_review_identity_and_prediction_checks_fail_closed(damage):
    p,r,m=inputs()
    if damage=='incomplete_confirm':r['review_status']='confirmed'
    if damage=='missing_id':r['pairs'].pop()
    if damage=='duplicate':r['pairs'].append(deepcopy(r['pairs'][0]))
    if damage=='altered_text':r['pairs'][0]['premise']+=' altered'
    if damage=='altered_hash':r['pairs'][0]['input_sha256']='invalid'
    if damage=='model_identity':m[0]['model']['revision']='invalid'
    if damage=='prediction_text':m[0]['observed_pairs'][0]['input_snapshot']['premise']+=' altered'
    if damage=='invalid_probs':m[0]['observed_pairs'][0]['prediction']['probabilities']['supported']=float('nan')
    with pytest.raises(ValueError):score(p,r,m)
