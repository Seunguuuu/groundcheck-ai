"""Advisory numeric/rank separation. Never clips sources or clears NLI holds."""
import re
from app.services.attribute_search import requested_axis
from app.services.evidence_trace import valid_input_snapshot

NUMBER=r'\d+(?:\.\d+)?(?:\s*[~–-]\s*\d+(?:\.\d+)?)?'
SPEED=re.compile(r'(?:시속\s*'+NUMBER+r'\s*(?:km(?:\s*/\s*h)?|㎞|킬로미터)|'+NUMBER+r'\s*(?:km\s*/\s*h|m\s*/\s*s))',re.I)


def source_dimension_audit(question,retrieval,research):
    axis=requested_axis(question)
    result={'method':'source-dimensions-v52','axis':axis[0] if axis else None,
        'status':'unassessed','pairs':[],'truth_judgment':False,'automatic_verified':False,
        'changes_completion_policy':False,
        'note':'순위 표현과 수치 표기를 분리한 검수 보조 정보입니다. 순위 합의·수치의 진실을 판정하지 않으며 원문 NLI·보류를 그대로 유지합니다.'}
    if not axis or axis[0]!='speed':return result
    seen=set()
    for row in [*retrieval,*research]:
        if not isinstance(row,dict) or not isinstance(row.get('comparisons'),list):continue
        for comparison in row['comparisons']:
            if not isinstance(comparison,dict):continue
            snapshot=comparison.get('input_snapshot')
            if not valid_input_snapshot(snapshot):continue
            identity=snapshot['input_sha256']
            if identity in seen:continue
            seen.add(identity)
            left,right=snapshot['premise'],snapshot['hypothesis']
            left_values=[m[0] for m in SPEED.finditer(left)]
            right_values=[m[0] for m in SPEED.finditer(right)]
            if not left_values or not right_values:continue
            cue=lambda text:bool(re.search(r'가장\s*빠른|가장\s*빠르|\bfastest\b',text,re.I))
            different={re.sub(r'\s+','',s).lower() for s in left_values}!={re.sub(r'\s+','',s).lower() for s in right_values}
            result['pairs'].append({'input_snapshot':dict(snapshot),
                'left_url':(comparison.get('left_evidence') or {}).get('source_url') if isinstance(comparison.get('left_evidence'),dict) else None,
                'right_url':(comparison.get('right_evidence') or {}).get('source_url') if isinstance(comparison.get('right_evidence'),dict) else None,
                'rank_cue_in_both':cue(left) and cue(right),
                'left_values':left_values,'right_values':right_values,
                'numeric_expressions_differ':different,'semantic_agreement':None,
                'measurement_conditions_verified':False,'raw_nli_preserved':True})
            if len(result['pairs'])>=6:break
        if len(result['pairs'])>=6:break
    result['status']='source_values_need_review' if any(p['numeric_expressions_differ'] for p in result['pairs']) else 'expressions_recorded' if result['pairs'] else 'no_comparable_values'
    return result
