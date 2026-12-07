from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import app.graph as graph_module
from app.schemas import ExternalEvidence
from app.services.search_quality import primary_origin_retry
from app.services.verification_followthrough import progress_audit
from app.services.web_retrieval import WebSearchResult


ARCHIVE=Path(__file__).resolve().parents[2]/'test-results/v135-live-three/jobs.jsonl'
DIRECT='달의 위상 변화는 지구의 그림자가 달을 가리기 때문에 발생하는 것이 아닙니다.'
OPPOSITE='달의 위상 변화는 지구의 그림자가 달을 가리기 때문에 발생합니다.'
BACKGROUND='달의 위상 변화는 관측자가 보는 밝은 면이 바뀌기 때문에 발생합니다.'


@pytest.fixture
def archive_graph(monkeypatch):
    monkeypatch.setattr(graph_module,'settings',replace(graph_module.settings,web_validation_enabled=True,max_iterations=2))
    graph=object.__new__(graph_module.VerificationGraph)
    if not ARCHIVE.is_file():pytest.skip('Recorded local v135 run unavailable')
    records={}
    for line in ARCHIVE.read_text(encoding='utf-8-sig').splitlines():
        row=json.loads(line)
        if row['kind']!='result':continue
        r=row['response']['result'];coverage=r['answer_coverage']
        records[row['case']]={**r,'question_intents':coverage['question_plan']['intents'],
            # Successful API envelopes carry a final user-facing note, not
            # the empty internal stop_reason used to decide completion.
            'stop_reason':'' if r['completion_kind']=='automatic_verified' else r['stop_reason'],
            'provisional_evidence':[e for e in r['question_evidence'] if e.get('source_type')=='web'],
            'question_retrieval':coverage['retrieval'], 'supplemental_research':coverage.get('supplemental_research',[])}
    return graph,records


def test_paired_routes_with_recorded_baseline_inputs(archive_graph,monkeypatch):
    graph,records=archive_graph
    monkeypatch.setattr(graph_module,'search_external_sources',lambda *_a,**_kw: pytest.fail('no live search'))
    new={key:graph._route_after_verification(state) for key,state in records.items()}
    # Ablation: disable only the added routing branch, keeping the frozen
    # inputs (including v135 NLI predictions) unchanged.
    monkeypatch.setattr(graph_module,'primary_origin_retry',lambda s:
        req if (req:=primary_origin_retry(s)) and req.get('primary_origin_trigger')!='causal_direct_origin' else None)
    old={key:graph._route_after_verification(state) for key,state in records.items()}
    assert old['Q03']=='human_review' and new['Q03']=='research'
    assert new['Q01']==old['Q01']=='complete'
    assert new['Q02']==old['Q02']


@pytest.mark.parametrize('update',[{'research_attempts':1},{'iteration':1},
    {'document_text':'사용자 문서'},{'question_retrieval':[{'status':'search_error'}]},
    {'question_retrieval':[{'comparison_uncertain':True}]}])
def test_no_primary_search_for_budget_exhaustion_documents_or_processing_errors(archive_graph,update):
    _,records=archive_graph
    assert primary_origin_retry({**records['Q03'],**update}) is None


@pytest.mark.parametrize(('kind','text','attempt'),[
    ('encyclopedia',BACKGROUND,True),
    ('government',BACKGROUND,True),
    ('government',DIRECT,False),
    ('encyclopedia',DIRECT,False),
    ('government',DIRECT+' '+OPPOSITE,False),
])
def test_source_tier_does_not_substitute_for_direct_causality(archive_graph,kind,text,attempt):
    graph,records=archive_graph
    original=records['Q03']
    existing=[{**original['question_evidence'][0],'text':text,'source_type':kind,
        'source_url':'https://example.org/causal-scope-fixture'}]
    state={**original,'provisional_evidence':[],'question_evidence':existing}
    if attempt:
        assert primary_origin_retry(state)['primary_origin_trigger']=='causal_direct_origin'
        assert graph._route_after_verification(state)=='research'
    else:
        assert primary_origin_retry(state) is None


def test_background_remains_when_focused_search_has_no_direct_body(archive_graph,monkeypatch):
    graph,records=archive_graph
    original=records['Q03']
    body={**original['question_evidence'][0],'text':BACKGROUND,'source_type':'encyclopedia',
        'source_url':'https://example.org/example-background'}
    state={**original,'provisional_evidence':[],'question_evidence':[body]}
    calls=[]
    monkeypatch.setattr(graph_module,'search_external_sources',
        lambda q,**kw: calls.append(q) or WebSearchResult([hit(BACKGROUND)]))
    graph.llm=SimpleNamespace(generate=lambda *_:pytest.fail('no new direct original for regeneration'))
    graph.nli=SimpleNamespace(compare_sources=lambda *_:pytest.fail('no direct source pair to compare'))
    update=graph._research(state)
    assert update['answer']==state['answer'] and update['question_evidence']==[body]
    assert not update['supplemental_research'][-1]['replaced_provisional_context']
    assert len(calls)==2 and primary_origin_retry({**state,**update}) is None


