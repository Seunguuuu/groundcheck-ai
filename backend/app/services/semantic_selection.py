"""Bounded relevance selection of verbatim source sentences, not truth labels."""
import re
from app.services.question_planning import literal_subject, validate_selection
from app.services.retrieval import split_atomic_claims
from app.services.completion_policy import evidence_quality_reason, effective_source_type, primary_body
from app.services.reference_sources import needs_language_review
from app.services.verification_policy import comparison_guard
from app.services.passage_quality import content_runs,table_segments
from app.services.retrieval import relevance_score,requested_value_bonus
from app.services.completion_policy import source_tier
from app.services.classification_relevance import direct_classification_priority, subject_definition_context
from app.services.attribute_search import attribute_priority
from app.services.classification_candidates import classification_candidate_role
from app.services.context_novelty import KnownContexts
from app.services.evidence_trace import text_hash


class InvalidSelectionOutput(ValueError):
    """Malformed selection is processing failure, not absence of evidence."""


def safe_error_audit(error):
    # Do not serialize provider messages, response bodies or credentials.
    code=getattr(error,'code',None) or getattr(error,'status_code',None)
    return {'error_type':type(error).__name__,
        'http_status':code if type(code) is int and 400<=code<=599 else None,
        'retryable':code in {408,429,500,502,503,504},
        'failure_kind':'invalid_output' if isinstance(error,InvalidSelectionOutput) else 'provider_error'}


def original_windows(text):
    """Singles and adjacent context as exact contiguous source substrings."""
    segments=table_segments(text)
    if any(table for _,table in segments):
        return [window for segment,table in segments
                for window in ([segment] if table else original_windows(segment))]
    sentences=split_atomic_claims(text,200)
    # A short original paragraph can resolve omitted subjects across >2 sentences.
    # It stays verbatim; the NLI token-limit guard still applies downstream.
    offset=0; previous=None; starts=[]; rows=[text] if len(text)<=900 else []
    for sentence in sentences:
        start=text.find(sentence,offset)
        if start<0:
            continue
        end=start+len(sentence)
        rows.append(sentence)
        if previous is not None and end-previous<=650:
            rows.append(text[previous:end])
        starts.append(start)
        if len(starts)>=3 and end-starts[-3]<=900:
            rows.append(text[starts[-3]:end])
        previous=start;offset=end
    return list(dict.fromkeys(rows))


def diverse_page_windows(rows, rank):
    """Defer near-identical nested windows, not distinct facts or context.

    Both retained and deferred entries remain available within the page. This
    only prevents a long paragraph and its 95%-identical child taking early
    scarce slots. No rewriting, joining, or semantic truth judgment.
    """
    primary, deferred = [], []
    for pair in sorted(rows, key=lambda p: rank(p[1]), reverse=True):
        text = pair[1]
        near = any((text in other or other in text) and
            min(len(text), len(other)) / max(len(text), len(other), 1) >= .8
            for _, other in primary)
        (deferred if near else primary).append(pair)
    return primary + deferred, len(deferred)


