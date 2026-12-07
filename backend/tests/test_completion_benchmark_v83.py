from copy import deepcopy
from hashlib import sha256
import pytest
from app.services.completion_benchmark import summarize_completion,compare_frozen
def row(id='1',version='v1',kind='automatic_verified'):
    return {'id':id,'question':'가람은 누리인가요?','elapsed_ms':100,
        'result':{'question':'가람은 누리인가요?','answer':'가람은 누리입니다.','pipeline_version':version,
            'status':'completed','completion_kind':kind,'verdicts':[{'label':'supported'}]}}
def review(r,value):
    r['human_review']={'question_sha256':sha256(r['question'].encode()).hexdigest(),
        'answer_sha256':sha256(r['result']['answer'].encode()).hexdigest(),'adequacy':value};return r
def test_no_human_labels_never_become_zero_error_measured_accuracy():
    s=summarize_completion([row()]);assert s['automatic_rate']==1 and s['human_error_rate'] is None
def test_human_completion_and_legacy_status_are_not_automatic():
    assert summarize_completion([row(kind='human_verified')])['automatic_completed']==0
@pytest.mark.parametrize('mode',['mixed','duplicate','mismatch'])
def test_invalid_cohorts_raise_instead_of_reporting_misleading_rates(mode):
    a=row();b=row('2',version='v2' if mode=='mixed' else 'v1')
    if mode=='duplicate':b['id']='1'
    if mode=='mismatch':b['result']['question']='다른 질문'
    with pytest.raises(ValueError):summarize_completion([a,b])
def test_stale_review_cannot_be_applied_to_new_answer():
    r=review(row(),'appropriate');r['result']['answer']='수정된 답변'
    s=summarize_completion([r]);assert s['stale_human_reviews_excluded']==1 and s['human_error_rate'] is None
def test_bound_human_error_and_unverifiable_are_separate():
    s=summarize_completion([review(row(),'inappropriate'),review(row('2'),'unverifiable')])
    assert s['human_error_rate']==1 and s['human_unverifiable_automatic']==1 and s['human_judged_automatic']==1
def test_fixed_questions_compare_processing_not_accuracy():
    a=row(kind='human_verified');b=row(version='v2');s=compare_frozen([a],[b])
    assert s['automatic_delta_points']==100 and not s['accuracy_improvement_claimed']
    b['question']='다른 질문'
    with pytest.raises(ValueError):compare_frozen([a],[b])
def test_empty_cohort_has_no_measured_rate():
    assert summarize_completion([])['automatic_rate'] is None
def test_unexecuted_or_partial_cohort_does_not_report_zero_measured_completion():
    pending={'id':'2','question':'가람은 누리인가요?'}
    assert summarize_completion([pending])['automatic_rate'] is None
    assert summarize_completion([row(),pending])['automatic_rate'] is None
def test_auto_without_factual_answer_is_invalid():
    r=row();r['result']['answer']=''
    with pytest.raises(ValueError):summarize_completion([r])
def test_failed_attempt_is_included_in_fixed_plan_denominator():
    r={'id':'1','question':'가람은 누리인가요?','jobStatus':'failed','error':'provider'}
    s=summarize_completion([r]);assert s['automatic_rate']==0 and s['attempted']==1 and s['execution_errors']==1
