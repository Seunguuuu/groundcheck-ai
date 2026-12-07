"""Freeze user-reported reviewer agreement; do not authenticate independence."""
import argparse
import hashlib
import json
import sys
from copy import deepcopy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.evaluate_reviewed_nli import validate_locked


def freeze(data, reviewer_b, agreement_statement='사용자가 두 번째 검수자의 전 문항 일치를 전달함', review_context='user-reported agreement'):
    if data.get('pending_reconfirmation_ids'):
        raise ValueError('Unresolved review confirmations')
    rows=deepcopy(data['cases'])
    if len(rows)!=data.get('total_source_cases') or len(rows)!=data.get('reviewed_count'):
        raise ValueError('Incomplete first review')
    for row in rows:
        if row.get('reviewer_b') or row.get('label_b'):
            raise ValueError('Refusing to replace an existing second review')
        row['reviewer_b']=reviewer_b
        row['label_b']=row['label_a']
        row['label']=row['label_a']
        row['reviewer_b_provenance']='User-reported full agreement, not direct submission by B'
    result={**deepcopy(data),'version':data.get('version','reviewed')+'-declared-agreement','locked':True,
        'cases':rows,'note':f'사용자 전달에 따른 2인 판정 일치. 검수자 신원·독립성 미확인. 자체 작성 {len(rows)}문항 진단셋이며 독립 비공개 벤치마크가 아님.',
        'reviewer_b_report':{'alias':reviewer_b,'source':'current_user_report',
            'agreement_statement':agreement_statement,'review_context':review_context,
            'independence_verified':False,'direct_submission':False},
        'dataset_sha256':hashlib.sha256(json.dumps(rows,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()}
    validate_locked(result)
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',required=True);parser.add_argument('--output',required=True)
    parser.add_argument('--reviewer-b',required=True)
    parser.add_argument('--agreement-statement',required=True)
    parser.add_argument('--review-context',default='user-reported agreement')
    args=parser.parse_args()
    result=freeze(json.loads(Path(args.input).read_text(encoding='utf-8')),args.reviewer_b,args.agreement_statement,args.review_context)
    with Path(args.output).open('x',encoding='utf-8') as stream:
        json.dump(result,stream,ensure_ascii=False,indent=2)
    print(json.dumps({'cases':len(result['cases']),'sha256':result['dataset_sha256'],
        'independence_verified':False},ensure_ascii=False))
