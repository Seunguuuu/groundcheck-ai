import {env} from 'cloudflare:workers';
import {verificationResponse} from '../../lib/verification';
export async function GET(request: Request) {
  const id=new URL(request.url).searchParams.get('id') ?? '';
  if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(id))
    return Response.json({error:'검증 ID가 올바르지 않습니다.'},{status:400});
  const backend=env.BACKEND_URL?.trim() || process.env.BACKEND_URL?.trim();
  if (!backend) return Response.json({error:'BACKEND_URL이 필요합니다.'},{status:503});
  try {
    const response=await fetch(`${backend.replace(/\/$/,'')}/verify/${id}`,{cache:'no-store',signal:AbortSignal.timeout(15000)});
    const data=await response.json();
    if (!response.ok) return Response.json({error:data.detail ?? '검수 복원 실패'},{status:response.status});
    return verificationResponse(data,'저장된 검증 · 재실행 없음');
  } catch {return Response.json({error:'검수 기록 서버에 연결하지 못했습니다.'},{status:503});}
}
