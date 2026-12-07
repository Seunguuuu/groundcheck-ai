// Full application, saved logs only. No paid requests or simulated human labels.
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE).href);
const browser=await chromium.launch({channel:'msedge',headless:true});
const context=await browser.newContext({viewport:{width:1440,height:1000}});
const page=await context.newPage(),errors=[],apiRequests=[];
page.on('pageerror',e=>errors.push(e.message));
await page.route('**/api/**',r=>{apiRequests.push(r.request().url());return r.abort();});
await fs.mkdir('test-results/local-site-recovery-20261024',{recursive:true});
try {
  const response=await page.goto('http://127.0.0.1:3000/',{waitUntil:'networkidle',timeout:120000});
  assert.equal(response.status(),200);
  await page.getByRole('heading',{name:'답변보다, 근거를 확인하세요.'}).waitFor();
  await page.getByRole('button',{name:/A 블라인드 검수/}).click();
  const panel=page.getByRole('region',{name:'A 블라인드 검수'});
  await panel.getByRole('heading',{name:'A 검수 · 판정 먼저 숨기기'}).waitFor();
  const files=Array.from({length:100},(_,i)=>path.resolve(`test-results/feedback-random-100-v17.1-20261015/R${String(i+1).padStart(3,'0')}.json`));
  await panel.locator('input[type=file]').setInputFiles(files);
  await panel.getByText('확정 0/100 · 미검수 100',{exact:true}).waitFor({timeout:30000});
  assert.equal(await panel.getByText(/원래 NLI:/).count(),0);
  await page.reload({waitUntil:'networkidle'});
  await page.getByRole('button',{name:/A 블라인드 검수/}).click();
  await panel.getByText('확정 0/100 · 미검수 100',{exact:true}).waitFor();
  await page.screenshot({path:'test-results/local-site-recovery-20261024/desktop.png',fullPage:true});
  await page.setViewportSize({width:390,height:844});
  await page.getByRole('button',{name:'A 검수',exact:true}).click();
  assert.equal(await panel.getByRole('button',{name:'검수 JSON 백업'}).isVisible(),true);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  await page.screenshot({path:'test-results/local-site-recovery-20261024/mobile.png',fullPage:true});
  assert.deepEqual(errors,[]);assert.deepEqual(apiRequests,[]);
  await fs.writeFile('test-results/local-site-recovery-20261024/result.json',JSON.stringify({passed:true,
    fullApp:true,httpStatus:200,importedSavedLogs:100,apiCalls:0,humanGoldN:0,
    checks:['home','desktop-navigation','saved-log-import','draft-reload','masking','mobile-entry','backup-visible','no-horizontal-overflow']},null,2));
  console.log('Full site UI passed; 100 saved logs imported, zero API requests, zero human labels.');
} finally {await browser.close();}
