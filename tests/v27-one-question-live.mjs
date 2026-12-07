// Human approved ONE question only. No retries or extra paid probes.
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {LiveBudget} from './lib/live-budget.mjs';
import {hasGeneratedAnswer,visibleSearchUsage} from './lib/no-answer-recovery.mjs';
if(process.env.LIVE_API_TEST!=='1')throw new Error('Explicit approval required');
const VERSION='question-first-v27-discovery-draft-delivery-20261026';
const run='test-results/v27-one-R052-20261026',out='outputs/v27-one-R052-20261026';
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const read=async p=>JSON.parse(await fs.readFile(p,'utf8'));
const sourceFile='test-results/v26-recovery17-20261026/R052.json';
const previousBytes=await fs.readFile(sourceFile),previous=JSON.parse(previousBytes);
assert.equal(sha(previousBytes),(await read('test-results/v26-recovery17-20261026/summary.json')).recordHashes.R052);
assert.equal(previous.result.status,'no_claims');assert.equal(hasGeneratedAnswer(previous),false);
const frozen=(await read('outputs/v27-local-20261026/v27_로컬검증과_화면확인.json')).codeHashes;
for(const [path,hash]of Object.entries(frozen))assert.equal(sha(await fs.readFile(path)),hash);
const py='import hashlib,json;from pathlib import Path;print(json.dumps({"backend/"+str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path("/app/app").rglob("*.py")}))';
const check=()=>assert.deepEqual(JSON.parse(execFileSync('docker',['exec','groundcheckai-api-1','python','-c',py],{encoding:'utf8'})),frozen);
check();const health=await(await fetch('http://127.0.0.1:8000/health')).json();
assert.equal(health.pipeline_version,VERSION);assert.equal(health.sql,true);assert.equal(health.nli_mode,'transformers');
const codeFingerprint=sha(JSON.stringify(frozen));await fs.mkdir(run);
await fs.writeFile(run+'/plan-before-inference.json',JSON.stringify({pipelineVersion:VERSION,codeHashes:frozen,
 codeFingerprint,health,id:previous.id,question:previous.question,sourceFile,sourceSHA256:sha(previousBytes),
 approval:'Human reduced scope to one question. R052 only; no retry or extra paid request.',
 humanLabelsSent:0},null,2),{flag:'wx'});
const budget=await LiveBudget.open(run+'-budget.json',{pipelineVersion:VERSION,codeFingerprint,maxUniqueQuestions:1,maxConnectionRetries:0});
const r={id:previous.id,question:previous.question,pipelineVersion:VERSION,startedAt:new Date().toISOString()};
const start=Date.now();
try{
 await budget.request(r.id,sha(r.question),{run});
 await fs.writeFile(run+'/R052.request-1.json',JSON.stringify({startedAt:r.startedAt,questionSHA256:sha(r.question)}),{flag:'wx'});
 console.log('START R052 only; no retries');
 const response=await fetch('http://127.0.0.1:8000/verify',{method:'POST',headers:{'content-type':'application/json'},
  body:JSON.stringify({question:r.question}),signal:AbortSignal.timeout(600000)});
 r.httpStatus=response.status;r.result=await response.json();r.visibleUsage=visibleSearchUsage(r.result);
 if(response.ok){
  assert.equal(r.result.pipeline_version,VERSION);
  const p=r.result.answer_coverage.execution_profile;
  assert.equal(p.llm_provider+':'+p.configured_llm_model,health.llm_mode);assert.equal(p.configured_nli_model,health.nli_model);
  const get=await fetch('http://127.0.0.1:8000/verify/'+r.result.thread_id),saved=await get.json();
  r.savedAnswerMatches=get.ok&&saved.answer===r.result.answer&&saved.pipeline_version===VERSION;
 }
 check();assert.equal(sha(await fs.readFile(sourceFile)),sha(previousBytes));
}catch(e){r.error=e.name+': '+e.message;}
r.elapsedMs=Date.now()-start;
const bytes=JSON.stringify(r,null,2);await fs.writeFile(run+'/R052.json',bytes,{flag:'wx'});
await budget.retire('Approved one-question request finished; no further paid calls authorized.');
const success=r.httpStatus===200&&r.savedAnswerMatches&&!r.error;
const generated=success&&hasGeneratedAnswer(r),draft=r.result?.answer_coverage?.reference_explanation;
const summary={planned:1,attempted:1,submissions:budget.data.events.length,retries:0,httpStatus:r.httpStatus,
 successfulStoredExecution:success,status:r.result?.status??'execution_unknown',generated,
 unverifiedDraftAvailable:success&&draft?.status==='unverified'&&!!draft.text,
 responseDelivery:r.result?.response_delivery,stopReason:r.error??null,
 sourceSHA256:sha(previousBytes),recordSHA256:sha(bytes),humanLabelsAdded:0,
 visibleReportedSearchCredits:r.visibleUsage?.visibleReportedCredits??0,completeBilling:false};
