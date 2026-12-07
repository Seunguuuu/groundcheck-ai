"""Offline frozen-cohort metrics. No provider, database or inference calls."""
import argparse,json,re,sys
from hashlib import sha256
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.services.completion_benchmark import compare_frozen,summarize_completion

def load(path):
    path=Path(path)
    if path.is_dir():
        frozen=path/'plan-before-inference.json'
        if frozen.is_file():
            plan=json.loads(frozen.read_bytes())
            ledger_path=path/'ledger.json'
            ledger=json.loads(ledger_path.read_bytes()) if ledger_path.is_file() else {}
            if plan.get('schema')=='final-evaluation-plan-v1' or ledger.get('schema')=='final-job-ledger-v1':
                return load_frozen_directory(path,plan,ledger)
        return [json.loads(p.read_bytes()) for p in sorted(path.glob('*.json'))
                if re.fullmatch(r'[A-Za-z]\d{3}\.json',p.name)]
    data=json.loads(path.read_bytes())
    if isinstance(data,list):return data
    if isinstance(data,dict):
        for key in ['records','cases']:
            if isinstance(data.get(key),list):return data[key]
    raise ValueError('Expected case record directory or records/cases array')


def load_frozen_directory(path,plan,ledger):
    cases=plan.get('cases');records=ledger.get('records')
    if (plan.get('schema')!='final-evaluation-plan-v1' or not isinstance(cases,list)
            or not cases or plan.get('planned_cases')!=len(cases) or not isinstance(records,dict)):
        raise ValueError('Invalid frozen cohort')
    body={k:v for k,v in plan.items() if k!='plan_sha256'}
    fingerprint=sha256(json.dumps(body,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
    if plan.get('plan_sha256')!=fingerprint or ledger.get('plan_sha256')!=fingerprint or ledger.get('code_sha256')!=plan.get('code_sha256'):
        raise ValueError('Frozen plan fingerprint mismatch')
    ids=[case.get('id') for case in cases]
    if (any(not isinstance(key,str) or not re.fullmatch(r'[A-Za-z0-9_-]+',key) for key in ids)
            or len(set(ids))!=len(ids) or not set(records).issubset(ids)):
        raise ValueError('Invalid frozen cohort case IDs')
    rows=[]
    for case in cases:
        key=case['id'];record=path/(key+'.json')
        if key not in records:
            if record.exists():raise ValueError('Uncommitted result; recover the runner ledger first: '+key)
            # Keep unsaved/pending cases in the denominator without inventing
            # an execution, failure, or answer from the registration ledger.
            rows.append({'id':key,'question':case['question']})
            continue
        raw=record.read_bytes();row=json.loads(raw)
        if (sha256(raw).hexdigest()!=records[key] or row.get('id')!=key or row.get('question')!=case['question']
                or row.get('plan_sha256')!=fingerprint or row.get('code_sha256')!=plan.get('code_sha256')
                or row.get('pipelineVersion')!=plan.get('pipeline_version')):
            raise ValueError('Frozen result identity or fingerprint mismatch: '+key)
        result=row.get('result')
        if isinstance(result,dict) and result.get('pipeline_version')!=plan.get('pipeline_version'):
            raise ValueError('Result executed version differs from plan: '+key)
        rows.append(row)
    return rows

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--after',required=True)
    parser.add_argument('--before')
    parser.add_argument('--case-id',action='append',help='Explicit paired subset; repeat for each fixed case')
    parser.add_argument('--output',required=True)
    args=parser.parse_args();after=load(args.after);before=load(args.before) if args.before else None
    if args.case_id:
        ids=set(args.case_id)
        if len(ids)!=len(args.case_id):raise ValueError('Repeated subset case ID')
        def subset(rows):
            selected=[r for r in rows if r.get('id') in ids]
            if len(selected)!=len(ids) or {r.get('id') for r in selected}!=ids:raise ValueError('Subset case ID is missing or duplicated')
            return selected
        after=subset(after)
        if before is not None:before=subset(before)
    result=compare_frozen(before,after) if before is not None else summarize_completion(after)
    if args.case_id:result['explicit_subset_case_ids']=args.case_id
    out=Path(args.output);out.parent.mkdir(parents=True,exist_ok=True)
    with out.open('x',encoding='utf-8') as file:json.dump(result,file,ensure_ascii=False,indent=2)
    print(json.dumps({'output':str(out),'paid_requests':0,'planned':len(after)},ensure_ascii=False))
