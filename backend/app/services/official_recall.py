"""One optional first-pass search; keep foreign originals out of automatic NLI."""
import re

from app.services.completion_policy import evidence_quality_reason, primary_body
from app.services.reference_sources import needs_language_review
from app.services.official_review_rank import review_rank
from app.services.search_discovery import validate_discovery_queries
from app.services.tavily_search import OFFICIAL_RECALL_SUFFIX, is_official_review_url, search_tavily
from app.services.web_corroboration import stable_public_question
from app.services.causal_scope import foreign_causal_review, proposed_cause
from app.services.publisher_document import read_registered_clause
from app.services.sport_rules_scope import sport_names,rule_topic,focused_query,bound_title
from app.services.official_clause import (official_window,standard_binding,standard_catalog_entry,standard_id,constrained_standard,requested_scope,
    scoped_search_query,publisher_bound_query)


def _publisher_scope_query(question, requirement, base):
    alternatives=validate_discovery_queries(question,requirement.get('discovery_queries',[]))
    english=next((s for s in alternatives if re.fullmatch(r"[A-Za-z0-9 &'().,-]+",s)),None)
    chosen=publisher_bound_query(question,english or (alternatives[0] if alternatives else base))
    if not 3<=len(chosen.strip())<=200 or re.search(r'https?://|www\.|[\r\n@<>]',chosen,re.I):
        return None
    if english and re.search(r'현행|규정|규칙|경기|듀스',question):
        chosen=re.sub(r'\s+(?:official\s+)?rules?\s*$', '', chosen, flags=re.I)+' official rules'
    return scoped_search_query(question,chosen)


def recall_query(question, requirement, base, search):
    diagnostics=getattr(search,'diagnostics',{}) or {}
    tavily=(diagnostics.get('providers') or {}).get('tavily') or {}
    if (not stable_public_question(question) or type(tavily.get('search_candidates')) is not int
            or tavily.get('http_status') or tavily.get('circuit_open') or tavily.get('outcome')=='failed'):
        return None
    standard=standard_id(question)
    if not standard and (requirement.get('attribute') in {'general',None} or not requirement.get('subject')):
        return None
    sports=sport_names(question)
    if sports and rule_topic(question):
        # Don't let a translated synonym or a proposed score change the search scope.
        if len(sports)!=1:return None
        query=focused_query(question,next(iter(sports)))
        for item in search.items:
            context=bound_title(query,item.url,item.title)
            if (item.content_kind=='body' and context is not None and
                    not evidence_quality_reason(item.text,item.url,'body',item.title) and
                    review_rank(query,context,item.text) is not None):
                # Still send via the already bounded, review-only official route
                # if this document would not otherwise reach the reviewer.
                if primary_body(item.model_dump()) and not needs_language_review(question,item.text):
                    return None
        return query
    if not standard and (not tavily['search_candidates'] or any(primary_body(item.model_dump()) for item in search.items)):
        return None
    return _publisher_scope_query(question,requirement,base)


def publisher_clause_receipts(question, query, items):
    """Keep the whole issuer clause as an original, before generic selection."""
    if not constrained_standard(question):return []
    scoped=scoped_search_query(question,query)
    exact={}
    for item in items[:72]:
        if (item.content_kind!='body' or not standard_binding(scoped,item.url,item.title)
                or evidence_quality_reason(item.text,item.url,'body',item.title)):
            continue
        if not (window:=official_window(scoped,item.url,item.title,item.text,question=question)):continue
        exact.setdefault(window,{'url':item.url,'title':item.title,'text':window,
            'verified_publisher_clause':True,'status':'needs_language_review' if needs_language_review(question,window)
            else 'needs_source_review','used_for_nli':False})
    return list(exact.values())[:3]


def causal_review_receipts(question, items):
    if not proposed_cause(question):return []
    qualified={}
    for candidate in items[:72]:
        if receipt:=foreign_causal_review(question,candidate.model_dump()):
            qualified.setdefault(receipt['url'],receipt)
    return list(qualified.values())[:2]


def retained_publisher_clause(state):
    """Return only an exact issuer receipt still bound to retained original evidence."""
    from app.schemas import ExternalEvidence
    question=state.get('question','')
    if state.get('document_text') or state.get('refusal_reason') or not constrained_standard(question):
        return None
    rows=state.get('question_retrieval',[])
    if any(r.get('status')=='conflict' or r.get('comparison_uncertain') for r in rows):return None
    matches={}
    for row in rows:
        for review in row.get('foreign_official_candidates',[]):
            if not review.get('verified_publisher_clause'):continue
            link=review['url']; text=review['text']
            for evidence in state.get('question_evidence',[]):
                if evidence.get('source_url')!=link or evidence.get('text')!=text:continue
                query=review.get('publisher_query') or row['query']
                proof=publisher_clause_receipts(question,query,[ExternalEvidence(url=link, title=review['title'],
                    text=text,score=.5,source_type='web',content_kind='body')])
                if any(item['text']==text for item in proof):
                    matches.setdefault(text,evidence)
    return next(iter(matches.values())) if len(matches)==1 else None


