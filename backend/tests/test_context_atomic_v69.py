"""No paid calls. Context admission needs raw NLI; atomization preserves scope."""
import json
from pathlib import Path
from copy import deepcopy
import pytest
from app.services.classification_correction import classification_correction
from app.services.classification_admission import classification_admission
from app.services.atomic_classification import atomic_classification_facts
from app.services.structured_answer import build_structure,parse_answer,validated_structure
from app.services.polarity_audit import audit_polarity
from app.services.semantic_selection import select_passages
from app.services.question_planning import validate_plan
from app.schemas import ExternalEvidence

Q='가람은 누리인가요?'
SOURCE='가람은 과거 누리로 오인되었으나 현재 마루로 분류된다.'
ROOT=Path(__file__).resolve().parents[2]


def evidence(text):return {'text':text,'source_url':'https://www.nasa.gov/fixture','source_type':'government'}


def test_correction_admission_keeps_original_premise_and_needs_actual_refutation():
    context=classification_correction(Q,SOURCE)
    assert context['plain_text'][context['old_class_start']:context['old_class_end']]=='누리'
    assert not context['synthetic_premise_allowed'] and not context['truth_judgment']
    assert classification_admission(Q,SOURCE)['confirmation_eligible']
    for label,confirmed in [('refuted',True),('neutral',False),('supported',False)]:
        calls=[]
        audit,_=audit_polarity(Q,'부분 설명',[],lambda p,h:calls.append((p,h)) or {'label':label,'confidence':.99},
            proposed_answer='no',evidence_candidates=[evidence(SOURCE)])
        assert calls==[(SOURCE,'가람은 누리입니다')]
        assert (audit['status']=='confirmed_relation')==confirmed
        assert audit['comparisons'][0]['raw_prediction']['label']==label


@pytest.mark.parametrize('text',[
    '가람은 현재 마루로 분류된다.', # different class does not imply nonmembership
    '가람은 과거 누리로 분류되었으나 현재 마루로 분류된다.', # change is not mistake
    '가람은 과거 누리로 오인되었으나 현재 누리로 분류된다.',
    '다람은 과거 누리로 오인되었으나 현재 마루로 분류된다.',
    '가람의 부품은 과거 누리로 오인되었으나 현재 마루로 분류된다.',
    '가람은 과거 누리로 오인되었으나 현재 마루로 알려져 있다.',
    '만약 '+SOURCE,SOURCE+' 이 설명은 철회됐다.',
    '“'+SOURCE+'”',SOURCE.replace('현재 마루','현재 일부 마루'),
    SOURCE.replace('분류된다','분류되지 않는다'),
    SOURCE.replace('분류된다','분류될 가능성이 있다'),
])
def test_correction_cannot_strip_modality_retractions_parts_or_invent_disjointness(text):
    assert classification_correction(Q,text) is None


@pytest.mark.parametrize('source',[
    '가람은 과거 누리로 오인됐지만, 현재 마루로 분류됩니다.',
    '가람은 한때 누리로 오인되었지만 현재 마루로 분류된다.',
])
def test_correction_is_a_bounded_general_wording_rule_not_an_entity_answer(source):
    assert classification_correction(Q,source)['polarity']=='negative'


@pytest.mark.parametrize('fact,expected',[
    ('가람은 누리가 아닌 마루입니다.',['가람은 누리가 아닙니다.','가람은 마루입니다.']),
    ('가람은 누리가 아닌 마루이다.',['가람은 누리가 아니다.','가람은 마루이다.']),
    ('가람은 누리가 아닌 마루로 알려져 있습니다.',
        ['가람은 누리가 아닌 것으로 알려져 있습니다.','가람은 마루로 알려져 있습니다.']),
])
def test_generated_facts_are_split_with_negation_and_reportedness_preserved(fact,expected):
    payload={'direct_answer':'unconfirmed','facts':[fact],'limitations':[]};before=deepcopy(payload)
    legacy,data=build_structure(Q,payload)
    assert legacy==fact and 'atomic_expansions' not in data
    answer=parse_answer(Q,json.dumps(payload,ensure_ascii=False),lambda s:s)
    assert answer.structure['facts']==expected and str(answer)==' '.join(expected)
    assert answer.structure['atomic_expansions'][0]['original']==fact
    assert not answer.structure['atomic_expansions'][0]['source_premise_changed']
    assert validated_structure(Q,str(answer),answer.structure)
    assert validated_structure(Q,legacy,data) and payload==before


