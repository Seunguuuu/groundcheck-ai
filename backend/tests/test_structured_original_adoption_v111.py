import uuid
from dataclasses import replace
from types import SimpleNamespace

import pytest

from app.schemas import ExternalEvidence, ClaimVerdict
from app.services.structured_adoption import choose_structured_original
from app.services.tavily_search import parse_bodies


PAIR='목성은 토성보다 지름이 작다.'
UNIT='1세제곱미터는 100리터이다.'
FACT_SHEET='|  | [JUPITER](jupiter.html) | [SATURN](/saturn.html) |\n| --- | --- | --- |\n| [Diameter](notes.html#dia) (km) | 130,000 | 115,000 |'
STANDARD='| Common Units of Volume |  |\n| --- | --- |\n| 1000 L | = 1 m^{3} |'


def item(url,text):
    return ExternalEvidence(url=url,text=text,title='Structured original fixture',source_type='government',score=.75)


@pytest.mark.parametrize('question,url,body,query',[
    (PAIR,'https://nssdc.gsfc.nasa.gov/fixture',FACT_SHEET,'Jupiter Saturn mean diameter data comparison table 기관 원문'),
    (UNIT,'https://www.nist.gov/fixture',STANDARD,'cubic metre litre SI volume unit definition standard 기관 원문'),
],ids=['blank-corner-fact-sheet','explicit-conversion-row'])
def test_real_format_source_flows_from_extraction_to_answer_and_human_gate(monkeypatch,question,url,body,query):
    from app.graph import VerificationGraph
    import app.graph as module
    monkeypatch.setattr(module,'settings',replace(module.settings,web_validation_enabled=True))
    graph=VerificationGraph()
    rows=parse_bodies({'results':[{'url':url,'raw_content':body}]},{url:{'title':'Structured original fixture'}},query,1)
    [original]=rows
    assert original.text==body
    initial=item('https://example.org/fixture','목성의 지름은 토성보다 큽니다.' if question==PAIR else
        '1 세제곱미터는 1,000리터입니다.').model_copy(update={'source_type':'web'})
    monkeypatch.setattr(module,'search_external_sources',lambda q,**kwargs:SimpleNamespace(
        items=rows if q.endswith(' 기관 원문') else [initial],error=None,diagnostics={}))
    monkeypatch.setattr(module,'select_passages',lambda question,requirement,sources,*args,**kwargs:
        pytest.fail('Typed original must bypass the second model selector') if requirement['query'].endswith(' 기관 원문') else (sources,{}))
    monkeypatch.setattr(graph.llm,'select_question_sentences',lambda *a:[])
    # Force the replay to mirror the live 'source policy hold' while keeping
    # the actual search/adoption control flow in the graph.
    monkeypatch.setattr(module,'assess_web_candidates',lambda *a,**k:([],{}))
    monkeypatch.setattr(graph.nli,'predict',lambda *a:pytest.fail('No NLI on the structured original'))
    monkeypatch.setattr(graph.llm,'generate',lambda *a:pytest.fail('No model needed to copy bound values'))
    result=graph.invoke({'question':question,'thread_id':str(uuid.uuid4()),'document_text':'','document_name':'fixture'})
    assert result['status']=='needs_review'
    assert result['question_evidence'][0]['text']==body
    assert result['supplemental_research'][0]['status']=='structured_original_adopted'
    audit=result['answer_coverage']['structured_original_adoption']
    assert audit['adopted'] and audit['used_for_nli'] is False
    assert not result['answer_coverage']['polarity_audit']['verified_direct_answer']=='yes'
    verdict=ClaimVerdict.model_validate(result['verdicts'][0])
    assert verdict.evidence.text==body and verdict.verification_method=='insufficient_evidence'
    monkeypatch.setattr(module,'search_external_sources',lambda *args,**kwargs:SimpleNamespace(items=rows,error=None,diagnostics={}))
    immediate=graph.invoke({'question':question,'thread_id':str(uuid.uuid4()),'document_text':'','document_name':'fixture'})
    assert immediate['status']=='needs_review' and immediate['question_retrieval'][0]['status']=='structured_original_adopted'
    assert not immediate.get('supplemental_research')
    graph.close()


def test_source_checks_are_not_relaxed_and_conflicts_are_not_adopted():
    left=item('https://nasa.gov/fixture',FACT_SHEET)
    assert not choose_structured_original(PAIR,[left.model_copy(update={'url':'https://example.org/fixture'})])
    assert not choose_structured_original(PAIR,[left.model_copy(update={'content_kind':'snippet'})])
    assert not choose_structured_original(PAIR,[left.model_copy(update={'text':FACT_SHEET.replace('Diameter','Radius')})])
    assert not choose_structured_original(PAIR,[left,left.model_copy(update={
        'url':'https://science.nasa.gov/fixture','text':FACT_SHEET.replace('115,000','140,000')})])
    assert not choose_structured_original(UNIT,[item('https://nist.gov/a',STANDARD.replace('= 1','approximately 1'))])
