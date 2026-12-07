// UI-only regression checks with explicit mock responses; no LLM API calls.
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import {pathToFileURL} from 'node:url';
const {chromium} = await import(process.env.PLAYWRIGHT_MODULE ? pathToFileURL(process.env.PLAYWRIGHT_MODULE).href : 'playwright');
const browser=await chromium.launch({channel:process.env.BROWSER_CHANNEL || 'msedge',headless:true});
await fs.mkdir('test-results',{recursive:true});
const page=await browser.newPage({viewport:{width:1440,height:1000}});
page.on('pageerror',error=>console.log('Browser error:',error.message));
let submitted;
const claim={id:'claim-1',text:'달은 지구의 자연위성이다.',label:'neutral',confidence:0.5,evidence:'달은 지구의 자연위성이다.',source:'test.pdf',explanation:'자동 UI 테스트용 고정 응답'};
const result={runId:'00000000-0000-4000-8000-000000000001',answer:claim.text,iteration:2,elapsedMs:100,engine:'테스트 고정 응답',status:'needs_review',persisted:true,sourceChecks:[],claims:[claim]};
let failVerify=false;
let failReview=true;
await page.route('**/api/documents',route=>route.fulfill({json:{text:claim.text,name:'test.pdf',characters:claim.text.length,id:'test'}}));
await page.route('**/api/verify',route=>route.fulfill(failVerify ? {status:503,json:{error:'테스트 제공자 오류 503'}} : {json:result}));
await page.route('**/api/reviews',route=>{
  submitted=route.request().postDataJSON();
  return route.fulfill(failReview ? {status:503,json:{error:'테스트 저장 실패'}} : {json:{...result,status:'completed',claims:[{...claim,label:'supported',humanReviewed:true}]}});
});
try {
  await page.goto(process.env.FRONTEND_URL || 'http://localhost:3000', {waitUntil:'networkidle'});
  await page.getByRole('button',{name:'예시 불러오기'}).click();
  await page.waitForFunction(()=>document.querySelector('#source-text')?.value?.includes('졸업작품'));
  await page.locator('input[type=file]').setInputFiles({name:'test.pdf',mimeType:'application/pdf',buffer:Buffer.from('%PDF fixture mocked')});
  await page.waitForFunction(()=>document.querySelector('#source-text')?.value==='달은 지구의 자연위성이다.');
  await page.locator('.question-input').fill('달은 무엇인가요?');
  await page.getByRole('button',{name:'검증 시작'}).click();
  await page.getByText('사람 검토 대기',{exact:true}).waitFor();
  await page.getByRole('button',{name:'검토 제출 (0/1)'}).click();
  await page.getByRole('alert').filter({hasText:'모든 문장'}).waitFor();
  assert.equal(submitted,undefined);
  await page.locator('.review-actions').getByRole('button',{name:'✓ 지지',exact:true}).click();
  await page.getByRole('button',{name:'검토 제출 (1/1)'}).click();
  await page.getByRole('alert').filter({hasText:'테스트 저장 실패'}).waitFor();
  await page.getByText('사람 검토 대기',{exact:true}).waitFor();
  failReview=false;
  await page.getByRole('button',{name:'검토 제출 (1/1)'}).click();
  await page.getByText('검증 완료',{exact:true}).waitFor();
  assert.deepEqual(submitted.decisions,[{claim_id:'claim-1',label:'supported'}]);
  await page.screenshot({path:'test-results/ui-review-completed.png',fullPage:true});
  await page.getByRole('button',{name:'근거 패널 닫기'}).click({position:{x:10,y:10}});
  failVerify=true;
  await page.getByRole('button',{name:'검증 시작'}).click();
  await page.getByText('테스트 제공자 오류 503',{exact:true}).waitFor();
  assert.equal(await page.getByText('검증 완료',{exact:true}).count(),0);
  await page.screenshot({path:'test-results/ui-provider-error.png',fullPage:true});
  console.log('UI scenarios passed: upload, missing decisions, failed review, successful resume, provider failure');
} catch(error) {
  await page.screenshot({path:'test-results/ui-failure.png',fullPage:true});
  throw error;
} finally {await browser.close();}
