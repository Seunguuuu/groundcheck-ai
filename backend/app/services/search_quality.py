"""Search routing and passage diagnostics; never establish a factual verdict."""
import re

from app.services.completion_policy import primary_body, source_tier
from app.services.web_corroboration import stable_public_question


def exact_original_window(question, text):
    from app.services.comparative_scope import pair_comparison_spec, pair_comparison_relation
    from app.services.unit_conversion import unit_conversion_spec, unit_conversion_relation
    if pair:=pair_comparison_spec(question):
        return pair_comparison_relation(pair,text) is not None
    if conversion:=unit_conversion_spec(question):
        return unit_conversion_relation(conversion,text) is not None
    return False


def copied_passage_role(pair, conversion, text):
    """Rank copied requested attributes before background; do not infer truth."""
    from app.services.comparative_scope import pair_comparison_relation, basis_in_scope
    from app.services.unit_conversion import unit_conversion_relation, unit_discovery_role
    from app.services.question_planning import literal_subject
    from app.services.nli_input import plain_inline
    from app.services.passage_quality import valid_markdown_table
    if conversion:
        return 'direct' if unit_conversion_relation(conversion,text) else unit_discovery_role(conversion,text)
    if not pair:
        return 'not_applicable'
    if pair_comparison_relation(pair,text):
        return 'direct'
    plain,_=plain_inline(text)
    if not basis_in_scope(pair,plain):
        return 'off_scope'
    property_pattern={'지름':r'지름|직경|\bdiameters?\b','면적':r'면적|\b(?:surface\s+)?area\b'}[pair['property']]
    names=[pair['subject'],pair['reference']]
    if valid_markdown_table(text):
        rows=[[c.strip() for c in line.strip()[1:-1].split('|')] for line in plain.splitlines() if line.strip()]
        # Either entities are table columns and the property is a row label,
        # or the property is a column and entities are first-column row labels.
        has=lambda name, cells:any(literal_subject(name,c) for c in cells)
        prop=lambda cells:any(re.search(property_pattern,c,re.I) for c in cells)
        by_column=all(has(n,rows[0][1:]) for n in names) and prop([r[0] for r in rows[2:]])
        by_row=prop(rows[0][1:]) and all(has(n,[r[0] for r in rows[2:]]) for n in names)
        return 'scoped_table' if by_column or by_row else 'off_scope'
    if not re.search(property_pattern,plain,re.I):
        return 'off_scope'
    hits=sum(literal_subject(n,plain) for n in names)
    return 'same_scope' if hits==2 else 'one_operand' if hits==1 else 'off_scope'


def primary_origin_retry(state):
    """Spend the existing research slot once on a primary publisher."""
    if (state.get('document_text') or state.get('research_attempts') or state.get('iteration',0)
            or state.get('claims_truncated') or state.get('refusal_reason')
            or state.get('web_leads_truncated')):
        return None
    question=state.get('question','')
    if not question or not stable_public_question(question):
        return None
    existing=state.get('question_evidence',[])
    rows=state.get('question_retrieval',[])
    if any(r.get('status') in {'conflict','planning_error','selection_error','search_error'}
           or r.get('comparison_uncertain') or r.get('infrastructure_blocked') for r in rows):
        return None
    verdicts=state.get('verdicts',[])
    if any(v.get('verification_method')=='conflicting_evidence' for v in verdicts):
        return None
    intents=state.get('question_intents',[])
    if len(intents)!=1:
        return None
    from app.services.search_discovery import intent_identity
    identity=intent_identity(intents[0])
    blocked=not verdicts and not existing and state.get('generation_blocked') and any(
        row.get('status')=='source_policy_blocked' and row.get('intent_key')==identity for row in rows)
    provisional=bool(verdicts and existing and state.get('provisional_evidence') and not state.get('generation_blocked'))
    from app.services.causal_scope import proposed_cause, causal_evidence_role
    if (existing and verdicts and not state.get('generation_blocked')
            and intents[0].get('plan_kind')=='relation' and (scope:=proposed_cause(question))):
        audit=(state.get('answer_coverage') or {}).get('polarity_audit') or {}
        if (intents[0].get('subject') not in {scope['effect'],scope['cause']}
                or audit.get('status')!='unconfirmed' or audit.get('requires_review') is not True
                or (audit.get('causal_scope') or {}).get('source_has_opposing_statements')):
            return None
        direct={'direct_support','direct_refutation'}
        roles=[(source_tier(e),causal_evidence_role(scope,e['text'])) for e in existing]
        if (any(role=='opposing_causal_statements' for _,role in roles)
                or {role for _,role in roles}>=direct
                or any(tier>=1 and role in direct for tier,role in roles)):
            return None
        query=f'"{scope["effect"]}" "{scope["cause"]}" 원인 여부 공식 원문'
        if any(row.get('query')==query for key in ('question_retrieval','supplemental_research')
               for row in state.get(key,[])):
            return None
        return {**intents[0],'query':query,'primary_origin_retry':True,'primary_origin_trigger':'causal_direct_origin',
            'causal_search':{'method':'causal-primary-body-v139','role':'proposed_cause_comparison',
                             'search_is_evidence':False}}
    if any(source_tier(e)>=1 for e in existing) or not (blocked or provisional):
        return None
    if intents[0].get('method')!='exact-relation-metadata-v103':
        return None
    from app.services.comparative_scope import pair_comparison_spec, primary_pair_query
    from app.services.unit_conversion import unit_conversion_spec
    if pair:=pair_comparison_spec(question):
        query=primary_pair_query(pair)
    elif conversion:=unit_conversion_spec(question):
        from app.services.standards_review import UNIT_TERMS
        query=' '.join([*(UNIT_TERMS[u] for u in conversion['units']),'SI volume unit definition standard'])
    else:
        return None
    query+=' 기관 원문'
    if any(row.get('query')==query for key in ('question_retrieval','supplemental_research') for row in state.get(key,[])):
        return None
    return {**intents[0],'query':query,'primary_origin_retry':True,
            'primary_origin_trigger':'source_policy_blocked' if blocked else 'provisional_only'}


def search_stage_counts(search, selection, review, adopted):
    """One audit row per intent. Do not count references as verified evidence."""
    audit=(getattr(search,'diagnostics',{}) or {}).get('providers',{}).get('tavily',{})
    counts=selection or {}
    primary=[item for item in search.items if primary_body(item.model_dump())]
    selected=audit.get('selected_sources')
    return {'method':'search-stage-counts-v108',
            'tavily_primary_pages_found':audit.get('primary_pages_found'),
            'tavily_urls_sent_to_extract':len(audit['allowed_urls']) if audit.get('extract_requests') and 'allowed_urls' in audit else
                0 if audit.get('search_candidates') is not None else None,
            'tavily_primary_pages_with_body':audit.get('primary_pages_with_body'),
            'tavily_below_default_urls':sum(bool(row.get('below_default_relevance')) for row in selected) if isinstance(selected,list) else None,
            'tavily_heading_only_urls':sum(bool(row.get('heading_only_slot')) for row in selected) if isinstance(selected,list) else None,
            'tavily_focused_scope_rejections':audit.get('focused_scope_rejections'),
            'primary_body_pages':len({item.url for item in primary}),
            'primary_body_passages':len(primary),
            'scope_eligible_windows':counts.get('eligible_pool_size'),
            'review_only_windows':len(review),
            'review_scope_matched':sum((row.get('comparison_scope') or {}).get('status') in {
                'comparable_basis_and_unit','unit_pair_and_base_quantity'} for row in review),
            'adopted_windows':len(adopted),'truth_judgment':False}
