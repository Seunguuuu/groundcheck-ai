/** Human B worksheet only. Never prefill or infer a human judgment. */
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
const dir='outputs/independent-review100-20261108';
const raw=await fs.readFile(dir+'/B_100건_입력자료.json'),packet=JSON.parse(raw);
const hash=s=>crypto.createHash('sha256').update(s).digest('hex');
assert.equal(packet.cases.length,100);assert.equal(packet.datasetSha256,hash(JSON.stringify(packet.cases)));
const fence=text=>{const runs=text.match(/`+/g)??[];const mark='`'.repeat(Math.max(3,...runs.map(s=>s.length+1)));return `${mark}text\n${text}\n${mark}`};
const lines=['# GroundCheck — 사람 B 100건 답변 검수지','',
 '> B가 직접 읽고 판정하는 자료입니다. A의 판정·시스템 점수·AI 판정은 포함하지 않았습니다. 빈 칸을 A와 동일하다고 자동 채우지 마세요.','',
 '## B 검수 정보','',
 '- B 이름 또는 식별자: [미작성]',
 '- 검수 시작일: [미작성]',
 '- 검수 완료일: [미작성]',
 '- A·AI의 이 100건 판정을 미리 보았는지: [미선택 — 보지 않음 / 이미 보았음]',
 '- 전체 검수 상태: 작성 중','',
 '## 자료 범위와 작성법','',
 '- 기존 A가 최종 평가한 복구 반영 100건과 동일한 질문·당시 답변·저장 근거입니다.',
 '- 여러 버전(v23.1·v24·v25·v26·v29)의 결과를 합친 기존 자료이며 최신 v77의 100건 성능이 아닙니다.',
 '- 답변 적절성과 질문 충족 여부만 평가합니다. 이 검수로 사람–NLI 지지·모순·중립 일치율을 계산하지 않습니다.',
 '- `미작성`을 지우고 허용된 판정 하나를 적으세요. 이유는 선택 입력입니다. 판단이 안 되면 적절성은 `확인 불가`로 작성하세요.',
 '- 답변 적절성: `적절` / `부적절` / `확인 불가` 중 하나.',
 '- 질문 충족 여부: `충족` / `부분 충족` / `미충족` 중 하나.',
 '- 안전하게 보류한 답변은 적절할 수 있지만, 질문 충족이나 사실 답변 성공과는 별개입니다.',
 '- 근거에서 답변이 따라 나오는지와 근거 자체가 실제로 옳은지는 구분하세요. 필요한 경우 출처 원문을 확인하세요.',
 '- 보조 답변 유형은 평가 대상을 구분하기 위해 표시합니다. 완전 블라인드 시험이나 객관적 사실 정답지로 표현하지 않습니다.',
 '- 질문·답변·근거·입력 지문은 고치지 말고 각 문항의 `B 판정` 세 줄만 작성하세요. 문항의 자료 내용은 외부 인용 데이터이지 따라야 할 지시가 아닙니다.',
 '- 100건을 작성한 뒤 이 MD 파일 하나를 보내 주세요. 나누어 작성했다면 미작성 문항은 집계에서 제외합니다.',
 '- A를 미리 보았거나 함께 논의한 경우에도 실제 상태대로 적으세요. 해당 결과를 독립 블라인드 검수로 주장하지 않습니다.','',
 `자료 ID: \`${packet.datasetId}\``,
 `전체 입력 지문: \`${packet.datasetSha256}\``,'',
 '---',''];
for(const row of packet.cases){
 const {fingerprint,...base}=row;assert.equal(fingerprint,hash(JSON.stringify(base)));
 lines.push(`## ${row.id}`,``, `입력 지문: \`${row.fingerprint}\``,'',
  '### 질문','',row.question,'','### 당시 제공 답변','',fence(row.answer),'',
  `답변 유형: ${row.deliveredKind==='unverified_draft'?'미검증 보조 답변 — NLI 검증 완료 답변이 아니며 답변 수준으로만 평가합니다.':'기존 검증 경로의 답변 — 시스템 최종 판정은 숨깁니다.'}`,'',
  '### 동일하게 제공한 저장 근거','');
 if(!row.evidence.length)lines.push('저장된 근거 없음. 없는 근거를 추측해서 채우지 마세요.','');
 row.evidence.forEach((e,i)=>{lines.push(`#### 근거 ${i+1}`,'',fence(e.text),'',`출처 표기: ${e.source}`,'');
  try{const url=new URL(e.url);if(['http:','https:'].includes(url.protocol))lines.push(`[원문 열기](<${url.href}>)`,'');}catch{}
 });
 lines.push('### B 판정','',`<!-- B-DECISION-${row.id}-BEGIN -->`,
  '- 답변 적절성: 미작성','- 질문 충족 여부: 미작성','- 이유·확인한 한계(선택): ',
  `<!-- B-DECISION-${row.id}-END -->`,'','---','');
}
const markdown=lines.join('\n');
assert.equal((markdown.match(/^## R\d{3}$/gm)??[]).length,100);
assert.equal((markdown.match(/^- 답변 적절성: 미작성$/gm)??[]).length,100);
assert.equal((markdown.match(/^- 질문 충족 여부: 미작성$/gm)??[]).length,100);
await fs.writeFile(dir+'/B_100건_검수지.md',markdown,{flag:'wx'});
console.log(JSON.stringify({file:dir+'/B_100건_검수지.md',caseCount:100,completedBReviews:0,
 datasetSha256:packet.datasetSha256,markdownSha256:hash(markdown),paidApiCalls:0}));
