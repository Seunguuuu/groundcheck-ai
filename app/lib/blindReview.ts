import {normalizeSavedReviewLog,draftReviewDelivery,validReviewDelivery,type ReviewDelivery} from './reviewLogInput.ts';

export type RelationLabel = 'supported' | 'refuted' | 'neutral';
export type PairChoice = RelationLabel | 'unreviewable' | '';
export type BlindPair = {id:string; premise:string; hypothesis:string; source:string; url:string;
  prediction:RelationLabel|null; trace:'snapshot'|'legacy_order'|'unmeasured'};
export type BlindCase = {id:string; question:string; answer:string; evidence:{text:string;source:string;url:string}[];
  pairs:BlindPair[]; originalStatus:string; fingerprint:string; delivery?:ReviewDelivery};
export type AReview = {adequacy:''|'appropriate'|'inappropriate'|'unverifiable';
  mode?:'answer_only'|'detailed';
  coverage:''|'full'|'partial'|'missing'; reason:string;
  pairs:Record<string,{label:PairChoice;reason:string}>; lockedAt?:string; revealedAt?:string};
export type BlindSession = {schema:'groundcheck-a-blind-v1'; reviewer:'A'; createdAt:string;
  datasetUse:'development_regression'; cases:BlindCase[]; reviews:Record<string,AReview>};
