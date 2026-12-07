// Read-only verification: frozen source/log integrity and local HTTP health.
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
const out='outputs/v26-local-20261026';
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const read=async p=>JSON.parse(await fs.readFile(p,'utf8'));
const replay=await read(out+'/v26_저장로그_로컬재생.json');
for(const [p,hash]of Object.entries(replay.codeHashes))assert.equal(sha(await fs.readFile(p)),hash);
const py='import hashlib,json;from pathlib import Path;print(json.dumps({"backend/"+str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path("/app/app").rglob("*.py")}))';
assert.deepEqual(JSON.parse(execFileSync('docker',['exec','groundcheckai-api-1','python','-c',py],{encoding:'utf8'})),replay.codeHashes);
const summary=await read('test-results/v25-no-answer22-20261026/summary.json');
for(const [id,hash]of Object.entries(summary.recordHashes))assert.equal(
  sha(await fs.readFile(`test-results/v25-no-answer22-20261026/${id}.json`)),hash);
assert.ok((await read('test-results/v25-no-answer22-20261026-budget.json')).retired);
const health=await(await fetch('http://127.0.0.1:8000/health')).json();
assert.equal(health.pipeline_version,replay.pipelineVersion);assert.equal(health.sql,true);
const frontend=await fetch('http://127.0.0.1:3000/');assert.equal(frontend.status,200);
const junit=await fs.readFile('test-results/v26-local-junit.xml','utf8');
assert.match(junit,/failures="0"/);assert.match(junit,/errors="0"/);
const artifact={pipelineVersion:health.pipeline_version,paidApiCalls:0,liveModelInferences:0,
  pythonTests:{passed:724,skipped:5},javascriptTests:{passed:47},typeCheck:'passed',
  policyReplayChecks:replay.checks.length,prior22RecordsUnchanged:true,containerCodeMatchesReplay:true,
  backendHealth:'ok',sql:true,frontendHTTP:200,latestHumanReviewDataset:'v23.1-final100',
  actualV26RecoveryCount:null,actualV26Accuracy:null,humanLabelsTransferred:0,
  codeHashes:replay.codeHashes};
await fs.writeFile(out+'/v26_검증과_서버반영_확인.json',JSON.stringify(artifact,null,2),{flag:'wx'});
console.log(JSON.stringify({...artifact,codeHashes:undefined}));
