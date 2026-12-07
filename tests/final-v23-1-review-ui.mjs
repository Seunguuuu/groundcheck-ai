// Isolated browser storage, mocked health only, no paid inference or real review writes.
import fs from 'node:fs/promises';
import path from 'node:path';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {mockReviewContext} from './lib/mock-review-context.mjs';
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE).href);
const file=path.resolve('outputs/final-v23-1-100-20261026/GroundCheck_A_v23_1_최종100문항_20261026.json');
const bytes=await fs.readFile(file),expected=JSON.parse(bytes);
assert.equal(expected.cases.length,100);
assert.ok(Object.values(expected.reviews).every(r=>!r.adequacy&&!r.coverage&&!r.lockedAt&&Object.keys(r.pairs).length===0));
const browser=await chromium.launch({channel:'msedge',headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1100}}),errors=[],forbidden=[],dialogs=[];
page.on('pageerror',e=>errors.push(e.message));
page.on('dialog',async d=>{dialogs.push(d.message());await d.dismiss();});
await page.route('**/api/**',async r=>{
  if(await mockReviewContext(r,'question-first-v23-1-domainfix-20261026'))return;
  forbidden.push({url:r.request().url(),method:r.request().method()});await r.abort();
});
try{
  await page.goto('http://127.0.0.1:3000/',{waitUntil:'networkidle',timeout:120000});
  await page.getByRole('button',{name:/A 블라인드 검수/}).click();
  const panel=page.getByRole('region',{name:'A 블라인드 검수'});
  await panel.locator('input[type=file]').setInputFiles(file);
  await panel.getByText('확정 0/100 · 미검수 100',{exact:true}).waitFor();
  await panel.getByText(/현재 검수 자료:.*v23.1 최종 100문항/).waitFor();
  assert.equal(await panel.getByText(/원래 NLI:/).count(),0);
  const detailedIndex=expected.cases.findIndex(c=>c.pairs.length>0);assert.ok(detailedIndex>=0);
  await panel.getByLabel('검수 문항').selectOption(String(detailedIndex));
  assert.equal(await panel.getByRole('radio',{name:/NLI 상세 검수/}).isChecked(),true);
  assert.equal(await panel.getByText('근거 원문',{exact:true}).count(),expected.cases[detailedIndex].pairs.length);
  assert.equal(await panel.getByText(/원래 NLI:/).count(),0);
  const download=page.waitForEvent('download');await panel.getByRole('button',{name:'검수 JSON 백업'}).click();
  const backup=JSON.parse(await fs.readFile(await(await download).path()));
  assert.deepEqual(backup,expected);assert.deepEqual(await fs.readFile(file),bytes);
  assert.deepEqual(errors,[]);assert.deepEqual(forbidden,[]);assert.deepEqual(dialogs,[]);
  const out='test-results/final-v23-1-review-ui';await fs.mkdir(out,{recursive:true});
  await page.screenshot({path:out+'/review-ready.png'});
  await fs.writeFile(out+'/result.json',JSON.stringify({passed:true,total:100,importExportIdentical:true,
    actualHumanFilesChanged:false,humanLabelsAdded:0,inferenceCalls:0,readonlyHealthMocked:true}));
  console.log('v23.1 final100 review UI passed: blank human labels, unchanged export, verified cohort, no inference.');
}finally{await browser.close();}
