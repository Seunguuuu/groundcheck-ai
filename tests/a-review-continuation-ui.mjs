// Uploaded A backup compatibility only; never submit or invent human judgments.
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE).href);
const browser=await chromium.launch({channel:'msedge',headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[],requests=[];
page.on('pageerror',e=>errors.push(e.message));
await page.route('**/api/**',r=>{requests.push(r.request().url());return r.abort();});
const input=path.resolve('outputs/a-review-continuation-20261025/A검수_100문항_이어하기.json');
const expected=JSON.parse(await fs.readFile(input,'utf8'));
await fs.mkdir('test-results/a-review-modes-20261025',{recursive:true});
try {
  await page.goto('http://127.0.0.1:3000/',{waitUntil:'networkidle',timeout:120000});
  await page.getByRole('button',{name:/A 블라인드 검수/}).click();
  const panel=page.getByRole('region',{name:'A 블라인드 검수'});
  await panel.locator('input[type=file]').setInputFiles(input);
  await panel.getByText('확정 3/100 · 미검수 97',{exact:true}).waitFor();
  assert.equal(await panel.getByLabel('검수 문항').inputValue(),'3');
  assert.equal(await panel.getByLabel('답변 간단 검수 · 비교 쌍 입력 생략').isChecked(),true);
  assert.equal(await panel.getByLabel('나의 관계 판정').count(),0);
  await page.screenshot({path:'test-results/a-review-modes-20261025/answer-only.png'});
  await panel.getByLabel('검수 문항').selectOption('0');
  assert.equal(await panel.getByLabel('NLI 상세 검수 · 비교 쌍까지 판정').isChecked(),true);
  assert.equal(await panel.getByLabel('답변 적절성').isDisabled(),true);
  assert.equal(await panel.getByLabel('판정 이유 · 확인한 조건과 한계').inputValue(),expected.reviews.R001.reason);
  assert.equal(await panel.getByLabel('나의 관계 판정').count(),8);
  const downloaded=page.waitForEvent('download');await panel.getByRole('button',{name:'검수 JSON 백업'}).click();
  const exported=JSON.parse(await fs.readFile(await (await downloaded).path(),'utf8'));
  assert.deepEqual(exported.reviews,expected.reviews);
  assert.deepEqual(errors,[]);assert.deepEqual(requests,[]);
  await fs.writeFile('test-results/a-review-modes-20261025/result.json',JSON.stringify({passed:true,
    preservedReviewIds:['R001','R002','R003'],totalCases:100,unreviewed:97,firstUnreviewed:'R004',
    apiCalls:0,newHumanLabels:0,sourceFilesModified:false},null,2));
  console.log('Continuation full UI passed: 3 original A reviews preserved, R004 answer-only, zero API calls.');
} finally {await browser.close();}
