import pytest

from app.services.assertion_input import assertion_parts, duration_assertion, neutral_assertion_metadata
from app.services.completion_policy import retrieval_failure_note
from app.services.polarity_audit import audit_polarity, original_proposition


Q='지구가 태양을 한 바퀴 도는 데 약 30일이 걸린다.'
E='지구는 태양으로부터 평균 1억5천만km 떨어져서 1년을 주기로 공전 한다.'


@pytest.mark.parametrize('text',[Q,'선수가 경기장을 한 바퀴 도는 데 약 30.5초가 걸립니다。'])
def test_duration_preserves_original_number_unit_and_approximation(text):
    assert original_proposition(text)==(text.rstrip('.。'),'original_assertion')
    assert neutral_assertion_metadata(text) is None


@pytest.mark.parametrize('text',[
    '지구가 태양을 한 바퀴 도는 데 30일이 걸리나요?',
    '지구가 태양을 한 바퀴 도는 데 30일이 걸린다. 또 자전도 한다고 주장하며 반대도 한다.',
    '지구가 작아지면 태양을 한 바퀴 도는 데 약 30일이 걸린다.',
    '지구가 태양을 한 바퀴 도는 데 약 30일이 걸리거나 한 달이 걸린다.',
])
def test_duration_does_not_admit_unclear_unsupported_forms(text):
    if text.endswith('다.'):
        assert duration_assertion(text) is None
    else:
        assert assertion_parts(text) is None


def test_orbit_duration_candidate_is_bound_to_subject_target_and_event():
    sources=[E,'지구는 24시간을 주기로 자전한다.','달은 지구를 약 30일을 주기로 공전한다.',
        '지구는 태양을 중심으로 공전한다. 자전 주기는 1일이다.','지구는 달을 1년을 주기로 공전한다.']
    calls=[]
    def predict(source,claim):
        calls.append((source,claim))
        return {'label':'refuted','confidence':.97}
    a,_=audit_polarity(Q,'',[],predict,proposed_answer='unconfirmed',evidence_candidates=[
        {'text':s,'source_url':'https://astro.kasi.re.kr/fixture','source_type':'academic'} for s in sources])
    assert calls==[(E,Q.rstrip('.'))] and a['verified_direct_answer']=='no'


@pytest.mark.parametrize('question,expected,veto',[
    (Q,'unconfirmed',True),
    (Q.replace('30일','365일'),'yes',False),
])
def test_duration_guard_vetoes_wrong_support_without_inventing_refutation(question,expected,veto):
    raw={'label':'supported','confidence':.999}
    a,_=audit_polarity(question,'',[],lambda *a:raw,proposed_answer='unconfirmed',
        evidence_candidates=[{'text':E,'source_url':'https://astro.kasi.re.kr/fixture','source_type':'academic'}])
    assert a['comparisons'][0]['raw_prediction']==raw
    assert a['comparisons'][0]['duration_support_veto'] is veto
    assert a['verified_direct_answer']==expected


@pytest.mark.parametrize('row',[
    {'status':'source_policy_blocked'},
    {'status':'planning_error'},
    {'infrastructure_blocked':True},
    {'semantic_relevance':{'status':'failed'}},
])
def test_failure_note_does_not_claim_answer_absence_when_an_answer_is_displayed(row):
    with_answer=retrieval_failure_note([row],answer_available=True)
    assert '답변' in with_answer and ('검토' in with_answer or '자동 검증 완료' in with_answer)
    assert '생성하지 않았습니다' not in with_answer and '답변 생성을 중단' not in with_answer
    assert with_answer!=retrieval_failure_note([row])
