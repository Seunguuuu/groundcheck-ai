"""Merge independent reviews without copying disagreement labels. Offline only."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.study_metrics import LABELS, OUTCOMES, answer_report, relation_report
from scripts.prepare_feedback_study import sha


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def checked_review(data, manifest, mode):
    if data.get('dataset_sha256') != manifest['dataset_sha256']:
        raise ValueError('Review dataset fingerprint mismatch')
    if data.get('independent_review_declared') is not True or not str(data.get('reviewer_id', '')).strip():
        raise ValueError('Reviewer identity and independent review declaration required')
    key = 'cases' if mode == 'relations' else 'answers'
    expected = {r['id']: r for r in manifest[key]}
    rows = data.get('cases', [])
    if len(rows) != len(expected) or {r['id'] for r in rows} != set(expected):
        raise ValueError('Reviewer cases missing, duplicated or unknown')
    for r in rows:
        original = expected[r['id']]
        fields = ('premise', 'hypothesis', 'category', 'family') if mode == 'relations' else ('question', 'responses', 'reference_urls')
        if any(r.get(k) != original.get(k) for k in fields):
            raise ValueError('Review input text changed')
        if mode == 'relations' and r.get('label') not in (*LABELS, '', None):
            raise ValueError('Invalid relation label')
        if mode == 'answers':
            judgments = r.get('judgments', {})
            if set(judgments) != {'S1', 'S2'}:
                raise ValueError('Missing response slots')
            for j in judgments.values():
                if j.get('outcome') not in (*OUTCOMES, '', None):
                    raise ValueError('Invalid factual judgment')
                if j.get('outcome') in ('correct', 'incorrect') and not j.get('checked_source_urls'):
                    raise ValueError('Factual judgment needs checked source URLs')
    return {r['id']: r for r in rows}


def analyze(manifest, a, b, answers_a=None, answers_b=None):
    if sha(manifest['cases']) != manifest['dataset_sha256']:
        raise ValueError('Private manifest text mismatch')
    aa, bb = checked_review(a, manifest, 'relations'), checked_review(b, manifest, 'relations')
    if a['reviewer_id'].strip().casefold() == b['reviewer_id'].strip().casefold():
        raise ValueError('Distinct declared reviewers required')
    result = {'scope': manifest['scope'], 'identities_authenticated': False,
        'independence': 'Separate files and self-declaration, not authenticated proof',
        'dataset_sha256': manifest['dataset_sha256'],
        'family_count': len({c['family'] for c in manifest['cases']}),
        'relations': relation_report(manifest['cases'],
            {i:r['label'] for i,r in aa.items() if r.get('label') in LABELS},
            {i:r['label'] for i,r in bb.items() if r.get('label') in LABELS},
            {i:r['label'] for i,r in manifest['predictions'].items()})}
    if (answers_a is None) != (answers_b is None):
        raise ValueError('Both factual reviewer files required together')
    if answers_a is not None:
        ar, br = checked_review(answers_a, manifest, 'answers'), checked_review(answers_b, manifest, 'answers')
        if (answers_a['reviewer_id'].strip().casefold() != a['reviewer_id'].strip().casefold()
                or answers_b['reviewer_id'].strip().casefold() != b['reviewer_id'].strip().casefold()):
            raise ValueError('Reviewer slot identity mismatch')
        scored, disagreements = [], []
        for original in manifest['answers']:
            ident = original['id']
            row = {'id': ident, 'completion_kind': original.get('completion_kind_private')}
            patterns = set()
            for slot, stage in original['slot_mapping_private'].items():
                aj, bj = ar[ident]['judgments'][slot], br[ident]['judgments'][slot]
                if aj.get('outcome') in OUTCOMES and aj.get('outcome') == bj.get('outcome'):
                    row[stage + '_outcome'] = aj['outcome']
                    patterns.update(aj.get('patterns', [])); patterns.update(bj.get('patterns', []))
                elif aj.get('outcome') in OUTCOMES and bj.get('outcome') in OUTCOMES:
                    disagreements.append({'id': ident, 'slot': slot, 'a': aj['outcome'], 'b': bj['outcome']})
            row['patterns'] = sorted(patterns)
            scored.append(row)
        result['answers'] = answer_report(scored)
        result['factual_disagreements'] = disagreements
        result['pattern_policy'] = 'Union of reviewer tags on agreed outcomes, multi-label counts, no causal attribution'
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', required=True)
    parser.add_argument('--a', required=True); parser.add_argument('--b', required=True)
    parser.add_argument('--answers-a'); parser.add_argument('--answers-b')
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    report = analyze(read(args.manifest), read(args.a), read(args.b),
        read(args.answers_a) if args.answers_a else None, read(args.answers_b) if args.answers_b else None)
    with Path(args.output).open('x', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print('Saved report; incomplete review remains explicitly unmeasured.')
