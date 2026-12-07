import pytest

from app.graph import VerificationGraph
from app.services.polarity_audit import audit_polarity, original_proposition
from app.services.verification_followthrough import progress_audit


def source(text,id_='a'):
    return {'id':id_,'text':text,'source':'test','source_url':f'https://example.go.kr/{id_}',
            'source_type':'government','score':.95}


Q='경복궁은 1867년에 처음 창건되었다.'
ACTUAL='경복궁은 1395년에 창건한 조선 왕조 제일의 법궁(法宮, 임금이 사는 궁궐)이다.'
CLAIM='경복궁은 1395년에 창건되었다.'


def score(label):
    return {'label':label,'confidence':.99}


@pytest.mark.parametrize(('proposal','expected'), [('yes','draft_disagreement'),('no','confirmed_relation')])
def test_same_event_differing_year_reaches_nli_and_not_source_conflict(proposal,expected):
    calls=[]
    audit,_=audit_polarity(Q,CLAIM,[],lambda a,b:calls.append((a,b)) or score('refuted'),
                           proposed_answer=proposal,evidence_candidates=[source(ACTUAL)])
    assert calls==[(ACTUAL,original_proposition(Q)[0])]
    assert audit['status']==expected
    assert audit['evidence_supported_direct_answer']=='no'
    assert audit['verified_direct_answer']==('unconfirmed' if proposal=='yes' else 'no')


@pytest.mark.parametrize('other',['경복궁은 1867년에 중건되었다.','창덕궁은 1395년에 창건되었다.',
    '경복궁은 약 1395년에 창건되었다.'])
def test_unmatched_year_text_is_never_licensed_as_a_direct_rebuttal(other):
    audit,_=audit_polarity(Q,CLAIM,[],lambda *_:score('supported'),
                           proposed_answer='no',evidence_candidates=[source(other)])
    assert not any(r.get('event_year_scope') for r in audit['comparisons'])
    assert audit['status']!='confirmed_relation'


def test_body_policy_hold_not_counted_as_nli_neutral():
    audit=progress_audit({'question_evidence':[source(ACTUAL)]},{},
        [{'label':'neutral','verification_method':'insufficient_evidence',
          'relation_checks':[{'held':True,'raw_prediction':{'input_limit_exceeded':True}}]}],{},'human_review')
    assert audit['body_claims']['neutral']==0
    assert audit['body_claims']['scope_or_input_hold']==1
    assert audit['bottleneck']=='scope_or_input_hold'


def test_draft_disagreement_uses_refinement_without_new_search(monkeypatch):
    from dataclasses import replace
    import app.graph as module
    monkeypatch.setattr(module,'settings',replace(module.settings,max_iterations=2,web_validation_enabled=False))
    passage=source(ACTUAL)
    polarity,_=audit_polarity(Q,CLAIM,[],lambda *_:score('refuted'),proposed_answer='yes',
                             evidence_candidates=[passage])
    graph=object.__new__(VerificationGraph)
    state={'question':Q,'answer':CLAIM,'question_evidence':[passage],'verdicts':[{'claim':CLAIM,'label':'supported'}],
           'answer_coverage':{'polarity_audit':polarity}}
    assert graph._route_after_verification(state)=='refine'
    assert graph._route_after_verification({**state,'iteration':2})=='human_review'
