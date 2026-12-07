"""Real SQL + API QA on the isolated synthetic database ONLY; never inference."""
from copy import deepcopy
import json
from urllib.parse import urlsplit
import uuid

from fastapi.testclient import TestClient
import app.main as api
from app.config import settings
from app.repository import Repository
from app.services.review_versions import answer_version
from app.services.verdict_provenance import annotate_verdicts


assert urlsplit(settings.database_url).path == '/v32_synthetic_qa', 'Refusing non-QA database'
class NoInference:
    def invoke(self,*a,**k):
        raise AssertionError('QA must not invoke LLM/search/NLI')
    resume = invoke
    def close(self):
        pass

repo = Repository()
api.repository = repo
api.VerificationGraph = NoInference
checks = []
answer = 'Synthetic statement, not factual evidence.'
original_claim = {'id':str(uuid.uuid4()),'claim':answer,'label':'refuted','confidence':.99,
    'probabilities':{'supported':.005,'refuted':.99,'neutral':.005},
    'explanation':'Synthetic automatic refutation','verification_method':'nli','human_reviewed':False}
state = {'thread_id':str(uuid.uuid4()),'question':'SYNTHETIC QA ONLY','answer':answer,
    'status':'needs_review','iteration':0,'verdicts':[original_claim], 'source_verdicts':[],
    'revision_history':[{'answer':answer,'iteration':0,'verdicts':[deepcopy(original_claim)]}],
    'answer_coverage':{'status':'answered','pipeline_version':'synthetic-qa-v32'}}
state = annotate_verdicts(state)
with TestClient(api.app) as client:
    assert repo.save_run(state)
    before = client.get('/verify/'+state['thread_id']).json()
    assert before['verdicts'][0]['automatic_verdict']['label']=='refuted'
    response = client.post('/verify/'+state['thread_id']+'/review',json={
        'expected_answer_version':answer_version(answer),
        'decisions':[{'claim_id':original_claim['id'],'label':'supported','comment':'Synthetic human support'}]})
    assert response.status_code == 200, response.text
    reviewed=response.json()
    for result in [reviewed,client.get('/verify/'+state['thread_id']).json()]:
        verdict=result['verdicts'][0]
        assert verdict['label']=='supported'  # Compatibility/effective field.
        assert verdict['automatic_verdict']['label']=='refuted'
        assert verdict['automatic_verdict']['confidence']==.99
        assert verdict['human_decision']=={'label':'supported','comment':'Synthetic human support'}
        assert result['completion_kind']=='human_reviewed'
        assert not result['response_delivery']['automatic_verification_completed']
    checks.append('POST review and GET restore preserve original refuted99 vs human supported')
    detail=client.get('/history/'+state['thread_id']).json()
    assert detail['verdicts'][0]['automatic_verdict']['label']=='refuted'
    assert detail['verdicts'][0]['human_decision']['comment']=='Synthetic human support'
    assert repo.save_run(state)
    assert repo.get_run(state['thread_id'])['verdicts'][0]['human_decision']['label']=='supported'
    checks.append('history projection and repeated initial save preserve human review')

    legacy={**state,'thread_id':str(uuid.uuid4()),'status':'completed','revision_history':[],
        'verdicts':[{**original_claim,'id':str(uuid.uuid4()),'label':'supported','human_reviewed':True}]}
    assert repo.save_run(legacy)
    unknown=client.get('/verify/'+legacy['thread_id']).json()
    assert unknown['verdicts'][0]['automatic_verdict'] is None
    assert unknown['completion_kind']=='human_reviewed'
    assert not unknown['response_delivery']['automatic_verification_completed']
    checks.append('reviewed legacy with no original remains unknown and nonautomatic')

    history_only={**legacy,'thread_id':str(uuid.uuid4()),
        'verdicts':[{**legacy['verdicts'][0],'id':str(uuid.uuid4()),'human_reviewed':False}]}
    history_only['revision_history']=[{'phase':'human_review','answer':answer,'iteration':0,
        'verdicts':deepcopy(history_only['verdicts']),
        'review_decisions':[{'claim_id':history_only['verdicts'][0]['id'],'label':'supported','comment':'Synthetic historic review'}]}]
    assert repo.save_run(history_only)
    recovered=client.get('/verify/'+history_only['thread_id']).json()
    assert recovered['completion_kind']=='human_reviewed'
    assert recovered['verdicts'][0]['automatic_verdict'] is None

    automatic={**state,'thread_id':str(uuid.uuid4()),'status':'completed','revision_history':[],
        'verdicts':[{**original_claim,'id':str(uuid.uuid4()),'label':'supported',
            'probabilities':{'supported':.99,'refuted':.005,'neutral':.005}}]}
    assert repo.save_run(automatic)
    report=client.get('/reports').json()
    assert report['total_runs']==4
    assert report['human_completed']==3
    assert report['auto_completed']==1
    assert report['effective_answer_labels']==report['answer_labels']
    checks.append('reports exclude human flags and human history even without a human_reviews row')
print(json.dumps({'passed':True,'isolatedDatabase':'v32_synthetic_qa','syntheticRows':4,
    'productionRowsTouched':0,'paidApiCalls':0,'checks':checks},ensure_ascii=False))
