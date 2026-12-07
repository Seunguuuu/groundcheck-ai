import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {existsSync} from 'node:fs';
import {digest, restoreSession, reviewSummary} from '../app/lib/blindReview.ts';
import {validateOriginalBlindReview, exportUiSession, importUiSession, main} from '../scripts/final-nli-review-ui-v35.mjs';

const sha = value => crypto.createHash('sha256').update(value).digest('hex');
function canonical(value) {
  if (Array.isArray(value)) return `[${value.map(canonical).join(',')}]`;
  return value && typeof value === 'object' ? `{${Object.keys(value).sort().map(key => `${JSON.stringify(key)}:${canonical(value[key])}`).join(',')}}` : JSON.stringify(value);
}
const stable = value => sha(canonical(value));
function original(count = 3) {
  return {schema: 'final-evaluation-review-v1', manifest_sha256: 'a'.repeat(64), pipeline_version: 'question-first-v35-synthetic',
    dataset_role: 'development_regression', reviewer_alias: 'A', note: 'Synthetic relation-only test, not factual accuracy.',
    instructions: 'Only relation labels; never infer truth.', pairs: Array.from({length: count}, (_, index) => {
      const premise = `합성 근거 ${index}: 대상은 가상 분류다.`, hypothesis = `합성 주장 ${index}: 대상은 가상 분류다.`;
      const snapshot = {trace_version: 1, premise, hypothesis, premise_sha256: sha(premise), hypothesis_sha256: sha(hypothesis),
        input_sha256: sha(`[${JSON.stringify(premise)}, ${JSON.stringify(hypothesis)}]`)};
      const document = {id: `ev-${index}`, parent_evidence_id: null, source: 'Synthetic only', source_url: 'https://example.invalid/test',
        publisher: 'Test', published_at: null, text_sha256: sha(premise)};
      const identity = {case_id: `R${String(index + 1).padStart(3, '0')}`, question: `합성 질문 ${index}인가요?`, category: 'synthetic',
        pipeline_version: 'question-first-v35-synthetic', input_snapshot: snapshot, document, document_sha256: stable(document)};
      return {pair_id: 'pair-' + stable(identity), ...identity, review_status: 'pending', judgment: null, reason: ''};
    })};
}
function locked(row, label = 'supported') {
  return {mode: 'detailed', adequacy: 'unverifiable', coverage: 'missing', reason: 'Ignored answer-level selectors',
    pairs: {[row.pairs[0].id]: {label, reason: '사람이 원문과 주장의 관계를 직접 판정함'}}, lockedAt: '2026-11-04T00:00:00Z'};
}

test('export creates exactly selected pairs, genuine text, blank detailed review, no private prediction', async () => {
  const source = original(), before = JSON.stringify(source), session = await exportUiSession(source);
  await restoreSession(session);
  assert.equal(session.cases.length, 3);
  for (const [index, row] of session.cases.entries()) {
    assert.equal(row.answer, source.pairs[index].input_snapshot.hypothesis);
    assert.match(row.question, /문장 관계 검수/);
    assert.deepEqual(row.evidence, [{text: source.pairs[index].input_snapshot.premise, source: 'Synthetic only', url: 'https://example.invalid/test'}]);
    assert.equal(row.pairs.length, 1); assert.equal(row.pairs[0].prediction, null); assert.equal(row.pairs[0].trace, 'unmeasured');
    assert.equal(session.reviews[row.id].mode, 'detailed'); assert.equal(session.reviews[row.id].adequacy, '');
  }
  assert.equal(reviewSummary(session).agreement, null);
  assert.equal(JSON.stringify(source), before);
});

test('locked detailed labels only are copied; unreviewable is excluded and unlocked input stays pending', async () => {
  const source = original(), session = await exportUiSession(source);
  session.reviews[session.cases[0].id] = locked(session.cases[0], 'refuted');
  session.reviews[session.cases[1].id] = locked(session.cases[1], 'unreviewable');
  session.reviews[session.cases[2].id] = locked(session.cases[2], 'neutral'); delete session.reviews[session.cases[2].id].lockedAt;
  const before = JSON.stringify(session), output = await importUiSession(source, session);
  assert.deepEqual(output.pairs.map(row => [row.review_status, row.judgment]), [['completed', 'refuted'], ['unreviewable', null], ['pending', null]]);
  assert.equal(output.pairs[0].reason, session.reviews[session.cases[0].id].pairs[session.cases[0].pairs[0].id].reason);
  assert.equal(JSON.stringify(session), before); assert.ok(source.pairs.every(row => row.review_status === 'pending'));
  assert.equal('adequacy' in output.pairs[0], false);
});

