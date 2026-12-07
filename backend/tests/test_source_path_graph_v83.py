"""Graph-level synthetic controls, never real-model or user correctness data."""
import pytest
from dataclasses import replace
from app.graph import VerificationGraph
from app.config import settings
from app.schemas import Evidence
from app.services.question_planning import validate_plan

def prediction(label):
    return {'label':label,'confidence':.99,'model':'unit-test-double',
        'probabilities':{k:.99 if k==label else .005 for k in ['supported','refuted','neutral']}}

@pytest.mark.parametrize('negative',[False,True])
def test_only_explicit_nli_supported_relation_path_can_close_the_question(monkeypatch,negative):
    graph=VerificationGraph();monkeypatch.setattr('app.graph.settings',replace(settings,nli_mode='transformers'))
    q='가람은 누리인가요?';claim='가람은 다온에 속합니다.'
    a=Evidence(id='a',text='가람은 다온에 속한다.',source='fixture',source_type='government',
        source_url='https://www.nasa.gov/a',score=1).model_dump()
    b=Evidence(id='b',text='다온과 누리는 서로 겹치지 않는 분류이다.' if negative else '다온은 누리의 하위 분류이다.',
        source='fixture',source_type='government',source_url='https://www.nasa.gov/b',score=1).model_dump()
    calls=[]
    def predict(p,h):calls.append((p,h));return prediction('neutral' if h=='가람은 누리입니다' else 'supported')
    monkeypatch.setattr(graph.nli,'predict',predict)
    monkeypatch.setattr(graph.llm,'select_question_sentences',lambda q,r,s:[0] if s else [])
    state={'question':q,'answer':claim,'claims':[claim],'claim_evidence':{claim:[a]},'question_evidence':[a,b],
        'question_intents':validate_plan(q,{'intents':[{'subject':'가람','kind':'classification','keywords':[]}]})}
    state.update(graph._verify(state));c=state['answer_coverage']
    assert c['relation_path_verification']['status']=='verified_path'
    assert c['polarity_audit']['direct_nli_audit']['status']=='unconfirmed'
    assert c['polarity_audit']['verified_direct_answer']==('no' if negative else 'yes')
    assert c['status']=='answered' and graph._route_after_verification(state)=='complete'
    assert state['verdicts'][0]['probabilities']['supported']==.99
    graph.close()

def test_infrastructure_and_claim_gap_still_veto_completion(monkeypatch):
    graph=VerificationGraph()
    state={'question':'가람은 누리인가요?','answer':'검사하지 않은 다른 설명입니다.',
        'verdicts':[{'claim':'가람은 누리입니다.','label':'supported','confidence':.99}],
        'answer_coverage':{'status':'answered','relation_path_verification':{'status':'verified_path'}}}
    assert graph._route_after_verification(state)=='human_review'
    graph.close()
