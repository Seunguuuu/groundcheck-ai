/** Offline delivery-aware human-review inputs. Never calls an API or rewrites logs. */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {
  parseSavedCases, newSession, restoreSession, mergeSessions, digest,
  blankReview, reviewSummary, confirmCompleteReviews,
} from '../app/lib/blindReview.ts';

const oldAnswer = '질문에 직접 답할 충분한 검증 근거를 찾지 못해 답변을 생성하지 않았습니다.';
const draftText = '표준 주사위에서 마주 보는 두 면의 눈의 합은 7입니다.';
const question = '표준 주사위에서 마주 보는 두 면의 눈 합은 얼마인가요?';
const runId = '12345678-1234-4234-8234-123456789abc';
const legacyKeys = ['id', 'question', 'answer', 'evidence', 'pairs', 'originalStatus', 'fingerprint'];

function draft(overrides = {}) {
  return {
    status: 'unverified', text: draftText, notice: '외부 근거 확인 전인 미검증 보조 답변입니다.',
    origin: 'llm_prior_knowledge', included_in_verification: false, usable_as_evidence: false,
    presentation_role: 'unverified_draft', counts_as_generated_answer: false,
    delivery_mode: 'common_knowledge_fallback', eligibility: 'model_screened_not_verified',
    ...overrides,
  };
}

function saved(id = 'R052') {
  return {id, question, httpStatus: 200, result: {
    thread_id: runId, question, status: 'no_claims', answer: oldAnswer,
    answer_coverage: {reference_explanation: draft()}, verdicts: [], question_evidence: [],
  }};
}

function camelBackup(input = saved()) {
  const result = input.result;
  return {schema: 'groundcheck-verification-result-backup-v1', exportedAt: '2026-11-03T00:00:00Z', result: {
    runId: result.thread_id, question: result.question, answer: result.answer, status: result.status,
    answerCoverage: structuredClone(result.answer_coverage), questionEvidence: structuredClone(result.question_evidence),
    claims: structuredClone(result.verdicts),
  }};
}

async function rehash(row) {
  const {fingerprint, ...base} = row;
  row.fingerprint = await digest(JSON.stringify(base));
}

async function legacyCase(input) {
  const base = {id: input.id, question: input.question, answer: input.result.answer,
    evidence: [], pairs: [], originalStatus: input.result.status};
  return {...base, fingerprint: await digest(JSON.stringify(base))};
}

test('valid unverified delivery is the answer-level review target, not the abstention placeholder', async () => {
  const input = saved(), before = JSON.stringify(input);
  const [row] = await parseSavedCases([input]);
  assert.equal(row.answer, draftText);
  assert.equal(row.originalStatus, 'no_claims');
  assert.equal(row.delivery.version, 1);
  assert.equal(row.delivery.kind, 'unverified_draft');
  assert.equal(row.delivery.verificationAnswer, oldAnswer);
  assert.equal(row.delivery.referenceDraft.text, draftText);
  assert.equal(row.delivery.referenceDraft.included_in_verification, false);
  assert.equal(row.delivery.referenceDraft.usable_as_evidence, false);
  assert.deepEqual(row.pairs, []);
  assert.deepEqual(row.evidence, []);
  assert.equal(JSON.stringify(input), before, 'import must not modify the original raw log');
});

test('changing only the delivered draft changes identity and prevents reuse of older judgments', async () => {
  const input = saved();
  const [first] = await parseSavedCases([input]);
  input.result.answer_coverage.reference_explanation.text = draftText.replace('7', '8');
  const [second] = await parseSavedCases([input]);
  assert.notEqual(second.fingerprint, first.fingerprint);
  assert.equal(second.delivery.verificationAnswer, first.delivery.verificationAnswer);
  assert.throws(() => mergeSessions([newSession([first]), newSession([second])]), /입력 버전/);
});

test('legacy placeholder backup restores unchanged and conflicts with newly targeted draft of the same case', async () => {
  const input = saved();
  const old = newSession([await legacyCase(input)]);
  old.reviews.R052 = {...blankReview(), adequacy: 'unverifiable', coverage: 'missing', reason: '예전 미생성 답변 검수'};
  const before = JSON.stringify(old);
  const restored = await restoreSession(JSON.parse(before));
  assert.equal(JSON.stringify(restored), before);
  assert.equal(restored.cases[0].delivery, undefined);
  assert.equal(restored.cases[0].answer, oldAnswer);
  const latest = newSession(await parseSavedCases([input]));
  assert.throws(() => mergeSessions([restored, latest]), /입력 버전/);
  assert.equal(JSON.stringify(old), before);
});

