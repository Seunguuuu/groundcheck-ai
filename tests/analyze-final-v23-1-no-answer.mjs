// Saved-log diagnosis only. No network, inference, source fetching or human-label writes.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
const run='test-results/final-v23-1-100-20261026',out='outputs/final-v23-1-no-answer-audit-20261026';
const read=async p=>JSON.parse(await fs.readFile(p,'utf8'));
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const summary=await read(run+'/summary.json');assert.equal(summary.sameVersion100,true);
const cases=[];let totalVerifications=0;
for(const [id,hash]of Object.entries(summary.recordHashes).sort()){
  const bytes=await fs.readFile(`${run}/${id}.json`);assert.equal(sha(bytes),hash);
  const r=JSON.parse(bytes);if(r.result.status!=='no_claims')continue;
  const c=r.result.answer_coverage??{},rows=c.retrieval??[];
  const stage=rows.some(x=>x.status==='conflict')?'source_conflict':
    rows.some(x=>x.status==='source_policy_blocked')?'source_policy_blocked':
    rows.some(x=>x.status==='search_error')?'search_error':
    rows.some(x=>x.semantic_relevance?.status==='held')?'semantic_selection_held':'no_direct_evidence';
  totalVerifications+=(r.result.verdicts??[]).length;
  cases.push({id,question:r.question,stage,answer:r.result.answer,initialAnswer:r.result.initial_answer,
    questionEvidenceCount:(r.result.question_evidence??[]).length,finalVerdicts:(r.result.verdicts??[]).length,
    plan:c.question_plan,referenceExplanation:c.reference_explanation?.status??null,
    rows:rows.map(row=>{const s=row.semantic_relevance??{},t=row.search_diagnostics?.providers?.tavily??{};
      return {query:row.query,status:row.status,selected:row.selected,candidates:row.candidates,
        infrastructureBlocked:!!row.infrastructure_blocked,note:row.note,
        errors:row.search_diagnostics?.source_errors??[],
        tavily:{searchRequests:t.search_requests,extractRequests:t.extract_requests,
          bodyPassages:t.body_passages,selectedSources:t.selected_sources,failedURLs:t.failed_urls,
          reportedCredits:t.reported_credits},
        semantic:{status:s.status,candidates:s.candidates,selected:s.selected,pool:s.eligible_pool_size,
          budgetOmitted:s.budget_omitted,windowRejections:s.window_rejection_counts,
          prefiltered:s.prefiltered,rejectedSamples:s.rejected_window_samples,candidatesOriginal:s.candidate_manifest},
        policyRejected:row.rejected,comparisons:row.comparisons,conflictingEvidence:row.conflicting_evidence};}),
    repair:c.repair_history??[],research:(c.supplemental_research??[]).map(x=>({query:x.query,status:x.status,selected:x.selected})),
    decisions:(r.result.revision_history??[]).map(h=>({iteration:h.iteration,answer:h.answer,
      status:h.answer_coverage?.status,retrieval:(h.answer_coverage?.retrieval??[]).map(x=>({query:x.query,status:x.status,selected:x.selected})),
      decision:h.decision}))});
}
assert.equal(cases.length,39);
const count=predicate=>cases.filter(predicate).length;
const stages={};for(const c of cases)stages[c.stage]=(stages[c.stage]??0)+1;
const blocked=cases.filter(c=>c.rows.some(r=>r.infrastructureBlocked));
const stats={total:39,stages,answerClaimNLIJudgments:totalVerifications,
  infrastructureBlocked:blocked.length,
  blockedWithWikipedia429:blocked.filter(c=>c.rows.some(r=>r.errors.includes('wikipedia:HTTP 429'))).length,
  blockedWithTavilyBody:blocked.filter(c=>c.rows.some(r=>r.tavily.bodyPassages>0)).length,
  blockedWithTavilyHTTPError:blocked.filter(c=>c.rows.some(r=>r.errors.some(e=>/^tavily:HTTP/.test(e)))).length,
  blockedWithRepair:blocked.filter(c=>c.repair.length).length,
  blockedWithResearch:blocked.filter(c=>c.research.length).length,
  withTavilyBody:count(c=>c.rows.some(r=>r.tavily.bodyPassages>0)),
  withSemanticCandidates:count(c=>c.rows.some(r=>r.semantic.candidates>0)),
  withCandidateBudgetOmission:count(c=>c.rows.some(r=>r.semantic.budgetOmitted>0)),
  withRepair:count(c=>c.repair.length>0),withResearch:count(c=>c.research.length>0),
  repairedButStillNoAnswer:cases.filter(c=>c.repair.length).map(c=>c.id)};
const report={createdAt:new Date().toISOString(),pipelineVersion:'question-first-v23-1-domainfix-20261026',
  apiCalls:0,productionChanged:false,reviewInputsChanged:false,stats,cases,
  limitations:['Stage counts describe the final saved attempt, not a proven single cause.',
    'Returned body passages are not necessarily relevant, reliable or sufficient.',
    'Only saved candidate windows are available; absence from these logs is not proof that the full source lacks a fact.',
    'No counterfactual Gemini/Tavily or NLI rerun was performed; recoverable answer count remains unknown.']};
await fs.mkdir(out,{recursive:true});
await fs.writeFile(out+'/39건_답변미생성_상세진단.json',JSON.stringify(report,null,2),{flag:'wx'});
console.log(JSON.stringify({out,stats}));