def recover_after_initial_search(question, requirement, base, search, first_party=()):
    """Prefer one fixed, free issuer read over a second search for an explicit edition.

    The graph owns the per-job attempt guard. Existing matching full clauses
    need no further recovery. An unresolved direct read may fall through to the
    existing optional search, but must not cause a second direct fetch.
    """
    if first_party:return None
    direct=None
    if (stable_public_question(question) and constrained_standard(question) and standard_catalog_entry(question)
            and (query:=_publisher_scope_query(question,requirement,base))):
        exact,direct=read_registered_clause(question,query)
        matching_body=any(item.content_kind=='body' and standard_binding(query,item.url,item.title)
                          for item in search.items[:72])
        direct={**direct,'trigger':'canonical_clause_missing' if matching_body else 'canonical_absent'}
        if exact:
            return [],[{**exact,'publisher_query':query}],{
                'query':query,'status':'body_recovered','method':'official-primary-recall-v115',
                'tavily':{},'publisher_direct':direct,'retained_review_windows':1,'eligible_windows':0,
                'truth_judgment':False,'clause_scope':{**requested_scope(question),
                    'rejected_windows':0,'matched_windows':1,'selection_uses_proposed_value':False}}
    if official_query:=recall_query(question,requirement,base,search):
        usable,review,audit=recover_official_windows(question,official_query,allow_publisher_direct=direct is None)
        if direct:audit={**audit,'publisher_direct':direct}
        return usable,review,audit
    if direct:
        return [],[],{'query':query,'status':'no_body','method':'official-primary-recall-v115',
            'tavily':{},'publisher_direct':direct,'retained_review_windows':0,'eligible_windows':0,
            'truth_judgment':False,'clause_scope':{**requested_scope(question),
                'rejected_windows':0,'matched_windows':0,'selection_uses_proposed_value':False}}
    return None


def recover_official_windows(question, query, *, allow_publisher_direct=True):
    result=search_tavily(query+OFFICIAL_RECALL_SUFFIX,top_k=3)
    usable=[]; review={}; scope_rejected=0
    strict=constrained_standard(question)
    for item in result.items:
        row=item.model_dump()
        if (item.content_kind!='body' or not is_official_review_url(item.url)
                or evidence_quality_reason(item.text,item.url,'body',item.title)):
            continue
        context=bound_title(query,item.url,item.title)
        if context is None:
            continue
        window=official_window(query,item.url,item.title,item.text,question=question)
        if strict and not window:scope_rejected+=1
        if (not strict or window) and primary_body(row) and not (item.requires_language_review or needs_language_review(question,item.text)):
            usable.append(item.model_copy(update={'text':window}) if window else item)
            continue
        rank=4 if window else review_rank(query,context,item.text)
        if rank is None:
            continue
        if item.url not in review or rank>review[item.url][0]:
            review[item.url]=(rank,{'url':item.url,'title':item.title,'text':window or item.text,
                **({'verified_publisher_clause':True} if window else {}),
                'status':'needs_language_review' if needs_language_review(question,item.text) else 'needs_source_review',
                'used_for_nli':False})
    diagnostics=result.diagnostics
    direct=None
    if (allow_publisher_direct and strict and not usable and not any(row[1].get('verified_publisher_clause') for row in review.values())
            and diagnostics.get('canonical_urls_with_body') and not diagnostics.get('canonical_urls_with_matching_clause')):
        # Tavily can return a canonical page without its numbered heading.
        # Read only the existing registered publisher URL, once, without a
        # second billed query or a cross-language automatic verdict.
        exact,direct=read_registered_clause(question,query)
        if exact:
            review={url:value for url,value in review.items() if url.rstrip('/')!=exact['url'].rstrip('/')}
            review[exact['url']]=(5,exact)
    causal_rows=causal_review_receipts(question,result.items) if not strict else []
    typed_urls={r['url'] for r in causal_rows}
    review_rows=[*causal_rows,*(x[1] for x in sorted(review.values(),key=lambda row:row[0],reverse=True)
                               if x[1]['url'] not in typed_urls)][:3]
    audit={'query':query,'status':'search_error' if result.error else 'body_recovered' if result.items else 'no_body',
        'method':'official-primary-recall-v115','tavily':diagnostics,'retained_review_windows':len(review_rows),
        'eligible_windows':len(usable),'truth_judgment':False}
    if direct:audit['publisher_direct']=direct
    if strict:
        audit['clause_scope']={**requested_scope(question),'rejected_windows':scope_rejected,
            'matched_windows':sum(bool(r.get('verified_publisher_clause')) for r in review_rows)+len(usable),
            'selection_uses_proposed_value':False}
    return usable,review_rows,audit
