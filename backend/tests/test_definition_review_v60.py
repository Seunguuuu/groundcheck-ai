"""Adversarial review of v59: regression reproduction without paid APIs."""
import pytest
from app.schemas import ExternalEvidence
from app.services.question_planning import validate_plan
from app.services.semantic_selection import select_passages
from app.services.tavily_search import parse_bodies

Q='가람은 누리인가요?';URL='https://www.nasa.gov/fixture'
FACT='가람은 다온 계열의 장치이다.'


def requirement():return validate_plan(Q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})[0]


@pytest.mark.parametrize('caveat',[
    '그러나 이 명칭은 가상의 예시이며 실제 분류는 아니다.',
    '다만 이 분류는 모형 내부에만 적용되고 실제 대상에는 적용되지 않는다.',
])
def test_short_definition_is_not_auto_retained_without_its_same_paragraph_caveat(caveat):
    raw=FACT+' '+caveat
    web='가람은 누리보다 이동 속도가 빠른 것으로 알려져 있습니다.'
    items=[ExternalEvidence(title='가람',url=URL,text=raw,source_type='government',score=.8),
        ExternalEvidence(title='가람',url='https://unknown.example.org/a',text=web,source_type='web',score=.8)]
    selected,audit=select_passages(Q,requirement(),items,lambda q,r,s:[s.index(web)])
    assert FACT not in [r.text for r in selected]
    assert not audit['retained_definition_ids']


def test_new_definition_reserves_do_not_evict_both_existing_introduction_slots():
    intros=['자료는 기록에 사용한 명칭의 범위와 적용 한계를 먼저 설명하는 원문이다.',
        '이 설명은 교육용 모형에 한정되며 실제 장치의 성능을 나타내지 않는 원문이다.']
    defs=['가람은 다온 계열에 속하는 장치의 총칭이다.', '가람은 마루 계열에 속하는 장치의 총칭이다.']
    topics=[f'가람과 누리는 구역 {i}에 등장하는 장치이며 분류 관계를 자세히 설명하는 원문이다.' for i in range(20)]
    raw='\n\n'.join([*intros,*topics,*defs])
    items=parse_bodies({'results':[{'url':URL,'raw_content':raw}]},{URL:{'title':'가람'}},'"가람" 누리 정의 분류 설명 본문',1)
    assert all(text in [r.text for r in items] for text in [*intros,*defs])
    assert len(items)<=10


def test_short_complete_typed_definition_is_not_rejected_by_whole_body_length_gate():
    raw='가람은 다온 계열에 속하는 장치의 총칭이다.'
    assert len(raw)<60
    items=parse_bodies({'results':[{'url':URL,'raw_content':raw}]},{URL:{'title':'가람'}},'"가람" 누리 정의 분류 설명 본문',1)
    assert [r.text for r in items]==[raw]


@pytest.mark.parametrize('separator',[' ','\n'])
def test_selector_cannot_choose_detached_direct_assertion_but_can_use_full_context(separator):
    lead='가람은 누리입니다.'
    raw=lead+separator+'그러나 이 진술은 가상 모형에만 적용되며 실제 대상의 분류가 아니다.'
    source=ExternalEvidence(title='가람',url=URL,text=raw,source_type='government',score=.8)
    seen=[]
    def choose(q,r,spans):seen.extend(spans);return [spans.index(raw)]
    selected,audit=select_passages(Q,requirement(),[source],choose)
    assert lead not in seen and raw in seen and selected[0].text==raw
    assert audit['window_rejection_counts']['정의 문장의 단락 문맥이 분리된 구간: 전체 문맥 필요']>=1
    assert not audit['truth_judgment']


@pytest.mark.parametrize('url,query,text',[
    ('https://unknown.example.org/a','"가람" 누리 정의','가람은 다온 계열에 속하는 장치의 총칭이다.'),
    (URL,'가람 누리 정의','가람은 다온 계열에 속하는 장치의 총칭이다.'),
    (URL,'"가람" 누리 정의','가람은 다온 계열의 장치인가요?'),
    (URL,'"가람" 누리 정의','만약 가람은 다온 계열의 장치이다.'),
    (URL,'"가람" 누리 정의','가람 분류 설명'),
])
def test_short_body_exception_does_not_admit_unknown_sources_questions_or_missing_subject_anchor(url,query,text):
    items=parse_bodies({'results':[{'url':url,'raw_content':text}]},{url:{'title':'가람'}},query,1)
    assert not items


def test_standalone_definition_and_separate_paragraph_stay_available_without_automatic_truth():
    other='가람은 설명 자료에 등장하며 지역마다 이용 방법이 서로 달라집니다.'
    raw=FACT+'\n\n'+other
    source=ExternalEvidence(title='가람',url=URL,text=raw,source_type='government',score=.8)
    selected,audit=select_passages(Q,requirement(),[source],lambda q,r,s:[s.index(FACT)])
    assert selected[0].text==FACT and not audit['truth_judgment']


def test_short_body_remains_verbatim_and_audited_without_generated_content_fallback():
    trace=[]
    raw='가람은 다온 계열에 속하는 장치의 총칭이다.'
    payload={'answer':'LLM이 만든 답변','results':[{'url':URL,'content':'검색 요약','raw_content':raw}]}
    selected=parse_bodies(payload,{URL:{'title':'가람'}},'"가람" 누리 정의',1,diagnostics=trace)
    assert [x.text for x in selected]==[raw] and trace[0]['short_body_definition_exception']
    assert not trace[0]['truth_judgment']
