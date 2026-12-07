import fs from 'node:fs/promises';
import crypto from 'node:crypto';
if(process.env.LIVE_API_TEST!=='1')throw Error('Explicit live API mode required');
const followup=process.env.V17_PHASE==='followup4';
const dir=followup?'test-results/v17.1-followup-4-20261015':'test-results/v17-general-16-20261015';
const {plan}=JSON.parse(await fs.readFile('test-results/feedback-random-100-v16-20261015/plan-before-inference.json'));
const rows=await Promise.all(plan.cases.map(async c=>JSON.parse(await fs.readFile(`test-results/feedback-random-100-v16-20261015/${c.id}.json`))));
const hash=id=>crypto.createHash('sha256').update('v17-development-triage-20261015:'+id).digest('hex');
let cases=[];
for(const category of ['event','number','negation','classification']){
 const group=rows.filter(r=>r.category===category).sort((a,b)=>hash(a.id).localeCompare(hash(b.id)));
 cases.push(...group.filter(r=>r.result.completion_kind!=='automatic_verified').slice(0,3).map(r=>({id:r.id,category,question:r.question,set:'exposed_failed_regression'})),
  ...group.filter(r=>r.result.completion_kind==='automatic_verified').slice(0,1).map(r=>({id:r.id,category,question:r.question,set:'exposed_completed_control'})));
}
if(followup)cases=['R034','R028','R014','R018'].map(id=>{const r=rows.find(x=>x.id===id);return {id,category:r.category,question:r.question,set:'exposed_followup_regression'};});
const health=await(await fetch('http://127.0.0.1:8000/health')).json();
if(!/v17[.-]/.test(health.pipeline_version)||health.nli_mode!=='transformers')throw Error('Wrong runtime');
await fs.mkdir(dir);
const hashes={};for(const file of ['backend/app/graph.py','backend/app/services/question_planning.py','backend/app/services/semantic_selection.py','backend/app/services/llm.py','backend/app/services/web_retrieval.py','backend/app/services/tavily_search.py'])hashes[file]=crypto.createHash('sha256').update(await fs.readFile(file)).digest('hex');
await fs.writeFile(`${dir}/plan-before-inference.json`,JSON.stringify({health,cases,hashes,frozenAt:new Date().toISOString(),
 scope:'12 exposed failures and 4 exposed controls selected by fixed hash within each category. Development diagnostics only, no gold accuracy.'},null,2),{flag:'wx'});
let cursor=0;
async function worker(){while(cursor<cases.length){const c=cases[cursor++];console.log('START '+c.id);const start=Date.now();let record={...c};
 try{const response=await fetch('http://127.0.0.1:8000/verify',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({question:c.question}),signal:AbortSignal.timeout(600000)});
 const result=await response.json();record={...record,httpStatus:response.status,result,elapsedMs:Date.now()-start};
 if(response.ok&&result.thread_id){const saved=await(await fetch(`http://127.0.0.1:8000/verify/${result.thread_id}`)).json();record.savedAnswerMatches=saved.answer===result.answer&&saved.status===result.status;}
 console.log(JSON.stringify({id:c.id,http:response.status,status:result.status,answer:result.answer,coverage:result.answer_coverage?.status}));
 }catch(e){record.error=String(e);console.log(c.id+' '+e.name);}
 await fs.writeFile(`${dir}/${c.id}.json`,JSON.stringify(record,null,2),{flag:'wx'});
}}
await Promise.all([worker(),worker()]);console.log('DONE');
