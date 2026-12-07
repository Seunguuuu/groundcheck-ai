// Approved scope: 100 verification submissions; at most 2 connection retries.
// No prior human labels, expected answers or previous model outputs are sent.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {LiveBudget} from './lib/live-budget.mjs';
import {blockingError,hasGeneratedAnswer,visibleSearchUsage} from './lib/no-answer-recovery.mjs';
if(process.env.LIVE_API_TEST!=='1')throw new Error('Explicit live approval required');
const VERSION='question-first-v23-1-domainfix-20261026';
const run='test-results/final-v23-1-100-20261026',resume=process.argv.includes('--resume');
const recoverR057=resume&&process.argv.includes('--recover-r057');
if(recoverR057&&process.env.APPROVED_R057_RECOVERY!=='1')throw new Error('Separate R057 provider-error recovery approval required');
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const codeHashes={};async function collect(dir){for(const e of(await fs.readdir(dir,{withFileTypes:true})).sort((a,b)=>a.name.localeCompare(b.name))){
  const file=dir+'/'+e.name;if(e.isDirectory()&&e.name!=='__pycache__')await collect(file);
  else if(e.isFile()&&file.endsWith('.py'))codeHashes[file]=sha(await fs.readFile(file));}}
await collect('backend/app');const codeFingerprint=sha(JSON.stringify(codeHashes));
const base='http://127.0.0.1:8000',health=await(await fetch(base+'/health')).json();
assert.equal(health.pipeline_version,VERSION);assert.equal(health.sql,true);
assert.match(health.llm_mode,/^gemini:/);assert.equal(health.nli_mode,'transformers');
assert.equal(health.web_search?.configured,true);assert.equal(health.retrieval_profile,'general');
const py='import hashlib,json;from pathlib import Path;print(json.dumps({"backend/"+str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path("/app/app").rglob("*.py")}))';
assert.deepEqual(JSON.parse(execFileSync('docker',['exec','groundcheckai-api-1','python','-c',py],{encoding:'utf8'})),codeHashes);
const image=execFileSync('docker',['inspect','groundcheckai-api-1','--format','{{.Image}}'],{encoding:'utf8'}).trim();
const cases=[];for(let i=1;i<=100;i++){
  const id='R'+String(i).padStart(3,'0'),bytes=await fs.readFile(`test-results/feedback-random-100-v17.1-20261015/${id}.json`);
  const question=JSON.parse(bytes).question;assert.equal(typeof question,'string');
  cases.push({id,question,originalFileSHA256:sha(bytes)});
}
assert.equal(new Set(cases.map(c=>c.question.normalize('NFKC').replace(/[\s\p{P}]/gu,''))).size,100);
const profile={llm:health.llm_mode,nli:health.nli_mode,nliModel:health.nli_model,retrieval:health.retrieval_profile};
let plan;
if(resume){
  plan=JSON.parse(await fs.readFile(run+'/plan-before-inference.json'));
  assert.equal(plan.pipelineVersion,VERSION);assert.equal(plan.codeFingerprint,codeFingerprint);
  assert.equal(plan.image,image);assert.deepEqual(plan.cases,cases);assert.deepEqual(plan.profile,profile);
}else{
  await fs.mkdir(run);
  plan={createdAt:new Date().toISOString(),pipelineVersion:VERSION,cases,codeFingerprint,codeHashes,image,health,profile,
    workers:2,approval:'Human approved 100 questions, at most 2 total connection retries; multiple internal Gemini/Tavily calls can occur.',
    datasetUse:'development_regression',independentHeldOutTest:false,humanLabelsSent:0,previousResultsSeeded:0};
  await fs.writeFile(run+'/plan-before-inference.json',JSON.stringify(plan,null,2),{flag:'wx'});
}
const budget=await LiveBudget.open(run+'-approved-budget.json',{
  pipelineVersion:VERSION,codeFingerprint,maxUniqueQuestions:100,maxConnectionRetries:2});
const recoveryBudget=recoverR057?await LiveBudget.open(run+'-r057-recovery-budget.json',{
  pipelineVersion:VERSION,codeFingerprint,maxUniqueQuestions:1,maxConnectionRetries:0}):null;
