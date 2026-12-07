// Offline import of explicit human A answers. Not NLI truth labels or a fresh benchmark.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
const root='outputs/recovery100-human-comparison-20261026';
const out='outputs/recovery100-human-final-20261026';
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const sourceBytes=await fs.readFile(root+'/추가검수_대상.md');
const text=sourceBytes.toString('utf8');
const comparisonBytes=await fs.readFile(root+'/100건_개선반영_사람검수_비교.json');
const comparison=JSON.parse(comparisonBytes);
const queue=new Map(comparison.cases.filter(c=>!c.comparableWithOldHumanReview).map(c=>[c.id,c]));
const imported=new Map();
const adequacyMap={'적절':'appropriate','부적절':'inappropriate','확인 불가':'unverifiable'};
const coverageMap={'충족':'full','부분 충족':'partial','미충족':'missing'};
for(const match of text.matchAll(/^## (R\d{3}) — ([^\r\n]+)\r?\n([\s\S]*?)(?=^## R\d{3}|$(?![\s\S]))/gm)){
 const [,id,question,body]=match,c=queue.get(id);assert(c,'unexpected ID '+id);assert(!imported.has(id),'duplicate '+id);
 assert.equal(question.trim(),c.question);
 const a=body.match(/^- 적절성[^\r\n]*:[ \t]*([^\r\n]*)/m)?.[1].trim();
 const v=body.match(/^- 질문 충족[^\r\n]*:[ \t]*([^\r\n]*)/m)?.[1].trim();
 const reason=body.match(/^- 이유\(선택\):[ \t]*([^\r\n]*)/m)?.[1].trim()??'';
 assert(adequacyMap[a],id+' missing adequacy');assert(coverageMap[v],id+' missing coverage');
 const displayed=body.match(/현재 답변:\r?\n\r?\n([\s\S]*?)(?=\r?\n\r?\n주의:|\r?\n\r?\n- 적절성)/)?.[1].trim();
 assert.equal(displayed,c.currentDeliveredText.trim(),'reviewed text changed '+id);
 imported.set(id,{reviewer:'A',mode:'answer_only',adequacy:adequacyMap[a],coverage:coverageMap[v],reason,
  source:root+'/추가검수_대상.md',sourceSHA256:sha(sourceBytes),
  explicitChatConfirmation:id==='R040'?'Human: 적절 충족':null,
  reviewedTextSHA256:sha(c.currentDeliveredText)});
}
assert.equal(imported.size,queue.size);assert.equal(imported.size,39);
const rows=comparison.cases.map(c=>({...c,finalHumanReview:c.comparableWithOldHumanReview?
 {...c.oldHumanReview,reviewer:'A',provenance:'unchanged_original_review_input'}:
 {...imported.get(c.id),provenance:'new_explicit_answer_review'},
 humanNliPairJudgments:[] }));
assert.equal(rows.length,100);
const counts=(values,key)=>values.reduce((a,v)=>(a[v[key]]=(a[v[key]]??0)+1,a),{});
function group(selected){
 const n=selected.length,a=selected.filter(c=>c.finalHumanReview.adequacy==='appropriate').length;
 return {total:n,adequacy:counts(selected.map(c=>c.finalHumanReview),'adequacy'),
  coverage:counts(selected.map(c=>c.finalHumanReview),'coverage'),
  humanAppropriatePercent:n?100*a/n:null};
}
const auto=group(rows.filter(c=>c.currentStatus==='completed'));
const pending=group(rows.filter(c=>c.currentStatus==='needs_review'));
const drafts=group(rows.filter(c=>c.deliveredKind==='unverified_draft'));
const allReview=group(rows.filter(c=>c.currentStatus!=='completed'));
const final={kind:'MIXED_VERSION_WORK_STATUS_SINGLE_REVIEWER_ANSWER_ASSESSMENT',
 dateKorea:'2026-10-26',reviewerCount:1,reviewer:'A',paidApiCalls:0,
 sourceHashes:{comparison:sha(comparisonBytes),humanMarkdown:sha(sourceBytes)},
 old100:comparison.previous,current100:{...comparison.current,human:group(rows)},
 groups:{automatic:auto,generatedNeedsReview:pending,unverifiedDraft:drafts,allNonAutomatic:allReview},
 differencePercentagePoints:{autoMinusGeneratedNeedsReview:auto.humanAppropriatePercent-pending.humanAppropriatePercent,
  autoMinusAllNonAutomatic:auto.humanAppropriatePercent-allReview.humanAppropriatePercent},
 matchedOriginalReviews:61,newExplicitReviews:39,humanNliAgreement:null,
 caveats:['Mixed pipeline versions, not same-version100 test.',
  'A answer adequacy, not objective factual accuracy or NLI label agreement.',
  'Review cards exposed system group and selected quality warnings; not fully blinded.',
  'Existing independent quality concerns remain even where A selected appropriate.',
  'No second reviewer or inter-rater agreement measured.'],cases:rows};
await fs.mkdir(out,{recursive:true});
await fs.writeFile(out+'/100건_A검수_최종비교.json',JSON.stringify(final,null,2));
await fs.writeFile(out+'/A_추가39건_작성본_보존.md',sourceBytes);
const pct=n=>n.toFixed(2).replace(/\.00$/,'');
const tableRow=(name,g)=>`| ${name} | ${g.total} | ${g.adequacy.appropriate??0} | ${g.adequacy.inappropriate??0} | ${g.adequacy.unverifiable??0} | ${pct(g.humanAppropriatePercent)}% |`;
const report=`# 복구 반영 100건 — A 검수 최종 비교\n\n`+
`작성일: 2026-10-26(한국). 추가 39건 작성과 R040의 명시적 ‘적절·충족’ 답변을 반영했다. `+
`기존 61건은 입력 지문이 동일한 원래 검수만 연결했다. 원본 판정·모델 답변·NLI 결과를 바꾸지 않았다. API 추가 사용 0회.\n\n`+
`## 1. 응답 생성 변화\n\n| 지표 | 기존 v23.1 | 복구 반영 혼합 버전 |\n|---|---:|---:|\n`+
`| 자동 검증 처리 | 43 | 66 |\n| 생성 후 검수 필요 | 18 | 23 |\n| 사실 답변 미생성 | 39 | 11 |\n`+
`| 사실 답변 생성 | 61% | 89% |\n\n`+
`사실 답변 생성은 28%p 증가. 남은 11건에는 미검증 보조 답변이 있으며 자동 검증 성공에 포함하지 않는다. `+
`보조 답변까지 포함한 텍스트 제공은 100건이지만 정확도 100%를 뜻하지 않는다.\n\n`+
`## 2. 사람 A 답변 평가\n\n| 그룹 | 문항 수 | 적절 | 부적절 | 확인 불가 | 적절률 |\n|---|---:|---:|---:|---:|---:|\n`+
`${tableRow('자동 검증 처리',auto)}\n${tableRow('생성 후 검수 필요',pending)}\n${tableRow('미검증 보조 답변',drafts)}\n${tableRow('전체',group(rows))}\n\n`+
`기존 A 평가는 적절 60·부적절 0·확인 불가 40건, 복구 반영 후에는 적절 ${group(rows).adequacy.appropriate??0}·부적절 ${group(rows).adequacy.inappropriate??0}·확인 불가 ${group(rows).adequacy.unverifiable??0}건이다. `+
`이는 같은 버전 전후 무작위 실험이 아니라, 같은 질문에 대한 여러 버전 복구 결과와 A의 시점별 답변 평가를 연결한 것이다.\n\n`+
`자동 검증 그룹과 생성 후 검수 필요 그룹의 A 적절률 차이는 **${pct(final.differencePercentagePoints.autoMinusGeneratedNeedsReview)}%p**다. `+
`보조 답변까지 모두 포함한 비자동 그룹은 ${allReview.adequacy.appropriate??0}/${allReview.total}건 적절(${pct(allReview.humanAppropriatePercent)}%)이며 자동 그룹과 차이는 **${pct(final.differencePercentagePoints.autoMinusAllNonAutomatic)}%p**다. `+
`그룹 구성을 명시하지 않고 두 수치를 혼용하지 않는다.\n\n`+
`## 3. 질문 충족\n\n전체 A 판정은 충족 ${group(rows).coverage.full??0}, 부분 충족 ${group(rows).coverage.partial??0}, 미충족 ${group(rows).coverage.missing??0}건이다. `+
`기존 R065는 확인 불가·부분 충족 판정을 유지한다. 추가 39건은 모두 적절·충족으로 작성됐다.\n\n`+
`## 4. 중요한 해석상의 제한\n\n`+
`- 99%라는 수치는 **검수자 A의 답변 적절률**이지 객관적 사실 정확도·할루시네이션 제거율이 아니다.\n`+
`- 현재 자료는 v23.1·v24·v25·v26·v29 혼합이다. 최신 v29 100건 성능이라고 발표하지 않는다.\n`+
`- 사람은 답변 수준을 평가했다. 동일 근거–주장 쌍에 대한 사람 지지·모순·중립 판정이 없어 사람–NLI 일치율은 미측정이다.\n`+
`- 검수자는 A 한 명이며 추가 검수 카드에는 시스템 그룹과 일부 품질 경고가 노출됐다. 독립 검수자 합의나 완전 블라인드 결과로 표현하지 않는다.\n`+
`- R014는 A가 적절로 평가했지만 기존 별도 품질점검의 부연 장소 오류 지적은 해소되지 않았다. R085 보조 답변의 추가 밝기 순위도 미검증이다. A 판정을 임의 변경하지 않고 별도 위험으로 유지한다.\n`+
`- R040도 사용자가 명시적으로 적절·충족이라고 판정했다. 이는 답변 속 모든 물리 설명의 외부 검증을 새로 수행했다는 뜻이 아니다.\n\n`+
`## 5. 발표에 사용할 문장\n\n`+
`“기존 미응답 사례를 단계적으로 복구해 사실 답변 생성 비율을 61%에서 89%로 높였습니다. 나머지 11건은 미검증 보조 답변으로 구분했습니다. `+
`검수자 A의 답변 적절성 평가는 전체 100건 중 99건이 적절이었지만, 여러 버전의 결과를 합친 단일 검수자 평가이며 객관적 정확도나 사람–NLI 일치율을 의미하지는 않습니다.”\n`;
await fs.writeFile(out+'/100건_A검수_최종비교보고서.md',report);
assert.equal(sha(await fs.readFile(root+'/추가검수_대상.md')),sha(sourceBytes));
assert.equal(sha(await fs.readFile(root+'/100건_개선반영_사람검수_비교.json')),sha(comparisonBytes));
console.log(JSON.stringify({human:group(rows),groups:final.groups,difference:final.differencePercentagePoints},null,2));