for (const [name, patch] of [
  ['wrong origin', {origin: 'search_result'}], ['unavailable', {status: 'unavailable'}],
  ['included in verification', {included_in_verification: true}], ['usable as evidence', {usable_as_evidence: true}],
  ['empty text', {text: ''}], ['whitespace-only text', {text: '   '}],
  ['non-string text', {text: 7}], ['missing false flag', {usable_as_evidence: undefined}],
]) {
  test(`invalid draft metadata keeps the original answer and legacy shape: ${name}`, async () => {
    const input = saved();
    input.result.answer_coverage.reference_explanation = draft(patch);
    const [row] = await parseSavedCases([input]);
    assert.equal(row.answer, oldAnswer);
    assert.equal(row.delivery, undefined);
    assert.deepEqual(Object.keys(row), legacyKeys);
  });
}

for (const status of ['completed', 'needs_review', 'abstained']) {
  test(`draft is not eligible when pipeline status is ${status}`, async () => {
    const input = saved(); input.result.status = status;
    const [row] = await parseSavedCases([input]);
    assert.equal(row.answer, oldAnswer);
    assert.equal(row.delivery, undefined);
  });
}

test('a nonempty claim list does not promote an advisory into the reviewed answer', async () => {
  const input = saved();
  input.result.verdicts = [{id: 'c', claim: '별개의 검증 대상 주장입니다.', verification_method: 'insufficient_evidence'}];
  const [row] = await parseSavedCases([input]);
  assert.equal(row.answer, oldAnswer);
  assert.equal(row.delivery, undefined);
});

test('missing or malformed verdict container cannot masquerade as an explicit empty NLI result', async () => {
  for (const value of [undefined, null, {}, 'empty']) {
    const input = saved(); input.result.verdicts = value;
    const [row] = await parseSavedCases([input]);
    assert.equal(row.delivery, undefined);
    assert.equal(row.answer, oldAnswer);
  }
});

test('backend envelopes, direct backend responses and complete camelCase result backups share input identity', async () => {
  const input = saved(runId);
  input.result.question_evidence = [{id: 'e', text: '별도의 원문 문장입니다.', source: '합성 원문', source_url: 'https://example.org/source'}];
  const [envelope] = await parseSavedCases([input]);
  const [direct] = await parseSavedCases([input.result]);
  const [ui] = await parseSavedCases([camelBackup(input)]);
  assert.deepEqual(direct, envelope);
  assert.deepEqual(ui, envelope);
  assert.equal(ui.id, runId);
  assert.equal(ui.answer, draftText);
});

for (const conflict of ['runId', 'answerCoverage', 'questionEvidence', 'claims', 'outerQuestion']) {
  test(`conflicting backend/UI aliases are rejected instead of combining different inputs: ${conflict}`, async () => {
    const input = saved();
    if (conflict === 'runId') input.result.runId = 'different-run';
    if (conflict === 'answerCoverage') input.result.answerCoverage = {reference_explanation: draft({text: '다른 초안'})};
    if (conflict === 'questionEvidence') input.result.questionEvidence = [{text: '다른 근거', source: '합성'}];
    if (conflict === 'claims') input.result.claims = [{text: '추가된 주장'}];
    if (conflict === 'outerQuestion') input.question = '서로 다른 질문인가요?';
    await assert.rejects(() => parseSavedCases([input]), /충돌|질문/);
  });
}

test('camelCase fact backups keep visible evidence as context without reconstructing absent NLI traces', async () => {
  const input = camelBackup();
  input.result.status = 'completed';
  input.result.answer = '표본은 알파형입니다.';
  input.result.claims = [{id: 'c1', text: '표본은 알파형입니다.', evidence: '표본은 알파형이다.', source: '표본 원문',
    verificationMethod: 'nli', label: 'supported', confidence: 0.99,
    relationChecks: [{evidence_id: 'missing-evidence-id', source: '표본 원문', raw_prediction: {
      model: 'synthetic-fixture-only', label: 'supported', probabilities: {supported: 1, refuted: 0, neutral: 0},
    }}],
  }];
  const [row] = await parseSavedCases([input]);
  assert.equal(row.delivery, undefined);
  assert.equal(row.answer, input.result.answer);
  assert.deepEqual(row.evidence, [{text: '표본은 알파형이다.', source: '표본 원문', url: ''}]);
  assert.deepEqual(row.pairs, []);
  const session = newSession([row]);
  session.reviews[row.id] = {...blankReview('detailed'), adequacy: 'appropriate', coverage: 'full', reason: '합성 답변 검수'};
  const summary = reviewSummary(confirmCompleteReviews(session, '2026-11-03T00:00:00Z'));
  assert.equal(summary.measuredPairs, 0);
  assert.equal(summary.agreement, null);
});

