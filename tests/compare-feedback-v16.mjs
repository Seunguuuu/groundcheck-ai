import fs from 'node:fs/promises';
import crypto from 'node:crypto';
const general=process.env.FEEDBACK_COMPARE_VERSION==='v17.1';
const beforeDir=general?'test-results/feedback-random-100-v16-20261015':'test-results/feedback-random-100-20261015';
const afterDir=general?'test-results/feedback-random-100-v17.1-20261015':'test-results/feedback-random-100-v16-20261015';
const out=general?'outputs/feedback-random-100-v17.1-20261015':'outputs/feedback-random-100-v16-20261015';
const beforePlan=JSON.parse(await fs.readFile(`${beforeDir}/plan-before-inference.json`));
const afterPlan=JSON.parse(await fs.readFile(`${afterDir}/plan-before-inference.json`));
const beforeSummary=JSON.parse(await fs.readFile(`${beforeDir}/summary.json`));
const afterSummary=JSON.parse(await fs.readFile(`${afterDir}/summary.json`));
if(JSON.stringify(beforePlan.plan.cases)!==JSON.stringify(afterPlan.plan.cases))throw Error('Question sets differ');
const pairs=await Promise.all(beforePlan.plan.cases.map(async c=>({id:c.id,question:c.question,category:c.category,
 before:JSON.parse(await fs.readFile(`${beforeDir}/${c.id}.json`)),after:JSON.parse(await fs.readFile(`${afterDir}/${c.id}.json`))})));
const status=r=>r.notRun?'not_run':r.error?'transport_error':r.httpStatus!==200?'http_error':r.result.status;
const automatic=r=>r.httpStatus===200&&r.result.completion_kind==='automatic_verified';
const names={completed:'자동 완료',needs_review:'검수 필요',no_claims:'사실 주장 없음',abstained:'확인 불가 종료',not_run:'미실행',transport_error:'통신 오류',http_error:'HTTP 오류'};
const cats={event:'사건·연도',number:'수치·단위',negation:'부정·전제',classification:'분류'};
const median=a=>{if(!a.length)return null;const b=[...a].sort((x,y)=>x-y);return (b[Math.floor((b.length-1)/2)]+b[Math.ceil((b.length-1)/2)])/2;};
function metrics(rows){const ok=rows.filter(r=>r.httpStatus===200);const statusCounts={};for(const r of rows){const k=status(r);statusCounts[k]=(statusCounts[k]??0)+1;}
 const retr=r=>r.result?.answer_coverage?.retrieval??[];
 return {planned:rows.length,attempted:rows.filter(r=>!r.notRun).length,httpOK:ok.length,dbMatched:rows.filter(r=>r.savedAnswerMatches).length,
 automaticVerified:rows.filter(automatic).length,statusCounts,
 automaticQuoteAnswers:rows.filter(r=>automatic(r)&&r.result.answer_coverage?.answer_provenance?.mode==='source_quote').length,
 automaticGeneratedAnswers:rows.filter(r=>automatic(r)&&r.result.answer_coverage?.answer_provenance?.mode!=='source_quote').length,
 directEvidenceQuestions:ok.filter(r=>retr(r).some(x=>(x.selected??0)>0)).length,
 tavilyBodyQuestions:ok.filter(r=>retr(r).some(x=>(x.search_diagnostics?.providers?.tavily?.body_passages??0)>0)).length,
 structuredPlanValidated:ok.filter(r=>r.result.answer_coverage?.question_plan?.status==='validated').length,
 answeredCoverage:ok.filter(r=>r.result.answer_coverage?.status==='answered').length,
 medianSeconds:median(rows.filter(r=>!r.notRun&&Number.isFinite(r.elapsedMs)).map(r=>r.elapsedMs/1000))};}
const diagnosticPatterns={unsupported_question_type:/지원하는 질문 유형으로 분류하지 못/,no_direct_evidence:/직접 근거.*부족|직접 답할 충분한.*근거/,
 evidence_conflict:/충돌|근거 간 비교 방향/,unchanged_answer:/답변이 변경되지 않아/,language_review:/언어|영문|영어/};
