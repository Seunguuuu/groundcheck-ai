"""Synthetic and cached-text regression, never paid provider/model calls."""
import json
from dataclasses import replace
import pytest
from app.schemas import ExternalEvidence,Evidence
from app.services.passage_quality import content_runs,navigation_only,valid_markdown_table
from app.services.retrieval import split_passages
from app.services.completion_policy import evidence_quality_reason,source_tier
from app.services.semantic_selection import original_windows,select_passages
from app.services.question_planning import validate_plan,retrieval_query
from app.services.verification_policy import comparison_guard
from app.services.reference_sources import needs_language_review,TextBlocks
from app.services.llm import LLMService,clean_generated_answer
import app.services.tavily_search as tavily


def requirement(q='가상대상은 몇 개인가요?',subject='가상대상',kind='quantity'):
    return validate_plan(q,{'intents':[{'subject':subject,'kind':kind,'keywords':[]}]})[0]


@pytest.mark.parametrize('ui',['메뉴 바로가기','본문 바로가기','Skip to main content',
    '[본문 바로가기](#main)','로그인','공유하기','홈 | 뉴스 | 공지사항',
    '[홈](/) > [소개](/about)','© 2026 Example. All rights reserved.'])
def test_ui_is_not_evidence_or_an_answer(ui):
    assert navigation_only(ui)
    assert content_runs(ui)==[]
    assert evidence_quality_reason(ui)
    assert '답변을 생성하지 않았습니다' in clean_generated_answer(ui)


def test_contiguous_body_spans_survive_ui_without_cross_gap_joining():
    a='가상대상은 합성 실험의 표본입니다.';b='가상대상의 표본 개수는 17개입니다.'
    text=f'메뉴 바로가기 본문 바로가기 {a}\n공유하기\n{b}\n개인정보 처리방침'
    runs=content_runs(text)
    assert runs==[a,b] and all(s in text for s in runs)
    assert split_passages(text)==[a,b]
    captured=[]
    selected,_=select_passages('가상대상은 몇 개인가요?',requirement(),[
        ExternalEvidence(title='본문',url='https://example.org',text=text,score=.6)],
        lambda q,r,spans:captured.extend(spans) or [0])
    assert selected and all(s in text and '바로가기' not in s and '공유하기' not in s for s in captured)


def test_large_menu_cluster_is_not_kept_as_fact_context():
    body='가상생물은 연구 자료에서 베타형 생물로 분류됩니다.'
    text='가상연구센터\n패밀리 사이트\n대표포털\n문화관광\n도서관\n학습센터\n모바일 검색 모바일 메뉴열기\n메뉴 닫기\n가상생물\n'+body
    assert content_runs(text)==['가상생물\n'+body]
    assert all(s in text for s in content_runs(text))
    # A genuine subject list has no UI anchor: no menu guess from noun density alone.
    facts='표본 종류\n가상생물\n베타형\n감마형\n델타형\n'+body
    assert content_runs(facts)==[facts]


@pytest.mark.parametrize('text',['검색 알고리즘은 자료를 찾는 절차입니다.',
    '세포는 유전 정보를 공유한다.','로그인 기능은 인증을 수행하는 절차입니다.',
    '메뉴라는 단어의 뜻을 설명하는 본문입니다.'])
def test_ui_words_in_real_prose_are_not_erased(text):
    assert not navigation_only(text) and content_runs(text)==[text]
    assert clean_generated_answer(text)==text


def test_html_roles_and_wrappers_do_not_supply_menu_items():
    p=TextBlocks()
    p.feed('<div role="navigation"><p>메뉴 항목만 반복하는 긴 가상 웹페이지 안내 문구입니다.</p></div>'
        '<div class="share-tools"><p>공유 기능에 관한 긴 가상 소셜 링크 설명 문구입니다.</p></div>'
        '<main><p>가상대상은 실제로 관측한 실험 자료에서 표본의 개수가 17개로 기록되어 있습니다.</p></main>')
    assert len(p.blocks)==1 and '17개' in p.blocks[0]


TABLE='| 대상 | 표본 개수 |\n| --- | --- |\n| 가상대상 | 17개 |\n| 다른대상 | 23개 |'


def test_table_headers_and_rows_remain_one_verbatim_input():
    assert valid_markdown_table(TABLE) and evidence_quality_reason(TABLE) is None
    assert original_windows(TABLE)==[TABLE]
    assert split_passages(TABLE,chunk_size=25)==[TABLE]
    assert comparison_guard('가상대상은 몇 개인가요?',TABLE,for_semantic_selection=True) is None
    assert comparison_guard('가상대상의 표본은 17개이다.',TABLE,semantic_confirmed=True)
    seen=[]
    selected,_=select_passages('가상대상은 몇 개인가요?',requirement(),[
        ExternalEvidence(title='표본 표',url='https://example.edu/data',text=TABLE,score=.8)],
        lambda q,r,spans:seen.extend(spans) or [0])
    assert seen==[TABLE] and selected[0].text==TABLE


def test_table_relevance_never_bypasses_the_nli_hold(monkeypatch):
    from app.graph import VerificationGraph
    g=VerificationGraph();claim='가상대상의 표본 개수는 17개입니다.'
    monkeypatch.setattr(g.nli,'predict',lambda *a:pytest.fail('unvalidated table auto-NLI'))
    monkeypatch.setattr(g.llm,'_invoke',lambda *a,**kw:pytest.fail('no paid LLM calls'))
    evidence=Evidence(id='e',source='합성 표',text=TABLE,score=.9,source_type='academic',source_url='https://example.edu/data')
    try:
        result=g._verify({'question':'가상대상의 표본 개수는 몇 개인가요?','answer':claim,
            'claims':[claim],'claim_evidence':{claim:[evidence.model_dump()]},'iteration':0,
            'semantic_claim_evidence':{claim:['e']}})
        assert result['verdicts'][0]['label']=='neutral'
        assert result['verdicts'][0]['verification_method']=='insufficient_evidence'
    finally:g.close()


