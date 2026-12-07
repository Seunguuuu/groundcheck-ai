// Saved DB reads only. Never submit /verify or human review writes.
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import {pathToFileURL} from 'node:url';
import {mockReviewContext} from './lib/mock-review-context.mjs';
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE).href);
const browser=await chromium.launch({channel:'msedge',headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1000}});
const forbidden=[],errors=[],reads=[];
page.on('pageerror',e=>errors.push(e.message));
await page.route('**/api/**',async r=>{
  if(await mockReviewContext(r))return;
  const request=r.request(),url=new URL(request.url());
  if(request.method()==='GET' && ['/api/history','/api/reports'].includes(url.pathname)){
    reads.push(url.pathname);return r.continue();
  }
  forbidden.push(url.pathname);return r.abort();
});
try {
  await page.goto('http://127.0.0.1:3000/',{waitUntil:'networkidle',timeout:120000});
  for(const [name,route] of [['검증 기록','/api/history'],['성능 리포트','/api/reports']]) {
    const response=page.waitForResponse(r=>new URL(r.url()).pathname===route && r.request().method()==='GET');
    await page.getByRole('button',{name:new RegExp(name)}).click();
    assert.equal((await response).status(),200);
    await page.getByRole('region',{name,exact:true}).getByRole('heading',{name,exact:true}).waitFor();
  }
  assert.deepEqual(forbidden,[]);assert.deepEqual(errors,[]);
  const out=process.env.RECORDS_SMOKE_OUT??'test-results/local-site-recovery-20261024';
  await fs.mkdir(out,{recursive:true});
  await fs.writeFile(out+'/records-result.json',JSON.stringify({passed:true,
    allowedGetReads:reads,forbiddenRequests:0,externalModelCalls:0,humanReviewWrites:0},null,2));
  console.log('Saved history and reports full UI passed; GET only, no model or review writes.');
}finally{await browser.close();}
