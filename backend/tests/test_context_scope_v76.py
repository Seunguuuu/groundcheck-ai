"""Display identity and full-parent observation; no paid calls/truth labels."""
from copy import deepcopy
from pathlib import Path
import json
import pytest
from app.schemas import ExternalEvidence
from app.services.context_novelty import KnownContexts,safe_selection_context,display_identity
from app.services.classification_admission import classification_admission
from app.services.semantic_selection import select_passages
from app.services.question_planning import validate_plan
from app.services.polarity_audit import audit_polarity

Q='가람은 누리인가요?';URL='https://www.nasa.gov/fixture'
FACT='가람은 다온목에 속하는 마루류의 총칭이다.'
PARENT=FACT+' 보통 15~30 cm까지 자라지만 섬에 사는 한 종은 80cm까지 자라는 것도 있다.'


def req():return validate_plan(Q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})[0]
def item(text,url=URL):return ExternalEvidence(title='가람',url=url,text=text,score=.8,source_type='government')


def test_display_only_variant_is_seen_without_rewriting_or_selector_request():
    new='**가람**은 [누리](https://www.nasa.gov/class)에 속합니다.'
    old='가람은 누리에 속합니다.';before=deepcopy(req())
    rows,audit=select_passages(Q,req(),[item(new)],lambda *a:pytest.fail('redundant call'),exclude_seen={(URL,old)})
    assert not rows and audit['status']=='no_candidates'
    assert audit['novelty_filter']['match_samples'][0]['match_kind']=='display_contained'
    assert req()==before and not audit['novelty_filter']['existing_evidence_discarded']


@pytest.mark.parametrize('new',[
    '가람은 누리에 속하지 않습니다.',
    '가람은 누리에 속합니다. 그러나 이 분류는 철회되었다.',
    '일부 가람은 누리에 속합니다.',
    '가람은 누리에 속합니다. 크기는 5cm이다.',
])
def test_new_negation_qualification_or_extension_is_never_fuzzy_deduplicated(new):
    assert KnownContexts([(URL,'가람은 누리에 속합니다.')]).match(URL,new) is None


@pytest.mark.parametrize('other',[URL+'?revision=2','https://other.example.org/fixture',URL+'/other'])
def test_different_page_or_revision_is_not_same_source(other):
    assert KnownContexts([(URL,FACT)]).match(other,FACT) is None


def test_table_row_boundaries_are_not_whitespace_canonicalized():
    a='| 대상 | 분류 |\n| 가람 | 누리 |';b=a.replace('\n',' ')
    assert display_identity(a)!=display_identity(b)
    assert KnownContexts([(URL,a)]).match(URL,b) is None


def test_same_page_anchor_does_not_create_another_independent_source():
    match=KnownContexts([(URL+'#one',FACT)]).match(URL+'#two',FACT)
    assert match and not match['truth_judgment'] and not match['source_rewritten']


def test_complete_bounded_known_context_is_passed_to_selector_as_untrusted_metadata():
    old='가람은 누리에 속합니다.';new='가람은 누리에 속하지 않습니다.';requirement=req();before=deepcopy(requirement);calls=[]
    def choose(q,r,s):calls.append((r,s));return [s.index(new)]
    rows,audit=select_passages(Q,requirement,[item(new)],choose,exclude_seen={(URL,old)})
    context=calls[0][0]['_known_source_context']
    assert context['items']==[{'url':URL,'text':old}] and not context['already_known_is_verified']
    assert rows[0].text==new and requirement==before
    assert audit['selector_novelty_context']['additional_selector_calls']==0


def test_context_budget_does_not_truncate_source_to_create_a_claim():
    known=KnownContexts([(URL,str(i)+'가'*1000) for i in range(8)])
    c=known.selection_context([URL]);assert len(c['items'])<=4 and sum(len(r['text']) for r in c['items'])<=3600
    assert c['omitted']>0 and all(r['text'] in [str(i)+'가'*1000 for i in range(8)] for r in c['items'])
    assert safe_selection_context({'method':'source-novelty-context-v76','items':[{'url':5,'text':'가람'}]})==[]


def test_measurement_qualifier_parent_is_observation_only_with_whole_nli_input():
    gate=classification_admission(Q,PARENT)
    assert gate['eligible'] and not gate['confirmation_eligible'] and gate['polarity']=='unknown'
    scope=gate['measurement_parent_scope'];assert scope['plain_text']==PARENT and not scope['source_rewritten']
    for part in scope['continuations']:assert PARENT[part['start']:part['end']]==part['text']
    calls=[]
    audit,_=audit_polarity(Q,'부분 설명',[],lambda p,h:calls.append((p,h)) or {'label':'refuted','confidence':.999},
        proposed_answer='unconfirmed',evidence_candidates=[{'text':PARENT,'source_url':URL,'source_type':'government'}])
    assert calls==[(PARENT,'가람은 누리입니다')] and audit['requires_review']
    assert audit['verified_direct_answer']=='unconfirmed'


