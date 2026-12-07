"""Explicit direct-answer projection/eligibility, not a factual answer table."""
from copy import deepcopy
import json
from pathlib import Path
import pytest
from app.services.structured_answer import build_structure,validated_structure
from app.services.polarity_audit import audit_polarity,original_proposition
from app.services.classification_relevance import classification_evidence,classification_query
from app.services.question_planning import validate_plan


def prediction(label):
    return {'label':label,'confidence':.99,'probabilities':{
        key:.99 if key==label else .005 for key in ['supported','refuted','neutral']}}


def verdict(text):
    return {'evidence':{'id':'e','text':text,'source_url':'https://www.nasa.gov/example',
        'source':'offline fixture','source_type':'government','score':1.}}


def never(*args):pytest.fail('No NLI for missing/unconfirmed predicate')


@pytest.mark.parametrize('particle',['아니요. ','아니오, ','예. ','네, ','아니요 '])
def test_limitations_withhold_response_particle_but_preserve_whole_fact(particle):
    q='표본은 금속인가요?';fact='표본은 금속이 아닙니다. 압력이 1기압일 때만 측정했습니다.'
    raw={'facts':[particle+fact],'limitations':[{'question_span':'금속','reason':'not_in_evidence'}]}
    before=deepcopy(raw);answer,data=build_structure(q,raw)
    assert answer==fact and raw==before
    assert data['provider_payload']['facts'][0]==particle+fact
    removed=data['removed_response_particles'][0]
    assert removed['original'][removed['start']:removed['end']]==removed['removed']
    assert removed['remainder']==fact
    assert data['direct_answer']['effective_proposal']=='unconfirmed'
    assert validated_structure(q,answer,data)==data
    # v64 examines the original proposition even when the provider abstains.
    # Raw neutral output must keep the conclusion unconfirmed and limits intact.
    audit,_=audit_polarity(q,answer,[verdict(fact)],lambda *a:prediction('neutral'),proposed_answer='unconfirmed')
    assert audit['requires_review'] and len(audit['comparisons'])==1 and not audit['assertion_displayed']
    assert audit['independent_comparison'] and data['limitations']==raw['limitations']


def test_count_not_response_and_internal_semantic_negation_never_removed():
    for fact in ['네 개의 표본은 금속이 아닙니다.','표본은 금속이 아닌 비금속입니다.','예를 들어 표본은 금속입니다.']:
        answer,data=build_structure('표본의 특징을 알려주세요.',{'facts':[fact],'limitations':[],
            'direct_answer':'not_applicable'})
        assert answer==fact and data['removed_response_particles']==[]


def test_inconsistent_direct_field_and_model_particle_cannot_approve_answer():
    answer,data=build_structure('표본은 금속인가요?',{'facts':['아니요. 표본은 금속입니다.'],
        'limitations':[],'direct_answer':'yes'})
    assert answer=='표본은 금속입니다.'
    assert data['direct_answer']['inconsistent'] and data['direct_answer']['effective_proposal']=='unconfirmed'


def test_direct_proposal_without_body_particle_still_gets_audited():
    answer,data=build_structure('표본은 금속인가요?',{'facts':['표본은 금속입니다.'],
        'limitations':[],'direct_answer':'yes'})
    calls=[]
    audit,_=audit_polarity('표본은 금속인가요?',answer,[verdict(answer)],
        lambda p,h:calls.append((p,h)) or prediction('supported'),proposed_answer='yes')
    assert len(calls)==1 and audit['status']=='confirmed_relation'
    assert not audit['assertion_displayed'] and data['direct_answer']['proposed']=='yes'


@pytest.mark.parametrize('text',[
    '표본은 비금속입니다.','다른 표본은 금속입니다.',
    '표본은 단단합니다. 금속은 전류를 전달합니다.',
    '연구팀은 표본은 금속이라고 주장했습니다.',
    '만약 표본은 금속입니다. 라고 가정합니다.',
])
def test_other_class_subject_attribute_or_quotation_not_original_predicate(text):
    # v63 separates observation from proof. Same-subject context may be
    # compared, but even a confident refutation cannot infer disjointness.
    audit,_=audit_polarity('표본은 금속인가요?','표본은 비금속입니다.',[verdict(text)],
        lambda *a:prediction('refuted'),proposed_answer='no')
    assert audit['requires_review']
    if audit['comparisons']:
        assert all(not c['classification_admission']['confirmation_eligible'] for c in audit['comparisons'])
    else:
        assert audit['direct_evidence_rejections'][0]['nli_evaluated'] is False


@pytest.mark.parametrize('text,rawlabel,proposed,confirmed',[
    ('표본은 금속이 아닙니다.','refuted','no',True),
    ('표본은 금속입니다.','refuted','no',False),  # Deliberately wrong NLI cannot invert explicit cue.
    ('표본은 금속이 아닙니다.','supported','yes',False),
    ('표본은 금속입니다.','supported','yes',True),
])
def test_explicit_predicate_cue_and_raw_nli_must_both_support_the_proposal(text,rawlabel,proposed,confirmed):
    raw=prediction(rawlabel)
    audit,_=audit_polarity('표본은 금속인가요?','별도 사실 설명',
        [verdict(text)],lambda *a:deepcopy(raw),proposed_answer=proposed)
    assert audit['comparisons'][0]['raw_prediction']==raw
    assert (audit['status']=='confirmed_relation')==confirmed
    assert audit['requires_review'] is not confirmed


