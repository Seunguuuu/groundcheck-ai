"""Offline gate diagnostic on preserved text; not a fresh model/accuracy test.

No model, search, repository, or environment credentials are imported. Historical
human judgments and status values are never changed or used as factual gold.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.answer_delivery import draft_delivery_audit
from app.services.common_knowledge import eligible_question
from app.version import PIPELINE_VERSION


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def text_hash(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def inspect_text(ident, question, text, origin):
    if not all(isinstance(value, str) and value.strip() for value in (ident, question, text)):
        raise ValueError('Case identity, question and original text are required')
    return {'id': ident, 'origin': origin, 'question': question,
            'text_sha256': text_hash(text), 'characters': len(text),
            'question_delivery_eligible': eligible_question(question),
            'new_gate': draft_delivery_audit(question, text),
            'interpretation': 'Would pass/hold the fresh-advisory display gate only; no truth label assigned.'}


def replay(comparison_path, live_dir=None):
    source = Path(comparison_path)
    data = read_json(source)
    if not isinstance(data, dict) or not isinstance(data.get('cases'), list):
        raise ValueError('Expected preserved comparison cases')
    sources = {str(source): hashlib.sha256(source.read_bytes()).hexdigest()}
    historical, live_drafts, main_controls = [], [], []
    for row in data['cases']:
        draft = row.get('currentDraft') if isinstance(row, dict) else None
        if isinstance(draft, dict) and isinstance(draft.get('text'), str) and draft['text'].strip():
            historical.append(inspect_text(row.get('id'), row.get('question'), draft['text'],
                                           'preserved_mixed_version_draft'))
    if live_dir is not None:
        directory = Path(live_dir)
        if not directory.is_dir():
            raise ValueError('Live result directory not found')
        for file in sorted(directory.glob('*.json')):
            record = read_json(file)
            if not isinstance(record, dict) or 'id' not in record:
                continue
            result = record.get('result')
            if not isinstance(result, dict) or record.get('httpStatus') != 200:
                continue
            sources[str(file)] = hashlib.sha256(file.read_bytes()).hexdigest()
            question = record.get('question')
            if result.get('question') != question:
                raise ValueError('Saved question identity mismatch')
            draft = result.get('answer_coverage', {}).get('reference_explanation')
            if isinstance(draft, dict) and draft.get('status') == 'unverified' and draft.get('text'):
                live_drafts.append(inspect_text(record['id'], question, draft['text'], 'preserved_live_draft'))
            elif result.get('verdicts') and result.get('answer'):
                main_controls.append(inspect_text(record['id'], question, result['answer'],
                                                  'grounded_answer_shape_control_not_advisory'))
    def counts(rows):
        return {'texts': len(rows), 'gate_pass': sum(row['new_gate']['eligible'] for row in rows),
                'gate_hold': sum(not row['new_gate']['eligible'] for row in rows)}
    return {'pipeline_version': PIPELINE_VERSION,
            'kind': 'OFFLINE_TEXT_GATE_DIAGNOSTIC_NOT_MODEL_PERFORMANCE',
            'tool_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            'gate_module_sha256': hashlib.sha256((Path(__file__).resolve().parents[1] /
                                                 'app/services/answer_delivery.py').read_bytes()).hexdigest(),
            'source_sha256': sources, 'historical': historical,
            'preserved_live_drafts': live_drafts, 'grounded_answer_shape_controls': main_controls,
            'counts': {'historical': counts(historical), 'preserved_live_drafts': counts(live_drafts),
                       'grounded_answer_shape_controls': counts(main_controls)},
            'provider_calls': 0, 'fresh_generation_performed': False,
            'original_records_changed': False, 'human_labels_used': False,
            'factual_accuracy': None, 'human_nli_agreement': None,
            'note': 'Historical text is inspected as a hypothetical fresh draft. Existing saved valid drafts are '
                    'still reused unchanged by production. More gate holds can mean less text availability, '
                    'not higher factual accuracy. Actual model effects require a separately approved live test.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--comparison', required=True)
    parser.add_argument('--live-results-dir')
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    report = replay(args.comparison, args.live_results_dir)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
    print(json.dumps({'counts': report['counts'], 'provider_calls': 0,
                      'factual_accuracy': None}, ensure_ascii=False))


if __name__ == '__main__':
    main()
