/** Pure and rendered-component diagnostics. No model, network, DB or real review writes. */
import test, {before, after} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import {createElement} from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {createServer} from 'vite';
import react from '@vitejs/plugin-react';
import {adoptionOverview, diagnosticCount} from '../app/lib/adoptionDiagnostics.ts';
import {draftRejection, hasUnverifiedDraft} from '../app/lib/draftDelivery.ts';
import {reviewAnswerView,unconfirmedQuestionParts} from '../app/lib/reviewAnswerView.ts';

test('review view exposes generated low-confidence claims without upgrading the verdict', () => {
  const supported='대학은 용인에 있습니다.';
  const neutral='이전에는 다른 캠퍼스도 있었습니다.';
  const low='해당 캠퍼스는 오래전에 이전했습니다.';
  const refuted='대학은 제주에 있습니다.';
  const answer=[supported,neutral,low,refuted].join(' ');
  const claims=[{text:supported,label:'supported',confidence:.99},{text:neutral,label:'neutral',confidence:.9},
    {text:low,label:'supported',confidence:.65},{text:refuted,label:'refuted',confidence:.98}];
  const original=JSON.stringify(claims);
  const view=reviewAnswerView('needs_review',answer,claims);
  assert.deepEqual(view.supported,[supported]);
  assert.deepEqual(view.provisional,[neutral,low]);
  assert.deepEqual(reviewAnswerView('no_claims',answer,claims).provisional,[]);
  assert.equal(JSON.stringify(claims),original);
});

test('review preview does not expose conflicts, supersets of known refutations, or wording exclusions', () => {
  const refuted='대학은 제주에 있습니다.';
  const extended='자료에 따르면 '+refuted;
  const conflict='설립 시점은 다릅니다.';
  const scoped='설립 일자는 6월 1일입니다.';
  const answer=[extended,conflict,scoped].join(' ');
  const claims=[{text:refuted,label:'refuted',confidence:.99},{text:extended,label:'neutral',confidence:.9},
    {text:conflict,label:'neutral',confidence:.9,verificationMethod:'conflicting_evidence'},
    {text:scoped,label:'neutral',confidence:.9}];
  assert.deepEqual(reviewAnswerView('needs_review',answer,claims,{requires_revision:true,findings:[{claim:scoped}]}).provisional,[]);
});
import {jobWaitHint} from '../app/lib/jobWaitHint.ts';
import {parseObservedReview,validateObservedHashes,observedProgress} from '../app/lib/observedNliReview.ts';

