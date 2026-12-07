from contextlib import nullcontext
from copy import deepcopy
from io import BytesIO
from types import SimpleNamespace

import pytest

from app.services.evidence_trace import input_snapshot
from app.services.structured_answer import build_structure
from scripts import replay_issuer_scope_v149 as runner


def archived_fixture():
    question = '어떤 표준의 일반 크기 텍스트는 최소 대비율이 얼마인가요?'
    draft = 'AAA 등급의 텍스트 및 텍스트 이미지의 대비율은 최소 7대 1입니다.'
    answer, structure = build_structure(question, {'facts':[draft],'limitations':[]})
    evidence = {'id':'exact-1','text':'A synthetic body; not a real issuer archive.'}
    return {'status':'succeeded','pipeline_version':runner.BEFORE_VERSION,'result':{
        'status':'needs_review','persisted':True,'question':question,'answer':answer,'initial_answer':answer,
        'verdicts':[{'claim':draft}], 'question_evidence':[evidence],
        'answer_coverage':{'structured_answer':structure,'retrieval':[{'status':'ready'}],
            'web_corroboration':{'requires_human_review':True,'evidence_ids':['exact-1']},
            'claim_retrieval':[{'issuer_clause_nli':{'reason':'edition_grade_or_target_unresolved'}}],
            'evidence_pipeline':{'bottlenecks':{'raw_pairs':0}}}}}


def test_archived_omission_does_not_accept_draft_mutation_or_nli_comparison():
    fixture = archived_fixture()
    assert runner._checked_original(fixture)[2]['facts']==[fixture['result']['answer']]
    mutated = deepcopy(fixture)
    mutated['result']['initial_answer'] += ' unrelated'
    with pytest.raises(ValueError,match='not the archived'):
        runner._checked_original(mutated)
    mutated = deepcopy(fixture)
    mutated['result']['answer_coverage']['evidence_pipeline']['bottlenecks']['raw_pairs']=1
    with pytest.raises(ValueError,match='not the archived'):
        runner._checked_original(mutated)


def test_archived_job_lookup_cannot_be_redirected_or_use_environment_proxy(monkeypatch):
    seen=[]
    def fake_open(url,timeout):
        seen.append((url,timeout))
        return nullcontext(BytesIO(b'{"status":"succeeded"}'))
    def fake_opener(proxy, redirect):
        assert proxy.proxies=={}
        assert redirect.redirect_request(None,None,None,None,None,None) is None
        return SimpleNamespace(open=fake_open)
    monkeypatch.setattr(runner,'build_opener',fake_opener)
    with pytest.raises(ValueError):
        runner.read_local_job('https://example.invalid')
    assert not seen
    assert runner.read_local_job(runner.DEFAULT_JOB)=={'status':'succeeded'}
    assert seen==[('http://127.0.0.1:8000/verification-jobs/'+runner.DEFAULT_JOB,10)]


def test_recording_issuer_nli_requires_full_original_and_actual_model_call():
    evidence={'text':'Complete clause with exception.','source_url':'https://example.invalid'}
    row={'source_url':evidence['source_url'],'input_snapshot':input_snapshot(evidence['text'],'claim'),
         'issuer_clause_nli':{'status':'admitted'},'raw_prediction':{'label':'neutral','confidence':0.6}}
    state={'claims':['claim'],'verdicts':[{'relation_checks':[row]}]}
    with pytest.raises(AssertionError,match='outnumber'):
        runner._collect_actual_result(state,evidence,[])
    calls=[(evidence['text'],'claim')]
    assert runner._collect_actual_result(state,evidence,calls)[0]['label']=='neutral'
    with pytest.raises(AssertionError,match='did not match'):
        runner._collect_actual_result(state,evidence,[('not the same', 'claim')])
    row['raw_prediction']['processing_failed']=True
    assert runner._collect_actual_result(state,evidence,calls)[0]['label'] is None
    row['input_snapshot']=input_snapshot('Clause only.','claim')
    with pytest.raises(AssertionError,match='provenance'):
        runner._collect_actual_result(state,evidence,calls)


def test_contrast_controls_are_labeled_separately_from_saved_case():
    cases=runner._fixtures(archived_fixture()['result']['answer'])
    assert len(cases)==6 and [i for i,_,repairs,_ in cases if repairs]==['observed_scope_omission']
    assert len([1 for _,_,_,compares in cases if compares])==2
