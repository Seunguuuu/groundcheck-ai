// Actual A review comparison only. No API calls or label transfer between versions.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import {restoreSession,reviewSummary,reviewComplete,reviewMode} from '../app/lib/blindReview.ts';
import {reviewPatternSummary} from '../app/lib/reviewPatterns.ts';
const out='outputs/review-A-v23-1-upload5-20261026';
const input='C:/Users/doris/Downloads/groundcheck-A-blind-review (5).json';
const oldFile='outputs/review-A-20261025-upload3/A_첨부원본_보존.json';
const officialFile='outputs/final-v23-1-100-20261026/GroundCheck_A_v23_1_최종100문항_20261026.json';
const read=async p=>JSON.parse(await fs.readFile(p,'utf8'));
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const sourceBytes=await fs.readFile(input),oldBytes=await fs.readFile(oldFile);
const uploaded=await restoreSession(JSON.parse(sourceBytes)),old=await restoreSession(JSON.parse(oldBytes));
const official=await restoreSession(await read(officialFile));
assert.equal(uploaded.cases.length,100);assert.equal(old.cases.length,100);
const oldReport=await read('outputs/review-A-20261025-upload3/A_검수결과_버전대조.json');
assert.equal(sha(oldBytes),oldReport.checks.sourceSHA256);
for(const c of uploaded.cases){
  assert.equal(c.fingerprint,official.cases.find(x=>x.id===c.id)?.fingerprint,'New review must match final v23.1 inputs');
  assert.equal(c.question,old.cases.find(x=>x.id===c.id)?.question,'Align on exact question, not position');
  assert.ok(uploaded.reviews[c.id]?.lockedAt&&reviewComplete(c,uploaded.reviews[c.id]));
}
const corrected=structuredClone(uploaded),before=structuredClone(corrected.reviews.R085);
assert.equal(before.adequacy,'appropriate');assert.equal(before.coverage,'full');
// Direct human correction authorized in this chat. Never silently infer it.
const correctedAt=new Date().toISOString();
corrected.reviews.R085={...before,adequacy:'unverifiable',coverage:'missing',lockedAt:correctedAt};
await restoreSession(corrected);
const corrections=[{id:'R085',question:corrected.cases.find(c=>c.id==='R085').question,
  authorizedBy:'Human user in this chat',instruction:'실수야, 확인 불가·미충족으로 정정',
  recordedAt:correctedAt,before,after:corrected.reviews.R085}];
const correctedBytes=Buffer.from(JSON.stringify(corrected,null,2));
const summaryOld=reviewSummary(old),summaryUploaded=reviewSummary(uploaded),summaryNew=reviewSummary(corrected);
const coverage=s=>s.cases.reduce((o,c)=>{const k=s.reviews[c.id].coverage;o[k]=(o[k]??0)+1;return o;},{});
const groups=s=>Object.fromEntries(['completed','needs_review','no_claims'].map(status=>{
  const rows=s.cases.filter(c=>c.originalStatus===status);
  return [status,{total:rows.length,...Object.fromEntries(['appropriate','inappropriate','unverifiable'].map(label=>[label,rows.filter(c=>s.reviews[c.id].adequacy===label).length]))}];}));