let server, RevisionTimeline, DraftAnswer, ReviewAnswer;
test('v77 relation gain and search redirect are separate from adoption and truth',()=>{
  const coverage={status:'partial',supplemental_research:[{query:'관계 검색',attribute:'planned_fact',status:'no_new_evidence',candidates:1,
    reason:[],evidence:[],search_redirect:{method:'stagnant-relation-redirect-v77',from_query:'원명제 검색',to_query:'분류 관계 검색',
      additional_search_requests:0,truth_judgment:false,completion_policy_unchanged:true},semantic_relevance:{
      relation_novelty:{method:'requested-relation-gain-v77',background_extension_checks:1,truth_judgment:false,
        changes_completion_policy:false,known_evidence_preserved:true,samples:[{candidate_text:'가람의 색상은 파랗다.',known_text:'가람은 마루류이다.',note:'배경 확장'}]}}}]};
  const before=JSON.stringify(coverage);
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'부분 설명',coverage}));
  assert.match(html,/배경 확장 구간 제외 1회/);assert.match(html,/추가 채택 구간 0개/);
  assert.match(html,/기존 두 번째 슬롯을 분류 간 관계 탐색으로 바꿨습니다/);
  assert.match(html,/정답을 확정한 것도 아닙니다/);assert.equal(JSON.stringify(coverage),before);
});
test('v77 context-only adoption reason is not counted as adopted or malformed',()=>{
  const result=adoptionOverview({semantic_relevance:{selected:1,selected_ids:[0]},adoption_audit:{method:'evidence-adoption-v36',
    semantic_selected_count:1,adopted_count:0,web_corroboration_status:null,web_candidate_pages:null,
    candidates:[{candidate_index:0,reason:'background_only_extension'}]}});
  assert.equal(result.recorded,true);assert.equal(result.adopted,0);
  assert.equal(result.reasons[0].label,'기존 분류 반복·주변 속성만 추가');
});
test('v76 display identity and measurement scope remain diagnostics, not source rewriting or approval',()=>{
  const coverage={status:'partial',retrieval:[{query:'분류',status:'ready',selected:0,semantic_relevance:{novelty_filter:{
    method:'available-context-budget-v69',already_available_windows:2,existing_evidence_discarded:false,
    additional_selector_calls:0,truth_judgment:false,identity_policy:'display-context-identity-v76'}}}],
    polarity_audit:{status:'unconfirmed',comparisons:[{classification_admission:{confirmation_eligible:false,
      measurement_parent_scope:{method:'measurement-parent-observation-v76',truth_judgment:false,
        confirmation_eligible:false,source_rewritten:false}}}]}};
  const before=JSON.stringify(coverage);
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'부분 설명',coverage}));
  assert.match(html,/NLI 원문을 바꾸지 않습니다/);assert.match(html,/새 부정·한정이 붙은 긴 문맥은 단순 중복으로 버리지 않습니다/);
  assert.match(html,/전체 원문을 관찰용 NLI로 전달/);assert.match(html,/높은 점수만으로 소속·비소속을 자동 확정하지 않습니다/);
  assert.equal(JSON.stringify(coverage),before);
});
test('v75 relation candidate counts are retrieval diagnostics, not NLI or automatic completion',()=>{
  const coverage={status:'partial',retrieval:[{query:'분류 검색',status:'ready',selected:0,
    semantic_relevance:{relation_budget:{method:'copied-relation-budget-v75',truth_judgment:false,
      changes_completion_policy:false,candidate_by_role:{requested_relation:2,subject_classification_context:3,background:19}}}}]};
  const before=JSON.stringify(coverage);
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'부분 사실',coverage}));
  assert.match(html,/요청 관계 명시 2개/);assert.match(html,/대상의 분류 문맥 3개/);
  assert.match(html,/다른 분류에 속한다는 설명만으로 비소속을 확정하지 않으며/);
  assert.equal(JSON.stringify(coverage),before);
});
test('v75 missing or invalid relation counts are not fabricated as zero',()=>{
  const coverage={status:'partial',retrieval:[{query:'분류 검색',status:'ready',selected:0,
    semantic_relevance:{relation_budget:{method:'copied-relation-budget-v75',truth_judgment:false,
      changes_completion_policy:false,candidate_by_role:{requested_relation:-1,background:NaN}}}}]};
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'부분 사실',coverage}));
  assert.match(html,/요청 관계 명시 미기록/);assert.doesNotMatch(html,/요청 관계 명시 0개/);
  const legacy=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'부분 사실',coverage:{status:'partial'}}));
  assert.doesNotMatch(legacy,/분류 근거 후보 배정/);
});
test('v71 exact quantity audit remains separate from unchanged raw NLI and completion',()=>{
  const coverage={status:'partial'};
  const steps=[{iteration:0,answer:'가람의 용량은 2000밀리리터이다.',verdicts:[{
    id:'quantity-fixture',claim:'가람의 용량은 2000밀리리터이다.',label:'neutral',confidence:0,
    relation_checks:[{source:'저장 원문',held:true,raw_prediction:{label:'refuted',confidence:.99,model:'fixture-transformer'},
      audit:{note:'출처 진위와 별도',checks:[{kind:'bound_quantity',status:'aligned',message:'단위 환산 일치'}],
        claim_events:[],evidence_events:[],claim_quantities:[],evidence_quantities:[],
        bound_quantity:{method:'owner-quantity-comparison-v71',status:'aligned',truth_judgment:false,source_relative_only:true,
          claim_bindings:[{owner:'가람',attribute:'용량',raw_value:'2000',unit:'밀리리터',normalized_value:'2000',dimension:'volume_ml'}],
          source_bindings:[{owner:'가람',attribute:'용량',raw_value:'2',unit:'리터',normalized_value:'2000',dimension:'volume_ml'}]}}}]}]}];
  const before=structuredClone(steps);
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{coverage,steps}));
  assert.match(html,/단위 계산 기록/);assert.match(html,/정책 적용 전 NLI: 모순/);
  assert.match(html,/자동 확정 보류/);assert.deepEqual(steps,before);
  const legacy=structuredClone(steps);
  delete legacy[0].verdicts[0].relation_checks[0].raw_prediction.model;
  const legacyHtml=renderToStaticMarkup(createElement(RevisionTimeline,{coverage,steps:legacy}));
  assert.match(legacyHtml,/단위 계산 기록/);
  assert.match(legacyHtml,/모델 출력과 점수가 확인되지 않았습니다/);
  assert.doesNotMatch(legacyHtml,/관계 확률 99%/);
});
test('v69 generated atomization and source novelty diagnostics are not truth approvals',()=>{
  const coverage={status:'partial',structured_answer:{status:'validated',atomic_expansions:[{
    method:'generated-classification-atomicity-v69',original:'가람은 누리가 아닌 마루입니다.',
    facts:['가람은 누리가 아닙니다.','가람은 마루입니다.'],source_premise_changed:false,truth_judgment:false}]},
    retrieval:[{query:'분류',selected:1,status:'ready',semantic_relevance:{novelty_filter:{
      method:'available-context-budget-v69',already_available_windows:3,existing_evidence_discarded:false,
      additional_selector_calls:0,truth_judgment:false}}}],
    polarity_audit:{status:'unconfirmed',requires_review:true,assertion_displayed:false,comparisons:[{classification_admission:{
      correction_context:{method:'explicit-classification-correction-v69',subject:'가람',requested_class:'누리',current_class:'마루',truth_judgment:false}}}]}};
  const before=structuredClone(coverage);
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{coverage}));
  assert.match(html,/생성 답변의 주장 분리 기록/);assert.match(html,/반복 구간 3개/);
  assert.match(html,/원문 전체의 NLI 결과와 방향 일치/);assert.match(html,/단정 응답 보류/);
  assert.deepEqual(coverage,before);
});
test('v68 scope hold has no invented NLI verdict and count scope is not truth approval',()=>{
  const coverage={status:'partial',answer_quality:{requires_revision:false,findings:[],scope_diagnostics:[{
    claim:'가람은 마루이다.',source_text:'가람은 마루로서, 약 100종이 알려져 있다.',
    code:'reported_count_not_classification',truth_judgment:false,note:'개수 한정과 분류를 분리합니다.',
    attribute_scope:{method:'count-qualification-scope-v68',attribute:'count',count_text:'100종',truth_judgment:false}}]},
    retrieval:[{query:'분류',status:'ready',selected:1,comparisons:[{left:'A',right:'B',
      nli_evaluated:false,scope_uncertain:true,conflict:false,
      scope_alignment:{action:'scope_hold',reason:'historical_and_current_classification_not_aligned'}}]}]};
  const before=structuredClone(coverage);
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{history:[],coverage}));
  assert.match(html,/NLI 미실행/);assert.match(html,/일치·중립·모순 판정이 아닙니다/);
  assert.match(html,/분류와 개수 속성/);assert.match(html,/참·거짓 판정은 별도/);
  assert.doesNotMatch(html,/정방향:|양방향 모순 조건 불충족|확률 없음/);
  assert.deepEqual(coverage,before);
});
before(async () => {
  server = await createServer({configFile: false, plugins: [react()], cacheDir: 'test-results/v36-component-render-cache',
    server: {middlewareMode: true, hmr: false}, appType: 'custom'});
  ({RevisionTimeline} = await server.ssrLoadModule('/app/components/RevisionTimeline.tsx'));
  ({DraftAnswer} = await server.ssrLoadModule('/app/components/DraftAnswer.tsx'));
  ({ReviewAnswer} = await server.ssrLoadModule('/app/components/ReviewAnswer.tsx'));
});
after(async () => {await server?.close();});

test('observed A-only review preserves real input identities and never invents human labels', async t => {
  const file=new URL('../outputs/v46-structured-20261107/nli-diagnostics-final/reviewer-A-blind.json',import.meta.url);
  let bytes;
  try { bytes=await fs.readFile(file,'utf8'); }
  catch(error) { if(error.code==='ENOENT' && process.env.GROUNDCHECK_REQUIRE_PRIVATE_REPLAYS!=='1') {t.skip('Private review inputs unavailable');return;} throw error; }
  const raw=JSON.parse(bytes);
  const pack=await validateObservedHashes(parseObservedReview(raw));
  assert.deepEqual(observedProgress(pack),{total:32,completed:0,unreviewable:0});
  assert.equal(pack.reviewer_id,'A');assert.ok(pack.pairs.every(p=>p.human_label===null));
  const altered=structuredClone(pack);altered.pairs[0].premise+=' 바뀐 문장';
  await assert.rejects(()=>validateObservedHashes(altered),/원문 지문/);
  assert.throws(()=>parseObservedReview({...pack,review_status:'confirmed'}),/미검수/);
});

async function missingReplay(file) {
  try { await fs.access(new URL(file, import.meta.url)); return false; }
  catch (error) {
    if (error.code === 'ENOENT' && process.env.GROUNDCHECK_REQUIRE_PRIVATE_REPLAYS !== '1') return true;
    throw error;
  }
}

test('readonly observed review API rejects unknown paths and handles present or unavailable archives', async () => {
  const {GET}=await server.ssrLoadModule('/app/api/nli-observed-review/route.ts');
  const response=await GET(new Request('http://localhost/api/nli-observed-review?set=observed32'));
  assert.equal((await GET(new Request('http://localhost/api/nli-observed-review?set=../../.env'))).status,400);
  if (await missingReplay('../outputs/v46-structured-20261107/nli-diagnostics-final/frozen-plan.json')) {
    assert.equal(response.status,503);
    assert.deepEqual(await response.json(),{error:'review_set_unavailable'});
    return;
  }
  assert.equal(response.status,200);
  const value=await response.json();assert.equal(value.pairs.length,32);
  assert.ok(value.pairs.every(p=>p.human_label===null));
  assert.equal(value.models,undefined);assert.equal(value.prediction,undefined);
});

