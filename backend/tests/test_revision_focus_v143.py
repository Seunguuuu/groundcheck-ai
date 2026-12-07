import json

import pytest

from app.services.question_coverage import question_requirements
from app.services.revision_focus import scope_generated_answer
from app.services.structured_answer import parse_answer, structure_of


SHAPE_PLAN = [{'subject': '지구', 'attribute': 'shape'}]
SHAPE = '지구는 둥근 구형이다.'
COMPOSITION = '지구는 암석과 금속으로 구성되어 있다.'


@pytest.mark.parametrize('question', [
    '지구의 모양과 구성 성분은 무엇인가요?',
    '지구의 모양 구성 성분은 무엇인가요?',
    '지구의 모양, 구성 성분은 무엇인가요?',
    '지구의 모양이 무엇인가요?\n구성 성분도 알려 주세요.',
    '지구는 어떤 물질로 이루어져 있나요?',
])
def test_independent_question_veto_preserves_facts_omitted_by_the_plan(question):
    payload = {'facts': [SHAPE, COMPOSITION], 'limitations': []}
    draft = parse_answer(question, json.dumps(payload, ensure_ascii=False), lambda s: s)
    assert scope_generated_answer(question, SHAPE_PLAN, draft) == (draft, None)
    assert structure_of(draft)['facts'] == [SHAPE, COMPOSITION]


def test_unknown_coordinated_date_request_keeps_other_dated_fact():
    question = '이 규정의 시행일과 알린 날짜는 몇 년인가요?'
    plan = [{'subject': '이 규정', 'attribute': 'planned_fact', 'plan_kind': 'year',
             'focus_terms': ['시행']}]
    draft = '이 규정은 2021년에 시행되었다. 이 규정은 2020년에 발표되었다.'
    assert scope_generated_answer(question, plan, draft) == (draft, None)


def test_unambiguous_single_attribute_still_excludes_unrequested_fact():
    question = '지구의 모양은 무엇인가요?'
    assert [r['attribute'] for r in question_requirements(question)] == ['shape']
    result, trace = scope_generated_answer(question, SHAPE_PLAN, f'{SHAPE} {COMPOSITION}')
    assert result == SHAPE
    assert trace['excluded'] == [{'text': COMPOSITION, 'reason': 'different_scoped_attribute'}]
