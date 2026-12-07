from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.services import official_catalog as catalog
from app.schemas import ClaimVerdict


Q='목성은 토성보다 지름이 작다.'
HTML=b'''<table><tr><th></th><th><a href="jupiter.html">JUPITER</a></th><th>SATURN</th><th>EARTH</th></tr>
<tr><td><a href="notes.html">Diameter</a> (km)</td><td>129000</td><td>103000</td><td>12000</td></tr>
<tr><td>Ring System?</td><td>Yes</td><td>Yes</td><td>No</td></tr>
<tr><th></th><th>JUPITER</th><th>SATURN</th><th>EARTH</th></tr></table>'''


def test_first_party_catalog_skips_tavily_and_generation(monkeypatch):
    import app.graph as module
    monkeypatch.setattr(module,'settings',replace(module.settings,web_validation_enabled=True))
    monkeypatch.setattr(catalog,'_fetch_catalog_html',lambda:HTML)
    monkeypatch.setattr(module,'search_external_sources',lambda *a,**kw:pytest.fail('Catalog success must skip general search'))
    graph=module.VerificationGraph()
    monkeypatch.setattr(graph.llm,'generate',lambda *a:pytest.fail('Catalog values require no LLM'))
    monkeypatch.setattr(graph.nli,'predict',lambda *a:pytest.fail('Catalog table is not a neural premise'))
    result=graph.invoke({'question':Q,'document_text':'','document_name':'fixture','thread_id':str(uuid4())})
    assert result['status']=='needs_review'
    audit=result['answer_coverage']['structured_original_adoption']
    assert audit['details']['values']==['129000','103000'] and audit['used_for_nli'] is False
    assert '| Diameter (km) | 129000 | 103000 | 12000 |' in result['question_evidence'][0]['text']
    assert result['question_retrieval'][0]['official_catalog_lookup']['general_search_needed'] is False
    assert result['question_evidence'][0]['source_url']==catalog.PLANETARY_CATALOG
    assert ClaimVerdict.model_validate(result['verdicts'][0]).verification_method=='insufficient_evidence'
    graph.close()


def test_not_hardcoded_when_original_values_change(monkeypatch):
    current=[HTML]
    monkeypatch.setattr(catalog,'_fetch_catalog_html',lambda:current[0])
    before,_=catalog.lookup_planet_catalog(Q)
    current[0]=HTML.replace(b'129000',b'145000')
    after,_=catalog.lookup_planet_catalog(Q)
    assert '129000' in before['answer'] and '145000' in after['answer']
    other,_=catalog.lookup_planet_catalog('지구는 토성보다 지름이 작다.')
    assert other['audit']['details']['values']==['12000','103000']
    assert before['audit']['source_sha256']!=after['audit']['source_sha256']


@pytest.mark.parametrize('question',[Q.replace('지름','평균 지름'),Q.replace('지름','면적'),
                                     Q.replace('목성','가람'),'1세제곱미터는 100리터이다.'])
def test_no_catalog_for_unimplemented_scope(question,monkeypatch):
    monkeypatch.setattr(catalog,'_fetch_catalog_html',lambda:pytest.fail('Scope not covered here'))
    assert catalog.lookup_planet_catalog(question)==(None,None)


@pytest.mark.parametrize('body',[HTML.replace(b'<td>129000',b'<td colspan="2">129000'),
                                 HTML.replace(b'Diameter',b'Radius'),
                                 HTML.replace(b'103000',b'103000?')])
def test_invalid_catalog_data_falls_back_without_becoming_evidence(monkeypatch,body):
    import app.graph as module
    monkeypatch.setattr(module,'settings',replace(module.settings,web_validation_enabled=True))
    monkeypatch.setattr(catalog,'_fetch_catalog_html',lambda:body)
    calls=[]
    monkeypatch.setattr(module,'search_external_sources',lambda q,**kw:calls.append(q) or SimpleNamespace(items=[],error=None))
    graph=module.VerificationGraph()
    state=graph._retrieve_question_evidence({'question':Q,'document_text':''})
    assert calls==['목성 토성 지름 비교'] and state['question_evidence']==[]
    assert state['question_retrieval'][0]['official_catalog_lookup']['status']=='no_exact_table'
    graph.close()
