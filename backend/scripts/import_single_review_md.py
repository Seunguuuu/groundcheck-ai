"""Import actual single-reviewer Markdown judgments, never synthesize reviewer B."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.study_metrics import agreement
from scripts.prepare_feedback_study import sha

LABELS = {'지지': 'supported', '모순': 'refuted', '중립': 'neutral'}


def import_markdown(text, manifest):
    if sha(manifest['cases']) != manifest['dataset_sha256']:
        raise ValueError('Manifest text hash mismatch')
    expected = {c['id']: c for c in manifest['cases']}
    blocks = re.findall(r'^## (\d+)\. (PAIR-[a-f0-9]+)\s*\n(.*?)(?=^## |\Z)', text, re.M | re.S)
    if len(blocks) != len(expected) or {b[1] for b in blocks} != set(expected):
        raise ValueError('Missing, duplicate or unknown pair IDs')
    cases = []
    for number, ident, body in blocks:
        match = re.fullmatch(r'\s*전제:\s*(.*?)\s*주장:\s*(.*?)\s*판정:\s*([^\n]+)\s*\n\s*이유:\s*(.*?)\s*', body, re.S)
        if not match:
            raise ValueError(f'Invalid review fields: {ident}')
        premise, claim, label, reason = match.groups()
        if premise.strip() != expected[ident]['premise'].strip() or claim.strip() != expected[ident]['hypothesis'].strip():
            raise ValueError(f'Review input text changed: {ident}')
        if label.strip() not in LABELS or not reason.strip():
            raise ValueError(f'Explicit human label and reason required: {ident}')
        cases.append({**expected[ident], 'display_number': int(number), 'label': LABELS[label.strip()], 'note': reason.strip()})
    return {'reviewer_id': 'A', 'review_mode': 'single_self_reported',
            'provenance': 'User reports authoring reviewer-A Markdown; identity and independence not authenticated',
            'dataset_sha256': manifest['dataset_sha256'],
            'source_markdown_sha256': hashlib.sha256(text.encode('utf-8')).hexdigest(), 'cases': cases}


def analyze_single(review, manifest):
    comparisons, details = [], []
    for c in review['cases']:
        prediction = manifest['predictions'][c['id']]
        comparisons.append((c['label'], prediction['label']))
        details.append({**c, 'nli_raw_label': prediction['label'], 'policy_label': prediction['policy_label'],
                        'raw_matches_human': c['label'] == prediction['label']})
    missing_classes = [label for label in ('supported','refuted','neutral') if not any(c['label'] == label for c in details)]
    selection_note = ('One score-independent hash-random raw comparison candidate per eligible question'
                      if manifest.get('selection_seed') else
                      'Only selected-evidence pairs were exported; other candidate evidence and conflicting predictions are not covered')
    result = {'scope': manifest['scope'], 'mode': 'single_reviewer_diagnostic',
              'dataset_sha256': review['dataset_sha256'], 'human_reviewed_pairs': len(details),
              'source_question_count': len({c['family'] for c in details}),
              'reviewer_B_status': 'not_performed', 'human_human_agreement': None,
              'consensus_gold_status': 'not_available', 'factual_answer_evaluation': 'not_performed',
              'human_A_vs_raw_NLI': agreement(comparisons),
              'human_classes_missing': missing_classes, 'selection_policy': selection_note,
              'by_category': {}, 'cases': details,
              'limitations': ['Previously exposed diagnostic sample, not independent holdout',
                  selection_note,
                  'Missing reference classes have unmeasured recall; do not claim overall three-class performance from incomplete class coverage',
                  'Related pairs share questions; pair-wise confidence intervals assume independence',
                  'Disagreement indicates relation judgment difference, not proof of factual hallucination or its cause']}
    for category in sorted({c['category'] for c in details}):
        result['by_category'][category] = agreement([(c['label'], c['nli_raw_label']) for c in details if c['category'] == category])
    return result


def markdown_report(result):
    names = {'supported': '지지', 'refuted': '모순', 'neutral': '중립'}
    m = result['human_A_vs_raw_NLI']
    lines = ['# A 단독 검수와 원시 NLI의 비교', '',
        f'- 검수 문장 쌍: {m["n"]}개, 출발 질문: {result["source_question_count"]}개',
        f'- 일치: {m["matches"]}/{m["n"]} ({m["agreement"]*100:.1f}%)',
        '- B 검수: 미실시. 사람 간 일치도: 미측정.',
        '- 사람 판정에 없는 클래스: '+(' / '.join(names[l] for l in result['human_classes_missing']) or '없음')+'. 없는 클래스의 검출 성능은 미측정.',
        '- 실제 답변의 사실 검수·할루시네이션 감소율은 별도 미측정.', '',
        '## 혼동행렬', '', '| A 판정 / 원시 NLI | 지지 | 모순 | 중립 |', '|---|---:|---:|---:|']
    for label in names:
        lines.append('| ' + names[label] + ' | ' + ' | '.join(str(m['confusion_matrix'][label][p]) for p in names) + ' |')
    lines += ['', '## 항목별 비교', '', '| A 파일 번호 | 주장 | A | 원시 NLI | 일치 |', '|---|---|---|---|---|']
    for c in result['cases']:
        lines.append(f'| {c["display_number"]} | {c["hypothesis"].replace("|", "/")} | {names[c["label"]]} | {names[c["nli_raw_label"]]} | {"일치" if c["raw_matches_human"] else "불일치"} |')
    lines += ['', '## 해석 주의', '', '원시 NLI와 시스템의 최종 판정은 다를 수 있다. 근거 충돌·안전 정책이 중립으로 보류한 결과를 원시 모델 출력과 섞지 않았다.',
        '추출 방식: '+result['selection_policy']+'. 전체 비교 이력을 모두 평가한 결과가 아니다. 일부 답변의 검수 상태가 남는 이유도 이 표본만으로 해소되지 않는다.',
        '같은 질문에서 여러 쌍을 추출했고 수정 과정에 노출된 기존 표본이다. 이번 일치율을 서비스 전체 정확도나 할루시네이션 감소율로 발표하지 않는다.',
        'A의 원래 판정과 이유를 그대로 보존했으며, B의 판정을 복제하지 않았다. 미일치 문장을 원문과 함께 검토하고 모순·중립이 포함된 새 평가셋을 추가해야 한다.']
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', required=True)
    parser.add_argument('--markdown', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    manifest = json.loads(Path(args.manifest).read_text(encoding='utf-8'))
    review = import_markdown(Path(args.markdown).read_text(encoding='utf-8'), manifest)
    report = analyze_single(review, manifest)
    output = Path(args.output)
    output.mkdir()  # Preserve previous review/results; refuse overwriting.
    for name, data in [('reviewer-A-imported.json', review), ('analysis.json', report)]:
        (output / name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    (output / 'A단독검수_분석결과.md').write_text(markdown_report(report), encoding='utf-8')
    print(json.dumps({'reviewed':report['human_reviewed_pairs'], 'matches':report['human_A_vs_raw_NLI']['matches'],
        'agreement':report['human_A_vs_raw_NLI']['agreement'], 'B':'not_performed'}, ensure_ascii=False))
