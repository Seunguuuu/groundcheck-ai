"""Approved two search-only transport probes. No LLM/extraction/inference."""
import json
import os
from urllib.error import HTTPError
from app.services.tavily_search import _post,OFFICIAL,ACADEMIC,ENCYCLOPEDIA

if os.getenv('LIVE_SEARCH_PROBE_APPROVED')!='2':raise RuntimeError('Explicit two-search approval required')
suffixes={'go.kr','gov','gov.uk','gov.au','ac.kr','edu','ac.uk'}
old=[('*.'+d if d in suffixes else d) for d in (*OFFICIAL,*ACADEMIC,*ENCYCLOPEDIA)]
new=list(dict.fromkeys(d for d in (*OFFICIAL,*ACADEMIC,*ENCYCLOPEDIA) if d not in suffixes))
for name,domains in [('original_wildcard_filter',old),('concrete_domain_filter',new)]:
    payload={'query':'버섯 분류 공식 원문','topic':'general','search_depth':'basic','max_results':3,
        'include_answer':False,'include_raw_content':False,'include_usage':True,'auto_parameters':False,
        'include_domains':domains}
    print(json.dumps({'event':'start','probe':name,'domain_count':len(domains)},ensure_ascii=False),flush=True)
    try:
        result=_post('search',payload)
        usage=result.get('usage',{})
        print(json.dumps({'event':'result','probe':name,'http_status':200,
            'results':len(result.get('results',[])),'reported_credits':usage.get('credits'),
            'search_only':True,'extraction_calls':0,'llm_calls':0},ensure_ascii=False),flush=True)
    except HTTPError as error:
        # Return only known public domain tokens, never arbitrary error text/keys.
        body=error.read(4096).decode('utf-8',errors='replace')
        print(json.dumps({'event':'result','probe':name,'http_status':error.code,
            'domain_validation_mentioned':any(s in body.lower() for s in ['invalid domain','include_domains','wildcard']),
            'mentioned_public_domains':[d for d in domains if d in body],
            'search_only':True,'extraction_calls':0,'llm_calls':0},ensure_ascii=False),flush=True)
    except Exception as error:
        print(json.dumps({'event':'result','probe':name,'transport_error_type':type(error).__name__,
            'search_only':True,'extraction_calls':0,'llm_calls':0}),flush=True)
