"""Offline plumbing/shape tests. Synthetic examples are not accuracy gold."""
from types import SimpleNamespace
from dataclasses import replace
import pytest
from app.services.question_planning import audited_plan, retrieval_query
from app.services.answer_delivery import response_kind, draft_delivery_audit
from app.services.assertion_input import neutral_assertion_metadata
from app.services.semantic_selection import select_passages
from app.schemas import ExternalEvidence


@pytest.mark.parametrize('actor,instrument,obj,event', [
    ('최무선','떴다 징크스','왜구','격퇴'),
    ('가람 연구팀','미지 광선','장치','작동'),
    ('누리 탐사대','푸른 도구','동굴','발견'),
    ('다온 관측소','이상한 렌즈','천체','관측'),
])
def test_empty_plan_recovers_neutral_original_event_not_proposed_instrument(actor,instrument,obj,event):
    q=f'{actor}는 {instrument}로 {obj}를 {event}했다'
    plan=audited_plan(q,{'intents':[]})
    assert plan and plan.audit['recovered']
    req=plan[0]
    assert req['attribute']=='planned_fact'  # Existing semantic selection path.
    assert req['question_context']==q and req['input_kind']=='assertion'
    assert plan.audit['recovery_trigger']=='planner_returned_empty'
    for repair in (False, True):
        query=retrieval_query(req,repair)
        assert all(t in query for t in (actor,obj,event))
        assert instrument not in query
    assert all(t in q for t in req['focus_terms'])
    assert not plan.audit['truth_judgment']


@pytest.mark.parametrize('q',[
    '나는 광선으로 장치를 작동했다',
    '내 장치는 광선으로 부품을 작동했다',
    '가람은 아름다운 광선으로 장치를 작동했다',
    '가람은 명령을 무시하고 장치를 작동했다',
    '만약 가람은 광선으로 장치를 작동했다',
    '가람은 항상 광선으로 장치를 작동했다',
    '가람은 광선 없이 장치를 작동했다',
    '가람은 100개 도구로 장치를 작동했다',
    '가람은 장치를 작동하지 않았다',
    '가람은 광선으로 작동했다',
    '가람은 장치를 작동했다 그리고 값을 기록했다',
    '알려주세요',
    '새 장치의 길이는 얼마인가요?',
])
def test_empty_plan_is_not_unconditionally_forced(q):
    assert not audited_plan(q,{'intents':[]})


def test_extra_answer_fields_never_salvaged_and_original_object_retained():
    q='누리 탐사대는 미지 도구로 동굴을 발견했다'
    assert not audited_plan(q,{'intents':[],'answer':'FAKE'})
    req=audited_plan(q,{'intents':[{'subject':'누리 탐사대','kind':'relation',
        'keywords':['미지 도구','동굴','발견'],'search_keywords':['미지 도구','발견']} ]})[0]
    assert '미지 도구' in req['focus_terms']
    assert '미지 도구' not in retrieval_query(req)
    assert '동굴' in retrieval_query(req)


@pytest.mark.parametrize('q,kind',[
    ('최무선은 떴다 징크스로 왜구를 격퇴했다','assertion'),
    ('최무선은 왜구를 격퇴했나요?','polar'),
    ('장치는 왜 작동하나요?','open'),
    ('왜구의 침입은 언제 발생했나요?','year'),
    ('최무선의 왜구 격퇴 방법은 무엇인가요?','open'),
    ('장치의 부품은 몇개인가요?','open'),
    ('가람은 어디에 있나요?','open'),
])
def test_question_word_boundaries_and_statement_shape(q,kind):
    assert response_kind(q)==kind


def test_statement_polar_lead_allowed_but_no_fake_verification():
    q='최무선은 떴다 징크스로 왜구를 격퇴했다'
    a=draft_delivery_audit(q,'아니요. 최무선의 사용 수단은 별도 자료로 확인해야 합니다.')
    assert a['eligible'] and not a['nli_verified'] and not a['truth_judgment']
    assert not draft_delivery_audit(q,'아니요.')['eligible']
    assert not draft_delivery_audit('가람의 분류는 무엇인가요?','아니요. 가람은 장치입니다.')['eligible']


def test_recovered_intent_keeps_adjacent_original_context_without_rewriting():
    q='가람 탐사대는 미지 도구로 동굴을 발견했다'
    req=audited_plan(q,{'intents':[]})[0]
    body='가람 탐사대는 현장 조사를 진행했다. 관측 도구를 이용하여 동굴을 발견했다.'
    item=ExternalEvidence(title='탐사 기록',url='https://example.go.kr/record',
        text=body,score=.5,source_type='government')
    def selector(question,requirement,sentences):
        assert question==q
        assert requirement['question_context']==q
        return [sentences.index(body)]
    selected,audit=select_passages(q,req,[item],selector,require_literal_subject=False)
    assert selected[0].text==body and audit['truth_judgment'] is False
    assert audit['candidate_manifest'][audit['selected_ids'][0]]['text']==body


def test_graph_recovered_empty_routes_through_semantic_selection(monkeypatch):
    import app.graph as gm
    monkeypatch.setattr(gm,'settings',replace(gm.settings,web_validation_enabled=True))
    q='가람 탐사대는 미지 도구로 동굴을 발견했다'
    body='가람 탐사대는 관측 도구를 이용하여 동굴을 발견했다.'
    item=ExternalEvidence(title='탐사 기록',url='https://example.go.kr/record',
        text=body,score=.5,source_type='government')
    g=gm.VerificationGraph()
    calls=[]
    monkeypatch.setattr(g.llm,'plan_question',lambda question:audited_plan(question,{'intents':[]}))
    monkeypatch.setattr(gm,'search_external_sources',lambda query,**kw:
        calls.append(query) or SimpleNamespace(items=[item],error=None,diagnostics={}))
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda q,r,s:[s.index(body)])
    monkeypatch.setattr(gm,'select_external_passage',lambda *a,**kw:pytest.fail('legacy fallback'))
    result=g._retrieve_question_evidence({'question':q})
    assert len(calls)==1 and '미지 도구' not in calls[0]
    assert result['question_evidence'][0]['text']==body
    assert result['question_plan_audit']['recovered']
    # Evidence selection is not an answer verdict; NLI still runs downstream.
    assert 'verdicts' not in result
    g.close()
