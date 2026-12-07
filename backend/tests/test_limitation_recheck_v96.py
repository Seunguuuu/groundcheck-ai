from copy import deepcopy

import pytest

from app.services.evidence_trace import input_snapshot
from app.services.limitation_recheck import recheck_membership_limitation
from app.services.structured_answer import build_structure, validated_structure

Q='개구리는 파충류에 속한다.'
FACT='개구리는 양서류의 하위 분류인 개구리목에 속한다.'
LIMIT={'question_span':'파충류에 속한다','reason':'not_in_evidence'}
E={'source_url':'https://ko.wikipedia.org/wiki/fixture', 'source_type':'encyclopedia',
   'text':'개구리목은 양서류의 하위 분류이고 개구리를 포함한다.'}


def case(limit=LIMIT):
    answer, structure=build_structure(Q,{'facts':[FACT],'direct_answer':'unconfirmed','limitations':[limit]})
    verdict={'claim':answer,'label':'supported','confidence':.95,'verification_method':'nli','evidence':E}
    comparison={'source_url':E['source_url'],'raw_prediction':{'label':'refuted','confidence':.96},
        'input_snapshot':input_snapshot(E['text'],Q.rstrip('.')),'explicit_rebuttal_condition':True,
        'explicit_predicate_polarity_consistent':True}
    polarity={'proposition':Q.rstrip('.'),'method':'original-proposition-polarity-v47',
        'status':'confirmed_relation','verified_direct_answer':'no','normalization':'original_assertion',
        'expected_relation':'refuted','requires_review':False,'independent_comparison':True,'comparisons':[comparison]}
    return structure,polarity,verdict


def resolve(structure,polarity,verdict,**overrides):
    return recheck_membership_limitation(Q,structure,polarity,[verdict],[],
        **{'answer_covered':True,'coverage_status':'answered','nli_mode':'transformers',**overrides})


def test_removes_effective_notice_but_keeps_original_provider_notice():
    st,pol,v=deepcopy(case())
    before=deepcopy((st,pol,v))
    audit=resolve(st,pol,v)
    assert audit['resolved']==[LIMIT] and not audit['remaining']
    assert audit['automatic_completion_granted'] is False
    assert (st,pol,v)==before and validated_structure(Q,FACT,st)==st


@pytest.mark.parametrize('overall_status',['partial','missing'])
def test_resolves_the_notice_without_overriding_an_independent_coverage_hold(overall_status):
    audit=resolve(*deepcopy(case()),coverage_status=overall_status)
    assert audit['resolved']==[LIMIT]
    assert audit['automatic_completion_granted'] is False


@pytest.mark.parametrize('update',[
    {'question_span':'파충류'},
    {'question_span':'개구리'},
    {'reason':'conflicting_evidence'},
    {'reason':'ambiguous_scope'},
])
def test_keeps_other_spans_and_other_reasons(update):
    assert resolve(*deepcopy(case(LIMIT | update))) is None


@pytest.mark.parametrize('block',[
    'demo','missing-facts','unsupported-facts','other-coverage','low-refutation','conflict',
    'incomplete-comparison','nonmatching-input','different-proposition','unknown-source','different-premise','scope',
])
def test_cannot_use_unverified_refutation_to_clear_a_notice(block):
    st,pol,v=deepcopy(case());settings={}
    row=pol['comparisons'][0]
    if block=='demo':settings['nli_mode']='heuristic'
    if block=='missing-facts':settings['answer_covered']=False
    if block=='unsupported-facts':v['label']='neutral'
    if block=='other-coverage':settings['coverage_status']='abstained'
    if block=='low-refutation':row['raw_prediction']['confidence']=.79
    if block=='conflict':pol.update(status='conflict',requires_review=True)
    if block=='incomplete-comparison':row['raw_prediction']['requires_review']=True
    if block=='nonmatching-input':row['input_snapshot']['input_sha256']='tampered'
    if block=='different-proposition':row['input_snapshot']=input_snapshot(E['text'],'개구리는 파충류에 속하지 않는다')
    if block=='unknown-source':v['evidence'].update(source_type='web',source_url='https://example.org/article');row['source_url']='https://example.org/article'
    if block=='different-premise':row['input_snapshot']=input_snapshot('다른 원문이다.',Q.rstrip('.'))
    if block=='scope':row['explicit_predicate_polarity_consistent']=False
    assert resolve(st,pol,v,**settings) is None
