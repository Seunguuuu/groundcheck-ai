from app.services import tavily_search as search


PAIR='Jupiter Saturn equatorial diameter data comparison table 기관 원문'
UNIT='cubic metre litre SI volume unit definition standard 기관 원문'


def item(domain,path,title,summary='',score=0):
    return {'url':f'https://{domain}/{path}','title':title,'content':summary,'score':score}


def pick(monkeypatch,rows,query=PAIR,limit=3,**kwargs):
    monkeypatch.setattr(search,'public_host',lambda _:True)
    return search.select_candidates(rows,query,limit,**({'primary_only':True}|kwargs))


def test_lower_threshold_only_applies_to_scoped_institutional_urls(monkeypatch):
    monkeypatch.setattr(search,'relevance_score',lambda *a:.03)
    eligible=item('science.nasa.gov','focused','Jupiter Saturn equatorial diameter',score=.21)
    unknown=item('example.org','unsupported','Jupiter Saturn equatorial diameter',score=.21)
    irrelevant=item('usgs.gov','irrelevant','River Basin Assessment',score=.21)
    rows=[unknown,irrelevant,eligible]
    selected,rejected,details=pick(monkeypatch,rows)
    assert list(selected)==[eligible['url']]
    assert details[0]['below_default_relevance'] and not details[0]['heading_only_slot']
    assert len(rejected)==2
    assert not pick(monkeypatch,rows,query='unrecognized topic 기관 원문')[0]
    assert not pick(monkeypatch,rows,primary_only=False)[0]


def test_direct_scope_outranks_general_institution_and_wrong_basis(monkeypatch):
    generic=item('astro.kasi.re.kr','about','Jupiter Saturn planet size',score=.99)
    wrong=item('ssd.jpl.nasa.gov','mean','Jupiter Saturn fact sheet','Mean diameter.',.99)
    direct=item('science.nasa.gov','matching','Jupiter Saturn orbital data','Equatorial diameter.',.4)
    selected,_,details=pick(monkeypatch,[generic,wrong,direct],limit=1)
    assert list(selected)==[direct['url']]
    assert details[0]['focused_scope_rank']==4


def test_one_thin_table_heading_can_use_a_slot_but_does_not_displace_best(monkeypatch):
    direct=item('science.nasa.gov','p','Jupiter Saturn equatorial diameter',score=.9)
    second=item('astro.kasi.re.kr','p','Jupiter Saturn diameter',score=.8)
    reserve=item('ssd.jpl.nasa.gov','sheet','Planetary Fact Sheet')
    extra=item('nssdc.gsfc.nasa.gov','sheet','Physical Parameters')
    rows=[direct,second,reserve,extra]
    selected,_,details=pick(monkeypatch,rows,limit=3)
    assert list(selected)[:2]==[direct['url'],second['url']]
    assert len(selected)==3 and sum(d['heading_only_slot'] for d in details)==1
    assert list(pick(monkeypatch,rows,limit=1)[0])==[direct['url']]
    assert len(pick(monkeypatch,[reserve,extra],limit=3)[0])==1


def test_standard_matches_textual_units_without_merging_symbols():
    assert search.focused_discovery(UNIT,'Volume Units','Cubic Metre and Litre')['scope']==3
    assert search.focused_discovery(UNIT,'Volume Units','Cubic Metre and mL')['scope']==2


def test_standard_title_is_not_conversion_evidence_without_extracted_body(monkeypatch):
    standard=item('nist.gov','units','Guide for the Use of the SI')
    calls=[]
    def post(endpoint,payload):
        calls.append(endpoint)
        if endpoint=='search':return {'results':[standard]}
        assert payload['urls']==[standard['url']]
        return {'results':[{'url':standard['url'],'content':'summary is not original text'}]}
    monkeypatch.setattr(search,'_post',post)
    monkeypatch.setattr(search,'public_host',lambda _:True)
    result=search._search_network(UNIT,1,(),'basic',1)
    assert calls==['search','extract'] and not result.items
    assert result.diagnostics['selected_sources'][0]['heading_only_slot']
    assert result.diagnostics['primary_pages_with_body']==0
