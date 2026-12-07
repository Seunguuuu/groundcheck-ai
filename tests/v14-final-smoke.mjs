import fs from 'node:fs/promises';
if(process.env.LIVE_API_TEST!=='1')throw Error('LIVE_API_TEST=1 required');
const dir='test-results/v14.1-final-smoke-20261014';
const plan=JSON.parse(await fs.readFile('examples/presentation-extra-12-20261014.json'));
const cases=plan.cases.filter(c=>['N06','N11'].includes(c.id));
const health=await(await fetch('http://127.0.0.1:8000/health')).json();
if(!health.pipeline_version.includes('v14.1-'))throw Error('Wrong runtime');
await fs.mkdir(dir,{recursive:true});
await fs.writeFile(`${dir}/plan.json`,JSON.stringify({health,cases,scope:'최종 소규모 재확인 2건. 앞선 18건 통계와 혼합하지 않음.'},null,2),{flag:'wx'});
for(const c of cases){const res=await fetch('http://127.0.0.1:8000/verify',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({question:c.question}),signal:AbortSignal.timeout(600000)});const result=await res.json();let savedMatch=false;if(res.ok){const saved=await(await fetch(`http://127.0.0.1:8000/verify/${result.thread_id}`)).json();savedMatch=saved.status===result.status&&saved.answer===result.answer;}
await fs.writeFile(`${dir}/${c.id}.json`,JSON.stringify({...c,http:res.status,result,savedMatch},null,2),{flag:'wx'});console.log(JSON.stringify({id:c.id,http:res.status,answer:result.answer,status:result.status,coverage:result.answer_coverage?.status,kind:result.completion_kind,savedMatch}));}
