from types import SimpleNamespace
import pytest
from app.services.nli_windows import plan_windows, diagnostic_summary
from app.services.nli import NLIService, input_limit_result
from app.graph import VerificationGraph
from app.schemas import Evidence
from scripts.compare_nli_models import encode_pair


def test_windows_preserve_sentences_exact_offsets_and_overlap():
    text='첫 문장입니다. 둘째 문장입니다. 셋째 문장입니다. 넷째 문장입니다.'
    plan=plan_windows(text,lambda s:len(s)<=24)
    assert plan['complete'] and len(plan['windows'])>1
    assert all(w['text']==text[w['start']:w['end']] and len(w['text'])<=24 for w in plan['windows'])
    assert plan['windows'][1]['start'] < plan['windows'][0]['end']
    covered=set().union(*(set(range(w['start'],w['end'])) for w in plan['windows']))
    assert all(i in covered for i,c in enumerate(text) if not c.isspace())


def test_oversize_sentence_is_not_cut_and_later_context_is_not_joined():
    text='첫째. '+'아'*100+'. 나중 문장.'
    plan=plan_windows(text,lambda s:len(s)<=20)
    assert not plan['complete'] and len(plan['unprocessed'])==1
    assert all(len(w['text'])<=20 for w in plan['windows'])
    assert len(plan['windows'])==2


@pytest.mark.parametrize('text',['가. '*100, '가'*80001],ids=['window-budget','character-budget'])
def test_budget_limit_is_explicit(text):
    plan=plan_windows(text,lambda s:len(s)<=7,max_windows=2)
    assert len(plan['windows'])<=2 and not plan['complete'] and plan['unprocessed']


def pred(label):
    return {'label':label,'confidence':.99,'probabilities':{k:.99 if k==label else .005 for k in ('supported','neutral','refuted')}}


def test_diagnostic_conflict_does_not_count_ineligible_pair():
    rows=[{'prediction':pred('supported')},{'prediction':pred('refuted')}]
    assert diagnostic_summary(rows,True)['conflict']
    rows[1]['guard_reason']='명시적 분류 불일치'
    assert not diagnostic_summary(rows,True)['conflict']


class IDs(list):
    @property
    def shape(self): return (1,len(self))


def test_window_diagnostics_never_become_full_document_support():
    service=NLIService()
    service._tokenizer=lambda p,h,**kw:{'input_ids':IDs(range(len(p)+len(h)+3))}
    service._device='cpu'
    service._infer_encoded=lambda encoded:pred('supported')
    premise='달은 암석질 천체이다. '*60
    result=service._diagnose_windows(premise,'달은 암석질 천체이다.',input_limit_result(1000))
    assert result['label']=='neutral' and result['confidence']==0 and result['requires_review']
    assert result['window_summary']['complete']
    assert result['window_summary']['decisive_labels']==['supported']
    assert all(row['token_count']<=512 for row in result['window_diagnostics'])


def test_long_hypothesis_is_not_split_or_inferred():
    service=NLIService()
    service._tokenizer=lambda p,h,**kw:{'input_ids':IDs(range(len(p)+len(h)+3))}
    service._device='cpu'
    service._infer_encoded=lambda _:pytest.fail('Long hypothesis cannot be inferred')
    result=service._diagnose_windows('짧은 근거','가'*600,input_limit_result(610))
    assert result['window_diagnostics']==[] and not result['window_summary']['complete']


def test_source_comparison_is_uncertain_when_whole_context_is_held():
    service=NLIService()
    service.predict=lambda *args:{**pred('neutral'),'requires_review':True}
    result=service.compare_sources('긴 근거','다른 근거')
    assert result['incomplete_comparison'] and result['directional_disagreement'] and not result['conflict']


def test_short_support_cannot_hide_another_long_context_requiring_review(monkeypatch):
    graph=VerificationGraph()
    claim='달은 암석질 천체이다.'
    short=Evidence(id='short',text=claim,source='시험 짧은 근거',score=1)
    long=Evidence(id='long',text=claim*100,source='시험 긴 근거',score=.9)
    monkeypatch.setattr(graph.nli,'predict',lambda p,h:pred('supported') if p==claim else input_limit_result(1000))
    try:
        result=graph._verify({'claims':[claim],'claim_evidence':{claim:[short.model_dump(),long.model_dump()]},'answer':claim})
        assert result['verdicts'][0]['label']=='neutral'
        assert result['verdicts'][0]['relation_checks'][1]['held']
    finally: graph.close()


def test_model_comparison_runner_does_not_silently_truncate():
    calls=[]
    def tokenizer(*a,**kw):
        calls.append(kw)
        return {'input_ids':IDs(range(513))}
    with pytest.raises(ValueError,match='512'):
        encode_pair(tokenizer,SimpleNamespace(config=SimpleNamespace(type_vocab_size=1)),'긴 원문','주장')
    assert calls[0]['truncation'] is False
