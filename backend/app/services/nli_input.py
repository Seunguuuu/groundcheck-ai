"""Remove only unambiguous inline Markdown presentation, never semantic prose.

No translation, negation rewriting, sentence splitting or factual additions.
Each substitution records offsets in the text BEFORE that step.
"""
import re
from app.services.evidence_trace import input_snapshot


def plain_inline(text):
    value=text;steps=[]
    patterns=[('inline_link',r'\[([^\[\]\n]+)\]\((https://[^\s()]+)(?:\s+"[^"\n]*")?\)'),
              ('bold',r'(?<!\*)\*\*([^*\n]+)\*\*(?!\*)')]
    # Ambiguous escapes, code, images and HTML stay entirely untouched.
    if re.search(r'\\|`|!\[|<[^>]+>',text):return text,steps
    for kind,pattern in patterns:
        matches=list(re.finditer(pattern,value))
        if not matches:continue
        edits=[{'start':m.start(),'end':m.end(),'original':m[0],'replacement':m[1]} for m in matches]
        for edit in reversed(edits):
            value=value[:edit['start']]+edit['replacement']+value[edit['end']:]
        steps.append({'kind':kind,'edits':edits})
    return value,steps


def nli_inputs(premise,hypothesis):
    p,psteps=plain_inline(premise);h,hsteps=plain_inline(hypothesis)
    return p,h,{'method':'inline-markdown-only-v45','changed':p!=premise or h!=hypothesis,
        'original_input':input_snapshot(premise,hypothesis),'model_input':input_snapshot(p,h),
        'premise_steps':psteps,'hypothesis_steps':hsteps,
        'window_offset_basis':'model_input.premise',
        'semantic_rewrite':False,'original_model_prediction_available':False,
        'note':'표시용 링크·굵은 글씨만 제거한 실제 모델 입력입니다. 정규화 전 추론을 별도로 실행한 것은 아닙니다.'}
