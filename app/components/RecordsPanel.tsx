"use client";

import { useEffect, useId, useState } from "react";
import { EvaluationPanel } from "./EvaluationPanel";
import { RevisionTimeline, type RevisionStep, type AnswerCoverage, type QuestionEvidence } from "./RevisionTimeline";
import { RevisionChanges } from './RevisionChanges';
import {DraftAnswer} from './DraftAnswer';
import {ReviewAnswer} from './ReviewAnswer';
import {getAutomaticVerdict,getHumanDecision} from '../lib/verdictPresentation';
import {provenanceFromBackend} from '../lib/automaticVerdictAdapter';
import {getNliExecutionView} from '../lib/nliExecutionView';
import {humanReviewHeading} from '../lib/humanReviewSummary';

type Label = "supported" | "refuted" | "neutral";
type Labels = Record<Label, number>;
type Run = {id: string; question: string; answer: string; status: string; iteration: number;
  created_at: string; claim_count: number; source_count: number; review_count: number};
type Evidence = {title: string; url: string; text: string; publisher?: string;
  content_kind?: string; requires_language_review?: boolean};
type Claim = {id: string; claim: string; label: Label; confidence: number; explanation: string;
  evidence: (QuestionEvidence & {id?:string}) | null; human_reviewed: boolean; verification_method: string;
  automatic_verdict?: unknown; human_decision?: unknown};
type Source = {id: string; claim: string; label: Label; confidence: number; explanation: string;
  search_status: string; external_evidence: Evidence | null; external_evidence_items: Evidence[];
  nli_processing_failed?:boolean};
type Review = {id: number; claim_id: string; human_label: Label; comment: string; created_at: string};
type Detail = Run & {verdicts: Claim[]; source_verdicts: Source[]; reviews: Review[];
  initial_answer?: string; revision_history?: RevisionStep[]; stop_reason?: string;
  answer_coverage?: AnswerCoverage; question_evidence?: QuestionEvidence[];completion_kind?:string};
type Report = {total_runs: number; completed: number; needs_review: number; no_claims: number; abstained?: number;
  auto_completed?: number; human_completed?: number;
  fact_answer_runs?: number; draft_only_runs?: number; response_available_runs?: number; delivery_metrics_note?: string;
  crosschecked_review_runs?: number;
  effective_answer_labels?: Labels; answer_labels_note?: string;
  average_iterations: number; reviewed_runs: number; answer_labels: Labels; document_labels: Labels; review_labels: Labels};
const labelNames: Record<Label, string> = {supported: "지지", refuted: "모순", neutral: "중립"};
const statusNames: Record<string, string> = {completed: "처리 완료", needs_review: "검수 필요", no_claims: "답변 보류", abstained: "확인 불가"};
const date = (value: string) => new Date(value).toLocaleString("ko-KR");

async function read<T>(url: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(url, {signal, cache: "no-store"});
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "조회에 실패했습니다.");
  return data as T;
}

function Reference({item}: {item: Evidence}) {
  const safeUrl = /^https?:\/\//i.test(item.url) ? item.url : undefined;
  return <div className="record-reference">
    {safeUrl ? <a href={safeUrl} target="_blank" rel="noopener noreferrer">{item.title} ↗</a> : <strong>{item.title}</strong>}
    <small>{item.publisher} · {({body: "본문", abstract: "논문 초록", metadata: "참고 링크 · 판정 근거 제외", snippet: "검색 요약 · 판정 근거 제외"} as Record<string, string>)[item.content_kind ?? ""] ?? "과거 자료 · 본문/메타데이터 구분 미저장"}
      {item.requires_language_review ? " · 교차언어 자동 판정 보류" : ""}</small>
    <p>{item.text}</p>
  </div>;
}

