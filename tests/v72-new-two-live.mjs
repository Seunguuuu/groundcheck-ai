// Explicitly approved two questions. No automatic new paid retries.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {executeFrozenJob,frozenJobId,evaluationProfile,validateExecutedProfile} from './lib/final-job-runner.mjs';
if(process.env.LIVE_API_TEST!=='1')throw Error('Explicit two-question approval required');
const v73=process.argv.includes('--approved-v73-retest');
const v74=process.argv.includes('--approved-v74-retest');
const v75=process.argv.includes('--approved-v75-retest');
const v76=process.argv.includes('--approved-v76-retest');
const v77=process.argv.includes('--approved-v77-retest');
const base='http://127.0.0.1:8000',version=v77?'question-first-v77-relation-gain-20261108':v76?'question-first-v76-context-novelty-20261108':v75?'question-first-v75-relation-budget-20261108':v74?'question-first-v74-direct-negation-20261108':v73?'question-first-v73-classification-roles-20261108':'question-first-v72-source-coherence-20261108';
const retest=process.argv.includes('--paid-retest-after-402');
assert.ok([v73,v74,v75,v76,v77,retest].filter(Boolean).length<=1,'Use a single explicit approval scope');
const originalDir='test-results/v72-new-two-20261108';
const dir=v77?'test-results/v77-retest-two-20261108':v76?'test-results/v76-retest-two-20261108':v75?'test-results/v75-retest-two-20261108':v74?'test-results/v74-retest-two-20261108':v73?'test-results/v73-retest-two-20261108':retest?'test-results/v72-paid-retest-two-20261108':originalDir;
const cases=[{id:'N001',question:'카멜레온은 양서류인가요?'},{id:'N002',question:'천산갑은 포유류인가요?'}];
const hash=b=>crypto.createHash('sha256').update(b).digest('hex');
const hashes={};
async function collect(dir){for(const e of (await fs.readdir(dir,{withFileTypes:true})).sort((a,b)=>a.name.localeCompare(b.name))){
  const f=dir+'/'+e.name;if(e.isDirectory()&&e.name!=='__pycache__')await collect(f);
  else if(e.isFile()&&f.endsWith('.py'))hashes[f]=hash(await fs.readFile(f));}}
await collect('backend/app');
const prior402={};
const previousRecords={};
if(v73||v74||v75||v76||v77){
  for(const c of cases){
    const f=(v77?'test-results/v76-retest-two-20261108/':v76?'test-results/v75-retest-two-20261108/':v75?'test-results/v74-retest-two-20261108/':v74?'test-results/v73-retest-two-20261108/':'test-results/v72-paid-retest-two-20261108/')+c.id+'.json',bytes=await fs.readFile(f);
    assert.equal(JSON.parse(bytes).question,c.question);
    previousRecords[f]=hash(bytes);
  }
}
if(retest){
  const previous=JSON.parse(await fs.readFile(originalDir+'/plan.json'));
  assert.deepEqual(previous.code_hashes,hashes,'Do not mix a new code version into payment-only retest');
  for(const c of cases){
    const bytes=await fs.readFile(originalDir+'/'+c.id+'.json'),r=JSON.parse(bytes);
    assert.equal(r.question,c.question);assert.equal(r.result?.answer_coverage?.question_plan?.http_status,402);
    prior402[c.id]=hash(bytes);
  }
}
const py='import hashlib,json;from pathlib import Path;print(json.dumps({"backend/"+str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path("/app/app").rglob("*.py")}))';
const check=()=>assert.deepEqual(JSON.parse(execFileSync('docker',['exec','groundcheckai-api-1','python','-c',py],{encoding:'utf8'})),hashes);
check();
const health=await (await fetch(base+'/health')).json(),profile=evaluationProfile(health,version);
await fs.mkdir(dir,{recursive:true});
let plan;
try{plan=JSON.parse(await fs.readFile(dir+'/plan.json'));assert.deepEqual(plan.cases,cases);assert.deepEqual(plan.code_hashes,hashes);assert.deepEqual(plan.profile,profile);}
catch(e){if(e.code!=='ENOENT')throw e;
  plan={created_at:new Date().toISOString(),version,cases,code_hashes:hashes,profile,
    approved_questions:2,new_paid_retries:0,internal_provider_calls_may_be_multiple:true,
    ...(retest?{separate_payment_retest_approved:true,original_402_record_hashes:prior402}:{}),
    ...(v73?{v73_retest_approved:true,previous_record_hashes:previousRecords}:{}),
    ...(v74?{v74_retest_approved:true,previous_record_hashes:previousRecords}:{}),
    ...(v75?{v75_retest_approved:true,previous_record_hashes:previousRecords}:{}),
    ...(v76?{v76_retest_approved:true,previous_record_hashes:previousRecords}:{}),
    ...(v77?{v77_retest_approved:true,previous_record_hashes:previousRecords}:{}),
    previous_answers_or_labels_sent:false,independent_accuracy_benchmark:false};
  await fs.writeFile(dir+'/plan.json',JSON.stringify(plan,null,2),{flag:'wx'});}
