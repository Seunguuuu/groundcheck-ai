import json
from pathlib import Path

import pytest

from app.services.source_comparison_scope import (
    append_bounded_source_comparison, compare_scoped_sources, source_comparison_budget_used,
)


ROOT = Path(__file__).resolve().parents[2]


def test_archived_night_rainbow_pair_is_not_a_neutral_or_conflict():
    path = ROOT/'test-results/final-v23-1-100-20261026/R069.json'
    record = json.loads(path.read_bytes())
    old = next(pair for row in record['result']['answer_coverage']['retrieval']
               for pair in row.get('comparisons',[]) if pair.get('conflict'))
    left,right = old['left_evidence'],old['right_evidence']
    result = compare_scoped_sources(record['question'],left,right,
        lambda *args:pytest.fail('Overlapping same-source text must not invoke NLI'))
    assert old['forward']['label']==old['reverse']['label']=='refuted'
    assert result['comparison_status']=='not_compared_same_source_overlap'
    assert not result['conflict'] and not result['nli_evaluated'] and not result['independent_sources']
    assert not {'label','forward','reverse'} & result.keys()


@pytest.mark.parametrize('same_url',[True,False])
def test_different_passages_can_still_raise_a_conflict(same_url):
    a={'text':'가람의 길이는 100미터로 측정되었다.','source_url':'https://example.org/a'}
    b={'text':'가람의 길이는 200미터로 측정되었다.','source_url':a['source_url'] if same_url else 'https://example.net/a'}
    calls=[]
    result=compare_scoped_sources('가람의 길이는 얼마인가요?',a,b,
        lambda p,h:calls.append((p,h)) or {'conflict':True})
    assert calls==[(a['text'],b['text'])] and result['conflict'] and result['nli_evaluated']


def test_identical_short_same_source_never_uses_the_conflict_budget():
    a={'text':'가람은 열 개이다.','source_url':'https://example.org/a'}
    result=compare_scoped_sources('개수는?',a,a,lambda *args:pytest.fail('duplicate'))
    rows=[]
    for _ in range(8):
        append_bounded_source_comparison(rows,result)
    assert len(rows)==2 and source_comparison_budget_used(rows)==0
    for _ in range(6):
        append_bounded_source_comparison(rows,{'nli_evaluated':True,'conflict':False})
    assert len(rows)==8 and source_comparison_budget_used(rows)==6
