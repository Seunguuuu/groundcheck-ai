import fs from 'node:fs/promises';
const dir='test-results/v13-phrasing-20261010';
if(process.env.LIVE_API_TEST!=='1')throw Error('LIVE_API_TEST=1 required');
const plan=JSON.parse(await fs.readFile('examples/v13-phrasing-15-20261010.json'));
await fs.mkdir(dir,{recursive:true});
const health=await(await fetch('http://127.0.0.1:8000/health')).json();
if(!health.pipeline_version.includes('v13-'))throw Error('Wrong runtime');
await fs.writeFile(`${dir}/health.json`,JSON.stringify(health,null,2),{flag:'wx'});
await fs.writeFile(`${dir}/plan.json`,JSON.stringify(plan,null,2),{flag:'wx'});
let cursor=0;
async function work(){while(cursor<plan.cases.length){const c=plan.cases[cursor++];console.log('START '+c.id);const start=Date.now();try{
const res=await fetch('http://127.0.0.1:8000/verify',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({question:c.question}),signal:AbortSignal.timeout(600000)});
const result=await res.json();
await fs.writeFile(`${dir}/${c.id}.json`,JSON.stringify({...c,httpStatus:res.status,elapsedMs:Date.now()-start,result},null,2),{flag:'wx'});
console.log(JSON.stringify({id:c.id,http:res.status,status:result.status,answer:result.answer,stop:result.stop_reason}));
}catch(e){await fs.writeFile(`${dir}/${c.id}.json`,JSON.stringify({...c,error:String(e)},null,2),{flag:'wx'});console.log(c.id+' '+e);}}}
await Promise.all([work(),work()]);
