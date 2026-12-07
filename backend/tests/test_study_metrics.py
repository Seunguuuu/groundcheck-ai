import copy
import json
from pathlib import Path
import pytest
from app.services.study_metrics import agreement, answer_report, relation_report, wilson
from scripts.prepare_feedback_study import prepare
from scripts.analyze_feedback_study import analyze
from scripts.build_feedback_candidates import candidates, validate_for_freeze


def test_missing_is_unmeasured():
    assert agreement([])['agreement'] is None
    assert agreement([])['cohen_kappa'] is None
    assert agreement([])['macro_f1'] is None
    assert answer_report([{'id':'1'}])['final_error_rate'] is None


def test_kappa_and_confusion():
    m = agreement([('supported','supported'), ('refuted','neutral'), ('neutral','neutral')])
    assert m['agreement'] == 2/3
    assert m['cohen_kappa'] == pytest.approx(.5)
    assert m['confusion_matrix']['refuted']['neutral'] == 1
    assert m['macro_f1'] == pytest.approx((1+0+2/3)/3)
    assert wilson(0,0) is None
    assert wilson(0,10)['high'] > .2


def test_disagreement_not_silently_copied():
    rows = [{'id':'1','category':'event'}]
    result = relation_report(rows, {'1':'supported'}, {'1':'refuted'}, {'1':'supported'})
    assert result['consensus_vs_nli']['n'] == 0
    assert result['unresolved_disagreements'] == ['1']
    resolved = relation_report(rows, {'1':'supported'}, {'1':'refuted'}, {'1':'supported'}, {'1':'refuted'})
    assert resolved['consensus_vs_nli']['agreement'] == 0
    assert resolved['reviewer_agreement']['agreement'] == 0


def test_auto_metrics_exclude_human_and_unknown_kinds():
    result = answer_report([
      {'initial_outcome':'incorrect','final_outcome':'correct','completion_kind':'automatic_verified','patterns':['source_error']},
      {'initial_outcome':'correct','final_outcome':'incorrect','completion_kind':'human_reviewed','patterns':['event_year']},
      {'initial_outcome':'incorrect','final_outcome':'abstained','patterns':[]},
      {'initial_outcome':'incorrect','final_outcome':'incorrect','completion_kind':'automatic_verified','patterns':['event_year','event_year']},
    ])
    assert result['explicit_auto_judged'] == 2
    assert result['unsafe_auto_rate'] == .5
    assert result['incorrect_to_correct'] == 1
    assert result['correct_to_incorrect'] == 1
    assert result['error_pattern_counts']['event_year'] == 2
    assert result['final_abstained'] == 1
    assert result['error_cases_without_pattern'] == 1


def test_100_candidates_are_not_gold():
    plan = candidates()
    assert len(plan['cases']) == 100
    assert len({r['family'] for r in plan['cases']}) == 36
    assert all(not r['expected'] for r in plan['cases'])
    with pytest.raises(ValueError, match='human checked'):
        validate_for_freeze(plan)


def fixture_log():
    return {'id':'N1','question':'질문','httpStatus':200,'family':'event', 'reference':'https://example.org',
      'result':{'initial_answer':'초기','answer':'최종','completion_kind':'automatic_verified',
        'revision_history':[{'iteration':0,'verdicts':[{'claim':'주장','label':'neutral',
          'probabilities':{'supported':.9,'refuted':.05,'neutral':.05},
          'evidence':{'id':'E1','text':'원문','source_url':'https://example.org'},
          'relation_checks':[{'evidence_id':'E1','raw_prediction':{
              'label':'supported','probabilities':{'supported':.9,'refuted':.05,'neutral':.05}}}]}]}]}}


def test_prepare_is_blind_and_merge_validates_provenance(tmp_path):
    logs, output = tmp_path/'logs', tmp_path/'review'
    logs.mkdir(); (logs/'N1.json').write_text(json.dumps(fixture_log()),encoding='utf-8')
    result = prepare(logs, output)
    assert result['unique_relation_pairs'] == 1
    private = json.loads((output/'private/manifest.json').read_text(encoding='utf-8'))
    assert next(iter(private['predictions'].values()))['label'] == 'supported'
    assert next(iter(private['predictions'].values()))['policy_label'] == 'neutral'
    a = json.loads((output/'reviewer-A/relations.json').read_text(encoding='utf-8'))
    b = json.loads((output/'reviewer-B/relations.json').read_text(encoding='utf-8'))
    assert 'prediction' not in json.dumps(a)
    assert 'slot_mapping_private' not in (output/'reviewer-A/answers.json').read_text(encoding='utf-8')
    with pytest.raises(ValueError, match='declaration'):
        analyze(private,a,b)
    for label, data in [('A',a),('B',b)]:
        data['reviewer_id']=label; data['independent_review_declared']=True
    report = analyze(private,a,b)
    assert report['relations']['consensus_vs_nli']['agreement'] is None
    a['cases'][0]['label']='supported'; b['cases'][0]['label']='refuted'
    report = analyze(private,a,b)
    assert report['relations']['human_a_vs_nli']['agreement'] == 1
    assert report['relations']['consensus_vs_nli']['n'] == 0
    broken=copy.deepcopy(a); broken['cases'][0]['premise']='다른원문'
    with pytest.raises(ValueError, match='changed'):
        analyze(private,broken,b)
    with pytest.raises(ValueError, match='overwrite'):
        prepare(logs,output)


def test_invalid_labels_and_patterns_rejected():
    with pytest.raises(ValueError):
        agreement([('unknown','neutral')])
    with pytest.raises(ValueError):
        answer_report([{'final_outcome':'correct','patterns':['invented']}])