const planHash=hash(await fs.readFile(dir+'/plan.json'));
const summaries=[];
for(const c of cases){
  check();const jobId=frozenJobId(planHash,c.id),path=dir+'/'+c.id+'.json';
  try{const saved=JSON.parse(await fs.readFile(path));assert.equal(saved.question,c.question);assert.equal(saved.job_id,jobId);
    summaries.push(saved);console.log('REUSE '+c.id);continue;}catch(e){if(e.code!=='ENOENT')throw e;}
  const requestFile=dir+'/'+c.id+'.request.json';let submit=false,request;
  try{request=JSON.parse(await fs.readFile(requestFile));assert.equal(request.job_id,jobId);}
  catch(e){if(e.code!=='ENOENT')throw e;
    request={job_id:jobId,question:c.question,started_at:new Date().toISOString(),submission_uncertain:true};
    await fs.writeFile(requestFile,JSON.stringify(request,null,2),{flag:'wx'});submit=true;}
  console.log('START '+c.id+' '+c.question+' '+jobId+' submit='+submit);
  const snapshot=await executeFrozenJob({base,jobId,question:c.question,version,allowSubmit:submit,pollLimit:900,
    observe:async s=>fs.writeFile(dir+'/'+c.id+'.latest.json',JSON.stringify(s,null,2))});
  const result=snapshot.result??null;
  if(result)validateExecutedProfile(result,profile);
  const record={id:c.id,question:c.question,job_id:jobId,pipeline_version:version,job_status:snapshot.status,
    started_at:request.started_at,elapsed_ms:Date.now()-Date.parse(request.started_at),result,error:snapshot.error??null};
  await fs.writeFile(path,JSON.stringify(record,null,2),{flag:'wx'});
  summaries.push(record);check();
  console.log(JSON.stringify({id:c.id,job_status:record.job_status,status:result?.status,answer:result?.answer,
    completion_kind:result?.completion_kind,seconds:record.elapsed_ms/1000}));
}
await fs.writeFile(dir+'/summary.json',JSON.stringify({version,records:summaries.map(r=>({
  id:r.id,question:r.question,job_status:r.job_status,status:r.result?.status,answer:r.result?.answer,
  completion_kind:r.result?.completion_kind,elapsed_ms:r.elapsed_ms,
  claims:r.result?.verdicts?.map(v=>({claim:v.claim,label:v.label,confidence:v.confidence,
    evidence:v.evidence})),polarity:r.result?.answer_coverage?.polarity_audit,
  quality:r.result?.answer_coverage?.answer_quality,delivery:r.result?.response_delivery,
  result_sha256:hash(Buffer.from(JSON.stringify(r)))}))},null,2),{flag:'wx'});
