/** Explicitly approved live evaluation; preparation is offline by default.
 * Usage: node scripts/run-final-evaluation-v35.mjs --plan <plan.json> --output <new-directory>
 * Add --live only after human approval. --resume never POSTs an already registered UUID.
 */
import fs from 'node:fs/promises';
import {readFileSync, unlinkSync} from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {executeFrozenJob, evaluationProfile, validateExecutedProfile, validateSnapshot, frozenJobId} from '../tests/lib/final-job-runner.mjs';
import {blockingError} from '../tests/lib/no-answer-recovery.mjs';

const args = process.argv.slice(2);
function option(key, fallback) { const i = args.indexOf(key); return i < 0 ? fallback : args[i + 1]; }
const planFile = option('--plan'), output = option('--output');
if (!planFile || !output) throw new Error('--plan and --output are required. Preparation is offline unless --live is supplied.');
const live = args.includes('--live'), resume = args.includes('--resume');
const root = process.cwd(), plan = JSON.parse(await fs.readFile(planFile, 'utf8'));
const canonical = value => JSON.stringify(sort(value));
function sort(value) {
  if (Array.isArray(value)) return value.map(sort);
  return value && typeof value === 'object'
    ? Object.fromEntries(Object.keys(value).sort().map(key => [key, sort(value[key])])) : value;
}
const sha = bytes => crypto.createHash('sha256').update(bytes).digest('hex');
const {plan_sha256: planHash, ...planBody} = plan;
if (plan.schema !== 'final-evaluation-plan-v1' || sha(canonical(planBody)) !== planHash
    || plan.dataset_role !== 'development_regression' || typeof plan.pipeline_version !== 'string'
    || !Array.isArray(plan.cases) || !plan.cases.length || plan.cases.length > 100
    || plan.planned_cases !== plan.cases.length || !plan.code_hashes
    || new Set(plan.cases.map(c => c.id)).size !== plan.cases.length)
  throw new Error('Invalid frozen plan or integrity fingerprint.');
for (const c of plan.cases) if (!/^[A-Za-z0-9_-]+$/.test(c.id)
    || typeof c.question !== 'string' || c.question.trim().length < 2 || c.question.length > 2000
    || c.document_sha256 != null || c.document_name != null)
  throw new Error('This question-first runner accepts only valid document-free cases.');

