// Synthetic browser regression. Every API request is intercepted; no live API or DB is used.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {createServer} from 'vite';
import react from '@vitejs/plugin-react';

const playwrightModule = process.env.PLAYWRIGHT_MODULE
  || 'C:/Users/doris/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright/index.mjs';
const {chromium} = await import(pathToFileURL(playwrightModule).href);
const base = 'http://127.0.0.1:3011';
const output = path.resolve('test-results/v31-persistence-ui');
const version = 'question-first-v31-persistence-recovery-synthetic';
const contexts = new Set();
const errors = [], forbidden = [], calls = [], passed = [];
const server = await createServer({configFile: false, root: path.resolve('tests/claim-coverage-ui'),
  plugins: [react()], server: {host: '127.0.0.1', port: 3011, strictPort: true, fs: {allow: [process.cwd()]}}});
let browser;

function fixture(number, overrides = {}) {
  const suffix = String(number).padStart(12, '0');
  const answer = `합성 검증 결과 ${number}입니다. 실제 사실·성능 평가 자료가 아닙니다.`;
  return {runId: `00000000-0000-4000-8000-${suffix}`, answerVersion: String(number).repeat(64),
    question: `합성 질문 ${number}의 답변은 무엇인가요?`, answer, initialAnswer: answer,
    revisionHistory: [], stopReason: '합성 UI 회귀 검사', questionEvidence: [],
    answerCoverage: {status: 'answered', issues: [], pipeline_version: version},
    iteration: 0, elapsedMs: 100, engine: 'Synthetic fixture — no model calls', status: 'needs_review',
    completionKind: 'pending_review', persisted: false,
    persistence: {status: 'failed', retryable: true, message: '합성 DB 저장 실패 · 기존 결과 저장만 재시도할 수 있습니다.'},
    sourceChecks: [], claims: [{id: `10000000-0000-4000-8000-${suffix}`, text: answer,
      label: 'neutral', confidence: .91, evidence: '합성 원문이며 실제 검증 근거가 아닙니다.',
      source: 'Synthetic browser test', explanation: '합성 NLI 판정', retrievalScore: .9,
      verificationMethod: 'nli', humanReviewed: false, relationChecks: []}], ...overrides};
}

function saved(runId) {
  return {runId, persisted: true, persistence: {status: 'saved', retryable: false, message: '합성 DB 저장 완료'}};
}

async function harness(name, fixtures, persist) {
  const context = await browser.newContext({viewport: {width: 1440, height: 1100}, acceptDownloads: true});
  contexts.add(context);
  const page = await context.newPage();
  const localCalls = [];
  let verificationIndex = 0, persistenceIndex = 0;
  page.on('pageerror', error => errors.push({scenario: name, message: error.message}));
  await context.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url());
    if (url.origin !== base) {
      forbidden.push({scenario: name, method: request.method(), url: request.url()});
      return route.abort();
    }
    if (url.pathname === '/health' || url.pathname === '/api/health')
      return route.fulfill({json: {pipeline_version: version, sql_enabled: false, synthetic: true}});
    if (!url.pathname.startsWith('/api/')) return route.continue();
    const call = {scenario: name, method: request.method(), path: url.pathname,
      body: request.method() === 'POST' ? request.postDataJSON() : null};
    calls.push(call); localCalls.push(call);
    if (request.method() === 'GET' && url.pathname === '/api/review-context')
      return route.fulfill({json: {pipeline_version: version}});
    if (request.method() === 'POST' && url.pathname === '/api/verify') {
      const response = fixtures[verificationIndex++];
      if (response) return route.fulfill({json: response});
    }
    if (request.method() === 'POST' && url.pathname === '/api/persistence' && persist)
      return persist(route, call.body, ++persistenceIndex);
    forbidden.push(call);
    return route.abort();
  });
  await page.goto(base, {waitUntil: 'networkidle'});
  return {context, page, calls: localCalls};
}

async function run(page, value) {
  await page.locator('#verification-question').fill(value.question);
  await page.getByRole('button', {name: /검증 시작/}).click();
  await page.getByRole('heading', {name: 'NLI 검증 대시보드'}).waitFor();
  await page.getByRole('complementary', {name: '사람 검토 패널'}).waitFor();
  await closeDrawer(page);
  assert.equal(await page.locator('.answer-block > p').first().textContent(), value.answer);
}

