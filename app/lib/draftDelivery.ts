export type ReferenceDraft = {
  status: 'unverified' | 'unavailable'; text: string; notice: string;
  origin: 'llm_prior_knowledge'; included_in_verification: false; usable_as_evidence: false;
  presentation_role?: 'unverified_draft'; counts_as_generated_answer?: false;
  delivery_mode?: 'common_knowledge_fallback'; eligibility?: 'model_screened_not_verified';
};

export type AdvisoryDeliveryAudit = {
  method: 'advisory-focus-v36'; eligible: boolean; issues: string[];
  truth_judgment: false; nli_verified: false; factual_span_count: number;
  policy: 'whole_response_reject_no_rewrite'; note: string;
  terminal_rejection?: true; result_binding?: string;
};

/** A rejected fresh draft is not a factual refutation or a verified answer. */
export function draftRejection(draft: unknown, value: unknown): {issues: string[]} | null {
  if (!draft || typeof draft !== 'object' || !value || typeof value !== 'object') return null;
  const item = draft as Record<string, unknown>, audit = value as Record<string, unknown>;
  if (item.status !== 'unavailable' || item.text !== '' || item.origin !== 'llm_prior_knowledge'
    || item.included_in_verification !== false || item.usable_as_evidence !== false
    || audit.method !== 'advisory-focus-v36' || audit.eligible !== false
    || audit.truth_judgment !== false || audit.nli_verified !== false
    || audit.policy !== 'whole_response_reject_no_rewrite' || !Array.isArray(audit.issues)
    || !audit.issues.length || !audit.issues.every(issue => typeof issue === 'string' && issue.trim() && issue.length <= 2000)) return null;
  return {issues: audit.issues.slice(0, 5).map(issue => String(issue))};
}

export function hasUnverifiedDraft(item?: ReferenceDraft): boolean {
  return !!item && item.status==='unverified' && item.origin==='llm_prior_knowledge'
    && item.included_in_verification===false && item.usable_as_evidence===false
    && typeof item.text==='string' && item.text.trim().length>0;
}

export function deliveryKind(status: string, claims: number, answer: string, draft?: ReferenceDraft) {
  if (['completed','needs_review'].includes(status) && claims>0 && answer.trim()) return 'verification_answer';
  if (status==='no_claims' && claims===0 && hasUnverifiedDraft(draft)) return 'unverified_draft';
  return 'no_answer';
}
