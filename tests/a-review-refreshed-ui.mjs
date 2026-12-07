// Mixed-version recovery import test, real saved inputs, no human judgments added.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE).href);
const browser=await chromium.launch({channel:'msedge',headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[],calls=[];
page.on('pageerror',e=>errors.push(e.message));
await page.route('**/api/**',r=>{calls.push(r.request().url());return r.abort();});
const old=path.resolve('outputs/a-review-continuation-20261025/A검수_100문항_이어하기.json');
const fresh=path.resolve('outputs/a-review-refreshed-20261025/GroundCheck_A_답변갱신_100문항_20261025.json');
const expected=JSON.parse(await fs.readFile(fresh));
await fs.mkdir('test-results/a-review-refreshed-ui-20261025',{recursive:true});
try {
  await page.goto('http://127.0.0.1:3000/',{waitUntil:'networkidle',timeout:120000});
  await page.getByRole('button',{name:/A 블라인드 검수/}).click();
  const panel=page.getByRole('region',{name:'A 블라인드 검수'});
  await panel.locator('input[type=file]').setInputFiles(old);
  await panel.getByText('확정 3/100 · 미검수 97',{exact:true}).waitFor();
  await panel.locator('input[type=file]').setInputFiles(fresh);
  await panel.getByRole('alert').filter({hasText:'입력 버전이 달라'}).waitFor();
  await panel.getByLabel(/현재 검수를 보존하며 합치기/).uncheck();
  page.on('dialog',d=>d.accept());
  await panel.locator('input[type=file]').setInputFiles(fresh);
  await page.waitForFunction(()=>!document.querySelector('.blind-review [role=alert]'));
  assert.equal(await panel.getByLabel('검수 문항').inputValue(),'3');
  await panel.getByLabel('검수 문항').selectOption('7');
  assert.equal(await panel.locator('.blind-case > blockquote').textContent(),expected.cases.find(c=>c.id==='R008').answer);
  assert.equal(await panel.getByText(/원래 NLI:/).count(),0);
  const download=page.waitForEvent('download');await panel.getByRole('button',{name:'검수 JSON 백업'}).click();
  const exported=JSON.parse(await fs.readFile(await(await download).path()));
  assert.deepEqual(exported.reviews,expected.reviews);
  assert.equal(exported.cases.length,100);
  assert.deepEqual(errors,[]);assert.deepEqual(calls,[]);
  await page.screenshot({path:'test-results/a-review-refreshed-ui-20261025/R008.png'});
  await fs.writeFile('test-results/a-review-refreshed-ui-20261025/result.json',JSON.stringify({passed:true,
    versionConflictProtected:true,explicitReplaceWorks:true,reviewCount:3,totalCases:100,apiCalls:0,newHumanLabels:0},null,2));
  console.log('Refreshed review UI passed: version protection, explicit replacement, original 3 labels preserved.');
}finally{await browser.close();}
