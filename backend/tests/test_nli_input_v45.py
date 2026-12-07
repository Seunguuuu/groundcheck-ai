"""Offline input/dispatch regressions, not provider tests or factual gold."""
from copy import deepcopy
import json
from pathlib import Path
import pytest
from app.services.nli_input import plain_inline,nli_inputs
from app.services.evidence_trace import valid_input_snapshot
from app.services.limitation_notice import is_limitation_notice
from app.services.claim_coverage import complete_answer_claims,answer_span_inventory


def replay(text,steps):
    for step in steps:
        for edit in reversed(step['edits']):
            assert text[edit['start']:edit['end']]==edit['original']
            text=text[:edit['start']]+edit['replacement']+text[edit['end']:]
    return text


@pytest.mark.parametrize('text',[
    '가람 장치가 물로 작동했는지는 근거에서 직접 확인하지 못했습니다.',
    '표본이 금속인지 여부는 아직 확인할 수 없습니다.',
    '관측기에 레이저를 사용했는지는 근거에서 아직 직접 확인하지 못했습니다.',
])
def test_independent_limit_adverbs_excluded_without_fake_verdict(text):
    assert is_limitation_notice(text)
    assert not complete_answer_claims(text,[text])
    assert answer_span_inventory(text)['excluded'][0]['nli_evaluated'] is False


@pytest.mark.parametrize('text',[
    '가람 장치는 물로 작동하지만 레이저 사용 여부는 직접 확인하지 못했습니다.',
    '가람 장치는 물로 작동하고 레이저 사용 여부는 아직 확인하지 못했습니다.',
    '레이저를 사용하지 않았습니다.',
    '레이저 사용 여부는 직접 확인하지 못했습니다. 따라서 사용하지 않았습니다.',
    '표본은 금속으로 추정됩니다.',
])
def test_fact_negation_and_mixed_prose_never_disappear(text):
    assert not is_limitation_notice(text)
    assert complete_answer_claims(text,[])


def test_markdown_only_keeps_visible_semantic_text_and_step_offsets():
    text='**표본**은 [금속](https://example.org/metal "분류")이 아니라 비금속입니다. 1기압에서만 관찰했습니다.'
    expected='표본은 금속이 아니라 비금속입니다. 1기압에서만 관찰했습니다.'
    p,h,audit=nli_inputs(text,'표본은 금속이 아닙니다.')
    assert p==expected and h=='표본은 금속이 아닙니다.'
    assert replay(text,audit['premise_steps'])==p
    assert valid_input_snapshot(audit['original_input']) and valid_input_snapshot(audit['model_input'])
    assert audit['semantic_rewrite'] is False
    assert audit['original_model_prediction_available'] is False
    assert plain_inline(p)==(p,[])


@pytest.mark.parametrize('text',[
    '표본은 금속이 아닙니다. 조건이 충족될 때만 10%입니다.',
    '`[코드](https://example.org)`', '![그림](https://example.org/a)',
    r'\[이스케이프](https://example.org)', '<span>표본</span>',
    '[불완전 링크](https://example.org',
])
def test_plain_or_ambiguous_syntax_unchanged(text):
    assert plain_inline(text)==(text,[])


def test_predict_uses_actual_normalized_pair_and_returns_trace_not_invented_prediction(monkeypatch):
    from app.services.nli import NLIService
    class IDs:
        shape=(1,20)
    service=NLIService(); service._model=object()
    monkeypatch.setattr(service,'_load',lambda:None)
    calls=[]
    service._tokenizer=lambda p,h,**kw:calls.append((p,h,kw)) or {'input_ids':IDs()}
    raw={'label':'refuted','confidence':.9,'probabilities':{'supported':.05,'neutral':.05,'refuted':.9}}
    service._infer_encoded=lambda _:deepcopy(raw)
    result=service.predict('**표본**은 [금속](https://example.org)이다.','표본은 금속이 아닙니다.')
    assert calls==[('표본은 금속이다.','표본은 금속이 아닙니다.',{'return_tensors':'pt','truncation':False})]
    assert result['label']=='refuted' and result['probabilities']==raw['probabilities']
    assert result['input_preprocessing']['model_input']['premise']==calls[0][0]


def test_actual_v44_limitation_replay_keeps_fact_only_and_archive_unchanged():
    path=Path(__file__).resolve().parents[2]/'test-results/v44-two-20261107/L001.json'
    raw=path.read_bytes();r=json.loads(raw)['result']
    claims=complete_answer_claims(r['answer'],[v['claim'] for v in r['verdicts']])
    assert claims==[r['verdicts'][0]['claim']]
    excluded=answer_span_inventory(r['answer'])['excluded']
    assert len(excluded)==1 and excluded[0]['text']==r['verdicts'][1]['claim']
    assert path.read_bytes()==raw and r['verdicts'][1]['label']=='refuted'


def test_actual_spider_input_keeps_negation_and_class_names_without_knowledge_injection():
    path=Path(__file__).resolve().parents[2]/'test-results/v44-two-20261107/L002.json'
    raw=path.read_bytes();r=json.loads(raw)['result']
    item=r['answer_coverage']['polarity_audit']['comparisons'][0]['input_snapshot']
    p,h,audit=nli_inputs(item['premise'],item['hypothesis'])
    assert audit['changed'] and '**' not in p and '](' not in p
    assert '거미강' in p and '거미목' in p and '곤충은' in p
    assert h==item['hypothesis'] and '아니' not in h
    assert path.read_bytes()==raw  # This test does not infer a new NLI label.


def test_classification_priority_copies_target_not_factual_class_dictionary():
    from app.services.classification_relevance import direct_classification_priority as rank
    req={'plan_kind':'classification'}
    assert rank('표본은 금속인가요?',req,'표본은 금속이 아니라 비금속입니다.')==.4
    assert rank('표본은 금속인가요?',req,'표본은 금속입니다.')==.4  # Both polarities equal priority.
    assert rank('표본은 금속인가요?',req,'표본은 희귀 물질입니다.')==0
    assert rank('표본은 금속인가요?',req,'다른 대상은 금속입니다.')==0
    assert rank('표본은 금속인가요, 비금속인가요?',req,'표본은 금속입니다.')==0
    assert rank('표본은 금속인가요?',{'plan_kind':'relation'},'표본은 금속입니다.')==0
