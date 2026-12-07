import {NliInputTrace,type NliInputTraceData} from './NliInputTrace';
import {isWholeModelPrediction,type NliExecutionTrace,type NliRawPrediction} from '../lib/nliExecutionView';
export type NliRetryReceipt = {attempts: 2; recovered: boolean};
export function NliRetryNotice({receipt}: {receipt?: NliRetryReceipt}) {
  return receipt ? <p>같은 입력으로 NLI 1회 재시도 · {receipt.recovered ? '모델 응답 복구' : '실패 · 자동 판정 보류'}</p> : null;
}
const nliLabels = {supported:'지지', refuted:'모순', neutral:'중립'};
function RawRelationScore({prediction,mode,title}:{prediction?:NliRawPrediction;mode?:string;title:string}) {
  if (!prediction || prediction.processing_failed || prediction.input_limit_exceeded) return null;
  if (!isWholeModelPrediction(prediction,mode)) return <small>{title}: 모델 출력과 점수가 확인되지 않았습니다.</small>;
  return <small>{title}: {nliLabels[prediction.label]} · 관계 점수 {Math.round(prediction.confidence*100)}%. 진실 확률이 아닙니다.</small>;
}
export type RelationCheck = Omit<NliExecutionTrace,'raw_prediction'|'statute_exception_recheck'> & {source: string; held: boolean;
  evidence_role?: string;
  scope_reason?: {message?:string};
  evidence?: {text?:string};
  issuer_clause_nli?:{comparison_status:string;changes_completion_policy:false;
    operative_limit?:{source_raw:string;claim_raw:string}};
  scope_receipt?:{method:string;status:'excerpt'|'held';reason:string;start:number;end:number;
    quote:string;parent_text:string;excluded_ranges:{start:number;end:number;reason:string}[]};
  statute_exception_recheck?:{status:string;input_snapshot:{premise:string};prediction:{label:string;confidence:number;processing_failed?:boolean;retry?:NliRetryReceipt}};
  raw_prediction?: NliRawPrediction & {retry?:NliRetryReceipt;
    input_preprocessing?:NliInputTraceData;
    window_summary?: {complete:boolean; conflict:boolean; evaluated_windows:number; note:string};
    window_diagnostics?: {start:number;end:number;text:string;token_count:number;guard_reason?:string|null;relation_held?:boolean;
      prediction:NliRawPrediction}[];
    unprocessed_ranges?: {start:number;end:number;reason:string}[]};
  audit?: {note: string; checks: {kind: string; status: string; message: string}[];
    bound_quantity?:{method:string;status:string;truth_judgment:false;source_relative_only:true;
      claim_bindings:{owner:string;attribute:string;raw_value:string;unit:string;normalized_value:string;dimension:string}[];
      source_bindings:{owner:string;attribute:string;raw_value:string;unit:string;normalized_value:string;dimension:string}[]};
    claim_events: {event: string; year: number; clause: string}[];
    evidence_events: {event: string; year: number; clause: string}[];
    claim_quantities: {raw: string; dimension: string; value: string}[];
    evidence_quantities: {raw: string; dimension: string; value: string}[]}};

