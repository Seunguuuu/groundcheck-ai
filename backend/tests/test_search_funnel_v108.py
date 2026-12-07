from types import SimpleNamespace

import pytest

from app.schemas import ExternalEvidence
from app.services import tavily_search
from app.services.question_planning import exact_relation_plan
from app.services.search_quality import primary_origin_retry
from app.services.source_recall import foreign_official_candidates


PAIR='목성은 토성보다 평균 지름이 작다.'
UNIT='1세제곱미터는 100리터이다.'
HEADER='| Object | Mean diameter (km) | Source description |'
ROW_J='| Jupiter | 130,000 | Source entry |'
ROW_S='| Saturn | 115,000 | Source entry |'
LONG_TABLE='\n'.join([HEADER,'| --- | --- | --- |',ROW_J,
    *[f'| Body {i} | 123 | '+('Observed values from the published source. '*4)+'|' for i in range(55)],ROW_S])
EQUATION='1 cubic metre is equal to 1,000 litres.'


def provisional_state(question):
    answer='기존의 검수용 답변입니다.'
    web={'source_type':'web','source_url':'https://example.org/fixture','text':answer,
         'id':'old','source':'fixture','score':.8}
    return {'question':question,'question_intents':exact_relation_plan(question),'provisional_evidence':[web],
            'question_evidence':[web],'verdicts':[{'label':'supported','claim':answer}],'answer':answer}


@pytest.mark.parametrize('question,document,title,summary,body,hint', [
    (PAIR,'https://www.nasa.gov/fixture-table','Planetary Fact Sheet','Jupiter Saturn mean diameter',LONG_TABLE,'comparison_table_hint'),
    (UNIT,'https://www.nist.gov/fixture-units','Guide for the Use of the SI','cubic metre litre volume',EQUATION,'measurement_standard_hint'),
], ids=['paired-comparison','unit-standard'])
def test_existing_search_slot_prioritizes_documents_and_records_each_stage(
        monkeypatch,question,document,title,summary,body,hint):
    import app.graph as module
    graph=module.VerificationGraph()
    state=provisional_state(question)
    query=primary_origin_retry(state)['query']
    if question==UNIT:
        assert query=='cubic metre litre SI volume unit definition standard 기관 원문'
        assert '100' not in query
    calls=[]
    def post(endpoint,payload):
        calls.append((endpoint,payload))
        if endpoint=='search':
            return {'results':[
                {'url':'https://example.org/a','title':title,'content':summary,'score':1},
                {'url':'https://www.usgs.gov/fixture-article','title':'Introduction '+summary,'content':summary,'score':.99},
                {'url':document,'title':title,'content':summary,'score':.4},
            ]}
        assert payload['urls']==[document]
        return {'results':[{'url':document,'raw_content':body}]}
    monkeypatch.setattr(tavily_search,'_post',post)
    monkeypatch.setattr(tavily_search,'public_host',lambda host:True)
    def search(q,**kwargs):
        assert q==query
        result=tavily_search._search_network(q,1,(),'basic',1)
        assert result.diagnostics['selected_sources'][0]['document_type_hint']==hint
        return SimpleNamespace(items=result.items,error=result.error,diagnostics={'providers':{'tavily':result.diagnostics}})
    monkeypatch.setattr(module,'search_external_sources',search)
    monkeypatch.setattr(graph.llm,'generate',lambda *x:pytest.fail('Review-only text must not generate an answer'))
    monkeypatch.setattr(graph.llm,'select_question_sentences',lambda *x:pytest.fail('English review lane should not call the selector'))
    result=graph._research(state)
    assert [x[0] for x in calls]==['search','extract']  # both mocked, no live charge
    assert result['question_evidence'][0]['text']==body
    assert result['structured_original_answer']['audit']['used_for_nli'] is False
    [log]=result['supplemental_research']
    summary=log['search_stage_counts']
    assert summary['tavily_primary_pages_found']==2
    assert summary['tavily_urls_sent_to_extract']==summary['tavily_primary_pages_with_body']==1
    assert summary['primary_body_passages']==1 and summary['review_only_windows']==summary['review_scope_matched']==0
    assert summary['scope_eligible_windows'] is None and summary['adopted_windows']==1
    candidate=log['structured_original_adoption']
    assert not candidate['used_for_nli']
    if question==PAIR:
        lines=candidate['table_excerpt']
        assert lines['header']=={'line':1,'text':HEADER}
        assert lines['rows']==[{'line':3,'text':ROW_J},{'line':59,'text':ROW_S}]
        assert len(lines['table_sha256'])==64
    else:
        assert log['evidence'][0]['text']==EQUATION
        assert candidate['details']['units']==['m³','L']
    graph.close()


def test_separate_tables_in_one_page_cannot_form_a_comparable_pair():
    parts=[HEADER+'\n| --- | --- | --- |\n'+row for row in (ROW_J,ROW_S)]
    items=[ExternalEvidence(url='https://www.nasa.gov/fixture',title='Fixture',text=p,source_type='government',score=.9)
           for p in parts]
    [row]=foreign_official_candidates(PAIR,exact_relation_plan(PAIR)[0],items)
    assert row['comparison_scope']['status']=='scope_or_unit_held'
    assert row['comparison_scope']['subject_count']==1
    collapsed=items[0].model_copy(update={'text':'\n'.join(parts)})
    assert not foreign_official_candidates(PAIR,exact_relation_plan(PAIR)[0],[collapsed])


def test_definition_is_not_inferred_via_intermediate_unit():
    body=ExternalEvidence(url='https://www.nist.gov/fixture',title='Fixture',
        text='1 litre is equal to 1 cubic decimetre.',source_type='government',score=.9)
    assert not foreign_official_candidates(UNIT,exact_relation_plan(UNIT)[0],[body])
