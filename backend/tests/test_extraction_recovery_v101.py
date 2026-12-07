import pytest

from app.schemas import ExternalEvidence
from app.services.comparative_scope import conditioned_comparison_spec, conditioned_comparison_table
from app.services.search_availability import previous_tavily_extract_failures
from app.services.semantic_selection import select_passages
from app.services.verification_policy import comparison_guard
from app.services import tavily_search


Q='같은 기압에서 소금물은 순수한 물보다 끓는점이 낮다.'
TABLE='| 시료 | 기압 (atm) | 비등점 (°C) |\n| --- | --- | --- |\n| 소금물 | 1 | 101 |\n| 순수한 물 | 1.0 | 100 |'
ATTACHMENT='https://www.science.go.kr/download/fixture'
ALTERNATE='https://scienceon.kisti.re.kr/article/fixture'


def test_previous_url_failure_replaces_one_slot_without_extra_provider_calls(monkeypatch):
    events=[]
    def post(endpoint,payload):
        events.append((endpoint,payload))
        if endpoint=='search':
            return {'results':[{'title':'소금물 비등점 비교','url':ATTACHMENT,'score':.99},
                               {'title':'소금물 비등점 비교','url':ALTERNATE,'score':.8}]}
        return {'results':[{'url':ALTERNATE,'raw_content':TABLE}]}
    monkeypatch.setattr(tavily_search,'public_host',lambda host:True)
    monkeypatch.setattr(tavily_search,'_post',post)
    result=tavily_search._search_network('소금물 순수한 물 비등점 비교',1,(),'basic',1,skip_urls=(ATTACHMENT,))
    assert [name for name,_ in events]==['search','extract']
    assert events[-1][1]['urls']==[ALTERNATE]
    assert result.diagnostics['previous_extract_failures_skipped']==[ATTACHMENT]
    assert [item.text for item in result.items]==[TABLE]


def test_failure_tracking_does_not_blacklist_domain_other_intent_or_unrequested_url():
    def row(key):
        return {'intent_key':key,'search_diagnostics':{'providers':{'tavily':{
            'allowed_urls':[ATTACHMENT],'failed_urls':[ATTACHMENT,ALTERNATE],
        }}}}
    assert previous_tavily_extract_failures([row('a')],'a')==(ATTACHMENT,)
    assert previous_tavily_extract_failures([row('a')],'b')==()


@pytest.mark.parametrize('table,valid',[
    (TABLE,True),
    (TABLE.replace('| 1.0 |','| 2 |'),False),
    (TABLE.replace('기압 (atm)','기압'),False),
    (TABLE.replace('| 1.0 |','| 1.0 kPa |'),False),
    (TABLE.replace('순수한 물','바닷물'),False),
    (TABLE.replace('| 순수한 물 | 1.0 | 100 |','| 순수한 물 | 1.0 | |'),False),
    (TABLE+'\n| 순수한 물 | 1 | 105 |',False),
])
def test_table_requires_exact_operands_pressure_values_and_temperature_units(table,valid):
    assert conditioned_comparison_table(conditioned_comparison_spec(Q),table) is valid


def test_original_table_is_available_for_selection_but_not_auto_nli_proof():
    req={'subject':'소금물','attribute':'planned_fact','query':'소금물 순수한 물 비등점 동일 기압에서 비교'}
    item=ExternalEvidence(url=ALTERNATE,title='비교 실험',text=TABLE,score=.7,source_type='academic')
    selected,audit=select_passages(Q,req,[item],lambda q,r,w:[0],require_literal_subject=False)
    assert [x.text for x in selected]==[TABLE]
    assert audit['comparison_table_candidates']==[0] and audit['table_nli_auto_confirm'] is False
    assert comparison_guard(Q,TABLE)
