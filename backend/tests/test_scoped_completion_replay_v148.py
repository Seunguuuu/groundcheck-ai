from copy import deepcopy

import pytest

from scripts.replay_scoped_completion_v148 import CASES, compare, replay


@pytest.fixture(scope='module')
def current():
    return replay()


def test_replay_records_checks_and_separates_missing_answer(current):
    ids={case['id']:case for case in current['rows']}
    assert len(ids)==len(CASES)==10
    assert ids['S01']['disposition']=='automatic'
    assert ids['S01']['nli_pairs'][0]['listed_test_pair'] is True
    assert ids['S02']['disposition']=='automatic' and ids['S02']['body_label']=='supported'
    assert len(ids['S02']['nli_pairs'])==1 and ids['S02']['nli_pairs'][0]['listed_test_pair']
    assert ids['S03']['disposition']=='review' and ids['S03']['body_label']=='neutral'
    assert [pair['predicted_label'] for pair in ids['S03']['nli_pairs']]==['supported','refuted']
    assert ids['S04']['body_label']=='refuted' and ids['S04']['disposition']=='review'
    assert ids['S05']['disposition']=='review' and ids['S06']['disposition']=='review'
    assert ids['S07']['disposition']=='review' and ids['S08']['disposition']=='review'
    assert ids['S09']['disposition']=='review' and ids['S10']['disposition']=='unavailable'
    assert current['paid_api_requests']==0 and current['uses_actual_nli'] is False


def test_compare_counts_unsafe_and_safe_promotions_against_frozen_labels(current):
    before=deepcopy(current)
    after=deepcopy(current)
    before['pipeline_version']='test-v147'
    after['pipeline_version']='test-v148'
    before['rows'][1]['disposition']='review'
    after['rows'][1]['disposition']='automatic'
    before['rows'][2]['disposition']='automatic'
    after['rows'][2]['disposition']='review'
    before['rows'][4]['disposition']='review'
    after['rows'][4]['disposition']='automatic'
    report=compare(before,after)
    assert report['paired_fixture_denominator']==10
    assert report['transitions']['newly_automatic_correct']==1
    assert report['transitions']['newly_automatic_incorrect']==1
    assert report['transitions']['unsafe_automatic_now_held']==1
    assert report['transitions']['unavailable_after']==1
    assert report['overall_accuracy_claimed'] is False


@pytest.mark.parametrize('field,value', [
    ('id','wrong-id'),('question_sha256','wrong-question'),('answer_sha256','wrong-answer'),
    ('oracle_relation','refuted'),('source_provenance','observed-live'),('automatic_expected_safe',False),
])
def test_compare_fails_closed_on_changed_fixture_identity(current,field,value):
    before=deepcopy(current)
    before['pipeline_version']='another-version'
    before['rows'][0][field]=value
    with pytest.raises(ValueError):
        compare(before,current)
