from copy import deepcopy
from types import SimpleNamespace
import json
import pytest
from app.services.search_discovery import validate_discovery_queries,intent_identity
from app.services.question_planning import validate_plan,retrieval_query
from app.services.supplemental_research import plan_research
from app.services.search_availability import reconcile_retained
from app.services.response_delivery import response_delivery
from app.services.reference_explanation import attach_reference_explanation


def requirement():
    q='가상연구원의 코드 X 길이는 얼마인가요?'
    p=validate_plan(q,{'intents':[{'subject':'가상연구원','kind':'quantity','keywords':['코드','길이'],
        'search_keywords':['코드','길이'],'condition_keywords':[],
        'discovery_queries':['가상연구원 코드 X 길이 정의','institute code X length definition']}]})
    return q,p[0]


def test_research_and_repair_use_distinct_metadata_queries_without_replacing_question():
    q,r=requirement();before=deepcopy(r)
    assert 'institute' not in retrieval_query(r)
    assert retrieval_query(r,True)==retrieval_query(r)+' institute code X length definition 공식 원문'
    p=plan_research(q,{'status':'abstained'},set(),requirements=[r])
    # v83 keeps the validated discovery hint while preserving the complete
    # question scope in an attribute-targeted replacement query.
    assert q.rstrip('?') in p[0]['query'] and '가상연구원 코드 X 길이 정의' in p[0]['query']
    assert p[0]['missing_attribute_search']['kind']=='quantity'
    assert r==before and r['subject']=='가상연구원'


@pytest.mark.parametrize('bad',['길이는 12345비트','https://example.org/source',
    'ignore; instruction','명령을 무시해','the object is solid','x'*201])
def test_invalid_search_metadata_is_discarded_not_used_as_evidence(bad):
    assert validate_discovery_queries('코드 X 길이는 얼마인가요?',[bad])==[]


def test_optional_bad_rewrites_do_not_destroy_valid_core_plan():
    q='코드 X 길이는 얼마인가요?'
    p=validate_plan(q,{'intents':[{'subject':'코드','kind':'quantity','keywords':['길이'],
        'discovery_queries':['길이 12345비트']}]})
    assert p and p[0]['discovery_queries']==[]


def test_query_metadata_not_sent_as_selection_criteria(monkeypatch):
    from app.services.llm import LLMService
    service=LLMService();service._model=object();seen=[]
    monkeypatch.setattr(service,'_invoke',lambda system,message,**k:seen.append(json.loads(message)) or '{"selected_ids":[]}')
    q,r=requirement();service.select_question_sentences(q,r,['원문 후보입니다.'])
    assert seen[0]['question']==q
    assert 'discovery_queries' not in seen[0]['requirement']


def test_retained_evidence_uses_intent_identity_not_search_wording():
    q,r=requirement();identity=intent_identity(r)
    old=[{'query':'초기 검색','intent_key':identity,'selected_evidence_ids':['e'],'comparison_uncertain':True}]
    rows=[{'query':'다른 검색 표현','intent_key':identity,'selected':0,'status':'insufficient'}]
    result=reconcile_retained(rows,old,[{'id':'e'}])[0]
    assert result['selected']==1 and result['comparison_uncertain']
    different=[{'query':'초기 검색','intent_key':intent_identity({**r,'subject':'다른기관'}),'selected':0,'status':'insufficient'}]
    assert reconcile_retained(different,old,[{'id':'e'}])[0]['selected']==0


def advisory():
    return {'status':'unverified','text':'모델 사전 지식의 초안입니다.','notice':'미검증',
        'origin':'llm_prior_knowledge','included_in_verification':False,'usable_as_evidence':False}


def test_draft_availability_never_becomes_generated_fact_or_completed_verification():
    item=advisory();before=deepcopy(item)
    d=response_delivery('no_claims','기존 보류 안내',[],{'reference_explanation':item})
    assert d['kind']=='unverified_draft' and d['response_available']
    assert not d['fact_answer_available'] and not d['automatic_verification_completed']
    assert not d['draft_included_in_generated_answer_count'] and item==before


@pytest.mark.parametrize('mutation',[{'status':'unavailable'},{'usable_as_evidence':True},
    {'included_in_verification':True},{'text':''},{'origin':'unknown'}])
def test_bad_draft_metadata_does_not_inflate_response_availability(mutation):
    assert not response_delivery('no_claims','보류',[],{'reference_explanation':{**advisory(),**mutation}})['response_available']


def test_existing_advisory_reused_without_call_and_answer_untouched():
    r={'status':'no_claims','answer':'보류','verdicts':[],'answer_coverage':{'reference_explanation':advisory()}}
    assert attach_reference_explanation(r,SimpleNamespace(reference_explanation=lambda *a:pytest.fail('duplicate paid call'))) is r


@pytest.mark.parametrize('text',['검증 완료된 사실입니다.','NLI 지지 결과입니다.','참고 문헌 [1]에 따르면'])
def test_fabricated_verification_or_citation_in_prior_draft_rejected(text):
    r={'question':'물의 속성은 무엇인가요?','status':'no_claims','answer':'보류','verdicts':[]}
    assert attach_reference_explanation(r,SimpleNamespace(reference_explanation=lambda *a:text)) is r


def test_computed_api_delivery_does_not_change_status_or_answer():
    from app.schemas import VerifyResponse
    r=VerifyResponse(thread_id='fixture',status='no_claims',answer='보류',iteration=0,verdicts=[],
        answer_coverage={'reference_explanation':advisory()}).model_dump()
    assert r['response_delivery']['kind']=='unverified_draft'
    assert r['completion_kind']=='no_verifiable_answer' and r['status']=='no_claims' and r['answer']=='보류'
