import {hasUnverifiedDraft, type ReferenceDraft} from './draftDelivery.ts';

type Obj = Record<string, unknown>;
const obj = (value: unknown): Obj => value && typeof value==='object' && !Array.isArray(value) ? value as Obj : {};
const str = (value: unknown) => typeof value==='string' ? value : '';
const own = (value: Obj, key: string) => Object.prototype.hasOwnProperty.call(value,key);

export type ReviewDelivery = {
  version: 1; kind: 'unverified_draft'; verificationAnswer: string; referenceDraft: ReferenceDraft;
};

function alias(value: Obj, snake: string, camel: string): unknown {
  if (own(value,snake) && own(value,camel) && JSON.stringify(value[snake])!==JSON.stringify(value[camel]))
    throw new Error(`실행 로그의 ${snake}/${camel} 값이 충돌합니다. 서로 다른 답변을 합치지 마세요.`);
  return own(value,snake) ? value[snake] : value[camel];
}

/** Normalize transport names only; never infer a model input from display text. */
export function normalizeSavedReviewLog(input: unknown): Obj {
  const saved=obj(input);
  const wrapped=own(saved,'result');
  const result=obj(wrapped?saved.result:saved);
  const threadId=alias(result,'thread_id','runId');
  const coverage=alias(result,'answer_coverage','answerCoverage');
  const questionEvidence=alias(result,'question_evidence','questionEvidence');
  const rawVerdicts=alias(result,'verdicts','claims');
  const uiShape=!own(result,'verdicts') && own(result,'claims');
  const evidence=Array.isArray(questionEvidence)?[...questionEvidence]:[];
  let verdicts=rawVerdicts;
  if(uiShape && Array.isArray(rawVerdicts)) {
    verdicts=rawVerdicts.map(value=>{
      const claim=obj(value);
      // UI result backups omit original evidence IDs/comparison_items. Keep
      // visible evidence as answer-level context, NOT as measured NLI pairs.
      if(typeof claim.evidence==='string' && claim.evidence.trim())
        evidence.push({text:claim.evidence,source:str(claim.source),source_url:''});
      return {...claim,claim:alias(claim,'claim','text'),
        verification_method:alias(claim,'verification_method','verificationMethod'),
        evidence:undefined, comparison_items:[], relation_checks:[]};
    });
  }
  const innerQuestion=str(result.question), outerQuestion=wrapped?str(saved.question):'';
  if(outerQuestion && innerQuestion && outerQuestion!==innerQuestion)
    throw new Error('실행 로그의 질문이 서로 다릅니다. 원본 파일을 확인해 주세요.');
  return {id:wrapped?str(saved.id):'', question:outerQuestion||innerQuestion,
    ...(own(saved,'httpStatus')?{httpStatus:saved.httpStatus}:{}),
    result:{...result,thread_id:threadId,answer_coverage:coverage,
      question_evidence:evidence,verdicts}};
}

/** Same delivery eligibility as the live UI: no claims + a valid prior draft. */
export function draftReviewDelivery(result: Obj): ReviewDelivery | undefined {
  const value=obj(obj(result.answer_coverage).reference_explanation);
  if(result.status!=='no_claims' || !Array.isArray(result.verdicts) || result.verdicts.length
      || !hasUnverifiedDraft(value as ReferenceDraft) || typeof result.answer!=='string') return undefined;
  // Only user-visible provenance is copied; do not import hidden gold/model rationales.
  const referenceDraft: ReferenceDraft={status:'unverified',text:str(value.text),
    notice:typeof value.notice==='string'?value.notice:'LLM 사전 지식으로 작성한 미검증 보조 답변입니다.',
    origin:'llm_prior_knowledge',included_in_verification:false,usable_as_evidence:false};
  if(value.presentation_role==='unverified_draft') referenceDraft.presentation_role=value.presentation_role;
  if(value.counts_as_generated_answer===false) referenceDraft.counts_as_generated_answer=false;
  if(value.delivery_mode==='common_knowledge_fallback') referenceDraft.delivery_mode=value.delivery_mode;
  if(value.eligibility==='model_screened_not_verified') referenceDraft.eligibility=value.eligibility;
  return {version:1,kind:'unverified_draft',verificationAnswer:result.answer,referenceDraft};
}

/** Semantic checks in addition to the full input hash, including rehashed edits. */
export function validReviewDelivery(value: unknown, answer: string, status: string, pairs: unknown[]): value is ReviewDelivery {
  const delivery=obj(value), draft=obj(delivery.referenceDraft);
  const allowedDelivery=['version','kind','verificationAnswer','referenceDraft'];
  const allowedDraft=['status','text','notice','origin','included_in_verification','usable_as_evidence',
    'presentation_role','counts_as_generated_answer','delivery_mode','eligibility'];
  return delivery.version===1 && delivery.kind==='unverified_draft' && status==='no_claims'
    && typeof delivery.verificationAnswer==='string' && !pairs.length
    && typeof draft.notice==='string' && hasUnverifiedDraft(draft as ReferenceDraft) && answer===draft.text
    && Object.keys(delivery).every(key=>allowedDelivery.includes(key))
    && Object.keys(draft).every(key=>allowedDraft.includes(key))
    && (!own(draft,'presentation_role')||draft.presentation_role==='unverified_draft')
    && (!own(draft,'counts_as_generated_answer')||draft.counts_as_generated_answer===false)
    && (!own(draft,'delivery_mode')||draft.delivery_mode==='common_knowledge_fallback')
    && (!own(draft,'eligibility')||draft.eligibility==='model_screened_not_verified');
}
