/** Final evaluation transport. One POST at most; all recovery is GET-only. */
import {createHash} from 'node:crypto';

export function frozenJobId(planHash, caseId) {
  if (!/^[a-f0-9]{64}$/.test(planHash) || !/^[A-Za-z0-9_-]+$/.test(caseId))
    throw new Error('Invalid frozen identity');
  const bytes = createHash('sha256').update(`groundcheck-final-job-v1:${planHash}:${caseId}`).digest().subarray(0, 16);
  bytes[6] = (bytes[6] & 0x0f) | 0x80; // RFC 9562 custom UUIDv8, not a fresh retry ID.
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const h = bytes.toString('hex');
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}
export class EvaluationStop extends Error {
  constructor(code, message) { super(message); this.name = 'EvaluationStop'; this.code = code; }
}

export function evaluationProfile(health, version) {
  if (health?.pipeline_version !== version || health.sql !== true || health.nli_mode !== 'transformers'
      || !/^(gemini|openai):\S+$/.test(health.llm_mode ?? '')
      || health.retrieval_profile !== 'general' || !Array.isArray(health.external_sources)
      || health.web_search?.configured !== true || health.web_search?.enabled !== true
      || health.web_search.provider !== 'tavily')
    throw new EvaluationStop('preflight_failed', '실제 모델·일반 검색·DB 설정이 평가 조건과 다릅니다.');
  return {pipeline_version: health.pipeline_version, llm_mode: health.llm_mode,
    nli_mode: health.nli_mode, nli_model: health.nli_model, retrieval_profile: health.retrieval_profile,
    external_sources: [...health.external_sources].sort(), search_provider: health.web_search.provider,
    search_enabled: health.web_search.enabled, search_depth: health.web_search.depth,
    search_max_pages: health.web_search.max_pages};
}

export function validateExecutedProfile(result, profile) {
  const actual = result.answer_coverage?.execution_profile;
  // Early provider-error exits may have no execution profile; retain as an
  // explicit failed/blocked case, not evidence that a different model ran.
  if (!actual) return false;
  const separator = profile.llm_mode.indexOf(':');
  if (actual.llm_provider !== profile.llm_mode.slice(0, separator)
      || actual.configured_llm_model !== profile.llm_mode.slice(separator + 1)
      || actual.nli_mode !== profile.nli_mode || actual.configured_nli_model !== profile.nli_model)
    throw new EvaluationStop('execution_profile_mismatch', '실행 결과의 모델 설정이 평가 계획과 다릅니다.');
  return true;
}

export function validateSnapshot(value, {jobId, question, version}) {
  const statuses = ['queued', 'running', 'succeeded', 'failed', 'interrupted'];
  if (!value || value.job_id !== jobId || value.pipeline_version !== version || !statuses.includes(value.status))
    throw new EvaluationStop('job_identity_mismatch', '다른 작업 또는 다른 코드 버전의 응답입니다.');
  if (value.status === 'succeeded') {
    const r = value.result;
    if (!r || r.thread_id !== jobId || r.question !== question || r.pipeline_version !== version
        || typeof r.answer !== 'string' || !Array.isArray(r.verdicts)
        || !['completed', 'needs_review', 'no_claims', 'abstained'].includes(r.status))
      throw new EvaluationStop('result_identity_mismatch', '완료 답변의 질문·작업·버전이 일치하지 않습니다.');
  } else if (value.result != null) throw new EvaluationStop('unexpected_result', '미완료 작업에 결과가 포함됐습니다.');
  return value;
}

export async function executeFrozenJob({base, jobId, question, version, allowSubmit,
    fetcher = fetch, pause = ms => new Promise(resolve => setTimeout(resolve, ms)),
    pollLimit = 1800, pollMs = 2000, observe = async () => {}}) {
  const context = {jobId, question, version};
  const endpoint = `${base}/verification-jobs`;
  let snapshot;
  async function inspect() {
    let response;
    try { response = await fetcher(`${endpoint}/${jobId}`, {cache: 'no-store', signal: AbortSignal.timeout(12_000)}); }
    catch { throw new EvaluationStop('lookup_transport_error', '상태 조회 연결 실패. 같은 작업 ID로만 조회를 재개하세요.'); }
    if (response.status === 404) throw new EvaluationStop('unknown_submission', '서버 접수 여부를 확인할 수 없습니다. 자동 재접수하지 않았습니다.');
    if (!response.ok) throw new EvaluationStop('lookup_http_error', `상태 조회 HTTP ${response.status}. 자동 재실행하지 않았습니다.`);
    return validateSnapshot(await response.json(), context);
  }
  if (allowSubmit) {
    // Caller must persist the UUID and mark submission-uncertain before calling.
    try {
      const response = await fetcher(endpoint, {method: 'POST',
        headers: {'content-type': 'application/json', 'Idempotency-Key': jobId},
        body: JSON.stringify({question}), signal: AbortSignal.timeout(15_000)});
      if (response.ok) snapshot = validateSnapshot(await response.json(), context);
      else throw new EvaluationStop('submit_http_error', `작업 접수 HTTP ${response.status}. 자동 재실행하지 않았습니다.`);
    } catch (error) {
      if (error instanceof EvaluationStop) throw error;
      // A lost POST response does not authorize another POST, even for a 404.
      snapshot = await inspect();
    }
  } else snapshot = await inspect();
  for (let poll = 0; ; poll++) {
    await observe(snapshot);
    if (['succeeded', 'failed', 'interrupted'].includes(snapshot.status)) return snapshot;
    if (poll >= pollLimit) throw new EvaluationStop('poll_budget_exhausted', '조회 시간 한도입니다. 모델을 재실행하지 않고 같은 ID를 보존했습니다.');
    await pause(pollMs);
    snapshot = await inspect();
  }
}
