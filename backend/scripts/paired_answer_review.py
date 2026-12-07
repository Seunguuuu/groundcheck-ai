"""Offline, order-blinded assessment of frozen draft/final answer pairs."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

LABELS=('지지','모순','근거부족','사실없음','검수불가')
UNREVIEWED='미검수'
MARKER=re.compile(r'^- 판정: 왼쪽=\[([^\]\n]*)\]; 오른쪽=\[([^\]\n]*)\]$',re.M)
SEED='groundcheck-paired-answer-v1-20261111'


def canonical(data):return json.dumps(data,sort_keys=True,separators=(',',':'),ensure_ascii=False)
def sha(data):return hashlib.sha256(data if isinstance(data,bytes) else data.encode()).hexdigest()


def evidence(result):
    rows={}
    for part in [result,*result.get('revision_history',[])]:
        items=[*part.get('question_evidence',[]),*[v.get('evidence') for v in part.get('verdicts',[])]]
        for item in items:
            if not isinstance(item,dict):continue
            text,url=item.get('text'),item.get('source_url')
            if not isinstance(text,str) or not text.strip():continue
            rows.setdefault((text,url),{'text':text,'url':url})
    return list(rows.values())


def freeze(directory,size=24):
    if size<2 or size%2:raise ValueError('Sample size must be even')
    buckets={True:[],False:[]};versions=set();eligible=0
    for path in sorted(directory.glob('R[0-9][0-9][0-9].json')):
        raw=path.read_bytes();row=json.loads(raw);result=row.get('result') or {}
        q,a,b,version=(result.get(k) for k in ('question','initial_answer','answer','pipeline_version'))
        if not all(isinstance(v,str) and v.strip() for v in (q,a,b,version)):continue
        if row.get('id')!=path.stem or row.get('question')!=q:raise ValueError('Archived question identity mismatch')
        versions.add(version);eligible+=1
        buckets[a!=b].append({'archive_id':path.stem,'archive_sha256':sha(raw),'question':q,
            'draft':a,'final':b,'evidence':evidence(result),'final_status':result.get('status'),
            'final_completion_kind':result.get('completion_kind')})
    if len(versions)!=1 or any(len(bucket)<size//2 for bucket in buckets.values()):raise ValueError('Incomplete or mixed-version archive')
    chosen=[]
    for bucket in buckets.values():
        chosen.extend(sorted(bucket,key=lambda r:sha(SEED+':selection:'+r['archive_id']))[:size//2])
    rows=[]
    for i,row in enumerate(sorted(chosen,key=lambda r:sha(SEED+':order:'+r['archive_id'])),1):
        left='draft' if int(sha(SEED+':side:'+row['archive_id'])[-1],16)%2 else 'final'
        rows.append({'id':f'H{i:03}','left_stage':left,**row})
    body={'schema':'paired-answer-review-v1','dataset_role':'stratified_historical_development_not_holdout',
        'archive_name':directory.name,'pipeline_version':next(iter(versions)),'eligible_records':eligible,
        'strata_counts':{'changed':len(buckets[True]),'unchanged':len(buckets[False])},'sample_seed':SEED,'rows':rows}
    return {**body,'plan_sha256':sha(canonical(body))}


def sides(row):
    first=row['left_stage'];return row[first],row['final' if first=='draft' else 'draft']


def quote(text):return '\n'.join('> '+line for line in text.split('\n'))


def sheet(plan):
    parts=['# 초안·최종 답변 비교 — A 검수지',
        '같은 질문과 저장 근거를 기준으로 왼쪽·오른쪽을 각각 판단해 주세요. 어느 쪽이 먼저 생성됐는지는 숨겼습니다.',
        '판정: `지지`(사실 주장이 모두 근거와 일치), `모순`(명시적 충돌이 하나 이상), `근거부족`(충돌은 없지만 일부 사실의 근거가 없음), `사실없음`(검증 가능한 사실 없이 안내·보류만 있음), `검수불가`(판단 자체가 어려움).',
        '답변이 질문에 충분히 답하는지는 별도 문제입니다. 이 검수에서는 근거와 사실 주장 관계만 표시합니다. 근거가 없다는 것은 거짓이라는 뜻이 아닙니다.',
        '각 `미검수`만 다섯 판정 중 하나로 바꿔 주세요. 질문·답변·근거 및 줄 형식은 바꾸지 않습니다. 두 답변이 같은 대조 사례도 들어 있습니다.',
        f"계획 해시: `{plan['plan_sha256']}`"]
    for r in plan['rows']:
        left,right=sides(r)
        sources='\n\n'.join(f"자료 {i} ({item['url'] or 'URL 미기록'})\n\n{quote(item['text'])}" for i,item in enumerate(r['evidence'],1))
        parts.append(f"## {r['id']}\n\n질문: {r['question']}\n\n왼쪽 답변\n\n{quote(left)}\n\n오른쪽 답변\n\n{quote(right)}\n\n"
                     f"저장 근거\n\n{sources or '저장된 근거 없음'}\n\n- 판정: 왼쪽=[{UNREVIEWED}]; 오른쪽=[{UNREVIEWED}]")
    return '\n\n'.join(parts)+'\n'


def score(plan,review):
    body={k:v for k,v in plan.items() if k!='plan_sha256'}
    if plan.get('schema')!='paired-answer-review-v1' or sha(canonical(body))!=plan.get('plan_sha256'):raise ValueError('Frozen plan fingerprint mismatch')
    if MARKER.sub(f'- 판정: 왼쪽=[{UNREVIEWED}]; 오른쪽=[{UNREVIEWED}]',review)!=sheet(plan):raise ValueError('Review text or pair order changed')
    labels=MARKER.findall(review)
    if len(labels)!=len(plan['rows']) or any(s not in (*LABELS,UNREVIEWED) for row in labels for s in row):raise ValueError('Invalid labels')
    measured=[];inconsistent=[]
    for row,(a,b) in zip(plan['rows'],labels):
        if any(s in {UNREVIEWED,'검수불가'} for s in (a,b)):continue
        if row['draft']==row['final'] and a!=b:inconsistent.append(row['id']);continue
        draft,final=(a,b) if row['left_stage']=='draft' else (b,a)
        measured.append((row,draft,final))
    changes=Counter((a,b) for _,a,b in measured)
    automatic=[(r,b) for r,_,b in measured if r['final_completion_kind']=='automatic_verified']
    return {'planned':len(labels),'filled_pairs':sum(UNREVIEWED not in pair for pair in labels),'scored_pairs':len(measured),
        'unreviewable_pairs':sum('검수불가' in pair for pair in labels),'inconsistent_identical_controls':inconsistent,
        'transition_counts':{f'{a} → {b}':n for (a,b),n in sorted(changes.items())},
        'contradicted_draft_corrected':changes['모순','지지'] if measured else None,
        'contradicted_draft_suppressed_not_corrected':changes['모순','사실없음'] if measured else None,
        'unsupported_draft_supported_after':changes['근거부족','지지'] if measured else None,
        'new_contradicted_final':sum(a!='모순' and b=='모순' for _,a,b in measured) if measured else None,
        'automatic_final_scored_n':len(automatic),'automatic_final_contradicted':sum(b=='모순' for _,b in automatic) if automatic else None,
        'automatic_final_insufficient':sum(b=='근거부족' for _,b in automatic) if automatic else None,
        'note':'단일 보관 버전의 변경·미변경 층화 표본. 근거 관계이며 대표 정확도나 최신 버전 성능이 아님.'}


def save(path,text):
    with path.open('x',encoding='utf-8',newline='\n') as f:f.write(text)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='mode',required=True)
    p=sub.add_parser('prepare');p.add_argument('--archive',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    s=sub.add_parser('score');s.add_argument('--plan',type=Path,required=True);s.add_argument('--review',type=Path,required=True);s.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if args.mode=='prepare':
        plan=freeze(args.archive);args.output.mkdir(parents=True,exist_ok=False);review=sheet(plan)
        save(args.output/'frozen-plan.json',json.dumps(plan,ensure_ascii=False,indent=2))
        save(args.output/'초안_최종_24건_A_검수지.md',review)
        save(args.output/'pending-metrics.json',json.dumps(score(plan,review),ensure_ascii=False,indent=2))
        print(json.dumps({'planned':len(plan['rows']),'human_labels':0,'paid_api_calls':0}))
    else:
        result=score(json.loads(args.plan.read_text(encoding='utf-8-sig')),args.review.read_text(encoding='utf-8-sig'))
        save(args.output,json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result,ensure_ascii=False))
