import pytest

from app.services.classification_relevance import (classification_search, classification_terms,
    definition_recovery_search,subject_definition_context,classification_evidence)
from app.services.event_comparison_scope import distinct_date_events
from app.services.source_comparison_scope import compare_scoped_sources, source_comparison_budget_used


@pytest.mark.parametrize(('question','a','b'),[
    ('경복궁은 1867년에 처음 창건되었다.', '경복궁이 처음 건설된 것은 1395년(태조 4)이다.',
     '경복궁은 1592년(선조 25) 임진왜란으로 소실되었는데 그 후 복구되지 못하였다가 270여년이 지난 1867년(고종 4)에 다시 지어졌다.'),
    ('이 규칙은 2020년에 시행되었나요?', '규칙은 2020년에 발표되었다.', '규칙은 2021년에 시행되었다.'),
    ('유물은 2018년에 발견되었나요?', '유물은 2018년에 발견되었다.', '유물은 2019년에 공개되었다.'),
])
def test_different_events_do_not_call_source_conflict_model(question,a,b):
    row=compare_scoped_sources(question,{'text':a,'source_url':'https://example.org/a'},
        {'text':b,'source_url':'https://example.net/b'},lambda *_:pytest.fail('different events are not comparable'))
    assert row['comparison_status']=='not_compared_distinct_events'
    assert not row['conflict'] and not row['scope_uncertain'] and not row['nli_evaluated']
    assert source_comparison_budget_used([row])==0


def test_same_event_is_not_hidden_even_with_other_event_in_passage():
    question='대상은 2021년에 시행되었다.'
    left={'text':'해당 법은 2021년에 시행되었다.','source_url':'https://example.org/a'}
    right={'text':'해당 법은 2020년에 발표되었다. 이후 2022년에 시행되었다.','source_url':'https://example.net/b'}
    assert not distinct_date_events(question,left['text'],right['text'])
    row=compare_scoped_sources(question,left,right,lambda *_:{'conflict':True})
    assert row['nli_evaluated'] and row['conflict']


def test_search_head_is_not_an_adopted_or_rewritten_claim():
    q='바다에 사는 해마는 포유류이다.'
    req={'plan_kind':'classification','subject':'해마','attribute':'planned_fact','scope_terms':['바다에 사']}
    assert classification_terms(q)==('바다에 사는 해마','포유류')
    assert classification_search(q,req)['query']=='해마 바다 분류 관계'
    recover=definition_recovery_search(q,req,[{'status':'source_policy_blocked','selected':0,
        'availability':{'blocking':False},'semantic_relevance':{'status':'selected','selected':1}}])
    assert recover['query']=='"해마" 바다 정의 분류 설명 본문'
    assert recover['verification_subject_unchanged']
    quote='해마는 실고기과에 속하는 어류이다.'
    assert subject_definition_context(q,quote)  # discovery only
    assert not classification_evidence(q,quote)['direct']
    assert not subject_definition_context(q,'해마는 기억에 중요한 뇌의 부위이다.')


def test_qualified_search_applies_to_another_entity_and_preserves_scope():
    q='민물에서 서식하는 돌고래는 어류인가요?'
    req={'plan_kind':'classification','subject':'돌고래','attribute':'planned_fact'}
    assert classification_terms(q)==('민물에서 서식하는 돌고래','어류')
    assert classification_search(q,req)['query']=='돌고래 민물 분류 관계'
