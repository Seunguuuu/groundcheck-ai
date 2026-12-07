import test,{before,after} from 'node:test';
import assert from 'node:assert/strict';
import {createElement} from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {createServer} from 'vite';
import react from '@vitejs/plugin-react';
import fs from 'node:fs/promises';
let server,Component,Changes,compare;
before(async()=>{server=await createServer({configFile:false,plugins:[react()],
 cacheDir:'test-results/v83-component-render-cache',server:{middlewareMode:true,hmr:false},appType:'custom'});
 Component=(await server.ssrLoadModule('/app/components/RevisionTimeline.tsx')).RevisionTimeline;
 Changes=(await server.ssrLoadModule('/app/components/RevisionChanges.tsx')).RevisionChanges;
 compare=(await server.ssrLoadModule('/app/lib/revisionChanges.ts')).compareRevision;});
after(async()=>{await server?.close();});
function render(coverage){return renderToStaticMarkup(createElement(Component,{answer:'합성 답변',coverage:{status:'partial',...coverage}}));}
test('typed evidence contract is shown as requirements, not factual proof',()=>{
 const html=render({verification_contract:{method:'verification-contract-v83',kind:'quantity',truth_judgment:false,
 required_evidence:['동일 대상·속성','수량·단위·근사 조건']}});
 assert.match(html,/수량·단위/);assert.match(html,/유형 구분만으로 사실이나 자동 완료를 확정하지 않습니다/);
});
test('atomic source path shows separate source and claim without combined confidence',()=>{
 const coverage={relation_path_verification:{method:'atomic-source-relation-path-v83',status:'verified_path',requires_review:false,
 comparisons:[{source_url:'https://example.org/a',relation:'member_of',leg_supported:true,
 input_snapshot:{premise:'원문 그대로',hypothesis:'별도 관계 명제'},raw_prediction:{confidence:.99,label:'supported'}}]}};
 const before=JSON.stringify(coverage),html=render(coverage);
 assert.match(html,/원문 그대로/);assert.match(html,/별도 관계 명제/);assert.match(html,/전체 신뢰도는 만들지 않습니다/);
 assert.equal(JSON.stringify(coverage),before);
});
test('unsafe links are not actionable source evidence',()=>{
 const html=render({relation_path_verification:{method:'atomic-source-relation-path-v83',status:'unverified_leg',requires_review:true,
 comparisons:[{source_url:'javascript:alert(1)',relation:'member_of',leg_supported:false}]}});
 assert.doesNotMatch(html,/href="javascript/);assert.match(html,/미확정/);
});
test('a local issuer-scope edit shows the exact before and after without claiming automatic verification',()=>{
 const trace={method:'issuer-draft-scope-repair-v149',status:'repaired',
  before:'원래 문장이다.',after:'일반 크기일 때, 원래 문장이다.',source_url:'https://www.w3.org/TR/WCAG22/'};
 const html=render({status:'partial',issuer_scope_repair:trace});
 assert.match(html,/답변의 적용 범위 보완/);
 assert.match(html,/처음 답변/);
 assert.match(html,/일반 크기일 때, 원래 문장이다/);
 assert.match(html,/자동 검증 완료나 사실 정정을 뜻하지 않습니다/);
 assert.match(html,/href="https:\/\/www\.w3\.org\/TR\/WCAG22\//);
 const held=render({status:'partial',issuer_scope_repair:{...trace,status:'review_required',source_url:'javascript:alert(1)'}});
 assert.match(held,/초안을 수정하지 않았어요/);
 assert.doesNotMatch(held,/조건 보완 후|href="javascript:/);
});
test('extra search shows foreign comparison original as review-only with matched basis and unit',()=>{
 const source={url:'https://science.nasa.gov/fixture',title:'Synthetic fixture',text:'| Planet | Mean Diameter (km) |',status:'needs_language_review',used_for_nli:false,
  comparison_scope:{status:'comparable_basis_and_unit',subject_count:2,basis_units:[{basis:'mean',unit:'km'}]}};
 const html=render({supplemental_research:[{query:'comparison',status:'no_new_evidence',candidates:1,reason:[],evidence:[],
  foreign_official_candidates:[source,{...source,url:'javascript:alert(1)',comparison_scope:{status:'scope_or_unit_held',subject_count:1}}]}]});
 assert.match(html,/같은 기준·단위 확인 · 평균 지름 \(km\)/);
 assert.match(html,/한 대상만 비교 항목에 나옴 · 비교 보류/);
 assert.match(html,/NLI 판정·자동 검증에 사용하지 않았습니다/);
 assert.match(html,/href="https:\/\/science\.nasa\.gov\/fixture"/);
 assert.doesNotMatch(html,/href="javascript/);
});
test('long comparison tables keep headers and rows distinct and show search stage counts',()=>{
 const html=render({supplemental_research:[{query:'table',status:'no_new_evidence',candidates:1,reason:[],evidence:[],
   search_stage_counts:{tavily_primary_pages_found:8,tavily_urls_sent_to_extract:2,tavily_primary_pages_with_body:1,
    tavily_below_default_urls:1,tavily_heading_only_urls:1,tavily_focused_scope_rejections:2,
    primary_body_passages:3,scope_eligible_windows:0,review_only_windows:1,review_scope_matched:1,adopted_windows:0},
   foreign_official_candidates:[{url:'https://example.org/fixture',title:'Fixture',text:null,used_for_nli:false,
    table_excerpt:{header:{line:1,text:'| Planet | Mean Diameter |'},rows:[{line:3,text:'| Jupiter | 130,000 |'},{line:72,text:'| Saturn | 115,000 |'}],table_line_count:72}}]}]});
 assert.match(html,/기관 URL 발견 8개/);assert.match(html,/범위 일치 1개.*검증 근거로 채택 0개/);
 assert.match(html,/기존 점수 기준 미달 URL 1개 · 제목으로 확보한 추가 확인 슬롯 1개/);
 assert.match(html,/대상·속성 범위가 맞지 않아 본문 추출 전 제외 2개/);
 assert.match(html,/열 제목 · 1줄<\/small><blockquote[^>]*>\| Planet \| Mean Diameter \|<\/blockquote>/);
 assert.match(html,/관련 행 · 72줄<\/small><blockquote[^>]*>\| Saturn \| 115,000 \|<\/blockquote>/);
});
test('a blocked first search and basis-specific reuse explain that no extra claim search ran',()=>{
 const html=render({
   supplemental_research:[{query:'comparison table',status:'no_new_evidence',candidates:0,reason:[],evidence:[],
     primary_origin_trigger:'source_policy_blocked'}],
   claim_retrieval:[{claim:'같은 적도 지름 기준의 주장',note:'재사용',scoped_reused_count:1,selected:0,searched:false,cached:false}],
 });
 assert.match(html,/기존 추가 검색 1회를 기관 원문 탐색에 사용/);
 assert.match(html,/같은 기준으로 재대조한 기존 원문 1개 · 추가 검색 없음/);
});
test('adopted original is explicitly distinguished from a neural verdict',()=>{
 const original={adopted:true,used_for_nli:false,source_title:'Reference table',source_url:'https://nasa.gov/fixture'};
 const html=render({structured_original_adoption:original,supplemental_research:[{
    query:'institutional table',status:'structured_original_adopted',candidates:1,reason:[],
    evidence:[{id:'raw',source:'Reference table',text:'| Diameter (km) | 130,000 | 115,000 |'}]}]});
 assert.match(html,/기관 원문 채택 · 수치 직접 대조/);
 assert.match(html,/NLI 미실행, 사람 검수 필요/);
 assert.match(html,/130,000/);
});
test('official catalog success and fallback are distinguishable in search history',()=>{
 const renderTrace=(status)=>render({retrieval:[{query:'공식 행성 데이터 목록',status:'structured_original_adopted',
   candidates:1,selected:1,official_catalog_lookup:{status,url:'https://nssdc.gsfc.nasa.gov/planetary/factsheet/',direct_requests:1}}]});
 assert.match(renderTrace('adopted'),/공식 데이터 목록 직접 확인 · 일반 검색 미사용/);
 assert.match(renderTrace('fetch_failed'),/공식 데이터 목록 조회 실패 · 일반 검색으로 보완/);
});
test('common evidence pipeline separates source discovery, answer delivery and NLI agreement',()=>{
 const html=render({evidence_pipeline:{method:'common-evidence-pipeline-v114',
   attempts:[{stage:'initial',route:'source_search',tavily_candidate_urls:8,body_windows:3,adopted_windows:1}],
   admission:{retained_windows:1,primary_windows:1,answer_claims_with_source:1,structured_original_adopted:true},
   delivery:{fact_answer_available:true,answer_has_attached_source:true,unverified_draft:false},
   verification:{nli_claims:0,structured_only:true,automatic_completion:false},
   bottlenecks:{official_original:'primary_body_missing',nli_labels:{supported:0,refuted:0,neutral:0},
      raw_neutral_pairs:0,raw_pairs:0,source_policy_hold:true,question_polarity_hold:true,comparison_missing:0},
   human_nli_agreement:{matched:0,comparable:0,rate:null}}});
 assert.match(html.replaceAll('<!-- -->',''),/Tavily 후보 URL 8개.*본문 3구간.*채택 1구간/);
 assert.match(html,/표·수식 직접 대조 \(NLI 미실행\)/);
 assert.match(html,/비교할 동일 주장 판정 없음/);
 assert.match(html,/기관 본문 미확보/);
 assert.match(html,/출처 정책상 사람 검수 필요/);
 assert.match(html,/원래 예·아니요 질문의 판정 미확정/);
});
test('exact symbol proof is visibly distinct from disagreeing original NLI',()=>{
 const html=render({polarity_audit:{status:'confirmed_relation',requires_review:false,lead:'아니요',
  symbol_value_proof:{method:'exact-source-element-symbol-v86',question_value:'N',source_value:'Na',source_fact_nli_confidence:.98},
  comparisons:[{explicit_predicate_polarity_consistent:false,raw_prediction:{label:'supported',confidence:.94}}]}});
 assert.match(html,/질문 후보 N \/ 원문 기호 Na/);
 assert.match(html,/원질문의 NLI 방향이 원문 기호와 달라/);
 assert.match(html,/별도 원명제 NLI: supported/);
});

const snapshot=(iteration,answer,verdicts=[],action='complete')=>({iteration,answer,verdicts,decision:{action,reasons:['저장된 사유']}});
const verdict=(claim,label='supported',evidence)=>({id:claim,claim,label,confidence:.95,explanation:'저장 판정',evidence});
function renderChanges(steps){return renderToStaticMarkup(createElement(Changes,{steps}));}

test('stored loop exposes exact sentence changes and the preceding retry decision',()=>{
 const steps=[snapshot(0,'검증할 답변이 없습니다.',[],'repair'),snapshot(1,'먼저 생성한 문장입니다. 같은 문장입니다.',
  [verdict('먼저 생성한 문장입니다.','refuted')],'refine'),snapshot(2,'새 표현으로 변경했습니다. 같은 문장입니다.',[verdict('새 표현으로 변경했습니다.')])];
 const before=JSON.stringify(steps),html=renderChanges(steps);
 assert.match(html,/최초 검증.*1차 재검증.*2차 재검증/);
 assert.match(html,/이전 회차에서 선택한 처리 · 원문 보완 후 전체 주장 재검증/);
 assert.match(html,/<del>먼저 생성한 문장입니다\.<\/del>/);
 assert.match(html,/<ins>새 표현으로 변경했습니다\.<\/ins>/);
 assert.doesNotMatch(html.slice(html.indexOf('<h4>2차 재검증</h4>')),/<(?:del|ins)>같은 문장입니다/);
 assert.equal(JSON.stringify(steps),before);
});

test('an unchanged answer can change evidence and its original automatic verdict independently',()=>{
 const answer='같은 문장입니다.',oldSource={source:'이전 출처',source_url:'https://example.org/old',text:'이전 원문'},newSource={source:'다음 출처',source_url:'https://example.org/new',text:'다음 원문'};
 const html=renderChanges([snapshot(0,answer,[verdict(answer,'neutral',oldSource)],'research'),snapshot(1,answer,[verdict(answer,'supported',newSource)])]);
 assert.match(html,/답변 그대로 · 재검증/);assert.match(html,/대표 근거 교체/);assert.match(html,/중립 → 지지/);
 assert.match(html,/이전 원문/);assert.match(html,/다음 원문/);assert.match(html,/href="https:\/\/example\.org\/new"/);
 assert.doesNotMatch(html,/<(?:del|ins)>/);
});

test('a return to the first answer is visible in both views without implying correction',()=>{
 const initial='첫 답변입니다.', moved='두 번째 답변입니다.';
 const steps=[snapshot(0,initial),snapshot(1,moved),snapshot(2,initial),snapshot(3,initial)];
 for (const html of [renderChanges(steps),renderToStaticMarkup(createElement(Component,{answer:initial,steps}))]) {
   assert.match(html,/답변 문장 변경/);
   assert.match(html,/첫 답변 문구로 돌아감/);
   assert.match(html,/답변 그대로 · 재검증/);
 }
});

test('human review is not a new automatic round and missing rounds are not inferred',()=>{
 const first=snapshot(0,'같은 문장입니다.'), human={...snapshot(0,'다른 문장입니다.'),phase:'human_review'};
 const one=renderChanges([first,human]);assert.match(one,/최초 검증만 기록됐습니다/);assert.doesNotMatch(one,/다른 문장입니다/);
 const gap=renderChanges([first,snapshot(2,'다른 문장입니다.')]);
 assert.match(gap,/연속된 이전 회차 기록이 없어/);assert.doesNotMatch(gap,/<ins>|<del>|다시 검증한 이유/);
});

test('evidence IDs do not fabricate changes and duplicate sentence occurrences are retained',()=>{
 const answer='같은 문장입니다.', evidence={source:'출처',source_url:'https://example.org/ref',text:'원문'};
 const a=snapshot(0,`${answer} ${answer}`,[verdict(answer,'supported',{...evidence,id:'old'})]);
 const b=snapshot(1,answer,[verdict(answer,'supported',{...evidence,id:'new'})]);
 const change=compare(a,b);
 assert.deepEqual(change.removed,[answer]);assert.deepEqual(change.added,[]);
 assert.deepEqual(change.removedSources,[]);assert.deepEqual(change.addedSources,[]);
});

test('legacy unknown model provenance and unsafe source URL do not appear as confirmed data',()=>{
 const claim='같은 문장입니다.',evidence={text:'출처 원문',source:'출처',source_url:'javascript:alert(1)'};
 const a=snapshot(0,claim,[{...verdict(claim),human_reviewed:true}], 'repair');
 const b=snapshot(1,claim,[verdict(claim,'supported',evidence)]);
 const html=renderChanges([a,b]);assert.match(html,/미기록 1/);assert.doesNotMatch(html,/동일 문장 판정 변경/);
 assert.match(html,/대표 근거 추가/);assert.doesNotMatch(html,/href="javascript/);
});

test('original question polarity has its own before and after display',()=>{
 const first=snapshot(0,'같은 답변입니다.',[],'research'),last=snapshot(1,first.answer);
 first.answer_coverage={polarity_audit:{status:'unconfirmed',requires_review:true}};
 last.answer_coverage={polarity_audit:{status:'confirmed_relation',verified_direct_answer:'no'}};
 const html=renderChanges([first,last]);assert.match(html,/원래 질문 대조:<\/strong> 미확정 → 아니요 방향 확인/);
});

test('archived RGB and sodium runs show changes without rerunning them',async t=>{
 async function load(file){try{return JSON.parse(await fs.readFile(file,'utf8')).result.revision_history;}
   catch(e){if(e.code!=='ENOENT')throw e;return null;}}
 const rgb=await load('test-results/final-v23-1-100-20261026/R071.json');
 const sodium=await load('test-results/v84-paired-20261111/N002.json');
 if(!rgb||!sodium){t.skip('Archived cases unavailable');return;}
 const rgbHtml=renderChanges(rgb),sodiumHtml=renderChanges(sodium);
 assert.match(rgbHtml,/최초 검증.*1차 재검증.*2차 재검증/);
 assert.match(rgbHtml,/<ins>각 채널에 8비트를 사용하는 24비트 RGB/);
 assert.doesNotMatch(rgbHtml,/당시 기록:<\/strong>[^<]*중단/);
 assert.match(sodiumHtml,/답변 그대로 · 재검증/);assert.match(sodiumHtml,/같은 문장의 연결 근거 변경/);
});
