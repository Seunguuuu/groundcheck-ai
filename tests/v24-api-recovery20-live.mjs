// Human approved 20 new submissions, 5 same-code saved results reused; max2 connection retries.
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {LiveBudget} from './lib/live-budget.mjs';
import {blockingError,hasGeneratedAnswer,visibleSearchUsage} from './lib/no-answer-recovery.mjs';
if(process.env.LIVE_API_TEST!=='1')throw new Error('Explicit approval required');
const VERSION='question-first-v24-partial-recovery-20261026',run='test-results/v24-api-recovery20-20261026';
const read=async p=>JSON.parse(await fs.readFile(p,'utf8'));
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const previousPlan=await read('test-results/v24-no-answer8-20261026/plan-before-inference.json');
const diagnosis=await read('outputs/final-v23-1-no-answer-audit-20261026/39건_답변미생성_상세진단.json');
const baselineSummary=await read('test-results/final-v23-1-100-20261026/summary.json');
const reusedIds=new Set(['R012','R018','R039','R086','R088']);
const cohort=[],reused=[],pending=[];
for(const c of diagnosis.cases.filter(c=>c.rows.some(r=>r.infrastructureBlocked))){
  const baselineBytes=await fs.readFile(`test-results/final-v23-1-100-20261026/${c.id}.json`);
  assert.equal(sha(baselineBytes),baselineSummary.recordHashes[c.id]);
  const baseline=JSON.parse(baselineBytes);assert.equal(baseline.result.status,'no_claims');
  assert.equal(baseline.result.verdicts.length,0,'Do not rerun answered NLI-review cases');
  const entry={id:c.id,question:c.question,baselineSHA256:sha(baselineBytes),previousStage:c.stage,
    selectionReason:'Original no_claims with explicit infrastructure_blocked; overlapping source policy retained as mixed cause.'};
  cohort.push(entry);
  if(reusedIds.has(c.id)){
    const file=c.id==='R088'?'test-results/v24-midi-approved1-20261026/R088.json':
      `test-results/v24-no-answer8-20261026-db-recovered/${c.id}.json`;
    const bytes=await fs.readFile(file),r=JSON.parse(bytes);
    assert.equal(r.question,c.question);assert.equal(r.result.pipeline_version,VERSION);
    assert.equal(r.httpStatus,200);assert.equal(r.savedAnswerMatches,true);assert.ok(hasGeneratedAnswer(r));
    reused.push({...entry,sourceFile:file,sourceSHA256:sha(bytes)});
  }else pending.push(entry);
}
assert.equal(cohort.length,25);assert.equal(reused.length,5);assert.equal(pending.length,20);
const hashes={};async function collect(dir){for(const d of(await fs.readdir(dir,{withFileTypes:true})).sort((a,b)=>a.name.localeCompare(b.name))){
  const p=dir+'/'+d.name;if(d.isDirectory()&&d.name!=='__pycache__')await collect(p);else if(d.isFile()&&p.endsWith('.py'))hashes[p]=sha(await fs.readFile(p));}}
await collect('backend/app');assert.deepEqual(hashes,previousPlan.codeHashes,'Same v24 source required to reuse results');
const codeFingerprint=sha(JSON.stringify(hashes));assert.equal(codeFingerprint,previousPlan.codeFingerprint);
const base='http://127.0.0.1:8000',health=await(await fetch(base+'/health')).json();
assert.equal(health.pipeline_version,VERSION);assert.equal(health.sql,true);assert.equal(health.nli_mode,'transformers');
assert.equal(health.llm_mode,previousPlan.health.llm_mode);assert.equal(health.nli_model,previousPlan.health.nli_model);
assert.equal(health.retrieval_profile,'general');assert.equal(health.web_search.configured,true);
const py='import hashlib,json;from pathlib import Path;print(json.dumps({"backend/"+str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path("/app/app").rglob("*.py")}))';
const check=()=>assert.deepEqual(JSON.parse(execFileSync('docker',['exec','groundcheckai-api-1','python','-c',py],{encoding:'utf8'})),hashes);
check();await fs.mkdir(run);
await fs.writeFile(run+'/plan-before-inference.json',JSON.stringify({createdAt:new Date().toISOString(),pipelineVersion:VERSION,
  codeFingerprint,codeHashes:hashes,health,cohort,reused,pending,workers:2,
  approval:'Human explicitly approved remaining20 (including4 overlapping source-policy cases), max2 total connection retries; no timeout retries.',
  humanLabelsSent:0,datasetUse:'targeted API-associated failure recovery, not independent100 accuracy'},null,2),{flag:'wx'});
