from app.schemas import Evidence
from app.services.evidence_trace import text_hash
from app.services.issuer_relation_guard import audit_issuer_prediction, bound_issuer_pair


def test_admission_is_bound_to_original_input_not_similar_search_quote():
    source=Evidence(id='a',source='original',source_url='https://example.org/rule',text='The limit must be 7.',
                    score=.9,source_type='web')
    receipt={'method':'issuer-clause-nli-v148','status':'admitted','evidence_id':source.id,
             'source_url':source.source_url,'original_sha256':text_hash(source.text),
             'value_concordance':'aligned','nli_input_is_original':True,'changes_completion_policy':False}
    assert bound_issuer_pair(receipt,source)==receipt
    assert not bound_issuer_pair(receipt,source.model_copy(update={'text':'The limit must be 4.'}))
    assert not bound_issuer_pair(receipt,source.model_copy(update={'id':'other'}))
    assert not bound_issuer_pair({**receipt,'changes_completion_policy':True},source)
    assert not bound_issuer_pair({**receipt,'nli_input_is_original':False},source)


def test_high_raw_support_cannot_override_a_different_scoped_limit():
    raw={'label':'supported','confidence':.98}
    matching=audit_issuer_prediction(raw,{'value_concordance':'aligned'})
    different=audit_issuer_prediction(raw,{'value_concordance':'different'})
    assert matching['comparison_status']=='body_relation_supported' and not matching['held']
    assert different['comparison_status']=='operative_value_disagreement' and different['held']
    assert not matching['automatic_completion_promoted'] and not different['automatic_completion_promoted']
    assert raw=={'label':'supported','confidence':.98}
    assert audit_issuer_prediction({'processing_failed':True}, {'value_concordance':'different'})[
        'comparison_status']=='nli_processing_failed'
    assert audit_issuer_prediction({'label':'neutral','confidence':.97}, {'value_concordance':'aligned'})['held']
