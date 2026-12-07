"""Source-grounded discovery may proceed despite an untrusted generated claim."""
from pathlib import Path
from copy import deepcopy
from dataclasses import replace
import json
import pytest
from app.services.conclusion_research import missing_relation_search,relation_search_scope
from app.services.supplemental_research import plan_research
from app.services.epistemic_scope import wording_audit,qualification_feedback,QUALIFICATION_INSTRUCTION
from app.services.structured_answer import build_structure,AnswerText

ROOT=Path(__file__).resolve().parents[2]


def archive():
    return json.loads((ROOT/'test-results/v66-retest-two-20261107/N002.json').read_bytes())


def test_actual_qualification_loss_no_longer_vetoes_two_source_linked_discovery_queries():
    r=archive();s=r['result'];c=deepcopy(s['answer_coverage']);before=deepcopy(c)
    assert c['question_conclusion']['status']=='no_supported_facts'
    req=c['question_plan']['intents'][0]
    p=missing_relation_search(r['question'],req,c)
    assert p['source_terms']==['동물'] and p['answer_quality_bypassed_for_discovery_only']
    assert p['discovery_gate']=='quality_blocked_source_revalidated'
    assert not p['answers_question'] and p['completion_policy_unchanged']
    plans=plan_research(r['question'],c,set(),[req])
    assert len(plans)==2 and all(len(p['query'])<400 for p in plans)
    assert plans[1]['missing_relation_search']['discovery_only']
    scope=relation_search_scope(r['question'],plans[1],c)
    assert scope['question']=='동물은 식물인가요?' and scope['answers_original_question'] is False
    assert not plan_research(r['question'],c,{p['query'] for p in plans},[req])
    assert c==before


@pytest.mark.parametrize('damage',[
    'hash','object','url','edge_id','quoted_body','no_findings','wrong_finding_source','wrong_finding_claim',
    'fake_diagnostic','different_finding','bad_structure','conflict','quota','wrong_question','truncated',
])
def test_quality_recovery_requires_regenerated_source_edge_and_real_matching_wording_warning(damage):
    r=archive();c=deepcopy(r['result']['answer_coverage']);edges=c['classification_relations']['edges']
    # Both parent windows contain the same class hint. Damage every candidate.
    for edge in edges:
        if damage=='hash':edge['source_text_sha256']='invalid'
        if damage=='object':edge['object']='아무것'
        if damage=='url':edge['source_url']='https://unknown.example.org/a'
        if damage=='edge_id':edge['id']='forged'
        if damage=='quoted_body':edge['quote']='해면동물의 문서에서 동물을 언급했다.'
    quality=c['answer_quality'];finding=quality['findings'][0]
    if damage=='no_findings':quality['findings']=[]
    if damage=='wrong_finding_source':finding['source_url']='https://other.example.org/a'
    if damage=='wrong_finding_claim':finding['claim']='다른 주장입니다.'
    if damage=='fake_diagnostic':finding['source_text']='본문에 없는 문장'
    if damage=='different_finding':finding['code']='unrequested_background'
    if damage=='bad_structure':c['structured_answer']['answer_sha256']='invalid'
    if damage=='conflict':c['polarity_audit']['status']='conflict'
    if damage=='quota':c['retrieval'].append({'infrastructure_blocked':True})
    if damage=='wrong_question':c['question_conclusion']['question']='다른 질문'
    if damage=='truncated':c['classification_relations']['truncated']=True
    assert missing_relation_search(r['question'],c['question_plan']['intents'][0],c) is None


def test_discovery_does_not_clear_warning_original_nli_or_allow_graph_completion():
    import app.graph as gm
    r=archive();s=r['result'];before=deepcopy(s);graph=gm.VerificationGraph()
    try:
        plans=plan_research(r['question'],s['answer_coverage'],set(),s['answer_coverage']['question_plan']['intents'])
        assert plans and s==before
        state={'question':r['question'],'answer':s['answer'],'verdicts':s['verdicts'],
               'answer_coverage':s['answer_coverage'],'question_intents':s['answer_coverage']['question_plan']['intents'],
               'iteration':0,'research_attempts':0}
        # Only route; never invoke research or any actual model/provider.
        monkey_settings=replace(gm.settings,web_validation_enabled=True,max_iterations=4)
        old=gm.settings;gm.settings=monkey_settings
        try:assert graph._route_after_verification(state)=='research'
        finally:gm.settings=old
        assert s['answer_coverage']['answer_quality']['requires_revision']
        assert s['answer_coverage']['polarity_audit']['verified_direct_answer']=='unconfirmed'
    finally:graph.close()