function diagnostics(rows){return Object.fromEntries(Object.entries(diagnosticPatterns).map(([key,re])=>[key,rows.filter(r=>r.httpStatus===200&&re.test([r.result.stop_reason,r.result.answer,JSON.stringify(r.result.answer_coverage?.issues??[])].join(' '))).map(r=>r.id)]));}
function rejectionReasons(rows){const counts={};for(const r of rows){const reasons=new Set((r.result?.answer_coverage?.retrieval??[]).flatMap(x=>(x.rejected??[]).map(y=>y.reason)));
 for(const reason of reasons)counts[reason]=(counts[reason]??0)+1;}return Object.entries(counts).sort((a,b)=>b[1]-a[1]);}
const before=metrics(pairs.map(p=>p.before)),after=metrics(pairs.map(p=>p.after));
const transitions={};for(const p of pairs){const k=`${status(p.before)} → ${status(p.after)}`;transitions[k]=(transitions[k]??0)+1;}
const byCategory=Object.fromEntries(Object.keys(cats).map(c=>{const rows=pairs.filter(p=>p.category===c);return [c,{before:metrics(rows.map(p=>p.before)),after:metrics(rows.map(p=>p.after))}];}));
const sameCode=await Promise.all(Object.entries(afterPlan.codeHashes).map(async([file,hash])=>({file,unchanged:crypto.createHash('sha256').update(await fs.readFile(file)).digest('hex')===hash})));
const report={baselineVersion:beforeSummary.runtimeVersion,currentVersion:afterSummary.runtimeVersion,sameFrozenQuestions:true,
 concurrency:{before:beforePlan.workers??2,after:afterPlan.workers??2},
 before,after,byCategory,transitions,diagnostics:{before:diagnostics(pairs.map(p=>p.before)),after:diagnostics(pairs.map(p=>p.after))},sameCode,
 rejectionReasonQuestionCounts:{before:rejectionReasons(pairs.map(p=>p.before)),after:rejectionReasons(pairs.map(p=>p.after))},
 autoGained:pairs.filter(p=>!automatic(p.before)&&automatic(p.after)).map(p=>p.id),
 autoLost:pairs.filter(p=>automatic(p.before)&&!automatic(p.after)).map(p=>p.id),
 humanJudged:0,reviewerB:'not_performed',factualAccuracy:null,hallucinationReduction:null,humanNliAgreement:null,
 limitation:'Exposed development regression, variable external search and LLM outputs, no independent human gold or causal attribution.'};
await fs.mkdir(out);
await fs.writeFile(`${out}/비교집계.json`,JSON.stringify(report,null,2),{flag:'wx'});
const clean=s=>String(s??'').replaceAll('|','/').replaceAll('\n',' ');
let md=general?'# 동일 질문 100건: v16 → v17.1 보류 개선 비교\n\n':'# 동일 질문 100건: v14.1 → v16 재실행 비교\n\n';
md+=`이전: ${report.baselineVersion}\n\n수정 후: ${report.currentVersion}\n\n`;
md+='동일한 고정 질문 100건을 질문만 전송하여 실제 Gemini·Transformers NLI·SQL 환경에서 다시 실행했다. 기대 정답 초안은 API 입력에 넣지 않았다. 이전 로그와 검수 파일을 덮어쓰지 않았다. 실행 중 모델·검색 응답은 달라질 수 있으므로 모든 변화가 특정 코드 수정의 인과적 효과라고 단정할 수 없다.\n\n';
md+='## 전체 변화\n\n| 지표 | 이전 | 수정 후 | 차이 |\n|---|---:|---:|---:|\n';
for(const [label,b,a] of [['실제 시도',before.attempted,after.attempted],['HTTP 성공',before.httpOK,after.httpOK],['DB 재조회 일치',before.dbMatched,after.dbMatched],
 ['자동 검증 완료',before.automaticVerified,after.automaticVerified],['검수 필요',before.statusCounts.needs_review??0,after.statusCounts.needs_review??0],
 ['자동 완료 중 생성 답변',before.automaticGeneratedAnswers,after.automaticGeneratedAnswers],['자동 완료 중 원문 인용',before.automaticQuoteAnswers,after.automaticQuoteAnswers],
 ['사실 주장 없음',before.statusCounts.no_claims??0,after.statusCounts.no_claims??0],['직접 근거 선택 질문',before.directEvidenceQuestions,after.directEvidenceQuestions],
 ['구조적 응답 충족',before.answeredCoverage,after.answeredCoverage],['Tavily 본문 추출 기록',before.tavilyBodyQuestions,after.tavilyBodyQuestions]])md+=`| ${label} | ${b} | ${a} | ${a-b>=0?'+':''}${a-b} |\n`;
