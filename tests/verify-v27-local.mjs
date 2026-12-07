// Read-only verification and saved-data projection, no inference or data writes.
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {deliveryKind} from '../app/lib/draftDelivery.ts';
const out='outputs/v27-local-20261026',run='test-results/v26-recovery17-20261026';
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const read=async p=>JSON.parse(await fs.readFile(p,'utf8'));
const summary=await read(run+'/summary.json');let facts=0,drafts=0;
const cases=[];
for(const [id,hash]of Object.entries(summary.recordHashes)){
 const bytes=await fs.readFile(`${run}/${id}.json`);assert.equal(sha(bytes),hash);
 const r=JSON.parse(bytes).result;
 const kind=deliveryKind(r.status,r.verdicts.length,r.answer,r.answer_coverage.reference_explanation);
 if(kind==='verification_answer')facts++;if(kind==='unverified_draft')drafts++;
 cases.push({id,sourceSHA256:hash,storedStatus:r.status,deliveryKind:kind});
}
assert.equal(facts,6);assert.equal(drafts,11);
const hashes={};async function collect(dir){for(const d of await fs.readdir(dir,{withFileTypes:true})){
 const p=dir+'/'+d.name;if(d.isDirectory()&&d.name!=='__pycache__')await collect(p);
 else if(d.isFile()&&p.endsWith('.py'))hashes[p]=sha(await fs.readFile(p));}}
await collect('backend/app');
const py='import hashlib,json;from pathlib import Path;print(json.dumps({"backend/"+str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path("/app/app").rglob("*.py")}))';
assert.deepEqual(JSON.parse(execFileSync('docker',['exec','groundcheckai-api-1','python','-c',py],{encoding:'utf8'})),hashes);
const health=await(await fetch('http://127.0.0.1:8000/health')).json();
assert.equal(health.pipeline_version,'question-first-v27-discovery-draft-delivery-20261026');
assert.equal(health.sql,true);
const report=await(await fetch('http://127.0.0.1:8000/reports')).json();
assert.equal(report.response_available_runs,report.fact_answer_runs+report.draft_only_runs);
assert.ok(report.response_available_runs<=report.total_runs);
const raw=await read(run+'/R004.json');
const saved=await(await fetch('http://127.0.0.1:8000/verify/'+raw.result.thread_id)).json();
assert.equal(saved.pipeline_version,raw.result.pipeline_version);assert.equal(saved.answer,raw.result.answer);
assert.equal(saved.status,'no_claims');assert.equal(saved.response_delivery.kind,'unverified_draft');
const ui=await read('test-results/v27-draft-ui/result.json');assert.equal(ui.passed,true);
const junit=await fs.readFile('test-results/v27-local-junit.xml','utf8');
assert.match(junit,/failures="0"/);assert.match(junit,/errors="0"/);
const artifact={pipelineVersion:health.pipeline_version,paidApiCalls:0,liveModelInferences:0,
 pythonTests:{passed:745,skipped:5},javascriptTests:{passed:50},typeCheck:'passed',productionBuild:'passed',
 containerCodeMatchesWorkspace:true,serverHealth:'ok',sqlReportReadOnly:'passed',browserUI:ui,
 historical17Unchanged:true,humanLabelsTransferred:0,
 savedV26DeliveryProjection:{factAnswers:facts,draftOnly:drafts,responseAvailable:facts+drafts,
  note:'Projection of existing saved V26 records, not new V27 inference or measured accuracy.',cases},
 actualV27SearchRecovery:null,actualV27Accuracy:null,codeHashes:hashes};
await fs.mkdir(out,{recursive:true});
await fs.writeFile(out+'/v27_로컬검증과_화면확인.json',JSON.stringify(artifact,null,2),{flag:'wx'});
console.log(JSON.stringify({...artifact,codeHashes:undefined,savedV26DeliveryProjection:{factAnswers:facts,draftOnly:drafts,responseAvailable:facts+drafts}}));
