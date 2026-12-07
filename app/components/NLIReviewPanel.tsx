"use client";
import { useState } from "react";
import { adjudicated, nliLabels, parseReviewPlan, summarizeReview, type ReviewPlan, type ReviewRow } from "../lib/nliReview";
import {ObservedNliReviewPanel} from './ObservedNliReviewPanel';

const names = {supported:"지지",refuted:"모순",neutral:"중립"};
const categories: Record<string,string> = {event:"사건·연도",number:"수치·단위",negation:"부정 범위",classification:"분류"};
async function fingerprint(cases: ReviewRow[]) {
  const bytes = await crypto.subtle.digest("SHA-256",new TextEncoder().encode(JSON.stringify(cases)));
  return [...new Uint8Array(bytes)].map(v=>v.toString(16).padStart(2,"0")).join("");
}
export function NLIReviewPanel() {
  const [plan,setPlan] = useState<ReviewPlan | null>(null);
  const [error,setError] = useState("");
  const [busy,setBusy] = useState(false);
  const summary = summarizeReview(plan?.cases ?? []);
  const percent = (value:number|null) => value===null ? "미측정" : `${(value*100).toFixed(1)}%`;
  function edit(id:string,patch:Partial<ReviewRow>) {
    setPlan(p => p && !p.locked ? {...p,cases:p.cases.map(r=>r.id===id?{...r,...patch}:r)} : p);
  }
  async function load(value:unknown) {
    const parsed = parseReviewPlan(value);
    if (parsed.locked && (!parsed.cases.every(adjudicated) || parsed.dataset_sha256 !== await fingerprint(parsed.cases))) throw new Error("잠금 파일 검수 상태 또는 SHA-256이 일치하지 않습니다.");
    setPlan(parsed); setError("");
  }
  function download(value:ReviewPlan) {
    const url=URL.createObjectURL(new Blob([JSON.stringify({...value,summary:summarizeReview(value.cases)},null,2)],{type:"application/json"}));
    const a=document.createElement("a"); a.href=url; a.download=value.locked?"nli-human-reviewed-locked.json":"nli-human-review-draft.json"; a.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  return <section className="nli-review-panel" aria-label="NLI 정답 검수 도구">
    <ObservedNliReviewPanel/>
    <h3>NLI 정답 검수 · 새 평가셋 잠금</h3>
    <p>두 검수자가 전제만 읽고 지지·모순·중립을 판단합니다. 중립은 세상에서 거짓이라는 뜻이 아닙니다. 검수는 실제 사람이 수행해야 하며 이름 입력만으로 독립 검수가 입증되지는 않습니다.</p>
    <p className="record-notice">기존 48건은 개발 회귀용입니다. 아래 새 초안은 아직 미검수·미실행입니다. 모델 예측은 정답 합의 전 검수자에게 보여주지 마세요. 편집 내용은 브라우저 메모리에만 있으니 반드시 내려받으세요.</p>
    <button type="button" className="ghost-button" disabled={busy} onClick={async()=>{
      if(plan && !window.confirm("현재 검수 내용을 교체합니다. 먼저 저장했나요?")) return;
      setBusy(true); try {const r=await fetch("/evaluation/nli-review-v2.json"); if(!r.ok) throw new Error("초안 읽기 실패"); await load(await r.json());}
      catch(e){setError(e instanceof Error?e.message:"읽기 실패");} finally{setBusy(false);}
    }}>새 NLI 검수 초안 24건 열기 · API 호출 없음</button>
    <label>검수 JSON 불러오기 <input type="file" accept=".json,application/json" disabled={busy} onChange={async e=>{
      const input=e.target,file=input.files?.[0]; if(!file) return;
      if(plan && !window.confirm("현재 검수 내용을 교체합니다. 먼저 저장했나요?")){input.value="";return;}
      setBusy(true); try{if(file.size>2_000_000)throw new Error("2MB 이하 파일만 가능합니다."); await load(JSON.parse(await file.text()));}
      catch(err){setError(err instanceof Error?err.message:"파일 오류");}finally{input.value="";setBusy(false);}
    }}/></label>
    {error && <p role="alert">{error}</p>}
    {plan && <>
      <p>2인 합의 {summary.agreed}/{summary.planned} · 라벨 불일치 {summary.disagreements}건 · 모델 예측 포함 {summary.measured}건</p>
      <p>검수 완료 표본의 모델 정확도 {percent(summary.accuracy)} · 잘못된 지지율 {percent(summary.false_support_rate)}</p>
      <div className="evaluation-metrics">{summary.by_category.map(r=><article key={r.category}><strong>{percent(r.error_rate)}</strong><span>{categories[r.category]} 오판 {r.errors}/{r.n} · 미검수 제외</span></article>)}</div>
      <button type="button" className="ghost-button" onClick={()=>download(plan)}>검수 {plan.locked?"잠금본":"초안"} 내려받기</button>
      <button type="button" className="primary-button" disabled={busy || !!plan.locked || summary.agreed!==summary.planned} onClick={async()=>{
        setBusy(true); try {const cases=plan.cases.map(r=>({...r,label:r.label_a as "supported"|"refuted"|"neutral"}));
          const locked={...plan,cases,locked:true,locked_at:new Date().toISOString(),dataset_sha256:await fingerprint(cases)};
          setPlan(locked);download(locked);}catch{setError("잠금 파일 생성 실패");}finally{setBusy(false);}
      }}>2인 합의 후 평가셋 잠금·내려받기</button>
      {plan.locked && <p>검수 데이터 SHA-256: <code>{plan.dataset_sha256}</code><br/>이 화면에서 편집을 잠갔습니다. 접근 통제나 파일 위변조 방지 서비스는 아닙니다. 별도 보관·버전 관리가 필요합니다.</p>}
      {plan.cases.map(row=><details className="revision-step" key={row.id}><summary>{row.id} · {categories[row.category]} · {adjudicated(row)?"2인 합의":row.label_a&&row.label_b&&row.label_a!==row.label_b?"불일치 조정 필요":"검수 대기"}</summary>
        <p><strong>전제:</strong> {row.premise}</p><p><strong>가설:</strong> {row.hypothesis}</p>
        {(["a","b"] as const).map(slot=><div key={slot}>
          <label>검수자 {slot.toUpperCase()} 이름/식별자 <input disabled={!!plan.locked} value={row[`reviewer_${slot}`]} onChange={e=>edit(row.id,{[`reviewer_${slot}`]:e.target.value})}/></label>
          <label>검수자 {slot.toUpperCase()} 판정 <select disabled={!!plan.locked} value={row[`label_${slot}`]} onChange={e=>edit(row.id,{[`label_${slot}`]:e.target.value})}><option value="">미검수</option>{nliLabels.map(l=><option key={l} value={l}>{names[l]}</option>)}</select></label>
        </div>)}
        <label>검수 의견·불일치 조정 근거 <textarea disabled={!!plan.locked} value={row.note} onChange={e=>edit(row.id,{note:e.target.value})}/></label>
        {adjudicated(row) && row.prediction && <p>별도 실행으로 가져온 모델 예측: {names[row.prediction]}</p>}
      </details>)}
    </>}
  </section>;
}
