export const refusalText='질문에 직접 답할 충분한 검증 근거를 찾지 못해 답변을 생성하지 않았습니다.';
export function needsAnswer(record) {
  const r=record?.result;
  return record?.httpStatus===200 && r && (!String(r.answer??'').trim()
    || (r.status==='no_claims' && String(r.answer).startsWith(refusalText)));
}
export function chooseRecoveryCases(records) {
  if(records.length!==100 || new Set(records.map(r=>r.id)).size!==100)throw new Error('Expected 100 unique original records');
  return records.filter(needsAnswer).map(r=>({id:r.id,question:r.question}));
}
export function hasGeneratedAnswer(record) {
  return record?.httpStatus===200 && !!String(record.result?.answer??'').trim()
    && !String(record.result.answer).startsWith(refusalText)
    && (record.result?.verdicts??[]).some(v=>String(v.claim??'').trim());
}
export function visibleSearchUsage(result) {
  // Logs repeat cached audits in revision_history. Do not count those twice.
  // Claim-search/failed-call usage may be absent, so this is NOT billed usage.
  const seen=new Map();
  const steps=[...(result?.revision_history??[]).map(s=>s.answer_coverage),result?.answer_coverage].filter(Boolean);
  for(const c of steps)for(const item of [...(c.retrieval??[]),...(c.claim_retrieval??[]),...(c.supplemental_research??[])]){
    const a=(item.search_diagnostics??item.diagnostics)?.providers?.tavily;
    if(a)seen.set(item.query,a);
    const origin=item.origin_lookup?.diagnostics;
    if(origin)seen.set('origin:'+JSON.stringify(origin.allowed_urls??[]),origin);
  }
  return {visibleQueries:seen.size,visibleReportedCredits:[...seen.values()].reduce((n,a)=>n+(Number(a.reported_credits)||0),0),
    completeBilling:false};
}
export function blockingError(httpStatus,result) {
  if(httpStatus!==200)return `HTTP_${httpStatus}`;
  const c=result?.answer_coverage??{};
  if(c.question_plan?.status==='failed'||(c.retrieval??[]).some(x=>x.status==='planning_error'))return 'planning_provider_error';
  const errors=[...(c.retrieval??[]).flatMap(x=>x.search_diagnostics?.source_errors??[]),
    ...(c.claim_retrieval??[]).flatMap(x=>x.search_diagnostics?.source_errors??[]),
    ...(c.supplemental_research??[]).flatMap(x=>x.diagnostics?.source_errors??[])];
  if(errors.some(e=>/^tavily:HTTP (?:400|422)$/.test(e)))return 'tavily_invalid_request';
  if(errors.some(e=>/^tavily:HTTP (?:401|402|403|429|432|433)$/.test(e)))return 'tavily_access_or_quota';
  if([...(c.retrieval??[]),...(c.claim_retrieval??[])].some(x=>x.semantic_relevance?.status==='failed'
    && x.semantic_relevance?.failure_kind!=='invalid_output'))return 'selection_provider_error';
  if((c.retrieval??[]).some(x=>x.origin_lookup?.selection?.status==='failed'
    && x.origin_lookup.selection.failure_kind!=='invalid_output'))return 'origin_selection_provider_error';
  return null;
}