def select_passages(question, requirement, items, selector, *, require_literal_subject=True,exclude_seen=None):
    from app.services.comparative_scope import conditioned_comparison_spec, conditioned_comparison_evidence, conditioned_comparison_table
    from app.services.comparative_scope import pair_comparison_spec
    from app.services.unit_conversion import unit_conversion_spec
    from app.services.search_quality import copied_passage_role
    from app.services.causal_scope import proposed_cause,causal_evidence_role
    cause_scope=proposed_cause(question)
    comparison=conditioned_comparison_spec(question) if requirement.get('attribute')=='planned_fact' else None
    pair=pair_comparison_spec(question)
    conversion=unit_conversion_spec(question)
    scope_cache={}
    def scope_role(s):
        if s not in scope_cache:
            scope_cache[s]=copied_passage_role(pair,conversion,s)
        return scope_cache[s]
    scope_priority={'direct':4,'scoped_table':3,'same_scope':2,'one_operand':1,'not_applicable':0,'off_scope':0}
    if comparison and requirement.get('subject')!=comparison['subject']:
        comparison=None
    candidates = []
    seen_contexts=exclude_seen if isinstance(exclude_seen,(set,list,tuple)) else []
    available=[(row[0],row[1]) for row in seen_contexts if isinstance(row,(list,tuple)) and len(row)==2
        and isinstance(row[0],str) and isinstance(row[1],str)]
    already_available=0
    known_context=KnownContexts(available);novelty_matches=[];background_extensions=[];background_checks=0
    role_cache={}
    def relation_role(s):
        if s not in role_cache:
            role_cache[s]=(classification_candidate_role(question,s) if requirement.get('plan_kind')=='classification'
                else {'priority':0,'role':'legacy_question_form','truth_judgment':False})
        return role_cache[s]
    # Round-robin original windows so a single large page cannot consume budget.
    windows = []; filtered=[]; window_rejections={}; rejected_samples=[];definition_trace=[]
    def is_definition(s):
        return requirement.get('plan_kind')=='classification' and subject_definition_context(question,s)
    for item in items:
        from app.services.disambiguation import disambiguation_listing
        item_reason=('검색 요약·서지 메타데이터' if item.content_kind in {'metadata','snippet'} else
            '동음이의 후보 목록: 전체 원문을 분리된 사실 근거로 사용하지 않음' if disambiguation_listing(item.text) else
            '원문 언어 검토 플래그' if item.requires_language_review and not needs_language_review(requirement['query'],item.text) else
            None)
        if item_reason:
            filtered.append({'url':item.url,'reason':item_reason})
            continue
        background=known_context.background_extension(question,item.url,item.text) if requirement.get('plan_kind')=='classification' else None
        if background:
            background_checks+=1
            if len(background_extensions)<6 and not any(r['candidate_sha256']==background['candidate_sha256'] and r['url']==item.url for r in background_extensions):
                background_extensions.append(background)
            continue  # Do not reintroduce a rejected parent's physical-property child.
        runs=content_runs(item.text)
        # A definition child must not lose its paragraph's qualification or
        # rebuttal. Preserve complete paragraphs/runs, not the shortest prefix.
        definition_contexts={run.strip() for run in runs}
        definition_contexts.update(p.strip() for run in runs for p in re.split(r'\n\s*\n',run) if p.strip())
        comparison_contexts=([p for p in definition_contexts if conditioned_comparison_evidence(comparison,p)]
                             if comparison else [])
        spans=[s for run in runs for s in original_windows(run)]
        # Diversity does not reserve slots for pages unrelated to the requested
        # entity AND query. Keep aliases/contextual prose with lexical relevance.
        page_min = .06 if primary_body(item.model_dump()) and not item.requires_language_review else .08
        if (not literal_subject(requirement['subject'],item.title+' '+item.text)
                and not ((pair or conversion) and any(scope_priority[scope_role(s)]>=2 for s in spans))
                and max((relevance_score(requirement['query'],s) for s in spans),default=0)<page_min):
            filtered.append({'url':item.url,'reason':
                '대상·질문 관련성이 낮고 교차언어 검토가 필요한 페이지: 후보 예산 배정 안 함'
                if needs_language_review(question,item.text) else
                '대상·질문 관련성이 모두 낮은 페이지: 후보 예산 배정 안 함'})
            continue
        def candidate_rank(s):
            terms=[t for t in requirement.get('discovery_terms',requirement.get('focus_terms',[]))
                if t!=requirement['subject']]
            attribute_hits=sum(t.casefold() in s.casefold() for t in terms)
            explicit_cause=causal_evidence_role(cause_scope,s) in {'direct_support','direct_refutation'}
            return (scope_priority[scope_role(s)],relation_role(s)['priority']+int(explicit_cause),relevance_score(requirement['query'],s)+max(requested_value_bonus(
                requirement['query'],s,requirement.get('plan_kind')),attribute_priority(question,s)) + .35*attribute_hits/max(1,len(terms)) + direct_classification_priority(question,requirement,s)
                )
        spans.sort(key=candidate_rank,reverse=True)
        if not spans:
            filtered.append({'url':item.url,'reason':'navigation_only'})
        accepted=[]
        for s in spans:
            match=known_context.match(item.url,s)
            if match:
                already_available+=1
                if len(novelty_matches)<8:novelty_matches.append(match)
                continue  # Existing context remains in the graph; no extra selector call.
            background=known_context.background_extension(question,item.url,s) if requirement.get('plan_kind')=='classification' else None
            if background:
                background_checks+=1
                if len(background_extensions)<6 and not any(r['candidate_sha256']==background['candidate_sha256'] and r['url']==item.url for r in background_extensions):
                    background_extensions.append(background)
                continue  # A new source interval is not necessarily new requested-relation evidence.
            reason=('원문 구간 길이 한도' if len(s)>1200 else
                '분류 관계 없는 명사형 목록 구간' if relation_role(s)['priority']<0 else
                '정의 문장의 단락 문맥이 분리된 구간: 전체 문맥 필요' if is_definition(s) and s not in definition_contexts else
                '혼합 문맥의 외국어 문장 포함' if needs_language_review(requirement['query'],item.text)
                    and any(needs_language_review(requirement['query'],part) for part in split_atomic_claims(s,200)) else
                '교차언어 비교 조건 불충족' if needs_language_review(requirement['query'],s) else
                '질문 대상의 문자 일치 조건 불충족' if require_literal_subject and not literal_subject(requirement['subject'],s) else
                '질문 문장·제목 제외' if s.strip().endswith(('?','？')) else
                '같은 조건의 두 대상·속성을 직접 비교한 원문 없음' if comparison and
                    (not conditioned_comparison_evidence(comparison,s) or not any(s in p for p in comparison_contexts)) else
                '요청한 대상·속성 또는 환산 단위가 원문 구간에 없음' if scope_role(s)=='off_scope' else
                evidence_quality_reason(s,item.url,item.content_kind,item.title) or
                comparison_guard(requirement['query'],s,for_semantic_selection=True))
            if source_tier(item.model_dump())>=1 and is_definition(s) and len(definition_trace)<32:
                definition_trace.append({'url':item.url,'text':s,'quality_rejection':reason})
            if reason:
                window_rejections[reason]=window_rejections.get(reason,0)+1
                if len(rejected_samples)<12:rejected_samples.append({'url':item.url,'reason':reason,'text':s[:300]})
            else:accepted.append((item,s))
        windows.append(accepted)
    # Allocate candidate budget by source PAGE, not by incoming paragraph. A
    # page returned by several adapters/paragraphs must not occupy many slots
    # before its actual dated/quantified statement reaches the selector.
    grouped={}
    for window in windows:
        for item,s in window:grouped.setdefault(item.url,{})[s]=(item,s)
    ranked_groups=[diverse_page_windows(group.values(),candidate_rank) for group in grouped.values()]
    windows=[rows for rows,_ in ranked_groups]
    # Give eligible publishers a chance inside the bounded candidate budget,
    # without promoting unknown web sources to trusted evidence.
    windows.sort(key=lambda w: (source_tier(w[0][0].model_dump()),
        candidate_rank(w[0][1])) if w else (-1,(-1,-1,0)),reverse=True)
    seen=set()
    # Reserve definitions before the 24-candidate cut, not after it. At most two
    # source pages; direct contrary evidence remains in the normal round robin.
    definition_reserves=[]
    for window in windows:
        definitions=[(item,s) for item,s in window if source_tier(item.model_dump())>=1 and is_definition(s)]
        if definitions:
            item,s=min(definitions,key=lambda pair:len(pair[1]))
            candidates.append((item,s));seen.add((item.url,s));definition_reserves.append((item.url,s))
            if len(definition_reserves)==2:break
    # Allocate relation-bearing passages across pages BEFORE background pages.
    # Preserve page diversity within each band and the existing hard budget.
    # Unknown forms have one band and keep their previous round-robin order.
    priorities=(4,3,2,1) if pair or conversion else (3,2,0)
    for priority in priorities:
        bands=[[(item,s) for item,s in w if (scope_priority[scope_role(s)] if pair or conversion
            else relation_role(s)['priority'])==priority] for w in windows]
        for rank in range(max((len(w) for w in bands),default=0)):
            for window in bands:
                if rank<len(window):
                    item,s=window[rank]
                    if (item.url,s) not in seen:
                        candidates.append((item,s)); seen.add((item.url,s))
                if len(candidates)>=24:
                    break
            if len(candidates)>=24:
                break
        if len(candidates)>=24:
            break
    audit={'method':'semantic-question-relevance-v1','candidates':len(candidates),
        'literal_subject_required':require_literal_subject,
        'selected':0,'selected_ids':[],'truth_judgment':False,'status':'no_candidates',
        'novelty_filter':{'method':'available-context-budget-v69','already_available_windows':already_available,
            'existing_evidence_discarded':False,'additional_selector_calls':0,'truth_judgment':False,
            'identity_policy':'display-context-identity-v76','match_samples':novelty_matches},
        'prefiltered':filtered,'candidate_budget':24,
        'preprocessing_policy':'verbatim-ui-and-structured-table-v23',
        'table_nli_auto_confirm':False,
        'ranking_policy':'relation-first-page-diverse-v75','eligible_page_count':len(windows),
        'classification_priority':'copied-requested-predicate-v45; relevance-only-not-truth',
        'nested_windows_deferred':sum(count for _,count in ranked_groups),
        'eligible_pool_size':len({(item.url,s) for w in windows for item,s in w}),
        'window_rejection_counts':window_rejections,'rejected_window_samples':rejected_samples}
    audit['budget_omitted']=max(0,audit['eligible_pool_size']-len(candidates))
    audit['relation_novelty']={'method':'requested-relation-gain-v77','background_extension_checks':background_checks,
        'samples':background_extensions,'truth_judgment':False,'changes_completion_policy':False,
        'known_evidence_preserved':True,'unknown_extensions_retained':True,'additional_selector_calls':0}
    audit['relation_budget']={'method':'copied-relation-budget-v75','truth_judgment':False,
        'changes_completion_policy':False,'additional_selector_calls':0,
        'eligible_by_role':{role:sum(relation_role(s)['role']==role for w in windows for _,s in w)
            for role in ('requested_relation','subject_classification_context','background','legacy_question_form')},
        'candidate_by_role':{role:sum(relation_role(s)['role']==role for _,s in candidates)
            for role in ('requested_relation','subject_classification_context','background','legacy_question_form')}}
    audit['definition_recall']={'method':'bounded-definition-recall-v59','candidate_reserved':len(definition_reserves),
        'selected':0,'trace_truncated':len(definition_trace)>=32,'truth_judgment':False,'changes_completion_policy':False,
        'windows':[{**row,'in_candidate_budget':(row['url'],row['text']) in seen} for row in definition_trace],
        'note':'적격 정의 문장의 후보 자리 확보이며 정답·검증 완료가 아닙니다.'}
    audit['candidate_manifest']=[{'id':i,'url':item.url,'title':item.title,'text':s,'search_scope_role':scope_role(s),
        'relevance_role':relation_role(s)['role']} for i,(item,s) in enumerate(candidates)]
    if comparison:
        audit['comparison_table_candidates']=[i for i,(_,s) in enumerate(candidates)
            if conditioned_comparison_table(comparison,s)]
    if not candidates:
        return [],audit
    selector_requirement={k:v for k,v in requirement.items() if k!='_known_source_context'}
    selector_requirement['_candidate_source_types']=[effective_source_type(item.model_dump()) for item,_ in candidates]
    novelty_context=known_context.selection_context([item.url for item,_ in candidates])
    if novelty_context['items']:selector_requirement['_known_source_context']=novelty_context
    audit['selector_novelty_context']={'method':'source-novelty-context-v76',
        'contexts':len(novelty_context['items']),'omitted':novelty_context['omitted'],
        'source_hashes':[text_hash(row['text']) for row in novelty_context['items']],
        'truth_judgment':False,'additional_selector_calls':0,'source_rewritten':False}
    try:
        ids=selector(question,selector_requirement,[s for _,s in candidates])
        valid=validate_selection({'selected_ids':ids},len(candidates))
        if not valid and ids != []:
            raise InvalidSelectionOutput()
        audit.update(status='selected' if valid else 'held',selected=len(valid),selected_ids=list(valid))
    except Exception as error:
        audit.update(status='failed',**safe_error_audit(error))
        return [],audit
    # When a model selects only untrusted web prose, don't discard all existing
    # source-typed definitions. Preserve up to two exact original contexts for
    # downstream verification/research, not as proof of the yes/no proposition.
    reserved=[]
    if valid and all(source_tier(candidates[i][0].model_dump())==0 for i in valid):
        seen_urls=set()
        for i,(item,s) in enumerate(candidates):
            if (source_tier(item.model_dump())>=1 and item.url not in seen_urls
                    and subject_definition_context(question,s)):
                reserved.append(i);seen_urls.add(item.url)
                if len(reserved)==2:break
    audit['model_selected_ids']=list(valid)
    audit['retained_definition_ids']=reserved
    audit['definition_retention_is_truth_judgment']=False
    valid=[*valid,*reserved]
    audit['definition_recall']['selected']=sum(is_definition(candidates[i][1]) and
        source_tier(candidates[i][0].model_dump())>=1 for i in valid)
    selected_keys={(candidates[i][0].url,candidates[i][1]) for i in valid}
    for row in audit['definition_recall']['windows']:
        row['selected_for_verification']=(row['url'],row['text']) in selected_keys
    audit.update(selected=len(valid),selected_ids=list(valid))
    # No generated/paraphrased sentence or invented URL can enter evidence.
    audit['language_policy']='original-window-only; explicit independent review flags retained'
    return [candidates[i][0].model_copy(update={'text':candidates[i][1],
        'requires_language_review':False}) for i in valid],audit


