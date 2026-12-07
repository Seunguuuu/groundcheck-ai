import json
import re
from copy import deepcopy

import pytest

from scripts.paired_answer_review import MARKER, freeze, score, sheet


def demo(tmp_path):
    for i,(a,b) in enumerate([('예전 주장','새 주장'),('같은 답','같은 답'),('모순 주장','안내만')],1):
        key=f'R{i:03}';q=f'질문 {i}'
        row={'id':key,'question':q,'result':{'question':q,'initial_answer':a,'answer':b,
            'pipeline_version':'v1','status':'completed','completion_kind':'automatic_verified','verdicts':[
                {'evidence':{'text':'근거 자료','source_url':'https://example.org/source'},'label':'supported'}]}}
        (tmp_path/(key+'.json')).write_text(json.dumps(row),encoding='utf-8')
    return freeze(tmp_path,2)


def label_sheet(plan,labels):
    rows=iter(labels)
    def replace(_):
        a,b=next(rows)
        return f'- 판정: 왼쪽=[{a}]; 오른쪽=[{b}]'
    return MARKER.sub(replace,sheet(plan))


def test_frozen_sheet_hides_stage_and_model_data_and_counts_no_label_as_unmeasured(tmp_path):
    plan=demo(tmp_path);review=sheet(plan)
    assert plan==freeze(tmp_path,2) and plan['strata_counts']=={'changed':2,'unchanged':1}
    assert not re.search('automatic_verified|supported|v1|R00[1-3]',review)
    assert score(plan,review)['contradicted_draft_corrected'] is None


@pytest.mark.parametrize('after,corrected,suppressed',[('지지',1,0),('사실없음',0,1)])
def test_score_separates_correction_from_removal_and_uses_stage_mapping(tmp_path,after,corrected,suppressed):
    plan=demo(tmp_path)
    rows=[('지지','지지') if r['draft']==r['final'] else
        ('모순',after) if r['left_stage']=='draft' else (after,'모순') for r in plan['rows']]
    result=score(plan,label_sheet(plan,rows))
    assert result['scored_pairs']==2
    assert result['contradicted_draft_corrected']==corrected and result['contradicted_draft_suppressed_not_corrected']==suppressed


def test_tamper_is_detected_and_identical_conflicts_are_excluded(tmp_path):
    plan=demo(tmp_path)
    rows=[('지지','모순') if r['draft']==r['final'] else ('미검수','검수불가') for r in plan['rows']]
    review=label_sheet(plan,rows)
    result=score(plan,review)
    assert len(result['inconsistent_identical_controls'])==1 and result['scored_pairs']==0
    with pytest.raises(ValueError):score(plan,review.replace('근거 자료','변경된 자료'))
    other=deepcopy(plan);other['rows'][0]['left_stage']='changed'
    with pytest.raises(ValueError):score(other,review)
