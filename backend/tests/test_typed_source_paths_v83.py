"""Bounded explicit source proofs; all predictions here are test doubles."""
from copy import deepcopy
import pytest
from app.services.relation_path_verification import verify_relation_paths,apply_path_confirmation
from app.services.verification_contract import verification_contract,missing_attribute_query
from app.services.classification_relevance import classification_terms
from app.services.supplemental_research import plan_research
from app.services.question_planning import validate_plan

Q='가람은 누리인가요?'
def item(text,n=0):return {'id':str(n),'text':text,'source_url':f'https://www.nasa.gov/fixture/{n}','source_type':'government'}
def support(*args):return {'label':'supported','confidence':.99,'model':'test-double-not-real-inference',
    'probabilities':{'supported':.99,'refuted':.005,'neutral':.005}}
POS=[item('가람은 다온에 속한다.'),item('다온은 누리의 하위 분류이다.',1)]
NEG=[item('가람은 다온에 속한다.'),item('다온과 누리는 서로 겹치지 않는 분류이다.',1)]

@pytest.mark.parametrize('items,direction',[(POS,'yes'),(NEG,'no')])
def test_explicit_atomic_path_is_checked_per_source_without_composed_premise(items,direction):
    original=deepcopy(items);calls=[]
    def predictor(p,h):calls.append((p,h));return support()
    proof,cache=verify_relation_paths(Q,items,predictor)
    assert proof['status']=='verified_path' and proof['verified_direct_answer']==direction
    assert len(calls)==2 and [p for p,h in calls]==[e['text'] for e in items]
    assert proof['new_model_calls']==2 and proof['synthetic_premise_allowed'] is False
    assert items==original
    reused,_=verify_relation_paths(Q,items,lambda *a:pytest.fail('Cache should avoid repeated local inference'),cache)
    assert reused['status']=='verified_path' and reused['new_model_calls']==0 and reused['cache_hits']==2


def test_path_counts_local_retry_toward_existing_budget():
    calls=[]
    def predict(p,h):
        calls.append((p,h))
        if len(calls)==1:raise TimeoutError()
        return support()
    proof,_=verify_relation_paths(Q,POS,predict)
    assert proof['status']=='verified_path' and proof['new_model_calls']==3
    assert calls[0]==calls[1] and calls[1]!=calls[2]

@pytest.mark.parametrize('patch',[
    {'label':'neutral'}, {'label':'refuted'}, {'confidence':.85}, {'requires_review':True},
    {'model':''},{'probabilities':{'supported':1.0}},{'confidence':float('nan')},
])
def test_uncertain_diagnostic_heuristic_or_malformed_prediction_never_confirms(patch):
    proof,_=verify_relation_paths(Q,POS,lambda *a:{**support(),**patch})
    assert proof['requires_review'] and proof['status']!='verified_path'

@pytest.mark.parametrize('extra',[
    [item('가람은 다온에 속하지 않는다.',2)],
    [item('다온과 누리는 서로 겹치지 않는 분류이다.',2)], # Opposing positive/negative paths.
])
def test_opposing_paths_or_relations_never_promote(extra):
    proof,_=verify_relation_paths(Q,POS+extra,support)
    assert proof['requires_review']

@pytest.mark.parametrize('items',[
    [item('가람은 다온에 속한다.'),item('다온은 누리에 속한다.',1)], # Membership is not subclassing.
    [item('가람은 다온에 속한다.'),item('누리는 마루의 하위 분류이다.',1)],
    [item('가람은 다온과 마찬가지로 마루에 속한다.'),item('마루는 가람과 닮은 장치이다.',1)],
    [item('가람은 다온에 속한다. 그러나 이 분류는 잘못된 설명이다.'),POS[1]],
    [POS[0],item('다온은 누리의 하위 분류이다. 이 분류는 철회되었다.',1)],
    [POS[0],{**POS[1],'source_type':'web','source_url':'https://unknown.example.org/a'}],
    [POS[0],{**POS[1],'source_url':'https://www.nasa.gov.example.org/a'}],
    [POS[0],{**POS[1],'content_kind':'snippet'}],
    [item('가람은 사에 속한다.'),item('사과과 누리는 서로 겹치지 않는 분류이다.',1)],
    [item('가람은 다온에 속한다.'),item('다온과누리는 서로 겹치지 않는 분류이다.',1)],
])
def test_unbound_non_atomic_or_untrusted_sources_are_not_proofs(items):
    proof,_=verify_relation_paths(Q,items,support)
    assert proof['requires_review'] and proof['status']!='verified_path'

