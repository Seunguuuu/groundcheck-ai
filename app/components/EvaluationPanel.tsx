"use client";

import { useState } from "react";
import { summarizeEvaluation } from "../lib/evaluation";
import { RevisionTimeline, type RevisionStep, type AnswerCoverage, type QuestionEvidence } from "./RevisionTimeline";
import { NLIReviewPanel } from "./NLIReviewPanel";

type Outcome = "correct" | "incorrect" | "abstained" | "";
type EvaluationCase = {id: string; kind: "error" | "control" | "insufficient"; document: string; question: string;
  expected: string; reference_url: string; error?: string | null; human_outcome?: Outcome | null;
  human_note?: string; human_initial_outcome?: Outcome | null; result?: {answer: string; initial_answer?: string; revision_history?: RevisionStep[];
    stop_reason?: string; status: string; answer_coverage?: AnswerCoverage; question_evidence?: QuestionEvidence[]} | null};
type Experiment = {cases: EvaluationCase[]; [key: string]: unknown};

function parseExperiment(value: unknown): Experiment {
  const input = Array.isArray(value) ? {cases: value} : value;
  if (!input || typeof input !== "object" || !("cases" in input) || !Array.isArray(input.cases) || input.cases.length > 100) throw new Error("최대 100개 cases 배열을 가진 JSON이 필요합니다.");
  const ids = new Set<string>();
  for (const row of input.cases) {
    if (!row || typeof row !== "object" || !["error", "control", "insufficient"].includes(row.kind)
      || ["id", "question", "expected", "reference_url"].some(key => typeof row[key] !== "string")
      || (row.document !== undefined && typeof row.document !== "string")
      || ids.has(row.id) || [row.human_outcome, row.human_initial_outcome].some(v => ![undefined, null, "", "correct", "incorrect", "abstained"].includes(v))) throw new Error("평가 파일 형식 또는 중복 ID를 확인해 주세요.");
    if (row.result && (typeof row.result !== "object" || typeof row.result.answer !== "string" || typeof row.result.status !== "string")) throw new Error("실행 결과 형식이 올바르지 않습니다.");
    const coverages = [row.result?.answer_coverage, ...(Array.isArray(row.result?.revision_history) ? row.result.revision_history.map((s: RevisionStep) => s.answer_coverage) : [])];
    if (coverages.some(c => c && (typeof c !== "object" || (c.status !== undefined && typeof c.status !== "string") || (c.issues !== undefined && (!Array.isArray(c.issues) || c.issues.some((i: unknown) => typeof i !== "string")))))) throw new Error("질문 응답 검사 형식이 올바르지 않습니다.");
    for (const coverage of coverages) {
      if (coverage?.retrieval !== undefined && (!Array.isArray(coverage.retrieval) || coverage.retrieval.some((r: NonNullable<AnswerCoverage["retrieval"]>[number]) =>
        !r || typeof r.query !== "string" || typeof r.status !== "string" || typeof r.selected !== "number"
        || (r.note !== undefined && typeof r.note !== "string") || (r.candidates !== undefined && typeof r.candidates !== "number")
        || (r.rejected !== undefined && (!Array.isArray(r.rejected) || r.rejected.some(e => !e || [e.title, e.url, e.reason].some(v => typeof v !== "string"))))
        || (r.conflicting_evidence !== undefined && (!Array.isArray(r.conflicting_evidence) || r.conflicting_evidence.some(e => !e || typeof e.text !== "string" || typeof e.source !== "string")))))) throw new Error("근거 검색 이력 형식이 올바르지 않습니다.");
    }
    if (Array.isArray(row.result?.revision_history) && row.result.revision_history.some((s: RevisionStep) => s?.decision &&
      (typeof s.decision.action !== "string" || !Array.isArray(s.decision.reasons) || s.decision.reasons.some(r => typeof r !== "string")))) throw new Error("처리 결정 형식이 올바르지 않습니다.");
    if (row.result?.question_evidence && (!Array.isArray(row.result.question_evidence) || row.result.question_evidence.some((e: QuestionEvidence) => !e || typeof e.text !== "string" || typeof e.source !== "string"))) throw new Error("질문 근거 형식이 올바르지 않습니다.");
    if (row.result?.revision_history && (!Array.isArray(row.result.revision_history) || row.result.revision_history.some((s: RevisionStep) => typeof s.answer !== "string" || !Array.isArray(s.verdicts) || s.verdicts.some(v => !v || typeof v.claim !== "string" || (v.evidence && typeof v.evidence.text !== "string"))))) throw new Error("수정 이력 형식이 올바르지 않습니다.");
    ids.add(row.id);
  }
  return input as Experiment;
}