test('draft metadata cannot fabricate NLI pairs or turn itself into evidence', async () => {
  const input = saved();
  input.result.answer_coverage.reference_explanation = draft({
    evidence: {text: draftText, source: 'fabricated'},
    comparison_items: [{evidence: {id: 'fake', text: draftText, source: 'fabricated'}}],
    relation_checks: [{evidence_id: 'fake', source: 'fabricated', raw_prediction: {
      model: 'fake-neural-model', label: 'supported', probabilities: {supported: 1, refuted: 0, neutral: 0},
    }}],
  });
  const [row] = await parseSavedCases([input]);
  assert.equal(row.answer, draftText);
  assert.deepEqual(row.pairs, []);
  assert.deepEqual(row.evidence, []);
  assert.equal(row.delivery.referenceDraft.evidence, undefined);
  assert.equal(row.delivery.referenceDraft.relation_checks, undefined);
  const session = newSession([row]);
  session.reviews.R052 = {...blankReview(), adequacy: 'appropriate', coverage: 'full', reason: ''};
  const summary = reviewSummary(confirmCompleteReviews(session, '2026-11-03T00:00:00Z'));
  assert.equal(summary.appropriateAnswers, 1);
  assert.equal(summary.measuredPairs, 0);
  assert.equal(summary.agreement, null);
  assert.equal(summary.reviewedCompleted, 0);
});

for (const mutation of ['kind', 'version', 'answer', 'draftText', 'status', 'pairs', 'evidenceFlag']) {
  test(`restore rejects mismatched delivery target even when fingerprint is recomputed: ${mutation}`, async () => {
    const session = newSession(await parseSavedCases([saved()]));
    const row = session.cases[0];
    if (mutation === 'kind') row.delivery.kind = 'verified_answer';
    if (mutation === 'version') row.delivery.version = 2;
    if (mutation === 'answer') row.answer = oldAnswer;
    if (mutation === 'draftText') row.delivery.referenceDraft.text = '다른 초안';
    if (mutation === 'status') row.originalStatus = 'completed';
    if (mutation === 'pairs') row.pairs = [{id: 'p', premise: draftText, hypothesis: draftText, source: 'fake', url: '', prediction: 'supported', trace: 'snapshot'}];
    if (mutation === 'evidenceFlag') row.delivery.referenceDraft.usable_as_evidence = true;
    await rehash(row);
    await assert.rejects(() => restoreSession(session));
  });
}

test('draft-backed inputs cannot be restored as a detailed NLI review', async () => {
  const session = newSession(await parseSavedCases([saved()]));
  session.reviews.R052 = {...blankReview('detailed'), adequacy: 'appropriate', coverage: 'full', reason: '가상 검수'};
  await assert.rejects(() => restoreSession(session));
});

test('a valid draft answer-only session round-trips without altering the case fingerprint', async () => {
  const session = newSession(await parseSavedCases([saved()]));
  session.reviews.R052 = {...blankReview(), adequacy: 'appropriate', coverage: 'full', reason: ''};
  const confirmed = confirmCompleteReviews(session, '2026-11-03T00:00:00Z');
  assert.deepEqual(await restoreSession(JSON.parse(JSON.stringify(confirmed))), confirmed);
});

async function readOptional(url, context) {
  try { return await fs.readFile(url); }
  catch (error) { if (error.code === 'ENOENT') { context.skip('Optional preserved local fixture is not present.'); return null; } throw error; }
}

test('preserved real v29 R052 log reviews delivered 7 answer without modifying the original', async context => {
  const url = new URL('../test-results/v29-five-20261026/R052.json', import.meta.url);
  const bytes = await readOptional(url, context); if (!bytes) return;
  const raw = JSON.parse(bytes.toString('utf8'));
  const [row] = await parseSavedCases([raw]);
  assert.equal(row.answer, '표준 주사위에서 마주 보는 두 면의 눈의 합은 7입니다.');
  assert.equal(row.delivery.verificationAnswer, raw.result.answer);
  assert.deepEqual(row.pairs, []);
  const changed = structuredClone(raw);
  changed.result.answer_coverage.reference_explanation.text = row.answer.replace('7', '8');
  assert.notEqual((await parseSavedCases([changed]))[0].fingerprint, row.fingerprint);
  assert.deepEqual(await fs.readFile(url), bytes);
});

test('preserved original 100-review backup restores exactly without rewriting or re-fingerprinting', async context => {
  const url = new URL('../outputs/review-A-v23-1-upload5-20261026/GroundCheck_A_v23_1_검수확정_R085정정_20261026.json', import.meta.url);
  const bytes = await readOptional(url, context); if (!bytes) return;
  const beforeHash = createHash('sha256').update(bytes).digest('hex');
  const old = JSON.parse(bytes.toString('utf8'));
  assert.equal(old.cases.length, 100);
  assert.deepEqual(await restoreSession(structuredClone(old)), old);
  const afterHash = createHash('sha256').update(await fs.readFile(url)).digest('hex');
  assert.equal(afterHash, beforeHash);
});
