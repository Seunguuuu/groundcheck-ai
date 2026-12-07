"""Offline quality regression, not human gold or measured NLI accuracy."""
import json
from pathlib import Path
import pytest
from app.schemas import ExternalEvidence
from app.services.passage_quality import content_runs
from app.services.completion_policy import evidence_quality_reason
from app.services.classification_relevance import subject_definition_context
from app.services.semantic_selection import select_passages
from app.services.question_planning import validate_plan
from app.services.web_corroboration import assess_web_candidates
from app.services.response_delivery import response_delivery


@pytest.mark.parametrize('text', ['* **주제어**가람 / 누리', '* **저작권**연구소',
    '* **미디어 ID**a70d8654', '# [블로그](/Recommendation.naver)',
    '## [카테고리 이동](#) [작성자](/PostList?blogId=abc)'])
def test_explicit_metadata_and_navigation_not_body(text):
    assert content_runs(text)==[] and evidence_quality_reason(text)


@pytest.mark.parametrize('text', ['논문은 주제어를 다섯 개 사용합니다.',
    '저작권은 창작물에 대한 권리입니다.', '미디어 ID는 데이터를 식별하는 값입니다.'])
def test_metadata_words_in_explanations_survive(text):
    assert content_runs(text)==[text] and evidence_quality_reason(text) is None


def item(text,url='https://writer.example.org/a',kind='web'):
    return ExternalEvidence(title='분류 설명',url=url,text=text,score=.8,source_type=kind)


def never(*args):pytest.fail('No provider call allowed')


def test_related_comparison_not_direct_classification_evidence():
    text='가람은 누리보다는 다른 장치들과 더 가까운 구조로 볼 수 있습니다.'
    rows,audit=assess_web_candidates('가람은 누리인가요?',[item(text)],never,allow_single=True)
    assert rows==[] and audit['rejected'][0]['reason']=='classification_not_direct'


def test_even_direct_single_web_requires_another_publisher_for_classification():
    rows,audit=assess_web_candidates('가람은 누리인가요?',[
        item('가람은 누리입니다. 이는 장치의 기본 분류를 설명하는 본문입니다.')],never,allow_single=True)
    assert rows==[] and audit['status']=='independent_source_required'
    assert not audit['automatic_verified']


def test_definition_retention_is_not_an_inferred_negative():
    q='가람은 누리인가요?'
    assert subject_definition_context(q,'가람은 다온 계열의 장치이다.')
    assert subject_definition_context(q,'가람은 누리가 아닙니다.')
    assert not subject_definition_context(q,'가람은 다온 계열이라고 추정합니다.')
    assert not subject_definition_context(q,'다른 장치는 다온 계열이다.')


def test_only_web_choice_preserves_existing_source_typed_definition_verbatim():
    q='가람은 누리인가요?'
    req=validate_plan(q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})[0]
    web='가람은 누리보다는 다른 장치들과 더 가까운 구조로 볼 수 있습니다.'
    definition='가람은 다온 계열의 장치이다.'
    original=[item(web),item(definition,'https://reference.example.org/a','encyclopedia')]
    selected,audit=select_passages(q,req,original,lambda q,r,spans:[spans.index(web)],require_literal_subject=False)
    assert {s.text for s in selected}=={web,definition}
    assert audit['retained_definition_ids'] and not audit['definition_retention_is_truth_judgment']
    assert len(audit['model_selected_ids'])==1
    assert original[1].text==definition


def test_selector_failure_does_not_use_definition_reserve():
    q='가람은 누리인가요?'
    req=validate_plan(q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})[0]
    def broken(*args):raise ValueError('invalid output')
    rows,audit=select_passages(q,req,[item('가람은 다온 계열의 장치이다.','https://reference.example.org/a','encyclopedia')],broken)
    assert rows==[] and audit['status']=='failed'


def test_live_failure_replay_does_not_admit_blog_comparison():
    path=Path(__file__).resolve().parents[2]/'test-results/v49-two-20261107/L002.json'
    before=path.read_bytes();record=json.loads(before)
    result=record['result'];e=result['verdicts'][0]['evidence']
    rows,audit=assess_web_candidates(record['question'],[item(e['text'],e['source_url'])],never,allow_single=True)
    assert rows==[] and audit['rejected'][0]['reason']=='classification_not_direct'
    assert path.read_bytes()==before


def test_web_delivery_name_does_not_claim_crosschecking():
    coverage={'web_corroboration':{'requires_human_review':True}}
    d=response_delivery('needs_review','후보 답변',[{}],coverage)
    assert d['kind']=='provisional_web_answer'
    assert not d['automatic_verification_completed'] and not d['source_consistency_is_factual_truth']


def test_graph_uses_retained_reference_instead_of_single_blog(monkeypatch):
    from dataclasses import replace
    from types import SimpleNamespace
    import app.graph as module
    q='가람은 누리인가요?'
    req=validate_plan(q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})[0]
    web='가람은 누리보다는 다른 장치들과 더 가까운 구조로 볼 수 있습니다.'
    definition='가람은 다온 계열의 장치이다.'
    items=[item(web),item(definition,'https://reference.example.org/a','encyclopedia')]
    g=module.VerificationGraph()
    monkeypatch.setattr(module,'settings',replace(module.settings,web_validation_enabled=True))
    monkeypatch.setattr(module,'search_external_sources',lambda *a,**kw:SimpleNamespace(items=items,error=None,diagnostics={}))
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda q,r,spans:[spans.index(web)])
    monkeypatch.setattr(g.nli,'compare_sources',never)
    monkeypatch.setattr(g.llm,'generate',never)
    result=g._retrieve_question_evidence({'question':q,'question_intents':[req]})
    assert [e['text'] for e in result['question_evidence']]==[definition]
    assert not result['provisional_evidence']
    assert result['web_lead_candidates']  # Blog remains a discovery lead only.
    g.close()
