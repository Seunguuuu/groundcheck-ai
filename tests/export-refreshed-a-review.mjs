// Build a mixed-version review set; never transfer A labels to changed answers.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import {restoreSession,parseSavedCases,newSession,reviewSummary,digest} from '../app/lib/blindReview.ts';
const run='test-results/recovery-no-answer-v19-20261025';
const plan=JSON.parse(await fs.readFile(`${run}/plan-before-inference.json`));
const summary=JSON.parse(await fs.readFile(`${run}/summary.json`));
const old=await restoreSession(JSON.parse(await fs.readFile('outputs/a-review-continuation-20261025/A검수_100문항_이어하기.json')));
const targets=new Set(plan.cases.map(c=>c.id)),cases=[],changed=[],attempted=[],failed=[],missing=[];
for(const c of old.cases){
  if(!targets.has(c.id)){cases.push(c);continue;}
  let record;
  try{record=JSON.parse(await fs.readFile(`${run}/${c.id}.json`));}
  catch(e){if(e.code!=='ENOENT')throw e;missing.push(c.id);cases.push(c);continue;}
  attempted.push(c.id);
  if(record.httpStatus!==200 || !record.result){failed.push(c.id);cases.push(c);continue;}
  assert.equal(record.question,c.question);
  const [fresh]=await parseSavedCases([record]);cases.push(fresh);
  if(fresh.fingerprint!==c.fingerprint)changed.push({id:c.id,oldFingerprint:c.fingerprint,newFingerprint:fresh.fingerprint});
}
const session=newSession(cases);
for(const id of ['R001','R002','R003']){
  assert.equal(cases.find(c=>c.id===id).fingerprint,old.cases.find(c=>c.id===id).fingerprint);
  session.reviews[id]=old.reviews[id];
}
// Cohort lineage also lives in a separate manifest because review UI may merge sessions.
const lineage={original100:'feedback-random-100-v17.1-20261015',targetIds:[...targets],attempted,failed,notRun:missing,
  changedCases:changed,unchangedOriginalAnswerCases:58,runSummary:summary,full100FreshBenchmark:false,
  retainedAReviews:['R001','R002','R003'],newHumanLabels:0};
await restoreSession(session);
const out='outputs/a-review-refreshed-20261025';await fs.mkdir(out,{recursive:true});
const file='GroundCheck_A_답변갱신_100문항_20261025.json';
const bytes=JSON.stringify(session,null,2);
await fs.writeFile(`${out}/${file}`,bytes,{flag:'wx'});
await fs.writeFile(`C:/Users/doris/Downloads/${file}`,bytes,{flag:'wx'});
await fs.writeFile(`${out}/갱신명세.json`,JSON.stringify({...lineage,reviewFileSHA256:await digest(bytes),
  reviewSummary:reviewSummary(session)},null,2),{flag:'wx'});
console.log(JSON.stringify({file,changedCases:changed.length,attempted:attempted.length,failed,notRun:missing,
  withAnswer:summary.withAnswer,stillNoAnswer:summary.stillNoAnswer,preservedAReviews:3},null,2));
