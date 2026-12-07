from app.services import tavily_search
from app.services.comparative_scope import pair_comparison_relation, pair_comparison_search, pair_comparison_spec, primary_pair_query
from app.services.question_planning import exact_relation_plan
from app.services.search_quality import copied_passage_role


def test_explicit_comparison_basis_is_never_changed_across_search_phases():
    q='목성은 토성보다 적도 지름이 작다.'
    spec=pair_comparison_spec(q)
    req=exact_relation_plan(q)[0]
    for phase in ('initial','research','repair'):
        row=pair_comparison_search(q,req,phase)
        assert row['discovery_basis']==row['question_basis']=='적도'
        assert all(value in row['query'] for value in ('목성','토성','적도'))
        assert '작다' not in row['query']
    assert primary_pair_query(spec)=='Jupiter Saturn equatorial diameter data comparison table'
    assert primary_pair_query(pair_comparison_spec('가람 행성은 누리 행성보다 극 지름이 작다.'))=='가람 행성 누리 행성 극 지름 비교표'
    assert pair_comparison_relation(spec,'토성은 목성보다 평균 지름이 작다.') is None
    assert pair_comparison_relation(spec,'토성은 목성보다 적도 지름이 작다.')=='refuted'


def test_discovery_basis_does_not_redefine_unspecified_proposition():
    q='목성은 토성보다 지름이 작다.'
    spec=pair_comparison_spec(q)
    assert 'basis' not in spec
    assert primary_pair_query(spec)=='Jupiter Saturn mean diameter data comparison table'
    assert pair_comparison_relation(spec,'토성은 목성보다 평균 지름이 작다.') is None
    assert copied_passage_role(spec,None,'토성은 목성보다 평균 지름이 작다.')!='direct'


def test_trusted_primary_search_filters_wikipedia_even_if_returned(monkeypatch):
    calls=[]
    monkeypatch.setattr(tavily_search,'public_host',lambda host:True)
    def post(endpoint,payload):
        calls.append((endpoint,payload))
        if endpoint=='search':
            assert payload['query']=='Jupiter Saturn mean diameter data'
            assert 'nasa.gov' in payload['include_domains'] and 'wikipedia.org' not in payload['include_domains']
            return {'results':[
                {'url':'https://en.wikipedia.org/wiki/Jupiter','title':'Jupiter Saturn mean diameter','score':.99},
                {'url':'https://nasa.gov/example','title':'Jupiter Saturn mean diameter','score':.9},
            ]}
        assert payload['urls']==['https://nasa.gov/example']
        return {}
    monkeypatch.setattr(tavily_search,'_post',post)
    r=tavily_search._search_network('Jupiter Saturn mean diameter data 기관 원문',3,(),'basic',3)
    assert len(calls)==2 and r.diagnostics['discovery_profile']=='primary-publisher-retry'
