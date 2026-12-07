import json
from pathlib import Path

import pytest

from app.services.question_semantics import element_symbol_evidence, element_symbol_spec

ROOT=Path(__file__).resolve().parents[2]


@pytest.mark.parametrize('case,expected', [('N004','Ag'),('N005','Au')])
def test_archived_definitions_supply_literal_source_value(case,expected):
    path=ROOT/'test-results/v86-new-four-20261111'/f'{case}.json'
    if not path.exists():pytest.skip('Archived development run not present')
    data=json.loads(path.read_bytes())['result']
    row=element_symbol_evidence(element_symbol_spec(data['question']),data['verdicts'][0]['evidence']['text'])
    assert row['value']==expected and row['truth_judgment'] is False


@pytest.mark.parametrize('text',[
    '가람은 원소기호 Ab로서 누리족에 속하는 청색의 금속이다.',
    '가람(假藍, 영어: Garam) 또는 누리(樓理)는 화학 원소로 기호는 Ab, 원자 번호는 21이다.',
    '가람(영어: Garam)은 화학 원소로, 기호는 Ab이며, 원자 번호는 21이다.',
])
def test_single_unqualified_definition_is_read_without_changing_nli_premise(text):
    spec=element_symbol_spec('가람의 원소 기호는 A인가요?')
    assert element_symbol_evidence(spec,text)['required_nli_label']=='refuted'


@pytest.mark.parametrize('text',[
    '가람 또는 누리는 화학 원소로 기호는 Ab, 원자 번호는 21이다.',
    '가람(가상)은 원소기호 Ab로서 누리족에 속하는 금속이다.',
    '다온은 원소기호 Ab로서 가람에 속하는 청색의 금속이다.',
    '가람은 원소기호 Ab로서 누리족에 속하는 청색의 금속이다. 실제 기호는 A이다.',
    '가람은 원소기호 Ab로서 누리족에 속하는 청색의 금속이라는 주장이다.',
    '가람-21은 원소기호 Ab로서 누리족에 속하는 청색의 금속이다.',
])
def test_bounded_form_excludes_wrong_entity_unbound_alias_or_qualification(text):
    assert element_symbol_evidence(element_symbol_spec('가람의 원소 기호는 A인가요?'),text) is None
