import fs from 'node:fs/promises';
const dir='test-results/v12-regression-20261010';
if(process.env.LIVE_API_TEST!=='1')throw Error('LIVE_API_TEST=1 required');
await fs.mkdir(dir,{recursive:true});const cases=JSON.parse(await fs.readFile('examples/presentation-live-30-20261010.json')).cases.filter(c=>['02','07','10','14','17','19','20','21','22'].includes(c.id));
const health=await(await fetch('http://127.0.0.1:8000/health')).json();if(!health.pipeline_version.includes('v12-'))throw Error('Wrong runtime');
await fs.writeFile(`${dir}/health.json`,JSON.stringify(health,null,2),{flag:'wx'});
let cursor=0;async function work(){while(cursor<cases.length){const c=cases[cursor++];console.log('START '+c.id);const start=Date.now();try{const res=await fetch('http://127.0.0.1:8000/verify',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({question:c.question}),signal:AbortSignal.timeout(600000)});const result=await res.json();await fs.writeFile(`${dir}/${c.id}.json`,JSON.stringify({...c,httpStatus:res.status,elapsedMs:Date.now()-start,result},null,2),{flag:'wx'});console.log(JSON.stringify({id:c.id,http:res.status,status:result.status,answer:result.answer,reference:result.answer_coverage?.reference_explanation?.text,stop:result.stop_reason}));}catch(e){console.log(JSON.stringify({id:c.id,error:String(e)}));}}}
await Promise.all([work(),work()]);
