"""Offline rhetoric regression; no provider calls or human-label changes."""
import json
from pathlib import Path
import pytest
from app.schemas import ExternalEvidence
from app.services.completion_policy import evidence_quality_reason
from app.services.semantic_selection import select_passages
from app.services.question_planning import validate_plan
from app.services.web_corroboration import assess_web_candidates


BAD = '왜 절지동물 거미는 곤충이 아닐까요? 정답은 신체 설계도에 숨어 있습니다.'


@pytest.mark.parametrize('text', [BAD, '왜 가람 장치가 멈췄을까요? 정답은 아래에 있습니다.',
    '정답은 다음에 공개됩니다.', '해답은 구조에 숨어 있습니다.', '어떤 장치인가요？'])
def test_rhetoric_is_not_evidence(text):
    assert evidence_quality_reason(text)


@pytest.mark.parametrize('text', ['정답은 17개입니다.', '이유는 열팽창 때문입니다.',
    '가람 장치는 전원이 없으면 작동하지 않습니다.',
    '연구팀에 따르면 가람 장치는 섭씨 20도에서만 작동합니다.'])
def test_factual_declarations_are_unchanged(text):
    assert evidence_quality_reason(text) is None


def test_only_rhetoric_never_calls_selector_or_comparison():
    q='거미는 곤충인가요?'
    req=validate_plan(q, {'intents':[{'subject':'거미','kind':'classification','keywords':[]}]})[0]
    item=ExternalEvidence(title='분류 설명',url='https://writer.example.org/a',text=BAD,score=.8,source_type='web')
    def never(*args): pytest.fail('provider must not run for rhetoric-only evidence')
    selected,audit=select_passages(q,req,[item],never)
    assert selected==[] and audit['candidates']==0 and audit['window_rejection_counts']
    approved,audit=assess_web_candidates(q,[item],never,allow_single=True)
    assert approved==[] and audit['rejected'] and not audit['automatic_verified']
    assert item.text==BAD


def test_real_explanation_child_retains_condition_negation_and_attribution():
    q='가람 장치는 언제 작동하나요?'
    req=validate_plan(q, {'intents':[{'subject':'가람 장치','kind':'relation','keywords':[]}]})[0]
    fact='연구팀에 따르면 가람 장치는 전원이 없으면 작동하지 않습니다.'
    text='가람 장치는 언제 작동할까요? 정답은 아래에 있습니다. '+fact
    item=ExternalEvidence(title='장치 설명',url='https://example.org/a',text=text,score=.8)
    seen=[]
    def selector(q,r,spans):
        seen.extend(spans)
        return [spans.index(fact)]
    selected,_=select_passages(q,req,[item],selector)
    assert selected[0].text==fact and fact in text
    assert not any('?' in s for s in seen)
    assert item.text==text


def test_archived_live_bad_candidate_is_rejected_without_mutation():
    path=Path(__file__).resolve().parents[2]/'test-results/v48-two-20261107/L002.json'
    before=path.read_bytes()
    data=json.loads(before)
    # Locate the exact stored passage without assuming response envelope shape.
    def texts(value):
        if isinstance(value,dict):
            for child in value.values(): yield from texts(child)
        elif isinstance(value,list):
            for child in value: yield from texts(child)
        elif isinstance(value,str): yield value
    assert BAD in set(texts(data))
    assert evidence_quality_reason(BAD)
    assert path.read_bytes()==before
