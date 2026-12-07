import {getHumanDecision, type PresentableClaim} from './verdictPresentation.ts';

export function humanReviewSummary(claims: readonly PresentableClaim[]) {
  const counts = {supported:0,refuted:0,neutral:0,reviewed:0,total:claims.length};
  for (const claim of claims) {
    const decision=getHumanDecision(claim);
    if (!decision) continue;
    counts[decision.label]++;
    counts.reviewed++;
  }
  return counts;
}

/** Only persisted human decisions contribute to the heading, never model labels. */
export function humanReviewHeading(claims: readonly PresentableClaim[], completionKind?:string) {
  const {reviewed,refuted,neutral,total}=humanReviewSummary(claims);
  if (!reviewed && completionKind!=='human_reviewed' && !claims.some(claim=>claim.humanReviewed)) return null;
  const parts=[];
  if (refuted) parts.push(`모순 ${refuted}건`);
  if (neutral) parts.push(`중립 ${neutral}건`);
  if (total>reviewed) parts.push(`판정 미기록 ${total-reviewed}건`);
  else if (!reviewed) parts.push('판정 미기록');
  return ['사람 검수 완료',...parts].join(' · ');
}