@pytest.mark.parametrize('fact',[
    '만약 가람은 누리가 아닌 마루입니다.',
    '가람은 누리가 아닌 것으로 추정되는 마루입니다.',
    '가람은 누리가 아닌 마루이며 다온입니다.',
    '가람은 누리가 아닌 마루의 부품입니다.',
    '가람은 누리가 아닌 마루 또는 다온입니다.',
])
def test_atomic_split_does_not_distribute_unknown_qualifications(fact):
    assert atomic_classification_facts(fact)==[fact]


def test_actual_v68_final_answer_is_split_but_old_record_remains_byte_identical():
    file=ROOT/'test-results/v68-retest-two-20261107/N002.json';before=file.read_bytes();r=json.loads(before)
    fact=r['result']['answer']
    parts=atomic_classification_facts(fact)
    assert len(parts)==2 and all('알려져 있습니다' in p for p in parts)
    assert '식물이 아닌 것으로' in parts[0] and '다세포 동물' in parts[1]
    assert file.read_bytes()==before
    old=r['result']['answer_coverage']['structured_answer']
    assert validated_structure(r['question'],fact,old)  # legacy answer not relabelled or rewritten


def test_novelty_filter_does_not_spend_selection_budget_on_existing_parent_or_children():
    old='가람은 누리에 속합니다. 가람은 오래된 대상입니다.'
    new='가람은 누리에 속하지 않습니다.'
    items=[ExternalEvidence(title='분류',url='https://www.nasa.gov/fixture',text=text,score=1,source_type='government')
        for text in [old,new]]
    req=validate_plan(Q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})[0];calls=[]
    def select(q,r,s):calls.append(list(s));return list(range(len(s)))
    selected,audit=select_passages(Q,req,items,select,exclude_seen={('https://www.nasa.gov/fixture',old)})
    assert len(calls)==1 and calls[0]==[new]
    assert [s.text for s in selected]==[new] and audit['novelty_filter']['already_available_windows']>=1
    assert not audit['novelty_filter']['existing_evidence_discarded']


def test_all_seen_is_no_candidates_not_provider_failure_or_negative_nli():
    text='가람은 누리에 속합니다.'
    item=ExternalEvidence(title='분류',url='https://www.nasa.gov/fixture',text=text,score=1,source_type='government')
    req=validate_plan(Q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})[0]
    selected,audit=select_passages(Q,req,[item],lambda *a:pytest.fail('No redundant selector request'),
        exclude_seen={(item.url,text)})
    assert selected==[] and audit['status']=='no_candidates' and audit['truth_judgment'] is False


def test_temporal_query_focus_comes_from_recorded_missing_scope_not_an_answer_dictionary():
    from app.services.conclusion_research import missing_relation_search
    r=json.loads((ROOT/'test-results/v68-retest-two-20261107/N002.json').read_bytes())
    c=deepcopy(r['result']['answer_coverage']);before=deepcopy(c)
    p=missing_relation_search(r['question'],c['question_plan']['intents'][0],c,'repair')
    assert p['missing_relation_focus']=='temporal_correction' and '현재 분류 과거 분류' in p['query']
    assert len(p['query'])<400 and p['query_budget']==2 and p['completion_policy_unchanged']
    assert not p['answers_question'] and c==before


def test_graph_decomposition_covers_both_generated_assertions_without_touching_source(monkeypatch):
    from app.graph import VerificationGraph
    graph=VerificationGraph()
    raw=json.dumps({'direct_answer':'unconfirmed','facts':['가람은 누리가 아닌 마루로 알려져 있습니다.'],
        'limitations':[{'question_span':'누리','reason':'not_in_evidence'}]},ensure_ascii=False)
    answer=parse_answer(Q,raw,lambda s:s)
    monkeypatch.setattr(graph.llm,'decompose',lambda *a:pytest.fail('Structured facts need no extra decomposition API'))
    try:
        result=graph._decompose({'question':Q,'answer':str(answer),'answer_structure':answer.structure})
        assert result['claims']==answer.structure['facts'] and len(result['claims'])==2
        assert result['claim_coverage']['complete'] and not result['claims_truncated']
    finally:graph.close()


@pytest.mark.parametrize('prediction',[{'label':'refuted','confidence':.79},
    {'label':'refuted','confidence':.99,'requires_review':True}])
def test_correction_does_not_override_confidence_or_model_diagnostic_holds(prediction):
    audit,_=audit_polarity(Q,'부분 설명',[],lambda *a:prediction,
        proposed_answer='no',evidence_candidates=[evidence(SOURCE)])
    assert audit['requires_review'] and audit['verified_direct_answer']=='unconfirmed'
