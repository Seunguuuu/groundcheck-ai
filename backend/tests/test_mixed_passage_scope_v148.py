from dataclasses import replace
from types import SimpleNamespace

import pytest

import app.graph as graph_module
from app.services.evidence_trace import text_hash, valid_input_snapshot
from app.services.mixed_passage_scope import scope_mixed_passage
from app.services.question_planning import validate_plan


CLAIM='가람성은 1395년에 창건되었다.'
COMPETING='가람성은 1394년에 창건되었다.'
OTHER='가람성은 1867년에 중건되었다.'
EXCEPTION='다만 이 기록은 창건 시기를 확인한 것은 아니다.'
QUESTION='가람성의 창건 연도를 알려 주세요.'


@pytest.mark.parametrize('direct', [CLAIM,COMPETING])
def test_same_scope_selection_does_not_pick_the_claims_value(direct):
    text='  '+OTHER+'\n'+direct+' '
    record=scope_mixed_passage(CLAIM,text)
    assert record['status']=='excerpt' and record['quote']==direct
    assert text[record['start']:record['end']]==direct
    assert record['parent_sha256']==text_hash(text)
    assert record['quote_sha256']==text_hash(direct)
    rejected=record['excluded_ranges'][0]
    assert text[rejected['start']:rejected['end']]==OTHER


@pytest.mark.parametrize(('claim','aux','direct'),[
    ('자료의 길이는 3m이다.','자료의 질량은 4kg이다.','자료의 길이는 4m이다.'),
    ('규칙은 2018년에 체결되었다.','규칙은 2019년에 발효되었다.','규칙은 2017년에 체결되었다.'),
    ('탐사선은 2001년에 착륙했다.','탐사선은 2000년에 발사되었다.','탐사선은 2002년에 착륙했다.'),
])
def test_independent_unit_or_event_is_generic(claim,aux,direct):
    assert scope_mixed_passage(claim,aux+' '+direct)['quote']==direct


@pytest.mark.parametrize(('body','reason'),[
    (OTHER+' '+CLAIM+' '+EXCEPTION,'retained_condition_or_negation'),
    (CLAIM+' '+OTHER+' '+EXCEPTION,'interior_scope_cannot_be_joined'),
    (OTHER+' '+CLAIM+' '+COMPETING,'multiple_material_statements'),
    (OTHER+' '+CLAIM+' 이 표현은 기록 A에서 옮긴 단락이다.','retained_context_unresolved'),
    ('가람성은 1394년에 창건되었고 1867년에 중건되었다.','competing_event_unresolved'),
    ('> 가람성은 1394년에 창건되었고 1867년에 중건되었다.','protected_source_context'),
])
def test_conditions_negations_and_contenders_are_never_omitted(body,reason):
    result=scope_mixed_passage(CLAIM,body)
    assert result['status']=='held' and result['reason']==reason
    assert body[result['start']:result['end']]==result['quote']
    if EXCEPTION in body:
        assert EXCEPTION in result['quote']
    if COMPETING in body:
        assert COMPETING in result['quote']


@pytest.fixture
def offline(monkeypatch):
    monkeypatch.setattr(graph_module,'settings',replace(graph_module.settings,web_validation_enabled=False))
    graph=object.__new__(graph_module.VerificationGraph)
    graph.llm=SimpleNamespace(select_question_sentences=lambda *_:None)
    calls=[]
    def predict(premise,hypothesis):
        calls.append((premise,hypothesis))
        label='refuted' if premise==COMPETING else 'supported'
        return {'label':label,'confidence':.98,'probabilities':{k:.98 if k==label else .01 for k in ('supported','neutral','refuted')}}
    graph.nli=SimpleNamespace(predict=predict)
    def run(*passages,semantic=False):
        sources=[{'id':str(i),'text':s,'source':f'공공기관 {i}',
            'source_url':f'https://example.go.kr/{i}','source_type':'government','score':.99}
            for i,s in enumerate(passages)]
        state={'question':QUESTION,'claims':[CLAIM],'answer':CLAIM,'question_evidence':sources,
               'question_intents':validate_plan(QUESTION,{'intents':[{'subject':'가람성','kind':'year',
                   'keywords':['창건'],'search_keywords':['창건'],'condition_keywords':[]}]}) if semantic else []}
        state.update(graph._retrieve_claim_evidence(state))
        verdict=graph._verify(state)['verdicts'][0]
        return state,verdict,calls
    return run


def test_pipeline_passes_verbatim_fragment_and_parent_audit(offline):
    body=OTHER+' '+CLAIM
    state,verdict,calls=offline(body)
    assert any(row['text']==body for row in state['claim_evidence'][CLAIM])
    assert verdict['label']=='supported' and (CLAIM,CLAIM) in calls and (body,CLAIM) not in calls
    row=next(row for row in verdict['relation_checks'] if row.get('scope_receipt'))
    assert row['scope_receipt']['parent_text']==body
    assert row['scope_receipt']['parent_evidence_id']=='0'
    assert row['scope_receipt']['source_url']==row['source_url']=='https://example.go.kr/0'
    assert row['input_snapshot']['premise']==CLAIM and valid_input_snapshot(row['input_snapshot'])


def test_competing_date_in_mixed_body_cannot_be_suppressed(offline):
    body=OTHER+' '+COMPETING
    _,verdict,calls=offline(CLAIM,body)
    assert (CLAIM,CLAIM) in calls and (COMPETING,CLAIM) in calls and (body,CLAIM) not in calls
    assert verdict['verification_method']=='conflicting_evidence' and verdict['label']=='neutral'


def test_qualified_mixed_body_blocks_other_positive_candidate_and_stays_visible(offline):
    body=OTHER+' '+CLAIM+' '+EXCEPTION
    _,verdict,calls=offline(CLAIM,body)
    assert (CLAIM,CLAIM) in calls and (body,CLAIM) not in calls
    assert verdict['label']=='neutral' and verdict['verification_method']=='insufficient_evidence'
    kept=next(row for row in verdict['relation_checks'] if row.get('evidence_role')=='scope_held')
    assert kept['nli_evaluated'] is False and 'raw_prediction' not in kept
    assert EXCEPTION in kept['scope_receipt']['quote'] and kept['evidence']['text']==body
    assert not any(row.get('usable_support') for row in verdict['relation_checks'])


def test_semantic_model_cannot_shortcut_protected_parent(monkeypatch,offline):
    body=OTHER+' '+CLAIM+' '+EXCEPTION
    def suggest(_question,_req,pool,*_args,**_options):
        return [row.model_copy(update={'text':CLAIM}) for row in pool],{'status':'selected'}
    monkeypatch.setattr(graph_module,'select_passages',suggest)
    state,verdict,calls=offline(body,semantic=True)
    assert state['question_intents'][0]['attribute']=='planned_fact'
    assert [row['text'] for row in state['claim_evidence'][CLAIM]]==[body]
    assert not calls and verdict['verification_method']=='insufficient_evidence'
    assert EXCEPTION in verdict['relation_checks'][0]['scope_receipt']['quote']
