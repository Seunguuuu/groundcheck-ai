import pytest

from app.graph import VerificationGraph
from app.services.nli import NLIService, input_limit_result, safe_prediction
from app.services.verification_followthrough import body_prediction, progress_audit


def prediction(label='supported'):
    return dict(label=label,confidence=.94,
                probabilities={name:.94 if name==label else .03 for name in ('supported','neutral','refuted')})


def offline_error(*args):
    raise RuntimeError('sensitive input that must never be serialized')


@pytest.mark.parametrize('predictor',[offline_error, lambda *_: prediction() | {'confidence': float('nan')},
    lambda *_: {'label':'supported','confidence':.99,'probabilities':{'supported':.99}}])
def test_bad_model_results_are_error_receipts_not_verdicts(predictor):
    failed=safe_prediction(predictor,'source','claim')
    assert failed['processing_failed'] and failed['requires_review'] and failed['confidence']==0
    assert 'sensitive' not in repr(failed)


def test_transient_failure_is_not_cached_and_genuine_neutral_is_cached():
    cache={}
    failed,reused=body_prediction(cache,'source','claim',offline_error)
    assert not reused and failed['processing_failed'] and not cache
    neutral=prediction('neutral')
    assert body_prediction(cache,'source','claim',lambda *_: neutral)==(neutral,False)
    assert body_prediction(cache,'source','claim',offline_error)==(neutral,True)


def test_single_failed_direction_keeps_raw_success_but_cannot_prove_conflict(monkeypatch):
    nli=NLIService()
    def predict(left,right):
        if left=='b':
            return offline_error()
        return prediction('refuted')
    monkeypatch.setattr(nli,'predict',predict)
    result=nli.compare_sources('a','b')
    assert result['forward']==prediction('refuted')
    assert result['reverse']['processing_failed'] and result['processing_failed']
    assert result['directional_disagreement'] and result['incomplete_comparison'] and not result['conflict']


def test_failed_body_prediction_stops_additional_research_and_is_not_counted_as_neutral():
    failed=safe_prediction(offline_error,'source','claim')
    verdict=dict(label='neutral',verification_method='insufficient_evidence',
                 relation_checks=[{'raw_prediction':failed}])
    state={'verdicts':[verdict],'question_evidence':[{'id':'original'}]}
    graph=object.__new__(VerificationGraph)
    assert graph._route_after_verification(state)=='human_review'
    audit=progress_audit(state,{},state['verdicts'],{},'human_review')
    assert audit['bottleneck']=='nli_processing_error' and audit['body_claims']['neutral']==0
    assert audit['adopted_question_passages']==1


def test_transient_error_retries_exact_pair_and_keeps_recovery_receipt():
    calls=[];cache={}
    def predict(premise,claim):
        calls.append((premise,claim))
        if len(calls)==1:
            raise TimeoutError('not for the user')
        return prediction('refuted')
    result,reused=body_prediction(cache,'원래 그대로','같은 주장',predict)
    assert not reused and calls==[('원래 그대로','같은 주장')]*2
    assert result['label']=='refuted' and result['retry']=={
        'attempts':2,'first_error_type':'TimeoutError','recovered':True}
    assert body_prediction(cache,'원래 그대로','같은 주장',offline_error)==(result,True)


def test_second_transient_error_stops_without_caching_failure():
    calls=[];cache={}
    def predict(*args):
        calls.append(args)
        raise BlockingIOError('not for the user')
    result,_=body_prediction(cache,'source','claim',predict)
    assert calls==[('source','claim')]*2 and not cache
    assert result['processing_failed'] and result['retry']['recovered'] is False


@pytest.mark.parametrize('outcome',[prediction('neutral'),input_limit_result(513),{},RuntimeError('deterministic')])
def test_no_retry_for_normal_holds_or_non_transient_failures(outcome):
    calls=[]
    def predict(*args):
        calls.append(args)
        if isinstance(outcome,Exception):raise outcome
        return outcome
    assert 'retry' not in safe_prediction(predict,'source','claim')
    assert len(calls)==1


def test_retry_does_not_overrun_callers_model_budget():
    calls=[]
    def predict(*args):
        calls.append(args)
        raise TimeoutError()
    result=safe_prediction(predict,'source','claim',allow_retry=False)
    assert result['processing_failed'] and 'retry' not in result and len(calls)==1
