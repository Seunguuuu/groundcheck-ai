import pytest

from app.schemas import ExternalEvidence
from app.services.comparative_scope import (
    conditioned_comparison_evidence, conditioned_comparison_search, conditioned_comparison_spec,
)
from app.services.polarity_audit import audit_polarity, original_proposition
from app.services.semantic_selection import select_passages
from app.services.supplemental_research import plan_research


Q='같은 기압에서 소금물은 순수한 물보다 끓는점이 낮다.'
DIRECT='같은 기압에서 소금물은 순수한 물보다 끓는점이 높다.'
BACKGROUND='끓는점은 액체의 증기압이 외부의 압력과 같아지는 온도이므로 외부의 압력에 따라 변화하게 된다.'
REQ={'subject':'소금물','attribute':'planned_fact','query':'소금물 끓는점 같은 기압에서 같','plan_kind':'relation'}
E='https://ko.wikipedia.org/wiki/fixture'


@pytest.mark.parametrize('phase',['initial','research','repair'])
def test_search_keeps_both_operands_property_and_condition_without_biasing_direction(phase):
    expected=('소금물 순수한 물 비등점 동일 기압에서 비교' if phase=='research'
              else '소금물 순수한 물 끓는점 같은 기압에서 비교')
    assert conditioned_comparison_search(Q,REQ,phase)['query'].startswith(expected)
    assert conditioned_comparison_search(DIRECT,REQ,phase)==conditioned_comparison_search(Q,REQ,phase)
    assert conditioned_comparison_search(Q,{**REQ,'subject':'다른 대상'},phase) is None
    if phase=='research':
        rows=plan_research(Q,{'status':'missing'},set(),[REQ])
        assert len(rows)==1 and rows[0]['query']==conditioned_comparison_search(Q,REQ,phase)['query']
        assert plan_research(Q,{'status':'missing'},{rows[0]['query']},[REQ])==[]


@pytest.mark.parametrize('text,admit',[
    (DIRECT,True),(Q,True),
    ('같은 기압에서 순수한 물은 소금물보다 끓는점이 낮다.',True),
    ('다른 기압에서 소금물은 순수한 물보다 끓는점이 높다.',False),
    ('같은 기압에서 소금물은 바닷물보다 끓는점이 높다.',False),
    ('소금물은 순수한 물보다 끓는점이 높다.',False),
    ('만약 '+DIRECT,False),(DIRECT+' '+Q,False),(BACKGROUND,False),
])
def test_evidence_binds_condition_operands_and_predicate(text,admit):
    assert conditioned_comparison_evidence(conditioned_comparison_spec(Q),text) is admit


def test_selector_rejects_background_and_keeps_verbatim_qualified_comparison():
    candidates=[ExternalEvidence(url=E,title='끓는점 자료',text=s,score=.7,source_type='encyclopedia')
                for s in (BACKGROUND,DIRECT)]
    req={**REQ,'query':conditioned_comparison_search(Q,REQ,'initial')['query']}
    seen=[]
    def selector(question,req,windows):
        seen.extend(windows)
        return [0]
    picked,_=select_passages(Q,req,candidates,selector,require_literal_subject=False)
    assert len(seen)==1 and [item.text for item in picked]==[DIRECT]


def test_original_nli_gets_exact_claim_and_keeps_existing_threshold():
    assert original_proposition(Q)==(Q.rstrip('.'),'original_assertion')
    for confidence,expected in [(.79,'unconfirmed'),(.94,'no')]:
        calls=[]
        def predict(source,proposition):
            calls.append((source,proposition))
            return {'label':'refuted','confidence':confidence}
        result,_=audit_polarity(Q,'',[],predict,proposed_answer='unconfirmed',evidence_candidates=[
            {'text':s,'source_url':E,'source_type':'encyclopedia'} for s in (BACKGROUND,DIRECT)])
        assert calls==[(DIRECT,Q.rstrip('.'))]
        assert result['verified_direct_answer']==expected


ADJACENT='소금물과 순수한 물을 동일한 기압에서 비교했다. 소금물은 순수한 물보다 비등점이 높다.'


@pytest.mark.parametrize('text,expected',[
    (ADJACENT,True),
    (DIRECT.replace('같은 기압','동일 기압').replace('끓는점','비등점'),True),
    (ADJACENT.replace('. ','.\n\n'),False),
    (ADJACENT.replace('기압','온도'),False),
    (ADJACENT.replace('소금물과','바닷물과',1),False),
    (ADJACENT.replace('. 소금물은','. 결과 표가 있다. 소금물은'),False),
    (ADJACENT+' 반면 소금물은 순수한 물보다 끓는점이 낮다.',False),
])
def test_equivalent_condition_must_be_bound_to_the_exact_adjacent_comparison(text,expected):
    assert conditioned_comparison_evidence(conditioned_comparison_spec(Q),text) is expected


def test_selector_preserves_both_original_sentences_when_condition_is_in_the_first():
    source=ExternalEvidence(url=E,title='비교 실험',text=ADJACENT,score=.7,source_type='encyclopedia')
    req={**REQ,'query':conditioned_comparison_search(Q,REQ,'research')['query']}
    picked,_=select_passages(Q,req,[source],lambda q,r,w:[0],require_literal_subject=False)
    assert [item.text for item in picked]==[ADJACENT]
