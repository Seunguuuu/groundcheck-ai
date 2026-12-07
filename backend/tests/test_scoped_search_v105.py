from app.schemas import ExternalEvidence
from app.services.comparative_scope import pair_comparison_spec
from app.services.question_planning import exact_relation_plan
from app.services.search_quality import copied_passage_role
from app.services.semantic_selection import select_passages
from app.services.unit_conversion import unit_conversion_spec


PAIR='목성은 토성보다 지름이 작다.'
UNIT='1세제곱미터는 100리터이다.'


def evidence(text, url):
    return ExternalEvidence(title='자료',text=text,url=url,source_type='web',score=.8)


def test_page_windows_drop_news_and_wrong_property_but_keep_two_operands():
    table='| 비교 항목 | 목성 | 토성 |\n| --- | --- | --- |\n| 밀도 | 1 | 2 |'
    direct='토성은 목성보다 직경이 작습니다.'
    one='목성의 지름은 약 14만 km입니다.'
    both='목성의 지름은 지구의 약 11배이고 토성의 지름은 약 9배입니다.'
    items=[evidence(s,f'https://example.org/{i}') for i,s in enumerate([
        '추천 기사\n![[영상] 자동차 근황](/images/photo.jpg)',table,one,both,direct])]
    captured=[]
    _,audit=select_passages(PAIR,exact_relation_plan(PAIR)[0],items,
        lambda q,r,rows:captured.extend(rows) or [],require_literal_subject=False)
    assert captured==[direct,both,one]
    assert [r['search_scope_role'] for r in audit['candidate_manifest']]==['direct','same_scope','one_operand']
    assert audit['truth_judgment'] is False


def test_unit_table_requires_original_row_and_distinct_target_column():
    source='| 단위(From) | 리터 환산 | 미국 갤런 환산 |\n| --- | --- | --- |\n| 1 세제곱미터 | 1,000 | 264.2 |'
    spec=unit_conversion_spec(UNIT)
    assert copied_passage_role(None,spec,source)=='scoped_table'
    assert copied_passage_role(None,spec,source.replace('리터 환산','밀리리터 환산'))=='off_scope'
    assert copied_passage_role(None,spec,source.replace('1 세제곱미터','2 세제곱미터'))=='off_scope'
    _,audit=select_passages(UNIT,exact_relation_plan(UNIT)[0],[evidence(source,'https://example.org/table')],
        lambda q,r,rows:[0],require_literal_subject=False)
    assert audit['candidate_manifest'][0]['text']==source and audit['table_nli_auto_confirm'] is False


def test_both_operands_in_table_headers_do_not_reserve_unrelated_rows():
    pair=pair_comparison_spec(PAIR)
    table='| 비교 항목 | 목성 | 토성 |\n| --- | --- | --- |\n| 적도 지름 (km) | 142000 | 120000 |'
    assert copied_passage_role(pair,None,table)=='scoped_table'
    assert copied_passage_role(pair,None,table.replace('적도 지름','밀도'))=='off_scope'
