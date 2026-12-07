import pytest
from app.schemas import ExternalEvidence
from app.services.answer_extraction import choose_quote, direct_named_subject


def quote(text):
    return ExternalEvidence(title='원문',url='https://example.org',text=text,score=.7)


@pytest.mark.parametrize('modifier', ['국제연맹 정규', '실내', '성인용'])
def test_full_question_modifier_is_preserved_not_stripped(modifier):
    text=f'{modifier} 경기장의 길이는 28 m입니다.'
    question=f'{modifier} 경기장은 길이가 얼마인가요?'
    item=quote(text)
    result=choose_quote([item],{'subject':'경기장','plan_kind':'quantity'},question=question)
    assert result is item and result.text==text
    assert not choose_quote([item],{'subject':'경기장','plan_kind':'quantity'},question='경기장은 얼마나 긴가요?')


def test_saved_basketball_wording_is_eligible_without_rewriting():
    text='아닙니다. 제공된 근거에 따르면 FIBA 정규 농구 코트의 길이는 28 m, 너비(폭)는 15 m입니다.'
    req={'subject':'농구 코트','plan_kind':'quantity'}
    item=quote(text)
    assert choose_quote([item],req,question='FIBA 정규 농구 코트는 길이 30미터 폭 20미터인가요?') is item
    assert not choose_quote([item],req,question='NBA 정규 농구 코트는 길이가 얼마인가요?')


@pytest.mark.parametrize('question', [
    '미국 액량 갤런은 몇 리터인가요?', '영국 갤런은 몇 리터인가요?',
    '비미국 갤런은 몇 리터인가요?', '갤런은 몇 리터인가요?',
])
def test_units_with_different_or_missing_restrictions_stay_held(question):
    assert not direct_named_subject('갤런','미국 갤런은 3.7 리터입니다.','quantity',question)


@pytest.mark.parametrize('prefix',['모든','일부','대부분','오직'])
def test_quantifiers_are_not_treated_as_cosmetic_modifiers(prefix):
    assert not direct_named_subject('가상대상',f'{prefix} 가상대상은 베타류입니다.',
        'classification',f'{prefix} 가상대상은 무슨 분류인가요?')


def test_subject_mention_in_another_head_does_not_become_definition():
    text='가상대상을 활용한 제품의 길이는 28 m입니다.'
    assert not direct_named_subject('가상대상',text,'quantity','가상대상을 활용한 제품은 얼마나 긴가요?')


def test_neutral_attribution_does_not_require_question_modifier():
    assert direct_named_subject('가상대상','제공된 근거에 따르면 가상대상은 베타류입니다.','classification')
