/** Pure short-lived proxy: submission and status lookup, never a model fallback. */
import {UUID} from './verificationJobs.ts';

type Options = {backendUrl: string | undefined; fetcher?: typeof fetch;
  mapResult: (value: unknown, documentName: string, startedAt: number) => Promise<unknown>};
const states = ['queued', 'running', 'succeeded', 'failed', 'interrupted'];
function failure(message: string, status: number) {return Response.json({error: message}, {status, headers: {'cache-control': 'no-store'}});}

async function projectJob(response: Response, expectedId: string, options: Options) {
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const message = typeof data?.detail === 'string' ? data.detail : '검증 작업 서버가 요청을 처리하지 못했습니다.';
    return failure(message, [400, 404, 409, 413, 422, 429, 503].includes(response.status) ? response.status : 503);
  }
  if (!data || data.job_id !== expectedId || !states.includes(data.status)
      || typeof data.created_at !== 'string' || typeof data.updated_at !== 'string')
    return failure('작업 서버 응답이 요청 ID와 일치하지 않습니다. 재실행하지 말고 상태를 조회해 주세요.', 502);
  let result;
  if (data.status === 'succeeded') {
    if (!data.result || data.result.thread_id !== expectedId) return failure('작업 완료 결과 ID가 일치하지 않습니다.', 502);
    const startedAt = Date.parse(data.created_at);
    result = await options.mapResult(data.result, '저장된 검증 작업 · 재실행 없음', Number.isFinite(startedAt) ? startedAt : Date.now());
    // Reopening a saved job must not turn yesterday's 10-second run into a 24-hour run.
    const finishedAt = Date.parse(data.updated_at);
    if (result && typeof result === 'object' && !Array.isArray(result)
      && Number.isFinite(startedAt) && Number.isFinite(finishedAt) && finishedAt >= startedAt)
      result = {...result, elapsedMs: finishedAt - startedAt};
  }
  return Response.json({jobId: data.job_id, status: data.status, pipelineVersion: data.pipeline_version ?? null,
    createdAt: data.created_at, updatedAt: data.updated_at, reused: data.reused === true,
    ...(result !== undefined ? {result} : {}), ...(data.error ? {error: data.error} : {})},
    {status: response.status === 202 ? 202 : 200, headers: {'cache-control': 'no-store'}});
}

export async function submitJobProxy(request: Request, options: Options) {
  const id = request.headers.get('Idempotency-Key')?.toLowerCase() ?? '';
  if (!UUID.test(id)) return failure('Idempotency-Key에는 올바른 UUID 작업 ID가 필요합니다.', 400);
  let payload: Record<string, unknown>;
  try {payload = await request.json();} catch {return failure('올바른 JSON 요청을 보내 주세요.', 400);}
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)
      || ['question', 'documentText', 'documentName'].some(key => payload[key] !== undefined && typeof payload[key] !== 'string'))
    return failure('질문·문서·이름은 문자열이어야 합니다.', 400);
  const question = typeof payload.question === 'string' ? payload.question.trim() : '';
  const text = typeof payload.documentText === 'string' ? payload.documentText.trim() : '';
  const name = typeof payload.documentName === 'string' && payload.documentName.trim()
    ? payload.documentName.trim() : text ? '추가 참고 문서' : '질문 기반 외부 근거 검증';
  if (question.length < 2) return failure('질문을 두 글자 이상 입력해 주세요.', 400);
  if (question.length > 2000 || name.length > 500 || text.length > 2_000_000) return failure('질문·문서·이름의 허용 길이를 초과했습니다.', 413);
  if (!options.backendUrl) return failure('BACKEND_URL이 설정되지 않아 작업을 접수하지 않았습니다.', 503);
  try {
    const response = await (options.fetcher ?? fetch)(`${options.backendUrl.replace(/\/$/, '')}/verification-jobs`, {
      method: 'POST', headers: {'content-type': 'application/json', 'Idempotency-Key': id},
      body: JSON.stringify({question, document_text: text, document_name: name}), signal: AbortSignal.timeout(12_000)});
    return await projectJob(response, id, options);
  } catch {
    return failure('작업 접수 응답을 확인하지 못했습니다. 이미 접수됐을 수 있으니 같은 작업 ID의 상태만 조회해 주세요.', 503);
  }
}

export async function inspectJobProxy(idValue: string, options: Options) {
  const id = idValue.toLowerCase();
  if (!UUID.test(id)) return failure('작업 ID가 올바르지 않습니다.', 400);
  if (!options.backendUrl) return failure('BACKEND_URL이 설정되지 않아 작업 상태를 조회하지 못했습니다.', 503);
  try {
    const response = await (options.fetcher ?? fetch)(`${options.backendUrl.replace(/\/$/, '')}/verification-jobs/${id}`, {
      cache: 'no-store', signal: AbortSignal.timeout(10_000)});
    return await projectJob(response, id, options);
  } catch {return failure('기존 작업 상태에 연결하지 못했습니다. 새 실행 없이 상태 조회만 다시 시도해 주세요.', 503);}
}
