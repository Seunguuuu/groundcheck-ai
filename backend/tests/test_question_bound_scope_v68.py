"""No whole-paragraph history conflict or unrelated count hedge laundering."""
from copy import deepcopy
from pathlib import Path
import json
import pytest
from app.services.source_comparison_scope import compare_scoped_sources,source_comparison_plan
from app.services.count_qualification_scope import count_qualification_scope
from app.services.epistemic_scope import wording_audit
from app.services.classification_relations import relation_candidates
from app.services.question_conclusion import question_conclusion
from app.services.supplemental_research import plan_research
from app.services.evidence_trace import valid_input_snapshot

ROOT=Path(__file__).resolve().parents[2];Q='가람은 누리인가요?'


def archive():return json.loads((ROOT/'test-results/v67-retest-two-20261107/N002.json').read_bytes())


def test_actual_paragraph_pair_is_scope_held_without_inventing_neutral_nli_or_source_agreement():
    r=archive();comparison=r['result']['answer_coverage']['supplemental_research'][0]['comparisons'][0]
    assert comparison['conflict'] and comparison['forward']['label']=='refuted'
    before=deepcopy(comparison)
    result=compare_scoped_sources(r['question'],comparison['left_evidence'],comparison['right_evidence'],
        lambda *a:pytest.fail('Unaligned current/history paragraph pair must not run NLI'))
    assert result['scope_uncertain'] and result['conflict'] is False
    assert result['nli_evaluated'] is False and 'forward' not in result and 'label' not in result
    assert result['scope_alignment']['agreement_assessed'] is False and comparison==before


def test_explicit_current_opposition_is_still_compared_with_exact_contiguous_windows():
    left={'text':'가람은 누리입니다.'}
    right={'text':'과거에는 분류가 달랐다. 현재 가람은 누리가 아닙니다.'}
    calls=[]
    raw={'forward':{'label':'refuted','confidence':.99},'reverse':{'label':'refuted','confidence':.99},
         'conflict':True,'directional_disagreement':False}
    result=compare_scoped_sources(Q,left,right,lambda a,b:calls.append((a,b)) or deepcopy(raw))
    assert calls==[(left['text'],'현재 가람은 누리가 아닙니다.')]
    assert result['conflict'] and result['nli_evaluated'] and result['forward']==raw['forward']
    assert valid_input_snapshot(result['input_snapshot']) and valid_input_snapshot(result['parent_input_snapshot'])
    window=result['scope_alignment']['right_window']
    assert right['text'][window['start']:window['end']]==window['text']


@pytest.mark.parametrize('text',[
    '과거에는 분류가 달랐다. 만약 현재 가람은 누리입니다.',
    '과거에는 분류가 달랐다. 현재 가람은 누리입니다. 이 분류는 사실이 아니다.',
    '과거에는 분류가 달랐다. 현재 다른가람은 누리입니다.',
    '과거에는 분류가 달랐다. 현재 가람의 부품은 누리입니다.',
    '만약 이 설명이 맞는 경우를 가정한다. 과거에는 분류가 달랐다. 현재 가람은 누리입니다.',
    '과거에는 분류가 달랐다. 현재 가람은 누리입니다. 현재 가람은 누리가 아닙니다.',
    '과거에는 분류가 달랐다. 현재 가람은 누리입니다.'+' 다른 설명이다.'*12+' 현재 가람은 누리가 아닙니다.',
])
def test_current_marker_does_not_exempt_conditions_retractions_other_subjects_or_parts(text):
    p=source_comparison_plan(Q,{'text':'가람은 누리입니다.'},{'text':text})
    assert p['action']=='scope_hold'


@pytest.mark.parametrize('q,left,right',[
    (Q,'가람은 누리입니다.','가람은 누리가 아닙니다.'),
    ('가람은 언제 설립됐나요?','가람은 1900년에 설립됐다.','가람은 1901년에 설립됐다.'),
])
def test_ordinary_direct_conflicts_and_nonclassification_paths_are_not_relaxed(q,left,right):
    calls=[]
    result=compare_scoped_sources(q,{'text':left},{'text':right},
        lambda a,b:calls.append((a,b)) or {'conflict':True,'directional_disagreement':False})
    assert calls==[(left,right)] and result['conflict']


COUNT_SOURCE='가람은 간단한 구조의 마루이자 하등 바른으로서, 현재 약 15,000종 정도가 알려져 있다.'


def row(claim,source):return {'claim':claim,'label':'supported','confidence':.99,'verification_method':'nli',
    'evidence':{'text':source,'source_url':'https://www.nasa.gov/fixture','source_type':'government'}}


