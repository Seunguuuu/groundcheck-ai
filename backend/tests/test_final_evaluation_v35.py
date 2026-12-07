"""Synthetic offline final-evaluation fixtures; no models, search or DB."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from app.services.evidence_trace import input_snapshot
from app.services.final_evaluation import (build_plan, code_snapshot, digest,
                                           prepare_review, score_review,
                                           validate_plan, write_new_json)


VERSION = 'question-first-v35-test'


@pytest.fixture
def workspace(tmp_path):
    source = tmp_path / 'backend' / 'app'
    source.mkdir(parents=True)
    (source / 'version.py').write_text('VERSION = "frozen"\n', encoding='utf-8')
    (tmp_path / '.env').write_text('GEMINI_API_KEY=not-a-real-key\n', encoding='utf-8')
    return tmp_path


@pytest.fixture
def plan(workspace):
    return build_plan({'cases': [
        {'id': 'R001', 'question': '합성 질문 하나인가요?', 'category': 'negation'},
        {'id': 'R002', 'question': '합성 질문 둘인가요?', 'category': 'number'},
        {'id': 'R003', 'question': '합성 질문 셋인가요?'},
        {'id': 'R004', 'question': '합성 질문 넷인가요?'},
    ]}, workspace, VERSION)


def prediction(label='supported'):
    return {'model': 'synthetic-test-model', 'model_revision': 'test-revision',
            'label': label, 'confidence': .8,
            'probabilities': {key: .8 if key == label else .1 for key in ('supported', 'refuted', 'neutral')}}


def make_verdict(number=1, raw=None):
    premise = f'합성 근거 {number}: 하늘은 파랗다.'
    claim = '하늘은 파랗다.'
    evidence = {'id': f'ev-{number}', 'text': premise, 'source': 'synthetic-document',
                'source_url': 'https://example.invalid/evidence', 'publisher': 'test', 'score': .8}
    check = {'evidence_id': evidence['id'], 'source': evidence['source'],
             'input_snapshot': input_snapshot(premise, claim),
             'raw_prediction': raw if raw is not None else prediction(), 'held': False}
    return {'claim': claim, 'label': 'neutral', 'confidence': 0.,
            'probabilities': {'supported': 0., 'refuted': 0., 'neutral': 1.},
            'human_decision': {'label': 'refuted', 'comment': 'not raw prediction'},
            'evidence': evidence, 'comparison_items': [{'evidence': evidence}],
            'relation_checks': [check]}


def record(plan, case=0, verdicts=None):
    row = plan['cases'][case]
    return {'id': row['id'], 'question': row['question'], 'pipelineVersion': VERSION,
            'code_sha256': plan['code_sha256'], 'plan_sha256': plan['plan_sha256'],
            'httpStatus': 200,
            'result': {'thread_id': 'synthetic', 'question': row['question'],
                       'answer': '하늘은 파랗다.', 'status': 'needs_review',
                       'answer_coverage': {'pipeline_version': VERSION},
                       'verdicts': verdicts if verdicts is not None else [make_verdict()]}}


def complete(review, labels):
    result = deepcopy(review)
    for row, label in zip(result['pairs'], labels):
        row.update(review_status='completed', judgment=label)
    return result


def test_plan_is_not_holdout_and_metrics_not_faked(plan, workspace):
    assert validate_plan(plan, workspace) == plan
    assert plan['dataset_role'] == 'development_regression'
    assert plan['metrics'] == {'state': 'not_run', 'executed_cases': 0,
                               'pending_cases': 4, 'human_nli_agreement': None,
                               'factual_accuracy': None}
    assert plan['offline_step_paid_api_calls'] == 0
    assert all('.env' not in name for name in plan['code_hashes'])
    assert plan['code_sha256'] == digest(plan['code_hashes'])


def test_source_drift_blocks_prepare(plan, workspace):
    (workspace / 'backend/app/version.py').write_text('changed', encoding='utf-8')
    with pytest.raises(ValueError, match='changed after freeze'):
        prepare_review(plan, [], workspace)


def test_unrelated_output_or_secret_does_not_change_pipeline_hash(workspace):
    before = code_snapshot(workspace)
    (workspace / '.env').write_text('changed-secret', encoding='utf-8')
    (workspace / 'report.json').write_text('{}', encoding='utf-8')
    assert code_snapshot(workspace) == before


def test_database_typescript_schema_is_frozen_together_with_ddl(workspace):
    schema = workspace / 'db' / 'schema.ts'
    schema.parent.mkdir()
    schema.write_text('export const syntheticSchema = 1;', encoding='utf-8')
    frozen = build_plan({'cases': [{'id': 'R1', 'question': '합성 질문인가요?'}]}, workspace, VERSION)
    assert 'db/schema.ts' in frozen['code_hashes']
    schema.write_text('export const syntheticSchema = 2;', encoding='utf-8')
    with pytest.raises(ValueError, match='changed after freeze'):
        validate_plan(frozen, workspace)


@pytest.mark.parametrize('rows', [[], [{'id': '../x', 'question': '문장'}],
    [{'id': 'R1', 'question': '질문'}, {'id': 'R1', 'question': '다른질문'}],
    [{'id': 'R1', 'question': '질문'}, {'id': 'R2', 'question': '질문'}],
    [{'id': 'R1', 'question': '질문', 'document_text': '미고정 문서'}]])
def test_invalid_sources_rejected(workspace, rows):
    with pytest.raises(ValueError):
        build_plan({'cases': rows}, workspace, VERSION)


def test_plan_tampering_rejected(plan):
    edited = deepcopy(plan)
    edited['cases'][0]['question'] += '추가'
    with pytest.raises(ValueError, match='Integrity'):
        validate_plan(edited)


def test_empty_results_preserve_pending_and_null_metrics(plan):
    private, blind = prepare_review(plan, [])
    assert private['state_counts'] == {'pending': 4}
    assert private['pairs'] == blind['pairs'] == []
    score = score_review(private, blind)
    assert score['scored_pairs'] == 0
    assert score['human_a_vs_raw_nli']['agreement'] is None
    assert score['incomplete'] is True


def test_provider_block_is_separate_from_missing_nli_and_preserves_planned_denominator(plan):
    row = record(plan, verdicts=[])
    row['result']['status'] = 'no_claims'
    row['provider_blocking_reason'] = 'planning_provider_error'
    private, blind = prepare_review(plan, [row])
    assert private['run_summary']['provider_blocked_questions'] == 1
    assert private['run_summary']['pending_questions'] == 3
    assert private['run_summary']['fact_answer_available_count'] == 0
    assert private['run_summary']['fact_answer_generation_rate_on_planned'] == 0
    assert private['state_counts']['no_eligible_pair'] == 1
    assert not blind['pairs']


def test_only_raw_prediction_not_policy_or_human_is_prepared(plan):
    private, blind = prepare_review(plan, [record(plan)])
    assert private['pairs'][0]['raw_prediction']['label'] == 'supported'
    text = json.dumps(blind['pairs'], ensure_ascii=False)
    for hidden in ('raw_prediction', 'probabilities', 'confidence', 'human_decision'):
        assert hidden not in text
    assert blind['pairs'][0]['judgment'] is None
    assert private['state_counts'] == {'pair_selected': 1, 'pending': 3}


def test_final_verdicts_only_history_never_sampled(plan):
    row = record(plan, verdicts=[])
    row['result']['revision_history'] = [{'verdicts': [make_verdict()]}]
    private, _ = prepare_review(plan, [row])
    assert not private['pairs']
    assert private['state_counts']['no_eligible_pair'] == 1


def test_seed_selection_independent_of_labels_and_order(plan):
    verdicts = [make_verdict(i) for i in range(8)]
    private, _ = prepare_review(plan, [record(plan, verdicts=verdicts)], seed='fixed')
    mutated = deepcopy(verdicts)
    for verdict in mutated:
        verdict['relation_checks'][0]['raw_prediction'] = prediction('refuted')
    second, _ = prepare_review(plan, [record(plan, verdicts=list(reversed(mutated)))], seed='fixed')
    assert len(private['pairs']) == len(second['pairs']) == 1
    assert private['pairs'][0]['pair_id'] == second['pairs'][0]['pair_id']
    assert private['case_states'][0]['eligible_pairs'] == 8


def test_duplicate_checks_are_deduplicated_without_extra_sampling_weight(plan):
    verdict = make_verdict()
    verdict['relation_checks'] *= 4
    private, _ = prepare_review(plan, [record(plan, verdicts=[verdict])])
    assert private['case_states'][0]['eligible_pairs'] == 1


def test_model_profile_mismatch_is_not_eligible(plan):
    row = record(plan)
    row['result']['answer_coverage']['execution_profile'] = {
        'nli_mode': 'transformers', 'configured_nli_model': 'different-model'}
    private, _ = prepare_review(plan, [row])
    assert private['rejected_checks'] == {'configured_model_mismatch': 1}
    assert private['pairs'] == []


def test_nontransformer_profile_is_not_eligible(plan):
    row = record(plan)
    row['result']['answer_coverage']['execution_profile'] = {'nli_mode': 'heuristic'}
    private, _ = prepare_review(plan, [row])
    assert private['rejected_checks'] == {'non_transformer_execution': 1}


def test_mixed_model_versions_rejected(plan):
    first, second = record(plan), record(plan, 1)
    second['result']['verdicts'][0]['relation_checks'][0]['raw_prediction']['model_revision'] = 'different-revision'
    with pytest.raises(ValueError, match='Mixed NLI model'):
        prepare_review(plan, [first, second])


def test_unknown_model_revision_disclosed_not_invented(plan):
    row = record(plan)
    row['result']['verdicts'][0]['relation_checks'][0]['raw_prediction']['model_revision'] = None
    private, _ = prepare_review(plan, [row])
    assert private['model_identities'] == [{'model': 'synthetic-test-model', 'model_revision': None}]
    assert private['all_model_revisions_pinned'] is False


def test_conflicting_predictions_for_identical_input_rejected(plan):
    a, b = make_verdict(), make_verdict(raw=prediction('refuted'))
    with pytest.raises(ValueError, match='conflicting_prediction'):
        prepare_review(plan, [record(plan, verdicts=[a, b])])


@pytest.mark.parametrize('mutation, reason', [
    (lambda c: c.pop('raw_prediction'), 'non_inference_or_input_limit'),
    (lambda c: c['raw_prediction'].pop('model'), 'missing_model_identity'),
    (lambda c: c['raw_prediction'].update(input_limit_exceeded=True), 'non_inference_or_input_limit'),
    (lambda c: c['raw_prediction'].update(requires_review=True), 'non_inference_or_input_limit'),
    (lambda c: c['raw_prediction']['probabilities'].update(neutral=float('nan')), 'invalid_probabilities'),
    (lambda c: c['raw_prediction']['probabilities'].update(neutral=True), 'invalid_probabilities'),
    (lambda c: c['raw_prediction'].update(confidence=.1), 'inconsistent_prediction'),
    (lambda c: c['input_snapshot'].update(premise='변경'), 'invalid_input_snapshot'),
    (lambda c: c.update(evidence_id='absent'), 'evidence_snapshot_mismatch'),
    (lambda c: c.update(source='다른문서'), 'evidence_snapshot_mismatch'),
])
def test_missing_or_untrusted_prediction_is_no_pair_not_neutral(plan, mutation, reason):
    verdict = make_verdict()
    mutation(verdict['relation_checks'][0])
    # NaN is deliberately rejected before serializing any trusted manifest.
    row = record(plan, verdicts=[verdict])
    if reason == 'invalid_probabilities' and str(verdict['relation_checks'][0]['raw_prediction']['probabilities']['neutral']) == 'nan':
        with pytest.raises(ValueError):
            prepare_review(plan, [row])
        return
    private, _ = prepare_review(plan, [row])
    assert private['pairs'] == []
    assert private['state_counts']['no_eligible_pair'] == 1
    assert private['rejected_checks'][reason] == 1


def test_failures_and_no_pair_and_missing_retained_in_denominators(plan):
    failed = record(plan, 1)
    failed.update(httpStatus=503, error='synthetic outage')
    failed.pop('result')
    private, blind = prepare_review(plan, [record(plan), failed, record(plan, 2, verdicts=[])])
    assert private['state_counts'] == {'pair_selected': 1, 'execution_failed': 1,
                                       'no_eligible_pair': 1, 'pending': 1}
    report = score_review(private, complete(blind, ['supported']))
    assert report['planned_questions'] == 4
    assert report['scored_pairs'] == 1
    assert report['incomplete'] is True
    assert report['run_summary']['successful_executions'] == 2
    assert report['run_summary']['execution_failed'] == 1
    assert report['run_summary']['pending_questions'] == 1
    assert report['run_summary']['fact_answer_available_count'] == 1
    assert report['run_summary']['fact_answer_generation_rate_on_planned'] == .25
    assert report['run_summary']['fact_answer_rate_on_successful'] == .5


def test_delivery_policy_separates_auto_review_draft_and_no_answer(plan):
    auto = record(plan, 0)
    auto['elapsedMs'] = 20
    auto['result']['status'] = 'completed'
    auto['result']['verdicts'][0].pop('human_decision')
    pending_review = record(plan, 1)
    pending_review['elapsedMs'] = 40
    draft = record(plan, 2, verdicts=[])
    draft['elapsedMs'] = 60
    draft['result']['status'] = 'no_claims'
    draft['result']['answer'] = '답변을 생성하지 않았습니다.'
    draft['result']['answer_coverage']['reference_explanation'] = {
        'status': 'unverified', 'origin': 'llm_prior_knowledge',
        'included_in_verification': False, 'usable_as_evidence': False,
        'text': '검증되지 않은 합성 초안'}
    no_answer = record(plan, 3, verdicts=[])
    no_answer['result']['status'] = 'no_claims'
    no_answer['result']['answer'] = '문자열은 존재하지만 사실 답변은 없습니다.'
    private, blind = prepare_review(plan, [auto, pending_review, draft, no_answer])
    summary = private['run_summary']
    assert summary['completion_kind_counts']['automatic_verified'] == 1
    assert summary['completion_kind_counts']['pending_review'] == 1
    assert summary['completion_kind_counts']['no_verifiable_answer'] == 2
    assert summary['fact_answer_available_count'] == 2
    assert summary['unverified_draft_available_count'] == 1
    assert summary['response_available_count'] == 3
    assert summary['automatic_verification_completed_count'] == 1
    assert summary['fact_answer_generation_rate_on_planned'] == .5
    assert summary['response_available_rate_on_planned'] == .75
    assert summary['latency']['p50_ms'] == 40
    assert summary['latency']['p95_ms'] == 60
    assert score_review(private, blind)['run_summary'] == summary


def test_human_completion_never_counted_automatic(plan):
    row = record(plan)
    row['result']['status'] = 'completed'
    private, _ = prepare_review(plan, [row])
    assert private['run_summary']['completion_kind_counts']['human_reviewed'] == 1
    assert private['run_summary']['automatic_verification_completed_count'] == 0


def test_pending_all_has_unmeasured_delivery_rates(plan):
    private, _ = prepare_review(plan, [])
    assert private['run_summary']['fact_answer_generation_rate_on_planned'] is None
    assert private['run_summary']['automatic_completion_rate_on_planned'] is None
    assert private['run_summary']['factual_accuracy'] is None


def test_false_delivery_claims_are_rejected(plan):
    row = record(plan)
    row['result']['completion_kind'] = 'automatic_verified'
    with pytest.raises(ValueError, match='shared policy'):
        prepare_review(plan, [row])


def test_more_than_100_cases_rejected(workspace):
    with pytest.raises(ValueError, match='1 to 100'):
        build_plan({'cases': [{'id': f'R{i}', 'question': f'질문 {i}'} for i in range(101)]}, workspace, VERSION)


@pytest.mark.parametrize('edit', [
    lambda r: r.update(question='다른 질문'),
    lambda r: r.update(pipelineVersion='old'),
    lambda r: r.update(plan_sha256='0' * 64),
    lambda r: r.update(code_sha256='0' * 64),
    lambda r: r['result']['answer_coverage'].update(pipeline_version='old'),
    lambda r: r['result'].update(pipeline_version='old'),
    lambda r: r['result'].update(question='다른 질문'),
    lambda r: r.update(document_sha256='a' * 64),
])
def test_mismatched_result_identity_rejected(plan, edit):
    row = record(plan)
    edit(row)
    with pytest.raises(ValueError):
        prepare_review(plan, [row])


def test_unknown_duplicate_results_rejected(plan):
    row = record(plan)
    with pytest.raises(ValueError, match='Duplicate'):
        prepare_review(plan, [row, row])
    row['id'] = 'UNKNOWN'
    with pytest.raises(ValueError, match='Unknown'):
        prepare_review(plan, [row])


def test_partial_pending_and_unreviewable_excluded_not_neutral(plan):
    private, blind = prepare_review(plan, [record(plan, i) for i in range(4)])
    blind['pairs'][0].update(review_status='completed', judgment='refuted')
    blind['pairs'][1].update(review_status='partial', judgment='supported')
    blind['pairs'][2].update(review_status='unreviewable')
    result = score_review(private, blind)
    assert result['scored_pairs'] == 1
    assert result['excluded_pairs'] == 3
    assert result['human_a_vs_raw_nli']['confusion_matrix']['refuted']['supported'] == 1
    assert result['human_a_vs_raw_nli']['confusion_matrix']['neutral']['neutral'] == 0
    assert result['human_a_vs_raw_nli']['agreement'] == 0
    assert result['factual_accuracy'] is result['human_b_agreement'] is None
    assert result['confidence_diagnostics']['uncalibrated'] is True
    assert result['confidence_diagnostics']['threshold_tuning_performed'] is False


def test_category_denominators_and_confidence_bins(plan):
    private, blind = prepare_review(plan, [record(plan, i) for i in range(4)])
    result = score_review(private, complete(blind, ['supported', 'refuted', 'neutral', 'supported']))
    assert result['human_a_vs_raw_nli']['n'] == 4
    assert result['human_a_vs_raw_nli']['agreement'] == .5
    assert result['by_category']['negation']['n'] == 1
    assert result['by_category']['number']['n'] == 1
    assert result['by_category']['unknown']['n'] == 2
    assert result['confidence_diagnostics']['bins']['0.8-0.9'] == {'reviewed_pairs': 4, 'observed_agreement': .5}
    assert result['incomplete'] is False


@pytest.mark.parametrize('edit', [
    lambda r: r['pairs'][0].update(question='변조'),
    lambda r: r['pairs'][0]['document'].update(source_url='https://example.invalid/tampered'),
    lambda r: r['pairs'][0]['input_snapshot'].update(hypothesis='변조'),
    lambda r: r['pairs'][0].update(pipeline_version='old'),
    lambda r: r.update(reviewer_alias='B'),
    lambda r: r.update(manifest_sha256='a' * 64),
    lambda r: r['pairs'].append(deepcopy(r['pairs'][0])),
    lambda r: r['pairs'].clear(),
    lambda r: r['pairs'][0].update(review_status='completed', judgment=None),
    lambda r: r['pairs'][0].update(review_status='unreviewable', judgment='neutral'),
    lambda r: r['pairs'][0].update(review_status='pending', judgment='neutral'),
])
def test_tampered_or_inconsistent_human_reviews_rejected(plan, edit):
    private, blind = prepare_review(plan, [record(plan)])
    edit(blind)
    with pytest.raises(ValueError):
        score_review(private, blind)


def test_private_manifest_integrity_checked(plan):
    private, blind = prepare_review(plan, [record(plan)])
    private['pairs'][0]['raw_prediction']['label'] = 'neutral'
    with pytest.raises(ValueError, match='Integrity'):
        score_review(private, blind)


def test_write_exclusive_preserves_existing_review(tmp_path):
    file = tmp_path / 'human.json'
    write_new_json(file, {'human': 'original'})
    with pytest.raises(FileExistsError):
        write_new_json(file, {'human': 'overwrite'})
    assert json.loads(file.read_text(encoding='utf-8')) == {'human': 'original'}


def test_cli_plan_prepare_score_offline(plan, workspace, tmp_path, capsys):
    from scripts.prepare_final_evaluation_v35 import main
    source = tmp_path / 'source.json'
    write_new_json(source, {'cases': [{'id': 'R001', 'question': '시험 질문인가요?'}]})
    out = tmp_path / 'frozen'
    main(['plan', '--source', str(source), '--output-dir', str(out), '--workspace', str(workspace)])
    frozen = json.loads((out / 'frozen-plan.json').read_text(encoding='utf-8'))
    assert frozen['planned_cases'] == 1
    results = tmp_path / 'empty-results'
    results.mkdir()
    prepared = tmp_path / 'prepared'
    main(['prepare', '--plan', str(out / 'frozen-plan.json'), '--results-dir', str(results),
          '--output-dir', str(prepared), '--workspace', str(workspace)])
    report = tmp_path / 'score.json'
    main(['score', '--manifest', str(prepared / 'private-manifest.json'),
          '--review', str(prepared / 'reviewer-A-blind.json'), '--output', str(report)])
    data = json.loads(report.read_text(encoding='utf-8'))
    assert data['scored_pairs'] == 0
    assert data['human_a_vs_raw_nli']['agreement'] is None
    assert data['question_state_counts'] == {'pending': 1}
    assert data['offline_step_paid_api_calls'] == 0
    with pytest.raises(FileExistsError):
        main(['plan', '--source', str(source), '--output-dir', str(out), '--workspace', str(workspace)])


def test_cli_nested_source_plan_strips_expected_answers(workspace, tmp_path):
    from scripts.prepare_final_evaluation_v35 import main
    source = tmp_path / 'nested.json'
    write_new_json(source, {'plan': {'cases': [{'id': 'R001', 'question': '질문인가요?',
                                               'category': 'event', 'expected_draft': '절대검수자에게노출금지'}]}})
    out = tmp_path / 'frozen-nested'
    main(['plan', '--source', str(source), '--source-key', 'plan',
          '--output-dir', str(out), '--workspace', str(workspace)])
    data = json.loads((out / 'frozen-plan.json').read_text(encoding='utf-8'))
    assert data['cases'][0]['category'] == 'event'
    assert 'expected_draft' not in json.dumps(data, ensure_ascii=False)
    assert '절대검수자에게노출금지' not in json.dumps(data, ensure_ascii=False)

