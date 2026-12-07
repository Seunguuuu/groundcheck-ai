import fs from 'node:fs/promises';
import crypto from 'node:crypto';
if(process.env.LIVE_API_TEST!=='1')throw Error('LIVE_API_TEST=1 required');
const dir='test-results/v14-safe-completion-20261014';
const regressionBytes=await fs.readFile('examples/presentation-extra-12-20261014.json');
const newBytes=await fs.readFile('examples/v14-new-6-20261014.json');
const cases=[...JSON.parse(regressionBytes).cases.map(c=>({...c,set:'regression12'})),...JSON.parse(newBytes).cases.map(c=>({...c,set:'new6'}))];
await fs.mkdir(dir,{recursive:true});
const health=await(await fetch('http://127.0.0.1:8000/health')).json();
if(!health.pipeline_version.includes('v14-')||health.nli_mode!=='transformers'||!health.llm_mode.startsWith('gemini:'))throw Error('Wrong runtime');
await fs.writeFile(`${dir}/plan-before-inference.json`,JSON.stringify({frozenAt:new Date().toISOString(),health,regressionSHA256:crypto.createHash('sha256').update(regressionBytes).digest('hex'),newSHA256:crypto.createHash('sha256').update(newBytes).digest('hex'),scope:'코드 수정 후 기존12건 회귀와 별도6건 진단. 사람 정답셋·LLM 단독 대조군 아님.',cases},null,2),{flag:'wx'});
let cursor=0;
async function work(){while(cursor<cases.length){const c=cases[cursor++];const start=Date.now();console.log('START '+c.id);try{
 const res=await fetch('http://127.0.0.1:8000/verify',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({question:c.question}),signal:AbortSignal.timeout(600000)});
 const result=await res.json();let saved=null,savedAnswerMatches=false;
 if(res.ok&&result.thread_id){const sr=await fetch(`http://127.0.0.1:8000/verify/${result.thread_id}`);if(sr.ok){saved=await sr.json();savedAnswerMatches=saved.answer===result.answer&&saved.status===result.status;}}
 await fs.writeFile(`${dir}/${c.id}.json`,JSON.stringify({...c,httpStatus:res.status,elapsedMs:Date.now()-start,result,savedAnswerMatches,saved},null,2),{flag:'wx'});
 console.log(JSON.stringify({id:c.id,http:res.status,status:result.status,kind:result.completion_kind,answer:result.answer,stop:result.stop_reason,savedAnswerMatches}));
 }catch(e){await fs.writeFile(`${dir}/${c.id}.json`,JSON.stringify({...c,error:String(e)},null,2),{flag:'wx'});console.log(c.id+' '+e);}}}
await Promise.all([work(),work()]);
console.log('DONE v14 18');
