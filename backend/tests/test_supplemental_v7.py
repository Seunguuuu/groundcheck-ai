from dataclasses import replace
from types import SimpleNamespace
import pytest
import app.graph as module
from app.graph import VerificationGraph
from app.schemas import ExternalEvidence
from app.services.relation_audit import event_bindings, audit_relations
from app.services.supplemental_research import plan_research, english_composition_passage


@pytest.mark.parametrize('text', [
    '정음의 반포에 앞서 1445년 한글로 된 최초의 문학 작품인 용비어천가가 완성되었다.',
    '한글 반포 이전인 1445년 용비어천가가 완성되었다.',
    '공장 개장을 앞두고 1996년 공사가 진행되었다.',
    '공장 개장 이후 2001년 공사가 진행되었다.',
])
def test_background_event_is_not_dated(text):
    assert event_bindings(text) == []


def test_real_publication_date_still_compared():
    assert event_bindings('훈민정음은 1446년에 반포되었다.')[0]['year'] == 1446
    assert audit_relations('훈민정음은 1445년에 반포되었다.',
        '훈민정음은 1446년에 반포되었다.')['requires_review']


def test_plan_is_attribute_based_bounded_and_does_not_repeat():
    plans = plan_research('달은 치즈로 만들어졌나요?', {'status':'abstained'}, set())
    assert len(plans) == 2
    assert all('치즈' not in p['query'] for p in plans)
    assert plan_research('달은 치즈로 만들어졌나요?', {'status':'abstained'}, {p['query'] for p in plans}) == []
    assert plan_research('달은 치즈로 만들어졌나요?', {'status':'answered'}, set()) == []


def source(text, **kwargs):
    return ExternalEvidence(title='Moon Composition',url='https://science.nasa.gov/moon/composition/',
        text=text,score=.9,source_type='government',**kwargs)


def test_english_original_scope_and_language_hold():
    req={'subject':'달','attribute':'composition'}
    original='And like Earth, the Moon consists of three main layers: a crust, a mantle, and a core.'
    selected=english_composition_passage(req,source(original))
    assert selected.text == original and selected.requires_language_review
    for bad in ['The Moon crust is made of minerals.', 'Aristotle believed the Moon is made of ether.',
                'The Moon may be made of cheese.', 'The Earth consists of a crust, mantle and core.']:
        assert english_composition_passage(req,source(bad)) is None
    assert english_composition_passage(req,source(original,content_kind='snippet')) is None
    layered='The Moon, like Earth, is a layered world with a core, a mantle, and a crust.'
    assert english_composition_passage(req,source(layered)).text == layered


@pytest.mark.parametrize('text', [
    '달은 희박한 가스층을 제외하고는 진정한 대기가 없다.',
    '달은 지구처럼 쌍극자 자기장을 가지고 있지 않지만 일부 회수된 암석은 자기화를 띤다.',
    '달은 에테르로 구성된다고 아리스토텔레스는 생각했다.',
])
def test_incidental_material_mention_is_not_composition(text):
    from app.services.question_coverage import focus_matches, question_requirements
    assert not focus_matches(question_requirements('달은 치즈로 만들어졌나요?')[0], text)


def state():
    return {'question':'달은 치즈로 만들어졌나요?', 'answer':'직접 근거가 없어 판단을 보류합니다.',
        'answer_coverage':{'status':'abstained','issues':['구성 성분 직접 답변 없음']},
        'verdicts':[], 'iteration':0}


def test_research_route_respects_conflict_and_budget(monkeypatch):
    monkeypatch.setattr(module,'settings',replace(module.settings,web_validation_enabled=True))
    graph=VerificationGraph()
    try:
        assert graph._route_after_verification(state()) == 'research'
        assert graph._route_after_verification({**state(),'iteration':2}) != 'research'
        assert graph._route_after_verification({**state(),'research_attempts':1}) != 'research'
        assert graph._route_after_verification({**state(),'question_retrieval':[{'status':'conflict'}]}) != 'research'
    finally: graph.close()


def test_new_evidence_regenerates_once_and_original_is_preserved(monkeypatch):
    graph=VerificationGraph()
    calls=[]
    monkeypatch.setattr(module,'search_external_sources',lambda query,**kw: SimpleNamespace(
        items=[source('The Moon consists of a crust, a mantle, and a core.')],error=None))
    monkeypatch.setattr(graph.llm,'generate',lambda q,e: calls.append(e) or '달은 지각과 맨틀, 핵으로 구성됩니다.')
    initial=state()
    try:
        result=graph._research(initial)
        assert len(calls)==1
        assert result['research_attempts']==1 and result['iteration']==1
        assert result['supplemental_research'][0]['language_review_required']
        assert initial['answer']=='직접 근거가 없어 판단을 보류합니다.'
        assert sum(len(r['evidence']) for r in result['supplemental_research'])==1
        assert result['question_evidence'][0]['source_url'].startswith('https://science.nasa.gov/')
    finally: graph.close()


def test_empty_research_makes_no_llm_call(monkeypatch):
    graph=VerificationGraph()
    monkeypatch.setattr(module,'search_external_sources',lambda *a,**kw: SimpleNamespace(items=[],error='TimeoutError'))
    monkeypatch.setattr(graph.llm,'generate',lambda *a: pytest.fail('No evidence: no LLM call'))
    try:
        result=graph._research(state())
        assert result['answer']==state()['answer']
        assert all(r['status']=='search_error' for r in result['supplemental_research'])
    finally: graph.close()


def test_conflicting_supplement_does_not_generate(monkeypatch):
    graph=VerificationGraph()
    monkeypatch.setattr(module,'search_external_sources',lambda *a,**kw: SimpleNamespace(items=[
        source('달은 암석으로 이루어져 있다.'),
        ExternalEvidence(title='달 구성', url='https://example.org/other', text='달은 기체로 이루어져 있다.',score=.9,source_type='government')],error=None))
    monkeypatch.setattr(graph.nli,'compare_sources',lambda *a:{'conflict':True,'directional_disagreement':False,
        'forward':{'label':'refuted','confidence':.99}, 'reverse':{'label':'refuted','confidence':.99}})
    monkeypatch.setattr(graph.llm,'generate',lambda *a: pytest.fail('Conflicting sources must not generate'))
    try:
        result=graph._research(state())
        assert result['generation_blocked']
        assert result['question_retrieval'][-1]['status']=='conflict'
        assert '모순' in result['answer']
    finally: graph.close()


def test_partial_context_trims_incidental_facts_without_changing_original(monkeypatch):
    graph=VerificationGraph()
    original='Minerals forming the lunar crust include oxygen and iron. The Moon highlands contain calcium.'
    monkeypatch.setattr(module,'search_external_sources',lambda *a,**kw: SimpleNamespace(items=[
        source('The Moon consists of a crust, a mantle, and a core.'),source(original)],error=None))
    seen=[]
    monkeypatch.setattr(graph.llm,'generate',lambda q,e: seen.extend(e) or '달은 지각과 맨틀, 핵으로 구성됩니다.')
    try:
        result=graph._research(state())
        assert any(e['text']==original for e in result['question_evidence'])
        assert any(e.text=='Minerals forming the lunar crust include oxygen and iron.' for e in seen)
        assert all('highlands' not in e.text for e in seen)
    finally: graph.close()
