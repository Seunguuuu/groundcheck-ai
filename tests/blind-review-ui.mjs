// Isolated actual-component QA. Simulated A choices NEVER touch DB or user storage.
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {createServer} from 'vite';
import react from '@vitejs/plugin-react';
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE).href);
const server=await createServer({configFile:false,root:path.resolve('tests/blind-review-ui'),
  plugins:[react()],server:{host:'127.0.0.1',port:3002,strictPort:true,fs:{allow:[process.cwd()]}}});
const browser=await chromium.launch({channel:'msedge',headless:true});
const context=await browser.newContext({viewport:{width:1200,height:1000}});
const page=await context.newPage();const errors=[],requests=[];
page.on('pageerror',e=>errors.push(e.message));
await page.route('**/api/**',r=>{requests.push(r.request().url());return r.abort();});
const fixture={id:'UI-ONLY-NOT-HUMAN-REVIEW',question:'가상대상은 어떤 분류인가요?',result:{answer:'가상대상은 베타류입니다.',status:'completed',verdicts:[{
  claim:'가상대상은 베타류입니다.',verification_method:'nli',relation_checks:[{evidence_id:'e',source:'고정 UI 원문',raw_prediction:{
    model:'fixture-only-not-real-nli',label:'supported',probabilities:{supported:.9,refuted:.05,neutral:.05}}}],
  comparison_items:[{evidence:{id:'e',source:'고정 UI 원문',text:'가상대상은 베타류이다.',source_url:'https://example.org'}}]}]}};
await fs.mkdir('test-results/blind-review-ui-20261017',{recursive:true});
try {
  await server.listen();
  await page.goto('http://127.0.0.1:3002',{waitUntil:'networkidle'});
  await page.locator('input[type=file]').setInputFiles({name:'fixture.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(fixture))});
  await page.getByRole('heading',{name:/1. 가상대상/}).waitFor();
  assert.equal(await page.getByText(/원래 NLI:/).count(),0);
  assert.equal(await page.getByRole('button',{name:'확정 후 시스템 판정 공개'}).count(),0);
  assert.equal(await page.getByRole('button',{name:/이 문항 검수 확정/}).isDisabled(),true);
  await page.getByLabel('NLI 상세 검수 · 비교 쌍까지 판정').check();
  await page.getByLabel('답변 적절성').selectOption('appropriate');
  await page.getByLabel('질문 충족 여부').selectOption('full');
  await page.getByLabel('판정 이유 · 확인한 조건과 한계').fill('자동 UI 테스트용 가상 의견입니다. 실제 검수 아님.');
  await page.getByLabel('나의 관계 판정').selectOption('supported');
  await page.getByLabel('관계 판정 이유').fill('고정 UI 원문에 분류가 명시되어 있습니다. 실제 검수 아님.');
  await page.reload({waitUntil:'networkidle'});
  await page.getByLabel('답변 적절성').waitFor();
  assert.equal(await page.getByLabel('답변 적절성').inputValue(),'appropriate');
  assert.equal(await page.getByText(/원래 NLI:/).count(),0);
  page.on('dialog',d=>d.accept());
  await page.getByRole('button',{name:/이 문항 검수 확정/}).click();
  await page.getByRole('button',{name:'확정 후 시스템 판정 공개'}).click();
  await page.getByText(/원래 NLI: 지지/).waitFor();
  assert.equal(await page.getByLabel('나의 관계 판정').isDisabled(),true);
  const second={...fixture,id:'UI-ONLY-SECOND',question:'새 가상대상도 베타류인가요?'};
  await page.locator('input[type=file]').setInputFiles({name:'second.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(second))});
  await page.getByRole('heading',{name:/새 가상대상도/}).waitFor();
  assert.equal(await page.getByLabel('답변 간단 검수 · 비교 쌍 입력 생략').isChecked(),true);
  assert.equal(await page.getByLabel('나의 관계 판정').count(),0);
  await page.getByLabel('답변 적절성').selectOption('appropriate');
  await page.getByLabel('질문 충족 여부').selectOption('full');
  await page.getByLabel('판정 이유 · 확인한 조건과 한계').fill('UI 테스트용 간단 검수 의견입니다. 실제 사람 정답 아님.');
  await page.getByRole('button',{name:/이 문항 검수 확정/}).click();
  await page.getByText('간단 검수 1건 · 상세 검수 1건',{exact:true}).waitFor();
  assert.equal(await page.getByRole('button',{name:'확정 후 시스템 판정 공개'}).count(),0);
  const download=page.waitForEvent('download');await page.getByRole('button',{name:'검수 JSON 백업'}).click();
  const file=await download;const exported=JSON.parse(await fs.readFile(await file.path(),'utf8'));
  assert.equal(exported.reviewer,'A');assert.ok(exported.reviews[fixture.id].lockedAt);
  assert.equal(exported.reviews[second.id].mode,'answer_only');
  assert.deepEqual(exported.reviews[second.id].pairs,{});
  await page.screenshot({path:'test-results/blind-review-ui-20261017/desktop.png',fullPage:true});
  await page.setViewportSize({width:390,height:844});
  assert.equal(await page.getByRole('button',{name:'검수 JSON 백업'}).isVisible(),true);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  await page.screenshot({path:'test-results/blind-review-ui-20261017/mobile.png',fullPage:true});
  assert.deepEqual(errors,[]);assert.deepEqual(requests,[]);
  await fs.writeFile('test-results/blind-review-ui-20261017/result.json',JSON.stringify({passed:true,apiRequests:0,
    fixtureOnly:true,humanGoldN:0,checked:['masked-before-lock','draft-reload','locked-readonly','reveal-after-lock','answer-only-no-pair-input','merge-preserves-review','split-metrics','JSON-backup','mobile-backup-visible','mobile-width']},null,2));
  console.log('Actual BlindReviewPanel UI passed; fixture only, zero API requests, no real A labels.');
} finally {await browser.close();await server.close();}