test('missing reviews remain pending and answer-level values never infer a relation', async () => {
  const source = original(), session = await exportUiSession(source); session.reviews = {};
  const output = await importUiSession(source, session);
  assert.ok(output.pairs.every(row => row.review_status === 'pending' && row.judgment === null));
});

test('an otherwise identical pair from a different manifest cannot reuse a browser session', async () => {
  const source = original(1), session = await exportUiSession(source), other = structuredClone(source);
  other.manifest_sha256 = 'b'.repeat(64);
  await assert.rejects(() => importUiSession(other, session), /전체 문항/);
});

test('answer-only lock is rejected instead of promoting adequacy into NLI agreement', async () => {
  const source = original(1), session = await exportUiSession(source), row = session.cases[0];
  session.reviews[row.id] = {...locked(row), mode: 'answer_only', pairs: {}};
  await assert.rejects(() => importUiSession(source, session), /간단 검수/);
});

test('valid recomputed UI fingerprints cannot admit modified text, pair IDs, prediction, or extra fields', async () => {
  const source = original(1);
  for (const mutate of [row => {row.answer = 'Altered answer';}, row => {row.pairs[0].premise = 'Altered premise';},
    row => {row.pairs[0].id = 'other-pair';}, row => {row.pairs[0].prediction = 'supported';},
    row => {row.pairs[0].trace = 'snapshot';}, row => {row.question = 'Other question';}, row => {row.extra = true;}]) {
    const session = await exportUiSession(source), row = session.cases[0]; mutate(row);
    const {fingerprint, ...base} = row; row.fingerprint = await digest(JSON.stringify(base));
    await assert.rejects(() => importUiSession(source, session), /전체 문항/);
  }
});

test('missing, extra, duplicate, reordered, or foreign-version UI cases fail closed', async () => {
  const source = original();
  for (const mutate of [s => {s.cases.pop(); delete s.reviews[Object.keys(s.reviews).at(-1)];},
    s => {s.cases.reverse();}, s => {s.cases.push(s.cases[0]);},
    s => {s.cases[0].fingerprint = 'bad';}]) {
    const session = await exportUiSession(source); mutate(session);
    await assert.rejects(() => importUiSession(source, session));
  }
  const other = original(); other.pipeline_version = 'other-version';
  const session = await exportUiSession(source);
  await assert.rejects(() => importUiSession(other, session));
});

test('private predictions, corrupt snapshot/document/pair hashes, duplicate case, completed input, and zero pairs are rejected', async () => {
  for (const mutate of [r => {r.raw_prediction = {label: 'supported'};}, r => {r.pairs[0].raw_prediction = {label: 'refuted'};},
    r => {r.pairs[0].input_snapshot.premise = 'bad';}, r => {r.pairs[0].document.source = 'bad';},
    r => {r.pairs[0].pair_id = 'pair-' + 'b'.repeat(64);}, r => {r.pairs.push(structuredClone(r.pairs[0]));},
    r => {r.pairs[0].review_status = 'completed'; r.pairs[0].judgment = 'supported';}, r => {r.pairs = [];}]) {
    const source = original(1); mutate(source); assert.throws(() => validateOriginalBlindReview(source));
  }
});

test('CLI writes exclusive files and does not overwrite original protocol or browser backups', async () => {
  const directory = await fs.mkdtemp(path.join(os.tmpdir(), 'groundcheck-v35-ui-'));
  try {
    const originalFile = path.join(directory, 'blind.json'), uiFile = path.join(directory, 'ui.json'), filledFile = path.join(directory, 'filled.json');
    const source = original(1), bytes = JSON.stringify(source); await fs.writeFile(originalFile, bytes);
    await main(['export-ui', '--review', originalFile, '--output', uiFile]);
    await assert.rejects(() => main(['export-ui', '--review', originalFile, '--output', uiFile]), /EEXIST/);
    const ui = JSON.parse(await fs.readFile(uiFile, 'utf8')); ui.reviews[ui.cases[0].id] = locked(ui.cases[0], 'neutral');
    const backupFile = path.join(directory, 'backup.json'), backupBytes = JSON.stringify(ui); await fs.writeFile(backupFile, backupBytes);
    await main(['import-ui', '--review', originalFile, '--session', backupFile, '--output', filledFile]);
    assert.equal(JSON.parse(await fs.readFile(filledFile, 'utf8')).pairs[0].judgment, 'neutral');
    assert.equal(await fs.readFile(originalFile, 'utf8'), bytes); assert.equal(await fs.readFile(backupFile, 'utf8'), backupBytes);
    await assert.rejects(() => main(['export-ui', '--review', originalFile, '--output', originalFile]), /EEXIST/);
  } finally {await fs.rm(directory, {recursive: true, force: true});}
});

