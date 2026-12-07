from types import SimpleNamespace

import pytest

from app.schemas import ExternalEvidence
from app.services import official_recall
from app.services.issuer_scope_repair import repair_issuer_scope
from app.services.publisher_clause_nli import _limit, admit_issuer_claims
from app.services.verification_followthrough import progress_audit


URL = 'https://www.rfc-editor.org/rfc/rfc9999.html'
TITLE = 'RFC 9999'
QUERY = 'RFC 9999 indoor temperature cap'
QUESTION = 'RFC 9999의 실내 온도는 최대 35℃인가요?'
BODY = ('#### Section 2.3 Indoor Temperature\n'
        'Indoor temperature shall be at most 35 °C. This limit applies to the measurement chamber.')


def _report(draft):
    page=ExternalEvidence(title=TITLE,url=URL,text=BODY,score=.5,source_type='web')
    evidence={'id':'issuer-fixture','source_url':URL,'text':BODY,'source':'Synthetic publisher',
              'source_type':'web','score':.5}
    return {'question':QUESTION,'answer':draft,'claims':[draft],
            'question_evidence':[evidence],'provisional_evidence':[evidence],
            'question_retrieval':[{'status':'ready','query':QUERY,
                'foreign_official_candidates':official_recall.publisher_clause_receipts(QUESTION,QUERY,[page])}]}


@pytest.mark.parametrize('value', ['− 35℃ 이하입니다.', '-\u00a035℃ 이하입니다.',
     '－ 35℃ 이하입니다.', '± 35℃ 이하입니다.', '−\u200b 35℃ 이하입니다.',
     '약 35℃ 이하입니다.', '≈ 35℃ 이하입니다.', '35℃ 이하적입니다.'])
def test_scope_repair_never_turns_signed_or_approximate_bounds_into_positive_exact_values(value):
    draft='RFC 9999에서 온도는 '+value
    result, audit=repair_issuer_scope(_report(draft),draft)
    assert result==draft and audit['status']=='review_required'
    assert audit['reason']=='issuer_scope_or_limit_not_admitted'
    scoped='실내에 대해, '+draft
    admitted, receipts, _ = admit_issuer_claims(_report(scoped))
    assert not admitted
    assert receipts[scoped]['reason'] in {'unit_operator_or_competing_limits_unresolved',
                                         'unresolved_condition_or_exception'}


def test_exact_suffix_and_prefix_are_still_bound():
    assert _limit('온도는 35℃ 이하입니다.','temperature',False)=={
        'operator':'maximum','unit':'°c','value':'35','raw':'35℃'}
    assert _limit('간격은 3mm 이상으로 유지해야 합니다.','distance',False)['operator']=='minimum'
    assert _limit('간격은 3mm 이상적이다.','distance',False) is None
    assert _limit('온도는 최대 35℃입니다.','temperature',False)['operator']=='maximum'
    assert _limit('Indoor temperature shall be at most − 35 °C.','temperature',True) is None


@pytest.mark.parametrize('initial_status,candidates',[('insufficient',0),('clause_scope_mismatch',3)])
def test_issuer_recall_quota_failure_is_not_a_successful_empty_search(monkeypatch,initial_status,candidates):
    def quota_failure(*args,**kw):
        return SimpleNamespace(items=[],error='HTTP 429',diagnostics={'http_status':429,'circuit_open':True})
    monkeypatch.setattr(official_recall,'search_tavily',quota_failure)
    _,_,receipt=official_recall.recover_official_windows(QUESTION,QUERY,allow_publisher_direct=False)
    assert receipt['status']=='search_error' and receipt['tavily']['http_status']==429
    retrieval={'status':initial_status,'candidates':candidates,'selected':0,'official_primary_recall':receipt}
    audit=progress_audit({}, {'retrieval':[retrieval]},[],{},'human_review')
    assert audit['bottleneck']=='processing_or_provider_error'
    assert audit['search_observation']['official_recall_error'] is True


def test_issuer_recall_failure_with_retained_source_does_not_erase_partial_success():
    source={'id':'id','text':'Retained material from previous step.'}
    retrieval={'status':'insufficient','candidates':0,'official_primary_recall':{'status':'search_error'}}
    coverage={'retrieval':[retrieval]}
    for verdict in ([],[{'label':'supported','verification_method':'nli','evidence':source}]):
        audit=progress_audit({'question_evidence':[source]},coverage,verdict,{},'human_review')
        assert audit['bottleneck']=='other_review'
        assert audit['search_observation']['official_recall_error'] is True
        assert audit['adopted_question_passages']==1
    terminal=progress_audit({'question_evidence':[source]},coverage,[{'label':'supported'}],{},'complete')
    assert terminal['bottleneck']=='none'


def test_a_genuine_empty_search_is_still_no_results():
    retrieval={'status':'insufficient','candidates':0,'official_primary_recall':{
        'status':'no_body','tavily':{'http_status':200}}}
    audit=progress_audit({}, {'retrieval':[retrieval]},[],{},'human_review')
    assert audit['bottleneck']=='search_no_results' and not audit['search_observation'].get('official_recall_error')
