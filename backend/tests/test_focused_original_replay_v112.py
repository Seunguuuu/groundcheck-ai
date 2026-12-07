"""Fixed public-source excerpts with their original table relationships.

NASA: https://nssdc.gsfc.nasa.gov/planetary/factsheet/
NIST: https://www.nist.gov/pml/owm/si-units-volume
Test-only Markdown transcription (no runtime answer or URL pinning).
"""
import pytest

from app.services import tavily_search
from app.schemas import ExternalEvidence
from app.services.structured_adoption import choose_structured_original

NASA_URL='https://nssdc.gsfc.nasa.gov/planetary/factsheet/'
NIST_URL='https://www.nist.gov/pml/owm/si-units-volume'
NASA_HEADER='| | MERCURY | VENUS | EARTH | MOON | MARS | JUPITER | SATURN | URANUS | NEPTUNE | PLUTO |'
NASA_TABLE='\n'.join([
    NASA_HEADER,
    '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |',
    '| Diameter (km) | 4879 | 12,104 | 12,756 | 3475 | 6792 | 142,984 | 120,536 | 51,118 | 49,528 | 2376 |',
    '| Ring System? | No | No | No | No | No | Yes | Yes | Yes | Yes | No |',
    '| Global Magnetic Field? | Yes | No | Yes | No | No | Yes | Yes | Yes | Yes | Unknown |',
    NASA_HEADER])
NIST_TABLE='\n'.join(['| Common Units of Volume | |','| --- | --- |',
    '| 1000 dm^{3} | = 1 cubic meter (m^{3}) |','| 1000 L | = 1 m^{3} |',
    '| 1000 L | = 1 kL |'])

CASES=[
    ('목성은 토성보다 지름이 작다.','Jupiter Saturn mean diameter data comparison table 기관 원문',
     NASA_URL,'Planetary Fact Sheet - Metric',NASA_TABLE,['142,984','120,536']),
    ('1세제곱미터는 100리터이다.','cubic metre litre SI volume unit definition standard 기관 원문',
     NIST_URL,'SI Units - Volume',NIST_TABLE,['1','1000']),
]


@pytest.mark.parametrize('question,query,url,title,body,values',CASES,ids=['NASA-comparison','NIST-definition'])
def test_focused_extraction_and_adoption_on_same_original(monkeypatch,question,query,url,title,body,values):
    calls=[]
    def post(endpoint,payload):
        calls.append((endpoint,payload))
        if endpoint=='search':
            return {'results':[
                {'url':'https://science.org/unrelated','title':'Unrelated publication','score':.99},
                {'url':'https://noaa.gov/no-attribute','title':'Jupiter and Saturn atmospheric circulation','score':.98},
                {'url':url,'title':title,'score':.1},
            ]}
        assert payload['urls']==[url]
        return {'results':[{'url':url,'raw_content':body}]}
    monkeypatch.setattr(tavily_search,'_post',post)
    monkeypatch.setattr(tavily_search,'public_host',lambda _:True)
    result=tavily_search._search_network(query,3,(),'basic',3)
    assert [label for label,_ in calls]==['search','extract']
    assert result.diagnostics['focused_scope_rejections']==2
    assert result.diagnostics['primary_pages_found']==3 and result.diagnostics['primary_pages_with_body']==1
    proof=choose_structured_original(question,result.items)
    assert proof['evidence']['text']==body and proof['audit']['details']['values']==values
    assert proof['audit']['used_for_nli'] is False and proof['audit']['requires_review']


def test_only_unscoped_candidates_do_not_spend_an_extraction_request(monkeypatch):
    calls=[]
    def post(endpoint,payload):
        calls.append(endpoint)
        return {'results':[{'url':'https://nasa.gov/irrelevant','title':'Jupiter cloud vortices','score':.99}]}
    monkeypatch.setattr(tavily_search,'_post',post)
    monkeypatch.setattr(tavily_search,'public_host',lambda _:True)
    result=tavily_search._search_network(CASES[0][1],3,(),'basic',3)
    assert calls==['search'] and not result.items
    assert result.diagnostics['focused_scope_rejections']==1 and result.diagnostics['extract_requests']==0


def test_unrelated_question_mark_does_not_admit_questioned_measurement_or_footer():
    question=CASES[0][0]
    for body in (NASA_TABLE.replace('Diameter (km)','Diameter? (km)'),
                 NASA_TABLE.replace('142,984','142,984?'),
                 NASA_TABLE.rsplit('\n',1)[0]+'\n'+NASA_HEADER.replace('SATURN','NEPTUNE')):
        rival=ExternalEvidence(url=NASA_URL,text=body,title='Planetary Fact Sheet',source_type='government',score=.8)
        assert not choose_structured_original(question,[rival])
