"""Explicit membership roles and one-hop discovery-only subject continuity."""
from copy import deepcopy
from pathlib import Path
import json
import pytest
from app.services.membership_context import membership_context,reported_class_context
from app.services.classification_admission import classification_admission
from app.services.classification_relations import relation_candidates
from app.services.polarity_audit import audit_polarity
from app.services.supplemental_research import plan_research
from app.services.question_conclusion import question_conclusion

ROOT=Path(__file__).resolve().parents[2];Q='가람은 누리인가요?'


def evidence(text):
    return {'id':'fixture','text':text,'source':'offline fixture','source_url':'https://www.nasa.gov/fixture',
            'source_type':'government','score':1.}


@pytest.mark.parametrize('text,polarity',[
    ('가람은 누리에 속하는 낙엽성 마루이다.','positive'),
    ('가람은 누리에 속하는 마루입니다.','positive'),
    ('가람은 누리에 속한다.','positive'),
    ('가람은 누리에 속하지 않는 마루이다.','negative'),
    ('가람은 누리에 속하지 않습니다.','negative'),
    ('가람(銀杏--, 학명: Ginkgo biloba Linné 깅크고 빌로바 린네[*])은 누리에 속하는 마루이다.','positive'),
])
def test_membership_object_is_bound_before_relative_predicate_without_rewriting(text,polarity):
    parsed=membership_context(text,'가람')
    assert parsed['class_phrase']=='누리' and parsed['polarity']==polarity
    assert parsed['plain_text'][parsed['class_start']:parsed['class_end']]=='누리'
    assert parsed['predicate_text'] in text and not parsed['synthetic_premise_allowed']
    calls=[];proposed='no' if polarity=='negative' else 'yes'
    audit,_=audit_polarity(Q,'부분 사실',[{'evidence':evidence(text)}],
        lambda p,h:calls.append((p,h)) or {'label':'refuted' if proposed=='no' else 'supported','confidence':.99},
        proposed_answer=proposed)
    assert calls==[(text,'가람은 누리입니다')] and audit['status']=='confirmed_relation'


@pytest.mark.parametrize('text',[
    '다른가람은 누리에 속하는 마루이다.',
    '가람의 부품은 누리에 속하는 마루이다.',
    '가람은 누리에 속하는 마루의 부품이다.',
    '가람은 누리에 속하는 마루 모형이다.',
    '가람은 누리에 속하는 마루 관찰용 도구이다.',
    '가람은 누리에 속하는 마루와 다온이다.',
    '가람은 누리에 속하는 마루를 연구하는 기관이다.',
    '가람은 다온이 누리에 속하는 마루이다.',
    '가람은 누리에 속하는 마루라고 주장한다.',
    '가람은 과거 누리에 속하는 마루이다.',
    '가람은 누리에 속하는 마루였다고 한다.',
    '가람은 일부 조건에서 누리에 속하는 마루이다.',
    '만약 가람은 누리에 속하는 마루이다.',
    '가람(소설 속, 학명: Garam)은 누리에 속하는 마루이다.',
    '가람은 누리에 속하는 마루이다. 그러나 이 분류는 실제로 적용되지 않는다.',
    '가람은 누리에 속하는 마루이다. 이 분류는 사실이 아니다.',
])
def test_subject_part_scope_modality_and_parent_retraction_are_not_new_confirmation(text):
    assert membership_context(text,'가람') is None
    parsed=classification_admission(Q,text)
    assert not parsed['confirmation_eligible']


@pytest.mark.parametrize('raw',[
    {'label':'neutral','confidence':.99}, {'label':'supported','confidence':.7},
    {'label':'refuted','confidence':.99}, {'label':'supported','confidence':.99,'requires_review':True},
])
def test_explicit_membership_role_never_replaces_raw_nli_or_its_diagnostics(raw):
    text='가람은 누리에 속하는 마루이다.'
    audit,_=audit_polarity(Q,'부분 사실',[{'evidence':evidence(text)}],lambda *a:raw,proposed_answer='yes')
    assert audit['requires_review'] and audit['comparisons'][0]['raw_prediction']==raw


@pytest.mark.parametrize('text',[
    '가람은 누리에 속한다. 이 분류는 사실이 아니다.',
    '가람은 누리입니다. 이 설명은 정확하지 않습니다.',
])
def test_legacy_direct_predicate_cannot_bypass_parent_retraction(text):
    calls=[]
    audit,_=audit_polarity(Q,'부분 사실',[{'evidence':evidence(text)}],
        lambda *a:calls.append(a) or {'label':'supported','confidence':.999},proposed_answer='yes')
    assert not calls and audit['requires_review']
    assert audit['direct_evidence_rejections'][0]['classification_admission']['reason']=='parent_statement_retracted'


REPORTED='가람(Garam)은 라틴어에서 유래한 이름으로, 독특한 형태가 특징입니다. 가장 원시적인 다세포 마루로 알려져 있으며, 물이 있는 곳이라면 서식할 수 있다고 전해집니다.'


