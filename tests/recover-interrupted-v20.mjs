// Read-only DB recovery of the two requests already sent before interruption.
// Never generates a new answer or touches reviewer labels.
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import {visibleSearchUsage} from './lib/no-answer-recovery.mjs';
const run='test-results/pre-review-v20-20261025-full-v20-1';
const plan=JSON.parse(await fs.readFile(`${run}/plan-before-inference.json`));
for(const [file,hash] of Object.entries(plan.codeHashes))assert.equal(crypto.createHash('sha256').update(await fs.readFile(file)).digest('hex'),hash);
const base='http://127.0.0.1:8000';const health=await(await fetch(`${base}/health`)).json();
assert.equal(health.pipeline_version,plan.health.pipeline_version);
const mapping={R063:'dab8e527-15e8-4d8a-9c05-c53ada0c3075',R064:'d897cb40-37bb-4639-8df3-0801ec0ab200'};
const recent=await(await fetch(`${base}/history?limit=10`)).json();
for(const [id,thread] of Object.entries(mapping)){
  const c=plan.cases.find(c=>c.id===id),row=recent.items.find(r=>r.id===thread);
  assert.equal(row?.question,c.question);assert.equal(row.review_count,0);
  assert.ok(Date.parse(row.created_at)>Date.parse(plan.createdAt));
  const response=await fetch(`${base}/verify/${thread}`);assert.equal(response.status,200);
  const result=await response.json();assert.equal(result.question,c.question);
  await fs.writeFile(`${run}/${id}.json`,JSON.stringify({id,question:c.question,
    pipelineVersion:health.pipeline_version,httpStatus:200,httpStatusSource:'database_recovery_get',
    result,recoveredFromDatabase:true,dbCreatedAt:row.created_at,recoveredAt:new Date().toISOString(),
    savedAnswerMatches:true,visibleUsage:visibleSearchUsage(result),newPaidRequests:0},null,2),{flag:'wx'});
  console.log(JSON.stringify({id,thread,status:result.status,recovered:true,newPaidRequests:0}));
}
