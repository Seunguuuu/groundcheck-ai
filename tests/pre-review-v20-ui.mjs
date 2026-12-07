// Isolated browser smoke test. Never writes judgments to the user's browser.
import fs from 'node:fs/promises';
import path from 'node:path';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {mockReviewContext} from './lib/mock-review-context.mjs';
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE).href);
const browser=await chromium.launch({channel:'msedge',headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1000}});
const errors=[],calls=[];page.on('pageerror',e=>errors.push(e.message));
await page.route('**/api/**',async r=>{if(await mockReviewContext(r))return;calls.push(r.request().url());return r.abort();});
const fixture=path.resolve('outputs/a-review-refreshed-20261025/GroundCheck_A_답변갱신_100문항_20261025.json');
const expected=JSON.parse(await fs.readFile(fixture));
const out='test-results/pre-review-v20-ui';await fs.mkdir(out,{recursive:true});
try{
  await page.goto('http://127.0.0.1:3000/',{waitUntil:'networkidle',timeout:120000});
  await page.getByRole('button',{name:/A 블라인드 검수/}).click();
  const panel=page.getByRole('region',{name:'A 블라인드 검수'});
  page.once('dialog',d=>{assert.match(d.message(),/혼합|미확인/);return d.accept();});
  await panel.locator('input[type=file]').setInputFiles(fixture);
  await panel.getByText('확정 3/100 · 미검수 97',{exact:true}).waitFor();
  assert.equal(await panel.getByLabel('검수 문항').inputValue(),'3');
  await panel.getByRole('button',{name:'다음 미검수로 이동'}).click();
  assert.equal(await panel.getByLabel('검수 문항').inputValue(),'4');
  assert.equal(await panel.getByText(/원래 NLI:/).count(),0);
  await panel.getByText(/입력 버전 .*자동 적용하지 않습니다/).waitFor();
  const download=page.waitForEvent('download');await panel.getByRole('button',{name:'검수 JSON 백업'}).click();
  const backup=JSON.parse(await fs.readFile(await(await download).path()));
  assert.deepEqual(backup.reviews,expected.reviews);
  assert.deepEqual(calls,[]);assert.deepEqual(errors,[]);
  await page.screenshot({path:`${out}/review-navigation.png`});
  await fs.writeFile(`${out}/result.json`,JSON.stringify({passed:true,apiCalls:0,readOnlyContextMocked:true,newHumanLabels:0,
    preservedLabels:3,nextUnreviewedWorks:true,modelPredictionsHidden:true}));
  console.log('Review UI passed: navigation, version display, labels unchanged, API calls 0.');
}finally{await browser.close();}
