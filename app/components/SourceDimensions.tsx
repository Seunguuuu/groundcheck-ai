export type SourceDimensionAudit = {
  method:string;status:string;axis:string|null;truth_judgment:false;changes_completion_policy:false;note:string;
  pairs:{rank_cue_in_both:boolean;numeric_expressions_differ:boolean;left_values:string[];right_values:string[];
    input_snapshot:{premise:string;hypothesis:string};semantic_agreement:null;measurement_conditions_verified:false}[];
};

export function SourceDimensions({audit}:{audit?:SourceDimensionAudit}) {
  if(!audit?.pairs?.length)return null;
  return <section aria-label="출처별 순위 표현과 수치 점검">
    <h4>순위 표현과 수치 별도 점검</h4>
    <p>{audit.note}</p>
    {audit.pairs.map((pair,i)=><details key={i}>
      <summary>{pair.numeric_expressions_differ?'출처의 수치 표기가 다름':'수치 표기 기록'} · {pair.rank_cue_in_both?'양쪽에 최고 속도 순위 표현 있음':'순위 표현 추가 검토'}</summary>
      <p>출처 A 수치: {pair.left_values.join(', ')} / 출처 B 수치: {pair.right_values.join(', ')}</p>
      <p>측정 조건·정확한 값·순위 합의는 미확정입니다. 단위 변환이나 수치 정오 판정이 아닙니다.</p>
      <blockquote>{pair.input_snapshot.premise}</blockquote>
      <blockquote>{pair.input_snapshot.hypothesis}</blockquote>
    </details>)}
  </section>;
}