async function checkLocalCode() {
  for (const [relative, expected] of Object.entries(plan.code_hashes)) {
    const resolved = path.resolve(root, relative);
    if (!resolved.startsWith(root + path.sep) || sha(await fs.readFile(resolved)) !== expected)
      throw new Error('Code changed after freeze: ' + relative);
  }
  // Detect added runtime files too; a stale subset must not masquerade as a complete snapshot.
  const roots = ['backend/app', 'app', 'db'];
  const extensions = new Set(['.py', '.ts', '.tsx', '.css', '.sql']);
  async function walk(dir) {
    for (const item of await fs.readdir(path.join(root, dir), {withFileTypes: true})) {
      if (item.name === '__pycache__') continue;
      const relative = `${dir}/${item.name}`;
      if (item.isDirectory()) await walk(relative);
      else if (extensions.has(path.extname(item.name)) && !(relative in plan.code_hashes))
        throw new Error('Runtime file added after freeze: ' + relative);
    }
  }
  for (const dir of roots) await walk(dir);
}
await checkLocalCode();
let ledger;
if (!resume) await fs.mkdir(output); // Exclusive directory, even for offline preparation.
const lockPath = path.join(output, 'runner.lock'), lockOwner = crypto.randomUUID();
await fs.writeFile(lockPath, lockOwner, {flag: 'wx'}).catch(() => {
  throw new Error('Evaluation runner is locked. Do not launch concurrent runs; audit a stale lock before removing it.');
});
process.once('exit', () => {
  try { if (readFileSync(lockPath, 'utf8') === lockOwner) unlinkSync(lockPath); } catch {}
});
if (resume) {
  ledger = JSON.parse(await fs.readFile(path.join(output, 'ledger.json'), 'utf8'));
  if (ledger.plan_sha256 !== planHash || ledger.code_sha256 !== plan.code_sha256)
    throw new Error('Refusing to resume a different plan/version.');
  const frozen = JSON.parse(await fs.readFile(path.join(output, 'plan-before-inference.json'), 'utf8'));
  if (canonical(frozen) !== canonical(plan)) throw new Error('Saved plan changed.');
} else {
  await fs.writeFile(path.join(output, 'plan-before-inference.json'), JSON.stringify(plan, null, 2), {flag: 'wx'});
  ledger = {schema: 'final-job-ledger-v1', plan_sha256: planHash, code_sha256: plan.code_sha256,
    jobs: {}, records: {}, created_at: new Date().toISOString()};
  await fs.writeFile(path.join(output, 'ledger.json'), JSON.stringify(ledger, null, 2), {flag: 'wx'});
}
async function saveLedger() {
  const dest = path.join(output, 'ledger.json');
  await fs.writeFile(dest + '.tmp', JSON.stringify(ledger, null, 2));
  await fs.rename(dest + '.tmp', dest);
}
for (const c of plan.cases) if (ledger.records[c.id]) {
  if (sha(await fs.readFile(path.join(output, c.id + '.json'))) !== ledger.records[c.id])
    throw new Error('Saved result changed: ' + c.id);
}
// Recover a local commit interrupted AFTER exclusive result write, BEFORE
// ledger hash write. Never replace bytes or infer a missing model result.
for (const c of plan.cases) if (!ledger.records[c.id]) {
  let bytes;
  try {bytes = await fs.readFile(path.join(output, c.id + '.json'));}
  catch (error) {if (error.code === 'ENOENT') continue; throw error;}
  const record = JSON.parse(bytes);
  if (!ledger.jobs[c.id] || record.job_id !== ledger.jobs[c.id].id || record.id !== c.id
      || record.question !== c.question || record.plan_sha256 !== planHash || record.code_sha256 !== plan.code_sha256
      || record.pipelineVersion !== plan.pipeline_version || !['succeeded', 'failed', 'interrupted'].includes(record.jobStatus))
    throw new Error('Uncommitted result identity is invalid: ' + c.id);
  if (record.jobStatus === 'succeeded') validateSnapshot({job_id: record.job_id, pipeline_version: record.pipelineVersion,
    status: 'succeeded', result: record.result}, {jobId: record.job_id, question: c.question, version: plan.pipeline_version});
  ledger.records[c.id] = sha(bytes);
}
await saveLedger();
const pending = plan.cases.filter(c => !ledger.records[c.id]);
if (!live) {
  console.log(JSON.stringify({state: 'prepared_not_run', planned: plan.cases.length,
    saved: plan.cases.length - pending.length, pending: pending.map(c => c.id), paidRequestsMade: 0}));
  process.exit(0);
}
if (process.env.LIVE_API_TEST !== '1'
    || Number(process.env.APPROVED_FINAL_EVALUATION_CASES) !== plan.cases.length)
  throw new Error('Separate explicit human API approval required; no model/search request sent.');
const base = option('--base', 'http://127.0.0.1:8000');
if (!['http://127.0.0.1:8000', 'http://localhost:8000'].includes(base))
  throw new Error('Only the local evaluation backend is permitted.');