def test_adjacent_omitted_subject_is_observation_and_source_linked_discovery_only():
    parsed=reported_class_context(REPORTED,'가람')
    assert parsed['subject_inherited'] and parsed['discovery_only'] and not parsed['confirmation_candidate']
    assert parsed['discovery_head']=='마루'
    assert parsed['plain_text'][parsed['class_start']:parsed['class_end']]=='가장 원시적인 다세포 마루'
    relations=relation_candidates(Q,[evidence(REPORTED)])
    assert relations['frontier_terms']==['마루'] and not relations['paths']
    assert relations['edges'][0]['reported_class_context']['subject_inherited']
    assert relations['edges'][0]['quote']==REPORTED
    calls=[]
    audit,_=audit_polarity(Q,'가람은 다세포 마루로 알려져 있습니다.',[{'evidence':evidence(REPORTED)}],
        lambda p,h:calls.append((p,h)) or {'label':'refuted','confidence':.999},proposed_answer='no')
    assert calls==[(REPORTED,'가람은 누리입니다')]
    assert audit['requires_review'] and audit['verified_direct_answer']=='unconfirmed'


@pytest.mark.parametrize('text',[
    REPORTED.replace('가람(Garam)','다른가람(Garam)'),
    REPORTED.replace('가람(Garam)','가람의 부품'),
    REPORTED.replace('가장 원시적인','다온은 가장 원시적인'),
    REPORTED.replace('가장 원시적인','과거에는 가장 원시적인'),
    REPORTED.replace('독특한 형태가 특징입니다.','독특한 형태가 특징이며 다하는 마루입니다.'),
    REPORTED.replace('알려져 있으며','알려져 있다고 주장하며'),
    REPORTED.replace('라틴어에서 유래한 이름으로','누리라고 주장된 이름으로'),
    '만약 '+REPORTED,
])
def test_subject_continuity_does_not_cross_other_actors_history_or_quotation(text):
    assert reported_class_context(text,'가람') is None


def test_historical_parent_context_remains_marked_and_can_never_confirm_current_membership():
    text=REPORTED+' 과거에는 누리로 오인되기도 했다.'
    parsed=reported_class_context(text,'가람')
    assert parsed['historical_parent_context'] and parsed['confirmation_candidate'] is False
    audit,_=audit_polarity(Q,'부분 사실',[{'evidence':evidence(text)}],
        lambda *a:{'label':'refuted','confidence':.999},proposed_answer='no')
    assert audit['requires_review']


def test_same_elliptical_sentence_in_different_parent_windows_keeps_distinct_context_identities():
    longer=REPORTED+' 과거에는 누리로 오인되기도 했다.'
    relations=relation_candidates(Q,[evidence(REPORTED),evidence(longer)])
    edges=[e for e in relations['edges'] if e.get('reported_class_context')]
    assert len(edges)==2 and len({e['id'] for e in edges})==2
    assert {e['reported_class_context']['historical_parent_context'] for e in edges}=={True,False}
    assert not relations['paths']


@pytest.mark.parametrize('case_id',['N001','N002'])
def test_actual_v65_cases_preserve_sources_and_role_policy(case_id):
    path=ROOT/f'test-results/v65-new-two-20261107/{case_id}.json'
    before=path.read_bytes();record=json.loads(before);s=record['result'];rows=deepcopy(s['verdicts']);calls=[]
    expected='supported' if case_id=='N001' else 'refuted'
    audit,_=audit_polarity(record['question'],s['answer'],rows,
        lambda p,h:calls.append((p,h)) or {'label':expected,'confidence':.99},
        proposed_answer='yes' if case_id=='N001' else 'no')
    assert calls and (audit['status']=='confirmed_relation')==(case_id=='N001')
    c=deepcopy(s['answer_coverage']);c['polarity_audit']=audit
    c['classification_relations']=relation_candidates(record['question'],[r['evidence'] for r in rows])
    c['question_conclusion']=question_conclusion(record['question'],s['answer'],rows,c)
    if case_id=='N001':
        assert c['classification_relations']['paths']
    else:
        assert c['classification_relations']['frontier_terms']==['동물']
        plans=plan_research(record['question'],c,set(),c['question_plan']['intents'])
        assert len(plans)==2 and plans[0]['missing_relation_search']['source_terms']==['동물']
    assert path.read_bytes()==before and rows==s['verdicts']


def test_archived_ginkgo_graph_can_complete_only_after_both_claim_and_question_checks(monkeypatch):
    import app.graph as gm
    from app.services.structured_answer import build_structure
    path=ROOT/'test-results/v65-new-two-20261107/N001.json';before=path.read_bytes()
    r=json.loads(before);s=r['result'];fact=s['answer'];graph=gm.VerificationGraph();calls=[]
    answer,structure=build_structure(r['question'],{'facts':[fact],'limitations':[],'direct_answer':'yes'})
    monkeypatch.setattr(graph.llm,'select_question_sentences',lambda *a:[0])
    monkeypatch.setattr(graph.nli,'predict',lambda p,h:calls.append((p,h)) or {'label':'supported','confidence':.99,
        'probabilities':{'supported':.99,'refuted':.005,'neutral':.005}})
    state={'question':r['question'],'answer':answer,'answer_structure':structure,'claims':[fact],
        'question_intents':s['answer_coverage']['question_plan']['intents'],'iteration':0,
        'claim_evidence':{fact:[s['verdicts'][0]['evidence']]},
        'semantic_claim_evidence':{fact:[c['evidence_id'] for c in s['verdicts'][0].get('relation_checks',[])
            if c.get('semantic_eligibility_confirmed')]}}
    try:
        verified=graph._verify(state)
        assert len(calls)==2
        assert verified['answer_coverage']['polarity_audit']['status']=='confirmed_relation'
        assert graph._route_after_verification({**state,**verified})=='complete'
        assert path.read_bytes()==before
    finally:graph.close()
