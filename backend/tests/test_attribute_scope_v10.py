import pytest
from app.services.attribute_scope import attribute_scope_guard,attribute_statements
from app.services.verification_policy import comparison_guard
from app.graph import VerificationGraph
from app.schemas import Evidence


@pytest.mark.parametrize('claim,passage',[
    ('가상 분류표에서 감마는 야행성이다.','가상 분류표에서 감마는 포유류로 분류되며 조류로 분류되지 않는다.'),
    ('모래새는 야행성이 아니다.','모래새는 조류이다.'),
    ('가상 분류표에서 알파의 가격은 300원이다.','가상 분류표에서 알파는 장비이고 베타는 문서이다.'),
    ('보관통에는 지금 물이 1리터 들어 있다.','보관통의 용량은 정확히 2리터이다.'),
    ('새싹과정은 매주 4시간 진행된다.','새싹과정의 전체 기간은 13주이다.'),
    ('은솔자료실은 토요일에 운영한다.','은솔자료실의 가격은 무료이다.'),
    ('모래새는 야행성이다.','모래새는 조류이고 돌고래는 야행성이다.'),
    ('모래새는 야행성이다.','모래새는 조류이다. 밤에 활동한다.'),
])
def test_explicit_other_attribute_does_not_prove_claim(claim,passage):
    assert attribute_scope_guard(claim,passage)
    assert comparison_guard(claim,passage)


@pytest.mark.parametrize('claim,passage',[
    ('모래새는 야행성이다.','모래새는 밤에 활동한다.'),
    ('모래새는 야행성이다.','모래새는 야행성이 아니다.'),
    ('모래새는 야행성이다.','모래새는 조류이며 야행성이다.'),
    ('모래새는 야행성이다.','모래새는 조류이다. 모래새는 야행성이 아니다.'),
    ('감마는 포유류이다.','감마는 조류이다.'),
    ('보관통의 용량은 2000밀리리터이다.','보관통의 용량은 2리터이다.'),
    ('모래새는 깃털이 있다.','모래새는 조류이다.'),
    ('그것은 야행성이다.','그것은 조류이다.'),
    ('모래새는 야행성이며 조류이다.','모래새는 조류이다.'),
])
def test_same_attribute_or_unparsed_is_not_newly_blocked(claim,passage):
    assert attribute_scope_guard(claim,passage) is None


def test_scaffold_classification_word_is_not_predicate():
    rows=attribute_statements('가상 분류표에서 감마는 야행성이다.')
    assert rows[0]['subject']=='감마' and rows[0]['attributes']==['activity_period']


def test_pipeline_rejects_ineligible_pair_without_calling_model(monkeypatch):
    graph=VerificationGraph()
    claim='가상 분류표에서 감마는 야행성이다.'
    evidence=Evidence(id='attribute-test',text='가상 분류표에서 감마는 포유류로 분류되며 조류로 분류되지 않는다.',source='가상 회귀 시험',score=1)
    monkeypatch.setattr(graph.nli,'predict',lambda *a:pytest.fail('Ineligible attribute pair must not call NLI'))
    try:
        result=graph._verify({'claims':[claim],'answer':claim,'claim_evidence':{claim:[evidence.model_dump()]}})
        verdict=result['verdicts'][0]
        assert verdict['label']=='neutral' and verdict['verification_method']=='insufficient_evidence'
        assert '속성 직접 근거 없음' in verdict['explanation']
    finally:graph.close()
