from types import SimpleNamespace

import pytest

from app.graph import VerificationGraph
from app.schemas import ExternalEvidence
from app.services.evidence_trace import text_hash
from app.services.official_recall import publisher_clause_receipts
from app.services.publisher_clause_nli import admit_issuer_claims


Q='웹 접근성 지침 WCAG 2.2에서 텍스트가 일반 크기일 때, AAA 등급을 적용하면 최소 대비율은 7대 1인가요?'
CLAIM='웹 접근성 지침 WCAG 2.2의 AAA 등급에서 일반 크기 텍스트의 시각적 표현은 최소 7대 1의 대비율을 가져야 합니다.'
BODY=('#### Success Criterion 1.4.6 Contrast (Enhanced)\n'
      'Understanding Contrast (Enhanced) |\nHow to Meet Contrast (Enhanced)\n(Level AAA)\n'
      'The visual presentation of text and images of text has a contrast ratio of at least 7:1, except for the following:\n'
      'Large Text\nLarge-scale text and images of large-scale text have a contrast ratio of at least 4.5:1;\n'
      'Incidental\nText or images of text that are part of an inactive user interface component or pure decoration have no contrast requirement.\n'
      'Logotypes\nText that is part of a logo or brand name has no contrast requirement.')
TITLE='WCAG 2.2'
URL='https://www.w3.org/TR/WCAG22/'
QUERY='WCAG 2.2 contrast ratio Level AAA normal-size text'


def state_for(claim=CLAIM,body=BODY,question=Q,query=QUERY,url=URL,title=TITLE):
    source={'id':'issuer','text':body,'source':'발행기관 원문 · 사람 검수 필요: '+title,
            'source_url':url,'source_type':'web','score':.5}
    receipts=publisher_clause_receipts(question,query,[ExternalEvidence(
        url=url,title=title,text=body,source_type='web',score=.5)])
    return {'question':question,'claims':[claim],'question_evidence':[source],
        'question_retrieval':[{'query':query,'foreign_official_candidates':receipts}],
        'provisional_evidence':[source],'answer':claim}


def test_retained_original_passes_unchanged_to_body_lane_without_search(monkeypatch):
    import app.graph as module
    graph=object.__new__(VerificationGraph)
    graph.llm=SimpleNamespace()
    monkeypatch.setattr(module,'search_external_sources',lambda *_a,**_kw:pytest.fail('unexpected search'))
    state=state_for()
    selection=graph._retrieve_claim_evidence(state)
    assert selection['claim_evidence']=={CLAIM:state['question_evidence']}
    assert selection['semantic_claim_evidence']=={CLAIM:['issuer']}
    receipt=selection['publisher_nli_admissions'][CLAIM]
    assert receipt['original_sha256']==text_hash(BODY) and receipt['nli_input_is_original']
    assert receipt['scope']['levels']==['AAA'] and receipt['scope']['targets']==['normal-size text']
    assert receipt['value_concordance']=='aligned' and receipt['operative_limit']['source_raw']=='7:1'
    assert receipt['exception_count']>=1 and receipt['changes_completion_policy'] is False
    assert not selection['claim_retrieval'][0]['searched']
    assert state['provisional_evidence'][0]['source_type']=='web'


@pytest.mark.parametrize(('claim','status','concordance'),[
    (CLAIM.replace('7대 1','4.5대 1'),'admitted','different'),
    (CLAIM.replace('7대 1','14:2'),'admitted','aligned'),
    (CLAIM.replace('7대 1','7:0'),'not_admitted',None),
    (CLAIM.replace('일반 크기','큰 크기'),'not_admitted',None),
    (CLAIM.replace('AAA','AA'),'not_admitted',None),
    (CLAIM.replace('최소','최대'),'not_admitted',None),
    (CLAIM.replace('WCAG 2.2','WCAG 2.1'),'not_admitted',None),
    (CLAIM.replace('시각적 표현은','시각적 표현은 단, 모든 경우에서'),'not_admitted',None),
    (CLAIM.replace('의 대비율','의 화면 해상도'),'not_admitted',None),
    (CLAIM.replace('7대 1','7대 1 또는 10대 1'),'not_admitted',None),
    (BODY,'not_admitted',None),
])
def test_same_scope_wrong_value_is_compared_but_unbound_claims_are_not(claim,status,concordance):
    admissions,audits,_=admit_issuer_claims(state_for(claim))
    assert audits[claim]['status']==status and audits[claim].get('value_concordance')==concordance
    assert (claim in admissions)==(status=='admitted')


def test_source_identity_and_competing_evidence_preserve_old_policy():
    state=state_for()
    state['question_evidence']=[{**state['question_evidence'][0],'text':BODY.replace('7:1','4:1')}]
    assert admit_issuer_claims(state) is None
    state=state_for()
    state['correction_evidence']=[{'source_url':'https://other.example/source','text':'Competing material.'}]
    assert admit_issuer_claims(state) is None
    state=state_for()
    state['question_retrieval'][0]['status']='conflict'
    assert admit_issuer_claims(state) is None


def test_unmodeled_question_scope_is_not_admitted_even_with_same_threshold():
    for question in (Q.replace('최소','최대'),Q.replace('AAA 등급','장식에도 AAA 등급')):
        admissions,audits,_=admit_issuer_claims(state_for(question=question))
        assert not admissions and audits[CLAIM]['status']=='not_admitted'


def test_another_registered_edition_metric_and_same_unit():
    question='RFC 9999의 실내 온도는 최대 35℃인가요?'
    claim='RFC 9999에서 실내 온도는 최대 35℃입니다.'
    query='RFC 9999 indoor temperature cap'
    body='#### Section 2.3 Indoor Temperature\nIndoor temperature shall be at most 35 °C. This limit applies to the measurement chamber.'
    state=state_for(claim,body,question,query,'https://www.rfc-editor.org/rfc/rfc9999.html','RFC 9999')
    admissions,_,_=admit_issuer_claims(state)
    receipt=admissions[claim]
    assert receipt['scope']['metric']=='temperature' and receipt['scope']['unit']=='°c'
    assert receipt['scope']['operator']=='maximum' and receipt['value_concordance']=='aligned'
