import fs from 'node:fs/promises';
import crypto from 'node:crypto';
if(process.env.LIVE_API_TEST!=='1')throw Error('Explicit live API mode required');
const dir='test-results/v16-semantic-4-20261015';
const cases=[
 {id:'REG01',set:'exposed_regression',question:'현무암은 변성암인가요?'},
 {id:'REG02',set:'exposed_regression',question:'트롬본은 금관악기인가요, 목관악기인가요?'},
 {id:'NEW01',set:'fresh_diagnostic',question:'클라리넷은 금관악기인가요, 목관악기인가요?'},
 {id:'NEW02',set:'fresh_diagnostic',question:'큐는 후입선출 자료구조인가요, 선입선출 자료구조인가요?'}];
const health=await(await fetch('http://127.0.0.1:8000/health')).json();
if(!health.pipeline_version.includes('v16-')||health.nli_mode!=='transformers')throw Error('Wrong runtime');
await fs.mkdir(dir);
const hashes={};for(const file of ['question_planning.py','semantic_selection.py','llm.py'])hashes[file]=crypto.createHash('sha256').update(await fs.readFile(`backend/app/services/${file}`)).digest('hex');
await fs.writeFile(`${dir}/plan-before-inference.json`,JSON.stringify({health,cases,hashes,
 frozenAt:new Date().toISOString(),scope:'Two exposed regressions and two fresh diagnostics; no human gold or accuracy claim'},null,2),{flag:'wx'});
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
