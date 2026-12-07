"""Freeze synthetic controls separately from real observed diagnostics; no APIs."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.services.evidence_trace import input_snapshot
from app.services.nli_diagnostic_set import fingerprint
from app.services.nli_evaluation import digest

ROOT=Path(__file__).resolve().parents[2]


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',required=True)
    args=parser.parse_args();source=ROOT/'examples/nli-evaluation/controls-v48.json'
    models=ROOT/'examples/nli-evaluation/models-v1.json'
    original=json.loads(source.read_text(encoding='utf-8'));pairs=[]
    for row in original['cases']:
        snap=input_snapshot(row['premise'],row['hypothesis'])
        pairs.append({'id':'pair-'+snap['input_sha256'][:20],'input_snapshot':snap,
            'category':row['category'],'origins':[{'source':source.relative_to(ROOT).as_posix(),
                'case_id':row['id'],'variant':'synthetic_control_not_human_gold'}]})
    code=[Path(__file__),ROOT/'backend/scripts/compare_observed_nli_v46.py',
        ROOT/'backend/scripts/compare_nli_models.py',*sorted((ROOT/'backend/app').rglob('*.py'))]
    plan={'schema':'observed-nli-diagnostics-v46','dataset_role':'synthetic_language_controls_not_holdout',
        'pairs':pairs,'models':json.loads(models.read_text(encoding='utf-8')),
        'file_hashes':{p.relative_to(ROOT).as_posix():digest(p.read_bytes()) for p in [source,models,*code]},
        'human_labels_present':False,'accuracy':None,'paid_api_calls':0,'inference_executed':False,
        'preprocessing':'exact_frozen_input_no_rewrite'}
    plan['plan_sha256']=fingerprint(plan);out=Path(args.output);out.mkdir(parents=True,exist_ok=False)
    with (out/'frozen-plan.json').open('x',encoding='utf-8') as stream:json.dump(plan,stream,ensure_ascii=False,indent=2)
    review={'schema':'observed-review-A-v48','reviewer_id':'A','review_status':'in_progress',
        'plan_sha256':plan['plan_sha256'],'dataset_role':plan['dataset_role'],'pairs':[
            {'id':p['id'],'input_sha256':p['input_snapshot']['input_sha256'],
                'premise':p['input_snapshot']['premise'],'hypothesis':p['input_snapshot']['hypothesis'],
                'human_label':None,'category':p['category'],'reason':''} for p in pairs]}
    with (out/'reviewer-A-blind.json').open('x',encoding='utf-8') as stream:json.dump(review,stream,ensure_ascii=False,indent=2)
    print(json.dumps({'prepared_controls':len(pairs),'paid_api_calls':0,'human_labels':0}))
