// Explicitly authorized real requests. No automatic human review submissions.
import fs from 'node:fs/promises';
if (process.env.LIVE_API_TEST !== '1') throw new Error('Set LIVE_API_TEST=1');
const base = 'http://127.0.0.1:8000';
const dir = `test-results/v7-live-${new Date().toISOString().replace(/[:.]/g, '-')}`;
await fs.mkdir(dir, {recursive:true});
const health = await (await fetch(`${base}/health`)).json();
if (!health.pipeline_version?.includes('v7-') || !health.sql || health.nli_mode !== 'transformers') throw new Error('Wrong runtime');
await fs.writeFile(`${dir}/health.json`, JSON.stringify(health,null,2));
for (const [id,question] of [
  ['hangul','한글은 언제 창제되고 언제 반포되었나요?'],
  ['moon','달은 치즈로 만들어졌나요?'],
  ['sun','태양은 행성인가요, 항성인가요?'],
  ['unknown','가상의 누리별은 무엇으로 구성되어 있나요?'],
].filter(([id])=>!process.env.LIVE_CASE_IDS || process.env.LIVE_CASE_IDS.split(',').includes(id))) {
  console.log(`Starting ${id}`);
  const start=Date.now();
  try {
    const response=await fetch(`${base}/verify`,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({question}),signal:AbortSignal.timeout(300000)});
    const result=await response.json();
    const record={id,question,httpStatus:response.status,elapsedMs:Date.now()-start,result};
    await fs.writeFile(`${dir}/${id}.json`,JSON.stringify(record,null,2));
    console.log(JSON.stringify({id,httpStatus:response.status,elapsedMs:record.elapsedMs,thread:result.thread_id,
      status:result.status,persisted:result.persisted,answer:result.answer,iteration:result.iteration,
      coverage:result.answer_coverage?.status,stop:result.stop_reason,
      research:result.answer_coverage?.supplemental_research?.map(r=>({query:r.query,status:r.status,evidence:r.evidence.length})),
      claims:result.verdicts?.map(v=>({id:v.id,claim:v.claim,label:v.label})),error:result.detail}));
    if (!response.ok) {process.exitCode=1;break;}
    const saved=await (await fetch(`${base}/history/${result.thread_id}`)).json();
    if (JSON.stringify(saved.revision_history)!==JSON.stringify(result.revision_history)) {
      // PostgreSQL JSONB key ordering can differ; compare version/answer pairs.
      if (saved.revision_history?.map(s=>s.answer).join('\n')!==result.revision_history?.map(s=>s.answer).join('\n')) throw new Error('History snapshot mismatch');
    }
  } catch(error) {
    await fs.writeFile(`${dir}/${id}-error.json`,JSON.stringify({id,error:String(error)},null,2));
    console.log(JSON.stringify({id,error:String(error)}));process.exitCode=1;break;
  }
}
console.log(`Saved: ${dir}`);