function DetailView({item,onResume,resumeBlockedReason}: {item: Detail;onResume?: (id:string)=>void;resumeBlockedReason?:string}) {
  const resumeReasonId=useId();
  const claims=item.verdicts.map(v=>({
    claim:v.claim,label:v.label,confidence:v.confidence,verificationMethod:v.verification_method,humanReviewed:v.human_reviewed,
    evidence:v.evidence?.text,source:v.evidence?.source,sourceUrl:v.evidence?.source_url,...provenanceFromBackend(v)}));
  const humanHeading=item.status==='completed' ? humanReviewHeading(claims,item.completion_kind) : null;
  return <article className="record-detail">
    <h3>{item.question}</h3>
    <p><strong>{humanHeading ?? statusNames[item.status] ?? item.status}</strong> · {date(item.created_at)}</p>
    <ReviewAnswer status={item.status} answer={item.answer || '저장된 답변 없음'} quality={item.answer_coverage?.answer_quality} stopReason={item.stop_reason} questionScope={item.answer_coverage?.question_conclusion} presentation={item.answer_coverage?.answer_presentation} coverage={item.answer_coverage} questionEvidence={item.question_evidence} claims={claims} completionKind={item.completion_kind} />
    {item.status==='no_claims' && item.verdicts.length===0 && <DraftAnswer draft={item.answer_coverage?.reference_explanation} audit={item.answer_coverage?.advisory_delivery_audit} />}
    {item.status==='needs_review' && item.verdicts.length>0 && onResume && <p>
      <button type="button" className="primary-button" disabled={!!resumeBlockedReason}
        aria-describedby={resumeBlockedReason ? resumeReasonId : undefined} onClick={()=>onResume(item.id)}>이 답변 검수 이어하기</button>
      {resumeBlockedReason ? <small id={resumeReasonId}> {resumeBlockedReason}</small> : <small> 모델·검색 API를 다시 호출하지 않아요.</small>}
    </p>}
    <details className="result-detail-disclosure"><summary>검증 과정과 수정 기록</summary>
      <p className="eyebrow">저장된 검증 상세 · {item.id} · 최초 이후 재검증 {item.iteration}회</p>
      <RevisionChanges steps={item.revision_history} />
      <RevisionTimeline initialAnswer={item.initial_answer} answer={item.answer} steps={item.revision_history} reason={item.stop_reason} coverage={item.answer_coverage} questionEvidence={item.question_evidence} hideDraftReference/>
    </details>
    {!!item.source_verdicts.length && <details className="result-detail-disclosure"><summary>참고 문서 자체 검증 · {item.source_verdicts.length}개 주장</summary>
    {item.source_verdicts.map(source => <section className={`record-verdict ${source.label}`} key={source.id}>
      <span className={`verdict-chip ${source.label}`}>{source.nli_processing_failed?'NLI 실행 오류':source.search_status==='error'?'검색 오류':source.search_status==='no_results'?'비교할 근거 없음':`문서 판정 · ${labelNames[source.label]}`}</span>
      <p><strong>{source.claim}</strong></p><p>{source.explanation || "저장된 설명 없음"}</p>
      <small>외부 검색: {({completed: "완료", no_results: "결과 없음", error: "오류"} as Record<string, string>)[source.search_status] ?? source.search_status}</small>
      {source.external_evidence && <><h4>판정에 사용된 외부 근거</h4><Reference item={source.external_evidence} /></>}
      {!!source.external_evidence_items?.filter(ref => ref.url !== source.external_evidence?.url || ref.text !== source.external_evidence?.text).length && <h4>추가 검색 자료 · 판정에 사용된 근거와 구분</h4>}
      {source.external_evidence_items?.filter(ref => ref.url !== source.external_evidence?.url || ref.text !== source.external_evidence?.text).map((ref, i) => <Reference item={ref} key={`${ref.url}-${i}`} />)}
    </section>)}</details>}
    {!!item.verdicts.length && <details className="result-detail-disclosure"><summary>답변 문장별 판정 · {item.verdicts.length}개 주장</summary>
    {item.verdicts.map(claim => {
      const latestReview = item.reviews.filter(r=>r.claim_id===claim.id).at(-1);
      const presented = {label:claim.label, confidence:claim.confidence, explanation:claim.explanation,
        humanReviewed:claim.human_reviewed||!!latestReview, verificationMethod:claim.verification_method,
        ...provenanceFromBackend(claim)};
      const initial=[...(item.revision_history??[])].reverse().find(step=>step.verdicts.some(v=>v.id===claim.id && Array.isArray(v.relation_checks)));
      const checks=initial?.verdicts.find(v=>v.id===claim.id)?.relation_checks;
      const original=getAutomaticVerdict(presented);
      const human=getHumanDecision(presented) ?? (latestReview ? {label:latestReview.human_label,comment:latestReview.comment} : null);
      const nli=getNliExecutionView({...presented,text:claim.claim,evidence:claim.evidence?.text,source:claim.evidence?.source,
        evidenceId:claim.evidence?.id,relationChecks:checks},{
          nliMode:initial?.answer_coverage?.execution_profile?.nli_mode??item.answer_coverage?.execution_profile?.nli_mode,
          knownNoComparison:item.answer_coverage?.evidence_pipeline?.bottlenecks?.raw_pairs===0 &&
            (original?.verificationMethod==='insufficient_evidence'|| original?.verificationMethod==='conflicting_evidence'),
        });
      const tone=nli.kind==='supported'||nli.kind==='refuted'?nli.kind:'neutral';
      return <section className={`record-verdict ${tone}`} key={claim.id}>
      <span className={`verdict-chip ${tone}`}>{nli.title}{nli.confidence!==null&&` · 모델 관계 확률 ${Math.round(nli.confidence*100)}%`}</span>
      {human && <p><strong>사람 판정 · 저장됨: {labelNames[human.label]}</strong><br/>검수 의견: {human.comment||latestReview?.comment||'의견 없음'}</p>}
      <p><strong>{claim.claim}</strong></p><p>{nli.detail}</p>
      {claim.evidence?.text&&<><blockquote>{claim.evidence.text}</blockquote><small>{claim.evidence.source}</small></>}
      {original?.explanation&&<details><summary>정책 판정 이유</summary><p>{original.explanation}</p></details>}
    </section>;})}</details>}
    {!!item.reviews.length && <details className="result-detail-disclosure"><summary>사람 검토 내역 · {item.reviews.length}건</summary>
    {item.reviews.map(review => <div className="record-reference" key={review.id}>
      <strong>{labelNames[review.human_label]} · {date(review.created_at)}</strong>
      <p>{item.verdicts.find(c => c.id === review.claim_id)?.claim ?? `주장 ID: ${review.claim_id}`}</p>
      <p>{review.comment || "검토 의견 없음"}</p>
    </div>)}</details>}
  </article>;
}