test('CLI argument errors fail before reading/writing and Python scorer accepts a genuine bridge round trip', async () => {
  await assert.rejects(() => main(['export-ui', '--review', 'not-read', '--output', 'not-written', '--live']), /인수/);
  await assert.rejects(() => main(['import-ui', '--review', 'not-read', '--output', 'not-written']), /필수/);
  // Cross-language identity validation uses the actual Python preparation/scorer,
  // synthetic runtime files and predictions only. No provider/model/DB is loaded.
  const localPython = path.resolve(process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python');
  const python = process.env.GROUNDCHECK_TEST_PYTHON
    || (existsSync(localPython) ? localPython : process.platform === 'win32' ? 'python' : 'python3');
  const directory = await fs.mkdtemp(path.join(os.tmpdir(), 'groundcheck-v35-bridge-'));
  try {
    const prepare = "import json,sys;from pathlib import Path;from app.services.final_evaluation import build_plan,prepare_review;from app.services.evidence_trace import input_snapshot;root=Path(sys.argv[1]);src=root/'backend'/'app';src.mkdir(parents=True);(src/'version.py').write_text('version=1');p=build_plan({'cases':[{'id':'R001','question':'합성 질문인가요?'}]},root,'question-first-v35-test');e={'id':'e','text':'합성 근거다.','source':'fixture','source_url':'https://example.invalid'};h='합성 주장이다.';raw={'model':'synthetic','model_revision':'synthetic-rev','label':'supported','confidence':.8,'probabilities':{'supported':.8,'refuted':.1,'neutral':.1}};v={'claim':h,'evidence':e,'relation_checks':[{'evidence_id':'e','source':'fixture','input_snapshot':input_snapshot(e['text'],h),'raw_prediction':raw}]};r={'id':'R001','question':'합성 질문인가요?','pipelineVersion':p['pipeline_version'],'plan_sha256':p['plan_sha256'],'code_sha256':p['code_sha256'],'httpStatus':200,'result':{'question':'합성 질문인가요?','answer':h,'status':'needs_review','answer_coverage':{'pipeline_version':p['pipeline_version']},'verdicts':[v]}};m,b=prepare_review(p,[r],root);(root/'manifest.json').write_text(json.dumps(m,ensure_ascii=False),encoding='utf-8');(root/'blind.json').write_text(json.dumps(b,ensure_ascii=False),encoding='utf-8')";
    execFileSync(python, ['-c', prepare, directory], {cwd: path.resolve('backend'), env: {...process.env, PYTHONPATH: path.resolve('backend')}, encoding: 'utf8'});
    const source = JSON.parse(await fs.readFile(path.join(directory, 'blind.json'), 'utf8'));
    const ui = await exportUiSession(source); ui.reviews[ui.cases[0].id] = locked(ui.cases[0], 'refuted');
    await fs.writeFile(path.join(directory, 'filled.json'), JSON.stringify(await importUiSession(source, ui)));
    const score = "import json,sys;from pathlib import Path;from app.services.final_evaluation import score_review;p=Path(sys.argv[1]);r=score_review(json.loads((p/'manifest.json').read_text(encoding='utf-8')),json.loads((p/'filled.json').read_text(encoding='utf-8')));print(json.dumps({'scored':r['scored_pairs'],'agreement':r['human_a_vs_raw_nli']['agreement'],'accuracy':r['factual_accuracy']}))";
    const output = JSON.parse(execFileSync(python, ['-c', score, directory], {cwd: path.resolve('backend'), env: {...process.env, PYTHONPATH: path.resolve('backend')}, encoding: 'utf8'}));
    assert.deepEqual(output, {scored: 1, agreement: 0, accuracy: null});
  } finally {await fs.rm(directory, {recursive: true, force: true});}
});