export function RelationExplanation({checks = [],nliMode}: {checks?: RelationCheck[];nliMode?:string}) {
  const rows = checks.filter(c => c.evidence_role === 'auxiliary' || c.scope_receipt || c.issuer_clause_nli || c?.audit?.checks?.length || c.raw_prediction?.retry || c.raw_prediction?.processing_failed || c.raw_prediction?.input_limit_exceeded || c.raw_prediction?.input_preprocessing?.changed || c.statute_exception_recheck);
  if (!rows.length) return null;
  return <details className="relation-explanation"><summary>관계 비교 · 긴 원문 구간 진단</summary>
    {rows.map((row,i) => row.evidence_role === 'auxiliary' ? <article key={i}>
      <p><strong>참고 자료 · NLI 판정에서 제외</strong></p>
      <small>{row.source}</small>
      {row.scope_reason?.message && <p>{row.scope_reason.message}</p>}
      {row.evidence?.text && <blockquote>{row.evidence.text}</blockquote>}
    </article> : <article key={i}>
      <p><strong>{row.held ? "관계 검사에서 자동 확정 보류" : "관계 검사 기록 · 사실 보증 아님"}</strong></p>
      <small>{row.source}</small>
      <NliInputTrace trace={row.raw_prediction?.input_preprocessing}/>
      <NliRetryNotice receipt={row.raw_prediction?.retry}/>
      {row.scope_receipt && <details open><summary>{row.scope_receipt.status==='excerpt'?'같은 대상·같은 사건/속성의 원문 구간으로 비교':'원문의 조건·범위를 분리하기 어려워 보류 · 이 원문 NLI 미실행'}</summary>
        <p>{row.scope_receipt.status==='excerpt'?'별개임이 확인된 앞뒤 문장만 제외했어요.':'조건이나 반박이 사라지지 않도록 전체 원문을 보존했어요.'}</p>
        <blockquote style={{whiteSpace:'pre-wrap'}}>{row.scope_receipt.status==='excerpt'?row.scope_receipt.quote:row.scope_receipt.parent_text}</blockquote>
        {row.scope_receipt.status==='excerpt' && <details><summary>선별 전 원문 전체 보기</summary>
          <blockquote style={{whiteSpace:'pre-wrap'}}>{row.scope_receipt.parent_text}</blockquote>
        </details>}
      </details>}
      {row.issuer_clause_nli && <section>
        <strong>발행기관 원문과 답변 문장 비교 · 전체 검증과 별도</strong>
        {row.issuer_clause_nli.operative_limit && <p>원문 기준: {row.issuer_clause_nli.operative_limit.source_raw} · 답변 기준: {row.issuer_clause_nli.operative_limit.claim_raw}</p>}
        {row.issuer_clause_nli.comparison_status==='operative_value_disagreement' && <p>같은 적용 조건의 기준값이 달라, 아래 NLI 점수대로 지지를 확정하지 않았습니다.</p>}
      </section>}
      {((row.audit?.claim_events?.length ?? 0) > 0 || (row.audit?.evidence_events?.length ?? 0) > 0) && <div className="revision-comparison">
        <div><h4>주장에 연결된 사건</h4>{row.audit?.claim_events?.map((r,j) => <p key={j}>{r.event} → <mark>{r.year}년</mark></p>)}</div>
        <div><h4>근거에 연결된 사건</h4>{row.audit?.evidence_events?.map((r,j) => <p key={j}>{r.event} → <mark>{r.year}년</mark><br/><small>{r.clause}</small></p>)}</div>
      </div>}
      {row.audit?.checks?.map((r,j) => <p key={j}>{r.status === "mismatch" ? "⚠ 관계 불일치" : r.status === "missing" ? "⚠ 직접 근거 없음" : r.status === "aligned" ? "표현 관계 일치" : "범위 검토 필요"} · {r.message}</p>)}
      {row.audit?.bound_quantity?.method==='owner-quantity-comparison-v71' && row.audit.bound_quantity.status!=='unassessed' && <details><summary>대상·속성·단위 계산 기록 · NLI 판정과 별도</summary>
        <p>계산 상태: {({aligned:'환산 값 일치',value_mismatch:'환산 값 불일치',owner_mismatch:'수치 소유 대상 불일치',conflicting_values:'같은 속성의 값 충돌'} as Record<string,string>)[row.audit.bound_quantity.status]??'검토 필요'}</p>
        {row.audit.bound_quantity.claim_bindings.map((r,j)=><p key={`c${j}`}>주장: {r.owner} · {r.attribute} · {r.raw_value}{r.unit} → {r.normalized_value} ({r.dimension})</p>)}
        {row.audit.bound_quantity.source_bindings.map((r,j)=><p key={`s${j}`}>근거: {r.owner} · {r.attribute} · {r.raw_value}{r.unit} → {r.normalized_value} ({r.dimension})</p>)}
        <small>같은 대상·속성의 수치를 계산한 기록입니다. 출처 진실성·NLI 확률·전체 답변 검증 완료를 뜻하지 않습니다.</small>
      </details>}
      {row.raw_prediction?.processing_failed && <p>NLI 실행 실패 · 이 비교의 모델 판정과 확률은 없습니다.</p>}
      {row.nli_evaluated!==false && <RawRelationScore prediction={row.raw_prediction} mode={nliMode} title="정책 적용 전 NLI" />}
      {row.statute_exception_recheck && <details open><summary>공식 조문 예외 조건 · NLI 재대조</summary>
        <NliRetryNotice receipt={row.statute_exception_recheck.prediction.retry}/>
        <p>{row.statute_exception_recheck.prediction.processing_failed?'예외 범위 NLI 재대조 실행 실패.':row.statute_exception_recheck.status==='confirmed_by_second_nli'?`예외 범위 재대조: ${row.statute_exception_recheck.prediction.label==='refuted'?'모순':'지지'}.`:'예외 범위를 자동 확정하지 못했습니다.'} 원래 NLI 판정은 위에 보존했습니다.</p>
        <small>아래는 조건을 풀어 쓴 모델 비교 입력이며 조문 원문 인용이 아닙니다.</small>
        <blockquote>{row.statute_exception_recheck.input_snapshot.premise}</blockquote>
      </details>}
      {row.raw_prediction?.input_limit_exceeded && <section>
        <h4>긴 원문: 구간별 진단 · 전체 자동 판정 보류</h4>
        <p>원문을 잘라 확정하지 않습니다. 아래 확률은 각 구간과 주장의 관계이며 사실 확률이 아닙니다.</p>
        {row.raw_prediction.window_summary && <p>{row.raw_prediction.window_summary.complete ? '구간 처리 완료' : '미처리 범위 있음'} · {row.raw_prediction.window_summary.evaluated_windows}개 구간 · {row.raw_prediction.window_summary.conflict ? '지지·모순 충돌 감지' : '충돌 미감지 — 진실성 보장 아님'}</p>}
        {row.raw_prediction.window_diagnostics?.map((w,j)=><details key={j}>
          <summary>구간 {j+1} · {row.raw_prediction?.input_preprocessing?.changed?'실제 모델 입력':'원문'} 문자 {w.start}–{w.end} · {w.token_count}토큰</summary>
          <blockquote>{w.text}</blockquote>
          <RawRelationScore prediction={w.prediction} mode={nliMode} title="구간 NLI" />
          {(w.guard_reason || w.relation_held) && <p>비교 조건 검토 필요: {w.guard_reason ?? '사건·수치·부정 범위 대조'}</p>}
        </details>)}
        {row.raw_prediction.unprocessed_ranges?.map((w,j)=><p key={j}>미처리 {row.raw_prediction?.input_preprocessing?.changed?'실제 모델 입력 ':''}문자 {w.start}–{w.end}: {w.reason}</p>)}
      </section>}
      {row.audit?.note && <p><small>{row.audit.note}</small></p>}
    </article>)}
  </details>;
}
