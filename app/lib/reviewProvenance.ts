import type {BlindSession} from './blindReview.ts';
import {reviewCatalog,latestRegisteredReviewId} from './reviewCatalog.generated.ts';

export type ReviewIdentityCatalog={id:string;label:string;pipelineVersion:string|null;caseCount:number;fingerprints:Record<string,string>};
export type ReviewProvenance={kind:'known'|'partial'|'ambiguous'|'mixed'|'unknown';label:string;
  cohortId:string|null;pipelineVersion:string|null;matchedCases:number;total:number;catalogCases:number|null;isLatestRegistered:boolean};

/** Match the entire input fingerprint, not a filename, same question, or answer alone. */
export function identifyReview(session:Pick<BlindSession,'cases'>,catalog:ReviewIdentityCatalog[]=reviewCatalog,
  latestId=latestRegisteredReviewId):ReviewProvenance {
  const total=session.cases.length;
  const matches=catalog.map(c=>({catalog:c,count:session.cases.filter(row=>c.fingerprints[row.id]===row.fingerprint).length}));
  const all=matches.filter(m=>total>0&&m.count===total);
  if(all.length===1){
    const c=all[0].catalog;
    return {kind:total===c.caseCount?'known':'partial',label:c.label,cohortId:c.id,pipelineVersion:c.pipelineVersion,
      matchedCases:total,total,catalogCases:c.caseCount,isLatestRegistered:c.id===latestId};
  }
  if(all.length>1)return {kind:'ambiguous',label:'미확인 · 여러 버전과 같은 부분 자료',cohortId:null,pipelineVersion:null,
    matchedCases:total,total,catalogCases:null,isLatestRegistered:false};
  const known=session.cases.filter(row=>catalog.some(c=>c.fingerprints[row.id]===row.fingerprint)).length;
  return {kind:known?'mixed':'unknown',label:known?'혼합·일부 미확인 자료':'미확인 검수 자료',cohortId:null,
    pipelineVersion:null,matchedCases:known,total,catalogCases:null,isLatestRegistered:false};
}

export function importVersionWarning(provenance:ReviewProvenance,runningVersion:string|null):string|null {
  if(!runningVersion)return `실행 서버 버전을 확인하지 못했습니다. 불러올 자료는 ${provenance.label}이며 서버 결과와 같은 버전이라고 추정하지 않습니다. 기존 판정을 자동 이전하지 않고 이 자료를 오프라인으로 검수할까요?`;
  if(provenance.kind==='unknown'||provenance.kind==='mixed'||provenance.kind==='ambiguous')
    return `${provenance.label}입니다. 파일명이나 현재 서버 버전으로 입력 버전을 추정하지 않습니다. 이 자료의 판정은 등록된 최신 검수셋 성능으로 자동 이전되지 않습니다. 확인한 자료로 검수를 계속할까요?`;
  if((!provenance.isLatestRegistered&&!provenance.pipelineVersion)||
      (runningVersion&&provenance.pipelineVersion&&runningVersion!==provenance.pipelineVersion))
    return `불러올 자료는 ${provenance.label}입니다.${runningVersion?` 실행 서버는 ${runningVersion}입니다.`:''} 검수 자료와 최신 서버의 결과는 서로 다를 수 있습니다. 원문과 기존 판정은 바꾸지 않고 이 자료를 불러올까요?`;
  if(!provenance.isLatestRegistered&&provenance.catalogCases!==null&&provenance.catalogCases<100)
    return `${provenance.label}은 총 ${provenance.catalogCases}문항의 선별 자료입니다. 등록된 최신 전체 100건 검수셋과 별개이며 전체 100건 성능으로 보고하지 않습니다. 이 선별 자료를 검수할까요?`;
  return null;
}

export function safePipelineVersion(value:unknown):string|null {
  return typeof value==='string'&&/^[A-Za-z0-9._:-]{1,120}$/.test(value)?value:null;
}
