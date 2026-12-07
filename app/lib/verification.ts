import { env } from "cloudflare:workers";
import {describeBackendFailure,describeTransportFailure} from './backendErrors.ts';
import type { RevisionStep, AnswerCoverage, QuestionEvidence } from "../components/RevisionTimeline";
import type { RelationCheck } from "../components/RelationExplanation";
import {provenanceFromBackend} from './automaticVerdictAdapter';

type Verdict = "supported" | "refuted" | "neutral";
export type PersistenceMetadata = {
  status: "saved" | "failed" | "disabled";
  retryable: boolean;
  message: string;
};
type ExternalSourceType =
  | "encyclopedia"
  | "government"
  | "academic"
  | "news"
  | "web";

type BackendExternalEvidence = {
  title: string;
  url: string;
  text: string;
  score: number;
  source_type: ExternalSourceType;
  publisher: string;
  published_at: string | null;
  content_kind?: "body" | "abstract" | "metadata" | "snippet";
  requires_language_review?: boolean;
};

export type BackendVerifyResponse = {
  question?: string;
  answer_version?: string;
  pipeline_version?: string | null;
  thread_id: string;
  status: "completed" | "needs_review" | "no_claims" | "abstained";
  completion_kind?: string;
  answer: string;
  initial_answer?: string;
  revision_history?: RevisionStep[];
  stop_reason?: string;
  answer_coverage?: AnswerCoverage;
  question_evidence?: QuestionEvidence[];
  iteration: number;
  persisted: boolean;
  persistence?: PersistenceMetadata;
  engine: string;
  source_verdicts: Array<{
    id: string;
    claim: string;
    label: Verdict;
    confidence: number;
    external_evidence: BackendExternalEvidence | null;
    external_evidence_items: BackendExternalEvidence[];
    explanation: string;
    search_status: "completed" | "no_results" | "error";
    nli_processing_failed?: boolean;
  }>;
  verdicts: Array<{
    id: string;
    claim: string;
    label: Verdict;
    confidence: number;
    evidence: {
      id?: string;
      text: string;
      source: string;
      source_url?: string | null;
    } | null;
    explanation: string;
    retrieval_score: number;
    verification_method: "nli" | "insufficient_evidence" | "conflicting_evidence";
    human_reviewed?: boolean;
    automatic_verdict?: unknown;
    human_decision?: unknown;
    relation_checks?: RelationCheck[];
  }>;
};

async function verifyWithRealBackend(
  backendUrl: string,
  payload: {
    documentName: string;
    documentText: string;
    question: string;
  },
  startedAt: number,
) {
  let response:Response;
  try {response = await fetch(`${backendUrl.replace(/\/$/, "")}/verify`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({
      question: payload.question,
      document_text: payload.documentText,
      document_name: payload.documentName,
    }),
    signal: AbortSignal.timeout(300_000),
  });} catch(error) {throw new Error(describeTransportFailure(error));}

  if (!response.ok) {
    const detail = await response.text();
    throw new Error(describeBackendFailure(response.status,detail));
  }

  const data = (await response.json()) as BackendVerifyResponse;
  return verificationResponse(data, payload.documentName, startedAt);
}

