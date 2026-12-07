// Synthetic UI fixture, not a real model answer or measured performance.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE).href);
const version='question-first-v28-web-corroboration-review-20261026';
const answer='가람 장치는 손잡이를 돌려 작동합니다.';
const fixture={runId:'synthetic-v28-ui',answer,initialAnswer:answer,revisionHistory:[],
 stopReason:'웹 출처 독립성 미확정 · 사람 검수 필요',questionEvidence:[],
 answerCoverage:{status:'answered',issues:[],pipeline_version:version,
  web_corroboration:{status:'consistent_review',requires_human_review:true,independence:'heuristic_not_verified',
   automatic_verified:false,evidence_ids:['a','b'],note:'합성 UI 자료. 출처 독립성과 사실 진위는 미확정입니다.'}},
 iteration:0,elapsedMs:100,engine:'offline fixture',status:'needs_review',completionKind:'pending_review',persisted:false,
 sourceChecks:[],claims:[{id:'c',text:answer,label:'supported',confidence:.97,evidence:'합성 웹 자료',
  source:'UI fixture — not real evidence',explanation:'합성 관계 판정',verificationMethod:'nli',humanReviewed:false}]};
const browser=await chromium.launch({channel:'msedge',headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1100}}),errors=[],forbidden=[];
let mocked=0;page.on('pageerror',e=>errors.push(e.message));
await page.route('**/api/**',async route=>{
 const req=route.request(),path=new URL(req.url()).pathname;
 if(req.method()==='POST'&&path==='/api/verify'){mocked++;return route.fulfill({json:fixture});}
 if(req.method()==='GET'&&['/api/review-context','/api/reports'].includes(path))return route.continue();
 forbidden.push(req.method()+' '+path);return route.abort();
});
try{
 await page.goto('http://127.0.0.1:3000/',{waitUntil:'networkidle'});
 await page.locator('#verification-question').fill('가람 장치는 어떻게 작동하나요?');
 await page.getByRole('button',{name:/검증 시작/}).click();
 await page.locator('.drawer-backdrop').click({position:{x:10,y:10}});
 await page.getByText('교차 대조 답변 · 검수 필요',{exact:true}).waitFor();
 await page.getByRole('complementary',{name:'웹 근거 교차 대조 검수 안내'}).waitFor();
 assert.equal(await page.getByText('자동 검증 완료',{exact:true}).count(),0);
 const out='test-results/v28-web-review-ui';await fs.mkdir(out,{recursive:true});
 await page.getByRole('complementary',{name:'웹 근거 교차 대조 검수 안내'}).scrollIntoViewIfNeeded();
 await page.screenshot({path:out+'/web-review-fixture.png'});
 await page.getByRole('button',{name:/성능 리포트/}).click();
 await page.getByText('웹 교차 대조 · 검수 대기',{exact:true}).waitFor();
 assert.deepEqual(errors,[]);assert.deepEqual(forbidden,[]);assert.equal(mocked,1);
 await fs.writeFile(out+'/result.json',JSON.stringify({passed:true,syntheticFixture:true,
  mockedVerifications:1,paidApiCalls:0,realReadOnlyReport:true,automaticCompletionNotShown:true}));
 console.log('Web crosscheck review UI and real read-only report passed; paid API0.');
}finally{await browser.close();}
