"""Review a saved final answer, never regenerate or change its evidence."""
import hashlib
from copy import deepcopy
from app.services.verdict_provenance import apply_human_decisions


def answer_version(answer):
    return hashlib.sha256(answer.encode('utf-8')).hexdigest()


def review_version(state, decisions, expected_version=None):
    if state.get('status') != 'needs_review':
        raise ValueError('이미 완료되었거나 검수 대기 중이 아닌 답변입니다.')
    if expected_version and expected_version != answer_version(state['answer']):
        raise ValueError('답변 버전이 변경되었습니다. 최신 기록을 다시 열어 주세요.')
    expected = {str(v['id']) for v in state.get('verdicts', [])}
    submitted = [d['claim_id'] for d in decisions]
    if any(d['label'] not in {'supported','refuted','neutral'} for d in decisions):
        raise ValueError('지원하지 않는 검수 판정입니다.')
    if not expected or len(submitted) != len(set(submitted)) or set(submitted) != expected:
        raise ValueError('현재 답변의 모든 주장에 대해 중복 없이 판정해 주세요.')
    result = deepcopy(state)
    result['verdicts'] = apply_human_decisions(state, decisions)
    result['status'] = 'completed'
    result['stop_reason'] = '저장된 답변 버전에 사람 검수를 반영했습니다. 모델 확률과 사실 정확도는 별개입니다.'
    result['revision_history'] = [*result.get('revision_history', []), {
        'phase':'human_review', 'iteration':result.get('iteration',0), 'answer':result['answer'],
        'answer_version':answer_version(result['answer']), 'verdicts':deepcopy(result['verdicts']),
        'reviewed_claim_ids':submitted, 'review_decisions':deepcopy(decisions),
        'answer_coverage':result.get('answer_coverage', {}),
        'decision':{'action':'human_review_completed','reasons':['현재 저장된 최종 답변만 검수했습니다. 과거 자동 판정과 원문은 보존됩니다.']}}]
    return result