type Obj = Record<string,unknown>;
const object = (x:unknown):Obj => x && typeof x==='object' && !Array.isArray(x) ? x as Obj : {};
const list = (x:unknown):unknown[] => Array.isArray(x) ? x : [];
const str = (x:unknown):string => typeof x==='string' ? x : '';
const labels = ['supported','refuted','neutral'];
const reserved = new Set(['__proto__','constructor','prototype']);
export async function digest(value:string):Promise<string> {
  const bytes=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(value));
  return Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,'0')).join('');
}
function prediction(x:unknown):RelationLabel|null {
  const p=object(x), probs=object(p.probabilities);
  if (!str(p.model) || !labels.includes(str(p.label)) || p.requires_review || p.input_limit_exceeded) return null;
  const values=labels.map(k=>probs[k]);
  return values.every(v=>typeof v==='number' && Number.isFinite(v) && v>=0 && v<=1)
    && Math.abs((values as number[]).reduce((a,b)=>a+b,0)-1)<.001 ? p.label as RelationLabel : null;
}
async function validSnapshot(x:Obj,premise:string,hypothesis:string) {
  return x.trace_version===1 && x.premise===premise && x.hypothesis===hypothesis
    && x.premise_sha256===await digest(premise) && x.hypothesis_sha256===await digest(hypothesis)
    // Python json.dumps(ensure_ascii=False) uses a comma followed by a space.
    && x.input_sha256===await digest(`[${JSON.stringify(premise)}, ${JSON.stringify(hypothesis)}]`);
}
// Missing mode denotes the original detailed workflow; preserve old backups.
export function reviewMode(r:AReview):'answer_only'|'detailed' {return r.mode??'detailed';}
export function blankReview(mode:'answer_only'|'detailed'='answer_only'):AReview {return {mode,adequacy:'',coverage:'',reason:'',pairs:{}};}
export function reviewComplete(row:BlindCase,r:AReview):boolean {
  if(row.delivery?.kind==='unverified_draft' && reviewMode(r)!=='answer_only')return false;
  return ['appropriate','inappropriate','unverifiable'].includes(r.adequacy)
    && ['full','partial','missing'].includes(r.coverage)
    && (reviewMode(r)==='answer_only' || row.pairs.every(p=>[...labels,'unreviewable'].includes(r.pairs[p.id]?.label)
      && r.pairs[p.id].reason.trim().length>=3));
}
export async function parseSavedCases(values:unknown[]):Promise<BlindCase[]> {
  const expanded=values.flatMap(v=>Array.isArray(v)?v:Array.isArray(object(v).cases)?object(v).cases as unknown[]:[v]);
  if (!expanded.length || expanded.length>100) throw new Error('실행 로그는 1~100건을 선택해 주세요.');
  const rows:BlindCase[]=[]; const ids=new Set<string>();
  for (const value of expanded) {
    const saved=normalizeSavedReviewLog(value), result=object(saved.result);
    const id=str(saved.id)||str(result.thread_id), question=str(saved.question)||str(result.question);
    if (!id || reserved.has(id) || ids.has(id) || !question || typeof result.answer!=='string' || (saved.httpStatus!==undefined && saved.httpStatus!==200))
      throw new Error('중복 ID, 미실행 또는 형식이 다른 로그가 있습니다. 원본 실행 JSON을 확인해 주세요.');
    ids.add(id);
    const evidence:BlindCase['evidence']=[], pairs:BlindPair[]=[];
    const addEvidence=(e:Obj)=>{if (str(e.text) && !evidence.some(x=>x.text===e.text && x.source===str(e.source)))
      evidence.push({text:str(e.text),source:str(e.source),url:str(e.source_url)});};
    list(result.question_evidence).forEach(e=>addEvidence(object(e)));
    for (const [vi,v] of list(result.verdicts).entries()) {
      const verdict=object(v), hypothesis=str(verdict.claim), checks=list(verdict.relation_checks).map(object);
      let items=list(verdict.comparison_items).map(object);
      if (!items.length && str(object(verdict.evidence).text)) items=[{evidence:verdict.evidence}];
      const ordered=items.length===checks.length && items.every((item,i)=>{
        const e=object(item.evidence);return e.id===checks[i].evidence_id && (!checks[i].source || checks[i].source===e.source);
      });
      for (const [ei,item] of items.entries()) {
        const e=object(item.evidence), premise=str(e.text);
        if (!premise || !hypothesis) continue;
        addEvidence(e); let raw:unknown=null; let trace:BlindPair['trace']='unmeasured';
        if (checks.some(c=>'input_snapshot' in c)) {
          const matches=[];
          for (const check of checks) if (check.evidence_id===e.id && check.source===e.source
              && await validSnapshot(object(check.input_snapshot),premise,hypothesis)) matches.push(check);
          if (matches.length===1) {raw=matches[0].raw_prediction;trace='snapshot';}
        } else if (ordered) {raw=checks[ei].raw_prediction;trace='legacy_order';}
        const pred=verdict.verification_method==='insufficient_evidence' ? null : prediction(raw);
        pairs.push({id:`${vi}:${ei}`,premise,hypothesis,source:str(e.source),url:str(e.source_url),
          prediction:pred,trace:pred ? trace:'unmeasured'});
      }
    }
    const delivery=draftReviewDelivery(result);
    const base={id,question,answer:delivery?delivery.referenceDraft.text:result.answer,evidence,
      pairs:delivery?[]:pairs,originalStatus:str(result.status),...(delivery?{delivery}:{})};
    rows.push({...base,fingerprint:await digest(JSON.stringify(base))});
  }
  return rows;
}
export function newSession(cases:BlindCase[]):BlindSession {
  return {schema:'groundcheck-a-blind-v1',reviewer:'A',datasetUse:'development_regression',createdAt:new Date().toISOString(),cases,reviews:{}};
}
export function draftReviewProgress(session:BlindSession) {
  const readyIds:string[]=[],incompleteIds:string[]=[];let locked=0;
  for(const row of session.cases){
    const review=session.reviews[row.id];
    if(review?.lockedAt){locked++;continue;}
    if(review&&reviewComplete(row,review))readyIds.push(row.id);
    else incompleteIds.push(row.id);
  }
  return {readyIds,incompleteIds,locked};
}
/** Only lock explicitly completed drafts. Never fill labels or reveal predictions. */
export function confirmCompleteReviews(session:BlindSession,at=new Date().toISOString()):BlindSession {
  if(!Number.isFinite(Date.parse(at)))throw new Error('확정 시각 형식 오류');
  const {readyIds}=draftReviewProgress(session);
  if(!readyIds.length)return session;
  const reviews={...session.reviews};
  for(const id of readyIds)reviews[id]={...reviews[id],lockedAt:at};
  return {...session,reviews};
}
export function nextUnreviewedIndex(session:BlindSession,current:number):number {
  for(let offset=1;offset<session.cases.length;offset++){
    const index=(current+offset)%session.cases.length;
    if(!session.reviews[session.cases[index].id]?.lockedAt)return index;
  }
  return -1;
}
export async function restoreSession(value:unknown):Promise<BlindSession> {
  const s=object(value);
  if (s.schema!=='groundcheck-a-blind-v1' || s.reviewer!=='A' || s.datasetUse!=='development_regression' || !Array.isArray(s.cases)
      || !s.cases.length || s.cases.length>100 || !str(s.createdAt)) throw new Error('A 검수 저장 파일 형식이 아닙니다.');
  const ids=new Set<string>(); const reviews=object(s.reviews);
  for (const input of s.cases) {
    const c=object(input), {fingerprint,...base}=c;
    if (!str(c.id) || reserved.has(str(c.id)) || ids.has(str(c.id)) || typeof c.question!=='string' || typeof c.answer!=='string'
        || !Array.isArray(c.pairs) || !Array.isArray(c.evidence) || fingerprint!==await digest(JSON.stringify(base)))
      throw new Error('저장된 입력 원문 또는 버전이 일치하지 않습니다.');
    ids.add(str(c.id));
    if('delivery' in c && !validReviewDelivery(c.delivery,c.answer,str(c.originalStatus),c.pairs as unknown[]))
      throw new Error('검수 대상 보조 답변·응답 유형·원문이 일치하지 않습니다. 미검증 답변을 NLI 검증 결과로 바꾸지 마세요.');
    const pairIds=new Set<string>();
    for (const p of c.pairs) {if (!p || !str(p.id) || reserved.has(p.id) || pairIds.has(p.id) || typeof p.premise!=='string' || typeof p.hypothesis!=='string'
      || typeof p.source!=='string' || typeof p.url!=='string'
      || ![null,...labels].includes(p.prediction) || !['snapshot','legacy_order','unmeasured'].includes(p.trace))
      throw new Error('저장된 비교 쌍 형식 오류');
      pairIds.add(p.id);
    }
    for(const e of c.evidence) if (!e || typeof e.text!=='string' || typeof e.source!=='string' || typeof e.url!=='string')
      throw new Error('저장된 근거 형식 오류');
    const r=reviews[str(c.id)];
    if (r!==undefined) {
      const review=object(r);
      if(review.mode!==undefined && !['answer_only','detailed'].includes(str(review.mode)))throw new Error('검수 방식 형식 오류');
      if(c.delivery && reviewMode(review as AReview)!=='answer_only')
        throw new Error('미검증 보조 답변은 답변 수준 검수만 가능합니다. NLI 상세 판정으로 기록할 수 없습니다.');
      if (!['','appropriate','inappropriate','unverifiable'].includes(str(review.adequacy))
          || !['','full','partial','missing'].includes(str(review.coverage)) || typeof review.reason!=='string'
          || !review.pairs || typeof review.pairs!=='object') throw new Error('검수 초안 형식 오류');
      for (const p of Object.values(object(review.pairs))) {
        const decision=object(p);
        if (!['',...labels,'unreviewable'].includes(str(decision.label)) || typeof decision.reason!=='string') throw new Error('검수 라벨 형식 오류');
      }
      if(Object.keys(object(review.pairs)).some(id=>!pairIds.has(id)))throw new Error('다른 입력 쌍의 검수가 섞여 있습니다.');
      if ((review.lockedAt && (!str(review.lockedAt) || !reviewComplete(input,review as AReview)))
          || (review.revealedAt && (!review.lockedAt || reviewMode(review as AReview)!=='detailed'))) throw new Error('확정·공개 상태가 올바르지 않습니다.');
      for(const key of ['lockedAt','revealedAt']) if(review[key] && !Number.isFinite(Date.parse(str(review[key]))))throw new Error('확정 시각 형식 오류');
    }
  }
  if (Object.keys(reviews).some(id=>!ids.has(id))) throw new Error('다른 실행의 검수 기록이 섞여 있습니다.');
  return s as BlindSession;
}
export function reviewSummary(s:BlindSession) {
  const locked=s.cases.filter(c=>s.reviews[c.id]?.lockedAt && reviewComplete(c,s.reviews[c.id]));
  const detailed=locked.filter(c=>reviewMode(s.reviews[c.id])==='detailed');
  let measured=0, agreed=0, excluded=0;
  for (const c of detailed) for (const p of c.pairs) {
    const label=s.reviews[c.id].pairs[p.id].label;
    if (!p.prediction || label==='unreviewable') {excluded++;continue;}
    measured++; if (p.prediction===label) agreed++;
  }
  const completed=locked.filter(c=>c.originalStatus==='completed');
  return {planned:s.cases.length,locked:locked.length,unreviewed:s.cases.length-locked.length,
    answerOnly:locked.length-detailed.length,detailedCases:detailed.length,
    appropriateAnswers:locked.filter(c=>s.reviews[c.id].adequacy==='appropriate').length,
    inappropriateAnswers:locked.filter(c=>s.reviews[c.id].adequacy==='inappropriate').length,
    unverifiableAnswers:locked.filter(c=>s.reviews[c.id].adequacy==='unverifiable').length,
    fullCoverage:locked.filter(c=>s.reviews[c.id].coverage==='full').length,
    notDetailedCases:s.cases.length-detailed.length,
    measuredPairs:measured,agreedPairs:agreed,excludedPairs:excluded,agreement:measured?agreed/measured:null,
    reviewedCompleted:completed.length,appropriateCompleted:completed.filter(c=>s.reviews[c.id].adequacy==='appropriate').length,
    note:'A 1인 개발 회귀 검수. 답변 평가는 확정 문항 기준, NLI 일치율은 상세 검수를 완료한 표본의 비교 쌍 기준입니다. 전체 100건의 NLI 정확도나 독립 평가 성능이 아닙니다.'};
}