const transitions={},systemTransitions={},cases=[];
const finalAnalysis=await read('outputs/final-v23-1-100-20261026/100건_실행분석.json');
const diagnosis=await read('outputs/final-v23-1-no-answer-audit-20261026/39건_답변미생성_상세진단.json');
for(const c of corrected.cases){
  const previous=old.cases.find(x=>x.id===c.id),a=old.reviews[c.id],b=corrected.reviews[c.id];
  const transition=a.adequacy+' → '+b.adequacy;transitions[transition]=(transitions[transition]??0)+1;
  const statusTransition=previous.originalStatus+' → '+c.originalStatus;systemTransitions[statusTransition]=(systemTransitions[statusTransition]??0)+1;
  const currentDetails=finalAnalysis.cases.find(x=>x.id===c.id),cause=diagnosis.cases.find(x=>x.id===c.id);
  cases.push({id:c.id,question:c.question,sameQuestion:true,sameAnswer:previous.answer===c.answer,
    sameFullInput:previous.fingerprint===c.fingerprint,
    old:{cohort:'v17.1 actual reviewed inputs',fingerprint:previous.fingerprint,status:previous.originalStatus,
      answer:previous.answer,review:a,modelPairCount:previous.pairs.length},
    intermediateV22:{status:currentDetails.prior.v22.status,hasAnswer:currentDetails.prior.v22.hasAnswer,
      humanAssessment:null,note:'No v22 human review supplied; never transfer A labels from another input.'},
    current:{cohort:'v23.1',fingerprint:c.fingerprint,status:c.originalStatus,answer:c.answer,
      review:b,modelPairCount:c.pairs.length,hasGeneratedAnswer:currentDetails.current.hasAnswer,
      observedFailureStage:cause?.stage??null,infrastructureBlocked:!!cause?.rows.some(r=>r.infrastructureBlocked)}});
}
const correctedInappropriate=cases.filter(c=>c.old.review.adequacy==='inappropriate'&&c.current.review.adequacy==='appropriate');
const oldInappropriateNowUnverifiable=cases.filter(c=>c.old.review.adequacy==='inappropriate'&&c.current.review.adequacy==='unverifiable');
const lostAppropriate=cases.filter(c=>c.old.review.adequacy==='appropriate'&&c.current.review.adequacy==='unverifiable');
const recovered=cases.filter(c=>c.old.review.adequacy==='unverifiable'&&c.current.review.adequacy==='appropriate');
const automaticToNoAnswer=cases.filter(c=>c.old.status==='completed'&&c.current.status==='no_claims');
const systemCounts=s=>s.cases.reduce((o,c)=>(o[c.originalStatus]=(o[c.originalStatus]??0)+1,o),{});
const measuredAnswered=cases.filter(c=>c.current.hasGeneratedAnswer);
const appropriateAnswered=measuredAnswered.filter(c=>c.current.review.adequacy==='appropriate');
const report={createdAt:new Date().toISOString(),paidAPICalls:0,
  source:{upload5:input,upload5SHA256:sha(sourceBytes),oldPreservedFile:oldFile,oldSHA256:sha(oldBytes),
    newOfficialFile:officialFile,correctedSHA256:sha(correctedBytes)},
  validation:{sameQuestions:100,sameAnswers:cases.filter(c=>c.sameAnswer).length,
    sameFullInputs:cases.filter(c=>c.sameFullInput).length,oldCohort:'v17.1',newCohort:'v23.1',
    labelsTransferred:0,humanLabelsInvented:0,humanAuthorizedCorrections:1,newLocked:100,reviewer:'A',BReviewExists:false},
  corrections,summaryOld,summaryUploaded,summaryCorrected:summaryNew,
  systemOld:systemCounts(old),systemIntermediateV22:finalAnalysis.baselines.v22.statuses,systemCurrent:systemCounts(corrected),
  coverageOld:coverage(old),coverageCurrent:coverage(corrected),byStatusOld:groups(old),byStatusCurrent:groups(corrected),
  humanTransitions:transitions,systemTransitions,
  groups:{inappropriateToAppropriate:correctedInappropriate.map(c=>c.id),inappropriateToUnverifiable:oldInappropriateNowUnverifiable.map(c=>c.id),
    appropriateToUnverifiable:lostAppropriate.map(c=>c.id),unverifiableToAppropriate:recovered.map(c=>c.id),
    oldAutomaticToCurrentNoAnswer:automaticToNoAnswer.map(c=>c.id)},
  currentGeneratedAnswerReview:{generated:measuredAnswered.length,appropriate:appropriateAnswered.length,
    rate:appropriateAnswered.length/measuredAnswered.length,note:'Conditional A-rated answer adequacy, not objective factual accuracy.'},
  oldNLIPatterns:reviewPatternSummary(old),currentNLIPatterns:reviewPatternSummary(corrected),cases,
  limitations:['A one-person development regression on repeated questions, not independent blind evaluation.',
    'Current100 reviews are answer_only: actual human NLI pair judgments=0; agreement is null, not 0%.',
    'Old21 legacy-order pair judgments and current0 pairs are not a before/after NLI performance comparison.',
    'Inappropriate can mean failure to answer/format, not necessarily hallucinated false facts.',
    'Unverifiable includes refusal/absence and is not neutral, false or evidence that the question cannot be answered.',
    'The v22 baseline has system outcomes only, not supplied human review.']};
