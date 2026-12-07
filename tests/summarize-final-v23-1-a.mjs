// Human assessment import only. No inference and no fabricated missing labels.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import {restoreSession,reviewSummary,reviewComplete,reviewMode} from '../app/lib/blindReview.ts';
import {reviewPatternSummary} from '../app/lib/reviewPatterns.ts';
const out='outputs/final-v23-1-100-20261026';
if(!process.argv[2])throw new Error('실제 A 검수 JSON 파일 경로를 지정하세요.');
const official=await restoreSession(JSON.parse(await fs.readFile(out+'/GroundCheck_A_v23_1_최종100문항_20261026.json')));
const bytes=await fs.readFile(process.argv[2]);
const session=await restoreSession(JSON.parse(bytes));
assert.equal(session.cases.length,100,'100개 질문이 모두 포함된 백업을 전달해 주세요.');
for(const c of session.cases)assert.equal(c.fingerprint,official.cases.find(x=>x.id===c.id)?.fingerprint,'입력 버전 불일치: 옛 답변 검수를 새 답변으로 옮길 수 없습니다.');
const summary=reviewSummary(session),patterns=reviewPatternSummary(session);
const locked=session.cases.filter(c=>session.reviews[c.id]?.lockedAt&&reviewComplete(c,session.reviews[c.id]));
const selected=official.cases.reduce((n,c)=>n+c.pairs.length,0);
const detailedPairs=locked.reduce((n,c)=>n+(reviewMode(session.reviews[c.id])==='detailed'?c.pairs.length:0),0);
const stats=rows=>({count:rows.length,appropriate:rows.filter(c=>session.reviews[c.id].adequacy==='appropriate').length,
  inappropriate:rows.filter(c=>session.reviews[c.id].adequacy==='inappropriate').length,
  unverifiable:rows.filter(c=>session.reviews[c.id].adequacy==='unverifiable').length});
const byStatus={};for(const status of ['completed','needs_review','no_claims'])byStatus[status]=stats(locked.filter(c=>c.originalStatus===status));
const classes=['supported','refuted','neutral'];
// Rows=model, columns=A. This is agreement with A, not independently established truth.
const classMetrics=classes.map(label=>{
  const tp=patterns.confusion[label]?.[label]??0;
  const modelTotal=classes.reduce((n,h)=>n+(patterns.confusion[label]?.[h]??0),0);
  const humanTotal=classes.reduce((n,m)=>n+(patterns.confusion[m]?.[label]??0),0);
  return {label,modelTotal,humanTotal,precision:modelTotal?tp/modelTotal:null,
    recall:humanTotal?tp/humanTotal:null,f1:modelTotal+humanTotal?2*tp/(modelTotal+humanTotal):null};
});
const full=summary.locked===100;
const report={createdAt:new Date().toISOString(),source:process.argv[2],sourceSHA256:crypto.createHash('sha256').update(bytes).digest('hex'),
  pipelineVersion:'question-first-v23-1-domainfix-20261026',complete100AnswerReview:full,
  summary,byStatus,patterns,classMetrics,
  macroF1AgainstA:classMetrics.every(c=>c.humanTotal>0)?classMetrics.reduce((n,c)=>n+c.f1,0)/3:null,
  NLICoverage:{plannedValidPairs:selected,lockedDetailedPairs:detailedPairs,notDetailedOrUnreviewedPairs:selected-detailedPairs,
    measuredPairs:summary.measuredPairs,humanUnreviewablePairs:summary.excludedPairs},
  apiCalls:0,independentHeldOut:false,reviewers:['A'],BReviewExists:false,
  warnings:[...(!full?['PARTIAL: 미검수·미확정 문항이 남아 전체 100건 최종 지표가 아닙니다.']:[]),
    'A 1인 개발 회귀 평가이며 독립 정답셋·다인 검수·일반 성능으로 보고할 수 없습니다.',
    'NLI 분모는 문항 100개가 아닌 실제 상세 검수한 원문–주장 쌍입니다. 미생성은 중립이 아닙니다.',
    '일치율·F1은 A 판단을 기준으로 한 비교이며 객관적 사실 정확도의 확정치가 아닙니다.']};
const file=out+'/A실제검수_집계_'+Date.now()+'.json';
await fs.writeFile(file,JSON.stringify(report,null,2),{flag:'wx'});
console.log(JSON.stringify({file,complete100AnswerReview:full,summary}));
