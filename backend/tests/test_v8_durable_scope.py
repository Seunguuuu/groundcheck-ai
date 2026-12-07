import os
import uuid
from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi.testclient import TestClient
import app.main as api
from app.repository import Repository
from app.services.review_versions import answer_version, review_version
from app.services.question_coverage import answer_scope_issues
from app.services.nli import input_limit_result
from app.services.verification_policy import comparison_guard
from app.graph import VerificationGraph
from types import SimpleNamespace


def specimen():
    claim_id=str(uuid.uuid4())
    verdict={'id':claim_id,'claim':'달은 암석질 천체이다.','label':'neutral','confidence':.9,
        'probabilities':{'supported':.05,'refuted':.05,'neutral':.9},'explanation':'자동테스트 전용',
        'verification_method':'nli','retrieval_score':1,'human_reviewed':False,
        'relation_checks':[{'source':'시험 전용 구간 기록','held':True,'audit':{},
            'raw_prediction':{'input_limit_exceeded':True,'window_diagnostics':[],
                'window_summary':{'complete':False,'conflict':False,'evaluated_windows':0}}}]}
    return {'thread_id':str(uuid.uuid4()),'question':'[v8 자동테스트] 달 구성',
        'answer':verdict['claim'],'initial_answer':'처음 답변','status':'needs_review','iteration':1,
        'verdicts':[verdict],'source_verdicts':[], 'answer_coverage':{'status':'answered'},
        'revision_history':[{'iteration':1,'answer':verdict['claim'],'verdicts':[verdict.copy()]}]}


def decision(state):
    return [{'claim_id':state['verdicts'][0]['id'],'label':'neutral','comment':'자동테스트 가상 검수 · 실제 사람 정답 아님'}]


def test_review_version_checks_and_preserves_old_prediction():
    state=specimen()
    with pytest.raises(ValueError): review_version(state,decision(state),'0'*64)
    with pytest.raises(ValueError): review_version(state,decision(state)*2)
    with pytest.raises(ValueError): review_version(state,[{'claim_id':'old-version','label':'supported'}])
    result=review_version(state,decision(state),answer_version(state['answer']))
    assert result['status']=='completed'
    assert result['revision_history'][:-1]==state['revision_history']
    assert result['revision_history'][-1]['review_decisions'][0]['comment'].startswith('자동테스트')
    assert state['verdicts'][0]['human_reviewed'] is False
    with pytest.raises(ValueError): review_version(result,decision(state))


def test_scope_and_token_boundaries():
    assert answer_scope_issues('달은 치즈로 만들어졌나요?', ['달은 층상 구조이다.'])==[]
    assert answer_scope_issues('달은 치즈로 만들어졌나요?', ['지구는 핵을 가지고 있다.'])
    assert answer_scope_issues('좋은 시를 써줘', ['지구는 아름답다.'])==[]
    assert input_limit_result(512) is None
    result=input_limit_result(513)
    assert result['label']=='neutral' and result['confidence']==0 and result['input_limit_exceeded']


def test_actual_smoke_classification_error_is_ineligible_for_auto_support():
    # Actual raw model smoke incorrectly supports this pair at ~.997.
    assert comparison_guard('태양은 행성입니다.', '태양은 항성입니다.')
    assert comparison_guard('태양은 항성입니다.', '태양은 항성입니다.') is None


def test_memory_review_rejects_wrong_answer_version_without_invoke():
    state=specimen()
    graph=VerificationGraph.__new__(VerificationGraph)
    graph.graph=SimpleNamespace(get_state=lambda _:SimpleNamespace(values=state,next=('human_review',)),
        invoke=lambda *a,**kw:pytest.fail('Wrong version must not resume graph'))
    with pytest.raises(ValueError,match='버전'):
        graph.resume(state['thread_id'],decision(state),'0'*64)


@pytest.fixture
def saved():
    if os.getenv('TEST_DATABASE')!='1': pytest.skip('Explicit PostgreSQL opt-in required')
    repo=Repository();repo.initialize();state=specimen()
    assert repo.save_run(state)
    try: yield repo,state
    finally:
        with repo._connect() as conn:
            conn.execute('DELETE FROM verification_runs WHERE id=%s',(state['thread_id'],))


def test_restart_restore_and_review_do_not_call_graph(saved,monkeypatch):
    repo,state=saved
    monkeypatch.setattr(api,'repository',repo)
    with TestClient(api.app) as client:
        monkeypatch.setattr(api.verification_graph,'resume',lambda *a:pytest.fail('Saved review must not require graph checkpoint'))
        result=client.get('/verify/'+state['thread_id'])
        assert result.status_code==200
        assert result.json()['question']==state['question']
        assert result.json()['verdicts'][0]['relation_checks']==state['verdicts'][0]['relation_checks']
        version=result.json()['answer_version']
        wrong=client.post('/verify/'+state['thread_id']+'/review',json={'decisions':decision(state),'expected_answer_version':'0'*64})
        assert wrong.status_code==409
        reviewed=client.post('/verify/'+state['thread_id']+'/review',json={'decisions':decision(state),'expected_answer_version':version})
        assert reviewed.status_code==200 and reviewed.json()['persisted']
        assert '재실행 없음' in reviewed.json()['engine']
        assert reviewed.json()['revision_history'][:-1]==state['revision_history']
        assert client.post('/verify/'+state['thread_id']+'/review',json={'decisions':decision(state)}).status_code==409
    stored=repo.get_run(state['thread_id'])
    assert len(stored['reviews'])==1 and stored['status']=='completed'


def test_concurrent_duplicate_review_commits_exactly_once(saved):
    repo,state=saved
    def submit():
        try: repo.review_saved_run(state['thread_id'],decision(state));return 'committed'
        except ValueError: return 'rejected'
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:submit(),range(2)))
    assert sorted(results)==['committed','rejected']
    stored=repo.get_run(state['thread_id'])
    assert len(stored['reviews'])==1 and len(stored['revision_history'])==2
