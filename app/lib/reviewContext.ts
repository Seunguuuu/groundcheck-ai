import {safePipelineVersion} from './reviewProvenance.ts';

/** Read-only local proxy. Never forwards provider configuration, keys or health details. */
export async function reviewContextResponse(backend:string|undefined,fetcher:typeof fetch=fetch):Promise<Response> {
  const headers={'Cache-Control':'no-store'};
  if(!backend?.trim())return Response.json({pipeline_version:null},{status:503,headers});
  try{
    const response=await fetcher(backend.trim().replace(/\/$/,'')+'/health',{
      method:'GET',signal:AbortSignal.timeout(8_000),cache:'no-store'});
    const body=await response.json();
    const version=response.ok?safePipelineVersion(body?.pipeline_version):null;
    return Response.json({pipeline_version:version},{status:version?200:503,headers});
  }catch{return Response.json({pipeline_version:null},{status:503,headers});}
}
