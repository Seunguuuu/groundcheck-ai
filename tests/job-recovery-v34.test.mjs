import test from 'node:test';
import assert from 'node:assert/strict';
import {ACTIVE_JOB_KEY, parseActiveJob, readActiveJob, rememberActiveJob, forgetActiveJob,
  validateJobSnapshot, validateVerificationInput, submitVerificationJob, inspectVerificationJob, JobRequestError, waitForJobPoll} from '../app/lib/verificationJobs.ts';
import {submitJobProxy, inspectJobProxy} from '../app/lib/verificationJobProxy.ts';

const id = '00000000-0000-4000-8000-000000000034';
const other = '00000000-0000-4000-8000-000000000035';
const stamp = '2026-11-03T00:00:00Z';
const meta = {schema: ACTIVE_JOB_KEY, jobId: id, question: '합성 질문입니다.', documentName: '합성 참고 문서', submittedAt: Date.parse(stamp)};
const payload = {question: meta.question, documentName: meta.documentName, documentText: '합성 본문'};
const base = {jobId: id, status: 'queued', pipelineVersion: 'synthetic-v34', createdAt: stamp, updatedAt: stamp};
const backend = {...base, job_id: id, pipeline_version: 'synthetic-v34', created_at: stamp, updated_at: stamp};
const result = {runId: id, question: meta.question, status: 'no_claims', answer: '합성 보류 안내', claims: []};
function storage() {const rows = new Map(); return {rows, getItem: key => rows.get(key) ?? null,
  setItem: (key, value) => rows.set(key, value), removeItem: key => rows.delete(key)};}
const options = (fetcher, mapResult = async value => value) => ({backendUrl: 'http://127.0.0.1:8000', fetcher, mapResult});
function post(body = payload, key = id) {return new Request('http://local/api/verification-jobs', {
  method: 'POST', headers: {'content-type': 'application/json', 'Idempotency-Key': key}, body: JSON.stringify(body)});}

