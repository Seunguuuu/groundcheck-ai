"use client";
import { NliRetryNotice, RelationExplanation, type NliRetryReceipt, type RelationCheck } from "./RelationExplanation";
import {NliInputTrace,type NliInputTraceData} from './NliInputTrace';
import {ClassificationRelations,type ClassificationRelationAudit,type DefinitionContextAudit,type MembershipContextAudit,type ReportedClassContextAudit} from './ClassificationRelations';
import {SourceDimensions,type SourceDimensionAudit} from './SourceDimensions';
import {draftRejection, type ReferenceDraft, type AdvisoryDeliveryAudit} from '../lib/draftDelivery';
import {adoptionOverview, diagnosticCount, type AdoptionAudit, type SemanticSelectionAudit} from '../lib/adoptionDiagnostics';
import {getAutomaticVerdict,getHumanDecision} from '../lib/verdictPresentation';
import {provenanceFromBackend} from '../lib/automaticVerdictAdapter';
import {actionName, automaticSteps, revisionTextLabel, roundName} from '../lib/revisionChanges';
import {getNliExecutionView} from '../lib/nliExecutionView';
function relationSourceHref(value:string){try{const url=new URL(value);return url.protocol==='https:'&&!url.username&&!url.password?url.href:undefined;}catch{return undefined;}}

type RelevanceRecovery = {strategy:string;trigger?:string;truth_judgment:false;additional_search_requests:0};
type SearchRedirect={method:string;from_query:string;to_query:string;additional_search_requests:0;truth_judgment:false;completion_policy_unchanged:true};
type TableLine={line:number;text:string};
type ForeignOfficialCandidate={url:string; title:string; text:string|null; status:string; used_for_nli:false;
  verified_publisher_clause?:boolean;
  causal_scope?:{method:string;candidate_statement:string};
  table_excerpt?:{header:TableLine;rows:TableLine[];table_line_count:number};
  comparison_scope?:{status:string; subject_count?:number; basis_units?:{basis:string;unit:string}[];units?:string[]}};
type SearchStageCounts={tavily_primary_pages_found?:number|null;tavily_urls_sent_to_extract?:number|null;
  tavily_primary_pages_with_body?:number|null;primary_body_passages?:number;scope_eligible_windows?:number|null;
  tavily_below_default_urls?:number|null;tavily_heading_only_urls?:number|null;tavily_focused_scope_rejections?:number|null;
  review_only_windows?:number;review_scope_matched?:number;adopted_windows?:number};
type EvidencePipeline={method:string;
  attempts:{stage:string;route:string;status?:string;tavily_candidate_urls?:number|null;catalog_tables?:number|null;body_windows?:number|null;adopted_windows?:number|null;review_windows?:number|null;file_extract?:{status:string;requested:number;body_pages:number|null}}[];
  admission:{retained_windows:number;primary_windows:number;answer_claims_with_source:number;structured_original_adopted:boolean};
  delivery:{fact_answer_available:boolean;answer_has_attached_source:boolean;unverified_draft:boolean};
  verification:{nli_claims:number;structured_only:boolean;automatic_completion:boolean};
  outcomes?:{answer_missing:boolean|null;direct_evidence_missing:boolean|null;direct_evidence_state:string;
    review_answer_with_source:boolean|null};
  bottlenecks?:{official_original:string;nli_labels:{supported:number;refuted:number;neutral:number};raw_neutral_pairs:number;raw_pairs:number;source_policy_hold:boolean;question_polarity_hold:boolean;comparison_missing:number};
  human_nli_agreement:{matched:number;comparable:number;rate:number|null}};

function EvidencePipelineOverview({audit}:{audit?:EvidencePipeline}) {
  if(audit?.method!=='common-evidence-pipeline-v114') return null;
  const count=(v?:number|null)=>typeof v==='number' && Number.isInteger(v) && v>=0 ? String(v) : '미기록';
  const human=audit.human_nli_agreement;
  const gap=audit.bottlenecks;
  const outcomes=audit.outcomes;
  const outcome=(flag?:boolean|null)=>flag===true?'해당':flag===false?'해당 없음':'미확인';
  const originalLabels:Record<string,string>={primary_attached:'답변 근거에 연결됨',primary_review_only:'사람 검수용으로만 확보',
    primary_body_without_direct_passage:'기관 본문은 확보했으나 검수·판정에 쓸 구절 미확보',primary_body_missing:'기관 본문 미확보',
    primary_search_error:'검색 오류로 기관 원문 확보 여부 미확정',not_measured:'별도 보강 결과 미기록'};
  return <details open><summary>공통 검증 단계 · 검색부터 사람 검수까지</summary>
    {audit.attempts.map((row,i)=><p key={i}>{row.route==='official_body_recall'?'기관 원문 보강':row.stage==='initial'?'첫 검색':'추가 검색'} · {row.route==='official_catalog'
      ? `공식 목록 표 ${count(row.catalog_tables)}개` : `Tavily 후보 URL ${count(row.tavily_candidate_urls)}개`}{` → 본문 ${count(row.body_windows)}구간 → 채택 ${count(row.adopted_windows)}구간`}{row.route==='official_body_recall'?` · 별도 검수 ${count(row.review_windows)}구간`:''}{row.file_extract && row.file_extract.requested>0 ? ` · 파일 추출 ${count(row.file_extract.requested)}개 요청, ${count(row.file_extract.body_pages)}개 본문 확보${row.file_extract.status==='extract_error'?' (추출 오류)':''}`:''}</p>)}
    <p>최종 연결 근거 {audit.admission.retained_windows}구간 · 기관·학술 {audit.admission.primary_windows}구간 · 출처 연결 주장 {audit.admission.answer_claims_with_source}개</p>
    <p>{audit.delivery.answer_has_attached_source?'출처 연결 답변 있음':audit.delivery.unverified_draft?'미검증 참고 답변만 있음':audit.delivery.fact_answer_available?'출처 연결을 확인하지 못한 답변':'답변 없음'}
      {' · '}{audit.verification.structured_only?'표·수식 직접 대조 (NLI 미실행)':`NLI 판정 기록 ${audit.verification.nli_claims}개`}
      {' · '}{audit.verification.automatic_completion?'자동 검증 완료':'자동 검증 미완료'}</p>
    <p>사람–NLI 일치: {human.comparable ? `${human.matched}/${human.comparable}개`:'비교할 동일 주장 판정 없음'}</p>
    {outcomes && <p aria-label="응답 결과 지표">답변 미생성: {outcome(outcomes.answer_missing)} · 직접 근거 미채택: {outcome(outcomes.direct_evidence_missing)} ·
      검수 상태에서 답변과 출처 표시: {outcome(outcomes.review_answer_with_source)}
      {outcomes.direct_evidence_state==='issuer_original_review' && ' · 공식 원문은 검수용으로 채택'}</p>}
    {gap && <div aria-label="공식 원문과 NLI 병목"><p>공식 원문 상태: {originalLabels[gap.official_original] ?? '미기록'}</p>
      <p>{`주장별 NLI 결과: 지지 ${gap.nli_labels.supported} · 모순 ${gap.nli_labels.refuted} · 중립 ${gap.nli_labels.neutral}`}
      {gap.raw_pairs ? ` · 모델 원시 입력쌍 중립 ${gap.raw_neutral_pairs}/${gap.raw_pairs}`:''}</p>
      {gap.source_policy_hold && <p>출처 정책상 사람 검수 필요</p>}
      {gap.question_polarity_hold && <p>원래 예·아니요 질문의 판정 미확정</p>}
      {gap.comparison_missing>0 && <p>{`입력 조건 불충족으로 NLI를 확정하지 못한 주장 ${gap.comparison_missing}개`}</p>}</div>}
    <small>URL과 본문 구간은 단위가 다릅니다. 출처가 연결됐다고 해서 사실 검증이 끝났다는 뜻은 아닙니다.</small>
  </details>;
}

function SearchStageSummary({counts}:{counts?:SearchStageCounts}) {
  if (!counts) return null;
  const count=(n?:number|null)=>typeof n==='number' && Number.isInteger(n) && n>=0 ? String(n) : '미기록';
  return <details><summary>검색 단계별 집계</summary>
    <p>Tavily 기관 URL 발견 {count(counts.tavily_primary_pages_found)}개 · 본문 요청 {count(counts.tavily_urls_sent_to_extract)}개(URL 전체) · 본문 확보 기관 URL {count(counts.tavily_primary_pages_with_body)}개</p>
    {((counts.tavily_below_default_urls ?? 0)>0 || (counts.tavily_heading_only_urls ?? 0)>0) &&
      <p>기존 점수 기준 미달 URL {count(counts.tavily_below_default_urls)}개 · 제목으로 확보한 추가 확인 슬롯 {count(counts.tavily_heading_only_urls)}개 (중복 집계 가능)</p>}
    {(counts.tavily_focused_scope_rejections ?? 0)>0 &&
      <p>대상·속성 범위가 맞지 않아 본문 추출 전 제외 {count(counts.tavily_focused_scope_rejections)}개</p>}
    <p>전체 검색의 기관 본문 구간 {count(counts.primary_body_passages)}개 · 선별 조건 통과 구간 {count(counts.scope_eligible_windows)}개</p>
    <p>사람 검수 후보 {count(counts.review_only_windows)}개(범위 일치 {count(counts.review_scope_matched)}개) · 검증 근거로 채택 {count(counts.adopted_windows)}개</p>
    <small>URL 수와 문단·표 구간 수는 서로 다른 지표입니다. 후보·채택 건수는 사실 판정 결과가 아닙니다.</small>
  </details>;
}

function ForeignOfficialReview({sources}:{sources?:ForeignOfficialCandidate[]}) {
  const review=sources?.filter(source=>source.used_for_nli===false);
  if (!review?.length) return null;
  const basisLabels:Record<string,string>={mean:'평균 지름',equatorial:'적도 지름',polar:'극 지름',surface:'표면적',unspecified:'원문에 지름 기준 미표기'};
  return <aside className="record-notice">
    <strong>외국어 공식·학술 원문 · 사람 검수용</strong>
    <p>{review.some(source=>source.verified_publisher_clause)
      ? '검색 단계에서 사람 검수용으로 보관한 원문입니다. 이후 NLI 비교 여부는 관계 비교 기록에서 확인할 수 있습니다.'
      : '검색으로 확보한 원문입니다. NLI 판정·자동 검증에 사용하지 않았습니다.'}</p>
    {review.map(source=>{
      const scope=source.comparison_scope;
      const url=relationSourceHref(source.url);
      const excerpt=source.table_excerpt;
      const quoteStyle={whiteSpace:'pre-wrap',overflowWrap:'anywhere'} as const;
      return <article key={source.url}>
        {source.causal_scope?.method==='foreign-causal-original-v145' && <p>질문에 제시된 원인과 결과를 직접 다루는 후보 · 언어와 조건은 사람 검수 필요</p>}
        {scope && <p>{scope.status==='comparable_basis_and_unit'
          ? `같은 기준·단위 확인 · ${(scope.basis_units ?? []).map(row=>`${basisLabels[row.basis] ?? row.basis} (${row.unit})`).join(' / ')}`
          : scope.status==='unit_pair_and_base_quantity' ? `환산 단위·기준량 확인 · ${scope.units?.join(' / ') ?? ''}`
          : scope.subject_count===1 ? '한 대상만 비교 항목에 나옴 · 비교 보류' : '비교 기준·단위가 일치하지 않거나 불명확함 · 비교 보류'}</p>}
        {excerpt ? <details open><summary>긴 표의 원문 일부 · 열 제목과 관련 행</summary>
          <p>같은 표에서 가져온 구간입니다. 생략한 행은 합치지 않았습니다. 줄 번호는 추출된 표 안의 위치입니다.</p>
          <small>열 제목 · {excerpt.header.line}줄</small><blockquote style={quoteStyle}>{excerpt.header.text}</blockquote>
          {excerpt.rows.map(row=><div key={row.line}><small>관련 행 · {row.line}줄</small><blockquote style={quoteStyle}>{row.text}</blockquote></div>)}
        </details> : <blockquote style={quoteStyle}>{source.text}</blockquote>}
        {url && <a href={url} target="_blank" rel="noopener noreferrer">{source.title} ↗</a>}
      </article>;
    })}
  </aside>;
}