await fs.mkdir(out,{recursive:true});
await fs.writeFile(out+'/A_첨부원본_보존.json',sourceBytes,{flag:'wx'});
const correctedName='GroundCheck_A_v23_1_검수확정_R085정정_20261026.json';
await fs.writeFile(out+'/'+correctedName,correctedBytes,{flag:'wx'});
await fs.writeFile('C:/Users/doris/Downloads/'+correctedName,correctedBytes,{flag:'wx'});
await fs.writeFile(out+'/R085_사용자정정_기록.json',JSON.stringify({sourceSHA256:sha(sourceBytes),correctedSHA256:sha(correctedBytes),corrections},null,2),{flag:'wx'});
await fs.writeFile(out+'/이전검수_현재검수_100건_전후비교.json',JSON.stringify(report,null,2),{flag:'wx'});
const h={appropriate:'적절',inappropriate:'부적절',unverifiable:'확인 불가'};
const status={completed:'자동처리',needs_review:'검수 필요',no_claims:'답변 미생성'};
const esc=x=>String(x??'').replaceAll('|','\\|').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('\n',' ');
const table=cases.map(c=>`| ${c.id} | ${esc(c.question)} | ${status[c.old.status]} | ${status[c.current.status]} | ${h[c.old.review.adequacy]} | ${h[c.current.review.adequacy]} |`).join('\n');
const examples=correctedInappropriate.map(c=>`### ${c.id} — ${c.question}\n\n이전 답변: ${esc(c.old.answer.slice(0,200))}${c.old.answer.length>200?' … (전체는 비교 JSON)':''}\n\n이전 A 이유: ${esc(c.old.review.reason)||'미작성'}\n\n현재 답변: ${esc(c.current.answer)}\n\nA 평가: 부적절 → 적절. 이것은 실제 업로드된 답변 적절성 변화이며, 사실 오류 수정 여부를 별도로 입증한 것은 아니다.\n`).join('\n');
const text=`# 이전·현재 A 검수 100건 전후 비교\n\n작성일: 2026-10-26(한국 시간). 새 첨부 100건을 v23.1 입력과 대조한 뒤, 이전에 첨부한 v17.1 실제 검수 100건과 질문별로 연결했다. 판정을 버전 간 복사하거나 두 버전 평가를 합산하지 않았다. API 사용 0회.\n\n`+
`## 1. 어떤 버전을 비교했는가\n\n이전에 받은 (3).json은 v17.1 답변·근거에 대한 검수다. 이번 (5).json은 v23.1 검수 입력과 100/100 일치한다. 질문 100개는 모두 같지만 답변 문구가 같은 것은 ${report.validation.sameAnswers}개, 근거·NLI 입력까지 같은 것은 ${report.validation.sameFullInputs}개다. 질문이 중복되는 것은 같은 질문으로 전후 비교하기 위한 것이며 200개 독립 질문이 아니다.\n\n`+
`직전 시스템 v22는 자동처리 51·검수 필요 22·미생성 27건이라는 실행 결과만 있다. 이때의 A 검수는 제공되지 않았으므로 v17.1의 A 판정을 v22 사람 평가로 표시하지 않는다.\n\n`+
`## 2. 원본 보존과 R085 정정\n\n첨부 당시 적절 61·부적절 0·확인 불가 39였다. R085는 답변 미생성인데 적절·충족으로 기록되어 사용자에게 확인했고, 사용자가 ‘실수야, 확인 불가·미충족으로 정정’이라고 명시했다. 원본 첨부는 바이트 그대로 별도 보존했다. 정정본은 다른 파일로 만들었으며 R085의 확정 시각만 사용자 정정을 기록한 시각으로 갱신했다. 다른 99건과 모든 질문·답변·근거·모델 입력은 그대로다.\n\n`+
`정정본 파일: ${correctedName}. 원본과 정정본 SHA 및 전후 값은 R085_사용자정정_기록.json에 있다. 현재 브라우저 저장 자료는 자동으로 덮어쓰지 않았다.\n\n`+
`## 3. 처리 결과와 A 평가를 분리해서 보기\n\n| 시스템 처리 상태 | 이전 v17.1 | 중간 v22(사람 평가 없음) | 현재 v23.1 |\n|---|---:|---:|---:|\n| 자동처리 | 35 | 51 | 43 |\n| 검수 필요 | 23 | 22 | 18 |\n| 답변 미생성 | 42 | 27 | 39 |\n\n`+
`| A 답변 평가 | 이전 v17.1 | 현재 v23.1(정정 후) | 변화 |\n|---|---:|---:|---:|\n| 적절 | ${summaryOld.appropriateAnswers} | ${summaryNew.appropriateAnswers} | +${summaryNew.appropriateAnswers-summaryOld.appropriateAnswers} |\n| 부적절 | ${summaryOld.inappropriateAnswers} | ${summaryNew.inappropriateAnswers} | ${summaryNew.inappropriateAnswers-summaryOld.inappropriateAnswers} |\n| 확인 불가 | ${summaryOld.unverifiableAnswers} | ${summaryNew.unverifiableAnswers} | ${summaryNew.unverifiableAnswers-summaryOld.unverifiableAnswers} |\n\n`+
`현재 생성 답변 61건 중 A 적절은 ${appropriateAnswered.length}건(${(appropriateAnswered.length/61*100).toFixed(1)}%), 확인 불가는 1건(R065)이다. 자동처리 43건은 A 적절 43건, 검수 필요 18건은 적절 17·확인 불가 1건, 미생성 39건은 확인 불가 39건이다. 이 비율은 A의 답변 적절성 평가이지 객관적 사실 정확도나 할루시네이션률이 아니다.\n\n`+
`질문 충족도는 현재 충족 ${report.coverageCurrent.full??0}·부분 충족 ${report.coverageCurrent.partial??0}·미충족 ${report.coverageCurrent.missing??0}건이다. R065는 양치류라는 설명은 있지만 질문의 꽃·씨앗 속성은 확인하지 못한다고 답해 A가 확인 불가·부분 충족으로 기록했다. 이 판정은 변경하지 않았다.\n\n`+
`## 4. 좋아진 점과 퇴행을 함께 보기\n\n- 이전 부적절 → 현재 적절: ${correctedInappropriate.length}건(${correctedInappropriate.map(c=>c.id).join(', ')}).\n- 이전 부적절 → 현재 확인 불가: ${oldInappropriateNowUnverifiable.length}건. 답변이 수정되어 해결됐다고 세지 않는다.\n- 이전 확인 불가 → 현재 적절: ${recovered.length}건.\n- 이전 적절 → 현재 확인 불가: ${lostAppropriate.length}건. A 기준의 답변 유용성 퇴행이다. 원인은 검색/본문/출처/검증 경로를 별도로 본다.\n- 이전 자동처리 → 현재 미생성: ${automaticToNoAnswer.length}건(${automaticToNoAnswer.map(c=>c.id).join(', ')}).\n\n`+
`따라서 ‘옛 부적절 10건이 모두 수정됐다’고 발표하면 안 된다. 5건은 A 적절로 개선됐지만 5건은 확인 불가로 바뀌었다. 답변 방식 개선과 보수적 차단 증가가 함께 존재한다.\n\n`+
`직전 v22에 비해서는 답변 생성이 73→61건으로 줄었고, 기존 답변 상실 20건·새 회복 8건이다. 이 결과와 v17.1→v23.1의 A 평가 변화는 서로 다른 비교이므로 분모와 버전을 구분한다.\n\n`+
`## 5. 실제 답변 개선 사례\n\n${examples}\n`+
`## 6. NLI 사람 일치율은 현재 미측정\n\n새 파일은 100건 모두 답변 간단 검수다. 상세 문장 쌍의 사람 판정은 0개이며 NLI 일치율은 미측정(null)이다. 이를 0%나 100%라고 쓰지 않는다. 새 자료에는 실제 모델 NLI 쌍 172개가 있지만 A가 답변 적절성만 평가했으므로 관계 일치율을 계산할 수 없다. 자동처리 답변 43건이 적절하다는 평가 역시 43건의 NLI 지지 판정에 동의했다는 뜻은 아니다.\n\n`+
`이전 자료는 첫 3문항의 구형 순서 연결 21쌍 중 15쌍 일치(71.4%)라는 제한된 결과만 있다. 이를 최신 NLI 정확도 또는 100문항 전체 NLI 일치율로 이전하지 않는다. 현재 상세 평가가 없으므로 전후 NLI 성능 차이도 미측정이다.\n\n`+
`다음 교수님 보고에는 ‘A 1인 답변 적절성 100건 검수 완료, 원문–주장 관계에 대한 NLI 일치율은 별도 상세 검수 필요’라고 구분한다. 필요하다면 172쌍 전부가 아니라 사전에 정한 유형별 표본부터 추가 평가할 수 있지만, 지금 사람 라벨을 임의로 채우지는 않는다.\n\n`+
`## 7. 다음 개선 우선순위\n\n이번 100건의 검수 입력은 유지한다. 다음 코드 버전에서 제공자별 부분 실패 처리, 메뉴·목차·무관 페이지 후보 정제, 요청 속성 보존 검색, 출처 범위 확대, 같은 기사 중첩 구간의 모순 신호를 순서대로 점검한다. 기존 39건 분석에서는 25건에 외부 오류 차단 표시가 있었고 그중 24건은 Tavily 본문을 받았다. 이것만으로 24건을 모두 회복할 수 있다고 보장할 수는 없다.\n\n`+
`현재 검수 100건의 이유는 모두 공란으로, 규칙상 유효하지만 이번 판단의 구체적인 오류 원인을 사람 이유에서 추출할 수는 없다. 따라서 기술적 원인 분류는 저장 로그와 코드 진단에서 가져오며 A가 그 원인까지 확인했다고 표현하지 않는다.\n\n`+
`## 8. 발표에 쓸 수 있는 요약\n\n같은 100개 질문에 대해 이전·현재 답변을 A 1인이 각각 평가했다. 적절 판정은 47→60건, 부적절은 10→0건으로 바뀌었으나, 이전 부적절 10건 중 5건은 적절한 답변으로 바뀌고 나머지 5건은 확인 불가로 전환됐다. 이전 적절 답변 16건도 현재 확인 불가가 되어 퇴행을 함께 확인했다. 최신 시스템은 43건 자동처리·18건 검수 필요·39건 미생성이며, NLI 사람 관계 일치율은 아직 상세 검수되지 않아 미측정이다.\n\n`+
`일반 성능·다인 검수·독립 비공개 테스트 또는 객관적 정답률로 주장하지 않는다. 같은 질문을 반복했고 A는 이전 답변을 본 상태이며 이번 질문셋도 사실 확인형 중심이다.\n\n`+
`## 9. 100건 전체 전후 현황표\n\n| ID | 같은 질문 | 이전 시스템 | 현재 시스템 | 이전 A | 현재 A(정정 후) |\n|---|---|---|---|---|---|\n${table}\n\n전체 답변·이전 A 이유·새 A 판정·기술 진단 연결은 이전검수_현재검수_100건_전후비교.json에 보존했다.\n`;
await fs.writeFile(out+'/이전_현재_검수비교_요약과_100건현황.md',text,{flag:'wx'});
assert.deepEqual(await fs.readFile(input),sourceBytes);assert.deepEqual(await fs.readFile(oldFile),oldBytes);
console.log(JSON.stringify({out,summaryOld,summaryUploaded,summaryCorrected:summaryNew,
  transitions,oldAutomaticToNoAnswer:automaticToNoAnswer.length,labelsTransferred:0,paidAPICalls:0}));
