"""Offline partial-fact policy regression. Model responses below are fixtures."""
from copy import deepcopy
from pathlib import Path
from dataclasses import replace
from types import SimpleNamespace
import json
import pytest
from app.schemas import ExternalEvidence
from app.services.publisher_registry import registered_news_article
from app.services.tavily_search import classify_url
from app.services.question_conclusion import question_conclusion
from app.services.structured_answer import build_structure,INSTRUCTION
from app.services.response_delivery import response_delivery

ROOT=Path(__file__).resolve().parents[2]
Q='가람은 누리인가요?';FACT='가람은 다온에 속합니다.'


@pytest.mark.parametrize('url',[
    'https://www.khan.co.kr/article/202204142214005','https://khan.co.kr/article/202204142214005/'])
def test_bounded_primary_publisher_article_is_news_not_truth(url):
    assert registered_news_article(url) and classify_url(url)[1]=='news'


@pytest.mark.parametrize('url',[
    'https://khan.co.kr.evil.org/article/202204142214005',
    'https://reader.khan.co.kr/article/202204142214005',
    'https://www.khan.co.kr/comments/123','https://www.khan.co.kr/users/abc',
    'http://www.khan.co.kr/article/202204142214005',
    'https://user:password@www.khan.co.kr/article/202204142214005',
    'https://www.khan.co.kr:bad/article/202204142214005'])
def test_lookalikes_user_paths_and_invalid_urls_not_registered(url):
    assert not registered_news_article(url)
    classified=classify_url(url)
    assert classified is None or classified[1]!='news'


def supported(text=FACT,**extra):
    return {'claim':text,'label':'supported','confidence':.99,'verification_method':'nli',**extra}


def coverage():
    return {'polarity_audit':{'status':'unconfirmed','requires_review':True},
        'structured_answer':{'status':'validated','limitations':[{'question_span':'누리','reason':'not_in_evidence'}]}}


def test_matched_part_and_unconfirmed_question_are_read_only_and_not_auto_completed():
    verdicts=[supported()];c=coverage();before=deepcopy((verdicts,c))
    audit=question_conclusion(Q,FACT,verdicts,c)
    assert audit['status']=='partial_supported' and audit['supported_claims']==[FACT]
    assert audit['unconfirmed_question_spans']==['누리'] and audit['requires_review']
    assert audit['source_consistency_only'] and not audit['changes_completion_policy']
    delivery=response_delivery('needs_review',FACT,verdicts,{**c,'question_conclusion':audit})
    assert delivery['partial_fact_answer_available'] and not delivery['automatic_verification_completed']
    assert (verdicts,c)==before


@pytest.mark.parametrize('patch',[
    {'label':'neutral'},{'confidence':.5},{'confidence':float('nan')},{'confidence':2},
    {'human_reviewed':True},{'verification_method':'insufficient_evidence'}])
def test_unknown_weak_and_human_labels_are_not_presented_as_matched_automatic_facts(patch):
    assert question_conclusion(Q,FACT,[supported(**patch)],coverage())['supported_claims']==[]


def test_generation_instruction_preserves_partial_facts_without_inventing_rebuttal():
    assert '부분 사실' in INSTRUCTION and '다른 분류에 속한다는 사실만으로' in INSTRUCTION
    answer,structure=build_structure(Q,{'direct_answer':'unconfirmed','facts':[FACT],
        'limitations':[{'question_span':'누리','reason':'not_in_evidence'}]})
    assert answer==FACT and structure['direct_answer']['effective_proposal']=='unconfirmed'


def test_archived_bat_article_routing_changes_without_rewriting_old_result_or_creating_nli():
    path=ROOT/'test-results/v55-retest-two-20261107/N001.json';before=path.read_bytes();record=json.loads(before)
    audit=record['result']['answer_coverage']['retrieval'][0]['semantic_relevance']
    chosen=[r for r in audit['candidate_manifest'] if r['id'] in audit['selected_ids']]
    assert len(chosen)==1 and classify_url(chosen[0]['url'])[1]=='news'
    assert record['result']['verdicts']==[] and path.read_bytes()==before


def test_graph_news_partial_fact_still_requires_review_of_original_classification(monkeypatch):
    import app.graph as gm
    import app.services.publisher_registry as publishers
    from app.services.question_planning import validate_plan
    monkeypatch.setattr(publishers,'balanced_policy',lambda:True)
    monkeypatch.setattr(gm,'settings',replace(gm.settings,web_validation_enabled=True))
    g=gm.VerificationGraph()
    req=validate_plan(Q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})[0]
    source='가람은 우리와 마찬가지로 다온에 속한다.'
    item=ExternalEvidence(title='과학 해설',url='https://www.khan.co.kr/article/202204142214005',
        text=source,score=.8,source_type='web')
    monkeypatch.setattr(gm,'search_external_sources',lambda *a,**kw:SimpleNamespace(items=[item],error=None,diagnostics={}))
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda *a:[0])
    first=g._retrieve_question_evidence({'question':Q,'question_intents':[req]})
    assert len(first['question_evidence'])==1 and first['question_evidence'][0]['source_type']=='news'
    assert not first['provisional_evidence']
    answer,structure=build_structure(Q,{'direct_answer':'unconfirmed','facts':[FACT],
        'limitations':[{'question_span':'누리','reason':'not_in_evidence'}]})
    calls=[]
    def predict(p,h):
        calls.append((p,h))
        return {'label':'supported','confidence':.99,'probabilities':{'supported':.99,'neutral':.009,'refuted':.001}}
    monkeypatch.setattr(g.nli,'predict',predict)
    result=g._verify({**first,'question':Q,'answer':answer,'answer_structure':structure,'claims':[FACT],
        'claim_evidence':{FACT:first['question_evidence']}})
    summary=result['answer_coverage']['question_conclusion']
    assert calls and summary['status']=='partial_supported' and summary['unconfirmed_question_spans']==['누리']
    assert result['answer_coverage']['polarity_audit']['requires_review']
    assert g._route_after_verification({**first,**result,'question':Q,'answer':answer,'claims':[FACT],'iteration':5})!='complete'
    g.close()
