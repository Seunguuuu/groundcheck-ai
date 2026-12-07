from types import SimpleNamespace

from app.graph import VerificationGraph
from app.schemas import Evidence, ExternalEvidence
from app.services.question_search_receipts import repeated_provider_input
from app.services.web_retrieval import WebSearchResult


def test_same_success_reused_but_new_query_or_filters_run():
    calls=[]; cache={}
    def provider(query,**kwargs):
        calls.append((query,kwargs))
        return WebSearchResult(items=[ExternalEvidence(title='Evidence',url='https://example.org/x',text='Original text.',score=.85)],
                               diagnostics={'providers':{'tavily':{'outcome':'success'}}})
    first=repeated_provider_input(cache,'표준 원문',3,provider)
    first.diagnostics['providers'].clear()
    reused=repeated_provider_input(cache,'표준 원문',3,provider)
    assert reused.diagnostics['reused_provider_input'] and 'tavily' in reused.diagnostics['providers']
    repeated_provider_input(cache,'표준 원문',3,provider,skip_urls=('https://example.org/x',))
    repeated_provider_input(cache,'다른 원문',3,provider)
    assert len(calls)==3


def test_no_cache_for_provider_error_or_partial_failure():
    cache={}
    for response in [WebSearchResult(items=[],error='timeout'),WebSearchResult(items=[],diagnostics={'source_errors':['tavily:429']})]:
        assert repeated_provider_input(cache,'query',1,lambda *a,**k:response) is response
        assert not cache


def setup_repair(reuse,new=False,*,with_old=True):
    graph=VerificationGraph.__new__(VerificationGraph)
    old=Evidence(id='old',text='공공기관이 2020년에 시설을 개관했다.',source='기관 원문',
                 source_url='https://example.go.kr/a',source_type='government',score=.9).model_dump()
    evidence=[old] if with_old else []
    fresh=evidence.copy()
    if new:fresh.append({**old,'id':'new','source_url':'https://example.go.kr/b','text':'2021년에 새 전시실 운영을 시작했다.'})
    graph._retrieve_question_evidence=lambda state:{'question_evidence':fresh,'question_retrieval':[
        {'query':'같은 검색','status':'ready' if fresh else 'insufficient','selected':len(fresh),
         'search_diagnostics':{'reused_provider_input':reuse}}]}
    responses=[]
    def generate(*args):responses.append(args);return '다시 작성한 답변입니다.'
    graph.llm=SimpleNamespace(generate=generate)
    state={'question':'시설이 언제 개관했나요?','answer':'기존 답변입니다.',
           'question_evidence':evidence,'question_retrieval':[],'verdicts':[]}
    return graph,state,responses


def test_reused_search_with_no_material_change_does_not_regenerate():
    for has_evidence in (False,True):
        graph,state,calls=setup_repair(True,with_old=has_evidence)
        result=graph._repair(state)
        assert not calls and result['answer']==state['answer']
        assert result['repair_history'][-1]['regeneration_skipped']=='reused_search_and_unchanged_evidence'


def test_new_selection_fresh_search_and_actual_refutation_can_still_regenerate():
    for reused,new,refuted in ((True,True,False),(False,False,False),(True,False,True)):
        graph,state,calls=setup_repair(reused,new)
        if refuted:state['verdicts']=[{'label':'refuted'}]
        result=graph._repair(state)
        assert len(calls)==1 and result['repair_history'][-1]['generated']
