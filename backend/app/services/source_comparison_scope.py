"""Question-bound current/history alignment before source-source NLI.

Raw contiguous source windows only. Unaligned history is NOT proof of source
conflict or agreement. Claim NLI and original-question checks stay independent.
"""
import re
from app.services.nli_input import plain_inline
from app.services.evidence_trace import input_snapshot
from app.services.classification_relevance import classification_terms
from app.services.classification_admission import classification_admission
from app.services.membership_context import source_sentences,TEMPORAL
from app.services.definition_context import BLOCK
from app.services.comparative_scope import comparative_spec, comparative_source
from app.services.search_availability import overlapping_same_source
from app.services.event_comparison_scope import distinct_date_events


_SKIPPED={'not_compared_same_source_overlap','not_compared_distinct_events','not_compared_alternative_cause'}


def append_bounded_source_comparison(rows, row):
    """At most two duplicate audit examples, separate from comparison slots."""
    status=row.get('comparison_status')
    if status in _SKIPPED:
        if sum(item.get('comparison_status') == status for item in rows) >= 2:
            return
    rows.append(row)


def source_comparison_budget_used(rows):
    return sum(row.get('comparison_status') not in _SKIPPED for row in rows)


def _current_window(question,text):
    plain,steps=plain_inline(text)
    # Avoid inventing a raw offset map for complicated Markdown. A formatting
    # hold may be revisited, but must not masquerade as a verbatim excerpt.
    if plain!=text:return None
    historical=bool(TEMPORAL.search(plain))
    if BLOCK.search(plain):return None
    if re.search(r'이\s*(?:분류|설명|정의).{0,40}(?:사실이\s*아니|정확하지|철회|잘못)',plain):return None
    sentences=source_sentences(plain)
    if len(sentences)>12 or len(plain)>2400:return None
    windows=[]
    for span in sentences:
        value=span[0];prefix=re.match(r'\s*(?:현재|지금|오늘날)(?:에는|는|도)?\s+',value)
        if historical and not prefix:continue
        if TEMPORAL.search(value):continue
        analysis=value[prefix.end():] if prefix else value
        admission=classification_admission(question,analysis)
        if not admission or not admission['confirmation_eligible']:continue
        # Only explicit current proposition binding, not an LLM selection or
        # another class's observation-only description, licenses this window.
        start=span.start()+len(value)-len(value.lstrip());end=span.end()-len(value)+len(value.rstrip())
        windows.append({'text':plain[start:end],'start':start,'end':end,'polarity':admission['polarity'],
                'current_explicit':bool(prefix),'offset_basis':'original_source_text'})
    # Do not cherry-pick one sentence from an ambiguous or self-opposing source.
    return windows[0] if len(windows)==1 else None


def source_comparison_plan(question,left,right):
    audit={'method':'question-source-scope-v68','action':'legacy_comparison',
           'truth_judgment':False,'agreement_assessed':False,'raw_prediction_rewritten':False}
    if event_scope:=distinct_date_events(question,left['text'],right['text']):return event_scope
    from app.services.causal_scope import proposed_cause,causal_evidence_role
    if causal:=proposed_cause(question):
        roles=[causal_evidence_role(causal,item['text']) for item in (left,right)]
        if 'other_cause_explanation' in roles and 'opposing_causal_statements' not in roles:
            return {**audit,'method':'source-cause-scope-v135','action':'alternative_cause_separated','roles':roles}
    spec=comparative_spec(question)
    if spec:
        a=comparative_source(spec,left['text']);b=comparative_source(spec,right['text'])
        if a and b and a['direction']==b['direction']:
            return dict(audit,method='question-source-comparative-v94',
                action='parallel_comparative_context',reason='same_direction_parent_scope_not_equivalence',
                property=spec['property'],left_window=a,right_window=b)
    if not classification_terms(question):return audit
    a,b=left['text'],right['text']
    if not (TEMPORAL.search(a) or TEMPORAL.search(b)):return audit
    left_window=_current_window(question,a);right_window=_current_window(question,b)
    if left_window and right_window:
        return dict(audit,action='aligned_current_windows',left_window=left_window,right_window=right_window,
                    reason='same_requested_class_current_propositions')
    return dict(audit,action='scope_hold',reason='historical_and_current_classification_not_aligned',
                left_has_history=bool(TEMPORAL.search(a)),right_has_history=bool(TEMPORAL.search(b)))


def compare_scoped_sources(question,left,right,compare):
    if overlapping_same_source(left,right):
        return {'comparison_status':'not_compared_same_source_overlap','nli_evaluated':False,
            'conflict':False,'scope_uncertain':False,'directional_disagreement':False,
            'incomplete_comparison':False,'independent_sources':False,
            'note':'같은 출처의 중첩 구간: NLI를 실행하지 않았으며 지지·중립·모순 또는 독립 근거로 세지 않습니다.'}
    scope=source_comparison_plan(question,left,right)
    if scope['action']=='distinct_dated_events':
        return {'scope_alignment':scope,'comparison_status':'not_compared_distinct_events','nli_evaluated':False,
                'conflict':False,'scope_uncertain':False,'directional_disagreement':False,'incomplete_comparison':False,
                'note':'두 원문은 질문에서 요청한 사건을 함께 다루지 않습니다. 배경 사건의 연도 차이는 따로 기록하며 질문 답변을 막지 않습니다.'}
    if scope['action']=='alternative_cause_separated':
        return {'scope_alignment':scope,'comparison_status':'not_compared_alternative_cause','nli_evaluated':False,
                'conflict':False,'scope_uncertain':False,'directional_disagreement':False,'incomplete_comparison':False,
                'note':'다른 원인 설명을 원래 원인 주장과 모순되는 근거로 세지 않았습니다.'}
    if scope['action']=='scope_hold':
        return {'scope_alignment':scope,'comparison_status':'not_compared_scope_hold',
            'nli_evaluated':False,
            'conflict':False,'scope_uncertain':True,'directional_disagreement':False,
            'incomplete_comparison':False,
            'note':'현재 분류와 과거 설명의 비교 범위를 연결하지 못했습니다. NLI 미실행이며 일치·모순·중립 판정이 아닙니다.'}
    a,b=left['text'],right['text']
    if scope['action']=='aligned_current_windows':
        a,b=scope['left_window']['text'],scope['right_window']['text']
    result=compare(a,b)
    extra={'scope_alignment':scope,'scope_uncertain':False,'nli_evaluated':True}
    if scope['action']=='parallel_comparative_context' and result.get('conflict') and not result.get('incomplete_comparison'):
        # Parallel explicit direction defeats an unconditional source-conflict
        # stop, not the need for a review. Keep the actual model labels intact.
        extra.update(conflict=False,raw_nli_conflict=True,scope_uncertain=True,
            comparison_status='comparative_model_conflict_needs_review',
            note='두 원문이 같은 비교 방향을 명시했지만 모델은 모순으로 분류했습니다. 답변 생성을 막지 않고, 자동 확정은 보류합니다.')
    if scope['action']=='aligned_current_windows':
        extra.update(input_snapshot=input_snapshot(a,b),
            parent_input_snapshot=input_snapshot(left['text'],right['text']))
    return {**result,**extra}
