"""Prepare frozen development regression and honest, offline A–NLI review files."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.final_evaluation import (build_plan, prepare_review, score_review,
                                           validate_plan, write_new_json)
from app.version import PIPELINE_VERSION


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='command', required=True)
    plan = subs.add_parser('plan', help='Freeze existing questions; does not execute API requests')
    plan.add_argument('--source', required=True)
    plan.add_argument('--source-key', choices=['plan'], help='Use source["plan"] for the original nested source plan')
    plan.add_argument('--output-dir', required=True)
    plan.add_argument('--workspace', default=str(Path(__file__).resolve().parents[2]))
    prepare = subs.add_parser('prepare', help='Extract genuine final raw-NLI input pairs')
    prepare.add_argument('--plan', required=True)
    prepare.add_argument('--results-dir', required=True)
    prepare.add_argument('--output-dir', required=True)
    prepare.add_argument('--workspace', default=str(Path(__file__).resolve().parents[2]))
    prepare.add_argument('--seed', default='groundcheck-final-v35')
    score = subs.add_parser('score', help='Compare explicit completed A judgments with raw NLI')
    score.add_argument('--manifest', required=True)
    score.add_argument('--review', required=True)
    score.add_argument('--output', required=True)
    args = parser.parse_args(argv)
    if args.command == 'plan':
        original = read_json(args.source)
        if args.source_key:
            if not isinstance(original, dict) or not isinstance(original.get(args.source_key), dict):
                raise ValueError('Source does not contain the requested plan object')
            original = original[args.source_key]
        result = build_plan(original, args.workspace, PIPELINE_VERSION)
        out = Path(args.output_dir)
        out.mkdir(parents=True, exist_ok=False)
        write_new_json(out / 'frozen-plan.json', result)
        print(json.dumps({'planned_cases': result['planned_cases'], 'pipeline_version': PIPELINE_VERSION,
                          'code_sha256': result['code_sha256'], 'plan_sha256': result['plan_sha256'],
                          'state': 'not_run', 'offline_step_paid_api_calls': 0}, ensure_ascii=False))
    elif args.command == 'prepare':
        frozen = validate_plan(read_json(args.plan), args.workspace)
        source = Path(args.results_dir)
        if not source.is_dir():
            raise ValueError('Results directory not found')
        records = []
        planned_ids = {c['id'] for c in frozen['cases']}
        for file in sorted(source.glob('*.json')):
            data = read_json(file)
            if isinstance(data, dict) and 'id' in data:
                if file.stem != data['id']:
                    raise ValueError('Result filename/case ID mismatch: ' + file.name)
                records.append(data)
            elif file.stem in planned_ids:
                raise ValueError('Planned result file has no case identity: ' + file.name)
        private, blind = prepare_review(frozen, records, args.workspace, args.seed)
        out = Path(args.output_dir)
        out.mkdir(parents=True, exist_ok=False)
        write_new_json(out / 'private-manifest.json', private)
        write_new_json(out / 'reviewer-A-blind.json', blind)
        print(json.dumps({'planned_cases': private['planned_cases'], 'state_counts': private['state_counts'],
                          'selected_pairs': len(private['pairs']), 'offline_step_paid_api_calls': 0}, ensure_ascii=False))
    else:
        report = score_review(read_json(args.manifest), read_json(args.review))
        write_new_json(args.output, report)
        print(json.dumps({'scored_pairs': report['scored_pairs'], 'selected_pairs': report['selected_pairs'],
                          'agreement': report['human_a_vs_raw_nli']['agreement'],
                          'incomplete': report['incomplete'], 'offline_step_paid_api_calls': 0}, ensure_ascii=False))


if __name__ == '__main__':
    main()
