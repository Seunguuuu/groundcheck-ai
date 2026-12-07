from copy import deepcopy
import pytest
from app.services.quantity_binding import compare_quantities,bindings
from app.services.relation_audit import audit_relations,apply_relation_policy
from app.services.verification_policy import comparison_guard


def test_new_owner_gap_is_held_without_requiring_a_known_attribute_on_the_target():
    claim='가람의 가격은 8000원이다.';source='가람은 출시되었으며 누리의 가격은 8000원이다.'
    audit=compare_quantities(claim,source)
    assert audit['status']=='owner_mismatch' and audit['requires_review']
    assert comparison_guard(claim,source) and not audit['truth_judgment']


@pytest.mark.parametrize('claim,source',[
    ('가람의 용량은 2000밀리리터이다.','가람의 용량은 정확히 2리터이다.'),
    ('누리의 길이는 250센티미터이다.','누리의 길이는 2.5미터이다.'),
    ('다온의 무게는 2500그램이다.','다온의 무게는 2.5킬로그램이다.'),
    ('마루의 기간은 120분이다.','마루의 기간은 2시간이다.'),
])
def test_exact_decimal_conversion_retains_owner_attribute_and_original_spans(claim,source):
    audit=compare_quantities(claim,source)
    assert audit['status']=='aligned' and not audit['requires_review']
    for row in [*audit['claim_bindings'],*audit['source_bindings']]:
        assert row['plain_text'][row['start']:row['end']]==row['text']
    assert audit['nli_prediction_rewritten'] is False


def test_model_refutation_against_exact_equivalence_is_a_review_hold_not_synthetic_entailment():
    audit=audit_relations('가람의 용량은 2000밀리리터이다.','가람의 용량은 정확히 2리터이다.')
    raw={'label':'refuted','confidence':.99,'probabilities':{'supported':.005,'neutral':.005,'refuted':.99}}
    before=deepcopy(raw);effective,held=apply_relation_policy(raw,audit)
    assert held and effective['confidence']==0 and raw==before
    assert audit['bound_quantity']['status']=='aligned'


@pytest.mark.parametrize('claim,source,status',[
    ('가람의 용량은 200밀리리터이다.','가람의 용량은 2리터이다.','value_mismatch'),
    ('가람의 가격은 8000원이다.','누리의 가격은 8000원이다.','owner_mismatch'),
    ('가람의 가격은 8000원이다.','가람의 가격은 8000원이다. 가람의 가격은 9000원이다.','conflicting_values'),
    ('가람의 가격은 8000원이다.','가람의 가격은 8000원이다. 누리의 가격은 9000원이다.','aligned'),
])
def test_multiple_values_and_entities_are_not_reduced_to_a_convenient_number(claim,source,status):
    assert compare_quantities(claim,source)['status']==status


@pytest.mark.parametrize('prefix',['만약 ','과거 ','현재 ','2024년 ','약 ','이 설명은 철회됐다. ','“'])
def test_unknown_parent_scope_is_not_a_calculation_proof(prefix):
    result=compare_quantities('가람의 용량은 2000밀리리터이다.',prefix+'가람의 용량은 2리터이다.')
    assert result['status']=='unassessed'
    assert result['requires_review']


@pytest.mark.parametrize('claim,source',[
    ('가람의 무게는 2리터이다.','가람의 무게는 2000밀리리터이다.'),
    ('가람의 용량은 2리터가 아니다.','가람의 용량은 2리터이다.'),
    ('가람의 용량은 2리터이다.','가람의 용량은 1~2리터이다.'),
    ('가람의 용량은 2리터이다.','가람의 용량은 2리터이며 누리의 용량은 3리터이다.'),
])
def test_unsupported_unit_scope_or_grammar_is_not_guessed(claim,source):
    assert compare_quantities(claim,source)['status']=='unassessed'
