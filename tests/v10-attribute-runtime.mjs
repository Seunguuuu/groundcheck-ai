import fs from 'node:fs/promises';
import {execFileSync} from 'node:child_process';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const dir=`test-results/v10-attribute-${new Date().toISOString().replace(/[:.]/g,'-')}`;
await fs.mkdir(dir,{recursive:true});
const health=await (await fetch('http://127.0.0.1:8000/health')).json();
assert.match(health.pipeline_version,/v10-/);
const data=JSON.parse(execFileSync('docker',['compose','exec','-T','api','python','scripts/v10_attribute_smoke.py'],{encoding:'utf8',timeout:180000,maxBuffer:8000000}));
await fs.writeFile(`${dir}/actual-local-nli.json`,JSON.stringify(data,null,2));
await fs.writeFile(`${dir}/health.json`,JSON.stringify(health,null,2));
console.log(JSON.stringify(data.cases.map(c=>({id:c.id,raw:c.raw_prediction.label,final:c.verdict.label,method:c.verdict.verification_method,guard:c.guard_reason}))));
const row=data.cases[0];const v=row.verdict;
const result={runId:'v10-ui-fixture-only',answer:row.claim,initialAnswer:row.claim,iteration:0,elapsedMs:0,
  status:'needs_review',persisted:false,engine:'실제 검증 노드 결과 · 고정 응답 화면 시험',sourceChecks:[],
  claims:[{id:v.id,text:v.claim,label:v.label,confidence:v.confidence,evidence:v.evidence.text,
    source:v.evidence.source,explanation:v.explanation,verificationMethod:v.verification_method}]};
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE).href);
const browser=await chromium.launch({channel:'msedge',headless:true});
try{
  const page=await browser.newPage({viewport:{width:1440,height:1100}});const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/api/verify',r=>r.fulfill({json:result}));
  await page.goto('http://127.0.0.1:3000/',{waitUntil:'networkidle'});
  await page.locator('.question-input').fill('속성 범위 검수 화면 시험');
  await page.getByRole('button',{name:'검증 시작'}).click();
  await page.getByLabel('사람 검토 패널').getByText(/속성 직접 근거 없음/).waitFor();
  await page.screenshot({path:`${dir}/attribute-review-ui.png`,fullPage:true});
  assert.deepEqual(errors,[]);
  await fs.writeFile(`${dir}/ui.json`,JSON.stringify({passed:true,scope:'Fixture displaying actual isolated verification-node result; no real human review or LLM/search calls',errors},null,2));
}finally{await browser.close();}
console.log(`Saved: ${dir}`);
