import {readFile} from 'node:fs/promises';
import {resolve} from 'node:path';
import {createHash} from 'node:crypto';

const sets:Record<string,string>={
  observed32:'outputs/v46-structured-20261107/nli-diagnostics-final/frozen-plan.json',
  controls8:'outputs/v48-classification-20261107/controls/frozen-plan.json',
};
function sorted(value:unknown):unknown {
  if(Array.isArray(value))return value.map(sorted);
  if(value&&typeof value==='object')return Object.fromEntries(Object.entries(value).sort(([a],[b])=>a<b?-1:a>b?1:0).map(([k,v])=>[k,sorted(v)]));
  return value;
}
export async function GET(request:Request){
  const id=new URL(request.url).searchParams.get('set')??'observed32';
  if(!Object.prototype.hasOwnProperty.call(sets,id))return Response.json({error:'unknown_set'},{status:400});
  try{
    const plan=JSON.parse(await readFile(resolve(process.cwd(),sets[id]),'utf8'));
    const {plan_sha256,...body}=plan;
    if(plan.schema!=='observed-nli-diagnostics-v46'||createHash('sha256').update(JSON.stringify(sorted(body))).digest('hex')!==plan_sha256)throw new Error('fingerprint');
    if(!Array.isArray(plan.pairs)||plan.pairs.length!==(id==='observed32'?32:8))throw new Error('pair_count');
    return Response.json({schema:'observed-review-A-v48',plan_sha256,dataset_role:plan.dataset_role,
      reviewer_id:'A',review_status:'in_progress',pairs:plan.pairs.map((r:{id:string;input_snapshot:{input_sha256:string;premise:string;hypothesis:string};category?:string})=>({
        id:r.id,input_sha256:r.input_snapshot.input_sha256,premise:r.input_snapshot.premise,
        hypothesis:r.input_snapshot.hypothesis,human_label:null,category:r.category??null,reason:'',
      }))},{headers:{'Cache-Control':'no-store'}});
  }catch{return Response.json({error:'review_set_unavailable'},{status:503,headers:{'Cache-Control':'no-store'}});}
}
