import { env } from "cloudflare:workers";

export async function POST(request: Request) {
  const backendUrl = env.BACKEND_URL?.trim() || process.env.BACKEND_URL?.trim();
  if (!backendUrl) return Response.json({error: "BACKEND_URL이 설정되지 않았습니다."}, {status: 503});
  const form = await request.formData().catch(() => null);
  const file = form?.get("file");
  if (!(file instanceof File)) return Response.json({error: "파일을 선택해 주세요."}, {status: 400});
  if (file.size > 10_000_000) return Response.json({error: "파일은 10MB 이하여야 합니다."}, {status: 413});
  if (!/\.(pdf|txt|md)$/i.test(file.name)) return Response.json({error: "PDF, TXT, MD만 지원합니다."}, {status: 415});
  try {
    const response = await fetch(`${backendUrl.replace(/\/$/, "")}/documents`, {
      method: "POST", body: form, signal: AbortSignal.timeout(60_000),
    });
    const data = await response.json();
    return response.ok ? Response.json(data) : Response.json({error: data.detail ?? "문서 추출 실패"}, {status: response.status});
  } catch {
    return Response.json({error: "문서 추출 서버에 연결하지 못했습니다."}, {status: 503});
  }
}
