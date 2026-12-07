"""Replay policy on already-seen real predictions: regression, not holdout."""
import argparse
import hashlib
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.services.nli_evaluation import metrics
from app.services.relation_audit import audit_relations,apply_relation_policy
from app.services.verification_policy import comparison_guard


def run(source,output):
    source=Path(source);output=Path(output);output.mkdir(parents=True,exist_ok=False)
    summary={'scope':'Known 24-case declared A/B agreement set reused after error inspection. Cached actual CPU predictions; regression, NOT independent improvement measurement.',
        'raw_predictions_changed':False,'production_model_changed':False,'threshold':.8,'results':[],
        'code_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [Path(__file__),
            Path(__file__).resolve().parents[1]/'app/services/attribute_scope.py',
            Path(__file__).resolve().parents[1]/'app/services/verification_policy.py']}}
    for name in ('current_baseline','korean_candidate','multilingual_speed_candidate'):
        path=source/f'{name}.json';data=json.loads(path.read_text(encoding='utf-8'));rows=[]
        for row in data['cases']:
            audit=audit_relations(row['hypothesis'],row['premise'])
            effective,held=apply_relation_policy(row['prediction'],audit)
            guard=comparison_guard(row['hypothesis'],row['premise'])
            policy=effective['label'] if not guard and not held and effective['confidence']>=.8 and effective['label']!='neutral' else 'abstain'
            rows.append({**row,'previous_policy_label':row['policy_label'],'policy_label':policy,
                'relation_audit':audit,'relation_held':held,'guard_reason':guard})
        report={'model':data['model'],'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
            'before':data['metrics'],'after':metrics(rows),'cases':rows}
        (output/f'{name}.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        summary['results'].append({k:v for k,v in report.items() if k!='cases'})
    (output/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    for row in summary['results']:
        print(json.dumps({'model':row['model']['role'],'before':row['before']['policy_abstention_rate'],
            'after':row['after']['policy_abstention_rate'],'decided_n':row['after']['policy_decided_n'],
            'decided_accuracy':row['after']['policy_accuracy_on_decided'],
            'raw_accuracy':row['after']['accuracy']},ensure_ascii=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',required=True);parser.add_argument('--output',required=True)
    args=parser.parse_args();run(args.source,args.output)
