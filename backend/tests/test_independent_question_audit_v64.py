"""A generator's abstention is not a veto on original-question comparison."""
import json
from pathlib import Path
from copy import deepcopy
import pytest
from app.services.polarity_audit import audit_polarity
from app.services.structured_answer import build_structure, validated_structure, AnswerText
from app.services.conclusion_research import missing_relation_search,relation_search_scope,comparable_relation_context
from app.services.supplemental_research import plan_research
from app.services.question_planning import validate_plan
from app.services.classification_relations import relation_candidates

Q='가람은 누리인가요?'
ROOT=Path(__file__).resolve().parents[2]


def v(text):
    return {'evidence':{'id':'fixture','text':text,'source_url':'https://www.nasa.gov/fixture',
                        'source_type':'government','source':'offline fixture','score':1.}}


@pytest.mark.parametrize('proposal',['unconfirmed','not_applicable',None])
@pytest.mark.parametrize('text,label,direct',[
    ('가람은 누리입니다.','supported','yes'),
    ('가람은 누리가 아닙니다.','refuted','no')])
def test_direction_is_derived_only_after_eligible_original_nli(proposal,text,label,direct):
    calls=[]
    audit,_=audit_polarity(Q,'부분 사실',[v(text)],lambda p,h:calls.append((p,h)) or
        {'label':label,'confidence':.99},proposed_answer=proposal)
    assert calls==[(text,'가람은 누리입니다')]
    assert audit['independent_comparison'] and audit['status']=='confirmed_relation'
    assert audit['verified_direct_answer']==direct and audit['proposed_answer']==proposal
    assert audit['assertion_displayed'] is False


@pytest.mark.parametrize('prediction',[
    {'label':'neutral','confidence':.99}, {'label':'supported','confidence':.5},
    {'label':'supported','confidence':.99,'requires_review':True},
    {'label':'refuted','confidence':.99},
])
def test_uncertain_or_scope_inconsistent_model_output_never_becomes_a_direct_answer(prediction):
    audit,_=audit_polarity(Q,'部分',[v('가람은 누리입니다.')],lambda *a:prediction,proposed_answer='unconfirmed')
    assert audit['requires_review'] and audit['verified_direct_answer']=='unconfirmed'
    assert audit['lead']==''


def test_independent_sources_conflict_and_model_failure_stay_reviewed():
    audit,_=audit_polarity(Q,'部分',[v('가람은 누리입니다.'),v('가람은 누리가 아닙니다.')],
        lambda p,h:{'label':'refuted' if '아닙' in p else 'supported','confidence':.99},proposed_answer='unconfirmed')
    assert audit['status']=='conflict' and audit['verified_direct_answer']=='unconfirmed'
    def fail(*a):raise RuntimeError('fixture')
    audit,_=audit_polarity(Q,'部分',[v('가람은 누리입니다.')],fail,proposed_answer='unconfirmed')
    assert audit['status']=='processing_failed' and audit['requires_review']


@pytest.mark.parametrize('q',['가람은 무엇인가요?','가람은 누리인가요, 마루인가요?','가람은 누리가 아닌가요?'])
def test_ambiguous_or_open_question_is_not_forced_to_binary_nli(q):
    calls=[]
    audit,_=audit_polarity(q,'部分',[v('가람은 누리입니다.')],lambda *a:calls.append(a),proposed_answer='unconfirmed')
    assert not calls and audit['verified_direct_answer']=='unconfirmed'


def test_alternative_class_does_not_turn_high_refutation_into_disjointness():
    calls=[]
    audit,cache= audit_polarity(Q,'가람은 마루입니다.',[v('가람은 마루입니다.')],
        lambda p,h:calls.append((p,h)) or {'label':'refuted','confidence':.999},proposed_answer='unconfirmed')
    assert len(calls)==1 and audit['status']=='unconfirmed' and audit['requires_review']
    repeated,_=audit_polarity(Q,'가람은 마루입니다.',[v('가람은 마루입니다.')],
        lambda *a:pytest.fail('identical input should reuse cache'),cache,proposed_answer='unconfirmed')
    assert repeated==audit


def test_archive_abstention_now_reaches_nli_without_mutating_generated_limits():
    path=ROOT/'test-results/v63-retest-two-20261107/N001.json'
    before=path.read_bytes();record=json.loads(before);s=record['result'];calls=[]
    assert s['answer_coverage']['polarity_audit']['status']=='withheld'
    audit,_=audit_polarity(record['question'],s['answer'],deepcopy(s['verdicts']),
        lambda p,h:calls.append((p,h)) or {'label':'refuted','confidence':.99},proposed_answer='unconfirmed')
    assert len(calls)==1 and audit['status']=='unconfirmed'
    assert audit['comparisons'][0]['raw_prediction']['label']=='refuted'
    assert path.read_bytes()==before


def test_independent_confirmation_does_not_erase_provider_limitations_or_auto_complete_graph(monkeypatch):
    import app.graph as gm
    payload={'facts':['가람은 누리입니다.'],'limitations':[{'question_span':'누리','reason':'not_in_evidence'}],
             'direct_answer':'unconfirmed'}
    answer,structure=build_structure(Q,payload);before=deepcopy(structure)
    graph=gm.VerificationGraph()
    monkeypatch.setattr(graph.llm,'select_question_sentences',lambda *a:[0])
    monkeypatch.setattr(graph.nli,'predict',lambda *a:{'label':'supported','confidence':.99,
        'probabilities':{'supported':.99,'refuted':.005,'neutral':.005}})
    state={'question':Q,'answer':answer,'answer_structure':structure,'claims':[answer],
           'question_intents':validate_plan(Q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]}),
           'claim_evidence':{answer:[v(answer)['evidence']]},'iteration':4}
    try:
        result=graph._verify(state)
        assert result['answer_coverage']['polarity_audit']['status']=='confirmed_relation'
        assert graph._route_after_verification({**state,**result})!='complete'
        assert validated_structure(Q,answer,structure)==before and structure['provider_payload']==payload
        assert result['answer_coverage']['structured_answer']['limitations']==payload['limitations']
    finally:graph.close()


