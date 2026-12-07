import json
from pathlib import Path

import pytest

from app.services.answer_presentation import answer_presentation
from app.services.causal_scope import causal_evidence_role, proposed_cause
from app.services.evidence_trace import input_snapshot
from app.services.polarity_audit import audit_polarity
from app.services.supplemental_research import plan_research


DATA=Path(__file__).resolve().parents[2]/'examples/regression/v135-cause-controls.json'


@pytest.mark.parametrize('case',json.loads(DATA.read_text(encoding='utf-8')),ids=lambda c:c['id'])
def test_frozen_policy_controls(case):
    scope=proposed_cause(case['question'])
    assert scope and causal_evidence_role(scope,case['premise'])==case['role']
    seen=[]
    def nli(premise,hypothesis):
        seen.append((premise,hypothesis));return {'label':case['raw'],'confidence':.99}
    evidence={'id':'original','text':case['premise'],'source_type':'government','source':'테스트 원문',
              'source_url':'https://example.go.kr/test'}
    audit,_=audit_polarity(case['question'],'',[],nli,proposed_answer='unconfirmed',evidence_candidates=[evidence])
    assert audit['verified_direct_answer']==case['expected']
    if case['expected']=='unconfirmed':assert seen==[]


def test_two_research_roles_and_no_research_during_provider_failure():
    q='달의 위상 변화는 지구의 그림자가 달을 가리기 때문에 발생한다.'
    cov={'status':'partial','polarity_audit':{'status':'unconfirmed'}}
    req={'attribute':'planned_fact','subject':'달의 위상','query':'달의 위상 원인','plan_kind':'relation'}
    plans=plan_research(q,cov,set(),[req]);assert len(plans)==2
    assert [p['causal_search']['role'] for p in plans]==['proposed_cause_comparison','effect_mechanism']
    assert '지구의 그림자가 달을 가리기' in plans[0]['query'] and '그림자' not in plans[1]['query']
    failed=plan_research(q,{**cov,'retrieval':[{'infrastructure_blocked':True,'status':'search_error'}]},set(),[req])
    assert not any(p.get('causal_search') for p in failed)


def test_separate_question_proof_body_quote_and_pending_in_ui_payload():
    e={'id':'x','text':'테스트 생물은 어류이다.','source_type':'academic','source_url':'https://example.ac.kr/class'}
    body='테스트 생물은 어류이다.'; neutral='테스트 생물은 포유류가 아니다.'
    verdicts=[{'claim':body,'label':'supported','confidence':.93,'verification_method':'nli','evidence':e,
              'relation_checks':[{'evidence_id':'x','held':False,'input_snapshot':input_snapshot(e['text'],body),
                                 'raw_prediction':{'label':'supported','confidence':.93}}]},
              {'claim':neutral,'label':'neutral','confidence':.91,'verification_method':'nli','evidence':e}]
    p={'status':'confirmed_relation','requires_review':False,'verified_direct_answer':'no','proposition':'테스트 생물은 포유류이다',
       'taxonomic_exclusion_proof':{'method':'same-backbone-class-exclusion-v134','source_url':e['source_url'],'changes_body_verdicts':False}}
    view=answer_presentation(body+' '+neutral,verdicts,{'polarity_audit':p})
    assert view['supported']==[{'claim':body,'source_url':e['source_url'],'quote':body}]
    assert view['pending_claims']==[neutral]
    assert view['question_conclusion']['method']=='taxonomic_comparison' and not view['changes_completion_policy']
    hold=answer_presentation(body+' '+neutral,verdicts,{'polarity_audit':p,'retrieval':[{'status':'conflict'}]})
    assert hold['question_conclusion'] is None and not hold['supported']