function SearchRedirectNotice({audit}:{audit?:SearchRedirect|null}) {
  if(audit?.method!=='stagnant-relation-redirect-v77'||audit.truth_judgment!==false||audit.additional_search_requests!==0||audit.completion_policy_unchanged!==true)return null;
  return <p>검색 방향 전환: 첫 검색에서 새 근거를 채택하지 못해 기존 두 번째 슬롯을 분류 간 관계 탐색으로 바꿨습니다. 추가 검색 횟수는 늘리지 않았고 원래 질문의 정답을 확정한 것도 아닙니다.<br/><small>{audit.from_query} → {audit.to_query}</small></p>;
}

function RelationGainNotice({audit}:{audit?:SemanticSelectionAudit['relation_novelty']}) {
  if(audit?.method!=='requested-relation-gain-v77'||audit.truth_judgment!==false||audit.changes_completion_policy!==false||audit.known_evidence_preserved!==true)return null;
  const count=diagnosticCount(audit.background_extension_checks);
  if(count===null||count===0)return null;
  return <details><summary>요청 관계의 새 정보 점검 · 배경 확장 구간 제외 {count}회</summary>
    <p>같은 페이지의 기존 분류 설명에 물리 속성만 추가된 구간은 새 관계 근거로 채택하지 않았습니다. 기존 원문은 보존하고, 알 수 없는 문맥·새 부정·예외는 이 규칙으로 제외하지 않습니다. 판정 정확도나 독립 출처 수가 아닙니다.</p>
    {Array.isArray(audit.samples)&&audit.samples.slice(0,6).map((row,i)=><article key={i}><small>검사한 전체 원문</small><blockquote>{row.candidate_text}</blockquote><p>{row.note}</p></article>)}
  </details>;
}

function RelationBudget({audit}:{audit?:SemanticSelectionAudit['relation_budget']}) {
  if(audit?.method!=='copied-relation-budget-v75'||audit.truth_judgment!==false||audit.changes_completion_policy!==false)return null;
  const count=(key:string)=>{const n=diagnosticCount(audit.candidate_by_role?.[key]);return n===null?'미기록':`${n}개`;};
  return <details><summary>분류 근거 후보 배정 · 사실 판정 아님</summary>
    <p>요청 관계 명시 {count('requested_relation')} · 대상의 분류 문맥 {count('subject_classification_context')} · 배경 문맥 {count('background')}</p>
    <small>원문 선별 순위입니다. 다른 분류에 속한다는 설명만으로 비소속을 확정하지 않으며, NLI·출처 검사와 검증 완료 조건은 그대로 적용합니다.</small>
  </details>;
}
type MissingRelationSearch = {strategy:string;question_subject:string;question_target:string;source_terms:string[];
  membership_directions?:string;search_direction_is_answer?:false;
  query_role?:string;discovery_only?:boolean;
  discovery_gate?:string;answer_quality_bypassed_for_discovery_only?:boolean;completion_policy_unchanged?:boolean;
  requires_new_evidence:true;answers_question:false;truth_judgment:false;additional_search_requests:0};

function MissingRelationNotice({audit}:{audit?:MissingRelationSearch|null}) {
  if(audit?.strategy!=='missing-classification-relation-v57' || audit.truth_judgment!==false)return null;
  if(audit.query_role==='original_membership_counterevidence')return <p role="status">직접 부정 근거 재탐색: {audit.question_subject} · {audit.question_target}. 모델의 모순 신호를 검색 힌트로만 사용해 원래 대상의 직접 부정 설명을 찾습니다. 신호만으로 정답을 확정하지 않으며 기존 출처·답변 범위·완료 조건은 유지합니다.</p>;
  return <p role="status">남은 분류 관계 재탐색: {audit.question_subject} · {audit.question_target} · 원문에서 얻은 검색 힌트 {audit.source_terms.join(', ')}. {audit.query_role==='class_relation_discovery'?'분류 사이의 관계를 찾는 탐색이며, 이 자료만으로 원래 대상의 소속을 확정하지 않습니다. ':audit.query_role==='original_membership'?'원래 대상의 요청 분류 여부를 직접 설명하는 자료를 찾습니다. ':''}{audit.discovery_gate==='quality_blocked_source_revalidated' && audit.answer_quality_bypassed_for_discovery_only===true && audit.completion_policy_unchanged===true?'답변의 한정 표현 경고는 유지하고, 원문 관계를 재확인해 탐색만 허용했습니다. 자동 완료 기준을 해제하지 않았습니다. ':''}새 직접 근거를 찾는 단계이며, 분류 배타성이나 질문의 정답을 판정한 것이 아닙니다.</p>;
}

function RecoveryNotice({audit}:{audit?:RelevanceRecovery|null}) {
  if(!audit || !['question-relevance-recovery-v53','admissible-evidence-recovery-v54'].includes(audit.strategy) || audit.truth_judgment!==false)return null;
  return <p role="status">분류 근거 재탐색: {audit.trigger==='source_policy_no_admissible_evidence'?'관련 문장은 있으나 출처 정책상 채택 가능한 근거가 없어':audit.trigger==='no_question_relevant_passages'?'질문 관련 본문이 선택되지 않아':'설명 본문이 부족해'} 기존 검색 슬롯 안에서 정의·분류 원문 검색어로 전환했습니다. 거짓 판정이나 검증 완료가 아닙니다.</p>;
}