export function verificationResponse(data: BackendVerifyResponse, documentName = "업로드 문서", startedAt = Date.now()) {
  return Response.json({
    runId: data.thread_id,
    question: data.question ?? "",
    answerVersion: data.answer_version,
    pipelineVersion: data.pipeline_version ?? null,
    answer: data.answer,
    initialAnswer: data.initial_answer ?? "",
    revisionHistory: data.revision_history ?? [],
    stopReason: data.stop_reason ?? "",
    answerCoverage: data.answer_coverage ?? {},
    questionEvidence: data.question_evidence ?? [],
    iteration: data.iteration,
    elapsedMs: Date.now() - startedAt,
    engine: data.engine,
    status: data.status,
    completionKind: data.completion_kind,
    persisted: data.persisted,
    persistence: data.persistence,
    sourceChecks: data.source_verdicts.map((verdict) => ({
      id: verdict.id,
      claim: verdict.claim,
      label: verdict.label,
      confidence: verdict.confidence,
      externalEvidence: verdict.external_evidence
        ? {
            title: verdict.external_evidence.title,
            url: verdict.external_evidence.url,
            text: verdict.external_evidence.text,
            score: verdict.external_evidence.score,
            sourceType: verdict.external_evidence.source_type,
            publisher: verdict.external_evidence.publisher,
            publishedAt: verdict.external_evidence.published_at,
            contentKind: verdict.external_evidence.content_kind ?? "body",
            requiresLanguageReview: verdict.external_evidence.requires_language_review ?? false,
          }
        : null,
      externalEvidenceItems: verdict.external_evidence_items.map((item) => ({
        title: item.title,
        url: item.url,
        text: item.text,
        score: item.score,
        sourceType: item.source_type,
        publisher: item.publisher,
        publishedAt: item.published_at,
        contentKind: item.content_kind ?? "body",
        requiresLanguageReview: item.requires_language_review ?? false,
      })),
      explanation: verdict.explanation,
      searchStatus: verdict.search_status,
      nliProcessingFailed: verdict.nli_processing_failed,
    })),
    claims: data.verdicts.map((verdict) => ({
      id: verdict.id,
      text: verdict.claim,
      label: verdict.label,
      confidence: verdict.confidence,
      evidence: verdict.evidence?.text ?? "연결된 근거가 없습니다.",
      evidenceId: verdict.evidence?.id ?? null,
      sourceUrl: verdict.evidence?.source_url ?? null,
      source: verdict.evidence?.source ?? documentName,
      explanation: verdict.explanation,
      retrievalScore: verdict.retrieval_score,
      verificationMethod: verdict.verification_method,
      humanReviewed: verdict.human_reviewed ?? false,
      ...provenanceFromBackend(verdict),
      relationChecks: verdict.relation_checks ?? [],
    })),
  });
}

export async function POST(request: Request) {
  const startedAt = Date.now();
  let payload: {
    documentName?: string;
    documentText?: string;
    question?: string;
  };
  try {payload=await request.json();} catch {return Response.json({error:'올바른 JSON 요청을 보내 주세요.'},{status:400});}
  if(!payload||typeof payload!=='object'||['documentName','documentText','question'].some(key=>{
    const value=payload[key as keyof typeof payload];return value!==undefined&&typeof value!=='string';
  }))return Response.json({error:'질문·문서·이름은 문자열이어야 합니다.'},{status:400});
  const documentText = payload.documentText?.trim() ?? "";
  const question = payload.question?.trim() ?? "";
  const documentName = payload.documentName?.trim() || (documentText ? "추가 참고 문서" : "질문 기반 외부 근거 검증");

  if (question.length<2) {
    return Response.json(
      { error: "질문을 두 글자 이상 입력해 주세요. 문서는 선택 사항입니다." },
      { status: 400 },
    );
  }
  if(question.length>2000||documentName.length>500)return Response.json({error:'질문은 2000자, 문서 이름은 500자 이내로 입력해 주세요.'},{status:413});
  if (documentText.length > 2_000_000) {
    return Response.json({ error: "문서가 너무 큽니다." }, { status: 413 });
  }

  const backendUrl =
    env.BACKEND_URL?.trim() || process.env.BACKEND_URL?.trim();
  if (!backendUrl) {
    return Response.json(
      { error: "BACKEND_URL이 설정되지 않아 실제 검증 엔진을 사용할 수 없습니다." },
      { status: 503 },
    );
  }
  try {
    return await verifyWithRealBackend(
      backendUrl,
      { documentName, documentText, question },
      startedAt,
    );
  } catch (error) {
    return Response.json(
      {
        error:
          error instanceof Error
            ? error.message
            : "검증 파이프라인 서버에 연결하지 못했습니다.",
      },
      { status: 503 },
    );
  }
}