test('synthetic controls stay separate from real observed pairs and start unreviewed', async () => {
  const {GET}=await server.ssrLoadModule('/app/api/nli-observed-review/route.ts');
  const response=await GET(new Request('http://localhost/api/nli-observed-review?set=controls8'));
  if (await missingReplay('../outputs/v48-classification-20261107/controls/frozen-plan.json')) {
    assert.equal(response.status,503);
    assert.deepEqual(await response.json(),{error:'review_set_unavailable'});
    return;
  }
  assert.equal(response.status,200);
  const pack=await validateObservedHashes(parseObservedReview(await response.json()));
  assert.equal(pack.dataset_role,'synthetic_language_controls_not_holdout');
  assert.deepEqual(observedProgress(pack),{total:8,completed:0,unreviewable:0});
  assert.equal(pack.review_status,'in_progress');
});

test('relation candidates are shown with citations and no automatic proof claim', () => {
  const coverage={status:'partial',issues:[],classification_relations:{status:'path_candidate',
    automatic_verified:false,note:'원문 연결 후보입니다.',subject:'가람',target:'하늘',
    edges:[{id:'e1',subject:'가람',relation:'member_of',object:'누리',source_url:'https://example.org/a',
      quote:'가람은 누리에 속합니다.',extracted_sentence:'가람은 누리에 속합니다.'}],
    paths:[{relation:'positive_path_candidate',edge_ids:['e1']}]}};
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'사실 설명',coverage}));
  assert.match(html,/출처별 분류 관계 연결 · 자동 판정과 별도/);
  assert.match(html,/경로만으로 자동 완료하지 않습니다/);
  assert.match(html,/가람은 누리에 속합니다/);assert.match(html,/https:\/\/example.org\/a/);
  assert.match(html,/관계별 NLI 미실행/);
});

test('A-only observed panel is separate from legacy two-reviewer workflows', async () => {
  const {ObservedNliReviewPanel}=await server.ssrLoadModule('/app/components/ObservedNliReviewPanel.tsx');
  const html=renderToStaticMarkup(createElement(ObservedNliReviewPanel));
  assert.match(html,/실제 입력쌍 · A 한 명 검수/);
  assert.match(html,/실제 오류 진단 32쌍 열기/);
  assert.match(html,/합성 언어 대조 8쌍 열기/);
  assert.match(html,/독립 2인 합의를 만들지 않습니다/);
});

test('predicate polarity hold is shown separately from unchanged raw NLI', () => {
  const coverage={status:'partial',issues:[],polarity_audit:{status:'predicate_scope_conflict',
    requires_review:true,assertion_displayed:false,comparisons:[{
      explicit_predicate_polarity_consistent:false,input_snapshot:{premise:'표본은 금속입니다.',hypothesis:'표본은 금속입니다'},
      raw_prediction:{label:'refuted',confidence:.99}}]}};
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'표본의 사실 설명',coverage}));
  assert.match(html,/긍정·부정 방향과 대조 결과가 일치하지 않아/);
  assert.match(html,/모델 원시 판정을 바꾼 것은 아닙니다/);
  assert.match(html,/별도 원명제 NLI: refuted/);
  assert.doesNotMatch(html,/근거 대조 응답:/);
});

test('unconfirmed direct proposal is not promoted to a final yes-no answer', () => {
  const coverage={status:'partial',issues:[],structured_answer:{status:'validated',
    limitations:[{question_span:'제작 수단',reason:'not_in_evidence'}],
    direct_answer:{proposed:'no',effective_proposal:'unconfirmed',inconsistent:false,assertion_displayed:false,
      note:'모델 제안'},removed_response_particles:[{fact_index:0,original:'아니요. 가람은 부품을 사용했습니다.',
      removed:'아니요. ',remainder:'가람은 부품을 사용했습니다.'}]},
    polarity_audit:{status:'withheld',requires_review:true,assertion_displayed:false,comparisons:[]}};
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'가람은 부품을 사용했습니다.',coverage}));
  assert.match(html,/단정 응답 보류/);
  assert.match(html,/원래 모델 응답어 분리 기록 · 검증된 답변 아님/);
  assert.doesNotMatch(html,/근거 대조 응답: 아니요/);
});

test('direct evidence omission is no-NLI not a fabricated neural verdict', () => {
  const coverage={status:'partial',issues:[],polarity_audit:{status:'unconfirmed',requires_review:true,
    assertion_displayed:false,comparisons:[],direct_evidence_rejections:[{nli_evaluated:false,
      reason:'requested_class_predicate_not_direct',source_url:'https://example.org',
      input_snapshot:{premise:'표본은 다른 분류입니다.',hypothesis:'표본은 금속입니다'}}]}};
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'표본은 다른 분류입니다.',coverage}));
  assert.match(html,/원명제 NLI에 사용하지 않은 근거/);
  assert.match(html,/NLI 미실행 · 거짓\/중립 판정이 아닙니다/);
  assert.doesNotMatch(html,/별도 원명제 NLI:/);
});

test('v72 parent conflict explains the actual rejection without inventing an NLI verdict',()=>{
  const coverage={status:'partial',polarity_audit:{status:'unconfirmed',requires_review:true,
    comparisons:[],direct_evidence_rejections:[{nli_evaluated:false,reason:'requested_class_predicate_not_direct',
      classification_admission:{reason:'opposing_requested_predicates_in_parent'},
      input_snapshot:{premise:'가람은 누리이다. 가람은 누리가 아니다.',hypothesis:'가람은 누리입니다'}}]}};
  const before=structuredClone(coverage);
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'확인 중',coverage}));
  assert.match(html,/같은 원문 안에 같은 대상·요청 분류의 긍정과 부정 진술/);
  assert.match(html,/NLI 미실행 · 거짓\/중립 판정이 아닙니다/);
  assert.doesNotMatch(html,/같은 대상의 요청 분류 여부를 직접 밝히지 않았습니다/);
  assert.deepEqual(coverage,before);
});

test('v72 bounded candidate diversity is displayed as selection not verification',()=>{
  const coverage={status:'partial',polarity_audit:{status:'conflict',requires_review:true,comparisons:[],
    candidate_selection:{method:'direct-polarity-diversity-v72',opposing_polarities_represented:true,
      additional_model_calls:0,selection_is_truth_judgment:false}}};
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'확인 중',coverage}));
  assert.match(html,/최대 2개 근거를 원명제 NLI로 비교/);
  assert.match(html,/문구의 방향 자체는 진위 판정이 아닙니다/);
});

