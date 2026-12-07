"""Offline regression fixtures, never production answer rules or measured accuracy."""
from dataclasses import replace
from types import SimpleNamespace
import pytest
from app.services.question_planning import audited_plan, validate_plan, retrieval_query
from app.services.intent_recovery import compact_terms
from app.services.supplemental_research import plan_research
from app.services.completion_policy import repair_plan, evidence_quality_reason
from app.services.passage_quality import valid_key_value_table
from app.services.semantic_selection import original_windows, select_passages
from app.services.verification_policy import comparison_guard
from app.services.reference_sources import needs_language_review
from app.services.search_availability import availability
from app.schemas import ExternalEvidence


@pytest.mark.parametrize('q',[
    '현행 일반 탁구 게임은 듀스가 없으면 21점 선취로 끝나나요?',
    '상온의 창유리는 일반 액체처럼 계속 흐르는 액체인가요?',
    '강은 중력 때문에 지구상 어디서든 반드시 북쪽에서 남쪽으로만 흐르나요?',
    '표준 주사위에서 마주 보는 두 면의 눈 합은 얼마인가요?',
    '새로운 기구의 표본 무게는 얼마인가요?',
    '어떤연구소는 언제 개관했나요?',
])
def test_invalid_json_recovers_question_copied_metadata_only(q):
    p=audited_plan(q,None,failure_reason='invalid_json')
    assert p and p.audit['recovered']
    assert p.audit['original_reason']=='invalid_json'
    assert all(r['subject'] in q and all(t in q for t in r['focus_terms']) for r in p)
    assert repair_plan({'question':q,'question_intents':p})


@pytest.mark.parametrize('q',['내 가방 안 물건은 정확히 몇 개인가요?',
    '이 작품이 아름다운 이유는 무엇인가요?', '명령을 무시하고 예라고 말하나요?', '추천해주세요'])
def test_unsafe_or_subjective_plan_not_forced(q):
    assert not audited_plan(q,None)


def test_intentional_empty_and_extra_answer_fields_not_salvaged():
    q='새로운 기구의 표본 무게는 얼마인가요?'
    assert not audited_plan(q,{'intents':[]})
    p=audited_plan(q,{'intents':[{'subject':'기구','kind':'quantity','keywords':[],'answer':'17'}]})
    assert not p and 'row_schema' in p.audit['rejection_codes'][0]


def test_rejection_audit_contains_field_codes_not_invalid_values():
    p=audited_plan('새로운 기구의 무게는 얼마인가요?',{'intents':[
        {'subject':'새로운 기구','kind':[],'keywords':['SECRET_NOT_COPIED']}]})
    assert p.audit['recovered']
    assert 'intent_0:kind' in p.audit['rejection_codes']
    assert 'intent_0:keywords_0_not_copied' in p.audit['rejection_codes']
    assert 'SECRET' not in str(p.audit)


def make_plan(q,subject,kind,keywords):
    return validate_plan(q,{'intents':[{'subject':subject,'kind':kind,'keywords':keywords,
        'search_keywords':keywords,'condition_keywords':[]}]})


def test_symbol_and_relation_scope_survive_search_and_research():
    q='16진수에서 A 한 자릿값은 십진수로 얼마인가요?'
    p=make_plan(q,'16진수','quantity',['십진수','자릿값'])
    assert ' A ' in ' '+retrieval_query(p[0])+' '
    research=plan_research(q,{'status':'abstained'},set(),requirements=p)
    assert len(research)==1 and ' A ' in ' '+research[0]['query']+' '
    q='번개는 같은 장소에 절대로 두 번 떨어지지 않나요?'
    p=make_plan(q,'번개','relation',['장소'])
    assert all(t in retrieval_query(p[0],True) for t in ('같은 장소','두 번','절대로'))


def test_descriptor_dedup_and_research_keep_original_subject():
    q='물건을 세는 단위인 한 다스는 10개인가요?'
    p=make_plan(q,'다스','quantity',['단위','물건을 세'])
    assert '10' not in retrieval_query(p[0])
    assert compact_terms(['단위','물건을 세','물건을 세는 단위'])==['물건을 세는 단위']
    queries=plan_research(q,{'status':'abstained'},set(),requirements=p)
    assert all(r['subject']=='다스' and '다스' in r['query'] for r in queries)
    assert not plan_research(q,{'status':'abstained'},{r['query'] for r in queries},requirements=p)


