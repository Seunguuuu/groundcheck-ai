"""Shared definition/attribute bindings: local regression, no paid calls."""
from copy import deepcopy
from pathlib import Path
import json
import pytest
from app.services.definition_context import definition_context,classification_only_claim
from app.services.classification_admission import classification_admission
from app.services.classification_relations import relation_candidates
from app.services.epistemic_scope import wording_audit
from app.services.polarity_audit import audit_polarity
from app.services.supplemental_research import plan_research
from app.services.question_planning import validate_plan
from app.services.question_conclusion import question_conclusion

ROOT=Path(__file__).resolve().parents[2]
Q='가람은 누리인가요?'
SOURCE='가람(학명: Garam)은 여과 섭식 마루의 일종으로 현재 살아있는 바른 중 가장 크기가 큰 것으로 알려져 있다.'


def item(text=SOURCE):
    return {'id':'fixture','text':text,'source':'offline fixture','source_type':'government',
            'source_url':'https://www.nasa.gov/fixture','score':1.}


def verdict(claim,text=SOURCE):
    return {'claim':claim,'label':'supported','confidence':.99,'verification_method':'nli',
            'evidence':item(text),'comparison_items':[]}


def test_shared_definition_preserves_copied_class_and_scopes_attribute_subjects():
    parsed=definition_context(SOURCE,'가람')
    assert parsed['definition_firm'] and parsed['reported_scope']=='rank_attribute'
    assert parsed['class_phrase']=='여과 섭식 마루' and parsed['discovery_head']=='마루'
    assert parsed['plain_text'][parsed['class_start']:parsed['class_end']]=='여과 섭식 마루'
    assert {r['role'] for r in parsed['nested_attribute_roles']}=={'relative_clause','rank_attribute'}
    assert not parsed['truth_judgment'] and not parsed['source_rewrite']


def test_shared_definition_admits_observation_but_does_not_infer_requested_class_exclusion():
    parsed=classification_admission(Q,SOURCE)
    assert parsed['eligible'] and not parsed['confirmation_eligible']
    calls=[]
    audit,_=audit_polarity(Q,'가람은 마루입니다.',[verdict('가람은 마루입니다.')],
        lambda p,h:calls.append((p,h)) or {'label':'refuted','confidence':.999},proposed_answer='no')
    assert calls==[(SOURCE,'가람은 누리입니다')]
    assert audit['requires_review'] and audit['status']=='unconfirmed'


@pytest.mark.parametrize('raw,confirmed',[
    ({'label':'supported','confidence':.99},True),
    ({'label':'neutral','confidence':.99},False),
    ({'label':'supported','confidence':.5},False),
    ({'label':'supported','confidence':.99,'requires_review':True},False),
])
def test_exact_definition_binding_still_requires_independent_raw_nli(raw,confirmed):
    text=SOURCE.replace('여과 섭식 마루','누리');calls=[]
    audit,_=audit_polarity(Q,'가람은 누리입니다.',[verdict('가람은 누리입니다.',text)],
        lambda p,h:calls.append((p,h)) or raw,proposed_answer='yes')
    assert calls==[(text,'가람은 누리입니다')]
    assert (audit['status']=='confirmed_relation')==confirmed
    assert not audit['truth_judgment']


def test_discovery_head_is_not_a_membership_edge_or_auto_proof():
    before=deepcopy(item());relations=relation_candidates(Q,[before])
    assert relations['status']=='missing_relation' and not relations['paths']
    edge=relations['edges'][0]
    assert edge['relation']=='context_group' and edge['object']=='마루' and edge['discovery_only']
    assert edge['quote']==SOURCE and edge['extracted_sentence']==SOURCE and not edge['nli_evaluated']
    assert edge['definition_context']['reported_scope']=='rank_attribute'
    assert before==item() and not relations['automatic_verified']


@pytest.mark.parametrize('text',[
    SOURCE.replace('현재 살아있는','가상 모형에서 현재 살아있는'),
    SOURCE.replace('으로 현재','으로 추정되며 현재'),
    SOURCE.replace('마루의','가짜 마루의'),
    SOURCE.replace('마루의','일부 마루의'),
    SOURCE.replace('(학명: Garam)','(소설 속 동물)'),
    SOURCE.replace('(학명: Garam)','(상상 속)'),
    SOURCE.replace('마루의','마루(소설 속)의'),
    SOURCE.replace('현재 살아있는 바른 중','다하는 현재 살아있는 바른 중'),
    SOURCE.replace('현재 살아있는 바른 중','다온은 바른 중'),
    '만약 '+SOURCE,
    '“'+SOURCE+'”라는 설명은 오해다.',
    SOURCE+' 그러나 이 분류는 실제 대상에 적용되지 않는다.',
    '가람은 마루의 일종으로 알려져 있다.',
    '가람은 마루의 일종으로 추정된다.',
    '가람의 부품은 마루의 일종으로 현재 살아있는 바른 중 가장 크기가 큰 것으로 알려져 있다.',
])
def test_qualifiers_quotation_other_actors_and_parts_are_not_new_firm_definitions(text):
    assert definition_context(text,'가람') is None
    assert not any(e.get('definition_context') for e in relation_candidates(Q,[item(text)])['edges'])


