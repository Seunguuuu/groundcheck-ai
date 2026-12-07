import fs from 'node:fs/promises';
import crypto from 'node:crypto';
if(process.env.LIVE_API_TEST!=='1')throw Error('Explicit live API mode required');
const dir='test-results/v15-rock-followup-20261015';
await fs.mkdir(dir);
const question='현무암은 변성암인가요?';
const health=await(await fetch('http://127.0.0.1:8000/health')).json();
if(!health.pipeline_version.includes('v15-'))throw Error('Wrong runtime');
await fs.writeFile(`${dir}/plan-before-inference.json`,JSON.stringify({question,health,
 scope:'Exposed single development follow-up, not independent evaluation',
 codeSHA256:crypto.createHash('sha256').update(await fs.readFile('backend/app/services/question_planning.py')).digest('hex')},null,2),{flag:'wx'});
const response=await fetch('http://127.0.0.1:8000/verify',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({question}),signal:AbortSignal.timeout(600000)});
const result=await response.json();
const record={id:'R003',question,httpStatus:response.status,result};
if(response.ok&&result.thread_id){const saved=await(await fetch(`http://127.0.0.1:8000/verify/${result.thread_id}`)).json();record.savedAnswerMatches=saved.answer===result.answer&&saved.status===result.status;}
await fs.writeFile(`${dir}/R003.json`,JSON.stringify(record,null,2),{flag:'wx'});
console.log(JSON.stringify({http:response.status,status:result.status,answer:result.answer,coverage:result.answer_coverage?.status,db:record.savedAnswerMatches}));
