from copy import deepcopy

import pytest

from app.services.polarity_audit import original_proposition
from app.services.source_comparison_scope import compare_scoped_sources


Q='얼음은 액체 상태의 물보다 밀도가 높다.'
A='상압에서 얼음 Ih는 주로 부피가 커지는 방향으로 결정이 생성된다. 이 얼음은 물보다 밀도가 가볍기 때문에 물에 뜨며...'
B='얼음은 같은 질량의 물보다 부피가 더 크기 때문에 물과 얼음의 밀도를 비교하면 물보다 얼음의 밀도가 작습니다.'
RAW={'conflict':True,'incomplete_comparison':False,'directional_disagreement':False,
     'forward':{'label':'refuted','confidence':.944},'reverse':{'label':'refuted','confidence':.957}}


def compare(left,right,raw=RAW):
    calls=[]
    result=compare_scoped_sources(Q,{'text':left},{'text':right},lambda a,b:calls.append((a,b)) or deepcopy(raw))
    assert calls==[(left,right)]
    return result


def test_saved_comparison_keeps_raw_nli_but_no_longer_blocks_generation():
    result=compare(A,B)
    assert result['raw_nli_conflict'] and result['scope_uncertain']
    assert not result['conflict']
    assert result['forward']==RAW['forward'] and result['reverse']==RAW['reverse']
    assert result['scope_alignment']['agreement_assessed'] is False
    for side,source in [('left',A),('right',B)]:
        window=result['scope_alignment'][side+'_window']
        assert source[window['start']:window['end']]==window['text']
        assert window['direction']=='less'


@pytest.mark.parametrize('other',[
    '얼음은 액체 상태의 물보다 밀도가 높다.',
    '소금은 액체 상태의 물보다 밀도가 낮다.',
    '얼음은 액체 상태의 물보다 높이가 낮다.',
    '얼음은 액체 상태의 물보다 밀도가 낮지 않다.',
    '얼음은 액체 상태의 물보다 밀도가 낮다. 조건에 따라 높기도 하다.',
    '얼음은 액체 상태의 물보다 밀도가 낮다. 이 설명은 오류이다.',
    '어는 상태가 다르다. 이 얼음은 물보다 밀도가 가볍기 때문에 뜬다.',
    '얼음은 물보다 밀도가 낮다. 얼음은 물보다 밀도가 높다.',
])
def test_opposing_unbound_or_qualified_evidence_retains_existing_policy(other):
    result=compare(A,other)
    assert result['conflict'] and not result['scope_uncertain']


def test_comparative_statement_is_used_verbatim_as_original_proposition():
    assert original_proposition(Q)==(Q.rstrip('.'),'original_assertion')
    assert original_proposition('가람은 누리보다 길이가 길다.')==('가람은 누리보다 길이가 길다','original_assertion')


@pytest.mark.parametrize('secondary,blocks',[(B,False),('얼음은 액체 상태의 물보다 밀도가 높다.',True)])
def test_research_node_does_not_replace_a_possible_answer_with_false_conflict_notice(monkeypatch,secondary,blocks):
    import app.graph as gm
    from app.schemas import ExternalEvidence
    from app.services.web_retrieval import WebSearchResult

    original={'id':'stored','text':A,'source':'기존 원문','score':.8,'source_type':'encyclopedia',
        'source_url':'https://ko.wikipedia.org/wiki/fixture'}
    req={'subject':'얼음','attribute':'planned_fact','query':'얼음 밀도'}
    item=ExternalEvidence(title='원문 재생',url='https://www.nasa.gov/fixture',
        text=secondary,source_type='government',score=.9)
    graph=gm.VerificationGraph()
    generated=[]
    monkeypatch.setattr(gm,'plan_research',lambda *a,**k:[req])
    monkeypatch.setattr(gm,'search_external_sources',lambda *a,**k:WebSearchResult([item]))
    monkeypatch.setattr(gm,'select_passages',lambda *a,**k:([item],{'status':'selected','selected':1}))
    monkeypatch.setattr(graph.nli,'compare_sources',lambda *a:deepcopy(RAW))
    monkeypatch.setattr(graph.llm,'generate',lambda *a,**k:generated.append(True) or '상압에서 일반적인 얼음은 물보다 밀도가 낮습니다.')
    try:
        out=graph._research({'question':Q,'question_intents':[req],'question_evidence':[original],'answer':'', 'iteration':0})
        assert bool(generated) is not blocks
        assert out['generation_blocked'] is blocks
        row=out['question_retrieval'][-1]
        assert row['status']==('conflict' if blocks else 'ready')
        if not blocks:
            assert row['comparison_uncertain'] and row['comparisons'][0]['raw_nli_conflict']
    finally:
        graph.close()
