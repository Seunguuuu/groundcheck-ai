"""Provider availability is separate from relevance, source trust and truth."""
import re


def previous_tavily_extract_failures(rows, intent_key):
    """Carry only explicit extraction failures for this requirement in this run."""
    urls=[]
    for row in rows:
        if row.get('intent_key')!=intent_key:
            continue
        diagnostics=row.get('search_diagnostics') or row.get('diagnostics') or {}
        info=diagnostics.get('providers',{}).get('tavily',{})
        seen=info.get('allowed_urls',[])
        for url in info.get('failed_urls',[]):
            if isinstance(url,str) and url in seen and url not in urls:
                urls.append(url)
    return tuple(urls[:6])


def availability(search, selected):
    from app.services.passage_quality import has_explanatory_body
    diagnostics=getattr(search,'diagnostics',{}) or {}
    errors=diagnostics.get('source_errors',[])
    active=set(diagnostics.get('active_providers',[]))
    failed={e.split(':',1)[0] for e in errors}
    bodies=sum(getattr(item,'content_kind','body') in {'body','abstract'} for item in search.items)
    explanatory=sum(getattr(item,'content_kind','body') in {'body','abstract'} and has_explanatory_body(item.text) for item in search.items)
    primary_blocked=any(re.match(r'tavily:HTTP (?:400|401|402|403|422|429|432|433)$',e) for e in errors)
    all_failed=bool(active) and active<=failed and not bodies
    unknown_failure=not active and not errors and bool(search.error) and not bodies
    blocked=not selected and (primary_blocked or all_failed or unknown_failure)
    return {'status':'partial_success' if errors and (bodies or selected) else
            'unavailable' if blocked else 'provider_errors' if errors else 'success',
        'body_passages':bodies,'source_errors':errors,'blocking':bool(blocked),
        'explanatory_body_passages':explanatory,
        'explanatory_body_missing':not bool(explanatory or selected),
        'usable_body_missing':not bool(bodies or selected),
        'returned_metadata_only':bool(search.items) and not bodies,
        'note':'제공자 가용성 감사이며 질문 관련성·출처 신뢰도·사실 판정이 아님'}


def overlapping_same_source(left,right):
    url=left.get('source_url')
    a,b=left['text'].strip(),right['text'].strip()
    return bool(url and url==right.get('source_url') and a and b
                and (a==b or min(len(a),len(b))>=30 and (a in b or b in a)))


def reconcile_retained(rows, previous_rows, context):
    """Only previously accepted IDs for the SAME requirement may repair status."""
    ids={e['id'] for e in context}
    key=lambda q:q.removesuffix(' 공식 원문').strip()
    for row in rows:
        if row.get('status') in {'conflict','planning_error','selection_error'}:continue
        prior=[p for p in previous_rows if
            (p.get('intent_key')==row.get('intent_key') if p.get('intent_key') and row.get('intent_key') else
             key(p.get('query',''))==key(row.get('query','')))]
        retained={i for p in prior for i in p.get('selected_evidence_ids',[]) if i in ids}
        if retained and not row.get('selected'):
            row.update(status='ready',selected=len(retained),selected_evidence_ids=sorted(retained),
                infrastructure_blocked=False,retained_evidence_ids=sorted(retained),
                comparison_uncertain=any(p.get('comparison_uncertain') for p in prior),
                retained_source_comparisons=[c for p in prior for c in p.get('comparisons',[])],
                note='같은 요구 항목에서 앞서 승인된 원문 유지; 제공자 오류 감사는 보존')
            row['availability']={**row.get('availability',{}),'status':'partial_success','blocking':False}
    return rows
