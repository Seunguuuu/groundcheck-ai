// UI integration uses explicit fixed responses, NOT paid APIs or real human labels.
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {pathToFileURL} from 'node:url';
const {chromium}=await import(process.env.PLAYWRIGHT_MODULE?pathToFileURL(process.env.PLAYWRIGHT_MODULE).href:'playwright');
const browser=await chromium.launch({channel:'msedge',headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1000}});
const errors=[];page.on('pageerror',e=>errors.push(e.message));
try{
  await page.goto('http://127.0.0.1:3000',{waitUntil:'networkidle'});
  await page.getByRole('button',{name:/반복 평가/}).click();
  await page.getByRole('button',{name:/새 NLI 검수 초안 24건/}).click();
  const panel=page.getByRole('region',{name:'NLI 정답 검수 도구'});
  await panel.getByText('2인 합의 0/24',{exact:false}).waitFor();
  await page.screenshot({path:'test-results/v6-review-draft.png',fullPage:true});
  const lock=panel.getByRole('button',{name:'2인 합의 후 평가셋 잠금·내려받기'});
  assert.equal(await lock.isDisabled(),true);
  const details=panel.locator('details');
  for(let i=0;i<await details.count();i++){
    const row=details.nth(i);await row.locator('summary').click();
    await row.getByLabel('검수자 A 이름/식별자').fill('UI테스트A(가상)');
    await row.getByLabel('검수자 B 이름/식별자').fill('UI테스트B(가상)');
    await row.getByLabel('검수자 A 판정').selectOption('neutral');
    await row.getByLabel('검수자 B 판정').selectOption(i===0?'supported':'neutral');
    await row.locator('summary').click();
  }
  assert.equal(await lock.isDisabled(),true); // One dispute blocks locking.
  await details.first().locator('summary').click();
  await details.first().getByLabel('검수자 B 판정').selectOption('neutral');
  assert.equal(await lock.isDisabled(),false);
  const pending=page.waitForEvent('download');await lock.click();const download=await pending;
  const bytes=await fs.readFile(await download.path());const locked=JSON.parse(bytes);
  assert.equal(locked.locked,true);assert.equal(locked.cases.length,24);
  assert.equal(locked.dataset_sha256,createHash('sha256').update(JSON.stringify(locked.cases)).digest('hex'));
  assert.equal(await details.first().getByLabel('검수자 A 판정').isDisabled(),true);
  // Test data remain in memory/download temp only; never save as real annotation.
  locked.cases[0].premise='변조된 UI 테스트 원문';
  page.once('dialog',d=>d.accept());
  await panel.locator('input[type=file]').setInputFiles({name:'tampered-ui-only.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(locked))});
  await panel.getByRole('alert').filter({hasText:'SHA-256'}).waitFor();
  await page.reload({waitUntil:'networkidle'});
  const smoke=JSON.parse(await fs.readFile('test-results/v6-relations-smoke-20261010/results.json','utf8'));
  const row=smoke.cases.find(r=>r.id==='h-e08');
  const relation={source:'UI 고정 응답 · 실제 검색 아님',held:true,raw_prediction:row.raw,audit:row.audit};
  const claim={id:'ui-v6-claim',text:row.hypothesis,label:'neutral',confidence:0,evidence:row.premise,
    source:relation.source,explanation:'사건·연도 관계 충돌로 자동 확정 보류',relationChecks:[relation]};
  const provenance={host_count:1,passage_count:1,duplicate_body_count:0,independence:'unverified',date_review_required:true,
    sources:[{source:relation.source,host:'example.org',publisher:'UI 테스트',published_at:null,date_status:'unknown'}],note:'UI 고정 응답 · 출처 독립성 미검증'};
  const response={runId:'ui-v6-only',answer:row.hypothesis,initialAnswer:row.hypothesis,iteration:0,elapsedMs:100,
    engine:'UI 테스트 고정 응답',status:'needs_review',persisted:false,sourceChecks:[],claims:[claim],
    answerCoverage:{status:'unassessed',retrieval:[{query:'누리공장 폐쇄 연도',status:'ready',selected:1,provenance}]}};
  await page.route('**/api/verify',route=>route.fulfill({json:response}));
  await page.locator('.question-input').fill('누리공장의 폐쇄 연도는?');
  await page.getByRole('button',{name:'검증 시작'}).click();
  const relationDetail=page.locator('.relation-explanation');await relationDetail.locator('summary').click();
  await page.getByText('폐쇄 →').filter({hasText:'2019년'}).waitFor();
  assert.equal(await page.locator('.relation-explanation mark').filter({hasText:'2019년'}).count(),1);
  await page.screenshot({path:'test-results/v6-relation-explanation.png',fullPage:true});
  await page.getByRole('button',{name:'근거 패널 닫기'}).click({position:{x:10,y:10}});
  await page.getByText('질문별 근거 검색 · 채택/보류 이유').click();
  await page.getByLabel('출처 날짜와 독립성 점검').getByText('출처 독립성: 미검증',{exact:false}).waitFor();
  assert.deepEqual(errors,[]);
  await fs.writeFile('test-results/v6-ui-results.json',JSON.stringify({passed:true,scope:'Mock UI only; annotations are simulated, not gold labels',scenarios:['unreviewed metrics','24-case load','dispute blocks lock','locked download hash','tamper rejection','event explanation','provenance visibility'],browser_errors:errors},null,2));
  console.log('v6 UI scenarios passed (explicit fixed responses; no paid API calls)');
}catch(e){await page.screenshot({path:'test-results/v6-ui-failure.png',fullPage:true});throw e;}
finally{await browser.close();}
