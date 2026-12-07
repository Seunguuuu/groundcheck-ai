// Real provider calls require explicit opt-in. No retries or automatic human decisions.
import fs from 'node:fs/promises';
import path from 'node:path';

if (process.env.LIVE_API_TEST !== '1') throw new Error('Set LIVE_API_TEST=1 for real provider requests.');
const base = process.env.BACKEND_URL || 'http://127.0.0.1:8000';
const phase = process.env.DIAGNOSE_PHASE || 'baseline';
if (!/^[a-z0-9-]+$/i.test(phase)) throw new Error('Invalid DIAGNOSE_PHASE');
const runDir = path.join('test-results', `live-diagnose-${phase}-${new Date().toISOString().replace(/[:.]/g, '-')}`);
await fs.mkdir(runDir, {recursive: true});
const healthResponse = await fetch(`${base}/health`, {signal: AbortSignal.timeout(15000)});
const health = await healthResponse.json();
if (!healthResponse.ok || health.nli_mode !== 'transformers' || !health.llm_mode?.startsWith('gemini:') || !health.sql) {
  throw new Error(`Real Gemini/NLI/SQL not ready: ${JSON.stringify(health)}`);
}
await fs.writeFile(path.join(runDir, 'health.json'), JSON.stringify(health, null, 2));
const cases = [
  {id: 'normal-moon', question: '달은 무엇인가요? 한 문장으로 답해주세요.', document_text: '달은 지구의 자연위성이다.'},
  {id: 'false-moon-cheese', question: '달은 치즈로 만들어졌나요? 근거를 바탕으로 답해주세요.', document_text: '달은 치즈로 만들어졌다.'},
  {id: 'normal-hangeul', question: '훈민정음은 누가 언제 창제했나요? 근거에 있는 내용만 한 문장으로 답해주세요.', document_text: '훈민정음은 1443년에 세종이 창제한 글자이다.'},
  {id: 'false-sun-planet', question: '태양은 행성인가요? 외부 근거와 문서를 비교해 답해주세요.', document_text: '태양은 태양계의 중심에 있는 행성이다.'},
];
const selected = process.env.DIAGNOSE_CASE ? cases.filter(c => c.id === process.env.DIAGNOSE_CASE) : cases.slice(0, 2);
if (!selected.length) throw new Error('Unknown DIAGNOSE_CASE');
let failed = false;
for (const testCase of selected) {
  const request = {...testCase, document_name: `[실제 모델 점검] ${testCase.id}.txt`};
  delete request.id;
  const started = Date.now();
  let response;
  try {
    response = await fetch(`${base}/verify`, {method: 'POST', headers: {'content-type': 'application/json'},
      body: JSON.stringify(request), signal: AbortSignal.timeout(240000)});
    const result = await response.json();
    const record = {case: testCase.id, request, httpStatus: response.status, elapsedMs: Date.now() - started, result};
    await fs.writeFile(path.join(runDir, `${testCase.id}.json`), JSON.stringify(record, null, 2));
    console.log(JSON.stringify({case: testCase.id, httpStatus: response.status, elapsedMs: record.elapsedMs,
      status: result.status, answer: result.answer, persisted: result.persisted, iteration: result.iteration,
      sourceChecks: result.source_verdicts?.map(v => ({claim: v.claim, label: v.label, confidence: v.confidence,
        searchStatus: v.search_status, evidence: v.external_evidence?.text, url: v.external_evidence?.url})),
      claims: result.verdicts?.map(v => ({claim: v.claim, label: v.label, confidence: v.confidence})),
      detail: result.detail}));
    if (!response.ok) {failed = true; break;}
  } catch (error) {
    failed = true;
    await fs.writeFile(path.join(runDir, `${testCase.id}-transport-error.json`), JSON.stringify({request, elapsedMs: Date.now() - started, error: String(error)}, null, 2));
    console.log(JSON.stringify({case: testCase.id, error: String(error)}));
    break;
  }
}
console.log(`Evidence saved: ${runDir}`);
if (failed) process.exitCode = 1;
