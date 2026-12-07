export type DefinitionContextAudit={method:string;class_phrase:string;discovery_head:string;reported_scope:string|null;truth_judgment:false};
export type MembershipContextAudit={method:string;subject:string;class_phrase:string;polarity:string;subject_explicit:true;truth_judgment:false};
export type ReportedClassContextAudit={method:string;subject:string;discovery_head:string;subject_inherited:true;historical_parent_context:boolean;confirmation_candidate:false;truth_judgment:false};
export type ClassificationRelationAudit={status:string;automatic_verified:false;truncated?:boolean;note:string;
  subject?:string;target?:string;frontier_terms?:string[];
  edges:{id:string;subject:string;relation:string;object:string;source_url:string;quote:string;extracted_sentence:string;definition_context?:DefinitionContextAudit;membership_context?:MembershipContextAudit;reported_class_context?:ReportedClassContextAudit;collective_definition_context?:{method:string;class_phrase:string;discovery_head:string;truth_judgment:false}}[];
  paths:{relation:string;edge_ids:string[]}[]};
const names:Record<string,string>={member_of:'소속 후보',subclass_of:'하위 분류 후보',not_member_of:'비소속 후보',disjoint_with:'명시적 배타 관계 후보',context_group:'분류 문맥 · 소속 확정 아님'};
function href(s:string){try{const u=new URL(s);return u.protocol==='https:'?u.href:undefined;}catch{return undefined;}}
export function ClassificationRelations({audit}:{audit?:ClassificationRelationAudit}){
  if(!audit||audit.status==='unassessed')return null;
  return <details><summary>출처별 분류 관계 연결 · 자동 판정과 별도</summary>
    <p>{audit.note}</p><strong>관계 후보와 추론 경로는 직접 진술이나 NLI 정답이 아닙니다. 경로만으로 자동 완료하지 않습니다.</strong>
    <p>대상 {audit.subject} · 요청 분류 {audit.target} · 원문 관계 {audit.edges.length}개 · 경로 후보 {audit.paths.length}개</p>
    {audit.status==='missing_relation'&&<p>지원하는 문형에서 연결 근거를 확보하지 못했습니다. 분류 관계가 없거나 거짓이라는 판정이 아닙니다.</p>}
    {audit.status==='conflicting_paths'&&<p>긍정·부정 방향의 경로 후보가 함께 있습니다. 유리한 경로를 골라 확정하지 않습니다.</p>}
    {audit.truncated&&<p>연결 탐색 한도에 도달했습니다. 표시된 경로가 전체 관계를 대표하지 않습니다.</p>}
    {audit.paths.map((path,i)=><p key={i}>경로 {i+1} · {path.relation==='positive_path_candidate'?'소속 방향 후보':'비소속 방향 후보'}:
      {path.edge_ids.map(id=>{const e=audit.edges.find(r=>r.id===id);return e?<span key={id}> {e.subject} → {names[e.relation]??e.relation} → {e.object}; </span>:null;})}</p>)}
    {audit.edges.map(edge=><details key={edge.id}><summary>{edge.subject} → {names[edge.relation]??edge.relation} → {edge.object}</summary>
      <p>추출 문장: {edge.extracted_sentence}</p><blockquote>{edge.quote}</blockquote>
      {edge.definition_context?.method==='definition-attribute-binding-v65' && <p>원문 분류 구절: {edge.definition_context.class_phrase} · 검색 힌트: {edge.definition_context.discovery_head}. 수식어를 제외한 검색 힌트는 소속 확정이나 NLI 정답이 아닙니다.</p>}
      {edge.collective_definition_context?.method==='collective-definition-context-v68' && <p>총칭 정의에서 복사한 탐색 힌트: {edge.collective_definition_context.discovery_head}. 소속 확정이나 NLI 정답이 아닙니다.</p>}
      {edge.membership_context?.method==='membership-role-binding-v66' && <p>원문의 명시적 소속 관계: {edge.membership_context.subject} → {edge.membership_context.class_phrase} · 관계별 NLI와 최종 판정은 별도로 확인해야 합니다.</p>}
      {edge.reported_class_context?.method==='reported-class-context-v66' && <p>생략된 주어를 바로 앞 문장의 {edge.reported_class_context.subject}에 연결한 탐색용 문맥입니다. 직접 소속 확정이나 부정 결론의 증거가 아닙니다.{edge.reported_class_context.historical_parent_context?' 부모 원문에 과거의 분류 설명도 있어 현재 분류와 구분해야 합니다.':''}</p>}
      <a href={href(edge.source_url)} target="_blank" rel="noreferrer">근거 원문 열기</a>
      <p>문법적으로 추출한 관계 후보 · 관계별 NLI 미실행 · 원문의 의미·시점·출처 검수 필요</p>
    </details>)}
  </details>;
}
