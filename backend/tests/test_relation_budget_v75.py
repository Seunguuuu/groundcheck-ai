"""Relevance/budget regressions only; no fabricated factual accuracy labels."""
from copy import deepcopy
import pytest
from app.schemas import ExternalEvidence
from app.services.semantic_selection import select_passages
from app.services.question_planning import validate_plan
from app.services.tavily_search import parse_bodies

Q='가람은 누리인가요?'
DIRECT='가람은 누리에 속하지 않고 다온에 속합니다.'
URL='https://www.nasa.gov/fixture'


def requirement():
    return validate_plan(Q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})[0]


def item(text,url=URL):
    return ExternalEvidence(title='가람',url=url,text=text,source_type='government',score=.8)


def test_requested_relation_survives_many_irrelevant_pages_before_cut():
    rows=[item(f'가람은 지역 {i}에 사는 푸른 색의 동물이다.',URL+str(i)) for i in range(40)]
    rows.append(item(DIRECT,URL+'direct'));before=deepcopy(rows)
    selected,audit=select_passages(Q,requirement(),rows,lambda q,r,s:[s.index(DIRECT)] if DIRECT in s else [])
    assert selected and selected[0].text==DIRECT
    assert audit['candidates']<=24 and rows==before
    assert DIRECT in [r['text'] for r in audit['candidate_manifest'][:3]]


def test_relation_context_precedes_habitat_even_when_only_subject_is_search_query():
    context='가람은 다온목에 속하는 마루류의 총칭이다.'
    rows=[item('가람은 우리나라에 없는 것은 아니다.'),item(context)]
    _,audit=select_passages(Q,requirement(),rows,lambda *args:[])
    assert audit['candidate_manifest'][0]['text']==context


def test_nominal_bullet_lists_do_not_take_classification_candidate_slots():
    rows=[item('* 뒤죽박죽 가람 - 가람'),item('* [가람](/w/fixture) - 캐릭터'),item(DIRECT)]
    _,audit=select_passages(Q,requirement(),rows,lambda *args:[])
    assert len(audit['candidate_manifest'])==1
    assert audit['window_rejection_counts']['분류 관계 없는 명사형 목록 구간']==2


@pytest.mark.parametrize('text',['* 가람은 누리이다.','* 가람은 누리가 아니다.',
    '* 가람은 누리에 속하지 않는다.','* 가람은 누리에 속하지 않습니다.',
    '* 가람은 누리이다. 자세한 내용은 문서 참조.'])
def test_bulleted_factual_predicates_are_not_discarded(text):
    _,audit=select_passages(Q,requirement(),[item(text)],lambda *args:[])
    assert any(row['text']==text for row in audit['candidate_manifest'])


def test_selection_failure_or_empty_choice_does_not_auto_adopt_ranked_text():
    rows,audit=select_passages(Q,requirement(),[item(DIRECT)],lambda *args:[])
    assert not rows and audit['selected']==0 and audit['status']=='held'
    assert not audit['relation_budget']['truth_judgment']


def test_body_budget_reserves_verbatim_classification_context_without_splitting_caveat():
    fact='가람은 다온목에 속하는 마루류의 총칭이다. 그러나 이 분류는 임시 명칭이다.'
    raw='\n\n'.join([f'가람의 이동 속도와 서식지 {i}에는 다양한 종류의 관측 자료와 색깔 기록이 남아 있습니다.' for i in range(45)]+[fact])
    payload={'results':[{'url':URL,'raw_content':raw}]};before=deepcopy(payload);trace=[]
    rows=parse_bodies(payload,{URL:{'title':'가람'}},'"가람" "누리" 아니다 아니라 속하지 분류 원문',1,diagnostics=trace)
    assert fact in [r.text for r in rows] and len(rows)<=10
    assert all(r.text in raw for r in rows) and payload==before
    assert trace[0]['relation_windows_reserved']>=1
    assert not trace[0]['truth_judgment']


def test_seen_relation_is_not_reintroduced_or_automatically_adopted():
    rows,audit=select_passages(Q,requirement(),[item(DIRECT)],lambda *args:[],exclude_seen={(URL,DIRECT)})
    assert not rows and audit['candidates']==0 and audit['novelty_filter']['already_available_windows']>=1


@pytest.mark.parametrize('text',[
    '그렇다고 모든 가람이 우리나라에 없는 것은 아니다.',
    '가람의 부품은 누리에 속한다.',
    '가람은 색이 변하고 다른누리는 다온에 속한다.',
    '* 뒤죽박죽 가람 - 가람',
])
def test_unbound_negation_or_other_actor_is_not_direct_relevance(text):
    from app.services.classification_candidates import classification_candidate_role
    role=classification_candidate_role(Q,text)
    assert role['priority']<3 and not role['truth_judgment']


def test_equal_priority_for_explicit_support_and_refutation():
    from app.services.classification_candidates import classification_candidate_role
    assert classification_candidate_role(Q,'가람은 누리이다.')['priority']==classification_candidate_role(Q,'가람은 누리가 아니다.')['priority']==3


def test_unknown_question_form_keeps_legacy_allocation():
    _,audit=select_passages('가람에 대해 설명해 주세요',dict(requirement(),plan_kind='relation'),[item('* 뒤죽박죽 가람 - 가람')],lambda *args:[])
    assert audit['candidates']==1


def test_opposing_direct_relations_survive_many_context_pages_without_automatic_choice():
    positive='가람은 누리이다.';negative='가람은 누리가 아니다.'
    rows=[item('가람은 다온목에 속하는 마루류의 총칭이다.',URL+str(i)) for i in range(45)]
    rows += [item(positive,URL+'yes'),item(negative,URL+'no')]
    selected,audit=select_passages(Q,requirement(),rows,lambda *args:[])
    texts=[r['text'] for r in audit['candidate_manifest']]
    assert positive in texts and negative in texts and len(texts)==24 and not selected
    assert audit['relation_budget']['candidate_by_role']['requested_relation']==2


def test_failed_selector_remains_failure_not_evidence_absence_or_ranking_fallback():
    def fail(*args):raise RuntimeError('private payload')
    selected,audit=select_passages(Q,requirement(),[item(DIRECT)],fail)
    assert not selected and audit['status']=='failed' and 'private payload' not in str(audit)


def test_whole_context_keeps_qualifier_and_cannot_gain_confirmation_from_priority():
    from app.services.classification_candidates import classification_candidate_role
    from app.services.classification_admission import classification_admission
    source='가람은 다온목에 속하는 마루류의 총칭이다. 그러나 이 분류는 임시 명칭이다.'
    assert classification_candidate_role(Q,source)['role']=='subject_classification_context'
    assert not classification_admission(Q,source)['confirmation_eligible']
    selected,audit=select_passages(Q,requirement(),[item(source)],lambda q,r,s:[s.index(source)])
    assert selected[0].text==source and not audit['truth_judgment']
