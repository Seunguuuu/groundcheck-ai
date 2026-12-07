"""Prepare separate blind reviewer files from existing live logs. No API calls."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.study_metrics import PATTERNS


def sha(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def prepare(input_dir, output_dir):
    output = Path(output_dir)
    if output.exists():
        raise ValueError('Refusing to overwrite a review session')
    logs = []
    for file in sorted(Path(input_dir).glob('*.json')):
        row = json.loads(file.read_text(encoding='utf-8'))
        if isinstance(row, dict) and row.get('id') and row.get('httpStatus') == 200 and isinstance(row.get('result'), dict):
            logs.append(row)
    if not logs:
        raise ValueError('No successful live records')
    cases, predictions, answers, seen = [], {}, [], set()
    for log in logs:
        result = log['result']
        for step in result.get('revision_history', []):
            for verdict in step.get('verdicts', []):
                evidence = verdict.get('evidence') or {}
                pair = (evidence.get('text'), verdict.get('claim'))
                if not all(isinstance(v, str) and v.strip() for v in pair) or pair in seen:
                    continue
                # The displayed verdict may be policy-forced neutral. Compare
                # humans to the raw model output for this exact evidence ID.
                matching = [r.get('raw_prediction', {}) for r in verdict.get('relation_checks', [])
                            if r.get('evidence_id') == evidence.get('id')]
                prediction = matching[0] if len(matching) == 1 else {}
                raw = prediction.get('probabilities')
                if not isinstance(raw, dict) or not all(k in raw for k in ('supported', 'refuted', 'neutral')):
                    continue
                seen.add(pair)
                ident = 'PAIR-' + sha(pair)[:12]
                cases.append({'id': ident, 'family': log['id'], 'category': log.get('family', 'unclassified'),
                              'premise': pair[0], 'hypothesis': pair[1]})
                predictions[ident] = {'label': max(raw, key=raw.get), 'probabilities': raw,
                    'policy_label': verdict.get('label'), 'raw_prediction': prediction,
                    'source_url': evidence.get('source_url'),
                    'source': evidence.get('source'), 'run_id': log['id'], 'iteration': step.get('iteration')}
        initial, final = result.get('initial_answer') or result.get('answer', ''), result.get('answer', '')
        options = [('initial', initial), ('final', final)]
        random.Random(sha(log['id'])).shuffle(options)
        answers.append({'id': log['id'], 'question': log['question'],
            'responses': [{'slot': f'S{i+1}', 'text': text} for i, (_, text) in enumerate(options)],
            'reference_urls': [log.get('reference') or log.get('reference_url') or ''],
            'slot_mapping_private': {f'S{i+1}': stage for i, (stage, _) in enumerate(options)},
            'completion_kind_private': result.get('completion_kind')})
    output.mkdir(parents=True)
    private = {'scope': 'Existing v14 diagnostic regression, not a new holdout or baseline experiment',
               'cases': cases, 'predictions': predictions, 'answers': answers,
               'source_files': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(input_dir).glob('*.json')}}
    dataset_hash = sha(cases)
    private['dataset_sha256'] = dataset_hash
    (output / 'private').mkdir()
    (output / 'private' / 'manifest.json').write_text(json.dumps(private, ensure_ascii=False, indent=2), encoding='utf-8')
    for reviewer in ('A', 'B'):
        directory = output / f'reviewer-{reviewer}'
        directory.mkdir()
        shuffled = list(cases)
        random.Random('blind-' + reviewer).shuffle(shuffled)
        review = {'version': 'feedback-study-v1', 'dataset_sha256': dataset_hash,
                  'reviewer_id': '', 'independent_review_declared': False,
                  'instruction': 'Judge only the relation of the given premise and hypothesis. Do not consult the model, the other reviewer, or factual gold labels.',
                  'cases': [{**c, 'label': '', 'note': ''} for c in shuffled]}
        (directory / 'relations.json').write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding='utf-8')
        markdown = f'# 검수자 {reviewer}: 근거–주장 관계 검수\n\n'
        markdown += '다른 검수자 및 모델의 답을 보지 않고 독립 판정하세요. 전제에 없는 정보는 상식으로 보충하지 않습니다. 지지 / 모순 / 중립 중 하나와 이유를 적으세요.\n\n'
        markdown += '\n\n'.join(f'## {i+1}. {c["id"]}\n\n전제: {c["premise"]}\n\n주장: {c["hypothesis"]}\n\n판정: 미검수\n\n이유: ' for i,c in enumerate(shuffled))
        (directory / '관계검수용.md').write_text(markdown, encoding='utf-8')
        factual = {'version': 'feedback-study-v1', 'dataset_sha256': dataset_hash, 'reviewer_id': '',
                   'independent_review_declared': False, 'allowed_patterns': list(PATTERNS),
                   'instruction': 'Check each response against original authoritative sources. Fill both hidden-stage response slots. Source URLs are research starting points, not verified ground truth.',
                   'cases': [{k: v for k, v in a.items() if not k.endswith('_private')} |
                       {'judgments': {s['slot']: {'outcome': '', 'patterns': [], 'note': '', 'checked_source_urls': []}
                                      for s in a['responses']}} for a in answers]}
        (directory / 'answers.json').write_text(json.dumps(factual, ensure_ascii=False, indent=2), encoding='utf-8')
    pending = {'scope': private['scope'], 'source_runs': len(logs), 'unique_relation_pairs': len(cases),
               'human_judgments': 0, 'human_nli_agreement': None, 'reviewer_agreement': None,
               'hallucination_reduction': None, 'status': 'awaiting_independent_human_review',
               'warning': 'Existing diagnostic pairs, not new independent holdout questions.'}
    (output / 'pending-summary.json').write_text(json.dumps(pending, ensure_ascii=False, indent=2), encoding='utf-8')
    return {'runs': len(logs), 'unique_relation_pairs': len(cases), 'family_count': len({c['family'] for c in cases}),
            'dataset_sha256': dataset_hash, 'human_judgments': 0}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(args.input, args.output), ensure_ascii=False))
