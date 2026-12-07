import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import crypto from 'node:crypto';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {executeFrozenJob, validateSnapshot, evaluationProfile, validateExecutedProfile, frozenJobId} from './lib/final-job-runner.mjs';

const context = {jobId: 'synthetic-job', question: '가상 표본의 수는?', version: 'synthetic-v35'};
const queued = {...context, job_id: context.jobId, pipeline_version: context.version, status: 'queued'};
const done = {...queued, status: 'succeeded', result: {thread_id: context.jobId,
  question: context.question, pipeline_version: context.version, answer: '표본은 4개입니다.',
  verdicts: [], status: 'needs_review'}};
const options = {...context, base: 'http://127.0.0.1:8000', allowSubmit: true, pause: async () => {}};
const response = (body, status = 200) => new Response(JSON.stringify(body), {status});

test('a frozen plan/case retains the same UUID across output folders and resumes', () => {
  const id = frozenJobId('a'.repeat(64), 'R001');
  assert.equal(id, frozenJobId('a'.repeat(64), 'R001'));
  assert.match(id, /^[a-f0-9]{8}-[a-f0-9]{4}-8[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/);
  assert.notEqual(id, frozenJobId('a'.repeat(64), 'R002'));
  assert.notEqual(id, frozenJobId('b'.repeat(64), 'R001'));
});

test('live profile requires enabled search and includes retrieval settings', () => {
  const health = {pipeline_version: context.version, sql: true, nli_mode: 'transformers', nli_model: 'synthetic-nli',
    llm_mode: 'gemini:synthetic-model', retrieval_profile: 'general', external_sources: ['government', 'news'],
    web_search: {configured: true, enabled: true, provider: 'tavily', depth: 'basic', max_pages: 3}};
  const profile = evaluationProfile(health, context.version);
  assert.equal(profile.search_depth, 'basic'); assert.equal(profile.search_max_pages, 3);
  assert.deepEqual(profile.external_sources, ['government', 'news']);
  assert.throws(() => evaluationProfile({...health, web_search: {...health.web_search, enabled: false}}, context.version));
  assert.throws(() => evaluationProfile({...health, retrieval_profile: 'legacy_specialized'}, context.version));
  const result = {answer_coverage: {execution_profile: {llm_provider: 'gemini', configured_llm_model: 'synthetic-model',
    nli_mode: 'transformers', configured_nli_model: 'synthetic-nli'}}};
  assert.equal(validateExecutedProfile(result, profile), true);
  assert.equal(validateExecutedProfile({}, profile), false);
  assert.throws(() => validateExecutedProfile(result, {...profile, nli_model: 'changed'}));
});

test('one POST sends only the question, then terminal result comes from GET', async () => {
  const calls = [];
  const result = await executeFrozenJob({...options, fetcher: async (url, init) => {
    calls.push({url, ...init}); return response(init.method === 'POST' ? queued : done);
  }});
  assert.equal(result.status, 'succeeded');
  assert.equal(calls.filter(c => c.method === 'POST').length, 1);
  assert.deepEqual(JSON.parse(calls[0].body), {question: context.question});
  assert.equal(calls[0].headers['Idempotency-Key'], context.jobId);
});

test('lost submission acknowledgement is recovered with GET, never a second POST', async () => {
  const methods = [];
  const result = await executeFrozenJob({...options, fetcher: async (_url, init) => {
    methods.push(init.method ?? 'GET'); if (init.method === 'POST') throw new Error('lost ack');
    return response(done);
  }});
  assert.deepEqual(methods, ['POST', 'GET']); assert.equal(result.result.answer, done.result.answer);
});

test('unknown submission after lost ack stops without paid automatic repeat', async () => {
  let posts = 0;
  await assert.rejects(executeFrozenJob({...options, fetcher: async (_url, init) => {
    if (init.method === 'POST') { posts++; throw new Error('lost'); }
    return response({}, 404);
  }}), error => error.code === 'unknown_submission');
  assert.equal(posts, 1);
});

test('resumed job is lookup-only even when the server has no record', async () => {
  const methods = [];
  await assert.rejects(executeFrozenJob({...options, allowSubmit: false, fetcher: async (_url, init) => {
    methods.push(init.method ?? 'GET'); return response({}, 404);
  }}), error => error.code === 'unknown_submission');
  assert.deepEqual(methods, ['GET']);
});

test('failed/interrupted terminal jobs never dispatch replacements', async () => {
  for (const status of ['failed', 'interrupted']) {
    let calls = 0;
    const result = await executeFrozenJob({...options, allowSubmit: false, fetcher: async () => {
      calls++; return response({...queued, status});
    }});
    assert.equal(result.status, status); assert.equal(calls, 1);
  }
});

test('question, run identity and frozen version must match even after completion', () => {
  for (const update of [{question: '다른 질문'}, {thread_id: 'other'}, {pipeline_version: 'other'}])
    assert.throws(() => validateSnapshot({...done, result: {...done.result, ...update}}, context), /일치/);
  assert.throws(() => validateSnapshot({...done, pipeline_version: 'old'}, context), /버전/);
});

test('poll limit preserves an uncertain job, rather than rerunning it', async () => {
  let posts = 0;
  await assert.rejects(executeFrozenJob({...options, pollLimit: 1, fetcher: async (_url, init) => {
    posts += Number(init.method === 'POST'); return response(queued);
  }}), error => error.code === 'poll_budget_exhausted');
  assert.equal(posts, 1);
});

test('HTTP failure and wrong identity stop without lookup or POST retry', async () => {
  for (const body of [() => response({}, 429), () => response({...queued, job_id: 'wrong'})]) {
    let calls = 0;
    await assert.rejects(executeFrozenJob({...options, fetcher: async () => { calls++; return body(); }}));
    assert.equal(calls, 1);
  }
});

const script = fileURLToPath(new URL('../scripts/run-final-evaluation-v35.mjs', import.meta.url));
const sorted = value => Array.isArray(value) ? value.map(sorted) : value && typeof value === 'object'
  ? Object.fromEntries(Object.keys(value).sort().map(k => [k, sorted(value[k])])) : value;
const hash = value => crypto.createHash('sha256').update(value).digest('hex');
async function fixture() {
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'groundcheck-v35-offline-'));
  for (const name of ['backend/app', 'app', 'db']) await fs.mkdir(path.join(dir, name), {recursive: true});
  const code = 'SYNTHETIC OFFLINE ONLY';
  await fs.writeFile(path.join(dir, 'backend/app/version.py'), code);
  const hashes = {'backend/app/version.py': hash(code)};
  const plan = {schema: 'final-evaluation-plan-v1', dataset_role: 'development_regression',
    pipeline_version: context.version, code_sha256: hash(JSON.stringify(sorted(hashes))), code_hashes: hashes,
    planned_cases: 1, cases: [{id: 'R001', question: context.question, category: 'number', document_sha256: null, document_name: null}]};
  plan.plan_sha256 = hash(JSON.stringify(sorted(plan)));
  const planFile = path.join(dir, 'frozen-plan.json');
  await fs.writeFile(planFile, JSON.stringify(plan));
  const output = path.join(dir, 'run');
  const invoke = (...extra) => spawnSync(process.execPath, [script, '--plan', planFile, '--output', output, ...extra],
    {cwd: dir, encoding: 'utf8', env: {...process.env, LIVE_API_TEST: '', APPROVED_FINAL_EVALUATION_CASES: ''}});
  return {dir, output, plan, invoke};
}

