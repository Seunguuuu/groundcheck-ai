from dataclasses import replace
from types import SimpleNamespace

import pytest

from app.schemas import ExternalEvidence
from app.services.atomic_diameters import atomic_diameter_facts, numeric_diameter_claim, scoped_diameter_input
from app.services.completion_policy import retrieval_failure_note
from app.services.question_planning import exact_relation_plan
from app.services.search_discovery import intent_identity
from app.services.search_quality import primary_origin_retry
from app.services.structured_answer import parse_answer


PAIR='목성은 토성보다 지름이 작다.'
UNIT='1세제곱미터는 100리터이다.'
FACT='목성의 적도직경 140000km와 극직경 130000km는 토성의 적도직경 120000km와 극직경 110000km보다 큽니다.'
TABLE='목성 적도직경 140000km, 극직경 130000km\n토성 적도직경 120000km, 극직경 110000km'
NOTICE='관련 문장은 찾았지만 출처 유형을 검증하지 못해 답변을 생성하지 않았습니다.'


def blocked_state(q):
    plan=exact_relation_plan(q)
    return {'question':q,'question_intents':plan,'answer':NOTICE,'generation_blocked':True,
            'claims':[],'verdicts':[],'question_retrieval':[{'status':'source_policy_blocked',
                'intent_key':intent_identity(plan[0]),'query':plan[0]['query']}]}


@pytest.mark.parametrize('question,primary',[(PAIR,'토성은 목성보다 지름이 작습니다.'),(UNIT,'1세제곱미터는 1000리터입니다.')])
def test_blocked_initial_generation_uses_existing_primary_slot(monkeypatch,question,primary):
    import app.graph as module
    monkeypatch.setattr(module,'settings',replace(module.settings,web_validation_enabled=True,max_iterations=2))
    g=module.VerificationGraph()
    s=blocked_state(question)
    assert g._route_after_verification(s)=='research'
    assert primary_origin_retry(s)['primary_origin_trigger']=='source_policy_blocked'
    calls=[]
    monkeypatch.setattr(module,'search_external_sources',lambda q,**kw:calls.append(q) or SimpleNamespace(items=[],error=None))
    monkeypatch.setattr(g.llm,'generate',lambda *args:pytest.fail('Do not generate without eligible context'))
    update=g._research(s)
    assert len(calls)==1 and calls[0].endswith(' 기관 원문')
    assert update['generation_blocked'] is True and update['answer']==NOTICE
    assert g._route_after_verification({**s,**update})=='complete'
    assert not primary_origin_retry({**s,**update})

    evidence=ExternalEvidence(text=primary,title='Fixture',url='https://astro.kasi.re.kr/fixture',
        source_type='academic',score=.8)
    monkeypatch.setattr(module,'search_external_sources',lambda q,**kw:SimpleNamespace(items=[evidence],error=None))
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda q,r,rows:list(range(len(rows))))
    monkeypatch.setattr(g.llm,'generate',lambda q,e: primary)
    update=g._research(s)
    assert update['generation_blocked'] is False and update['answer']==primary
    assert update['question_retrieval'][0]['status']=='source_policy_blocked'
    assert update['question_retrieval'][0]['recovered_by_primary_origin']
    assert not retrieval_failure_note(update['question_retrieval'],answer_available=True)
    g.close()


@pytest.mark.parametrize('changes',[
    {'infrastructure_blocked':True},{'status':'insufficient'},{'status':'conflict'},{'intent_key':'unrelated'},
])
def test_primary_retry_does_not_mask_other_failures(changes):
    s=blocked_state(PAIR)
    s['question_retrieval'][0].update(changes)
    assert primary_origin_retry(s) is None


