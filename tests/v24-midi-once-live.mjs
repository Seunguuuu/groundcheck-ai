// Separately approved MIDI-only retry, maximum ONE new verification submission.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {LiveBudget} from './lib/live-budget.mjs';
import {hasGeneratedAnswer,visibleSearchUsage} from './lib/no-answer-recovery.mjs';
if(process.env.LIVE_API_TEST!=='1')throw new Error('Separate one-time human approval required');
const original='test-results/v24-no-answer8-20261026',out='test-results/v24-midi-approved1-20261026';
const plan=JSON.parse(await fs.readFile(original+'/plan-before-inference.json'));
const selected=plan.cases.find(c=>c.id==='R088');assert.ok(selected);
const base='http://127.0.0.1:8000',sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const py='import hashlib,json;from pathlib import Path;print(json.dumps({"backend/"+str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path("/app/app").rglob("*.py")}))';
const checkCode=()=>assert.deepEqual(JSON.parse(execFileSync('docker',['exec','groundcheckai-api-1','python','-c',py],{encoding:'utf8'})),plan.codeHashes);
checkCode();await fs.mkdir(out);
const initial=JSON.parse(await fs.readFile(original+'/R088.json'));
async function savedMatches(){
  const response=await fetch(base+'/history?limit=100&q='+encodeURIComponent(selected.question));assert.equal(response.status,200);
  const {items}=await response.json(),matches=[];
  for(const row of items.filter(r=>r.question===selected.question&&Date.parse(r.created_at)>=Date.parse(initial.startedAt))){
    const get=await fetch(base+'/verify/'+row.id);assert.equal(get.status,200);const result=await get.json();
    if(result.pipeline_version===plan.pipelineVersion)matches.push({row,result});
  }
  assert.ok(matches.length<=1,'More than one matching run: do not guess or resubmit');
  return matches[0];
}
let existing=await savedMatches(),restarted=false;
if(!existing){
  console.log('No saved result; stopping the previous unfinished request before any new paid call.');
  execFileSync('docker',['restart','-t','10','groundcheckai-api-1'],{encoding:'utf8'});restarted=true;
  let ready=false;const deadline=Date.now()+120000;
  while(Date.now()<deadline){
    try{const response=await fetch(base+'/health',{signal:AbortSignal.timeout(3000)}),health=await response.json();
      if(response.ok){assert.equal(health.pipeline_version,plan.pipelineVersion);assert.equal(health.sql,true);ready=true;break;}}
    catch(e){if(e.code==='ERR_ASSERTION')throw e;}
    await new Promise(resolve=>setTimeout(resolve,2000));
  }
  assert.ok(ready,'Server did not become ready; no paid request sent');
  checkCode();existing=await savedMatches();
}
const record={id:'R088',question:selected.question,pipelineVersion:plan.pipelineVersion,
  startedAt:new Date().toISOString(),serverRestarted:restarted};
let budget=null;
if(existing){
  Object.assign(record,{httpStatus:200,responseOrigin:'GET late persisted result; no new POST',
    savedRecordFetched:true,result:existing.result});
}else{
  budget=await LiveBudget.open(out+'-budget.json',{pipelineVersion:plan.pipelineVersion,
    codeFingerprint:plan.codeFingerprint,maxUniqueQuestions:1,maxConnectionRetries:0});
  await fs.writeFile(out+'/plan-before-inference.json',JSON.stringify({case:selected,pipelineVersion:plan.pipelineVersion,
    codeFingerprint:plan.codeFingerprint,codeHashes:plan.codeHashes,serverRestarted:restarted,
    approval:'Human explicitly approved one additional MIDI submission; no retries; old timeout preserved.'},null,2),{flag:'wx'});
  await budget.request('R088',sha(selected.question),{run:out});
  console.log('START R088 additional approved attempt, no retries');
  try{
    const response=await fetch(base+'/verify',{method:'POST',headers:{'content-type':'application/json'},
      body:JSON.stringify({question:selected.question}),signal:AbortSignal.timeout(600000)});
    record.httpStatus=response.status;record.result=await response.json();
    if(response.ok){assert.equal(record.result.pipeline_version,plan.pipelineVersion);
      const get=await fetch(base+'/verify/'+record.result.thread_id),saved=await get.json();
      record.savedAnswerMatches=get.ok&&saved.answer===record.result.answer&&saved.pipeline_version===plan.pipelineVersion;}
  }catch(e){record.error=e.name+': '+e.message;}
  await budget.retire('One separately approved MIDI request consumed; no further paid retries.');
}
record.visibleUsage=visibleSearchUsage(record.result);
record.elapsedMs=Date.now()-Date.parse(record.startedAt);
await fs.writeFile(out+'/R088.json',JSON.stringify(record,null,2),{flag:'wx'});
checkCode();
const summary={id:'R088',newPaidSubmissions:budget?.data.events.length??0,serverRestarted:restarted,
  httpStatus:record.httpStatus,status:record.result?.status??'execution_unknown',
  withAnswer:hasGeneratedAnswer(record),savedAnswerMatches:record.savedAnswerMatches??null,
  savedRecordFetched:record.savedRecordFetched??false,error:record.error,recordSHA256:sha(await fs.readFile(out+'/R088.json'))};
await fs.writeFile(out+'/summary.json',JSON.stringify(summary,null,2),{flag:'wx'});
console.log(JSON.stringify(summary));
