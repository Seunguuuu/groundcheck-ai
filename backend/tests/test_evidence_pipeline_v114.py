import pytest

from app.services.evidence_pipeline import attach_evidence_pipeline, evidence_pipeline, cohort_stage_metrics
from app.services.evidence_trace import text_hash
from app.services.verdict_provenance import apply_human_decisions


ORIGINAL={'id':'src','text':'Verified fixture body with a usable passage.', 'source_url':'https://www.nist.gov/fixture',
          'source_type':'government','source':'fixture','score':.8}


def fixture(label='supported', method='nli'):
    claim='확인된 주장입니다.'
    verdict={'id':'target','claim':claim,'label':label,'confidence':.9,'explanation':'fixture',
             'verification_method':method,'probabilities':{label:.9},'evidence':ORIGINAL}
    return {'status':'needs_review','answer':claim,'verdicts':[verdict],'question_evidence':[ORIGINAL],
            'answer_coverage':{'retrieval':[{'status':'ready','availability':{'body_passages':3},'selected':1,
                'search_diagnostics':{'providers':{'tavily':{'search_candidates':5}}}}]}}


@pytest.mark.parametrize('scope',['date','quantity','classification','general'])
def test_common_text_counts_do_not_depend_on_question_category(scope):
    state=fixture()
    state['answer_coverage']['question_routing']={'category':scope}
    audit=evidence_pipeline(state)
    assert audit['attempts'][0]['tavily_candidate_urls']==5
    assert audit['attempts'][0]['body_windows']==3
    assert audit['admission']['retained_windows']==1    # Same evidence attached in two places.
    assert audit['delivery']['answer_has_attached_source'] and audit['verification']['nli_claims']==1
    assert not audit['verification']['automatic_completion']


def test_catalog_and_equations_are_not_nli_and_hash_must_match():
    state=fixture('neutral','insufficient_evidence')
    state['answer_coverage'].update(structured_original_adoption={'adopted':True,'used_for_nli':False,
         'source_url':ORIGINAL['source_url'],'source_sha256':text_hash(ORIGINAL['text'])},
         retrieval=[{'official_catalog_lookup':{'status':'adopted','table_count':1},'selected':1}])
    audit=evidence_pipeline(state)
    assert audit['verification']=={'nli_claims':0,'structured_only':True,'automatic_completion':False}
    assert audit['attempts'][0]['catalog_tables']==1 and audit['attempts'][0]['tavily_candidate_urls'] is None
    state['answer_coverage']['structured_original_adoption']['source_sha256']='bad'
    assert not evidence_pipeline(state)['verification']['structured_only']


def test_agreement_uses_original_nli_not_overwritten_compatibility_label():
    state=fixture()
    state['verdicts']=apply_human_decisions(state,[{'claim_id':'target','label':'refuted','comment':''}])
    audit=evidence_pipeline(state)
    assert audit['human_nli_agreement']=={'matched':0,'comparable':1,'rate':0.}
    state=fixture('neutral','insufficient_evidence')
    state['verdicts']=apply_human_decisions(state,[{'claim_id':'target','label':'neutral','comment':''}])
    assert evidence_pipeline(state)['human_nli_agreement']['rate'] is None


def test_historical_unknown_body_not_scored_as_no_and_no_backfill():
    state={'status':'no_claims','answer':'','answer_coverage':{'retrieval':[{'status':'insufficient'}]}}
    assert attach_evidence_pipeline(state,require_record=True) is state
    aggregate=cohort_stage_metrics([evidence_pipeline(state),evidence_pipeline(fixture())])
    assert aggregate['original_body_recovery']=={'yes':1,'measured':1,'rate':1.}
    assert aggregate['source_linked_answer']=={'yes':1,'measured':2,'rate':.5}


@pytest.mark.parametrize('body,status,expected',[(9,'body_recovered','primary_body_without_direct_passage'),
    (0,'no_body','primary_body_missing'),(0,'search_error','primary_search_error')])
def test_bottleneck_does_not_equate_source_policy_or_guard_with_nli_neutral(body,status,expected):
    state=fixture('neutral')
    state['verdicts'][0]['evidence']={**ORIGINAL,'source_type':'web','source_url':'https://example.com/fixture'}
    state['question_evidence']=[]
    state['answer_coverage'].update(web_corroboration={'requires_human_review':True},polarity_audit={'requires_review':True})
    state['answer_coverage']['retrieval'][0]['official_primary_recall']={
        'method':'official-primary-recall-v115','status':status,'tavily':{'body_passages':body}}
    state['verdicts'][0]['relation_checks']=[{'raw_prediction':{'label':'supported'}},
        {'raw_prediction':{'label':'neutral','input_limit_exceeded':True}}]
    gap=evidence_pipeline(state)['bottlenecks']
    assert gap['official_original']==expected
    assert gap['nli_labels']=={'supported':0,'refuted':0,'neutral':1}
    assert gap['raw_neutral_pairs']==0 and gap['raw_pairs']==1
    assert gap['source_policy_hold'] and gap['question_polarity_hold']


def test_single_search_probe_uses_raw_body_and_never_extracts(monkeypatch):
    from scripts.probe_unit_search_once import probe, tavily
    url='https://www.nist.gov/fixture'
    test_body='| Common Units of Volume | |\n| --- | --- |\n| 1000 L | = 1 m^{3} |'
    calls=[]
    monkeypatch.setattr(tavily,'public_host',lambda _:True)
    def post(endpoint,payload):
        calls.append(endpoint)
        assert payload['include_raw_content']=='markdown' and payload['include_answer'] is False
        return {'results':[{'url':url,'title':'SI Units - Volume','content':'cubic metre litre',
                            'score':.9,'raw_content':test_body}],
                'usage':{'credits':1}}
    result=probe('1세제곱미터는 100리터이다.',post)
    assert calls==['search'] and result['evidence_adopted']
    assert result['pipeline']['verification']['structured_only']