export type AnswerCoverage = {status?: string; issues?: string[]; note?: string;
  execution_profile?:{nli_mode?:string};
  issuer_nli?:{method:string;comparisons:number;body_relation_supported:number;value_holds:number;changes_completion_policy:false};
  issuer_scope_repair?:{method:string;status:'repaired'|'review_required';before:string;after:string;source_url?:string};
  verification_progress?:{method:string;bottleneck:string;route:string;adopted_question_passages:number;
    search_observation?:{official_recall_error?:boolean};
    body_nli_reused_pairs?:number;
    original_question_nli_comparisons:number;body_claims:{total:number;supported:number;neutral:number;refuted:number;insufficient_evidence:number;processing_failed?:number;scope_or_input_hold?:number};
    revision:{answer_changed:boolean|null;same_answer_and_evidence:boolean}};
  answer_presentation?:import('./ReviewAnswer').AnswerPresentation;
  verified_source_followthrough?:{method:string;verified_body_excerpt:{claim:string;source_url:string;evidence_text:string}[];changes_completion_policy:false};
  evidence_pipeline?:EvidencePipeline;
  structured_original_adoption?:{adopted:boolean;used_for_nli:false;source_title:string;source_url:string};
  question_conclusion?: {method:string;status:string;question:string;supported_claims:string[];
    unconfirmed_question_spans:string[];requires_review:boolean;source_consistency_only:true;changes_completion_policy:false;note:string}|null;
  classification_relations?:ClassificationRelationAudit;
  verification_contract?:{method:string;kind:string;required_evidence?:string[];truth_judgment:false};
  relation_path_verification?:{method:string;status:string;verified_direct_answer:string;
    requires_review:boolean;new_model_calls:number;synthetic_premise_allowed:false;
    comparisons?:{source_url:string;relation:string;input_snapshot?:{premise:string;hypothesis:string};
      leg_supported:boolean;raw_prediction?:{confidence?:number;label?:string}}[]};
  source_dimensions?:SourceDimensionAudit;
  structured_answer?: {status:string;limitations?:{question_span:string;reason:string}[];limitations_are_verified?:false;system_notice?:boolean;unvalidated_response?:string|null;
    atomic_expansions?:{method:string;original:string;facts:string[];source_premise_changed:false;truth_judgment:false}[];
    direct_answer?:{proposed:string;effective_proposal:string;inconsistent:boolean;assertion_displayed:false;note:string};
    removed_response_particles?:{fact_index:number;original:string;removed:string;remainder:string}[]};
  structured_limitation_audit?: {method:string;resolved:{question_span:string;reason:string}[];remaining:{question_span:string;reason:string}[]};
  membership_correction_coverage?: {method:string;original_claim:string;corrected_claim:string};
  retrieval_policy?: {source_policy?: {mode:string;note:string;publisher_classification_is_truth:false}};
  response_limitations?: {start:number;end:number;text:string;reason:string;nli_evaluated:false}[];
  answer_quality?: {requires_revision?:boolean;note?:string;findings?:{claim:string;code:string;message:string;source_text?:string}[];
    scope_diagnostics?:{claim:string;source_text:string;code:string;note:string;truth_judgment:false;definition_context?:DefinitionContextAudit;attribute_scope?:{method:string;attribute:string;count_text:string;truth_judgment:false}}[]};
  polarity_audit?: {status?:string;requires_review?:boolean;lead?:string;proposition?:string;note?:string;
    taxonomic_exclusion_proof?:{method:string;subject:string;shared_family:string;identity:{source_url:string;quote:string};
      observed_class:{name:string;url:string};requested_class:{name:string;url:string};source_url:string;
      original_quote:string;supported_claim:string;is_nli_verdict:false;changes_body_verdicts:false};
    condition_scope?:{condition:string;marker:string;parts?:{condition:string;marker:string}[];unmatched_candidate_count:number};
    statute_scope_proof?:{method:string;source_url:string;original_quote:string;is_nli_verdict:false;
      comparison_values:{proposed?:number;required?:number;unit?:string;condition_hours?:number}};
    symbol_value_proof?:{method:string;question_value:string;source_value:string;source_fact_nli_confidence:number};
    independent_comparison?:boolean;verified_direct_answer?:string;
    question_routing?:{method:string;kind:string;planned_kinds:string[];truth_judgment:false};
    assertion_displayed?:boolean;
    candidate_selection?:{method:string;opposing_polarities_represented:boolean;additional_model_calls:0;selection_is_truth_judgment:false};
    direct_evidence_rejections?:{source_url?:string;input_snapshot?:{premise:string;hypothesis:string};reason:string;nli_evaluated:false;
      classification_admission?:{reason:string}}[];
    comparisons?:{source_url?:string;input_snapshot?:{premise:string;hypothesis:string};
      conditional_scope_matched?:boolean;conditional_exact_paragraph?:boolean;
      classification_scope?:{syntax?:string}|null;ranked_scope?:{eligible:boolean}|null;
      classification_admission?:{method:string;confirmation_eligible:boolean;reason:string;
        alias_scope?:{method:string;metadata_spans:{text:string;start:number;end:number}[];nli_premise_changed:false;truth_judgment:false};
        taxonomic_nominal?:{method:string;subject:string;requested_class:string;nominal_head:string;truth_judgment:false};
        measurement_parent_scope?:{method:string;truth_judgment:false;confirmation_eligible:false;source_rewritten:false;note:string};
        contrast_relation?:{method:string;subject:string;requested_class:string;other_class:string;self_opposing:boolean;truth_judgment:false};
        definition_context?:DefinitionContextAudit;membership_context?:MembershipContextAudit;reported_class_context?:ReportedClassContextAudit;correction_context?:{method:string;subject:string;requested_class:string;current_class:string;truth_judgment:false}}|null;
      explicit_predicate_polarity_consistent?:boolean;
      duration_support_veto?:boolean;
      raw_prediction?:{label:string;confidence:number;input_preprocessing?:NliInputTraceData;retry?:NliRetryReceipt};status?:string;retry?:NliRetryReceipt}[]};
  processing_timings?: {note?:string;stages?: {stage:string;iteration:number;elapsed_ms:number}[]};
  attribute_alignment?: {requires_review?: boolean; note?: string;
    request?: {event?: string; requested_attribute?: string};
    supported_claims?: {claim: string; source_url?: string}[];
    unconfirmed_assertions?: {claim: string; model_label?: string; reason?: string}[];
    limitation_statements?: {claim:string;reason?:string}[]};
  pipeline_version?: string;
  claim_coverage?: {complete: boolean; uncovered_spans: {start: number; end: number; text: string}[]; issues: string[]};
  web_corroboration?: {status: string;requires_human_review: boolean;independence: string;
    automatic_verified: false;evidence_ids: string[];note: string};
  answer_provenance?: {mode: string; source_ids: string[]; note: string; policy_version?: string};
  draft_scope_filter?:{method:string;original_draft:string;excluded:{text:string;reason:string}[]};
  refusal?: {reason: string; verified_fact: boolean; processing_finished: boolean};
  repair_history?: {attempt: number; queries: string[]; selected: number; conflict_preserved: boolean; generated: boolean; reason: string; policy: string; regeneration_skipped?:string}[];
  reference_explanation?: ReferenceDraft;
  advisory_delivery_audit?: AdvisoryDeliveryAudit;
  supplemental_research?: {query: string; attribute: string; status: string; candidates: number;
    causal_search?:{method:string;role:'proposed_cause_comparison'|'effect_mechanism'|'cause_effect_contrast';search_is_evidence:false};
    primary_origin_trigger?:string;
    event_scope_answer?:{method:string;note:string;review_only:{id:string;text:string;source:string}[];
      background_date_disagreements:{event:string;left_years:number[];right_years:number[]}[]};
    search_redirect?:SearchRedirect|null;
    missing_relation_search?:MissingRelationSearch|null;
    relevance_recovery?:RelevanceRecovery|null;
    reason: string[]; language_review_required?: boolean; evidence: {id: string; text: string; source: string; source_url?: string}[];
    foreign_official_candidates?: ForeignOfficialCandidate[];
    search_stage_counts?: SearchStageCounts;
    semantic_relevance?: SemanticSelectionAudit; adoption_audit?: AdoptionAudit;
    web_corroboration?: {status: string; candidate_pages?: number}}[];
  claim_retrieval?: {claim: string; query: string; selected: number; searched: boolean; cached: boolean; note: string;scoped_reused_count?:number}[];
  retrieval?: {query: string; status: string; selected: number; candidates?: number; note?: string;
    official_primary_recall?:{clause_scope?:{levels:string[];targets:string[];matched_windows:number;rejected_windows:number;selection_uses_proposed_value:false}};
    official_catalog_lookup?: {url:string;status:string;direct_requests:number;general_search_needed?:boolean;table_count?:number};
    official_statute_lookup?: {law:string; article:string; status:string; url:string};
    foreign_official_candidates?: ForeignOfficialCandidate[];
    search_stage_counts?: SearchStageCounts;
    missing_relation_search?:MissingRelationSearch|null;
    classification_search?:RelevanceRecovery|null;
    comparison_uncertain?: boolean;
    semantic_relevance?: SemanticSelectionAudit; adoption_audit?: AdoptionAudit;
    processing_error?: {error_type?: string; http_status?: number | null};
    provenance?: {host_count: number; passage_count: number; duplicate_body_count: number;
      independence: string; date_review_required: boolean; note: string;
      sources: {source: string; host: string; published_at: string | null; publisher: string; date_status: string}[]};
    comparisons?: {left: string; right: string; label?: string; confidence?: number;
      forward?:{label:string;confidence:number};
      nli_evaluated?:boolean;comparison_status?:string;scope_uncertain?:boolean;scope_alignment?:{action:string;reason:string};
      reverse?: {label: string; confidence: number}; conflict?: boolean; directional_disagreement?: boolean; guard_reason?: string}[];
    search_diagnostics?: {source_errors?: string[]; providers?: {tavily?: {
      allowed_urls?: string[]; failed_urls?: string[]; body_passages?: number; error?: string;
      policy?: string; selected_sources?: {url: string; source_type: string; reason: string}[]}}};
    rejected?: {title: string; url: string; reason: string}[];
    web_corroboration?: {status: string;independence: string;candidate_pages?: number;
      rejected?: {url: string;reason: string}[];note?: string};
    origin_lookup?: {leads: {url: string;cited_by: string;kind: string}[];error?: string|null;
      diagnostics: {body_passages?: number;extract_requests?: number};note: string};
    conflicting_evidence?: QuestionEvidence[]}[];
  checks?: {subject: string; attribute: string; status: string}[]};
export type QuestionEvidence = {text: string; source: string; source_url?:string|null};
const coverageLabels: Record<string, string> = {answered: "직접 응답 형식 확인", partial: "일부 질문 미충족",
  abstained: "핵심 질문 판단 보류", missing: "직접 답변 부족", unassessed: "지원 밖 질문 · 사람 확인"};
