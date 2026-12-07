"""Single-A reference + unlabeled observed pairs; cache-only model screening.

No private holdout claim, no fabricated gold, no production model selection.
"""
import argparse
from collections import Counter
import gc
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'backend') if (ROOT/'backend').is_dir() else '/app')
from app.services.nli_diagnostic_set import collect_pairs,fingerprint
from app.services.nli_evaluation import digest,metrics,LABELS,CATEGORIES
from app.services.evidence_trace import valid_input_snapshot


def read(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def save(path,value):
    with Path(path).open('x',encoding='utf-8') as stream:json.dump(value,stream,ensure_ascii=False,indent=2)


def reference_rows(data,cohort):
    if (not isinstance(data,dict) or data.get('pending_reconfirmation_ids')
        or not isinstance(data.get('cases'),list) or data.get('reviewed_count')!=len(data['cases'])
        or not data.get('reviewer_alias') or not data.get('review_events')):raise ValueError('Incomplete actual A review')
    rows=[]
    for row in data['cases']:
        if (row.get('label_a') not in LABELS or row.get('category') not in CATEGORIES
            or any(not isinstance(row.get(k),str) or not row[k].strip() for k in ('id','premise','hypothesis','family'))):
            raise ValueError('Reference identity/label')
        rows.append({k:row[k] for k in ('id','premise','hypothesis','family','category','label_a')})
    if len({r['id'] for r in rows})!=len(rows):raise ValueError('Duplicate A identity')
    return {'role':cohort,'reviewer_count':1,'reviewer_id':data['reviewer_alias'],
        'independent_blind_holdout':False,'protocol_caveat':data.get('protocol_caveat') or data.get('note'),
        'cases':rows}


def validate_plan(plan):
    if plan.get('schema')!='nli-candidate-screening-v70' or fingerprint({k:v for k,v in plan.items() if k!='plan_sha256'})!=plan.get('plan_sha256'):
        raise ValueError('Plan identity mismatch')
    if [x['role'] for x in plan['cohorts']]!=['reused_A24_development_reference','reused_A12_scope_reference']:
        raise ValueError('Reference roles changed')
    families=[];pairs=[]
    for cohort in plan['cohorts']:
        if cohort.get('independent_blind_holdout') is not False or cohort.get('reviewer_count')!=1:raise ValueError('Review provenance')
        families.append({r['family'] for r in cohort['cases']})
        pairs.append({(r['premise'],r['hypothesis']) for r in cohort['cases']})
    if families[0]&families[1] or pairs[0]&pairs[1]:raise ValueError('Reference group leakage')
    seen=set()
    for p in plan['observed_pairs']:
        if not valid_input_snapshot(p.get('input_snapshot')) or p['id'] in seen or p.get('human_label') is not None:raise ValueError('Observed input/gold')
        seen.add(p['id'])
    if plan.get('production_model_changed') is not False:raise ValueError('Production change forbidden')
    return plan


def prepare(output):
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    refs=['examples/nli-evaluation/reviewer-a-chat-v2.json','examples/nli-evaluation/scope-v3-reviewer-a-chat.json']
    files=[f'test-results/v{version}-retest-two-20261107/{case}.json' for version in (67,68) for case in ('N001','N002')]
    observed=collect_pairs([(f,read(ROOT/f)) for f in files])
    # Add exact source-source diagnostics, which the older collector omitted.
    for f in files:
        r=read(ROOT/f)
        for research in r['result']['answer_coverage'].get('supplemental_research',[]):
            for row in research.get('comparisons',[]):
                snap=row.get('input_snapshot')
                if valid_input_snapshot(snap) and row.get('forward'):
                    observed.append({'id':'pair-'+snap['input_sha256'][:20],'input_snapshot':snap,
                        'origins':[{'source':f,'case_id':r['id'],'variant':'observed_source_source'}]})
    local='outputs/v69-context-atomic-20261107/로컬검증_감사기록.json'
    for row in read(ROOT/local)['claims']:
        snap=row['input_snapshot']
        observed.append({'id':'pair-'+snap['input_sha256'][:20],'input_snapshot':snap,
            'origins':[{'source':local,'case_id':'N002','variant':'split_generated_fact_diagnostic'}]})
    grouped={}
    for row in observed:
        snap=row['input_snapshot'];item=grouped.setdefault(row['id'],{**row,'origins':[],
            'category':'classification','human_label':None})
        for origin in row['origins']:
            if origin not in item['origins']:item['origins'].append(origin)
    models='examples/nli-evaluation/models-v1.json'
    frozen=[*refs,*files,local,models,'backend/scripts/compare_nli_candidates_v70.py',
        'backend/app/services/nli.py','backend/app/services/nli_evaluation.py',
        'backend/app/services/nli_diagnostic_set.py','backend/app/services/evidence_trace.py']
    plan={'schema':'nli-candidate-screening-v70','cohorts':[
        reference_rows(read(ROOT/refs[0]),'reused_A24_development_reference'),
        reference_rows(read(ROOT/refs[1]),'reused_A12_scope_reference')],
        'observed_pairs':sorted(grouped.values(),key=lambda p:p['id']),
        'models':read(ROOT/models),'file_hashes':{f:digest((ROOT/f).read_bytes()) for f in frozen},
        'device':'cpu','threads':4,'seed':7,'max_tokens':512,
        'model_loading':'local_files_only=True; trust_remote_code=False; pinned revisions',
        'preprocessing':'exact_input_pair_no_rewrite_no_truncation',
        'selection_rule':'no_automatic_winner_or_production_switch',
        'production_model_changed':False,'paid_api_calls':0,'new_downloads':0,
        'fresh_holdout_available':False,'human_labels_for_observed':False}
    plan['plan_sha256']=fingerprint(plan);validate_plan(plan)
    save(output/'frozen-plan.json',plan)
    save(output/'reviewer-A-observed-blind.json',{'plan_sha256':plan['plan_sha256'],
        'reviewer_id':'A','review_status':'pending','dataset_role':'development_observed_not_private_holdout',
        'note':'지지·모순·중립은 두 문장 사이 관계입니다. 후보 모델 점수는 숨겼으며, 과거 노출 가능성이 있어 독립 비공개 검수로 주장하지 않습니다.',
        'pairs':[{'id':p['id'],'input_sha256':p['input_snapshot']['input_sha256'],
            'premise':p['input_snapshot']['premise'],'hypothesis':p['input_snapshot']['hypothesis'],
            'human_label':None,'reason':''} for p in plan['observed_pairs']]})
    print(json.dumps({'frozen':True,'reference_n':[len(c['cases']) for c in plan['cohorts']],
        'observed_n':len(plan['observed_pairs']),'models':len(plan['models']),'paid_api_calls':0}))


def reference_metrics(rows):
    valid=[{**r,'label':r['label_a'],'policy_label':'abstain'} for r in rows if r.get('prediction')]
    raw=metrics(valid)
    result={k:raw.get(k) for k in ('n','accuracy','macro_f1','confusion_matrix','per_class','false_support_n',
        'non_support_n','false_support_rate','confident_false_support_n','confident_false_support_rate','mean_ms','by_category')}
    result.update(planned_n=len(rows),not_evaluated_n=len(rows)-len(valid),
        metric_interpretation='single_A_reference_agreement_not_independent_accuracy')
    return result


def run(plan):
    import os
    if os.environ.get('HF_HUB_OFFLINE')!='1' or os.environ.get('TRANSFORMERS_OFFLINE')!='1':raise ValueError('Offline environment required')
    validate_plan(plan)
    import torch,transformers
    from transformers import AutoTokenizer,AutoModelForSequenceClassification
    from app.services.nli import normalize_probabilities
    torch.manual_seed(plan['seed']);torch.set_num_threads(plan['threads'])
    reports=[]
    for spec in plan['models']:
        print(json.dumps({'event':'loading','role':spec['role']}),flush=True)
        tokenizer=None;model=None;report={'model':spec,'plan_sha256':plan['plan_sha256'],'cohorts':[],
            'observed_pairs':[],'production_model_changed':False,'paid_api_calls':0}
        try:
            t=time.perf_counter()
            tokenizer=AutoTokenizer.from_pretrained(spec['id'],revision=spec['revision'],local_files_only=True,trust_remote_code=False)
            model=AutoModelForSequenceClassification.from_pretrained(spec['id'],revision=spec['revision'],local_files_only=True,trust_remote_code=False).to('cpu').eval()
            report.update(id2label=model.config.id2label,load_seconds=round(time.perf_counter()-t,3))
            def predict(p,h):
                t=time.perf_counter();encoded=tokenizer(p,h,return_tensors='pt',truncation=False)
                tokens=encoded['input_ids'].shape[-1]
                if tokens>plan['max_tokens']:return {'status':'not_evaluated','reason':'token_limit','token_count':tokens}
                if getattr(model.config,'type_vocab_size',None)==1:encoded.pop('token_type_ids',None)
                with torch.inference_mode():probs=torch.softmax(model(**encoded).logits[0],dim=-1).tolist()
                normalized=normalize_probabilities(model.config.id2label,probs);label=max(normalized,key=normalized.get)
                return {'status':'evaluated','prediction':{'label':label,'confidence':normalized[label],'probabilities':normalized},
                    'milliseconds':round((time.perf_counter()-t)*1000,3),'token_count':tokens}
            first=plan['cohorts'][0]['cases'][0];predict(first['premise'],first['hypothesis']) # warmup excluded
            for cohort in plan['cohorts']:
                rows=[{**case,**predict(case['premise'],case['hypothesis'])} for case in cohort['cases']]
                report['cohorts'].append({'role':cohort['role'],'metrics':reference_metrics(rows),'cases':rows})
            for p in plan['observed_pairs']:
                snap=p['input_snapshot']
                report['observed_pairs'].append({'id':p['id'],'input_snapshot':snap,
                    **predict(snap['premise'],snap['hypothesis'])})
            report['status']='finished'
        except Exception as error:report.update(status='failed',error_type=type(error).__name__)
        del model,tokenizer;gc.collect();reports.append(report)
        print(json.dumps({'event':'model_result','report':report},ensure_ascii=False),flush=True)
    print(json.dumps({'event':'complete','plan_sha256':plan['plan_sha256'],'torch':torch.__version__,
        'transformers':transformers.__version__,'models_finished':sum(r['status']=='finished' for r in reports),
        'selected_model':None,'production_model_changed':False,'paid_api_calls':0}),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);subs=parser.add_subparsers(dest='command',required=True)
    prep=subs.add_parser('prepare');prep.add_argument('--output',required=True)
    subs.add_parser('run-stdin');args=parser.parse_args()
    prepare(args.output) if args.command=='prepare' else run(json.load(sys.stdin))
