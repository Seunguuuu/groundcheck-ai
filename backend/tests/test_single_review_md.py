import copy
import pytest
from scripts.import_single_review_md import import_markdown, analyze_single, markdown_report
from scripts.prepare_feedback_study import sha


def fixture():
    cases = [{'id':'PAIR-abcdef','family':'N1','category':'사건','premise':'원문입니다.','hypothesis':'주장입니다.'}]
    manifest = {'cases':cases,'dataset_sha256':sha(cases),'scope':'diagnostic',
                'predictions':{'PAIR-abcdef':{'label':'neutral','policy_label':'neutral'}}}
    text = '## 1. PAIR-abcdef\n\n전제: 원문입니다.\n\n주장: 주장입니다.\n\n판정: 지지\n\n이유: 사용자가 판단함\n'
    return manifest, text


def test_import_preserves_user_reason_and_no_B():
    manifest, text = fixture()
    review = import_markdown(text,manifest)
    assert review['cases'][0]['note'] == '사용자가 판단함'
    report = analyze_single(review,manifest)
    assert report['reviewer_B_status'] == 'not_performed'
    assert report['human_human_agreement'] is None
    assert report['human_A_vs_raw_NLI']['agreement'] == 0
    assert report['human_A_vs_raw_NLI']['macro_f1'] is None
    assert '미실시' in markdown_report(report)


@pytest.mark.parametrize('replacement',[('판정: 지지','판정: 미검수'), ('원문입니다.','바뀐원문'), ('이유: 사용자가 판단함','이유: ')])
def test_refuse_unreviewed_or_changed_input(replacement):
    manifest, text = fixture()
    with pytest.raises(ValueError):
        import_markdown(text.replace(*replacement),manifest)


def test_duplicate_and_tampered_manifest_rejected():
    manifest, text = fixture()
    with pytest.raises(ValueError):
        import_markdown(text+text,manifest)
    manifest['cases'][0]['premise']='바뀜'
    with pytest.raises(ValueError):
        import_markdown(text,manifest)
