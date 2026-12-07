"""Synthetic scorer fixtures, not additional human labels."""
from scripts.score_scope_ablation_v3 import policy,summarize


def row(label='neutral'):
    return {'label':label,'premise':'진단동물은 포유류이다.','hypothesis':'진단동물은 야행성이다.',
        'prediction':{'label':'refuted','confidence':.99,'probabilities':{'refuted':.99,'supported':.005,'neutral':.005}}}


def test_ablation_only_disables_new_guard_and_restores_it():
    item=row()
    assert policy(item,True)=='abstain'
    assert policy(item,False)=='refuted'
    assert policy(item,True)=='abstain'


def test_new_hold_metric_excludes_gold_neutral_and_reports_denominators():
    rows=[{**row(),'attribute_guard_reason':'missing','without_attribute_guard':'refuted','with_attribute_guard':'abstain'},
        {**row('supported'),'attribute_guard_reason':None,'without_attribute_guard':'supported','with_attribute_guard':'supported'},
        {**row('refuted'),'attribute_guard_reason':'synthetic overhold','without_attribute_guard':'refuted','with_attribute_guard':'abstain'}]
    metrics=summarize(rows)
    assert metrics['human_decidable_n']==2
    assert metrics['new_guard_false_hold_n']==1 and metrics['new_guard_false_hold_rate']==.5
    assert metrics['additional_policy_abstention_rate']==.5
    assert metrics['without_attribute_guard']['wrong_decision_n']==1
    assert metrics['with_attribute_guard']['wrong_decision_n']==0


def test_no_denominator_does_not_become_zero_percent():
    metrics=summarize([])
    assert metrics['new_guard_false_hold_rate'] is None
    assert metrics['additional_policy_abstention_rate'] is None
    assert metrics['with_attribute_guard']['false_decision_rate'] is None
