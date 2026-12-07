"""Version-frozen completion evaluation; never treat model scores as gold."""
from hashlib import sha256
from statistics import median
from math import isfinite,ceil
from app.services.verification_contract import verification_contract


def _hash(text):return sha256(text.encode()).hexdigest()


def summarize_completion(records):
    if not records:return {'planned':0,'automatic_rate':None,'human_error_rate':None,'by_type':{}}
    ids=[r.get('id') for r in records]
    if any(not isinstance(i,str) or not i for i in ids) or len(set(ids))!=len(ids):raise ValueError('unique case IDs required')
    versions=set();rows=[]
    for row in records:
        r=row.get('result');r=r if isinstance(r,dict) else None
        q=row.get('question') or (r or {}).get('question')
        if not isinstance(q,str) or not q.strip():raise ValueError('question required')
        if r and r.get('question')!=q:raise ValueError('result question mismatch')
        version=(r or {}).get('pipeline_version') or row.get('pipeline_version') or row.get('pipelineVersion')
        if r and not isinstance(version,str):raise ValueError('executed version required')
        if r:versions.add(version)
        automatic=bool(r and r.get('status')=='completed' and r.get('completion_kind')=='automatic_verified')
        facts=bool(r and isinstance(r.get('verdicts'),list) and r['verdicts'])
        answer=(r or {}).get('answer');human=row.get('human_review') or {}
        if not isinstance(human,dict):raise ValueError('human review must be an object')
        if automatic and (not facts or not isinstance(answer,str) or not answer.strip()):
            raise ValueError('automatic completion without an answer/claims')
        bound=(isinstance(answer,str) and human.get('question_sha256')==_hash(q)
            and human.get('answer_sha256')==_hash(answer))
        adequacy=human.get('adequacy') if bound else None
        if adequacy not in {'appropriate','inappropriate','unverifiable'}:adequacy=None
        ms=row.get('elapsed_ms',row.get('elapsedMs'));ms=ms if type(ms) in {float,int} and isfinite(ms) and ms>=0 else None
        rows.append({'id':row['id'],'question_sha256':_hash(q),'automatic':automatic,'facts':facts,
            'executed':r is not None,'needs_review':bool(r and r.get('status')=='needs_review'),
            'attempted':bool(r or row.get('error') or row.get('jobStatus') in {'failed','interrupted','succeeded'}),
            'failed':bool(row.get('error') or row.get('status')=='failed' or row.get('jobStatus')=='failed'),
            'human':adequacy,'stale_review':bool(human and not bound),'ms':ms,
            'type':verification_contract(q)['kind']})
    if len(versions)>1:raise ValueError('mixed versions are not a frozen benchmark')
    by_type={}
    for row in rows:
        entry=by_type.setdefault(row['type'],{'n':0,'automatic':0,'needs_review':0,'facts':0})
        entry['n']+=1
        for key in ['automatic','needs_review','facts']:entry[key]+=int(row[key])
    auto=sum(r['automatic'] for r in rows);times=sorted(r['ms'] for r in rows if r['executed'] and r['ms'] is not None)
    judged=[r for r in rows if r['automatic'] and r['human'] in {'appropriate','inappropriate'}]
    wrong=sum(r['human']=='inappropriate' for r in judged)
    attempted=sum(r['attempted'] for r in rows)
    return {'planned':len(rows),'version':next(iter(versions),None),'executed':sum(r['executed'] for r in rows),
        'attempted':attempted,'fact_answers':sum(r['facts'] for r in rows),'automatic_completed':auto,
        'automatic_rate':auto/len(rows) if attempted==len(rows) else None,
        'needs_review':sum(r['needs_review'] for r in rows),'execution_errors':sum(r['failed'] for r in rows),
        'human_judged_automatic':len(judged),'human_inappropriate_automatic':wrong,
        'human_unverifiable_automatic':sum(r['automatic'] and r['human']=='unverifiable' for r in rows),
        'stale_human_reviews_excluded':sum(r['stale_review'] for r in rows),
        'human_error_rate':wrong/len(judged) if judged else None,
        'timing_n':len(times),'median_ms':median(times) if times else None,
        'p95_ms':times[ceil(.95*len(times))-1] if times else None,'by_type':by_type,
        'note':'자동 완료율은 정확도가 아닙니다. 사람 오류율은 같은 질문·답변 해시에 연결된 사람 검수만 사용합니다.'}


def compare_frozen(before,after):
    left={r['id']:r for r in before};right={r['id']:r for r in after}
    if len(left)!=len(before) or len(right)!=len(after) or set(left)!=set(right):raise ValueError('paired case IDs required')
    for id,a in left.items():
        if a.get('question')!=right[id].get('question'):raise ValueError('paired questions differ')
    a,b=summarize_completion(before),summarize_completion(after)
    measured=before and a['automatic_rate'] is not None and b['automatic_rate'] is not None
    return {'before':a,'after':b,'automatic_delta_points':100*(b['automatic_rate']-a['automatic_rate']) if measured else None,
        'accuracy_improvement_claimed':False,'note':'동일 질문의 처리 변화입니다. 정확도 개선은 별도의 같은 답변 사람 검수가 필요합니다.'}
