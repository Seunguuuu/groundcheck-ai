"""Replay static quote eligibility only. No LLM, search, NLI or database calls."""
import json
from pathlib import Path
import sys
import argparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.schemas import ExternalEvidence
from app.services.answer_extraction import choose_quote


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output-name', default='quote-eligibility-v18-20261015.json')
    args = parser.parse_args()
    if Path(args.output_name).name != args.output_name:
        parser.error('output-name must be a filename')
    root = Path(__file__).resolve().parents[2]
    source = root / 'test-results/offline-log-nli-v17.2-20261015-r2/quote_replay.json'
    rows = json.loads(source.read_text(encoding='utf-8'))
    output = []
    for row in rows:
        item = ExternalEvidence(title='저장 인용', url='https://example.org', text=row['answer'], score=.5)
        checks = [choose_quote([item], {'subject':c['subject'], 'plan_kind':c['kind']},
                               question=row['question']) is not None
                  for c in row['checks']]
        output.append({'id':row['id'], 'before':row['eligible'],
                       'after':bool(checks) and all(checks), 'checks':checks})
    result = {'external_api_calls':0, 'scope':'Static eligibility, not truth accuracy or new completion rate',
              'total':len(output), 'before_eligible':sum(r['before'] for r in output),
              'after_eligible':sum(r['after'] for r in output), 'rows':output}
    target = root / 'test-results' / args.output_name
    with target.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
