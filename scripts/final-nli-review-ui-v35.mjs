/** Offline bridge for the final raw-NLI pair review and the existing A review UI.
 * No model, search, DB, browser-storage, or prior-review mutation.
 * export-ui --review reviewer-A-blind.json --output new-A-ui.json
 * import-ui --review reviewer-A-blind.json --session browser-backup.json --output new-filled-review.json
 */
import fs from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import crypto from 'node:crypto';
import {blankReview, digest, newSession, restoreSession, reviewMode} from '../app/lib/blindReview.ts';

const labels = ['supported', 'refuted', 'neutral'];
const hex = /^[0-9a-f]{64}$/;
const caseId = /^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$/;
const topKeys = ['schema', 'manifest_sha256', 'pipeline_version', 'dataset_role', 'reviewer_alias', 'note', 'instructions', 'pairs'];
const identityKeys = ['pair_id', 'case_id', 'question', 'category', 'pipeline_version', 'input_snapshot', 'document', 'document_sha256'];
const rowKeys = [...identityKeys, 'review_status', 'judgment', 'reason'];
const documentKeys = ['id', 'parent_evidence_id', 'source', 'source_url', 'publisher', 'published_at', 'text_sha256'];
const object = value => value && typeof value === 'object' && !Array.isArray(value);
function sameKeys(value, keys) {return object(value) && Object.keys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key));}
function canonical(value) {
  if (Array.isArray(value)) return `[${value.map(canonical).join(',')}]`;
  if (object(value)) return `{${Object.keys(value).sort().map(key => `${JSON.stringify(key)}:${canonical(value[key])}`).join(',')}}`;
  return JSON.stringify(value);
}
const stableHash = value => crypto.createHash('sha256').update(canonical(value)).digest('hex');
const textHash = value => crypto.createHash('sha256').update(value, 'utf8').digest('hex');
function fail(message) {throw new Error(message);}

/** Accept only the original prediction-free, still-pending protocol review.
 * Private-manifest predictions cannot accidentally enter the UI through a loose projection.
 */
export function validateOriginalBlindReview(review) {
  if (!sameKeys(review, topKeys) || review.schema !== 'final-evaluation-review-v1'
    || !hex.test(review.manifest_sha256) || typeof review.pipeline_version !== 'string' || !review.pipeline_version.trim()
    || review.dataset_role !== 'development_regression' || review.reviewer_alias !== 'A'
    || typeof review.note !== 'string' || typeof review.instructions !== 'string'
    || !Array.isArray(review.pairs) || !review.pairs.length || review.pairs.length > 100)
    fail('원래 prediction-free A 관계 검수 파일(1~100쌍)이 필요합니다. private manifest·실행 계획은 불러오지 않습니다.');
  const pairs = new Set(), cases = new Set();
  for (const row of review.pairs) {
    if (!sameKeys(row, rowKeys) || !caseId.test(row.case_id) || cases.has(row.case_id)
      || typeof row.pair_id !== 'string' || !/^pair-[0-9a-f]{64}$/.test(row.pair_id) || pairs.has(row.pair_id)
      || row.pipeline_version !== review.pipeline_version || typeof row.question !== 'string' || !row.question.trim()
      || typeof row.category !== 'string' || !row.category.trim()
      || row.review_status !== 'pending' || row.judgment !== null || row.reason !== '')
      fail('원래 미검수 쌍의 ID·버전·상태가 다르거나 한 질문에 여러 쌍이 있습니다.');
    pairs.add(row.pair_id); cases.add(row.case_id);
    const snapshot = row.input_snapshot;
    if (!sameKeys(snapshot, ['trace_version', 'premise', 'hypothesis', 'premise_sha256', 'hypothesis_sha256', 'input_sha256'])
      || snapshot.trace_version !== 1 || typeof snapshot.premise !== 'string' || !snapshot.premise.trim()
      || typeof snapshot.hypothesis !== 'string' || !snapshot.hypothesis.trim()
      || snapshot.premise_sha256 !== textHash(snapshot.premise) || snapshot.hypothesis_sha256 !== textHash(snapshot.hypothesis)
      || snapshot.input_sha256 !== textHash(`[${JSON.stringify(snapshot.premise)}, ${JSON.stringify(snapshot.hypothesis)}]`))
      fail('실제 NLI 입력 원문과 입력 해시가 일치하지 않습니다.');
    if (!sameKeys(row.document, documentKeys)
      || Object.values(row.document).some(value => value !== null && typeof value !== 'string')
      || typeof row.document.id !== 'string' || !row.document.id
      || row.document.text_sha256 !== snapshot.premise_sha256 || row.document_sha256 !== stableHash(row.document))
      fail('근거 문서의 원문·식별자·해시가 일치하지 않습니다.');
    const identity = Object.fromEntries(identityKeys.filter(key => key !== 'pair_id').map(key => [key, row[key]]));
    if (row.pair_id !== 'pair-' + stableHash(identity)) fail('쌍 ID가 원래 근거·주장·문서·버전에 묶여 있지 않습니다.');
  }
  return review;
}