function Distribution({title, labels, note}: {title: string; labels: Labels; note: string}) {
  const total = Object.values(labels).reduce((a, b) => a + b, 0);
  return <section className="report-card"><h3>{title}</h3><p>{note} · 총 {total}건</p>
    {(Object.keys(labelNames) as Label[]).map(label => <div className="report-row" key={label}>
      <span>{labelNames[label]}</span><progress aria-label={`${title} ${labelNames[label]}`} className={label} value={labels[label]} max={total || 1} />
      <strong>{labels[label]}건 ({total ? (labels[label] / total * 100).toFixed(1) : "0.0"}%)</strong>
    </div>)}
    {!total && <p>해당 기간에 저장된 판정이 없습니다.</p>}
  </section>;
}

export function RecordsPanel({view,onResume,resumeBlockedReason}: {view: "history" | "reports";onResume?:(id:string)=>void;resumeBlockedReason?:string}) {
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const [days, setDays] = useState("");
  const [revision, setRevision] = useState(0);
  const [list, setList] = useState<{items: Run[]; total: number} | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [error, setError] = useState("");
  const [detailError, setDetailError] = useState("");
  const [loading, setLoading] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError(""); setList(null); setReport(null);
    const url = view === "history" ? `/api/history?${new URLSearchParams({limit: "20", offset: String(offset), status, q: search})}` : `/api/reports?${new URLSearchParams({days})}`;
    const job = view === "history" ? read<{items: Run[]; total: number}>(url, controller.signal).then(data => {if (!controller.signal.aborted) setList(data);}) : read<Report>(url, controller.signal).then(data => {if (!controller.signal.aborted) setReport(data);});
    job.catch(e => {if (!controller.signal.aborted) setError(e.message);})
      .finally(() => {if (!controller.signal.aborted) setLoading(false);});
    return () => controller.abort();
  }, [view, search, status, offset, days, revision]);

  useEffect(() => {
    setDetail(null); setDetailError(""); setDetailLoading(false);
    if (!selected || view !== "history") return;
    const controller = new AbortController();
    setDetailLoading(true);
    read<Detail>(`/api/history?id=${encodeURIComponent(selected)}`, controller.signal).then(data => {if (!controller.signal.aborted) setDetail(data);})
      .catch(e => {if (!controller.signal.aborted) setDetailError(e.message);})
      .finally(() => {if (!controller.signal.aborted) setDetailLoading(false);});
    return () => controller.abort();
  }, [selected, view, revision]);

  return <section className="records-panel" aria-label={view === "history" ? "검증 기록" : "성능 리포트"}>
    <div className="records-heading"><div><p className="eyebrow">POSTGRESQL · SAVED RESULTS</p><h2>{view === "history" ? "검증 기록" : "성능 리포트"}</h2>
      <p>{view === "history" ? "실제 DB에 저장된 질문과 판정 근거를 확인하세요." : "저장된 검증 실행의 운영 현황과 판정 분포입니다."}</p></div>
      <button className="ghost-button" type="button" disabled={loading} onClick={() => setRevision(r => r + 1)}>새로고침</button></div>
    {view === "history" ? <form className="records-filters" onSubmit={e => {e.preventDefault(); setOffset(0); setSelected(null); setSearch(query.trim()); setRevision(r => r + 1);}}>
      <label>질문 검색<input value={query} maxLength={200} placeholder="질문에 포함된 단어" onChange={e => setQuery(e.target.value)} /></label>
      <label>처리 상태<select value={status} onChange={e => {setStatus(e.target.value); setOffset(0); setSelected(null);}}><option value="">전체 상태</option>{Object.entries(statusNames).map(([key, name]) => <option key={key} value={key}>{name}</option>)}</select></label>
      <button className="ghost-button" type="submit">검색</button>
    </form> : <label className="report-period">조회 기간 (검증 생성 시점 기준)<select value={days} onChange={e => setDays(e.target.value)}><option value="">전체 기간</option><option value="7">최근 7일</option><option value="30">최근 30일</option><option value="90">최근 90일</option></select></label>}
    {loading && <p role="status">DB에서 불러오는 중…</p>}
    {error && <p role="alert" className="error-message">{error}</p>}
    {view === "history" && list && !selected && <>
      <p role="status">총 {list.total.toLocaleString()}건 · {list.total ? offset + 1 : 0}–{Math.min(offset + list.items.length, list.total)}건 표시</p>
      {!list.items.length && <div className="record-notice">저장된 기록이 없습니다. 검색 조건을 바꾸거나 실시간 검증을 실행해 주세요.</div>}
      <div className="record-list">{list.items.map(item => <button type="button" aria-expanded={selected === item.id} className={`record-list-item ${selected === item.id ? "selected" : ""}`} key={item.id} onClick={() => setSelected(selected === item.id ? null : item.id)}>
        <span><strong>{item.question}</strong><small>{date(item.created_at)} · {item.id.slice(0, 8)}</small></span>
        <span>{statusNames[item.status] ?? item.status}<small>문서 {item.source_count} · 답변 {item.claim_count} · 사람 검토 {item.review_count}건</small></span>
      </button>)}</div>
      <div className="record-pagination"><button className="ghost-button" type="button" disabled={!offset || loading} onClick={() => {setOffset(Math.max(0, offset - 20)); setSelected(null);}}>이전</button>
        <span>{Math.floor(offset / 20) + 1} / {Math.max(1, Math.ceil(list.total / 20))} 페이지</span>
        <button className="ghost-button" type="button" disabled={offset + 20 >= list.total || loading} onClick={() => {setOffset(offset + 20); setSelected(null);}}>다음</button></div>
    </>}
    {view === "history" && selected && <div aria-live="polite"><button className="ghost-button" type="button" onClick={() => setSelected(null)}>← 기록 목록으로</button>{detailLoading && <p>상세 기록 불러오는 중…</p>}{detailError && <p className="error-message" role="alert">{detailError}</p>}{detail?.id === selected && <DetailView item={detail} onResume={onResume} resumeBlockedReason={resumeBlockedReason} />}</div>}
    {view === "reports" && <details className="revision-step"><summary>사람 채점 기반 성능 평가 · 30건 계획 및 결과</summary><EvaluationPanel /></details>}
    {view === "reports" && report && <>
      <p className="record-notice">이 리포트는 모델 정확도나 할루시네이션 해결률이 아닙니다. 정답 데이터와 비교한 평가가 아닌 DB 저장 결과의 집계이며, 자동테스트 기록도 포함합니다. 실패하여 저장되지 않은 API 요청은 포함하지 않습니다. 답변 판정은 사람 검토가 반영된 최종 저장 라벨입니다.</p>
      <h3>응답 제공과 검증 성공 구분</h3>
      <div className="report-metrics">{[["검증 대상 답변 생성",report.fact_answer_runs],
        ["미검증 초안만 제공",report.draft_only_runs],["응답 제공 · 초안 포함",report.response_available_runs],
        ["일반 웹 후보 답변 · 검수 대기",report.crosschecked_review_runs]].map(([name,value])=>
        <div className="report-card" key={name}><small>{name}</small><strong>{value??'미집계'}</strong></div>)}</div>
      <p className="record-notice">초안 포함 응답 제공률: {report.total_runs>0 && report.response_available_runs!==undefined ? `${(100*report.response_available_runs/report.total_runs).toFixed(1)}%` : '미집계'} · 자동 검증 완료율: {report.total_runs>0 && report.auto_completed!==undefined ? `${(100*report.auto_completed/report.total_runs).toFixed(1)}%` : '미집계'}. 미검증 초안은 검증 답변 생성 수·자동처리 성공 수·사실 정확도에 포함되지 않습니다. 분모는 선택 기간의 전체 저장 실행이며 버전 혼합 운영 현황입니다.</p>
      <div className="report-metrics">{[["총 검증 실행", report.total_runs], ["전체 처리 완료", report.completed], ["자동 검증 완료", report.auto_completed ?? 0], ["사람 검수 반영 완료", report.human_completed ?? 0], ["사람 검토 대기", report.needs_review], ["주장 없음", report.no_claims], ["확인 불가 종료", report.abstained ?? 0], ["평균 재생성 횟수", Number(report.average_iterations).toFixed(2)]].map(([name, value]) => <div className="report-card" key={name}><small>{name}</small><strong>{value}</strong></div>)}</div>
      <p className="record-notice">사람이 지지·모순·중립 중 무엇으로 판정했든 검수 완료는 자동 검증 완료와 별개입니다. {report.answer_labels_note}</p>
      <div className="report-distributions"><Distribution title="문서 자체 검증" labels={report.document_labels} note="외부 근거와 비교한 문서 주장 수 기준" />
        <Distribution title="답변 최종 유효 판정 · 사람 반영 포함" labels={report.effective_answer_labels ?? report.answer_labels} note="최종 저장 라벨 분포이며 원래 NLI 판정이나 정확도가 아님" />
        <Distribution title="사람 검토 판정" labels={report.review_labels} note="저장된 사람 검토 결정 건수 기준" /></div>
    </>}
  </section>;
}
