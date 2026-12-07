import fs from 'node:fs/promises';
const input='test-results/feedback-random-100-20261015';
const out='outputs/feedback-random-100-20261015';
const {plan}=JSON.parse(await fs.readFile(`${input}/plan-before-inference.json`));
const summary=JSON.parse(await fs.readFile(`${input}/summary.json`));
const records=await Promise.all(plan.cases.map(c=>fs.readFile(`${input}/${c.id}.json`,'utf8').then(JSON.parse)));
const categoryNames={event:'사건·연도',number:'수치·단위',negation:'부정·전제',classification:'분류'};
const names={completed:'완료',needs_review:'검수 필요',no_claims:'검증 주장 없음',abstained:'확인 불가 종료'};
function counts(rows){const ok=rows.filter(r=>r.httpStatus===200);return {planned:rows.length,httpOK:ok.length,
 dbMatch:rows.filter(r=>r.savedAnswerMatches).length,
 automatic:ok.filter(r=>r.result.completion_kind==='automatic_verified').length,
 review:ok.filter(r=>r.result.status==='needs_review').length,
 noClaims:ok.filter(r=>r.result.status==='no_claims').length,
 abstained:ok.filter(r=>r.result.status==='abstained').length,
 attempted:rows.filter(r=>!r.notRun).length};}
const flags={unsupported_question_type:[],no_direct_evidence:[],evidence_conflict:[],unchanged_answer:[],language_review:[]};
const patterns={unsupported_question_type:/지원하는 질문 유형으로 분류하지 못/,no_direct_evidence:/직접 근거.*부족|직접 답할 충분한.*근거/,
 evidence_conflict:/충돌|근거 간 비교 방향/,unchanged_answer:/답변이 변경되지 않아/,language_review:/언어|영문|영어/};
let bodyRetrieved=0,questionSelected=0;
for(const r of records){if(r.httpStatus!==200)continue;const result=r.result;
 const text=[result.stop_reason,result.answer,JSON.stringify(result.answer_coverage?.issues??[])].join(' ');
 for(const [k,re] of Object.entries(patterns))if(re.test(text))flags[k].push(r.id);
 const retrieval=result.answer_coverage?.retrieval??[];
 if(retrieval.some(x=>(x.search_diagnostics?.providers?.tavily?.body_passages??0)>0))bodyRetrieved++;
 if(retrieval.some(x=>(x.selected??0)>0))questionSelected++;
}
const byCategory=Object.fromEntries(Object.keys(categoryNames).map(c=>[c,counts(records.filter(r=>r.category===c))]));
const report={...summary,counts:counts(records),byCategory,bodyRetrievedQuestions:bodyRetrieved,
 directQuestionEvidenceSelected:questionSelected,operationalDiagnosticFlags:flags,
 disclosure:'Operational flags are matched log symptoms, not human-confirmed hallucinations or causal diagnoses. No human judgments yet.'};
await fs.writeFile(`${out}/실행현황_정량집계.json`,JSON.stringify(report,null,2),{flag:'wx'});
let md='# 새 질문 100건 실제 실행 현황\n\n'+
 '서로 다른 사실 주제 120개를 AI가 구성하고 사건·수치·부정·분류에서 각 25개를 고정 시드로 추출했습니다. 인구집단 전체에서 추출한 무작위 표본이나 사람 정답셋은 아닙니다. 기대 기준은 AI 초안이며 요청에 주입하지 않았습니다. 질문만 실제 서비스에 보냈고, 실행 중 운영 코드를 수정하지 않았습니다. B는 미실시이며 A 검수 전입니다.\n\n'+
 `계획 100건 / 실제 시도 ${summary.attempted}건 / HTTP 성공 ${summary.httpOK}건 / DB 재조회 일치 ${summary.dbMatched}건.\n\n`+
 '| 범주 | 계획 | HTTP 성공 | 자동 검증 | 검수 필요 | 주장 없음 | 확인 불가 |\n|---|---:|---:|---:|---:|---:|---:|\n';
for(const [c,row] of Object.entries(byCategory))md+=`| ${categoryNames[c]} | ${row.planned} | ${row.httpOK} | ${row.automatic} | ${row.review} | ${row.noClaims} | ${row.abstained} |\n`;
md+=`\nTavily 본문 추출 기록이 있는 질문 ${bodyRetrieved}건, 질문 직접 근거를 선택한 질문 ${questionSelected}건입니다. 본문을 가져오는 것과 검증 근거로 채택하는 것은 다른 단계입니다.\n\n`;
md+='## 로그에서 관찰한 증상\n\n다음은 문자열 기반 자동 진단이며 사람이 확인한 오류 원인이나 할루시네이션 건수가 아닙니다. 한 질문에 여러 증상이 겹칠 수 있습니다.\n\n';
for(const [k,ids] of Object.entries(flags))md+=`- ${k}: ${ids.length}건 (${ids.join(', ')||'없음'})\n`;
md+='\n## 질문별 결과\n\n| ID | 질문 | 상태 | 실제 최종 답변 |\n|---|---|---|---|\n';
const clean=s=>String(s??'').replaceAll('|','/').replaceAll('\n',' ');
for(const r of records)md+=`| ${r.id} | ${clean(r.question)} | ${r.notRun?'미실행':r.error?'통신 오류':r.httpStatus!==200?`HTTP ${r.httpStatus}`:names[r.result.status]??r.result.status} | ${clean(r.result?.answer??r.reason??r.error)} |\n`;
md+='\n## 발표에서 구분할 것\n\n자동 완료율·HTTP 성공률은 사실 정확도가 아닙니다. 보류가 많으면 낮은 오류율만으로 실용적이라고 주장할 수 없습니다. 원시 NLI 비교가 없는 질문은 사람–NLI 일치도에서 미평가로 남기고 전체 100건 분모와 비교 가능한 쌍 수를 함께 보고해야 합니다. A가 초기·최종 답변을 공식 출처로 검수한 뒤에만 오류율·오답→정답 전환을 계산합니다.\n';
await fs.writeFile(`${out}/100건_실제실행_현황보고.md`,md,{flag:'wx'});
console.log(JSON.stringify({counts:report.counts,bodyRetrieved,questionSelected,flags:Object.fromEntries(Object.entries(flags).map(([k,v])=>[k,v.length]))}));
