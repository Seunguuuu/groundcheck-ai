export type HumanNliLabel='supported'|'refuted'|'neutral'|'unreviewable'|null;
export type ObservedPair={id:string;input_sha256:string;premise:string;hypothesis:string;
  human_label:HumanNliLabel;category:string|null;reason:string};
export type ObservedReview={schema:'observed-review-A-v48';plan_sha256:string;dataset_role:string;
  reviewer_id:string;review_status:'in_progress'|'confirmed';pairs:ObservedPair[]};
const hash=/^[a-f0-9]{64}$/;
const labels=[null,'supported','refuted','neutral','unreviewable'];
const categories=[null,'unassigned','event','number','negation','classification'];
function obj(x:unknown):Record<string,unknown>{if(!x||typeof x!=='object'||Array.isArray(x))throw new Error('JSON 객체가 필요합니다.');return x as Record<string,unknown>;}

export function parseObservedReview(value:unknown):ObservedReview {
  const data=obj(value);
  if(typeof data.plan_sha256!=='string'||!hash.test(data.plan_sha256)||!Array.isArray(data.pairs)
      ||!data.pairs.length||data.pairs.length>1000)throw new Error('고정 계획 식별자와 입력쌍을 확인하세요.');
  const seen=new Set<string>();
  const pairs=data.pairs.map(v=>{
    const r=obj(v);
    if(typeof r.id!=='string'||!r.id||seen.has(r.id)||typeof r.input_sha256!=='string'||!hash.test(r.input_sha256)
        ||typeof r.premise!=='string'||typeof r.hypothesis!=='string'||!r.premise.trim()||!r.hypothesis.trim()
        ||r.premise.length>20000||r.hypothesis.length>5000)throw new Error('입력쌍 형식·중복을 확인하세요.');
    const label=r.human_label??null,category=r.category??null;
    if(!labels.includes(label as HumanNliLabel)||!categories.includes(category as string|null)
        ||r.reason!==undefined&&typeof r.reason!=='string')throw new Error('사람 판정·범주 형식을 확인하세요.');
    seen.add(r.id);
    return {id:r.id,input_sha256:r.input_sha256,premise:r.premise,hypothesis:r.hypothesis,
      human_label:label as HumanNliLabel,category:category as string|null,reason:(r.reason??'') as string};
  });
  const status=data.review_status??'in_progress';
  if(status!=='in_progress'&&status!=='confirmed')throw new Error('검수 상태 형식 오류');
  if(status==='confirmed'&&pairs.some(r=>r.human_label===null))throw new Error('미검수를 남기고 확정할 수 없습니다.');
  if(data.reviewer_id!==undefined&&typeof data.reviewer_id!=='string')throw new Error('A 식별자 형식 오류');
  if(status==='confirmed'&&typeof data.reviewer_id==='string'&&!data.reviewer_id.trim())throw new Error('A 식별자를 입력해야 확정할 수 있습니다.');
  return {schema:'observed-review-A-v48',plan_sha256:data.plan_sha256,
    dataset_role:typeof data.dataset_role==='string'?data.dataset_role:'development_error_analysis_not_holdout',
    reviewer_id:(data.reviewer_id??'A') as string,review_status:status,pairs};
}

export async function validateObservedHashes(pack:ObservedReview){
  for(const pair of pack.pairs){
    // Matches Python ensure_ascii=False json.dumps([premise, hypothesis]).
    const bytes=new TextEncoder().encode('['+JSON.stringify(pair.premise)+', '+JSON.stringify(pair.hypothesis)+']');
    const digest=await crypto.subtle.digest('SHA-256',bytes);
    const actual=[...new Uint8Array(digest)].map(x=>x.toString(16).padStart(2,'0')).join('');
    if(actual!==pair.input_sha256)throw new Error('원문 지문이 다른 입력쌍입니다: '+pair.id);
  }
  return pack;
}

export function observedProgress(pack:ObservedReview){return {
  total:pack.pairs.length,completed:pack.pairs.filter(r=>r.human_label!==null).length,
  unreviewable:pack.pairs.filter(r=>r.human_label==='unreviewable').length};}