function AdoptionDiagnostics({value}: {value: unknown}) {
  const audit = adoptionOverview(value);
  return <aside className="record-notice" aria-label="문장 선별과 근거 채택 진단">
    <p>관련 문장 {audit.semanticSelected === null ? '미기록' : `${audit.semanticSelected}개`} → 최종 채택 {audit.adopted === null ? '미기록' : `${audit.adopted}개`}</p>
    {audit.selectedIdCount !== null && <small>선택 ID 기록 {audit.selectedIdCount}개 · 원문 선택 기록이며 사실 판정 아님</small>}
    {audit.reasons.filter(row => row.reason !== 'adopted').map(row => <p key={row.reason}>{row.label} {row.count}개</p>)}
    {(audit.webStatusLabel || audit.webPages !== null) && <p>일반 웹 후보 {audit.webPages === null ? '페이지 수 미기록' : `${audit.webPages}페이지`} · {audit.webStatusLabel ?? '교차 대조 상태 미기록'} · 독립성 미확정</p>}
    <small>{audit.detailNotice} 문장 선별과 채택은 NLI 검증 성공이나 사실 정확도를 뜻하지 않습니다.</small>
  </aside>;
}
function DefinitionRecall({audit}:{audit?:SemanticSelectionAudit['definition_recall']}) {
  if(audit?.method!=='bounded-definition-recall-v59')return null;
  const count=(v:unknown)=>diagnosticCount(v)??'미기록';
  return <details><summary>핵심 정의 문장 보존 과정 · 사실 판정 아님</summary>
    <p>후보 자리 확보 {count(audit.candidate_reserved)}개 · 검증 단계 전달 {count(audit.selected)}개</p>
    <small>정의 문장 보존은 질문의 정답이나 NLI 검증 완료가 아닙니다.</small>
    {Array.isArray(audit.windows)&&audit.windows.map((row,i)=><div key={i}>
      <blockquote>{row.text}</blockquote><small>{row.url}</small>
      <p>{row.quality_rejection?`품질 검사 제외: ${row.quality_rejection}`:
        !row.in_candidate_budget?'후보 예산에서 제외':row.selected_for_verification===true?'원문 검증 후보로 전달':
        row.selected_for_verification===false?'후보에 포함됐으나 미선택':'후보에 포함 · 선택 결과 미기록'}</p>
    </div>)}
    {audit.trace_truncated&&<p>정의 문장 추적 표시 한도에 도달했습니다.</p>}
  </details>;
}
function NoveltyNotice({audit}:{audit?:SemanticSelectionAudit['novelty_filter']}) {
  if(audit?.method!=='available-context-budget-v69' || audit.truth_judgment!==false)return null;
  const count=diagnosticCount(audit.already_available_windows);
  return <p>기존 원문에 포함된 반복 구간 {count??'미기록'}개를 선별 예산에서 제외했습니다. 기존 근거는 보존되며, 새 후보의 관련성·진위는 별도 검사합니다.
    {audit.identity_policy==='display-context-identity-v76'&&' 같은 페이지의 지원되는 링크·굵은 글씨·공백 표시 차이도 비교했습니다. 비교용 정규화이며 NLI 원문을 바꾸지 않습니다. 새 부정·한정이 붙은 긴 문맥은 단순 중복으로 버리지 않습니다.'}</p>;
}
function Coverage({value}: {value?: AnswerCoverage}) {
  if (!value?.status && value?.claim_coverage?.complete !== false) return null;
  const limitationRecheck = value.structured_limitation_audit?.method==='exact-membership-limitation-recheck-v96'
    ? value.structured_limitation_audit : undefined;
  const activeLimits = limitationRecheck?.remaining ?? value.structured_answer?.limitations;
  const adoptedOriginal = value.structured_original_adoption;
  const adoptedSourceUrl = adoptedOriginal && relationSourceHref(adoptedOriginal.source_url);
  const scopeRepair=value.issuer_scope_repair?.method==='issuer-draft-scope-repair-v149'?value.issuer_scope_repair:undefined;
  const scopeRepairSource=scopeRepair?.source_url ? relationSourceHref(scopeRepair.source_url) : undefined;
  const uncoveredSpans = Array.isArray(value.claim_coverage?.uncovered_spans)
    ? value.claim_coverage.uncovered_spans
      .filter(span => span && typeof span === 'object' && !Array.isArray(span) && typeof span.text === 'string' && span.text.trim().length > 0)
      .map(span => span.text)
    : [];
  return <aside className="record-notice" aria-label="질문 응답 충족 검사">
    <h4>질문 응답 충족 · {value.status ? coverageLabels[value.status] ?? "사람 확인 필요" : "미측정"}</h4>
    <small style={{display:'block'}}>검증 코드 버전: {value.pipeline_version ?? '미기록 · 현재 서버 버전으로 추정하지 않음'}</small>
    <EvidencePipelineOverview audit={value.evidence_pipeline}/>
    {scopeRepair && <section aria-label="답변 적용 범위 보완">
      <h4>답변의 적용 범위 보완 · NLI 판정과 별도</h4>
      {scopeRepair.status==='repaired' ? <>
        <p>질문의 적용 조건이 초안에 빠져 있어, 공식 원문과 일치하는 조건만 한 번 덧붙였어요. 기준값과 원문의 예외는 그대로예요.</p>
        <div className="revision-comparison">
          <div><h4>처음 답변</h4><blockquote>{scopeRepair.before}</blockquote></div>
          <div><h4>조건 보완 후 · 비교할 문장</h4><blockquote>{scopeRepair.after}</blockquote></div>
        </div>
      </> : <p>질문·초안·공식 원문의 조건을 안전하게 맞출 수 없어 초안을 수정하지 않았어요. 사람 검수가 필요해요.</p>}
      {scopeRepairSource && <a href={scopeRepairSource} target="_blank" rel="noopener noreferrer">공식 원문 ↗</a>}
      <small>조건을 보완한 기록이며, 자동 검증 완료나 사실 정정을 뜻하지 않습니다.</small>
    </section>}
    {value.verification_progress?.method==='verification-progress-v127' && <section aria-label="검증 단계별 결과">
      <p><strong>검증 단계</strong> · 채택 원문 {value.verification_progress.adopted_question_passages}개 · 원명제 NLI {value.verification_progress.original_question_nli_comparisons}회<br/>
        본문 주장 {value.verification_progress.body_claims.total}개 · NLI 지지 {value.verification_progress.body_claims.supported} · 모순 {value.verification_progress.body_claims.refuted} · 중립 {value.verification_progress.body_claims.neutral} · 근거 부족 {value.verification_progress.body_claims.insufficient_evidence}
        {!!value.verification_progress.body_claims.processing_failed && ` · NLI 실행 실패 ${value.verification_progress.body_claims.processing_failed}`}</p>
      {!!value.verification_progress.body_nli_reused_pairs && <p>동일한 본문 주장·원문 쌍의 모델 출력 {value.verification_progress.body_nli_reused_pairs}건을 재사용하고 출처와 범위 기준을 다시 검사했습니다.</p>}
      {!!value.verification_progress.body_claims.scope_or_input_hold && <p>입력 길이·관계 정책 보류: {value.verification_progress.body_claims.scope_or_input_hold}건 · NLI 중립과 별도</p>}
      {value.verification_progress.bottleneck!=='none' && <p>남은 확인: {({search_no_results:'검색 결과 없음',no_direct_evidence:'검색 결과는 있었지만 질문에 직접 답하는 근거를 채택하지 못함',no_adopted_evidence:'채택된 근거 없음',scope_mismatch:'원문과 질문의 조건·범위 불일치',nli_neutral:'NLI 중립 · 비교했지만 지지·모순을 확정하지 못함',nli_processing_error:'NLI 실행 실패 · 자동 판정하지 않음',scope_or_input_hold:'입력 길이 또는 비교 범위로 보류 · NLI 중립과 별도',draft_disagreement:'초안 방향이 직접 원문과 다름 · 출처 간 충돌과 별도',official_source_language_review:'질문의 원인을 다루는 외국어 기관 원문을 확보함 · 사람 검수 필요',body_recheck_required:'원래 질문의 방향은 확인했지만 답변 본문은 재검증 필요',processing_or_provider_error:'검색 서비스 또는 처리 오류',evidence_conflict:'근거 간 충돌',source_policy_review:'출처 검수 필요',out_of_scope:'지원 범위 밖',other_review:'추가 확인 필요'} as Record<string,string>)[value.verification_progress.bottleneck]??'추가 확인 필요'}</p>}
      {value.verification_progress.revision.answer_changed===false && <p>이전과 답변 내용이 같아 정정으로 집계하지 않습니다.{value.verification_progress.revision.same_answer_and_evidence && ' 근거 입력도 이전과 같습니다.'}</p>}
    </section>}
    {value.verified_source_followthrough?.method==='verified-source-followthrough-v127' && value.verified_source_followthrough.verified_body_excerpt.length>0 && <section aria-label="같은 원문에서 확인한 답변 문장">
      <h4>질문 판정에 쓴 원문으로 확인한 본문</h4>
      {value.verified_source_followthrough.verified_body_excerpt.map((row,i)=>{const href=relationSourceHref(row.source_url);return <article key={i}>
        <p>{row.claim}</p><blockquote>{row.evidence_text}</blockquote>
        {href && <a href={href} target="_blank" rel="noopener noreferrer">근거 원문 ↗</a>}
      </article>;})}
      <small>표시된 문장만 같은 원문과 대조했습니다. 전체 답변의 자동 검증 완료를 뜻하지 않습니다.</small>
    </section>}
    {adoptedOriginal?.adopted && adoptedOriginal.used_for_nli===false &&
      <p><strong>기관 원문 채택 · 수치 직접 대조</strong> · {adoptedSourceUrl
        ? <a href={adoptedSourceUrl} target="_blank" rel="noopener noreferrer">{adoptedOriginal.source_title} ↗</a>
        : adoptedOriginal.source_title} · NLI 미실행, 사람 검수 필요</p>}
    {Array.isArray(value.issues) && value.issues.map((issue, i) => <p key={i}>{issue}</p>)}
    {value.membership_correction_coverage?.method==='nli-anchored-membership-correction-v97' && <details>
      <summary>질문에 직접 답한 정정으로 인정한 이유</summary>
      <p>원래 주장: {value.membership_correction_coverage.original_claim}<br/>
      검증된 정정 문장: {value.membership_correction_coverage.corrected_claim}</p>
      <small>같은 대상의 소속을 묻는 주장을 반박했고, 같은 원문이 정정 문장도 지지했습니다. 출처와 최종 완료 조건은 별도로 확인합니다.</small>
    </details>}
    <small>대상·속성·범위와 불확실성 표현을 검사합니다. 사실 정확도나 NLI 점수가 아닙니다.</small>
    {Array.isArray(value.response_limitations) && value.response_limitations.length>0 && <section aria-label="NLI 사실 판정과 분리한 한계 안내">
      <h4>한계 안내 · NLI 사실 판정 대상에서 제외</h4>
      {value.response_limitations.map((row,i)=><blockquote key={i}>{row.text}</blockquote>)}
      <small>사실의 지지·모순·중립 결과를 만든 것이 아닙니다. 한계가 남아 있으므로 전체 검증 완료로 처리하지 않습니다. 혼합 문장은 계속 검증합니다.</small>
    </section>}
    {value.answer_quality?.requires_revision && <section aria-label="근거 한정과 답변 범위 점검">
      <h4>근거의 한정 표현·답변 범위 수정 필요</h4><p>{value.answer_quality.note}</p>
      {Array.isArray(value.answer_quality.findings) && value.answer_quality.findings.map((row,i)=><article key={i}>
        <p>{row.message}</p><blockquote>{row.claim}</blockquote>
        {row.source_text && <details><summary>한정을 포함한 원문 · 답변과 구분</summary><blockquote>{row.source_text}</blockquote></details>}
      </article>)}
    </section>}
    {!!value.answer_quality?.scope_diagnostics?.length && <details><summary>분류 정의와 순위 속성의 한정 범위</summary>
      {value.answer_quality.scope_diagnostics.filter(row=>row.code==='reported_rank_not_classification' && row.truth_judgment===false && row.definition_context?.method==='definition-attribute-binding-v65').map((row,i)=><article key={i}>
        <p>{row.note}</p><p>원문 분류 구절: {row.definition_context?.class_phrase} · 전언 한정 범위: 순위 속성</p>
        <blockquote>{row.source_text}</blockquote><p>대조한 답변: {row.claim}</p>
      </article>)}
    </details>}
    {!!value.answer_quality?.scope_diagnostics?.some(row=>row.code==='reported_count_not_classification' && row.truth_judgment===false && row.attribute_scope?.method==='count-qualification-scope-v68') && <details><summary>분류와 개수 속성의 한정 범위</summary>
      {value.answer_quality.scope_diagnostics.filter(row=>row.code==='reported_count_not_classification' && row.truth_judgment===false && row.attribute_scope?.method==='count-qualification-scope-v68').map((row,i)=><article key={i}>
        <p>{row.note}</p><p>전언 한정 범위: 개수 {row.attribute_scope?.count_text} · 분류의 참·거짓 판정은 별도입니다.</p>
        <blockquote>{row.source_text}</blockquote><p>대조한 답변: {row.claim}</p>
      </article>)}
    </details>}
    {value.structured_answer && <section aria-label="구조화된 사실 답변과 확인 한계">
      <h4>사실 답변과 확인 한계 분리</h4>
      {value.structured_answer.status==='validated'?<>
        <p>위 답변의 사실 문장을 NLI 대상으로 사용합니다. 아래 항목은 질문에서 복사한 미확정 범위이며 사실 판정이 아닙니다.</p>
        {value.structured_answer.system_notice && <p>사실 답변 없음 · 상태 안내만 표시했습니다.</p>}
        {value.structured_answer.direct_answer && <p>생성 모델의 제안만으로 예·아니요를 확정하지 않습니다. 원명제·직접 근거 검사가 미확정이면 사실 설명만 표시합니다.</p>}
        {value.structured_answer.direct_answer?.inconsistent && <p>모델의 단정 제안과 응답어가 서로 달라 직접 응답을 보류했습니다.</p>}
        {!!value.structured_answer.atomic_expansions?.length && <details><summary>생성 답변의 주장 분리 기록 · 근거 원문 변경 없음</summary>
          {value.structured_answer.atomic_expansions.filter(row=>row.method==='generated-classification-atomicity-v69' && row.truth_judgment===false && row.source_premise_changed===false).map((row,i)=><article key={i}>
            <p>모델 원래 문장: {row.original}</p>{row.facts.map((fact,j)=><p key={j}>독립 검증 대상: {fact}</p>)}
            <small>부정·분류와 전언 한정을 나눈 생성 답변입니다. 분리 자체는 NLI 판정이나 검증 완료가 아닙니다.</small>
          </article>)}
        </details>}
        {!!value.structured_answer.removed_response_particles?.length && <details><summary>원래 모델 응답어 분리 기록 · 검증된 답변 아님</summary>
          {value.structured_answer.removed_response_particles.map((row,i)=><p key={i}>모델 원문: {row.original}<br/>분리한 응답어: {row.removed}<br/>검증 대상 원문: {row.remainder || '없음'}</p>)}
        </details>}
        {activeLimits?.map((row,i)=><p key={i}>질문 구간: “{row.question_span}” · {({not_in_evidence:'직접 근거 미확보',conflicting_evidence:'근거 충돌',ambiguous_scope:'범위 미확정'} as Record<string,string>)[row.reason]??'확인 필요'} · NLI 판정 대상 아님</p>)}
        {!!activeLimits?.length && <strong>확인 한계가 남아 있어 자동 검증 완료가 아닙니다.</strong>}
        {!!limitationRecheck?.resolved.length && <details><summary>근거를 다시 확인해 해제한 한계</summary>
          {limitationRecheck.resolved.map((row,i)=><p key={i}>“{row.question_span}” · 생성 모델은 처음에 직접 근거 미확보로 표시했으나 원래 주장에 대한 NLI 반박을 확인했습니다. 다른 검수 사유는 유지됩니다.</p>)}
        </details>}
      </>:<><p>구조화 응답 형식 또는 원문 연결 확인 실패 · 검수 필요. 사실 문장은 검증 대상에 남깁니다.</p>
        {value.structured_answer.unvalidated_response && <details><summary>형식 미검증 모델 응답 원문 · 검증된 답변 아님</summary><blockquote>{value.structured_answer.unvalidated_response}</blockquote></details>}
      </>}
    </section>}
    <ClassificationRelations audit={value.classification_relations}/>
    {value.verification_contract?.method==='verification-contract-v83' && <details>
      <summary>질문 유형별 검증 경로 · {({classification:'분류',quantity:'수량·단위',year:'사건·연도',cause:'원인',comparison:'비교·범위',element_symbol:'원소 기호',other:'기타'} as Record<string,string>)[value.verification_contract.kind]??'기타'}</summary>
      <p>필요 근거: {value.verification_contract.required_evidence?.join(' / ')}. 유형 구분만으로 사실이나 자동 완료를 확정하지 않습니다.</p>
    </details>}
    {value.relation_path_verification?.method==='atomic-source-relation-path-v83' && <details>
      <summary>명시적 원문 관계의 단계별 검증 · {value.relation_path_verification.status==='verified_path'?'경로 확인':'미확정'}</summary>
      <p>원문을 합쳐 NLI 전제로 만들지 않습니다. 각 관계를 따로 대조하며, 단계 확률을 합친 전체 신뢰도는 만들지 않습니다. 출처 진실성의 절대적 보증은 아닙니다.</p>
      {value.relation_path_verification.comparisons?.map((leg,i)=><article key={i}>
        <p>{leg.leg_supported?'관계 지지 확인':'관계 미확정'} · {leg.relation}</p>
        {typeof leg.raw_prediction?.confidence==='number' && Number.isFinite(leg.raw_prediction.confidence) && <p>
          단계 모델 판정: {({supported:'지지',refuted:'모순',neutral:'중립'} as Record<string,string>)[leg.raw_prediction.label??'']??'미확인'} · 관계 확률 {(leg.raw_prediction.confidence*100).toFixed(2)}% (사실 정확도 아님)
        </p>}
        <p>원문: {leg.input_snapshot?.premise}</p><p>대조 명제: {leg.input_snapshot?.hypothesis}</p>
        <a href={relationSourceHref(leg.source_url)} target="_blank" rel="noreferrer">관계 근거 원문 열기</a>
      </article>)}
    </details>}
    <SourceDimensions audit={value.source_dimensions}/>
    {value.polarity_audit && value.polarity_audit.status!=='not_applicable' && <details open={value.polarity_audit.requires_review}>
      <summary>예·아니요 별도 검사 · {value.polarity_audit.requires_review ? '원래 명제의 단정 미확정' : '관계 신호 확인 · 사실 보증 아님'}</summary>
      <p>{value.polarity_audit.note}</p>
      {value.polarity_audit.taxonomic_exclusion_proof?.method==='same-backbone-class-exclusion-v134' && (()=>{
        const proof=value.polarity_audit.taxonomic_exclusion_proof;
        const membership=relationSourceHref(proof.source_url), identity=relationSourceHref(proof.identity.source_url);
        const observed=relationSourceHref(proof.observed_class.url), requested=relationSourceHref(proof.requested_class.url);
        return <section aria-label="공식 분류 목록으로 원래 주장 검토">
          <p><strong>원래 주장: 구조화 분류 대조로 반박</strong> · 직접 NLI 판정은 아닙니다.</p>
          <p>대상 연결: {proof.subject} · 공통 분류 {proof.shared_family} {identity&&<a href={identity} target="_blank" rel="noopener noreferrer">대상 연결 근거 ↗</a>}</p>
          <p>NLI가 지지한 본문: {proof.supported_claim} {membership&&<a href={membership} target="_blank" rel="noopener noreferrer">분류 원문 ↗</a>}</p>
          <blockquote>{proof.original_quote}</blockquote>
          <p>같은 GBIF 분류 목록의 서로 다른 강: {observed?<a href={observed} target="_blank" rel="noopener noreferrer">{proof.observed_class.name}</a>:proof.observed_class.name} / {requested?<a href={requested} target="_blank" rel="noopener noreferrer">{proof.requested_class.name}</a>:proof.requested_class.name}</p>
          <small>본문의 중립 판정과 최종 답변의 검수 상태는 별도로 유지합니다.</small>
        </section>;
      })()}
      {value.polarity_audit.statute_scope_proof?.method==='exact-article-question-scope-v124' && <section aria-label="공식 조문 직접 대조">
        <p>공식 조문 직접 대조 · {value.polarity_audit.lead} · NLI 점수 아님</p>
        <blockquote>{value.polarity_audit.statute_scope_proof.original_quote}</blockquote>
        <p>같은 조문·항·조건을 비교했습니다. 아래 원래 질문의 NLI 출력은 변경하지 않았습니다.</p>
      </section>}
      {value.polarity_audit.symbol_value_proof?.method==='exact-source-element-symbol-v86' && <p>
        원문 기호 대조: 질문 후보 {value.polarity_audit.symbol_value_proof.question_value} / 원문 기호 {value.polarity_audit.symbol_value_proof.source_value}.
        {' '}원문 기호를 밝힌 답변 문장은 NLI 지지로 확인했습니다. 아래 원질문의 NLI 원시 출력은 그대로 표시합니다.
      </p>}
      {value.polarity_audit.question_routing?.method==='question-routing-v62' && <p>
        공통 질문 유형: {({ranked_attribute:'최상급 속성·비교 범위',nominal_classification:'분류 소속',quantified_nominal:'수량',past_polar:'과거형 명제',cause:'원인 관계',comparison:'비교 관계',element_symbol:'원소 기호',other:'기타 문형'} as Record<string,string>)[value.polarity_audit.question_routing.kind]??'미확인'}
        {' · '}질문 계획과 최종 검사의 공통 판별 기준이며 사실 판정이 아닙니다.</p>}
      {value.polarity_audit.status==='confirmed_relation' && value.polarity_audit.assertion_displayed===false && <p>근거 대조 응답: {value.polarity_audit.lead} · 수집 근거와의 관계 신호이며 독립적 사실 보증은 아닙니다.</p>}
      {value.polarity_audit.assertion_displayed===false && <p>{value.polarity_audit.requires_review?'단정 응답 보류 · 예·아니요를 최종 답변으로 표시하지 않습니다.':'직접 응답 대조 신호 확인 · 사실 진실성 보증은 아닙니다.'}</p>}
      {value.polarity_audit.proposition && <p>대조 명제: {value.polarity_audit.proposition}</p>}
      {value.polarity_audit.condition_scope && <p>질문에 적용된 조건: {(value.polarity_audit.condition_scope.parts??[value.polarity_audit.condition_scope]).map(part=>part.condition+(/^(때|경우)/.test(part.marker)?' ':'')+part.marker).join(' / ')}{value.polarity_audit.condition_scope.unmatched_candidate_count > 0 && ` · 조건이 맞지 않아 비교하지 않은 근거 ${value.polarity_audit.condition_scope.unmatched_candidate_count}개`}</p>}
      {value.polarity_audit.independent_comparison===true && <p>LLM의 예·아니요 제안과 독립적으로 원명제를 검사했습니다. 별도 확인 신호: {({yes:'지지 방향 확인',no:'모순 방향 확인',unconfirmed:'미확정'} as Record<string,string>)[value.polarity_audit.verified_direct_answer??'unconfirmed']??'미확정'}. 답변 전체의 한계·출처 정책은 별도로 유지됩니다.</p>}
      {value.polarity_audit.candidate_selection?.method==='direct-polarity-diversity-v72' && value.polarity_audit.candidate_selection.opposing_polarities_represented===true && value.polarity_audit.candidate_selection.selection_is_truth_judgment===false && <p>긍정·부정 진술을 담은 근거를 각각 선택해 최대 2개 근거를 원명제 NLI로 비교했습니다. 검색 순서나 같은 방향의 중복 근거만으로 확정하지 않으며, 문구의 방향 자체는 진위 판정이 아닙니다.</p>}
      {Array.isArray(value.polarity_audit.comparisons) && value.polarity_audit.comparisons.map((row,i)=><article key={i}>
        {row.conditional_scope_matched && <p>{row.conditional_exact_paragraph?'질문에서 지정한 공식 조문의 해당 항 원문을 비교했습니다.':'질문과 같은 조건이 명시된 구절을 비교했습니다.'}</p>}
        {row.input_snapshot && <blockquote>{row.input_snapshot.premise}</blockquote>}
        <NliInputTrace trace={row.raw_prediction?.input_preprocessing}/>
        <NliRetryNotice receipt={row.retry ?? row.raw_prediction?.retry}/>
        {row.status==='processing_failed' && !row.retry && <p>NLI 실행 실패 · 이 비교의 모델 판정 없음</p>}
        {row.classification_scope?.syntax==='named-group-members-v62' && <p>원문 내부의 분류군 정의와 같은 분류군의 명칭 연결을 확인한 뒤 원명제 NLI로 전달했습니다.</p>}
        {row.ranked_scope?.eligible===true && <p>비교 범위·대상 집단·순위 표현의 연결을 확인한 뒤 원명제 NLI로 전달했습니다.</p>}
        {row.classification_admission?.method==='classification-admission-v63' && <p>{row.classification_admission.confirmation_eligible?'같은 주어의 요청 분류 관계를 확인해 원문 전체를 원명제 NLI로 전달했습니다. 비교 허용 자체는 검증 완료가 아닙니다.':'관련 문맥을 원명제 NLI로 비교했지만, 요청 분류의 직접 관계는 미확정입니다. 이 비교만으로 예·아니요를 자동 확정하지 않습니다.'}</p>}
        {row.classification_admission?.definition_context?.method==='definition-attribute-binding-v65' && <p>앞의 분류 정의와 뒤의 순위 속성을 구분해 전체 원문을 비교했습니다. 원문을 분류 정답으로 다시 작성한 것이 아닙니다.</p>}
        {row.classification_admission?.taxonomic_nominal?.method==='taxonomic-nominal-role-v73' && row.classification_admission.taxonomic_nominal.truth_judgment===false && <p>명시적인 분류명과 뒤의 생물 명사구를 연결했습니다. 문형 해석은 사실 판정이 아니며, 원문 전체의 NLI 지지와 다른 완료 조건은 별도로 필요합니다.</p>}
        {row.classification_admission?.contrast_relation?.method==='explicit-negative-contrast-v74' && row.classification_admission.contrast_relation.self_opposing===false && row.classification_admission.contrast_relation.truth_judgment===false && <p>같은 주어의 명시적인 부정 연결 문형을 확인했습니다. 다른 분류라는 이유로 부정을 추론한 것이 아니며, 원문 전체의 NLI 모순 판정과 방향 일치가 별도로 필요합니다.</p>}
        {row.classification_admission?.alias_scope?.method==='labelled-name-scope-v73' && row.classification_admission.alias_scope.nli_premise_changed===false && <p>언어가 명시된 외국어 이름과 본문의 선택·조건 표현을 구분했습니다. NLI 입력 원문에서 별칭을 삭제하거나 바꾸지 않았습니다.</p>}
        {row.classification_admission?.measurement_parent_scope?.method==='measurement-parent-observation-v76' && row.classification_admission.measurement_parent_scope.truth_judgment===false && row.classification_admission.measurement_parent_scope.confirmation_eligible===false && <p>분류 설명 뒤의 측정 속성 문맥을 구분해 전체 원문을 관찰용 NLI로 전달했습니다. 측정 범위 때문에 생긴 보류를 관찰과 확정으로 구분하며, 높은 점수만으로 소속·비소속을 자동 확정하지 않습니다.</p>}
        {row.classification_admission?.membership_context?.method==='membership-role-binding-v66' && <p>문장 끝 표현 대신 주어와 소속 분류의 역할을 연결했습니다. 전체 원문에 대한 NLI 지지·모순과 방향 일치가 별도로 필요합니다.</p>}
        {row.classification_admission?.correction_context?.method==='explicit-classification-correction-v69' && <p>같은 주어의 과거 오인 분류와 명시적 현재 재분류를 연결했습니다. 분류 간 배타성을 가정한 것이 아니며, 원문 전체의 NLI 결과와 방향 일치가 별도로 필요합니다.</p>}
        {row.classification_admission?.reported_class_context?.method==='reported-class-context-v66' && <p>바로 앞 주어에 연결한 전언형 분류 문맥을 관찰용으로 비교했습니다. 높은 모델 점수만으로 현재 소속이나 비소속을 확정하지 않습니다.</p>}
        {row.duration_support_veto ? <p>같은 사건을 가리키는 두 기간의 범위가 겹치지 않아 모델의 지지 판정을 채택하지 않았습니다. 원래 NLI 판정은 기록에 보존했습니다.</p> :
          row.explicit_predicate_polarity_consistent===false && row.classification_admission?.confirmation_eligible!==false && <p>{value.polarity_audit?.symbol_value_proof?.method==='exact-source-element-symbol-v86'?'원질문의 NLI 방향이 원문 기호와 달라 직접 판정으로 채택하지 않았습니다. 위의 원문 값 대조로 별도 확인했습니다.':row.classification_admission?'직접 분류 진술의 긍정·부정 방향과 응답 제안이 맞지 않아 단정을 보류했습니다.':'직접 진술의 긍정·부정 방향과 대조 결과가 일치하지 않아 단정을 보류했습니다.'} 아래 모델 원시 판정을 바꾼 것은 아닙니다.</p>}
        <small>{row.raw_prediction ? `별도 원명제 NLI: ${row.raw_prediction.label}` : '대조 미완료'} · 답변 본문 주장 판정과 별도 기록</small>
      </article>)}
      {!!value.polarity_audit.direct_evidence_rejections?.length && <details><summary>직접 관계·비교 범위가 미확정이어서 원명제 NLI에 사용하지 않은 근거</summary>
        {value.polarity_audit.direct_evidence_rejections.map((row,i)=><article key={i}><blockquote>{row.input_snapshot?.premise}</blockquote>
          <p>{row.classification_admission?.reason==='self_opposing_classification_contrast'?'같은 문장에서 동일 분류를 부정하고 다시 긍정하는 충돌이 있어 자동 확정하지 않았습니다.':row.classification_admission?.reason==='opposing_requested_predicates_in_parent'?'같은 원문 안에 같은 대상·요청 분류의 긍정과 부정 진술이 함께 있어 자동 확정 근거로 사용하지 않았습니다.':row.classification_admission?.reason==='parent_coherence_budget_exceeded'?'원문 길이·문장 수가 문맥 검사 한도를 넘어 일부 문장만으로 확정하지 않았습니다.':row.reason==='ranked_attribute_scope_not_direct'?'최상급 속성 또는 비교 범위·기준의 연결을 확인하지 못했습니다.':row.reason==='element_symbol_scope_not_direct'?'같은 원소의 기호를 직접 명시한 문장이 아닙니다.':'같은 대상의 요청 분류 여부를 직접 밝히지 않았습니다.'} NLI 미실행 · 거짓/중립 판정이 아닙니다.</p><small>{row.source_url}</small></article>)}
      </details>}
    </details>}
    {Array.isArray(value.processing_timings?.stages) && <details><summary>완료된 처리 단계별 소요시간</summary>
      <small>{value.processing_timings.note}</small>
      {value.processing_timings.stages.filter(row=>row && typeof row.stage==='string' && Number.isFinite(row.elapsed_ms) && row.elapsed_ms>=0)
        .map((row,i)=><p key={i}>{({retrieve:'입력 근거 조회',validate_sources:'문서 근거 검증',retrieve_question_evidence:'질문 분석·외부 근거 선택',generate:'답변 생성',decompose:'주장 분해',retrieve_claim_evidence:'주장별 근거 선택',verify:'NLI·응답 범위 검사',research:'추가 검색·재생성',repair:'원문 보완·재생성',refine:'답변 수정'} as Record<string,string>)[row.stage] ?? '기타 처리'} · {(row.elapsed_ms/1000).toFixed(2)}초</p>)}
    </details>}
    {value.attribute_alignment?.requires_review && <section aria-label="요청 속성과 미확정 반박 검사">
      <h4>요청한 행위·수단의 직접 근거 미확정</h4>
      <p>관련된 원리 설명이 요청한 행위의 수단을 증명하지는 않습니다. {value.attribute_alignment.note}</p>
      {Array.isArray(value.attribute_alignment.supported_claims) && value.attribute_alignment.supported_claims.length > 0 && <>
        <h4>NLI 지지로 기록된 부분 · 사실 보증 아님</h4>
        {value.attribute_alignment.supported_claims.map((row,i)=><blockquote key={i}>{row.claim}</blockquote>)}
      </>}
      {Array.isArray(value.attribute_alignment.unconfirmed_assertions) && value.attribute_alignment.unconfirmed_assertions.length > 0 && <>
        <h4>반박이 미확정인 부분 · 자동 확정하지 않음</h4>
        {value.attribute_alignment.unconfirmed_assertions.map((row,i)=><blockquote key={i}>{row.claim}</blockquote>)}
      </>}
      {Array.isArray(value.attribute_alignment.limitation_statements) && value.attribute_alignment.limitation_statements.length > 0 && <>
        <h4>근거의 한계 설명 · 사실 부정과 구분</h4>
        {value.attribute_alignment.limitation_statements.map((row,i)=><blockquote key={i}>{row.claim}</blockquote>)}
      </>}
    </section>}
    {value.claim_coverage?.complete === false && <section aria-label="답변 주장 분해 누락 구간">
      <h4>검증 대상에서 누락된 답변 구간</h4>
      {uncoveredSpans.map((span, i) => <blockquote key={i}>{span}</blockquote>)}
      {!uncoveredSpans.length && <p>누락 구간의 원문을 확인할 수 없습니다. 전체 답변의 검증 범위를 다시 확인해야 합니다.</p>}
      <small>거짓으로 판정한 내용이 아니라 아직 검증되지 않은 부분입니다. 질문에 답했는지와 답변 전체가 검증됐는지는 별개입니다.</small>
    </section>}
    {value.answer_provenance?.mode==='source_quote' && <p>원문 인용 답변 · {value.answer_provenance.note}</p>}
    {value.draft_scope_filter?.method==='whole-draft-question-scope-v142' && <details>
      <summary>질문 범위 밖 문장 분리 · {value.draft_scope_filter.excluded.length}건</summary>
      <p>질문과 직접 관련된 문장만 다시 검증했습니다. 제외된 문장은 거짓으로 판정한 것이 아닙니다.</p>
      {value.draft_scope_filter.excluded.map((row,i)=><blockquote key={i}>{row.text}<br/><small>
        {({different_dated_event:'질문과 다른 사건의 날짜',different_subject:'질문과 다른 대상',different_scoped_attribute:'질문에서 요청하지 않은 속성'} as Record<string,string>)[row.reason]??'질문 범위 밖'}
      </small></blockquote>)}
      <details><summary>분리 전 초안</summary><p>{value.draft_scope_filter.original_draft}</p></details>
    </details>}
    {value.answer_provenance?.mode==='source_quote' && !value.answer_provenance.policy_version && <p role="status">초기 실험 인용 기록입니다. 최신 인용 품질 검사를 적용하지 않은 결과이므로 질문 적합성을 다시 검수해야 합니다.</p>}
    {value.refusal && <p>확인 불가로 정상 종료: {value.refusal.reason} 사실 판정을 완료한 것은 아닙니다.</p>}
    {value.retrieval_policy?.source_policy && <p>출처 정책: {value.retrieval_policy.source_policy.mode==='balanced'?'균형 · 일반 웹은 검수용으로 허용':'엄격'} · {value.retrieval_policy.source_policy.note}</p>}
    {value.web_corroboration?.requires_human_review && <aside className="record-notice" aria-label="웹 근거 교차 대조 검수 안내">
      <h4>{value.web_corroboration.status==='consistent_review'?'복수 웹 근거 교차 대조':'일반 웹 본문 후보'} · 사람 검수 필요</h4>
      <p>{value.web_corroboration.note}</p><strong>서로 다른 사이트여도 독립 출처라는 보장은 없습니다. 자동 검증 완료가 아닙니다.</strong>
    </aside>}
    {!!value.repair_history?.length && <details open><summary>원문 보완 후 전체 주장 재검증</summary>
      {value.repair_history.map((r,i)=><article key={i}><p>보완 {r.attempt}회 · 직접 근거 {r.selected}개</p><p>{r.queries.join(' / ')}</p><p>{r.reason}</p>
        {r.regeneration_skipped==='reused_search_and_unchanged_evidence' ? <p>같은 검색을 재사용했고 새 근거가 없어 답변을 다시 생성하지 않았습니다.</p> : <small>{r.policy} {r.conflict_preserved && '· 원래 근거 충돌 보존, 자동 확정 금지'}</small>}</article>)}
    </details>}
    {!!value.supplemental_research?.length && <details open><summary>보류 후 추가 검색 · 채택 과정</summary>
      {value.supplemental_research.map((r,i)=><article key={i}><h4>검색어: {r.query}</h4>
        {r.causal_search?.method==='split-cause-discovery-v135' && <p>검색 목적: {r.causal_search.role==='proposed_cause_comparison'?'입력한 원인의 직접 지지·반박':'실제 발생 원리 설명'}. 검색어 자체는 근거가 아닙니다.</p>}
        {r.primary_origin_trigger==='source_policy_blocked' && <p>첫 검색에서 답변이 보류되어 기존 추가 검색 1회를 기관 원문 탐색에 사용했습니다.</p>}
        {r.primary_origin_trigger==='causal_direct_origin' && <p>{r.causal_search?.role==='cause_effect_contrast'
          ?'직접 원문을 못 찾아 같은 원인·결과를 비교·구분하는 표현으로 다시 검색했습니다.'
          :'질문에 제시된 원인과 결과를 그대로 사용해 기관 원문을 찾았습니다.'} 다른 원인만 설명한 본문은 직접 근거로 채택하지 않습니다.</p>}
        <RecoveryNotice audit={r.relevance_recovery}/>
        <MissingRelationNotice audit={r.missing_relation_search}/>
        <SearchRedirectNotice audit={r.search_redirect}/>
        <p>{r.reason.join(' / ')} · 후보 {r.candidates}개 · 추가 채택 구간 {r.evidence.length}개 · 요청 관계 입증 여부는 별도</p>
        <p>{({new_evidence:'추가 원문으로 답변 재생성 후 NLI 재검증 · 새 관계 입증 여부는 별도', structured_original_adopted:'기관 원문을 답변 근거로 채택 · 표·환산식의 수치 직접 대조 · NLI 판정 아님', no_new_evidence:'최종 채택된 새 근거 없음 · 추가 생성 생략', search_error:'검색 오류 · 보류 유지', selection_error:'관련 문장 선택 처리 오류 · 근거 부재와 구분'} as Record<string,string>)[r.status] ?? '추가 검색 상태 확인 필요'}</p>
        <AdoptionDiagnostics value={r} />
        {r.event_scope_answer?.method==='requested-event-originals-v141' && <details>
          <summary>질문 밖 사건의 연도 차이 · 별도 검수</summary>
          <p>{r.event_scope_answer.note}</p>
          {r.event_scope_answer.background_date_disagreements.map((d,j)=><p key={j}>
            {d.event==='reconstruction'?'중건·재건':d.event==='destruction'?'소실':'배경 사건'}: {d.left_years.join(', ')}년 / {d.right_years.join(', ')}년 · 질문의 답과 별도</p>)}
          {r.event_scope_answer.review_only.map(e=><blockquote key={e.id}>{e.text}<br/><small>{e.source}</small></blockquote>)}
        </details>}
        <SearchStageSummary counts={r.search_stage_counts}/>
        <DefinitionRecall audit={r.semantic_relevance?.definition_recall}/>
        <RelationBudget audit={r.semantic_relevance?.relation_budget}/>
        <NoveltyNotice audit={r.semantic_relevance?.novelty_filter}/>
        <RelationGainNotice audit={r.semantic_relevance?.relation_novelty}/>
        {r.language_review_required && <p>영어 원문 포함 · 교차언어 판정은 사람 확인 필요</p>}
        <ForeignOfficialReview sources={r.foreign_official_candidates}/>
        {r.evidence.map(e=><blockquote key={e.id}>{e.text}<br/><small>{e.source}</small></blockquote>)}
      </article>)}
    </details>}
    {!!value.claim_retrieval?.length && <details><summary>답변의 세부 주장별 검색어와 근거 수</summary>
      {value.claim_retrieval.map((r,i)=><article key={i}><p>{r.claim}</p>
        {r.scoped_reused_count!==undefined ? <p>같은 기준으로 재대조한 기존 원문 {r.scoped_reused_count}개 · 추가 검색 없음</p>
          : <p>검색어: <mark>{r.query}</mark> · 외부 문단 {r.selected}개 {r.cached?"· 캐시 재사용":!r.searched?"· 미검색/예산 제한":""}</p>}
        <small>{r.note}</small></article>)}
    </details>}
    {!!value.retrieval?.length && <details><summary>질문별 근거 검색 · 채택/보류 이유</summary>
      {value.retrieval.map((item, i) => <article key={i}><h4>{item.query} · {({ready: "직접 근거 확보", structured_original_adopted:"기관 원문 채택", insufficient: "직접 근거 미확보", clause_scope_mismatch:"조항 등급·적용 대상 미확인", source_policy_blocked: "출처 검증 필요", planning_error: "질문 분석 API 오류", selection_error: "문장 선택 처리 오류", conflict: "근거 충돌 · 보류", search_error: "검색 오류", budget_limit: "검색 한도"} as Record<string,string>)[item.status] ?? "확인 필요"}</h4>
        <p>후보 {item.candidates ?? 0}개 · 직접 근거 후보 {item.selected}개. {item.note}</p>
        {item.official_primary_recall?.clause_scope && <p>조항 조건: {[...item.official_primary_recall.clause_scope.levels,...item.official_primary_recall.clause_scope.targets.map(target=>({"normal-size text":"일반 크기 텍스트","large-scale text":"큰 텍스트",indoor:"실내",outdoor:"실외","dry conditions":"건조 조건","wet conditions":"습윤 조건",input:"입력",output:"출력"} as Record<string,string>)[target]??target)].join(' · ')}. 조건 일치 {item.official_primary_recall.clause_scope.matched_windows}개 · 미확인 또는 불일치 본문 {item.official_primary_recall.clause_scope.rejected_windows}개. 질문에 나온 답 후보 수치는 선택 기준에 쓰지 않았습니다.</p>}
        {item.official_catalog_lookup && <p>{item.official_catalog_lookup.status==='adopted'
          ? '공식 데이터 목록 직접 확인 · 일반 검색 미사용'
          : item.official_catalog_lookup.status==='fetch_failed'
            ? '공식 데이터 목록 조회 실패 · 일반 검색으로 보완'
            : '공식 데이터 목록에 맞는 표 미확보 · 일반 검색으로 보완'}</p>}
        <SearchStageSummary counts={item.search_stage_counts}/>
        <ForeignOfficialReview sources={item.foreign_official_candidates}/>
        {item.official_statute_lookup && <aside className="record-notice">
          <strong>국가법령정보센터 · {item.official_statute_lookup.law} {item.official_statute_lookup.article}</strong>
          <p>{item.official_statute_lookup.status==='exact_article_found' ? '요청한 조문 원문 확보 · 질문과 일치하는지는 별도 검증' : item.official_statute_lookup.status==='lookup_failed' ? '공식 원문 조회 실패 · 조항이 없다는 뜻은 아닙니다.' : '정확히 일치하는 조문 본문을 확인하지 못했습니다.'}</p>
          {item.official_statute_lookup.url.startsWith('https://www.law.go.kr/') && <a href={item.official_statute_lookup.url} target="_blank" rel="noopener noreferrer">공식 조문 열기 ↗</a>}
        </aside>}
        <RecoveryNotice audit={item.classification_search}/>
        <MissingRelationNotice audit={item.missing_relation_search}/>
        {(item.semantic_relevance || item.adoption_audit) && <AdoptionDiagnostics value={item} />}
        <DefinitionRecall audit={item.semantic_relevance?.definition_recall}/>
        <RelationBudget audit={item.semantic_relevance?.relation_budget}/>
        <NoveltyNotice audit={item.semantic_relevance?.novelty_filter}/>
        <RelationGainNotice audit={item.semantic_relevance?.relation_novelty}/>
        {item.origin_lookup && <details><summary>인용된 원출처 탐색</summary><p>{item.origin_lookup.note}</p>
          <p>추출 요청 {item.origin_lookup.diagnostics.extract_requests??0}회 · 본문 구간 {item.origin_lookup.diagnostics.body_passages??0}개 · 오류 {item.origin_lookup.error??'없음'}</p>
          {item.origin_lookup.leads.map((lead,j)=><p key={j}>{lead.url}<br/><small>인용한 페이지: {lead.cited_by}</small></p>)}
        </details>}
        {item.web_corroboration && <details><summary>일반 웹 근거 채택·보류 점검</summary>
          {item.web_corroboration.status==='single_source_review' && <p>단일 웹 본문 · 검수용으로 허용 · 교차 대조 미실시 · 자동 검증 완료 아님</p>}
          {item.web_corroboration.status==='independent_source_required' && <p>분류 질문의 직접 근거가 단일 웹 출처뿐입니다. 독립 발행처의 직접 근거를 추가 확보해야 합니다.</p>}
          <p>대조 결과: {({single_source_review:'단일 본문 · 검수용 허용 · 교차 대조 미실시',consistent_review:'양방향 일치 · 검수 필요',insufficient_sources:'대조할 출처 부족',restricted_question:'민감·시점 의존 질문 제외',comparison_budget_hold:'대조 예산 한도',dependency_hold:'출처 의존성 의심',within_page_context_hold:'같은 페이지 문맥 검토 필요',relation_hold:'속성·사건 관계 검토 필요',conflict:'모순 신호',inconclusive:'일치 불확실',failed:'대조 처리 오류'} as Record<string,string>)[item.web_corroboration.status]??'확인 필요'} · 후보 페이지 {item.web_corroboration.candidate_pages??0}개 · 독립성 미확정</p>
          {item.web_corroboration.rejected?.map((r,j)=><p key={j}>{({classification_not_direct:'질문의 분류 명제를 직접 설명하지 않음',community_lead_only:'커뮤니티는 원출처 탐색에만 사용',same_publisher_group:'동일 발행 계열 가능성',duplicate_or_near_duplicate:'동일·유사 본문',shared_citation_or_republication:'공통 원출처·재인용 가능성'} as Record<string,string>)[r.reason]??'출처 검토 필요'}<br/><small>{r.url}</small></p>)}
        </details>}
        {item.semantic_relevance?.status==='failed' && <p role="status">문장 선택 실패: {item.semantic_relevance.error_type ?? '상세 미확인'}
          {item.semantic_relevance.http_status ? ` · HTTP ${item.semantic_relevance.http_status}` : ''} · 근거 부족이나 거짓 판정이 아닙니다.</p>}
        {item.processing_error && <p role="status">처리 오류: {item.processing_error.error_type ?? '상세 미확인'}
          {item.processing_error.http_status ? ` · HTTP ${item.processing_error.http_status}` : ''} · 추가 자동 호출을 중단했습니다.</p>}
        {item.semantic_relevance?.eligible_pool_size!==undefined && <details><summary>관련 문장 선별 진단 · 사실 판정 아님</summary>
          <p>선별 전 적격 구간 {item.semantic_relevance.eligible_pool_size}개 · 모델에 전달한 후보 {item.semantic_relevance.candidates ?? 0}개 · 후보 예산으로 제외 {item.semantic_relevance.budget_omitted ?? 0}개</p>
          {Object.entries(item.semantic_relevance.window_rejection_counts ?? {}).filter(([,count])=>typeof count==='number'&&Number.isFinite(count)).map(([reason,count])=><p key={reason}>{reason}: {count}개</p>)}
          {Array.isArray(item.semantic_relevance.prefiltered)&&item.semantic_relevance.prefiltered.filter(p=>p&&typeof p.reason==='string').map((p,j)=><p key={j}>{p.reason}<br/><small>{p.url}</small></p>)}
          <small>제외된 구간은 지지·모순 판정을 받은 것이 아닙니다. 후보 수가 늘어도 정답률 상승을 뜻하지 않습니다.</small>
        </details>}
        {item.provenance && <aside className="record-notice" aria-label="출처 날짜와 독립성 점검">
          <strong>출처·날짜 점검</strong><p>호스트 {item.provenance.host_count}개 / 문단 {item.provenance.passage_count}개 · 동일 본문 {item.provenance.duplicate_body_count}개</p>
          <p>출처 독립성: 미검증 {item.provenance.date_review_required && "· 시점 민감 질문: 날짜 검토 필요"}</p>
          {item.provenance.sources.map((s,j) => <p key={j}>{s.host || "URL 미확보"} · 발행일 {s.published_at || "미확인"} {s.publisher && `· ${s.publisher}`}</p>)}
          <small>{item.provenance.note}</small>
        </aside>}
        {item.comparison_uncertain && <p>근거의 비교 방향 또는 분류 검사에서 불확실성이 남았습니다. 답변은 생성할 수 있지만 자동 확정은 보류합니다.</p>}
        {Array.isArray(item.comparisons) && item.comparisons.length > 0 && <details><summary>근거 간 비교·범위 검사</summary>
          {item.comparisons.filter(c => c && typeof c === "object").map((c, j) => <article key={j}>
            {c.nli_evaluated===false && c.comparison_status==='not_compared_same_source_overlap' ? <p>NLI 미실행 · 같은 원문의 겹치는 구간이라 별개 출처로 비교하지 않았습니다.</p> :
            c.nli_evaluated===false && c.comparison_status==='not_compared_distinct_events' ? <p>NLI 미실행 · 서로 다른 사건의 날짜를 출처 모순으로 비교하지 않았습니다.</p> :
            c.nli_evaluated===false && c.scope_alignment?.action==='scope_hold' ? <p>NLI 미실행 · 현재/과거 비교 범위 미확정 · 일치·중립·모순 판정이 아닙니다. 사람 검토가 필요합니다.</p> : <>
            {c.scope_alignment?.action==='aligned_current_windows' && <p>현재 분류를 명시한 원문의 연속 구간끼리 비교했습니다. 전체 원문과 실제 입력 구간은 감사 기록에 별도 보존됩니다.</p>}
            {c.scope_alignment?.action==='parallel_comparative_context' && c.scope_uncertain && <p>두 원문에 적힌 비교 방향은 같지만 NLI는 모순으로 분류했습니다. 답변 생성을 막지는 않되, 원문 조건을 사람이 확인하기 전 자동 검증 완료로 표시하지 않습니다.</p>}
            <p>정방향: {({supported: "지지", refuted: "모순", neutral: "중립"} as Record<string,string>)[c.forward?.label ?? c.label ?? ''] ?? "미저장"} · {typeof (c.forward?.confidence ?? c.confidence) === "number" ? `${Math.round((c.forward?.confidence ?? c.confidence)! * 100)}%` : "확률 없음"}
              {c.reverse && <> / 역방향: {({supported: "지지", refuted: "모순", neutral: "중립"} as Record<string,string>)[c.reverse.label] ?? "확인 필요"} · {typeof c.reverse.confidence === "number" ? `${Math.round(c.reverse.confidence * 100)}%` : "확률 없음"}</>}</p>
            <small>{c.guard_reason ?? (c.directional_disagreement ? "단방향 모순 신호 · 사람 검토" : c.conflict ? "양방향 모순 신호 · 생성 보류" : "양방향 모순 조건 불충족 · 사실 보증 아님")}</small>
            </>}
          </article>)}
        </details>}
        {item.search_diagnostics?.providers?.tavily && <aside className="record-notice">
          <strong>일반 웹 검색 · Tavily</strong>
          <p>{item.search_diagnostics.providers.tavily.policy === "broad-priority-v1" ? "사이트 제한 없는 검색 · 우선순위 선별" : "허용 목록 검색 · 이전 기록"}</p>
          <p>선별 URL {item.search_diagnostics.providers.tavily.allowed_urls?.length ?? 0}개 · 추출 본문 {item.search_diagnostics.providers.tavily.body_passages ?? 0}개</p>
          {item.search_diagnostics.providers.tavily.selected_sources?.map((s, j) => <p key={j}>{({government: "공식 출처 후보", academic: "학술 출처 후보", news: "언론", encyclopedia: "백과", web: "일반 웹 · 출처 검토 필요"} as Record<string,string>)[s.source_type] ?? "출처 검토 필요"} · {s.reason}<br/><small>{s.url}</small></p>)}
          <small>검색 요약은 판정에서 제외합니다. 원문을 확보해도 관련성·범위·언어 검사에서 보류될 수 있습니다.</small>
          {!!item.search_diagnostics.providers.tavily.failed_urls?.length && <p>일부 페이지의 본문 추출에 실패했습니다.</p>}
        </aside>}
        {!!item.search_diagnostics?.source_errors?.length && <p>일부 검색 경로 오류: {item.search_diagnostics.source_errors.join(", ")}</p>}
        {!!item.conflicting_evidence?.length && item.conflicting_evidence.map((e, j) => <blockquote key={j}>{e.text}<br/><small>{e.source}</small></blockquote>)}
        {!!item.rejected?.length && <details><summary>자동 판정에서 제외한 자료</summary>{item.rejected.map((e, j) => <p key={j}>{e.title} · {e.reason}<br/><small>{e.url}</small></p>)}</details>}
      </article>)}
    </details>}
  </aside>;
}

