// Synthetic offline review UI. No live health/model/search/DB request is forwarded.
import fs from 'node:fs/promises';
import path from 'node:path';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {pathToFileURL} from 'node:url';
import {createServer} from 'vite';
import react from '@vitejs/plugin-react';

const playwrightModule = process.env.PLAYWRIGHT_MODULE
  || 'C:/Users/doris/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright/index.mjs';
const {chromium} = await import(pathToFileURL(playwrightModule).href);
const base = 'http://127.0.0.1:3013', output = path.resolve('test-results/v33-delivery-review-ui');
const server = await createServer({configFile: false, root: path.resolve('tests/blind-review-ui'),
  plugins: [react()], server: {host: '127.0.0.1', port: 3013, strictPort: true, fs: {allow: [process.cwd()]}}});
const contexts = new Set(), errors = [], forbidden = [], requests = [], passed = [];
let browser;
const timestamp = '2026-11-03T00:00:00.000Z';
const draft = {status: 'unverified', text: '합성 보조 답변입니다. 실제 지식·모델 평가 결과가 아닙니다.',
  notice: '합성 미검증 안내', origin: 'llm_prior_knowledge', included_in_verification: false,
  usable_as_evidence: false, presentation_role: 'unverified_draft', counts_as_generated_answer: false,
  delivery_mode: 'common_knowledge_fallback', eligibility: 'model_screened_not_verified'};
const raw = {id: 'SYN-DRAFT-01', question: '합성 보조 답변 검수 질문입니다.', httpStatus: 200,
  result: {thread_id: '00000000-0000-4000-8000-000000000001', question: '합성 보조 답변 검수 질문입니다.',
    status: 'no_claims', answer: '원래 검증 경로의 합성 보류 안내입니다. 충분한 근거를 확보하지 못했습니다.',
    verdicts: [], source_verdicts: [], question_evidence: [],
    answer_coverage: {status: 'abstained', reference_explanation: draft}}};

async function harness(name) {
  const context = await browser.newContext({viewport: {width: 1300, height: 1100}, acceptDownloads: true});
  contexts.add(context);
  const page = await context.newPage();
  page.on('pageerror', error => errors.push({scenario: name, message: error.message}));
  page.on('dialog', dialog => dialog.accept());
  await context.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url());
    if (url.origin !== base) {forbidden.push({scenario: name, url: request.url()}); return route.abort();}
    if (url.pathname.startsWith('/api/') || url.pathname === '/health') {
      const call = {scenario: name, path: url.pathname, method: request.method()}; requests.push(call);
      if (request.method() === 'GET' && ['/api/review-context', '/api/health', '/health'].includes(url.pathname))
        return route.fulfill({json: {pipeline_version: 'question-first-v33-delivery-review-synthetic'}});
      forbidden.push(call); return route.abort();
    }
    return route.continue();
  });
  await page.goto(base, {waitUntil: 'networkidle'});
  await page.locator('input[type="file"]').waitFor();
  return {page, context};
}

async function upload(page, value, filename = 'synthetic-review-input.json') {
  await page.locator('input[type="file"]').setInputFiles({name: filename, mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify(value))});
}

async function backup(page, filename) {
  const pending = page.waitForEvent('download');
  await page.getByRole('button', {name: '검수 JSON 백업', exact: true}).click();
  const download = await pending;
  await download.saveAs(path.join(output, filename));
  return JSON.parse(await fs.readFile(path.join(output, filename), 'utf8'));
}

async function assertDraftTarget(page, text) {
  await page.getByRole('heading', {name: '미검증 보조 답변 · 답변 수준 검수', exact: true}).waitFor();
  assert.equal(await page.locator('blockquote[aria-label="검수 대상 답변"]').textContent(), text);
  assert.equal(await page.getByRole('radio', {name: /답변 간단 검수/}).isChecked(), true);
  assert.equal(await page.getByRole('radio', {name: /NLI 상세 검수/}).isDisabled(), true);
  assert.equal(await page.getByRole('heading', {name: /② 근거–주장 관계 검수/}).count(), 0);
  assert.equal(await page.locator('.draft-original-result').getAttribute('open'), null);
}

