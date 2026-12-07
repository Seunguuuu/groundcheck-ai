from types import SimpleNamespace
from dataclasses import replace
from app.services.question_planning import validate_plan,retrieval_query
from app.services.semantic_selection import select_passages,assess_classification_coverage
from app.services.question_coverage import assess_answer
from app.schemas import ExternalEvidence
from app.graph import VerificationGraph
import app.graph as gm


def requirement(kind='year'):
    q='새로운연구센터는 언제 개관했나요?'
    return q,validate_plan(q,{'intents':[{'subject':'새로운연구센터','kind':kind,'keywords':['개관']}]})[0]


def test_repair_changes_strategy_without_fact_answer_or_invented_alias():
    _,r=requirement()
    assert retrieval_query(r)=='새로운연구센터 개관 연도'
    assert retrieval_query(r,True)=='새로운연구센터 개관 연도 공식 원문'
    assert not any(c.isdigit() for c in retrieval_query(r))


def test_short_symbol_search_keeps_context_instead_of_bare_symbol():
    r={'attribute':'planned_fact','subject':'X','plan_kind':'quantity','focus_terms':['단위'],'query':'X 단위'}
    assert retrieval_query(r,True)=='X 단위 공식 원문'


def test_alias_wording_reaches_semantic_model_but_cannot_invent_text():
    q,r=requirement()
    source=ExternalEvidence(title='연구센터',url='https://example.org/source',
        text='이 연구센터는 1998년에 문을 열었다.',score=.6)
    seen=[]
    def selector(q,r,texts):seen.extend(texts);return [0]
    selected,_=select_passages(q,r,[source],selector,require_literal_subject=False)
    assert seen==[source.text] and selected[0].text==source.text
    assert selected[0].url==source.url
    assert not select_passages(q,r,[source],lambda *a:[1],require_literal_subject=False)[0]


def test_semantic_coverage_allows_event_paraphrase_but_rejects_adjacent_event():
    q,r=requirement();answer='새로운연구센터는 1998년에 문을 열었습니다.'
    assert assess_answer(q,answer,[r])['status']=='missing'
    c=assess_classification_coverage(q,answer,assess_answer(q,answer,[r]),lambda *a:[0],all_planned=True)
    assert c['status']=='answered'
    answer='새로운연구센터의 건축 계획은 1998년에 승인되었습니다.'
    c=assess_classification_coverage(q,answer,assess_answer(q,answer,[r]),lambda *a:[],all_planned=True)
    assert c['status']=='missing'


def test_failed_semantic_coverage_cannot_fall_back_to_lexical_match():
    q,r=requirement();answer='새로운연구센터는 1998년에 개관했습니다.'
    def fail(*a):raise RuntimeError('private error')
    c=assess_classification_coverage(q,answer,assess_answer(q,answer,[r]),fail,all_planned=True)
    assert c['status']=='missing'
    assert c['checks'][0]['semantic_relevance']['status']=='failed'
    assert 'private error' not in str(c)


def test_claim_eligibility_uses_verbatim_selection_and_keeps_nli_gate(monkeypatch):
    graph=VerificationGraph();q,r=requirement()
    monkeypatch.setattr(gm,'settings',replace(gm.settings,web_validation_enabled=True))
    monkeypatch.setattr(gm,'search_external_sources',lambda *a,**kw:SimpleNamespace(items=[],error=None))
    monkeypatch.setattr(graph.llm,'select_question_sentences',lambda *a:[0])
    claim='새로운연구센터는 1998년에 문을 열었습니다.'
    text='이 연구센터는 1998년에 문을 열었다.'
    e={'id':'original-id','text':text,'source':'본문','score':.5,'source_type':'encyclopedia',
        'source_url':'https://example.org/source','publisher':'자료'}
    state={'question':q,'answer':claim,'claims':[claim],'question_intents':[r],'question_evidence':[e]}
    state.update(graph._retrieve_claim_evidence(state))
    assert state['semantic_claim_evidence'][claim]==['original-id']
    assert state['claim_evidence'][claim][0]['text']==text
    seen=[]
    def nli(p,h):
        seen.append((p,h));return {'label':'neutral','confidence':.9,
            'probabilities':{'neutral':.9,'supported':.05,'refuted':.05}}
    monkeypatch.setattr(graph.nli,'predict',nli)
    result=graph._verify(state)
    assert seen==[(text,claim)]
    assert result['verdicts'][0]['label']=='neutral'
    graph.close()


def test_wikipedia_retains_intro_when_false_premise_ranks_later():
    from app.services.web_retrieval import parse_wikipedia_response
    intro='미등록대상은 베타계열입니다.'
    payload={'query':{'pages':[{'title':'미등록대상','fullurl':'https://example.org',
        'extract':intro+'\n\n'+('\n\n'.join('알파계열에 관한 다른 내용입니다. '*30 for _ in range(5)))}]}}
    rows=parse_wikipedia_response(payload,'미등록대상 알파계열',1)
    assert any(intro in x.text for x in rows)