/** Explicit union only: never resolve contradictory judgments by timestamp. */
export function mergeSessions(sessions:BlindSession[]):BlindSession {
  if(!sessions.length)throw new Error('합칠 검수 파일이 없습니다.');
  // A single validated import is not a merge: retain its provenance and order.
  if(sessions.length===1)return sessions[0];
  const cases=new Map<string,BlindCase>(),reviews:Record<string,AReview>={};
  for(const s of sessions) for(const c of s.cases){
    const previous=cases.get(c.id);
    if(previous && previous.fingerprint!==c.fingerprint)throw new Error(`${c.id}: 입력 버전이 달라 합칠 수 없습니다.`);
    cases.set(c.id,c);
    const incoming=s.reviews[c.id],existing=reviews[c.id];
    if(incoming && existing && JSON.stringify(incoming)!==JSON.stringify(existing))throw new Error(`${c.id}: 서로 다른 검수 기록입니다. 자동 덮어쓰기를 하지 않았습니다.`);
    if(incoming)reviews[c.id]=incoming;
  }
  if(cases.size>100)throw new Error('최대 100문항까지 합칠 수 있습니다.');
  return {...newSession([...cases.values()].sort((a,b)=>a.id.localeCompare(b.id,undefined,{numeric:true}))),reviews};
}
