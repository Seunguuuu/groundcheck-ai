"""Offline protocol tests. No model download, no fabricated reviewers."""
from copy import deepcopy
import pytest
from scripts.compare_nli_candidates_v70 import reference_rows,reference_metrics,validate_plan,ROOT,read
from app.services.nli_diagnostic_set import fingerprint


def test_reference_extracts_only_actual_A_without_declared_B():
    data=read(ROOT/'examples/nli-evaluation/reviewer-a-chat-v2.json');before=deepcopy(data)
    result=reference_rows(data,'reference')
    assert result['reviewer_count']==1 and not result['independent_blind_holdout']
    assert len(result['cases'])==24 and all('label_b' not in row for row in result['cases'])
    assert data==before


@pytest.mark.parametrize('damage',['pending','count','label','category'])
def test_reference_rejects_incomplete_or_invalid_reviews(damage):
    data=read(ROOT/'examples/nli-evaluation/reviewer-a-chat-v2.json')
    if damage=='pending':data['pending_reconfirmation_ids']=['one']
    if damage=='count':data['reviewed_count']=23
    if damage=='label':data['cases'][0]['label_a']='unknown'
    if damage=='category':data['cases'][0]['category']='other'
    with pytest.raises(ValueError):reference_rows(data,'reference')


def test_metrics_expose_missing_predictions_and_do_not_create_production_completion_rate():
    rows=[{'id':'a','category':'negation','label_a':'refuted','prediction':{'label':'supported','confidence':.99},'milliseconds':10},
          {'id':'b','category':'classification','label_a':'supported','status':'not_evaluated'}]
    result=reference_metrics(rows)
    assert result['n']==1 and result['planned_n']==2 and result['not_evaluated_n']==1
    assert result['false_support_n']==1 and result['by_category']['negation']['error_rate']==1
    assert 'policy_coverage' not in result and result['metric_interpretation'].startswith('single_A')


@pytest.mark.parametrize('damage',['fake_gold','tampered_pair','overlap','production_switch'])
def test_frozen_observed_plan_fails_closed(damage):
    p=read(ROOT/'outputs/v70-nli-model-comparison-20261107/plan/frozen-plan.json')
    assert validate_plan(p)
    if damage=='fake_gold':p['observed_pairs'][0]['human_label']='supported'
    if damage=='tampered_pair':p['observed_pairs'][0]['input_snapshot']['premise']+=' altered'
    if damage=='overlap':p['cohorts'][1]['cases'][0]['family']=p['cohorts'][0]['cases'][0]['family']
    if damage=='production_switch':p['production_model_changed']=True
    p['plan_sha256']=fingerprint({k:v for k,v in p.items() if k!='plan_sha256'})
    with pytest.raises(ValueError):validate_plan(p)
