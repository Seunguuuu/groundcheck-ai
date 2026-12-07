// Offline projection. Keep every trace-verified model prediction, irrespective of label.
import {digest,newSession,blankReview,restoreSession} from '../../app/lib/blindReview.ts';
export async function buildFinalReview(rawCases){
  const cases=[],selection=[];
  for(const row of rawCases){
    const {fingerprint,...base}=row;
    const pairs=row.pairs.filter(p=>p.trace==='snapshot'&&p.prediction!==null);
    const reviewCase={...base,pairs};
    const derived={...reviewCase,fingerprint:await digest(JSON.stringify(reviewCase))};
    cases.push(derived);
    selection.push({id:row.id,rawCaseFingerprint:fingerprint,reviewFingerprint:derived.fingerprint,
      includedPairIds:pairs.map(p=>p.id),excludedPairs:row.pairs.filter(p=>!pairs.includes(p)).map(p=>({
        id:p.id,trace:p.trace,prediction:p.prediction,reason:p.prediction===null?'no_valid_model_prediction':'no_verified_input_snapshot'}))});
  }
  const session=newSession(cases);
  for(const c of cases)session.reviews[c.id]=blankReview(c.pairs.length?'detailed':'answer_only');
  await restoreSession(session);
  return {session,selection};
}