@pytest.mark.parametrize('table',['| 가상대상 | 17개 |',
    '<table><tr><th>대상</th><th>개수</th></tr><tr><td>가상대상</td><td>17개</td></tr></table>',
    '| 대상 | 개수 |\n| --- | --- |\n| 가상대상 | 17개 | 여분 열 |',
    '| 1 | 2 |\n| --- | --- |\n| 가상대상 | 17개 |',
    '| 대상 | 개수 |\n| --- | --- |\n| 가상대상 | |',
    '| 대상 | 개수 |\n| --- | --- |\n| <td colspan="2">값</td> | 17개 |'])
def test_ambiguous_tables_never_reach_selector(table):
    assert not valid_markdown_table(table) and evidence_quality_reason(table)
    chosen,_=select_passages('가상대상은 몇 개인가요?',requirement(),[
        ExternalEvidence(title='자료',url='https://example.edu/data',text=table,score=.7)],
        lambda *a:pytest.fail('unanchored table reached model'))
    assert not chosen


def test_clean_korean_window_survives_english_footer_without_translation():
    sentence='가상대상의 표본 개수는 17개입니다.'
    text=sentence+'\n'+('English navigation and legal notices with no Korean fact. '*10)
    assert needs_language_review('가상대상',text)
    item=ExternalEvidence(title='본문',url='https://example.org',text=text,score=.7,requires_language_review=True)
    seen=[]
    selected,_=select_passages('가상대상은 몇 개인가요?',requirement(),[item],
        lambda q,r,spans:seen.extend(spans) or [0])
    assert seen==[sentence] and selected[0].text==sentence and not selected[0].requires_language_review
    assert item.requires_language_review and item.text==text


@pytest.mark.parametrize('text',['가상대상은 합성 실험 표본입니다.',
    'The fictional object has seventeen samples and no Korean description.'])
def test_explicit_independent_flags_and_cross_language_remain_held(text):
    selected,_=select_passages('가상대상은 몇 개인가요?',requirement(),[
        ExternalEvidence(title='본문',url='https://example.org',text=text,score=.7,requires_language_review=True)],
        lambda *a:pytest.fail('held language input reached model'))
    assert not selected


@pytest.mark.parametrize('subject',['다스','가상단위','미등록낱말'])
def test_question_local_descriptor_survives_without_answer_lookup(subject):
    q=f'물건을 세는 단위인 한 {subject}는 10개인가요?'
    r=requirement(q,subject)
    for repair in (False,True):
        query=retrieval_query(r,repair)
        assert '물건을 세는 단위' in query and subject in query
        assert '10' not in query and '12' not in query


def test_trusted_repair_reuses_one_request_and_keeps_url_safety(monkeypatch):
    calls=[];url='https://www.who.int/data'
    monkeypatch.setattr(tavily,'settings',replace(tavily.settings,tavily_enabled=True,tavily_api_key='fixture-only'))
    monkeypatch.setattr(tavily,'public_host',lambda host:True)
    def post(endpoint,payload):
        calls.append((endpoint,payload))
        if endpoint=='search':
            assert 'who.int' in payload['include_domains'] and not payload['include_answer']
            return {'results':[{'url':'https://unknown.example.org/data','title':'가상대상 표본','score':.99},
                {'url':url,'title':'가상대상 표본','score':.8}]}
        assert payload['urls']==[url] and payload['format']=='markdown'
        return {'results':[{'url':url,'raw_content':TABLE}]}
    tavily.reset_provider_state();monkeypatch.setattr(tavily,'_post',post)
    try:
        result=tavily.search_tavily('가상대상 표본 공식 원문')
        assert len(calls)==2 and result.items[0].text==TABLE
        assert result.diagnostics['discovery_profile']=='trusted-publisher-repair'
        assert all(source_tier(i.model_dump())>0 for i in result.items)
    finally:tavily.reset_provider_state()


def test_payment_required_opens_circuit_without_repeated_billable_search(monkeypatch):
    from urllib.error import HTTPError
    calls=[]
    monkeypatch.setattr(tavily,'settings',replace(tavily.settings,tavily_enabled=True,tavily_api_key='fixture-only'))
    def fail(*a):calls.append(a);raise HTTPError('https://api.tavily.com/search',402,'fixture-only',{},None)
    monkeypatch.setattr(tavily,'_post',fail);tavily.reset_provider_state()
    try:
        assert tavily.search_tavily('표본 검색').error=='HTTP 402'
        again=tavily.search_tavily('다른 표본 검색')
        assert len(calls)==1 and again.diagnostics['circuit_open']
        assert again.diagnostics['availability']=='payment_required'
    finally:tavily.reset_provider_state()


@pytest.mark.parametrize('method',['generate','refine'])
def test_generation_and_revision_remove_ui_without_second_model_call(monkeypatch,method):
    service=LLMService();service._model=object();calls=[]
    def invoke(*a,**kw):
        calls.append(1);return '메뉴 바로가기\n가상대상의 표본은 17개입니다.\n공유하기'
    monkeypatch.setattr(service,'_invoke',invoke)
    evidence=[Evidence(id='e',source='합성 테스트',text='가상대상의 표본은 17개입니다.',score=.9)]
    answer=service.generate('표본은 몇 개인가요?',evidence) if method=='generate' else service.refine('표본은 몇 개인가요?','기존 답변',[],evidence)
    assert answer=='가상대상의 표본은 17개입니다.' and len(calls)==1
