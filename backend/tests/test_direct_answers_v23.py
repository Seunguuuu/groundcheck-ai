"""Question-shape and discovery controls only; no live APIs or factual gold."""
from dataclasses import replace
from urllib.parse import urlsplit,parse_qs
import pytest
from app.services.answer_delivery import response_kind,answer_instruction,delivery_audit
from app.services.question_planning import validate_plan,retrieval_query
from app.services.llm import LLMService
from app.schemas import Evidence
import app.services.web_retrieval as web


@pytest.mark.parametrize('question,kind',[
    ('가상대상은 알파형인가요?','polar'),('가상 사건은 발생하나요?','polar'),
    ('가상대상은 열렸나요?','polar'),('가상대상은 17개야?','polar'),
    ('가상대상은 알파형이 아닌가요?','negative_polar'),
    ('가상대상은 알파형인가요 베타형인가요?','choice'),
    ('가상대상은 알파형인가요, 베타형인가요?','choice'),
    ('가상 사건은 언제 발생했나요?','year'),('가상 사건이 어느 해에 발생했나요?','year'),
    ('가상 현상은 몇 년 동안 지속되나요?','open'),
    ('가상대상은 몇 개인가요?','open'),('가상대상은 무엇인가요?','open'),
    ('가상대상은 뭐야?','open'),('가상 현상은 왜 발생하나요?','open')])
def test_response_shape_does_not_guess_a_fact(question,kind):
    assert response_kind(question)==kind
    assert '근거가 부족하거나 충돌하면' in answer_instruction(question)


def test_delivery_check_preserves_facts_and_never_adds_yes_no():
    answer='가상대상은 베타형입니다.'
    audit=delivery_audit('가상대상은 알파형인가요?',answer)
    assert audit['issues']==[] and audit['truth_judgment'] is False
    assert answer=='가상대상은 베타형입니다.'
    assert delivery_audit('가상대상은 알파형인가요?','예.')['issues']
    assert delivery_audit('가상대상은 몇 개인가요?','아니요. 가상대상은 17개입니다.')['issues']
    assert delivery_audit('가상대상은 몇 개인가요?','가상대상은 17개입니다.')['issues']==[]


def test_excessive_background_is_flagged_not_truncated():
    answer='가상대상은 베타형입니다. 가상대상은 17개입니다. 가상대상은 표본입니다.'
    assert delivery_audit('가상대상은 어떤 분류인가요?',answer)['issues']
    assert answer.endswith('표본입니다.')
    assert delivery_audit('각각 알려주세요.',answer,intent_count=3)['issues']==[]


@pytest.mark.parametrize('subject,alleged',[('가상대상','알파형'),('표본종','델타류'),('미등록체','베타형')])
def test_classification_discovery_does_not_search_only_the_proposed_class(subject,alleged):
    q=f'{subject}은 {alleged}인가요?'
    r=validate_plan(q,{'intents':[{'subject':subject,'kind':'classification','keywords':[alleged]}]})[0]
    assert retrieval_query(r)==f'{subject} 분류'
    assert alleged not in retrieval_query(r,True)
    assert alleged in r['focus_terms'],'original request is still retained for coverage'


def test_disambiguating_context_stays_in_classification_query():
    q='물건을 세는 단위인 한 가상단위는 알파형인가요?'
    r=validate_plan(q,{'intents':[{'subject':'가상단위','kind':'classification','keywords':['알파형']}]})[0]
    assert '물건을 세는 단위' in retrieval_query(r)
    assert '알파형' not in retrieval_query(r)


def test_wiki_search_does_not_stop_at_a_lexically_matching_wrong_sense(monkeypatch):
    calls=[]
    monkeypatch.setattr(web,'wikipedia_search_query',lambda q:'가상단위')
    monkeypatch.setattr(web,'question_requirements',lambda q:[])
    monkeypatch.setattr(web,'select_external_passage',lambda q,item:item)
    def fetch(url):
        query=parse_qs(urlsplit(url).query);calls.append(query)
        contextual='generator' in query
        return {'query':{'pages':[{'title':'가상단위','fullurl':'https://example.org/'+('unit' if contextual else 'company'),
            'extract':'가상단위는 물건의 수를 세는 단위입니다.' if contextual else '가상단위는 기업 이름입니다.'}]}}
    monkeypatch.setattr(web,'_request_json',fetch)
    result=web.search_wikipedia('가상단위 물건을 세는 단위',2)
    assert len(calls)==2 and calls[1]['gsrsearch']==['가상단위 물건을 세는 단위']
    assert any(item.url.endswith('/unit') for item in result.items)
    calls.clear();web.search_wikipedia('가상단위',2)
    assert len(calls)==0,'cached exact-title lookup reuses the successful response without another request'


@pytest.mark.parametrize('method',['generate','refine'])
def test_generation_and_revision_receive_question_specific_delivery_instruction(monkeypatch,method):
    service=LLMService();service._model=object();seen=[]
    def invoke(system,*a,**kw):
        seen.append(system);return '아니요. 가상대상은 베타형입니다.'
    monkeypatch.setattr(service,'_invoke',invoke)
    evidence=[Evidence(id='e',source='SYNTHETIC ONLY',text='가상대상은 베타형입니다.',score=.8)]
    q='가상대상은 알파형인가요?'
    answer=service.generate(q,evidence) if method=='generate' else service.refine(q,'옛 답변',[],evidence)
    # Legacy plain-text provider output is invalid under the structured
    # contract; preserve its raw response but do not show an unverified lead.
    assert answer=='가상대상은 베타형입니다.'
    assert answer.structure['status']=='invalid'
    assert answer.structure['unvalidated_response']=='아니요. 가상대상은 베타형입니다.'
    assert len(seen)==1 and '예/아니요만 쓰지 마세요' in seen[0]


def test_delivery_issue_never_counts_as_factual_refutation_or_triggers_extra_generation(monkeypatch):
    from app.graph import VerificationGraph
    import app.graph as gm
    g=VerificationGraph();monkeypatch.setattr(gm,'settings',replace(gm.settings,web_validation_enabled=False))
    try:
        state={'question':'가상대상은 알파형인가요?','iteration':99,
            'verdicts':[{'label':'supported','confidence':.99}],
            'answer_coverage':{'status':'answered','answer_delivery':{'issues':['과도한 부수 설명']}}}
        assert g._route_after_verification(state)=='human_review'
        assert state['verdicts'][0]['label']=='supported'
        state['answer_coverage']['answer_delivery']['issues']=[]
        assert g._route_after_verification(state)=='complete'
    finally:g.close()
