import json
from pathlib import Path

import pytest

from app.services.attribute_search import attribute_priority, focused_search
from app.services.classification_relevance import classification_terms
from app.services.polarity_audit import audit_polarity, original_proposition
from app.services.question_semantics import question_routing
from app.services.supplemental_research import plan_research
from app.services.verification_contract import verification_contract

RANK='해왕성은 태양계에서 태양으로부터 가장 먼 행성인가요?'
SYMBOL='나트륨의 원소 기호는 N인가요?'
DIRECT_RANK='해왕성은 태양계에서 태양으로부터 가장 멀리 떨어진 행성이다.'
DIRECT_SYMBOL='나트륨의 원소 기호는 Na이다.'
ROOT=Path(__file__).resolve().parents[2]


def verdict(text):
    return {'evidence':{'id':'fixture','text':text,'source_url':'https://www.nist.gov/fixture',
        'source_type':'government','score':1.}}


@pytest.mark.parametrize('question,kind,contract',[(RANK,'ranked_attribute','comparison'),
    (SYMBOL,'element_symbol','element_symbol'),('가람의 원소기호가 Ab인가요?','element_symbol','element_symbol')])
def test_attributes_are_not_taxonomic_membership(question,kind,contract):
    assert classification_terms(question) is None
    assert question_routing(question)['kind']==kind
    assert verification_contract(question)['kind']==contract


@pytest.mark.parametrize('phase',['initial','repair','research'])
def test_search_replaces_only_discovery_query(phase):
    for question,subject,required in [(RANK,'해왕성','태양으로부터 가장 먼 행성'),
                                     (SYMBOL,'나트륨','나트륨 원소 기호')]:
        plan=focused_search(question,{'subject':subject},phase)
        assert required in plan['query'] and 'Na' not in plan['query'] and ' N' not in plan['query']
        assert plan['additional_search_requests']==0 and plan['truth_judgment'] is False
        assert not focused_search(question,{'subject':'다른 대상'},phase)
    assert original_proposition(SYMBOL)[0]=='나트륨의 원소 기호는 N입니다'


def test_supplemental_query_keeps_same_budget_and_uses_property_search():
    req={'subject':'나트륨','attribute':'planned_fact','plan_kind':'relation','query':'나트륨 원소 기호 N'}
    rows=plan_research(SYMBOL,{'status':'partial'},[],[req])
    assert len(rows)==1 and rows[0]['query']=='나트륨 원소 기호 원소 정보 원문'
    assert plan_research(SYMBOL,{'status':'partial'},[rows[0]['query']],[req])==[]


@pytest.mark.parametrize('question,text,reason',[
    (RANK,'해왕성은 태양계의 8개 행성 중 여덟 번째 행성이다.','ranked_attribute_scope_not_direct'),
    (RANK,'당시에는 해왕성이 태양계에서 태양으로부터 가장 먼 행성이었다.','ranked_attribute_scope_not_direct'),
    (RANK,DIRECT_RANK.replace('태양으로부터','지구로부터'),'ranked_attribute_scope_not_direct'),
    (RANK,DIRECT_RANK.replace('태양계에서','우리 은하에서'),'ranked_attribute_scope_not_direct'),
    (RANK,DIRECT_RANK.replace('해왕성은','명왕성은'),'ranked_attribute_scope_not_direct'),
    (SYMBOL,'나트륨-23(23Na)은 안정 동위 원소이다.','element_symbol_scope_not_direct'),
    (SYMBOL,'질소의 원소 기호는 N이다.','element_symbol_scope_not_direct'),
    (SYMBOL,'나트륨의 원소 기호는 NA이다.','element_symbol_scope_not_direct'),
    (SYMBOL,'나트륨의 원소 기호는 Na이다. 다만 가상 세계의 표기다.','element_symbol_scope_not_direct'),
])
def test_indirect_or_wrong_scope_evidence_cannot_reach_polar_nli(question,text,reason):
    calls=[]
    audit,_=audit_polarity(question,'',[verdict(text)],lambda *a:calls.append(a),proposed_answer='unconfirmed')
    assert audit['status']=='unconfirmed' and not calls
    assert audit['direct_evidence_rejections'][0]['reason']==reason


@pytest.mark.parametrize('question,text,expected,direction',[
    (RANK,DIRECT_RANK,'supported','yes'),(SYMBOL,DIRECT_SYMBOL,'refuted','no'),
    (SYMBOL,DIRECT_SYMBOL.replace('Na','N'),'supported','yes'),
])
def test_direct_scope_requires_agreement_from_nli(question,text,expected,direction):
    for label,confidence,answer in [(expected,.98,direction),('neutral',.98,'unconfirmed'),(expected,.6,'unconfirmed'),
        ('supported' if expected=='refuted' else 'refuted',.99,'unconfirmed')]:
        calls=[]
        audit,_=audit_polarity(question,'',[verdict(text)],lambda p,h:calls.append((p,h)) or
            {'label':label,'confidence':confidence},proposed_answer='unconfirmed')
        assert calls==[(text,original_proposition(question)[0])]
        assert audit['verified_direct_answer']==answer
    assert attribute_priority(question,text)>0


def test_old_live_evidence_does_not_turn_into_a_verified_answer():
    path=ROOT/'test-results/v83-new-two-20261109/N001.json'
    if not path.exists():pytest.skip('Archived live run is not in this checkout')
    data=json.loads(path.read_bytes())['result']
    calls=[]
    audit,_=audit_polarity(data['question'],data['answer'],data['verdicts'],lambda *a:calls.append(a),
        proposed_answer='unconfirmed')
    assert audit['verified_direct_answer']=='unconfirmed' and not calls
