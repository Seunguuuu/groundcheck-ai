import pytest
from dataclasses import replace
from app.schemas import ExternalEvidence
from app.services.retrieval import requested_value_bonus
from app.services.retrieval import split_passages,complete_prefix
from app.services.semantic_selection import select_passages


@pytest.mark.parametrize('year',[2001,2099])
def test_value_ranking_does_not_reward_agreement_with_asserted_year(year):
    a=requested_value_bonus(f'가상연구는 {year}년에 발표됐다.','가상연구는 2002년에 발표됐다.','year')
    b=requested_value_bonus(f'가상연구는 {year}년에 발표됐다.',f'가상연구는 {year}년에 발표됐다.','year')
    assert a==b
    assert a>requested_value_bonus('가상연구 발표 연도','연구자는 1990년에 태어났다.','year')


@pytest.mark.parametrize('year',[2007,2057])
def test_same_page_background_cannot_hide_dated_event_beyond_budget(year):
    items=[ExternalEvidence(title='자료',url='https://example.gov/research',text=f'가상연구는 관측 자료와 거리 관계를 분석합니다. 자료 번호 {i}입니다.',score=.6)
        for i in range(40)]
    proof=f'가상연구는 {year}년에 결과를 발표하였다.'
    items.append(ExternalEvidence(title='자료',url='https://example.gov/research',text=proof,score=.6))
    _,audit=select_passages('가상연구 발표 연도는?',{'subject':'가상연구','query':'가상연구 발표','plan_kind':'year'},items,lambda *a:[])
    assert audit['candidate_manifest'][0]['text']==proof
    assert len(audit['candidate_manifest'])<=24 and audit['eligible_page_count']==1
    assert audit['truth_judgment'] is False


def test_chunking_never_detaches_late_negation_or_invents_source_text():
    sentence='가상연구는 '+('매우 긴 조건을 모두 고려하여 '*20)+'성립하지 않는다.'
    text='서론은 간단합니다. '+sentence+' 후속 설명은 별도입니다.'
    chunks=split_passages(text,chunk_size=80,overlap=20)
    assert sentence in chunks and all(c in text for c in chunks)
    assert not any(c.startswith('가상연구는') and '성립하지 않는다.' not in c for c in chunks)


def test_chunk_overlap_uses_complete_sentences_only():
    text='첫 문장입니다. 둘째 문장입니다. 셋째 문장입니다. 넷째 문장입니다.'
    chunks=split_passages(text,chunk_size=25,overlap=12)
    assert len(chunks)>1 and all(c in text for c in chunks)
    assert all(c.startswith(('첫','둘째','셋째','넷째')) and c.endswith('.') for c in chunks)


def test_body_limit_never_leaves_a_dangling_positive_prefix():
    text='서론은 정상 문장입니다. 가상대상은 '+('긴 조건 '*30)+'사실 성립하지 않는다.'
    prefix=complete_prefix(text,35)
    assert prefix=='서론은 정상 문장입니다.'
    assert prefix in text
    assert complete_prefix('가상대상은 '+('긴 조건 '*30)+'성립하지 않는다.',20)==''


def test_full_body_extraction_still_never_uses_search_snippet(monkeypatch):
    from app.services import tavily_search as m
    m.reset_provider_state()
    monkeypatch.setattr(m,'settings',replace(m.settings,tavily_enabled=True,tavily_api_key='synthetic-test-key'))
    monkeypatch.setattr(m,'public_host',lambda *a:True)
    seen=[];url='https://example.gov/research'
    def post(endpoint,payload):
        seen.append((endpoint,payload))
        if endpoint=='search':return {'results':[{'url':url,'title':'가상연구','content':'검색 요약 가상연구','score':.9}]}
        return {'results':[{'url':url,'raw_content':('가상연구는 2002년에 발표되었다. 이 원문은 가상연구의 관측 결과와 발표 시점을 설명하는 검증용 합성 문장이다. ')}]}
    monkeypatch.setattr(m,'_post',post)
    result=m.search_tavily('가상연구 발표 연도')
    assert result.items and all('검색 요약' not in item.text for item in result.items)
    payload=next(p for e,p in seen if e=='extract')
    assert 'query' not in payload and 'chunks_per_source' not in payload
    assert result.diagnostics['extract_requests']==1
    m.reset_provider_state()
