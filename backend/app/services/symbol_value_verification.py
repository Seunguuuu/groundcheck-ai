"""Exact comparison for a single source-bound element symbol, not a fact table."""
from app.services.completion_policy import evidence_quality_reason, source_tier
from app.services.evidence_trace import input_snapshot
from app.services.question_semantics import element_symbol_evidence, element_symbol_spec


def _supported(prediction, *, minimum=.9):
    values=prediction.get('probabilities')
    confidence=prediction.get('confidence')
    return (prediction.get('label')=='supported' and type(confidence) in {int,float}
        and minimum<=confidence<=1 and isinstance(values,dict) and set(values)=={'supported','refuted','neutral'}
        and all(type(v) in {int,float} and 0<=v<=1 for v in values.values())
        and abs(sum(values.values())-1)<.02 and abs(values['supported']-confidence)<.001
        and not prediction.get('requires_review'))


def apply_symbol_value_confirmation(question, answer, verdicts, candidates, polarity, model):
    """Only repair the observed NLI single-token false agreement.

    The positive source-value claim still needs its real NLI support. Do not
    rewrite a source, manufacture a model score, or rescue a failed provider,
    generic source disagreement, alternate answer, or unsupported fact.
    """
    spec=element_symbol_spec(question)
    if (not spec or not model or polarity.get('status') not in {'conflict','predicate_scope_conflict','unconfirmed'}
            or polarity.get('proposed_answer') not in {'no','unconfirmed'} or len(verdicts)!=1 or len(candidates)>32):return polarity
    v=verdicts[0];source=v.get('evidence') or {}
    text=source.get('text') or '';url=source.get('source_url') or ''
    from app.services.tavily_search import classify_url
    classification=classify_url(url)
    if (v.get('verification_method')!='nli' or v.get('label')!='supported' or v.get('claim')!=answer.strip()
            or source_tier(source)<2 or not classification or classification[1] not in {'government','academic','encyclopedia'}
            or evidence_quality_reason(text,url,source.get('content_kind','body'))):return polarity
    original=element_symbol_evidence(spec,text)
    generated=element_symbol_evidence(spec,answer)
    if (not original or not generated or original['value']==spec['value'] or generated['value']!=original['value']):return polarity
    checks=v.get('comparison_items') or []
    if len(checks)>12:return polarity
    def identity(item):return (item.get('source_url'),item.get('text'))
    fact=next((row for row in checks if identity(row.get('evidence') or {})==identity(source) and _supported(row)),None)
    if not fact or any(row.get('label')=='refuted' and row.get('confidence',0)>=.8 for row in checks):return polarity
    for item in [*candidates,*[row.get('evidence') or {} for row in checks]]:
        other=element_symbol_evidence(spec,item.get('text') or '')
        if other and other['value']!=original['value']:return polarity
    rows=polarity.get('comparisons') or []
    # No unrelated model comparison or transport/processing error can be hidden
    # by the exact-value proof. Raw output must be the observed false agreement.
    if len(rows)!=1:return polarity
    row=rows[0];raw=row.get('raw_prediction') or {};snapshot=row.get('input_snapshot') or {}
    if (row.get('source_url')!=url or snapshot!=input_snapshot(text,polarity.get('proposition') or '')
            or raw.get('model')!=model or not _supported(raw,minimum=.8) or row.get('explicit_predicate_polarity_consistent') is not False):return polarity
    proof={'method':'exact-source-element-symbol-v86','question_value':spec['value'],'source_value':original['value'],
        'source_url':url,'source_fact':answer,'source_fact_nli_confidence':fact['confidence'],
        'original_nli_agreement_overruled':True,'truth_judgment':False,'additional_model_calls':0}
    return {**polarity,'direct_nli_audit':dict(polarity),'confirmation_method':proof['method'],'symbol_value_proof':proof,
        'status':'confirmed_relation','requires_review':False,'expected_relation':'refuted','verified_direct_answer':'no','lead':'아니요',
        'note':'원문에서 확인한 기호와 질문의 후보를 대소문자까지 대조했습니다. 기호를 명시한 답변의 NLI 지지와 원질문의 NLI 원시 결과는 별도로 보존했습니다.'}