test('v73 nominal-role and foreign-name diagnostics preserve their non-truth boundary',()=>{
  const coverage={status:'partial',polarity_audit:{status:'confirmed_relation',requires_review:false,
    comparisons:[{input_snapshot:{premise:'가람(영어: Garam 또는 Garamus)은 누리류의 동물이다.',hypothesis:'가람은 누리류입니다'},
      classification_admission:{method:'classification-admission-v63',confirmation_eligible:true,
        reason:'explicit_taxonomic_nominal_role',
        taxonomic_nominal:{method:'taxonomic-nominal-role-v73',subject:'가람',requested_class:'누리류',nominal_head:'동물',truth_judgment:false},
        alias_scope:{method:'labelled-name-scope-v73',metadata_spans:[],nli_premise_changed:false,truth_judgment:false}},
      raw_prediction:{label:'supported',confidence:.99}}]}};
  const before=structuredClone(coverage);
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'근거 문장',coverage}));
  assert.match(html,/명시적인 분류명과 뒤의 생물 명사구를 연결/);
  assert.match(html,/문형 해석은 사실 판정이 아니며/);
  assert.match(html,/NLI 입력 원문에서 별칭을 삭제하거나 바꾸지 않았습니다/);
  assert.deepEqual(coverage,before);
});

test('v74 explicit negative syntax is separate from neural refutation',()=>{
  const coverage={status:'partial',polarity_audit:{status:'unconfirmed',requires_review:true,
    comparisons:[{classification_admission:{method:'classification-admission-v63',confirmation_eligible:true,
      reason:'explicit_same_subject_negative_contrast',contrast_relation:{method:'explicit-negative-contrast-v74',
        subject:'가람',requested_class:'누리',other_class:'다온',self_opposing:false,truth_judgment:false}},
      raw_prediction:{label:'neutral',confidence:.99}}]}};
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'확인 중',coverage}));
  assert.match(html,/같은 주어의 명시적인 부정 연결 문형/);
  assert.match(html,/NLI 모순 판정과 방향 일치가 별도로 필요/);
  coverage.polarity_audit.comparisons=[];
  coverage.polarity_audit.direct_evidence_rejections=[{reason:'requested_class_predicate_not_direct',
    nli_evaluated:false,classification_admission:{reason:'self_opposing_classification_contrast'},
    input_snapshot:{premise:'가람은 누리가 아니라 누리입니다.',hypothesis:'가람은 누리입니다'}}];
  const held=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'확인 중',coverage}));
  assert.match(held,/같은 문장에서 동일 분류를 부정하고 다시 긍정하는 충돌/);
  assert.match(held,/NLI 미실행/);
});

test('v74 counterevidence search is a non-truth hint under the existing budget',()=>{
  const coverage={status:'partial',retrieval:[{query:'"가람" "누리" 아니다 아니라 속하지 분류 원문',
    selected:0,status:'ready',missing_relation_search:{strategy:'missing-classification-relation-v57',
      query_role:'original_membership_counterevidence',question_subject:'가람',question_target:'누리',source_terms:['다온'],
      requires_new_evidence:true,answers_question:false,truth_judgment:false,additional_search_requests:0}}]};
  const before=structuredClone(coverage);
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'부분 설명',coverage}));
  assert.match(html,/직접 부정 근거 재탐색/);assert.match(html,/모델의 모순 신호를 검색 힌트로만 사용/);
  assert.deepEqual(coverage,before);
});

test('structured limitations are question-bound metadata not NLI fact verdicts', () => {
  const coverage={status:'partial',issues:[],structured_answer:{status:'validated',
    limitations_are_verified:false,limitations:[{question_span:'요청한 제작 수단',reason:'not_in_evidence'}]}};
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'검증 대상 사실 문장',coverage}));
  assert.match(html,/사실 답변과 확인 한계 분리/);
  assert.match(html,/요청한 제작 수단/);
  assert.match(html,/직접 근거 미확보 · NLI 판정 대상 아님/);
  assert.match(html,/확인 한계가 남아 있어 자동 검증 완료가 아닙니다/);
  const invalid=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'처리 안내',coverage:{
    status:'missing',issues:[],structured_answer:{status:'invalid'}}}));
  assert.match(invalid,/원문 연결 확인 실패 · 검수 필요/);
});

test('actual NLI input formatting trace is visible without claiming semantic repair', () => {
  const coverage={status:'partial',issues:[],polarity_audit:{status:'unconfirmed',requires_review:true,
    proposition:'표본은 금속입니다',comparisons:[{raw_prediction:{label:'neutral',confidence:.9,
      input_preprocessing:{changed:true,semantic_rewrite:false,
        original_input:{premise:'**표본**은 금속이 아닙니다.',hypothesis:'표본은 금속입니다'},
        model_input:{premise:'표본은 금속이 아닙니다.',hypothesis:'표본은 금속입니다'},
        note:'정규화 전 별도 추론은 실행하지 않았습니다.'}}}]}};
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'검수용 설명',coverage}));
  assert.match(html,/NLI 실제 입력 · 표시 서식 정리/);
  assert.match(html,/보존한 근거 원문/);
  assert.match(html,/실제 모델 입력 근거/);
  assert.match(html,/부정·조건·수치는 바꾸지 않으며/);
  assert.match(html,/정규화 전 별도 추론은 실행하지 않았습니다/);
});

test('balanced single-web review is not described as multiple-source agreement', () => {
  const coverage={status:'answered',issues:[],retrieval_policy:{source_policy:{mode:'balanced',
    publisher_classification_is_truth:false,note:'출처 분류는 사실 판정이 아닙니다.'}},
    web_corroboration:{status:'review_candidates',requires_human_review:true,
      automatic_verified:false,independence:'unverified',evidence_ids:['one'],
      note:'본문 한 곳을 허용했으며 교차 대조 성공이 아닙니다.'}};
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'검수용 설명',coverage}));
  assert.match(html,/일반 웹 본문 후보/);
  assert.match(html,/균형 · 일반 웹은 검수용으로 허용/);
  assert.match(html,/자동 검증 완료가 아닙니다/);
  assert.doesNotMatch(html,/복수 웹 근거 교차 대조 · 사람 검수 필요/);
});

const row = () => ({query: '합성 대상의 특성', attribute: 'planned_fact', status: 'no_new_evidence',
  candidates: 19, evidence: [], reason: ['추가 확인 필요'],
  semantic_relevance: {status: 'selected', selected: 5, selected_ids: [0, 1, 2, 3, 4]},
  web_corroboration: {status: 'insufficient_sources', candidate_pages: 1},
  adoption_audit: {method: 'evidence-adoption-v36', semantic_selected_count: 5, adopted_count: 0,
    web_corroboration_status: 'insufficient_sources', web_candidate_pages: 1,
    candidates: Array.from({length: 5}, (_, i) => ({candidate_index: i, url: 'https://example.invalid/one',
      title: '합성 페이지', text_preview: 'DO_NOT_DISPLAY_CANDIDATE_TEXT', reason: 'source_policy_held', source_tier: 0}))}});
const draft = {status: 'unavailable', text: '', notice: '보조 답변 표시 조건 미충족',
  origin: 'llm_prior_knowledge', included_in_verification: false, usable_as_evidence: false};
const deliveryAudit = {method: 'advisory-focus-v36', eligible: false, issues: ['요청하지 않은 수치 순위가 있어 전체 초안을 보류했습니다.'],
  truth_judgment: false, nli_verified: false, factual_span_count: 1, policy: 'whole_response_reject_no_rewrite', note: 'Non-truth display gate'};