export async function exportUiSession(original) {
  validateOriginalBlindReview(original);
  const cases = [];
  for (const row of original.pairs) {
    // IDs avoid colliding with old whole-answer R001~R100 review cohorts.
    const id = `NLI-${row.case_id}-${row.pair_id.slice(5, 17)}`;
    const premise = row.input_snapshot.premise, hypothesis = row.input_snapshot.hypothesis;
    const source = row.document.source ?? '', url = row.document.source_url ?? '';
    const base = {id,
      question: `문장 관계 검수 · ${row.case_id} · ${original.pipeline_version}\n원래 질문: ${row.question}\n아래 주장과 근거의 관계만 판정하세요. 전체 답변의 사실 정확도 평가가 아닙니다.`,
      answer: hypothesis, evidence: [{text: premise, source, url}],
      pairs: [{id: row.pair_id, premise, hypothesis, source, url, prediction: null, trace: 'unmeasured'}],
      // Full manifest identity is inside the case fingerprint even when two
      // experiments happen to contain exactly the same visible pair texts.
      originalStatus: `nli_pair_review:${original.manifest_sha256}`};
    cases.push({...base, fingerprint: await digest(JSON.stringify(base))});
  }
  const session = newSession(cases);
  for (const row of cases) session.reviews[row.id] = blankReview('detailed');
  return restoreSession(session);
}

export async function importUiSession(original, browserBackup) {
  validateOriginalBlindReview(original);
  const expected = await exportUiSession(original), session = await restoreSession(browserBackup);
  if (!sameKeys(session, ['schema', 'reviewer', 'createdAt', 'datasetUse', 'cases', 'reviews'])
    || !Number.isFinite(Date.parse(session.createdAt))
    || canonical(session.cases) !== canonical(expected.cases))
    fail('원래 문장 관계 검수 전체 문항·원문·쌍 ID·입력 버전이 다릅니다. 누락·추가·다른 답변을 합치지 마세요.');
  const result = structuredClone(original);
  for (const [index, row] of expected.cases.entries()) {
    const review = session.reviews[row.id];
    if (!review) continue; // Missing or unfinished human input remains pending, never neutral.
    const allowed = ['mode', 'adequacy', 'coverage', 'reason', 'pairs', 'lockedAt', 'revealedAt'];
    if (Object.keys(review).some(key => !allowed.includes(key)) || reviewMode(review) !== 'detailed')
      fail('답변 간단 검수는 NLI 쌍 검수로 가져올 수 없습니다. NLI 상세 검수로 작성해 주세요.');
    if (!review.lockedAt) continue;
    const decision = review.pairs[row.pairs[0].id];
    if (!decision || ![...labels, 'unreviewable'].includes(decision.label))
      fail('확정한 근거–주장 관계 판정이 없습니다.');
    result.pairs[index].review_status = decision.label === 'unreviewable' ? 'unreviewable' : 'completed';
    result.pairs[index].judgment = decision.label === 'unreviewable' ? null : decision.label;
    result.pairs[index].reason = decision.reason;
  }
  // The UI requires answer-level selectors to lock a case. They are deliberately
  // ignored: no adequacy/coverage value is converted into a relation label or score.
  return result;
}

async function readJson(file) {
  const stat = await fs.stat(file);
  if (!stat.isFile() || stat.size > 30_000_000) fail('30MB 이하의 JSON 파일이 필요합니다.');
  return JSON.parse((await fs.readFile(file, 'utf8')).replace(/^\uFEFF/, ''));
}
export async function main(args = process.argv.slice(2)) {
  const [command, ...rest] = args;
  if (!['export-ui', 'import-ui'].includes(command)) fail('사용법: export-ui --review <원래 blind.json> --output <새 UI.json> 또는 import-ui --review <원래 blind.json> --session <검수 백업.json> --output <새 filled.json>');
  const options = {}, allowed = command === 'export-ui' ? ['--review', '--output'] : ['--review', '--session', '--output'];
  for (let index = 0; index < rest.length; index += 2) {
    const key = rest[index], value = rest[index + 1];
    if (!allowed.includes(key) || Object.hasOwn(options, key) || !value || value.startsWith('--')) fail('알 수 없거나 중복·누락된 인수입니다.');
    options[key] = value;
  }
  if (allowed.some(key => !options[key])) fail('필수 인수를 모두 지정해 주세요.');
  const original = await readJson(options['--review']);
  const result = command === 'export-ui' ? await exportUiSession(original)
    : await importUiSession(original, await readJson(options['--session']));
  const output = path.resolve(options['--output']);
  await fs.mkdir(path.dirname(output), {recursive: true});
  await fs.writeFile(output, JSON.stringify(result, null, 2) + '\n', {flag: 'wx'});
  console.log(JSON.stringify({command, output, cases: original.pairs.length,
    ...(command === 'import-ui' ? {completed: result.pairs.filter(row => row.review_status === 'completed').length,
      unreviewable: result.pairs.filter(row => row.review_status === 'unreviewable').length,
      pending: result.pairs.filter(row => row.review_status === 'pending').length} : {}),
    paidApiCalls: 0, factualAccuracy: null, note: 'A 1인 근거–주장 관계 검수만 연결. 기존 답변 검수·예측·원본 파일은 변경하지 않음.'}));
  return result;
}
if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href)
  main().catch(error => {console.error(error.message); process.exitCode = 1;});