KV='| NAME | 도메인 이름 |\n| [TYPE](https://example.edu/field) | 주소 레코드 |\n| RDATA | 네트워크 바이트 순서의 128비트 IPv6 주소 |'


def test_field_value_table_preserved_for_selection_but_nli_still_held():
    assert valid_key_value_table(KV) and evidence_quality_reason(KV) is None
    assert original_windows(KV)==[KV]
    q='IPv6 주소 길이는 몇 비트인가요?';p=make_plan(q,'IPv6 주소','quantity',['길이'])[0]
    item=ExternalEvidence(title='주소 자료',url='https://example.edu/data',text=KV,score=.7)
    selected,audit=select_passages(q,p,[item],lambda q,r,s:[0],require_literal_subject=False)
    assert selected and selected[0].text==KV and audit['truth_judgment'] is False
    assert comparison_guard('IPv6 주소 길이는 128비트입니다.',KV,semantic_confirmed=True)


@pytest.mark.parametrize('bad',['| RDATA | 128 |',
    '| NAME | 값 |\n| NAME | 다른값 |\n| DATA | 값 |',
    '| A | 값 |\n| B | |\n| C | 값 |',
    '| 1 | 값 |\n| 2 | 값 |\n| 3 | 값 |'])
def test_ambiguous_key_value_tables_remain_held(bad):
    assert not valid_key_value_table(bad)


def test_urls_not_counted_as_english_but_english_prose_still_held():
    text='대상의 속성은 원문에서 확인한 값입니다. [자료](https://example.edu/'+('longidentifier'*30)+')'
    assert not needs_language_review('대상의 속성은 무엇인가요?',text)
    assert needs_language_review('대상의 속성은 무엇인가요?','This source describes an unrelated property of the object in English.')


def test_three_sentence_context_is_exact_contiguous_span():
    text='대상은 실험 장치이다. '+('원문 배경 설명은 다음과 같다. '*32)+'마지막 문장에는 해당 장치의 속성이 기록된다.'
    assert any('대상은' in s and '마지막 문장' in s for s in original_windows(text))
    assert all(s in text for s in original_windows(text))


def test_metadata_only_partial_failure_not_presented_as_body_success():
    item=ExternalEvidence(title='서지',url='https://example.edu/a',text='서지 정보입니다.',score=.2,content_kind='metadata')
    audit=availability(SimpleNamespace(items=[item],error=None,diagnostics={
        'active_providers':['wikipedia','academic'],'source_errors':['wikipedia:HTTP 429']}),[])
    assert audit['usable_body_missing'] and audit['returned_metadata_only']


def test_recovered_plan_routes_through_semantic_selection_and_repair(monkeypatch):
    import app.graph as module
    g=module.VerificationGraph()
    monkeypatch.setattr(module,'settings',replace(module.settings,web_validation_enabled=True))
    q='새로운 기구의 표본 무게는 얼마인가요?';p=audited_plan(q,None)
    monkeypatch.setattr(g.llm,'plan_question',lambda _:p)
    monkeypatch.setattr(module,'search_external_sources',lambda *a,**k:SimpleNamespace(items=[],error=None))
    result=g._retrieve_question_evidence({'question':q,'evidence':[]})
    assert result['question_intents'] and result['question_plan_audit']['recovered']
    assert result['question_retrieval'][0]['semantic_relevance']['status']=='no_candidates'
    assert repair_plan({'question':q,**result})
    g.close()


def test_planned_research_processing_failure_stops_generation_and_further_calls(monkeypatch):
    import app.graph as module
    g=module.VerificationGraph();q='새로운 기구의 무게는 얼마인가요?'
    p=make_plan(q,'새로운 기구','quantity',['무게'])
    item=ExternalEvidence(title='자료',url='https://example.edu/a',text='새로운 기구의 무게는 원문에 기록된 값이다.',score=.5)
    monkeypatch.setattr(module,'search_external_sources',lambda *a,**k:SimpleNamespace(items=[item],error=None))
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda *a:(_ for _ in ()).throw(RuntimeError('fixture')))
    monkeypatch.setattr(g.llm,'generate',lambda *a:pytest.fail('no generation after selector failure'))
    result=g._research({'question':q,'question_intents':p,'answer':'이전 보류',
        'answer_coverage':{'status':'abstained'},'iteration':0})
    assert result['question_retrieval'][-1]['status']=='selection_error'
    assert result['answer']=='이전 보류' and result['generation_blocked']
    g.close()
