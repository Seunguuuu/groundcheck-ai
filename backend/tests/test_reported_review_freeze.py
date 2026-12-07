"""Synthetic provenance validation tests; no real additional human review."""
from copy import deepcopy
import pytest
from scripts.freeze_reported_review import freeze
from scripts.evaluate_reviewed_nli import validate_locked


def specimen():
    return {'reviewed_count':1,'total_source_cases':1,'pending_reconfirmation_ids':[],
        'protocol_caveat':'assisted annotation, not independent blind gold',
        'cases':[{'id':'synthetic','family':'synthetic','category':'number','premise':'용량은 2리터다.',
            'hypothesis':'용량은 2000밀리리터다.','reviewer_a':'synthetic-A','reviewer_b':'',
            'label_a':'supported','label_b':''}]}


def test_freeze_preserves_first_review_and_discloses_reported_provenance():
    data=specimen();original=deepcopy(data)
    result=freeze(data,'synthetic-B')
    assert data==original and len(validate_locked(result))==1
    assert result['reviewer_b_report']['direct_submission'] is False
    assert result['reviewer_b_report']['independence_verified'] is False
    assert result['protocol_caveat']==data['protocol_caveat']
    assert result['cases'][0]['label']=='supported'


@pytest.mark.parametrize('change',[
    {'reviewed_count':0},{'pending_reconfirmation_ids':['synthetic']},
])
def test_unresolved_or_incomplete_review_cannot_be_frozen(change):
    data=specimen();data.update(change)
    with pytest.raises(ValueError):freeze(data,'synthetic-B')


def test_same_declared_reviewer_or_overwriting_second_review_rejected():
    with pytest.raises(ValueError):freeze(specimen(),'synthetic-A')
    data=specimen();data['cases'][0]['reviewer_b']='previous-B'
    with pytest.raises(ValueError):freeze(data,'new-B')