const records=[];
let preservedR057Hash=null;
if(resume){
  const prior=JSON.parse(await fs.readFile(run+'/progress.json'));
  for(const c of cases){
    let bytes;try{bytes=await fs.readFile(`${run}/${c.id}.json`);}catch(e){if(e.code!=='ENOENT')throw e;continue;}
    assert.equal(sha(bytes),prior.recordHashes?.[c.id],'Saved record changed; do not silently reuse');
    const r=JSON.parse(bytes);assert.equal(r.question,c.question);assert.equal(r.result?.pipeline_version,VERSION);
    assert.equal(r.httpStatus,200);assert.equal(r.savedAnswerMatches,true);
    if(c.id==='R057'&&recoverR057&&blockingError(200,r.result)==='planning_provider_error'){
      assert.equal(r.result.answer_coverage.question_plan.http_status,402);
      preservedR057Hash=sha(bytes);
      const archive=run+'/interruption-before-recovery';await fs.mkdir(archive,{recursive:true});
      for(const [name,data]of [['R057.json',bytes],['summary.json',await fs.readFile(run+'/summary.json')],['progress.json',await fs.readFile(run+'/progress.json')]]){
        try{await fs.writeFile(archive+'/'+name,data,{flag:'wx'});}catch(e){if(e.code!=='EEXIST')throw e;
          assert.equal(sha(await fs.readFile(archive+'/'+name)),sha(data),'Interrupted baseline changed');}
      }
      continue;
    }
    assert.equal(blockingError(200,r.result),null);
    records.push(r);
  }
  const unknown=budget.data.events.filter(e=>!records.some(r=>r.id===e.id)&&!(e.id==='R057'&&preservedR057Hash));
  if(unknown.length)throw new Error('Prior request has no reusable result. Audit persisted server data before any repeated paid submission: '+[...new Set(unknown.map(x=>x.id))].join(','));
  if(recoveryBudget?.data.events.length&&preservedR057Hash)throw new Error('R057 recovery already submitted without reusable success; audit server data before any paid repeat');
}
const pending=cases.filter(c=>!records.some(r=>r.id===c.id));let cursor=0,stop=null;
if(process.argv.includes('--prepare-only')){console.log(JSON.stringify({preflight:true,pipelineVersion:VERSION,
  preservedSuccessfulRecords:records.length,pending:pending.map(c=>c.id),providerRecovery:!!preservedR057Hash,
  maxAdditionalRequests:pending.length+Math.max(0,2-budget.retriesUsed),paidRequestsMade:0}));process.exit(0);}
const recordHashes={};for(const r of records)recordHashes[r.id]=sha(await fs.readFile(`${run}/${r.id}.json`));
const retryable=r=>r.httpStatus===502&&/RemoteProtocolError|Server disconnected|ConnectTimeout/.test(JSON.stringify(r.result??{}))
  ||r.httpStatus===200&&/"error_type":"(?:RemoteProtocolError|ConnectTimeout)"/.test(JSON.stringify(r.result??{}));
let progressWrites=Promise.resolve();
async function saveProgress(){const bytes=JSON.stringify({planned:100,finished:records.length,stopReason:stop,
    updatedAt:new Date().toISOString(),recordHashes:{...recordHashes}});
  progressWrites=progressWrites.then(()=>fs.writeFile(run+'/progress.json',bytes));await progressWrites;}