@pytest.mark.parametrize('q',['표본은 무엇인가요?','표본은 어떤 분류인가요?','표본은 금속인가요, 비금속인가요?'])
def test_open_or_choice_questions_not_forced_into_yes_no(q):
    assert original_proposition(q)[0] is None
    answer,data=build_structure(q,{'facts':['표본은 금속입니다.'],'limitations':[],
        'direct_answer':'not_applicable'})
    assert data['direct_answer']['effective_proposal']=='not_applicable'


def test_new_research_query_copies_original_entities_without_guessing_alternative_class():
    q=classification_query('표본은 금속인가요?')
    assert q=='표본 금속 분류 여부 직접 설명 원문' and '아니다' not in q and '비금속' not in q


def test_archived_v46_galileo_proposal_is_withheld_without_touching_archive():
    path=Path(__file__).resolve().parents[2]/'test-results/v46-two-20261107/L001.json'
    raw=path.read_bytes();r=json.loads(raw)['result'];old=r['answer_coverage']['structured_answer']
    answer,data=build_structure(r['question'],{'facts':old['facts'],'limitations':old['limitations']})
    assert not answer.startswith('아니요') and data['direct_answer']['effective_proposal']=='unconfirmed'
    assert answer==r['verdicts'][0]['claim'] and path.read_bytes()==raw


def test_archived_spider_alternate_descriptions_cannot_prove_original_proposition():
    path=Path(__file__).resolve().parents[2]/'test-results/v46-two-20261107/L002.json'
    raw=path.read_bytes();r=json.loads(raw)['result']
    audit,_=audit_polarity(r['question'],'사실 설명',r['verdicts'],
        lambda *a:prediction('refuted'),proposed_answer='no')
    assert audit['requires_review'] and audit['comparisons']
    assert all(not c['classification_admission']['confirmation_eligible'] for c in audit['comparisons'])
    assert path.read_bytes()==raw


def test_graph_supported_alternative_fact_still_cannot_confirm_the_original_no(monkeypatch):
    import app.graph as gm
    q='표본은 금속인가요?';fact='표본은 비금속입니다.'
    answer,data=build_structure(q,{'direct_answer':'no','facts':[fact],'limitations':[]})
    g=gm.VerificationGraph();calls=[]
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda *a:[0])
    monkeypatch.setattr(g.nli,'predict',lambda p,h:calls.append(h) or prediction('supported'))
    state={'question':q,'answer':answer,'answer_structure':data,'claims':[fact],
        'question_intents':validate_plan(q,{'intents':[{'subject':'표본','kind':'classification','keywords':['금속']}]}),
        'claim_evidence':{fact:[verdict(fact)['evidence']]}}
    result=g._verify(state)
    assert calls==[fact,'표본은 금속입니다'] and result['verdicts'][0]['label']=='supported'
    assert result['answer_coverage']['polarity_audit']['requires_review']
    assert result['answer_coverage']['status']!='answered'
    assert g._route_after_verification({**state,**result})!='complete'
    g.close()


def test_graph_direct_positive_grounding_can_complete_without_a_body_particle(monkeypatch):
    import app.graph as gm
    q='표본은 금속인가요?';fact='표본은 금속입니다.'
    answer,data=build_structure(q,{'direct_answer':'yes','facts':[fact],'limitations':[]})
    g=gm.VerificationGraph()
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda *a:[0])
    monkeypatch.setattr(g.nli,'predict',lambda *a:prediction('supported'))
    state={'question':q,'answer':answer,'answer_structure':data,'claims':[fact],
        'question_intents':validate_plan(q,{'intents':[{'subject':'표본','kind':'classification','keywords':['금속']}]}),
        'claim_evidence':{fact:[verdict(fact)['evidence']]}}
    result=g._verify(state)
    assert result['answer_coverage']['polarity_audit']['status']=='confirmed_relation'
    assert result['answer_coverage']['status']=='answered'
    assert g._route_after_verification({**state,**result})=='complete'
    g.close()


def test_invalid_response_cannot_leave_an_unverified_particle_in_primary_answer():
    from app.services.structured_answer import parse_answer,structure_of
    from app.services.llm import clean_generated_answer
    answer=parse_answer('표본은 금속인가요?','아니요. 표본은 비금속입니다.',clean_generated_answer)
    assert answer=='표본은 비금속입니다.' and structure_of(answer)['status']=='invalid'
    assert structure_of(answer)['unvalidated_response'].startswith('아니요.')


def test_two_direct_opposite_predicates_cannot_be_shopped_for_a_favorable_raw_signal():
    items=[verdict('표본은 금속입니다.'),verdict('표본은 금속이 아닙니다.')]
    audit,_=audit_polarity('표본은 금속인가요?','표본 설명',items,
        lambda *a:prediction('supported'),proposed_answer='yes')
    assert audit['status']=='predicate_scope_conflict' and audit['requires_review']
    assert len(audit['comparisons'])==2
    assert all(r['raw_prediction']['label']=='supported' for r in audit['comparisons'])


def test_open_question_with_limitations_does_not_get_a_spurious_yes_no_gate():
    answer,data=build_structure('표본의 특징을 알려주세요.',{'direct_answer':'not_applicable',
        'facts':['표본은 금속입니다.'],'limitations':[{'question_span':'특징','reason':'ambiguous_scope'}]})
    assert data['direct_answer']['effective_proposal']=='not_applicable'
    audit,_=audit_polarity('표본의 특징을 알려주세요.',answer,[],never,proposed_answer='not_applicable')
    assert audit['status']=='not_applicable'  # Other structured-limit checks still require review.
