import {env} from 'cloudflare:workers';

const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const versionPattern = /^[0-9a-f]{64}$/i;
const headers = {'Cache-Control': 'no-store'};

/** Retry storage of one existing answer snapshot; never run verification again. */
export async function POST(request: Request) {
  const payload = await request.json().catch(() => null);
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)
      || typeof payload.runId !== 'string' || !uuidPattern.test(payload.runId)
      || (payload.answerVersion !== undefined &&
        (typeof payload.answerVersion !== 'string' || !versionPattern.test(payload.answerVersion)))) {
    return Response.json({error: '검증 ID 또는 답변 버전이 올바르지 않습니다.'}, {status: 400, headers});
  }
  const backend = env.BACKEND_URL?.trim() || process.env.BACKEND_URL?.trim();
  if (!backend) return Response.json({error: 'BACKEND_URL이 설정되지 않아 DB 저장만 재시도할 수 없습니다.'}, {status: 503, headers});
  try {
    const response = await fetch(`${backend.replace(/\/$/, '')}/verify/${encodeURIComponent(payload.runId)}/persist`, {
      method: 'POST', headers: {'content-type': 'application/json'}, cache: 'no-store',
      body: JSON.stringify({expected_answer_version: payload.answerVersion}),
      signal: AbortSignal.timeout(15_000),
    });
    const data = await response.json().catch(() => null);
    if (!response.ok) return Response.json({error: typeof data?.detail === 'string'
      ? data.detail.slice(0, 500) : 'DB 저장 재시도를 완료하지 못했습니다. 같은 질문을 다시 실행하지 말고 저장 상태를 확인해 주세요.'},
      {status: response.status, headers});
    const persistence = data?.persistence;
    if (typeof data?.thread_id !== 'string' || data.thread_id.toLowerCase() !== payload.runId.toLowerCase()
        || typeof data.persisted !== 'boolean' || !persistence || typeof persistence !== 'object'
        || !['saved', 'failed', 'disabled'].includes(persistence.status)
        || typeof persistence.retryable !== 'boolean' || typeof persistence.message !== 'string'
        || data.persisted !== (persistence.status === 'saved')) {
      return Response.json({error: 'DB 저장 결과를 확인할 수 없습니다. 같은 질문을 다시 실행하지 말고 동일 검증 ID로 DB 저장만 다시 시도해 주세요.'},
        {status: 502, headers});
    }
    // Only persistence fields leave this proxy; no answer or human labels can be replaced.
    return Response.json({runId: data.thread_id, persisted: data.persisted,
      persistence: {status: persistence.status, retryable: persistence.retryable, message: persistence.message}}, {headers});
  } catch {
    return Response.json({error: 'DB 저장 응답을 확인하지 못했습니다. 서버에는 이미 저장됐을 수도 있습니다. 같은 질문을 다시 실행하지 말고 동일 검증 ID의 ‘DB 저장만 다시 시도’를 사용해 주세요. 모델·검색 API는 다시 호출하지 않습니다.'},
      {status: 503, headers});
  }
}
