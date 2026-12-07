from app.services.answer_extraction import quote_quality_reason,choose_quote
from app.schemas import ExternalEvidence
import pytest


@pytest.mark.parametrize('text',[
 '이들은 꽃이나 씨앗을 갖지 않는다.', '그는 1998년에 개관했다.',
 '| 단위 | 수치 |\n| 표 | 깨짐 |', '단위 환산\n[편집]\n1단위는 2값이다.',
 '과도하게 긴 문맥이다. '*70, '개수 4개',
 '탄산칼슘을 주성분으로 하는 퇴적암.', '메뉴 바로가기\n현재 인기 항목입니다.',
])
def test_unclear_quote_is_not_a_safe_fallback(text):
    assert quote_quality_reason(text)


def test_shortest_selected_self_contained_original_is_used():
    def item(text):return ExternalEvidence(title='출처',url='https://example.org',text=text,score=.5)
    texts=['이들은 꽃이나 씨앗을 갖지 않는다.','새로운대상은 베타형입니다. 이 분류는 해당 대상을 설명한다.',
        '새로운대상은 베타형입니다.']
    selected=choose_quote([item(s) for s in texts])
    assert selected.text==texts[-1]
    assert selected.url=='https://example.org'


def test_incidental_news_mention_is_not_direct_classification_answer():
    req={'subject':'가상생물','plan_kind':'classification'}
    def item(text):return ExternalEvidence(title='출처',url='https://example.org',text=text,score=.5)
    incidental=item('가상생물, 다른생물 등 베타류를 활용한 기술이 인증을 받았다.')
    direct=item('가상생물은 베타류입니다.')
    assert choose_quote([incidental],req) is None
    assert choose_quote([incidental,direct],req).text==direct.text


def test_quote_without_explicit_target_does_not_become_an_answer():
    req={'subject':'가상현상','plan_kind':'relation'}
    item=ExternalEvidence(title='가상현상',url='https://example.org',score=.5,text='입자가 빛을 내며 발생하는 현상이다.')
    assert choose_quote([item],req) is None


def test_incidental_quantity_in_story_does_not_answer_unit_definition():
    req={'subject':'단위명','plan_kind':'quantity'}
    def item(text):return ExternalEvidence(title='출처',url='https://example.org',text=text,score=.5)
    assert choose_quote([item('선물을 단위명(12개)이나 공책으로 받았다.')],req) is None
    assert choose_quote([item('단위명은 12개를 뜻합니다.')],req)