async function one(c){let attempt=0;for(;;){
  const r={id:c.id,question:c.question,pipelineVersion:VERSION,startedAt:new Date().toISOString()};const start=Date.now();
  try{
    const providerRecovery=c.id==='R057'&&!!preservedR057Hash;
    await (providerRecovery?recoveryBudget:budget).request(c.id,sha(c.question),{retry:attempt>0,run});
    await fs.writeFile(`${run}/${c.id}.request-${providerRecovery?'recovery-':''}${attempt+1}.json`,JSON.stringify({startedAt:r.startedAt,
      questionSHA256:sha(c.question),pipelineVersion:VERSION,attempt:attempt+1}),{flag:'wx'});
    console.log(`START ${c.id} attempt=${attempt+1}`);
    const response=await fetch(base+'/verify',{method:'POST',headers:{'content-type':'application/json'},
      body:JSON.stringify({question:c.question}),signal:AbortSignal.timeout(600000)});
    r.httpStatus=response.status;r.result=await response.json();r.visibleUsage=visibleSearchUsage(r.result);
    if(response.ok){assert.equal(r.result.pipeline_version,VERSION);
      const get=await fetch(base+'/verify/'+r.result.thread_id),saved=await get.json();
      r.savedAnswerMatches=get.ok&&saved.answer===r.result.answer&&saved.pipeline_version===VERSION;}
  }catch(e){r.error=e.name+': '+e.message;}
  r.elapsedMs=Date.now()-start;
  if(!r.error&&retryable(r)&&budget.retriesUsed<2&&!(c.id==='R057'&&preservedR057Hash)){
    await fs.mkdir(run+'/failed-attempts',{recursive:true});
    await fs.writeFile(`${run}/failed-attempts/${c.id}-${Date.now()}.json`,JSON.stringify(r,null,2),{flag:'wx'});
    attempt++;await new Promise(resolve=>setTimeout(resolve,2500));continue;
  }
  const bytes=JSON.stringify(r,null,2);
  if(c.id==='R057'&&preservedR057Hash){
    assert.equal(sha(await fs.readFile(`${run}/${c.id}.json`)),preservedR057Hash);
    assert.equal(sha(await fs.readFile(run+'/interruption-before-recovery/R057.json')),preservedR057Hash);
    await fs.writeFile(`${run}/${c.id}.json`,bytes);
  }else await fs.writeFile(`${run}/${c.id}.json`,bytes,{flag:'wx'});
  recordHashes[c.id]=sha(bytes);records.push(r);
  stop=r.error?'transport_budget_or_version_error':blockingError(r.httpStatus,r.result)||stop;
  if(r.httpStatus===200&&!r.savedAnswerMatches)stop='saved_answer_mismatch';
  await saveProgress();console.log(JSON.stringify({id:c.id,http:r.httpStatus,status:r.result?.status,
    answer:hasGeneratedAnswer(r),finished:records.length,stop}));return;
}}
// First question is part of the 100, not an extra pilot/health inference.
if(pending.length)await one(pending[cursor++]);
async function worker(){while(cursor<pending.length&&!stop)await one(pending[cursor++]);}
await Promise.all([worker(),worker()]);
const statuses={};for(const r of records){const key=r.result?.status??'error';statuses[key]=(statuses[key]??0)+1;}
const summary={planned:100,attempted:records.length,statuses,withAnswer:records.filter(hasGeneratedAnswer).length,
  savedMatches:records.filter(r=>r.savedAnswerMatches).length,stopReason:stop,
  approvedSubmissions:budget.data.events.length+(recoveryBudget?.data.events.length??0),connectionRetries:budget.retriesUsed,
  separatelyApprovedProviderRecovery:recoveryBudget?.data.events.length??0,
  sameVersion100:!stop&&records.length===100&&records.every(r=>r.httpStatus===200&&r.savedAnswerMatches&&!blockingError(200,r.result)),
  humanGoldAdded:0,previousResultsSeeded:0,reportedVisibleCredits:records.reduce((n,r)=>n+(r.visibleUsage?.visibleReportedCredits??0),0),
  completeBilling:false,recordHashes};
if(summary.sameVersion100){
  assert.deepEqual(JSON.parse(execFileSync('docker',['exec','groundcheckai-api-1','python','-c',py],{encoding:'utf8'})),codeHashes);
  await budget.retire('Approved same-version 100-question run completed; no additional paid inference allowed under this approval.');
  if(recoveryBudget)await recoveryBudget.retire('Separately approved one-time R057 recovery completed; no further provider-error repeats allowed.');
}
await fs.writeFile(run+'/summary.json',JSON.stringify(summary,null,2));await saveProgress();
console.log(JSON.stringify({...summary,recordHashes:undefined}));
