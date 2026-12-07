import pytest
from app.services.question_coverage import question_requirements, assess_answer, focus_matches
from app.services.reference_sources import contains_subject

@pytest.mark.parametrize('question,subject,attribute', [
    ('태양계의 행성은 몇 개인가요?', '태양계', 'count'),
    ('태양계 행성이 9개인 건 맞나요?', '태양계', 'count'),
    ('금성에는 자연위성이 하나 있죠?', '금성', 'satellite_presence'),
    ('국제단위계에서 길이의 기본 단위는 무엇인가요?', '길이', 'unit'),
    ('길이의 SI 기본 단위는 킬로그램이죠?', '길이', 'unit'),
    ('지구는 태양을 공전하지 않는다는 말이 맞나요?', '지구', 'orbit'),
])
def test_specific_intent_before_broad_classification(question, subject, attribute):
    req = question_requirements(question)
    assert [(r['subject'], r['attribute']) for r in req] == [(subject, attribute)]
    assert '9개' not in req[0]['query'] and '않' not in req[0]['query']

def test_compound_subjects_searched_separately():
    req = question_requirements('금성과 수성 중 자연위성을 가진 행성이 있나요?')
    assert [(r['subject'], r['attribute']) for r in req] == [('금성','satellite_presence'), ('수성','satellite_presence')]
    assert assess_answer('금성과 수성 중 자연위성을 가진 행성이 있나요?', '금성에는 자연위성이 없습니다. 수성에는 자연위성이 없습니다.')['status'] == 'answered'

@pytest.mark.parametrize('question,answer', [
    ('태양계의 행성은 몇 개인가요?', '태양계의 행성은 8개입니다.'),
    ('길이의 SI 기본 단위는 무엇인가요?', '미터는 길이의 SI 기본 단위입니다.'),
    ('지구는 태양을 공전하나요?', '지구는 태양을 공전합니다.'),
])
def test_direct_answer_coverage(question, answer):
    assert assess_answer(question, answer)['status'] == 'answered'

@pytest.mark.parametrize('text', ['태양의 구성 원소2.3.', '2.2.태양의 구성 원소(', '태양 구성 성분은 무엇인가요?'])
def test_composition_headings_are_not_evidence(text):
    assert not focus_matches(question_requirements('태양 구성 성분')[0], text)

def test_count_rejects_other_attribute():
    req = question_requirements('태양계의 행성은 몇 개인가요?')[0]
    assert not focus_matches(req, '태양계는 태양을 중심으로 하는 행성계이다.')
    assert not focus_matches(req, '태양계의 위성은 8개이다.')

def test_topic_location_particle_is_preserved():
    assert contains_subject('금성', '금성에는 자연위성이 없다.')

def test_citizen_article_never_auto_completes_just_due_to_government_domain(monkeypatch):
    from app.graph import VerificationGraph
    from app.schemas import Evidence
    graph = VerificationGraph()
    monkeypatch.setattr(graph.nli, 'predict', lambda *args: {'label':'supported', 'confidence':.99,
        'probabilities': {'supported':.99,'refuted':.005,'neutral':.005}})
    claim = '태양은 항성입니다.'
    e = Evidence(id='citizen',text=claim,source='국민기자 기사',source_type='government',
        source_url='https://www.korea.kr/news/reporterView.do?newsId=test',score=1).model_dump()
    state={'question':'태양은 항성인가요?', 'answer':claim,'claims':[claim], 'claim_evidence':{claim:[e]}}
    state.update(graph._verify(state))
    assert '국민기자' in state['stop_reason']
    assert graph._route_after_verification(state) == 'human_review'
    graph.close()
