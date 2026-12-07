// Actual VerifierApp, isolated origin, synthetic fixtures. All API/external traffic is intercepted.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {createServer} from 'vite';
import react from '@vitejs/plugin-react';

const modulePath = process.env.PLAYWRIGHT_MODULE
  || 'C:/Users/doris/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright/index.mjs';
const {chromium} = await import(pathToFileURL(modulePath).href);
const base = 'http://127.0.0.1:3012';
const output = path.resolve('test-results/v32-verdict-separation-ui');
const version = 'question-first-v32-verdict-provenance-synthetic';
const calls = [], forbidden = [], errors = [], passed = [], contexts = new Set();
const server = await createServer({configFile: false, root: path.resolve('tests/claim-coverage-ui'),
  plugins: [react()], server: {host: '127.0.0.1', port: 3012, strictPort: true, fs: {allow: [process.cwd()]}}});
let browser;

function fixture(number) {
  const suffix = String(number).padStart(12, '0');
  const answer = `합성 답변 ${number} — 실제 지식이나 모델 성능을 나타내지 않습니다.`;
  return {runId: `00000000-0000-4000-8000-${suffix}`, answerVersion: String(number).repeat(64),
    question: `합성 질문 ${number}을 검토해주세요.`, answer, initialAnswer: answer, revisionHistory: [],
    stopReason: '합성 UI 판정 분리 검사', questionEvidence: [{text: '합성 근거', source: 'Synthetic fixture'}],
    answerCoverage: {status: 'answered', issues: [], pipeline_version: version},
    iteration: 0, elapsedMs: 100, engine: 'Synthetic fixture — no paid calls', status: 'needs_review',
    completionKind: 'pending_review', persisted: true, sourceChecks: [],
    claims: [{id: `10000000-0000-4000-8000-${suffix}`, text: answer, label: 'refuted', confidence: .99,
      evidence: '합성 근거', source: 'Synthetic fixture', explanation: '원래 자동 판정 설명', retrievalScore: 1,
      verificationMethod: 'nli', humanReviewed: false, relationChecks: [],
      automaticVerdict: {label: 'refuted', confidence: .99, explanation: '원래 자동 판정 설명',
        probabilities: {supported: .005, refuted: .99, neutral: .005}, verificationMethod: 'nli'},
      humanDecision: null}]};
}

async function harness(name, response, custom = null) {
  const context = await browser.newContext({viewport: {width: 1440, height: 1100}});
  contexts.add(context);
  const page = await context.newPage();
  const localCalls = [];
  page.on('pageerror', error => errors.push({scenario: name, message: error.message}));
  await context.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url());
    if (url.origin !== base) {forbidden.push({scenario: name, url: request.url()}); return route.abort();}
    if (url.pathname === '/health' || url.pathname === '/api/health')
      return route.fulfill({json: {pipeline_version: version, synthetic: true}});
    if (!url.pathname.startsWith('/api/')) return route.continue();
    const call = {scenario: name, method: request.method(), path: url.pathname,
      body: request.method() === 'POST' ? request.postDataJSON() : null};
    calls.push(call); localCalls.push(call);
    if (request.method() === 'GET' && url.pathname === '/api/review-context')
      return route.fulfill({json: {pipeline_version: version}});
    if (request.method() === 'POST' && url.pathname === '/api/verify') return route.fulfill({json: response});
    if (custom && await custom(route, call, url)) return;
    forbidden.push(call); return route.abort();
  });
  await page.goto(base, {waitUntil: 'networkidle'});
  await page.locator('#verification-question').fill(response.question);
  await page.getByRole('button', {name: /검증 시작/}).click();
  await page.getByRole('complementary', {name: '사람 검토 패널'}).waitFor();
  return {page, context, calls: localCalls};
}

function drawer(page) {return page.getByRole('complementary', {name: '사람 검토 패널'});}
async function closeDrawer(page) {await drawer(page).getByRole('button', {name: '닫기', exact: true}).click();}
async function assertOriginalRefuted(page) {
  assert.equal(await page.locator('.overall-ring strong').textContent(), '10');
  assert.equal(await page.locator('.score.refuted p').textContent(), '1모순');
  assert.equal(await page.locator('.score.supported p').textContent(), '0지지');
  assert.match(await page.locator('.claim-card').first().getAttribute('class'), /refuted/);
  assert.match(await page.locator('.claim-card').first().textContent(), /자동 판정 · 모순/);
  assert.match(await page.locator('.claim-card').first().textContent(), /자동 관계 확률 99%/);
  assert.equal(await drawer(page).locator('.confidence-ring strong').textContent(), '99');
  assert.match(await drawer(page).locator('.confidence-ring').getAttribute('class'), /refuted/);
  await drawer(page).getByText('× 원래 자동 판정 · 모순', {exact: true}).waitFor();
  await drawer(page).getByText('원래 자동 판정 설명', {exact: true}).waitFor();
}