def test_contrast_retry_can_adopt_an_explicit_refutation(archive_graph,monkeypatch):
    graph,records=archive_graph
    state=records['Q03'];calls=[];generated=[]
    contrast='달의 위상 변화는 지구의 그림자가 달을 가리기 때문이 아니라 햇빛을 받는 부분의 관측 방향 변화 때문에 발생합니다.'
    def search(q,**_):
        calls.append(q)
        return WebSearchResult([hit(contrast)] if '차이 구분' in q else [hit(BACKGROUND)])
    monkeypatch.setattr(graph_module,'search_external_sources',search)
    graph.llm=SimpleNamespace(generate=lambda _q,es,*_args: generated.extend(e.text for e in es) or contrast)
    graph.nli=SimpleNamespace(compare_sources=lambda *_:dict(conflict=False,directional_disagreement=False))
    update=graph._research(state)
    assert len(calls)==2 and generated==[contrast]
    assert update['question_evidence'][0]['text']==contrast
    assert update['supplemental_research'][-1]['causal_search']['role']=='cause_effect_contrast'
    assert update['supplemental_research'][-1]['direct_primary_count']==1


def test_contrast_search_stops_on_provider_block(archive_graph,monkeypatch):
    graph,records=archive_graph;calls=[]
    monkeypatch.setattr(graph_module,'search_external_sources',
        lambda q,**_: calls.append(q) or WebSearchResult([],error='unavailable'))
    assert graph._research(records['Q03'])['supplemental_research'][-1]['status']=='search_error'
    assert len(calls)==1


def hit(text,kind='body',url='https://www.nasa.gov/fixture-v138'):
    # Simulated provider payload; these URLs/quotes are not published sources.
    return ExternalEvidence(title='가상 기관 원문 테스트',url=url,text=text,score=.99,
                            source_type='government',content_kind=kind)


@pytest.mark.parametrize(('hits','accepted','conflict'),[
    ([hit(DIRECT),hit(BACKGROUND)],1,False),
    ([hit(BACKGROUND),hit(DIRECT,'snippet')],0,False),
    ([hit(DIRECT.replace('달의 위상','일부 달의 위상'))],0,False),
    ([hit(DIRECT),hit(OPPOSITE,url='https://www.nasa.gov/fixture-second')],0,True),
    ([],0,False),
])
def test_research_admits_only_direct_government_or_academic_bodies(archive_graph,monkeypatch,hits,accepted,conflict):
    graph,records=archive_graph;state=records['Q03'];calls=[];generation=[]
    monkeypatch.setattr(graph_module,'search_external_sources',lambda q,**kw: calls.append(q) or WebSearchResult(hits))
    graph.llm=SimpleNamespace(generate=lambda _q,items,*_rest: generation.extend(e.text for e in items) or '재검증할 답변입니다.')
    graph.nli=SimpleNamespace(compare_sources=lambda *_:dict(conflict=False,directional_disagreement=False))
    update=graph._research(state)
    row=update['supplemental_research'][-1]
    assert len(calls)==(1 if accepted or conflict else 2)
    assert '"달의 위상 변화" "지구의 그림자가 달을 가리기"' in calls[0]
    if len(calls)==2:assert '차이 구분' in calls[1]
    assert row['replaced_provisional_context'] is bool(accepted)
    assert row['conflict'] is conflict
    assert generation==([DIRECT] if accepted else [])
    assert not primary_origin_retry({**state,**update})
    if not (accepted or conflict):
        assert update['answer']==state['answer']
        assert update['provisional_evidence']==state['provisional_evidence']
    if accepted:
        assert not update['provisional_evidence'] and not update['generation_blocked']


@pytest.mark.parametrize(('coverage','verdicts','count','reason'),[
    ({'retrieval':[{'status':'insufficient','candidates':0}]},[],0,'search_no_results'),
    ({'retrieval':[{'status':'insufficient','candidates':3}]},[],0,'no_direct_evidence'),
    ({'supplemental_research':[{'status':'no_new_evidence','candidates':0,
        'primary_origin_trigger':'causal_direct_origin','direct_primary_count':0}]},[],1,'no_direct_evidence'),
    ({},[{'label':'neutral','verification_method':'nli'}],1,'nli_neutral'),
    ({'polarity_audit':{'comparisons':[{'status':'processing_failed'}]}},[],1,'nli_processing_error'),
    ({'retrieval':[{'status':'search_error','candidates':0}]},[],0,'processing_or_provider_error'),
    ({'retrieval':[{'status':'insufficient'}]},[],0,'no_adopted_evidence'),
])
def test_bottleneck_is_observed_not_guessed(coverage,verdicts,count,reason):
    state={'question_evidence':[{'id':'source'}]*count}
    assert progress_audit(state,coverage,verdicts,{},'human_review')['bottleneck']==reason
