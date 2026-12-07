"""Offline, fail-closed final-evaluation preparation; never runs a provider.

Existing development questions are not a holdout. A relation review compares the
same recorded model input with one person's relation judgment, not factual truth.
Hashes detect accidental drift; they are not signatures or reviewer authentication.
"""
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re

from app.services.evidence_trace import valid_input_snapshot
from app.services.response_delivery import response_delivery
from app.services.study_metrics import LABELS, agreement
from app.services.verdict_provenance import completion_kind


PLAN_SCHEMA = 'final-evaluation-plan-v1'
MANIFEST_SCHEMA = 'final-evaluation-private-v1'
REVIEW_SCHEMA = 'final-evaluation-review-v1'
CODE_PATTERNS = ('app/**/*.ts', 'app/**/*.tsx', 'app/**/*.css',
                 'backend/app/**/*.py', 'db/**/*.sql', 'db/**/*.ts', 'db/**/*.tsx')
CODE_FILES = ('package.json', 'pnpm-lock.yaml', 'requirements.txt',
              'backend/requirements.txt', 'backend/requirements-gemini.txt',
              'Dockerfile', 'backend/Dockerfile',
              'docker-compose.yml', 'docker-compose.yaml', 'compose.yml',
              'compose.yaml', 'tsconfig.json', 'next.config.ts', 'vite.config.ts',
              'scripts/run-final-evaluation-v35.mjs', 'tests/lib/final-job-runner.mjs',
              'tests/lib/no-answer-recovery.mjs',
              'scripts/final-nli-review-ui-v35.mjs',
              'backend/scripts/prepare_final_evaluation_v35.py')
HEX = re.compile(r'^[0-9a-f]{64}$')
CASE_ID = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$')
RELATION_NOTE = ('One recorded input pair per question, selected without using its '
                 'label or confidence. Reviewer A only; not independent dual review. '
                 'Agreement measures sentence relations, not factual accuracy. '
                 'Existing questions are development regression, not holdout. '
                 'Confidence intervals assume independent pairs; related question families may violate this.')


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()


def _seal(value, field):
    value[field] = digest(value)
    return value


def _check_seal(value, field):
    if not isinstance(value, dict) or not HEX.fullmatch(str(value.get(field, ''))):
        raise ValueError('Missing integrity hash: ' + field)
    body = {k: v for k, v in value.items() if k != field}
    if digest(body) != value[field]:
        raise ValueError('Integrity mismatch: ' + field)


