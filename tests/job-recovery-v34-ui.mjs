// Actual VerifierApp on an isolated origin. Every API/external request is intercepted.
import fs from 'node:fs/promises';
import path from 'node:path';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {createServer} from 'vite';
import react from '@vitejs/plugin-react';

const {chromium} = await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE
  || 'C:/Users/doris/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright/index.mjs').href);
const base = 'http://127.0.0.1:3014', output = path.resolve('test-results/v34-job-recovery-ui');
const key = 'groundcheck-active-verification-job-v1', stamp = '2026-11-03T00:00:00Z';
const version = 'synthetic-v34-no-paid-calls';
const server = await createServer({configFile: false, root: path.resolve('tests/claim-coverage-ui'),
  plugins: [react()], server: {host: '127.0.0.1', port: 3014, strictPort: true, fs: {allow: [process.cwd()]}}});
const contexts = new Set(), errors = [], forbidden = [], passed = [], allCalls = [];
let browser;
function metadata(number) {return {schema: key, jobId: `00000000-0000-4000-8000-${String(number).padStart(12, '0')}`,
  question: `합성 작업 질문 ${number}입니다.`, documentName: '합성 문서', submittedAt: Date.parse(stamp)};}
function fixture(jobId, question, overrides = {}) {
  return {runId: jobId, question, answerVersion: 'a'.repeat(64), answer: '합성 답변입니다. 실제 지식·정확도 평가 결과가 아닙니다.',
    status: 'needs_review', completionKind: 'pending_review', iteration: 0, elapsedMs: 250, engine: 'Synthetic UI',
    answerCoverage: {status: 'answered', pipeline_version: version}, questionEvidence: [], revisionHistory: [],
    persisted: false, persistence: {status: 'failed', retryable: true, message: '합성 DB 미저장'}, sourceChecks: [],
    claims: [{id: '10000000-0000-4000-8000-000000000001', text: '합성 주장', label: 'refuted', confidence: .99,
      evidence: '합성 근거', evidenceId:'synthetic-evidence', source: 'Synthetic source', explanation: '원래 합성 자동 판정', retrievalScore: .9,
      verificationMethod: 'nli', humanReviewed: false,
      relationChecks: [{source: 'Synthetic source', evidence_id:'synthetic-evidence', nli_evaluated:true, held:false,
        input_snapshot: {premise:'합성 근거',hypothesis:'합성 주장'},
        raw_prediction: {label:'refuted',confidence:.99,model:'test-transformer'}}],
      automaticVerdict: {label: 'refuted', confidence: .99, probabilities: {supported: .005, refuted: .99, neutral: .005},
        explanation: '원래 합성 자동 판정', verificationMethod: 'nli'}, humanDecision: null}], ...overrides};
}
function snapshot(jobId, status, result, error) {return {jobId, status, pipelineVersion: version,
  createdAt: stamp, updatedAt: stamp, ...(result ? {result} : {}), ...(error ? {error} : {})};}
