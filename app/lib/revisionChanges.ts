/** Display-only comparisons of stored verification snapshots. */
import type { RevisionStep } from '../components/RevisionTimeline';
import { provenanceFromBackend } from './automaticVerdictAdapter';
import { getAutomaticVerdict } from './verdictPresentation';

type Verdict = RevisionStep['verdicts'][number];
type Evidence = NonNullable<Verdict['evidence']>;

export const actionNames: Record<string, string> = {
  research: '부족한 속성의 근거 추가 검색', repair: '원문 보완 후 전체 주장 재검증', refine: '근거에 맞춰 답변 수정',
  human_review: '사람 검수 필요', human_review_completed: '사람 판정 반영 · 원래 모델 판정 보존',
  complete: '자동 처리 종료 · 최종 상태 확인', no_claims: '검증할 사실 주장 없음',
};
export const actionName = (action?: string) => action ? actionNames[action] ?? '처리 유형 미확인' : '처리 기록 없음';
export const roundName = (iteration: number) => iteration === 0 ? '최초 검증' : `${iteration}차 재검증`;
export const verdictNames = { supported: '지지', refuted: '모순', neutral: '중립' };

function original(v: Verdict) {
  return getAutomaticVerdict({
    label: v.label as keyof typeof verdictNames, confidence: v.confidence ?? NaN, explanation: v.explanation,
    humanReviewed: v.human_reviewed, verificationMethod: v.verification_method, ...provenanceFromBackend(v),
  });
}

export function stageCounts(step: RevisionStep) {
  const counts = { supported: 0, refuted: 0, neutral: 0, unknown: 0 };
  for (const v of step.verdicts ?? []) {
    const label = original(v)?.label;
    counts[label ?? 'unknown']++;
  }
  return counts;
}

function sentenceSpans(text: string) {
  return text.trim().split(/(?<=[.!?。！？])\s+|\r?\n+/u).map(s => s.trim()).filter(Boolean);
}

/** Compare repeated occurrences, not just distinct strings. Never guess replacements. */
function onlyIn<T>(left: T[], right: T[], key: (value: T) => string) {
  const counts = new Map<string, number>();
  for (const value of right) { const k = key(value); counts.set(k, (counts.get(k) ?? 0) + 1); }
  return left.filter(value => {
    const k = key(value), n = counts.get(k) ?? 0;
    if (n) counts.set(k, n - 1);
    return !n;
  });
}

const evidenceKey = (value?: Evidence | null) => value?.text?.trim()
  ? JSON.stringify([value.source_url?.trim() || value.source?.trim() || '', value.text.trim()]) : null;

function sources(step: RevisionStep) {
  const found = new Map<string, Evidence>();
  for (const verdict of step.verdicts ?? []) {
    const key = evidenceKey(verdict.evidence);
    if (key && verdict.evidence) found.set(key, verdict.evidence);
  }
  return [...found.values()];
}

function directAnswer(step: RevisionStep) {
  const audit = step.answer_coverage?.polarity_audit;
  if (!audit || audit.status === 'not_applicable') return null;
  if (audit.status === 'confirmed_relation' && audit.verified_direct_answer === 'yes') return '예 방향 확인';
  if (audit.status === 'confirmed_relation' && audit.verified_direct_answer === 'no') return '아니요 방향 확인';
  return audit.requires_review || audit.status === 'unconfirmed' ? '미확정' : null;
}

export function automaticSteps(steps: RevisionStep[]) {
  return steps.filter(step => step && step.phase !== 'human_review' && step.decision?.action !== 'human_review_completed'
    && Number.isInteger(step.iteration) && step.iteration >= 0);
}

export function revisionTextChange(previous: RevisionStep, current: RevisionStep) {
  const before = previous.answer, after = current.answer;
  if (typeof before !== 'string' || typeof after !== 'string' || !before.trim() || !after.trim()) return 'unrecorded';
  if (before === after) return 'same';
  const oldSentences = sentenceSpans(before), newSentences = sentenceSpans(after);
  if (onlyIn(oldSentences, newSentences, s => s).length || onlyIn(newSentences, oldSentences, s => s).length) return 'edited';
  return JSON.stringify(oldSentences) === JSON.stringify(newSentences) ? 'spacing' : 'reordered';
}

export function revisionTextLabel(previous: RevisionStep | undefined, current: RevisionStep, initial?: string) {
  if (!previous || current.iteration !== previous.iteration + 1) return null;
  const change = revisionTextChange(previous, current);
  if ((change === 'edited' || change === 'reordered') && initial?.trim() && current.answer.trim() === initial.trim()) {
    return '첫 답변 문구로 돌아감';
  }
  return ({same:'답변 그대로 · 재검증',edited:'답변 문장 변경',spacing:'답변 공백·줄바꿈 변경',
    reordered:'답변 문장 순서 변경',unrecorded:'답변 비교 기록 부족'})[change];
}

export function compareRevision(previous: RevisionStep, current: RevisionStep) {
  if (current.iteration !== previous.iteration + 1) return null;
  const before = previous.answer, after = current.answer;
  const hasAnswers = typeof before === 'string' && typeof after === 'string' && !!before.trim() && !!after.trim();
  const oldSentences = hasAnswers ? sentenceSpans(before) : [];
  const newSentences = hasAnswers ? sentenceSpans(after) : [];
  const removed = onlyIn(oldSentences, newSentences, s => s);
  const added = onlyIn(newSentences, oldSentences, s => s);
  const textChange = revisionTextChange(previous, current);

  const oldSources = sources(previous), newSources = sources(current);
  const removedSources = onlyIn(oldSources, newSources, s => evidenceKey(s)!);
  const addedSources = onlyIn(newSources, oldSources, s => evidenceKey(s)!);
  const oldClaims = previous.verdicts ?? [], newClaims = current.verdicts ?? [];
  const claimChanges = oldClaims.flatMap(v => {
    const claim = v.claim?.trim();
    if (!claim || oldClaims.filter(x => x.claim?.trim() === claim).length !== 1) return [];
    const matches = newClaims.filter(x => x.claim?.trim() === claim);
    if (matches.length !== 1) return [];
    const next = matches[0], oldLabel = original(v)?.label, newLabel = original(next)?.label;
    const labelChanged = !!oldLabel && !!newLabel && oldLabel !== newLabel;
    const evidenceChanged = evidenceKey(v.evidence) !== evidenceKey(next.evidence);
    return labelChanged || evidenceChanged ? [{claim, oldLabel, newLabel, labelChanged, evidenceChanged,
      beforeEvidence: v.evidence, afterEvidence: next.evidence}] : [];
  });
  const beforeDirect = directAnswer(previous), afterDirect = directAnswer(current);
  return {textChange, removed, added, removedSources, addedSources, claimChanges,
    oldSources: oldSources.length, newSources: newSources.length,
    previousCounts: stageCounts(previous), currentCounts: stageCounts(current),
    directChange: beforeDirect && afterDirect && beforeDirect !== afterDirect ? {before: beforeDirect, after: afterDirect} : null};
}
