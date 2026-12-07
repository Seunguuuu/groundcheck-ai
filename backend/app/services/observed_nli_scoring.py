"""Single-A vs frozen model outputs. No synthetic humans, gold or winner."""
import math
from app.services.nli_diagnostic_set import validate_plan

LABELS={'supported','refuted','neutral'}
CATEGORIES={'event','number','negation','classification','unassigned'}


def score_observed(plan,review,reports):
    validate_plan(plan)
    if not isinstance(review,dict) or not isinstance(review.get('pairs'),list):raise ValueError('Review schema')
    if review.get('plan_sha256')!=plan['plan_sha256']:raise ValueError('Review plan mismatch')
    expected={r['id']:r['input_snapshot'] for r in plan['pairs']}
    human={}
    for row in review.get('pairs',[]):
        identity=row.get('id');snap=expected.get(identity)
        if (not snap or identity in human or row.get('input_sha256')!=snap['input_sha256']
            or row.get('premise')!=snap['premise'] or row.get('hypothesis')!=snap['hypothesis']):
            raise ValueError('Review input identity mismatch')
        label=row.get('human_label');category=row.get('category') or 'unassigned'
        if label is not None and (not isinstance(label,str) or label not in LABELS|{'unreviewable'}):raise ValueError('Human label')
        if not isinstance(category,str) or category not in CATEGORIES:raise ValueError('Category')
        human[identity]={'label':label,'category':category}
    if set(human)!=set(expected):raise ValueError('Incomplete review identities')
    completed=sum(r['label'] is not None for r in human.values())
    confirmed=review.get('review_status')=='confirmed'
    if confirmed and completed!=len(expected):raise ValueError('Unreviewed rows cannot be confirmed')
    if completed and (not isinstance(review.get('reviewer_id'),str) or not review['reviewer_id'].strip()):raise ValueError('Reviewer A identity required')
    specs={r['role']:r for r in plan['models']};seen=set();models=[]
    for report in reports:
        spec=report.get('model',{});role=spec.get('role')
        if (role not in specs or role in seen or spec!=specs[role] or report.get('plan_sha256')!=plan['plan_sha256']):
            raise ValueError('Model/run identity mismatch')
        seen.add(role);predictions={}
        for row in report.get('pairs',[]):
            if report.get('status')=='unavailable_locally' and 'id' not in row:continue
            identity=row.get('id');snap=expected.get(identity)
            if not snap or identity in predictions:raise ValueError('Prediction identity')
            prediction=row.get('prediction')
            predictions[identity]=None
            if prediction is None:continue
            if not isinstance(prediction,dict):raise ValueError('Prediction schema')
            if row.get('premise')!=snap['premise'] or row.get('hypothesis')!=snap['hypothesis']:raise ValueError('Prediction input changed')
            label=prediction.get('label');prob=prediction.get('probabilities',{})
            confidence=prediction.get('confidence')
            if (not isinstance(label,str) or label not in LABELS or not isinstance(prob,dict) or set(prob)!=LABELS or type(confidence) not in {int,float}
                or not math.isfinite(confidence) or not 0<=confidence<=1
                or any(type(v) not in {int,float} or not math.isfinite(v) or not 0<=v<=1 for v in prob.values())
                or abs(sum(prob.values())-1)>.001 or abs(confidence-prob[label])>.001
                or prob[label]<max(prob.values())-.0001):raise ValueError('Prediction probabilities')
            predictions[identity]=label
        rows=[(r['label'],predictions.get(i),r['category']) for i,r in human.items()
              if confirmed and r['label'] in LABELS and predictions.get(i) in LABELS]
        matrix={a:{b:0 for b in sorted(LABELS)} for a in sorted(LABELS)}
        for a,b,_ in rows:matrix[a][b]+=1
        negatives=[r for r in rows if r[0]!='supported']
        models.append({'model':spec,'n':len(rows),'model_predictions_available':sum(x in LABELS for x in predictions.values()),
            'a_model_agreement':sum(a==b for a,b,_ in rows)/len(rows) if rows else None,
            'false_support_rate':sum(b=='supported' for _,b,_ in negatives)/len(negatives) if negatives else None,
            'confusion_matrix':matrix if rows else None,
            'by_category':[{'category':c,'n':len(part),'errors':sum(a!=b for a,b,_ in part),
                'error_rate':sum(a!=b for a,b,_ in part)/len(part)}
                for c in sorted(CATEGORIES) if (part:=[r for r in rows if r[2]==c])]})
    return {'schema':'observed-nli-A-score-v48','plan_sha256':plan['plan_sha256'],
        'dataset_role':plan['dataset_role'],'review_protocol':'single_A',
        'reviewer_count':1 if completed else 0,'reviewer_id':review.get('reviewer_id'),
        'reviewer_identity_verification':'self_reported_not_independent_verification',
        'planned_pairs':len(expected),'completed_reviews':completed,'review_confirmed':confirmed,
        'unreviewable_pairs':sum(r['label']=='unreviewable' for r in human.values()),
        'models':models,'missing_models':sorted(set(specs)-seen),'selected_model':None,
        'production_model_changed':False,'paid_api_calls':0,
        'note':'단일 A의 확정 검수와 동일 입력의 보존된 원시 NLI만 비교합니다. 개발 오류 사례는 대표 정확도·독립 2인 합의·전체 파이프라인 성능이 아닙니다.'}