try {
  await fs.mkdir(output, {recursive: true});
  await server.listen();
  browser = await chromium.launch({channel: 'msedge', headless: true});

  // 1. A valid raw no-claims log is reviewed on the actual delivered draft text.
  const first = await harness('raw-draft-answer-only-review');
  await upload(first.page, raw, 'synthetic-raw-draft.json');
  await assertDraftTarget(first.page, draft.text);
  assert.equal(await first.page.locator('.draft-original-result blockquote').textContent(), raw.result.answer);
  assert.equal(await first.page.locator('.draft-original-result blockquote').isVisible(), false);
  await first.page.getByLabel(/^답변 적절성/).selectOption('appropriate');
  await first.page.getByLabel(/^질문 충족 여부/).selectOption('full');
  await first.page.getByRole('button', {name: '작성 완료 문항 일괄 확정', exact: true}).click();
  await first.page.getByRole('heading', {name: 'A 검수 집계 · 미검수 제외', exact: true}).waitFor();
  const completed = await backup(first.page, 'synthetic-draft-review-completed.json');
  assert.equal(completed.schema, 'groundcheck-a-blind-v1');
  const row = completed.cases[0];
  assert.equal(row.answer, draft.text); assert.equal(row.originalStatus, 'no_claims');
  assert.equal(row.delivery.version, 1); assert.equal(row.delivery.kind, 'unverified_draft');
  assert.equal(row.delivery.verificationAnswer, raw.result.answer);
  assert.equal(row.delivery.referenceDraft.text, draft.text);
  assert.equal(row.delivery.referenceDraft.included_in_verification, false);
  assert.equal(row.delivery.referenceDraft.usable_as_evidence, false);
  assert.deepEqual(row.pairs, []);
  assert.equal(completed.reviews[row.id].mode, 'answer_only');
  assert.deepEqual(completed.reviews[row.id].pairs, {});
  assert.match(await first.page.locator('[aria-label="검수 자료 제공 유형"]').textContent(), /불러온 자료: 미검증 보조 답변 1건/);
  assert.match(await first.page.locator('[aria-label="검수 자료 제공 유형"]').textContent(), /확정한 검수: 미검증 보조 답변 1건/);
  await first.page.getByText(/NLI 상세 검수 0문항만: 관계 일치 0\/0쌍/).waitFor();
  await first.page.screenshot({path: path.join(output, 'draft-answer-only-review.png'), fullPage: true, animations: 'disabled'});
  passed.push('raw-draft-target-contains-real-text-without-fabricated-nli-pairs');
  await first.context.close(); contexts.delete(first.context);

  // 2. Export/import retains provenance, fingerprint and explicit human labels exactly.
  const restored = await harness('draft-review-backup-restore');
  await upload(restored.page, completed, 'synthetic-reviewed-backup.json');
  await assertDraftTarget(restored.page, draft.text);
  assert.equal(await restored.page.getByLabel(/^답변 적절성/).inputValue(), 'appropriate');
  assert.equal(await restored.page.getByLabel(/^질문 충족 여부/).inputValue(), 'full');
  const restoredBackup = await backup(restored.page, 'synthetic-draft-review-restored.json');
  assert.deepEqual(restoredBackup, completed);
  passed.push('review-backup-roundtrip-preserves-delivery-hash-and-human-decisions');

  // 3. The same ID with changed draft text cannot inherit the old locked review.
  const changed = structuredClone(raw);
  changed.result.answer_coverage.reference_explanation.text = '내용이 변경된 합성 보조 답변입니다.';
  await upload(restored.page, changed, 'synthetic-changed-draft.json');
  await restored.page.getByRole('alert').filter({hasText: /입력 버전이 달라 합칠 수 없습니다/}).waitFor();
  await assertDraftTarget(restored.page, draft.text);
  assert.deepEqual(await backup(restored.page, 'synthetic-after-rejected-merge.json'), completed);
  passed.push('changed-draft-merge-conflict-preserves-the-previous-review');
  await restored.context.close(); contexts.delete(restored.context);

  // 4. A legacy backup is not reinterpreted or given delivery metadata on restore.
  const oldBase = {id: 'SYN-LEGACY-01', question: '구형 합성 검수 질문입니다.',
    answer: '구형 검수 대상 답변을 그대로 유지합니다.', evidence: [], pairs: [], originalStatus: 'no_claims'};
  const oldCase = {...oldBase, fingerprint: createHash('sha256').update(JSON.stringify(oldBase)).digest('hex')};
  const oldSession = {schema: 'groundcheck-a-blind-v1', reviewer: 'A', createdAt: timestamp,
    datasetUse: 'development_regression', cases: [oldCase], reviews: {[oldCase.id]: {
      mode: 'answer_only', adequacy: 'unverifiable', coverage: 'missing', reason: '합성 구형 검수', pairs: {}, lockedAt: timestamp}}};
  const legacy = await harness('legacy-backup-kept-exactly');
  await upload(legacy.page, oldSession, 'synthetic-legacy-backup.json');
  await legacy.page.getByText('구형/일반 답변 · 제공 유형 미기록', {exact: true}).waitFor();
  assert.equal(await legacy.page.getByRole('heading', {name: '미검증 보조 답변 · 답변 수준 검수', exact: true}).count(), 0);
  assert.equal(await legacy.page.locator('blockquote[aria-label="검수 대상 답변"]').textContent(), oldBase.answer);
  assert.equal(await legacy.page.locator('.draft-original-result').count(), 0);
  assert.deepEqual(await backup(legacy.page, 'synthetic-legacy-roundtrip.json'), oldSession);
  await legacy.page.screenshot({path: path.join(output, 'legacy-backup-unchanged.png'), fullPage: true, animations: 'disabled'});
  passed.push('legacy-backup-input-hash-and-review-remain-unchanged');
  await legacy.context.close(); contexts.delete(legacy.context);

  // 5. The desktop result-backup shape has the same draft semantics, not an invented NLI result.
  const camel = {schema: 'groundcheck-verification-result-backup-v1', exportedAt: timestamp,
    result: {runId: '00000000-0000-4000-8000-000000000005', question: '화면 결과 백업의 합성 질문입니다.',
      status: 'no_claims', answer: raw.result.answer, claims: [], sourceChecks: [], questionEvidence: [],
      answerCoverage: {status: 'abstained', reference_explanation: draft}, persisted: false}};
  const fromResult = await harness('camel-result-backup-import');
  await upload(fromResult.page, camel, 'synthetic-screen-result-backup.json');
  await assertDraftTarget(fromResult.page, draft.text);
  const projected = await backup(fromResult.page, 'synthetic-from-screen-result.json');
  assert.equal(projected.cases[0].id, camel.result.runId);
  assert.equal(projected.cases[0].answer, draft.text);
  assert.deepEqual(projected.cases[0].pairs, []);
  assert.deepEqual(projected.reviews, {});
  passed.push('camel-screen-result-backup-imports-eligible-draft-with-no-human-or-nli-invention');
  await fromResult.context.close(); contexts.delete(fromResult.context);

  assert.deepEqual(errors, []); assert.deepEqual(forbidden, []);
  assert.equal(requests.filter(request => request.method !== 'GET').length, 0);
  await fs.writeFile(path.join(output, 'result.json'), JSON.stringify({passed: true, synthetic: true,
    scenarios: passed, paidApiCalls: 0, realDatabaseWrites: 0, originalReviewFilesChanged: false,
    browserErrors: errors, forbiddenRequests: forbidden, requests}, null, 2));
  console.log('v33 delivery review UI: 5 scenarios passed; health mocked; paid API calls: 0; original reviews untouched.');
} catch (error) {
  await fs.writeFile(path.join(output, 'result.json'), JSON.stringify({passed: false, synthetic: true,
    scenariosCompleted: passed, paidApiCalls: 0, realDatabaseWrites: 0, originalReviewFilesChanged: false,
    error: String(error), browserErrors: errors, forbiddenRequests: forbidden, requests}, null, 2));
  throw error;
} finally {
  for (const context of contexts) await context.close();
  if (browser) await browser.close();
  await server.close();
}
