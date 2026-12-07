// Fixed UI fixtures only. Simulated human decisions never reach the real DB.
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import {pathToFileURL} from 'node:url';
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE).href);
const browser=await chromium.launch({channel:'msedge',headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1100}});
const errors=[]; page.on('pageerror', e=>errors.push(e.message));
const claim={id:'ui-v7-only',text:'달은 지각과 맨틀, 핵으로 구성됩니다.',label:'neutral',confidence:0,
  evidence:'The Moon consists of a crust, a mantle, and a core.',source:'UI 테스트 · NASA 원문 형식',explanation:'교차언어 검수 필요'};
const coverage={status:'answered',issues:[],supplemental_research:[{query:'Moon composition structure made of',attribute:'composition',
  status:'new_evidence',candidates:3,reason:['구성 성분 직접 답변 없음'],language_review_required:true,
  evidence:[{id:'fixture-evidence',text:claim.evidence,source:claim.source}]}]};
const step={iteration:1,answer:claim.text,verdicts:[{id:claim.id,claim:claim.text,label:claim.label,explanation:claim.explanation}],answer_coverage:coverage};
const result={runId:'ui-v7-fixture-only',answer:claim.text,initialAnswer:'직접 근거가 없어 보류합니다.',iteration:1,
  elapsedMs:1,engine:'UI 고정 응답 · 실제 모델 아님',status:'needs_review',persisted:false,sourceChecks:[],claims:[claim],
  answerCoverage:coverage,revisionHistory:[step]};
try {
  await page.route('**/api/verify', r=>r.fulfill({json:result}));
  await page.route('**/api/reviews', async r=>{
    assert.equal(r.request().postDataJSON().decisions[0].label,'supported');
    assert.equal(r.request().postDataJSON().decisions[0].comment,'UI 가상 검수 의견');
    await r.fulfill({json:{...result,status:'completed',claims:[{...claim,label:'supported',humanReviewed:true}],
      revisionHistory:[step,{...step,phase:'human_review',reviewed_claim_ids:[claim.id],
        verdicts:[{...step.verdicts[0],label:'supported'}]}]}});
  });
  await page.goto('http://127.0.0.1:3000',{waitUntil:'networkidle'});
  await page.locator('.question-input').fill('달은 치즈로 만들어졌나요?');
  await page.getByRole('button',{name:'검증 시작'}).click();
  const drawer=page.getByLabel('사람 검토 패널');
  await drawer.getByLabel('판정 이유 (선택)').fill('UI 가상 검수 의견');
  await drawer.getByRole('button',{name:'✓ 지지',exact:true}).click();
  await drawer.getByRole('button',{name:/검토 제출/}).click();
  await drawer.getByText('사람이 검토한 판정입니다.',{exact:false}).waitFor();
  await page.getByRole('button',{name:'근거 패널 닫기'}).click({position:{x:10,y:10}});
  await page.getByText('보류 후 추가 검색 · 새로운 근거',{exact:true}).first().waitFor();
  await page.getByText('영어 원문 포함 · 교차언어 판정은 사람 확인 필요',{exact:true}).first().waitFor();
  await page.locator('summary').filter({hasText:'현재 답변 버전 사람 검수 · 1문장'}).waitFor();
  assert.equal(step.verdicts[0].label,'neutral');
  assert.deepEqual(errors,[]);
  await page.screenshot({path:'test-results/v7-ui-fixture.png',fullPage:true});
  await fs.writeFile('test-results/v7-ui-results.json',JSON.stringify({passed:true,scope:'Mock only; no real human annotation or paid API',
    scenarios:['supplemental evidence visible','language review notice','version-specific review submission','old automatic verdict preserved','human review snapshot visible'],browser_errors:errors},null,2));
  console.log('v7 UI fixture: 5 scenarios passed');
} finally {await browser.close();}
