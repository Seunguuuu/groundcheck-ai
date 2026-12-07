// Authorized real API tests; never submit a human verdict.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {pathToFileURL} from 'node:url';
const dir=`test-results/v8-runtime-${new Date().toISOString().replace(/[:.]/g,'-')}`;
await fs.mkdir(dir,{recursive:true});
const health=await (await fetch('http://127.0.0.1:8000/health')).json();
assert.match(health.pipeline_version,/v8-/);
assert.equal(health.sql,true);
await fs.writeFile(`${dir}/health.json`,JSON.stringify(health,null,2));
const smoke=JSON.parse(execFileSync('docker',['compose','exec','-T','api','python','scripts/v8_nli_smoke.py'],{encoding:'utf8',timeout:120000}));
await fs.writeFile(`${dir}/local-nli-smoke.json`,JSON.stringify(smoke,null,2));
console.log('Actual NLI input guard passed; raw classification error preserved in report');
const id='ffd2f0c3-c5d5-4482-9d45-84e44de580a4';
const restored=await (await fetch(`http://127.0.0.1:3000/api/review-session?id=${id}`)).json();
assert.equal(restored.status,'needs_review');
assert.match(restored.answerVersion,/^[a-f0-9]{64}$/);
assert.ok(restored.question.includes('달'));
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE).href);
const browser=await chromium.launch({channel:'msedge',headless:true});
try{
  const page=await browser.newPage({viewport:{width:1440,height:1100}});
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto('http://127.0.0.1:3000/',{waitUntil:'networkidle'});
  await page.getByRole('button',{name:/검증 기록/}).click();
  await page.locator('.record-list-item').filter({hasText:id.slice(0,8)}).click();
  await page.getByRole('button',{name:'이 답변 검수 이어하기'}).click();
  await page.getByText(restored.answer,{exact:true}).first().waitFor();
  await page.screenshot({path:`${dir}/restored-review.png`,fullPage:true});
  assert.deepEqual(errors,[]);
  const record=await (await fetch(`http://127.0.0.1:8000/history/${id}`)).json();
  assert.equal(record.reviews.length,0);
  await fs.writeFile(`${dir}/review-ui.json`,JSON.stringify({passed:true,id,claimCount:restored.claims.length,question:restored.question,scope:'Read-only restore after backend restart; no review submitted',errors},null,2));
  console.log('Saved review restored in browser; no human verdict submitted');
}finally{await browser.close();}
if(process.env.LIVE_API_TEST==='1'){
  for(const [id,question] of [['moon','달은 치즈로 만들어졌나요?'],['sun','태양은 행성인가요, 항성인가요?']].filter(([id])=>!process.env.LIVE_CASE_IDS || process.env.LIVE_CASE_IDS.split(',').includes(id))){
    console.log(`Starting paid-capable real pipeline: ${id}`);
    const start=Date.now();
    const response=await fetch('http://127.0.0.1:8000/verify',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({question}),signal:AbortSignal.timeout(300000)});
    const result=await response.json();
    await fs.writeFile(`${dir}/${id}.json`,JSON.stringify({id,question,httpStatus:response.status,elapsedMs:Date.now()-start,result},null,2));
    console.log(JSON.stringify({id,httpStatus:response.status,status:result.status,answer:result.answer,scopeIssues:result.answer_coverage?.scope_issues,claims:result.verdicts?.map(v=>({claim:v.claim,label:v.label})),error:result.detail}));
    assert.equal(response.status,200);
    assert.equal(result.persisted,true);
  }
}
console.log(`Saved: ${dir}`);