def relation_context():
    return {'status':'partial','checks':[],
        'polarity_audit':{'requires_review':True},
        'question_conclusion':{'method':'question-conclusion-v56','question':Q,'status':'partial_supported',
            'requires_review':True,'supported_claims':['가람은 마루에 속합니다.']},
        'classification_relations':relation_candidates(Q,[v('가람은 마루에 속합니다.')['evidence']])}


def test_missing_relation_queries_separate_original_membership_and_bridge_within_two_slots():
    req=validate_plan(Q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})[0]
    c=relation_context();before=deepcopy(c)
    plans=plan_research(Q,c,set(),[req])
    assert len(plans)==2
    assert '가람' in plans[0]['query'] and '누리' in plans[0]['query'] and '마루' not in plans[0]['query']
    assert '마루' in plans[1]['query'] and '누리' in plans[1]['query'] and '가람' not in plans[1]['query']
    assert plans[1]['missing_relation_search']['discovery_only']
    assert all(len(p['query'])<400 and '아니다' not in p['query'] for p in plans)
    assert all(p['missing_relation_search']['synthetic_premise_allowed'] is False for p in plans)
    assert not plan_research(Q,c,{p['query'] for p in plans},[req])
    assert len(plan_research(Q,c,{plans[0]['query']},[req]))==1
    assert c==before


def test_question_evidence_can_be_checked_without_fabricating_answer_claim_verdicts():
    verdicts=[];evidence=[v('가람은 누리입니다.')['evidence']];before=deepcopy(evidence)
    audit,_=audit_polarity(Q,'확인 가능한 사실 답변이 없습니다.',verdicts,
        lambda *a:{'label':'supported','confidence':.99},proposed_answer='unconfirmed',evidence_candidates=evidence)
    assert audit['verified_direct_answer']=='yes' and not verdicts and evidence==before


def test_relation_pair_selection_is_bound_to_revalidated_original_provenance():
    req=validate_plan(Q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})[0]
    c=relation_context();pair=plan_research(Q,c,set(),[req])[1]
    scoped=relation_search_scope(Q,pair,c)
    assert scoped['question']=='마루는 누리인가요?' and scoped['requirement']['subject']=='마루'
    assert scoped['original_question']==Q and scoped['discovery_only']
    assert not scoped['answers_original_question'] and not scoped['synthetic_premise_allowed']
    broken=deepcopy(c);broken['classification_relations']['edges'][0]['source_text_sha256']='invalid'
    assert relation_search_scope(Q,pair,broken) is None
    assert relation_search_scope(Q,{**pair,'query':'임의 검색'},c) is None
    calls=[]
    audit,_=audit_polarity(Q,'部分',[v('마루는 누리가 아닙니다.')],lambda *a:calls.append(a),proposed_answer='unconfirmed')
    assert not calls and audit['requires_review']  # no synthetic subject substitution


def test_class_pair_context_is_not_compared_as_conflicting_original_subject_evidence():
    original={'text':'가람은 마루에 속합니다.'}
    bridge={'text':'마루는 누리에 속하지 않습니다.','context_role':'class_relation_discovery'}
    assert not comparable_relation_context(original,bridge)
    assert not comparable_relation_context(bridge,original)
    assert comparable_relation_context({**bridge},{'text':'마루는 누리에 속합니다.'})


def test_research_graph_searches_and_selects_pair_as_pair_not_original_subject(monkeypatch):
    import app.graph as gm
    from app.services.web_retrieval import WebSearchResult
    from app.schemas import ExternalEvidence
    graph=gm.VerificationGraph();searches=[];selection_questions=[]
    original=v('가람은 마루에 속합니다.')['evidence'];c=relation_context()
    req=validate_plan(Q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})[0]
    def search(query,**kwargs):
        searches.append(query)
        text='마루는 누리에 속하지 않습니다.' if len(searches)==2 else original['text']
        return WebSearchResult([ExternalEvidence(title='분류 원문',url='https://www.nasa.gov/fixture',
            text=text,source_type='government',score=1.)])
    def select(question,*args):selection_questions.append(question);return [0]
    monkeypatch.setattr(gm,'search_external_sources',search)
    monkeypatch.setattr(graph.llm,'select_question_sentences',select)
    monkeypatch.setattr(graph.llm,'generate',lambda *a:AnswerText(*build_structure(Q,{
        'direct_answer':'unconfirmed','facts':[original['text']],
        'limitations':[{'question_span':'누리','reason':'not_in_evidence'}]})))
    monkeypatch.setattr(graph.nli,'compare_sources',lambda *a:pytest.fail('different subjects are not opposing source claims'))
    try:
        result=graph._research({'question':Q,'answer':original['text'],'answer_coverage':c,
            'question_intents':[req],'question_evidence':[original],'iteration':0})
        # v69 excludes the already-available original paragraph before selection.
        assert len(searches)==2 and selection_questions==['마루는 누리인가요?']
        assert result['supplemental_research'][0]['semantic_relevance']['novelty_filter']['already_available_windows']==1
        rows=result['supplemental_research']
        assert rows[1]['relation_selection_scope']['answers_original_question'] is False
        assert rows[1]['evidence'][0]['context_role']=='class_relation_discovery'
        assert rows[1]['comparisons']==[]
        assert result['answer_structure']['direct_answer']['effective_proposal']=='unconfirmed'
    finally:graph.close()
