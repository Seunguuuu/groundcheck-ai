export type NliInputTraceData = {changed:boolean; semantic_rewrite:false; note?:string;
  original_input:{premise:string;hypothesis:string};model_input:{premise:string;hypothesis:string}};

export function NliInputTrace({trace}:{trace?:NliInputTraceData}) {
  if(!trace?.changed || trace.semantic_rewrite!==false || !trace.model_input || !trace.original_input) return null;
  return <details><summary>NLI 실제 입력 · 표시 서식 정리</summary>
    <p>링크 주소·굵은 글씨 표시만 제거했습니다. 부정·조건·수치는 바꾸지 않으며 판정 정확도를 보장하지 않습니다.</p>
    <h4>보존한 근거 원문</h4><blockquote>{trace.original_input.premise}</blockquote>
    <h4>실제 모델 입력 근거</h4><blockquote>{trace.model_input.premise}</blockquote>
    <h4>실제 모델 입력 주장</h4><blockquote>{trace.model_input.hypothesis}</blockquote>
    <small>{trace.note}</small>
  </details>;
}
