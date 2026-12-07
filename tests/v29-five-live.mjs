// User approved five selected unanswered questions. No retries or extra paid probes.
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {isDeepStrictEqual} from 'node:util';
import {LiveBudget} from './lib/live-budget.mjs';
import {hasGeneratedAnswer,visibleSearchUsage,blockingError} from './lib/no-answer-recovery.mjs';
if(process.env.LIVE_API_TEST!=='1')throw new Error('Explicit approval required');
const VERSION='question-first-v29-common-knowledge-fallback-20261026';
const remaining=process.env.V29_REMAINING4==='1';
const run='test-results/v29-five'+(remaining?'-remaining4':'')+'-20261026',out='outputs/v29-five'+(remaining?'-remaining4':'')+'-20261026';
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const read=async p=>JSON.parse(await fs.readFile(p,'utf8'));
const baselinePath='outputs/v26-recovery17-20261026/100건_최신작업현황_혼합버전_평가지표아님.json';
const baselineBytes=await fs.readFile(baselinePath),baseline=JSON.parse(baselineBytes);
const selected=(remaining?['R045','R023','R026','R085']:['R052','R045','R023','R026','R085']).map(id=>baseline.cases.find(x=>x.id===id));
assert.equal(selected.length,remaining?4:5);assert(selected.every(x=>x&&x.status==='no_claims'&&!x.hasGeneratedAnswer));
if(remaining){
 const prior=await read('test-results/v29-five-20261026/summary.json');
 assert.equal(prior.submissions,1);assert.equal(prior.cases[0].id,'R052');
}
const local={};
for(const file of await fs.readdir('backend/app',{recursive:true})){
 if(!file.endsWith('.py'))continue;
 const key='app/'+file.replaceAll('\\','/');local[key]=sha(await fs.readFile('backend/app/'+file));
}
const py="import hashlib,json,pathlib;print(json.dumps({str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in pathlib.Path('app').rglob('*.py')}))";
const check=()=>assert.deepEqual(JSON.parse(execFileSync('docker',['exec','groundcheckai-api-1','python','-c',py],{encoding:'utf8'})),local);
check();
const health=await(await fetch('http://127.0.0.1:8000/health')).json();
assert.equal(health.pipeline_version,VERSION);assert.equal(health.sql,true);assert.equal(health.nli_mode,'transformers');
const previousHashes={};
for(const s of selected){
 assert.equal(sha(await fs.readFile(s.sourceFile)),s.sourceSHA256);
 previousHashes[s.sourceFile]=s.sourceSHA256;
}
await fs.mkdir(run);
const codeFingerprint=sha(JSON.stringify(local));
await fs.writeFile(run+'/plan-before-inference.json',JSON.stringify({pipelineVersion:VERSION,codeHashes:local,
 codeFingerprint,health,selected: selected.map(({id,question,sourceFile,sourceSHA256})=>({id,question,sourceFile,sourceSHA256})),
 baselinePath,baselineSHA256:sha(baselineBytes),humanLabelsSent:0,
 approval:'Human approved five questions; zero retries; no additional model/search probes.'},null,2),{flag:'wx'});
