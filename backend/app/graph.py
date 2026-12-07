from typing import Any, Literal, TypedDict
import json
import uuid
import re

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from app.config import settings
from app.version import PIPELINE_VERSION
from app.schemas import Evidence, ExternalEvidence
from app.services.llm import LLMService
from app.services.nli import NLIService, safe_prediction
from app.services.retrieval import relevance_score, retrieve, split_atomic_claims
from app.services.web_retrieval import search_external_sources, select_external_passage, topic_relevance_score, select_question_passage, question_passage_rejection_reason
from app.services.semantic_selection import select_passages, assess_classification_coverage, safe_error_audit
from app.services.question_planning import retrieval_query
from app.services.search_discovery import intent_identity
from app.services.question_search_receipts import repeated_provider_input
from app.services.completion_policy import source_rejection_reason, retrieval_failure_note
from app.services.completion_policy import effective_source_type
from app.services.publisher_registry import balanced_policy, policy_summary
from app.services.answer_delivery import delivery_audit
from app.services.attribute_alignment import apply_attribute_alignment, scope_repair_query, matches_scope_request
from app.services.processing_timing import timed_node
from app.services.polarity_audit import audit_polarity
from app.services.epistemic_scope import wording_audit,qualification_feedback
from app.services.source_comparison_scope import (
    append_bounded_source_comparison, compare_scoped_sources, source_comparison_budget_used,
)
from app.services.event_comparison_scope import distinct_date_events, event_answer_sources
from app.services.limitation_notice import is_limitation_notice
from app.services.evidence_trace import selected_fragment, input_snapshot, source_pair_snapshot, text_hash
from app.services.verification_policy import comparison_guard, aggregate_predictions, apply_classification_policy
from app.services.body_evidence_roles import auxiliary_scope
from app.services.mixed_passage_scope import scope_mixed_passage
from app.services.question_coverage import question_requirements, assess_answer, answer_scope_issues
from app.services.relation_audit import audit_relations, apply_relation_policy, neutral_search_query
from app.services.evidence_audit import diverse_evidence, audit_evidence
from app.services.supplemental_research import plan_research, english_composition_passage
from app.services.completion_policy import (evidence_quality_reason, source_tier,
    direct_claim_reason, unverifiable_request, repair_plan)
from app.services.reference_sources import SUBJECT_ALIASES, needs_language_review
from app.services.search_availability import availability, overlapping_same_source, previous_tavily_extract_failures, reconcile_retained
from app.services.web_corroboration import assess_web_candidates,citation_leads,provisional_matches,stable_public_question,search_other_publishers
from app.services.tavily_search import extract_cited_origins
from app.services.claim_coverage import complete_answer_claims, audit_claim_coverage, answer_span_inventory
from app.services.structured_answer import structure_of, validated_structure, INVALID as INVALID_STRUCTURED_NOTICE
from app.services.classification_relevance import classification_search,definition_recovery_search,classification_terms
from app.services.classification_relations import relation_candidates
from app.services.attribute_search import focused_search
from app.services.source_recall import capital_discovery, foreign_official_candidates
from app.services.comparative_scope import conditioned_comparison_search, pair_comparison_search
from app.services.question_planning import exact_relation_plan
from app.services.search_quality import primary_origin_retry, exact_original_window, search_stage_counts
from app.services.causal_scope import proposed_cause, causal_evidence_role, causal_contrast_query
from app.services.answer_extraction import recover_generation
from app.services.revision_focus import scope_generated_answer
from app.services.intent_partial_answer import METHOD as INTENT_PARTIAL_METHOD, intent_partial_answer, scoped_research_conflict_rows
from app.services.completion_policy import primary_body
from app.services.atomic_diameters import numeric_diameter_claim, scoped_diameter_input, diameter_scope_held
from app.services.structured_adoption import choose_structured_original
from app.services.official_catalog import lookup_planet_catalog
from app.services.official_recall import recover_after_initial_search, publisher_clause_receipts, causal_review_receipts
from app.services.publisher_clause_nli import admit_issuer_claims
from app.services.issuer_scope_repair import repair_issuer_scope
from app.services.issuer_relation_guard import audit_issuer_prediction, bound_issuer_pair
from app.services.official_clause import constrained_standard,official_window,scoped_search_query
from app.services.evidence_pipeline import attach_evidence_pipeline
from app.services.statute_exception_nli import recheck as recheck_statute_exception
from app.services.statute_question_scope import apply_statute_question_scope,claim_paragraph
from app.services.source_dimensions import source_dimension_audit
from app.services.question_conclusion import question_conclusion
from app.services.answer_presentation import answer_presentation
from app.services.verification_followthrough import (polarity_anchors,evidence_first,revision_identity,
    followthrough_audit,progress_audit,body_prediction,nli_processing_failed)
from app.services.conclusion_research import missing_relation_search, relation_search_scope, comparable_relation_context


class VerificationState(TypedDict, total=False):
    draft_scope_filter: dict[str, Any] | None
    issuer_scope_repair: dict[str, Any]
    answer_recovery: dict[str, Any] | None
    answer_structure: dict[str, Any] | None
    polarity_cache: dict[str, Any]
    body_nli_cache: dict[str, Any]
    stage_timings: list[dict[str, Any]]
    thread_id: str
    question: str
    document_text: str
    document_name: str
    evidence: list[dict[str, Any]]
    source_verdicts: list[dict[str, Any]]
    correction_evidence: list[dict[str, Any]]
    claim_evidence: dict[str, list[dict[str, Any]]]
    answer: str
    claims: list[str]
    verdicts: list[dict[str, Any]]
    iteration: int
    status: str
    initial_answer: str
    revision_history: list[dict[str, Any]]
    stop_reason: str
    external_search_cache: dict[str, Any]
    claims_truncated: bool
    claim_coverage: dict[str, Any]
    question_evidence: list[dict[str, Any]]
    answer_coverage: dict[str, Any]
    question_retrieval: list[dict[str, Any]]
    generation_blocked: bool
    claim_retrieval: list[dict[str, Any]]
    claim_search_queries: dict[str, str]
    supplemental_research: list[dict[str, Any]]
    research_attempts: int
    repair_attempts: int
    repair_history: list[dict[str, Any]]
    refusal_reason: str
    question_intents: list[dict[str, Any]]
    question_plan_audit: dict[str, Any]
    semantic_claim_evidence: dict[str, list[str]]
    publisher_nli_admissions: dict[str, dict[str, Any]]
    answer_mode: str
    answer_source_ids: list[str]
    quoted_claims: list[str]
    provisional_evidence: list[dict[str, Any]]
    origin_lookup_done: bool
    web_lead_candidates: list[dict[str, Any]]
    web_leads_truncated: bool
    structured_original_answer: dict[str, Any]


