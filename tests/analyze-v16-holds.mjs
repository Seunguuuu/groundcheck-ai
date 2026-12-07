import fs from 'node:fs/promises';
const dir='test-results/feedback-random-100-v16-20261015';
const {plan}=JSON.parse(await fs.readFile(`${dir}/plan-before-inference.json`));
const rows=await Promise.all(plan.cases.map(async c=>JSON.parse(await fs.readFile(`${dir}/${c.id}.json`))));
const held=rows.filter(r=>r.result.completion_kind!=='automatic_verified');
const groups={no_question_evidence:[],question_evidence_no_factual_claim:[],claim_evidence_missing:[],coverage_or_scope_block:[],nli_or_policy_review:[]};
for(const r of held){const v=r.result;const qs=(v.answer_coverage.retrieval??[]).some(x=>x.selected>0);
 const key=!qs?'no_question_evidence':!v.verdicts?.length?'question_evidence_no_factual_claim':
 v.verdicts.some(x=>x.verification_method==='insufficient_evidence')?'claim_evidence_missing':
 v.answer_coverage.status!=='answered'||v.answer_coverage.scope_issues?.length?'coverage_or_scope_block':'nli_or_policy_review';
 groups[key].push({id:r.id,question:r.question,status:v.status,answer:v.answer,
  coverage:v.answer_coverage.status,methods:v.verdicts.map(x=>x.verification_method),stop:v.stop_reason});}
const report={total:100,notAutomatic:held.length,partition:Object.fromEntries(Object.entries(groups).map(([k,v])=>[k,v.length])),groups,
 note:'Mutually exclusive operational triage, not human-confirmed causal error or hallucination labels.'};
await fs.mkdir('outputs/v17-development-20261015',{recursive:true});
await fs.writeFile('outputs/v17-development-20261015/v16-보류77건-진단.json',JSON.stringify(report,null,2),{flag:'wx'});
console.log(JSON.stringify(report.partition));
