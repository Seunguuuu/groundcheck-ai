import json
import pytest
from app.schemas import ExternalEvidence
from app.services.question_planning import validate_plan,validate_selection
from app.services.semantic_selection import select_passages,assess_classification_coverage
from app.services.question_coverage import assess_answer
from app.services.llm import LLMService


def req(subject='가상대상'):
    q=f'{subject}은 알파형인가요?'
    return q,validate_plan(q,{'intents':[{'subject':subject,'kind':'classification','keywords':['알파형']}]})[0]


def item(text,**kw):
    return ExternalEvidence(title='원문',url='https://example.org/source',text=text,score=.6,**kw)


@pytest.mark.parametrize('category',['베타형','새로운악기계열','미등록광물군','임의의 자료구조'])
def test_unseen_classes_are_not_vocabulary_gated(category):
    q,r=req(); text=f'가상대상은 {category}입니다.'
    seen=[]
    def selector(question,requirement,sentences):
        seen.extend(sentences); return [0]
    selected,audit=select_passages(q,r,[item(text)],selector)
    assert seen==[text] and selected[0].text==text
    assert selected[0].url=='https://example.org/source'
    assert audit['truth_judgment'] is False


@pytest.mark.parametrize('value',[{'selected_ids':[True]},{'selected_ids':[-1]},
    {'selected_ids':[1]},{'selected_ids':[0,0]},{'selected_ids':['0']},
    {'selected_ids':[0],'text':'fabricated'},[],{'selected_ids':None}])
def test_reject_invalid_generated_selection(value):
    assert validate_selection(value,1)==[]


def test_metadata_unrelated_subject_and_questions_never_reach_model():
    q,r=req(); seen=[]
    result,audit=select_passages(q,r,[item('가상대상은 베타형입니다.',content_kind='snippet'),
        item('다른대상은 베타형입니다.'),item('가상대상은 무엇인가요?')],lambda *a:seen.append(a) or [0])
    assert not result and not seen


def test_invalid_or_failed_selector_holds_without_lexical_bypass():
    q,r=req()
    def fail(*args): raise RuntimeError('private detail')
    result,audit=select_passages(q,r,[item('가상대상은 알파형입니다.')],fail)
    assert not result and audit['status']=='failed' and 'private detail' not in str(audit)
    assert not select_passages(q,r,[item('가상대상은 알파형입니다.')],lambda *a:[90])[0]


def test_unrelated_property_cannot_satisfy_coverage_even_if_subject_matches():
    q,r=req(); answer='가상대상은 흑색입니다.'
    coverage=assess_classification_coverage(q,answer,assess_answer(q,answer,[r]),lambda *a:[])
    assert coverage['status']=='missing'
    answer='가상대상은 베타형입니다.'
    coverage=assess_classification_coverage(q,answer,assess_answer(q,answer,[r]),lambda *a:[0])
    assert coverage['status']=='answered'
    assert coverage['checks'][0]['semantic_relevance']['truth_judgment'] is False


def test_model_selects_ids_only_and_has_no_answer_key(monkeypatch):
    q,r=req(); service=LLMService(); service._model=object(); seen=[]
    def invoke(system,message,**kw):
        seen.append(json.loads(message));return '{"selected_ids":[0]}'
    monkeypatch.setattr(service,'_invoke',invoke)
    assert service.select_question_sentences(q,r,['가상대상은 베타형입니다.'])==[0]
    assert seen[0]['candidates']==[{'id':0,'text':'가상대상은 베타형입니다.'}]


def test_candidate_budget_is_bounded():
    q,r=req(); seen=[]
    select_passages(q,r,[item(f'가상대상은 분류{i}입니다.') for i in range(80)],lambda q,r,s:seen.append(s) or [])
    assert len(seen[0])==24


def test_single_character_subject_without_trimming_particle():
    q='큐는 선입선출 자료구조인가요?'
    r=validate_plan(q,{'intents':[{'subject':'큐','kind':'classification','keywords':['선입선출','자료구조']}]})[0]
    selected,_=select_passages(q,r,[item('큐는 선입선출 방식으로 작동하는 자료구조입니다.')],lambda *a:[0])
    assert selected


def test_graph_semantic_selection_never_bypasses_nli(monkeypatch):
    from app.graph import VerificationGraph
    graph=VerificationGraph();q,r=req()
    monkeypatch.setattr(graph.llm,'select_question_sentences',lambda *a:[0])
    answer='가상대상은 베타형입니다.'
    result=graph._verify({'question':q,'answer':answer,'question_intents':[r],
        'claims':[answer],'claim_evidence':{},'iteration':0})
    # v64 also audits the original question independently of an explicit lead.
    # Structural relevance is not a verified conclusion when evidence is absent.
    assert result['answer_coverage']['status']=='partial'
    assert result['answer_coverage']['polarity_audit']['verified_direct_answer']=='unconfirmed'
    assert result['verdicts'][0]['label']=='neutral'
    assert result['verdicts'][0]['verification_method']=='insufficient_evidence'
    graph.close()
