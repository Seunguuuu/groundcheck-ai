import pytest

from app.graph import VerificationGraph
from app.services.conditional_proposition import compound_passage, conditioned_question
from app.services.evidence_trace import input_snapshot
from app.services.polarity_audit import audit_polarity, original_proposition
from app.services.verification_followthrough import body_prediction, followthrough_audit, polarity_anchors, progress_audit, revision_identity


QUESTION = '압력이 2 bar 이상일 때, 전원이 켜져 있으면 밸브가 열리나요?'
PASSAGE = '압력이 2 bar 이상일 때, 전원이 켜져 있으면 밸브가 열린다.'


def source(text=PASSAGE,id='guide'):
    return {'id':id,'text':text,'source':'기관 기술 문서','source_type':'government',
            'source_url':'https://example.go.kr/guide','score':.9}


@pytest.mark.parametrize('bad',[
    PASSAGE.replace('이상','초과'), PASSAGE.replace('2 bar','3 bar'),
    PASSAGE.replace('전원이','경고등이'), PASSAGE.replace('켜져','꺼져'),
    PASSAGE.replace('때,','때 밸브를 점검한다.'),
    PASSAGE+' 다만 검사 모드에서는 이 규칙을 적용하지 않는다.',
    PASSAGE.replace('때,','때, 그리고 보조 스위치가 꺼져 있으면,'),
    PASSAGE.replace('때,','때 또는'),
])
def test_compound_requires_all_conditions_on_one_unambiguous_passage(bad):
    scope=conditioned_question(QUESTION)
    assert len(scope['parts'])==2
    assert compound_passage(scope,PASSAGE)==PASSAGE
    assert compound_passage(scope,bad) is None


def test_edition_and_effective_date_are_not_interchangeable():
    scope=conditioned_question('2025년판 개정 후 시험기 압력이 2 bar일 때 밸브가 열리나요?')
    from app.services.conditional_proposition import condition_matches
    assert condition_matches(scope,'2025년판 개정 후 시험기 압력이 2 bar일 때 밸브가 열린다.')
    assert not condition_matches(scope,'2025년판 개정 전 시험기 압력이 2 bar일 때 밸브가 열린다.')
    assert not condition_matches(scope,'2024년판 개정 후 시험기 압력이 2 bar일 때 밸브가 열린다.')


def test_compound_polarity_passes_only_verbatim_matching_sentence_to_nli():
    seen=[]
    def predict(p,h):
        seen.append(p);return {'label':'supported','confidence':.97}
    outcome,_=audit_polarity(QUESTION,'',[],predict,proposed_answer='unconfirmed',evidence_candidates=[
        source(PASSAGE.replace('이상','초과'),'different'),source('설치 전에 매뉴얼을 확인한다. '+PASSAGE)])
    assert seen==[PASSAGE]
    assert outcome['verified_direct_answer']=='yes'
    assert outcome['condition_scope']['unmatched_candidate_count']==1


def polarity():
    hypothesis=original_proposition(QUESTION)[0]
    return {'status':'confirmed_relation','requires_review':False,'verified_direct_answer':'yes','proposition':hypothesis,
            'comparisons':[{'source_id':'guide','source_url':source()['source_url'],
            'raw_prediction':{'label':'supported','confidence':.97},'input_snapshot':input_snapshot(PASSAGE,hypothesis),
            'explicit_rebuttal_condition':True,'explicit_predicate_polarity_consistent':True}]}


def test_reuse_preserves_provenance_and_passes_no_verdict_to_body():
    p=polarity();orig=source('설치 전에 매뉴얼을 확인한다. '+PASSAGE)
    anchor=polarity_anchors(p,[orig])[0]
    assert anchor['text']==PASSAGE and anchor['parent_evidence_id']=='guide'
    assert not polarity_anchors(p,[{**orig,'id':'not-the-same'}])
    assert not polarity_anchors({**p,'requires_review':True},[orig])
    claim={'claim':PASSAGE,'label':'neutral','confidence':.95,'verification_method':'nli','evidence':anchor}
    support=lambda v:v['label']=='supported'
    assert not followthrough_audit([anchor],[claim],support,allow_preview=True,answer=PASSAGE)['anchor_used_body']
    assert followthrough_audit([anchor],[{**claim,'label':'supported'}],support,allow_preview=True,answer=PASSAGE)['anchor_used_body']


def test_refine_gets_anchor_first_and_keeps_existing_competing_evidence():
    graph=VerificationGraph.__new__(VerificationGraph)
    class LLM:
        def refine(self,question,answer,verdicts,evidence):
            assert [e.text for e in evidence]==[PASSAGE,'점검 절차 후 작동 상태를 기록한다.','별도 시험 절차는 기관 표준에 따른다. '+PASSAGE]
            assert verdicts[-1]['verification_method']=='source_priority_not_nli'
            return answer
    graph.llm=LLM()
    graph._refine({'question':QUESTION,'answer':PASSAGE,'verdicts':[],
        'question_evidence':[source('점검 절차 후 작동 상태를 기록한다.','other'),source('별도 시험 절차는 기관 표준에 따른다. '+PASSAGE)],
        'answer_coverage':{'status':'answered','polarity_audit':polarity()}})


def test_repeat_is_not_a_correction_and_new_source_permits_recheck():
    initial=revision_identity('답변 문장.',[source()],[])
    history=[{'answer_coverage':{'verification_progress':{'revision':initial}}}]
    repeated=revision_identity(' 답변\n문장. ',[source(id='different-id')],history)
    assert repeated['answer_changed'] is False and repeated['same_answer_and_evidence']
    novel=revision_identity('답변 문장.',[source(),source('다른 근거를 확보했다.')],history)
    assert novel['answer_changed'] is False and not novel['same_answer_and_evidence']


def test_only_exact_body_nli_pairs_are_reused_and_policy_cannot_mutate_cache():
    calls=[]; cache={}
    def predict(p,c):
        calls.append((p,c));return {'label':'supported','confidence':.91}
    first,reused=body_prediction(cache,PASSAGE,'원래 주장',predict)
    assert not reused
    first['label']='neutral'
    assert body_prediction(cache,PASSAGE,'원래 주장',predict)==({'label':'supported','confidence':.91},True)
    assert not body_prediction(cache,PASSAGE,'새 주장',predict)[1]
    assert not body_prediction(cache,PASSAGE+' 새 근거','원래 주장',predict)[1]
    assert len(calls)==3


@pytest.mark.parametrize(('state','polarity_result','reason'),[
    ({}, {}, 'no_adopted_evidence'),
    ({'question_evidence':[source()]},{'requires_review':True,'condition_scope':{'unmatched_candidate_count':1}},'scope_mismatch'),
    ({'question_evidence':[source()]},{'requires_review':True,'comparisons':[{'raw_prediction':{'label':'neutral'}}]},'nli_neutral'),
    ({'question_evidence':[source()]},polarity(),'body_recheck_required'),
])
def test_stage_reasons_are_distinct(state,polarity_result,reason):
    assert progress_audit(state,{'polarity_audit':polarity_result},[],{},'human_review')['bottleneck']==reason
