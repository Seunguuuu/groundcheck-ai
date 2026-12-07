// Close the spent approval ledger only after all results exist. No inference calls.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {LiveBudget} from './lib/live-budget.mjs';
const run='test-results/pre-review-v22-20261025-full';
const read=async p=>JSON.parse(await fs.readFile(p,'utf8'));
const plan=await read(run+'/plan-before-inference.json'),summary=await read(run+'/summary.json');
assert.equal(summary.sameVersion100,true);assert.equal(summary.savedMatches,100);
assert.equal(summary.approvedBudgetSubmissions,100+summary.approvedConnectionRetriesUsed);
assert.ok(summary.approvedConnectionRetriesUsed<=2);
assert.equal(summary.totalApprovalScopeSubmissions,108+summary.approvedConnectionRetriesUsed);
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
for(const c of plan.cases){const bytes=await fs.readFile(`${run}/${c.id}.json`),r=JSON.parse(bytes);
  assert.equal(sha(bytes),summary.recordHashes[c.id]);assert.equal(r.question,c.question);
  assert.equal(r.result.pipeline_version,plan.health.pipeline_version);assert.equal(r.savedAnswerMatches,true);}
for(const [file,hash] of Object.entries(plan.codeHashes))assert.equal(sha(await fs.readFile(file)),hash);
const script='import hashlib,json;from pathlib import Path;print(json.dumps({"backend/"+str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path("/app/app").rglob("*.py")}))';
const runtimeHashes=JSON.parse(execFileSync('docker',['exec','groundcheckai-api-1','python','-c',script],{encoding:'utf8'}));
assert.deepEqual(runtimeHashes,plan.codeHashes);
const image=execFileSync('docker',['inspect','groundcheckai-api-1','--format','{{.Image}}'],{encoding:'utf8'}).trim();
assert.equal(image,plan.imageId);
const health=await(await fetch('http://127.0.0.1:8000/health')).json();
assert.equal(health.pipeline_version,plan.health.pipeline_version);
const file='test-results/pre-review-v22-20261025-approved-budget.json',ledger=await read(file);
const budget=await LiveBudget.open(file,ledger.policy);
await budget.retire('Final same-version 100-case cohort completed; approved 108 initial submissions consumed across v21/v22. Further paid runs require new human approval.');
const out='outputs/pre-review-v22-20261025';await fs.mkdir(out,{recursive:true});
await fs.writeFile(out+'/동일버전_확인.json',JSON.stringify({verifiedAt:new Date().toISOString(),
  pipelineVersion:health.pipeline_version,codeFingerprint:plan.codeFingerprint,image,
  recordsHashChecked:100,savedMatches:100,backendSourceFiles:Object.keys(runtimeHashes).length,
  runtimeMatchesWorkspaceAndPlan:true,initialSubmissions:108,
  connectionRetries:summary.approvedConnectionRetriesUsed,approvalLedgerClosed:true,
  externalInferenceCallsByThisCheck:0,humanLabelsAdded:0},null,2),{flag:'wx'});
console.log('All 100 hashes, runtime source and image verified; paid approval ledger closed.');
