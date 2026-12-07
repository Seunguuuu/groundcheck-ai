import fs from 'node:fs/promises';
const input='test-results/offline-log-nli-v17.2-20261015-r2';
const out='outputs/offline-log-nli-20261015';
const read=async name=>JSON.parse(await fs.readFile(`${input}/${name}.json`));
const [summary,manifest,pairs,comparisons,predictions,quotes,contexts,sourceComparisons,runtime]=await Promise.all(
 ['summary','manifest','frozen_pairs','prediction_comparison','local_predictions','quote_replay','context_probes','source_pair_comparison','model_runtime'].map(read));
const byId=new Map(pairs.map(p=>[p.id,p]));const pred=new Map(predictions.map(p=>[p.id,p]));
const originalPairs=pairs.filter(p=>p.occurrences.some(o=>o.kind!=='context_probe'));
const questionPairs=originalPairs.filter(p=>p.occurrences.some(o=>o.kind==='claim'));
const quoteAutomatic=quotes.filter(q=>q.original_status==='completed');
const count=rows=>rows.reduce((a,r)=>(a[r]=(a[r]??0)+1,a),{});
const literal=questionPairs.filter(p=>p.premise.includes(p.hypothesis));
const contextsUp=contexts.filter(c=>c.contextual.label==='supported'&&c.contextual.confidence>=.8&&!(c.isolated.label==='supported'&&c.isolated.confidence>=.8));
const collisions={};
for(const [version,directory] of Object.entries({v14_1:'feedback-random-100-20261015',v16:'feedback-random-100-v16-20261015',v17_1:'feedback-random-100-v17.1-20261015'})){
 const rows=[];
 for(let i=1;i<=100;i++){
  const id='R'+String(i).padStart(3,'0');const saved=JSON.parse(await fs.readFile(`test-results/${directory}/${id}.json`));
  for(const [claimIndex,v] of (saved.result?.verdicts??[]).entries()){
   const groups=new Map();for(const item of v.comparison_items??[]){const e=item.evidence;if(!e?.id)continue;
    if(!groups.has(e.id))groups.set(e.id,new Set());groups.get(e.id).add(e.text);}
   for(const [evidenceId,texts] of groups)if(texts.size>1)rows.push({id,claimIndex,evidenceId,distinctTexts:texts.size});
  }
 }
 collisions[version]={verdictFragments:rows.length,questionCount:new Set(rows.map(r=>r.id)).size,rows};
}
const qualified=quotes.filter(q=>q.eligible);
const reasons=count(quotes.filter(q=>!q.eligible).map(q=>q.checks.find(c=>!c.eligible)?.reason??'요구 항목 없음'));
const guarded=questionPairs.filter(p=>pred.get(p.id).prediction.label==='supported'&&pred.get(p.id).prediction.confidence>=.8&&pred.get(p.id).policy.label==='abstain');
const report={apiCalls:0,network:'docker --network none',summary,runtime,
 originalUniquePairs:originalPairs.length,claimUniquePairs:questionPairs.length,
 literalContainmentClaimPairs:literal.length,
 literalContainmentSupported:literal.filter(p=>pred.get(p.id).prediction.label==='supported'&&pred.get(p.id).prediction.confidence>=.8).length,
 quoteReplay:{total:quotes.length,eligible:qualified.length,held:quotes.length-qualified.length,
  automaticTotal:quoteAutomatic.length,automaticEligible:quoteAutomatic.filter(q=>q.eligible).length,
  automaticHeld:quoteAutomatic.filter(q=>!q.eligible).length,reasons},
 evidenceIdCollisions:collisions,rawSupportedButPolicyAbstains:guarded.length,
 contextProbeDecisiveSupport:contextsUp.map(c=>({questionId:c.question_id,version:c.version,
  isolatedSupport:c.isolated.probabilities.supported,contextSupport:c.contextual.probabilities.supported,
  basePairId:c.base_pair_id,contextPairId:c.context_pair_id})),
 humanGoldN:0,accuracy:null,newAutomaticCompletionRate:null,
 scope:'Reproducibility and bounded cached-input diagnostics only. No app/server/DB changes. Not a new 100-question run.'};
