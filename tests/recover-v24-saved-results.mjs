// GET-only audit: no POST, no inference, no overwrite of original timeout files.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {hasGeneratedAnswer,visibleSearchUsage} from './lib/no-answer-recovery.mjs';
const run='test-results/v24-no-answer8-20261026',out=run+'-db-recovered';
const read=async p=>JSON.parse(await fs.readFile(p,'utf8'));
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const plan=await read(run+'/plan-before-inference.json'),summary=await read(run+'/summary.json');
const py='import hashlib,json;from pathlib import Path;print(json.dumps({"backend/"+str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path("/app/app").rglob("*.py")}))';
assert.deepEqual(JSON.parse(execFileSync('docker',['exec','groundcheckai-api-1','python','-c',py],{encoding:'utf8'})),plan.codeHashes);
await fs.mkdir(out);
const resolved=[],unresolved=[],recoveryAudit=[];
for(const c of plan.cases){
  const bytes=await fs.readFile(`${run}/${c.id}.json`);assert.equal(sha(bytes),summary.recordHashes[c.id]);
  const original=JSON.parse(bytes);
  if(original.httpStatus===200&&original.savedAnswerMatches){
    resolved.push(original);await fs.writeFile(`${out}/${c.id}.json`,bytes,{flag:'wx'});continue;
  }
  const historyResponse=await fetch('http://127.0.0.1:8000/history?limit=100&q='+encodeURIComponent(c.question));
  assert.equal(historyResponse.status,200);const history=await historyResponse.json();
  const begin=Date.parse(original.startedAt),end=begin+original.elapsedMs;
  const matches=[];
  for(const row of history.items.filter(r=>r.question===c.question&&Date.parse(r.created_at)>=begin&&Date.parse(r.created_at)<=end)){
    const response=await fetch('http://127.0.0.1:8000/verify/'+row.id);assert.equal(response.status,200);
    const result=await response.json();
    if(result.question===c.question&&result.pipeline_version===plan.pipelineVersion)matches.push({row,result});
  }
  assert.ok(matches.length<=1,'Ambiguous saved results: never guess the matching run');
  if(matches.length){
    const {row,result}=matches[0];
    const recovered={id:c.id,question:c.question,pipelineVersion:plan.pipelineVersion,httpStatus:200,
      responseOrigin:'GET persisted result after unobserved POST response',postHttpStatus:null,
      savedAnswerMatches:null,savedRecordFetched:true,sourceTimeoutSHA256:sha(bytes),
      originalStartedAt:original.startedAt,serverCreatedAt:row.created_at,retrievedAt:new Date().toISOString(),
      result,visibleUsage:visibleSearchUsage(result)};
    resolved.push(recovered);
    await fs.writeFile(`${out}/${c.id}.json`,JSON.stringify(recovered,null,2),{flag:'wx'});
    recoveryAudit.push({id:c.id,savedId:row.id,sourceTimeoutSHA256:sha(bytes),paidCalls:0});
  }else{
    unresolved.push(c.id);await fs.writeFile(`${out}/${c.id}.json`,bytes,{flag:'wx'});
    recoveryAudit.push({id:c.id,matches:0,note:'No persisted result in request window; outcome unknown, not NLI failure.',paidCalls:0});
  }
}
const statuses={};for(const r of resolved)statuses[r.result.status]=(statuses[r.result.status]??0)+1;
const result={pipelineVersion:plan.pipelineVersion,approvedSubmittedQuestions:8,paidCallsDuringRecovery:0,
  observedPOSTResponses:resolved.filter(r=>r.savedAnswerMatches===true).length,
  recoveredSavedResults:resolved.filter(r=>r.savedRecordFetched).length,resolved:resolved.length,
  unresolved,withAnswer:resolved.filter(hasGeneratedAnswer).length,statuses,recoveryAudit,
  originalFilesUnchanged:true,humanLabelsAdded:0};
await fs.writeFile(out+'/recovery-summary.json',JSON.stringify(result,null,2),{flag:'wx'});
console.log(JSON.stringify(result));