const renderCoverage = rows => renderToStaticMarkup(createElement(RevisionTimeline,
  {answer: '답변 보류', coverage: {status: 'abstained', supplemental_research: rows}, hideDraftReference: true}));

test('review default view only repeats whole recorded model-supported facts, raw answer preserved', () => {
  const answer='아니요. 미확정 반박 문장입니다. 기계는 물로 작동합니다.';
  const claims=[{text:'미확정 반박 문장입니다.',label:'neutral',confidence:.98},
    {text:'기계는 물로 작동합니다.',label:'supported',confidence:.99}];
  const before=JSON.stringify(claims), view=reviewAnswerView('needs_review',answer,claims);
  assert.deepEqual(view.supported,['기계는 물로 작동합니다.']);
  const html=renderToStaticMarkup(createElement(ReviewAnswer,{status:'needs_review',answer,claims}));
  const top=html.split('<details>')[0];
  assert.doesNotMatch(top,/아니요|미확정 반박 문장입니다/);
  assert.match(top,/기계는 물로 작동합니다/);
  assert.match(html,/원본 생성 답변 보기/);assert.match(html,/미확정 반박 문장입니다/);
  assert.equal(JSON.stringify(claims),before);
});

test('without a supported sentence the flagged draft is visible instead of a blank answer', () => {
  const answer='장치는 물의 흐름으로 작동합니다.';
  const html=renderToStaticMarkup(createElement(ReviewAnswer,{status:'needs_review',answer,
    claims:[{text:answer,label:'neutral',confidence:.93}]}));
  assert.match(html.split('<details>')[0],/생성된 참고 답변 · 검증 미확정.*물의 흐름/s);
  const hold=renderToStaticMarkup(createElement(ReviewAnswer,{status:'no_claims',answer:'근거 부족',stopReason:'원문 비교 불가',claims:[]}));
  assert.match(hold,/확정할 사실 답변이 없어 보류/);
  assert.match(hold,/원문 비교 불가/);
  assert.doesNotMatch(hold,/생성된 참고 답변/);
});

test('human labels and invented audit claims never become model supported view', () => {
  const a='원본 문장입니다.';
  assert.deepEqual(reviewAnswerView('needs_review',a,[{text:a,label:'supported',confidence:.99,humanReviewed:true}]).supported,[]);
  assert.deepEqual(reviewAnswerView('needs_review',a,[{text:'원본에 없는 문장',label:'supported',confidence:.99}]).supported,[]);
  assert.deepEqual(reviewAnswerView('needs_review',a,[{text:a,label:'supported',confidence:.99,automaticVerdict:null}]).supported,[]);
});

test('completed and empty-supported review views do not fabricate a new answer', () => {
  assert.equal(reviewAnswerView('completed','원본',[]).separated,false);
  const html=renderToStaticMarkup(createElement(ReviewAnswer,{status:'needs_review',answer:'원본',claims:[]}));
  assert.match(html,/충분히 지지된 완결 문장을 확인하지 못했습니다/);
});

test('late jobs show elapsed observation, never a fabricated failure, ETA or resubmission', () => {
  const early=jobWaitHint('running',1000,11000), late=jobWaitHint('running',1000,101000);
  assert.equal(early.seconds,10);assert.equal(early.delayed,false);
  assert.equal(late.delayed,true);assert.match(late.message,/실패가 확정된 것은 아닙니다/);
  assert.equal(jobWaitHint('succeeded',1000,101000),null);
  assert.equal(jobWaitHint('failed',1000,101000),null);
  assert.equal(jobWaitHint('running',NaN,101000),null);
  assert.equal(jobWaitHint('running',1000,0).seconds,0);
});

test('event attribute hold separates model-supported facts from unconfirmed rebuttal without relabelling', () => {
  const coverage = {status:'partial', issues:['제작 수단 미확정'], attribute_alignment:{
    requires_review:true, note:'문법 검사이며 사실 보증이 아닙니다.',
    supported_claims:[{claim:'장치는 물로 작동한다.'}],
    unconfirmed_assertions:[{claim:'장치는 광선이 아닌 물로 작동한다.',model_label:'neutral'}]}};
  const before=JSON.stringify(coverage);
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'검수 대상 답변',coverage,hideDraftReference:true}));
  assert.match(html,/요청한 행위·수단의 직접 근거 미확정/);
  assert.match(html,/NLI 지지로 기록된 부분 · 사실 보증 아님/);
  assert.match(html,/반박이 미확정인 부분 · 자동 확정하지 않음/);
  assert.match(html,/장치는 물로 작동한다/);
  assert.match(html,/장치는 광선이 아닌 물로 작동한다/);
  assert.equal(JSON.stringify(coverage),before);
});

test('legacy coverage does not acquire invented event attribute audit', () => {
  const html=renderCoverage([]);
  assert.doesNotMatch(html,/요청한 행위·수단의 직접 근거 미확정|반박이 미확정인 부분/);
});

test('excluded limitation notice is not presented as a neural relation or whole-answer verification', () => {
  const coverage={status:'partial',response_limitations:[{start:0,end:22,text:'사용 여부는 확인하지 못했습니다.',reason:'limitation_notice',nli_evaluated:false}]};
  const before=JSON.stringify(coverage);
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'원본',coverage}));
  assert.match(html,/한계 안내 · NLI 사실 판정 대상에서 제외/);
  assert.match(html,/전체 검증 완료로 처리하지 않습니다/);
  assert.equal(JSON.stringify(coverage),before);
});

test('qualification findings exclude exact unsafe wording from default summary without changing original', () => {
  const answer='표본은 금속입니다.';
  const quality={requires_revision:true,findings:[{claim:answer,code:'source_qualification_lost',
    message:'원문 한정 유지 필요',source_text:'표본은 금속으로 추정됩니다.'}]};
  const before=JSON.stringify(quality);
  assert.deepEqual(reviewAnswerView('needs_review',answer,[{text:answer,label:'supported',confidence:.99}],quality).supported,[]);
  const coverage={status:'answered',answer_quality:quality,attribute_alignment:{requires_review:true,
    limitation_statements:[{claim:'레이저 사용 여부를 확인하지 못했습니다.'}],unconfirmed_assertions:[]}};
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer,coverage}));
  assert.match(html,/근거의 한정 표현·답변 범위 수정 필요/);
  assert.match(html,/근거의 한계 설명 · 사실 부정과 구분/);
  assert.doesNotMatch(html,/반박이 미확정인 부분 · 자동 확정하지 않음/);
  assert.equal(JSON.stringify(quality),before);
});

test('yes-no proposition audit is separate from final factual claim labels', () => {
  const coverage={status:'partial',polarity_audit:{status:'unconfirmed',requires_review:true,
    proposition:'원래 명제',note:'대체 사실 지지는 단독 아니요의 근거가 아닙니다.',comparisons:[{
      input_snapshot:{premise:'실제 원문',hypothesis:'원래 명제'},raw_prediction:{label:'neutral',confidence:.9}}]}};
  const before=JSON.stringify(coverage);
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'원본 답변',coverage}));
  assert.match(html,/예·아니요 별도 검사 · 원래 명제의 단정 미확정/);
  assert.match(html,/대조 명제: 원래 명제/);
  assert.match(html,/실제 원문/);
  assert.match(html,/답변 본문 주장 판정과 별도 기록/);
  assert.equal(JSON.stringify(coverage),before);
});

