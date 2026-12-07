from dataclasses import replace
from types import SimpleNamespace

import pytest

from app.services.search_quality import primary_origin_retry
from app.services.question_planning import exact_relation_plan


Q='목성은 토성보다 지름이 작다.'
A='토성은 목성보다 지름이 작습니다.'
WEB={'source_type':'web','source_url':'https://example.org/planet','text':A,'id':'old','source':'fixture','score':.8}


def state(**updates):
    return {'question':Q,'question_intents':exact_relation_plan(Q),'provisional_evidence':[WEB],
            'question_evidence':[WEB],'verdicts':[{'label':'supported','claim':A}],
            'answer':A,'answer_coverage':{'status':'answered'},**updates}


@pytest.mark.parametrize('blocked',[
    {'research_attempts':1}, {'document_text':'자료'}, {'claims_truncated':True},
    {'question_retrieval':[{'status':'conflict'}]}, {'question_retrieval':[{'infrastructure_blocked':True}]},
    {'question_evidence':[{**WEB,'source_type':'government'}]},
    {'question_retrieval':[{'query':'Jupiter Saturn mean diameter data comparison table 기관 원문'}]},
    {'question':'개인정보 확인'}, {'generation_blocked':True},
])
def test_retry_fails_closed(blocked):
    assert primary_origin_retry(state(**blocked)) is None


def test_web_review_uses_single_existing_research_slot(monkeypatch):
    import app.graph as module
    monkeypatch.setattr(module,'settings',replace(module.settings,web_validation_enabled=True,max_iterations=2))
    graph=module.VerificationGraph()
    calls=[]
    monkeypatch.setattr(module,'search_external_sources',lambda q,**kw:calls.append(q) or SimpleNamespace(items=[],error=None))
    initial=state()
    assert graph._route_after_verification(initial)=='research'
    update=graph._research(initial)
    assert calls==['Jupiter Saturn mean diameter data comparison table 기관 원문']
    assert update['supplemental_research'][-1]['primary_origin_retry']
    assert update['answer']==A and update['provisional_evidence']==[WEB]
    assert graph._route_after_verification({**initial,**update})=='human_review'
    graph.close()