const healthResponse = await fetch(base + '/health', {signal: AbortSignal.timeout(12_000)});
const health = await healthResponse.json();
if (!healthResponse.ok) throw new Error('Backend health request failed. No verification submitted.');
const profile = evaluationProfile(health, plan.pipeline_version);
const container = option('--container', 'groundcheckai-api-1');
const sourceProbe = "import hashlib,json;from pathlib import Path;print(json.dumps({'backend/'+p.relative_to('/app').as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in Path('/app/app').rglob('*.py')}))";
const expectedBackend = Object.fromEntries(Object.entries(plan.code_hashes).filter(([p]) => p.startsWith('backend/app/') && p.endsWith('.py')));
const actualBackend = JSON.parse(execFileSync('docker', ['exec', container, 'python', '-c', sourceProbe], {encoding: 'utf8'}));
if (canonical(expectedBackend) !== canonical(actualBackend)) throw new Error('Deployed backend differs from frozen source.');
if (ledger.profile && canonical(ledger.profile) !== canonical(profile)) throw new Error('Runtime model profile changed.');
ledger.profile = profile;
await saveLedger();
const limit = Number(option('--limit', pending.length));
if (!Number.isInteger(limit) || limit < 0 || limit > pending.length) throw new Error('Invalid submission limit.');
for (const c of pending.slice(0, limit)) {
  await checkLocalCode();
  const existing = ledger.jobs[c.id];
  if (existing && existing.question_sha256 !== sha(c.question)) throw new Error('Pending job input changed.');
  const job = existing ?? {id: frozenJobId(planHash, c.id), question_sha256: sha(c.question),
    state: 'submission_uncertain', created_at: new Date().toISOString()};
  ledger.jobs[c.id] = job;
  // Durable write BEFORE any possible paid submission; resume is GET-only thereafter.
  await saveLedger();
  console.log(`LOOKUP_OR_SUBMIT ${c.id} ${job.id}`);
  let snapshot;
  try {
    snapshot = await executeFrozenJob({base, jobId: job.id, question: c.question,
      version: plan.pipeline_version, allowSubmit: !existing,
      observe: async value => {job.state = value.status; job.updated_at = value.updated_at; await saveLedger();}});
  } catch (error) {
    job.last_error = error.code ?? 'client_error'; await saveLedger();
    console.log(JSON.stringify({stopped: c.id, reason: job.last_error,
      preservedJobId: job.id, automaticResubmissions: 0}));
    process.exitCode = 2; break;
  }
  let executionProfileRecorded = false;
  if (snapshot.status === 'succeeded') executionProfileRecorded = validateExecutedProfile(snapshot.result, profile);
  const providerBlock = snapshot.status === 'succeeded' ? blockingError(200, snapshot.result) : null;
  const record = {id: c.id, question: c.question, pipelineVersion: plan.pipeline_version,
    plan_sha256: planHash, code_sha256: plan.code_sha256, job_id: job.id,
    httpStatus: snapshot.status === 'succeeded' ? 200 : 502,
    ...(snapshot.status === 'succeeded' ? {result: snapshot.result} : {error: snapshot.error ?? {code: snapshot.status}}),
    startedAt: snapshot.created_at, finishedAt: snapshot.updated_at,
    elapsedMs: Math.max(0, Date.parse(snapshot.updated_at) - Date.parse(snapshot.created_at)),
    jobStatus: snapshot.status, runtime_profile: profile, executionProfileRecorded,
    provider_blocking_reason: providerBlock};
  const bytes = JSON.stringify(record, null, 2);
  await fs.writeFile(path.join(output, c.id + '.json'), bytes, {flag: 'wx'});
  ledger.records[c.id] = sha(bytes); await saveLedger();
  console.log(JSON.stringify({id: c.id, jobStatus: snapshot.status,
    answerStatus: snapshot.result?.status, saved: Object.keys(ledger.records).length}));
  if (snapshot.status !== 'succeeded') {process.exitCode = 2; break;}
  if (providerBlock) {
    console.log(JSON.stringify({stopped: c.id, reason: providerBlock,
      note: 'The blocked result is preserved. No automatic provider retry or remaining submission.'}));
    process.exitCode = 2; break;
  }
  if (!executionProfileRecorded) {
    console.log(JSON.stringify({stopped: c.id, reason: 'missing_execution_profile',
      note: 'Provider-error/early exit preserved; not counted as confirmed model execution.'}));
    process.exitCode = 2; break;
  }
}
await checkLocalCode();
console.log(JSON.stringify({planned: plan.cases.length, saved: Object.keys(ledger.records).length,
  registeredJobs: Object.keys(ledger.jobs).length, automaticResubmissions: 0,
  completeBilling: false, note: 'Internal provider calls may be multiple per job. Saved results are not NLI accuracy.'}));
