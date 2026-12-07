// Read-only UI check against a persisted real run. No paid calls or reviews.
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import {pathToFileURL} from 'node:url';
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE).href);
const browser=await chromium.launch({channel:'msedge',headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1100}});
const errors=[];page.on('pageerror',e=>errors.push(e.message));
const id='ffd2f0c3-c5d5-4482-9d45-84e44de580a4';
try {
  await page.goto('http://127.0.0.1:3000/',{waitUntil:'networkidle'});
  await page.getByRole('button',{name:/검증 기록/}).click();
  await page.locator('.record-list-item').filter({hasText:id.slice(0,8)}).click();
  await page.getByText('보류 후 추가 검색 · 새로운 근거',{exact:true}).first().waitFor();
  await page.getByText('영어 원문 포함 · 교차언어 판정은 사람 확인 필요',{exact:true}).first().waitFor();
  await page.screenshot({path:'test-results/v7-real-moon-record.png',fullPage:true});
  assert.deepEqual(errors,[]);
  const response=await page.request.get(`http://127.0.0.1:3000/api/history?id=${id}`);
  assert.equal(response.status(),200);
  const record=await response.json();
  assert.equal(record.status,'needs_review');
  assert.equal(record.reviews.length,0);
  assert.equal(record.answer_coverage.status,'answered');
  await fs.writeFile('test-results/v7-live-record-ui.json',JSON.stringify({passed:true,run_id:id,
    scope:'Read-only actual DB record UI; no review submission or new API generation',browser_errors:errors},null,2));
  console.log('Real saved moon run: frontend record UI and proxy passed; still unreviewed');
}finally{await browser.close();}
