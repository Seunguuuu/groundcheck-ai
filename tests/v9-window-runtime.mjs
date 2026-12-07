import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {pathToFileURL} from 'node:url';
const dir=`test-results/v9-windows-${new Date().toISOString().replace(/[:.]/g,'-')}`;
await fs.mkdir(dir,{recursive:true});
const health=await (await fetch('http://127.0.0.1:8000/health')).json();
assert.match(health.pipeline_version,/v9-/);
const data=JSON.parse(execFileSync('docker',['compose','exec','-T','api','python','scripts/v9_window_smoke.py'],{encoding:'utf8',timeout:180000,maxBuffer:8000000}));
await fs.writeFile(`${dir}/actual-local-nli.json`,JSON.stringify(data,null,2));
console.log(JSON.stringify(data.cases.map(c=>({id:c.id,label:c.result.label,windows:c.result.window_summary,unprocessed:c.result.unprocessed_ranges?.length}))));
// Isolated UI fixture displays the actual NLI diagnostics above, not a live LLM answer.
const sample=data.cases.find(c=>c.id==='long-consistent');
const audit={note:'구간 진단 표시 시험',checks:[],claim_events:[],evidence_events:[],claim_quantities:[],evidence_quantities:[]};
const result={runId:'v9-ui-fixture-only',answer:sample.hypothesis,initialAnswer:sample.hypothesis,iteration:0,
  status:'needs_review',persisted:false,elapsedMs:0,engine:'실제 NLI 구간 진단 · 화면 고정 응답 시험',sourceChecks:[],
  claims:[{id:'v9-ui-only',text:sample.hypothesis,label:'neutral',confidence:0,evidence:sample.premise,source:'자동 시험 원문',
    explanation:'전체 원문 판정 보류',relationChecks:[{source:'자동 시험 원문',held:true,audit,raw_prediction:sample.result}]}]};
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE).href);
const browser=await chromium.launch({channel:'msedge',headless:true});
try{
  const page=await browser.newPage({viewport:{width:1440,height:1100}});const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/api/verify',r=>r.fulfill({json:result}));
  await page.goto('http://127.0.0.1:3000/',{waitUntil:'networkidle'});
  await page.locator('.question-input').fill('구간 진단 화면 자동 시험');
  await page.getByRole('button',{name:'검증 시작'}).click();
  await page.getByLabel('사람 검토 패널').getByText('관계 비교 · 긴 원문 구간 진단',{exact:true}).click();
  await page.getByText('긴 원문: 구간별 진단 · 전체 자동 판정 보류',{exact:true}).waitFor();
  await page.getByText(/구간 1 · 원문 문자/).click();
  await page.screenshot({path:`${dir}/window-ui.png`,fullPage:true});
  assert.deepEqual(errors,[]);
  await fs.writeFile(`${dir}/ui.json`,JSON.stringify({passed:true,scope:'Fixture response containing actual isolated NLI diagnostics; no DB writes, LLM calls, or human verdicts',errors},null,2));
}finally{await browser.close();}
console.log(`Saved: ${dir}`);
