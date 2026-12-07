import fs from 'node:fs/promises';
import crypto from 'node:crypto';
if(process.env.LIVE_API_TEST!=='1')throw Error('LIVE_API_TEST=1 required');
const rerun=process.env.FEEDBACK_RUN_VERSION==='v16';
const general=process.env.FEEDBACK_RUN_VERSION==='v17.1';
const workers=general&&process.env.FEEDBACK_WORKERS==='4'?4:2;
const dir=general?'test-results/feedback-random-100-v17.1-20261015':rerun?'test-results/feedback-random-100-v16-20261015':'test-results/feedback-random-100-20261015';
const bytes=await fs.readFile('examples/feedback-random-100-20261015.json');
const plan=JSON.parse(bytes);
if(plan.cases.length!==100)throw Error('Expected 100 frozen questions');
const health=await(await fetch('http://127.0.0.1:8000/health')).json();
if(health.nli_mode!=='transformers'||!health.llm_mode?.startsWith('gemini:')||!health.sql)throw Error('Real model/SQL runtime required');
if(rerun&&!health.pipeline_version.includes('v16-'))throw Error('v16 runtime required');
if(general&&!health.pipeline_version.includes('v17.1-'))throw Error('v17.1 runtime required');
if(rerun||general){const baseline=JSON.parse(await fs.readFile('test-results/feedback-random-100-20261015/plan-before-inference.json'));
 if(JSON.stringify(baseline.plan.cases)!==JSON.stringify(plan.cases))throw Error('Questions differ from frozen baseline');}
const codeHashes={};
for(const file of ['backend/app/graph.py','backend/app/services/question_planning.py','backend/app/services/semantic_selection.py','backend/app/services/llm.py','backend/app/services/web_retrieval.py','backend/app/services/tavily_search.py']){
 codeHashes[file]=crypto.createHash('sha256').update(await fs.readFile(file)).digest('hex');}
await fs.mkdir(dir); // Refuse accidental rerun and extra costs.
await fs.writeFile(`${dir}/plan-before-inference.json`,JSON.stringify({frozenAt:new Date().toISOString(),
 inputSHA256:crypto.createHash('sha256').update(bytes).digest('hex'),health,plan,codeHashes,workers,
 scope:rerun||general?'Exposed development regression rerun; no independent human gold accuracy claim':'Initial run'},null,2),{flag:'wx'});
let cursor=0,completed=0,stopReason=null;
const records=[];
async function worker(){while(cursor<plan.cases.length&&!stopReason){
 const c=plan.cases[cursor++],started=Date.now();console.log(`START ${c.id} ${c.family}`);
 let record={...c};
 try{
  const response=await fetch('http://127.0.0.1:8000/verify',{method:'POST',headers:{'content-type':'application/json'},
    body:JSON.stringify({question:c.question}),signal:AbortSignal.timeout(600000)});
  const body=await response.text();let result;try{result=JSON.parse(body);}catch{result={detail:'Non-JSON server response'};}
  record={...record,httpStatus:response.status,elapsedMs:Date.now()-started,result};
  if(response.ok&&result.thread_id){const savedResponse=await fetch(`http://127.0.0.1:8000/verify/${result.thread_id}`,{signal:AbortSignal.timeout(30000)});
   record.savedStatus=savedResponse.status;if(savedResponse.ok){const saved=await savedResponse.json();
   record.savedAnswerMatches=saved.answer===result.answer&&saved.status===result.status;}}
  if(response.status===429||/RESOURCE_EXHAUSTED|quota exceeded/i.test(result.detail??''))stopReason='quota_exhausted';
  const searchErrors=(result.answer_coverage?.retrieval??[]).flatMap(x=>x.search_diagnostics?.source_errors??[]);
  if(searchErrors.some(e=>/^tavily:HTTP (?:432|433)$/.test(e)))stopReason='web_search_quota_exhausted';
  console.log(JSON.stringify({id:c.id,http:response.status,status:result.status,kind:result.completion_kind,
    answer:result.answer,stop:result.stop_reason,elapsedMs:record.elapsedMs}));
 }catch(error){record={...record,error:error.name+': '+error.message,elapsedMs:Date.now()-started};
  console.log(`ERROR ${c.id} ${record.error}`);}
 await fs.writeFile(`${dir}/${c.id}.json`,JSON.stringify(record,null,2),{flag:'wx'});
 records.push(record);completed++;
 await fs.writeFile(`${dir}/progress.json`,JSON.stringify({planned:100,attempted:completed,inflight:cursor-completed,stopReason,updatedAt:new Date().toISOString()},null,2));
}}
await Promise.all(Array.from({length:workers},()=>worker()));
for(const c of plan.cases.slice(cursor)){const record={...c,notRun:true,reason:stopReason};records.push(record);await fs.writeFile(`${dir}/${c.id}.json`,JSON.stringify(record,null,2),{flag:'wx'});}
const counts={};for(const r of records){const key=r.notRun?'not_run':r.error?'transport_error':r.httpStatus!==200?'http_error':r.result.status;counts[key]=(counts[key]??0)+1;}
const summary={planned:100,attempted:completed,httpOK:records.filter(r=>r.httpStatus===200).length,dbMatched:records.filter(r=>r.savedAnswerMatches).length,
 statusCounts:counts,stopReason,humanJudged:0,humanNliAgreement:null,factualAccuracy:null,hallucinationReduction:null,
 runtimeVersion:health.pipeline_version,reviewerB:'not_performed'};
summary.automaticQuoteAnswers=records.filter(r=>r.result?.completion_kind==='automatic_verified'&&r.result.answer_coverage?.answer_provenance?.mode==='source_quote').length;
summary.automaticGeneratedAnswers=records.filter(r=>r.result?.completion_kind==='automatic_verified'&&r.result.answer_coverage?.answer_provenance?.mode!=='source_quote').length;
await fs.writeFile(`${dir}/summary.json`,JSON.stringify(summary,null,2),{flag:'wx'});
console.log('DONE '+JSON.stringify(summary));
