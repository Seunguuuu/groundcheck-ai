// Synthetic delivery fixture. No paid request is forwarded.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE).href);
const draft={status:'unverified',text:'합성 상식 보조 답변입니다.',notice:'미검증 설명',
 origin:'llm_prior_knowledge',included_in_verification:false,usable_as_evidence:false,
 delivery_mode:'common_knowledge_fallback',eligibility:'model_screened_not_verified'};
const fixture={runId:'synthetic-v29-ui',answer:'검증 근거 부족',initialAnswer:'',revisionHistory:[],
 stopReason:'근거 부족',questionEvidence:[],answerCoverage:{status:'abstained',issues:[],
 pipeline_version:'question-first-v29-common-knowledge-fallback-20261026',reference_explanation:draft},
 iteration:0,elapsedMs:100,engine:'offline fixture',status:'no_claims',completionKind:'no_claims',
 persisted:false,sourceChecks:[],claims:[]};
const browser=await chromium.launch({channel:'msedge',headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1100}});const errors=[];let mocked=0;
page.on('pageerror',e=>errors.push(e.message));
await page.route('**/api/**',async route=>{
 const r=route.request(),p=new URL(r.url()).pathname;
 if(r.method()==='POST'&&p==='/api/verify'){mocked++;return route.fulfill({json:fixture});}
 if(r.method()==='GET'&&p==='/api/review-context')return route.continue();
 errors.push('unexpected request '+r.method()+' '+p);return route.abort();
});
try{
 await page.goto('http://127.0.0.1:3000/',{waitUntil:'networkidle'});
 await page.locator('#verification-question').fill('간단한 상식 질문');
 await page.getByRole('button',{name:/검증 시작/}).click();
 await page.getByRole('heading',{name:'일반 상식 보조 답변 · 외부 근거 확인 전'}).waitFor();
 await page.getByText(draft.text,{exact:true}).waitFor();
 assert.equal(await page.getByText('자동 검증 완료',{exact:true}).count(),0);
 assert.equal(mocked,1);assert.deepEqual(errors,[]);
 const out='test-results/v29-common-knowledge-ui';await fs.mkdir(out,{recursive:true});
 await page.locator('.draft-answer').scrollIntoViewIfNeeded();
 await page.screenshot({path:out+'/common-knowledge-fixture.png'});
 await fs.writeFile(out+'/result.json',JSON.stringify({passed:true,syntheticFixture:true,paidApiCalls:0,mockedVerifications:mocked}));
 console.log('Common knowledge fallback UI passed. Paid API0.');
}finally{await browser.close();}
