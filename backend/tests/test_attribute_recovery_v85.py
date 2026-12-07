import pytest

from app.services.attribute_search import focused_search
from app.services.question_semantics import element_symbol_evidence, element_symbol_spec, ranked_nominal_spec, ranked_scope_evidence

QUESTION='해왕성은 태양계에서 태양으로부터 가장 먼 행성인가요?'
RANK=ranked_nominal_spec(QUESTION)
SYMBOL=element_symbol_spec('나트륨의 원소 기호는 N인가요?')


@pytest.mark.parametrize('source',[
    '태양계에서 해왕성은 태양으로부터 8번째에 위치하여 가장 멀리 떨어진 행성입니다.',
    '앞에서 언급했듯이 해왕성은 태양계의 행성 중 태양으로부터 가장 멀리 떨어져 있습니다.',
    '해왕성은 태양계의 행성 가운데 태양에서 가장 멀다.',
])
def test_reordered_distance_evidence_keeps_scope_and_direction(source):
    result=ranked_scope_evidence(RANK,source)
    assert result['eligible'] and result['required_nli_label']=='supported' and result['requires_nli']


@pytest.mark.parametrize('source',[
    '해왕성은 세계 천문학계가 인정하는 가장 먼 태양계 행성이다.',
    '태양계에서 해왕성은 과거에는 태양으로부터 가장 먼 행성이었다.',
    '태양계에서 해왕성은 지구로부터 가장 멀리 떨어진 행성이다.',
    '해왕성은 태양계의 위성 중 태양으로부터 가장 멀리 떨어져 있습니다.',
    '해왕성은 태양계의 행성 중 태양으로부터 가장 멀리 떨어져 있습니다. 이는 가상의 설정이다.',
    '태양계에서 해왕성과 명왕성은 태양으로부터 가장 먼 행성이다.',
    '해왕성은 태양계의 행성 중 태양으로부터 가장 멀다는 주장이 있다.',
])
def test_reordered_scope_never_supplies_missing_or_wrong_context(source):
    assert not ranked_scope_evidence(RANK,source)['eligible']


@pytest.mark.parametrize('source',[
    '나트륨은 원소 기호가 Na인 화학 원소이다.',
    '나트륨(소듐)은 원소 기호가 Na이고 원자 번호가 11인 화학 원소이다.',
    '나트륨의 원소 기호는 Na이고 원자 번호는 11이다.',
])
def test_symbol_definition_variants_do_not_need_identical_word_order(source):
    assert element_symbol_evidence(SYMBOL,source)['required_nli_label']=='refuted'


@pytest.mark.parametrize('source',[
    '나트륨-23은 기호가 Na인 화학 원소이다.',
    '나트륨은 원소 기호가 NA인 원소이다.',
    '나트륨은 원소 기호가 Na인 화학 원소라는 주장이다.',
    '나트륨은 원소 기호가 Na이고 기호가 N인 화학 원소이다.',
    '나트륨(가상)은 원소 기호가 Na인 화학 원소이다.',
])
def test_symbol_definition_conflict_is_not_accepted(source):
    assert element_symbol_evidence(SYMBOL,source) is None


def test_distance_discovery_keeps_scope_but_drops_question_form_and_no_extra_requests():
    plan=focused_search(QUESTION,{'subject':'해왕성'},'repair')
    assert plan['query']=='해왕성 태양계 태양으로부터 가장 먼 행성 현재 공식 자료'
    assert plan['additional_search_requests']==0
