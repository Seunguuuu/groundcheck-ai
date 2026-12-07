"""Score explicit A relation judgments against frozen v70 outputs; no inference."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.compare_nli_candidates_v70 import validate_plan
from app.services.nli_evaluation import LABELS,digest
from app.services.evidence_trace import valid_input_snapshot


def score(plan,review,reports):
    validate_plan(plan)
    if not isinstance(review,dict) or review.get('plan_sha256')!=plan['plan_sha256'] or not isinstance(review.get('pairs'),list):raise ValueError('Review plan mismatch')
    expected={p['id']:p['input_snapshot'] for p in plan['observed_pairs']};human={}
    for row in review['pairs']:
        i=row.get('id');s=expected.get(i)
        if not s or i in human or any(row.get(k)!=s[k] for k in ('premise','hypothesis','input_sha256')):raise ValueError('Review identity mismatch')
        label=row.get('human_label')
        if label is not None and (not isinstance(label,str) or label not in {*LABELS,'unreviewable'}):raise ValueError('Invalid human label')
        human[i]=label
    if set(human)!=set(expected):raise ValueError('Missing review identities')
    confirmed=review.get('review_status')=='confirmed'
    if confirmed and (any(v is None for v in human.values()) or review.get('reviewer_id')!='A'):raise ValueError('Incomplete A confirmation')
    specs={s['role']:s for s in plan['models']};seen=set();results=[]
    for report in reports:
        spec=report.get('model') or {};role=spec.get('role')
        if role not in specs or spec!=specs[role] or role in seen or report.get('plan_sha256')!=plan['plan_sha256']:raise ValueError('Model identity mismatch')
        seen.add(role);pred={}
        for row in report.get('observed_pairs',[]):
            i=row.get('id');s=expected.get(i);snapshot=row.get('input_snapshot')
            if not s or i in pred or not valid_input_snapshot(snapshot) or snapshot!=s:raise ValueError('Prediction input mismatch')
            raw=row.get('prediction');pred[i]=None
            if raw is not None:
                import math
                if not isinstance(raw,dict):raise ValueError('Invalid raw prediction')
                probs=raw.get('probabilities',{});label=raw.get('label');confidence=raw.get('confidence')
                if (not isinstance(label,str) or label not in LABELS or not isinstance(probs,dict) or set(probs)!=set(LABELS) or type(confidence) not in {int,float}
                    or any(type(v) not in {int,float} or not math.isfinite(v) or not 0<=v<=1 for v in probs.values())
                    or abs(sum(probs.values())-1)>.001 or abs(confidence-probs[label])>.001
                    or not math.isfinite(confidence) or probs[label]<max(probs.values())):raise ValueError('Invalid raw prediction')
                pred[i]=label
        matrix={a:{b:0 for b in LABELS} for a in LABELS};rows=[]
        if confirmed:
            rows=[(v,pred.get(i)) for i,v in human.items() if v in LABELS and pred.get(i) in LABELS]
            for a,b in rows:matrix[a][b]+=1
        negatives=[(a,b) for a,b in rows if a!='supported']
        results.append({'model':spec,'available_predictions':sum(v in LABELS for v in pred.values()),'scored_n':len(rows),
            'A_agreement':sum(a==b for a,b in rows)/len(rows) if rows else None,
            'false_support_n':sum(b=='supported' for a,b in negatives) if rows else None,
            'confusion_matrix':matrix if rows else None})
    return {'schema':'single-A-observed-score-v71','plan_sha256':plan['plan_sha256'],
        'planned_n':len(expected),'completed_human_labels':sum(v is not None for v in human.values()),
        'review_confirmed':confirmed,'reviewer_count':1 if confirmed else 0,
        'dataset_role':'previously_observed_development_diagnostics_not_private_holdout',
        'models':results,'missing_models':sorted(set(specs)-seen),'production_model_changed':False,
        'selected_model':None,'paid_api_calls':0,'new_inference_calls':0}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('plan','review','output'):parser.add_argument('--'+name,required=True)
    parser.add_argument('--reports',nargs='+',required=True);args=parser.parse_args()
    paths=[args.plan,args.review,*args.reports]
    values=[json.loads(Path(p).read_text(encoding='utf-8-sig')) for p in paths]
    result=score(values[0],values[1],values[2:]);result['file_hashes']={p:digest(Path(p).read_bytes()) for p in paths}
    with Path(args.output).open('x',encoding='utf-8') as stream:json.dump(result,stream,ensure_ascii=False,indent=2)
    print(json.dumps({'confirmed':result['review_confirmed'],'completed':result['completed_human_labels'],
        'planned':result['planned_n'],'paid_api_calls':0,'new_inference_calls':0}))
