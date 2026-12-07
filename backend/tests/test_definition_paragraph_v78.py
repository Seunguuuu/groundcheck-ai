"""Offline original-paragraph recall; no taxonomy answers or paid requests."""
from copy import deepcopy
import json
from pathlib import Path
import pytest
from app.schemas import ExternalEvidence
from app.services.classification_relevance import subject_definition_context
from app.services.question_planning import validate_plan
from app.services.semantic_selection import select_passages

Q='가람은 누리류인가요?'
DEFINITION='가람(garam, 다른 표기: 마루)은 다온목에 속하는 장치의 총칭이다.'
PARAGRAPH=DEFINITION+' 여러 지역에 분포한다.'
URL='https://www.nasa.gov/fixture'
WEB='가람은 누리류와 연관된 장치입니다.'

def req():return validate_plan(Q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})[0]
def item(text,url=URL,kind='government'):
    return ExternalEvidence(title='가람',url=url,text=text,source_type=kind,score=.8)

def test_definition_with_following_sentence_reserves_whole_original_paragraph():
    assert subject_definition_context(Q,PARAGRAPH)
    inputs=[item(PARAGRAPH),item(WEB,'https://unknown.example.org/a','web')]
    before=deepcopy(inputs)
    rows,audit=select_passages(Q,req(),inputs,lambda q,r,s:[s.index(WEB)])
    assert {r.text for r in rows}=={PARAGRAPH,WEB}
    assert audit['retained_definition_ids'] and audit['definition_recall']['candidate_reserved']==1
    assert not audit['definition_retention_is_truth_judgment']
    assert inputs==before and DEFINITION not in [r.text for r in rows]

@pytest.mark.parametrize('tail',[
    '그러나 이 분류는 잘못된 설명이다.', '이 설명은 과거의 분류이다.',
    '다만 일부 문헌의 가정이다.', '분류는 철회되었다.',
    '이 설명은 추측이라고 한다.', '이 분류가 맞는가?',
])
def test_qualification_or_correction_is_not_promoted_to_definition_reserve(tail):
    assert not subject_definition_context(Q,DEFINITION+' '+tail)

@pytest.mark.parametrize('choice',[[],[999],None])
def test_failed_or_empty_selection_has_no_definition_bypass(choice):
    rows,audit=select_passages(Q,req(),[item(PARAGRAPH)],lambda *a:choice)
    assert not rows and audit['status'] in {'held','failed'}

def test_metadata_and_unknown_publisher_do_not_gain_typed_definition_reserve():
    inputs=[item(PARAGRAPH,'https://unknown.example.org/a','web'),
            item(PARAGRAPH).model_copy(update={'content_kind':'snippet'})]
    rows,audit=select_passages(Q,req(),inputs,lambda *a:[])
    assert not rows and audit['definition_recall']['candidate_reserved']==0

def test_actual_saved_candidate_is_recalled_without_new_inference():
    path=Path(__file__).resolve().parents[2]/'test-results/v77-new-two-20261109/N001.json'
    original=path.read_bytes();saved=json.loads(original)
    old=saved['result']['revision_history'][0]['answer_coverage']['retrieval'][0]
    requirement=saved['result']['answer_coverage']['question_plan']['intents'][0]
    # Saved candidate pool only; not the complete raw body or live pipeline.
    inputs=[item(r['text'],r['url'],'encyclopedia' if 'wikipedia.org' in r['url'] else 'web')
            for r in old['semantic_relevance']['candidate_manifest']]
    old_ids=old['semantic_relevance']['selected_ids']
    chosen_texts={old['semantic_relevance']['candidate_manifest'][i]['text'] for i in old_ids}
    rows,audit=select_passages(saved['question'],requirement,inputs,
        lambda q,r,s:[i for i,t in enumerate(s) if t in chosen_texts])
    assert any('wikipedia.org' in r.url and '총칭이다.' in r.text for r in rows)
    assert audit['retained_definition_ids'] and not audit['truth_judgment']
    assert path.read_bytes()==original