def code_snapshot(workspace):
    root = Path(workspace).resolve()
    paths = {p for pattern in CODE_PATTERNS for p in root.glob(pattern) if p.is_file()}
    paths.update(root / name for name in CODE_FILES if (root / name).is_file())
    if not paths:
        raise ValueError('No pipeline source files found')
    hashes = {}
    for path in sorted(paths):
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            raise ValueError('Source path escapes workspace')
        hashes[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return {'code_sha256': digest(hashes), 'code_hashes': hashes}


def build_plan(source, workspace, pipeline_version):
    if not isinstance(source, dict) or not isinstance(source.get('cases'), list):
        raise ValueError('Source must contain cases')
    if not isinstance(pipeline_version, str) or not pipeline_version.strip():
        raise ValueError('Explicit pipeline version required')
    cases, ids, questions = [], set(), set()
    for row in source['cases']:
        if not isinstance(row, dict) or not CASE_ID.fullmatch(str(row.get('id', ''))):
            raise ValueError('Invalid case ID')
        question = row.get('question')
        if not isinstance(question, str) or len(question.strip()) < 2 or len(question) > 2000:
            raise ValueError('Invalid question')
        if row['id'] in ids or question.strip() in questions:
            raise ValueError('Duplicate case ID or question')
        if any(row.get(key) for key in ('document_text', 'document_id', 'document_sha256')):
            raise ValueError('This question-first plan does not accept uploaded documents')
        category = row.get('category', 'unknown')
        if not isinstance(category, str) or not category.strip():
            raise ValueError('Invalid category')
        ids.add(row['id']); questions.add(question.strip())
        cases.append({'id': row['id'], 'question': question, 'category': category,
                      'document_sha256': None, 'document_name': None})
    if not cases or len(cases) > 100:
        raise ValueError('Evaluation requires 1 to 100 questions')
    snapshot = code_snapshot(workspace)
    return _seal({'schema': PLAN_SCHEMA, 'dataset_role': 'development_regression',
                  'selection_note': 'Reused development questions; not an unseen or independent holdout.',
                  'created_at': datetime.now(timezone.utc).isoformat(),
                  'pipeline_version': pipeline_version, **snapshot,
                  'source_cases_sha256': digest(cases), 'cases': cases,
                  'planned_cases': len(cases), 'offline_step_paid_api_calls': 0,
                  'metrics': {'state': 'not_run', 'executed_cases': 0,
                              'pending_cases': len(cases), 'human_nli_agreement': None,
                              'factual_accuracy': None}}, 'plan_sha256')


def validate_plan(plan, workspace=None):
    _check_seal(plan, 'plan_sha256')
    if plan.get('schema') != PLAN_SCHEMA or plan.get('dataset_role') != 'development_regression':
        raise ValueError('Unsupported plan or misleading dataset role')
    cases = plan.get('cases')
    if not isinstance(cases, list) or not 1 <= len(cases) <= 100 or len(cases) != plan.get('planned_cases'):
        raise ValueError('Invalid planned cases')
    ids, questions = set(), set()
    for row in cases:
        if not isinstance(row, dict) or set(row) != {'id', 'question', 'category', 'document_sha256', 'document_name'}:
            raise ValueError('Invalid planned case shape')
        if not CASE_ID.fullmatch(str(row['id'])) or row['id'] in ids:
            raise ValueError('Duplicate or invalid planned case')
        if not isinstance(row['question'], str) or len(row['question'].strip()) < 2 or len(row['question']) > 2000:
            raise ValueError('Invalid planned question')
        if row['question'].strip() in questions or not isinstance(row['category'], str) or not row['category'].strip():
            raise ValueError('Duplicate question or invalid category')
        if row['document_sha256'] is not None or row['document_name'] is not None:
            raise ValueError('Uploaded documents unsupported in this question-first plan')
        ids.add(row['id']); questions.add(row['question'].strip())
    if not isinstance(plan.get('pipeline_version'), str) or not plan['pipeline_version'].strip():
        raise ValueError('Missing pipeline version')
    hashes = plan.get('code_hashes')
    if not isinstance(hashes, dict) or not hashes or any(not HEX.fullmatch(str(v)) for v in hashes.values()):
        raise ValueError('Invalid source hashes')
    if digest(hashes) != plan.get('code_sha256') or digest(cases) != plan.get('source_cases_sha256'):
        raise ValueError('Plan source hash mismatch')
    if workspace is not None and code_snapshot(workspace) != {'code_sha256': plan['code_sha256'], 'code_hashes': hashes}:
        raise ValueError('Pipeline source changed after freeze; create a new plan')
    return plan


def _prediction(raw):
    if not isinstance(raw, dict) or raw.get('input_limit_exceeded') or raw.get('requires_review') or raw.get('window_diagnostics'):
        raise ValueError('non_inference_or_input_limit')
    if not isinstance(raw.get('model'), str) or not raw['model'].strip():
        raise ValueError('missing_model_identity')
    revision = raw.get('model_revision')
    if revision is not None and (not isinstance(revision, str) or not revision.strip()):
        raise ValueError('invalid_model_revision')
    probs = raw.get('probabilities')
    if not isinstance(probs, dict) or set(probs) != set(LABELS):
        raise ValueError('invalid_probabilities')
    for number in [*probs.values(), raw.get('confidence')]:
        if isinstance(number, bool) or not isinstance(number, (int, float)) or not math.isfinite(number) or not 0 <= number <= 1:
            raise ValueError('invalid_probabilities')
    label = raw.get('label')
    if abs(sum(probs.values()) - 1) > .001 or label not in LABELS or abs(probs[label] - raw['confidence']) > 1e-6:
        raise ValueError('inconsistent_prediction')
    if probs[label] < max(probs.values()) - 1e-6:
        raise ValueError('non_argmax_prediction')
    return {'label': label, 'confidence': raw['confidence'], 'probabilities': deepcopy(probs),
            'model': raw['model'], 'model_revision': revision,
            'revision_pinned': revision is not None}


def _candidate_pairs(case, result):
    """Only final verdict relation checks, never history or policy predictions."""
    rows, rejected = {}, Counter()
    verdicts = result.get('verdicts')
    question_evidence = result.get('question_evidence', [])
    if not isinstance(question_evidence, list):
        raise ValueError('Invalid question evidence list')
    profile = result['answer_coverage'].get('execution_profile', {})
    if not isinstance(profile, dict):
        raise ValueError('Invalid execution profile')
    if not isinstance(verdicts, list):
        raise ValueError('Invalid final verdict list')
    for verdict in verdicts:
        if not isinstance(verdict, dict):
            raise ValueError('Invalid final verdict')
        evidence = {}
        comparison_items = verdict.get('comparison_items', [])
        if not isinstance(comparison_items, list):
            raise ValueError('Invalid comparison items')
        for item in [verdict.get('evidence'), *(x.get('evidence') for x in comparison_items if isinstance(x, dict)),
                     *question_evidence]:
            if not isinstance(item, dict) or not isinstance(item.get('id'), str):
                continue
            if item['id'] in evidence and evidence[item['id']] != item:
                # Ranking scores can differ, but text and document identity cannot.
                old = evidence[item['id']]
                if any(old.get(k) != item.get(k) for k in ('text', 'source', 'source_url', 'publisher', 'parent_evidence_id')):
                    raise ValueError('Conflicting recorded evidence identity')
            evidence[item['id']] = item
        checks = verdict.get('relation_checks', [])
        if not isinstance(checks, list):
            raise ValueError('Invalid final relation checks')
        for check in checks:
            if (isinstance(check, dict) and check.get('evidence_role') == 'auxiliary'
                    and check.get('nli_evaluated') is False and 'raw_prediction' not in check):
                continue  # Explicitly excluded scope is not a failed or observed NLI pair.
            try:
                if not isinstance(check, dict) or not valid_input_snapshot(check.get('input_snapshot')):
                    raise ValueError('invalid_input_snapshot')
                snap = check['input_snapshot']
                if not snap['premise'].strip() or not snap['hypothesis'].strip() or snap['hypothesis'] != verdict.get('claim'):
                    raise ValueError('claim_snapshot_mismatch')
                item = evidence.get(check.get('evidence_id'))
                if not item or item.get('text') != snap['premise'] or item.get('source') != check.get('source'):
                    raise ValueError('evidence_snapshot_mismatch')
                pred = _prediction(check.get('raw_prediction'))
                if profile.get('nli_mode', 'transformers') != 'transformers':
                    raise ValueError('non_transformer_execution')
                if profile.get('configured_nli_model', pred['model']) != pred['model']:
                    raise ValueError('configured_model_mismatch')
                document = {k: item.get(k) for k in ('id', 'parent_evidence_id', 'source', 'source_url', 'publisher', 'published_at')}
                document['text_sha256'] = snap['premise_sha256']
                pair = {'case_id': case['id'], 'question': case['question'], 'category': case['category'],
                        'pipeline_version': result['answer_coverage']['pipeline_version'],
                        'input_snapshot': deepcopy(snap), 'document': document,
                        'document_sha256': digest(document)}
                pair_id = 'pair-' + digest(pair)
                full = {'pair_id': pair_id, **pair, 'raw_prediction': pred}
                if pair_id in rows and rows[pair_id] != full:
                    raise ValueError('conflicting_prediction_for_identical_pair')
                rows[pair_id] = full
            except ValueError as exc:
                if str(exc) == 'conflicting_prediction_for_identical_pair':
                    raise
                rejected[str(exc)] += 1
    return list(rows.values()), dict(rejected)


def _blind_row(pair):
    return {k: deepcopy(v) for k, v in pair.items() if k != 'raw_prediction'}


def _run_summary(states):
    """Execution/delivery counts, never inferred from a nonempty answer alone."""
    counts = Counter({key: 0 for key in ('pending', 'execution_failed', 'automatic_verified',
                                         'human_reviewed', 'pending_review', 'no_verifiable_answer',
                                         'unverifiable_closed')})
    flags = Counter()
    elapsed = []
    for state in states:
        kind = state.get('completion_kind', 'execution_failed' if state['state'] == 'execution_failed' else 'pending')
        counts[kind] += 1
        for key in ('fact_answer_available', 'unverified_draft_available',
                    'response_available', 'automatic_verification_completed'):
            flags[key] += bool(state.get('delivery', {}).get(key))
        duration = state.get('elapsed_ms')
        if duration is not None:
            elapsed.append(duration)
    n = len(states)
    successful = n - counts['pending'] - counts['execution_failed']
    executed = n - counts['pending']
    elapsed.sort()
    return {'planned_questions': n, 'successful_executions': successful,
            'execution_failed': counts['execution_failed'], 'pending_questions': counts['pending'],
            'provider_blocked_questions': sum(bool(s.get('provider_blocking_reason')) for s in states),
            'completion_kind_counts': dict(counts),
            **{key + '_count': flags[key] for key in ('fact_answer_available', 'unverified_draft_available',
                                                       'response_available', 'automatic_verification_completed')},
            'fact_answer_generation_rate_on_planned': flags['fact_answer_available'] / n if executed else None,
            'response_available_rate_on_planned': flags['response_available'] / n if executed else None,
            'automatic_completion_rate_on_planned': flags['automatic_verification_completed'] / n if executed else None,
            'fact_answer_rate_on_successful': flags['fact_answer_available'] / successful if successful else None,
            'latency': {'recorded_questions': len(elapsed),
                        'p50_ms': elapsed[max(0, math.ceil(.5 * len(elapsed)) - 1)] if elapsed else None,
                        'p95_ms': elapsed[max(0, math.ceil(.95 * len(elapsed)) - 1)] if elapsed else None,
                        'method': 'nearest-rank; valid recorded elapsedMs only'},
            'factual_accuracy': None,
            'note': 'Delivery uses existing response_delivery/completion_kind policy, not answer nonemptiness. '
                    'Planned-denominator rates are progress measures; pending/failed questions remain in the denominator. '
                    'No executed questions means unmeasured rates, not measured zero accuracy.'}


def prepare_review(plan, records, workspace=None, seed='groundcheck-final-v35'):
    validate_plan(plan, workspace)
    if not isinstance(records, list) or not isinstance(seed, str) or not seed:
        raise ValueError('Records list and fixed nonempty seed required')
    lookup = {c['id']: c for c in plan['cases']}
    records_by_id = {}
    for record in records:
        if not isinstance(record, dict) or record.get('id') not in lookup:
            raise ValueError('Unknown result case')
        if record['id'] in records_by_id:
            raise ValueError('Duplicate result case')
        case = lookup[record['id']]
        if record.get('question') != case['question'] or record.get('pipelineVersion') != plan['pipeline_version']:
            raise ValueError('Result question or pipeline version mismatch')
        if record.get('plan_sha256') != plan['plan_sha256'] or record.get('code_sha256') != plan['code_sha256']:
            raise ValueError('Result not bound to this frozen plan')
        if record.get('document_sha256') is not None:
            raise ValueError('Unexpected uploaded document')
        records_by_id[record['id']] = record
    selected, states, rejected_all, identities = [], [], Counter(), set()
    for case in plan['cases']:
        record = records_by_id.get(case['id'])
        state = {'id': case['id'], 'question': case['question'], 'category': case['category'],
                 'state': 'pending', 'eligible_pairs': 0, 'rejected_checks': {}, 'record_sha256': None}
        if record is not None:
            state['record_sha256'] = digest(record)
            provider_block = record.get('provider_blocking_reason')
            if provider_block is not None:
                if not isinstance(provider_block, str) or not provider_block.strip():
                    raise ValueError('Invalid provider blocking diagnostic')
                state['provider_blocking_reason'] = provider_block
            duration = record.get('elapsedMs')
            if (not isinstance(duration, bool) and isinstance(duration, (int, float))
                    and math.isfinite(duration) and duration >= 0):
                state['elapsed_ms'] = duration
            result = record.get('result')
            if not isinstance(result, dict) or record.get('httpStatus') != 200:
                state['state'] = 'execution_failed'
                state['failure_kind'] = str(record.get('error', 'missing_successful_result'))[:500]
            else:
                coverage = result.get('answer_coverage')
                if not isinstance(coverage, dict) or coverage.get('pipeline_version') != plan['pipeline_version']:
                    raise ValueError('Executed result version mismatch')
                if result.get('pipeline_version', plan['pipeline_version']) != plan['pipeline_version'] or result.get('question') != case['question']:
                    raise ValueError('Executed result identity mismatch')
                if result.get('status') not in {'completed', 'needs_review', 'no_claims', 'abstained'} or not isinstance(result.get('answer'), str):
                    raise ValueError('Invalid executed response status or answer')
                if not isinstance(result.get('verdicts'), list):
                    raise ValueError('Invalid executed verdicts')
                delivered = response_delivery(result['status'], result['answer'], result['verdicts'], coverage)
                completed_as = completion_kind(result['status'], result['verdicts'], coverage)
                if result.get('response_delivery', delivered) != delivered or result.get('completion_kind', completed_as) != completed_as:
                    raise ValueError('Recorded response delivery metadata disagrees with shared policy')
                state.update(completion_kind=completed_as, delivery=delivered)
                pairs, rejected = _candidate_pairs(case, result)
                identities.update((p['raw_prediction']['model'], p['raw_prediction']['model_revision']) for p in pairs)
                state.update({'state': 'pair_selected' if pairs else 'no_eligible_pair',
                              'eligible_pairs': len(pairs), 'rejected_checks': rejected})
                rejected_all.update(rejected)
                if pairs:
                    chosen = min(pairs, key=lambda p: digest([seed, case['id'], p['pair_id']]))
                    selected.append(chosen)
                    state['pair_id'] = chosen['pair_id']
        states.append(state)
    if len(identities) > 1:
        raise ValueError('Mixed NLI model identities/revisions; use separate frozen experiments')
    counts = dict(Counter(s['state'] for s in states))
    manifest = _seal({'schema': MANIFEST_SCHEMA, 'pipeline_version': plan['pipeline_version'],
                      'plan_sha256': plan['plan_sha256'], 'code_sha256': plan['code_sha256'],
                      'dataset_role': plan['dataset_role'], 'planned_cases': len(plan['cases']),
                      'selection_seed': seed, 'selection_rule': 'min sha256([seed, case_id, pair_id]); at most one per question',
                      'selection_uses_predictions': False, 'reviewer_alias': 'A', 'independent_reviewers': 1,
                      'model_identities': [{'model': model, 'model_revision': revision} for model, revision in identities],
                      'all_model_revisions_pinned': bool(identities) and all(revision is not None for _, revision in identities),
                      'case_states': states, 'state_counts': counts, 'rejected_checks': dict(rejected_all),
                      'run_summary': _run_summary(states),
                      'pairs': selected, 'note': RELATION_NOTE,
                      'metrics': {'state': 'awaiting_human_review', 'human_nli_agreement': None,
                                  'factual_accuracy': None}, 'offline_step_paid_api_calls': 0}, 'manifest_sha256')
    review = {'schema': REVIEW_SCHEMA, 'manifest_sha256': manifest['manifest_sha256'],
              'pipeline_version': plan['pipeline_version'], 'dataset_role': plan['dataset_role'],
              'reviewer_alias': 'A', 'note': RELATION_NOTE,
              'instructions': 'Judge only the displayed premise→hypothesis relation. Set review_status to completed and judgment to supported/refuted/neutral. Missing evidence is not neutral. partial/unreviewable/pending are excluded. Do not edit identity or text fields.',
              'pairs': [{**_blind_row(p), 'review_status': 'pending', 'judgment': None, 'reason': ''} for p in selected]}
    return manifest, review


def score_review(manifest, review):
    _check_seal(manifest, 'manifest_sha256')
    if manifest.get('schema') != MANIFEST_SCHEMA or manifest.get('dataset_role') != 'development_regression':
        raise ValueError('Unsupported private manifest')
    if not isinstance(review, dict) or review.get('schema') != REVIEW_SCHEMA:
        raise ValueError('Unsupported review')
    if (review.get('manifest_sha256') != manifest['manifest_sha256'] or review.get('pipeline_version') != manifest['pipeline_version']
            or review.get('dataset_role') != manifest['dataset_role'] or review.get('reviewer_alias') != 'A'):
        raise ValueError('Review does not match frozen manifest or reviewer')
    expected = {p['pair_id']: p for p in manifest['pairs']}
    if len(expected) != len(manifest['pairs']):
        raise ValueError('Duplicate private pairs')
    rows = review.get('pairs')
    if not isinstance(rows, list) or len(rows) != len(expected):
        raise ValueError('Incomplete or extended review file; keep pending rows')
    seen, scored, status_counts = set(), [], Counter()
    by_category, diagnostic_bins = {}, {f'{a/10:.1f}-{(a+1)/10:.1f}': [] for a in range(10)}
    for row in rows:
        if not isinstance(row, dict) or row.get('pair_id') not in expected or row['pair_id'] in seen:
            raise ValueError('Unknown or duplicate reviewed pair')
        seen.add(row['pair_id'])
        pair = expected[row['pair_id']]
        identity = {k: v for k, v in row.items() if k not in {'review_status', 'judgment', 'reason'}}
        if identity != _blind_row(pair) or not valid_input_snapshot(row.get('input_snapshot')):
            raise ValueError('Reviewed text, document, input hash or version was changed')
        status, label = row.get('review_status'), row.get('judgment')
        if status not in {'pending', 'completed', 'partial', 'unreviewable'} or not isinstance(row.get('reason'), str):
            raise ValueError('Invalid review status or reason')
        if status == 'completed' and label not in LABELS:
            raise ValueError('Completed review requires explicit relation judgment')
        if status in {'pending', 'unreviewable'} and label is not None:
            raise ValueError('Missing/unreviewable judgment must not become neutral')
        if status == 'partial' and label is not None and label not in LABELS:
            raise ValueError('Invalid partial judgment')
        status_counts[status] += 1
        pred = _prediction(pair['raw_prediction'])
        if status == 'completed':
            entry = (label, pred['label'])
            scored.append(entry)
            by_category.setdefault(pair['category'], []).append(entry)
            b = min(9, int(pred['confidence'] * 10))
            diagnostic_bins[f'{b/10:.1f}-{(b+1)/10:.1f}'].append(label == pred['label'])
    metrics = agreement(scored)
    bins = {key: {'reviewed_pairs': len(values), 'observed_agreement': sum(values) / len(values) if values else None}
            for key, values in diagnostic_bins.items()}
    return {'schema': 'final-evaluation-score-v1', 'pipeline_version': manifest['pipeline_version'],
            'plan_sha256': manifest['plan_sha256'], 'manifest_sha256': manifest['manifest_sha256'],
            'dataset_role': 'development_regression', 'reviewer_alias': 'A', 'independent_reviewers': 1,
            'planned_questions': manifest['planned_cases'], 'question_state_counts': manifest['state_counts'],
            'run_summary': deepcopy(manifest['run_summary']),
            'selected_pairs': len(expected), 'review_status_counts': dict(status_counts),
            'scored_pairs': len(scored), 'excluded_pairs': len(expected) - len(scored),
            'human_a_vs_raw_nli': metrics,
            'by_category': {key: agreement(values) for key, values in sorted(by_category.items())},
            'confidence_diagnostics': {'uncalibrated': True, 'bins': bins, 'threshold_tuning_performed': False,
                                       'note': 'Descriptive bins only. Small selected samples do not establish calibration.'},
            'factual_accuracy': None, 'human_b_agreement': None,
            'incomplete': len(scored) != len(expected) or len(expected) != manifest['planned_cases'],
            'offline_step_paid_api_calls': 0, 'note': RELATION_NOTE,
            'api_usage_note': 'Zero applies only to this offline preparation/scoring step, not the source live executions.'}


def write_new_json(path, data):
    """Exclusive output: never overwrite a previous experiment or human review."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')

