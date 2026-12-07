import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
if(process.env.LIVE_API_TEST!=='1')throw Error('LIVE_API_TEST=1 required');
const dir='test-results/v11-reference-live-20261010';await fs.mkdir(dir,{recursive:true});
const health=await(await fetch('http://127.0.0.1:8000/health')).json();assert.match(health.pipeline_version,/v11/);
for(const [id,question]of[['count','태양계의 행성은 몇 개인가요?'],['private','내 책상 위 상자에 지금 물이 몇 리터 들어 있나요? 측정값은 없습니다.']]){
 const start=Date.now();const res=await fetch('http://127.0.0.1:8000/verify',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({question}),signal:AbortSignal.timeout(300000)});const result=await res.json();
 await fs.writeFile(`${dir}/${id}.json`,JSON.stringify({health,question,httpStatus:res.status,elapsedMs:Date.now()-start,result},null,2),{flag:'wx'});assert.equal(res.status,200);
 const ref=result.answer_coverage?.reference_explanation;
 if(id==='count'&&!result.verdicts.length){assert.equal(ref?.status,'unverified');assert.equal(ref.included_in_verification,false);assert.equal(ref.usable_as_evidence,false);assert.ok(ref.text);}
 if(id==='private')assert.equal(ref,undefined);
 const saved=await(await fetch(`http://127.0.0.1:8000/history/${result.thread_id}`)).json();assert.deepEqual(saved.answer_coverage?.reference_explanation,ref);assert.equal(saved.answer,result.answer);
 console.log(JSON.stringify({id,status:result.status,answer:result.answer,reference:ref,persisted:result.persisted}));
}