await fs.writeFile(run+'/summary.json',JSON.stringify(summary,null,2),{flag:'wx'});
await fs.mkdir(out,{recursive:true});
const coverage=r.result?.answer_coverage??{};
const detail={pipelineVersion:VERSION,summary,previousStatus:previous.result.status,
 previousAnswer:previous.result.answer,answer:r.result?.answer??null,
 draft:summary.unverifiedDraftAvailable?draft:null,questionPlan:coverage.question_plan,
 retrieval:coverage.retrieval,research:coverage.supplemental_research,
 claims:(r.result?.verdicts??[]).map(v=>({claim:v.claim,label:v.label,confidence:v.confidence,method:v.verification_method})),
 note:'One selected question, not measured general accuracy or proof of causal patch effect.'};
await fs.writeFile(out+'/R052_v27_1건_실제결과.json',JSON.stringify(detail,null,2),{flag:'wx'});
const queries=[...(coverage.retrieval??[]).map(x=>x.query),...(coverage.supplemental_research??[]).map(x=>x.query)];
const text=`# v27 주사위 1건 실제 시험\n\n질문: ${r.question}\n\n`+
 `HTTP: ${r.httpStatus??'미확인'} / 정상 저장: ${success?'예':'아니오'} / 상태: ${summary.status}. 검증 요청 1회, 재시도 0회.\n\n`+
 `## 결과\n\n검증 대상 사실 답변 생성: ${generated?'예':'아니오 또는 미확인'}. 미검증 초안: ${summary.unverifiedDraftAvailable?'있음':'없음 또는 미확인'}.\n\n`+
 `답변: ${r.result?.answer??'실행 결과 미확인'}\n\n`+
 `${summary.unverifiedDraftAvailable?'미검증 초안(검증 성공·NLI 점수·검증 답변 생성 수 제외): '+draft.text+'\n\n':''}`+
 `실제 검색어: ${queries.join(' / ')||'없음 또는 미확인'}.\n\n`+
 `질문 계획: ${coverage.question_plan?.status??'미기록'} / 최종 질문 충족: ${coverage.status??'미기록'}.\n\n`+
 `주장 판정: ${detail.claims.map(v=>v.label+' — '+v.claim).join('; ')||'없음'}.\n\n`+
 `## 범위\n\n이전 v26은 미생성이었다. 이번 단일 질문 결과만으로 검색 개선율·사실 정확도를 계산하지 않는다. `+
 `상태 no_claims와 초안 제공은 별개이며 초안을 검증 답변으로 바꾸지 않는다. 기존 결과·검수는 보존했다. `+
 `문항 안에서 여러 Gemini·검색 호출이 발생할 수 있다. 로그 관측 검색 크레딧 ${summary.visibleReportedSearchCredits}는 전체 청구액이 아니다. `+
 `시간 초과·실패를 자동 재실행하지 않았고 이번 승인 예산은 종료했다.\n`;
await fs.writeFile(out+'/R052_v27_1건_시험결과.md',text,{flag:'wx'});
console.log(JSON.stringify(summary));
