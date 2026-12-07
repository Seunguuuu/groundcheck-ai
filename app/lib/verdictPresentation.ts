/** Presentation provenance only: human choices never become model predictions. */
export type VerdictLabel = 'supported' | 'refuted' | 'neutral';
export type AutomaticVerdict = {
  label: VerdictLabel;
  confidence: number;
  probabilities?: Partial<Record<VerdictLabel, number>>;
  explanation: string;
  verificationMethod?: string;
};
export type HumanDecision = {label: VerdictLabel; comment: string};
type NliReceipt = {raw_prediction?: {processing_failed?: boolean};
  statute_exception_recheck?: {prediction?: {processing_failed?: boolean}}};
export const hasNliProcessingError = (checks?: NliReceipt[]) =>
  checks?.some(row => row.raw_prediction?.processing_failed || row.statute_exception_recheck?.prediction?.processing_failed) ?? false;
export type PresentableClaim = {
  label: VerdictLabel;
  confidence: number;
  explanation?: string;
  verificationMethod?: string;
  humanReviewed?: boolean;
  automaticVerdict?: AutomaticVerdict | null;
  humanDecision?: HumanDecision | null;
  relationChecks?: NliReceipt[];
};

const labels: VerdictLabel[] = ['supported', 'refuted', 'neutral'];
function validLabel(value: unknown): value is VerdictLabel {
  return typeof value === 'string' && labels.includes(value as VerdictLabel);
}
function validConfidence(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 1;
}

export function getAutomaticVerdict(claim: PresentableClaim): AutomaticVerdict | null {
  if (Object.prototype.hasOwnProperty.call(claim, 'automaticVerdict')) {
    const original = claim.automaticVerdict;
    if (!original || typeof original !== 'object' || Array.isArray(original)
        || !validLabel(original.label) || !validConfidence(original.confidence)
        || typeof original.explanation !== 'string') return null;
    return {...original};
  }
  // Only a legacy result that was never human-reviewed has a known automatic label.
  // Neither its probabilities nor an effective human label reconstruct a lost original.
  if (claim.humanReviewed || claim.humanDecision != null
      || !validLabel(claim.label) || !validConfidence(claim.confidence)) return null;
  return {label: claim.label, confidence: claim.confidence,
    explanation: typeof claim.explanation === 'string' ? claim.explanation : '',
    verificationMethod: claim.verificationMethod};
}

export function getHumanDecision(claim: PresentableClaim): HumanDecision | null {
  const decision = claim.humanDecision;
  if (decision != null) {
    if (typeof decision !== 'object' || Array.isArray(decision)
        || !validLabel(decision.label) || typeof decision.comment !== 'string') return null;
    return {label: decision.label, comment: decision.comment};
  }
  return claim.humanReviewed && validLabel(claim.label) ? {label: claim.label, comment: ''} : null;
}

export function getAutomaticSummary(claims: PresentableClaim[],
  sourceChecks: {label: VerdictLabel; confidence: number}[] = [], questionEvidenceCount = 0) {
  const counts: Record<VerdictLabel, number> = {supported: 0, refuted: 0, neutral: 0};
  const originals = claims.map(getAutomaticVerdict);
  let unknownCount = 0;
  for (const original of originals) {
    if (original) counts[original.label]++;
    else unknownCount++;
  }
  // Missing provenance is not a zero score, and is never removed from the denominator.
  if (!claims.length || unknownCount) return {counts, unknownCount, score: null};
  const answerScore = (originals as AutomaticVerdict[]).reduce((sum, original) =>
    sum + original.confidence * (original.label === 'supported' ? 1 : original.label === 'neutral' ? .45 : .1), 0) / claims.length;
  const sourceScore = sourceChecks.length
    ? sourceChecks.reduce((sum, check) => sum + (check.label === 'supported' ? check.confidence
      : check.label === 'neutral' ? .45 : .05), 0) / sourceChecks.length
    : questionEvidenceCount > 0 ? 1 : .45;
  const score = Math.round(answerScore * sourceScore * 100);
  return {counts, unknownCount, score: Number.isFinite(score) ? score : null};
}

/** Dashboard status is recorded pipeline state, never a threshold on the legacy score.
 * Counts are policy-applied automatic verdicts, not raw NLI predictions or truth labels.
 * Evidence records indicate availability only; their number cannot certify an answer.
 */
export function getVerificationOverview(result: {
  claims: PresentableClaim[];
  status: string;
  completionKind?: string;
  questionEvidence?: {text: string; source?: string}[];
  answerCoverage?: {status?: string; claim_coverage?: {complete: boolean};
    web_corroboration?: {requires_human_review: boolean}};
}) {
  const originals = result.claims.map(getAutomaticVerdict);
  const counts: Record<VerdictLabel, number> = {supported: 0, refuted: 0, neutral: 0};
  let unknownCount = 0, policyHoldCount = 0, nliErrorCount = 0;
  for (const [index, original] of originals.entries()) {
    if (hasNliProcessingError(result.claims[index].relationChecks)) {nliErrorCount++; continue;}
    if (!original) {unknownCount++; continue;}
    counts[original.label]++;
    if (original.verificationMethod === 'insufficient_evidence'
      || original.verificationMethod === 'conflicting_evidence') policyHoldCount++;
  }
  const totalCount = result.claims.length, knownCount = totalCount - unknownCount - nliErrorCount;
  const evidenceRecordCount = new Set((result.questionEvidence ?? [])
    .filter(item => typeof item?.text === 'string' && item.text.trim())
    .map(item => item.text.trim().replace(/\s+/g, ' '))).size;
  const claimCoverage = result.answerCoverage?.claim_coverage?.complete === true ? 'complete'
    : result.answerCoverage?.claim_coverage?.complete === false ? 'incomplete' : 'unrecorded';
  let kind = 'review', headline = '사람의 확인이 필요해요';
  if (nliErrorCount) {kind = 'review'; headline = 'NLI 실행에 실패한 비교가 있어요';}
  else if (claimCoverage === 'incomplete') {kind = 'incomplete'; headline = '답변 일부가 검증되지 않았어요';}
  else if (unknownCount) {kind = 'unknown'; headline = '원래 자동 판정 기록을 확인할 수 없어요';}
  else if (!totalCount) {kind = 'unverified'; headline = '자동 판정할 주장 기록이 없어요';}
  else if (result.answerCoverage?.web_corroboration?.requires_human_review) {
    kind = 'web_review'; headline = '웹 근거 교차 대조 · 검수가 필요해요';
  } else if (result.answerCoverage?.status && result.answerCoverage.status !== 'answered') {
    kind = 'coverage_review'; headline = '질문 응답 충족 확인이 필요해요';
  } else if (counts.refuted) {kind = 'conflict'; headline = '근거와 충돌하는 자동 판정이 있어요';}
  else if (counts.neutral || policyHoldCount) {kind = 'hold'; headline = '근거 부족·불확실 판정을 확인해 주세요';}
  else if (result.status === 'completed' && result.completionKind === 'automatic_verified') {
    kind = 'automatic'; headline = '자동 검증 완료 상태입니다';
  } else if (result.status === 'completed' && result.completionKind === 'human_reviewed') {
    kind = 'human'; headline = '사람 검수가 반영된 결과입니다';
  }
  return {counts, unknownCount, policyHoldCount, nliErrorCount, totalCount, knownCount,
    evidenceRecordCount, claimCoverage, kind, headline};
}