async function closeDrawer(page) {
  await page.getByRole('complementary', {name: '사람 검토 패널'})
    .getByRole('button', {name: '닫기', exact: true}).click();
}

async function assertHumanDraft(page, comment) {
  await page.locator('.claim-card').first().click();
  const drawer = page.getByRole('complementary', {name: '사람 검토 패널'});
  assert.equal(await drawer.getByRole('textbox', {name: '판정 이유 (선택)'}).inputValue(), comment);
  assert.match(await drawer.getByRole('button', {name: /모순/}).getAttribute('class'), /chosen refuted/);
  await closeDrawer(page);
}

async function backup(page, filename) {
  const pending = page.waitForEvent('download');
  await page.getByRole('button', {name: '결과 JSON 백업', exact: true}).click();
  const download = await pending;
  await download.saveAs(path.join(output, filename));
  const value = JSON.parse(await fs.readFile(path.join(output, filename), 'utf8'));
  assert.equal(value.schema, 'groundcheck-verification-result-backup-v1');
  assert.ok(Number.isFinite(Date.parse(value.exportedAt)));
  return value;
}

function posts(localCalls, pathname) {
  return localCalls.filter(call => call.method === 'POST' && call.path === pathname);
}

try {
  await fs.mkdir(output, {recursive: true});
  await server.listen();
  browser = await chromium.launch({channel: 'msedge', headless: true});

  // 1–2. Warning/backup, failed storage retry, successful retry; no re-verification.
  const original = fixture(1);
  const first = await harness('warning-backup-and-storage-only-retry', [original], async (route, body, attempt) => {
    assert.deepEqual(body, {runId: original.runId, answerVersion: original.answerVersion});
    return attempt === 1
      ? route.fulfill({status: 503, json: {error: '합성 저장 오류입니다. 기존 답변은 유지됩니다.'}})
      : route.fulfill({json: saved(original.runId)});
  });
  await run(first.page, original);
  const warning = first.page.getByRole('region', {name: 'DB 저장 상태'});
  await warning.getByRole('heading', {name: 'DB 미저장 · 같은 질문을 다시 실행하지 마세요'}).waitFor();
  await warning.getByRole('button', {name: 'DB 저장만 다시 시도', exact: true}).waitFor();
  const downloaded = await backup(first.page, 'synthetic-unsaved-result.json');
  assert.deepEqual(downloaded.result, original);
  await warning.scrollIntoViewIfNeeded();
  await first.page.screenshot({path: path.join(output, 'unsaved-warning.png'), fullPage: true});
  passed.push('unpersisted-warning-and-result-json-backup');

  const comment = '합성 검수 의견 — 저장만 재시도해도 이 입력이 남아야 합니다.';
  await first.page.locator('.claim-card').first().click();
  const drawer = first.page.getByRole('complementary', {name: '사람 검토 패널'});
  await drawer.getByRole('button', {name: /모순/}).click();
  await drawer.getByRole('textbox', {name: '판정 이유 (선택)'}).fill(comment);
  await closeDrawer(first.page);
  await warning.getByRole('button', {name: 'DB 저장만 다시 시도', exact: true}).click();
  await warning.getByRole('alert').filter({hasText: '합성 저장 오류입니다.'}).waitFor();
  assert.equal(await first.page.locator('#verification-question').inputValue(), original.question);
  assert.equal(await first.page.locator('.answer-block > p').first().textContent(), original.answer);
  await assertHumanDraft(first.page, comment);
  await warning.getByRole('button', {name: 'DB 저장만 다시 시도', exact: true}).click();
  await first.page.getByText('DB 저장 완료 · 답변과 판정은 그대로 보존되었습니다.', {exact: true}).waitFor();
  assert.equal(await warning.count(), 0);
  assert.equal(await first.page.locator('#verification-question').inputValue(), original.question);
  assert.equal(await first.page.locator('.answer-block > p').first().textContent(), original.answer);
  await assertHumanDraft(first.page, comment);
  assert.equal(posts(first.calls, '/api/verify').length, 1);
  assert.equal(posts(first.calls, '/api/persistence').length, 2);
  assert.equal(posts(first.calls, '/api/reviews').length, 0);
  await first.page.screenshot({path: path.join(output, 'storage-recovered.png'), fullPage: true});
  passed.push('failure-then-success-preserves-answer-question-and-human-draft-without-rerun');
  await first.context.close(); contexts.delete(first.context);

  // 3. Late success for the old result cannot mark a newer result as saved.
  const older = fixture(2), newer = fixture(3, {
    persistence: {status: 'disabled', retryable: false, message: '합성 새 결과의 SQL 저장은 비활성 상태입니다.'},
  });
  let releaseOld;
  const gate = new Promise(resolve => {releaseOld = resolve;});
  const late = await harness('stale-storage-response', [older, newer], async (route, body) => {
    assert.deepEqual(body, {runId: older.runId, answerVersion: older.answerVersion});
    await gate;
    return route.fulfill({json: saved(older.runId)});
  });
  await run(late.page, older);
  await late.page.getByRole('button', {name: 'DB 저장만 다시 시도', exact: true}).click();
  await late.page.getByRole('button', {name: '기존 답변을 DB에 저장하는 중…', exact: true}).waitFor();
  await run(late.page, newer);
  const oldResponse = late.page.waitForResponse(response => new URL(response.url()).pathname === '/api/persistence');
  releaseOld();
  await oldResponse;
  await late.page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  await late.page.getByRole('heading', {name: 'DB 미저장 · 같은 질문을 다시 실행하지 마세요'}).waitFor();
  await late.page.getByText(newer.persistence.message, {exact: true}).waitFor();
  assert.equal(await late.page.getByText('DB 저장 완료 · 답변과 판정은 그대로 보존되었습니다.', {exact: true}).count(), 0);
  assert.equal(await late.page.locator('#verification-question').inputValue(), newer.question);
  assert.equal(await late.page.locator('.answer-block > p').first().textContent(), newer.answer);
  const lateBackup = await backup(late.page, 'synthetic-newer-result-after-late-save.json');
  assert.deepEqual(lateBackup.result, newer);
  assert.equal(posts(late.calls, '/api/verify').length, 2);
  assert.equal(posts(late.calls, '/api/persistence').length, 1);
  await late.page.screenshot({path: path.join(output, 'stale-save-ignored.png'), fullPage: true});
  passed.push('late-storage-success-does-not-modify-new-result');
  await late.context.close(); contexts.delete(late.context);

  // 4. Legacy unpersisted responses show a warning but do not assume retry support.
  const legacy = fixture(4); delete legacy.persistence;
  const old = await harness('legacy-without-persistence-metadata', [legacy]);
  await run(old.page, legacy);
  await old.page.getByRole('heading', {name: 'DB 미저장 · 같은 질문을 다시 실행하지 마세요'}).waitFor();
  assert.equal(await old.page.getByRole('button', {name: 'DB 저장만 다시 시도', exact: true}).count(), 0);
  assert.equal(await old.page.getByRole('button', {name: '결과 JSON 백업', exact: true}).count(), 1);
  assert.equal(posts(old.calls, '/api/verify').length, 1);
  assert.equal(posts(old.calls, '/api/persistence').length, 0);
  passed.push('legacy-response-does-not-offer-unsupported-storage-retry');
  await old.context.close(); contexts.delete(old.context);

  assert.deepEqual(errors, []); assert.deepEqual(forbidden, []);
  assert.equal(posts(calls, '/api/verify').length, 4);
  assert.equal(posts(calls, '/api/persistence').length, 3);
  const report = {passed: true, synthetic: true, scenarios: passed, paidApiCalls: 0, realDatabaseWrites: 0,
    mockedVerificationRequests: posts(calls, '/api/verify').length,
    mockedPersistenceRequests: posts(calls, '/api/persistence').length,
    humanReviewRequests: posts(calls, '/api/reviews').length, browserErrors: errors, forbiddenRequests: forbidden, requests: calls};
  await fs.writeFile(path.join(output, 'result.json'), JSON.stringify(report, null, 2));
  console.log('v31 persistence UI: 4 scenarios passed; API/DB requests fully mocked; paid calls: 0.');
} catch (error) {
  await fs.writeFile(path.join(output, 'result.json'), JSON.stringify({passed: false, synthetic: true,
    scenariosCompleted: passed, paidApiCalls: 0, realDatabaseWrites: 0, error: String(error),
    browserErrors: errors, forbiddenRequests: forbidden, requests: calls}, null, 2));
  throw error;
} finally {
  for (const context of contexts) await context.close();
  if (browser) await browser.close();
  await server.close();
}
