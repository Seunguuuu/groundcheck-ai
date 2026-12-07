"""Replay current rules on KNOWN cached model predictions, not new inference/gold."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.services.relation_audit import audit_relations, apply_relation_policy
from app.services.verification_policy import comparison_guard
from app.services.nli_evaluation import metrics


def replay(rows, threshold):
    results=[]
    for row in rows:
        audit=audit_relations(row['hypothesis'],row['premise'])
        effective,held=apply_relation_policy(row['prediction'],audit)
        guard=comparison_guard(row['hypothesis'],row['premise'])
        policy=effective['label'] if not held and not guard and effective['label']!='neutral' and effective['confidence']>=threshold else 'abstain'
        results.append({**row,'policy_label':policy,'relation_audit':audit,'held':held,'guard_reason':guard})
    result=metrics(results)
    result['policy_by_category']={}
    for category in ('event','number','negation','classification'):
        group=[r for r in results if r['category']==category]
        negatives=[r for r in group if r['label']!='supported']
        result['policy_by_category'][category]={
            'n':len(group),'abstained':sum(r['policy_label']=='abstain' for r in group),
            'decided_errors':sum(r['policy_label'] not in {'abstain',r['label']} for r in group),
            'false_support':sum(r['policy_label']=='supported' for r in negatives),
            'non_support_n':len(negatives)}
    return result,results


def run(source,output):
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    summary={'scope':'Known self-authored dev/previous holdout reused. Cached CPU predictions, NOT new inference or independent evaluation.',
        'production_threshold_changed':False,'source_sha256':{},'results':[],
        'code_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [Path(__file__),
            Path(__file__).resolve().parents[1]/'app/services/relation_audit.py',
            Path(__file__).resolve().parents[1]/'app/services/verification_policy.py']}}
    for path in sorted(Path(source).glob('*-*.json')):
        data=json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(data,dict) or 'cases' not in data or 'model' not in data: continue
        summary['source_sha256'][path.name]=hashlib.sha256(path.read_bytes()).hexdigest()
        for threshold in (.8,.9,.95):
            report,rows=replay(data['cases'],threshold)
            summary['results'].append({'model':data['model'],'split':data['split'],'threshold':threshold,'metrics':report})
            (output/f'{path.stem}-t{threshold}.json').write_text(json.dumps({'metrics':report,'cases':rows},ensure_ascii=False,indent=2),encoding='utf-8')
    if not summary['results']: raise ValueError('No cached predictions found')
    (output/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps([{'model':r['model']['role'],'split':r['split'],'threshold':r['threshold'],
        'wrong_support':r['metrics']['guarded_false_support_n'],'abstention':r['metrics']['policy_abstention_rate']}
        for r in summary['results'] if r['threshold']==.8],ensure_ascii=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--source',required=True);parser.add_argument('--output',required=True)
    args=parser.parse_args();run(args.source,args.output)
