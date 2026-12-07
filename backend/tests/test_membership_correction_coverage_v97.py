from copy import deepcopy

import pytest

from app.services.evidence_trace import input_snapshot
from app.services.membership_correction_coverage import apply_membership_correction_coverage

Q='개구리는 파충류에 속한다.'
A='개구리는 양서류의 하위 분류인 개구리목에 속한다.'
P='개구리목 또는 무미목(無尾目)은 양서류의 하위 분류로, 개구리, 두꺼비, 맹꽁이 등을 포함한다.'
URL='https://ko.wikipedia.org/wiki/fixture'
ISSUE='개구리 · 구조화한 질문 속성: 질문 범위에 직접 답하는 문장이 없습니다.'


def fixtures(answer=A,premise=P):
    paired=input_snapshot(premise,Q.rstrip('.'))
    coverage={'status':'missing','issues':[ISSUE,'독립적인 검토 조건'],
        'claim_coverage':{'complete':True},
        'checks':[{'subject':'개구리','attribute':'planned_fact','plan_kind':'classification',
            'status':'missing','semantic_relevance':{'status':'held'}}],
        'structured_limitation_audit':{'method':'exact-membership-limitation-recheck-v96',
            'remaining':[],'source_url':URL,'comparison_input_sha256':paired['input_sha256']},
        'polarity_audit':{'comparisons':[{'source_url':URL,'input_snapshot':paired}]}}
    verdict={'claim':answer,'label':'supported','confidence':.9923,'verification_method':'nli',
        'evidence':{'text':premise+' 생태 설명이 이어진다.','source_url':URL,'source_type':'encyclopedia'}}
    return coverage,[verdict]


def test_verified_same_subject_correction_covers_only_its_own_missing_check():
    coverage,verdicts=fixtures()
    before=deepcopy((coverage,verdicts))
    updated=apply_membership_correction_coverage(Q,A,coverage,verdicts)
    assert updated['status']=='answered' and updated['checks'][0]['matched_text']==A
    assert updated['issues']==['독립적인 검토 조건']
    assert updated['membership_correction_coverage']['automatic_completion_granted'] is False
    assert (coverage,verdicts)==before


@pytest.mark.parametrize('answer,premise',[
    ('개구리는 물가에서 산다.',P),
    ('두꺼비는 양서류의 하위 분류인 개구리목에 속한다.',P),
    ('개구리는 파충류에 속한다.',P),
    ('개구리는 양서류에 속한다고 전해진다.',P),
    (A,P.replace('개구리,','청개구리,')),
])
def test_related_fact_wrong_subject_or_unbound_premise_is_not_coverage(answer,premise):
    coverage,verdicts=fixtures(answer,premise)
    assert apply_membership_correction_coverage(Q,answer,coverage,verdicts) is coverage


@pytest.mark.parametrize('condition',['scope','failed','raw_missing','still_limited','wrong_url','different_premise','multiple','unsupported'])
def test_independent_scope_source_and_fact_guards_are_not_relaxed(condition):
    coverage,verdicts=fixtures()
    verdict=verdicts[0]
    if condition=='scope':coverage['checks'][0]['scope_terms']=['한때']
    if condition=='failed':coverage['checks'][0]['semantic_relevance']['status']='failed'
    if condition=='raw_missing':coverage['polarity_audit']['comparisons']=[]
    if condition=='still_limited':coverage['structured_limitation_audit']['remaining']=[{'question_span':'파충류'}]
    if condition=='wrong_url':verdict['evidence']['source_url']='https://www.nasa.gov/other'
    if condition=='different_premise':verdict['evidence']['text']='같은 출처이지만 다른 문장이다.'
    if condition=='multiple':coverage['checks'].append({'subject':'두꺼비'})
    if condition=='unsupported':verdict['label']='neutral'
    assert apply_membership_correction_coverage(Q,A,coverage,verdicts) is coverage
