import fs from 'node:fs/promises';
import {spawnSync} from 'node:child_process';
const dir='test-results/feedback-random-100-v17.1-20261015';
const {plan}=JSON.parse(await fs.readFile(`${dir}/plan-before-inference.json`));
const rows=await Promise.all(plan.cases.map(async c=>JSON.parse(await fs.readFile(`${dir}/${c.id}.json`))));
const quotas=rows.filter(r=>(r.result.answer_coverage.retrieval??[]).some(x=>(x.search_diagnostics?.source_errors??[]).some(e=>/^tavily:HTTP (432|433)$/.test(e))));
const wiki=rows.filter(r=>(r.result.answer_coverage.retrieval??[]).some(x=>(x.search_diagnostics?.source_errors??[]).some(e=>e.startsWith('wikipedia:HTTP'))));
const quotes=rows.filter(r=>r.result.completion_kind==='automatic_verified'&&r.result.answer_coverage.answer_provenance?.mode==='source_quote');
const payload=quotes.map(r=>({id:r.id,answer:r.result.answer,requirements:r.result.answer_coverage.checks??[]}));
const py=spawnSync('.venv/Scripts/python.exe',['-c',
 "import sys,json;sys.path.insert(0,'backend');from types import SimpleNamespace;from app.services.answer_extraction import choose_quote,quote_quality_reason;rows=json.load(sys.stdin);print(json.dumps([{'id':r['id'],'eligible':bool(r['requirements']) and all(choose_quote([SimpleNamespace(text=r['answer'])],q) is not None for q in r['requirements']),'format_reason':quote_quality_reason(r['answer'])} for r in rows],ensure_ascii=False))"],
 {input:JSON.stringify(payload),encoding:'utf8',env:{...process.env,PYTHONIOENCODING:'utf-8'},maxBuffer:1e6});
if(py.status!==0)throw Error(py.stderr);
const quoteReplay=JSON.parse(py.stdout);
const report={runtimeTested:'v17.1',latestCode:'v17.2',actual100:{httpOK:100,dbMatch:100,automatic:35,generatedAutomatic:20,quoteAutomatic:15,review:23,noClaims:42},
 quotaAffectedQuestionIds:quotas.map(r=>r.id),wikipediaHttpErrorQuestionIds:wiki.map(r=>r.id),quoteEligibilityReplay:quoteReplay,
 goal:80,goalAchieved:false,latest100Rerun:false,
 note:'Replay checks only old whole-answer extractive eligibility, not factual correctness or a prediction of latest live status. Human A/B review not performed.'};