test('active job stores only recoverable identity and never document body or arbitrary fields', () => {
  const store = storage();
  rememberActiveJob(store, {...meta, documentText: 'must not persist', apiKey: 'must not persist'});
  assert.deepEqual(readActiveJob(store), meta);
  assert.equal(store.rows.size, 1);
  assert.equal(store.rows.get(ACTIVE_JOB_KEY).includes('must not persist'), false);
});
test('legacy review storage and another active job are not deleted', () => {
  const store = storage(); store.setItem('groundcheck-a-blind-v1', 'human review');
  rememberActiveJob(store, {...meta, jobId: other}); forgetActiveJob(store, id);
  assert.equal(readActiveJob(store).jobId, other);
  forgetActiveJob(store, other);
  assert.equal(store.getItem('groundcheck-a-blind-v1'), 'human review');
});
test('invalid or corrupt recovery metadata is rejected rather than silently discarded', () => {
  for (const value of [null, {}, {...meta, jobId: '../verify'}, {...meta, submittedAt: Infinity}, {...meta, question: ' '}])
    assert.throws(() => parseActiveJob(value));
  const store = storage(); store.setItem(ACTIVE_JOB_KEY, '{broken');
  assert.throws(() => readActiveJob(store)); assert.equal(store.getItem(ACTIVE_JOB_KEY), '{broken');
});
test('storage failure prevents safe retention of a new job ID', () => {
  assert.throws(() => rememberActiveJob({getItem: () => null, setItem: () => {}, removeItem: () => {}}, meta));
  assert.throws(() => rememberActiveJob({getItem: () => null, setItem: () => {throw Error('quota');}, removeItem: () => {}}, meta));
});
test('pre-submission validation identifies the invalid field without changing recovery metadata', () => {
  const store = storage(); rememberActiveJob(store, meta);
  assert.equal(validateVerificationInput({...payload, question: ' 달 '} ).field, 'question');
  assert.equal(validateVerificationInput({...payload, question: '가'.repeat(2001)}).field, 'question');
  assert.equal(validateVerificationInput({...payload, documentName: '가'.repeat(501)}).field, 'documentName');
  assert.equal(validateVerificationInput({...payload, documentText: '가'.repeat(2_000_001)}).field, 'documentText');
  assert.equal(validateVerificationInput({...payload, question: '달은', documentName: '가'.repeat(500), documentText: '가'.repeat(2_000_000)}), null);
  assert.deepEqual(readActiveJob(store), meta);
});
test('succeeded execution may contain no_claims without promoting it to verified', () => {
  const snapshot = validateJobSnapshot({...base, status: 'succeeded', result}, id);
  assert.equal(snapshot.status, 'succeeded'); assert.equal(snapshot.result.status, 'no_claims');
});
test('job and result identity mismatches, malformed states and premature results fail closed', () => {
  for (const value of [{...base, jobId: other}, {...base, status: 'completed'}, {...base, createdAt: 'invalid'},
    {...base, status: 'succeeded'}, {...base, status: 'succeeded', result: {...result, runId: other}},
    {...base, status: 'running', result}, {...base, error: {message: 'missing code'}}])
    assert.throws(() => validateJobSnapshot(value, id));
});
test('a submission issues exactly one POST with client-assigned identity', async () => {
  const calls = [];
  const output = await submitVerificationJob(id, payload, async (url, init) => {
    calls.push({url, init}); return Response.json(base, {status: 202});
  });
  assert.equal(output.jobId, id); assert.equal(calls.length, 1);
  assert.equal(calls[0].url, '/api/verification-jobs');
  assert.equal(calls[0].init.headers['Idempotency-Key'], id);
  assert.deepEqual(JSON.parse(calls[0].init.body), payload);
});
test('ambiguous POST failure is never automatically retried', async () => {
  let count = 0;
  await assert.rejects(submitVerificationJob(id, payload, async () => {count++; throw new TypeError('lost ack');}));
  assert.equal(count, 1);
});
test('status inspection is GET-only, uncached and uses the original ID', async () => {
  const calls = [];
  await inspectVerificationJob(id, undefined, async (url, init) => {calls.push({url, init}); return Response.json(base);});
  assert.equal(calls.length, 1); assert.equal(calls[0].url, `/api/verification-jobs/${id}`);
  assert.equal(calls[0].init.method, undefined); assert.equal(calls[0].init.cache, 'no-store');
});
test('missing server job retains a typed 404 and never becomes an execution request', async () => {
  let count = 0;
  await assert.rejects(inspectVerificationJob(id, undefined, async () => {count++; return Response.json({error: '미접수'}, {status: 404});}),
    error => error instanceof JobRequestError && error.status === 404);
  assert.equal(count, 1);
});
test('poll wait aborts promptly instead of keeping a stale component alive', async () => {
  const controller = new AbortController(); const waiting = waitForJobPoll(controller.signal, 10_000); controller.abort();
  await assert.rejects(waiting, error => error.name === 'AbortError');
});
test('proxy rejects invalid identity, payload and limits before contacting a backend', async () => {
  let calls = 0; const config = options(async () => {calls++; throw Error('forbidden');});
  for (const request of [post(payload, 'bad'), post({question: 'x'}), post({question: 3}),
    post({question: 'x'.repeat(2001)}), post({...payload, documentText: 'x'.repeat(2_000_001)})]) {
    const response = await submitJobProxy(request, config); assert.ok(response.status >= 400);
  }
  assert.equal(calls, 0);
});
test('proxy submits only a short-lived job envelope, not the synchronous model endpoint', async () => {
  const calls = [];
  const response = await submitJobProxy(post(), options(async (url, init) => {calls.push({url, init}); return Response.json(backend, {status: 202});}));
  assert.equal(response.status, 202); assert.equal((await response.json()).jobId, id);
  assert.equal(calls[0].url, 'http://127.0.0.1:8000/verification-jobs');
  assert.deepEqual(JSON.parse(calls[0].init.body), {question: payload.question, document_text: payload.documentText, document_name: payload.documentName});
  assert.equal(calls[0].init.headers['Idempotency-Key'], id); assert.equal(calls.length, 1);
});
test('proxy GET never submits a new job and maps completed results without changing provenance', async () => {
  const calls = [], original = {thread_id: id, answer: '합성', status: 'needs_review',
    automatic_verdict: {label: 'refuted'}, human_decision: {label: 'supported'}, persisted: false};
  const response = await inspectJobProxy(id, options(async (url, init) => {
    calls.push({url, init}); return Response.json({...backend, status: 'succeeded', result: original});
  }, async value => ({...value, runId: value.thread_id})));
  const data = await response.json();
  assert.equal(data.result.status, 'needs_review'); assert.deepEqual(data.result.automatic_verdict, {label: 'refuted'});
  assert.deepEqual(data.result.human_decision, {label: 'supported'}); assert.equal(data.result.persisted, false);
  assert.equal(calls.length, 1); assert.equal(calls[0].init.method, undefined);
  assert.equal(calls[0].url, `http://127.0.0.1:8000/verification-jobs/${id}`);
});
test('job proxy blocks a mismatched response instead of displaying unrelated results', async () => {
  for (const value of [{...backend, job_id: other}, {...backend, status: 'succeeded', result: {thread_id: other}}]) {
    const response = await inspectJobProxy(id, options(async () => Response.json(value)));
    assert.equal(response.status, 502);
  }
});
test('reopening a completed job preserves recorded duration rather than including time since completion', async () => {
  const response = await inspectJobProxy(id, options(async () => Response.json({...backend,
    status: 'succeeded', updated_at: '2026-11-03T00:00:10Z', result: {thread_id: id}}), async value => ({runId: value.thread_id, elapsedMs: 99999999})));
  assert.equal((await response.json()).result.elapsedMs, 10000);
});
test('proxy lost acknowledgement and unconfigured backend never fall back to a second paid request', async () => {
  let calls = 0;
  const response = await submitJobProxy(post(), options(async () => {calls++; throw Error('timeout');}));
  assert.equal(response.status, 503); assert.equal(calls, 1);
  assert.match((await response.json()).error, /이미 접수됐을 수/);
  const missing = await submitJobProxy(post(), {...options(async () => {calls++;}), backendUrl: undefined});
  assert.equal(missing.status, 503); assert.equal(calls, 1);
});
test('proxy preserves terminal conflict/not-found without any automatic retry', async () => {
  for (const status of [404, 409, 429, 503]) {
    let calls = 0;
    const response = await inspectJobProxy(id, options(async () => {calls++; return Response.json({detail: '합성 장애'}, {status});}));
    assert.equal(response.status, status); assert.equal(calls, 1);
  }
});
