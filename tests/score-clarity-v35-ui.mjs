// Isolated actual VerifierApp. Synthetic saved jobs only; every API/external call intercepted.
import fs from 'node:fs/promises';
import path from 'node:path';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {createServer} from 'vite';
import react from '@vitejs/plugin-react';

const {chromium} = await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE
  || 'C:/Users/doris/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright/index.mjs').href);
const base = 'http://127.0.0.1:3015', output = path.resolve('test-results/v35-score-clarity-ui');
const key = 'groundcheck-active-verification-job-v1', version = 'synthetic-v35-no-paid-calls';
const stamp = '2026-11-04T00:00:00Z', contexts = new Set(), errors = [], forbidden = [], calls = [], passed = [];
const server = await createServer({configFile: false, root: path.resolve('tests/claim-coverage-ui'),
  plugins: [react()], server: {host: '127.0.0.1', port: 3015, strictPort: true, fs: {allow: [process.cwd()]}}});
let browser;
function fixture(number, overrides = {}) {
  const id = `00000000-0000-4000-8000-${String(number).padStart(12, '0')}`, question = `합성 표시 질문 ${number}입니다.`;
  return {runId: id, question, answerVersion: 'a'.repeat(64), answer: '합성 답변입니다.',
    status: 'needs_review', completionKind: 'pending_review', iteration: 0, elapsedMs: 250, engine: 'Synthetic UI',
    answerCoverage: {status: 'answered', claim_coverage: {complete: true, uncovered_spans: [], issues: []}, pipeline_version: version},
    questionEvidence: [{text: '합성 근거', source: 'A'}, {text: '합성 근거', source: 'B'}], revisionHistory: [],
    persisted: true, sourceChecks: [], claims: [{id: `10000000-0000-4000-8000-${String(number).padStart(12, '0')}`,
      text: '합성 답변입니다.', label: 'supported', confidence: .99, evidence: '합성 근거', source: 'Fixture',
      explanation: '합성 자동 판정', verificationMethod: 'nli', humanReviewed: false, relationChecks: [],
      automaticVerdict: {label: 'supported', confidence: .99, explanation: '합성 자동 판정', verificationMethod: 'nli'}, humanDecision: null}], ...overrides};
}
async function harness(name, response, viewport = {width: 1440, height: 1100}) {
  const context = await browser.newContext({viewport}); contexts.add(context);
  await context.addInitScript(({key, response, stamp}) => localStorage.setItem(key, JSON.stringify({schema: key,
    jobId: response.runId, question: response.question, documentName: '', submittedAt: Date.parse(stamp)})), {key, response, stamp});
  await context.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url());
    if (url.origin !== base) {forbidden.push({name, url: request.url()}); return route.abort();}
    if (!url.pathname.startsWith('/api/') && url.pathname !== '/health') return route.continue();
    const call = {name, method: request.method(), path: url.pathname}; calls.push(call);
    if (['/api/review-context', '/api/health', '/health'].includes(url.pathname)) return route.fulfill({json: {pipeline_version: version}});
    if (request.method() === 'GET' && url.pathname === `/api/verification-jobs/${response.runId}`)
      return route.fulfill({json: {jobId: response.runId, status: 'succeeded', pipelineVersion: version,
        createdAt: stamp, updatedAt: stamp, result: response}});
    forbidden.push(call); return route.abort();
  });
  const page = await context.newPage(); page.on('pageerror', error => errors.push({name, message: error.message}));
  await page.goto(base, {waitUntil: 'networkidle'});
  await page.getByRole('region', {name: '자동 판정과 근거 확보 요약'}).waitFor();
  const drawer = page.getByRole('complementary', {name: '사람 검토 패널'});
  if (await drawer.isVisible()) await drawer.getByRole('button', {name: '닫기', exact: true}).click();
  return {page, context, overview: page.getByRole('region', {name: '자동 판정과 근거 확보 요약'})};
}
try {
  await fs.mkdir(output, {recursive: true}); await server.listen(); browser = await chromium.launch({channel: 'msedge', headless: true});
  const first = await harness('high-score-not-completion', fixture(1));
  await first.overview.getByRole('heading', {name: '사람의 확인이 필요해요'}).waitFor();
  assert.equal(await first.page.locator('.overall-ring').isVisible(), false);
  assert.equal(await first.page.locator('.overall-ring strong').textContent(), '99');
  assert.equal(await first.overview.locator('.score.supported p').textContent(), '1지지');
  assert.match(await first.overview.locator('.evidence-record-status').textContent(), /질문 근거 기록 1개/);
  await first.page.screenshot({path: path.join(output, 'counts-primary-score-collapsed.png'), fullPage: true});
  await first.overview.locator('.legacy-score-details summary').click();
  assert.equal(await first.page.locator('.overall-ring').isVisible(), true);
  assert.match(await first.overview.locator('.legacy-score-content').textContent(), /미보정 가중합/);
  passed.push('high score is secondary uncalibrated points and cannot declare completion; duplicate evidence not independent');
  await first.context.close(); contexts.delete(first.context);

  const humanResponse = fixture(2); humanResponse.status = 'completed'; humanResponse.completionKind = 'human_reviewed';
  humanResponse.claims[0].humanReviewed = true; humanResponse.claims[0].humanDecision = {label: 'supported', comment: '합성 의견'};
  humanResponse.claims[0].automaticVerdict.label = 'refuted';
  const human = await harness('human-keeps-original-policy-label', humanResponse);
  await human.overview.getByRole('heading', {name: '근거와 충돌하는 자동 판정이 있어요'}).waitFor();
  assert.equal(await human.overview.locator('.score.refuted p').textContent(), '1모순');
  assert.match(await human.page.locator('.claim-card').textContent(), /사람 판정 · 저장됨: 지지/);
  passed.push('human supported does not overwrite original refuted model count');
  await human.context.close(); contexts.delete(human.context);

  const none = await harness('unverified-draft', fixture(3, {status: 'no_claims', claims: [], completionKind: 'unverified_draft'}));
  await none.overview.getByRole('heading', {name: '자동 판정할 주장 기록이 없어요'}).waitFor();
  assert.equal(await none.page.locator('.overall-ring strong').textContent(), '—');
  passed.push('no-claim unverified draft is not a zero score or completion'); await none.context.close(); contexts.delete(none.context);

  const missingResponse = fixture(4); missingResponse.claims[0].automaticVerdict = null;
  missingResponse.claims[0].humanReviewed = true; missingResponse.claims[0].humanDecision = {label: 'supported', comment: ''};
  const missing = await harness('missing-original', missingResponse);
  await missing.overview.getByRole('heading', {name: '원래 자동 판정 기록을 확인할 수 없어요'}).waitFor();
  assert.equal(await missing.overview.locator('.score.supported p').textContent(), '0지지');
  assert.match(await missing.overview.textContent(), /원래 판정 미기록 1건/);
  passed.push('missing originals remain unknown, not fabricated from human opinion'); await missing.context.close(); contexts.delete(missing.context);

  const policyResponse = fixture(5); policyResponse.claims[0].automaticVerdict.label = 'neutral';
  policyResponse.claims[0].automaticVerdict.verificationMethod = 'insufficient_evidence';
  const policy = await harness('policy-not-raw-nli', policyResponse);
  await policy.overview.getByRole('heading', {name: '근거 부족·불확실 판정을 확인해 주세요'}).waitFor();
  assert.match(await policy.overview.textContent(), /정책 보류 1건 · 원시 NLI 예측과 구분/);
  passed.push('policy holds are explicitly separate from raw NLI predictions'); await policy.context.close(); contexts.delete(policy.context);

  const complete = await harness('explicit-automatic-mobile', fixture(6, {status: 'completed', completionKind: 'automatic_verified'}), {width: 390, height: 844});
  await complete.overview.getByRole('heading', {name: '자동 검증 완료 상태입니다'}).waitFor();
  assert.equal(await complete.page.locator('.overall-ring').isVisible(), false);
  assert.equal(await complete.page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth), false);
  await complete.page.screenshot({path: path.join(output, 'mobile-counts-primary.png'), fullPage: true});
  passed.push('explicit automatic completion retains its status and mobile dashboard does not overflow');
  await complete.context.close(); contexts.delete(complete.context);

  assert.deepEqual(errors, []); assert.deepEqual(forbidden, []); assert.equal(calls.some(call => call.method !== 'GET'), false);
  await fs.writeFile(path.join(output, 'result.json'), JSON.stringify({passed: true, synthetic: true, scenarios: passed,
    paidApiCalls: 0, realDatabaseWrites: 0, browserErrors: errors, forbiddenRequests: forbidden, requests: calls}, null, 2));
  console.log(`v35 score clarity UI: ${passed.length} scenarios passed; all APIs mocked; paid calls: 0.`);
} catch (error) {
  await fs.writeFile(path.join(output, 'result.json'), JSON.stringify({passed: false, synthetic: true, scenariosCompleted: passed,
    paidApiCalls: 0, realDatabaseWrites: 0, error: String(error), browserErrors: errors, forbiddenRequests: forbidden, requests: calls}, null, 2));
  throw error;
} finally {for (const context of contexts) await context.close(); if (browser) await browser.close(); await server.close();}