const out='outputs/v17-development-20261015';
await fs.writeFile(`${out}/최종진단집계.json`,JSON.stringify(report,null,2),{flag:'wx'});
const rejected=quoteReplay.filter(r=>!r.eligible);
let md='# 보류 개선 결과와 80건 목표의 현재 상태\n\n';
md+='**80건 목표는 아직 달성하지 못했다.** 코드 개선 후 실제 100건을 실행했으나 검색 API의 요금제 한도 초과와 인용 적합성 오판이 확인됐다. 기록상 자동 완료 수를 실제 정답 수나 안전한 최종 성능으로 발표하면 안 된다.\n\n';
md+='## 실행 결과: v16 대비 v17.1\n\n| 지표 | 이전 v16 | 실험 v17.1 |\n|---|---:|---:|\n| HTTP 성공·DB 재조회 일치 | 100 | 100 |\n| 기록상 자동 완료 | 23 | 35 |\n| 자동 완료 중 생성 답변 | 23 | 20 |\n| 자동 완료 중 원문 인용 | 0 | 15 |\n| 검수 필요 | 19 | 23 |\n| 검증 주장 없음 | 58 | 42 |\n| 질문 직접 근거 선택 | 44 | 55 |\n\n';
md+=`최종 검색 진단 기준 Tavily HTTP 432/433이 기록된 질문은 **${quotas.length}건**, Wikipedia HTTP 오류가 기록된 질문은 **${wiki.length}건**이다. 서로 겹칠 수 있다. Wikipedia의 이전 오류는 HTTP 코드가 보존되지 않아 원인을 확정할 수 없다. 이후 코드는 실제 HTTP 상태를 기록하도록 수정했다. Tavily 본문 추출 기록도 98→50건으로 줄어들어 서비스 가용성 차이가 비교를 오염시켰다.\n\n`;
md+='Tavily 공식 안내에서 HTTP 432는 요금제 사용 한도 초과다. [공식 오류 코드 안내](https://help.tavily.com/articles/8645538886-understanding-http-errors). 계정의 사용량·요금제 한도 확인이 필요하다. 결제·요금제·지출 한도는 변경하지 않았다. 검색 한도 복구만으로 자동 완료 80건이 보장되는 것도 아니다.\n\n';
md+='## 분석 후 반영한 최신 안전 보완: v17.2\n\n- 짧고 완결된 원문만 인용한다. 표·편집 링크·메뉴·긴 목록·지시대명사로 시작하는 주어 불명확 문장을 제외한다.\n- 인용문에 질문 대상이 명시되어야 하고, 분류·수량 인용은 대상 자체를 직접 설명해야 한다. 관련 산업 기사나 회상 속 숫자를 질문의 직접 답처럼 쓰지 않는다.\n- Tavily 한도·인증·요청 속도 제한을 별도 진단한다. 한도 오류에는 프로세스 내 15분 차단, 속도 제한에는 60초 차단을 적용하고 대기 중 추가 요청을 하지 않는다.\n- 실패 응답을 한 시간 성공 캐시에 남기지 않는다. 상태 점검은 유료 API를 호출하지 않고 마지막 관찰 상태만 보여준다.\n- 향후 100건 실행 도구는 외부 검색 한도 초과가 발견되면 후속 질문을 중단하고 미실행을 분리한다.\n- 새 인용 정책을 적용하지 않은 과거 인용 기록은 화면에서 초기 실험 기록으로 표시한다. 원본 결과를 삭제하거나 사람이 검수한 것으로 바꾸지 않았다.\n\n';
md+=`기록상 인용 자동 완료 15건의 전체 답변 문자열을 새 인용 자격 조건으로 오프라인 재검사하면 ${rejected.length}건이 통과하지 못했다(${rejected.map(x=>x.id).join(', ')||'없음'}). 이는 인용 형식·대상 직접성 검사이며 사실 오답 판정도, 최신 전체 파이프라인의 재실행 결과도 아니다. 다른 원문 후보를 고를 수 있으므로 35에서 이 수를 빼 최신 완료율로 계산하지 않는다.\n\n`;
md+='현재 최신 코드는 **v17.2**, 오프라인 테스트 **416 통과·5 제외·경고 2건**, 프런트엔드 TypeScript 검사 통과다. 검색 한도가 복구되지 않아 최신 v17.2의 대량 실제 시험과 문제 사례의 유료 재시험은 진행하지 않았다. v17.1 100건 결과를 v17.2의 실측 성능으로 표시하지 않는다.\n\n';
md+='## 남은 순서\n\n1. Tavily 대시보드에서 사용량·계정 한도를 복구한다. 키를 채팅에 보낼 필요는 없다. 복구 후 API 컨테이너를 재시작하면 이전 일시 차단 상태도 초기화된다.\n2. 이끼·불가사리·규소·다스·나노·정사면체 등 인용 오판/표 손상 사례와 정상 대조 사례를 먼저 재시험한다. 특정 정답을 코드에 넣지 않는다.\n3. 오류 없는 검색 환경에서 동일 개발 100건을 재실행해 실제 최신 자동 완료 수를 측정한다. 성공·보류·오류·미실행을 모두 분리한다.\n4. A의 실제 검수로 자동 완료의 오판을 측정한 뒤 추가 모델·검색 개선을 결정한다. 사람 검수 없이 80% 정확도나 할루시네이션 감소율을 주장하지 않는다.\n\n';
md+='기존 로그와 A 검수 파일은 보존했다. 상세 코드 변경은 `개선내역.md`, v16 77건 분류는 `v16-보류77건-진단.json`, v17.1 전체 원본은 `test-results/feedback-random-100-v17.1-20261015/`에 있다. 이 100건은 이미 개발에 노출되어 독립 평가가 아니며, 이번 A·B 검수는 미수행이다.\n';
await fs.writeFile(`${out}/개선결과및한계.md`,md,{flag:'wx'});
console.log(JSON.stringify({quotaQuestions:quotas.length,wikiHttpQuestions:wiki.length,quoteAutomatic:15,oldWholeQuotesRejectedByLatestEligibility:rejected.length,ids:rejected.map(x=>x.id)}));