async function harness(name, handler, saved = null, storageFailure = false) {
  const context = await browser.newContext({viewport: {width: 1440, height: 1100}}); contexts.add(context);
  context.setDefaultTimeout(12000);
  const calls = [];
  await context.addInitScript(({key, saved, storageFailure}) => {
    if (!localStorage.getItem('synthetic-seeded')) {
      localStorage.setItem('synthetic-seeded', 'yes');
      localStorage.setItem('groundcheck-a-blind-v1', 'SYNTHETIC-OLD-HUMAN-REVIEW');
      if (saved) localStorage.setItem(key, JSON.stringify(saved));
    }
    if (storageFailure) {
      const original = Storage.prototype.setItem;
      Storage.prototype.setItem = function(item, value) {if (item === key) throw new DOMException('Synthetic quota', 'QuotaExceededError'); return original.call(this, item, value);};
    }
  }, {key, saved, storageFailure});
  await context.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url());
    if (url.origin !== base) {forbidden.push({scenario: name, url: request.url()}); return route.abort();}
    if (!url.pathname.startsWith('/api/') && url.pathname !== '/health') return route.continue();
    const call = {scenario: name, method: request.method(), path: url.pathname,
      id: request.headers()['idempotency-key'], body: request.method() === 'POST' ? request.postDataJSON() : null};
    calls.push(call); allCalls.push(call);
    if (call.path === '/api/review-context' || call.path === '/health' || call.path === '/api/health')
      return route.fulfill({json: {pipeline_version: version}});
    if (await handler(route, call)) return;
    forbidden.push(call); return route.abort();
  });
  async function page() {const p = await context.newPage(); p.on('pageerror', error => errors.push({scenario: name, message: error.message}));
    await p.goto(base, {waitUntil: 'networkidle'}); return p;}
  return {context, page: await page(), anotherPage: page, calls};
}
async function submit(page, question) {
  await page.locator('#verification-question').fill(question);
  await page.getByRole('button', {name: /검증 시작/}).click();
}
function panel(page) {return page.getByRole('region', {name: '서버 작업 상태'});}
function drawer(page) {return page.locator('.review-drawer');}
function posts(calls) {return calls.filter(c => c.path === '/api/verification-jobs' && c.method === 'POST');}

