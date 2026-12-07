"""Replay saved evidence gates; optionally run fresh local NLI (no provider calls)."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from app.config import settings
from app.services.completion_policy import direct_claim_reason, evidence_quality_reason
from app.services.relation_audit import apply_relation_policy, audit_relations
from app.services.verification_policy import apply_classification_policy, comparison_guard


def read(path):
    return json.loads(path.read_bytes())


def raw_for(verdict, evidence):
    matching = [c for c in verdict.get('relation_checks', [])
                if c.get('evidence_id') == evidence['id'] and c.get('raw_prediction')]
    exact = [c for c in matching if (c.get('input_snapshot') or {}).get('premise') == evidence['text']
             and (c.get('input_snapshot') or {}).get('hypothesis') == verdict['claim']]
    if exact:
        matching = exact
    if len(matching) == 1:
        return matching[0]['raw_prediction']
    return None


def replay_case(verdict, model=None):
    claim, evidence = verdict['claim'], verdict['evidence']
    text = evidence['text']
    blockers = {}
    if evidence['score'] < settings.evidence_min_score:
        blockers['retrieval_score'] = '저장 근거 점수가 기준 미달'
    if reason := comparison_guard(claim, text):
        blockers['comparison_guard'] = reason
    if url := evidence.get('source_url'):
        if reason := direct_claim_reason(claim, text):
            blockers['direct_claim'] = reason
        if reason := evidence_quality_reason(text, url):
            blockers['source_quality'] = reason

    if blockers:
        return {'status': 'held_evidence_gate', 'blockers': blockers, 'prediction': None}
    raw = model.predict(text, claim) if model else raw_for(verdict, evidence)
    if not raw:
        return {'status': 'indeterminate_raw_alignment', 'blockers': {}, 'prediction': None}
    adjusted, relation_hold = apply_relation_policy(raw, audit_relations(claim, text))
    adjusted, classification_hold = apply_classification_policy(claim, text, adjusted)
    held = relation_hold or classification_hold or bool(raw.get('requires_review'))
    status = 'held_relation_policy' if held else f"retained_pair_{adjusted['label']}"
    return {'status': status, 'blockers': {}, 'prediction': raw, 'adjusted_prediction': adjusted}


def run(root, model=None):
    manifest = read(root / 'outputs/history-review-20261109/historical-results.json')
    cases = []
    for entry in manifest['records']:
        data = (root / entry['file']).read_bytes()
        if hashlib.sha256(data).hexdigest() != entry['sha256']:
            raise ValueError(f"Source integrity check failed: {entry['file']}")
        wrapper = json.loads(data)
        result = wrapper.get('result', wrapper)
        initial = result.get('initial_answer')
        steps = result.get('revision_history') or []
        if not steps or steps[0].get('iteration') != 0 or not initial or steps[0].get('answer') != initial:
            continue
        for verdict in steps[0].get('verdicts') or []:
            if verdict.get('verification_method') != 'nli' or verdict.get('label') != 'refuted':
                continue
            cases.append({'file': entry['file'], 'sha256': entry['sha256'], 'question': entry['question'],
                          'initial_answer': initial, 'claim': verdict['claim'], 'evidence': verdict['evidence'],
                          'old_saved_label': verdict['label'], **replay_case(verdict, model)})
    if len(cases) != 23 or len({c['question'] for c in cases}) != 19:
        raise ValueError('Frozen cohort does not match the 23 executions / 19 questions audit')
    return {'mode': 'fresh_local_nli_on_eligible_fixed_pairs' if model else 'frozen_raw_prediction_current_pair_policy',
            'production_end_to_end': False, 'provider_calls': 0, 'generated_answers': 0,
            'evidence_min_score': settings.evidence_min_score, 'retrieval_rerun': False,
            'semantic_reselection_rerun': False, 'historical_execution_count': len(manifest['records']),
            'execution_count': len(cases), 'question_count': len({c['question'] for c in cases}),
            'counts': dict(Counter(c['status'] for c in cases)), 'cases': cases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path.cwd())
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--local-model', action='store_true', help='Require installed transformer model; no heuristic fallback')
    args = parser.parse_args()
    if args.output.exists():
        parser.error('refusing to overwrite an existing result')
    model = None
    if args.local_model:
        import os
        os.environ['HF_HUB_OFFLINE'] = '1'
        if settings.nli_mode != 'transformers':
            parser.error('set NLI_MODE=transformers with an already cached model')
        from app.services.nli import NLIService
        model = NLIService()
        model.warmup()
    report = run(args.root, model)
    with args.output.open('x', encoding='utf-8') as out:
        json.dump(report, out, ensure_ascii=False, indent=2)
    print(report['mode'], report['counts'])


if __name__ == '__main__':
    main()
