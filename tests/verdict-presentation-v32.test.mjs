import test from 'node:test';
import assert from 'node:assert/strict';
import {getAutomaticVerdict, getHumanDecision, getAutomaticSummary} from '../app/lib/verdictPresentation.ts';

const original = {label: 'refuted', confidence: .99,
  probabilities: {supported: .005, refuted: .99, neutral: .005},
  explanation: '원래 자동 모순 판정', verificationMethod: 'nli'};
const automatic = {label: 'refuted', confidence: .99, explanation: original.explanation,
  verificationMethod: 'nli', humanReviewed: false, automaticVerdict: original, humanDecision: null};
const reviewed = {...automatic, label: 'supported', humanReviewed: true,
  humanDecision: {label: 'supported', comment: '사람이 직접 확인한 의견'}};

test('human review never replaces the original automatic verdict or score', () => {
  const before = getAutomaticSummary([automatic], [], 1);
  const after = getAutomaticSummary([reviewed], [], 1);
  assert.deepEqual(after, before);
  assert.deepEqual(after, {counts: {supported: 0, refuted: 1, neutral: 0}, unknownCount: 0, score: 10});
  assert.equal(getAutomaticVerdict(reviewed).label, 'refuted');
  assert.equal(getAutomaticVerdict(reviewed).confidence, .99);
  assert.equal(getAutomaticVerdict(reviewed).explanation, original.explanation);
});

test('saved human decisions keep their label and comment separate', () => {
  assert.deepEqual(getHumanDecision(reviewed), {label: 'supported', comment: '사람이 직접 확인한 의견'});
  assert.equal(getHumanDecision(automatic), null);
});

test('only unreviewed legacy effective values may be used as automatic values', () => {
  const legacy = {label: 'neutral', confidence: .8, explanation: '과거 자동 판정', verificationMethod: 'nli'};
  assert.deepEqual(getAutomaticVerdict(legacy), {label: 'neutral', confidence: .8,
    explanation: '과거 자동 판정', verificationMethod: 'nli'});
  assert.equal(getAutomaticVerdict({...legacy, humanReviewed: true}), null);
  assert.deepEqual(getHumanDecision({...legacy, humanReviewed: true}), {label: 'neutral', comment: ''});
});

test('explicit null, undefined, or malformed original metadata never falls back', () => {
  for (const value of [null, undefined, {}, [], {label: 'supported', confidence: 2, explanation: ''},
    {label: 'supported', confidence: NaN, explanation: ''}, {label: 'bogus', confidence: .9, explanation: ''}]) {
    assert.equal(getAutomaticVerdict({...automatic, automaticVerdict: value}), null);
  }
});

test('a human decision blocks legacy fallback even when humanReviewed is absent', () => {
  const row = {label: 'supported', confidence: .99, humanDecision: {label: 'supported', comment: '저장된 판정'}};
  assert.equal(getAutomaticVerdict(row), null);
  assert.equal(getAutomaticSummary([row], [], 1).score, null);
});

test('reviewed legacy probabilities do not reconstruct an original model label', () => {
  const row = {label: 'supported', confidence: .99, humanReviewed: true,
    probabilities: {supported: .001, refuted: .998, neutral: .001}};
  assert.equal(getAutomaticVerdict(row), null);
  assert.deepEqual(getAutomaticSummary([row]), {counts: {supported: 0, refuted: 0, neutral: 0}, unknownCount: 1, score: null});
});

test('one unknown original makes the aggregate score unavailable, not partial or zero', () => {
  const unknown = {...reviewed}; delete unknown.automaticVerdict;
  assert.deepEqual(getAutomaticSummary([automatic, unknown], [], 1),
    {counts: {supported: 0, refuted: 1, neutral: 0}, unknownCount: 1, score: null});
  assert.equal(getAutomaticSummary([]).score, null);
});

test('source weighting remains unchanged for valid automatic-only input', () => {
  const supported = {...automatic, automaticVerdict: {...original, label: 'supported', confidence: .9}};
  assert.equal(getAutomaticSummary([supported], [{label: 'neutral', confidence: .99}], 1).score, 41);
  assert.equal(getAutomaticSummary([supported], [], 0).score, 41);
});

test('invalid human metadata is not silently interpreted as a saved judgment', () => {
  assert.equal(getHumanDecision({...reviewed, humanDecision: {label: 'bogus', comment: 'x'}}), null);
  assert.equal(getHumanDecision({...reviewed, humanDecision: {label: 'supported', comment: null}}), null);
});

test('presentation helpers do not mutate source snapshots or review labels', () => {
  const row = structuredClone(reviewed), before = JSON.stringify(row);
  getAutomaticSummary([row], [], 1); getAutomaticVerdict(row); getHumanDecision(row);
  assert.equal(JSON.stringify(row), before);
});