try {
  await fs.mkdir(output, {recursive: true});
  await server.listen();
  browser = await chromium.launch({channel: 'msedge', headless: true});
  const initial = fixture(1), stored = structuredClone(initial), comment = '합성 사람 검수 의견 — 모델 확률과 분리되어야 합니다.';
  stored.status = 'completed'; stored.completionKind = 'human_reviewed';
  stored.claims[0].label = 'supported'; stored.claims[0].humanReviewed = true;
  stored.claims[0].humanDecision = {label: 'supported', comment};
  const first = await harness('draft-commit-and-saved-restore', initial, async (route, call, url) => {
    if (call.method === 'POST' && call.path === '/api/reviews') {
      assert.deepEqual(call.body, {runId: initial.runId, answerVersion: initial.answerVersion,
        decisions: [{claim_id: initial.claims[0].id, label: 'supported', comment}]});
      await route.fulfill({json: stored}); return true;
    }
    if (call.method === 'GET' && call.path === '/api/history') {
      // A stale pending list/detail permits the existing resume action; the restore endpoint
      // returns the latest saved completed version, not another model run.
      const record = {id: initial.runId, question: initial.question, answer: initial.answer,
        status: 'needs_review', iteration: 0, created_at: '2026-11-02T00:00:00Z',
        claim_count: 1, source_count: 0, review_count: 0};
      if (url.searchParams.has('id')) await route.fulfill({json: {...record, source_verdicts: [],
        reviews: [{id:1,claim_id:initial.claims[0].id,human_label:'supported',comment,created_at:'2026-11-02T00:00:00Z'}],
        verdicts: [{id: initial.claims[0].id, claim: initial.answer, label: 'supported', confidence: .99,
          explanation: '원래 자동 판정 설명', evidence: {text: '합성 근거', source: 'Synthetic fixture'},
          human_reviewed: true, verification_method: 'nli',
          automatic_verdict: {label:'refuted',confidence:.99,explanation:'원래 자동 판정 설명',verification_method:'nli'},
          human_decision: {label:'supported',comment}}]}});
      else await route.fulfill({json: {items: [record], total: 1}});
      return true;
    }
    if (call.method === 'GET' && call.path === '/api/review-session') {
      assert.equal(url.searchParams.get('id'), initial.runId);
      await route.fulfill({json: stored}); return true;
    }
    return false;
  });
  await assertOriginalRefuted(first.page);
  assert.equal(await drawer(first.page).locator('button[aria-pressed="true"]').count(), 0);
  await drawer(first.page).getByRole('button', {name: /지지/}).click();
  await drawer(first.page).getByRole('textbox', {name: '판정 이유 (선택)'}).fill(comment);
  await drawer(first.page).getByText('사람 판정 · 제출 전: 지지', {exact: true}).waitFor();
  await assertOriginalRefuted(first.page);
  await closeDrawer(first.page);
  await first.page.screenshot({path: path.join(output, 'draft-human-model-separated.png'), fullPage: true, animations:'disabled'});
  await first.page.locator('.claim-card').first().click();
  passed.push('human-draft-does-not-change-original-model-card-ring-count-or-score');

  await drawer(first.page).getByRole('button', {name: /검토 제출/}).click();
  await drawer(first.page).getByText('사람 판정 · 저장됨: 지지', {exact: true}).waitFor();
  await assertOriginalRefuted(first.page);
  assert.equal(await drawer(first.page).getByRole('textbox', {name: '판정 이유 (선택)'}).inputValue(), comment);
  assert.equal(await drawer(first.page).getByText('사람 판정 · 제출 전: 지지', {exact: true}).count(), 0);
  assert.equal(await first.page.getByText('자동 검증 완료', {exact: true}).count(), 0);
  await closeDrawer(first.page);
  await first.page.getByRole('button', {name: /검증 기록/}).click();
  await first.page.locator('.record-list-item').first().click();
  await first.page.locator('.record-verdict').getByText('원래 자동 판정: 모순 · 관계 확률 99%',{exact:true}).waitFor();
  await first.page.locator('.record-verdict').getByText('사람 판정 · 저장됨: 지지',{exact:true}).waitFor();
  passed.push('history-detail-separates-original-model-from-stored-human-decision');
  await first.page.getByRole('button', {name: '이 답변 검수 이어하기', exact: true}).click();
  await drawer(first.page).getByText('사람 판정 · 저장됨: 지지', {exact: true}).waitFor();
  await assertOriginalRefuted(first.page);
  assert.equal(await drawer(first.page).getByRole('textbox', {name: '판정 이유 (선택)'}).inputValue(), comment);
  assert.equal(await drawer(first.page).locator('button[aria-pressed="true"]').count(), 0);
  await first.page.screenshot({path: path.join(output, 'saved-review-original-preserved.png'), fullPage: true, animations:'disabled'});
  assert.equal(first.calls.filter(call => call.path === '/api/verify').length, 1);
  assert.equal(first.calls.filter(call => call.path === '/api/reviews').length, 1);
  assert.equal(first.calls.filter(call => call.path === '/api/review-session').length, 1);
  passed.push('committed-and-restored-human-decision-keeps-original-99-percent-and-score-10');
  await first.context.close(); contexts.delete(first.context);

  const legacy = fixture(2); legacy.status = 'completed'; legacy.completionKind = 'human_reviewed';
  legacy.claims[0].label = 'supported'; legacy.claims[0].humanReviewed = true;
  delete legacy.claims[0].automaticVerdict; delete legacy.claims[0].humanDecision;
  const old = await harness('reviewed-legacy-missing-original', legacy);
  assert.equal(await old.page.locator('.overall-ring strong').textContent(), '—');
  assert.equal(await drawer(old.page).locator('.confidence-ring strong').textContent(), '—');
  assert.match(await old.page.locator('.claim-card').first().getAttribute('class'), /unknown/);
  assert.equal(await old.page.locator('.score.supported p').textContent(), '0지지');
  await old.page.getByText('자동 판정 분포 · 원래 판정 미기록 1건', {exact: true}).waitFor();
  await drawer(old.page).getByText('사람 판정 · 저장됨: 지지', {exact: true}).waitFor();
  assert.equal(await old.page.getByText('자동 관계 확률 99%', {exact: true}).count(), 0);
  await old.page.screenshot({path: path.join(output, 'legacy-original-unknown.png'), fullPage: true, animations:'disabled'});
  passed.push('reviewed-legacy-does-not-fabricate-original-label-or-score');
  await old.context.close(); contexts.delete(old.context);

  const ambiguous = fixture(3); ambiguous.status = 'completed'; delete ambiguous.completionKind;
  const unspecified = await harness('completed-without-completion-kind', ambiguous);
  await drawer(unspecified.page).getByText('처리 완료 · 자동 검증 여부 확인 필요', {exact: true}).waitFor();
  assert.match(await unspecified.page.locator('.answer-block').textContent(), /처리 완료 · 자동 검증 여부 확인 필요/);
  assert.equal(await unspecified.page.getByText('자동 검증 완료', {exact: true}).count(), 0);
  passed.push('unspecified-completion-kind-is-not-automatic-verification');
  await unspecified.context.close(); contexts.delete(unspecified.context);

  const verified = fixture(4); verified.status = 'completed'; verified.completionKind = 'automatic_verified';
  verified.claims[0].label = 'supported'; verified.claims[0].automaticVerdict.label = 'supported';
  verified.claims[0].automaticVerdict.probabilities = {supported: .99, refuted: .005, neutral: .005};
  const confirmed = await harness('explicit-automatic-completion-kind', verified);
  await drawer(confirmed.page).getByText('자동 검증 완료', {exact: true}).waitFor();
  assert.match(await confirmed.page.locator('.answer-block').textContent(), /자동 검증 완료/);
  passed.push('explicit-automatic-verified-kind-retains-positive-confirmation');
  await confirmed.context.close(); contexts.delete(confirmed.context);

  assert.deepEqual(errors, []); assert.deepEqual(forbidden, []);
  await fs.writeFile(path.join(output, 'result.json'), JSON.stringify({passed: true, synthetic: true,
    scenarios: passed, paidApiCalls: 0, realDatabaseWrites: 0, browserErrors: errors,
    forbiddenRequests: forbidden, requests: calls}, null, 2));
  console.log(`v32 verdict separation UI: ${passed.length} scenarios passed; all API requests mocked; paid calls: 0.`);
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
