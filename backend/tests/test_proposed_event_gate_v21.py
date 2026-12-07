import importlib.util
from pathlib import Path
import pytest

spec=importlib.util.spec_from_file_location('proposal',Path(__file__).resolve().parents[1]/'scripts/proposed_event_gate_v21.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)


def test_invitation_signature_is_not_membership_occurrence():
    result=module.proposed_eligibility('표본국은 2001년에 기구에 가입했다.',
        '표본국은 2001년에 가입초청협정에 서명했다.')
    assert not result['eligible_for_semantic_selection']
    assert result['reason']=='explicit_different_event'


def test_unknown_paraphrase_reaches_semantics_without_a_truth_label():
    result=module.proposed_eligibility('가상기구는 2001년에 출범했다.',
        '가상기구는 2001년에 정식 기구가 되었다.')
    assert result['eligible_for_semantic_selection'] and result['needs_semantic_confirmation']
    assert result['truth_label'] is None


@pytest.mark.parametrize('year',[2001,2002])
def test_same_event_values_are_not_selected_by_expected_truth(year):
    result=module.proposed_eligibility('표본국은 2001년에 기구에 가입했다.',
        f'표본국은 {year}년에 기구에 가입했다.')
    assert result['eligible_for_semantic_selection'] and result['truth_label'] is None


def test_cross_language_is_not_silently_approved():
    result=module.proposed_eligibility('가상기구는 2001년에 출범했다.',
        'The imaginary organization became an official body in 2001. It served a large number of regional members.')
    assert not result['eligible_for_semantic_selection']


def test_opposing_class_does_not_force_refutation_or_allow_false_support():
    claim='가상동물은 어류이다.';passage='가상동물은 포유류이다.'
    eligibility=module.proposed_eligibility(claim,passage)
    assert eligibility['eligible_for_semantic_selection'] and eligibility['post_nli_guard_required']
    assert eligibility['needs_semantic_confirmation'] and eligibility['truth_label'] is None
    result,held=module.proposed_classification_policy(claim,passage,{'label':'supported'})
    assert result['label']=='neutral' and held
    raw={'label':'refuted','confidence':.91}
    result,held=module.proposed_classification_policy(claim,passage,raw)
    assert result==raw and not held


def test_negative_classification_is_not_converted_from_opposing_nouns():
    raw={'label':'supported','confidence':.91}
    result,held=module.proposed_classification_policy('가상동물은 어류가 아니다.',
        '가상동물은 포유류이다.',raw)
    assert result==raw and not held
