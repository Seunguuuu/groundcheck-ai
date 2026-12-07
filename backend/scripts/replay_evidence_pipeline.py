"""Recalculate stage metrics on frozen results without making provider calls."""
import argparse
import json
from pathlib import Path

from app.services.evidence_pipeline import evidence_pipeline, cohort_stage_metrics


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('case',nargs='+',help='category=path.json, one frozen run per file')
    args=parser.parse_args()
    audits=[]
    cases=[]
    for case in args.case:
        category,sep,filename=case.partition('=')
        if not sep or not filename or not category:parser.error('use category=path.json')
        path=Path(filename)
        data=json.loads(path.read_text(encoding='utf-8-sig'))
        run=data.get('result',data)
        if not isinstance(run,dict) or not {'answer','status','answer_coverage'}<=set(run):
            parser.error(f'{path.name}: not a completed result snapshot')
        audit=evidence_pipeline(run)
        audits.append(audit)
        cases.append({'category':category,'fixture':path.name,'result':cohort_stage_metrics([audit])})
    print(json.dumps({'mode':'frozen-result-replay-no-model-calls','cases':cases,
                      'aggregate':cohort_stage_metrics(audits)},ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