test('CLI prepares offline, refuses overwrite, and requires explicit API approval', async () => {
  const f = await fixture();
  const prepared = f.invoke();
  assert.equal(prepared.status, 0, prepared.stderr);
  assert.equal(JSON.parse(prepared.stdout).paidRequestsMade, 0);
  assert.notEqual(f.invoke().status, 0, 'an existing experiment must never be overwritten');
  const denied = f.invoke('--resume', '--live');
  assert.notEqual(denied.status, 0);
  assert.match(denied.stderr, /human API approval/);
  const ledger = JSON.parse(await fs.readFile(path.join(f.output, 'ledger.json')));
  assert.deepEqual(ledger.jobs, {});
});

test('CLI exclusive lock rejects concurrent or unexamined stale runs', async () => {
  const f = await fixture(); assert.equal(f.invoke().status, 0);
  const lock = path.join(f.output, 'runner.lock'); await fs.writeFile(lock, 'synthetic-other-owner');
  const blocked = f.invoke('--resume');
  assert.notEqual(blocked.status, 0); assert.match(blocked.stderr, /runner is locked/);
  assert.equal(await fs.readFile(lock, 'utf8'), 'synthetic-other-owner');
});

test('CLI recovers an exclusive result write interrupted before ledger commit without provider calls', async () => {
  const f = await fixture(); assert.equal(f.invoke().status, 0);
  const ledgerFile = path.join(f.output, 'ledger.json');
  const ledger = JSON.parse(await fs.readFile(ledgerFile));
  ledger.jobs.R001 = {id: context.jobId}; await fs.writeFile(ledgerFile, JSON.stringify(ledger));
  const record = {id: 'R001', question: context.question, job_id: context.jobId,
    pipelineVersion: context.version, plan_sha256: f.plan.plan_sha256, code_sha256: f.plan.code_sha256,
    jobStatus: 'succeeded', httpStatus: 200, result: done.result};
  const bytes = JSON.stringify(record); await fs.writeFile(path.join(f.output, 'R001.json'), bytes);
  const recovered = f.invoke('--resume');
  assert.equal(recovered.status, 0, recovered.stderr);
  assert.equal(JSON.parse(recovered.stdout).saved, 1);
  assert.equal(JSON.parse(await fs.readFile(ledgerFile)).records.R001, hash(bytes));
  assert.equal(await fs.readFile(path.join(f.output, 'R001.json'), 'utf8'), bytes);
});

test('CLI refuses new runtime files and tampered saved result bytes', async () => {
  const f = await fixture(); assert.equal(f.invoke().status, 0);
  await fs.writeFile(path.join(f.dir, 'app/new.ts'), 'synthetic runtime drift');
  const drift = f.invoke('--resume'); assert.notEqual(drift.status, 0); assert.match(drift.stderr, /added after freeze/);
  const g = await fixture(); assert.equal(g.invoke().status, 0);
  const ledgerFile = path.join(g.output, 'ledger.json'), ledger = JSON.parse(await fs.readFile(ledgerFile));
  ledger.records.R001 = hash('old bytes'); await fs.writeFile(ledgerFile, JSON.stringify(ledger));
  await fs.writeFile(path.join(g.output, 'R001.json'), 'changed');
  const changed = g.invoke('--resume'); assert.notEqual(changed.status, 0); assert.match(changed.stderr, /Saved result changed/);
});
