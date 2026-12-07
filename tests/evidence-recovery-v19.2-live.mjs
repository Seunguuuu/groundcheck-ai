// Bounded live smoke test. No benchmark labels or review files are changed.
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import {hasGeneratedAnswer,visibleSearchUsage,blockingError} from './lib/no-answer-recovery.mjs';
if(process.env.LIVE_API_TEST!=='1')throw new Error('LIVE_API_TEST=1 required');
const base='http://127.0.0.1:8000';
const tag=process.env.LIVE_RUN_TAG??'';
if(tag&&!/^[a-z0-9-]{1,60}$/.test(tag))throw new Error('Invalid live run tag');
const out='test-results/evidence-recovery-v19.2-20261025'+(tag?'-'+tag:'');
const ids=['R056','R059','R078','R100'];
const cases=[];
for(const id of ids){const raw=await fs.readFile(`test-results/recovery-no-answer-v19-20261025/${id}.json`);
  const old=JSON.parse(raw);cases.push({id,question:old.question,baselineHash:crypto.createHash('sha256').update(raw).digest('hex')});}
const health=await(await fetch(`${base}/health`,{signal:AbortSignal.timeout(30000)})).json();
if(health.pipeline_version!=='question-first-v19.2-context-evidence-20261025' || !health.sql
  || health.nli_mode!=='transformers'||!health.web_search?.configured)throw new Error('Backend not ready');
await fs.mkdir(out); // Fail closed: never overwrite a previous experiment.
const codeHashes={};
for(const file of ['graph.py','services/llm.py','services/question_planning.py','services/semantic_selection.py',
  'services/passage_quality.py','services/tavily_search.py','services/completion_policy.py'])
  codeHashes[file]=crypto.createHash('sha256').update(await fs.readFile(`backend/app/${file}`)).digest('hex');
await fs.writeFile(`${out}/plan-before-inference.json`,JSON.stringify({createdAt:new Date().toISOString(),cases,health,codeHashes,
  scope:'4 selected development failures, not held-out or overall accuracy; no reviewer labels changed'},null,2));
let stop=null;const records=[];
for(const c of cases){
  console.log(`START ${c.id}`);let record={id:c.id,question:c.question,startedAt:new Date().toISOString()};
  try{
    const response=await fetch(`${base}/verify`,{method:'POST',headers:{'content-type':'application/json'},
      body:JSON.stringify({question:c.question}),signal:AbortSignal.timeout(600000)});
    record.httpStatus=response.status;record.result=await response.json();
    record.visibleUsage=visibleSearchUsage(record.result);
    stop=blockingError(response.status,record.result);
    const errors=(record.result.answer_coverage?.retrieval??[]).filter(r=>r.semantic_relevance?.status==='failed');
    if(errors.some(r=>r.semantic_relevance.failure_kind==='provider_error'))stop='selection_provider_error';
    if(response.ok&&record.result.thread_id){const saved=await fetch(`${base}/verify/${record.result.thread_id}`);
      record.savedStatus=saved.status;record.savedAnswerMatches=saved.ok&&(await saved.json()).answer===record.result.answer;}
  }catch(e){record.error=e.name;stop='transport_error';}
  await fs.writeFile(`${out}/${c.id}.json`,JSON.stringify(record,null,2),{flag:'wx'});records.push(record);
  console.log(JSON.stringify({id:c.id,http:record.httpStatus,status:record.result?.status,
    answerProduced:hasGeneratedAnswer(record),stop}));if(stop)break;
}
const summary={planned:4,attempted:records.length,withAnswer:records.filter(hasGeneratedAnswer).length,
  stopReason:stop,humanJudgmentsAdded:0,full100Run:false,
  visibleReportedCredits:records.reduce((n,r)=>n+(r.visibleUsage?.visibleReportedCredits??0),0),completeBilling:false,
  details:records.map(r=>({id:r.id,status:r.result?.status,answerProduced:hasGeneratedAnswer(r),
    savedAnswerMatches:r.savedAnswerMatches,retrieval:r.result?.answer_coverage?.retrieval?.map(a=>({query:a.query,status:a.status,selected:a.selected}))}))};
await fs.writeFile(`${out}/summary.json`,JSON.stringify(summary,null,2));console.log(JSON.stringify(summary));