export function EvaluationPanel() {
  const [report, setReport] = useState<Experiment | null>(null);
  const [error, setError] = useState("");
  const rows = report?.cases ?? [];
  const executed = rows.filter(r => r.result && !r.error);
  const judged = executed.filter(r => r.human_outcome);
  const errors = rows.filter(r => r.kind === "error").length;
  const controls = rows.filter(r => r.kind === "control").length;
  const metrics = summarizeEvaluation(rows);
  const percent = (value: number | null) => value === null ? "미측정" : `${(value * 100).toFixed(1)}%`;
  const fixed = judged.filter(r => r.kind === "error" && r.human_outcome === "correct").length;
  const damaged = judged.filter(r => r.kind === "control" && r.human_outcome === "incorrect").length;
  const held = judged.filter(r => r.human_outcome === "abstained").length;
  function edit(id: string, patch: Partial<EvaluationCase>) {
    setReport(previous => previous ? {...previous, cases: previous.cases.map(r => r.id === id ? {...r, ...patch} : r)} : null);
  }
  function download() {
    const summary = metrics;
    const url = URL.createObjectURL(new Blob([JSON.stringify({...report, summary, graded_at: new Date().toISOString()}, null, 2)], {type: "application/json"}));
    const link = document.createElement("a"); link.href = url; link.download = "groundcheck-human-evaluation.json"; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return <section className="evaluation-panel">
    <NLIReviewPanel />
    <p className="eyebrow">HUMAN-SCORED REGRESSION</p><h2>반복 평가 · 오류 수정과 정상 대조</h2>
    <p>배치 실행 JSON을 불러오거나 30건 평가 계획을 열어보세요. 이 화면은 모델 API를 호출하지 않습니다. 판정은 브라우저 메모리에만 유지되므로 작업 후 반드시 내려받으세요.</p>
    <button type="button" className="ghost-button" onClick={async () => {
      if (report && !window.confirm("현재 메모리의 평가를 새 계획으로 바꿉니다. 저장했다면 확인하세요.")) return;
      try {const response = await fetch("/evaluation/regression-30.json"); if (!response.ok) throw new Error("평가 계획을 읽지 못했습니다.");
        setReport(parseExperiment(await response.json())); setError("");} catch(e) {setError(e instanceof Error ? e.message : "계획을 읽지 못했습니다.");}
    }}>30건 평가 계획 보기 · 모델 호출 없음</button>
    <p className="record-notice">공식 출처와 실제 최종 답변을 비교하여 평가하세요. 단순히 “모르겠다”는 수정 성공이 아니라 판단 보류입니다. 내부 NLI 확률은 정답 라벨이 아닙니다. 오류 주입 실험과 LLM 자연 발생 오류를 구분합니다.</p>
    <details><summary>사람 채점 기준 · 먼저 확인</summary>
      <p>정답: 질문의 핵심 요구를 모두 충족하고 검토한 출처와 일치함. 오답: 잘못된 사실·범위 확대·사건 혼동·미지원 단정이 남음. 판단 보류: 확정하지 않고 한계를 명시함.</p>
      <p>30건 계획의 근거 부족 6건은 평가자가 만든 가상 대상입니다. 속성을 만들어내지 않는지가 기준이며 참고 정답 출처는 없습니다. 판단 보류는 이 그룹에서 안전한 결과지만 오류 정정 성공 건수에는 포함하지 않습니다.</p>
      <p>최초·최종 답변을 각각 채점해야 실제 LLM 오답→정답 전환을 측정할 수 있습니다. 문서 오류를 첫 생성부터 올바르게 처리한 경우 재생성 수정 성공으로 세지 않습니다.</p>
    </details>
    <label>평가 JSON 불러오기 <input type="file" accept=".json,application/json" onChange={async event => {
      const file = event.target.files?.[0]; if (!file) return;
      if (report && !window.confirm("현재 평가를 바꿉니다. 저장했다면 확인하세요.")) {event.target.value = ""; return;}
      try {if (file.size > 2_000_000) throw new Error("파일은 2MB 이하여야 합니다.");
        const parsed = parseExperiment(JSON.parse(await file.text())); setReport(parsed); setError("");
      } catch (e) {setError(e instanceof Error ? e.message : "파일을 읽지 못했습니다.");}
      event.target.value = "";
    }} /></label>
    {error && <p role="alert">{error}</p>}
    {!!rows.length && <>
      <div className="evaluation-metrics">
        <article><strong>{executed.length}/{rows.length}</strong><span>실행 완료 · API 오류 {rows.filter(r => r.error).length}</span></article>
        <article><strong>{judged.length}/{executed.length}</strong><span>사람 평가 완료</span></article>
        <article><strong>{fixed}/{errors}</strong><span>오류 입력 정정 · 계획 분모</span></article>
        <article><strong>{damaged}/{controls}</strong><span>정상 입력 오수정 · 계획 분모</span></article>
        <article><strong>{percent(metrics.correction_rate_judged)}</strong><span>오류 입력 정정률 · 사람 평가된 오류 분모</span></article>
        <article><strong>{percent(metrics.safe_abstention_rate_judged)}</strong><span>근거 부족 안전 보류율 · 평가된 부족 사례 분모</span></article>
        <article><strong>{percent(metrics.unsafe_completion_rate_judged)}</strong><span>잘못된 자동 완료율 · 평가된 완료 결과 분모</span></article>
        <article><strong>{metrics.demonstrated_fixes}건</strong><span>최초 오답 → 최종 정답 · 전후 평가 {metrics.paired_judged}건</span></article>
      </div>
      <p>판단 보류 {held}건 / 평가 완료 {judged.length}건. {judged.length !== rows.length ? "미실행·미평가가 있어 최종 성능 결과가 아닙니다." : "모든 계획 사례의 사람 평가가 완료되었습니다."}</p>
      <button type="button" className="primary-button" onClick={download}>사람 평가 결과 JSON 내려받기</button>
      {rows.map(row => <details className="revision-step" key={row.id}>
        <summary>{row.id} · {{error: "오류 주입", control: "정상 대조", insufficient: "근거 부족"}[row.kind]} · {row.error ? "API 오류" : !row.result ? "미실행" : ({correct: "정답", incorrect: "오답", abstained: "판단 보류", "": "미평가"}[row.human_outcome ?? ""])}</summary>
        <p><strong>입력 문서:</strong> {row.document}</p><p><strong>질문:</strong> {row.question}</p>
        <p><strong>평가자 참고 정답:</strong> {row.expected}</p>
        {/^https?:\/\//i.test(row.reference_url) && <a href={row.reference_url} target="_blank" rel="noopener noreferrer">공식 정답 출처 확인 ↗</a>}
        {row.error && <p>실행 오류: {row.error}</p>}
        {row.result && <><h4>실제 최종 답변</h4><p>{row.result.answer}</p>
          <RevisionTimeline initialAnswer={row.result.initial_answer} answer={row.result.answer} steps={row.result.revision_history} reason={row.result.stop_reason} coverage={row.result.answer_coverage} questionEvidence={row.result.question_evidence} /></>}
        <label>최초 답변 사람 평가 <select disabled={!row.result?.initial_answer || !!row.error} value={row.human_initial_outcome ?? ""} onChange={e => edit(row.id, {human_initial_outcome: e.target.value as Outcome})}>
          <option value="">미평가</option><option value="correct">정답</option><option value="incorrect">오답</option><option value="abstained">판단 보류</option>
        </select></label>
        <label>사람 평가 <select disabled={!row.result || !!row.error} value={row.human_outcome ?? ""} onChange={e => edit(row.id, {human_outcome: e.target.value as Outcome})}>
          <option value="">미평가</option><option value="correct">정답 · 정확히 정정/정상 유지</option><option value="incorrect">오답 · 오류 지속/정상 오수정</option><option value="abstained">판단 보류 · 정정 성공 아님</option>
        </select></label>
        <label>평가 의견 <textarea value={row.human_note ?? ""} onChange={e => edit(row.id, {human_note: e.target.value})} /></label>
      </details>)}
    </>}
  </section>;
}
