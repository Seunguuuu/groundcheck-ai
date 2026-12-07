"""Run ONLY against the deliberately isolated synthetic v31 QA PostgreSQL.

This script refuses the production database name. It performs no model/search
requests and must be run in a separate network-isolated test container.
"""
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
import json
from urllib.parse import urlsplit
import uuid

import psycopg
from app.config import settings
from app.repository import Repository
from app.services.review_versions import answer_version


assert urlsplit(settings.database_url).path == '/v31_synthetic_qa', 'Refusing non-QA database'
repo = Repository()
assert repo.initialize()
assert repo.probe()['availability'] == 'available'
run_id, claim_id = str(uuid.uuid4()), str(uuid.uuid4())
original = {'thread_id':run_id, 'question':'SYNTHETIC QA ONLY', 'answer':'Synthetic answer.',
    'status':'needs_review','iteration':0,'answer_coverage':{'status':'answered'},
    'verdicts':[{'id':claim_id,'claim':'Synthetic answer.','label':'supported','confidence':.99,
        'probabilities':{'supported':.99,'refuted':.005,'neutral':.005}}], 'source_verdicts':[]}
assert repo.save_run(original)
assert repo.save_run(deepcopy(original))
assert repo.get_run(run_id)['question'] == original['question']
with repo._connect() as connection:
    assert connection.execute('SELECT count(*) FROM verification_runs WHERE id=%s',(run_id,)).fetchone()[0] == 1

# A human update must survive even if an original save is resent afterwards.
decisions = [{'claim_id':claim_id,'label':'refuted','comment':'Synthetic human label, not gold'}]
repo.review_saved_run(run_id, decisions, answer_version(original['answer']))
assert repo.save_run(original)
reviewed = repo.get_run(run_id)
assert reviewed['status'] == 'completed'
assert reviewed['verdicts'][0]['label'] == 'refuted'
assert len(reviewed['reviews']) == 1
assert not repo.save_run({**original,'answer':'Different response must not overwrite'})
assert repo.enabled

# An unavailable connection cannot permanently disable later successful writes.
connect = repo._connect
repo._connect = lambda: (_ for _ in ()).throw(psycopg.OperationalError('Synthetic disconnect'))
assert not repo.save_run({**original,'thread_id':str(uuid.uuid4())})
assert repo.enabled
assert repo.status()['availability'] == 'unavailable'
repo._connect = connect
assert repo.probe()['availability'] == 'available'

concurrent = {**original, 'thread_id':str(uuid.uuid4()),
    'verdicts':[{**original['verdicts'][0],'id':str(uuid.uuid4())}]}
with ThreadPoolExecutor(max_workers=2) as workers:
    assert all(workers.map(lambda _:repo.save_run(concurrent),range(2)))
with repo._connect() as connection:
    assert connection.execute('SELECT count(*) FROM verification_runs WHERE id=%s',(concurrent['thread_id'],)).fetchone()[0] == 1
assert repo.get_report()['total_runs'] == 2
print(json.dumps({'passed':True,'isolatedDatabase':'v31_synthetic_qa','productionRowsTouched':0,
    'paidApiCalls':0,'checks':['insert-once','same-ID retry','human-review preserved','conflict rejected',
        'disconnect/reconnect','concurrent same-ID','report read']},ensure_ascii=False))
