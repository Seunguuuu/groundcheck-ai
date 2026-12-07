"""Quantity-vs-class routing and past inflection. No paid/model inference."""
import json
from pathlib import Path
import pytest
from app.services.question_semantics import quantified_nominal_spec,question_routing
from app.services.classification_relevance import classification_terms
from app.services.classification_admission import classification_admission
from app.services.past_question import past_polar_proposition
from app.services.polarity_audit import original_proposition,audit_polarity

@pytest.mark.parametrize('predicate',['두 개','2개','세 마리','정확히 네 개','약 다섯 가지','총 열두 개','두 개 이상'])
def test_count_predicate_is_not_a_taxonomy_question(predicate):
    q=f'가람의 구성품은 {predicate}인가요?'
    spec=quantified_nominal_spec(q)
    assert spec and spec['copied_predicate']==predicate and not spec['numeric_value_inferred']
    assert classification_terms(q) is None
    assert classification_admission(q,'가람에는 두 개의 구성품이 있다.') is None
    assert question_routing(q)['kind']=='quantified_nominal'
    assert original_proposition(q)[0]==f'가람의 구성품은 {predicate}입니다'

@pytest.mark.parametrize('q',['가람은 두부인가요?','가람은 세균류인가요?',
    '가람은 한류인가요?','가람은 네모인가요?','가람은 조류인가요?'])
def test_class_words_are_not_misread_as_native_counts(q):
    assert quantified_nominal_spec(q) is None and classification_terms(q)

@pytest.mark.parametrize('stem',['무너졌','생겼','돌아왔','추웠','하셨','끝났','설립됐','발표했','쓰였'])
def test_contracted_past_stem_is_preserved(stem):
    q=f'가람은 그때 {stem}나요?'
    assert past_polar_proposition(q)==f'가람은 그때 {stem}습니다'

@pytest.mark.parametrize('q',['가람은 어디 있나요?','가람은 거기 있나요?',
    '가람은 앞으로 성공하겠나요?','가람은 무너지지 않았나요?',
    '가람은 언제 무너졌나요?','만약 가람은 무너졌나요?',
    '가람은 안 무너졌나요?','가람은 무너졌나요 그리고 복구됐나요?'])
def test_present_modal_negative_or_compound_does_not_gain_past_normalization(q):
    assert past_polar_proposition(q) is None

@pytest.mark.parametrize('id',['N001','N002'])
@pytest.mark.parametrize('label',['supported','neutral','refuted'])
def test_saved_failure_reaches_predictor_but_never_overrides_predicted_relation(id,label):
    path=Path(__file__).resolve().parents[2]/f'test-results/v81-new-two-20261109/{id}.json'
    raw=path.read_bytes();saved=json.loads(raw);r=saved['result'];calls=[]
    def predictor(p,h):calls.append((p,h));return {'label':label,'confidence':.99}
    a,_=audit_polarity(saved['question'],r['answer'],r['verdicts'],predictor,proposed_answer='yes',
        requirements=r['answer_coverage']['question_plan']['intents'])
    assert calls and a['proposition']
    assert all(p==r['verdicts'][0]['evidence']['text'] for p,h in calls)
    assert a['requires_review']==(label!='supported')
    assert a['comparisons'][0]['raw_prediction']['label']==label and path.read_bytes()==raw