test('recorded semantic selection and final adoption are separate counts, read-only', () => {
  const value = row(), before = JSON.stringify(value), view = adoptionOverview(value);
  assert.equal(view.semanticSelected, 5); assert.equal(view.adopted, 0);
  assert.equal(view.selectedIdCount, 5); assert.equal(view.webPages, 1);
  assert.deepEqual(view.reasons, [{reason: 'source_policy_held', label: '출처 정책 보류', count: 5}]);
  assert.equal(JSON.stringify(value), before);
});

test('old logs retain recorded counts without reconstructing choice IDs or rejection reasons', () => {
  const value = row(); delete value.adoption_audit; delete value.semantic_relevance.selected_ids;
  const view = adoptionOverview(value);
  assert.equal(view.recorded, false); assert.equal(view.semanticSelected, 5); assert.equal(view.adopted, 0);
  assert.equal(view.selectedIdCount, null); assert.deepEqual(view.reasons, []);
  assert.match(view.detailNotice, /채택 상세 미기록/);
});

test('invalid/absent counts are unknown rather than measured zero', () => {
  for (const value of [-1, Infinity, NaN, '5', true, {}, null, undefined]) assert.equal(diagnosticCount(value), null);
  assert.equal(diagnosticCount(0), 0);
  for (const bad of [-1, Infinity, '5', true]) {
    const value = row(); value.adoption_audit.adopted_count = bad;
    const view = adoptionOverview(value);
    assert.equal(view.malformed, true); assert.deepEqual(view.reasons, []);
    assert.match(view.detailNotice, /형식 확인 필요/);
  }
  assert.equal(adoptionOverview({}).adopted, null);
});

test('selection IDs must be actual unique nonnegative integer identities', () => {
  for (const ids of [[0, 0], [-1], ['1'], [Infinity], [true]]) {
    const value = row(); value.semantic_relevance.selected_ids = ids;
    assert.equal(adoptionOverview(value).selectedIdCount, null);
  }
});

test('unrecognized audit reasons are not exposed as provider text or invented truth labels', () => {
  const value = row(); value.adoption_audit.candidates[0].reason = 'private provider body';
  const view = adoptionOverview(value);
  assert.equal(view.malformed, true); assert.deepEqual(view.reasons, []);
  assert.doesNotMatch(renderCoverage([value]), /private provider body|DO_NOT_DISPLAY_CANDIDATE_TEXT/);
});

test('rendered diagnostics explain selected-five/adopted-zero and one-page hold, never independent proof', () => {
  const html = renderCoverage([row()]);
  assert.match(html, /관련 문장 5개 → 최종 채택 0개/);
  assert.match(html, /출처 정책 보류 5개/);
  assert.match(html, /일반 웹 후보 1페이지 · 교차 대조할 출처 부족 · 독립성 미확정/);
  assert.match(html, /사실 정확도를 뜻하지 않습니다/);
  assert.doesNotMatch(html, /DO_NOT_DISPLAY_CANDIDATE_TEXT|독립 출처 2개|검색 결과 없음/);
});

test('preserved P001 renders missing adoption detail honestly and does not rewrite saved data', async () => {
  const file = new URL('../test-results/v35-live-two-20261104/P001.json', import.meta.url);
  let bytes; try {bytes = await fs.readFile(file);} catch (error) {if (error.code === 'ENOENT') return; throw error;}
  const sha = value => crypto.createHash('sha256').update(value).digest('hex');
  const saved = JSON.parse(bytes), value = saved.result.answer_coverage;
  const html = renderToStaticMarkup(createElement(RevisionTimeline,
    {answer: saved.result.answer, coverage: value, hideDraftReference: true}));
  assert.match(html, /관련 문장 5개 → 최종 채택 0개/);
  assert.match(html, /채택 상세 미기록/);
  assert.doesNotMatch(html, /출처 정책 보류 5개/);
  assert.equal(sha(await fs.readFile(file)), sha(bytes));
});

test('fresh whole-draft rejection is displayed without presenting its text as a factual answer', () => {
  assert.deepEqual(draftRejection(draft, deliveryAudit), {issues: deliveryAudit.issues});
  const html = renderToStaticMarkup(createElement(DraftAnswer, {draft, audit: deliveryAudit}));
  assert.match(html, /보조 답변 표시를 보류했어요/);
  assert.match(html, /요청하지 않은 수치 순위/);
  assert.match(html, /거짓 판정이나 NLI 검증 완료가 아니며/);
  assert.match(html, /자동 재생성하지 않습니다/);
  assert.equal(hasUnverifiedDraft(draft), false);
});

test('legacy unavailable drafts and untrusted rejection metadata do not acquire invented audit reasons', () => {
  assert.equal(draftRejection(draft, undefined), null);
  for (const patch of [{eligible: true}, {truth_judgment: true}, {nli_verified: true}, {issues: [42]}, {policy: 'rewrite'}])
    assert.equal(draftRejection(draft, {...deliveryAudit, ...patch}), null);
  assert.equal(renderToStaticMarkup(createElement(DraftAnswer, {draft})), '');
});

test('existing saved unverified drafts remain explicitly unverified and unchanged', () => {
  const old = {...draft, status: 'unverified', text: '저장된 미검증 참고 설명입니다.'}, before = JSON.stringify(old);
  const html = renderToStaticMarkup(createElement(DraftAnswer, {draft: old}));
  assert.match(html, /저장된 미검증 참고 설명/);
  assert.match(html, /검증된 답변이 아닙니다/);
  assert.equal(JSON.stringify(old), before);
});

test('source dimension display preserves both raw texts and does not claim rank agreement', () => {
  const coverage={status:'partial',source_dimensions:{method:'source-dimensions-v52',status:'source_values_need_review',
    axis:'speed',truth_judgment:false,changes_completion_policy:false,note:'원문 NLI와 보류 유지',pairs:[{
      rank_cue_in_both:true,numeric_expressions_differ:true,left_values:['시속 120km'],right_values:['시속 93~104km'],
      semantic_agreement:null,measurement_conditions_verified:false,
      input_snapshot:{premise:'가람은 시속 120km로 가장 빠른 동물입니다.',hypothesis:'가람은 시속 93~104km로 가장 빠른 동물입니다.'}}]}};
  const before=JSON.stringify(coverage);
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'검수 필요',coverage}));
  assert.match(html,/순위 표현과 수치 별도 점검/);
  assert.match(html,/시속 120km/);assert.match(html,/시속 93~104km/);
  assert.match(html,/순위 합의는 미확정/);
  assert.match(html,/양쪽에 최고 속도 순위 표현 있음/);
  assert.equal(JSON.stringify(coverage),before);
});

