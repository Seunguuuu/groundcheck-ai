"""Reuse identical successful provider inputs within a single graph run."""
from copy import deepcopy
import json

from app.schemas import ExternalEvidence
from app.services.evidence_trace import text_hash
from app.services.web_retrieval import WebSearchResult


_PREFIX='question:provider-input-v132:'


def repeated_provider_input(cache,query,limit,search,*,skip_urls=()):
    # Exact question text plus the complete provider input; do not conflate
    # alternative source constraints or quoted/similar-looking queries.
    key=_PREFIX+text_hash(json.dumps([query,limit,list(skip_urls)],ensure_ascii=False))
    entry=cache.get(key)
    if isinstance(entry,dict):
        return WebSearchResult(items=[ExternalEvidence.model_validate(i) for i in entry['items']],
            diagnostics={**deepcopy(entry['diagnostics']),'reused_provider_input':True})
    result=search(query,top_k_per_source=limit,**({'skip_tavily_urls':skip_urls} if skip_urls else {}))
    details=getattr(result,'diagnostics',None) or {}
    providers=(details.get('providers') or {}).values()
    if (not result.error and not details.get('source_errors') and
            not any(r.get('outcome') in {'failed','partial_success'} or r.get('circuit_open') or r.get('http_status') for r in providers)
            and len(result.items)<=24 and sum(len(p.text) for p in result.items)<=100_000
            and sum(k.startswith(_PREFIX) for k in cache)<12):
        cache[key]={'items':[p.model_dump() for p in result.items],'diagnostics':deepcopy(details)}
    return result