def test_original_adjacent_context_preserves_pronoun_subject_without_rewrite():
    from app.services.semantic_selection import original_windows
    text='새로운연구센터는 국제 공동 연구시설이다.\n1998년에 문을 열었다.'
    windows=original_windows(text)
    assert text in windows
    assert all(s in text for s in windows)
    assert not any('새로운연구센터는 1998년' in s for s in windows)


def test_stale_search_failure_does_not_override_fully_verified_answer(monkeypatch):
    graph=VerificationGraph();q,r=requirement();answer='새로운연구센터는 1998년에 개관했습니다.'
    monkeypatch.setattr(graph.llm,'select_question_sentences',lambda *a:[0])
    monkeypatch.setattr(graph.nli,'predict',lambda *a:{'label':'supported','confidence':.99,
        'probabilities':{'supported':.99,'neutral':.005,'refuted':.005}})
    e={'id':'e1','text':answer,'source':'본문','score':.8,'source_type':'encyclopedia',
        'source_url':'https://example.org/source','publisher':'자료'}
    state={'question':q,'answer':answer,'claims':[answer],'question_intents':[r],
        'claim_evidence':{answer:[e]},'semantic_claim_evidence':{answer:['e1']},
        'question_retrieval':[{'status':'insufficient'}]}
    result=graph._verify(state)
    assert result['stop_reason']==''
    # Real source conflicts still block even if one claim has support.
    result=graph._verify({**state,'question_retrieval':[{'status':'conflict'}]})
    assert result['stop_reason']
    graph.close()


def test_repair_generates_direct_answer_instead_of_publishing_raw_quote(monkeypatch):
    graph=VerificationGraph();q,r=requirement()
    text='새로운연구센터는 1998년에 개관했다.'
    e={'id':'source-1','text':text,'source':'본문','score':.7,'source_type':'encyclopedia',
        'source_url':'https://example.org/source','publisher':'자료'}
    monkeypatch.setattr(graph,'_retrieve_question_evidence',lambda *a:{'question_evidence':[e],
        'question_retrieval':[{'query':'새로운연구센터','status':'ready','selected':1}]})
    monkeypatch.setattr(graph.llm,'select_question_sentences',lambda *a:[0])
    monkeypatch.setattr(graph.llm,'generate',lambda *a:'생성 답변')
    state={'question':q,'answer':'검증 불가','question_intents':[r]}
    result=graph._repair(state)
    assert result['answer']=='생성 답변'
    assert result['answer_mode']=='generated'
    assert result['question_evidence'][0]['text']==text
    assert result['quoted_claims']==[]
    seen=[]
    monkeypatch.setattr(graph.llm,'decompose',lambda answer:seen.append(answer) or ['생성 사실 문장'])
    # A decomposition invented outside the actual answer is rejected locally.
    assert graph._decompose(result)['claims']==['생성 답변']
    assert seen==['생성 답변']
    graph.close()


def test_partial_intent_selection_cannot_produce_quote_fallback(monkeypatch):
    graph=VerificationGraph();q,r=requirement()
    e={'id':'e','text':'새로운연구센터는 1998년에 개관했다.','source':'본문','score':.7,
        'source_type':'encyclopedia','source_url':'https://example.org','publisher':'자료'}
    monkeypatch.setattr(graph,'_retrieve_question_evidence',lambda *a:{'question_evidence':[e],
        'question_retrieval':[{'query':'검색','status':'ready','selected':1}]})
    monkeypatch.setattr(graph.llm,'generate',lambda *a:'부분 답변')
    calls=[]
    def select(*a):calls.append(1);return [0] if len(calls)==1 else []
    monkeypatch.setattr(graph.llm,'select_question_sentences',select)
    result=graph._repair({'question':q,'answer':'불확실','question_intents':[r,{**r,'plan_kind':'quantity'}]})
    assert result['answer_mode']=='generated'
    assert result['quoted_claims']==[]
    graph.close()


def test_inappropriate_quote_is_not_published_even_if_semantic_model_selects_it(monkeypatch):
    graph=VerificationGraph()
    q='가상대상은 알파형인가요?'
    r=validate_plan(q,{'intents':[{'subject':'가상대상','kind':'classification','keywords':['알파형']}]})[0]
    e={'id':'e','text':'다른 대상과 가상대상 등 베타류를 활용한 기술이 인증을 받았다.',
       'source':'본문','score':.7,'source_type':'encyclopedia','source_url':'https://example.org','publisher':'자료'}
    monkeypatch.setattr(graph,'_retrieve_question_evidence',lambda *a:{'question_evidence':[e],
        'question_retrieval':[{'query':'검색','status':'ready','selected':1}]})
    monkeypatch.setattr(graph.llm,'select_question_sentences',lambda *a:[0])
    monkeypatch.setattr(graph.llm,'generate',lambda *a:'판단을 보류합니다.')
    result=graph._repair({'question':q,'answer':'불확실','question_intents':[r]})
    assert result['answer_mode']=='generated'
    assert result['answer']=='판단을 보류합니다.'
    assert result['quoted_claims']==[]
    graph.close()
