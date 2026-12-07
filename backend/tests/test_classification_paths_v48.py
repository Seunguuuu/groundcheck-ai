"""Synthetic relation logic, not a class-answer dictionary or human gold."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import json
import pytest
from app.services.classification_relations import relation_candidates
from app.services.classification_relevance import classification_search
from app.services.supplemental_research import plan_research
from app.services.nli_input import plain_inline

Q='가람은 하늘인가요?'
def item(text,url='https://www.nasa.gov/fixture'):
    return {'id':'e','text':text,'source_url':url,'source_type':'government','source':'synthetic fixture','score':1.}
def req():return {'subject':'가람','attribute':'planned_fact','plan_kind':'classification','query':'가람 분류','focus_terms':['하늘'],'scope_terms':[]}


def test_queries_preserve_both_question_targets_without_answer_or_extra_requests():
    plans=[classification_search(Q,req(),phase) for phase in ['initial','research','repair']]
    assert len({p['query'] for p in plans})==3
    assert all('가람' in p['query'] and '하늘' in p['query'] and '아니다' not in p['query'] for p in plans)
    assert all(p['additional_search_requests']==0 and not p['truth_judgment'] for p in plans)


def test_membership_can_extend_only_over_explicit_subclass_and_preserves_source():
    text='가람은 누리에 속합니다. 누리는 하늘의 하위 분류입니다.'
    data=[item(text)];before=deepcopy(data);audit=relation_candidates(Q,data)
    assert audit['status']=='path_candidate' and audit['paths'][0]['relation']=='positive_path_candidate'
    assert len(audit['paths'][0]['edge_ids'])==2 and not audit['automatic_verified']
    assert audit['requires_semantic_review'] and audit['nli_prediction'] is None
    for edge in audit['edges']:
        plain,_=plain_inline(edge['quote'])
        assert plain[edge['plain_start']:edge['plain_end']]==edge['extracted_sentence']
        assert edge['quote']==text and edge['source_url']==data[0]['source_url'] and not edge['nli_evaluated']
    assert data==before


def test_membership_not_transitive_and_siblings_not_assumed_disjoint():
    a=relation_candidates(Q,[item('가람은 누리에 속합니다. 누리는 하늘에 속합니다.')])
    assert not a['paths']
    b=relation_candidates('가람은 다온인가요?',[item('가람은 누리에 속합니다. 누리는 하늘의 하위 분류입니다. 다온은 하늘의 하위 분류입니다.')])
    assert not b['paths'] and all(e['relation']!='disjoint_with' for e in b['edges'])


def test_negative_path_requires_explicit_disjoint_relation_and_conflicts_kept():
    text='가람은 누리에 속합니다. 누리와 하늘은 서로 배타적인 분류입니다.'
    a=relation_candidates(Q,[item(text)])
    assert [p['relation'] for p in a['paths']]==['negative_path_candidate']
    b=relation_candidates(Q,[item(text+' 가람은 하늘에 속합니다.')])
    assert b['status']=='conflicting_paths' and not b['automatic_verified']


@pytest.mark.parametrize('text',[
    '누리와 하늘은 서로 다른 분류입니다.',
    '만약 가람은 누리에 속합니다.',
    '가람은 누리에 속한다고 주장합니다.',
    '가람은 누리에 속하지 않을 가능성이 있습니다.',
])
def test_unknown_conditional_or_merely_different_classes_never_create_edges(text):
    assert relation_candidates(Q,[item(text)])['edges']==[]


def test_unknown_web_or_bad_body_not_promoted_to_relation_proof():
    row=item('가람은 하늘에 속합니다.','https://unknown.example.org/a');row['source_type']='web'
    assert not relation_candidates(Q,[row])['edges']
    row=item('가람은 하늘에 속합니다.');row['content_kind']='snippet'
    assert not relation_candidates(Q,[row])['edges']


def test_frontier_query_only_discovery_and_budget_is_replaced():
    audit=relation_candidates(Q,[item('가람은 누리에 속합니다.')])
    coverage={'status':'partial','checks':[],'polarity_audit':{'requires_review':True},'classification_relations':audit}
    rows=plan_research(Q,coverage,set(),[req()])
    assert len(rows)==1 and all(x in rows[0]['query'] for x in ['가람','하늘','누리'])
    assert '아니다' not in rows[0]['query'] and not plan_research(Q,coverage,{rows[0]['query']},[req()])


def test_graph_initial_query_does_not_drop_class_target(monkeypatch):
    import app.graph as gm
    monkeypatch.setattr(gm,'settings',replace(gm.settings,web_validation_enabled=True))
    g=gm.VerificationGraph();calls=[]
    monkeypatch.setattr(gm,'search_external_sources',lambda q,**kw:calls.append(q) or SimpleNamespace(items=[],error=None,diagnostics={}))
    result=g._retrieve_question_evidence({'question':Q,'question_intents':[req()]})
    assert len(calls)==1 and '가람' in calls[0] and '하늘' in calls[0]
    assert result['question_retrieval'][0]['classification_search']['truth_judgment'] is False
    g.close()


def test_archived_spider_definitions_do_not_invent_exclusive_class_edges():
    path=Path(__file__).resolve().parents[2]/'test-results/v47-two-20261107/L002.json'
    raw=path.read_bytes();r=json.loads(raw)['result']
    evidence=[v['evidence'] for v in r['verdicts'] if v.get('evidence')]
    audit=relation_candidates(r['question'],evidence)
    assert not audit['automatic_verified'] and not audit['paths'] and path.read_bytes()==raw