test('question relevance recovery is displayed as search control, not a factual verdict', () => {
  const audit={strategy:'question-relevance-recovery-v53',trigger:'no_question_relevant_passages',truth_judgment:false,additional_search_requests:0};
  const coverage={status:'missing',retrieval:[{query:'가람 누리 정의 분류 설명 본문',selected:0,status:'insufficient',classification_search:audit}]};
  const before=JSON.stringify(coverage);
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'미검증 참고',coverage}));
  assert.match(html,/질문 관련 본문이 선택되지 않아/);
  assert.match(html,/기존 검색 슬롯 안에서/);
  assert.match(html,/거짓 판정이나 검증 완료가 아닙니다/);
  assert.equal(JSON.stringify(coverage),before);
});

test('source-policy recovery display distinguishes rejected evidence from further discovery', () => {
  const audit={strategy:'admissible-evidence-recovery-v54',trigger:'source_policy_no_admissible_evidence',truth_judgment:false,additional_search_requests:0};
  const coverage={status:'missing',retrieval:[{query:'가람 누리 정의 분류 설명 본문',selected:0,status:'insufficient',classification_search:audit}]};
  const before=JSON.stringify(coverage);
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'근거 확인 중',coverage}));
  assert.match(html,/관련 문장은 있으나 출처 정책상 채택 가능한 근거가 없어/);
  assert.match(html,/거짓 판정이나 검증 완료가 아닙니다/);
  assert.equal(JSON.stringify(coverage),before);
});

test('partial matched fact and exact unresolved question span are displayed separately', () => {
  const answer='가람은 다온에 속합니다.';
  const scope={method:'question-conclusion-v56',status:'partial_supported',question:'가람은 누리인가요?',
    unconfirmed_question_spans:['누리'],requires_review:true,source_consistency_only:true,changes_completion_policy:false};
  const before=JSON.stringify(scope);
  const html=renderToStaticMarkup(createElement(ReviewAnswer,{status:'needs_review',answer,
    claims:[{text:answer,label:'supported',confidence:.99}],questionScope:scope}));
  assert.match(html,/가람은 다온에 속합니다/);assert.match(html,/질문의 최종 결론 · 미확정/);
  assert.match(html,/>누리</);assert.match(html,/한계 안내이며 새로운 사실 판정이 아닙니다/);
  assert.equal(JSON.stringify(scope),before);
  assert.deepEqual(unconfirmedQuestionParts({...scope,unconfirmed_question_spans:['없는 질문 구간']}),[]);
  assert.deepEqual(unconfirmedQuestionParts({...scope,changes_completion_policy:true}),[]);
});

test('missing-relation search displays copied source hints without claiming a negative conclusion', () => {
  const coverage={status:'partial',retrieval:[{query:'"가람" 누리 다온 분류 관계 직접 설명 원문',selected:1,status:'ready',
    missing_relation_search:{strategy:'missing-classification-relation-v57',question_subject:'가람',question_target:'누리',
      source_terms:['다온'],requires_new_evidence:true,answers_question:false,truth_judgment:false,additional_search_requests:0}}]};
  const before=JSON.stringify(coverage);
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'부분 사실',coverage}));
  assert.match(html,/남은 분류 관계 재탐색/);assert.match(html,/원문에서 얻은 검색 힌트 다온/);
  assert.match(html,/질문의 정답을 판정한 것이 아닙니다/);assert.equal(JSON.stringify(coverage),before);
});

test('classification grouping context is visibly distinct from membership', () => {
  const coverage={status:'partial',classification_relations:{status:'missing_relation',automatic_verified:false,
    note:'원문 검수용 후보',subject:'가람',target:'누리',paths:[],edges:[
      {id:'fixture',subject:'가람',relation:'context_group',object:'다온',
        source_url:'https://www.nasa.gov/fixture',quote:'원문 그대로',extracted_sentence:'원문 그대로'}]}};
  const before=JSON.stringify(coverage);
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'부분 사실',coverage}));
  assert.match(html,/분류 문맥 · 소속 확정 아님/);
  assert.match(html,/경로만으로 자동 완료하지 않습니다/);
  assert.equal(JSON.stringify(coverage),before);
});

test('definition recall exposes budget and selection losses separately without verification claims', () => {
  const audit={method:'bounded-definition-recall-v59',candidate_reserved:1,selected:0,
    trace_truncated:false,truth_judgment:false,changes_completion_policy:false,note:'후보 보존',windows:[
      {url:'https://www.nasa.gov/a',text:'가람은 다온 계열이다.',quality_rejection:null,in_candidate_budget:true,selected_for_verification:false},
      {url:'https://www.nasa.gov/b',text:'가람은 마루 계열이다.',quality_rejection:null,in_candidate_budget:false},
      {url:'https://www.nasa.gov/c',text:'가람은 누리인가요?',quality_rejection:'질문 구간',in_candidate_budget:false}]};
  const coverage={status:'missing',retrieval:[{query:'가람',status:'insufficient',selected:0,semantic_relevance:{status:'held',definition_recall:audit}}]};
  const before=JSON.stringify(coverage);
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'검수 필요',coverage}));
  assert.match(html,/후보 자리 확보 1개 · 검증 단계 전달 0개/);
  assert.match(html,/후보에 포함됐으나 미선택/);assert.match(html,/후보 예산에서 제외/);
  assert.match(html,/품질 검사 제외: 질문 구간/);assert.match(html,/질문의 정답이나 NLI 검증 완료가 아닙니다/);
  assert.equal(JSON.stringify(coverage),before);
});

test('shared rank routing and scope holds are displayed separately from class membership', () => {
  const coverage={status:'partial',polarity_audit:{status:'unconfirmed',requires_review:true,
    question_routing:{method:'question-routing-v62',kind:'ranked_attribute',planned_kinds:['relation'],truth_judgment:false},
    direct_evidence_rejections:[{reason:'ranked_attribute_scope_not_direct',nli_evaluated:false,
      source_url:'https://www.nasa.gov/fixture',input_snapshot:{premise:'다른 범위의 자료',hypothesis:'원래 질문'}}]}};
  const before=JSON.stringify(coverage);
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'검수 필요',coverage}));
  assert.match(html,/공통 질문 유형: 최상급 속성·비교 범위/);
  assert.match(html,/비교 범위·기준의 연결을 확인하지 못했습니다/);
  assert.match(html,/NLI 미실행 · 거짓\/중립 판정이 아닙니다/);
  assert.equal(JSON.stringify(coverage),before);
});

test('element symbol evidence holds are displayed as attribute scope, not taxonomy', () => {
  const coverage={status:'partial',verification_contract:{method:'verification-contract-v83',kind:'element_symbol',
    required_evidence:['같은 원소의 기호 원문'],truth_judgment:false},polarity_audit:{status:'unconfirmed',requires_review:true,
    question_routing:{method:'question-routing-v62',kind:'element_symbol',planned_kinds:['relation'],truth_judgment:false},
    direct_evidence_rejections:[{reason:'element_symbol_scope_not_direct',nli_evaluated:false,
      source_url:'https://www.nist.gov/fixture',input_snapshot:{premise:'동위원소 소개',hypothesis:'원래 질문'}}]}};
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'검수 필요',coverage}));
  assert.match(html,/질문 유형별 검증 경로 · 원소 기호/);
  assert.match(html,/같은 원소의 기호를 직접 명시한 문장이 아닙니다/);
  assert.match(html,/NLI 미실행/);
});

