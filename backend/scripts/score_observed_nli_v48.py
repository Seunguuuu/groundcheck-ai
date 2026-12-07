"""Score confirmed A review against preserved model outputs, without APIs."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.services.observed_nli_scoring import score_observed
from app.services.nli_evaluation import digest


def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan',required=True);parser.add_argument('--review',required=True)
    parser.add_argument('--reports',nargs='+',required=True);parser.add_argument('--output',required=True)
    args=parser.parse_args()
    result=score_observed(read(args.plan),read(args.review),[read(p) for p in args.reports])
    result['input_sha256']={str(p):digest(Path(p).read_bytes()) for p in [args.plan,args.review,*args.reports]}
    with Path(args.output).open('x',encoding='utf-8') as stream:json.dump(result,stream,ensure_ascii=False,indent=2)
    print(json.dumps({'review_confirmed':result['review_confirmed'],'completed_reviews':result['completed_reviews'],
        'models':len(result['models']),'selected_model':None,'paid_api_calls':0}))