def test_reported_count_does_not_qualify_a_separate_classification_predicate():
    claim='가람은 마루에 속하는 바른이다.'
    binding=count_qualification_scope(claim,COUNT_SOURCE)
    assert binding['attribute']=='count' and binding['count_text']=='15,000종'
    assert binding['plain_text'][binding['count_start']:binding['count_end']]=='15,000종'
    v=row(claim,COUNT_SOURCE);before=deepcopy(v);audit=wording_audit(Q,[v])
    assert not audit['requires_revision'] and audit['scope_diagnostics'][0]['code']=='reported_count_not_classification'
    assert v==before and not binding['truth_judgment']


@pytest.mark.parametrize('claim,source',[
    ('가람은 15,000종이다.',COUNT_SOURCE),
    ('가람은 마루이다.',COUNT_SOURCE.replace('마루이자','마루라고 전해지는 대상으로서')),
    ('가람은 마루이다.',COUNT_SOURCE.replace('가람은','만약 가람은')),
    ('다른가람은 마루이다.',COUNT_SOURCE),
])
def test_count_scope_never_removes_a_relevant_claim_hedge(claim,source):
    assert count_qualification_scope(claim,source) is None
    if '다른가람' not in claim:
        assert wording_audit(Q,[row(claim,source)])['requires_revision']


def test_actual_initial_claim_recovers_its_source_hint_but_does_not_become_a_verified_no():
    r=archive();s=r['result'];h=s['revision_history'][0];before=deepcopy(h)
    c=deepcopy(h['answer_coverage']);v=h['verdicts'];source=v[0]['evidence']
    c['answer_quality']=wording_audit(r['question'],v)
    assert not c['answer_quality']['requires_revision']
    assert c['answer_quality']['scope_diagnostics'][0]['attribute_scope']['attribute']=='count'
    c['classification_relations']=relation_candidates(r['question'],[source])
    assert c['classification_relations']['frontier_terms']==['동물']
    assert not c['classification_relations']['paths']
    c['question_conclusion']=question_conclusion(r['question'],h['answer'],v,c)
    plans=plan_research(r['question'],c,set(),c['question_plan']['intents'])
    assert len(plans)==2 and not plans[0]['missing_relation_search']['answers_question']
    assert h==before and c['polarity_audit']['requires_review']


def test_actual_research_pair_no_longer_replaces_a_fact_answer_with_a_conflict_notice(monkeypatch):
    import app.graph as gm
    from app.schemas import ExternalEvidence
    from app.services.web_retrieval import WebSearchResult
    from app.services.structured_answer import AnswerText,build_structure
    r=archive();h=r['result']['revision_history'][0];c=deepcopy(h['answer_coverage'])
    comparison=r['result']['answer_coverage']['supplemental_research'][0]['comparisons'][0]
    original=deepcopy(comparison['right_evidence']);new=deepcopy(comparison['left_evidence'])
    graph=gm.VerificationGraph();req=c['question_plan']['intents'][0];generated=[]
    monkeypatch.setattr(gm,'plan_research',lambda *a,**kw:[{**req,'query':'recorded-source-replay'}])
    item=ExternalEvidence(title='recorded source',url=new['source_url'],text=new['text'],source_type='academic',score=.9)
    monkeypatch.setattr(gm,'search_external_sources',lambda *a,**kw:WebSearchResult([item]))
    monkeypatch.setattr(gm,'select_passages',lambda *a,**kw:([item],{'status':'selected','selected':1}))
    monkeypatch.setattr(graph.nli,'compare_sources',lambda *a:pytest.fail('Misaligned historical paragraphs cannot become a neural conflict'))
    def generate(q,e,feedback=None):
        generated.append(True)
        return AnswerText(*build_structure(q,{'direct_answer':'unconfirmed','facts':[h['answer']],
            'limitations':[{'question_span':'식물','reason':'not_in_evidence'}]}))
    monkeypatch.setattr(graph.llm,'generate',generate)
    try:
        result=graph._research({'question':r['question'],'answer':h['answer'],'answer_coverage':c,
            'question_intents':[req],'question_evidence':[original],'iteration':0})
        assert generated and result['answer']==h['answer'] and not result['generation_blocked']
        assert not any(row['status']=='conflict' for row in result['question_retrieval'])
        assert result['question_retrieval'][-1]['comparison_uncertain']
        pair=result['supplemental_research'][0]['comparisons'][0]
        assert pair['comparison_status']=='not_compared_scope_hold' and not pair['conflict']
        assert result['answer_structure']['limitations']  # no automatic completion claim
    finally:graph.close()
