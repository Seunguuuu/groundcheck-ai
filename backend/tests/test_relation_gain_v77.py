"""Requested-relation progress tests, not answer correctness measurements."""
from copy import deepcopy
from pathlib import Path
import json
import pytest
from app.schemas import ExternalEvidence
from app.services.context_novelty import KnownContexts
from app.services.semantic_selection import select_passages
from app.services.question_planning import validate_plan
from app.services.supplemental_research import plan_research
from app.services.conclusion_research import redirect_stagnant_relation_search,relation_search_scope

ROOT=Path(__file__).resolve().parents[2]
Q='가람은 누리류인가요?';URL='https://www.nasa.gov/fixture'
KNOWN='가람은 다온목에 속하는 마루류의 총칭이다.'
EXT='가람의 특징은 피부 색을 바꾸는 것으로, 주변 환경에 맞춰 색을 바꾼다.'


def req():return validate_plan(Q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})[0]
def item(text,url=URL):return ExternalEvidence(title='가람',url=url,text=text,score=.8,source_type='government')
def archived():return json.loads((ROOT/'test-results/v76-retest-two-20261108/N001.json').read_bytes())


def test_known_classification_with_only_physical_extension_is_not_new_relation():
    known=KnownContexts([(URL,KNOWN)]);text=KNOWN+' '+EXT
    audit=known.background_extension(Q,URL,text)
    assert audit['status']=='background_only_extension' and audit['candidate_text']==text
    assert audit['known_text']==KNOWN and not audit['truth_judgment'] and audit['known_evidence_preserved']
    assert audit['analysis_text'][audit['extension_start']:audit['extension_end']]==EXT
    # Not an exact duplicate: relation gain, display identity and truth are separate.
    assert known.match(URL,text) is None


def test_semantic_budget_cannot_retain_context_only_extension_even_if_selector_would_choose_it():
    text=KNOWN+' '+EXT
    rows,audit=select_passages(Q,req(),[item(text)],lambda *a:pytest.fail('No new relation candidate'),exclude_seen={(URL,KNOWN)})
    assert not rows and audit['status']=='no_candidates'
    assert audit['relation_novelty']['background_extension_checks']>=1
    assert audit['relation_novelty']['samples'][0]['candidate_text']==text


@pytest.mark.parametrize('extension',[
    '가람은 누리류가 아니다.',
    '가람의 색상은 누리류의 색상과 다르다.',
    '그러나 이 분류는 철회되었다.',
    '가람의 특징은 피부 색이 변하지만 이 분류는 잘못된 설명이다.',
    '가람의 특징은 피부 색이 변하지 않는다는 예외를 보여준다.',
    '가람의 특징은 피부 색을 바꾸는 것으로 추측된다.',
    '가람의 특징은 현재 피부 색을 바꾼다.',
    '가람의 특징은 만약 환경이 바뀌면 피부 색을 바꾼다.',
    '가람의 이름은 누리라고도 불린다.',
    '마루류와 누리류는 서로 겹치지 않는 분류이다.',
    '가람의 특징은 피부 색을 바꾼다. 이 설명은 거짓이다.',
    '가람의 이름은 문헌에 따라 다르다.',
])
def test_new_relation_exception_unknown_scope_or_qualification_is_not_discarded(extension):
    assert KnownContexts([(URL,KNOWN)]).background_extension(Q,URL,KNOWN+' '+extension) is None


@pytest.mark.parametrize('url',[URL+'?revision=2',URL+'/other','https://other.example.org/a'])
def test_other_page_or_revision_can_still_supply_independent_context(url):
    assert KnownContexts([(URL,KNOWN)]).background_extension(Q,url,KNOWN+' '+EXT) is None


@pytest.mark.parametrize('question',['가람은 금속인가요?','가람의 색은 무엇인가요?','가람은 누리류인가요, 마루류인가요?'])
def test_non_taxonomic_or_unknown_question_does_not_use_physical_extension_veto(question):
    assert KnownContexts([(URL,KNOWN)]).background_extension(question,URL,KNOWN+' '+EXT) is None


def test_partial_prefix_does_not_hide_new_qualification_or_match_different_known_text():
    old=KNOWN+' 다만 이 분류는 임시이다.'
    assert KnownContexts([(URL,old)]).background_extension(Q,URL,KNOWN+' '+EXT) is None


def test_actual_v76_repeated_adoption_is_identified_without_rewriting_record():
    file=ROOT/'test-results/v76-retest-two-20261108/N001.json';raw=file.read_bytes();r=json.loads(raw)
    coverage=r['result']['answer_coverage'];added={e['id'] for row in coverage['supplemental_research'] for e in row['evidence']}
    initial=[e for e in r['result']['question_evidence'] if e['id'] not in added]
    old=initial[0];candidate=coverage['supplemental_research'][1]['evidence'][0]
    audit=KnownContexts([(old['source_url'],old['text'])]).background_extension(r['question'],candidate['source_url'],candidate['text'])
    assert audit and audit['status']=='background_only_extension' and file.read_bytes()==raw