test('v63 original NLI observation is not displayed as direct proof or polarity conflict', () => {
  const coverage={status:'partial',polarity_audit:{status:'unconfirmed',requires_review:true,
    comparisons:[{input_snapshot:{premise:'가람은 마루입니다.',hypothesis:'가람은 누리입니다'},
      raw_prediction:{label:'refuted',confidence:.99},explicit_predicate_polarity_consistent:false,
      classification_admission:{method:'classification-admission-v63',confirmation_eligible:false,
        reason:'same_subject_context_for_nli'}}]}};
  const before=JSON.stringify(coverage);
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'부분 사실',coverage}));
  assert.match(html,/관련 문맥을 원명제 NLI로 비교했지만/);
  assert.match(html,/이 비교만으로 예·아니요를 자동 확정하지 않습니다/);
  assert.doesNotMatch(html,/긍정·부정 방향과 응답 제안이 맞지 않아/);
  assert.equal(JSON.stringify(coverage),before);
});

test('v64 independent question audit and bridge search remain separate from whole-answer completion', () => {
  const coverage={status:'partial',polarity_audit:{status:'confirmed_relation',requires_review:false,
    independent_comparison:true,verified_direct_answer:'no',assertion_displayed:false,lead:'아니요'},
    retrieval:[{query:'분류 관계 원문',status:'ready',selected:1,missing_relation_search:{
      strategy:'missing-classification-relation-v57',question_subject:'가람',question_target:'누리',
      source_terms:['마루'],query_role:'class_relation_discovery',discovery_only:true,
      requires_new_evidence:true,answers_question:false,truth_judgment:false,additional_search_requests:0}}]};
  const before=JSON.stringify(coverage);
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'부분 사실',coverage}));
  assert.match(html,/LLM의 예·아니요 제안과 독립적으로 원명제를 검사/);
  assert.match(html,/별도 확인 신호: 모순 방향 확인/);
  assert.match(html,/답변 전체의 한계·출처 정책은 별도로 유지/);
  assert.match(html,/이 자료만으로 원래 대상의 소속을 확정하지 않습니다/);
  assert.equal(JSON.stringify(coverage),before);
});

test('v65 recorded definition and rank scope is visible without turning a hint into proof', () => {
  const binding={method:'definition-attribute-binding-v65',class_phrase:'여과 섭식 마루',discovery_head:'마루',reported_scope:'rank_attribute',truth_judgment:false};
  const coverage={status:'partial',answer_quality:{requires_revision:false,findings:[],scope_diagnostics:[{
    claim:'가람은 누리가 아닌 바른입니다.',source_text:'정의절과 순위절의 원문',code:'reported_rank_not_classification',
    truth_judgment:false,definition_context:binding,note:'순위 속성의 전언 한정을 분류 주장에 전파하지 않았습니다. 분류의 참·거짓이나 원명제 입증을 뜻하지 않습니다.'}]},
    classification_relations:{status:'missing_relation',automatic_verified:false,note:'탐색용 후보',subject:'가람',target:'누리',paths:[],edges:[{
      id:'fixture',subject:'가람',relation:'context_group',object:'마루',source_url:'https://www.nasa.gov/fixture',
      quote:'정의절과 순위절의 원문',extracted_sentence:'정의절과 순위절의 원문',definition_context:binding}]}};
  const before=JSON.stringify(coverage);
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'부분 사실',coverage}));
  assert.match(html,/분류 정의와 순위 속성의 한정 범위/);
  assert.match(html,/전언 한정 범위: 순위 속성/);
  assert.match(html,/검색 힌트는 소속 확정이나 NLI 정답이 아닙니다/);
  assert.match(html,/원명제 입증을 뜻하지 않습니다/);
  assert.equal(JSON.stringify(coverage),before);
});

test('v66 explicit membership and inherited reported context are visibly different', () => {
  const role={method:'membership-role-binding-v66',subject:'가람',class_phrase:'누리',polarity:'positive',subject_explicit:true,truth_judgment:false};
  const inherited={method:'reported-class-context-v66',subject:'가람',discovery_head:'마루',subject_inherited:true,
    historical_parent_context:true,confirmation_candidate:false,truth_judgment:false};
  const coverage={status:'partial',classification_relations:{status:'missing_relation',automatic_verified:false,note:'원문 관계 후보',paths:[],edges:[
    {id:'one',subject:'가람',relation:'member_of',object:'누리',source_url:'https://www.nasa.gov/fixture',quote:'원문 그대로',extracted_sentence:'원문 그대로',membership_context:role},
    {id:'two',subject:'가람',relation:'context_group',object:'마루',source_url:'https://www.nasa.gov/fixture',quote:'원문 그대로',extracted_sentence:'생략 주어 문장',reported_class_context:inherited}]},
    polarity_audit:{status:'unconfirmed',requires_review:true,comparisons:[{
      raw_prediction:{label:'refuted',confidence:.99},classification_admission:{method:'classification-admission-v63',confirmation_eligible:false,
        reason:'reported_adjacent_class_context',reported_class_context:inherited}}]}};
  const before=JSON.stringify(coverage);
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'부분 사실',coverage}));
  assert.match(html,/원문의 명시적 소속 관계/);
  assert.match(html,/생략된 주어를 바로 앞 문장의 가람에 연결한 탐색용 문맥/);
  assert.match(html,/부모 원문에 과거의 분류 설명도 있어/);
  assert.match(html,/높은 모델 점수만으로 현재 소속이나 비소속을 확정하지 않습니다/);
  assert.equal(JSON.stringify(coverage),before);
});

test('v67 source-grounded discovery leaves the answer wording warning and completion policy intact', () => {
  const coverage={status:'partial',answer_quality:{requires_revision:true,findings:[{
    claim:'가람은 마루입니다.',code:'source_qualification_lost',message:'원문의 한정을 유지하세요.'}]},
    retrieval:[{query:'관계 검색',status:'ready',selected:1,missing_relation_search:{
      strategy:'missing-classification-relation-v57',question_subject:'가람',question_target:'누리',source_terms:['마루'],
      query_role:'original_membership',requires_new_evidence:true,answers_question:false,truth_judgment:false,
      additional_search_requests:0,discovery_gate:'quality_blocked_source_revalidated',
      answer_quality_bypassed_for_discovery_only:true,completion_policy_unchanged:true}}]};
  const before=JSON.stringify(coverage);
  const html=renderToStaticMarkup(createElement(RevisionTimeline,{answer:'부분 사실',coverage}));
  assert.match(html,/원문의 한정을 유지하세요/);
  assert.match(html,/원문 관계를 재확인해 탐색만 허용했습니다/);
  assert.match(html,/자동 완료 기준을 해제하지 않았습니다/);
  assert.equal(JSON.stringify(coverage),before);
});
