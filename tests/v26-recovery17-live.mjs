// Explicit approval: v25 residual16 + R014 quality control, max2 connection retries.
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {LiveBudget} from './lib/live-budget.mjs';
import {blockingError,hasGeneratedAnswer,visibleSearchUsage} from './lib/no-answer-recovery.mjs';
if(process.env.LIVE_API_TEST!=='1')throw new Error('Explicit approval required');
const VERSION='question-first-v26-intent-context-recovery-20261026';
const run='test-results/v26-recovery17-20261026',base='http://127.0.0.1:8000';
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const read=async p=>JSON.parse(await fs.readFile(p,'utf8'));
const previous=await read('outputs/v25-no-answer22-20261026/22건_실제재시험_비교결과.json');
const pending=previous.cases.filter(c=>!c.generated||c.id==='R014').map(c=>({id:c.id,question:c.question,
  role:c.id==='R014'?'previous_generated_source_date_error_control':'previous_no_answer',
  previousStage:c.stage,previousStatus:c.status,sourceFile:c.sourceFile,sourceSHA256:c.sourceSHA256,
  previousVersion:'question-first-v25-candidate-recall-20261026'}));
assert.equal(pending.length,17);assert.equal(pending.filter(c=>c.role==='previous_no_answer').length,16);
for(const c of pending){const bytes=await fs.readFile(c.sourceFile);assert.equal(sha(bytes),c.sourceSHA256);
  const r=JSON.parse(bytes);assert.equal(r.question,c.question);
  assert.equal(hasGeneratedAnswer(r),c.id==='R014');}
const hashes={};async function collect(dir){for(const d of(await fs.readdir(dir,{withFileTypes:true})).sort((a,b)=>a.name.localeCompare(b.name))){
  const p=dir+'/'+d.name;if(d.isDirectory()&&d.name!=='__pycache__')await collect(p);else if(d.isFile()&&p.endsWith('.py'))hashes[p]=sha(await fs.readFile(p));}}
await collect('backend/app');const codeFingerprint=sha(JSON.stringify(hashes));
assert.deepEqual(hashes,(await read('outputs/v26-local-20261026/v26_저장로그_로컬재생.json')).codeHashes);
const health=await(await fetch(base+'/health')).json();
assert.equal(health.pipeline_version,VERSION);assert.equal(health.sql,true);assert.equal(health.nli_mode,'transformers');
assert.equal(health.retrieval_profile,'general');assert.equal(health.web_search.configured,true);
const py='import hashlib,json;from pathlib import Path;print(json.dumps({"backend/"+str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path("/app/app").rglob("*.py")}))';
const check=()=>assert.deepEqual(JSON.parse(execFileSync('docker',['exec','groundcheckai-api-1','python','-c',py],{encoding:'utf8'})),hashes);
check();await fs.mkdir(run);
await fs.writeFile(run+'/plan-before-inference.json',JSON.stringify({pipelineVersion:VERSION,
  createdAt:new Date().toISOString(),codeHashes:hashes,codeFingerprint,health,pending,workers:2,
  approval:'Human approved v26 residual16 + one previous date-error control, max2 total connection retries; no timeout automatic retries.',
  humanLabelsSent:0,datasetUse:'targeted failure recovery and one quality control; not independent full100 accuracy'},null,2),{flag:'wx'});
const budget=await LiveBudget.open(run+'-budget.json',{pipelineVersion:VERSION,codeFingerprint,maxUniqueQuestions:17,maxConnectionRetries:2});
const records=[],recordHashes={};let cursor=0,stop=null,writes=Promise.resolve();
const retryable=r=>r.httpStatus===502&&/RemoteProtocolError|Server disconnected|ConnectTimeout/.test(JSON.stringify(r.result??{}))
  ||r.httpStatus===200&&/"error_type":"(?:RemoteProtocolError|ConnectTimeout)"/.test(JSON.stringify(r.result??{}));
async function progress(){const bytes=JSON.stringify({planned:17,finished:records.length,stopReason:stop,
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
  await progress();console.log(JSON.stringify({id:c.id,http:r.httpStatus,status:r.result?.status,answer:hasGeneratedAnswer(r),finished:records.length,stop}));return;}}
await one(pending[cursor++]);
async function worker(){while(cursor<pending.length&&!stop)await one(pending[cursor++]);}
await Promise.all([worker(),worker()]);check();
const statuses={};for(const r of records){const key=r.result?.status??'execution_unknown';statuses[key]=(statuses[key]??0)+1;}
const summary={planned:17,attempted:records.length,statuses,generated:records.filter(hasGeneratedAnswer).length,
  recoveredFrom16:records.filter(r=>r.id!=='R014'&&hasGeneratedAnswer(r)).length,
  savedPOSTMatches:records.filter(r=>r.savedAnswerMatches).length,stopReason:stop,
  approvedSubmissions:budget.data.events.length,connectionRetries:budget.retriesUsed,
  sameVersion17:!stop&&records.length===17&&records.every(r=>r.httpStatus===200&&r.savedAnswerMatches),
  recordHashes,humanLabelsAdded:0,completeBilling:false,
  visibleReportedSearchCredits:records.reduce((n,r)=>n+(r.visibleUsage?.visibleReportedCredits??0),0)};
await budget.retire(summary.sameVersion17?'Approved17 complete; no more paid calls.':'Stopped; inspect persisted records before further action.');
await fs.writeFile(run+'/summary.json',JSON.stringify(summary,null,2),{flag:'wx'});await progress();
console.log(JSON.stringify({...summary,recordHashes:undefined}));
