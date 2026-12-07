import pytest

from app.services.causal_scope import (causal_contrast_query, causal_evidence_role,
    foreign_causal_faq_windows, foreign_causal_review, proposed_cause)
from app.services.polarity_audit import audit_polarity


MOON='달의 위상 변화는 지구의 그림자가 달을 가리기 때문에 발생한다.'
LIGHT='조명 깜빡임은 센서 오염 때문에 발생한다.'
POWER='조명 깜빡임은 전원 손실이 동작을 방해하기 때문에 발생한다.'
ENGLISH='Are Moon phases caused by shadows from Earth?\nNo. Earth’s shadow affects the apparent shape of the Moon during a lunar eclipse.'


def _source(text,**kw):
    return {'id':'fixture','url':'https://example.go.kr/original','title':'Test source','text':text,
            'source_type':'government','content_kind':'body',**kw}


@pytest.mark.parametrize(('question','required','forbidden'),[
    (MOON,'"달의 위상 변화" 지구의 그림자 차이','그림자가 달을'),
    (POWER,'"조명 깜빡임" 전원 손실 동작 차이','전원 손실이 동작을'),
    (LIGHT,'"조명 깜빡임" 센서 오염 차이','센서 오염이'),
])
def test_search_query_uses_copied_nominal_anchors(question,required,forbidden):
    query=causal_contrast_query(proposed_cause(question))
    assert required in query and forbidden not in query


def test_generic_korean_modifier_remains_in_actual_nli_premise():
    text='일반적인 달의 위상 변화는 지구의 그림자가 달을 가리기 때문에 발생하는 것이 아닙니다.'
    assert causal_evidence_role(proposed_cause(MOON),text)=='direct_refutation'
    calls=[]
    def predictor(premise,hypothesis):
        calls.append((premise,hypothesis))
        return {'label':'refuted','confidence':.97}
    item=_source(text)
    item['source_url']=item['url']
    result,_=audit_polarity(MOON,'',[],predictor,proposed_answer='unconfirmed',evidence_candidates=[item])
    assert calls and calls[0][0]==text
    assert result['verified_direct_answer']=='no'


@pytest.mark.parametrize('text',[
    '일부 조명 깜빡임은 센서 오염 때문이 아닙니다.',
    '조명 깜빡임은 센서 오염 때문이라는 추정이 있습니다.',
    '통상적인 조명 깜빡임은 센서 오염 때문에 발생합니다. 그러나 이 설명은 사실이 아닙니다.',
    '조명 깜빡임은 센서 오염 때문이 아닐 수도 있습니다.',
])
def test_qualifiers_that_change_scope_or_uncertainty_are_not_stripped(text):
    assert causal_evidence_role(proposed_cause(LIGHT),text) is None


@pytest.mark.parametrize(('question','text','signal'),[
    (MOON,ENGLISH,'explicit_refutation'),
    (MOON,'Moon phases are not caused by shadows from Earth.','explicit_refutation'),
    (MOON,'Moon phases are not caused by shadows from Earth but by changing illumination.','explicit_refutation'),
    (LIGHT,'Lighting flicker is caused by sensor contamination.','explicit_support'),
    (LIGHT,'Does sensor contamination cause lighting flicker?\nYes. The contamination changes how the sensor registers the incoming light.','explicit_support'),
])
def test_bound_foreign_original_stays_review_only(question,text,signal):
    item=_source(text)
    row=foreign_causal_review(question,item)
    assert row and row['used_for_nli'] is False and row['status']=='needs_language_review'
    assert row['text']==text and row['causal_scope']['candidate_statement']==signal
    assert causal_evidence_role(proposed_cause(question),text) is None


@pytest.mark.parametrize('text',[
    'Earth’s shadow affects the apparent shape of the Moon during a lunar eclipse.',
    'Are Moon phases caused by shadows from Earth?\nNo.',
    'Are Moon phases caused by shadows from Earth or clouds?\nNo. More than one phenomenon changes the apparent brightness.',
    'Moon phases may be caused by shadows from Earth.',
    'Moon phases are caused by shadows from Earth. Moon phases are not caused by shadows from Earth.',
    'Moon phases are caused by variations in solar illumination.',
    'Moon phases are not caused by reflected illumination but by shadows from Earth.',
])
def test_foreign_candidates_require_matching_direct_relationship(text):
    assert foreign_causal_review(MOON,_source(text)) is None


def test_foreign_headline_snippet_or_non_institution_is_not_admitted():
    assert foreign_causal_review(MOON,_source(ENGLISH,content_kind='snippet')) is None
    assert foreign_causal_review(MOON,_source(ENGLISH,source_type='web',url='https://example.org/unreviewed')) is None


def test_raw_faq_keeps_contiguous_heading_body_and_publisher_paragraph_breaks():
    exact=('### [Are Moon phases caused by shadows from Earth?](#faq)\n\n'
           'No.\n\nEarth’s shadow affects the apparent shape of the Moon during a lunar eclipse.')
    raw='# Home\n\nAn unrelated introduction.\n\n'+exact+'\n\n### Related reading\n\nNavigation link.'
    assert foreign_causal_faq_windows(raw)==[exact]
    assert foreign_causal_review(MOON,_source(exact))['text']==exact


@pytest.mark.parametrize('body',[
    'No.',
    'Possibly, and the original article is not clear.',
    'No.\n\n### Different topic\n\nA related-looking but separate explanation follows.',
    'No. An abruptly clipped explanation without terminal punctuation',
    'No. The sampled data may have been inconclusive in the only relevant study.',
])
def test_raw_faq_never_crosses_a_new_heading_or_keeps_an_incomplete_body(body):
    text='### Are Moon phases caused by shadows from Earth?\n\n'+body
    assert foreign_causal_faq_windows(text)==[]
