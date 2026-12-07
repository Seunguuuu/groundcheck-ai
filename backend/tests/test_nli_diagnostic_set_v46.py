from copy import deepcopy
from app.services.evidence_trace import input_snapshot
from app.services.nli_diagnostic_set import collect_pairs,fingerprint,validate_plan
import pytest


def test_observed_pairs_deduplicate_exact_inputs_without_copying_gold_or_model_labels():
    a=input_snapshot('표본은 금속입니다.','표본은 금속입니까?')
    record={'id':'sample','result':{'verdicts':[{'relation_checks':[
        {'input_snapshot':a,'raw_prediction':{'label':'supported','confidence':.999}}]}],
        'answer_coverage':{'polarity_audit':{'comparisons':[{'input_snapshot':a}]}}}}
    pairs=collect_pairs([('fixture.json',record)])
    assert len(pairs)==1 and pairs[0]['input_snapshot']==a
    assert 'label' not in str(pairs) and 'confidence' not in str(pairs)
    assert len(pairs[0]['origins'])==1


def test_original_and_observed_normalized_inputs_are_separate_real_pairs():
    a=input_snapshot('**표본**은 금속입니다.','표본은 금속입니다.')
    b=input_snapshot('표본은 금속입니다.','표본은 금속입니다.')
    record={'id':'s','result':{'verdicts':[{'relation_checks':[{'input_snapshot':a,
        'raw_prediction':{'input_preprocessing':{'changed':True,'model_input':b}}}]}]}}
    pairs=collect_pairs([('fixture.json',record)])
    assert len(pairs)==2
    plan={'schema':'observed-nli-diagnostics-v46','pairs':pairs}
    plan['plan_sha256']=fingerprint(plan)
    assert validate_plan(plan)==plan
    changed=deepcopy(plan);changed['pairs'][0]['input_snapshot']['premise']='바뀐 사실'
    with pytest.raises(ValueError):validate_plan(changed)
