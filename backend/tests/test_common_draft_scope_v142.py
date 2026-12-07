import json
from types import SimpleNamespace

import pytest

from app.graph import VerificationGraph
from app.services.question_planning import validate_plan
from app.services.revision_focus import scope_generated_answer
from app.services.structured_answer import parse_answer,structure_of,validated_structure


@pytest.mark.parametrize(('question','subject','keyword','focus','extra'),[
    ('경복궁은 1867년에 처음 창건되었다.','경복궁','창건',
     '경복궁은 1395년에 창건되었다.','경복궁은 1865년에 흥선대원군의 명으로 중건되었다.'),
    ('이 규정은 언제 시행되었나요?','이 규정','시행',
     '이 규정은 2021년에 시행되었다.','이 규정은 2020년에 발표되었다.'),
    ('유물은 2018년에 발견되었나요?','유물','발견',
     '유물은 2018년에 발견되었다.','유물은 2019년에 공개되었다.'),
])
def test_different_events_are_removed_without_rewriting_facts(question,subject,keyword,focus,extra):
    req=validate_plan(question,{'intents':[{'subject':subject,'kind':'year',
        'keywords':[keyword],'search_keywords':[keyword],'condition_keywords':[]}]})
    assert len(req)==1
    draft=parse_answer(question,json.dumps({'facts':[focus,extra],'limitations':[]},ensure_ascii=False),lambda x:x)
    result,trace=scope_generated_answer(question,req,draft)
    assert result==focus
    assert trace['excluded']==[{'text':extra,'reason':'different_dated_event'}]
    assert trace['original_draft']==draft
    assert validated_structure(question,result,structure_of(result))['facts']==[focus]


def test_scope_guard_is_shared_before_claim_extraction():
    graph=object.__new__(VerificationGraph)
    graph.llm=SimpleNamespace(decompose=lambda _:pytest.fail('structured draft can be checked without extraction API'))
    question='지구는 태양 주위를 공전하나요?'
    focus='지구는 태양 주위를 공전합니다.'
    extra='화성은 두 개의 자연위성을 가집니다.'
    req=validate_plan(question,{'intents':[{'subject':'지구','kind':'relation',
        'keywords':['공전'],'search_keywords':['공전'],'condition_keywords':[]}]})
    draft=parse_answer(question,json.dumps({'facts':[focus,extra],'limitations':[]}),lambda x:x)
    for turn in (0,1,2):
        updated=graph._decompose({'question':question,'iteration':turn,'question_intents':req,
            'answer':str(draft),'answer_structure':structure_of(draft)})
        assert updated['claims']==[focus] and updated['answer']==focus
        assert updated['draft_scope_filter']['excluded'][0]['reason']=='different_subject'


def test_ambiguous_and_multi_part_drafts_are_not_clipped():
    q='유물은 2018년에 발견되었나요?'
    req=validate_plan(q,{'intents':[{'subject':'유물','kind':'year',
        'keywords':['발견'],'search_keywords':['발견'],'condition_keywords':[]}]})
    one='유물은 2018년에 발견되었으며 2019년에 공개되었다.'
    related='유물은 2018년에 발견되었다. 그 후 유물은 2019년에 공개되었다.'
    outside='유물은 2019년에 공개되었다. 유물은 2020년에 발표되었다.'
    for draft in (one,related,outside):
        assert scope_generated_answer(q,req,draft)==(draft,None)
    assert scope_generated_answer(q,[*req,*req],related)==(related,None)


def test_requested_qualification_is_retained_verbatim():
    q='유물은 2018년에 발견되었나요?'
    req=validate_plan(q,{'intents':[{'subject':'유물','kind':'year',
        'keywords':['발견'],'search_keywords':['발견'],'condition_keywords':[]}]})
    payload={'facts':['유물은 2018년에 발견되었다.','유물은 2019년에 공개되었다.'],
             'direct_answer':'unconfirmed','limitations':[{'question_span':'2018년에 발견','reason':'ambiguous_scope'}]}
    result,_=scope_generated_answer(q,req,parse_answer(q,json.dumps(payload),lambda x:x))
    assert structure_of(result)['limitations']==payload['limitations']