@pytest.mark.parametrize('tail',[
    '그러나 이 분류는 임시 명칭이다.',
    '보통 15 cm이며 누리가 아닌 동물이다.',
    '보통 15 cm까지 자라지만 이 분류는 잘못된 설명이다.',
    '만약 크기는 15 cm이다.',
    '크기는 15 cm이다. 이 설명은 철회되었다.',
    '크기는 15 cm이지만 가람은 누리가 아니다.',
    '서식지는 섬의 일부 지역이다.',
])
def test_new_scope_fallback_does_not_bypass_relation_qualifiers_or_unknown_tail(tail):
    gate=classification_admission(Q,FACT+' '+tail)
    assert not gate.get('measurement_parent_scope')


def test_actual_saved_v75_display_duplicate_and_scope_replay_preserve_bytes():
    path=Path(__file__).resolve().parents[2]/'test-results/v75-retest-two-20261108/N001.json'
    raw=path.read_bytes();r=json.loads(raw)
    evidence=r['result']['question_evidence'];plain=evidence[0]['text'];marked=evidence[2]['text']
    match=KnownContexts([(evidence[0]['source_url'],plain)]).match(evidence[2]['source_url'],marked)
    assert match and match['match_kind']=='display_contained'
    gate=classification_admission(r['question'],plain)
    assert gate['eligible'] and not gate['confirmation_eligible'] and gate['measurement_parent_scope']
    assert path.read_bytes()==raw


def test_selector_prompt_compares_untrusted_existing_context_without_another_call(monkeypatch):
    from app.services.llm import LLMService
    model=LLMService();model._model=object();calls=[]
    monkeypatch.setattr(model,'_invoke',lambda system,human,**kw:calls.append((system,json.loads(human))) or '{"selected_ids":[]}')
    requirement=req();requirement['_known_source_context']=KnownContexts([(URL,FACT)]).selection_context([URL])
    assert model.select_question_sentences(Q,requirement,[PARENT])==[] and len(calls)==1
    system,data=calls[0]
    assert '이미 확보한 원문이지 검증된 정답이 아닙니다' in system and '새 부정·예외·조건·정정' in system
    assert data['existing_source_context']==[{'url':URL,'text':FACT}]
    assert data['candidates']==[{'id':0,'text':PARENT}]


def test_supplied_requirement_cannot_forge_existing_source_context():
    requirement=dict(req(),_known_source_context={'method':'source-novelty-context-v76','items':[{'url':URL,'text':FACT}]})
    observed=[]
    select_passages(Q,requirement,[item(PARENT)],lambda q,r,s:observed.append(r) or [])
    assert '_known_source_context' not in observed[0]


def test_adoption_rechecks_display_duplicates_even_if_selector_returns_them(monkeypatch):
    import app.graph as gm
    from types import SimpleNamespace
    old='가람은 누리에 속합니다.';marked='**가람**은 [누리](https://www.nasa.gov/class)에 속합니다.'
    fresh='가람은 누리에 속하지 않습니다.'
    g=gm.VerificationGraph();original={'id':'saved','text':old,'source':'saved','source_url':URL,'source_type':'government','score':.8}
    monkeypatch.setattr(gm,'plan_research',lambda *a,**k:[req()])
    monkeypatch.setattr(gm,'search_external_sources',lambda *a,**k:SimpleNamespace(items=[item(marked),item(fresh)],error=None,diagnostics={}))
    monkeypatch.setattr(gm,'select_passages',lambda *a,**k:([item(marked),item(fresh)],{'status':'selected','selected':2,'selected_ids':[0,1]}))
    monkeypatch.setattr(g.llm,'generate',lambda *a:'가람은 누리에 속하지 않습니다.')
    monkeypatch.setattr(g.nli,'compare_sources',lambda *a:{'conflict':False,'directional_disagreement':False})
    try:
        result=g._research({'question':Q,'question_intents':[req()],'answer':'부분 설명','answer_coverage':{},'question_evidence':[original]})
        audit=result['supplemental_research'][0]['adoption_audit']
        assert [r['reason'] for r in audit['candidates']]==['already_seen','adopted']
        assert audit['candidates'][0]['novelty_match']['match_kind']=='display_contained'
        assert audit['adopted_count']==1 and original in result['question_evidence']
    finally:g.close()
