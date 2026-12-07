import fs from 'node:fs/promises';
import crypto from 'node:crypto';
if(process.env.LIVE_API_TEST!=='1')throw Error('Explicit live API mode required');
const dir='test-results/v15-intent-8-20261015';
const old=JSON.parse(await fs.readFile('examples/feedback-random-100-20261015.json'));
const ids=['R002','R003','R007','R013','R017','R079'];
const cases=[...ids.map(id=>({...old.cases.find(c=>c.id===id),set:'development_regression'})),
 {id:'NEW01',set:'fresh_diagnostic',question:'트롬본은 금관악기인가요, 목관악기인가요?'},
 {id:'NEW02',set:'fresh_diagnostic',question:'올림픽 오륜기의 고리는 몇 개인가요?'}];
const health=await(await fetch('http://127.0.0.1:8000/health')).json();
if(!health.pipeline_version.includes('v15-')||health.nli_mode!=='transformers')throw Error('Wrong runtime');
await fs.mkdir(dir);
await fs.writeFile(`${dir}/plan-before-inference.json`,JSON.stringify({health,frozenAt:new Date().toISOString(),cases,
 codeSHA256:crypto.createHash('sha256').update(await fs.readFile('backend/app/services/question_planning.py')).digest('hex'),
 scope:'Six exposed development regression questions and two fresh diagnostics, not independent gold evaluation'},null,2),{flag:'wx'});
let cursor=0;
async function worker(){while(cursor<cases.length){const c=cases[cursor++];console.log('START '+c.id);const start=Date.now();
 let record={...c};try{const response=await fetch('http://127.0.0.1:8000/verify',{method:'POST',headers:{'content-type':'application/json'},
 body:JSON.stringify({question:c.question}),signal:AbortSignal.timeout(600000)});const result=await response.json();
 record={...record,httpStatus:response.status,result,elapsedMs:Date.now()-start};
 if(response.ok&&result.thread_id){const saved=await(await fetch(`http://127.0.0.1:8000/verify/${result.thread_id}`)).json();record.savedAnswerMatches=saved.answer===result.answer&&saved.status===result.status;}
 console.log(JSON.stringify({id:c.id,http:response.status,status:result.status,answer:result.answer,plan:result.answer_coverage?.question_plan,stop:result.stop_reason}));
 }catch(e){record.error=String(e);console.log(c.id+' '+e.name);}
 await fs.writeFile(`${dir}/${c.id}.json`,JSON.stringify(record,null,2),{flag:'wx'});
}}
await Promise.all([worker(),worker()]);console.log('DONE');
