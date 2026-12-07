from types import SimpleNamespace

import pytest

import app.graph as module
from app.schemas import ExternalEvidence
from app.services.event_comparison_scope import distinct_date_events, event_answer_sources
from app.services.question_planning import validate_plan
from app.services.source_comparison_scope import compare_scoped_sources
from app.services.web_retrieval import WebSearchResult


Q='경복궁은 1867년에 처음 창건되었다.'
FOUNDING='경복궁은 1395년에 창건한 조선 왕조 제일의 법궁(法宮, 임금이 사는 궁궐)이다.'
REBUILT='경복궁은 1592년(선조 25) 임진왜란으로 소실되었는데 그 후 복구되지 못하였다가 270여년이 지난 1867년(고종 4)에 다시 지어졌다.'
MIXED='1395년 태조 이성계의 한양 천도를 계기로 창건되었으며 1592년 임진왜란으로 인해 불탄 이후 법궁의 역할을 창덕궁에 넘겨주었다가 1865년(고종 2년)에 흥선대원군의 명으로 중건되었다.'


def test_recorded_pair_distinguishes_background_years_from_requested_event():
    pair=compare_scoped_sources(Q,{'text':REBUILT},{'text':MIXED},
                                lambda *_:pytest.fail('do not compare unrelated event as answer conflict'))
    assert not pair['conflict'] and not pair['nli_evaluated']
    assert pair['scope_alignment']['background_date_disagreements']==[
        {'event':'reconstruction','left_years':[1867],'right_years':[1865]}]
    assert distinct_date_events(Q,FOUNDING,MIXED) is None


def test_same_requested_event_different_year_is_not_excluded():
    other=FOUNDING.replace('1395','1396')
    assert distinct_date_events(Q,FOUNDING,other) is None
    pair=compare_scoped_sources(Q,{'text':FOUNDING},{'text':other},lambda *_:{'conflict':True})
    assert pair['conflict'] and pair['nli_evaluated']
    assert not event_answer_sources(Q,[{'subject':'경복궁'}],[
        {'text':t,'source_type':'government','source_url':'https://example.gov.kr/evidence'} for t in (FOUNDING,other)])


def test_archived_case_research_keeps_answer_and_preserves_off_scope_evidence(monkeypatch):
    graph=object.__new__(module.VerificationGraph)
    intent=validate_plan(Q,{'intents':[{'subject':'경복궁','kind':'year','keywords':['창건'],
        'search_keywords':['창건'],'condition_keywords':[]}]})[0]
    def source(text,path):
        return ExternalEvidence(text=text,title=path,url=f'https://example.go.kr/{path}',source_type='government',score=.8)
    first,second=source(FOUNDING,'founding'),source(REBUILT,'rebuilding')
    existing={'text':MIXED,'source_type':'encyclopedia','source_url':'https://example.org/history',
              'score':.8,'id':'old','source':'background'}
    monkeypatch.setattr(module,'plan_research',lambda *_args,**_kwargs:[{**intent,'query':'경복궁 창건 연도'}])
    monkeypatch.setattr(module,'search_external_sources',lambda *_args,**_kwargs:WebSearchResult([first,second]))
    monkeypatch.setattr(module,'select_passages',lambda *_args,**_kwargs:([first,second],{'status':'selected'}))
    graph.nli=SimpleNamespace(compare_sources=lambda *_:pytest.fail('no full-passage NLI for the archived pairs'))
    def generate(_question,evidence,*_):
        assert [e.text for e in evidence]==[FOUNDING]
        return '경복궁은 1395년에 창건되었다.'
    graph.llm=SimpleNamespace(generate=generate, select_question_sentences=lambda *_:[])
    updated=graph._research({'question':Q,'question_intents':[intent],'question_evidence':[existing],
        'answer':'경복궁은 1395년에 창건되었고 1865년에 중건되었다.'})
    assert not updated['generation_blocked'] and '1395' in updated['answer']
    assert [e['text'] for e in updated['question_evidence']]==[FOUNDING]
    receipt=updated['supplemental_research'][-1]['event_scope_answer']
    assert {e['text'] for e in receipt['review_only']}=={MIXED,REBUILT}
    assert receipt['background_date_disagreements'][0]['event']=='reconstruction'
