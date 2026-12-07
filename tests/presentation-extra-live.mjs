import fs from 'node:fs/promises';
import crypto from 'node:crypto';
if(process.env.LIVE_API_TEST!=='1')throw Error('LIVE_API_TEST=1 required');
const dir='test-results/presentation-extra-12-20261014';
const bytes=await fs.readFile('examples/presentation-extra-12-20261014.json');
const plan=JSON.parse(bytes);
await fs.mkdir(dir,{recursive:true});
const health=await(await fetch('http://127.0.0.1:8000/health')).json();
if(health.nli_mode!=='transformers'||!health.llm_mode.startsWith('gemini:')||!health.sql||!health.web_search?.configured)throw Error('Real runtime unavailable');
await fs.writeFile(`${dir}/plan-before-inference.json`,JSON.stringify({frozenAt:new Date().toISOString(),sha256:crypto.createHash('sha256').update(bytes).digest('hex'),health,...plan},null,2),{flag:'wx'});
let cursor=0;
async function work(){while(cursor<plan.cases.length){const c=plan.cases[cursor++];const start=Date.now();console.log('START '+c.id);try{
 const res=await fetch('http://127.0.0.1:8000/verify',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({question:c.question}),signal:AbortSignal.timeout(600000)});
 const result=await res.json();let saved=null,savedAnswerMatches=false;
 if(res.ok&&result.thread_id){try{const sr=await fetch(`http://127.0.0.1:8000/verify/${encodeURIComponent(result.thread_id)}`);if(sr.ok){saved=await sr.json();savedAnswerMatches=saved.answer===result.answer;}}catch(e){saved={error:String(e)};}}
 await fs.writeFile(`${dir}/${c.id}.json`,JSON.stringify({...c,httpStatus:res.status,elapsedMs:Date.now()-start,result,savedAnswerMatches,saved},null,2),{flag:'wx'});
 console.log(JSON.stringify({id:c.id,http:res.status,status:result.status,answer:result.answer,stop:result.stop_reason,savedAnswerMatches}));
 }catch(e){await fs.writeFile(`${dir}/${c.id}.json`,JSON.stringify({...c,error:String(e),elapsedMs:Date.now()-start},null,2),{flag:'wx'});console.log(c.id+' '+e);}}}
await Promise.all([work(),work()]);
console.log('DONE additional 12');
