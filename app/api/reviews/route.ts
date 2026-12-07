import { env } from "cloudflare:workers";
import { verificationResponse } from "../../lib/verification";

export async function POST(request: Request) {
  const payload = await request.json().catch(() => null);
  if (!payload || typeof payload.runId !== "string" ||
      !/^[0-9a-f-]{36}$/i.test(payload.runId) ||
      !Array.isArray(payload.decisions) || !payload.decisions.length ||
      payload.decisions.some((item: {claim_id?: string; label?: string} | null) =>
        !item || typeof item.claim_id !== "string" ||
        !["supported", "refuted", "neutral"].includes(item.label ?? ""))) {
    return Response.json({ error: "모든 주장에 대한 검토 정보가 필요합니다." }, { status: 400 });
  }
  const backendUrl = env.BACKEND_URL?.trim() || process.env.BACKEND_URL?.trim();
  if (!backendUrl) return Response.json({error: "BACKEND_URL이 설정되지 않았습니다."}, {status: 503});
  try {
    const response = await fetch(`${backendUrl.replace(/\/$/, "")}/verify/${encodeURIComponent(payload.runId)}/review`, {
      method: "POST", headers: {"content-type": "application/json"},
      body: JSON.stringify({decisions: payload.decisions, expected_answer_version: payload.answerVersion}), signal: AbortSignal.timeout(30_000),
    });
    if (!response.ok) {
      const data = await response.json().catch(() => null);
      return Response.json({error: data?.detail ?? "검토 반영 실패"}, {status: response.status});
    }
    return verificationResponse(await response.json());
  } catch {
    return Response.json({error: "검토 서버에 연결하지 못했습니다. 서버 상태를 확인해 주세요."}, {status: 503});
  }
}