def test_empty_first_search_redirects_only_existing_second_slot_to_validated_relation_query():
    r=archived();c=r['result']['answer_coverage'];before=deepcopy(c)
    plans=plan_research(r['question'],c,set(),c['question_plan']['intents'])
    first={'query':plans[0]['query'],'status':'no_new_evidence','availability':{'blocking':False},
        'semantic_relevance':{'status':'held','selected':0},'adoption_audit':{'adopted_count':0}}
    redirected=redirect_stagnant_relation_search(r['question'],plans[1],c,[first],{first['query']})
    assert redirected and redirected['query']==plans[1]['missing_relation_search']['relation_query']
    assert len(plans)==2 and redirected['search_redirect']['additional_search_requests']==0
    scope=relation_search_scope(r['question'],redirected,c)
    assert scope and scope['discovery_only'] and not scope['answers_original_question'] and c==before


@pytest.mark.parametrize('patch',[
    {'status':'selection_error'}, {'status':'new_evidence'}, {'availability':{'blocking':True}},
    {'semantic_relevance':{'status':'failed','selected':0}}, {'adoption_audit':{'adopted_count':1}},
    {'web_corroboration':{'status':'conflict'}},
])
def test_redirect_does_not_hide_errors_new_evidence_or_conflicts(patch):
    r=archived();c=r['result']['answer_coverage'];plans=plan_research(r['question'],c,set(),c['question_plan']['intents'])
    row={'query':plans[0]['query'],'status':'no_new_evidence','availability':{'blocking':False},
        'semantic_relevance':{'status':'held','selected':0},'adoption_audit':{'adopted_count':0},**patch}
    assert redirect_stagnant_relation_search(r['question'],plans[1],c,[row],set()) is None


def test_redirect_does_not_reissue_previously_attempted_query_or_trust_unlinked_source_hint():
    r=archived();c=r['result']['answer_coverage'];plans=plan_research(r['question'],c,set(),c['question_plan']['intents'])
    row={'query':plans[0]['query'],'status':'no_new_evidence','availability':{'blocking':False},
        'semantic_relevance':{'status':'held','selected':0},'adoption_audit':{'adopted_count':0}}
    assert redirect_stagnant_relation_search(r['question'],plans[1],c,[row],{plans[1]['missing_relation_search']['relation_query']}) is None
    bad=deepcopy(c)
    for edge in bad['classification_relations']['edges']:edge['source_text_sha256']='0'*64
    assert redirect_stagnant_relation_search(r['question'],plans[1],bad,[row],set()) is None


def test_redirect_fails_closed_on_missing_or_corrupt_scope_metadata():
    r=archived();c=r['result']['answer_coverage'];plans=plan_research(r['question'],c,set(),c['question_plan']['intents'])
    for metadata in (None,'forged',{}):
        assert redirect_stagnant_relation_search(r['question'],dict(plans[1],missing_relation_search=metadata),c,[None],set()) is None


def test_final_adoption_cannot_reintroduce_background_extension_after_selector(monkeypatch):
    import app.graph as gm
    from types import SimpleNamespace
    g=gm.VerificationGraph();text=KNOWN+' '+EXT
    original={'id':'saved','text':KNOWN,'source':'saved','source_url':URL,'source_type':'government','score':.8}
    monkeypatch.setattr(gm,'plan_research',lambda *a,**k:[req()])
    monkeypatch.setattr(gm,'search_external_sources',lambda *a,**k:SimpleNamespace(items=[item(text)],error=None,diagnostics={}))
    monkeypatch.setattr(gm,'select_passages',lambda *a,**k:([item(text)],{'status':'selected','selected':1,'selected_ids':[0]}))
    monkeypatch.setattr(g.llm,'generate',lambda *a:pytest.fail('No context-only regeneration'))
    monkeypatch.setattr(g.nli,'compare_sources',lambda *a:pytest.fail('No extra comparison'))
    try:
        result=g._research({'question':Q,'question_intents':[req()],'answer':'부분 설명','answer_coverage':{},'question_evidence':[original]})
        audit=result['supplemental_research'][0]['adoption_audit']
        assert audit['candidates'][0]['reason']=='background_only_extension' and audit['adopted_count']==0
        assert result['question_evidence']==[original]
    finally:g.close()


def test_real_graph_replaces_second_slot_and_keeps_class_pair_discovery_separate(monkeypatch):
    import app.graph as gm
    from types import SimpleNamespace
    r=archived();c=r['result']['answer_coverage'];plans=plan_research(r['question'],c,set(),c['question_plan']['intents'])
    added={e['id'] for row in c['supplemental_research'] for e in row['evidence']}
    initial=[e for e in r['result']['question_evidence'] if e['id'] not in added];calls=[]
    g=gm.VerificationGraph()
    monkeypatch.setattr(gm,'search_external_sources',lambda query,**k:calls.append(query) or SimpleNamespace(items=[],error=None,diagnostics={}))
    monkeypatch.setattr(g.llm,'generate',lambda *a:pytest.fail('No new source generation'))
    monkeypatch.setattr(g.nli,'compare_sources',lambda *a:pytest.fail('No source pair'))
    try:
        result=g._research({'question':r['question'],'question_intents':c['question_plan']['intents'],
            'answer':r['result']['answer'],'answer_coverage':c,'question_evidence':initial})
        assert calls==[plans[0]['query'],plans[1]['missing_relation_search']['relation_query']]
        second=result['supplemental_research'][1]
        assert second['search_redirect']['additional_search_requests']==0
        assert second['relation_selection_scope']['discovery_only'] and not second['relation_selection_scope']['answers_original_question']
    finally:g.close()
