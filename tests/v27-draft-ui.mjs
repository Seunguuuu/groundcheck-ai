// Isolated browser QA with saved-data POST mock, never a paid verification call.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE).href);
const file='test-results/v26-recovery17-20261026/R004.json';
const original=await fs.readFile(file),record=JSON.parse(original),raw=record.result;
const fixture={runId:raw.thread_id,answer:raw.answer,initialAnswer:raw.initial_answer,
 revisionHistory:raw.revision_history,stopReason:raw.stop_reason,answerCoverage:raw.answer_coverage,
 questionEvidence:raw.question_evidence,iteration:raw.iteration,elapsedMs:record.elapsedMs,
 engine:raw.engine,status:raw.status,completionKind:raw.completion_kind,persisted:true,sourceChecks:[],claims:[]};
const detail={...raw,id:raw.thread_id,created_at:record.startedAt,reviews:[],claim_count:0,source_count:0,review_count:0};
const browser=await chromium.launch({channel:'msedge',headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1100}}),errors=[],forbidden=[];
let mockedVerifications=0;
page.on('pageerror',e=>errors.push(e.message));
await page.route('**/api/**',async route=>{
 const req=route.request(),url=new URL(req.url());
 if(req.method()==='POST'&&url.pathname==='/api/verify'){
  mockedVerifications++;return route.fulfill({json:fixture});
 }
 if(req.method()==='GET'&&url.pathname==='/api/review-context')return route.continue();
 if(req.method()==='GET'&&url.pathname==='/api/history')return route.fulfill({json:
  url.searchParams.has('id')?detail:{items:[detail],total:1}});
 if(req.method()==='GET'&&url.pathname==='/api/reports')return route.continue();
 forbidden.push(req.method()+' '+url.pathname);return route.abort();
});
const out='test-results/v27-draft-ui';await fs.mkdir(out,{recursive:true});
try{
 await page.goto('http://127.0.0.1:3000/',{waitUntil:'networkidle'});
 await page.locator('#verification-question').fill(record.question);
 await page.getByRole('button',{name:/검증 시작/}).click();
 await page.getByRole('complementary',{name:'미검증 답변 초안'}).waitFor();
 assert.equal(await page.getByRole('complementary',{name:'미검증 답변 초안'}).count(),1);
 assert.ok(await page.getByText('검증 결과 · 답변 보류',{exact:true}).isVisible());
 await page.getByRole('complementary',{name:'미검증 답변 초안'}).scrollIntoViewIfNeeded();
 await page.screenshot({path:out+'/main-draft.png'});
 await page.getByRole('button',{name:/검증 기록/}).click();
 await page.getByRole('button',{name:new RegExp(record.question.replace(/[.*+?^${}()|[\]\\]/g,'\\$&'))}).click();
 await page.getByRole('complementary',{name:'미검증 답변 초안'}).waitFor();
 assert.equal(await page.getByRole('complementary',{name:'미검증 답변 초안'}).count(),1);
 await page.screenshot({path:out+'/history-draft.png'});
 await page.getByRole('button',{name:/성능 리포트/}).click();
 await page.getByText('응답 제공과 검증 성공 구분',{exact:true}).waitFor();
 await page.getByText(/초안 포함 응답 제공률:/).waitFor();
 await page.screenshot({path:out+'/separate-delivery-metrics.png'});
 assert.deepEqual(errors,[]);assert.deepEqual(forbidden,[]);
 assert.equal(mockedVerifications,1);assert.deepEqual(await fs.readFile(file),original);
 await fs.writeFile(out+'/result.json',JSON.stringify({passed:true,mockedVerificationRequests:1,
  paidApiCalls:0,oldRecordUnchanged:true,realReadOnlyReports:true,isolatedUserStorage:true}));
 console.log('Draft main/history and separate real SQL report metrics passed; paid calls0.');
}finally{await browser.close();}
