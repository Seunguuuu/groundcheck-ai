"""Offline source/query regression; no live APIs or model-success claims."""
import json
from pathlib import Path
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
import pytest
from app.services.attribute_search import focused_search,attribute_priority
from app.services.classification_relations import relation_candidates
from app.services.classification_relevance import classification_search
from app.services.nli_input import plain_inline
from app.services.question_planning import validate_plan
from app.services.supplemental_research import plan_research
from app.services.retrieval import requested_value_bonus
from app.services.semantic_selection import select_passages
from app.schemas import ExternalEvidence


ROOT=Path(__file__).resolve().parents[2]


@pytest.mark.parametrize('question,axis',[
    ('가람은 이 지역에서 가장 뜨거운 장소인가요?','temperature'),
    ('가람은 이 지역에서 가장 추운 장소인가요?','temperature'),
    ('가람은 누리보다 가장 빠른 장치인가요?','speed'),
    ('가람은 가장 무거운 장치인가요?','mass')])
def test_queries_copy_scope_and_do_not_guess_answers(question,axis):
    req={'subject':'가람'};before=deepcopy(req)
    plans=[focused_search(question,req,phase) for phase in ['initial','research','repair']]
    assert all(p['axis']==axis and p['additional_search_requests']==0 and not p['truth_judgment'] for p in plans)
    assert all(question[:-4] in p['query'] for p in plans)
    assert len({p['query'] for p in plans})==3 and req==before


def test_opposite_values_and_negation_have_same_retrieval_weight():
    q='가람은 가장 뜨거운 장소인가요?'
    yes='가람은 온도가 가장 높은 장소입니다.'
    no='가람은 온도가 가장 높은 장소가 아닙니다.'
    assert attribute_priority(q,yes)==attribute_priority(q,no)>.0
    assert requested_value_bonus(q,no)>requested_value_bonus(q,'가람은 가장 밝은 장소입니다.')
    assert focused_search('가람은 뜨거운가요?',{'subject':'가람'}) is None
    assert focused_search('가람은 가장 빠르고 무거운가요?',{'subject':'가람'}) is None


def test_original_attribute_ranks_body_before_unrelated_intro():
    q='가람은 가장 뜨거운 장소인가요?'
    req=validate_plan(q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})[0]
    intro='가람은 가장 밝은 장소로 알려져 있습니다.'
    fact='가람은 온도가 가장 높은 장소가 아닙니다.'
    paragraphs=[intro]*30+[fact]
    items=[ExternalEvidence(title='가람',url='https://example.org/a',text=t,score=.5) for t in paragraphs]
    seen=[]
    def selector(q,r,spans):seen.extend(spans);return []
    select_passages(q,req,items,selector,require_literal_subject=False)
    assert seen[0]==fact


def test_definition_parentheses_extract_membership_but_not_sibling_exclusion():
    row={'id':'fixture','text':'가람(別名)은 누리(Nuri)에 속하는 다온의 총칭이다.',
        'source_url':'https://www.nasa.gov/fixture','source_type':'government'}
    before=deepcopy(row)
    audit=relation_candidates('가람은 하늘인가요?',[row])
    assert len(audit['edges'])==1
    edge=audit['edges'][0]
    assert (edge['subject'],edge['relation'],edge['object'])==('가람','member_of','다온')
    assert audit['frontier_terms']==['다온'] and audit['paths']==[] and not audit['automatic_verified']
    plain,_=plain_inline(edge['quote'])
    assert plain[edge['plain_start']:edge['plain_end']]==edge['extracted_sentence'] and row==before
    row['text']='만약 '+row['text']
    assert relation_candidates('가람은 하늘인가요?',[row])['edges']==[]


def test_actual_whale_definition_now_produces_discovery_frontier_without_truth_claim():
    path=ROOT/'test-results/v50-new-two-20261107/N001.json'
    before=path.read_bytes();record=json.loads(before)
    evidence=[v['evidence'] for v in record['result']['verdicts']]
    audit=relation_candidates(record['question'],evidence)
    assert audit['frontier_terms']==['포유류'] and audit['paths']==[]
    assert audit['edges'][0]['quote']==evidence[0]['text'] and not audit['automatic_verified']
    req={'subject':'고래','plan_kind':'classification','scope_terms':[]}
    discovery=classification_search(record['question'],req,'research',audit)
    assert all(word in discovery['query'] for word in ['고래','어류','포유류'])
    assert path.read_bytes()==before


def test_actual_venus_failure_generates_focused_queries_but_does_not_invent_evidence():
    path=ROOT/'test-results/v50-new-two-20261107/N002.json'
    before=path.read_bytes();record=json.loads(before);q=record['question']
    req=validate_plan(q,{'intents':[{'subject':'금성','kind':'classification','keywords':[]}]})[0]
    coverage={'status':'missing','checks':[],'polarity_audit':{'requires_review':True}}
    plan=plan_research(q,coverage,set(),[req])
    assert len(plan)==1 and '온도' in plan[0]['query'] and '태양계에서' in plan[0]['query']
    assert 'Venus' not in plan[0]['query'] and not plan_research(q,coverage,{plan[0]['query']},[req])
    assert path.read_bytes()==before


def test_graph_uses_one_existing_search_slot_for_focused_attribute(monkeypatch):
    import app.graph as gm
    q='가람은 가장 뜨거운 장소인가요?'
    req=validate_plan(q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})[0]
    calls=[];g=gm.VerificationGraph()
    monkeypatch.setattr(gm,'settings',replace(gm.settings,web_validation_enabled=True))
    monkeypatch.setattr(gm,'search_external_sources',lambda query,**kw:calls.append(query) or SimpleNamespace(items=[],error=None,diagnostics={}))
    result=g._retrieve_question_evidence({'question':q,'question_intents':[req]})
    assert len(calls)==1 and '온도' in calls[0]
    assert result['question_retrieval'][0]['attribute_search']['additional_search_requests']==0
    g.close()
