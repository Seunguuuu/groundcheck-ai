"""Fixed-plan attribute guard ablation; no model/search calls or policy edits."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.services.attribute_scope import attribute_scope_guard
from app.services.verification_policy import comparison_guard
from app.services.relation_audit import audit_relations,apply_relation_policy
from scripts.evaluate_reviewed_nli import validate_locked
from scripts.compare_nli_models import save_new

ROOT=Path(__file__).resolve().parents[2]


def verify_plan(plan,reviewed):
    rows=validate_locked(reviewed)
    for relative,expected in plan['data_and_code_sha256'].items():
        actual=hashlib.sha256((ROOT/relative.replace('\\','/')).read_bytes()).hexdigest()
        if actual!=expected: raise ValueError('Frozen plan file changed: '+relative)
    source=json.loads((ROOT/'public/evaluation/nli-scope-v3.json').read_text(encoding='utf-8'))
    expected={r['id']:(r['family'],r['category'],r['premise'],r['hypothesis']) for r in source['cases']}
    actual={r['id']:(r['family'],r['category'],r['premise'],r['hypothesis']) for r in rows}
    if actual!=expected or len(rows)!=plan['cases']: raise ValueError('Reviewed text differs from planned data')
    return rows


def policy(row,enabled):
    effective,held=apply_relation_policy(row['prediction'],audit_relations(row['hypothesis'],row['premise']))
    if enabled:
        guard=comparison_guard(row['hypothesis'],row['premise'])
    else:
        # Isolated evaluation process only. Restore immediately; no API mutation.
        with patch('app.services.verification_policy.attribute_scope_guard',return_value=None):
            guard=comparison_guard(row['hypothesis'],row['premise'])
    return effective['label'] if not held and not guard and effective['confidence']>=.8 and effective['label']!='neutral' else 'abstain'


def summarize(rows):
    definite=[r for r in rows if r['label']!='neutral']
    false_holds=[r for r in definite if r['attribute_guard_reason']]
    previously_decided=[r for r in definite if r['without_attribute_guard']!='abstain']
    added=[r for r in previously_decided if r['with_attribute_guard']=='abstain']
    result={'n':len(rows),'human_decidable_n':len(definite),
        'new_guard_false_hold_n':len(false_holds),
        'new_guard_false_hold_rate':len(false_holds)/len(definite) if definite else None,
        'previously_decided_human_decidable_n':len(previously_decided),
        'additional_policy_abstention_n':len(added),
        'additional_policy_abstention_rate':len(added)/len(previously_decided) if previously_decided else None}
    for key in ('without_attribute_guard','with_attribute_guard'):
        decided=[r for r in rows if r[key]!='abstain']
        wrong=[r for r in decided if r[key]!=r['label']]
        result[key]={'decided_n':len(decided),'wrong_decision_n':len(wrong),
            'false_decision_rate':len(wrong)/len(decided) if decided else None,
            'abstained_n':len(rows)-len(decided),
            'abstention_rate':1-len(decided)/len(rows) if rows else None}
    return result


def run(args):
    plan=json.loads(Path(args.plan).read_text(encoding='utf-8'))
    reviewed=json.loads(Path(args.input).read_text(encoding='utf-8'))
    gold=verify_plan(plan,reviewed)
    if args.check_only:
        print(json.dumps({'frozen_plan_matches':True,'reviewed_cases':len(gold),'independent_review':False}));return
    output=Path(args.output)
    if output.exists():raise ValueError('Refusing to overwrite results')
    output.mkdir(parents=True)
    source=Path(args.source)
    planned_models=json.loads((ROOT/'examples/nli-evaluation/models-v1.json').read_text(encoding='utf-8'))
    results=[]
    for spec in planned_models:
        path=source/(spec['role']+'.json');data=json.loads(path.read_text(encoding='utf-8'))
        if data['model']!=spec:raise ValueError('Model revision differs from plan')
        expected={r['id']:(r['premise'],r['hypothesis'],r['label']) for r in gold}
        actual={r['id']:(r['premise'],r['hypothesis'],r['label']) for r in data['cases']}
        if expected!=actual or len(data['cases'])!=len(gold):raise ValueError('Prediction input mismatch')
        rows=[{**r,'without_attribute_guard':policy(r,False),'with_attribute_guard':policy(r,True),
            'attribute_guard_reason':attribute_scope_guard(r['hypothesis'],r['premise'])} for r in data['cases']]
        report={'model':spec,'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
            'metrics':summarize(rows),'cases':rows}
        save_new(output/(spec['role']+'.json'),report)
        results.append({k:v for k,v in report.items() if k!='cases'})
    save_new(output/'summary.json',{'scope':'Fixed policy, self-authored 12-case diagnostic, user-reported co-review A/B, not independent blind evaluation',
        'plan':plan,'dataset_sha256':reviewed['dataset_sha256'],'reviewer_b_report':reviewed['reviewer_b_report'],
        'scorer_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'policy_changed_during_evaluation':False,'results':results})
    print(json.dumps(results,ensure_ascii=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan',required=True);parser.add_argument('--input',required=True)
    parser.add_argument('--check-only',action='store_true');parser.add_argument('--source');parser.add_argument('--output')
    run(parser.parse_args())
