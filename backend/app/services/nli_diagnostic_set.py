"""Freeze observed input pairs, never reuse model predictions as gold labels."""
from app.services.evidence_trace import valid_input_snapshot
from app.services.nli_evaluation import digest
import json


def fingerprint(value):
    return digest(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode())


def collect_pairs(records):
    pairs={}
    for source,record in records:
        result=record.get('result',{})
        entries=[check for v in result.get('verdicts',[]) for check in v.get('relation_checks',[])]
        entries+=result.get('answer_coverage',{}).get('polarity_audit',{}).get('comparisons',[])
        for entry in entries:
            raw=entry.get('raw_prediction') or {}
            normal=raw.get('input_preprocessing') or {}
            snapshots=[('observed_original',entry.get('input_snapshot'))]
            if normal.get('changed'):snapshots.append(('observed_model_input',normal.get('model_input')))
            for variant,snapshot in snapshots:
                if not valid_input_snapshot(snapshot):continue
                key=snapshot['input_sha256']
                row=pairs.setdefault(key,{'id':'pair-'+key[:20],'input_snapshot':snapshot,'origins':[]})
                origin={'source':source,'case_id':record.get('id'),'variant':variant}
                if origin not in row['origins']:row['origins'].append(origin)
    return sorted(pairs.values(),key=lambda x:x['id'])


def validate_plan(plan):
    body={k:v for k,v in plan.items() if k!='plan_sha256'}
    if plan.get('schema')!='observed-nli-diagnostics-v46' or fingerprint(body)!=plan.get('plan_sha256'):
        raise ValueError('Invalid frozen plan')
    pairs=plan.get('pairs',[])
    if not pairs or len({x['id'] for x in pairs})!=len(pairs):raise ValueError('Pair identity')
    for row in pairs:
        snap=row.get('input_snapshot')
        if not valid_input_snapshot(snap) or row['id']!='pair-'+snap['input_sha256'][:20]:raise ValueError('Input changed')
    return plan
