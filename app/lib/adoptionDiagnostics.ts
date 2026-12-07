/** Display-only audit projection. Relevance/adoption never becomes a truth label. */
export type AdoptionReason = 'adopted' | 'already_seen' | 'source_policy_held'
  | 'language_review_held' | 'passage_not_eligible' | 'budget_deferred' | 'background_only_extension';
export type AdoptionAudit = {
  method: 'evidence-adoption-v36'; semantic_selected_count: number | null; adopted_count: number;
  web_corroboration_status: string | null; web_candidate_pages: number | null;
  candidates: {candidate_index: number; url: string; title: string; text_preview: string;
    reason: AdoptionReason; source_tier: number; evidence_id?: string}[];
};
export type SemanticSelectionAudit = {
  relation_novelty?:{method:string;background_extension_checks:number;truth_judgment:false;changes_completion_policy:false;
    known_evidence_preserved:true;samples:{candidate_text:string;known_text:string;note:string}[]};
  relation_budget?:{method:string;truth_judgment:false;changes_completion_policy:false;
    candidate_by_role:Record<string,number>;eligible_by_role:Record<string,number>;additional_selector_calls:0};
  novelty_filter?:{method:string;already_available_windows:number;existing_evidence_discarded:false;additional_selector_calls:0;truth_judgment:false;identity_policy?:string};
  status?: string; candidates?: number; selected?: number; selected_ids?: number[];
  error_type?: string; http_status?: number | null; retryable?: boolean; failure_kind?: string;
  eligible_pool_size?: number; budget_omitted?: number; window_rejection_counts?: Record<string, number>;
  prefiltered?: {url: string; reason: string}[];
  definition_recall?: {method:string;candidate_reserved:number;selected:number;trace_truncated:boolean;
    truth_judgment:false;changes_completion_policy:false;note:string;
    windows:{url:string;text:string;quality_rejection:string|null;in_candidate_budget:boolean;selected_for_verification?:boolean}[]};
};
const reasonLabels: Record<AdoptionReason, string> = {
  adopted: '최종 채택', already_seen: '기존 근거와 중복', source_policy_held: '출처 정책 보류',
  language_review_held: '언어 검토 필요', passage_not_eligible: '원문 비교 조건 미충족',
  budget_deferred: '채택 예산으로 보류',
  background_only_extension:'기존 분류 반복·주변 속성만 추가',
};
const webLabels: Record<string, string> = {
    single_source_review: '단일 본문 · 검수용 허용 · 교차 대조 미실시',
  consistent_review: '양방향 일치 · 사람 검수 필요', insufficient_sources: '교차 대조할 출처 부족',
  restricted_question: '민감·시점 의존 질문 제외', comparison_budget_hold: '교차 대조 예산 한도',
  dependency_hold: '동일·의존 출처 검토 필요', within_page_context_hold: '같은 페이지 문맥 검토 필요',
  relation_hold: '속성·사건 관계 검토 필요', conflict: '근거 충돌 신호',
  inconclusive: '교차 대조 불확실', failed: '교차 대조 처리 오류',
};
const object = (value: unknown): Record<string, unknown> => value && typeof value === 'object' && !Array.isArray(value)
  ? value as Record<string, unknown> : {};
export function diagnosticCount(value: unknown): number | null {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : null;
}

export function adoptionOverview(value: unknown) {
  const row = object(value), audit = object(row.adoption_audit), semantic = object(row.semantic_relevance);
  const counts = new Map<AdoptionReason, number>();
  const hasAudit = row.adoption_audit !== undefined;
  let recorded = audit.method === 'evidence-adoption-v36'
    && diagnosticCount(audit.adopted_count) !== null
    && (audit.semantic_selected_count === null || diagnosticCount(audit.semantic_selected_count) !== null)
    && (audit.web_candidate_pages === null || diagnosticCount(audit.web_candidate_pages) !== null)
    && (audit.web_corroboration_status === null || typeof audit.web_corroboration_status === 'string')
    && Array.isArray(audit.candidates);
  const entries = Array.isArray(audit.candidates) ? audit.candidates : [];
  if (recorded) for (const entry of entries) {
    const item = object(entry), reason = item.reason as AdoptionReason;
    if (!Object.hasOwn(reasonLabels, reason) || diagnosticCount(item.candidate_index) === null) {recorded = false; break;}
    counts.set(reason, (counts.get(reason) ?? 0) + 1);
  }
  const ids = semantic.selected_ids;
  const selectedIdCount = Array.isArray(ids) && ids.every(id => diagnosticCount(id) !== null)
    && new Set(ids).size === ids.length ? ids.length : null;
  const semanticSelected = recorded ? diagnosticCount(audit.semantic_selected_count) : diagnosticCount(semantic.selected);
  const adopted = recorded ? diagnosticCount(audit.adopted_count)
    : Array.isArray(row.evidence) ? row.evidence.length : diagnosticCount(row.selected);
  const corroboration = object(row.web_corroboration);
  const status = recorded ? audit.web_corroboration_status : corroboration.status;
  const pages = recorded ? diagnosticCount(audit.web_candidate_pages) : diagnosticCount(corroboration.candidate_pages);
  return {
    recorded, malformed: hasAudit && !recorded, semanticSelected, adopted,
    selectedIdCount, webPages: pages,
    webStatusLabel: typeof status === 'string' ? webLabels[status] ?? '교차 대조 상태 확인 필요' : null,
    reasons: recorded ? [...counts].map(([reason, count]) => ({reason, label: reasonLabels[reason], count})) : [],
    detailNotice: recorded ? '선별·채택 과정의 기록이며 사실 판정이 아닙니다.'
      : hasAudit ? '채택 상세 형식 확인 필요 · 누락된 이유나 선택 ID는 추정하지 않습니다.'
        : '채택 상세 미기록 · 과거 선택 문장과 제외 이유는 재구성하지 않습니다.',
  };
}
