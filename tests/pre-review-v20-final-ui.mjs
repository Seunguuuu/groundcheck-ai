import fs from 'node:fs/promises';
import path from 'node:path';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {mockReviewContext} from './lib/mock-review-context.mjs';
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE).href);
const variant=process.env.LIVE_VARIANT??'v22';
assert.ok(['v21','v22'].includes(variant));
const file=path.resolve(`outputs/pre-review-${variant}-20261025/GroundCheck_A_최종검수_100문항_${variant}_20261025.json`);
const expected=JSON.parse(await fs.readFile(file));
assert.equal(expected.cases.length,100);
const browser=await chromium.launch({channel:'msedge',headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[],calls=[];
page.on('pageerror',e=>errors.push(e.message));
await page.route('**/api/**',async r=>{if(await mockReviewContext(r))return;calls.push(r.request().url());return r.abort();});
try{
  await page.goto('http://127.0.0.1:3000/',{waitUntil:'networkidle',timeout:120000});
  await page.getByRole('button',{name:/A 블라인드 검수/}).click();
  const panel=page.getByRole('region',{name:'A 블라인드 검수'});
  await panel.locator('input[type=file]').setInputFiles(file);
  await panel.getByText('확정 0/100 · 미검수 100',{exact:true}).waitFor();
  assert.equal(await panel.getByText(/원래 NLI:/).count(),0);
  await panel.getByRole('button',{name:'다음 미검수로 이동'}).click();
  assert.equal(await panel.getByLabel('검수 문항').inputValue(),'1');
  const download=page.waitForEvent('download');await panel.getByRole('button',{name:'검수 JSON 백업'}).click();
  const backup=JSON.parse(await fs.readFile(await(await download).path()));
  assert.deepEqual(backup,expected);
  assert.deepEqual(errors,[]);assert.deepEqual(calls,[]);
  const out=`test-results/pre-review-${variant}-final-ui`;
  await fs.mkdir(out,{recursive:true});
  await page.screenshot({path:out+'/100-review-ready.png'});
  await fs.writeFile(out+'/result.json',JSON.stringify({passed:true,
    total:100,humanLabelsAdded:0,apiCalls:0,readOnlyContextMocked:true,importExportIdentical:true,labelsHidden:true}));
  console.log('Final 100-case import/export passed, labels blank, predictions hidden, API calls 0.');
}finally{await browser.close();}
