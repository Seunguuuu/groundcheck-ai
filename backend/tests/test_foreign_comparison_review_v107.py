from dataclasses import replace
from types import SimpleNamespace

import pytest

from app.schemas import ExternalEvidence
from app.services.comparative_scope import pair_comparison_spec
from app.services.foreign_comparison_review import comparison_binding
from app.services.question_planning import exact_relation_plan
from app.services.source_recall import foreign_official_candidates
from app.services.tavily_search import parse_bodies


Q='목성은 토성보다 평균 지름이 작다.'
A='토성은 목성보다 지름이 작습니다.'
URL='https://science.nasa.gov/fixture'
TABLE='| Object | Mean Diameter (km) | Equatorial Diameter (km) |\n| --- | --- | --- |\n| Jupiter | 130,000 | 135,000 |\n| Saturn | 115,000 | 120,000 |'
PROSE="Jupiter's mean diameter is 130,000 km. Saturn's mean diameter is 115,000 kilometres."


def source(text=TABLE):
    return ExternalEvidence(title='Synthetic fixture',url=URL,text=text,source_type='government',score=.8)


@pytest.mark.parametrize('text',[TABLE, PROSE,
    '| Property | Jupiter | Saturn |\n| --- | --- | --- |\n| Mean diameter [km] | 130,000 | 115,000 |'])
def test_separate_scopes_borrow_no_measurements(text):
    [row]=foreign_official_candidates(Q,exact_relation_plan(Q)[0],[source(text)])
    assert row['text']==text and row['used_for_nli'] is False
    assert row['comparison_scope']['basis_units']==[{'basis':'mean','unit':'km'}]
    assert row['comparison_scope']['truth_judgment'] is False


@pytest.mark.parametrize('text,subjects',[
    (PROSE.replace("Saturn's mean","Saturn's equatorial"),2),
    (PROSE.replace('kilometres','miles'),2),
    (PROSE.split('. ')[0]+'.',1),
    (TABLE+'\n| Saturn | 99,000 | 99,000 |',2),
    (TABLE.replace('115,000','115,000 m'),2),
])
def test_review_keeps_incomplete_or_inconsistent_original_without_marking_comparable(text,subjects):
    result=comparison_binding(pair_comparison_spec(Q),text)
    assert result['status']=='scope_or_unit_held'
    assert result['subject_count']==subjects and result['basis_units']==[]


def test_does_not_join_documents_or_promote_snippet_or_untrusted_blog():
    req=exact_relation_plan(Q)[0]
    split=[source(s+'.') for s in PROSE.rstrip('.').split('. ')]
    assert all(r['comparison_scope']['status']=='scope_or_unit_held' for r in foreign_official_candidates(Q,req,split))
    assert not foreign_official_candidates(Q,req,[source().model_copy(update={'content_kind':'snippet'}),
        source().model_copy(update={'source_type':'web','url':'https://example.org/fixture'})])
    assert comparison_binding(pair_comparison_spec(Q),PROSE.replace('mean diameter','mean radius')) is None


def test_table_that_changes_width_after_link_unwrapping_is_not_bound():
    table='| Object | Mean Diameter (km) | [Notes](https://example.org/a|b) |\n| --- | --- | --- | --- |\n| Jupiter | 130,000 | a | z |\n| Saturn | 115,000 | b | z |'
    assert comparison_binding(pair_comparison_spec(Q),table) is None


def test_tavily_reserves_intact_primary_table_inside_existing_limit():
    data={'results':[{'url':URL,'raw_content':'\n\n'.join(
        [*(f'Jupiter Saturn mean diameter is a general search heading with background material {i}.' for i in range(14)), TABLE])}]}
    trace=[]
    result=parse_bodies(data,{URL:{'title':'Synthetic fixture'}},'Jupiter Saturn mean diameter data 기관 원문',3,diagnostics=trace)
    assert len(result)<=10 and result[0].text==TABLE
    assert trace[0]['foreign_comparison_windows_reserved']==1


def test_research_preserves_review_candidate_without_regeneration_or_adoption(monkeypatch):
    import app.graph as module
    monkeypatch.setattr(module,'settings',replace(module.settings,web_validation_enabled=True))
    graph=module.VerificationGraph()
    web={'source_type':'web','source_url':'https://example.org/fixture','text':A,'id':'old','source':'fixture','score':.8}
    state={'question':Q,'question_intents':exact_relation_plan(Q),'provisional_evidence':[web],
           'question_evidence':[web],'verdicts':[{'label':'supported','claim':A}],'answer':A}
    mismatched=TABLE.replace('115,000','115,000 m')
    monkeypatch.setattr(module,'search_external_sources',lambda *a,**k:SimpleNamespace(items=[source(mismatched)],error=None))
    monkeypatch.setattr(graph.llm,'generate',lambda *a,**k:pytest.fail('Foreign review-only sources cannot generate answers'))
    result=graph._research(state)
    assert result['question_evidence']==[web] and result['answer']==A
    log=result['supplemental_research'][0]
    assert log['status']=='no_new_evidence' and log['evidence']==[]
    assert log['foreign_official_candidates'][0]['text']==mismatched
    assert log['foreign_official_candidates'][0]['used_for_nli'] is False
    graph.close()
