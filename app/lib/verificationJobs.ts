/** Browser-side durable-job protocol. GET polling never creates or retries a job. */
export const ACTIVE_JOB_KEY = 'groundcheck-active-verification-job-v1';
export const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export type VerificationPayload = {question: string; documentName: string; documentText: string};
export type VerificationInputIssue = {field: keyof VerificationPayload; message: string};
export type ActiveVerificationJob = {
  schema: typeof ACTIVE_JOB_KEY; jobId: string; question: string; documentName: string; submittedAt: number;
};
export type JobStatus = 'queued' | 'running' | 'succeeded' | 'failed' | 'interrupted';
export type JobSnapshot<T> = {
  jobId: string; status: JobStatus; pipelineVersion: string | null;
  createdAt: string; updatedAt: string; reused?: boolean; result?: T;
  error?: {code: string; message: string};
};
export type JobStorage = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>;
const statuses: string[] = ['queued', 'running', 'succeeded', 'failed', 'interrupted'];
const resultStatuses = ['completed', 'needs_review', 'no_claims', 'abstained'];

export function validateVerificationInput(payload: VerificationPayload): VerificationInputIssue | null {
  if (payload.question.trim().length < 2 || payload.question.length > 2000)
    return {field: 'question', message: '질문은 2~2000자로 입력해 주세요.'};
  if (payload.documentName.length > 500)
    return {field: 'documentName', message: '문서 이름은 500자 이내로 입력해 주세요.'};
  if (payload.documentText.length > 2_000_000)
    return {field: 'documentText', message: '문서는 200만 자 이내로 입력해 주세요.'};
  return null;
}

export function parseActiveJob(value: unknown): ActiveVerificationJob {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('작업 복구 정보가 올바르지 않습니다.');
  const row = value as Record<string, unknown>;
  if (row.schema !== ACTIVE_JOB_KEY || typeof row.jobId !== 'string' || !UUID.test(row.jobId)
      || typeof row.question !== 'string' || row.question.trim().length < 2 || row.question.length > 2000
      || typeof row.documentName !== 'string' || row.documentName.length > 500
      || typeof row.submittedAt !== 'number' || !Number.isFinite(row.submittedAt) || row.submittedAt <= 0)
    throw new Error('작업 복구 정보가 올바르지 않습니다. 기존 정보를 자동 삭제하지 않았습니다.');
  return {schema: ACTIVE_JOB_KEY, jobId: row.jobId.toLowerCase(), question: row.question,
    documentName: row.documentName, submittedAt: row.submittedAt};
}

export function readActiveJob(storage: JobStorage): ActiveVerificationJob | null {
  const raw = storage.getItem(ACTIVE_JOB_KEY);
  return raw === null ? null : parseActiveJob(JSON.parse(raw));
}

export function rememberActiveJob(storage: JobStorage, job: ActiveVerificationJob) {
  const value = parseActiveJob(job);
  storage.setItem(ACTIVE_JOB_KEY, JSON.stringify(value));
  // Do not dispatch a paid request unless the recovery ID is actually retained.
  if (readActiveJob(storage)?.jobId !== value.jobId) throw new Error('작업 ID를 브라우저에 보관하지 못했습니다. 검증 요청을 보내지 않았습니다.');
}

export function forgetActiveJob(storage: JobStorage, expectedId: string) {
  if (readActiveJob(storage)?.jobId === expectedId) storage.removeItem(ACTIVE_JOB_KEY);
}

export class JobRequestError extends Error {
  readonly status: number | null;
  constructor(message: string, status: number | null = null) {super(message); this.status = status; this.name = 'JobRequestError';}
}

export function validateJobSnapshot<T>(value: unknown, expectedId: string): JobSnapshot<T> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new JobRequestError('작업 상태 응답이 올바르지 않습니다.');
  const row = value as Record<string, unknown>;
  if (row.jobId !== expectedId || !statuses.includes(String(row.status))
      || !(row.pipelineVersion === null || typeof row.pipelineVersion === 'string')
      || typeof row.createdAt !== 'string' || !Number.isFinite(Date.parse(row.createdAt))
      || typeof row.updatedAt !== 'string' || !Number.isFinite(Date.parse(row.updatedAt)))
    throw new JobRequestError('다른 작업이거나 작업 상태 응답이 올바르지 않습니다. 새 실행은 하지 않았습니다.');
  if (row.status === 'succeeded') {
    const result = row.result as Record<string, unknown> | undefined;
    if (!result || result.runId !== expectedId || typeof result.answer !== 'string'
        || !resultStatuses.includes(String(result.status)) || !Array.isArray(result.claims))
      throw new JobRequestError('완료 결과가 현재 작업과 일치하지 않습니다. 새 실행은 하지 않았습니다.');
  } else if (row.result !== undefined && row.result !== null) {
    throw new JobRequestError('완료되지 않은 작업에 결과가 포함되어 있습니다.');
  }
  if (row.error !== undefined && row.error !== null) {
    const detail = row.error as Record<string, unknown>;
    if (typeof detail.code !== 'string' || typeof detail.message !== 'string')
      throw new JobRequestError('작업 오류 응답 형식이 올바르지 않습니다.');
  }
  return row as unknown as JobSnapshot<T>;
}

async function jobResponse<T>(response: Response, expectedId: string): Promise<JobSnapshot<T>> {
  const value = await response.json().catch(() => null);
  if (!response.ok) throw new JobRequestError(typeof value?.error === 'string' ? value.error : '작업 서버 응답을 확인하지 못했습니다.', response.status);
  return validateJobSnapshot<T>(value, expectedId);
}

export async function submitVerificationJob<T>(jobId: string, payload: VerificationPayload,
    fetcher: typeof fetch = fetch): Promise<JobSnapshot<T>> {
  if (!UUID.test(jobId)) throw new JobRequestError('작업 ID가 올바르지 않습니다.');
  // Exactly one POST. Transport failure is ambiguous and must be followed by GET.
  const response = await fetcher('/api/verification-jobs', {method: 'POST',
    headers: {'content-type': 'application/json', 'Idempotency-Key': jobId},
    body: JSON.stringify(payload), signal: AbortSignal.timeout(15_000)});
  return jobResponse<T>(response, jobId);
}

export async function inspectVerificationJob<T>(jobId: string, signal?: AbortSignal,
    fetcher: typeof fetch = fetch): Promise<JobSnapshot<T>> {
  if (!UUID.test(jobId)) throw new JobRequestError('작업 ID가 올바르지 않습니다.');
  const response = await fetcher(`/api/verification-jobs/${encodeURIComponent(jobId)}`, {
    cache: 'no-store', signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(12_000)]) : AbortSignal.timeout(12_000)});
  return jobResponse<T>(response, jobId);
}

export function waitForJobPoll(signal: AbortSignal, delay = 2000): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) return reject(new DOMException('조회 취소', 'AbortError'));
    const timer = setTimeout(() => {signal.removeEventListener('abort', abort); resolve();}, delay);
    function abort() {clearTimeout(timer); signal.removeEventListener('abort', abort); reject(new DOMException('조회 취소', 'AbortError'));}
    signal.addEventListener('abort', abort, {once: true});
  });
}
