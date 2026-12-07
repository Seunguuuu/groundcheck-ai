"use client";
import {hasUnverifiedDraft, draftRejection, type ReferenceDraft, type AdvisoryDeliveryAudit} from '../lib/draftDelivery';

export function DraftAnswer({draft, audit}: {draft?: ReferenceDraft; audit?: AdvisoryDeliveryAudit}) {
  const rejected = draftRejection(draft, audit);
  if (rejected) return <aside className="record-notice draft-answer" aria-label="보조 답변 표시 보류">
    <h3>보조 답변 표시를 보류했어요</h3>
    {rejected.issues.map((issue, index) => <p key={index}>{issue}</p>)}
    <small>초안 전체를 표시하지 않았습니다. 거짓 판정이나 NLI 검증 완료가 아니며, 자동 재생성하지 않습니다.</small>
  </aside>;
  if (!hasUnverifiedDraft(draft)) return null;
  return <aside className="record-notice draft-answer" aria-label="미검증 답변 초안">
    <h3>{draft?.delivery_mode==='common_knowledge_fallback' ? '일반 상식 보조 답변 · 외부 근거 확인 전' : '미검증 답변 초안 · 외부 근거 확인 전'}</h3>
    <p role="status">검증된 답변이 아닙니다. 틀릴 수 있으며, 중요한 판단에 그대로 사용하지 마세요.</p>
    <p style={{whiteSpace:'pre-wrap'}}>{draft!.text}</p>
    <small>LLM 사전 지식으로 작성했습니다. 출처를 확보한 답변·NLI 판정·검증 점수·자동처리 성공 수에 포함되지 않습니다.</small>
  </aside>;
}
