// Paid requests require explicit opt-in; only the frozen no-answer subset runs.
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {chooseRecoveryCases,hasGeneratedAnswer,visibleSearchUsage,blockingError} from './lib/no-answer-recovery.mjs';
if(process.env.LIVE_API_TEST!=='1')throw new Error('LIVE_API_TEST=1 required');
const root='test-results/feedback-random-100-v17.1-20261015';
const out='test-results/recovery-no-answer-v19-20261025';
const base='http://127.0.0.1:8000';
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const originals=[],inputHashes={};
for(let i=1;i<=100;i++){
  const id='R'+String(i).padStart(3,'0'),raw=await fs.readFile(`${root}/${id}.json`);
  inputHashes[id]=sha(raw);originals.push(JSON.parse(raw));
}
const cases=chooseRecoveryCases(originals);
const health=await(await fetch(`${base}/health`,{signal:AbortSignal.timeout(30000)})).json();
if(health.pipeline_version!=='question-first-v19.1-general-replay-20261025'
  || health.retrieval_profile!=='general' || health.nli_mode!=='transformers'
  || !health.llm_mode?.startsWith('gemini:') || !health.sql || !health.web_search?.configured || !health.web_search?.enabled)
  throw new Error('New real-model/SQL/general-search backend is not ready');
const codeHashes={};for(const file of ['main.py','graph.py','config.py','services/llm.py','services/question_planning.py','services/web_retrieval.py','services/answer_extraction.py','services/evidence_trace.py'])
  codeHashes[file]=sha(await fs.readFile(`backend/app/${file}`));
const resume=process.argv.includes('--resume');
if(resume){const plan=JSON.parse(await fs.readFile(`${out}/plan-before-inference.json`));
  if(JSON.stringify(plan.cases)!==JSON.stringify(cases)||JSON.stringify(plan.inputHashes)!==JSON.stringify(inputHashes)
    ||JSON.stringify(plan.codeHashes)!==JSON.stringify(codeHashes))throw new Error('Frozen inputs/code differ');
}else{
  await fs.mkdir(out);
  const imageId=execFileSync('docker',['image','inspect','groundcheckai-api','--format','{{.Id}}'],{encoding:'utf8'}).trim();
  await fs.writeFile(`${out}/plan-before-inference.json`,JSON.stringify({createdAt:new Date().toISOString(),imageId,cases,
    inputHashes,codeHashes,health,workers:2,scope:'42 old no-answer cases only; original 58 answers unchanged; mixed-version review set, not a fresh whole-100 benchmark'},null,2),{flag:'wx'});
}
const records=[];const pending=[];
for(const c of cases){try{records.push(JSON.parse(await fs.readFile(`${out}/${c.id}.json`)));}
  catch(e){if(e.code!=='ENOENT')throw e;pending.push(c);}}
let cursor=0,stop=null,active=0;
async function saveProgress(){await fs.writeFile(`${out}/progress.json`,JSON.stringify({planned:cases.length,finished:records.length,
  inFlight:active,stopReason:stop,updatedAt:new Date().toISOString()},null,2));}
async function run(c){
  const started=Date.now();active++;console.log(`START ${c.id}`);
  let record={id:c.id,question:c.question,startedAt:new Date().toISOString()};
  try {
    const response=await fetch(`${base}/verify`,{method:'POST',headers:{'content-type':'application/json'},
      body:JSON.stringify({question:c.question}),signal:AbortSignal.timeout(600000)});
    const result=await response.json();record={...record,httpStatus:response.status,result,elapsedMs:Date.now()-started};
    stop=blockingError(response.status,result)||stop;
    record.visibleUsage=visibleSearchUsage(result);
    if(response.ok&&result.thread_id){const saved=await fetch(`${base}/verify/${result.thread_id}`,{signal:AbortSignal.timeout(30000)});
      record.savedStatus=saved.status;if(saved.ok){const copy=await saved.json();record.savedAnswerMatches=copy.answer===result.answer;}}
  }catch(e){record={...record,error:e.name+': '+e.message,elapsedMs:Date.now()-started};stop='transport_or_response_error';}
  await fs.writeFile(`${out}/${c.id}.json`,JSON.stringify(record,null,2),{flag:'wx'});
  records.push(record);active--;await saveProgress();
  console.log(JSON.stringify({id:c.id,http:record.httpStatus,status:record.result?.status,
    answerProduced:hasGeneratedAnswer(record),visibleUsage:record.visibleUsage,elapsedMs:record.elapsedMs,stop}));
}
// One designated subset question validates credentials before concurrent work.
if(pending.length)await run(pending[cursor++]);
async function worker(){while(cursor<pending.length&&!stop)await run(pending[cursor++]);}
await Promise.all([worker(),worker()]);
const statuses={};for(const r of records){const key=r.error?'transport_error':r.httpStatus!==200?'http_error':r.result.status;statuses[key]=(statuses[key]??0)+1;}
const summary={planned:cases.length,attempted:records.length,notRun:cases.length-records.length,
  withAnswer:records.filter(hasGeneratedAnswer).length,
  stillNoAnswer:records.filter(r=>r.httpStatus===200&&!hasGeneratedAnswer(r)).length,statuses,stopReason:stop,
  visibleReportedCredits:records.reduce((n,r)=>n+(r.visibleUsage?.visibleReportedCredits??0),0),completeBilling:false,
  unchangedOriginalAnswers:100-cases.length,humanGoldNew:0,full100NewRun:false};
await fs.writeFile(`${out}/summary.json`,JSON.stringify(summary,null,2));
console.log('DONE '+JSON.stringify(summary));
