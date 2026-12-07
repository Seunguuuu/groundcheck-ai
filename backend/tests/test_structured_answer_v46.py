"""Offline answer-boundary tests. No API, taxonomy gold or label substitution."""
from copy import deepcopy
import json
import pytest
from app.services.structured_answer import (build_structure,parse_answer,structure_of,validated_structure,EMPTY)
from app.services.llm import LLMService,clean_generated_answer

Q='가람 장치는 레이저로 제작했나요?'
FACT='가람 장치는 유리 부품을 조합하여 제작했습니다.'


def payload(facts=None):
    return {'facts':[FACT] if facts is None else facts,
        'limitations':[{'question_span':'레이저로','reason':'not_in_evidence'}]}


def test_only_facts_are_display_answer_and_limitation_is_copied_question_metadata():
    answer,data=build_structure(Q,payload())
    assert answer==FACT and '확인되지' not in answer
    assert data['limitations'][0]['question_span'] in Q
    assert not data['limitations_are_verified']
    assert validated_structure(Q,answer,data)==data
    assert all(answer[r['start']:r['end']]==r['text'] for r in data['fact_spans'])


@pytest.mark.parametrize('bad',[
    {'facts':[FACT],'limitations':[{'question_span':'원문에 없는 내용','reason':'not_in_evidence'}]},
    {'facts':[FACT],'limitations':[{'question_span':'레이저로','reason':'supported'}]},
    {'facts':[FACT],'limitations':[{'question_span':'레이저로','reason':'not_in_evidence','text':'숨길 사실'}]},
    {'facts':[],'limitations':[]}, {'facts':'사실 문자열','limitations':[]},
    {'facts':[FACT],'limitations':[],'label':'supported'},
])
def test_malformed_or_free_limitation_prose_cannot_bypass_nli(bad):
    with pytest.raises((ValueError,TypeError)):build_structure(Q,bad)
    text=parse_answer(Q,json.dumps(bad,ensure_ascii=False),clean_generated_answer)
    assert structure_of(text)['status']=='invalid'
    assert not str(text).startswith('{')


def test_original_binding_rejects_changed_facts_question_or_metadata():
    text,data=build_structure(Q,payload())
    assert validated_structure(Q,text+' 덧붙인 사실.',data) is None
    assert validated_structure('다른 질문',text,data) is None
    forged=deepcopy(data);forged['fact_spans']=[]
    assert validated_structure(Q,text,forged) is None


def test_all_facts_including_conditions_negation_and_estimates_stay_required():
    facts=['표본은 1기압일 때만 끓습니다.','장치는 레이저를 사용하지 않았습니다.','표본은 금속으로 추정됩니다.']
    text,data=build_structure(Q,{'facts':facts,'limitations':[]})
    from app.services.claim_coverage import complete_answer_claims,audit_claim_coverage
    claims=complete_answer_claims(text,[])
    assert claims==facts and audit_claim_coverage(text,claims)['complete']
    assert not audit_claim_coverage(text,claims[:-1])['complete']


def test_generation_and_refinement_request_json_without_extra_provider_calls(monkeypatch):
    from app.schemas import Evidence
    model=LLMService();model._model=object();calls=[]
    def invoke(system,human,**kw):
        calls.append((system,kw));return json.dumps(payload(),ensure_ascii=False)
    monkeypatch.setattr(model,'_invoke',invoke)
    evidence=[Evidence(id='e',text=FACT,source='offline',score=1.)]
    for text in [model.generate(Q,evidence),model.refine(Q,FACT,[],evidence)]:
        assert text==FACT and structure_of(text)['status']=='validated'
    assert len(calls)==2 and all(c[1]['json_output'] for c in calls)


def test_graph_checks_fact_only_and_limit_blocks_completion(monkeypatch):
    import app.graph as gm
    from app.services.structured_answer import AnswerText
    answer,data=build_structure(Q,payload());g=gm.VerificationGraph();calls=[]
    monkeypatch.setattr(g.llm,'generate',lambda *a:AnswerText(answer,data))
    evidence={'id':'e','text':FACT,'source':'fixture','score':1.}
    generated=g._generate({'question':Q,'evidence':[evidence]})
    assert generated['answer_structure']==data
    monkeypatch.setattr(g.llm,'decompose',lambda *a:pytest.fail('structured facts need no new LLM extraction'))
    state={'question':Q,**generated}
    state.update(g._decompose(state))
    assert state['claims']==[FACT]
    state['claim_evidence']={FACT:[evidence]}
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda *a:[])
    monkeypatch.setattr(g.nli,'predict',lambda p,h:calls.append(h) or
        {'label':'supported','confidence':.99,'probabilities':{'supported':.99,'refuted':.005,'neutral':.005}})
    result=g._verify(state)
    assert calls==[FACT] and result['answer_coverage']['status']!='answered'
    assert result['answer_coverage']['structured_answer']['limitations']==data['limitations']
    assert g._route_after_verification({**state,**result})!='complete'
    g.close()


def test_notice_only_answer_no_nli_and_never_fabricates_fact(monkeypatch):
    import app.graph as gm
    text,data=build_structure(Q,payload([]));assert text==EMPTY
    g=gm.VerificationGraph();monkeypatch.setattr(g.llm,'decompose',lambda *a:pytest.fail('no facts'))
    monkeypatch.setattr(g.nli,'predict',lambda *a:pytest.fail('no factual NLI input'))
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda *a:[])
    state={'question':Q,'answer':text,'answer_structure':data}
    state.update(g._decompose(state));assert state['claims']==[]
    result=g._verify(state)
    assert not result['verdicts'] and result['answer_coverage']['status']!='answered'
    assert result['answer_coverage']['claim_coverage']['excluded_spans'][0]['nli_evaluated'] is False
    g.close()


def test_invalid_structure_is_reviewed_not_silently_accepted(monkeypatch):
    import app.graph as gm
    g=gm.VerificationGraph();monkeypatch.setattr(g.llm,'select_question_sentences',lambda *a:[])
    result=g._verify({'question':Q,'answer':FACT,'claims':[],'answer_structure':{'status':'validated'}})
    assert result['answer_coverage']['structured_answer']['status']=='invalid'
    assert result['answer_coverage']['status']!='answered'
    g.close()
