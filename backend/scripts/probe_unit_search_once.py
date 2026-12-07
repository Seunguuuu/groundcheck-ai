"""One Tavily Basic search; raw bodies returned in that response are replayed locally."""
import argparse
import json
from urllib.error import HTTPError, URLError

from app.services import tavily_search as tavily
from app.services.evidence_pipeline import evidence_pipeline
from app.services.standards_review import UNIT_TERMS
from app.services.structured_adoption import choose_structured_original
from app.services.unit_conversion import unit_conversion_spec
from app.version import PIPELINE_VERSION


def probe(question, post=None):
    spec=unit_conversion_spec(question)
    if not spec:
        raise ValueError('Expected a supported exact volume conversion statement')
    provider_query=' '.join([*(UNIT_TERMS[u] for u in spec['units']),'SI volume unit definition standard'])
    query=provider_query+' 기관 원문'
    post=post or tavily._post
    # No retries and no separate paid extraction. Only the same response's
    # raw content can enter the candidate replay, never its snippets/answer.
    try:
        data=post('search',{'query':provider_query,'search_depth':'basic','topic':'general',
            'include_domains':tavily.trusted_discovery_domains(primary_only=True),'max_results':10,
            'include_raw_content':'markdown','include_answer':False,'auto_parameters':False,'include_usage':True})
    except (HTTPError,URLError,ValueError,TimeoutError) as error:
        return {'version':PIPELINE_VERSION,'paid_requests_attempted':1,'error':type(error).__name__,
                'http_status':getattr(error,'code',None),'auto_retry':False}
    rows=data.get('results',[])
    selected,rejected,_=tavily.select_candidates(rows,query,3,trusted_only=True,primary_only=True)
    bodies=tavily.parse_bodies(data,selected,query,3)
    original=choose_structured_original(question,bodies)
    report={'query':query,'status':'structured_original_adopted' if original else 'no_eligible_original',
        'availability':{'body_passages':len(bodies)},'selected':int(bool(original)),
        'search_diagnostics':{'providers':{'tavily':{'search_candidates':len(rows)}}}}
    state={'status':'no_claims','answer':'','question':question,'answer_coverage':{'retrieval':[report]}}
    if original:
        from app.graph import VerificationGraph
        graph=VerificationGraph.__new__(VerificationGraph)   # No paid clients or NLI load.
        state.update(answer=original['answer'],status='needs_review',structured_original_answer=original,
                     question_evidence=[original['evidence']],question_retrieval=[report])
        state.update(graph._verify(state))
    return {'version':PIPELINE_VERSION,'paid_requests_attempted':1,'paid_extract_calls':0,
            'gemini_calls':0,'reported_credits':tavily._credits(data),'request_id':data.get('request_id'),
            'query':provider_query,'selected_urls':list(selected),'url_rejections':len(rejected),
            'body_pages':len({item.url for item in bodies}),'evidence_adopted':bool(original),
            'answer':original['answer'] if original else None,
            'source_url':original['evidence']['source_url'] if original else None,
            'pipeline':evidence_pipeline(state),'mode':'single-search-raw-body-local-replay'}


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument('question')
    cli.add_argument('--execute-paid-once',action='store_true',required=True)
    args=cli.parse_args()
    if not tavily.settings.tavily_enabled or not tavily.settings.tavily_api_key:
        cli.error('Tavily is not configured')
    print(json.dumps(probe(args.question),ensure_ascii=True))


if __name__=='__main__':
    main()