class VerificationGraph:
    def __init__(self) -> None:
        self.llm = LLMService()
        self.nli = NLIService()
        self.nli.warmup()
        self._checkpoint_context: Any | None = None
        self.checkpointer: Any = InMemorySaver()
        if settings.use_postgres_checkpointer:
            try:
                from langgraph.checkpoint.postgres import PostgresSaver

                self._checkpoint_context = PostgresSaver.from_conn_string(
                    settings.database_url
                )
                self.checkpointer = self._checkpoint_context.__enter__()
                self.checkpointer.setup()
            except Exception:
                self._checkpoint_context = None
                self.checkpointer = InMemorySaver()
        self.graph = self._build().compile(checkpointer=self.checkpointer)

    def close(self) -> None:
        if self._checkpoint_context:
            self._checkpoint_context.__exit__(None, None, None)

    def _build(self):
        builder = StateGraph(VerificationState)
        for name in ('retrieve','validate_sources','retrieve_question_evidence','generate',
                     'decompose','retrieve_claim_evidence','verify','refine','research','repair','human_review'):
            builder.add_node(name,timed_node(name,getattr(self,'_'+name)))
        builder.add_edge(START, "retrieve")
        builder.add_edge("retrieve", "validate_sources")
        builder.add_edge("validate_sources", "retrieve_question_evidence")
        builder.add_edge("retrieve_question_evidence", "generate")
        builder.add_edge("generate", "decompose")
        builder.add_edge("decompose", "retrieve_claim_evidence")
        builder.add_edge("retrieve_claim_evidence", "verify")
        builder.add_conditional_edges(
            "verify",
            self._route_after_verification,
            {
                "refine": "refine",
                "research": "research",
                "repair": "repair",
                "human_review": "human_review",
                "complete": END,
            },
        )
        builder.add_edge("refine", "decompose")
        builder.add_edge("research", "decompose")
        builder.add_edge("repair", "decompose")
        builder.add_edge("human_review", END)
        return builder

    def _retrieve(self, state: VerificationState) -> dict[str, Any]:
        evidence = retrieve(
            state["question"],
            state["document_text"],
            state["document_name"],
            settings.top_k,
        )
        return {"evidence": [item.model_dump() for item in evidence]}

    def _generate(self, state: VerificationState) -> dict[str, Any]:
        if state.get('refusal_reason'):
            return {'answer': state['refusal_reason'], 'initial_answer': state['refusal_reason'],
                'generation_blocked': True, 'iteration': 0, 'revision_history': [], 'stop_reason': ''}
        if original:=state.get('structured_original_answer'):
            return {'answer':original['answer'],'initial_answer':original['answer'],'answer_structure':None,
                    'generation_blocked':False,'iteration':0,'revision_history':[],'stop_reason':'',
                    'answer_mode':'structured_original','answer_source_ids':[original['evidence']['id']]}
        uploaded = state["evidence"]
        if settings.web_validation_enabled:
            # Passing a neutral document as factual context lets the generator
            # confidently repeat its false claims. Every atomic source check
            # must support a paragraph before it enters the generation prompt.
            uploaded = [item for item in uploaded if
                (checks := [c for c in state.get("source_verdicts", [])
                            if c.get("evidence_id") == item["id"]])
                and {c["claim"] for c in checks} == set(split_atomic_claims(item["text"], limit=10000) or [item["text"]])
                and all(c["label"] == "supported" and c["confidence"] >= .8
                        and not c.get("evidence_conflict") for c in checks)]
        evidence = [Evidence.model_validate(item) for item in
                    [*state.get("question_evidence", []), *uploaded, *state.get("correction_evidence", [])]]
        evidence = [e for e in evidence if not e.source_url or source_tier(e.model_dump()) >= 1
            or provisional_matches(e,state.get('provisional_evidence',[]))]
        conflict = any(r.get("status") == "conflict" for r in state.get("question_retrieval", []))
        if conflict and (partial:=intent_partial_answer(state)):
            return {**partial,'initial_answer':partial['answer'],'revision_history':[],'stop_reason':'','iteration':0}
        fixed=("NLI 대조에서 근거 간 모순 신호가 발견되어 답변을 확정할 수 없습니다. 모델 오판 가능성이 있으므로 출처 원문을 사람이 확인해야 합니다."
               if conflict else (retrieval_failure_note(state.get('question_retrieval',[])) if not evidence else ''))
        answer,recovered=(fixed,{}) if fixed else recover_generation(state,lambda:self.llm.generate(state["question"],evidence))
        return {
            "answer": str(answer),
            'answer_structure':structure_of(answer),
            "generation_blocked": conflict or not evidence,
            "initial_answer": str(answer),
            "revision_history": [],
            "stop_reason": "",
            "iteration": 0,
            'answer_mode':'generated','answer_source_ids':[],'quoted_claims':[],
            **recovered,
        }

    def _retrieve_question_evidence(self, state: VerificationState) -> dict[str, Any]:
        refusal = unverifiable_request(state['question'], state.get('document_text', ''))
        if refusal:
            return {'question_evidence': [], 'question_retrieval': [], 'refusal_reason': refusal}
        if not settings.web_validation_enabled:
            return {"question_evidence": []}
        cache = dict(state.get("external_search_cache", {}))
        evidence = {}
        audits = []
        catalog_audit=None
        if not state.get('document_text') and not state.get('repair_attempts'):
            original,catalog_audit=lookup_planet_catalog(state['question'])
            if original:
                found=original['evidence']
                intents=exact_relation_plan(state['question'])
                return {'question_evidence':[found],'external_search_cache':cache,'question_intents':intents,
                        'provisional_evidence':[],'structured_original_answer':original,
                        'question_plan_audit':{'method':'official-catalog-v113','status':'validated',
                            'intents':intents,'truth_judgment':False},
                        'question_retrieval':[{'query':'공식 행성 데이터 목록','intent_key':intent_identity(intents[0]),
                            'status':'structured_original_adopted','candidates':catalog_audit['table_count'],
                            'selected':1,'selected_evidence_ids':[found['id']],'official_catalog_lookup':catalog_audit,
                            'structured_original_adoption':original['audit'],
                            'note':'공식 원문에서 범위를 확인해 일반 웹 검색을 호출하지 않았습니다.'}]}
        from app.services.official_facts import official_article
        from app.services.web_retrieval import _request_bytes
        if 'official_statute_lookup' not in cache:
            cache['official_statute_lookup'] = official_article(state['question'], _request_bytes)
        lookup = cache['official_statute_lookup']
        if lookup and lookup['status']=='exact_article_found':
            if 'official_statute_evidence' not in cache:
                cache['official_statute_evidence']=Evidence(id=str(uuid.uuid4()),text=lookup['text'],
                    source=f"국가법령정보센터 · {lookup['law']} {lookup['article']}", score=1.,
                    source_type='government',source_url=lookup['url'],publisher='국가법령정보센터').model_dump()
            item=cache['official_statute_evidence']
            evidence[item['source']+item['text']]=item
        origin_used=state.get('origin_lookup_done',False)
        web_leads=list(state.get('web_lead_candidates',[]))
        requirements = state.get('question_intents') or question_requirements(state['question'])
        plan_audit = state.get('question_plan_audit', {'method':'structural-rules-v1'})
        # Preserve established rules; unfamiliar objects use question metadata,
        # not a memorized answer table. A malformed plan falls back to review.
        exact_plan = exact_relation_plan(state['question']) if not state.get('question_intents') else []
        if exact_plan:
            requirements=exact_plan
            plan_audit={'method':'exact-relation-metadata-v103','status':'validated',
                'intents':exact_plan,'truth_judgment':False}
        elif not state.get('question_intents'):
            try:
                planned = self.llm.plan_question(state['question'])
                plan_audit = {'method':'llm-question-metadata-v1',
                    **getattr(planned, 'audit', {'status':'empty' if not planned else 'validated'}),
                    'fallback_method':'structural-rules-v1' if not planned and requirements else
                        'general-search' if not planned else None}
                if planned:
                    requirements = planned
                    plan_audit.update(status='validated', intents=planned)
            except Exception as error:
                failure=safe_error_audit(error)
                plan_audit = {'method':'llm-question-metadata-v1','status':'failed',**failure}
                # A broken planner is not evidence absence. Do not spend more
                # search/generation requests on a provider that just failed.
                return {'question_evidence':[], 'question_intents':[],
                    'question_plan_audit':plan_audit,'external_search_cache':cache,
                    'question_retrieval':[{'query':state['question'],'status':'planning_error',
                        'selected':0,'candidates':0,'processing_error':failure,
                        'note':'질문 분석 API 처리 실패 · 검색을 시작하지 않았습니다.'}]}
        resolved_intents = requirements
        requirements = requirements or [
            {"query": state["question"], "attribute": "general"}]
        for index, requirement in enumerate(requirements):
            query = retrieval_query(requirement,bool(state.get('repair_attempts')))
            classification_plan=classification_search(state['question'],requirement,
                'repair' if state.get('repair_attempts') else 'initial')
            if classification_plan:query=classification_plan['query']
            recovery_plan=definition_recovery_search(state['question'],requirement,state.get('question_retrieval',[])) if state.get('repair_attempts') else None
            if recovery_plan:
                query=recovery_plan['query']
                classification_plan=recovery_plan
            missing_plan=missing_relation_search(state['question'],requirement,state.get('answer_coverage',{}),'repair') if state.get('repair_attempts') else None
            if missing_plan:
                query=missing_plan['query']
                classification_plan=None
            phase='repair' if state.get('repair_attempts') else 'initial'
            conditioned_plan=conditioned_comparison_search(state['question'],requirement,phase)
            comparison_plan=conditioned_plan or pair_comparison_search(state['question'],requirement,phase)
            attribute_plan=comparison_plan or capital_discovery(state['question'],requirement,phase) or focused_search(state['question'],requirement,phase)
            if attribute_plan:
                query=attribute_plan['query']
                classification_plan=None
                missing_plan=None
            targeted_query = scope_repair_query(state['question'],state.get('answer_coverage',{})) if state.get('repair_attempts') else None
            target_request = state.get('answer_coverage',{}).get('attribute_alignment',{}).get('request',{})
            if not comparison_plan and targeted_query and matches_scope_request(requirement,target_request):
                query = targeted_query
                classification_plan=None
                attribute_plan=None
                missing_plan=None
            general = requirement["attribute"] == "general"
            if index >= 3:
                audits.append({"query": query, "status": "budget_limit", "selected": 0,
                               "note": "질문 직접 검색은 최대 3개 요구 항목까지 수행합니다."})
                continue
            requirement_id=intent_identity(requirement)
            repair_leads=[ExternalEvidence.model_validate(row['item']) for row in web_leads
                if row['intent_key']==requirement_id] if phase=='repair' else []
            # Provider reuse is keyed separately by its actual query/options.
            # Keep the full selection scope and the repair transport in this key.
            alternate_publishers=bool(repair_leads and not state.get('web_leads_truncated')
                                      and stable_public_question(state['question']))
            skip_urls=previous_tavily_extract_failures(
                [*state.get('question_retrieval',[]),*state.get('supplemental_research',[])],requirement_id
            ) if conditioned_plan and phase=='repair' else ()
            provider_limit=max(1,min(3,settings.question_search_top_k_per_source))
            key='question:selection-v143:'+text_hash(json.dumps(
                [state['question'],query,requirement,phase,provider_limit,skip_urls,
                 sorted({item.url for item in repair_leads}) if alternate_publishers else [],
                 bool(state.get('document_text'))],ensure_ascii=False,sort_keys=True))
            audit_key = key + ":audit"
            if key not in cache:
                selected = []
                rejected = []
                # Spend the existing repair query on another publisher when a
                # selected general-web lead is already known. The lead is not
                # evidence and this does not add another request to the budget.
                search = (search_other_publishers(query, repair_leads,**({'skip_urls':skip_urls} if skip_urls else {}))
                    if alternate_publishers
                    else repeated_provider_input(cache,query,provider_limit,search_external_sources,skip_urls=skip_urls))
                if (not state.get('document_text') and not state.get('repair_attempts')
                        and requirement.get('method')=='exact-relation-metadata-v103'
                        and stable_public_question(state['question']) and not availability(search,[])['blocking']
                        and (original:=choose_structured_original(state['question'],search.items))):
                    adopted=original['evidence']
                    report={'query':query,'intent_key':intent_identity(requirement),'status':'structured_original_adopted',
                            'selected':1,'candidates':len(search.items),'selected_evidence_ids':[adopted['id']],
                            'search_diagnostics':getattr(search,'diagnostics',{}),
                            'search_stage_counts':search_stage_counts(search,None,[],[adopted]),
                            'structured_original_adoption':original['audit'],
                            'note':'기관 표·환산식 원문 채택 · 문장형 NLI 미실행'}
                    return {'question_evidence':[adopted],'external_search_cache':cache,'question_retrieval':[report],
                            'question_intents':resolved_intents,'provisional_evidence':[],
                            'question_plan_audit':plan_audit,'structured_original_answer':original}
                official_recall=None; official_review=[]; official_items=[]
                first_party=publisher_clause_receipts(state['question'],query,search.items) if not state.get('document_text') else []
                if (not state.get('document_text') and not state.get('repair_attempts')
                        and not cache.get('official_primary_recall_attempted')
                        and (attempt:=recover_after_initial_search(state['question'],requirement,query,search,first_party)) is not None):
                    cache['official_primary_recall_attempted']=True
                    official_items,official_review,official_recall=attempt
                if first_party:
                    # A verified named-edition clause stays intact. Don't let generic
                    # sentence selection drop the heading, applicability or exception list.
                    distinct={r['text']:r for r in [*first_party,*official_review] if r.get('verified_publisher_clause')}
                    official_review=[*distinct.values(),*(r for r in official_review if not r.get('verified_publisher_clause'))]
                exact_review=[r for r in official_review if r.get('verified_publisher_clause')]
                semantic = requirement.get('attribute') == 'planned_fact'
                relevance_audit = None
                if exact_review and not official_items:
                    origin_audit=None
                    chosen=[];eligible=[]
                    relevance_audit={'status':'exact_publisher_clause_review','selected':len(exact_review),
                        'truth_judgment':False,'note':'발행기관의 원문 조항 전체를 유지했습니다. 자동 판정 근거로 승격하지 않습니다.'}
                elif semantic:
                    chosen,relevance_audit = select_passages(state['question'],requirement,[*search.items,*official_items],self.llm.select_question_sentences,require_literal_subject=False)
                    origin_audit=None
                    low_urls={x.url for x in chosen if source_tier(x.model_dump())==0}
                    leads=citation_leads([x for x in search.items if x.url in low_urls]) if low_urls else []
                    if leads and not origin_used and stable_public_question(state['question']) and not availability(search,[])['blocking']:
                        origin_used=True
                        origins=extract_cited_origins(query,leads)
                        origin_chosen,origin_selection=select_passages(state['question'],requirement,origins.items,
                            self.llm.select_question_sentences,require_literal_subject=False)
                        chosen=[*chosen,*origin_chosen]
                        origin_audit={'leads':leads,'diagnostics':origins.diagnostics,'selection':origin_selection,
                            'error':origins.error,'note':'인용 링크는 탐색 힌트이며 실제 추출 원문만 판정 후보로 사용'}
                        if origins.error:
                            search.diagnostics={**getattr(search,'diagnostics',{}),'source_errors':[
                                *getattr(search,'diagnostics',{}).get('source_errors',[]),'tavily:'+origins.error]}
                    eligible = chosen
                    lead_key=intent_identity(requirement)
                    known={(r['intent_key'],r['item']['url'],r['item']['text']) for r in web_leads}
                    for candidate in chosen:
                        marker=(lead_key,candidate.url,candidate.text)
                        if source_tier(candidate.model_dump())==0 and marker not in known:
                            web_leads.append({'intent_key':lead_key,'item':candidate.model_dump()});known.add(marker)
                else:
                    origin_audit=None
                    eligible = [*search.items,*official_items]
                strict_clause=not state.get('document_text') and constrained_standard(state['question'])
                for item in eligible:
                    passage = item if semantic else (select_external_passage(query, item) if general
                               else select_question_passage(requirement, item))
                    if passage is not None:
                        if strict_clause and (passage.content_kind!='body' or not (quote:=official_window(
                                scoped_search_query(state['question'],query),passage.url,passage.title,passage.text,question=state['question']))):
                            rejected.append({'title':item.title,'url':item.url,'reason':'표준 조항의 등급·적용 대상 불일치 또는 확인 불가'})
                            continue
                        if strict_clause:passage=passage.model_copy(update={'text':quote})
                        if source_tier(passage.model_dump()) == 0:
                            rejected.append({'title': item.title, 'url': item.url,
                                'reason': source_rejection_reason(passage.model_dump())})
                            continue
                        selected.append(Evidence(id=str(uuid.uuid4()), text=passage.text,
                              source=f"질문 직접 근거: {passage.title} ({passage.url})", score=passage.score,
                            source_type=effective_source_type(passage.model_dump()), source_url=passage.url,
                              publisher=passage.publisher, published_at=passage.published_at).model_dump())
                    else:
                        rejected.append({"title": item.title, "url": item.url,
                            "reason": "질문 대상·관련성·원문·언어의 비교 조건 불충족" if general
                                else question_passage_rejection_reason(requirement, item)})
                provisional=[];web_audit=None
                # A verbatim issuer clause outranks generic web for a draft,
                # but foreign rule/standard windows retain the human-review gate.
                official_windows=[r for r in official_review if r.get('verified_publisher_clause')]
                if (not selected and not state.get('document_text') and len(official_windows)==1
                        and (not availability(search,[])['blocking']
                            or ((official_recall or {}).get('publisher_direct') or {}).get('status')=='matched')):
                    r=official_windows[0]
                    provisional=[Evidence(id=str(uuid.uuid4()),text=r['text'],source=f"발행기관 원문 · 사람 검수 필요: {r['title']}",
                        score=.5,source_type='web',source_url=r['url']).model_dump()]
                    selected.extend(provisional)
                if (semantic and not strict_clause and not selected and not availability(search,[])['blocking'] and
                    ((origin_audit or {}).get('selection') or {}).get('status')!='failed' and
                    not state.get('web_leads_truncated') and len(web_leads)<=72):
                    provisional,web_audit=assess_web_candidates(state['question'],chosen,self.nli.compare_sources,
                        allow_single=balanced_policy())
                    selected.extend(provisional)
                # Rank before truncating; preserve multiple windows, but avoid
                # counting duplicated text as independent corroboration.
                selected = diverse_evidence(selected, settings.top_k)
                provenance = audit_evidence(state["question"], selected)
                comparisons = [{**c,'label':c['forward']['label'],'confidence':c['forward']['confidence']}
                    for c in (web_audit or {}).get('comparisons',[]) if 'forward' in c] if provisional else []
                for left_index, left in enumerate(selected):
                    if provisional:break  # Reuse bounded crosscheck; do not repeat NLI pairs.
                    for right in selected[left_index + 1:]:
                        if source_comparison_budget_used(comparisons) >= 6:
                            break
                        if overlapping_same_source(left,right):
                            duplicate=compare_scoped_sources(state['question'],left,right,self.nli.compare_sources)
                            append_bounded_source_comparison(comparisons,{**source_pair_snapshot(left,right),**duplicate})
                            continue
                        if distinct_date_events(state['question'],left['text'],right['text']):
                            separated=compare_scoped_sources(state['question'],left,right,self.nli.compare_sources)
                            append_bounded_source_comparison(comparisons,{**source_pair_snapshot(left,right),**separated})
                            continue
                        relation = audit_relations(left["text"], right["text"])
                        if relation["requires_review"]:
                            comparisons.append({**source_pair_snapshot(left, right),
                                "label":"neutral","confidence":0.,"conflict":False,
                                "directional_disagreement":True,"guard_reason":"사건·수치 관계 대조 불확실: 사람 검토",
                                "relation_audit":relation})
                            continue
                        guard_reason = comparison_guard(left["text"], right["text"])
                        if guard_reason is not None:
                            if "분류 핵심어 불일치" in guard_reason:
                                comparisons.append({**source_pair_snapshot(left, right),
                                    "label": "neutral", "confidence": 0., "conflict": False,
                                    "directional_disagreement": True, "guard_reason": guard_reason})
                            continue
                        consistency = compare_scoped_sources(state['question'],left,right,self.nli.compare_sources)
                        prediction = consistency.get('forward')
                        row={**source_pair_snapshot(left,right),**consistency}
                        if prediction:row.update(label=prediction['label'],confidence=prediction['confidence'])
                        comparisons.append(row)
                conflict = any(c["conflict"] for c in comparisons) or (web_audit or {}).get('status')=='conflict'
                processing_failed=((web_audit or {}).get('status')=='failed' or
                    ((origin_audit or {}).get('selection') or {}).get('status')=='failed' or
                    (relevance_audit or {}).get('status')=='failed')
                provider_availability=availability(search,selected)
                infrastructure_blocked=provider_availability['blocking']
                cache[key] = [] if conflict or processing_failed else selected
                review_rows=foreign_official_candidates(state['question'],requirement,search.items)
                review_rows.extend(r for r in causal_review_receipts(state['question'],search.items)
                                   if r['url'] not in {row['url'] for row in review_rows})
                verified_urls={r['url'].rstrip('/') for r in official_review if r.get('verified_publisher_clause')}
                review_rows=[r for r in review_rows if r['url'].rstrip('/') not in verified_urls]
                review_rows.extend(row for row in official_review if row['url'] not in {r['url'] for r in review_rows})
                if official_recall:
                    official_urls={row.url for row in official_items}
                    official_recall['adopted_windows']=sum(e.get('source_url') in official_urls for e in cache[key])
                cache[audit_key] = [{"query": query,
                    'intent_key':requirement_id,
                    'query_role':'repair-discovery' if phase=='repair' else 'initial-copied-intent',
                    "status": "conflict" if conflict else "selection_error" if processing_failed else "ready" if selected else
                        "selection_error" if relevance_audit and relevance_audit.get('status')=='failed' else
                        'clause_scope_mismatch' if strict_clause and (rejected or (official_recall or {}).get('clause_scope',{}).get('rejected_windows')) and not infrastructure_blocked else
                        "source_policy_blocked" if semantic and chosen and rejected else
                        "search_error" if infrastructure_blocked else "insufficient",
                    "selected": len(selected), "candidates": len(search.items),
                    'classification_search':classification_plan,
                    'attribute_search':attribute_plan,
                    'missing_relation_search':missing_plan,
                      "search_diagnostics": getattr(search, "diagnostics", {}),
                      'foreign_official_candidates':review_rows,
                      **({'official_primary_recall':official_recall} if official_recall else {}),
                      'search_stage_counts':search_stage_counts(search,relevance_audit,review_rows,cache[key]),
                      'infrastructure_blocked':infrastructure_blocked,
                      'availability':provider_availability,
                      'selected_evidence_ids':[e['id'] for e in selected],
                      "semantic_relevance": relevance_audit,
                      "provenance": provenance,
                      'origin_lookup':origin_audit,'web_corroboration':web_audit,
                      "rejected": rejected[:12], "comparisons": comparisons,
                      "comparison_uncertain": any(c["directional_disagreement"] or c.get('scope_uncertain') for c in comparisons),
                    "conflicting_evidence": selected if conflict else [],
                        "note": "일반 질문 검색: 질문 응답 충족은 사람이 검토해야 합니다." if general and selected and not conflict else
                            "복수 근거의 NLI 모순 신호: 자동 선택 보류" if conflict else
                        "원문 직접 근거 확보" if selected else
                        "검색 API 처리 실패: 근거 부재와 구분" if infrastructure_blocked else
                        "관련 문장 선택 실패 · 내부 오류이며 근거 부족과 다름" if relevance_audit and relevance_audit.get('status')=='failed' else
                        "관련 문장은 있으나 출처 유형 미검증으로 제외" if semantic and chosen and rejected else
                        "직접 답변에 충분한 원문을 확보하지 못했습니다."}]
            else:
                audits.extend({**row,'reused_question_selection':True} for row in cache.get(audit_key,[]))
                for item in cache[key]:evidence[item['source']+item['text']]=item
                continue
            audits.extend(cache.get(audit_key, []))
            for item in cache[key]:
                evidence[item["source"] + item["text"]] = item
        if lookup and audits:
            audits[0] = {**audits[0], 'official_statute_lookup': {k:v for k,v in lookup.items() if k!='text'}}
        if catalog_audit and audits:
            audits[0] = {**audits[0], 'official_catalog_lookup':catalog_audit}
        return {"question_evidence": list(evidence.values()), "external_search_cache": cache,
                "question_retrieval": audits, 'question_intents':resolved_intents,
                'provisional_evidence':[e for e in evidence.values() if e.get('source_type')=='web'],
                'origin_lookup_done':origin_used,
                'web_lead_candidates':web_leads[:72],
                'web_leads_truncated':state.get('web_leads_truncated',False) or len(web_leads)>72,
                'question_plan_audit':plan_audit}

    def _validate_sources(self, state: VerificationState) -> dict[str, Any]:
        if not settings.web_validation_enabled:
            return {"source_verdicts": []}

        evidence_items = [
            Evidence.model_validate(item) for item in state.get("evidence", [])
        ]
        source_verdicts: list[dict[str, Any]] = []
        cache = dict(state.get("external_search_cache", {}))
        queries = dict(state.get("claim_search_queries", {}))
        rejected_evidence_ids: set[str] = set()
        correction_evidence: dict[str, Evidence] = {}
        remaining_claims = settings.source_validation_max_claims

        for evidence in evidence_items:
            if remaining_claims <= 0:
                break
            claims = split_atomic_claims(
                evidence.text,
                limit=remaining_claims,
            ) or [evidence.text]
            for claim in claims[:remaining_claims]:
                search = search_external_sources(
                    claim,
                    top_k_per_source=1,
                )
                queries[claim] = claim
                qualified_items = []
                for item in search.items:
                    selected = select_external_passage(claim, item, max(0.18, settings.evidence_min_score))
                    if selected is not None:
                        qualified_items.append(selected)
                qualified_items = [item for item in qualified_items if comparison_guard(claim, item.text) is None]
                cache[claim] = [Evidence(id=str(uuid.uuid4()), text=item.text,
                      source=f"외부 근거: {item.title} ({item.url})", score=item.score,
                      source_type=item.source_type, source_url=item.url,
                      publisher=item.publisher, published_at=item.published_at).model_dump()
                    for item in qualified_items[:settings.top_k]]
                if not qualified_items:
                    language_review = any(item.requires_language_review for item in search.items)
                    status = "completed" if language_review else "error" if search.error else "no_results"
                    source_verdicts.append(
                        {
                            "id": str(uuid.uuid4()),
                            "evidence_id": evidence.id,
                            "claim": claim,
                            "label": "neutral",
                            "confidence": 0.0,
                            "external_evidence": None,
                            "external_evidence_items": [item.model_dump() for item in search.items],
                            "probabilities": {
                                "supported": 0.0,
                                "refuted": 0.0,
                                "neutral": 1.0,
                            },
                            "explanation": (
                                "외국어 원문을 확보했지만 교차 언어 NLI 오판 위험으로 자동 판정을 보류했습니다. 출처 원문을 사람이 확인해 주세요."
                                if language_review else "외부 공개 자료 검색 중 오류가 발생했습니다."
                                if search.error
                                else "이 문서 주장을 직접 비교할 만큼 관련된 외부 근거 문장을 찾지 못했습니다."
                            ),
                            "search_status": status,
                        }
                    )
                    continue

                source_reliability = {
                    "government": 1.0,
                    "academic": 0.95,
                    "encyclopedia": 0.85,
                    "news": 0.75,
                }
                candidates = [
                    (
                        safe_prediction(self.nli.predict,item.text,claim),
                        item,
                        source_reliability.get(item.source_type, 0.7),
                    )
                    for item in qualified_items
                ]
                result, external, _ = max(
                    candidates,
                    key=lambda item: (
                        max(
                            item[0]["probabilities"]["supported"],
                            item[0]["probabilities"]["refuted"],
                        )
                        * (0.15 + item[1].score * 0.85)
                        * item[2]
                    ),
                )
                label = result["label"]
                confidence = round(float(result["confidence"]), 4)
                decisive_labels = {prediction["label"] for prediction, _, _ in candidates
                                   if not prediction.get('requires_review')
                                   and prediction["confidence"] >= 0.75 and prediction["label"] != "neutral"}
                model_error=any(prediction.get('processing_failed') for prediction,_,_ in candidates)
                if model_error or decisive_labels == {"supported", "refuted"}:
                    label, confidence = "neutral", 0.0
                    result = {**result, "probabilities": {"supported": 0.0, "refuted": 0.0, "neutral": 1.0}}
                if (
                    label == "refuted"
                    and confidence >= settings.source_rejection_confidence
                ):
                    rejected_evidence_ids.add(evidence.id)
                    # The uploaded paragraph stays rejected. Retain the actual
                    # external passage separately, with its URL, for correction.
                    correction_evidence.setdefault(external.url + "\n" + external.text, Evidence(
                        id=str(uuid.uuid4()), text=external.text,
                        source=f"외부 근거: {external.title} ({external.url})",
                        score=external.score,
                        source_type=external.source_type, source_url=external.url,
                        publisher=external.publisher, published_at=external.published_at,
                    ))
                source_verdicts.append(
                    {
                        "id": str(uuid.uuid4()),
                        "evidence_id": evidence.id,
                        "claim": claim,
                        "label": label,
                        "nli_processing_failed":model_error,
                        "evidence_conflict": decisive_labels == {"supported", "refuted"},
                        "confidence": confidence,
                        "external_evidence": external.model_dump(),
                        "comparison_items": [{"external_evidence": item.model_dump(),
                            "input_snapshot": input_snapshot(item.text, claim),
                            "raw_prediction": prediction}
                            for prediction, item, _ in candidates],
                        "external_evidence_items": [
                            item.model_dump() for item in search.items
                        ],
                        "probabilities": result["probabilities"],
                        "explanation": "외부 근거는 찾았지만 NLI 실행에 실패해 문서 판정을 보류했습니다." if model_error else {
                            "supported": "외부 공개 자료가 업로드 문서의 주장을 지지합니다.",
                            "refuted": "외부 공개 자료가 업로드 문서의 주장과 충돌합니다.",
                            "neutral": "외부 공개 자료만으로 업로드 문서의 주장을 확정하기 어렵습니다.",
                        }[label],
                        "search_status": "completed",
                    }
                )
            remaining_claims -= min(len(claims), remaining_claims)

        validated_evidence = [
            item.model_dump()
            for item in evidence_items
            if item.id not in rejected_evidence_ids
        ]
        return {
            "source_verdicts": source_verdicts,
            "evidence": validated_evidence,
            "correction_evidence": [item.model_dump() for item in correction_evidence.values()],
            "external_search_cache": cache,
            "claim_search_queries": queries,
        }

    def _decompose(self, state: VerificationState) -> dict[str, Any]:
        if state.get('structured_original_answer'):
            return {'claims':[state['answer']],'claims_truncated':False}
        partial=(state.get('answer_recovery') or {}).get('method')==INTENT_PARTIAL_METHOD
        if state.get("generation_blocked") or not partial and any(r.get("status") == "conflict" for r in state.get("question_retrieval", [])):
            return {"claims": [], "claims_truncated": False}
        if state.get('answer')==INVALID_STRUCTURED_NOTICE and isinstance(state.get('answer_structure'),dict) and state['answer_structure'].get('status')=='invalid':
            return {'claims':[],'claims_truncated':False}
        scope_update={'draft_scope_filter':None}
        if state.get('answer_mode','generated')=='generated':
            answer,trace=scope_generated_answer(state.get('question',''),state.get('question_intents',[]),
                state['answer'],state.get('answer_structure'))
            if trace:
                scope_update={'answer':str(answer),'answer_structure':structure_of(answer),'draft_scope_filter':trace}
                state={**state,**scope_update}
        repair=state.get('issuer_scope_repair')
        if repair is None:
            draft=state['answer']
            corrected,candidate=repair_issuer_scope(state,draft)
            if candidate:
                applied=candidate['status']=='repaired' and draft!=corrected
                repair={**candidate,'before_sha256':text_hash(draft),'after_sha256':text_hash(corrected),
                        'before':draft,'after':corrected,'local_claim_only':applied}
                if applied:
                    # Do not present a local edit as an LLM provider response.
                    # The rollback/validation record keeps the original structure and answer.
                    old=validated_structure(state.get('question',''),draft,state.get('answer_structure'))
                    if old is not None:
                        repair['before_structure']=old
                    scope_update.update(answer=corrected,answer_structure=None)
                scope_update['issuer_scope_repair']=repair
                state={**state,**scope_update}
        if not answer_span_inventory(state['answer'])['required']:
            return {'claims':[],'claims_truncated':False,'claim_coverage':audit_claim_coverage(state['answer'],[]),**scope_update}
        structured=validated_structure(state.get('question',''),state.get('answer',''),state.get('answer_structure'))
        if structured and not structured['facts']:
            return {'claims':[],'claims_truncated':False,**scope_update}
        local_fact=(repair and repair.get('method')=='issuer-draft-scope-repair-v149'
                    and repair.get('status')=='repaired' and repair.get('local_claim_only') is True
                    and repair.get('after')==state['answer'] and repair.get('after_sha256')==text_hash(state['answer']))
        claims = ([state['answer']] if local_fact else structured['facts'] if structured
                  else state['quoted_claims'] if state.get('answer_mode')=='source_quote'
                  else self.llm.decompose(state["answer"]))
        # Shared guard also protects quote mode and custom/legacy extractors.
        claims = complete_answer_claims(state['answer'], claims)
        selected = claims[:20]
        return {"claims": selected, "claims_truncated": len(claims) > 20,
                'claim_coverage': audit_claim_coverage(state['answer'], selected), **scope_update}

    def _retrieve_claim_evidence(
        self, state: VerificationState
    ) -> dict[str, Any]:
        if original:=state.get('structured_original_answer'):
            return {'claim_evidence':{state['answer']:[original['evidence']]},
                    'claim_retrieval':[],'semantic_claim_evidence':{},'publisher_nli_admissions':{}}
        if issuer:=admit_issuer_claims(state):
            admissions, receipts, source=issuer
            return {'claim_evidence':{claim:[source] for claim in admissions},
                    'semantic_claim_evidence':{claim:[source['id']] for claim in admissions},
                    'publisher_nli_admissions':admissions,
                    'claim_retrieval':[{
                        'claim':claim,'query':'저장된 발행기관 원문 재사용','selected':int(claim in admissions),
                        'searched':False,'cached':False,'issuer_clause_nli':audit,
                        'note':'외국어 원문의 범위가 확인된 경우에만 새 검색 없이 NLI에 전달합니다. 자동 확정과는 별개입니다.'
                    } for claim,audit in receipts.items()]}
        if state.get('answer_recovery'):
            if state['answer_recovery'].get('method')=='issuer-clause-review-v145':
                return {'claim_evidence':{},'claim_retrieval':[],'semantic_claim_evidence':{},'publisher_nli_admissions':{}}
            quoted=[e for e in state.get('question_evidence',[]) if e['id'] in state.get('answer_source_ids',[])]
            return {'claim_evidence':{c:[e for e in quoted if c in e['text']] for c in state['claims']},
                    'claim_retrieval':[],'publisher_nli_admissions':{},'semantic_claim_evidence':{c:[e['id'] for e in quoted if c in e['text']]
                        for c in state['claims']}}
        claim_evidence: dict[str, list[dict[str, Any]]] = {}
        anchors=self._body_anchors(state)
        evidence_items = evidence_first(anchors,[*state.get("evidence", []), *state.get("correction_evidence", []), *state.get("question_evidence", [])]) if anchors else [*state.get("evidence", []), *state.get("correction_evidence", []), *state.get("question_evidence", [])]
        correction_ids = {item["id"] for item in [*state.get("correction_evidence", []), *state.get("question_evidence", [])]}
        correction_ids.update(e['id'] for e in anchors)
        cache = dict(state.get("external_search_cache", {}))
        queries = dict(state.get("claim_search_queries", {}))
        semantic_ids = {}
        semantic_audits = {}
        numeric_notes={}
        mixed_candidate_counts={}
        for claim in state["claims"]:
            if is_limitation_notice(claim):
                continue  # Defense for custom/legacy extractors; no search for a notice.
            # Preserve original evidence IDs and URLs so an uploaded document's
            # verdict cannot accidentally overwrite a corrected external claim.
            evidence = [Evidence.model_validate(item).model_copy(update={"score": round(
                topic_relevance_score(claim, item["text"]) if item["id"] in correction_ids
                else relevance_score(claim, item["text"]), 4)}) for item in evidence_items]
            evidence.sort(key=lambda item: item.score, reverse=True)
            semantic=any(r.get('attribute')=='planned_fact' for r in state.get('question_intents',[]))
            # Keep the parent of a mixed passage; a generic sentence selector
            # cannot discard an adjacent condition or competing assertion.
            mixed={e.id:e for e in evidence if e.source_url and e.score>=settings.evidence_min_score
                   and source_tier(e.model_dump())>=1 and not evidence_quality_reason(e.text,e.source_url)
                   and scope_mixed_passage(claim,e.text)}
            evidence = [e for e in evidence if not e.source_url or (
                evidence_quality_reason(e.text, e.source_url) is None
                and (e.id in mixed or semantic or direct_claim_reason(claim, e.text) is None)
                and (source_tier(e.model_dump()) >= 1 or provisional_matches(e,state.get('provisional_evidence',[]))))]
            question=state.get('question','')
            numeric=numeric_diameter_claim(question,claim)
            if not state.get('document_text') and (numeric or diameter_scope_held(question,claim)):
                selected=[e for e in evidence if numeric and scoped_diameter_input(numeric,e.text)]
                # One original window can be reused; no per-basis provider
                # searches or newly combined passages.
                selected=diverse_evidence([e.model_dump() for e in selected],settings.top_k)
                claim_evidence[claim]=selected
                semantic_ids[claim]=[e['id'] for e in selected]
                numeric_notes[claim]='기존 원문에서 같은 대상·기준·단위를 대조했습니다. 주장별 추가 검색 없음.'
                continue
            if settings.web_validation_enabled:
                # Exact-claim cache bounds repeat costs; no inferred evidence or translation.
                if claim not in cache and sum(not k.startswith("question:") for k in cache) < 8:
                    selected = []
                    queries[claim] = neutral_search_query(claim)
                    search=search_external_sources(queries[claim], top_k_per_source=1)
                    cache['question:claim-audit:'+claim]=getattr(search,'diagnostics',{})
                    for item in search.items:
                        passage = select_external_passage(claim, item, max(.18, settings.evidence_min_score))
                        if passage is not None:
                            if source_tier(passage.model_dump()) < 1:
                                continue
                            selected.append(Evidence(id=str(uuid.uuid4()), text=passage.text,
                                source=f"외부 근거: {passage.title} ({passage.url})", score=passage.score,
                                source_type=effective_source_type(passage.model_dump()), source_url=passage.url,
                                publisher=passage.publisher, published_at=passage.published_at).model_dump())
                    cache[claim] = diverse_evidence(selected, settings.top_k)
                evidence.extend(Evidence.model_validate(item) for item in cache.get(claim, []))
            # Supplemental results must not bypass relevance selection.
            if semantic:
                pool={(e.source_url,e.text):e for e in evidence if e.source_url}
                external=[ExternalEvidence(title=e.source,url=e.source_url,text=e.text,
                    score=e.score,source_type=e.source_type or 'encyclopedia',publisher=e.publisher)
                    for e in pool.values() if source_tier(e.model_dump())>=1 or provisional_matches(e,state.get('provisional_evidence',[]))]
                requirement={'subject':'','query':claim,'attribute':'planned_fact','plan_kind':'relation',
                    'question_context':state.get('question','')}
                chosen,audit=select_passages(claim,requirement,external,self.llm.select_question_sentences,require_literal_subject=False)
                semantic_audits[claim]=audit
                accepted=[]
                for passage in chosen:
                    parent=next((e for (url,text),e in pool.items() if url==passage.url and passage.text in text),None)
                    if parent and not any(e.source_url==passage.url and passage.text in e.text for e in mixed.values()):
                        accepted.append(selected_fragment(parent,passage.text))
                semantic_ids[claim]=[e.id for e in accepted]
                evidence=[e for e in evidence if not e.source_url or e.id in mixed]+accepted
            claim_evidence[claim] = diverse_evidence([item.model_dump() for item in evidence],settings.top_k)
            if mixed:
                # Don't replace an already selected direct source with a
                # protected contender. Bound extra local comparisons and
                # report overflow explicitly so ranking can't decide truth.
                selected_ids={e['id'] for e in claim_evidence[claim]}
                remaining=[e.model_dump() for evidence_id,e in mixed.items() if evidence_id not in selected_ids]
                claim_evidence[claim].extend(remaining[:3])
                mixed_candidate_counts[claim]={'known':len(mixed),'uncompared_budget':max(0,len(remaining)-3)}
        return {"claim_evidence": claim_evidence, "external_search_cache": cache, "claim_search_queries":queries,
            'publisher_nli_admissions':{},
            'semantic_claim_evidence':semantic_ids,
            "claim_retrieval":[{"claim":claim,"query":queries.get(claim,"검색어 미저장 또는 미검색"),
                "cached":claim in state.get("external_search_cache",{}),
                'semantic_relevance':semantic_audits.get(claim),
                'search_diagnostics':cache.get('question:claim-audit:'+claim,{}),
                **({'mixed_passage_candidates':mixed_candidate_counts[claim]} if claim in mixed_candidate_counts else {}),
                **({'scoped_reused_count':len(claim_evidence.get(claim,[]))} if claim in numeric_notes else {}),
                "selected":len(cache.get(claim,[])),"searched":claim in cache,
                "note":numeric_notes.get(claim,"날짜·수치가 포함된 주장에 동조하지 않도록 가능한 경우 속성 중심 검색. 검색 요약은 근거가 아님.")}
                for claim in state["claims"]]}

    def _verify(self, state: VerificationState) -> dict[str, Any]:
        if original:=state.get('structured_original_answer'):
            # An objectively bound table/equation is usable answer evidence,
            # but must not inflate neural verdicts or automated completion.
            answer=state['answer']; evidence=original['evidence']
            notice='기관 원문의 대상·기준·단위와 수치를 연결했습니다. NLI 판정과 원래 질문의 최종 확정은 하지 않았습니다.'
            verdict={'id':str(uuid.uuid4()),'claim':answer,'label':'neutral','confidence':0.,
                'probabilities':{'supported':0.,'refuted':0.,'neutral':1.},
                'evidence':evidence,'retrieval_score':evidence['score'],'verification_method':'insufficient_evidence',
                'explanation':notice}
            coverage={'status':'partial','checks':[],'issues':[notice],
                      'retrieval':state.get('question_retrieval',[]),'supplemental_research':state.get('supplemental_research',[]),
                      'pipeline_version':PIPELINE_VERSION,'structured_original_adoption':original['audit'],
                      'claim_coverage':audit_claim_coverage(answer,[answer]),
                      'answer_provenance':{'mode':'structured_original','source_ids':[evidence['id']],'note':notice},
                      'web_corroboration':{'requires_human_review':False},
                      'polarity_audit':{'status':'unconfirmed','requires_review':True,'verified_direct_answer':'unconfirmed'}}
            revision=revision_identity(answer,[evidence],state.get('revision_history',[]))
            coverage['verification_progress']=progress_audit(state,coverage,[verdict],revision,'human_review')
            history=[*state.get('revision_history',[]),{'iteration':state.get('iteration',0),
                'answer':answer,'verdicts':[verdict],'answer_coverage':coverage,
                'decision':{'action':'human_review','reasons':[notice],'evidence_ids':[evidence['id']]}}]
            return {'verdicts':[verdict],'answer_coverage':coverage,'revision_history':history,'stop_reason':notice}
        verdicts: list[dict[str, Any]] = []
        body_nli_cache=dict(state.get('body_nli_cache',{})); reused_body_pairs=0
        for claim in state["claims"]:
            if is_limitation_notice(claim):
                continue  # Do not turn an absence notice into a neural verdict.
            evidence_items = [
                Evidence.model_validate(item)
                for item in state.get("claim_evidence", {}).get(claim, [])
            ]
            question=state.get('question','')
            numeric=None if state.get('document_text') else numeric_diameter_claim(question,claim)
            composite=not state.get('document_text') and diameter_scope_held(question,claim)
            scope_hold='서로 다른 지름 기준이 한 주장에 묶여 자동 판정을 보류했습니다.'
            possible_issuer=state.get('publisher_nli_admissions',{}).get(claim)
            def claim_guard(item):
                if composite:return scope_hold
                if numeric and not scoped_diameter_input(numeric,item.text):
                    return '원문에서 같은 이름·지름 기준·단위의 두 수치를 확인하지 못했습니다.'
                return comparison_guard(claim,item.text,
                    allow_cross_language=bound_issuer_pair(possible_issuer,item) is not None,
                    semantic_confirmed=item.id in state.get('semantic_claim_evidence',{}).get(claim,[]))
            # The exact paragraph must come from the receipt-backed article
            # already selected for this claim. Preserve other publishers and
            # leave the ordinary guards/NLI in charge of the verdict.
            scoped_parents={}
            receipt=state.get('external_search_cache',{}).get('official_statute_lookup')
            for idx,item in enumerate(evidence_items):
                quote=claim_paragraph(question,claim,item.model_dump(),receipt)
                if not quote or evidence_quality_reason(quote,item.source_url or ''):continue
                fragment=selected_fragment(item,quote).model_copy(update={'score':item.score})
                if claim_guard(fragment) is None:
                    scoped_parents[fragment.id]=item.id
                    evidence_items[idx]=fragment
            scoped_passages={}
            mixed_scope_holds=[]
            for idx,item in enumerate(evidence_items):
                if (not item.source_url or item.score < settings.evidence_min_score
                        or source_tier(item.model_dump()) < 1 or evidence_quality_reason(item.text,item.source_url)):
                    continue
                if not (scope:=scope_mixed_passage(claim,item.text)):
                    continue
                scope={**scope,'source_url':item.source_url,'parent_evidence_id':item.id,'parent_text':item.text}
                fragment=selected_fragment(item,scope['quote']).model_copy(update={'score':item.score})
                if scope['status']=='excerpt' and claim_guard(fragment) is None and direct_claim_reason(claim,fragment.text) is None:
                    scoped_passages[fragment.id]=scope
                    evidence_items[idx]=fragment
                else:
                    if scope['status']=='excerpt':
                        scope={**scope,'status':'held','reason':'ordinary_comparison_guard'}
                    mixed_scope_holds.append({'evidence_id':item.id,'source':item.source,'source_url':item.source_url,
                        'evidence':item.model_dump(),'parent_evidence_id':item.parent_evidence_id,
                        'evidence_role':'scope_held','nli_evaluated':False,'held':True,
                        'scope_receipt':scope,'audit':audit_relations(claim,item.text)})
            held_ids={r['evidence_id'] for r in mixed_scope_holds}
            mixed_scope_overflow=any(r.get('claim')==claim and
                (r.get('mixed_passage_candidates') or {}).get('uncompared_budget',0)>0
                for r in state.get('claim_retrieval',[]))
            auxiliary_checks = []
            comparable_items = []
            for item in evidence_items:
                if item.id in held_ids:
                    continue
                if scope := auxiliary_scope(claim, item.text):
                    auxiliary_checks.append({"evidence_id":item.id,"source":item.source,
                        "source_url":item.source_url,"evidence":item.model_dump(),"parent_evidence_id":item.parent_evidence_id,
                        "evidence_role":"auxiliary","nli_evaluated":False,"held":False,"scope_reason":scope,
                        "audit":audit_relations(claim, item.text)})
                else:
                    comparable_items.append(item)
            relevant_items = [
                item
                for item in comparable_items
                if item.score >= settings.evidence_min_score
                and claim_guard(item) is None
                and (not item.source_url or ((item.id in scoped_parents or item.id in state.get('semantic_claim_evidence',{}).get(claim,[]) or bound_issuer_pair(possible_issuer,item) is not None or direct_claim_reason(claim, item.text) is None)
                    and evidence_quality_reason(item.text, item.source_url) is None))
            ]
            if not relevant_items:
                verdicts.append(
                    {
                        "id": str(uuid.uuid4()),
                        "claim": claim,
                        "label": "neutral",
                        "confidence": 0.0,
                        "evidence": comparable_items[0].model_dump() if comparable_items else (
                            mixed_scope_holds[0]['evidence'] if mixed_scope_holds else None),
                        "probabilities": {
                            "supported": 0.0,
                            "refuted": 0.0,
                            "neutral": 1.0,
                        },
                        "retrieval_score": round(
                            comparable_items[0].score if comparable_items else (
                                mixed_scope_holds[0]['evidence']['score'] if mixed_scope_holds else 0.),
                            4,
                        ),
                        "verification_method": "insufficient_evidence",
                        "explanation": scope_hold if composite else
                            '관련 주장과 조건이 한 원문에 남아 있어 원문을 보존하고 자동 판정을 보류했습니다.' if mixed_scope_holds or mixed_scope_overflow else
                            "관련 근거가 부족하거나 대상·사건·언어·분류의 비교 조건을 충족하지 못해 NLI 자동 판정을 보류했습니다. "
                            + " / ".join(dict.fromkeys(reason for item in comparable_items if (reason := claim_guard(item)))),
                        "comparison_items": [{"evidence": item.model_dump(), "label": "neutral",
                            "explanation": claim_guard(item) or "검색 관련도·원문 품질 조건 불충족"} for item in comparable_items],
                        **({'relation_checks':[*mixed_scope_holds,*auxiliary_checks]} if mixed_scope_holds or auxiliary_checks else {}),
                    }
                )
                continue

            candidates: list[tuple[dict[str, Any], Evidence]] = []
            for item in relevant_items:
                prediction,reused=body_prediction(body_nli_cache,item.text,claim,self.nli.predict,require_probabilities=True)
                reused_body_pairs+=int(reused)
                candidates.append((prediction,item))
            # Apply uploaded-source checks BEFORE aggregation. Otherwise an
            # unverified document can outrank a directly supported external passage.
            checked_candidates = []
            relation_checks = []
            for prediction, item in candidates:
                raw_prediction = prediction
                issuer_check = audit_issuer_prediction(raw_prediction,bound_issuer_pair(possible_issuer,item))
                prediction,exception_check=recheck_statute_exception(self.nli,item,claim,
                    state.get('external_search_cache',{}).get('official_statute_lookup'),raw_prediction)
                relation = audit_relations(claim, item.text)
                prediction, relation_held = apply_relation_policy(prediction, relation)
                prediction, classification_held = apply_classification_policy(claim,item.text,prediction)
                relation_held = relation_held or classification_held
                relation_held = relation_held or bool(raw_prediction.get('requires_review'))
                relation_held = relation_held or bool(prediction.get('requires_review'))
                relation_held = relation_held or bool(issuer_check and issuer_check['held'])
                numeric_scope=scoped_diameter_input(numeric,item.text) if numeric else None
                if numeric_scope and raw_prediction.get('label')=='supported' and not (
                        numeric_scope['values_match'] and numeric_scope['direction_matches']):
                    relation_held=True
                checks = [check for check in state.get("source_verdicts", [])
                    if check.get("evidence_id",item.id) in {item.id,scoped_passages.get(item.id,{}).get('parent_evidence_id',item.id)}
                    and comparison_guard(claim, check["claim"]) is None
                    and relevance_score(check["claim"], claim) >= settings.evidence_min_score]
                if prediction["label"] == "supported" and checks:
                    check = max(checks, key=lambda c: relevance_score(c["claim"], claim))
                    if check["label"] != "supported":
                        prediction = {**prediction, "label": check["label"],
                            "confidence": check["confidence"], "probabilities": check["probabilities"]}
                raw_label = raw_prediction.get('label')
                item_data = item.model_dump()
                tier = source_tier(item_data) if item.source_url else 0
                ordinary_pair = not (raw_prediction.get('input_limit_exceeded') or raw_prediction.get('processing_failed'))
                usable_support = (ordinary_pair and not relation_held and not exception_check and raw_label=='supported'
                    and prediction==raw_prediction and tier>=2 and raw_prediction['confidence']>=max(.8,
                        self._answer_support_threshold({'label':'supported','verification_method':'nli','evidence':item_data})))
                competing_refutation = (ordinary_pair and tier>=1 and raw_label=='refuted'
                    and raw_prediction['confidence']>=.8)
                relation_checks.append({"evidence_id":item.id,"source":item.source,"source_url":item.source_url,
                    "parent_evidence_id":item.parent_evidence_id,
                    "input_snapshot":input_snapshot(item.text, claim),"nli_evaluated":True,
                    "evidence_role":"direct_support" if usable_support else "unresolved" if relation_held else "compared",
                    "usable_support":usable_support,"competing_refutation":competing_refutation,
                    **({'scope_receipt':scoped_passages[item.id]} if item.id in scoped_passages else {}),
                    **({'exact_official_paragraph_parent_id':scoped_parents[item.id]} if item.id in scoped_parents else {}),
                    "audit":relation,"raw_prediction":raw_prediction,"held":relation_held,
                    **({'issuer_clause_nli':issuer_check} if issuer_check else {}),
                    **({'statute_exception_recheck':exception_check} if exception_check else {}),
                    "classification_guard_held":classification_held,
                    **({'numeric_diameter_scope':numeric_scope} if numeric_scope else {}),
                    "semantic_eligibility_confirmed":item.id in state.get('semantic_claim_evidence',{}).get(claim,[])})
                checked_candidates.append((prediction, item))
            candidates = checked_candidates
            result, best_evidence, conflict = aggregate_predictions(candidates)
            conflict = conflict or any(check.get("evidence_conflict") and
                comparison_guard(claim, check["claim"]) is None and
                relevance_score(check["claim"], claim) >= settings.evidence_min_score
                for check in state.get("source_verdicts", []))
            if conflict or mixed_scope_holds or mixed_scope_overflow or any(row['competing_refutation'] for row in relation_checks):
                # A raw credible rebuttal is still material if a guard held it;
                # do not surface a one-sided support excerpt as the partial view.
                for row in relation_checks:
                    row['usable_support'] = False
            if conflict:
                result = {"label": "neutral", "confidence": 0.,
                          "probabilities": {"supported": 0., "refuted": 0., "neutral": 1.}}
            label = result["label"]
            confidence = round(float(result["confidence"]), 4)
            probabilities = result["probabilities"]
            explanation = {
                "supported": "선택된 문서·외부 근거가 LLM 주장의 핵심 내용과 일치합니다.",
                "refuted": "선택된 문서·외부 근거가 LLM 주장의 표현·수치 또는 부정을 반박합니다.",
                "neutral": "선택된 문서·외부 근거만으로 LLM 주장을 지지하거나 반박하기 어렵습니다.",
            }[label]
            input_limited = bool(relation_checks) and all(r['raw_prediction'].get('input_limit_exceeded') for r in relation_checks)
            model_error=any(r['raw_prediction'].get('processing_failed')
                or ((r.get('statute_exception_recheck') or {}).get('prediction') or {}).get('processing_failed')
                for r in relation_checks)
            if input_limited:
                explanation = '긴 원문은 문장 경계 구간별로 진단했습니다. 구간 결과를 원문 전체의 판정으로 확정하지 않고 검수를 요청합니다.'
            if conflict:
                explanation = "복수 근거의 지지·반박 판정이 충돌하여 자동 확정을 보류했습니다."
            scope_held=bool(mixed_scope_holds or mixed_scope_overflow or any(c["held"] for c in relation_checks))
            if scope_held and not conflict:
                # Even if another source supports the claim, unresolved relation
                # diagnostics must not disappear in a maximum-score aggregate.
                label, confidence = "neutral", 0.
                probabilities = {"supported":0.,"refuted":0.,"neutral":1.}
                explanation = ('관련 주장과 조건이 한 원문에 남거나 비교 한도를 넘어 자동 확정을 보류했습니다.'
                    if mixed_scope_holds or mixed_scope_overflow else
                    "긴 원문 구간 진단 또는 사건·수치·부정·분류 범위 대조에 검토가 필요하여 자동 확정을 보류했습니다.")
            if model_error:
                explanation = "근거는 찾았지만 NLI 실행에 실패했습니다. 중립 판정이 아니며 자동 확정을 보류했습니다."
            elif not conflict and any((r.get('issuer_clause_nli') or {}).get('comparison_status')=='operative_value_disagreement'
                                      for r in relation_checks):
                explanation = "같은 적용 조건의 공식 조항과 답변이 서로 다른 기준값을 명시합니다. NLI 원래 판정은 보존하고 자동 확정을 보류했습니다."

            related_source_checks = [
                (relevance_score(item["claim"], claim), item)
                for item in state.get("source_verdicts", [])
                if item.get("evidence_id", best_evidence.id) in {best_evidence.id,
                    scoped_passages.get(best_evidence.id,{}).get('parent_evidence_id',best_evidence.id)}
                and comparison_guard(claim, item["claim"]) is None
                and relevance_score(item["claim"], claim)
                >= settings.evidence_min_score
            ]
            if label == "supported" and related_source_checks:
                _, source_check = max(
                    related_source_checks,
                    key=lambda item: item[0],
                )
                if source_check["label"] != "supported":
                    label = source_check["label"]
                    confidence = source_check["confidence"]
                    probabilities = source_check["probabilities"]
                    explanation = (
                        "LLM 답변은 업로드 문서와 일치하지만, 그 문서 주장이 "
                        + (
                            "외부 공개 자료와 충돌하므로 사실로 확정하지 않았습니다."
                            if label == "refuted"
                            else "외부 공개 자료로 검증되지 않아 판단 불가로 낮췄습니다."
                        )
                    )
            verdicts.append(
                {
                    "id": str(uuid.uuid4()),
                    "claim": claim,
                    "label": label,
                    "confidence": confidence,
                    "evidence": best_evidence.model_dump(),
                    "probabilities": probabilities,
                    "retrieval_score": best_evidence.score,
                    "verification_method": "conflicting_evidence" if conflict else "insufficient_evidence" if scope_held or model_error else "nli",
                    "explanation": explanation,
                    "relation_checks": [*relation_checks, *mixed_scope_holds, *auxiliary_checks],
                    "comparison_items": [{"evidence": item.model_dump(), "label": prediction["label"],
                        "confidence": prediction["confidence"], "probabilities": prediction["probabilities"]}
                        for prediction, item in candidates],
                }
            )
        coverage = assess_answer(state.get("question", ""), state.get("answer", ""), state.get('question_intents') or None)
        if not state.get('answer_recovery'):
            coverage = assess_classification_coverage(state.get('question',''),state.get('answer',''),coverage,self.llm.select_question_sentences,all_planned=True)
        coverage = apply_attribute_alignment(state.get('question',''),state.get('answer',''),coverage,verdicts)
        structured=validated_structure(state.get('question',''),state.get('answer',''),state.get('answer_structure'))
        direct=structured['direct_answer']['effective_proposal'] if structured else None
        polarity,polarity_cache = audit_polarity(state.get('question',''),state.get('answer',''),verdicts,
            self.nli.predict,state.get('polarity_cache'),proposed_answer=direct,requirements=state.get('question_intents'),
            evidence_candidates=state.get('question_evidence',[]),
            official_statute=state.get('external_search_cache',{}).get('official_statute_lookup'))
        from app.services.verification_contract import verification_contract
        coverage['verification_contract']=verification_contract(state.get('question',''),state.get('question_intents'))
        if (settings.nli_mode=='transformers' and coverage.get('status')=='answered' and structured
                and not structured.get('limitations') and not structured['direct_answer'].get('inconsistent')
                and not state.get('provisional_evidence')):
            from app.services.symbol_value_verification import apply_symbol_value_confirmation
            polarity=apply_symbol_value_confirmation(state.get('question',''),state.get('answer',''),verdicts,
                state.get('question_evidence',[]),polarity,settings.nli_model)
        if settings.nli_mode=='transformers' and not state.get('provisional_evidence'):
            polarity=apply_statute_question_scope(state.get('question',''),polarity,verdicts,
                state.get('question_evidence',[]),state.get('external_search_cache',{}).get('official_statute_lookup'))
        # Alternate proof only for fully supported, relevant factual answers.
        # Raw direct NLI remains nested and untouched; all later completion,
        # source, scope, delivery and limitation guards still apply.
        if (settings.nli_mode=='transformers' and polarity.get('status')=='unconfirmed'
            and coverage.get('status')=='answered' and verdicts and not state.get('provisional_evidence')
            and all(v.get('verification_method')=='nli' and v['label']=='supported' and v['confidence']>=.8 for v in verdicts)
            and not (structured and structured.get('limitations'))):
            from app.services.relation_path_verification import verify_relation_paths,apply_path_confirmation
            proof,polarity_cache=verify_relation_paths(state.get('question',''),[
                *state.get('question_evidence',[]),
                *[e for items in state.get('claim_evidence',{}).values() for e in items]],self.nli.predict,polarity_cache)
            coverage['relation_path_verification']=proof
            polarity=apply_path_confirmation(polarity,proof)
        if (settings.nli_mode=='transformers' and polarity.get('status')=='unconfirmed'
                and not state.get('generation_blocked') and not state.get('provisional_evidence')
                and not any(r.get('infrastructure_blocked') or r.get('comparison_uncertain') or
                    r.get('status') in {'conflict','search_error','selection_error','planning_error'}
                    for key in ('question_retrieval','supplemental_research') for r in state.get(key,[]))):
            from app.services.taxonomic_rank_verification import verify_taxonomic_exclusion,apply_taxonomic_exclusion
            proof=verify_taxonomic_exclusion(state.get('question',''),state.get('answer',''),polarity,verdicts,
                self._body_sources(state))
            polarity=apply_taxonomic_exclusion(polarity,proof)
        coverage['polarity_audit']=polarity
        if polarity['requires_review']:
            # A supported but irrelevant subfact must not upgrade an already
            # missing question answer merely because a polarity audit ran.
            # Preserve structural absence/abstention; only an answered/partial
            # response may be downgraded to partial by an unconfirmed polarity.
            prior_status=coverage.get('status')
            coverage['status']=(prior_status if prior_status in {'missing','abstained','unassessed'}
                else 'partial' if verdicts else 'missing')
            coverage['issues'].append('예·아니요의 원래 명제에 대한 직접 근거가 미확정입니다. 확인된 사실과 미확정 부분을 나누고 단정하지 마세요.')
            for check in coverage.get('checks',[]):
                if check.get('status')=='answered':
                    check.update(status='missing',polarity_requires_review=True)
        coverage['pipeline_version']=PIPELINE_VERSION
        if scope_filter:=state.get('draft_scope_filter'):
            coverage['draft_scope_filter']=scope_filter
        repair=state.get('issuer_scope_repair') or {}
        if (repair.get('method')=='issuer-draft-scope-repair-v149'
                and repair.get('after')==state.get('answer')
                and repair.get('after_sha256')==text_hash(state.get('answer',''))):
            coverage['issuer_scope_repair']=repair
            if repair.get('status')=='review_required':
                coverage['issues'].append('공식 원문과 초안의 적용 범위를 안전하게 연결하지 못해 자동으로 조건을 추가하지 않았습니다.')
        # Actual verdict inputs, not the proposed claims or a cached audit,
        # determine how much of the final answer was really checked.
        coverage['claim_coverage'] = audit_claim_coverage(state.get('answer', ''), [v['claim'] for v in verdicts])
        limitations=[s for s in coverage['claim_coverage']['excluded_spans'] if s['reason']=='limitation_notice']
        coverage['response_limitations']=limitations
        if limitations:
            coverage['status']='partial' if verdicts else 'abstained'
            coverage['issues'].append('답변에 직접 확인하지 못한 부분이 남아 있습니다. 한계 안내는 NLI 사실 판정에서 제외했으며 전체 검증 완료를 뜻하지 않습니다.')
            for check in coverage.get('checks',[]):
                if check.get('status')=='answered':check['status']='missing'
        structured=validated_structure(state.get('question',''),state.get('answer',''),state.get('answer_structure'))
        if structured:
            coverage['structured_answer']=structured
            if structured['system_notice']:
                audit=coverage['claim_coverage']
                audit.update(required_spans=0,covered_spans=0,uncovered_spans=[],complete=True,issues=[],
                    excluded_spans=[{'start':0,'end':len(state['answer']),'text':state['answer'],
                        'reason':'structured_system_notice','nli_evaluated':False}])
            active_structured_limits=structured['limitations']
            if active_structured_limits and not state.get('provisional_evidence'):
                from app.services.limitation_recheck import recheck_membership_limitation
                resolution=recheck_membership_limitation(state.get('question',''),structured,polarity,verdicts,
                    state.get('question_evidence',[]),answer_covered=coverage['claim_coverage']['complete'],
                    coverage_status=coverage.get('status'),nli_mode=settings.nli_mode)
                if resolution:
                    coverage['structured_limitation_audit']=resolution
                    active_structured_limits=resolution['remaining']
                    from app.services.membership_correction_coverage import apply_membership_correction_coverage
                    coverage=apply_membership_correction_coverage(state.get('question',''),state.get('answer',''),coverage,verdicts)
            if active_structured_limits:
                coverage['status']='partial' if verdicts else 'abstained'
                coverage['issues'].append('구조화된 확인 한계가 남아 있습니다. 질문 구간과 사유는 사실 주장이 아니며 자동 검증 완료로 처리하지 않습니다.')
                for check in coverage.get('checks',[]):
                    if check.get('status')=='answered':check['status']='missing'
        elif state.get('answer_structure') is not None:
            raw=state['answer_structure'].get('unvalidated_response') if isinstance(state.get('answer_structure'),dict) else None
            coverage['structured_answer']={'status':'invalid','method':'facts-and-question-limitations-v47',
                'unvalidated_response':raw if isinstance(raw,str) else None}
            coverage['status']='partial' if verdicts else 'missing'
            coverage['issues'].append('구조화 답변의 형식 또는 원문 연결을 확인하지 못해 자동 확정을 보류했습니다.')
        if not state.get('generation_blocked'):
            coverage['issues'].extend(coverage['claim_coverage']['issues'])
        coverage['answer_delivery']=delivery_audit(state.get('question',''),state.get('answer',''),
            len(state.get('question_intents') or [None]))
        if coverage['answer_delivery'].get('additional_numeric_detail'):
            coverage['answer_delivery']['issues'].append('여부 질문에 요청하지 않은 수치가 포함됨: 필요한 설명인지 재검토. 수치의 거짓 판정은 아닙니다.')
        quality=wording_audit(state.get('question',''),verdicts)
        coverage['answer_quality']=quality
        quality_messages=list(dict.fromkeys(row['message'] for row in quality['findings']))
        coverage['answer_delivery']['issues'].extend(quality_messages)
        coverage['issues'].extend(quality_messages)
        coverage['execution_profile']={'llm_provider':getattr(self.llm,'provider','unknown'),
            'configured_llm_model':settings.gemini_model if getattr(self.llm,'provider','')=='gemini' else
                settings.llm_model if getattr(self.llm,'provider','')=='openai' else 'extractive-demo',
            'nli_mode':settings.nli_mode,'configured_nli_model':settings.nli_model}
        coverage['question_plan'] = state.get('question_plan_audit', {'method':'structural-rules-v1'})
        coverage['classification_relations']=relation_candidates(state.get('question',''),[
            *state.get('question_evidence',[]),
            *[e for items in state.get('claim_evidence',{}).values() for e in items]])
        coverage['web_corroboration']={'status':'review_candidates' if state.get('provisional_evidence') else 'not_promoted',
            'requires_human_review':bool(state.get('provisional_evidence')),
            'independence':'heuristic_not_verified','automatic_verified':False,
            'evidence_ids':[e['id'] for e in state.get('provisional_evidence',[])],
            'note':'일반 웹 본문 후보로 작성한 답변입니다. 단일 출처 허용은 교차 대조 성공이 아니며 출처 신뢰성·독립성·사실 진실에 대한 사람 검수가 필요합니다.'}
        coverage['retrieval_policy'] = {
            'source_policy': policy_summary(),
            'profile': 'legacy_specialized' if settings.specialized_reference_enabled else 'general',
            'specialized_reference_enabled': settings.specialized_reference_enabled,
            'configured_sources': settings.external_sources.split(','),
            'note': '실제 호출 제공자·오류는 각 검색 diagnostics에서 확인. 고정 별칭·안전 규칙은 별도 유지.',
        }
        coverage['scope_issues'] = answer_scope_issues(state.get('question', ''), state['claims'],state.get('question_intents') or None)
        coverage['issues'].extend(coverage['scope_issues'])
        coverage["retrieval"] = state.get("question_retrieval", [])
        coverage["claim_retrieval"] = state.get("claim_retrieval", [])
        coverage["supplemental_research"] = state.get("supplemental_research", [])
        issuer_comparisons=[row['issuer_clause_nli'] for v in verdicts for row in v.get('relation_checks',[])
                            if row.get('issuer_clause_nli')]
        if issuer_comparisons:
            coverage['issuer_nli']={'method':'issuer-clause-nli-v148','comparisons':len(issuer_comparisons),
                'body_relation_supported':sum(r['comparison_status']=='body_relation_supported' for r in issuer_comparisons),
                'value_holds':sum(r['comparison_status']=='operative_value_disagreement' for r in issuer_comparisons),
                'changes_completion_policy':False}
        coverage['source_dimensions']=source_dimension_audit(state.get('question',''),coverage['retrieval'],coverage['supplemental_research'])
        coverage['repair_history'] = state.get('repair_history', [])
        coverage['answer_provenance']={'mode':state.get('answer_mode','generated'),
            'source_ids':state.get('answer_source_ids',[]),
            'policy_version':'question-scoped-quote-v3' if state.get('answer_mode')=='source_quote' else 'generated',
            'note':'원문 인용의 NLI 지지는 독립적 사실 확인이 아닙니다.' if state.get('answer_mode')=='source_quote' else 'LLM 생성 답변'}
        if (coverage.get('issuer_scope_repair') or {}).get('status')=='repaired':
            coverage['answer_provenance'].update(mode='locally_scope_qualified',
                policy_version='issuer-draft-scope-repair-v149',
                note='LLM 초안의 값·문구는 그대로 두고, 원문과 일치하는 질문의 적용 조건만 한 번 덧붙인 로컬 보완입니다.')
        if recovery:=state.get('answer_recovery'):
            coverage['answer_recovery']=recovery
            coverage['status']='partial' if verdicts else 'missing'
            coverage['issues'].append('충돌이 없는 질문 항목의 채택 원문만 남겼습니다. 충돌한 항목은 별도 검수해야 합니다.'
                if recovery.get('method')==INTENT_PARTIAL_METHOD else
                '답변 초안 대신 채택된 원문의 관련 내용을 표시했습니다. 질문 전체에 대한 결론은 사람 검수가 필요합니다.')
        if state.get('refusal_reason'):
            coverage.update(status='abstained', issues=[state['refusal_reason']],
                refusal={'reason':state['refusal_reason'], 'verified_fact':False, 'processing_finished':True})
        history = [*state.get("revision_history", []), {
            "iteration": state.get("iteration", 0), "answer": state["answer"] if "answer" in state else "",
            "verdicts": verdicts, "answer_coverage": coverage,
        }]
        previous = history[-2] if len(history) > 1 else None
        revision=revision_identity(state.get('answer',''), self._body_sources(state), history[:-1])
        unchanged=revision['same_answer_and_evidence'] and revision['answer_changed'] is False
        cycled=revision['same_answer_and_evidence'] and not unchanged
        if previous is not None and not (previous.get('answer_coverage') or {}).get('verification_progress'):
            unchanged=previous['answer'].strip()==state.get('answer','').strip()
            cycled=any(step['answer'].strip()==state.get('answer','').strip() for step in history[:-1])
        # An unchanged answer can become verifiable after new direct evidence.
        # Only stop repeated unsuccessful states, not a now-supported answer.
        verified_answer = bool(verdicts) and coverage['claim_coverage']['complete'] and coverage['status'] == 'answered' and not coverage.get('scope_issues') and not coverage.get('answer_delivery',{}).get('issues') and all(
            self._answer_support_passes(v) for v in verdicts)
        if verified_answer:
            unchanged = cycled = False
        stop = ("NLI 대조에서 근거 간 모순 신호가 발견되어 자동 답변을 보류했습니다. 출처 충돌 또는 모델 오판 여부를 사람이 확인해야 합니다."
                if any(r.get("status") == "conflict" for r in state.get("question_retrieval", [])) else
                "주장이 20개를 넘어 일부만 검증했습니다. 전체 답변의 검증 완료가 아닙니다."
                if state.get("claims_truncated") else "답변이 변경되지 않아 자동 수정을 중단했습니다." if unchanged else
                "이전 답변이 반복되어 자동 수정 순환을 중단했습니다." if cycled else "")
        failure_note=retrieval_failure_note(state.get('question_retrieval',[]),
            answer_available=bool(verdicts and state.get('answer','').strip() and not state.get('generation_blocked')))
        if not state.get('generation_blocked') and not coverage['claim_coverage']['complete']:
            stop = ' / '.join(filter(None, [stop, *coverage['claim_coverage']['issues']]))
        if not verified_answer and failure_note:
            stop=failure_note
        if not stop and not verified_answer and any(r.get('infrastructure_blocked') for r in state.get('question_retrieval',[])):
            stop='외부 검색 API의 사용 한도·접근·속도 제한이 기록되었습니다. 근거 부족과 구분하여 검색 서비스 상태를 확인해야 합니다.'
        if not stop and not verified_answer and any(r.get("status") in {"insufficient", "search_error"}
                            for r in state.get("question_retrieval", [])):
            stop = "질문 범위의 직접 근거가 부족하여 자동 수정을 중단하고 현재 답변을 검토 대상으로 보존했습니다."
        if not stop and any(r.get("comparison_uncertain") for r in state.get("question_retrieval", [])):
            stop = "근거 간 비교 방향 또는 분류 검사에서 불확실성이 남았습니다. 답변은 보존하되 자동 확정하지 않고 사람이 확인해야 합니다."
        if not stop and any(r.get("provenance",{}).get("date_review_required") for r in state.get("question_retrieval",[])):
            stop = "시점 민감 질문의 발행일이 누락되었거나 올해 자료인지 확인되지 않아 최신성 검토가 필요합니다."
        if not stop and any(r.get('language_review_required') for r in state.get('supplemental_research', [])):
            stop = '추가 검색의 영어 원문이 답변 생성에 포함되었습니다. 교차언어 의미·범위를 사람이 확인해야 합니다.'
        if not stop and state.get('provisional_evidence'):
            stop=('발행기관 원문과 답변 문장을 NLI로 비교했습니다. 질문 전체의 조건·예외 적용은 사람이 검수해야 하며 자동 검증 완료는 아닙니다.'
                  if issuer_comparisons else
                  '발행기관 원문을 바탕으로 답변했습니다. 원문의 언어·조건 적용을 사람이 검수해야 하며 자동 검증 완료는 아닙니다.'
                  if any(e.get('source','').startswith('발행기관 원문 · 사람 검수 필요:') for e in state['provisional_evidence']) else
                  '일반 웹 본문 후보를 사용한 답변입니다. 저자·출처 독립성과 사실 진실이 미확정이므로 사람이 검수해야 합니다. 자동 검증 완료로 처리하지 않습니다.')
        # Entailment to an unknown website is not independent factual validation.
        # Keep a useful grounded answer, but never auto-complete a claim whose
        # only supporting external evidence is the general-web tier.
        if not stop:
            if any('/reporterView' in (e.get('source_url') or '') for items in state.get('claim_evidence', {}).values() for e in items):
                stop = '국민기자 기사는 자동 확정 근거에서 제외했습니다. 전문 원문 교차 검증이 필요합니다.'
            for verdict in verdicts:
                supporting = [c["evidence"] for c in verdict.get("comparison_items", [])
                              if c["label"] == "supported" and c["confidence"] >= self._answer_support_threshold(verdict)]
                if any("/reporterView" in (e.get("source_url") or "") for e in supporting):
                    stop = "국민기자 기사는 기관의 전문 검증 자료와 다릅니다. 원문 사실과 독립 출처를 사람이 교차 확인해야 합니다."
                    break
                if (any(e.get("source_type") == "web" for e in supporting)
                        and not any(e.get("source_type") in {"government", "academic", "news", "encyclopedia"}
                                    for e in supporting)):
                    stop = "일반 웹 자료와의 일치만 확인되었습니다. 출처 신뢰성·독립 근거를 사람이 검토해야 합니다."
                    break
        if not state.get('refusal_reason') and nli_processing_failed({**state,'answer_coverage':coverage},verdicts):
            stop = 'NLI 실행에 실패해 자동 확정을 멈췄습니다. 현재 답변과 확보한 근거는 검수할 수 있습니다.'
        elif (state.get('answer_recovery') or {}).get('method')==INTENT_PARTIAL_METHOD:
            stop='일부 질문 항목의 근거가 충돌했습니다. 충돌하지 않은 항목의 원문은 답변에 보존했습니다.'
        coverage['question_conclusion']=question_conclusion(state.get('question',''),state.get('answer',''),verdicts,coverage)
        coverage['answer_presentation']=answer_presentation(state.get('answer',''),verdicts,coverage)
        updated = {"verdicts": verdicts, "revision_history": history, "answer_coverage": coverage, "stop_reason": stop,
                   'polarity_cache':polarity_cache,'body_nli_cache':body_nli_cache}
        decision = self._route_after_verification({**state, **updated})
        if not verified_answer and revision['same_answer_and_evidence'] and verdicts and decision in {'research','repair','refine'}:
            decision='human_review'
            updated['stop_reason']=stop='같은 답변과 근거 입력이 반복되어 자동 수정을 중단했습니다.'
        coverage['verified_source_followthrough']=followthrough_audit(
            self._body_anchors({**state,'answer_coverage':coverage}),verdicts,self._answer_support_passes,
            answer=state.get('answer',''),
            allow_preview=not (state.get('generation_blocked') or state.get('provisional_evidence') or
                coverage.get('scope_issues') or quality.get('requires_revision') or
                any(r.get('status')=='conflict' for r in coverage['retrieval']) or
                any(v.get('verification_method')=='conflicting_evidence' for v in verdicts)))
        coverage['verification_progress']=progress_audit(state,coverage,verdicts,revision,decision)
        coverage['verification_progress']['body_nli_reused_pairs']=reused_body_pairs
        primary_retry=primary_origin_retry({**state, **updated}) if decision=='research' else None
        reasons = ([('첫 검색에서 적격 원문을 채택하지 못해 기관·표준 원문을 한 번 찾습니다.'
            if primary_retry['primary_origin_trigger']=='source_policy_blocked' else
            '질문의 대상과 제안된 원인을 유지해, 그 관계를 직접 다루는 기관 원문을 한 번 더 찾습니다.'
            if primary_retry['primary_origin_trigger']=='causal_direct_origin' else
            '일반 웹만 채택되어 기존 추가 검색 단계에서 기관·표준 원문을 한 번 찾습니다.')]
            if primary_retry else
            [stop] if stop else coverage["issues"] + [v["explanation"] for v in verdicts if v["label"] != "supported"])
        if not reasons:
            reasons = ["검증할 사실 주장이 없습니다." if not verdicts else
                "낮은 관계 확률이 남아 사람이 확인해야 합니다." if decision == "human_review" else
                "현재 주장과 근거의 관계 및 질문 응답 형식 검사를 통과했습니다. 절대적 사실 보증은 아닙니다."]
        history[-1]["decision"] = {"action": "no_claims" if not verdicts and decision == 'complete' else decision,
            "reasons": reasons,
            "evidence_ids": list(dict.fromkeys(item["id"] for items in state.get("claim_evidence", {}).values() for item in items))}
        return updated

    @staticmethod
    def _answer_support_threshold(verdict):
        evidence = verdict.get('evidence') or {}
        if (verdict.get('label') == 'supported' and verdict.get('verification_method') == 'nli'
            and evidence.get('source_url') and evidence.get('source_type') in {'government', 'academic', 'encyclopedia', 'news'}
            and evidence.get('score', 0) >= settings.evidence_min_score):
            return max(.75, min(1., settings.nli_auto_support_min_confidence))
        return .8

    @staticmethod
    def _answer_support_passes(verdict):
        return verdict['label'] == 'supported' and verdict['confidence'] >= VerificationGraph._answer_support_threshold(verdict)

    def _route_after_verification(
        self, state: VerificationState
    ) -> Literal["repair", "research", "refine", "human_review", "complete"]:
        if state.get('structured_original_answer'):
            return 'human_review'
        labels = {item["label"] for item in state["verdicts"]}
        iteration = state.get("iteration", 0)
        if state.get('refusal_reason'):
            return 'complete'
        if nli_processing_failed(state,state['verdicts']):
            return 'human_review'
        if state.get('answer_recovery'):
            return 'human_review' if labels else 'complete'
        # Defense in depth: never trust missing/stale/forged coverage metadata.
        # Recompute before research/refine to avoid extra paid calls for an
        # extraction gap. Deliberate generation holds with no verdicts remain
        # no_claims, not a newly invented factual answer or a verification win.
        claim_audit = audit_claim_coverage(state.get('answer', ''), [v.get('claim', '') for v in state['verdicts']])
        if not claim_audit['complete'] and (labels or not state.get('generation_blocked')):
            return 'human_review'
        if (any(r.get('infrastructure_blocked') or r.get('status') in {'planning_error','selection_error'}
                for r in state.get('question_retrieval',[])) or
            any((r.get('semantic_relevance') or {}).get('status')=='failed'
                for r in state.get('claim_retrieval',[]))):
            return 'human_review' if labels else 'complete'
        current_repair=(state.get('answer_coverage') or {}).get('issuer_scope_repair') or {}
        if (labels and state.get('provisional_evidence')
                and current_repair.get('method')=='issuer-draft-scope-repair-v149'):
            # A local wording repair never schedules an extra paid search or
            # removes the first-party source's review-only completion policy.
            return 'human_review'
        if settings.web_validation_enabled and iteration < settings.max_iterations and primary_origin_retry(state):
            return 'research'
        if labels and state.get('provisional_evidence'):
            return 'human_review'  # Review-scoped evidence never permits completion.
        polarity=state.get('answer_coverage',{}).get('polarity_audit') or {}
        if polarity.get('status')=='draft_disagreement':
            if (labels and iteration<settings.max_iterations and not state.get('claims_truncated')
                    and not state.get('stop_reason')
                    and not any(r.get('status')=='conflict' or r.get('comparison_uncertain')
                        for r in state.get('question_retrieval',[]))
                    and not any(v.get('verification_method')=='conflicting_evidence' for v in state['verdicts'])
                    and self._body_anchors(state,allow_draft_disagreement=True)):
                return 'refine'
            return 'human_review' if labels else 'complete'
        if polarity.get('normalization')=='unassessed_question_form' and polarity.get('requires_review'):
            from app.services.polarity_audit import original_proposition
            if original_proposition(state.get('question',''))[0] is None:
                return 'human_review' if labels else 'complete'
        # Research only a known missing question attribute. Do not resolve
        # source conflicts by repeatedly searching for a preferred answer.
        # Establish admissible context FIRST after rejected-only sources or a
        # valid zero-selection hold. Preserve research for the remaining relation.
        if (not labels and settings.web_validation_enabled and iteration<settings.max_iterations
                and not state.get('document_text') and stable_public_question(state.get('question',''))
                and classification_terms(state.get('question',''))
                and (any(r.get('status')=='source_policy_blocked' for r in state.get('question_retrieval',[]))
                    or any(definition_recovery_search(state.get('question',''),req,
                        state.get('question_retrieval',[])) for req in state.get('question_intents',[])))
                and repair_plan(state)):
            return 'repair'
        attempted = {r['query'] for r in state.get('supplemental_research', [])}
        if (settings.web_validation_enabled and iteration < settings.max_iterations
                and state.get('research_attempts', 0) < 1 and not state.get('claims_truncated')
                and state.get('answer_coverage', {}).get('status') in {'missing', 'partial', 'abstained'}
                and not any(r.get('status') == 'conflict' for r in state.get('question_retrieval', []))
                and not any(v.get('verification_method') == 'conflicting_evidence' for v in state['verdicts'])
                and plan_research(state.get('question', ''), state.get('answer_coverage', {}), attempted,
                    requirements=state.get('question_intents'))):
            return 'research'
        if (settings.web_validation_enabled and iteration < settings.max_iterations
                and not state.get('document_text') and repair_plan(state)):
            if not any(r.get('primary_origin_retry') for r in state.get('supplemental_research',[])):
                return 'repair'
        if not labels:
            return "complete"
        if state.get("claims_truncated"):
            return "human_review"
        if state.get("stop_reason"):
            return "human_review"
        # Conflicts are not solved by asking a generator to pick a side.
        if any(item.get("verification_method") == "conflicting_evidence" for item in state["verdicts"]):
            return "human_review"
        coverage = state.get("answer_coverage", {}).get("status", "answered")
        scope_block = bool(state.get('answer_coverage', {}).get('scope_issues'))
        coverage_block = bool(state.get("question")) and (coverage != "answered" or scope_block)
        # Coverage failures only retry when new direct evidence is available;
        # otherwise do not spend repeated provider requests on known gaps.
        coverage_retry = (coverage in {"partial", "missing", "abstained"} or scope_block) and bool(state.get("question_evidence"))
        # Neutral means unknown, not wrong. Only a confident direct refutation
        # (or missing answer coverage with new direct evidence) warrants editing.
        refutation = any(v["label"] == "refuted" and v["confidence"] >= .8
            and v.get("verification_method") == "nli"
            and v.get("evidence") and v["evidence"]["score"] >= settings.evidence_min_score
            and comparison_guard(v["claim"], v["evidence"]["text"]) is None
            for v in state["verdicts"])
        if (refutation or coverage_retry) and iteration < settings.max_iterations:
            return "refine"
        low_confidence = any(
            item["confidence"] < self._answer_support_threshold(item) for item in state["verdicts"]
        )
        if labels - {"supported"} or low_confidence or coverage_block or state.get('answer_coverage',{}).get('answer_delivery',{}).get('issues'):
            return "human_review"
        return "complete"

    @staticmethod
    def _body_sources(state):
        return [*state.get('question_evidence',[]),*state.get('evidence',[]),*state.get('correction_evidence',[]),
            *[e for items in state.get('claim_evidence',{}).values() for e in items]]

    def _body_anchors(self,state,*,allow_draft_disagreement=False):
        if (state.get('generation_blocked') or state.get('provisional_evidence') or
                any(r.get('status')=='conflict' for r in state.get('question_retrieval',[])) or
                any(v.get('verification_method')=='conflicting_evidence' for v in state.get('verdicts',[]))):
            return []
        return polarity_anchors((state.get('answer_coverage') or {}).get('polarity_audit') or {},self._body_sources(state),
                                allow_draft_disagreement=allow_draft_disagreement)

    def _refine(self, state: VerificationState) -> dict[str, Any]:
        evidence_by_id: dict[str, Evidence] = {}
        for item in state.get("question_evidence", []):
            evidence_by_id[item["id"]] = Evidence.model_validate(item)
        for items in state.get("claim_evidence", {}).values():
            for item in items:
                parsed = Evidence.model_validate(item)
                if parsed.score >= settings.evidence_min_score and any(
                    comparison_guard(claim, parsed.text) is None for claim in state.get("claims", [])):
                    evidence_by_id[parsed.id] = parsed
        anchors=self._body_anchors(state,allow_draft_disagreement=True)
        evidence = [Evidence.model_validate(e) for e in evidence_first(anchors,[e.model_dump() for e in evidence_by_id.values()])]
        verdicts = list(state["verdicts"])
        if anchors:
            verdicts.append({'claim':'질문의 직접 근거를 중심으로 본문 수정','label':'neutral',
                'verification_method':'source_priority_not_nli',
                'explanation':'이 원문 구절의 대상·조건·예외를 보존하고, 이 근거로 확인할 수 없는 부연은 빼세요.',
                'evidence_ids':[e['id'] for e in anchors]})
            if (state.get('answer_coverage',{}).get('polarity_audit') or {}).get('status')=='draft_disagreement':
                verdicts.append({'claim':'초안의 예·아니요 재검토','label':'neutral',
                    'explanation':'출처끼리의 충돌이 아닙니다. 직접 원문과 초안의 답 방향이 다릅니다. 원문에 맞춰 다시 작성하세요.'})
        if state.get('answer_coverage',{}).get('answer_quality',{}).get('requires_revision'):
            verdicts.append({'claim':'표현 한정·질문 범위 피드백','label':'neutral',
                'verification_method':'wording_feedback_not_nli',
                'qualification_requirements':qualification_feedback(state['answer_coverage']['answer_quality']['findings']),
                'explanation':' / '.join(row['message'] for row in state['answer_coverage']['answer_quality']['findings'])})
        if state.get("answer_coverage", {}).get("status") != "answered" or state.get('answer_coverage',{}).get('scope_issues'):
            verdicts.append({"claim": "질문 응답 충족", "label": "neutral",
                "explanation": " / ".join(state.get("answer_coverage", {}).get("issues", []))})
        answer,recovered=recover_generation(state,lambda:self.llm.refine(
                state["question"],
                state["answer"],
                verdicts,
                evidence,
            ))
        return {
            "answer": str(answer),
            'answer_structure':structure_of(answer),
            "iteration": state.get("iteration", 0) + 1,
            **recovered,
        }

    def _repair(self, state: VerificationState) -> dict[str, Any]:
        """One official-query refresh, followed by generation and full NLI.

        Keeps original raw verdicts in revision_history. A fresh conflict is
        NOT suppressed and cannot be resolved by selecting a favourable label.
        """
        fresh = self._retrieve_question_evidence({**state, 'repair_attempts': 1})
        old = [e for e in state.get('question_evidence', []) if
            source_tier(e) >= 1 and evidence_quality_reason(e['text'], e.get('source_url', '')) is None]
        context = diverse_evidence([*fresh.get('question_evidence', []), *old], 10)
        conflict = any(r.get('status') == 'conflict' for r in fresh.get('question_retrieval', []))
        # Old conflicts remain relevant unless every old passage is ineligible
        # for the same subject/attribute. No label-based conflict deletion.
        from app.services.question_coverage import question_requirements, focus_matches
        requirements = state.get('question_intents') or question_requirements(state['question'])
        unresolved = [e for r in state.get('question_retrieval', []) for e in r.get('conflicting_evidence', [])
            if source_tier(e) >= 1 and evidence_quality_reason(e['text'], e.get('source_url', '')) is None
            and any(focus_matches(req, e['text']) for req in requirements)]
        repair_comparisons = []
        if unresolved:
            context = diverse_evidence([*context, *unresolved], 10)
            # Recompare all original and fresh directly eligible passages.
            for i, left in enumerate(context):
                for right in context[i+1:]:
                    if source_comparison_budget_used(repair_comparisons) >= 6:
                        break
                    if distinct_date_events(state['question'],left['text'],right['text']) or (
                        comparable_relation_context(left,right) and comparison_guard(left['text'], right['text']) is None):
                        if not conflict:
                            comparison = compare_scoped_sources(state['question'],left,right,self.nli.compare_sources)
                            append_bounded_source_comparison(repair_comparisons,{**source_pair_snapshot(left, right), **comparison})
                            conflict = bool(comparison.get('conflict', False))
        rows = list(fresh.get('question_retrieval', []))
        if not conflict:
            rows=reconcile_retained(rows,state.get('question_retrieval',[]),context)
        # The original discovery attempt and review-only excerpts remain
        # visible after repair; they do not count as fresh comparison evidence.
        for previous in state.get('question_retrieval',[]):
            receipt=previous.get('official_primary_recall')
            if not receipt:
                continue
            for row in rows:
                if row.get('intent_key')!=previous.get('intent_key'):
                    continue
                reviewed={e['url']:e for e in [*previous.get('foreign_official_candidates',[]),
                    *row.get('foreign_official_candidates',[])]}
                row['official_primary_recall']=receipt
                row['foreign_official_candidates']=list(reviewed.values())
                break
        if repair_comparisons:
            rows.append({'query':'보완 근거 재대조 기록',
                'status':'conflict' if conflict else 'ready', 'selected':len(context),
                'comparisons':repair_comparisons,
                'comparison_uncertain':any(c.get('scope_uncertain') or c.get('directional_disagreement') for c in repair_comparisons),
                'conflicting_evidence':context if conflict else []})
        if conflict and not any(r.get('status') == 'conflict' for r in rows):
            rows.append({'query': '보완 전후 근거 대조', 'status': 'conflict', 'selected': len(context),
                'conflicting_evidence': context, 'note': '직접 비교 가능한 원래 충돌을 보존했습니다.'})
        prior_anchors=self._body_anchors(state) if not conflict else []
        evidence = [Evidence.model_validate(e) for e in evidence_first(prior_anchors,context)]
        answer = ('직접 비교 가능한 근거 사이에 모순 신호가 남아 답변을 확정하지 않았습니다. 출처 원문을 사람이 확인해야 합니다.'
            if conflict else state['answer'])
        answer_mode='generated';answer_source_ids=[];quoted_claims=[]
        qualification_feedback_count=0
        every_query_reused=bool(fresh.get('question_retrieval')) and all(
            (r.get('reused_question_selection') or (r.get('search_diagnostics') or {}).get('reused_provider_input'))
            and not r.get('infrastructure_blocked') and r.get('status') in {
                'ready','insufficient','clause_scope_mismatch','source_policy_blocked'}
            for r in fresh['question_retrieval'])
        def material(items):return {(e.get('source_url'),e['text'],e.get('source_type')) for e in items}
        unchanged_context=material(context)==material(state.get('question_evidence',[]))
        findings=state.get('answer_coverage',{}).get('answer_quality',{}).get('findings',[])
        needs_correction=bool(qualification_feedback(findings)) or any(v.get('label')=='refuted' for v in state.get('verdicts',[]))
        skip_generation=every_query_reused and unchanged_context and not needs_correction and not conflict
        generated=False
        recovered={}
        # Raw quotes remain evidence, not a substitute for a question-directed
        # final answer. Generated claims pass normal decomposition and NLI.
        if not conflict and evidence and not skip_generation:
            feedback=findings
            qualification_feedback_count=len(qualification_feedback(feedback))
            answer,recovered=recover_generation({**state,'question_evidence':context,'question_retrieval':rows},
                lambda:self.llm.generate(state['question'],evidence,feedback) if feedback else self.llm.generate(state['question'],evidence))
            generated=True
        if not conflict and not evidence and not skip_generation:
            answer=retrieval_failure_note(rows) or self.llm.generate(state['question'],[])
        log = {'attempt': 1, 'queries': [r['query'] for r in rows], 'selected': len(context),
            'conflict_preserved': conflict, 'generated': generated,
            'reason': state.get('stop_reason') or '질문 직접 근거·답변 범위를 보완',
            'policy': '한 번의 원문 보완 후 동일 임계값으로 전체 주장 재검증'}
        log['answer_mode']=answer_mode
        log['presentation_policy']='direct-generated-answer-then-full-NLI-v23'
        log['regeneration_qualification_feedback_count']=qualification_feedback_count
        log['prior_verified_source_ids']=[e['id'] for e in prior_anchors]
        if skip_generation:
            log['regeneration_skipped']='reused_search_and_unchanged_evidence'
            answer_mode=state.get('answer_mode','generated')
            answer_source_ids=state.get('answer_source_ids',[])
            quoted_claims=state.get('quoted_claims',[])
        if conflict and (partial:=intent_partial_answer(state,rows=[*rows,*state.get('question_retrieval',[])],sources=context)):
            recovered=partial
        return {**fresh, 'question_evidence': context, 'question_retrieval': rows,
            'answer_structure':state.get('answer_structure') if skip_generation else structure_of(answer),
            'answer': str(answer), 'repair_attempts': 1, 'iteration': state.get('iteration', 0) + 1,
            'repair_history': [*state.get('repair_history', []), log],
            'answer_mode':answer_mode,'answer_source_ids':answer_source_ids,'quoted_claims':quoted_claims,
            'generation_blocked': conflict or not evidence, 'stop_reason': '', **recovered}

    def _research(self, state: VerificationState) -> dict[str, Any]:
        logs = list(state.get('supplemental_research', []))
        cache=dict(state.get('external_search_cache',{}))
        attempted = {r['query'] for r in logs}
        existing = list(state.get('question_evidence', []))
        seen = {(e.get('source_url'), e['text']) for e in existing}
        from app.services.context_novelty import KnownContexts
        known_context=KnownContexts((url,text) for url,text in seen if isinstance(url,str))
        added = []
        processing_failed=False
        processing_rows=[]
        web_leads = list(state.get('web_lead_candidates', []))
        origin_retry=primary_origin_retry(state)
        causal_origin=proposed_cause(state['question']) if origin_retry and origin_retry.get('primary_origin_trigger')=='causal_direct_origin' else None
        causal_roles=set()
        structured_candidate=None
        requests=([origin_retry] if origin_retry else
            plan_research(state['question'], state.get('answer_coverage', {}), attempted,
                requirements=state.get('question_intents')))
        if causal_origin:
            contrast=causal_contrast_query(causal_origin)
            tried={*attempted,*(r.get('query') for r in state.get('question_retrieval',[]))}
            if contrast not in tried and contrast!=origin_retry['query']:
                requests.append({**origin_retry,'query':contrast,
                    'causal_search':{**origin_retry['causal_search'],'role':'cause_effect_contrast'}})
        for req in requests:
            from app.services.conclusion_research import redirect_stagnant_relation_search
            if not (req.get('conditioned_comparison_search') or req.get('pair_comparison_search') or req.get('causal_search') or origin_retry):
                req=redirect_stagnant_relation_search(state['question'],req,state.get('answer_coverage',{}),logs,
                    {*attempted,*[r['query'] for r in logs]}) or req
            relation_scope=None if origin_retry else relation_search_scope(state['question'],req,state.get('answer_coverage',{}))
            earlier=[ExternalEvidence.model_validate(r['item']) for r in web_leads
                if not relation_scope and r['intent_key']==intent_identity(req)]
            skip_urls=previous_tavily_extract_failures(
                [*state.get('question_retrieval',[]),*logs],intent_identity(req)
            ) if req.get('conditioned_comparison_search') else ()
            search = (search_other_publishers(req['query'],earlier,**({'skip_urls':skip_urls} if skip_urls else {}))
                if earlier and not origin_retry and stable_public_question(state['question']) else
                repeated_provider_input(cache,req['query'],max(1,min(3,settings.question_search_top_k_per_source)),
                    search_external_sources,skip_urls=skip_urls))
            if origin_retry and not causal_origin:
                structured_candidate=choose_structured_original(state['question'],search.items)
            accepted = []
            semantic_audit=None
            semantic=req['attribute']=='planned_fact' and not causal_origin
            if semantic and structured_candidate:
                eligible=[]
                semantic_audit={'status':'structured_original_route','selected':0,'truth_judgment':False,
                    'note':'기관 표·환산식에서 범위가 확인되어 문장 선별 모델을 호출하지 않았습니다.'}
            elif semantic:
                selection_question=relation_scope['question'] if relation_scope else state['question']
                selection_req=relation_scope['requirement'] if relation_scope else req
                eligible,semantic_audit=select_passages(selection_question,selection_req,search.items,
                    self.llm.select_question_sentences,require_literal_subject=False,exclude_seen=seen)
                lead_key = intent_identity(req)
                known = {(r['intent_key'], r['item']['url'], r['item']['text']) for r in web_leads}
                for item in eligible:
                    marker = (lead_key, item.url, item.text)
                    if not relation_scope and source_tier(item.model_dump()) == 0 and marker not in known:
                        web_leads.append({'intent_key': lead_key, 'item': item.model_dump()})
                        known.add(marker)
            else:eligible=search.items
            provisional=[];web_audit=None
            if (semantic and not origin_retry and not relation_scope and not any(source_tier(p.model_dump())>=1 for p in eligible) and
                not availability(search,[])['blocking'] and not state.get('web_leads_truncated')):
                provisional,web_audit=assess_web_candidates(state['question'],[*earlier,*eligible],self.nli.compare_sources,
                    allow_single=balanced_policy())
            adoption_rows = []
            for candidate_index, item in enumerate(eligible):
                passage = item if semantic or causal_origin else (select_question_passage(req, item) or english_composition_passage(req, item))
                adoption = {'candidate_index': candidate_index, 'url': item.url, 'title': item.title,
                    'text_preview': item.text[:240], 'source_tier': source_tier(item.model_dump()),
                    'reason': 'passage_not_eligible'}
                adoption_rows.append(adoption)
                if passage is None:
                    continue
                if causal_origin:
                    if not primary_body(item.model_dump()) or evidence_quality_reason(item.text,item.url,item.content_kind,item.title):
                        adoption['reason']='primary_publisher_body_required'
                        continue
                    role=causal_evidence_role(causal_origin,item.text)
                    if role=='opposing_causal_statements':
                        causal_roles.update(('direct_support','direct_refutation'))
                    if role not in {'direct_refutation','direct_support'}:
                        adoption['reason']='opposing_causal_statements' if role=='opposing_causal_statements' else 'direct_causal_relation_required'
                        continue
                    causal_roles.add(role)
                if not state.get('document_text') and constrained_standard(state['question']):
                    quote=official_window(scoped_search_query(state['question'],req['query']),passage.url,
                        passage.title,passage.text,question=state['question']) if passage.content_kind=='body' else None
                    if not quote:
                        adoption['reason']='official_clause_scope_mismatch'
                        continue
                    passage=passage.model_copy(update={'text':quote})
                duplicate=known_context.match(passage.url,passage.text)
                if duplicate:
                    adoption['reason'] = 'already_seen'
                    adoption['novelty_match']=duplicate
                    continue
                background=known_context.background_extension(state['question'],passage.url,passage.text) if semantic and not relation_scope else None
                if background:
                    adoption['reason']='background_only_extension'
                    adoption['relation_novelty']=background
                    continue
                if semantic and (passage.requires_language_review or needs_language_review(state['question'], passage.text)):
                    adoption['reason'] = 'language_review_held'
                    continue
                if origin_retry and source_tier(passage.model_dump())<3:
                    adoption['reason']='primary_publisher_body_required'
                    continue
                if source_tier(passage.model_dump()) < 1 and not provisional_matches(
                        {'source_url':passage.url,'text':passage.text},provisional):
                    adoption['reason'] = 'source_policy_held'
                    continue
                seen.add((passage.url, passage.text))
                known_context.add(passage.url,passage.text)
                row = Evidence(id=str(uuid.uuid4()), text=passage.text,
                    source=f"추가 검색: {passage.title} ({passage.url})", score=passage.score,
                    source_type=effective_source_type(passage.model_dump()), source_url=passage.url,
                    publisher=passage.publisher, published_at=passage.published_at).model_dump()
                if relation_scope:
                    row['context_role']='class_relation_discovery'
                accepted.append(row)
                adoption.update(reason='adopted', evidence_id=row['id'])
            whole_english_urls = {e['source_url'] for e in accepted
                if re.search(r'[A-Za-z]{3}', e['text']) and not re.search(r'[가-힣]', e['text'])}
            # Accompany an official whole-object definition with original
            # material descriptions from the SAME page. Parts remain labelled
            # parts, never silently promoted to whole-object proof.
            if req['attribute'] == 'composition' and whole_english_urls:
                for item in search.items:
                    if (item.url in whole_english_urls and item.content_kind == 'body'
                            and item.source_type in {'government', 'academic'} and len(item.text) <= 1500
                            and re.search(r'\b(?:crust|mantle|core)\b', item.text, re.I)
                            and re.search(r'\b(?:minerals|basalt|iron|rocks)\b', item.text, re.I)
                            and (item.url, item.text) not in seen):
                        seen.add((item.url, item.text))
                        accepted.append(Evidence(id=str(uuid.uuid4()), text=item.text,
                            source=f'추가 검색 · 부분 범위 참고: {item.title} ({item.url})',
                            score=item.score, source_type=item.source_type, source_url=item.url,
                            publisher=item.publisher, published_at=item.published_at).model_dump())
            accepted = diverse_evidence(accepted, 3)
            adopted_ids = {e['id'] for e in accepted}
            for adoption in adoption_rows:
                if adoption['reason'] == 'adopted' and adoption['evidence_id'] not in adopted_ids:
                    adoption['reason'] = 'budget_deferred'
            adoption_audit = {'method': 'evidence-adoption-v36',
                'semantic_selected_count': len(eligible) if semantic else None,
                'adopted_count': len(accepted), 'candidates': adoption_rows,
                'web_corroboration_status': (web_audit or {}).get('status'),
                'web_candidate_pages': (web_audit or {}).get('candidate_pages')}
            added.extend(accepted)
            provider_availability=availability(search,accepted)
            selector_failed=bool(semantic_audit and semantic_audit.get('status')=='failed') or (web_audit or {}).get('status')=='failed'
            processing_failed=selector_failed or provider_availability['blocking']
            review_rows=foreign_official_candidates(state['question'],req,search.items) if origin_retry else []
            if causal_origin:
                review_rows.extend(r for r in causal_review_receipts(state['question'],search.items)
                                   if r['url'] not in {row['url'] for row in review_rows})
            logs.append({'query': req['query'], 'attribute': req['attribute'],'intent_key':intent_identity(req),
                'reason': state.get('answer_coverage', {}).get('issues', []),
                'status': 'selection_error' if selector_failed else 'search_error' if provider_availability['blocking'] else
                    'new_evidence' if accepted else 'no_new_evidence',
                'evidence': accepted, 'candidates': len(search.items),
                'semantic_relevance':semantic_audit,
                'adoption_audit':adoption_audit,
                'foreign_official_candidates':review_rows,
                'search_stage_counts':search_stage_counts(search,semantic_audit,review_rows,accepted),
                'web_corroboration':web_audit,
                'primary_origin_retry':bool(origin_retry),
                'primary_origin_trigger':req.get('primary_origin_trigger'),
                'availability':provider_availability,
                'relevance_recovery':req.get('relevance_recovery'),
                'missing_relation_search':req.get('missing_relation_search'),
                **({'causal_search':req['causal_search']} if req.get('causal_search') else {}),
                'search_redirect':req.get('search_redirect'),
                'relation_selection_scope':relation_scope,
                'language_review_required': any(re.search(r'[A-Za-z]{3}', e['text']) and not re.search(r'[가-힣]', e['text']) for e in accepted),
                'diagnostics': getattr(search, 'diagnostics', {})})
            if processing_failed:
                processing_rows.append({'query':req['query'],'status':logs[-1]['status'],
                    'selected':len(accepted),'infrastructure_blocked':provider_availability['blocking'],
                    'semantic_relevance':semantic_audit,'search_diagnostics':getattr(search,'diagnostics',{})})
                break
            if causal_origin and (accepted or len(causal_roles)>1):
                break
        # Bound prompt growth, prioritize new material but keep original evidence
        # in snapshots. An empty search does not trigger another LLM call.
        context = diverse_evidence([*added, *existing], 10)
        comparisons = []
        # Previously accepted background is still useful if the recovery
        # yields nothing, but it cannot compare as an alternative direct cause.
        comparison_context = ([*added, *(e for e in existing if causal_evidence_role(causal_origin,e['text'])
            in {'direct_refutation','direct_support'})] if causal_origin and added else
            [] if causal_origin else context)
        for index, left in enumerate(comparison_context):
            if processing_failed:break
            for right in comparison_context[index+1:]:
                if source_comparison_budget_used(comparisons) >= 6:
                    break
                if distinct_date_events(state['question'],left['text'],right['text']):
                    comparison=compare_scoped_sources(state['question'],left,right,self.nli.compare_sources)
                    append_bounded_source_comparison(comparisons,{**source_pair_snapshot(left,right),**comparison})
                    continue
                if not comparable_relation_context(left,right) or comparison_guard(left['text'], right['text']) is not None or audit_relations(left['text'], right['text'])['requires_review']:
                    continue
                comparison = compare_scoped_sources(state['question'],left,right,self.nli.compare_sources)
                append_bounded_source_comparison(comparisons,{**source_pair_snapshot(left, right), **comparison})
        conflict = len(causal_roles)>1 or any(c.get('conflict') for c in comparisons) or any(
            (r.get('web_corroboration') or {}).get('status')=='conflict' for r in logs)
        uncertain = any(c.get('directional_disagreement') or c.get('scope_uncertain') for c in comparisons)
        retrieval = [*state.get('question_retrieval', []),*processing_rows]
        if conflict:
            retrieval.append({'query':'추가 검색 근거 간 대조', 'status':'conflict',
                'selected':len(added), 'comparisons':comparisons, 'conflicting_evidence':context,
                'note':'추가 근거의 양방향 모순 신호: 임의로 선택하지 않고 사람 검토'})
        elif uncertain:
            retrieval.append({'query':'추가 검색 근거 간 대조','status':'ready','selected':len(added),
                'comparisons':comparisons,'comparison_uncertain':True,
                'note':'추가 근거 전체 문맥 또는 비교 방향의 불확실성: 사람 검토'})
        elif any(c.get('comparison_status')=='not_compared_distinct_events' for c in comparisons):
            retrieval.append({'query':'추가 검색 근거의 사건 범위 대조','status':'ready','selected':len(added),
                'comparisons':comparisons,'note':'서로 다른 사건은 분리했으며 답변 본문과 원래 질문은 별도로 검증합니다.'})
        if logs:
            logs[-1]['comparisons'] = comparisons
            logs[-1]['conflict'] = conflict
        event_sources=[]
        if (not origin_retry and not (processing_failed or conflict or uncertain)
                and not state.get('document_text') and added and any(
                    c.get('comparison_status')=='not_compared_distinct_events' for c in comparisons)):
            event_sources=event_answer_sources(state['question'],state.get('question_intents',[]),context)
        if event_sources:
            if logs:
                logs[-1]['event_scope_answer']={'method':'requested-event-originals-v141',
                    'answer_source_ids':[e['id'] for e in event_sources],
                    'background_date_disagreements':[d for c in comparisons
                        for d in c.get('scope_alignment',{}).get('background_date_disagreements',[])],
                    'review_only': [e for e in context if e not in event_sources],
                    'note':'답변에는 질문에 해당하는 사건의 기관 원문만 사용했습니다. 나머지는 검수 기록에서 볼 수 있습니다.'}
            context=event_sources
        original_sources=(added if causal_origin else
            [e for e in added if source_tier(e)>=3 and exact_original_window(state['question'],e['text'])]) if origin_retry else []
        replace_provisional=bool(original_sources and not (processing_failed or conflict or uncertain))
        if causal_origin and not replace_provisional and not conflict:
            context=existing
        if replace_provisional:
            # Prior rounds retain the web passages. Subsequent claims use the
            # new original sources and still pass the normal NLI/policy gates.
            context=original_sources
            retrieval=[{**row,'recovered_by_primary_origin':True}
                       if row.get('status')=='source_policy_blocked' and row.get('intent_key')==intent_identity(origin_retry)
                       else row for row in retrieval]
        if origin_retry and logs:
            logs[-1]['direct_primary_count']=len(original_sources)
            logs[-1]['replaced_provisional_context']=replace_provisional
        if structured_candidate and not (processing_failed or conflict or uncertain or replace_provisional):
            evidence=structured_candidate['evidence']
            if logs:
                audit=structured_candidate['audit']
                review=[row for row in logs[-1]['foreign_official_candidates'] if row['url']!=audit['source_url']]
                logs[-1].update(status='structured_original_adopted',structured_original_adoption=audit,
                                evidence=[evidence],foreign_official_candidates=review)
                logs[-1]['adoption_audit'].update(adopted_count=1,semantic_selected_count=None,
                    candidates=[{'reason':'adopted','evidence_id':evidence['id'],'url':evidence['source_url'],
                                 'title':audit['source_title'],'source_tier':source_tier(evidence)}])
                counts=logs[-1]['search_stage_counts']
                counts.update(adopted_windows=1,review_only_windows=len(review),
                    review_scope_matched=sum((row.get('comparison_scope') or {}).get('status') in {
                        'comparable_basis_and_unit','unit_pair_and_base_quantity'} for row in review))
            return {'answer':structured_candidate['answer'],'answer_structure':None,
                    'external_search_cache':cache,
                    'structured_original_answer':structured_candidate,'generation_blocked':False,
                    'answer_mode':'structured_original','answer_source_ids':[evidence['id']],
                    'question_evidence':[evidence],'question_retrieval':retrieval,
                    'provisional_evidence':[],'supplemental_research':logs,'stop_reason':'',
                    'research_attempts':state.get('research_attempts',0)+1,'iteration':state.get('iteration',0)+1}
        generation_context = []
        for e in context:
            if '부분 범위 참고:' in e['source']:
                # Keep the full original in history/UI, but prevent incidental
                # regional facts from crowding out the requested answer.
                sentences = split_atomic_claims(e['text'], limit=1)
                generation_context.append({**e, 'text': sentences[0] if sentences else e['text']})
            else:
                generation_context.append(e)
        qualification_feedback_count=0
        recovered={}
        if conflict:
            answer='추가 검색 근거 간 모순 신호가 있어 답변을 확정하지 않았습니다. 출처 원문을 사람이 확인해야 합니다.'
            if not (processing_failed or causal_origin):
                scoped_rows=scoped_research_conflict_rows(state.get('question_retrieval',[]),logs,comparisons)
                if scoped_rows and (partial:=intent_partial_answer(state,rows=scoped_rows,sources=context)):
                    answer=partial['answer']
                    recovered=partial
        elif added and not processing_failed and (not origin_retry or replace_provisional):
            model_evidence=[Evidence.model_validate(e) for e in evidence_first(
                [] if event_sources or causal_origin and replace_provisional else self._body_anchors(state),generation_context)]
            feedback=state.get('answer_coverage',{}).get('answer_quality',{}).get('findings',[])
            qualification_feedback_count=len(qualification_feedback(feedback))
            answer,recovered=recover_generation({**state,'question_evidence':context,'question_retrieval':retrieval},
                lambda:self.llm.generate(state['question'],model_evidence,feedback) if feedback
                    else self.llm.generate(state['question'],model_evidence))
        else:answer=state['answer']
        if logs:logs[-1]['regeneration_qualification_feedback_count']=qualification_feedback_count
        return {'answer': str(answer), 'iteration': state.get('iteration', 0) + 1,
            'external_search_cache':cache,
            'answer_structure':structure_of(answer) or (state.get('answer_structure') if not conflict and (not added or processing_failed or origin_retry and not replace_provisional) else None),
            'research_attempts': state.get('research_attempts', 0) + 1,
            'supplemental_research': logs, 'question_evidence': context,
            'provisional_evidence':[e for e in context if e.get('source_type')=='web'],
            'web_lead_candidates': web_leads[:72],
            'web_leads_truncated': state.get('web_leads_truncated',False) or len(web_leads)>72,
            'question_retrieval': retrieval,
            'stop_reason': '', 'generation_blocked': (processing_failed and not origin_retry) or conflict or (
                bool(state.get('generation_blocked')) if not added or origin_retry and not replace_provisional else False),
            **recovered}

    def _human_review(self, state: VerificationState) -> dict[str, Any]:
        from copy import deepcopy
        from app.services.verdict_provenance import apply_human_decisions
        from app.services.review_versions import answer_version
        resumed = interrupt(
            {
                "type": "claim_review",
                "answer": state["answer"],
                "verdicts": state["verdicts"],
                "answer_coverage": state.get("answer_coverage", {}),
            }
        )
        decisions = {
            item["claim_id"]: item["label"]
            for item in resumed.get("decisions", [])
        }
        reviewed = apply_human_decisions(state, resumed.get("decisions", []))
        history = [*state.get('revision_history', []), {
            'iteration': state.get('iteration', 0), 'phase': 'human_review',
            'answer': state['answer'], 'answer_version': answer_version(state['answer']),
            'verdicts': deepcopy(reviewed),
            'reviewed_claim_ids': list(decisions),
            'review_decisions': resumed.get('decisions', []),
            'answer_coverage': state.get('answer_coverage', {}),
            'decision': {'action': 'human_review_completed',
                'reasons': ['현재 답변 버전의 주장 ID에 대해서만 사람 판정을 반영했습니다. 과거 모델 판정은 보존됩니다.']}}]
        return {"verdicts": reviewed, "revision_history": history, "status": "completed"}

    def invoke(self, state: VerificationState) -> dict[str, Any]:
        config = {"configurable": {"thread_id": state["thread_id"]}}
        result = self.graph.invoke(state, config=config)
        snapshot = self.graph.get_state(config)
        if snapshot.next:
            result["status"] = "needs_review"
        else:
            result["status"] = "abstained" if result.get('refusal_reason') else "completed" if result.get("verdicts") else "no_claims"
        if not result.get("stop_reason"):
            result["stop_reason"] = {"needs_review": "자동 검증으로 확정하지 못해 사람 검토가 필요합니다.",
                "completed": "모든 최종 주장이 현재 근거와 일치합니다. 사실의 절대적 보증은 아닙니다.",
                "no_claims": "대조 가능한 사실 주장이 없습니다.",
                "abstained": "확인 불가로 답변 처리를 종료했습니다. 사실 검증 완료는 아닙니다."}[result["status"]]
        if result['status'] == 'abstained':
            result['stop_reason'] = result['refusal_reason'] + ' 확인 불가로 처리를 종료했으며 사실 검증 완료는 아닙니다.'
        if result['status'] != 'abstained' and result.get("answer_coverage", {}).get("status") not in {None, "answered"}:
            result["stop_reason"] += " 질문에 대한 응답 충족은 확인되지 않았습니다. " + " / ".join(result["answer_coverage"]["issues"])
        from app.services.reference_explanation import attach_reference_explanation
        result['answer_coverage'] = {**result.get('answer_coverage',{}), 'processing_timings': {
            'method':'completed-node-durations-v39','stages':result.get('stage_timings',[]),
            'note':'완료된 그래프 단계 소요시간입니다. 현재 진행률·외부 호출별 시간·전체 청구 비용이 아닙니다.'}}
        result=result if result['status'] == 'abstained' else attach_reference_explanation(result, self.llm)
        return attach_evidence_pipeline(result)

    def resume(self, thread_id: str, decisions: list[dict[str, Any]], expected_answer_version: str | None = None) -> dict[str, Any]:
        config = {"configurable": {"thread_id": thread_id}}
        snapshot = self.graph.get_state(config)
        if not snapshot.values:
            raise LookupError("Unknown verification session")
        if "human_review" not in snapshot.next:
            raise ValueError("이미 완료되었거나 검토 대기 중이 아닌 세션입니다.")
        if expected_answer_version is not None:
            from app.services.review_versions import answer_version
            if answer_version(snapshot.values.get("answer", "")) != expected_answer_version:
                raise ValueError("답변 버전이 변경되었습니다. 최신 답변을 다시 불러와 주세요.")
        expected = {item["id"] for item in snapshot.values.get("verdicts", [])}
        submitted = [item["claim_id"] for item in decisions]
        if len(submitted) != len(set(submitted)) or set(submitted) != expected:
            raise ValueError("현재 세션의 모든 주장에 대해 중복 없이 판정해 주세요.")
        result = self.graph.invoke(
            Command(resume={"decisions": decisions}),
            config=config,
        )
        result["status"] = "completed"
        return attach_evidence_pipeline(result)