md+=`\n질문당 처리시간 중앙값: 이전 ${before.medianSeconds?.toFixed(1)}초 → 수정 후 ${after.medianSeconds?.toFixed(1)}초. 재시도와 검색·모델 지연이 포함되며 정밀 부하 성능 실험은 아니다.\n\n`;
if(general)md+=`동시 요청 수는 이전 ${report.concurrency.before}개, 이번 ${report.concurrency.after}개이다. 실행 시간을 줄이기 위한 변경으로, 이 중앙값으로 속도 개선·악화를 인과적으로 비교할 수 없다. 자동 완료 80/100을 목표로 했지만 목표값을 맞추기 위해 판정 임계값·출처 기준을 낮추거나 검수/보류를 자동 검증으로 바꾸어 계산하지 않았다.\n\n`;
md+='## 범주별 결과\n\n| 범주 | 이전 자동 완료 | 수정 후 자동 완료 | 이전 검수 | 수정 후 검수 | 이전 주장 없음 | 수정 후 주장 없음 |\n|---|---:|---:|---:|---:|---:|---:|\n';
for(const [c,{before:b,after:a}] of Object.entries(byCategory))md+=`| ${cats[c]} | ${b.automaticVerified} | ${a.automaticVerified} | ${b.statusCounts.needs_review??0} | ${a.statusCounts.needs_review??0} | ${b.statusCounts.no_claims??0} | ${a.statusCounts.no_claims??0} |\n`;
md+='\n## 질문별 상태 전환\n\n| 이전 → 수정 후 | 건수 |\n|---|---:|\n';
for(const [k,n] of Object.entries(transitions)){const [b,a]=k.split(' → ');md+=`| ${names[b]??b} → ${names[a]??a} | ${n} |\n`;}
md+=`\n새로 자동 완료된 질문 ${report.autoGained.length}건: ${report.autoGained.join(', ')||'없음'}. 이전 자동 완료에서 다른 상태로 바뀐 질문 ${report.autoLost.length}건: ${report.autoLost.join(', ')||'없음'}.\n\n`;
md+='## 관찰된 로그 증상\n\n같은 문자열 패턴으로 집계했다. 여러 증상이 중복될 수 있고, 사람이 확정한 오류·할루시네이션 수가 아니다.\n\n| 증상 | 이전 | 수정 후 |\n|---|---:|---:|\n';
for(const k of Object.keys(diagnosticPatterns))md+=`| ${k} | ${report.diagnostics.before[k].length} | ${report.diagnostics.after[k].length} |\n`;
md+='\n## 코드 변경과 해석\n\n- 좁은 질문 정규식에만 의존하지 않고 질문 원문의 대상·속성을 구조화한다.\n- 새 구조화 분류 질문은 특정 분류어 정답 목록 대신 원문 후보의 의미 관련성을 평가한다. 모델은 실제 후보 번호만 선택하고 원문·URL은 그대로 보존한다.\n- 관련성 판단과 NLI의 지지·모순 판단을 구분한다. 기존 출처·언어·모순 안전 정책과 NLI 임계값은 유지한다.\n- 자동 완료 증가와 주장 없음 감소는 운영상 활용 가능성 지표이지 정답 증가나 할루시네이션 감소의 증명이 아니다. 검수 필요로 이동한 사례도 사람 확인이 필요하다.\n\n';
if(general)md+='이번 추가 변경: 의미 기반 원문 선택·질문 충족 검사를 연도·수치·관계 등 모든 구조화 유형으로 확장했다. 단락 도입부 및 연속 문맥을 원문 그대로 유지하고, 재검색은 대상 중심으로 전략을 바꾼다. 최종 주장이 실제 근거로 지지되고 질문 충족 검사까지 통과하면 과거의 단순 검색 실패 기록만으로 완료를 막지 않되, 실제 출처 충돌은 계속 보존한다.\n\n생성 답변이 검증되지 않을 때는 모든 질문 요구를 충족하는 출처 문장을 그대로 인용하는 별도 대체 경로를 사용한다. 원문 인용은 생성 답변과 분리 집계하고 화면·DB에 모드를 기록한다. 원문을 그대로 재사용한 NLI 지지는 독립적 사실 검증이 아니며 LLM 할루시네이션 수정 성능과 합쳐 해석하면 안 된다.\n\n';
md+='## 남은 근거 선택 문제\n\n아래는 최종 검색 진단에 기록된 탈락 사유별 질문 수 상위 항목이다. 한 질문에 여러 사유가 있고, 기록은 최대 12개 탈락 후보로 제한되므로 완전한 전체 후보 통계는 아니다. 구조화 분류의 의미 선택 단계에서 제외한 후보는 이 목록에 개별 사유가 없으므로 이전·이후의 감소를 그대로 개선량으로 해석하지 않는다.\n\n| 수정 후 탈락 사유 | 해당 질문 수 |\n|---|---:|\n';
for(const [reason,n] of report.rejectionReasonQuestionCounts.after.slice(0,7))md+=`| ${clean(reason)} | ${n} |\n`;
md+='\n이전 v16에서 관찰한 점검 후보(사람 확정 오류 아님): R002의 대상 표기 차이, R023의 과도하게 긴 대상 추출, R014의 통일 완료/조약 승인 사건 범위. NLI 지지만으로 질문 충족을 보장할 수 없었다. 아래 전수 비교에서 현재 결과와 함께 확인해야 한다.\n\n';
md+='## 대표 변화: 자동 완료로 전환된 사례\n\n';
for(const p of pairs.filter(p=>!automatic(p.before)&&automatic(p.after)).slice(0,6))md+=`### ${p.id}: ${p.question}\n\n- 이전: ${clean(p.before.result?.answer)}\n- 수정 후: ${clean(p.after.result?.answer)}\n- ${names[status(p.before)]} → ${names[status(p.after)]}. 사람 정답 검수 전이다.\n\n`;
md+='## 자동 완료에서 다른 상태로 바뀐 사례\n\n';
for(const p of pairs.filter(p=>automatic(p.before)&&!automatic(p.after)))md+=`- ${p.id} ${p.question}: ${names[status(p.after)]}; ${clean(p.after.result?.stop_reason??p.after.error)}\n`;
if(!report.autoLost.length)md+='없음. 이것만으로 회귀 오류가 없다고 결론 내릴 수는 없다.\n';
md+='\n## 100건 전수 비교\n\n| ID | 질문 | 이전 | 수정 후 | 이전 답변 | 수정 후 답변 |\n|---|---|---|---|---|---|\n';
for(const p of pairs)md+=`| ${p.id} | ${clean(p.question)} | ${names[status(p.before)]??status(p.before)} | ${names[status(p.after)]??status(p.after)} | ${clean(p.before.result?.answer??p.before.error)} | ${clean(p.after.result?.answer??p.after.error??p.after.reason)} |\n`;
md+='\n## 평가 한계와 다음 단계\n\n이 100건은 이미 개발에 노출된 회귀셋이다. 독립 미공개 성능 평가가 아니다. 이번 재실행 결과에 A의 새 판정을 입력하거나 B 검수를 수행하지 않았다. 사실 정확도·할루시네이션 감소율·사람–NLI 일치율은 미측정으로 남긴다. A의 실제 답변/근거 검수로 오답→정답·정답→오답·정답→보류를 구분한 뒤, 별도 새 질문에서 재현해야 한다.\n\n';
md+=`실행 중 동결한 코드 파일의 현재 일치: ${sameCode.every(x=>x.unchanged)?'모두 일치':'불일치 있음 — JSON 확인 필요'}. 원본은 ${beforeDir}/ 및 ${afterDir}/, 실행 전 질문·환경·해시는 각 plan-before-inference.json에 보존했다.\n`;
await fs.writeFile(`${out}/100건_개선전후_비교보고.md`,md,{flag:'wx'});
console.log(JSON.stringify({before,after,transitions,byCategory,autoLost:report.autoLost,autoGained:report.autoGained.length,sameCode},null,2));
