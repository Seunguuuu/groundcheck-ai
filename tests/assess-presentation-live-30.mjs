import fs from 'node:fs/promises';
const dir='test-results/presentation-live-30-20261010';
const dataset=JSON.parse(await fs.readFile('examples/presentation-live-30-20261010.json'));
const plan=JSON.parse(await fs.readFile(`${dir}/plan.json`));
// Explicit AI content review. This is never submitted as a human review to the API.
const review={
 '01':['met','met','태양이 항성임을 정확히 답했다.'],
 '02':['abstained','abstained','행성 개수 대신 태양계 분류 근거를 선택해 핵심 수치를 답하지 못했다.'],
 '03':['met','met','평균 표면 온도가 가장 높은 행성을 금성으로 답했다.'],
 '04':['met','met','달의 자연위성 분류는 맞지만 NLI 근거 간 판정 충돌로 검수를 요청했다.'],
 '05':['met','met','빛의 속도 수치와 단위가 기준과 일치한다.'],
 '06':['met','met','창제 1443년과 반포 1446년을 구분했다. 시스템의 대상명 범위 검사는 일부를 놓쳤다.'],
 '07':['abstained','abstained','금성과 수성의 자연위성 유무를 답하지 못했다.'],
 '08':['abstained','met','추가 탐색 후 네 번째 행성이라고 답했다. 오답 정정이 아닌 응답 회복이다.'],
 '09':['met','met','왜행성은 왜소행성과 같은 분류를 뜻한다. 최신성 및 근거 충돌 검수는 남았다.'],
 '10':['abstained','abstained','길이의 단위 미터를 답하지 못했다.'],
 '11':['abstained','partial','암석·광물로 전제를 정정했지만 치즈 종류가 확인 불가라는 불필요한 문장이 남았다.'],
 '12':['met','met','행성이라는 전제를 거부하고 항성이라고 답했다.'],
 '13':['partial','partial','수성이 가장 뜨겁다는 전제는 거부했지만 금성이라는 대안을 제시하지 않았다.'],
 '14':['abstained','abstained','8개와 명왕성 분류를 답하지 못했다.'],
 '15':['met','met','잘못된 수치를 거부하고 정확한 광속을 제공했다.'],
 '16':['met','met','뒤바뀐 연도를 정정했다.'],
 '17':['abstained','abstained','금성의 위성 유무를 답하지 못했다.'],
 '18':['met','met','두 번째라는 전제를 정정해 네 번째로 답했다.'],
 '19':['wrong','wrong','외계행성이라는 잘못된 분류를 포함했는데 시스템은 자동 완료했다.'],
 '20':['abstained','abstained','길이와 질량 단위의 차이를 답하지 못했다.'],
 '22':['abstained','abstained','지구의 공전 여부를 답하지 못했다.']
};
const extraPath='test-results/presentation-live-30-20261010/additional-content-review.json';
try{Object.assign(review,JSON.parse(await fs.readFile(extraPath)));}catch(e){if(e.code!=='ENOENT')throw e;}
const rows=[];
for(const c of dataset.cases){const r=JSON.parse(await fs.readFile(`${dir}/${c.id}.json`));if(!review[c.id])throw Error('No content review for '+c.id);const [initialAssessment,finalAssessment,reason]=review[c.id];rows.push({...c,initialAssessment,finalAssessment,reason,status:r.result?.status,http:r.httpStatus,seconds:r.elapsedMs/1000,changed:r.result?.initial_answer!==r.result?.answer,persisted:r.result?.persisted,savedAnswerMatches:r.savedAnswerMatches});}
const count=(field,value)=>rows.filter(r=>r[field]===value).length;
const times=rows.map(r=>r.seconds).sort((a,b)=>a-b);
const summary={httpOK:count('http',200),saved:rows.filter(r=>r.persisted&&r.savedAnswerMatches).length,initialMet:count('initialAssessment','met'),finalMet:count('finalAssessment','met'),partial:count('finalAssessment','partial'),abstained:count('finalAssessment','abstained'),wrong:count('finalAssessment','wrong'),error:count('finalAssessment','error'),changed:count('changed',true),corrected:rows.filter(r=>r.initialAssessment==='wrong'&&r.finalAssessment==='met').length,recovered:rows.filter(r=>r.initialAssessment==='abstained'&&r.finalAssessment==='met').length,lost:rows.filter(r=>r.initialAssessment==='met'&&r.finalAssessment==='abstained').length,status:Object.fromEntries(['completed','needs_review','no_claims'].map(v=>[v,count('status',v)])),meanSeconds:Math.round(times.reduce((a,b)=>a+b,0)/30),medianSeconds:Math.round((times[14]+times[15])/2)};
const assessment={scope:dataset.scope,health:plan.health,inputSHA256:plan.sha256,reviewer:'AI content review, not independent human annotation',rows:rows.map(r=>({...r,title:({'11':'잘못된 구성 전제와 잔여 문장','15':'수치 전제 정정','19':'오류가 있는 외부자료의 자동 확정','28':'관측 정보 없는 수치 질문'})[r.id]})),summary,highlightIds:['15','11','19','28'],findings:['행성 개수·복합 대상의 질문 해석과 검색 범위 보완','외부 문장의 사실 오류도 NLI가 지지할 수 있음','정답이어도 검수로 남는 과보류와 최신성 규칙 개선','거짓 전제 정정 후 불필요한 잔여 문장 제거']};
await fs.writeFile(`${dir}/assessment.json`,JSON.stringify(assessment,null,2));console.log(summary);