try {
  await fs.mkdir(output, {recursive: true}); await server.listen();
  browser = await chromium.launch({channel: 'msedge', headless: true});

  // Lost POST acknowledgement: reload attaches to the same ID and does not POST again.
  let firstId, firstQuestion, complete = false, original;
  const first = await harness('lost-ack-reload-provenance-and-persistence', async (route, call) => {
    if (call.path === '/api/verification-jobs' && call.method === 'POST') {
      firstId = call.id; firstQuestion = call.body.question; original = fixture(firstId, firstQuestion);
      await route.abort('failed'); return true;
    }
    if (call.path.startsWith('/api/verification-jobs/') && call.method === 'GET') {
      assert.equal(call.path.split('/').at(-1), firstId);
      await route.fulfill({json: snapshot(firstId, complete ? 'succeeded' : 'running', complete ? original : undefined)}); return true;
    }
    if (call.path === '/api/persistence') {
      assert.equal(call.body.runId, firstId);
      await route.fulfill({json: {runId: firstId, persisted: true, persistence: {status: 'saved', retryable: false, message: '합성 저장 완료'}}}); return true;
    }
    if (call.path === '/api/reviews') {
      const reviewed = structuredClone(original); reviewed.persisted = true; reviewed.persistence = {status: 'saved', retryable: false, message: '합성'};
      reviewed.status = 'completed'; reviewed.completionKind = 'human_reviewed';
      reviewed.claims[0].label = 'supported'; reviewed.claims[0].humanReviewed = true;
      reviewed.claims[0].humanDecision = {label: 'supported', comment: ''};
      await route.fulfill({json: reviewed}); return true;
    }
    return false;
  });
  await submit(first.page, '합성 응답 유실 질문입니다.');
  await panel(first.page).getByRole('heading', {name:'검증 중',exact:true}).waitFor();
  assert.equal(await first.page.getByRole('heading', {name:'아직 검증 결과가 없어요'}).count(),0);
  assert.equal(posts(first.calls).length, 1); assert.equal(await first.page.locator('#verification-question').isDisabled(), true);
  await first.page.reload({waitUntil: 'networkidle'});
  await panel(first.page).getByRole('heading', {name:'검증 중',exact:true}).waitFor();
  assert.equal(posts(first.calls).length, 1);
  complete = true;
  await first.page.getByRole('heading', {name:'검수 필요',exact:true}).waitFor();
  assert.equal(await drawer(first.page).count(),0);
  assert.equal(await first.page.locator('.result-primary-answer').isVisible(),true);
  assert.equal(await first.page.locator('.result-disclosure[open]').count(),0);
  await first.page.getByRole('button', {name: 'DB 저장만 다시 시도', exact: true}).click();
  await first.page.getByRole('region',{name:'DB 저장 상태'}).waitFor({state:'hidden'});
  await first.page.getByText('검증 과정과 기술 상세',{exact:true}).click();
  await first.page.getByText('DB 저장 완료',{exact:true}).waitFor();
  assert.equal(posts(first.calls).length, 1);
  const originalScore = await first.page.locator('.overall-ring strong').textContent();
  assert.equal(await first.page.locator('.claim-card').first().isVisible(),false);
  await first.page.locator('summary').filter({hasText:'문장별 판정과 근거'}).click();
  const claimControl=first.page.locator('.claim-card').first();
  await claimControl.click();
  await first.page.getByRole('dialog',{name:'판정 근거'}).waitFor();
  assert.equal(await drawer(first.page).getByRole('button',{name:'닫기',exact:true}).evaluate(el=>document.activeElement===el),true);
  await first.page.keyboard.press('Escape');
  await drawer(first.page).waitFor({state:'hidden'});
  assert.equal(await claimControl.evaluate(el=>document.activeElement===el),true);
  await claimControl.click();
  await drawer(first.page).getByRole('button', {name: '✓ 지지', exact: true}).click();
  assert.equal(await first.page.locator('.overall-ring strong').textContent(), originalScore);
  await drawer(first.page).getByText('모델 관계 점수 99% · 사실 확률 아님', {exact:true}).waitFor();
  await drawer(first.page).getByText('NLI 모순', {exact: true}).waitFor();
  await drawer(first.page).getByRole('button', {name: /^검토 제출/}).click();
  await drawer(first.page).getByText('저장된 사람 판정: 지지', {exact: true}).waitFor();
  await first.page.keyboard.press('Escape');
  await first.page.getByRole('heading',{name:'사람 검수 완료',exact:true}).waitFor();
  assert.equal(await first.page.locator('.overall-ring strong').textContent(), originalScore);
  assert.equal(await first.page.evaluate(key => localStorage.getItem(key), key), null);
  assert.equal(await first.page.evaluate(() => localStorage.getItem('groundcheck-a-blind-v1')), 'SYNTHETIC-OLD-HUMAN-REVIEW');
  await first.page.screenshot({path: path.join(output, 'recovered-job-human-provenance.png'), fullPage: true});
  passed.push('lost POST ack, reload same ID, persistence-only retry and human/model provenance remain separate');
  await first.context.close(); contexts.delete(first.context);

  // Three failed GETs pause polling; explicit resume sends GET, not POST.
  const secondMeta = metadata(2); let resumeHealthy = false, secondGets = 0;
  const second = await harness('poll-pause-and-resume', async (route, call) => {
    if (call.path.startsWith('/api/verification-jobs/') && call.method === 'GET') {
      secondGets++;
      await route.fulfill(resumeHealthy ? {json: snapshot(secondMeta.jobId, 'succeeded', fixture(secondMeta.jobId, secondMeta.question, {status: 'no_claims', claims: [], completionKind: 'unverified_draft'}))}
        : {status: 503, json: {error: '합성 연결 실패'}}); return true;
    } return false;
  }, secondMeta);
  await second.page.setViewportSize({width:390,height:844});
  await panel(second.page).getByRole('heading', {name: /조회 일시 중지/}).waitFor();
  assert.equal(secondGets, 3); assert.equal(posts(second.calls).length, 0);
  resumeHealthy = true;
  const mobileResume=panel(second.page).getByRole('button', {name: /기존 작업 상태 다시 조회/});
  assert.equal(await mobileResume.isVisible(),true);
  await mobileResume.click();
  await second.page.getByRole('heading', {name:'답변 보류',exact:true}).waitFor();
  assert.equal(posts(second.calls).length, 0); assert.equal(secondGets, 4);
  passed.push('GET failure pauses after three attempts and manual resume never creates a job');
  await second.context.close(); contexts.delete(second.context);

  // Unknown acknowledgement followed by a confirmed 404 allows same-key resubmission only.
  let thirdId, thirdPayload, thirdAccepted = false;
  const third = await harness('same-id-explicit-resubmission', async (route, call) => {
    if (call.path === '/api/verification-jobs' && call.method === 'POST') {
      if (!thirdId) {thirdId = call.id; thirdPayload = call.body; await route.fulfill({status: 503, json: {error: '합성 유실'}});}
      else {assert.equal(call.id, thirdId); assert.deepEqual(call.body, thirdPayload); thirdAccepted = true; await route.fulfill({status: 202, json: snapshot(thirdId, 'queued')});}
      return true;
    }
    if (call.path.startsWith('/api/verification-jobs/') && call.method === 'GET') {
      await route.fulfill(thirdAccepted ? {json: snapshot(thirdId, 'succeeded', fixture(thirdId, thirdPayload.question, {status: 'no_claims', claims: []}))}
        : {status: 404, json: {error: '합성 미접수'}}); return true;
    } return false;
  });
  third.page.on('dialog', dialog => dialog.accept());
  await third.page.setViewportSize({width:390,height:844});
  await submit(third.page, '합성 같은 ID 재접수 질문입니다.');
  await panel(third.page).getByRole('heading', {name: /접수 확인 필요/}).waitFor();
  assert.equal(posts(third.calls).length, 1);
  const mobileResubmit=panel(third.page).getByRole('button', {name: /원래 입력·같은 ID로 접수/});
  assert.equal(await mobileResubmit.isVisible(),true);
  assert.equal(await panel(third.page).getByRole('button',{name:'새 요청 준비',exact:true}).isVisible(),true);
  await panel(third.page).getByText(/API 사용량이 발생할 수 있어요/).waitFor();
  await mobileResubmit.click();
  await third.page.getByRole('heading', {name:'답변 보류',exact:true}).waitFor();
  assert.equal(posts(third.calls).length, 2); assert.equal(new Set(posts(third.calls).map(c => c.id)).size, 1);
  passed.push('confirmed missing job allows explicit same-ID/same-payload submission, never a new automatic ID');
  await third.context.close(); contexts.delete(third.context);

  // After a reload no original document payload is available: no resubmit button or automatic POST.
  const fourthMeta = metadata(4);
  const fourth = await harness('reload-missing-payload', async (route, call) => {
    if (call.method === 'GET' && call.path.startsWith('/api/verification-jobs/')) {await route.fulfill({status: 404, json: {error: '합성 미접수'}}); return true;}
    return false;
  }, fourthMeta);
  await panel(fourth.page).getByRole('heading', {name: /접수 확인 필요/}).waitFor();
  assert.equal(await panel(fourth.page).getByRole('button', {name: /원래 입력·같은 ID/}).count(), 0);
  assert.equal(posts(fourth.calls).length, 0);
  fourth.page.on('dialog', dialog => dialog.accept());
  await panel(fourth.page).getByRole('button', {name: /새 요청 준비/}).click();
  assert.equal(await fourth.page.locator('#verification-question').isDisabled(), false);
  assert.equal(posts(fourth.calls).length, 0);
  passed.push('reload with missing server job cannot fabricate or automatically resend the lost document payload');
  await fourth.context.close(); contexts.delete(fourth.context);

  // Storage is a precondition, not a best-effort afterthought.
  const fifth = await harness('storage-failure', async () => false, null, true);
  await submit(fifth.page, '합성 저장소 실패 질문입니다.');
  await panel(fifth.page).getByText(/작업 복구 ID를 안전하게 보관하지 못해/).waitFor();
  assert.equal(posts(fifth.calls).length, 0);
  passed.push('failed browser ID retention blocks every submission');
  await fifth.context.close(); contexts.delete(fifth.context);

  // A second tab follows the shared job instead of producing a second request.
  let sixthId;
  const sixth = await harness('cross-tab-follow-existing-job', async (route, call) => {
    if (call.method === 'POST' && call.path === '/api/verification-jobs') {sixthId = call.id; await route.fulfill({status: 202, json: snapshot(sixthId, 'queued')}); return true;}
    if (call.method === 'GET' && call.path.startsWith('/api/verification-jobs/')) {await route.fulfill({json: snapshot(sixthId, 'running')}); return true;}
    return false;
  });
  const secondTab = await sixth.anotherPage();
  await submit(sixth.page, '합성 탭 동기화 질문입니다.');
  await panel(secondTab).getByRole('heading', {name:'검증 중',exact:true}).waitFor();
  assert.equal(await secondTab.locator('#verification-question').isDisabled(), true);
  assert.equal(await secondTab.locator('#verification-question').inputValue(), '합성 탭 동기화 질문입니다.');
  assert.equal(posts(sixth.calls).length, 1);
  await secondTab.screenshot({path: path.join(output, 'cross-tab-existing-job.png'), fullPage: true});
  passed.push('another tab follows the existing stored job and cannot initiate a duplicate verification');
  await sixth.context.close(); contexts.delete(sixth.context);

  // Terminal interruption must not be portrayed as completed verification or auto-retried.
  const seventhMeta = metadata(7);
  const seventh = await harness('terminal-interruption', async (route, call) => {
    if (call.method === 'GET' && call.path.startsWith('/api/verification-jobs/')) {
      await route.fulfill({json: snapshot(seventhMeta.jobId, 'interrupted', undefined, {code: 'worker_lost', message: '합성 서버 중단 · 자동 재실행 안 함'})}); return true;
    } return false;
  }, seventhMeta);
  await panel(seventh.page).getByRole('heading', {name: /중단됨/}).waitFor();
  assert.equal(posts(seventh.calls).length, 0);
  assert.equal(await seventh.page.locator('#verification-question').isDisabled(), true);
  await panel(seventh.page).getByRole('button', {name: /기존 작업 상태 다시 조회/}).click();
  await panel(seventh.page).getByRole('heading', {name: /중단됨/}).waitFor();
  assert.equal(posts(seventh.calls).length, 0);
  passed.push('terminal interrupted jobs are disclosed and never automatically restarted');
  await seventh.context.close(); contexts.delete(seventh.context);

  const eighthMeta = metadata(8);
  const eighth = await harness('question-mismatch', async (route, call) => {
    if (call.method === 'GET' && call.path.startsWith('/api/verification-jobs/')) {
      await route.fulfill({json: snapshot(eighthMeta.jobId, 'succeeded', fixture(eighthMeta.jobId, '다른 합성 질문입니다.'))}); return true;
    } return false;
  }, eighthMeta);
  await panel(eighth.page).getByText(/완료 결과의 질문이 보관한 작업과 일치하지 않습니다/).waitFor();
  assert.equal(posts(eighth.calls).length, 0); assert.equal(await eighth.page.locator('.result-summary').count(), 0);
  passed.push('a completed result with a different question is blocked instead of replacing the active answer');
  await eighth.context.close(); contexts.delete(eighth.context);

  const ninth = await harness('corrupt-storage-fails-closed', async () => false, 'synthetic invalid metadata');
  await panel(ninth.page).getByText(/브라우저의 작업 복구 정보를 읽지 못했습니다/).waitFor();
  assert.equal(posts(ninth.calls).length, 0); assert.equal(await ninth.page.locator('#verification-question').isDisabled(), true);
  assert.equal(await ninth.page.evaluate(key => JSON.parse(localStorage.getItem(key)), key), 'synthetic invalid metadata');
  passed.push('corrupt recovery metadata is retained and cannot silently trigger a new verification');
  await ninth.context.close(); contexts.delete(ninth.context);

  // Policy neutral with no scored comparison must never present a zero probability.
  const tenthMeta=metadata(10);
  const tenth=await harness('non-comparison-never-looks-like-a-zero-score',async(route,call)=>{
    if (call.method!=='GET' || !call.path.startsWith('/api/verification-jobs/')) return false;
    const source={source:'합성 공식 원문',source_url:'https://example.invalid/rule',text:'합성 조항의 정확한 원문'};
    const data=fixture(tenthMeta.jobId,tenthMeta.question,{answer:'합성 주장',questionEvidence:[source],
      answerCoverage:{status:'partial',pipeline_version:version,execution_profile:{nli_mode:'transformers'}}});
    Object.assign(data.claims[0],{label:'neutral',confidence:0,evidence:'',evidenceId:null,relationChecks:[],
      verificationMethod:'insufficient_evidence',
      automaticVerdict:{label:'neutral',confidence:0,explanation:'비교하지 않음',verificationMethod:'insufficient_evidence'}});
    await route.fulfill({json:snapshot(tenthMeta.jobId,'succeeded',data)});
    return true;
  },tenthMeta);
  await tenth.page.getByRole('region',{name:'대표 출처'}).waitFor();
  assert.equal(await drawer(tenth.page).count(),0);
  await tenth.page.locator('summary').filter({hasText:'문장별 판정과 근거'}).click();
  const noComparison=tenth.page.locator('.claim-card').getByText('NLI 비교 안 함',{exact:true});
  await noComparison.click();
  await drawer(tenth.page).getByText('NLI 비교 안 함',{exact:true}).waitFor();
  assert.equal(await drawer(tenth.page).getByText(/모델 관계 점수|자동 관계 확률/).count(),0);
  assert.equal(posts(tenth.calls).length,0);
  passed.push('answer and retained source render first; absent NLI compares never receive a percentage');
  await tenth.context.close(); contexts.delete(tenth.context);

  const eleventhMeta=metadata(11);
  const eleventh=await harness('input-error-visible-beside-existing-result',async(route,call)=>{
    if (call.method!=='GET' || !call.path.startsWith('/api/verification-jobs/')) return false;
    const data=fixture(eleventhMeta.jobId,eleventhMeta.question);
    await route.fulfill({json:snapshot(eleventhMeta.jobId,'succeeded',data)});
    return true;
  },eleventhMeta);
  await eleventh.page.getByRole('heading',{name:'검수 필요',exact:true}).waitFor();
  await submit(eleventh.page,'달');
  await eleventh.page.locator('#verification-input-error').waitFor();
  assert.match(await eleventh.page.locator('#verification-input-error').textContent(),/질문/);
  assert.equal(await eleventh.page.locator('#verification-question').getAttribute('aria-invalid'),'true');
  await eleventh.page.getByText(/이전 질문의 결과입니다/).waitFor();
  assert.equal(posts(eleventh.calls).length,0);
  await eleventh.page.locator('#verification-question').fill('추가 대조 질문입니다.');
  await eleventh.page.locator('#verification-input-error').waitFor({state:'hidden'});
  assert.equal(posts(eleventh.calls).length,0);
  passed.push('invalid input is announced above the old result and editing clears only its error');
  await eleventh.context.close(); contexts.delete(eleventh.context);

  const twelfthMeta=metadata(12), archiveMeta=metadata(112);
  const archive={id:archiveMeta.jobId,question:archiveMeta.question,status:'needs_review',answer:'합성 저장 답변',
    created_at:stamp,iteration:0,claim_count:1,source_count:0,review_count:0,
    verdicts:[{id:'claim',claim:'합성 저장 답변',label:'neutral',confidence:0,explanation:'확인 필요',
      verification_method:'insufficient_evidence',human_reviewed:false,evidence:null}],source_verdicts:[],reviews:[]};
  const twelfth=await harness('queued-work-explains-blocked-story-review',async(route,call)=>{
    if (call.method!=='GET') return false;
    if (call.path.startsWith('/api/verification-jobs/')) {
      await route.fulfill({json:snapshot(twelfthMeta.jobId,'running')});
      return true;
    }
    if (call.path==='/api/history') {
      const query=new URL(route.request().url()).searchParams;
      await route.fulfill({json:query.has('id')?archive:{items:[archive],total:1}});
      return true;
    }
    return false;
  },twelfthMeta);
  await panel(twelfth.page).getByRole('heading',{name:'검증 중',exact:true}).waitFor();
  await twelfth.page.getByRole('button',{name:/검증 기록/}).click();
  await twelfth.page.getByRole('button',{name:new RegExp(archiveMeta.question)}).click();
  await twelfth.page.getByText(/이 기록의 답변과 근거는 지금도 볼 수 있어요/).waitFor();
  assert.equal(await twelfth.page.getByRole('button',{name:'이 답변 검수 이어하기'}).isDisabled(),true);
  assert.equal(twelfth.calls.filter(a=>a.path==='/api/review-session').length,0);
  assert.equal(posts(twelfth.calls).length,0);
  passed.push('history keeps readable results and visibly explains why editing review is paused');
  await twelfth.context.close(); contexts.delete(twelfth.context);

  const thirteenthMeta=metadata(13);
  const thirteenth=await harness('completed-human-refutation-is-not-a-verified-answer',async(route,call)=>{
    if (call.method!=='GET' || !call.path.startsWith('/api/verification-jobs/')) return false;
    const data=fixture(thirteenthMeta.jobId,thirteenthMeta.question,{status:'completed',
      completionKind:'human_reviewed',answer:'합성 잘못된 문장입니다.',persisted:true});
    Object.assign(data.claims[0],{text:data.answer,label:'refuted',humanReviewed:true,
      humanDecision:{label:'refuted',comment:'합성 검수 근거'}});
    await route.fulfill({json:snapshot(thirteenthMeta.jobId,'succeeded',data)});
    return true;
  },thirteenthMeta);
  await thirteenth.page.getByRole('heading',{name:/사람 검수 완료.*모순 1건/}).waitFor();
  await thirteenth.page.getByText(/검수 대상 원본/).first().waitFor();
  assert.equal(await thirteenth.page.getByRole('region',{name:'검증 답변'}).count(),0);
  assert.equal(await drawer(thirteenth.page).count(),0);
  assert.equal(posts(thirteenth.calls).length,0);
  passed.push('a saved human refutation stays visible before technical or sentence details');
  await thirteenth.context.close(); contexts.delete(thirteenth.context);

  // Retaining a new recovery ID may fail while the prior result remains visible.
  const fourteenthMeta = metadata(14);
  const fourteenth = await harness('storage-failure-after-existing-result', async (route, call) => {
    if (call.path === '/api/verification-jobs/' + fourteenthMeta.jobId && call.method === 'GET') {
      await route.fulfill({json: snapshot(fourteenthMeta.jobId, 'succeeded', fixture(fourteenthMeta.jobId, fourteenthMeta.question))});
      return true;
    }
    return false;
  }, fourteenthMeta, true);
  await fourteenth.page.getByRole('heading',{name:'검수 필요',exact:true}).waitFor();
  await submit(fourteenth.page, '합성 새 질문입니다.');
  const submissionAlert = fourteenth.page.locator('#verification-input-error');
  await submissionAlert.waitFor();
  assert.match(await submissionAlert.textContent(), /작업 복구 ID를 안전하게 보관하지 못해/);
  assert.equal(await submissionAlert.getAttribute('role'), 'alert');
  assert.equal(await fourteenth.page.locator('.result-primary-answer').isVisible(),true);
  assert.equal(await fourteenth.page.locator('#verification-question').isDisabled(), true);
  assert.equal(posts(fourteenth.calls).length, 0);
  assert.equal(await fourteenth.page.evaluate(key => JSON.parse(localStorage.getItem(key)).jobId, key), fourteenthMeta.jobId);
  passed.push('storage precondition failure stays visible without submitting or losing the prior result');
  await fourteenth.context.close(); contexts.delete(fourteenth.context);

  assert.deepEqual(errors, []); assert.deepEqual(forbidden, []);
  await fs.writeFile(path.join(output, 'result.json'), JSON.stringify({passed: true, scenarios: passed,
    apiCallsMocked: allCalls, forbiddenRequests: forbidden, pageErrors: errors, paidApiCalls: 0}, null, 2));
  console.log(JSON.stringify({passed: true, scenarios: passed.length, paidApiCalls: 0, output}, null, 2));
} catch (error) {
  await fs.writeFile(path.join(output, 'result.json'), JSON.stringify({passed: false, scenarios: passed,
    error: String(error.stack ?? error), forbiddenRequests: forbidden, pageErrors: errors, apiCallsMocked: allCalls}, null, 2));
  throw error;
} finally {
  for (const context of contexts) await context.close().catch(() => {});
  await browser?.close(); await server.close();
}
