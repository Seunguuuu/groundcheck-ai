"""Non-evidence commentary attached only after verification finishes."""
import re
import hashlib
import json

NOTICE = "LLM 사전 지식으로 작성한 미검증 참고 설명입니다. 사실 정확도·최신성을 보장하지 않으며 NLI 판정과 검증 점수에 포함되지 않습니다."

def _delivery_binding(result):
    """Bind a terminal local rejection to this unchanged result, not raw prose."""
    value={key:result.get(key) for key in ('question','answer','status')}
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True).encode('utf-8')).hexdigest()


def attach_reference_explanation(result, llm):
    coverage = dict(result.get("answer_coverage", {}))
    from app.services.response_delivery import valid_unverified_draft
    if valid_unverified_draft(coverage.get('reference_explanation')):
        return result  # Reuse the saved advisory, never spend a duplicate call.
    saved=coverage.get('reference_explanation')
    audit=coverage.get('advisory_delivery_audit')
    if (isinstance(saved,dict) and saved.get('status')=='unavailable' and saved.get('text')==''
            and saved.get('origin')=='llm_prior_knowledge'
            and saved.get('included_in_verification') is False and saved.get('usable_as_evidence') is False
            and isinstance(audit,dict) and audit.get('eligible') is False
            and audit.get('policy')=='whole_response_reject_no_rewrite'
            and audit.get('terminal_rejection') is True and audit.get('result_binding')==_delivery_binding(result)):
        return result  # A local focus rejection does not authorize another paid generation.
    if result.get("verdicts") or any(r.get('infrastructure_blocked') or r.get("status") in {"conflict","planning_error","selection_error"}
                                   for r in coverage.get("retrieval", [])):
        return result
    question = result.get("question", "")
    common_generate = getattr(llm, 'common_knowledge_answer', None)
    common_path = callable(common_generate)
    if common_path:
        from app.services.common_knowledge import eligible_question
        if result.get('status') != 'no_claims' or result.get('document_text','').strip() or not eligible_question(question):
            return result
    if re.search(r"가상|제가\s*(?:만든|방금)|내\s*(?:책상|상자|계좌)|관측하지|아직.*관측|미래|203[0-9]|204[0-9]|진단|처방|복용|투자|매수|소송|법률", question):
        return result
    generate = common_generate if common_path else getattr(llm, "reference_explanation", None)
    if not callable(generate):
        return result
    try:
        text = generate(question)
        if not isinstance(text, str) or not text.strip():
            return result
        text = text.strip()
        if len(text) > 1400 or re.search(r"https?://|www\.|\[\d+\]|검증\s*완료|NLI.{0,8}지지", text):
            return result
        from app.services.answer_delivery import draft_delivery_audit
        delivery=draft_delivery_audit(question,text)
        coverage['advisory_delivery_audit']=delivery
        if not delivery['eligible']:
            delivery.update(terminal_rejection=True,result_binding=_delivery_binding(result))
            coverage['reference_explanation']={"status":"unavailable","text":"",
                "notice":"보조 답변의 표시 조건을 충족하지 못해 전체 초안을 보류했습니다. 사실의 거짓 판정이 아니며 자동 재생성하지 않습니다.",
                "origin":"llm_prior_knowledge","included_in_verification":False,"usable_as_evidence":False}
            return {**result,"answer_coverage":coverage}
        advisory = {"status": "unverified", "text": text, "notice": NOTICE,
                    "origin": "llm_prior_knowledge", "included_in_verification": False, "usable_as_evidence": False,
                    'presentation_role':'unverified_draft','counts_as_generated_answer':False}
        if common_path:
            advisory['delivery_mode']='common_knowledge_fallback'
            advisory['eligibility']='model_screened_not_verified'
    except Exception:
        advisory = {"status": "unavailable", "text": "", "notice": "참고 설명을 생성하지 못했습니다. 기존 검증 결과는 유지됩니다.",
                    "origin": "llm_prior_knowledge", "included_in_verification": False, "usable_as_evidence": False}
    coverage["reference_explanation"] = advisory
    return {**result, "answer_coverage": coverage}