await fs.mkdir(out);
await fs.writeFile(`${out}/진단집계.json`,JSON.stringify(report,null,2),{flag:'wx'});
const esc=s=>String(s??'').replaceAll('|','/').replaceAll('\n',' ');
let md='# 기존 로그 + 로컬 NLI 검증 결과\n\n';
md+='## 결론\n\n외부 API 호출 0회로 검증했다. 운영 서버·DB·모델 설정·판정 임계값은 바꾸지 않았다. 이번에 추가·수정한 것은 진단 도구와 테스트, 보고서뿐이다.\n\n';
md+=`기존 100문항의 3개 버전 로그(300개 실행 기록)에서 원문과 과거 모델 판정을 정확히 복원할 수 있는 입력을 추출했다. 실제 서로 다른 문항 300개가 아니며, 같은 100문항의 반복 기록이다. 저장 로그의 고유 입력 ${originalPairs.length}쌍과 연속 문맥 진단 ${contexts.length}개를 포함해 총 ${summary.unique_pairs}개 고유 입력을 로컬 모델로 처리했다. 입력 길이 제한 보류 ${summary.input_limit_held}개다.\n\n`;
md+='## 1. 같은 입력의 판정은 재현되는가?\n\n';
md+='| 저장 로그 | 대조 가능한 과거 판정 수 | 같은 라벨 | 달라진 라벨 |\n|---|---:|---:|---:|\n';
for(const [version,row] of Object.entries(summary.by_version))md+=`| ${version} | ${row.n} | ${row.same_label} | ${row.changed_label} |\n`;
md+=`\n고유 입력 수와 과거 판정 대조 횟수는 다르다. 같은 입력이 여러 버전·기록에 반복되어 총 ${summary.stored_prediction_occurrences}개 과거 판정과 대조했다. 확률 차이가 0.001보다 큰 대조는 ${summary.probability_delta_over_001}개다. 이것은 **모델 재현성**이며 사람 정답과 비교한 정확도나 사람–NLI 일치율이 아니다. 실제 사람 정답 수는 0이다.\n\n`;
md+=`모델: ${runtime.model}, 캐시 revision ${runtime.commit_hash}, CPU, Torch ${runtime.torch_version}. 네트워크 없는 Docker와 읽기 전용 모델 캐시를 사용했고 LLM·검색 API 키도 전달하지 않았다.\n\n`;
md+='## 2. 실제로 발견한 로그 연결 문제 — 우선 수정 권고\n\n';
md+='v17에서 원문 하나를 여러 문장으로 나눈 뒤에도 부모 evidence_id를 그대로 재사용한다. 서로 다른 원문 조각과 예측이 같은 ID를 갖게 되므로 ID 하나로 raw_prediction을 조회하면 마지막 문장의 점수가 다른 문장의 점수처럼 연결될 수 있다.\n\n';
for(const [version,row] of Object.entries(collisions))md+=`- ${version}: 서로 다른 원문 조각의 ID 충돌 ${row.verdictFragments}개, 해당 질문 ${row.questionCount}개.\n`;
md+='\n이번 진단 도구의 첫 시도도 이 문제로 과거 판정을 잘못 연결했다. 최초 결과는 보존하되 사용하지 않는다고 표시했고, 수정된 r2에서는 운영 코드가 동일 순서로 기록하는 배열의 ID·출처를 확인한 뒤 대응했다. 순서로 검증할 수 없으면 유일한 ID로만 연결하고 모호한 항목은 제외한다.\n\n';
md+='운영 코드 수정 권고: `backend/app/graph.py:469`의 원문 조각에 고유 fragment_id를 부여하고 parent_evidence_id를 별도 보존한다. NLI 호출 당시 premise·hypothesis 해시와 모델 revision도 raw_prediction에 함께 기록하면 연결을 확실하게 검증할 수 있다. 이번에는 운영 코드를 변경하지 않았다.\n\n';
md+=`근거 간 비교 로그는 ${summary.reconstructed_source_pairs}개만 원문을 확실하게 복원했고, ${summary.skipped.ambiguous_or_missing_source_text??0}개 로그 항목은 출처명만으로 원문 조각을 특정할 수 없어 제외했다. 출처 비교에도 left/right 문장 ID·원문 해시·불변 입력 스냅샷을 보존해야 한다. 복원 가능한 비교에서 모순 여부가 바뀐 항목은 ${summary.source_conflict_changed}개, 방향 불일치 여부가 바뀐 항목은 ${summary.source_directional_disagreement_changed}개다. 표본이 적어 전체 모순 처리 성능으로 해석할 수 없다.\n\n`;
md+='## 3. 최신 인용 검사와 옛 답변 비교\n\n';
md+=`저장된 v17.1 원문 인용 답변 ${quotes.length}건 중 최신 정적 자격 검사를 통과한 것은 ${qualified.length}건, 탈락한 것은 ${quotes.length-qualified.length}건이다. 옛 자동 완료 인용 15건 중에는 ${quoteAutomatic.filter(q=>q.eligible).length}건 통과, ${quoteAutomatic.filter(q=>!q.eligible).length}건 탈락이다.\n\n`;
md+='이는 옛 전체 답변 문자열을 검사한 결과다. 최신 코드가 더 짧은 다른 원문을 고르거나 생성 답변으로 돌아갈 수 있으므로 이를 빼서 최신 자동 완료율을 계산하지 않는다. 탈락은 사실 오답과 같지 않다.\n\n| 탈락 사유 | 답변 수 |\n|---|---:|\n';
for(const [reason,n] of Object.entries(reasons))md+=`| ${esc(reason)} | ${n} |\n`;
md+='\n명확하게 막아야 할 유형은 주어 없는 지시 표현, 표·편집 링크, 산업 기사 속의 간접적인 분류 언급, 이야기 속 수치다. 반면 R009·R018·R047 등은 괄호·대체 명칭·외국어 표기 등 때문에 정규식에서 과도하게 탈락했을 가능성이 있어 별도 검수가 필요하다. 명칭 조건을 무조건 풀지 말고, 원문 안에 명시된 동의 명칭이나 정의 구조를 근거로 확인하는 방식이 적절하다.\n\n';
md+='| ID | 옛 인용 답변 | 최신 정적 인용 자격 | 사유 |\n|---|---|---|---|\n';
for(const q of quotes)md+=`| ${q.id} | ${esc(q.answer).slice(0,200)}${q.answer.length>200?'…':''} | ${q.eligible?'통과':'보류'} | ${esc(q.checks.find(c=>!c.eligible)?.reason??'자격 조건 통과 · 사실 정확도 미측정')} |\n`;
md+='\n## 4. 문맥을 늘리면 해결되는가?\n\n';
md+=`기존에 지지가 아니었던 입력에 동일 URL의 더 긴 연속 원문을 붙이는 진단 ${contexts.length}개를 실행했다. 새 정답이나 요약문을 만들지 않고 실제 저장된 텍스트만 사용했다. 그중 지원 확률 0.8 이상 지지로 바뀐 진단은 ${contextsUp.length}개다.\n\n`;
for(const c of contextsUp){const b=byId.get(c.base_pair_id),a=byId.get(c.context_pair_id);md+=`- ${c.question_id}: 지지 확률 ${(c.isolated.probabilities.supported*100).toFixed(1)}% → ${(c.contextual.probabilities.supported*100).toFixed(1)}%. 주장: ${esc(b.hypothesis)} 원문 길이 ${b.premise.length}→${a.premise.length}자.\n`;}
md+='\n확률 상승은 정답 개선의 증거가 아니다. 늘린 문맥에 표·불필요한 내용이 포함될 수도 있다. 모든 문맥을 길게 넣기보다 대상과 요청 속성이 명확한 짧은 연속 서술문을 선별하고 실제 검수로 확인해야 한다.\n\n';
md+='## 5. NLI 지지와 질문 충족은 분리해야 한다\n\n';
md+=`고유 주장 비교 입력 ${questionPairs.length}개 중 주장이 원문에 문자열 그대로 포함된 입력은 ${literal.length}개이며, 그중 ${report.literalContainmentSupported}개가 0.8 이상 지지였다. 원문 인용의 지지는 자연스러운 결과지만, 그 문장이 질문에 직접 답한다거나 출처 자체가 사실이라는 보증은 아니다.\n\n`;
md+=`또한 고유 주장 비교 입력 중 raw NLI가 0.8 이상 지지인데 현재 비교 정책에서 보류되는 것은 ${guarded.length}개다. 이는 NLI 모델과 정책의 역할을 구분해 분석할 항목이지, 모두 불필요한 보류라는 뜻은 아니다.\n\n`;
md+=`근거 부족으로 실제 raw 모델 입력이 없는 최종 주장 ${summary.skipped.insufficient_evidence_not_a_model_prediction??0}개 로그 항목은 모델 재현성 비교에서 제외했다. 이때의 중립 대체값을 실제 NLI 예측처럼 세면 안 된다.\n\n`;
md+='## 권장 수정 순서\n\n1. **근거 문장 고유 ID·입력 해시와 출처 비교 원문 보존:** API 없이 먼저 고칠 수 있는 재현·추적성 문제다.\n2. **인용 검사 과보류 완화:** 괄호·동의 명칭·주어와 속성 구문을 원문에 근거해 구조화한다. 관련 없는 인용 차단은 유지하고 사례별 정답표는 넣지 않는다.\n3. **질문 충족 검수셋:** 기존 답변을 A가 검수해 ‘근거와 일치하지만 질문에는 답하지 않음’을 별도로 판정한다. NLI 지지율과 이 지표를 분리한다.\n4. **검색 복구 후 전체 파이프라인 시험:** 새 근거가 없는 질문은 로컬 NLI만으로 복구할 수 없다. 현재 결과를 자동 완료 80건 달성 증거로 사용하지 않는다.\n\n';
md+='진단 도구와 회귀 테스트만 추가했다. 기존 로그·A 검수·운영 서버·DB·모델·임계값은 변경하지 않았다. 상세 원문·확률·정책·입력 해시는 test-results/offline-log-nli-v17.2-20261015-r2/에 보존했다.\n';
await fs.writeFile(`${out}/로컬검증_로그비교_결과보고.md`,md,{flag:'wx'});
console.log(JSON.stringify({originalUniquePairs:originalPairs.length,totalUniquePairs:summary.unique_pairs,
 rawComparisons:summary.stored_prediction_occurrences,sameLabels:summary.same_label_occurrences,
 quoteChecks:report.quoteReplay,collisions:Object.fromEntries(Object.entries(collisions).map(([k,v])=>[k,{questions:v.questionCount,verdictFragments:v.verdictFragments}])),
 contextUp:contextsUp.length,literalPairs:literal.length,policyHolds:guarded.length},null,2));
