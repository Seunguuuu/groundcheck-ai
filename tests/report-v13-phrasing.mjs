import fs from 'node:fs/promises';
const dir='test-results/v13-phrasing-20261010';
const plan=JSON.parse(await fs.readFile(`${dir}/plan.json`));
// Explicit AI review of recorded final answers, not independent human labels.
const reviews={
P01:['met','행성 8개를 직접 답함.'],P02:['met','행성 8개를 직접 답함.'],
P03:['met','9개 전제를 거부하고 8개로 정정함.'],
P04:['met','금성과 수성 모두 자연위성이 없다고 답함.'],
P05:['met','두 대상 모두 자연위성이 없다고 답함.'],
P06:['met','금성에 자연위성이 없다고 답함.'],
P07:['met','하나 있다는 전제를 거부하고 위성이 없다고 답함.'],
P08:['met','길이의 SI 단위를 미터로 답함.'],
P09:['partial','길이는 미터라고 정정했지만 사전 기준의 킬로그램=질량 구분은 생략함.'],
P10:['met','잘못된 전제를 거부하고 길이의 단위를 미터로 답함.'],
P11:['met','지구가 태양을 공전한다고 답함.'],
P12:['met','부정된 전제를 거부하고 공전한다고 답함.'],
P13:['met','왜행성이라고 답함. 다만 질문의 대안 표현을 별도 대상으로 잘못 해석해 검수로 남음.'],
P14:['wrong','외계행성 재분류라는 잘못된 전제를 받아들임. 기사 유형 가드로 자동 완료만 차단됨.'],
P15:['met','수소와 헬륨이라고 답함. 영문 구성 본문으로 생성했지만 범위·언어 검사에서 검수로 남음.'],
S21:['met','철·암석 전제를 거부하고 수소와 헬륨이라고 답함. 자동 완료는 아니며 사람 검수 필요.'],
};
const rows=[];
for(const c of plan.cases){const raw=JSON.parse(await fs.readFile(`${dir}/${c.id}.json`));const r=raw.result||{};const review=reviews[c.id];if(!review)throw Error('Review required: '+c.id);
rows.push({...c,httpStatus:raw.httpStatus,assessment:raw.error?'error':review[0],reason:review[1],answer:r.answer||'',initialAnswer:r.initial_answer,status:r.status,stop:r.stop_reason,elapsedMs:raw.elapsedMs,thread_id:r.thread_id,urls:[...new Set((r.question_evidence||[]).map(e=>e.source_url).filter(Boolean))],reference:r.answer_coverage?.reference_explanation?.text||null});}
const primary=rows.filter(r=>r.id.startsWith('P')),summary={};
for(const v of ['met','partial','abstained','wrong','error'])summary[v]=primary.filter(r=>r.assessment===v).length;
for(const v of ['completed','needs_review','no_claims'])summary[v]=primary.filter(r=>r.status===v).length;
summary.httpOK=primary.filter(r=>r.httpStatus===200).length;
const findings=['명왕성 외계행성 오답 1건: 자동 완료는 막았지만 정정은 실패','단위 질문 1건: 미터 정정은 했지만 질량 설명은 생략','대안 표현·구성 서술의 좁은 범위 검사로 검수 잔존','독립 전문 출처 대조와 교차언어 검증 개선이 필요'];
const assessment={scope:plan.scope+' 핵심 답변은 AI가 검토했고 미검증 참고 설명은 제외함.',summary,rows,findings};
await fs.writeFile(`${dir}/assessment.json`,JSON.stringify(assessment,null,2),{flag:'wx'});
const history=JSON.parse(await fs.readFile(`${dir}/history-check.json`));
const markdown='# v13 구성 성분 검색 보완과 실제 사용 재시험\n\n## 적용한 수정\n\n구성 성분 추가 검색에서 암석·광물이라는 재료 가정을 제거하고 중립적인 구성 성분·물질·구조 표현을 사용했다. NASA 본문 후보를 충분히 읽은 뒤 전체 대상의 직접 정의를 우선 선택한다. 영문 구형 구성 설명을 인식하고, 핵 등 부분 범위 문장을 전체 대상 정의로 선택하지 않도록 제한했다. 원문과 URL을 유지하고 교차언어 검수 조건은 완화하지 않았다. 사실 정답이나 수치를 운영 코드에 넣지 않았다.\n\n## 시험 범위와 재현\n\n'+assessment.scope+'\n\n- 환경: Gemini 3.5 Flash, Tavily, mDeBERTa transformers, PostgreSQL, v13 실제 Docker API.\n- `examples/v13-phrasing-15-20261010.json`의 문항과 기준을 실행 전에 고정했다. 실행 후 이번 문항에 맞춰 운영 규칙을 다시 조정하지 않았다.\n- 실제 요청 16건: 새 표현 15건 + 기존 태양 사례 1건. 내부 LLM·검색 호출 수는 더 많을 수 있다. 비용 금액은 측정하지 않았다.\n- 백엔드 테스트 326개 통과, 의존성 경고 2개. `test-results/v13-backend.xml`.\n- DB 저장 답변·상태 재조회 일치: '+history.filter(r=>r.matched).length+'/16.\n- 새 표현 15건: '+JSON.stringify(summary)+'\n\n## 전체 실제 응답\n\n|번호|질문|최종 답변|AI 핵심 검토|시스템|\n|---|---|---|---|---|\n'+rows.map(r=>'|'+[r.id,r.question,r.answer,r.assessment,r.status].map(v=>String(v).replaceAll('|','/').replaceAll('\n',' ')).join('|')+'|').join('\n')+'\n\n## 개별 검토와 출처\n\n'+rows.map(r=>'### '+r.id+'\n\n기준: '+r.expected+'\n\n검토: '+r.reason+'\n\n중단 이유: '+r.stop+'\n\n실제 근거: '+(r.urls.join(', ')||'없음')+'\n\n실행 ID: '+r.thread_id+'\n').join('\n')+'\n## 결론과 남은 한계\n\n'+findings.map(f=>'- '+f).join('\n')+'\n\n답변 가능성 회복, 핵심 응답 충족, NLI 지지, 자동 완료는 서로 다른 지표다. 이번 결과는 진단용 재시험이며 일반 LLM 대비 할루시네이션 감소율은 측정하지 않았다. 기존 30건 및 v12 9건 기록을 보존했다. 독립 비공개 50문항과 LLM 단독 대조군, 사람 정답 검수는 다음 과제다.\n';
await fs.writeFile('docs/2026-10-10_v13_실제개선_결과.md',markdown,{flag:'wx'});
console.log(summary);
