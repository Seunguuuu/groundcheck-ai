// Synthetic browser regression: all API routes are intercepted. No paid calls.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {createServer} from 'vite';
import react from '@vitejs/plugin-react';
const {chromium} = await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE).href);
// Render the actual app components in an isolated browser origin. This test
// does not depend on Cloudflare/SSR startup or the user's live review storage.
const base = 'http://127.0.0.1:3010';
const server = await createServer({configFile: false, root: path.resolve('tests/claim-coverage-ui'),
  plugins: [react()], server: {host: '127.0.0.1', port: 3010, strictPort: true, fs: {allow: [process.cwd()]}}});
const first = '프랑스의 수도는 파리이다.';
const missing = '달의 주성분은 치즈이다.';
const fixture = {
  runId: 'synthetic-v30-coverage', question: '프랑스의 수도는 어디인가요?',
  answer: `${first} ${missing}`, initialAnswer: '', revisionHistory: [],
  stopReason: '합성 회귀 테스트 · 미검증 구간 확인 필요',
  questionEvidence: [{text: first, source: 'Synthetic fixture, not live evidence'}],
  answerCoverage: {status: 'answered', issues: [],
    pipeline_version: 'question-first-v30-whole-answer-coverage-20261031',
    claim_coverage: {complete: false,
      uncovered_spans: [{start: first.length + 1, end: first.length + 1 + missing.length, text: missing}], issues: []}},
  iteration: 0, elapsedMs: 100, engine: 'offline fixture', status: 'needs_review',
  completionKind: 'pending_review', persisted: false, sourceChecks: [],
  claims: [{id: 'synthetic-claim', text: first, label: 'supported', confidence: .99,
    evidence: first, source: 'Synthetic fixture', explanation: 'Synthetic result only',
    retrievalScore: 1, verificationMethod: 'nli', humanReviewed: false, relationChecks: []}],
};
const browser = await chromium.launch({channel: 'msedge', headless: true});
const page = await browser.newPage({viewport: {width: 1440, height: 1100}});
const errors = [];
let response = fixture, mocked = 0;
page.on('pageerror', e => errors.push(e.message));
await page.route('**/api/**', async route => {
  const request = route.request(), path = new URL(request.url()).pathname;
  if (request.method() === 'POST' && path === '/api/verify') {
    mocked++;
    return route.fulfill({json: response});
  }
  if (request.method() === 'GET' && path === '/api/review-context')
    return route.fulfill({json: {pipeline_version: fixture.answerCoverage.pipeline_version}});
  errors.push(`Unexpected API: ${request.method()} ${path}`);
  return route.abort();
});
async function run() {
  await page.goto(base, {waitUntil: 'networkidle'});
  await page.locator('#verification-question').fill(fixture.question);
  await page.getByRole('button', {name: /검증 시작/}).click();
  await page.getByRole('heading', {name: 'NLI 검증 대시보드'}).waitFor();
  await page.getByRole('complementary', {name: '사람 검토 패널'}).getByRole('button', {name: '닫기', exact: true}).click();
}
try {
  await server.listen();
  await run();
  await page.getByRole('heading', {name: '답변 일부가 검증되지 않았어요'}).waitFor();
  const notice = page.getByRole('region', {name: '답변 주장 분해 누락 구간'});
  await notice.getByText(missing, {exact: true}).waitFor();
  assert.equal(await page.getByRole('heading', {name: '근거 일치 수준이 높아요'}).count(), 0);
  assert.equal(await page.getByText('자동 검증 완료', {exact: true}).count(), 0);
  const output = 'test-results/v30-claim-coverage-ui';
  await fs.mkdir(output, {recursive: true});
  await page.screenshot({path: output + '/coverage-warning.png', fullPage: true});

  // Legacy metadata absence is not retroactively interpreted as incomplete.
  response = structuredClone(fixture);
  delete response.answerCoverage.claim_coverage;
  await run();
  await page.getByRole('heading', {name: '근거 일치 수준이 높아요'}).waitFor();
  assert.equal(await page.getByRole('region', {name: '답변 주장 분해 누락 구간'}).count(), 0);

  // Imported malformed spans must neither execute HTML nor crash the UI.
  response = structuredClone(fixture);
  response.answerCoverage.claim_coverage.uncovered_spans = [null, 42, 'bad',
    {start: 0, end: 4, text: '<script>window.__unsafe = true</script>'}];
  await run();
  await page.getByText('<script>window.__unsafe = true</script>', {exact: true}).waitFor();
  assert.equal(await page.evaluate(() => window.__unsafe), undefined);
  assert.deepEqual(errors, []);
  assert.equal(mocked, 3);
  await fs.writeFile(output + '/result.json', JSON.stringify({passed: true, synthetic: true,
    mockedVerifications: mocked, paidApiCalls: 0, legacyRecordsChanged: false}, null, 2));
  console.log('v30 coverage UI: 3 scenarios passed; paid API calls: 0.');
} finally {
  await browser.close();
  await server.close();
}