def test_generation_and_refinement_keep_qualification_rules_and_source_feedback_without_extra_calls(monkeypatch):
    from app.services.llm import LLMService
    from app.schemas import Evidence
    service=LLMService();service._model=object();calls=[]
    q='가람은 누리인가요?';source='가람은 누리로 알려져 있다.'
    finding=wording_audit(q,[{'claim':'가람은 누리입니다.','evidence':{'text':source,'source_url':'https://www.nasa.gov/fixture'}}])['findings']
    payload={'direct_answer':'unconfirmed','facts':[source],'limitations':[]}
    def invoke(system,human,**kwargs):calls.append((system,human));return json.dumps(payload,ensure_ascii=False)
    monkeypatch.setattr(service,'_invoke',invoke)
    evidence=[Evidence(id='fixture',text=source,source='offline fixture',score=1.)]
    generated=service.generate(q,evidence,finding)
    refined=service.refine(q,'가람은 누리입니다.',[
        {'claim':'가람은 누리입니다.','label':'supported'},
        {'claim':'표현 피드백','label':'neutral','qualification_requirements':finding}],evidence)
    assert str(generated)==source and str(refined)==source and len(calls)==2
    assert all(QUALIFICATION_INSTRUCTION in system for system,human in calls)
    assert 'qualification_requirements' in calls[0][1] and source in calls[0][1]
    assert '첫 문장을 예 또는 아니요로 시작' not in calls[0][0]
    assert 'qualification_requirements' in calls[1][1]


def test_repair_regeneration_receives_exact_qualification_feedback_without_mutating_old_answer(monkeypatch):
    import app.graph as gm
    r=archive();s=r['result'];before=deepcopy(s);graph=gm.VerificationGraph();seen=[]
    source=s['verdicts'][0]['evidence']
    monkeypatch.setattr(graph,'_retrieve_question_evidence',lambda *a:{'question_evidence':[source],
        'question_retrieval':[{'query':'fixture','status':'ready','selected':1}]})
    def generate(question,evidence,feedback):
        seen.append(deepcopy(feedback))
        return AnswerText(*build_structure(question,{'direct_answer':'unconfirmed',
            'facts':['해면동물은 가장 원시적인 다세포 동물로 알려져 있습니다.'],
            'limitations':[{'question_span':'식물','reason':'not_in_evidence'}]}))
    monkeypatch.setattr(graph.llm,'generate',generate)
    try:
        repaired=graph._repair({'question':r['question'],'answer':s['answer'],'answer_coverage':s['answer_coverage'],
            'question_intents':s['answer_coverage']['question_plan']['intents'],'question_evidence':[],
            'question_retrieval':[],'iteration':0})
        assert seen==[s['answer_coverage']['answer_quality']['findings']]
        assert repaired['repair_history'][0]['regeneration_qualification_feedback_count']==1
        assert '알려져 있습니다' in repaired['answer'] and s==before
        assert not wording_audit(r['question'],[{'claim':repaired['answer'],'evidence':source}])['requires_revision']
    finally:graph.close()


def test_feedback_is_bounded_and_never_rewrites_generated_facts():
    r=archive();findings=r['result']['answer_coverage']['answer_quality']['findings'];before=deepcopy(findings)
    rows=qualification_feedback(findings*10)
    assert len(rows)==4 and findings==before
    assert all(row['feedback_type']=='qualification_preservation_not_truth_label' for row in rows)
    assert qualification_feedback([{'code':'unrequested_background'}])==[]
    malformed={**findings[0],'source_modes':None,'source_url':{'unexpected':'object'}}
    bounded=qualification_feedback([malformed])[0]
    assert bounded['source_modes']==[] and bounded['source_url'] is None