const budget=await LiveBudget.open(run+'-budget.json',{pipelineVersion:VERSION,codeFingerprint,maxUniqueQuestions:20,maxConnectionRetries:2});
const records=[],recordHashes={};let cursor=0,stop=null,writes=Promise.resolve();
const retryable=r=>r.httpStatus===502&&/RemoteProtocolError|Server disconnected|ConnectTimeout/.test(JSON.stringify(r.result??{}))
  ||r.httpStatus===200&&/"error_type":"(?:RemoteProtocolError|ConnectTimeout)"/.test(JSON.stringify(r.result??{}));
async function progress(){const bytes=JSON.stringify({plannedNew:20,finishedNew:records.length,reused:5,stopReason:stop,
  updatedAt:new Date().toISOString(),recordHashes:{...recordHashes}});writes=writes.then(()=>fs.writeFile(run+'/progress.json',bytes));await writes;}
async function one(c){let attempt=0;for(;;){const r={id:c.id,question:c.question,pipelineVersion:VERSION,startedAt:new Date().toISOString()},start=Date.now();
  try{await budget.request(c.id,sha(c.question),{retry:attempt>0,run});
    await fs.writeFile(`${run}/${c.id}.request-${attempt+1}.json`,JSON.stringify({startedAt:r.startedAt,questionSHA256:sha(c.question)}),{flag:'wx'});
    console.log(`START ${c.id} attempt=${attempt+1}`);
    const response=await fetch(base+'/verify',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({question:c.question}),signal:AbortSignal.timeout(600000)});
    r.httpStatus=response.status;r.result=await response.json();r.visibleUsage=visibleSearchUsage(r.result);
    if(response.ok){assert.equal(r.result.pipeline_version,VERSION);
      const p=r.result.answer_coverage.execution_profile;
      assert.equal(p.llm_provider+':'+p.configured_llm_model,health.llm_mode);assert.equal(p.configured_nli_model,health.nli_model);
      const get=await fetch(base+'/verify/'+r.result.thread_id),saved=await get.json();
      r.savedAnswerMatches=get.ok&&saved.answer===r.result.answer&&saved.pipeline_version===VERSION;}
  }catch(e){r.error=e.name+': '+e.message;}
  r.elapsedMs=Date.now()-start;
  if(!r.error&&retryable(r)&&budget.retriesUsed<2){await fs.mkdir(run+'/failed-attempts',{recursive:true});
    await fs.writeFile(`${run}/failed-attempts/${c.id}-${attempt+1}.json`,JSON.stringify(r,null,2),{flag:'wx'});attempt++;continue;}
  const bytes=JSON.stringify(r,null,2);await fs.writeFile(`${run}/${c.id}.json`,bytes,{flag:'wx'});
  recordHashes[c.id]=sha(bytes);records.push(r);
  stop=r.error?'transport_or_version_error':blockingError(r.httpStatus,r.result)||stop;
  if(r.httpStatus===200&&!r.savedAnswerMatches)stop='saved_answer_mismatch';
  await progress();console.log(JSON.stringify({id:c.id,http:r.httpStatus,status:r.result?.status,answer:hasGeneratedAnswer(r),finishedNew:records.length,stop}));return;}}
await one(pending[cursor++]);
async function worker(){while(cursor<pending.length&&!stop)await one(pending[cursor++]);}
await Promise.all([worker(),worker()]);check();
const statuses={};for(const r of records){const key=r.result?.status??'execution_unknown';statuses[key]=(statuses[key]??0)+1;}
const summary={plannedNew:20,attemptedNew:records.length,reused:5,statusesNew:statuses,
  generatedNew:records.filter(hasGeneratedAnswer).length,savedPOSTMatches:records.filter(r=>r.savedAnswerMatches).length,
  stopReason:stop,approvedSubmissions:budget.data.events.length,connectionRetries:budget.retriesUsed,
  sameVersion20:!stop&&records.length===20&&records.every(r=>r.httpStatus===200&&r.savedAnswerMatches),
  recordHashes,humanLabelsAdded:0,completeBilling:false,
  visibleReportedSearchCredits:records.reduce((n,r)=>n+(r.visibleUsage?.visibleReportedCredits??0),0)};
await budget.retire(summary.sameVersion20?'Approved20 recovery run complete; no more paid calls.':'Stopped; inspect persisted records before any further authorization.');
await fs.writeFile(run+'/summary.json',JSON.stringify(summary,null,2),{flag:'wx'});await progress();
console.log(JSON.stringify({...summary,recordHashes:undefined}));