@pytest.mark.parametrize('claim',[
    '가람은 누리가 아닌 현존하는 바른에 속합니다.',
    '가람은 마루입니다.',
    '가람은 여과 섭식 마루의 일종이다.',
])
def test_reported_rank_is_not_smeared_over_classification_only_claim(claim):
    row=verdict(claim);before=deepcopy(row)
    result=wording_audit(Q,[row])
    assert not result['requires_revision']
    assert result['scope_diagnostics'][0]['code']=='reported_rank_not_classification'
    assert row==before and not result['truth_judgment']


@pytest.mark.parametrize('claim',[
    '가람은 가장 큰 바른이다.',
    '가람은 마루이며 크기가 크다.',
    '가람은 현재 살아있는 바른 중 가장 크기가 큰 동물이다.',
])
def test_reported_rank_claim_itself_must_keep_reportedness(claim):
    assert not classification_only_claim(claim,'가람')
    result=wording_audit(Q,[verdict(claim)])
    assert result['requires_revision']
    assert result['findings'][0]['code']=='source_qualification_lost'


@pytest.mark.parametrize('text',[
    '가람은 마루의 일종으로 알려져 있다.',
    '가람은 마루의 일종으로 추정된다.',
    '연구팀은 가람이 마루의 일종이라고 주장했다.',
])
def test_qualification_on_definition_itself_is_never_dropped(text):
    assert wording_audit(Q,[verdict('가람은 마루의 일종이다.',text)])['requires_revision']


def test_parent_window_retraction_is_not_lost_when_wording_is_split_into_sentences():
    text=SOURCE+' 그러나 이 분류는 실제 대상에 적용되지 않는다.'
    result=wording_audit(Q,[verdict('가람은 마루입니다.',text)])
    assert result['requires_revision'] and not result['scope_diagnostics']


def test_coordinated_class_phrase_is_not_reduced_to_requested_single_class_for_confirmation():
    text=SOURCE.replace('여과 섭식 마루','마루와 누리')
    parsed=classification_admission(Q,text)
    assert parsed['eligible'] and not parsed['confirmation_eligible']
    assert parsed['definition_context']['class_phrase']=='마루와 누리'


def test_archived_whale_shark_activates_source_linked_research_without_changing_answer_or_raw_verdict():
    path=ROOT/'test-results/v64-new-two-20261107/N002.json'
    before=path.read_bytes();record=json.loads(before);s=record['result'];rows=deepcopy(s['verdicts'])
    source=rows[0]['evidence']['text'];binding=definition_context(source)
    assert binding['subject']=='고래상어' and binding['discovery_head']=='상어'
    quality=wording_audit(record['question'],rows)
    assert not quality['requires_revision'] and quality['scope_diagnostics']
    c=deepcopy(s['answer_coverage']);c['answer_quality']=quality
    c['classification_relations']=relation_candidates(record['question'],[v['evidence'] for v in rows])
    c['question_conclusion']=question_conclusion(record['question'],s['answer'],rows,c)
    assert c['question_conclusion']['status']=='partial_supported'
    plans=plan_research(record['question'],c,set(),c['question_plan']['intents'])
    assert len(plans)==2 and plans[0]['missing_relation_search']['source_terms']==['상어']
    assert '상어' in plans[1]['query'] and '포유류' in plans[1]['query']
    calls=[]
    audit,_=audit_polarity(record['question'],s['answer'],rows,
        lambda p,h:calls.append((p,h)) or {'label':'refuted','confidence':.99},proposed_answer='no')
    assert calls==[(source,'고래상어는 포유류입니다')]
    assert audit['requires_review']
    assert path.read_bytes()==before and rows==s['verdicts']


def test_archived_platypus_still_reaches_original_nli_and_is_not_relabelled():
    path=ROOT/'test-results/v64-new-two-20261107/N001.json'
    before=path.read_bytes();record=json.loads(before);s=record['result'];calls=[]
    audit,_=audit_polarity(record['question'],s['answer'],deepcopy(s['verdicts']),
        lambda p,h:calls.append((p,h)) or {'label':'supported','confidence':.99},proposed_answer='yes')
    assert calls and audit['status']=='confirmed_relation' and path.read_bytes()==before
