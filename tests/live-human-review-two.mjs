// Real provider calls only; human decisions are never submitted by this runner.
import fs from 'node:fs/promises';
if (process.env.LIVE_API_TEST !== '1') throw new Error('Set LIVE_API_TEST=1');
const base = 'http://127.0.0.1:8000';
const dir = `test-results/human-review-two-${new Date().toISOString().replace(/[:.]/g, '-')}`;
await fs.mkdir(dir, {recursive: true});
const health = await (await fetch(`${base}/health`)).json();
if (health.nli_mode !== 'transformers' || !health.sql || !health.llm_mode.startsWith('gemini:')) throw new Error('Real stack not ready');
await fs.writeFile(`${dir}/health.json`, JSON.stringify(health, null, 2));
for (const [id, question] of [
  ['hangul', '한글은 언제 창제되고 언제 반포되었나요?'],
  ['moon', '달은 치즈로 만들어졌나요?'],
]) {
  console.log(`Starting ${id}`);
  const started = Date.now();
  const response = await fetch(`${base}/verify`, {method: 'POST', headers: {'content-type': 'application/json'}, body: JSON.stringify({question}), signal: AbortSignal.timeout(240000)});
  const result = await response.json();
  await fs.writeFile(`${dir}/${id}.json`, JSON.stringify({question, httpStatus: response.status, elapsedMs: Date.now() - started, result}, null, 2));
  console.log(JSON.stringify({id, httpStatus: response.status, elapsedMs: Date.now() - started,
    threadId: result.thread_id, status: result.status, answer: result.answer, persisted: result.persisted,
    claims: result.verdicts?.map(v => ({id: v.id, claim: v.claim, label: v.label})), error: result.detail}));
  if (!response.ok) break;
}
console.log(`Saved: ${dir}`);