def test_generated_facts_are_split_and_original_model_output_is_retained():
    import json
    parts=atomic_diameter_facts(PAIR,FACT)
    assert parts==['목성의 적도직경 140000km는 토성의 적도직경 120000km보다 큽니다.',
                   '목성의 극직경 130000km는 토성의 극직경 110000km보다 큽니다.']
    answer=parse_answer(PAIR,json.dumps({'facts':[FACT],'limitations':[],'direct_answer':'no'}),lambda s:s)
    assert answer.structure['facts']==parts
    assert answer.structure['provider_payload']['facts']==[FACT]
    assert answer.structure['atomic_expansions'][0]['method']=='generated-diameter-atomicity-v109'
    for altered in [FACT.replace('토성의 적도직경','토성의 평균 지름'), FACT.replace('130000km','130000mi'),
                    FACT.replace('140000km','약 140000km'),FACT[:-1]+' 그러나 추정값입니다.']:
        assert atomic_diameter_facts(PAIR,altered)==[altered]


def test_scope_checks_keep_same_basis_and_detect_wrong_values():
    eq,polar=atomic_diameter_facts(PAIR,FACT)
    spec=numeric_diameter_claim(PAIR,eq)
    assert scoped_diameter_input(spec,TABLE)['raw_values']==['140000','120000']
    assert scoped_diameter_input(numeric_diameter_claim(PAIR,polar),TABLE)['raw_values']==['130000','110000']
    assert scoped_diameter_input(spec,TABLE.replace('120000','125000'))['values_match'] is False
    assert scoped_diameter_input(spec,TABLE.replace('120000','150000'))['direction_matches'] is False
    assert scoped_diameter_input(spec,TABLE.replace('120000km','120000mi')) is None
    assert scoped_diameter_input(spec,TABLE.replace('\n','\n\n')) is None
    prose='목성의 적도 지름은 140000km입니다. 토성의 적도 지름은 120000km입니다.'
    assert scoped_diameter_input(spec,prose)['values_match']
    assert scoped_diameter_input(spec,prose.replace('. ','.\n\n')) is None


def test_claim_lookup_reuses_original_passage_without_provider_calls(monkeypatch):
    import app.graph as module
    g=module.VerificationGraph()
    claims=atomic_diameter_facts(PAIR,FACT)
    monkeypatch.setattr(module,'search_external_sources',lambda *a,**k:pytest.fail('No per-claim provider search'))
    evidence={'id':'one','text':TABLE,'source':'fixture','source_type':'academic','score':.8,
              'source_url':'https://astro.kasi.re.kr/fixture'}
    result=g._retrieve_claim_evidence({'question':PAIR,'claims':claims,'question_intents':exact_relation_plan(PAIR),
        'question_evidence':[evidence],'document_text':''})
    for claim in claims:
        assert result['claim_evidence'][claim][0]['text']==TABLE
    assert all(row['scoped_reused_count']==1 and not row['searched'] for row in result['claim_retrieval'])
    g.close()


def test_high_raw_nli_support_for_wrong_value_is_vetoed(monkeypatch):
    import app.graph as module
    from app.services.structured_answer import build_structure
    g=module.VerificationGraph()
    claim=atomic_diameter_facts(PAIR,FACT)[0]
    answer,structure=build_structure(PAIR,{'facts':[claim],'limitations':[],'direct_answer':'no'})
    evidence={'id':'one','text':TABLE.replace('120000','125000'),'source':'fixture','source_type':'academic','score':.8,
              'source_url':'https://astro.kasi.re.kr/fixture'}
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda q,r,rows:[])
    monkeypatch.setattr(g.nli,'predict',lambda *args:{'label':'supported','confidence':.99,
        'probabilities':{'supported':.99,'neutral':.007,'refuted':.003}})
    result=g._verify({'question':PAIR,'claims':[claim],'answer':answer,'answer_structure':structure,
        'question_intents':exact_relation_plan(PAIR),'question_evidence':[evidence],
        'claim_evidence':{claim:[evidence]},'semantic_claim_evidence':{claim:['one']},'document_text':''})
    [verdict]=result['verdicts']
    assert verdict['label']=='neutral'
    [check]=verdict['relation_checks']
    assert check['raw_prediction']['label']=='supported' and check['numeric_diameter_scope']['values_match'] is False
    g.close()
