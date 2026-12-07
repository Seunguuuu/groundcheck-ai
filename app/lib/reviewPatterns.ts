import {reviewComplete,reviewMode,digest,type BlindSession,type BlindCase} from './blindReview.ts';

// Descriptive multi-label question tags, NOT factual gold or causal diagnoses.
export function questionPatterns(question:string):string[] {
  const tags=[];
  if(/연도|어느 해|몇 년|창제|반포|가입|설립|출범|개통|발표|발사|착륙/.test(question))tags.push('사건·연도');
  if(/몇|얼마|개수|비트|바이트|퍼센트|속도|수치|온도|거리|높이|무게|길이/.test(question))tags.push('수치·단위');
  if(/아니|않|절대|반드시|모든|항상|만으로|만\s/.test(question))tags.push('부정·전칭·제한');
  if(/분류|포유류|어류|조류|위성|항성|행성|금속|액체|기체|섬유/.test(question))tags.push('분류·속성');
  return tags.length?tags:['기타'];
}

export async function selectDetailedCases(cases:BlindCase[],limit=30):Promise<string[]> {
  // Availability of actual raw input is required, but prediction LABELS are
  // deliberately never consulted. Round-robin overlapping question tags.
  const rows=await Promise.all(cases.filter(c=>c.pairs.some(p=>p.trace!=='unmeasured')).map(async c=>({
    id:c.id,tags:questionPatterns(c.question),key:await digest(c.id+'-review-sample-20261025')})));
  rows.sort((a,b)=>a.key.localeCompare(b.key));
  const tags=['사건·연도','수치·단위','부정·전칭·제한','분류·속성','기타'];
  const buckets=tags.map(tag=>rows.filter(r=>r.tags.includes(tag)).map(r=>r.id));
  const chosen=new Set<string>();let added=true;
  while(chosen.size<limit&&added){added=false;
    for(const bucket of buckets){while(bucket.length&&chosen.has(bucket[0]))bucket.shift();
      const id=bucket.shift();if(id){chosen.add(id);added=true;}if(chosen.size>=limit)break;}}
  return [...chosen];
}

export function reviewPatternSummary(session:BlindSession) {
  const groups:Record<string,{reviewedAnswers:number;inappropriateAnswers:number;unverifiableAnswers:number;
    reviewedCompleted:number;inappropriateCompleted:number;measuredPairs:number;disagreedPairs:number}>= {};
  const confusion:Record<string,Record<string,number>>={};
  const disagreements=[];
  for(const c of session.cases){const r=session.reviews[c.id];
    if(!r?.lockedAt||!reviewComplete(c,r))continue;
    const tags=questionPatterns(c.question);
    for(const tag of tags){const g=groups[tag]??={reviewedAnswers:0,inappropriateAnswers:0,unverifiableAnswers:0,
      reviewedCompleted:0,inappropriateCompleted:0,measuredPairs:0,disagreedPairs:0};
      g.reviewedAnswers++;if(r.adequacy==='inappropriate')g.inappropriateAnswers++;
      if(r.adequacy==='unverifiable')g.unverifiableAnswers++;
      if(c.originalStatus==='completed'){g.reviewedCompleted++;if(r.adequacy==='inappropriate')g.inappropriateCompleted++;}}
    if(reviewMode(r)!=='detailed')continue;
    for(const p of c.pairs){const h=r.pairs[p.id]?.label;
      if(!p.prediction||!h||h==='unreviewable')continue;
      const row=confusion[p.prediction]??={};row[h]=(row[h]??0)+1;
      for(const tag of tags){groups[tag].measuredPairs++;if(p.prediction!==h)groups[tag].disagreedPairs++;}
      if(p.prediction!==h)disagreements.push({caseId:c.id,pairId:p.id,question:c.question,
        premise:p.premise,hypothesis:p.hypothesis,model:p.prediction,human:h,
        humanReason:r.pairs[p.id].reason,source:p.source,url:p.url});
    }
  }
  return {groups:Object.fromEntries(Object.entries(groups).map(([tag,g])=>[tag,{...g,
    inappropriateAnswerRate:g.reviewedAnswers?g.inappropriateAnswers/g.reviewedAnswers:null,
    inappropriateCompletedRate:g.reviewedCompleted?g.inappropriateCompleted/g.reviewedCompleted:null,
    NLIDisagreementRate:g.measuredPairs?g.disagreedPairs/g.measuredPairs:null}])),confusion,disagreements,
    note:'A 1인 개발 회귀 검수. 질문 표현으로 추정한 다중 분류라 그룹 합계가 100을 넘을 수 있습니다. 불일치는 곧 모델의 객관적 오답이라는 뜻이 아니며, 원문·사건·범위의 재검토가 필요합니다.'};
}
