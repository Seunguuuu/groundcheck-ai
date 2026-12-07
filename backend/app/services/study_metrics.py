"""Offline human agreement metrics. Missing judgments never become negatives."""
from collections import Counter
from math import sqrt

LABELS = ('supported', 'refuted', 'neutral')
OUTCOMES = ('correct', 'incorrect', 'abstained')
PATTERNS = ('entity_extraction', 'event_year', 'number_unit', 'negation_scope',
            'classification', 'source_error', 'evidence_scope', 'missing_evidence',
            'cross_language', 'nli_misclassification', 'over_abstention', 'other')


def ratio(n, d):
    return n / d if d else None


def wilson(successes, total):
    if not total:
        return None
    p, z = successes / total, 1.959963984540054
    denominator = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denominator
    half = z * sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return {'low': max(0., center - half), 'high': min(1., center + half)}


def agreement(pairs):
    matrix = {a: {b: 0 for b in LABELS} for a in LABELS}
    for a, b in pairs:
        if a not in LABELS or b not in LABELS:
            raise ValueError('Invalid relation label')
        matrix[a][b] += 1
    n = len(pairs)
    same = sum(matrix[l][l] for l in LABELS)
    observed = ratio(same, n)
    expected = sum(sum(matrix[l].values()) * sum(matrix[a][l] for a in LABELS)
                   for l in LABELS) / (n * n) if n else None
    kappa = (observed - expected) / (1 - expected) if expected is not None and expected < 1 else None
    classes = {}
    for l in LABELS:
        tp = matrix[l][l]
        fp = sum(matrix[a][l] for a in LABELS if a != l)
        fn = sum(matrix[l][b] for b in LABELS if b != l)
        classes[l] = {'support': sum(matrix[l].values()), 'precision': ratio(tp, tp + fp),
                      'recall': ratio(tp, tp + fn), 'f1': ratio(2 * tp, 2 * tp + fp + fn)}
    f1s = [c['f1'] for c in classes.values()]
    return {'n': n, 'matches': same, 'agreement': observed, 'agreement_ci95': wilson(same, n),
            'cohen_kappa': kappa, 'confusion_matrix': matrix, 'per_class': classes,
            'macro_f1': sum(f1s) / 3 if all(f is not None for f in f1s) else None,
            'matrix_axes': 'rows=reference, columns=comparison'}


def relation_report(cases, reviewer_a, reviewer_b, predictions, adjudication=None):
    """Independent original judgments preserved; disagreement needs adjudication."""
    ids = [c['id'] for c in cases]
    if len(set(ids)) != len(ids):
        raise ValueError('Duplicate case ID')
    for mapping in (reviewer_a, reviewer_b, predictions, adjudication or {}):
        if set(mapping) - set(ids):
            raise ValueError('Unknown case ID')
        if any(v not in LABELS for v in mapping.values()):
            raise ValueError('Invalid relation label')
    both = [i for i in ids if i in reviewer_a and i in reviewer_b]
    disagreements = [i for i in both if reviewer_a[i] != reviewer_b[i]]
    gold = {i: reviewer_a[i] for i in both if reviewer_a[i] == reviewer_b[i]}
    for i, label in (adjudication or {}).items():
        if i not in disagreements:
            raise ValueError('Adjudication must resolve an independently reviewed disagreement')
        gold[i] = label
    scored = [i for i in ids if i in gold and i in predictions]
    raw_a = [(reviewer_a[i], predictions[i]) for i in ids if i in reviewer_a and i in predictions]
    raw_b = [(reviewer_b[i], predictions[i]) for i in ids if i in reviewer_b and i in predictions]
    result = {'planned_pairs': len(ids), 'independent_dual_reviewed': len(both),
              'unresolved_disagreements': [i for i in disagreements if i not in (adjudication or {})],
              'reviewer_agreement': agreement([(reviewer_a[i], reviewer_b[i]) for i in both]),
              'human_a_vs_nli': agreement(raw_a), 'human_b_vs_nli': agreement(raw_b),
              'consensus_vs_nli': agreement([(gold[i], predictions[i]) for i in scored]),
              'coverage': ratio(len(scored), len(ids)), 'by_category': {},
              'incomplete': len(scored) != len(ids),
              'note': 'Agreement measures sentence relations, not factual truth. CI assumes independent pairs; repeated families require clustered interpretation.'}
    for category in sorted({c['category'] for c in cases}):
        selected = [c['id'] for c in cases if c['category'] == category and c['id'] in scored]
        result['by_category'][category] = agreement([(gold[i], predictions[i]) for i in selected])
    return result


def answer_report(rows):
    """Human factual judgments for initial/final responses, separate from NLI."""
    for r in rows:
        for field in ('initial_outcome', 'final_outcome'):
            if r.get(field) not in (*OUTCOMES, None, ''):
                raise ValueError('Unknown factual outcome')
        if set(r.get('patterns', [])) - set(PATTERNS):
            raise ValueError('Unknown error pattern')
    paired = [r for r in rows if r.get('initial_outcome') in OUTCOMES and r.get('final_outcome') in OUTCOMES]
    automatic = [r for r in paired if r.get('completion_kind') == 'automatic_verified']
    initial_errors = sum(r['initial_outcome'] == 'incorrect' for r in paired)
    final_errors = sum(r['final_outcome'] == 'incorrect' for r in paired)
    fixed = sum(r['initial_outcome'] == 'incorrect' and r['final_outcome'] == 'correct' for r in paired)
    damaged = sum(r['initial_outcome'] == 'correct' and r['final_outcome'] == 'incorrect' for r in paired)
    unsafe = sum(r['final_outcome'] != 'correct' for r in automatic)
    pattern_rows = [r for r in paired if 'incorrect' in (r['initial_outcome'], r['final_outcome'])]
    counts = Counter(p for r in pattern_rows for p in set(r.get('patterns', [])))
    return {'planned': len(rows), 'paired_judged': len(paired), 'initial_errors': initial_errors,
            'final_errors': final_errors, 'initial_error_rate': ratio(initial_errors, len(paired)),
            'final_error_rate': ratio(final_errors, len(paired)),
            'initial_error_ci95': wilson(initial_errors, len(paired)),
            'final_error_ci95': wilson(final_errors, len(paired)),
            'observed_error_rate_change': ratio(initial_errors - final_errors, len(paired)),
            'incorrect_to_correct': fixed, 'correct_to_incorrect': damaged,
            'final_abstained': sum(r['final_outcome'] == 'abstained' for r in paired),
            'explicit_auto_judged': len(automatic), 'unsafe_auto': unsafe,
            'unsafe_auto_rate': ratio(unsafe, len(automatic)),
            'unsafe_auto_ci95': wilson(unsafe, len(automatic)),
            'error_pattern_counts': dict(counts),
            'error_cases_without_pattern': sum(not r.get('patterns') for r in pattern_rows),
            'incomplete': len(paired) != len(rows),
            'note': 'Human-reviewed completions and unknown legacy completion kinds are excluded from automatic-completion metrics. Patterns may overlap; observed paired change is not a causal effect.'}
