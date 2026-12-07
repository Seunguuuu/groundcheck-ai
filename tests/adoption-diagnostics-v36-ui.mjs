// Actual VerifierApp on an isolated origin. All API traffic is synthetic and external requests are blocked.
import fs from 'node:fs/promises';
import path from 'node:path';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {createServer} from 'vite';
import react from '@vitejs/plugin-react';

const {chromium} = await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE
  || 'C:/Users/doris/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright/index.mjs').href);
const base = 'http://127.0.0.1:3016', output = path.resolve('test-results/v36-adoption-diagnostics-ui');
const key = 'groundcheck-active-verification-job-v1', version = 'synthetic-v36-no-provider-calls';
const stamp = '2026-11-04T03:00:00Z', contexts = new Set(), errors = [], forbidden = [], calls = [], passed = [];
const server = await createServer({configFile: false, root: path.resolve('tests/claim-coverage-ui'),
  cacheDir: path.join(output, '.vite'), plugins: [react()],
  server: {host: '127.0.0.1', port: 3016, strictPort: true, fs: {allow: [process.cwd()]}}});
let browser;
function research() {
  return {query: '합성 대상의 특성', attribute: 'planned_fact', status: 'no_new_evidence',
    candidates: 19, evidence: [], reason: ['추가 확인 필요'],
    semantic_relevance: {status: 'selected', selected: 5, selected_ids: [0, 1, 2, 3, 4]},
    web_corroboration: {status: 'insufficient_sources', candidate_pages: 1},
    adoption_audit: {method: 'evidence-adoption-v36', semantic_selected_count: 5, adopted_count: 0,
      web_corroboration_status: 'insufficient_sources', web_candidate_pages: 1,
      candidates: Array.from({length: 5}, (_, i) => ({candidate_index: i, url: 'https://example.invalid/one',
        title: '합성 페이지', text_preview: 'DO_NOT_DISPLAY_CANDIDATE_TEXT', reason: 'source_policy_held', source_tier: 0}))}};
}
function fixture(number) {
  const id = `00000000-0000-4000-8000-${String(number).padStart(12, '0')}`, question = `합성 진단 질문 ${number}입니다.`;
  return {runId: id, question, answerVersion: 'b'.repeat(64), answer: '직접 검증 근거 부족으로 답변을 보류했습니다.',
    status: 'no_claims', completionKind: 'no_verifiable_answer', iteration: 0, elapsedMs: 250, engine: 'Synthetic UI',
    answerCoverage: {status: 'abstained', pipeline_version: version, supplemental_research: [research()]},
    questionEvidence: [], revisionHistory: [], persisted: true, sourceChecks: [], claims: []};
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
    if (['/api/review-context', '/api/health', '/health'].includes(url.pathname))
      return route.fulfill({json: {pipeline_version: version}});
    if (request.method() === 'GET' && url.pathname === `/api/verification-jobs/${response.runId}`)
      return route.fulfill({json: {jobId: response.runId, status: 'succeeded', pipelineVersion: version,
        createdAt: stamp, updatedAt: stamp, result: response}});
    forbidden.push(call); return route.abort();
  });
  const page = await context.newPage(); page.on('pageerror', error => errors.push({name, message: error.message}));
  await page.goto(base, {waitUntil: 'networkidle'});
  await page.getByRole('region', {name: '자동 판정과 근거 확보 요약'}).waitFor();
  return {page, context};
}
async function close(context) {await context.close(); contexts.delete(context);}
try {
  await fs.mkdir(output, {recursive: true}); await server.listen(); browser = await chromium.launch({channel: 'msedge', headless: true});
  const first = await harness('selected-but-not-adopted', fixture(1));
  const diagnostic = first.page.getByRole('complementary', {name: '문장 선별과 근거 채택 진단'});
  await diagnostic.getByText('관련 문장 5개 → 최종 채택 0개', {exact: true}).waitFor();
  assert.match(await diagnostic.textContent(), /출처 정책 보류 5개/);
  assert.match(await diagnostic.textContent(), /일반 웹 후보 1페이지 · 교차 대조할 출처 부족 · 독립성 미확정/);
  assert.doesNotMatch(await first.page.textContent('body'), /DO_NOT_DISPLAY_CANDIDATE_TEXT|검색 결과 없음/);
  assert.equal(await first.page.locator('.answer-block > p[role="status"]').evaluate(element =>
    getComputedStyle(element).gridColumn === '1 / -1'), true);
  await first.page.screenshot({path: path.join(output, 'selected-five-adopted-zero.png'), fullPage: true});
  passed.push('semantic selection five and adoption zero have explicit policy and single-page reasons'); await close(first.context);

  const legacy = fixture(2); delete legacy.answerCoverage.supplemental_research[0].adoption_audit;
  delete legacy.answerCoverage.supplemental_research[0].semantic_relevance.selected_ids;
  const old = await harness('old-log-no-reconstructed-reasons', legacy);
  const oldAudit = old.page.getByRole('complementary', {name: '문장 선별과 근거 채택 진단'});
  assert.match(await oldAudit.textContent(), /채택 상세 미기록/);
  assert.doesNotMatch(await oldAudit.textContent(), /출처 정책 보류 5개|선택 ID 기록/);
  passed.push('legacy logs keep recorded counts while missing rejection reasons remain unknown'); await close(old.context);

  const rejected = fixture(3);
  rejected.answerCoverage.reference_explanation = {status: 'unavailable', text: '', notice: '표시 조건 미충족',
    origin: 'llm_prior_knowledge', included_in_verification: false, usable_as_evidence: false};
  rejected.answerCoverage.advisory_delivery_audit = {method: 'advisory-focus-v36', eligible: false,
    issues: ['질문에서 요청하지 않은 수치 순위가 있어 전체 초안을 보류했습니다.'], truth_judgment: false,
    nli_verified: false, factual_span_count: 1, policy: 'whole_response_reject_no_rewrite', note: 'Display-only gate'};
  const draft = await harness('rejected-draft-is-not-a-truth-verdict', rejected);
  const rejection = draft.page.getByRole('complementary', {name: '보조 답변 표시 보류'});
  await rejection.getByRole('heading', {name: '보조 답변 표시를 보류했어요'}).waitFor();
  assert.match(await rejection.textContent(), /거짓 판정이나 NLI 검증 완료가 아니며/);
  assert.equal(await draft.page.getByRole('complementary', {name: '미검증 답변 초안', exact: true}).count(), 0);
  assert.match(await draft.page.getByRole('region', {name: '자동 판정과 근거 확보 요약'}).textContent(), /자동 판정할 주장 기록이 없어요/);
  passed.push('fresh rejected draft is a display hold and never automatic verification'); await close(draft.context);

  const mobile = await harness('mobile-diagnostics', fixture(4), {width: 390, height: 844});
  assert.match(await mobile.page.getByRole('complementary', {name: '문장 선별과 근거 채택 진단'}).textContent(), /관련 문장 5개 → 최종 채택 0개/);
  assert.equal(await mobile.page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth), false);
  await mobile.page.screenshot({path: path.join(output, 'mobile-adoption-diagnostics.png'), fullPage: true});
  passed.push('mobile diagnostics remain within the viewport'); await close(mobile.context);

  assert.deepEqual(errors, []); assert.deepEqual(forbidden, []); assert.equal(calls.some(call => call.method !== 'GET'), false);
  await fs.writeFile(path.join(output, 'result.json'), JSON.stringify({passed: true, synthetic: true, scenarios: passed,
    paidApiCalls: 0, realDatabaseWrites: 0, browserErrors: errors, forbiddenRequests: forbidden, requests: calls}, null, 2));
  console.log(`v36 adoption diagnostics UI: ${passed.length} scenarios passed; all APIs mocked; paid calls: 0.`);
} catch (error) {
  await fs.writeFile(path.join(output, 'result.json'), JSON.stringify({passed: false, synthetic: true, scenariosCompleted: passed,
    paidApiCalls: 0, realDatabaseWrites: 0, error: String(error), browserErrors: errors, forbiddenRequests: forbidden, requests: calls}, null, 2));
  throw error;
} finally {for (const context of contexts) await context.close(); if (browser) await browser.close(); await server.close();}
