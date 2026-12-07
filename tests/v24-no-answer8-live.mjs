// User-approved scope: eight previously unanswered questions; max two connection retries total.
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {LiveBudget} from './lib/live-budget.mjs';
import {blockingError,hasGeneratedAnswer,visibleSearchUsage} from './lib/no-answer-recovery.mjs';
if(process.env.LIVE_API_TEST!=='1')throw new Error('Human approval required');
const VERSION='question-first-v24-partial-recovery-20261026',out='test-results/v24-no-answer8-20261026';
const ids=['R012','R018','R037','R039','R052','R069','R086','R088'];
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const hashes={};async function collect(dir){for(const d of(await fs.readdir(dir,{withFileTypes:true})).sort((a,b)=>a.name.localeCompare(b.name))){
  const p=dir+'/'+d.name;if(d.isDirectory()&&d.name!=='__pycache__')await collect(p);else if(d.isFile()&&p.endsWith('.py'))hashes[p]=sha(await fs.readFile(p));}}
await collect('backend/app');const codeFingerprint=sha(JSON.stringify(hashes));
const base='http://127.0.0.1:8000',health=await(await fetch(base+'/health')).json();
assert.equal(health.pipeline_version,VERSION);assert.equal(health.sql,true);assert.equal(health.nli_mode,'transformers');
assert.match(health.llm_mode,/^gemini:/);assert.equal(health.web_search.configured,true);assert.equal(health.retrieval_profile,'general');
const py='import hashlib,json;from pathlib import Path;print(json.dumps({"backend/"+str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path("/app/app").rglob("*.py")}))';
assert.deepEqual(JSON.parse(execFileSync('docker',['exec','groundcheckai-api-1','python','-c',py],{encoding:'utf8'})),hashes);
const cases=[];for(const id of ids){const bytes=await fs.readFile(`test-results/final-v23-1-100-20261026/${id}.json`),old=JSON.parse(bytes);
  assert.equal(old.result.status,'no_claims');assert.equal(hasGeneratedAnswer(old),false);
  cases.push({id,question:old.question,baselineSHA256:sha(bytes)});}
await fs.mkdir(out);
await fs.writeFile(out+'/plan-before-inference.json',JSON.stringify({createdAt:new Date().toISOString(),pipelineVersion:VERSION,
  cases,codeHashes:hashes,codeFingerprint,health,image:execFileSync('docker',['inspect','groundcheckai-api-1','--format','{{.Image}}'],{encoding:'utf8'}).trim(),
  approval:'User selected previously unanswered questions instead of problem/control cohort, eight total; two total connection retries maximum.',
  datasetUse:'purposive development regression, not independent accuracy evaluation',humanLabelsSent:0,workers:2},null,2),{flag:'wx'});
const budget=await LiveBudget.open(out+'-budget.json',{pipelineVersion:VERSION,codeFingerprint,maxUniqueQuestions:8,maxConnectionRetries:2});
const records=[];let stop=null,cursor=0,writes=Promise.resolve();
const retryable=r=>r.httpStatus===502&&/RemoteProtocolError|Server disconnected|ConnectTimeout/.test(JSON.stringify(r.result??{}))
  ||r.httpStatus===200&&/"error_type":"(?:RemoteProtocolError|ConnectTimeout)"/.test(JSON.stringify(r.result??{}));
async function one(c){let attempt=0;for(;;){const r={id:c.id,question:c.question,pipelineVersion:VERSION,startedAt:new Date().toISOString()},t=Date.now();
  try{await budget.request(c.id,sha(c.question),{retry:attempt>0,run:out});
    await fs.writeFile(`${out}/${c.id}.request-${attempt+1}.json`,JSON.stringify({startedAt:r.startedAt,questionSHA256:sha(c.question)}),{flag:'wx'});
    console.log(`START ${c.id} attempt=${attempt+1}`);
    const response=await fetch(base+'/verify',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({question:c.question}),signal:AbortSignal.timeout(600000)});
    r.httpStatus=response.status;r.result=await response.json();r.visibleUsage=visibleSearchUsage(r.result);
    if(response.ok){assert.equal(r.result.pipeline_version,VERSION);const get=await fetch(base+'/verify/'+r.result.thread_id),saved=await get.json();
      r.savedAnswerMatches=get.ok&&saved.answer===r.result.answer&&saved.pipeline_version===VERSION;}
  }catch(e){r.error=e.name+': '+e.message;}
  r.elapsedMs=Date.now()-t;
  if(!r.error&&retryable(r)&&budget.retriesUsed<2){await fs.mkdir(out+'/failed-attempts',{recursive:true});
    await fs.writeFile(`${out}/failed-attempts/${c.id}-${attempt+1}.json`,JSON.stringify(r,null,2),{flag:'wx'});attempt++;continue;}
  await fs.writeFile(`${out}/${c.id}.json`,JSON.stringify(r,null,2),{flag:'wx'});records.push(r);
  stop=r.error?'transport_budget_or_version_error':blockingError(r.httpStatus,r.result)||stop;
  if(r.httpStatus===200&&!r.savedAnswerMatches)stop='saved_answer_mismatch';
  const bytes=JSON.stringify({planned:8,finished:records.length,stopReason:stop});
  writes=writes.then(()=>fs.writeFile(out+'/progress.json',bytes));await writes;
  console.log(JSON.stringify({id:c.id,http:r.httpStatus,status:r.result?.status,answer:hasGeneratedAnswer(r),finished:records.length,stop}));return;}}
await one(cases[cursor++]);
async function worker(){while(cursor<cases.length&&!stop)await one(cases[cursor++]);}
await Promise.all([worker(),worker()]);
const statuses={};for(const r of records){const k=r.result?.status??'error';statuses[k]=(statuses[k]??0)+1;}
const summary={planned:8,attempted:records.length,statuses,withAnswer:records.filter(hasGeneratedAnswer).length,
  savedMatches:records.filter(r=>r.savedAnswerMatches).length,stopReason:stop,approvedSubmissions:budget.data.events.length,
  connectionRetries:budget.retriesUsed,sameVersion8:!stop&&records.length===8&&records.every(r=>r.httpStatus===200&&r.savedAnswerMatches),
  humanGoldAdded:0,reportedVisibleCredits:records.reduce((n,r)=>n+(r.visibleUsage?.visibleReportedCredits??0),0),completeBilling:false,recordHashes:{}};
for(const r of records)summary.recordHashes[r.id]=sha(await fs.readFile(`${out}/${r.id}.json`));
assert.deepEqual(JSON.parse(execFileSync('docker',['exec','groundcheckai-api-1','python','-c',py],{encoding:'utf8'})),hashes);
await budget.retire(summary.sameVersion8?'Approved eight-case run completed.':'Stopped on error; no unapproved paid repeat.');
await fs.writeFile(out+'/summary.json',JSON.stringify(summary,null,2));
console.log(JSON.stringify({...summary,recordHashes:undefined}));