const budget=await LiveBudget.open(run+'-budget.json',{pipelineVersion:VERSION,codeFingerprint,maxUniqueQuestions:selected.length,maxConnectionRetries:0});
const records=[];let stop=null;
for(const s of selected){
 const r={id:s.id,question:s.question,pipelineVersion:VERSION,startedAt:new Date().toISOString()};const start=Date.now();
 try{
  check();await budget.request(s.id,sha(s.question),{run});
  await fs.writeFile(run+'/'+s.id+'.request.json',JSON.stringify({startedAt:r.startedAt,questionSHA256:sha(s.question)}),{flag:'wx'});
  console.log('START '+s.id+' ('+(records.length+1)+'/5); no retries');
  const response=await fetch('http://127.0.0.1:8000/verify',{method:'POST',headers:{'content-type':'application/json'},
   body:JSON.stringify({question:s.question}),signal:AbortSignal.timeout(600000)});
  r.httpStatus=response.status;r.result=await response.json();r.visibleUsage=visibleSearchUsage(r.result);
  if(response.ok){
   assert.equal(r.result.pipeline_version,VERSION);
   const p=r.result.answer_coverage.execution_profile;
   assert.equal(p.llm_provider+':'+p.configured_llm_model,health.llm_mode);assert.equal(p.configured_nli_model,health.nli_model);
   const stored=await fetch('http://127.0.0.1:8000/verify/'+r.result.thread_id),saved=await stored.json();
   r.savedAnswerMatches=stored.ok&&saved.answer===r.result.answer&&saved.pipeline_version===VERSION
    &&isDeepStrictEqual(saved.answer_coverage.reference_explanation,r.result.answer_coverage.reference_explanation);
   assert.equal(r.savedAnswerMatches,true);
  }
  check();stop=blockingError(r.httpStatus,r.result);
 }catch(e){r.error=e.name+': '+e.message;stop=r.error;}
 r.elapsedMs=Date.now()-start;records.push(r);
 await fs.writeFile(run+'/'+r.id+'.json',JSON.stringify(r,null,2),{flag:'wx'});
 const d=r.result?.answer_coverage?.reference_explanation;
 console.log('DONE '+r.id+': '+(r.result?.status??r.httpStatus??r.error)+'; fact='+hasGeneratedAnswer(r)+'; draft='+(d?.status==='unverified'));
 if(stop){console.log('STOP '+stop);break;}
}
await budget.retire('Five-question scope finished or blocked. No further paid requests authorized.');
assert.equal(sha(await fs.readFile(baselinePath)),sha(baselineBytes));
for(const [p,h]of Object.entries(previousHashes))assert.equal(sha(await fs.readFile(p)),h);
const cases=await Promise.all(records.map(async r=>{
 const draft=r.result?.answer_coverage?.reference_explanation;
 const fact=hasGeneratedAnswer(r),prior=draft?.status==='unverified'&&!!draft.text;
 return {id:r.id,question:r.question,httpStatus:r.httpStatus,status:r.result?.status??'unknown',
  verifiedPipelineAnswer:fact,unverifiedDraftAvailable:prior,deliveryMode:draft?.delivery_mode??null,
  outcome:fact?'verification_answer':prior?'unverified_draft':'no_answer',answer:fact?r.result.answer:null,
  draft:prior?draft.text:null,stopReason:r.error??r.result?.stop_reason,savedAnswerMatches:r.savedAnswerMatches,
  finalNliClaims:r.result?.verdicts?.length??0,recordSHA256:sha(await fs.readFile(run+'/'+r.id+'.json'))};
}));
const summary={pipelineVersion:VERSION,planned:selected.length,attempted:records.length,submissions:budget.data.events.length,retries:0,
 generatedAnswers:cases.filter(c=>c.verifiedPipelineAnswer).length,
 draftOnly:cases.filter(c=>!c.verifiedPipelineAnswer&&c.unverifiedDraftAvailable).length,
 noAnswer:cases.filter(c=>c.outcome==='no_answer').length,
 completed:cases.filter(c=>c.status==='completed').length,needsReview:cases.filter(c=>c.status==='needs_review').length,
 stopReason:stop,visibleReportedSearchCredits:records.reduce((n,r)=>n+(r.visibleUsage?.visibleReportedCredits??0),0),
 completeBilling:false,previousFilesUnchanged:true,humanLabelsTransferred:0,cases};
await fs.writeFile(run+'/summary.json',JSON.stringify(summary,null,2),{flag:'wx'});
await fs.mkdir(out,{recursive:true});
await fs.writeFile(out+'/v29_5건_실제결과.json',JSON.stringify(summary,null,2),{flag:'wx'});
console.log(JSON.stringify({...summary,cases:cases.map(({id,outcome,status})=>({id,outcome,status}))}));
