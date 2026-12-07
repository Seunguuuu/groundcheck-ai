"""Offline bounded recall, not a live evaluation or truth guarantee."""
from copy import deepcopy
from pathlib import Path
import json
import pytest
from app.schemas import ExternalEvidence
from app.services.semantic_selection import select_passages
from app.services.question_planning import validate_plan
from app.services.classification_relevance import subject_definition_text
from app.services.tavily_search import parse_bodies

Q='가람은 누리인가요?'
FACT='가람은 다온 가운데 마루에 속하는 장치의 총칭이다.'
URL='https://www.nasa.gov/fixture'


def req():return validate_plan(Q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})[0]


def item(text,url=URL,kind='government'):
    return ExternalEvidence(title='가람 설명',url=url,text=text,source_type=kind,score=.8)


def body():
    return '\n\n'.join(['가람 관련 정보를 소개하는 독립적인 원문이며 다양한 내용을 설명합니다.']*2+
        [f'가람과 누리는 구역 {i}의 이동 속도와 무게에 관한 서로 다른 기록에 등장합니다.' for i in range(35)]+
        [FACT])


def test_body_definition_survives_top_passage_budget_without_extra_requests():
    raw=body();trace=[];payload={'results':[{'url':URL,'raw_content':raw}]};before=deepcopy(payload)
    rows=parse_bodies(payload,{URL:{'title':'가람 분류'}},'"가람" 누리 정의 분류 설명 본문',1,diagnostics=trace)
    assert FACT in [r.text for r in rows] and len(rows)<=10
    assert all(r.text in raw for r in rows) and payload==before
    assert trace[0]['definition_windows_found']==1 and trace[0]['definition_windows_reserved']==1
    assert trace[0]['returned_passages']==len(rows) and not trace[0]['truth_judgment']


@pytest.mark.parametrize('text',[
    '만약 가람은 다온 계열의 장치이다.', '가람은 다온 계열이라고 추정합니다.',
    '다른가람은 다온 계열의 장치이다.', '가람은 다온 계열의 장치인가요?',
    '가람은 다온 계열이다. 그러나 상황에 따라 달라집니다.',
])
def test_non_definition_context_is_not_reserved(text):
    assert not subject_definition_text('가람',text)


def test_candidate_budget_reserves_definition_before_nested_topic_windows():
    many=[item(f'가람과 누리는 구역 {i}에서 다양한 움직임을 보인다는 기록이 있습니다.') for i in range(60)]
    many.append(item(FACT));before=deepcopy(many);seen=[]
    def choose(q,r,spans):seen.extend(spans);return [spans.index(FACT)]
    selected,audit=select_passages(Q,req(),many,choose)
    assert len(seen)==24 and FACT in seen and selected[0].text==FACT
    assert audit['definition_recall']['candidate_reserved']==1
    trace=next(w for w in audit['definition_recall']['windows'] if w['text']==FACT)
    assert trace['in_candidate_budget'] and trace['selected_for_verification']
    assert not audit['definition_recall']['changes_completion_policy'] and many==before


def test_web_only_choice_retains_reserved_definition_but_not_as_question_answer():
    web='가람은 누리보다 이동 속도가 빠른 것으로 알려져 있습니다.'
    rows=[item(web,'https://unknown.example.org/a','web')]+[
        item(f'가람과 누리는 영역 {i}에 대한 동작 설명에 등장합니다.') for i in range(40)]+[item(FACT)]
    selected,audit=select_passages(Q,req(),rows,lambda q,r,s:[s.index(web)])
    assert {r.text for r in selected}=={FACT,web}
    assert audit['retained_definition_ids'] and audit['definition_recall']['selected']==1
    assert not audit['truth_judgment'] and not audit['definition_retention_is_truth_judgment']


@pytest.mark.parametrize('mode',['held','failed','invalid'])
def test_no_definition_bypass_on_empty_or_failed_selector(mode):
    def selector(*args):
        if mode=='failed':raise RuntimeError('private provider payload')
        return [] if mode=='held' else [900]
    rows,audit=select_passages(Q,req(),[item(FACT)],selector)
    assert not rows and audit['definition_recall']['selected']==0
    assert audit['status']==('held' if mode=='held' else 'failed')
    assert 'private provider payload' not in str(audit)


def test_untyped_and_metadata_definitions_cannot_claim_reserved_slots():
    rows=[item(FACT,'https://unknown.example.org/a','web'),
        item(FACT).model_copy(update={'content_kind':'snippet'})]
    _,audit=select_passages(Q,req(),rows,lambda *args:[])
    assert audit['definition_recall']['candidate_reserved']==0


def test_definitions_from_more_pages_stay_bounded_and_keep_counterevidence():
    rows=[item(FACT,URL+str(i)) for i in range(30)]
    negative='가람은 누리가 아닙니다.';rows.insert(0,item(negative))
    selected,audit=select_passages(Q,req(),rows,lambda q,r,s:[s.index(negative)])
    assert negative in [r.text for r in selected] and audit['candidates']==24
    assert audit['definition_recall']['candidate_reserved']==2


def test_reconstructed_archived_context_is_available_without_rewriting_historical_results():
    root=Path(__file__).resolve().parents[2]
    a=root/'test-results/v57-retest-two-20261107/N001.json'
    b=root/'test-results/v58-retest-two-20261107/N001.json'
    raw_a=a.read_bytes();raw_b=b.read_bytes();old=json.loads(raw_a);failed=json.loads(raw_b)
    # Reconstructed mixture: NOT the full raw v58 retrieval pool or a new live result.
    definition=old['result']['verdicts'][0]['evidence']['text']
    candidate_rows=failed['result']['revision_history'][-1]['answer_coverage']['supplemental_research'][0]['semantic_relevance']['candidate_manifest']
    inputs=[item(x['text'],x['url'],'academic' if 'encykorea' in x['url'] else 'web') for x in candidate_rows]
    inputs.append(item(definition,'https://encykorea.aks.ac.kr/Article/E0021204','academic'))
    q=old['question'];r=old['result']['answer_coverage']['question_plan']['intents'][0]
    chosen=[]
    def selector(q,r,spans):chosen.extend(spans);return [spans.index(definition)]
    result,audit=select_passages(q,r,inputs,selector,require_literal_subject=False)
    assert definition in chosen and any(x.text==definition for x in result)
    assert audit['definition_recall']['selected']>=1
    assert a.read_bytes()==raw_a and b.read_bytes()==raw_b


def test_parse_then_select_can_pass_exact_definition_with_both_budgets_unchanged():
    raw=body();rows=parse_bodies({'results':[{'url':URL,'raw_content':raw}]},
        {URL:{'title':'가람'}},'"가람" 누리 정의 분류 설명 본문',1)
    selected,audit=select_passages(Q,req(),rows,lambda q,r,s:[s.index(FACT)])
    assert FACT in [r.text for r in selected] and audit['candidate_budget']==24 and len(rows)<=10


def test_parser_does_not_split_off_definition_from_following_caveat_for_reserve():
    raw=FACT+' 그러나 이 분류는 임시 명칭에 한정되며 공식 분류는 아니다.'
    trace=[]
    rows=parse_bodies({'results':[{'url':URL,'raw_content':raw}]},
        {URL:{'title':'가람'}},'"가람" 누리 정의 분류 설명 본문',1,diagnostics=trace)
    assert trace[0]['definition_windows_reserved']==0
    assert FACT not in [r.text for r in rows] and all(r.text==raw for r in rows)