def test_three_link_proof_keeps_original_snapshots_and_budget():
    items=[POS[0],item('다온은 마루의 하위 분류이다.',1),item('마루는 누리의 하위 분류이다.',2)]
    proof,_=verify_relation_paths(Q,items,support)
    assert proof['status']=='verified_path' and proof['new_model_calls']==3
    assert [c['input_snapshot']['premise'] for c in proof['comparisons']]==[e['text'] for e in items]

def test_direct_nli_audit_and_probabilities_are_not_overwritten():
    proof,_=verify_relation_paths(Q,NEG,support)
    direct={'status':'unconfirmed','requires_review':True,'proposed_answer':'no','comparisons':[{'raw_prediction':{'label':'neutral'}}]}
    before=deepcopy(direct);result=apply_path_confirmation(direct,proof)
    assert result['status']=='confirmed_relation' and result['confirmation_method']=='atomic_source_relation_path'
    assert result['direct_nli_audit']==before and result['comparisons']==before['comparisons'] and direct==before
    assert 'confidence' not in result and 'confidence' not in proof
    assert apply_path_confirmation({**direct,'status':'conflict'},proof)['status']=='conflict'
    assert apply_path_confirmation({**direct,'proposed_answer':'yes'},proof)['status']=='unconfirmed'
    assert apply_path_confirmation(direct,{'status':'verified_path','verified_direct_answer':'no'})==direct

@pytest.mark.parametrize('q,kind',[
    ('가람의 개수는 두 개인가요?','quantity'),('가람은 1987년에 발생했나요?','year'),
    ('가람은 왜 팽창하나요?','cause'),('가람은 열 때문인가요?','cause'),
    ('가람은 마루보다 큰 물체인가요?','comparison'),('가람은 누리인가요?','classification')])
def test_explicit_question_types_select_different_source_requirements(q,kind):
    from app.services.question_semantics import question_routing
    c=verification_contract(q);assert c['kind']==kind and not c['automatic_completion_granted']
    assert c['required_evidence'] and c['nli_threshold_unchanged']
    if kind in {'quantity','cause','comparison'}:assert classification_terms(q) is None
    if kind in {'cause','comparison'}:assert question_routing(q)['kind']==kind

def test_targeted_discovery_keeps_the_complete_question_and_existing_budget():
    q='가람은 1987년 이후에 발생했나요?'
    req=validate_plan(q,{'intents':[{'subject':'가람','kind':'year','keywords':[]}]})[0]
    hint=missing_attribute_query(q,req)
    assert q.rstrip('?') in hint['query'] and hint['additional_search_requests']==0
    assert not hint['answers_question'] and not hint['truth_judgment']
    plans=plan_research(q,{'status':'missing','checks':[]},set(),[req])
    assert len(plans)<=2 and plans[0]['query']==hint['query']

def test_unsupported_form_stops_research_but_stale_metadata_does_not_block_supported_forms():
    c={'status':'missing','checks':[],'polarity_audit':{'normalization':'unassessed_question_form','requires_review':True}}
    assert plan_research('가람은 신비로운가요?',c,set())==[]
    req=validate_plan('가람은 1987년에 발생했나요?',{'intents':[{'subject':'가람','kind':'year','keywords':[]}]})[0]
    assert plan_research('가람은 1987년에 발생했나요?',c,set(),[req])

def test_only_neutral_unresolved_leg_is_researched_not_already_verified_membership():
    from app.services.verification_contract import missing_atomic_relation_query
    def predictor(p,h):
        if '하위 분류' in h:return {'label':'neutral','confidence':.99,'model':'test-double',
            'probabilities':{'supported':.005,'refuted':.005,'neutral':.99}}
        return support()
    proof,_=verify_relation_paths(Q,POS,predictor)
    plan=missing_atomic_relation_query(Q,{'relation_path_verification':proof})
    assert plan and '"다온" "누리"' in plan['query'] and '가람' not in plan['query']
    assert not plan['truth_judgment'] and plan['additional_search_requests']==0
    assert missing_atomic_relation_query('다른 질문',{'relation_path_verification':proof}) is None
    proof['comparisons'][1]['raw_prediction']['label']='refuted'
    assert missing_atomic_relation_query(Q,{'relation_path_verification':proof}) is None
