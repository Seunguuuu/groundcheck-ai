// Explicitly human-approved 12 question submissions, at most 2 connection retries.
// No expected answers or human labels are supplied to the model.
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {LiveBudget} from './lib/live-budget.mjs';
import {blockingError,hasGeneratedAnswer,visibleSearchUsage} from './lib/no-answer-recovery.mjs';
if(process.env.LIVE_API_TEST!=='1')throw new Error('Human approval required.');
const VERSION='question-first-v23-clean-context-20261025',out='test-results/v23-approved12-20261025';
const selected=[
  ['R013','problem','표·지수 원문과 직접 답변'],['R043','problem','메뉴가 섞인 근거'],
  ['R064','problem','질문 대신 관련 기술 기사를 제시'],['R086','problem','분류·예아니요 직접 답변'],
  ['R089','problem','동음이의 단위 검색·간접 인용'],['R031','problem','일반 상식 수량 근거 미확보'],
  ['R045','problem','진법 표의 직접 값'],['R078','problem','사건·연도 검색'],
  ['R001','control','부정·전칭 질문 대조'],['R003','control','분류 질문 대조'],
  ['R005','control','수치·단위 질문 대조'],['R059','control','서명·가입 사건 구분 대조']];
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const hashes={};async function collect(dir){for(const d of(await fs.readdir(dir,{withFileTypes:true})).sort((a,b)=>a.name.localeCompare(b.name))){
  const p=dir+'/'+d.name;if(d.isDirectory()&&d.name!=='__pycache__')await collect(p);else if(d.isFile()&&p.endsWith('.py'))hashes[p]=sha(await fs.readFile(p));}}
await collect('backend/app');const codeFingerprint=sha(JSON.stringify(hashes));
const base='http://127.0.0.1:8000',health=await(await fetch(base+'/health')).json();
assert.equal(health.pipeline_version,VERSION);assert.equal(health.sql,true);assert.equal(health.nli_mode,'transformers');
assert.match(health.llm_mode,/^gemini:/);assert.equal(health.web_search.configured,true);assert.equal(health.retrieval_profile,'general');
const py='import hashlib,json;from pathlib import Path;print(json.dumps({"backend/"+str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path("/app/app").rglob("*.py")}))';
const runtime=JSON.parse(execFileSync('docker',['exec','groundcheckai-api-1','python','-c',py],{encoding:'utf8'}));
assert.deepEqual(runtime,hashes,'Runtime and workspace sources must match before inference.');
const cases=[];for(const[id,group,diagnosticTarget]of selected){const bytes=await fs.readFile(`test-results/feedback-random-100-v17.1-20261015/${id}.json`);
  cases.push({id,group,diagnosticTarget,question:JSON.parse(bytes).question,inputSHA256:sha(bytes)});}
assert.equal(cases.length,12);assert.equal(new Set(cases.map(c=>c.question)).size,12);
await fs.mkdir(out);
await fs.writeFile(out+'/plan-before-inference.json',JSON.stringify({createdAt:new Date().toISOString(),cases,
  pipelineVersion:VERSION,health,codeFingerprint,codeHashes:hashes,
  image:execFileSync('docker',['inspect','groundcheckai-api-1','--format','{{.Image}}'],{encoding:'utf8'}).trim(),
  approval:'Human approved 12 questions and up to 2 total connection retries, multiple internal paid model/search calls per question.',
  datasetUse:'purposive development regression; 8 problem + 4 control, not independent accuracy evaluation',
  humanGoldAdded:0,workers:2},null,2),{flag:'wx'});
const budget=await LiveBudget.open(out+'-budget.json',{pipelineVersion:VERSION,codeFingerprint,maxUniqueQuestions:12,maxConnectionRetries:2});
const records=[];let cursor=0,stop=null;
const retryable=r=>r.httpStatus===502&&/RemoteProtocolError|Server disconnected|ConnectTimeout/.test(JSON.stringify(r.result??{}))
  ||r.httpStatus===200&&/"error_type":"(?:RemoteProtocolError|ConnectTimeout)"/.test(JSON.stringify(r.result??{}));
async function one(c){let attempt=0;for(;;){const r={id:c.id,question:c.question,group:c.group,pipelineVersion:VERSION,startedAt:new Date().toISOString()};const t=Date.now();
  try{await budget.request(c.id,sha(c.question),{retry:attempt>0,run:out});console.log(`START ${c.id} attempt=${attempt+1}`);
    const response=await fetch(base+'/verify',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({question:c.question}),signal:AbortSignal.timeout(600000)});
    r.httpStatus=response.status;r.result=await response.json();r.visibleUsage=visibleSearchUsage(r.result);
    if(response.ok){assert.equal(r.result.pipeline_version,VERSION);const saved=await fetch(base+'/verify/'+r.result.thread_id);const copy=await saved.json();
      r.savedAnswerMatches=saved.ok&&copy.answer===r.result.answer&&copy.pipeline_version===VERSION;}
  }catch(e){r.error=e.name+': '+e.message;}
  r.elapsedMs=Date.now()-t;
  if(!r.error&&retryable(r)&&budget.retriesUsed<2){await fs.mkdir(out+'/failed-attempts',{recursive:true});
    await fs.writeFile(`${out}/failed-attempts/${c.id}-${Date.now()}.json`,JSON.stringify(r,null,2),{flag:'wx'});
    attempt++;await new Promise(resolve=>setTimeout(resolve,2500));continue;}
  await fs.writeFile(`${out}/${c.id}.json`,JSON.stringify(r,null,2),{flag:'wx'});records.push(r);
  stop=r.error?'transport_budget_or_version_error':blockingError(r.httpStatus,r.result)||stop;
  if(r.httpStatus===200&&!r.savedAnswerMatches)stop='saved_answer_mismatch';
  await fs.writeFile(out+'/progress.json',JSON.stringify({planned:12,finished:records.length,stopReason:stop,updatedAt:new Date().toISOString()}));
  console.log(JSON.stringify({id:c.id,http:r.httpStatus,status:r.result?.status,answer:hasGeneratedAnswer(r),stop}));return;}}
await one(cases[cursor++]);
async function worker(){while(cursor<cases.length&&!stop)await one(cases[cursor++]);}
await Promise.all([worker(),worker()]);
const statuses={};for(const r of records){const k=r.result?.status??'error';statuses[k]=(statuses[k]??0)+1;}
const summary={planned:12,attempted:records.length,statuses,withAnswer:records.filter(hasGeneratedAnswer).length,
  savedMatches:records.filter(r=>r.savedAnswerMatches).length,stopReason:stop,approvedSubmissions:budget.data.events.length,
  connectionRetries:budget.retriesUsed,sameVersion12:records.length===12&&records.every(r=>r.httpStatus===200&&r.savedAnswerMatches),
  humanGoldAdded:0,reportedVisibleCredits:records.reduce((n,r)=>n+(r.visibleUsage?.visibleReportedCredits??0),0),completeBilling:false,recordHashes:{}};
for(const r of records)summary.recordHashes[r.id]=sha(await fs.readFile(`${out}/${r.id}.json`));
await fs.writeFile(out+'/summary.json',JSON.stringify(summary,null,2));
if(summary.sameVersion12)await budget.retire('Approved 12-case v23 diagnostic completed; no further paid runs under this approval.');
console.log(JSON.stringify({...summary,recordHashes:undefined}));
