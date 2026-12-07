"""Synthetic diagnostic regressions, not a factual accuracy benchmark."""
from copy import deepcopy
import pytest
from app.services.classification_admission import classification_admission
from app.services.membership_context import source_sentences
from app.services.polarity_audit import audit_polarity

Q='가람은 누리인가요?'


def evidence(text, index=0):
    return {'evidence':{'id':str(index),'text':text,'source_type':'government',
        'source_url':f'https://www.nasa.gov/fixture/{index}','score':1.}}


@pytest.mark.parametrize('positive',[
    '가람은 누리이다.',
    '가람은 지역에서 발견된 누리 중 하나이다.',
    '가람은 누리에 속합니다.',
])
@pytest.mark.parametrize('reverse',[False,True])
def test_opposing_requested_predicates_in_one_parent_never_confirm(positive,reverse):
    rows=[positive,'가람은 누리가 아닙니다.']
    text=' '.join(reversed(rows) if reverse else rows)
    result=classification_admission(Q,text)
    assert not result['confirmation_eligible']
    assert result['reason']=='opposing_requested_predicates_in_parent'
    assert {r['polarity'] for r in result['parent_coherence']['relations']}=={'positive','negative'}
    for row in result['parent_coherence']['relations']:
        assert text[row['start']:row['end']]==row['text']
    calls=[]
    audit,_=audit_polarity(Q,'예.',[evidence(text)],
        lambda *args:calls.append(args) or {'label':'supported','confidence':.999},proposed_answer='yes')
    assert audit['requires_review'] and audit['verified_direct_answer']=='unconfirmed'
    assert not calls


def test_other_subject_and_repeated_same_polarity_do_not_create_conflict():
    for text in ['가람은 누리이다. 다온은 누리가 아닙니다.',
                 '가람은 누리이다. 가람은 누리에 속합니다.']:
        assert classification_admission(Q,text)['confirmation_eligible']


def test_explicit_historical_correction_still_uses_its_existing_whole_window_parse():
    result=classification_admission(Q,'가람은 과거 누리로 오인되었으나 현재 다온으로 분류된다.')
    assert result['confirmation_eligible'] and result['polarity']=='negative'
    assert result['reason']=='explicit_past_misclassification_corrected'


def test_semicolon_opposition_is_not_hidden_by_the_first_relation():
    result=classification_admission(Q,'가람은 누리이다; 가람은 누리가 아닙니다.')
    assert not result['confirmation_eligible']
    assert result['reason']=='opposing_requested_predicates_in_parent'


def test_unbounded_parent_cannot_confirm_by_inspecting_only_a_short_prefix():
    result=classification_admission(Q,'가람은 누리이다. '+'부연 설명이다. '*12)
    assert not result['confirmation_eligible']
    assert result['reason']=='parent_coherence_budget_exceeded'


@pytest.mark.parametrize('text',[
    '가람은 누리이다. 길이는 2.5미터이다.',
    '가람은 누리이다. 값은 0.25이다. 다음 설명이다.',
    '가람은 누리이다. 값은 3.141592이다.',
])
def test_sentence_spans_do_not_cut_decimal_values(text):
    spans=source_sentences(text)
    assert ''.join(s[0] for s in spans)==text
    assert all(not s[0].strip().startswith(('5미터','25이다','141592')) for s in spans)
    assert len(spans)==(3 if '다음' in text else 2)


def test_two_comparison_budget_includes_opposing_direct_candidate():
    values=[evidence('가람은 누리이다.',0),evidence('가람은 누리에 속합니다.',1),
            evidence('가람은 누리가 아닙니다.',2)]
    before=deepcopy(values);calls=[]
    def predict(p,h):
        calls.append(p)
        return {'label':'refuted' if '아닙니다' in p else 'supported','confidence':.99}
    audit,_=audit_polarity(Q,'예.',values,predict,proposed_answer='yes')
    assert len(calls)==2 and any('아닙니다' in s for s in calls)
    assert audit['requires_review'] and audit['status']=='conflict'
    assert audit['candidate_selection']['opposing_polarities_represented']
    assert values==before


def test_diversity_selection_does_not_invent_a_relation_from_another_class():
    calls=[]
    values=[evidence('가람은 누리이다.',0),evidence('가람은 누리에 속합니다.',1),
            evidence('가람은 다온이다.',2)]
    audit,_=audit_polarity(Q,'예.',values,
        lambda p,h:calls.append(p) or {'label':'supported','confidence':.99},proposed_answer='yes')
    assert len(calls)==2 and audit['status']=='confirmed_relation'
    assert not audit['candidate_selection']['opposing_polarities_represented']