def assess_classification_coverage(question,answer,coverage,selector, *, all_planned=False):
    """Relevance supplements structural coverage; cannot mark truth verified."""
    from app.services.question_coverage import UNCERTAINTY, ATTRIBUTES
    import re
    for check in coverage['checks']:
        if (check.get('attribute')!='planned_fact' if all_planned else check.get('plan_kind')!='classification') or check['status']=='abstained':
            continue
        sentences=[s for s in split_atomic_claims(answer,200)
            if (all_planned or literal_subject(check['subject'],s)) and not re.search(UNCERTAINTY,s)]
        sentences=sentences[:24]
        audit={'method':'semantic-question-relevance-v1','truth_judgment':False}
        try:
            ids=validate_selection({'selected_ids':selector(question,check,sentences)},len(sentences)) if sentences else []
            audit.update(status='selected' if ids else 'held',selected=len(ids))
        except Exception as error:
            ids=[]; audit.update(status='failed',error_type=type(error).__name__)
        if check.get('universal_question'):
            audit['scope_policy']='질문 전체의 범위에 대한 의미 선택; 특정 부정 단어 유무는 의미적 증명이 아님'
        check.update(status='answered' if ids else 'missing',matched_text=sentences[ids[0]] if ids else '',semantic_relevance=audit)
    statuses={c['status'] for c in coverage['checks']}
    coverage['status']='unassessed' if not statuses else 'answered' if statuses=={'answered'} else 'partial' if 'answered' in statuses else 'abstained' if 'abstained' in statuses else 'missing'
    if statuses:
        coverage['issues']=[f"{c['subject']} · {ATTRIBUTES[c['attribute']][1]}: " +
            ('확인 불가·불확실 표현이 남았습니다.' if c['status']=='abstained' else '질문 범위에 직접 답하는 문장이 없습니다.')
            for c in coverage['checks'] if c['status']!='answered']
    return coverage
