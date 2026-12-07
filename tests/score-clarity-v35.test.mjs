import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import {getAutomaticSummary, getVerificationOverview} from '../app/lib/verdictPresentation.ts';

function claim(label = 'supported', confidence = .99, method = 'nli') {
  return {label, confidence, humanReviewed: false, humanDecision: null,
    automaticVerdict: {label, confidence, explanation: '합성 자동 판정', verificationMethod: method}};
}
function result(overrides = {}) {
  return {claims: [claim()], status: 'needs_review', completionKind: 'pending_review',
    questionEvidence: [{text: '합성 근거 문단', source: 'Fixture'}],
    answerCoverage: {status: 'answered', claim_coverage: {complete: true}}, ...overrides};
}

test('NLI execution failures do not appear as neutral or low-confidence model verdicts', () => {
  const failed = {...claim('neutral', 0, 'insufficient_evidence'),
    relationChecks: [{raw_prediction: {processing_failed: true}}]};
  const overview = getVerificationOverview(result({claims:[failed,claim('neutral', .85)]}));
  assert.equal(overview.counts.neutral, 1);
  assert.equal(overview.nliErrorCount, 1);
  assert.equal(overview.knownCount, 1);
});

test('high weighted score and evidence count never imply automatic completion', () => {
  const value = result();
  assert.equal(getAutomaticSummary(value.claims, [], 1).score, 99);
  const overview = getVerificationOverview(value);
  assert.equal(overview.kind, 'review');
  assert.equal(overview.headline, '사람의 확인이 필요해요');
  assert.equal('score' in overview, false);
});

test('explicit completion is required even when every policy-applied label is supported', () => {
  assert.equal(getVerificationOverview(result({status: 'completed', completionKind: undefined})).kind, 'review');
  assert.equal(getVerificationOverview(result({status: 'completed', completionKind: 'automatic_verified'})).kind, 'automatic');
  assert.equal(getVerificationOverview(result({status: 'completed', completionKind: 'human_reviewed'})).kind, 'human');
  assert.equal(getVerificationOverview(result({status: 'needs_review', completionKind: 'automatic_verified'})).kind, 'review');
});

test('incomplete answer, question coverage, and web holds override completion metadata', () => {
  const completed = result({status: 'completed', completionKind: 'automatic_verified'});
  assert.equal(getVerificationOverview({...completed, answerCoverage: {claim_coverage: {complete: false}}}).kind, 'incomplete');
  assert.equal(getVerificationOverview({...completed, answerCoverage: {status: 'partial'}}).kind, 'coverage_review');
  assert.equal(getVerificationOverview({...completed, answerCoverage: {web_corroboration: {requires_human_review: true}}}).kind, 'web_review');
  assert.equal(getVerificationOverview({...completed, claims: [claim('refuted')]}).kind, 'conflict');
  assert.equal(getVerificationOverview({...completed, claims: [claim('neutral')]}).kind, 'hold');
});

test('human changes cannot replace original counts or create known originals', () => {
  const original = claim('refuted'), reviewed = {...original, label: 'supported', humanReviewed: true,
    humanDecision: {label: 'supported', comment: '독립 사람 의견'}};
  assert.deepEqual(getVerificationOverview(result({claims: [reviewed]})), getVerificationOverview(result({claims: [original]})));
  const unknown = {...reviewed}; delete unknown.automaticVerdict;
  const overview = getVerificationOverview(result({claims: [unknown]}));
  assert.equal(overview.kind, 'unknown');
  assert.equal(overview.unknownCount, 1);
  assert.equal(overview.knownCount, 0);
  assert.deepEqual(overview.counts, {supported: 0, refuted: 0, neutral: 0});
});

test('policy holds are visible separately without being presented as raw NLI counts', () => {
  const overview = getVerificationOverview(result({claims: [claim('neutral', 1, 'insufficient_evidence'),
    claim('neutral', 1, 'conflicting_evidence'), claim('supported')]}));
  assert.deepEqual(overview.counts, {supported: 1, refuted: 0, neutral: 2});
  assert.equal(overview.policyHoldCount, 2);
  assert.equal(overview.kind, 'hold');
});

test('duplicate evidence is not counted as independent sources or factual confidence', () => {
  const overview = getVerificationOverview(result({questionEvidence: [
    {text: ' 합성   근거 문단 ', source: 'A'}, {text: '합성 근거 문단', source: 'B'},
    {text: ' ', source: 'C'}, {text: '두 번째 문단', source: 'A'}]}));
  assert.equal(overview.evidenceRecordCount, 2);
  assert.equal('sourceIndependence' in overview, false);
  assert.equal(overview.kind, 'review');
});

test('no-claim/draft and missing coverage are not zero scores or verified answers', () => {
  const empty = getVerificationOverview(result({claims: [], status: 'no_claims', completionKind: 'unverified_draft'}));
  assert.equal(empty.kind, 'unverified'); assert.equal(empty.totalCount, 0); assert.equal(empty.knownCount, 0);
  assert.equal(getVerificationOverview(result({answerCoverage: undefined})).claimCoverage, 'unrecorded');
});

test('overview is a read-only derived view, not a new stored verdict or recalibration', () => {
  const value = result({claims: [claim('supported'), claim('neutral')]});
  const before = JSON.stringify(value);
  getVerificationOverview(value);
  assert.equal(JSON.stringify(value), before);
});

test('dashboard no longer uses heuristic score thresholds for a completion headline', async () => {
  const source = await fs.readFile(new URL('../app/components/VerifierApp.tsx', import.meta.url), 'utf8');
  assert.doesNotMatch(source, /overallScore\s*>=/);
  assert.match(source, /className="legacy-score-details"/);
  assert.match(source, /자동 판정\(정책 반영\)/);
  assert.match(source, /별도 검수 데이터로 보정하기 전/);
});
