import { env } from "cloudflare:workers";

export async function recordsResponse(request: Request, kind: "history" | "reports") {
  const backend = env.BACKEND_URL?.trim() || process.env.BACKEND_URL?.trim();
  if (!backend) return Response.json({error: "BACKEND_URL이 설정되지 않았습니다."}, {status: 503});
  const input = new URL(request.url);
  const id = kind === "history" ? input.searchParams.get("id") : null;
  if (id && !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(id)) {
    return Response.json({error: "잘못된 기록 ID입니다."}, {status: 400});
  }
  const target = new URL(`${backend.replace(/\/$/, "")}/${kind}${id ? `/${id}` : ""}`);
  if (!id) for (const key of kind === "history" ? ["limit", "offset", "status", "q"] : ["days"]) {
    const value = input.searchParams.get(key);
    if (value !== null && value !== "") target.searchParams.set(key, value);
  }
  try {
    const response = await fetch(target, {signal: AbortSignal.timeout(15_000), cache: "no-store"});
    const data = await response.json();
    return Response.json(response.ok ? data : {error: typeof data.detail === "string" ? data.detail : "조회 조건이 올바르지 않습니다."},
      {status: response.status, headers: {"Cache-Control": "no-store"}});
  } catch {
    return Response.json({error: "기록 서버에 연결하지 못했습니다. Docker와 백엔드를 확인해 주세요."}, {status: 503});
  }
}
