"use client";

import { ChangeEvent, useEffect, useMemo, useRef, useState } from "react";
import { RecordsPanel } from "./RecordsPanel";
import { RevisionTimeline, type RevisionStep, type AnswerCoverage, type QuestionEvidence } from "./RevisionTimeline";
import {DraftAnswer} from './DraftAnswer';
import {ReviewAnswer} from './ReviewAnswer';
import {safeEvidenceHref} from './ResultEvidencePreview';
import { EvaluationPanel } from "./EvaluationPanel";
import { RevisionChanges } from './RevisionChanges';
import { RelationExplanation, type RelationCheck } from "./RelationExplanation";
import { BlindReviewPanel } from "./BlindReviewPanel";
import {useVerificationJob} from './useVerificationJob';
import {VerificationJobPanel,jobPhaseLabel,showVerificationJobPanel} from './VerificationJobPanel';
import {getNliExecutionView} from '../lib/nliExecutionView';
import {humanReviewHeading} from '../lib/humanReviewSummary';
import type {PersistenceMetadata} from '../lib/verification';
import {getAutomaticVerdict, getHumanDecision, getAutomaticSummary, getVerificationOverview,
  type AutomaticVerdict, type HumanDecision} from '../lib/verdictPresentation';

type Verdict = "supported" | "refuted" | "neutral";
type ExternalSourceType =
  | "encyclopedia"
  | "government"
  | "academic"
  | "news"
  | "web";

type ExternalEvidence = {
  title: string;
  url: string;
  text: string;
  score: number;
  sourceType: ExternalSourceType;
  publisher: string;
  publishedAt: string | null;
  contentKind?: "body" | "abstract" | "metadata" | "snippet";
  requiresLanguageReview?: boolean;
};

type Claim = {
  id: string;
  text: string;
  label: Verdict;
  confidence: number;
  evidence: string;
  evidenceId?: string | null;
  sourceUrl?: string | null;
  source: string;
  explanation: string;
  retrievalScore?: number;
  verificationMethod?: "nli" | "insufficient_evidence" | "conflicting_evidence";
  humanReviewed?: boolean;
  automaticVerdict?: AutomaticVerdict | null;
  humanDecision?: HumanDecision | null;
  relationChecks?: RelationCheck[];
};

type SourceCheck = {
  id: string;
  claim: string;
  label: Verdict;
  confidence: number;
  externalEvidence: ExternalEvidence | null;
  externalEvidenceItems?: ExternalEvidence[];
  explanation: string;
  searchStatus: "completed" | "no_results" | "error";
  nliProcessingFailed?: boolean;
};

type VerifyResult = {
  question?: string;
  answerVersion?: string;
  runId: string;
  answer: string;
  initialAnswer?: string;
  revisionHistory?: RevisionStep[];
  stopReason?: string;
  answerCoverage?: AnswerCoverage;
  questionEvidence?: QuestionEvidence[];
  iteration: number;
  elapsedMs: number;
  engine?: string;
  sourceChecks?: SourceCheck[];
  claims: Claim[];
  status: "completed" | "needs_review" | "no_claims" | "abstained";
  completionKind?: string;
  persisted: boolean;
  persistence?: PersistenceMetadata;
};

const sampleQuestion =
  "한글의 창제 연도와 훈민정음의 반포 연도를 구분하여 알려주세요.";

const labelMeta: Record<
  Verdict,
  { title: string; short: string; symbol: string; hint: string }
> = {
  supported: {
    title: "근거와 일치함",
    short: "지지",
    symbol: "✓",
    hint: "LLM 답변이 선택된 문서·외부 근거와 일치합니다. 사실성의 절대적 보증은 아닙니다.",
  },
  refuted: {
    title: "근거와 모순됨",
    short: "모순",
    symbol: "×",
    hint: "검색된 근거와 의미가 충돌합니다.",
  },
  neutral: {
    title: "근거가 부족함",
    short: "중립",
    symbol: "–",
    hint: "판단에 필요한 정보가 부족합니다.",
  },
};

const sourceLabelTitle: Record<Verdict, string> = {
  supported: "외부 자료가 지지함",
  refuted: "외부 자료와 충돌함",
  neutral: "외부 근거가 부족함",
};

const sourceTypeLabel: Record<ExternalSourceType, string> = {
  encyclopedia: "백과사전",
  government: "공공기관",
  academic: "학술논문",
  news: "뉴스",
  web: "일반 웹 · 출처 검토 필요",
};

const pipeline = [
  ["01", "질문·근거 검색", "외부 원문 확보 · 문서는 선택"],
  ["02", "초안 생성", "확보한 근거를 참고해 LLM 답변"],
  ["03", "주장 분리", "검증 가능한 문장 추출"],
  ["04", "근거 재검색", "질문 범위·주장별 관련 문장"],
  ["05", "NLI 판정", "지지 · 모순 · 중립"],
  ["06", "수정·재검증", "불확실하면 보류 · 사람 검토"],
];

function resultHeading(result: VerifyResult) {
  if (result.status === 'needs_review') return '검수 필요';
  if (result.status === 'no_claims') return '답변 보류';
  if (result.status === 'abstained') return '확인 불가';
  const humanState=humanReviewHeading(result.claims,result.completionKind);
  if (humanState) return humanState;
  if (result.completionKind === 'automatic_verified') return '자동 검증 완료';
  return '처리 완료';
}

