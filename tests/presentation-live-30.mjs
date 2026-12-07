import fs from 'node:fs/promises';
import crypto from 'node:crypto';
if(process.env.LIVE_API_TEST!=='1') throw Error('LIVE_API_TEST=1 required');
const dir='test-results/presentation-live-30-20261010';
await fs.mkdir(dir,{recursive:true});
const raw=await fs.readFile('examples/presentation-live-30-20261010.json');
const dataset=JSON.parse(raw);
const health=await (await fetch('http://127.0.0.1:8000/health')).json();
if(health.nli_mode!=='transformers'||!health.sql||!health.web_search.configured||!health.llm_mode.startsWith('gemini:')) throw Error('Real stack required');
const plan={createdAt:new Date().toISOString(),sha256:crypto.createHash('sha256').update(raw).digest('hex'),health,count:dataset.cases.length,review:'AI-authored criteria; no human reviews auto-submitted',comparison:'retrieval-grounded initial answer vs final; not standalone LLM baseline'};
try{await fs.writeFile(`${dir}/plan.json`,JSON.stringify(plan,null,2),{flag:'wx'});}catch(e){if(e.code!=='EEXIST')throw e; const old=JSON.parse(await fs.readFile(`${dir}/plan.json`));if(old.sha256!==plan.sha256)throw Error('Frozen input changed');}
let next=0;
async function worker(){while(next<dataset.cases.length){const c=dataset.cases[next++];try{await fs.access(`${dir}/${c.id}.json`);continue;}catch{}
 console.log('START '+c.id+' '+c.question);const started=Date.now();let record;
 try{const res=await fetch('http://127.0.0.1:8000/verify',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({question:c.question}),signal:AbortSignal.timeout(600000)});const result=await res.json();record={...c,httpStatus:res.status,elapsedMs:Date.now()-started,result};if(res.ok){const saved=await (await fetch(`http://127.0.0.1:8000/history/${result.thread_id}`)).json();record.savedAnswerMatches=saved.answer===result.answer;} }
 catch(e){record={...c,httpStatus:null,elapsedMs:Date.now()-started,error:String(e)};}
 await fs.writeFile(`${dir}/${c.id}.json`,JSON.stringify(record,null,2),{flag:'wx'});
 console.log(JSON.stringify({id:c.id,http:record.httpStatus,ms:record.elapsedMs,status:record.result?.status,iteration:record.result?.iteration,answer:record.result?.answer,error:record.error||record.result?.detail}));
}}
await Promise.all([worker(),worker()]);
console.log('DONE '+dir);
