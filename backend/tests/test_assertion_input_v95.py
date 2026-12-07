import pytest

from app.services.answer_delivery import response_kind
from app.services.assertion_input import assertion_parts, neutral_assertion_metadata
from app.services.polarity_audit import audit_polarity, original_proposition


@pytest.mark.parametrize('question,subject', [
    ('오존층은 태양에서 오는 자외선을 전혀 흡수하지 않는다.', '오존층'),
    ('국제연합(UN)은 제2차 세계대전이 시작되기 전에 창설되었다.', '국제연합'),
    ('지구 대기에는 질소보다 산소가 더 많다.', '지구 대기'),
    ('표본 A에는 나트륨보다 칼륨이 더 적습니다。', '표본 A'),
    ('이 제도(ABC)는 신청을 허용하지 않습니다.', '이 제도'),
])
def test_bounded_assertion_shapes_preserve_original_scope(question,subject):
    assert assertion_parts(question)['subject']==subject
    assert response_kind(question)=='assertion'
    assert original_proposition(question)==(question.rstrip('.。'),'original_assertion')
    assert neutral_assertion_metadata(question) is None


@pytest.mark.parametrize('question',[
    '오존층은 자외선을 흡수하지 않나요?',
    '오존층은 자외선을 흡수한다. 그러나 열을 흡수하지 않는다.',
    '오존층은 자외선을 흡수하지 않는다고 주장했다. 그래서 확인되지 않았다.',
    '오존층은 자외선을 흡수하지 않지만 전파를 흡수하지 않는다.',
    '오존층의 온도가 낮으면 오존층은 자외선을 흡수하지 않는다.',
    '나(ABC)는 자외선을 흡수하지 않는다.',
    '지구 대기에는 질소보다 질소가 더 많다.',
    '지구 대기에는 질소보다 산소가 더 많거나 적다.',
    '국제연합(가상 조건)은 제2차 세계대전 이전에 창설되었다.',
    '국제연합(UN)은 무엇을 위해 창설되었다.',
])
def test_does_not_expand_into_questions_qualifications_or_multiple_claims(question):
    assert assertion_parts(question) is None


def test_original_negative_is_compared_unchanged_and_not_inferred_by_parser():
    q='오존층은 태양에서 오는 자외선을 전혀 흡수하지 않는다.'
    text='오존층은 태양으로부터 방출되는 자외선을 흡수한다.'
    seen=[]
    result,_=audit_polarity(q,'',[],lambda premise,hypothesis:seen.append((premise,hypothesis))
        or {'label':'neutral','confidence':.99}, proposed_answer='unconfirmed',evidence_candidates=[
            {'text':text,'source_url':'https://www.nasa.gov/fixture','source_type':'government','content_kind':'body'},
        ])
    assert seen==[(text,q.rstrip('.'))]
    assert result['verified_direct_answer']=='unconfirmed'