function nliColor(kind?: string) {
  return kind === 'supported' || kind === 'refuted' || kind === 'neutral' ? kind : 'unknown';
}

export function VerifierApp() {
  const [isNarrow,setIsNarrow]=useState(false);
  const [mobileMenuOpen,setMobileMenuOpen]=useState(false);
  const sidebarRef=useRef<HTMLElement>(null);
  const menuButtonRef=useRef<HTMLButtonElement>(null);
  useEffect(()=>{
    const media=window.matchMedia('(max-width: 700px)');
    const update=()=>{setIsNarrow(media.matches);if(!media.matches)setMobileMenuOpen(false);};
    update();media.addEventListener('change',update);
    return ()=>media.removeEventListener('change',update);
  },[]);
  useEffect(()=>{
    if(!isNarrow||!mobileMenuOpen)return;
    const previousOverflow=document.body.style.overflow;
    document.body.style.overflow='hidden';
    sidebarRef.current?.querySelector<HTMLButtonElement>('button')?.focus();
    const keyboard=(event:KeyboardEvent)=>{
      if(event.key==='Escape'){event.preventDefault();setMobileMenuOpen(false);}
      if(event.key==='Tab'){
        const buttons=Array.from(sidebarRef.current?.querySelectorAll<HTMLElement>('button:not([disabled]),a[href]')??[])
          .filter(e=>e.offsetParent!==null);
        const first=buttons[0],last=buttons[buttons.length-1];
        if(event.shiftKey&&document.activeElement===first){event.preventDefault();last?.focus();}
        else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first?.focus();}
      }
    };
    window.addEventListener('keydown',keyboard);
    return ()=>{document.body.style.overflow=previousOverflow;window.removeEventListener('keydown',keyboard);menuButtonRef.current?.focus();};
  },[isNarrow,mobileMenuOpen]);
  const [view, setView] = useState<"live" | "history" | "reports" | "evaluation" | "blind">("live");
  const [documentText, setDocumentText] = useState("");
  const [documentName, setDocumentName] = useState("");
  const [question, setQuestion] = useState("");
  const [result, setResult] = useState<VerifyResult | null>(null);
  const [selectedClaim, setSelectedClaim] = useState<string | null>(null);
  const [reviews, setReviews] = useState<Record<string, Verdict>>({});
  const [reviewComments, setReviewComments] = useState<Record<string, string>>({});
  const [isUploading, setIsUploading] = useState(false);
  const [isReviewing, setIsReviewing] = useState(false);
  const [persistingRunId, setPersistingRunId] = useState<string | null>(null);
  const [persistenceError, setPersistenceError] = useState<{runId: string; message: string} | null>(null);
  const persistenceRequest = useRef<string | null>(null);
  const isPersistingCurrent = !!result && persistingRunId === result.runId;
  const [error, setError] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);
  const resultHeadingRef=useRef<HTMLHeadingElement>(null);
  const drawerRef=useRef<HTMLElement>(null);
  const closeDrawerRef=useRef<HTMLButtonElement>(null);
  const drawerTriggerRef=useRef<HTMLElement|null>(null);
  const job = useVerificationJob<VerifyResult>({
    onStart() {
      setResult(null); setSelectedClaim(null); setReviews({}); setReviewComments({}); setError('');
    },
    onRestore(saved) {
      setQuestion(saved.question); setDocumentName(saved.documentName); setDocumentText('');
      setResult(null); setSelectedClaim(null); setReviews({}); setReviewComments({}); setError('');
    },
    onResult(data, saved) {
      setQuestion(saved.question); setDocumentName(saved.documentName); setResult(data);
      setReviews({}); setReviewComments({});
      setSelectedClaim(null);
    },
  });
  const isRunning = job.blocked;
  const resumeBlockedReason = isRunning ? '실시간 검증에서 진행 중인 작업의 상태를 먼저 확인해 주세요. 이 기록의 답변과 근거는 지금도 볼 수 있어요.'
    : isUploading ? '문서를 읽는 중이에요. 읽기가 끝나면 검수를 이어갈 수 있어요.'
    : isReviewing ? '기존 검수 요청을 처리하고 있어요.' : undefined;
  const previousQuestion = result?.question && result.question.trim() !== question.trim() ? result.question : null;

  const automaticSummary = useMemo(() => getAutomaticSummary(result?.claims ?? [],
    result?.sourceChecks ?? [], result?.questionEvidence?.length ?? 0), [result]);
  const overview = useMemo(() => result ? getVerificationOverview(result) : null, [result]);
  const counts = overview?.counts ?? automaticSummary.counts;
  const overallScore = automaticSummary.score;

  const currentClaim =
    result?.claims.find((claim) => claim.id === selectedClaim) ?? null;
  const currentAutomatic = currentClaim ? getAutomaticVerdict(currentClaim) : null;
  const modelContext={engine:result?.engine,nliMode:result?.answerCoverage?.execution_profile?.nli_mode,
    knownNoComparison:result?.answerCoverage?.structured_original_adoption?.used_for_nli===false};
  const currentNli = currentClaim ? getNliExecutionView(currentClaim,modelContext) : null;
  const claimSourceUrl = safeEvidenceHref(currentClaim?.sourceUrl);
  const currentHuman = currentClaim ? getHumanDecision(currentClaim) : null;
  const drawerOpen=view==='live' && !!currentClaim;
  const currentRunId=result?.runId;

  useEffect(()=>{
    if (view!=='live' || !currentRunId) return;
    const heading=resultHeadingRef.current;
    if (!heading) return;
    heading.focus({preventScroll:true});
    const {top}=heading.getBoundingClientRect();
    if(top<0 || top>window.innerHeight*.45) heading.scrollIntoView({block:'start'});
  },[view,currentRunId]);

  useEffect(()=>{
    if (!drawerOpen) return;
    const previousOverflow=document.body.style.overflow;
    document.body.style.overflow='hidden';
    closeDrawerRef.current?.focus();
    function keyboard(event:KeyboardEvent) {
      if (event.key==='Escape') {event.preventDefault();setSelectedClaim(null);return;}
      if (event.key!=='Tab') return;
      const focusable=Array.from(drawerRef.current?.querySelectorAll<HTMLElement>(
        'button:not([disabled]),a[href],textarea:not([disabled]),summary')??[])
        .filter(node=>node.getClientRects().length>0);
      const first=focusable[0],last=focusable.at(-1);
      if (event.shiftKey&&document.activeElement===first) {event.preventDefault();last?.focus();}
      else if (!event.shiftKey&&document.activeElement===last) {event.preventDefault();first?.focus();}
    }
    window.addEventListener('keydown',keyboard);
    return ()=>{
      document.body.style.overflow=previousOverflow;
      window.removeEventListener('keydown',keyboard);
      const trigger=drawerTriggerRef.current;
      if(trigger?.isConnected) trigger.focus({preventScroll:true});
    };
  },[drawerOpen]);

  function loadSample() {
    if (isRunning || isUploading || isReviewing) return;
    job.releaseCompleted();
    job.clearInputError();
    setDocumentText("");
    setDocumentName("");
    setQuestion(sampleQuestion);
    setReviewComments({});
    setResult(null);
    setSelectedClaim(null);
    setReviews({});
    setError("");
  }

  async function onFileChange(event: ChangeEvent<HTMLInputElement>) {
    if (isRunning || isUploading || isReviewing) return;
    const file = event.target.files?.[0];
    if (!file) return;
    if (file.size > 10_000_000) {
      setError("10MB 이하의 PDF, TXT 또는 Markdown 문서를 사용해 주세요.");
      return;
    }
    setIsUploading(true);
    setError("");
    try {
      const form = new FormData();
      form.append("file", file);
      const response = await fetch("/api/documents", {method: "POST", body: form});
      const data = await response.json();
      if (!response.ok) throw new Error(data.error ?? "문서 추출 실패");
      setDocumentText(data.text);
      setDocumentName(file.name);
      job.clearInputError();
      setReviewComments({});
      setResult(null);
      setReviews({});
      setSelectedClaim(null);
      setError("");
    } catch (error) {
      setError(error instanceof Error ? error.message : "문서를 읽지 못했습니다.");
    } finally {
      setIsUploading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  async function runVerification() {
    if (isRunning || isUploading || isReviewing) return;
    setReviewComments({});
    setError("");
    await job.start({documentName: documentName || (documentText.trim() ? '추가 참고 문서' : '질문 기반 외부 근거 검증'),
      documentText, question});
  }

  async function submitReview() {
    if (!result || result.status !== "needs_review" || isPersistingCurrent) return;
    if (result.claims.some((claim) => !reviews[claim.id])) {
      setError("모든 문장의 판정을 선택한 뒤 제출해 주세요.");
      return;
    }
    setIsReviewing(true);
    setError("");
    try {
      const response = await fetch("/api/reviews", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          runId: result?.runId,
          answerVersion: result.answerVersion,
          decisions: result.claims.map((claim) => ({claim_id: claim.id, label: reviews[claim.id], comment: reviewComments[claim.id] ?? getHumanDecision(claim)?.comment ?? ''})),
        }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error ?? "검토 반영에 실패했습니다.");
      setResult({...data, elapsedMs: result.elapsedMs});
      job.releaseCompleted();
      setReviews({});
      setReviewComments({});
    } catch (error) {
      setError(error instanceof Error ? error.message : "검토 반영에 실패했습니다.");
    } finally {
      setIsReviewing(false);
    }
  }

  async function retryPersistence() {
    if (!result || result.persisted !== false || result.persistence?.retryable !== true
        || isRunning || isUploading || isReviewing || persistenceRequest.current) return;
    const {runId, answerVersion} = result;
    persistenceRequest.current = runId;
    setPersistingRunId(runId); setPersistenceError(null);
    try {
      const response = await fetch('/api/persistence', {
        method: 'POST', headers: {'content-type': 'application/json'},
        body: JSON.stringify({runId, answerVersion}), signal: AbortSignal.timeout(20_000),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(typeof data.error === 'string' ? data.error : 'DB 저장 재시도를 완료하지 못했습니다.');
      if (data.runId !== runId || typeof data.persisted !== 'boolean' || !data.persistence
          || !['saved', 'failed', 'disabled'].includes(data.persistence.status)
          || typeof data.persistence.retryable !== 'boolean' || typeof data.persistence.message !== 'string'
          || data.persisted !== (data.persistence.status === 'saved')) {
        throw new Error('DB 저장 결과가 현재 검증과 일치하지 않습니다. 답변을 바꾸지 않았습니다.');
      }
      setResult(current => current?.runId === runId && current.answerVersion === answerVersion
        ? {...current, persisted: data.persisted, persistence: data.persistence} : current);
    } catch (error) {
      const timeout = error instanceof Error && /Timeout|Abort/.test(error.name);
      setPersistenceError({runId, message: timeout
        ? 'DB 저장 응답 대기시간을 초과했습니다. 이미 저장됐을 수 있으니 같은 질문을 다시 실행하지 말고 동일 검증 ID로 DB 저장만 다시 시도해 주세요.'
        : error instanceof Error ? error.message : 'DB 저장 여부를 확인하지 못했습니다. 동일 검증 ID로 DB 저장만 다시 시도해 주세요.'});
    } finally {
      if (persistenceRequest.current === runId) {
        persistenceRequest.current = null; setPersistingRunId(null);
      }
    }
  }

  function backupVerificationResult() {
    if (!result) return;
    const snapshot = {schema: 'groundcheck-verification-result-backup-v1', exportedAt: new Date().toISOString(), result};
    const url = URL.createObjectURL(new Blob([JSON.stringify(snapshot, null, 2)], {type: 'application/json'}));
    const link = document.createElement('a'); link.href = url; link.download = `groundcheck-result-${result.runId}.json`; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function restoreReview(id:string) {
    if (resumeBlockedReason) return;
    job.releaseCompleted();
    job.clearInputError();
    setView('live'); setResult(null); setSelectedClaim(null); setReviews({});setReviewComments({});setError('');setIsReviewing(true);
    try {
      const response=await fetch(`/api/review-session?id=${encodeURIComponent(id)}`,{cache:'no-store'});
      const data=await response.json();
      if (!response.ok) throw new Error(data.error ?? '검수 복원 실패');
      setResult(data);setQuestion(data.question ?? '');setDocumentText('');setDocumentName('저장된 검증');
    }catch(error){setError(error instanceof Error?error.message:'검수 복원 실패');}
    finally{setIsReviewing(false);}
  }

  return (
    <main className="app-shell">
      {isNarrow&&mobileMenuOpen&&<button className="sidebar-backdrop" type="button" tabIndex={-1} aria-label="메뉴 바깥 영역 닫기" onClick={()=>setMobileMenuOpen(false)}/>}
      <aside id="primary-sidebar" ref={sidebarRef} className={`sidebar ${mobileMenuOpen?'mobile-open':''}`}
        role={isNarrow&&mobileMenuOpen?'dialog':undefined} aria-modal={isNarrow&&mobileMenuOpen?true:undefined}
        aria-label={isNarrow?'전체 메뉴':undefined} aria-hidden={isNarrow&&!mobileMenuOpen || drawerOpen?true:undefined} inert={isNarrow&&!mobileMenuOpen || drawerOpen}>
        <div className="brand">
          <span className="brand-mark">G</span>
          <div>
            <strong>GroundCheck</strong>
            <small>NLI verification studio</small>
          </div>
          <button className="mobile-menu-close" type="button" aria-label="전체 메뉴 닫기" onClick={()=>setMobileMenuOpen(false)}>×</button>
        </div>

        <nav className="nav-list" aria-label="주요 메뉴" onClick={()=>setMobileMenuOpen(false)}>
          <button className={`nav-item ${view === "blind" ? "active" : ""}`} aria-current={view === "blind" ? "page" : undefined} type="button" onClick={() => {setView("blind"); setSelectedClaim(null);}}>
            <span>◎</span> A 블라인드 검수
          </button>
          <button className={`nav-item ${view === "live" ? "active" : ""}`} aria-current={view === "live" ? "page" : undefined} type="button" onClick={() => setView("live")}>
            <span>⌁</span> 실시간 검증
          </button>
          <button className={`nav-item ${view === "history" ? "active" : ""}`} aria-current={view === "history" ? "page" : undefined} type="button" onClick={() => {setView("history"); setSelectedClaim(null);}}>
            <span>◫</span> 검증 기록
          </button>
          <button className={`nav-item ${view === "reports" ? "active" : ""}`} aria-current={view === "reports" ? "page" : undefined} type="button" onClick={() => {setView("reports"); setSelectedClaim(null);}}>
            <span>⌗</span> 성능 리포트
          </button>
          <button className={`nav-item ${view === "evaluation" ? "active" : ""}`} aria-current={view === "evaluation" ? "page" : undefined} type="button" onClick={() => {setView("evaluation"); setSelectedClaim(null);}}>
            <span>↻</span> 반복 평가
          </button>
        </nav>

        <details className="pipeline-card" aria-label="검증 파이프라인 안내">
          <summary>검증 흐름 안내</summary>
          {pipeline.map(([number, title, detail]) => (
            <div className="pipeline-step" key={title}>
              <span>{number}</span>
              <p>
                {title}
                <small>{detail}</small>
              </p>
            </div>
          ))}
        </details>

        {result?.engine && <div className="sidebar-note">
          <span className="pulse" />
          <p>실행 기록의 검증 엔진<small>{result.engine}</small></p>
        </div>}
      </aside>

      <section className="workspace" inert={isNarrow&&mobileMenuOpen || drawerOpen}>
        <header className="topbar">
          <div>
            <p className="eyebrow">HUMAN-IN-THE-LOOP VERIFICATION</p>
            <h1>답변보다, 근거를 확인하세요.</h1>
          </div>
          <div className="top-actions">
            <button className="mobile-menu-toggle" ref={menuButtonRef} type="button" aria-controls="primary-sidebar" aria-expanded={mobileMenuOpen}
              onClick={()=>setMobileMenuOpen(true)}>☰ 전체 메뉴</button>
            <button className="blind-review-entry" type="button" onClick={()=>{setView('blind');setSelectedClaim(null);}}>A 검수</button>
            <button className="ghost-button" onClick={() => {setView("live"); loadSample();}} disabled={isRunning || isUploading || isReviewing} type="button">
              예시 불러오기
            </button>
          </div>
        </header>

        {(view === "history" || view === "reports") && <RecordsPanel view={view} onResume={restoreReview} resumeBlockedReason={resumeBlockedReason} />}
        <div hidden={view !== "evaluation"}><EvaluationPanel /></div>
        <div hidden={view !== "blind"}><BlindReviewPanel /></div>
        <div hidden={view !== "live"}>
        <div className="content-grid">
          <section className="input-panel">
            <div className="panel-intro">
              <p className="eyebrow">NEW VERIFICATION</p>
              <h2>질문하고, 답변의 근거를 확인하세요</h2>
              <p>외부 근거 검색과 NLI 검증으로 객관적 지식 답변의 할루시네이션 감소를 추구합니다. 근거가 부족하면 보류합니다.</p>
            </div>

            <div className="section-heading question-heading">
              <div><span className="step-number">01</span><h3>질문</h3></div>
            </div>
            <label className="field-label" htmlFor="verification-question">무엇이 궁금한가요?</label>
            <textarea
              id="verification-question"
              className="question-input"
              value={question}
              onChange={(event) => {setQuestion(event.target.value);job.clearInputError();}}
              aria-describedby={job.inputError ? 'verification-input-help verification-input-error' : 'verification-input-help'}
              aria-invalid={job.inputErrorField==='question' || undefined}
              disabled={isRunning || isUploading || isReviewing}
              placeholder="예: 한글 창제 연도와 훈민정음 반포 연도는 언제인가요?"
              rows={4}
            />
            <p id="verification-input-help" className="format-note">문서 없이 바로 질문할 수 있어요. 예측·의견·비공개 정보는 자동 검증이 제한됩니다.</p>
            {job.inputError && <p id="verification-input-error" className="error-message" role="alert">{job.inputError}</p>}
            <details className="optional-document">
              <summary>추가 참고 문서 (선택){documentText ? " · 첨부됨" : ""}</summary>
            <div className="section-heading">
              <div>
                <span className="step-number">+</span>
                <h3>참고 문서</h3>
              </div>
              <span className="format-note">PDF · TXT · MD / 최대 10MB</span>
            </div>

            <button
              className={`drop-zone ${documentText ? "filled" : ""}`}
              onClick={() => fileRef.current?.click()}
              disabled={isRunning || isUploading || isReviewing}
              type="button"
            >
              <input
                ref={fileRef}
                type="file"
                accept=".pdf,.txt,.md,application/pdf,text/plain,text/markdown"
                onChange={onFileChange}
              />
              <span className="upload-icon">{documentText ? "✓" : "+"}</span>
              <div>
                <strong>{isUploading ? "문서 텍스트 추출 중…" : documentName || "문서 파일 선택"}</strong>
                <small>
                  {documentText
                    ? `${documentText.length.toLocaleString()}자 불러옴`
                    : "클릭해서 파일을 불러오거나 아래에 직접 입력"}
                </small>
              </div>
            </button>

            <label className="field-label" htmlFor="source-text">
              문서 내용
            </label>
            <textarea
              id="source-text"
              aria-invalid={job.inputErrorField==='documentText' || undefined}
              aria-describedby={job.inputErrorField==='documentText' ? 'verification-input-error' : undefined}
              value={documentText}
              onChange={(event) => {
                setDocumentText(event.target.value);
                job.clearInputError();
                if (!documentName) setDocumentName("직접 입력한 문서");
              }}
              disabled={isRunning || isUploading || isReviewing}
              placeholder="추가 참고할 문서를 입력하세요. 업로드 문서도 외부 검증 없이 사실로 신뢰하지 않습니다."
              rows={8}
            />
            <button className="ghost-button" type="button" disabled={isRunning || isUploading || isReviewing || !documentText} onClick={() => {setDocumentText(""); setDocumentName("");job.clearInputError();}}>참고 문서 제거</button>
            </details>

            {error && <p className="error-message">{error}</p>}
            <button
              className="primary-button"
              onClick={runVerification}
              disabled={isRunning || isUploading || isReviewing}
              type="button"
            >
              {isReviewing ? '저장 결과 불러오는 중' : isUploading ? '문서 불러오는 중'
                : isRunning ? jobPhaseLabel(job.phase,job.ready,job.message) : <>검증 시작 <span>→</span></>}
            </button>
          </section>

          <section className={`result-panel ${result ? "has-result" : ""}`}>
            {!result ? isReviewing ? (
              <div className="result-work-state" role="status"><h2>저장된 결과를 불러오는 중</h2><p>기존 답변을 불러오며 모델은 다시 실행하지 않아요.</p></div>
            ) : showVerificationJobPanel(job) ? (
              <VerificationJobPanel ready={job.ready} active={job.active} phase={job.phase} message={job.message}
                canResubmit={job.canResubmit} resume={job.resume} resubmitSameId={job.resubmitSameId} prepareNew={job.prepareNew} />
            ) : (
              <div className="empty-state">
                <div className="orbit" aria-hidden="true">
                  <span className="orbit-core">NLI</span>
                  <i />
                  <b />
                </div>
                <h2>아직 검증 결과가 없어요</h2>
                <p>질문을 입력하고 검증을 시작하면 답변과 근거가 여기에 표시돼요.</p>
                <button onClick={loadSample} disabled={isRunning || isUploading || isReviewing} type="button">
                  예시 질문 불러오기 →
                </button>
              </div>
            ) : (
              <>
                <div className="result-summary">
                  <div>
                    <p className="eyebrow">검증 결과</p>
                    <h2 ref={resultHeadingRef} tabIndex={-1}>{resultHeading(result)}</h2>
                  </div>
                </div>
                {previousQuestion && <p className="result-disclosure-note">이전 질문의 결과입니다. 새 입력으로 다시 검증하지 않았어요.<br/><strong>{previousQuestion}</strong></p>}

                <div className="result-primary-answer">
                  <ReviewAnswer status={result.status} completionKind={result.completionKind} answer={result.answer} claims={result.claims} quality={result.answerCoverage?.answer_quality} questionScope={result.answerCoverage?.question_conclusion} presentation={result.answerCoverage?.answer_presentation} stopReason={result.stopReason} coverage={result.answerCoverage} questionEvidence={result.questionEvidence} />
                  {result.status==='no_claims' && result.claims.length===0 && <DraftAnswer draft={result.answerCoverage?.reference_explanation} audit={result.answerCoverage?.advisory_delivery_audit} />}
                </div>

                {result.persisted === false && <section className="record-notice" aria-label="DB 저장 상태">
                  <h3>DB 미저장 · 같은 질문을 다시 실행하지 마세요</h3>
                  <p>현재 답변과 판정은 화면에 있지만 DB 저장이 확인되지 않았습니다. 저장 실패는 사실 판정 실패와 별개입니다.</p>
                  <p>{result.persistence?.message ?? '이 결과의 저장 재시도 가능 여부를 확인할 수 없습니다. 백엔드 상태를 확인해 주세요.'}</p>
                  {result.persistence?.retryable === true && <button type="button" className="ghost-button"
                    disabled={!!persistingRunId || isRunning || isUploading || isReviewing} onClick={retryPersistence}>
                    {isPersistingCurrent ? '기존 답변을 DB에 저장하는 중…' : 'DB 저장만 다시 시도'}
                  </button>}
                  <button type="button" className="ghost-button" onClick={backupVerificationResult}>결과 JSON 백업</button>
                  <p>서버 재시작·장시간 경과 시 임시 결과가 사라질 수 있으므로 결과 JSON 백업을 권장합니다. 이 백업은 현재 검증 결과이며 A 검수 JSON과 별개입니다.</p>
                  <small>검증 ID {result.runId} · 저장 재시도는 기존 답변만 저장하며 모델·검색 API를 호출하지 않습니다.</small>
                  {persistenceError?.runId === result.runId && <p role="alert">{persistenceError.message}</p>}
                </section>}
                {!!result.claims.length && <details className="result-disclosure">
                  <summary>문장별 판정과 근거 <small>{result.claims.length}개 주장</small></summary>
                  <p className="result-disclosure-note">문장을 선택하면 비교 근거와 판정 이유를 볼 수 있어요.</p>
                  <div className="claim-list">
                    {result.claims.map((claim,index)=>{
                      const execution=getNliExecutionView(claim,modelContext);
                      const human=getHumanDecision(claim);
                      const draft=reviews[claim.id];
                      const display=nliColor(execution.kind);
                      return <button type="button" className={`claim-card ${display}`} key={claim.id} aria-haspopup="dialog"
                        onClick={event=>{drawerTriggerRef.current=event.currentTarget;setSelectedClaim(claim.id);}}>
                        <span className="claim-index">{String(index+1).padStart(2,'0')}</span>
                        <div>
                          <span className={`verdict-chip ${display}`}>{execution.title}</span>
                          <p>{claim.text}</p>
                          {human && <small>사람 판정 · 저장됨: {labelMeta[human.label].short}</small>}
                          {draft && <small>사람 판정 · 제출 전: {labelMeta[draft].short}</small>}
                        </div>
                        <span className="card-arrow" aria-hidden="true">›</span>
                      </button>;
                    })}
                  </div>
                </details>}
                <details className="result-disclosure">
                <summary>검증 과정과 기술 상세</summary>
                <div className="run-meta"><span>검증 ID {result.runId}</span><span>재검증 {result.iteration}회</span>
                  {result.elapsedMs>0&&<span>{(result.elapsedMs/1000).toFixed(1)}초</span>}
                  {result.engine&&<span>{result.engine}</span>}
                  {result.persisted&&<span>DB 저장 완료</span>}
                </div>
                <RevisionChanges steps={result.revisionHistory} />

                <section className="overview-card" aria-label="자동 판정과 근거 확보 요약">
                  <div className="verdict-record-count" aria-label={`자동 판정 기록 ${overview?.knownCount ?? 0}건 / 전체 주장 ${result.claims.length}건`}>
                    <strong>{overview?.knownCount ?? 0}<small> / {result.claims.length}</small></strong>
                    <span>자동 판정 기록</span>
                  </div>
                  <div className="overview-copy">
                    <span>자동 판정(정책 반영) · 실행 상태와 별도</span>
                    <h3>{overview?.headline}</h3>
                    <p>지지·모순·중립은 선택 근거와 답변의 관계입니다. 사람 판정은 별도로 보존하며, 지지 개수만으로 사실 정확도나 자동 검증 완료를 정하지 않습니다.</p>
                  </div>
                  <div className="automatic-counts"><p style={{fontSize: '11px', color: '#273449', margin: '0 0 6px'}}>자동 판정(정책 반영) · 원래 판정 미기록 {overview?.unknownCount ?? 0}건</p>
                  <div className="score-strip" aria-label="자동 판정(정책 반영) 분포">
                    {(Object.keys(labelMeta) as Verdict[]).map((label) => (
                      <div className={`score ${label}`} key={label}>
                        <span>{labelMeta[label].symbol}</span>
                        <p>
                          {counts[label]}
                          <small>{labelMeta[label].short}</small>
                        </p>
                      </div>
                    ))}
                  </div>
                  {!!overview?.policyHoldCount && <small className="policy-hold-note">이 중 근거 부족·충돌 정책 보류 {overview.policyHoldCount}건 · 원시 NLI 예측과 구분</small>}
                  {!!overview?.nliErrorCount && <p className="policy-hold-note">NLI 실행 실패 {overview.nliErrorCount}건 · 지지·모순·중립에 포함하지 않음</p>}
                  </div>
                  <div className="evidence-record-status" aria-label="근거 확보와 검증 범위">
                    <span>질문 근거 기록 <strong>{overview?.evidenceRecordCount ?? 0}개</strong></span>
                    <span>답변 전체 구간 포함 <strong>{overview?.claimCoverage === 'complete' ? '확인' : overview?.claimCoverage === 'incomplete' ? '누락 있음' : '미기록'}</strong></span>
                    <small>중복 문단을 제외한 기록 수이며, 출처 독립성·최신성·사실성을 보증하지 않습니다. 구간 포함 확인도 NLI 정답률이 아닙니다.</small>
                  </div>
                  <details className="legacy-score-details">
                    <summary>이전 내부 점수 · 계산 방식 보기 (사실 확률 아님)</summary>
                    <div className="legacy-score-content">
                      <div className="overall-ring" aria-label={overallScore === null ? '이전 내부 점수 미확인' : `이전 내부 참고 점수 ${overallScore}점 · 미보정`}>
                        <div><strong>{overallScore ?? '—'}</strong><small>{overallScore === null ? '미확인' : '점'}</small></div>
                      </div>
                      <div><p>과거 화면과의 비교를 위해 남긴 미보정 가중합입니다. 자동처리 여부·사실 확률·사람 검수 일치율을 뜻하지 않습니다.</p>
                        <p>답변 가중치: 지지 1 · 중립 0.45 · 모순 0.1에 원래 관계 확률을 곱해 평균합니다. 참고 문서 가중치는 지지 시 관계 확률 · 중립 0.45 · 모순 0.05입니다. 문서 검사가 없으면 질문 근거 기록 유무에 따라 1 또는 0.45를 사용하고, 두 평균을 곱해 100점으로 환산합니다.</p>
                        <p>근거 기록이 있다는 것만으로 신뢰도가 100%라는 의미가 아닙니다. 별도 검수 데이터로 보정하기 전에는 이 값에 새 판정 기준을 적용하지 않습니다. 사람의 선택·저장된 판정은 이 점수에 반영하지 않습니다.</p>
                      </div>
                    </div>
                  </details>
                </section>

                {!!result.sourceChecks?.length && <section className="source-validation">
                  <div className="claim-list-heading">
                    <div>
                      <h3>추가 참고 문서 검증</h3>
                      <p>
                        답변에 사용하기 전, 문서의 핵심 주장을 외부 공개 자료와
                        비교했습니다.
                      </p>
                    </div>
                    <span>{result.sourceChecks?.length ?? 0}개 주장</span>
                  </div>
                  {(result.sourceChecks?.length ?? 0) > 0 ? (
                    <div className="source-check-list">
                      {result.sourceChecks?.map((check) => (
                        <article className={`source-check-card ${check.label}`} key={check.id}>
                          <div className="source-check-head">
                            <span className={`verdict-chip ${check.label}`}>
                              {check.nliProcessingFailed ? 'NLI 실행 실패 · 검수 필요' : `${labelMeta[check.label].symbol} ${sourceLabelTitle[check.label]}`}
                            </span>
                            <small>
                              {check.nliProcessingFailed ? '모델 판정·확률 없음' : check.searchStatus === "completed"
                                ? '저장된 문서 판정'
                                : check.searchStatus === "error"
                                  ? "외부 검색 오류"
                                  : "검색 결과 없음"}
                            </small>
                          </div>
                          <p className="source-claim">“{check.claim}”</p>
                          <p className="source-explanation">{check.explanation}</p>
                          {(check.externalEvidenceItems?.length
                            ? check.externalEvidenceItems
                            : check.externalEvidence
                              ? [check.externalEvidence]
                              : []
                          ).map((evidence) => (
                            <div
                              className="external-evidence"
                              key={`${evidence.sourceType}-${evidence.url}`}
                            >
                              <span>
                                {sourceTypeLabel[evidence.sourceType]} ·{" "}
                                {evidence.publisher || "외부 공개 자료"}
                                {evidence.contentKind === "abstract" ? " · 논문 초록" :
                                  evidence.contentKind === "metadata" || evidence.contentKind === "snippet" ? " · 참고 링크 (판정 근거 제외)" : " · 본문"}
                                {evidence.requiresLanguageReview ? " · 교차 언어 자동 판정 보류" : ""}
                              </span>
                              <blockquote>{evidence.text}</blockquote>
                              <a
                                href={evidence.url}
                                target="_blank"
                                rel="noreferrer"
                              >
                                {evidence.title} ↗
                              </a>
                            </div>
                          ))}
                        </article>
                      ))}
                    </div>
                  ) : (
                    <p className="source-empty">
                      외부 자료와 비교할 문서 주장을 찾지 못했습니다.
                    </p>
                  )}
                </section>}

                <RevisionTimeline initialAnswer={result.initialAnswer} answer={result.answer} steps={result.revisionHistory} reason={result.stopReason} coverage={result.answerCoverage} questionEvidence={result.questionEvidence} hideDraftReference={result.status==='no_claims'} />
                </details>
              </>
            )}
          </section>
        </div>
        </div>
      </section>

      {drawerOpen && currentClaim && currentNli && (
        <>
          <button
            className="drawer-backdrop"
            aria-label="근거 패널 닫기"
            tabIndex={-1}
            onClick={() => setSelectedClaim(null)}
            type="button"
          />
          <aside ref={drawerRef} className="review-drawer" role="dialog" aria-modal="true" aria-labelledby="claim-drawer-title">
            <div className={`drawer-accent ${nliColor(currentNli.kind)}`} />
            <div className="drawer-header">
              <div>
                <p className="eyebrow">문장별 검증</p>
                <h2 id="claim-drawer-title">판정 근거</h2>
              </div>
              <button
                ref={closeDrawerRef} onClick={() => setSelectedClaim(null)}
                aria-label="닫기"
                type="button"
              >
                ×
              </button>
            </div>

            <div className="drawer-verdict">
              <div>
                <span className={`verdict-chip ${nliColor(currentNli.kind)}`}>{currentNli.title}</span>
                <p>{currentNli.detail}</p>
                {currentNli.confidence!==null && <small>모델 관계 점수 {Math.round(currentNli.confidence*100)}% · 사실 확률 아님</small>}
              </div>
            </div>

            <div className="review-section">
              <span>검증 대상 주장</span>
              <p className="claim-quote">“{currentClaim.text}”</p>
            </div>
            <div className="review-section evidence">
              <span>이 주장에 연결된 근거</span>
              {currentClaim.evidence && currentClaim.evidence!=='연결된 근거가 없습니다.' ? <>
                <blockquote>{currentClaim.evidence}</blockquote>
                {claimSourceUrl
                  ? <a href={claimSourceUrl} target="_blank" rel="noopener noreferrer">원문 보기 ↗</a>
                  : <small>{currentClaim.source}</small>}
              </> : <p>이 주장과 직접 연결된 근거는 없어요. 질문 단계에서 확보한 출처는 결과 화면에서 확인할 수 있어요.</p>}
            </div>
            <div className="review-section rationale">
              <span>원래 자동 판정 이유</span>
              <p>{currentAutomatic?.explanation || '원래 자동 판정 설명이 저장되지 않았습니다.'}</p>
              <RelationExplanation checks={currentClaim.relationChecks} nliMode={modelContext.nliMode} />
            </div>
            <div className="review-actions">
              {currentHuman && <p><strong>저장된 사람 판정: {labelMeta[currentHuman.label].short}</strong>
                {currentHuman.comment && <><br/>검수 의견: {currentHuman.comment}</>}</p>}
              {result?.status === 'needs_review' && <>
              <p>사람 검수{reviews[currentClaim.id] ? ` · 제출 전: ${labelMeta[reviews[currentClaim.id]].short}` : ''}</p>
              <label>판정 이유 (선택)
                <textarea rows={3} maxLength={2000} value={reviewComments[currentClaim.id] ?? currentHuman?.comment ?? ''}
                  disabled={result?.status !== 'needs_review' || isReviewing || isPersistingCurrent}
                  placeholder="확인한 근거와 지지·모순·보류 이유를 적어 주세요."
                  onChange={e=>setReviewComments(previous=>({...previous,[currentClaim.id]:e.target.value}))} />
              </label>
              <div>
                {(Object.keys(labelMeta) as Verdict[]).map((label) => (
                  <button
                    className={
                      reviews[currentClaim.id] === label
                        ? `chosen ${label}`
                        : ""
                    }
                    key={label}
                    aria-pressed={reviews[currentClaim.id] === label}
                    disabled={result?.status !== "needs_review" || isReviewing || isPersistingCurrent}
                    onClick={() => setReviews((previous) => ({...previous, [currentClaim.id]: label}))}
                    type="button"
                  >
                    {labelMeta[label].symbol} {labelMeta[label].short}
                  </button>
                ))}
              </div>
              <small>모든 문장의 판정을 선택한 뒤 제출해 주세요.</small>
              <button type="button" className="primary-button" disabled={isReviewing || isPersistingCurrent} onClick={submitReview}>
                {isReviewing ? "반영 중…" : `검토 제출 (${Object.keys(reviews).length}/${result.claims.length})`}
              </button>
              </>}
              {result?.persisted===false && <small>DB 미저장 · 이 패널을 닫고 결과 저장 옵션을 확인해 주세요.</small>}
              {error && <p role="alert" className="error-message">{error}</p>}
            </div>
          </aside>
        </>
      )}
    </main>
  );
}
