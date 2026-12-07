"""Prepare observed diagnostic pairs; local inference is explicit/cache-only.

No Gemini/Tavily, model download, production configuration change, or fabricated
accuracy. Revisions are pinned by the existing candidate registry.
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.services.nli_diagnostic_set import collect_pairs,fingerprint,validate_plan
from app.services.nli_evaluation import digest

ROOT=Path(__file__).resolve().parents[2]


def read(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def save(path,data):
    with Path(path).open('x',encoding='utf-8') as stream:json.dump(data,stream,ensure_ascii=False,indent=2)


def prepare(args):
    files=[Path(x).resolve() for x in args.results]
    records=[(p.relative_to(ROOT).as_posix(),read(p)) for p in files]
    models=ROOT/'examples/nli-evaluation/models-v1.json'
    code=[Path(__file__),ROOT/'backend/scripts/compare_nli_models.py',
        *sorted((ROOT/'backend/app').rglob('*.py'))]
    hashes={p.relative_to(ROOT).as_posix():digest(p.read_bytes()) for p in [*files,models,*code]}
    plan={'schema':'observed-nli-diagnostics-v46','dataset_role':'development_error_analysis_not_holdout',
        'pairs':collect_pairs(records),'models':read(models),'file_hashes':hashes,
        'preprocessing':'exact_frozen_input_no_rewrite','human_labels_present':False,
        'accuracy':None,'paid_api_calls':0,'inference_executed':False}
    if not plan['pairs']:raise ValueError('No real traced input pairs')
    plan['plan_sha256']=fingerprint(plan)
    output=Path(args.output);output.mkdir(parents=True,exist_ok=False)
    save(output/'frozen-plan.json',plan)
    save(output/'reviewer-A-blind.json',{'plan_sha256':plan['plan_sha256'],
        'note':'실제 두 문장 사이 관계를 검수하세요. 모델 판정은 숨겼으며 모두 미검수입니다.',
        'pairs':[{'id':p['id'],'input_sha256':p['input_snapshot']['input_sha256'],
            'premise':p['input_snapshot']['premise'],'hypothesis':p['input_snapshot']['hypothesis'],
            'human_label':None,'reason':''} for p in plan['pairs']]})
    print(json.dumps({'prepared_pairs':len(plan['pairs']),'models':len(plan['models']),
        'inference_executed':False,'accuracy':None,'paid_api_calls':0}))


def run_local(args):
    plan=validate_plan(read(args.plan))
    for relative,sha in plan['file_hashes'].items():
        path=(ROOT/relative).resolve()
        if not path.is_relative_to(ROOT) or digest(path.read_bytes())!=sha:raise ValueError('Frozen code/input changed: '+relative)
    if plan['models']!=read(ROOT/'examples/nli-evaluation/models-v1.json'):raise ValueError('Model registry mismatch')
    output=Path(args.output);output.mkdir(parents=True,exist_ok=False)
    try:
        import torch
        from transformers import AutoTokenizer,AutoModelForSequenceClassification
    except ImportError:
        save(output/'summary.json',{'status':'runtime_unavailable','predicted_pairs':0,'accuracy':None,
            'paid_api_calls':0,'note':'torch/transformers가 있는 로컬 런타임이 필요합니다. 모델 다운로드나 API 호출은 하지 않았습니다.'})
        print('Local model runtime unavailable; zero inference/API calls.');return
    from compare_nli_models import predict_rows
    torch.set_num_threads(4)
    cases=[{'id':p['id'],'premise':p['input_snapshot']['premise'],
        'hypothesis':p['input_snapshot']['hypothesis']} for p in plan['pairs']]
    counts=[]
    for spec in plan['models']:
        rows=[];model=None;tokenizer=None
        try:
            tokenizer=AutoTokenizer.from_pretrained(spec['id'],revision=spec['revision'],
                local_files_only=True,trust_remote_code=False)
            model=AutoModelForSequenceClassification.from_pretrained(spec['id'],revision=spec['revision'],
                local_files_only=True,trust_remote_code=False).to('cpu').eval()
            for case in cases:
                try:rows.extend(predict_rows(model,tokenizer,[case],torch))
                except Exception as error:rows.append({'id':case['id'],'status':'not_evaluated','error_type':type(error).__name__})
            status='finished'
        except Exception as error:status='unavailable_locally';rows=[{'error_type':type(error).__name__}]
        report={'plan_sha256':plan['plan_sha256'],'model':spec,'status':status,'pairs':rows,
            'accuracy':None,'human_gold_available':False,'paid_api_calls':0,
            'note':'로컬 모델 진단입니다. 사람 정답 라벨이 없어 정확도/오판율/승자를 산출하지 않습니다.'}
        save(output/(spec['role']+'.json'),report)
        counts.append({'role':spec['role'],'status':status,'predicted_pairs':sum('prediction' in p for p in rows)})
        del model,tokenizer
    save(output/'summary.json',{'models':counts,'accuracy':None,'paid_api_calls':0})
    print(json.dumps(counts))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);commands=parser.add_subparsers(dest='command',required=True)
    prep=commands.add_parser('prepare');prep.add_argument('--results',nargs='+',required=True);prep.add_argument('--output',required=True)
    run=commands.add_parser('run-local');run.add_argument('--plan',required=True);run.add_argument('--output',required=True)
    args=parser.parse_args();prepare(args) if args.command=='prepare' else run_local(args)
