// Isolated synthetic UI fixture only. Never edits the user's real reviews/cohort.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {parseSavedCases,newSession,blankReview,restoreSession} from '../app/lib/blindReview.ts';
import {mockReviewContext} from './lib/mock-review-context.mjs';
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE).href);
const cases=await parseSavedCases([1,2,3].map(n=>({id:`SYNTHETIC_BATCH_${n}`,question:`합성 UI 시험 ${n}번`,
  result:{status:'completed',answer:'합성 답변으로 실제 지식이 아닙니다.',verdicts:[{
    claim:'합성 주장입니다.',verification_method:'nli',
    comparison_items:[{evidence:{id:'e',source:'SYNTHETIC ONLY',text:'합성 근거입니다.',source_url:'https://example.invalid'}}],
    relation_checks:[{evidence_id:'e',source:'SYNTHETIC ONLY',raw_prediction:{model:'synthetic-test-only',
      label:'supported',probabilities:{supported:1,refuted:0,neutral:0}}}]}]}})));
const fixture=newSession(cases);
for(const [i,c] of cases.entries())fixture.reviews[c.id]=blankReview(i===1?'detailed':'answer_only');
const browser=await chromium.launch({channel:'msedge',headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1000}}),calls=[],errors=[];
page.on('pageerror',e=>errors.push(e.message));
await page.route('**/api/**',async r=>{if(await mockReviewContext(r))return;calls.push(r.request().url());return r.abort();});
const out='test-results/batch-review-ui-20261025';await fs.mkdir(out,{recursive:true});
try{
  await page.goto('http://127.0.0.1:3000/',{waitUntil:'networkidle',timeout:120000});
  await page.getByRole('button',{name:/A 블라인드 검수/}).click();
  let panel=page.getByRole('region',{name:'A 블라인드 검수'});
  page.once('dialog',d=>{assert.match(d.message(),/미확인 검수 자료/);return d.accept();});
  await panel.locator('input[type=file]').setInputFiles({name:'synthetic-ui-only.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(fixture))});
  const batch=()=>panel.getByRole('button',{name:'작성 완료 문항 일괄 확정',exact:true});
  await panel.getByText('확정 0/3 · 미검수 3',{exact:true}).waitFor();
  assert.equal(await batch().isDisabled(),true);
  async function answer(){
    await panel.getByLabel(/^답변 적절성/).selectOption('unverifiable');
    await panel.getByLabel(/^질문 충족 여부/).selectOption('missing');
    // Answer-level reasons are intentionally left blank to test optional input.
  }
  await answer();
  await panel.getByRole('button',{name:'다음',exact:true}).click();
  await answer(); // Detailed row still lacks pair labels and must not count as ready.
  await panel.getByText('확정 대기 1건 · 작성 필요 2건',{exact:true}).waitFor();
  await panel.getByLabel(/^나의 관계 판정/).selectOption('unreviewable');
  await panel.getByLabel('관계 판정 이유',{exact:true}).fill('실제 지식이 아닌 합성 입력입니다.');
  await panel.getByText('확정 대기 2건 · 작성 필요 1건',{exact:true}).waitFor();
  await page.reload({waitUntil:'networkidle'});
  await page.getByRole('button',{name:/A 블라인드 검수/}).click();
  panel=page.getByRole('region',{name:'A 블라인드 검수'});
  await panel.getByText('확정 대기 2건 · 작성 필요 1건',{exact:true}).waitFor();
  page.once('dialog',d=>d.dismiss());await batch().click();
  await panel.getByText('확정 0/3 · 미검수 3',{exact:true}).waitFor();
  page.once('dialog',d=>{assert.match(d.message(),/완료 문항 2건/);return d.accept();});
  await batch().click();await panel.getByText('확정 2/3 · 미검수 1',{exact:true}).waitFor();
  assert.equal(await panel.getByText(/원래 NLI:/).count(),0);
  await panel.getByRole('button',{name:'작성 필요한 첫 문항으로 이동'}).click();
  assert.equal(await panel.getByLabel('검수 문항').inputValue(),'2');
  await answer();page.once('dialog',d=>d.accept());await batch().click();
  await panel.getByText('확정 3/3 · 미검수 0',{exact:true}).waitFor();
  assert.equal(await batch().isDisabled(),true);
  assert.equal(await panel.getByText(/원래 NLI:/).count(),0);
  const download=page.waitForEvent('download');await panel.getByRole('button',{name:'검수 JSON 백업'}).click();
  const saved=await restoreSession(JSON.parse(await fs.readFile(await(await download).path())));
  assert.ok(Object.values(saved.reviews).every(r=>r.lockedAt&&!r.revealedAt));
  assert.ok(Object.values(saved.reviews).every(r=>r.reason===''));
  assert.deepEqual(saved.cases,fixture.cases);
  assert.deepEqual(calls,[]);assert.deepEqual(errors,[]);
  await page.screenshot({path:out+'/synthetic-batch-confirm.png'});
  await fs.writeFile(out+'/result.json',JSON.stringify({passed:true,fixture:'synthetic-only',
    incompleteExcluded:true,cancelPreservesDrafts:true,draftsSurviveReload:true,
    predictionsRemainHidden:true,actualCohortHumanLabelsAdded:0,apiCalls:0,readOnlyContextMocked:true},null,2));
  console.log('Synthetic batch UI passed: drafts, cancel, partial/all confirmation, export. Real cohort untouched; API calls 0.');
}finally{await browser.close();}