export type RevisionStep = {
  phase?: 'human_review';
  reviewed_claim_ids?: string[];
  review_decisions?: {claim_id: string; label: string; comment?: string}[];
  iteration: number;
  answer: string;
  answer_coverage?: AnswerCoverage;
  decision?: {action: string; reasons: string[]; evidence_ids?: string[]};
  verdicts: { id: string; claim: string; label: string; explanation: string;
    confidence?: number; human_reviewed?: boolean; verification_method?: string;
    automatic_verdict?: unknown; human_decision?: unknown;
    relation_checks?: RelationCheck[];
    evidence?: {id?:string; text: string; source: string; source_url?: string | null} | null;
    comparison_items?: {evidence: {text: string; source: string}; label: string; explanation?: string}[] }[];
};

export function RevisionTimeline({initialAnswer, answer, steps = [], reason, coverage, questionEvidence = [], hideDraftReference=false}: {
  initialAnswer?: string; answer: string; steps?: RevisionStep[]; reason?: string;
  coverage?: AnswerCoverage; questionEvidence?: QuestionEvidence[];
  hideDraftReference?: boolean;
}) {
  if (!initialAnswer && !steps.length && !coverage?.status && coverage?.claim_coverage?.complete !== false) return null;
  const rounds = automaticSteps(steps);
  const firstRound = rounds[0]?.iteration === 0 ? rounds[0].answer : initialAnswer;
  return <section className="revision-panel" aria-label="답변 수정 전후 비교">
    <h3>답변 수정 전후 · 검증 과정</h3>
    <p>첫 생성 답변과 최종 답변을 비교합니다. 문서 자체가 잘못된 경우 첫 생성 전에 이미 외부 근거가 반영될 수 있습니다.</p>
    {!hideDraftReference && coverage?.reference_explanation && <aside className="record-notice" aria-label="미검증 참고 설명">
      <h4>미검증 참고 설명 · 모델 사전 지식</h4>
      <p>{coverage.reference_explanation.notice}</p>
      {draftRejection(coverage.reference_explanation, coverage.advisory_delivery_audit)?.issues.map((issue, i) => <p key={i}>{issue}</p>)}
      {coverage.reference_explanation.text && <p style={{whiteSpace:'pre-wrap'}}>{coverage.reference_explanation.text}</p>}
      <small>아래 검증 답변·문장별 판정과 별개입니다. 참고 설명은 사람 검수 완료로 처리되지 않습니다.</small>
    </aside>}
    <Coverage value={coverage} />
    {!!questionEvidence.length && <details><summary>질문에 직접 답할 수 있는 외부 근거 {questionEvidence.length}개</summary>
      {questionEvidence.map((item, i) => <article key={i}><blockquote>{item.text}</blockquote><small>{item.source}</small></article>)}
    </details>}
    {coverage?.attribute_alignment?.requires_review || coverage?.answer_quality?.requires_revision || !!coverage?.answer_presentation?.pending_claims.length ? <details><summary>최초·최종 원본 답변 비교 · 미확정 내용 포함</summary>
      <p>{initialAnswer || '과거 기록 · 미저장'}</p><p>{answer}</p>
      <small>감사·검수용 원본이며 미확정 반박을 확정 답변으로 제공하는 영역이 아닙니다.</small>
    </details> : <div className="revision-comparison">
      <article><h4>첫 생성 답변</h4><p>{initialAnswer || "과거 기록 · 미저장"}</p></article>
      <article><h4>최종 답변</h4><p>{answer}</p></article>
    </div>}
    {reason && <p className="record-notice">{reason}</p>}
    {steps.map((step, index) => {
      const round = rounds.indexOf(step);
      const caption = round > 0 ? revisionTextLabel(rounds[round-1], step, firstRound) : null;
      return <details key={index} className="revision-step">
      <summary>{step.phase === 'human_review' ? `현재 답변 버전 사람 검수 · ${step.reviewed_claim_ids?.length ?? 0}문장 · 사람 판정 분포` : `${roundName(step.iteration)}${caption ? ` · ${caption}` : ''} · 자동 판정 분포(정책 보류 포함)`} · 지지 {step.verdicts.filter(v => v.label === "supported").length} / 모순 {step.verdicts.filter(v => v.label === "refuted").length} / 중립 {step.verdicts.filter(v => v.label === "neutral").length}</summary>
      <p>{step.answer}</p>
      {step.phase === 'human_review' && step.review_decisions?.map(d=><p key={d.claim_id}>
        사람 판정: {({supported:'지지',refuted:'모순',neutral:'보류'} as Record<string,string>)[d.label] ?? d.label} · {step.verdicts.find(v=>v.id===d.claim_id)?.claim ?? d.claim_id}<br/>
        검수 이유: {d.comment || '의견 없음'}
      </p>)}
      {step.decision && <aside className="record-notice"><strong>다음 처리: {actionName(step.decision.action)}</strong>
        {step.decision.reasons.map((reason, i) => <p key={i}>{reason}</p>)}
      </aside>}
      <Coverage value={step.answer_coverage} />
      {step.verdicts.map(v => {
        const humanStep=step.phase==='human_review'||step.decision?.action==='human_review_completed';
        const presented={label:v.label as 'supported'|'refuted'|'neutral',confidence:v.confidence??NaN,
          explanation:v.explanation,humanReviewed:v.human_reviewed||humanStep,verificationMethod:v.verification_method,
          ...provenanceFromBackend(v)};
        const original=getAutomaticVerdict(presented),human=getHumanDecision(presented);
        const nli=getNliExecutionView({...presented,text:v.claim,evidence:v.evidence?.text,source:v.evidence?.source,
          evidenceId:v.evidence?.id,relationChecks:v.relation_checks},{
            nliMode:step.answer_coverage?.execution_profile?.nli_mode??coverage?.execution_profile?.nli_mode,
            knownNoComparison:step.answer_coverage?.evidence_pipeline?.bottlenecks?.raw_pairs===0 &&
              (original?.verificationMethod==='insufficient_evidence'||original?.verificationMethod==='conflicting_evidence'),
          });
        const names={supported:'지지',refuted:'모순',neutral:'중립'};
        return <article key={v.id}><strong>{v.claim}</strong>
        <p>{nli.title}{nli.confidence!==null&&` · 모델 관계 확률 ${Math.round(nli.confidence*100)}%`}</p>
        {human && <p>사람 판정 · 저장됨: {names[human.label]} · {human.comment||'의견 없음'}</p>}
        <p>{original?.explanation || (humanStep ? '원래 자동 판정 설명을 확인할 수 없습니다.' : v.explanation)}</p>
        <RelationExplanation checks={v.relation_checks} />
        <blockquote>{v.evidence?.text ?? "대조할 근거 없음"}</blockquote><small>{v.evidence?.source}</small>
        {!!v.comparison_items?.length && <details><summary>대조한 전체 근거 {v.comparison_items.length}개</summary>
          {v.comparison_items.map((item, i) => <div key={i}><p>{({supported: "지지", refuted: "모순", neutral: "중립"} as Record<string,string>)[item.label] ?? item.label} {item.explanation}</p>
            <blockquote>{item.evidence.text}</blockquote><small>{item.evidence.source}</small></div>)}
        </details>}
      </article>;})}
    </details>;
    })}
    <small>관계 판정과 수정 횟수는 사실 정확도·오류 수정 성공률이 아닙니다.</small>
  </section>;
}
