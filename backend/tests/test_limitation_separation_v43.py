"""Offline span/dispatch tests, not new live NLI or factual gold."""
from copy import deepcopy
from pathlib import Path
import json
import pytest
from app.services.limitation_notice import is_limitation_notice
from app.services.claim_coverage import answer_span_inventory, complete_answer_claims, audit_claim_coverage

FACT='가람 연구팀은 물로 관측기를 제작했습니다.'
NOTICE='가람 연구팀이 레이저로 관측기를 제작했는지 여부는 확인하지 못했습니다.'
Q='가람 연구팀은 레이저로 관측기를 제작했다'


@pytest.mark.parametrize('text',[
    NOTICE,'레이저 사용 여부는 확인할 수 없습니다.',
    '장치가 작동하는지 여부는 제공된 근거에서 확인하지 못했습니다.',
    '표본이 금속인지 여부는 판단할 수 없습니다.',
])
def test_standalone_limitations_are_accounted_not_neural_claims(text):
    assert is_limitation_notice(text)
    assert complete_answer_claims(text,[text])==[]
    audit=audit_claim_coverage(text,[])
    assert audit['required_spans']==0 and audit['excluded_spans'][0]['text']==text
    assert audit['excluded_spans'][0]['nli_evaluated'] is False
    assert audit['excluded_spans_are_verified'] is False


@pytest.mark.parametrize('text',[
    '표본은 금속으로 추정됩니다.',
    '레이저로 제작하지 않았습니다.',
    '관측기는 물로 작동하며 레이저 사용 여부는 확인하지 못했습니다.',
    '관측기는 물로 작동하지만 레이저 사용 여부는 확인하지 못했습니다.',
    '관측기는 물로 작동하고 레이저 사용 여부는 확인하지 못했습니다.',
    '관측기는 물로 작동합니다.레이저 사용 여부는 확인하지 못했습니다.',
    '물은 1기압일 때만 끓지만 레이저 사용 여부는 확인하지 못했습니다.',
    '레이저 사용 여부는 확인하지 못했습니다. 따라서 레이저를 사용하지 않았습니다.',
    '무언가 확실하지 않아 보입니다.',
])
def test_facts_mixed_conditions_and_unknown_forms_are_never_hidden(text):
    assert not is_limitation_notice(text)
    assert complete_answer_claims(text,[])  # All factual-looking remainder kept.


def test_grouped_model_claim_does_not_pull_notice_back_into_nli_or_cut_fact():
    answer=FACT+' '+NOTICE
    claims=complete_answer_claims(answer,[answer])
    assert claims==[FACT]
    inventory=answer_span_inventory(answer)
    for span in [*inventory['required'],*inventory['excluded']]:
        assert answer[span['start']:span['end']]==span['text']
    audit=audit_claim_coverage(answer,claims)
    assert audit['complete'] and audit['required_spans']==1 and len(audit['excluded_spans'])==1
    assert not audit_claim_coverage(answer,[])['complete']  # Notice cannot launder omitted fact.


def test_graph_defense_skips_custom_notice_claim_but_preserves_fact_nli(monkeypatch):
    import app.graph as gm
    g=gm.VerificationGraph(); calls=[]
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda *a:[])
    def predict(p,h):
        calls.append(h);assert h==FACT
        return {'label':'supported','confidence':.99,'probabilities':{'supported':.99,'neutral':.005,'refuted':.005}}
    monkeypatch.setattr(g.nli,'predict',predict)
    answer=FACT+' '+NOTICE
    state={'question':Q,'answer':answer,'claims':[FACT,NOTICE],
        'claim_evidence':{FACT:[{'id':'e','text':FACT,'source':'offline fixture','score':1.}]}}
    result=g._verify(state)
    assert calls==[FACT] and len(result['verdicts'])==1
    assert result['answer_coverage']['response_limitations'][0]['text']==NOTICE
    assert result['answer_coverage']['status']!='answered'
    assert state['answer']==answer
    g.close()


def test_decompose_and_retrieval_skip_notice_without_provider_calls(monkeypatch):
    import app.graph as gm
    g=gm.VerificationGraph()
    monkeypatch.setattr(g.llm,'decompose',lambda *a:pytest.fail('No LLM for notice-only answer'))
    assert g._decompose({'answer':NOTICE})['claims']==[]
    monkeypatch.setattr(gm,'search_external_sources',lambda *a,**kw:pytest.fail('No search for limitation'))
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda *a:pytest.fail('No relevance call for limitation'))
    result=g._retrieve_claim_evidence({'question':Q,'answer':NOTICE,'claims':[NOTICE]})
    assert result['claim_evidence']=={}
    g.close()


def test_actual_galileo_replay_keeps_only_fact_and_preserves_old_raw_label():
    p=Path(__file__).resolve().parents[2]/'test-results/v42-new-two-20261106/U002.json'
    raw=p.read_bytes(); r=json.loads(raw)['result']; before=deepcopy(r['verdicts'])
    claims=complete_answer_claims(r['answer'],[v['claim'] for v in r['verdicts']])
    assert claims==[r['verdicts'][0]['claim']]
    audit=audit_claim_coverage(r['answer'],claims)
    assert audit['excluded_spans'][0]['text']==r['verdicts'][1]['claim']
    assert r['verdicts'][1]['label']=='refuted' and r['verdicts']==before
    assert p.read_bytes()==raw
