from app.services.answer_presentation import answer_presentation
from app.services.evidence_pipeline import cohort_stage_metrics, evidence_pipeline
from app.services.evidence_trace import input_snapshot
from app.services.outcome_indicators import outcome_indicators


URL = 'https://www.example.gov/report'
QUOTE = 'The official report gives the agreed requirement as seven units.'
CLAIM = '해당 요건은 7단위입니다.'
SRC = {'id':'src', 'source':'official fixture', 'source_url':URL, 'text':QUOTE,
       'source_type':'government','score':.9}


def test_missing_answer_and_missing_direct_source_are_separate_from_search_errors():
    state = {'status':'no_claims','answer':'확인하지 못했습니다.','verdicts':[],
             'answer_coverage':{'retrieval':[{'official_primary_recall':{
                 'status':'body_recovered','clause_scope':{'matched_windows':0}}}]}}
    audit = evidence_pipeline(state)
    assert audit['outcomes']['answer_missing'] is True
    assert audit['outcomes']['direct_evidence_missing'] is True
    assert audit['outcomes']['review_answer_with_source'] is False
    state['answer_coverage']['retrieval'][0]['official_primary_recall']['status']='search_error'
    errored = evidence_pipeline(state)
    assert errored['outcomes']['direct_evidence_missing'] is None
    assert cohort_stage_metrics([audit,errored])['direct_evidence_missing']=={'yes':1,'measured':1,'rate':1.}


def test_exact_issuer_original_with_review_answer_is_not_an_automatic_verdict():
    state={'status':'needs_review','answer':CLAIM,'verdicts':[{
        'claim':CLAIM,'label':'neutral','verification_method':'insufficient_evidence'}],
        'question_evidence':[SRC],'answer_coverage':{'retrieval':[{'foreign_official_candidates':[
            {'url':URL,'text':QUOTE,'verified_publisher_clause':True}]}]}}
    audit=evidence_pipeline(state)
    assert audit['outcomes']['answer_missing'] is False
    assert audit['outcomes']['direct_evidence_missing'] is False
    assert audit['outcomes']['direct_evidence_state']=='issuer_original_review'
    assert audit['outcomes']['review_answer_with_source'] is True
    assert not audit['verification']['automatic_completion'] and audit['bottlenecks']['raw_pairs']==0
    state['question_evidence']=[{**SRC,'text':QUOTE+' Altered.'}]
    assert outcome_indicators(state)['review_answer_with_source'] is False
    assert outcome_indicators(state)['direct_evidence_missing'] is None


def test_linked_direct_support_can_appear_independently_of_another_claims_hold():
    row = {'evidence_id':'src','evidence_role':'direct_support','usable_support':True,
           'held':False,'input_snapshot':input_snapshot(QUOTE,CLAIM),
           'raw_prediction':{'label':'supported','confidence':.92}}
    held={'label':'neutral','claim':CLAIM,'verification_method':'insufficient_evidence',
          'comparison_items':[{'evidence':SRC}],'relation_checks':[row]}
    conflict={'label':'neutral','claim':'다른 주장입니다.','verification_method':'conflicting_evidence'}
    answer=CLAIM+' '+conflict['claim']
    view=answer_presentation(answer,[held,conflict],{})
    assert view['review_direct_support']==[{'claim':CLAIM,'source_url':URL,'quote':QUOTE}]
    assert view['conflict_review'] and not view['supported'] and view['question_conclusion'] is None
    state={'status':'needs_review','answer':answer,'verdicts':[held,conflict],
           'answer_coverage':{'answer_presentation':view}}
    audit=evidence_pipeline(state)
    assert audit['outcomes']['review_answer_with_source'] is True
    assert audit['outcomes']['direct_evidence_missing'] is False
    assert not audit['verification']['automatic_completion']
    row['input_snapshot']=input_snapshot(QUOTE+' Altered.',CLAIM)
    assert 'review_direct_support' not in answer_presentation(answer,[held,conflict],{})
