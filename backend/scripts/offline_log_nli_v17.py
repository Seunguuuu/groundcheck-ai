"""Saved-log diagnostics + genuine local NLI, with Docker --network none.

Never creates LLM/search clients, changes production decisions, or uses draft
expected answers as human gold. Input logs and model cache must be read-only.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from types import SimpleNamespace

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.services.nli import NLIService
from app.services.answer_extraction import choose_quote,quote_quality_reason
from app.services.question_planning import literal_subject
from app.services.verification_policy import comparison_guard
from app.services.relation_audit import audit_relations,apply_relation_policy
from app.services.evidence_trace import valid_input_snapshot

RUNS={'v14.1':'feedback-random-100-20261015',
      'v16':'feedback-random-100-v16-20261015',
      'v17.1':'feedback-random-100-v17.1-20261015'}


def sha(value):
    return hashlib.sha256(value if isinstance(value,bytes) else value.encode('utf-8')).hexdigest()


def write_new(path,value):
    with Path(path).open('x',encoding='utf-8') as f:
        json.dump(value,f,ensure_ascii=False,indent=2)


def policy(prediction,hypothesis,premise):
    relation=audit_relations(hypothesis,premise)
    effective,held=apply_relation_policy(prediction,relation)
    guard=comparison_guard(hypothesis,premise)
    label=effective['label'] if not held and not guard and not prediction.get('requires_review') and effective['confidence']>=.8 else 'abstain'
    return {'label':label,'relation_held':held,'guard_reason':guard,
            'note':'현재 비교 정책만 재적용. 검색·LLM 질문 충족·전체 완료 상태 재실행이 아님.'}


def aligned_raw_predictions(verdict):
    """Arrays are serialized in the same order by graph._verify.

    A v17 evidence parent ID can be reused by several selected fragments. Never
    turn that ID into a last-write-wins dictionary of different predictions.
    """
    items=verdict.get('comparison_items',[]);checks=verdict.get('relation_checks',[])
    if any('input_snapshot' in check for check in checks):
        aligned=[]
        for item in items:
            evidence=item.get('evidence') or {}
            matches=[check for check in checks if valid_input_snapshot(check.get('input_snapshot'))
                and check.get('evidence_id')==evidence.get('id')
                and check.get('source')==evidence.get('source')
                and check['input_snapshot']['premise']==evidence.get('text')
                and check['input_snapshot']['hypothesis']==verdict.get('claim')]
            aligned.append((matches[0].get('raw_prediction'),'verified_input_snapshot')
                if len(matches)==1 else (None,'invalid_or_ambiguous_input_snapshot'))
        return aligned
    if len(items)==len(checks) and all(
        (item.get('evidence') or {}).get('id')==check.get('evidence_id') and
        (not check.get('source') or check['source']==(item.get('evidence') or {}).get('source'))
        for item,check in zip(items,checks)):
        return [(check.get('raw_prediction'),'ordered_same_evidence_id') for check in checks]
    grouped=defaultdict(list)
    for check in checks:
        if check.get('evidence_id'):grouped[check['evidence_id']].append(check.get('raw_prediction'))
    return [(grouped[eid][0],'unique_evidence_id') if len(grouped[eid])==1 else (None,'unresolved')
        for item in items for eid in [(item.get('evidence') or {}).get('id')]]


def prepare(log_root):
    pairs={}; sources=[]; records=[]; hashes={}; coverage={}; catalog=defaultdict(dict)
    skipped=Counter()
    def add_pair(p,h,occurrence):
        key=sha(json.dumps([p,h],ensure_ascii=False,separators=(',',':')))
        pairs.setdefault(key,{'id':key,'premise':p,'hypothesis':h,'occurrences':[]})['occurrences'].append(occurrence)
        return key
    questions=None
    for version,directory in RUNS.items():
        base=log_root/directory
        frozen=(base/'plan-before-inference.json').read_bytes()
        hashes[f'{directory}/plan-before-inference.json']=sha(frozen)
        plan=json.loads(frozen)['plan']['cases']
        current=[(c['id'],c['question']) for c in plan]
        if questions is not None and questions!=current:
            raise ValueError('Frozen question sets differ')
        questions=current
        version_records=[]
        for c in plan:
            path=base/f"{c['id']}.json";raw=path.read_bytes();hashes[f'{directory}/{path.name}']=sha(raw)
            saved=json.loads(raw)
            if saved.get('httpStatus')!=200:
                skipped['non_200_records']+=1;continue
            result=saved['result']
            row={'version':version,'id':c['id'],'category':c['category'],'question':c['question'],
                'result':result}
            records.append(row);version_records.append(row)
            for retrieval in result.get('answer_coverage',{}).get('retrieval',[]):
                for candidate in (retrieval.get('semantic_relevance') or {}).get('candidate_manifest',[]):
                    if candidate.get('url') and candidate.get('text'):
                        catalog[candidate['url']].setdefault(candidate['text'],{'version':version,'id':c['id'],'candidate_id':candidate.get('id')})
            for e in result.get('question_evidence',[]):
                if e.get('source_url') and e.get('text'):
                    catalog[e['source_url']].setdefault(e['text'],{'version':version,'id':c['id'],'evidence_id':e.get('id')})
            for index,v in enumerate(result.get('verdicts',[])):
                aligned=aligned_raw_predictions(v)
                ids=[(item.get('evidence') or {}).get('id') for item in v.get('comparison_items',[])]
                if len(ids)!=len(set(ids)):
                    skipped['evidence_id_collision_verdicts']+=1
                found=0
                for item,(original,alignment) in zip(v.get('comparison_items',[]),aligned):
                    e=item.get('evidence') or {};p=e.get('text');h=v.get('claim')
                    if not p or not h:continue
                    if original is None:
                        skipped['comparison_without_preserved_raw_prediction']+=1
                        continue
                    if not original.get('model'):
                        skipped['prediction_without_real_model_trace']+=1;continue
                    add_pair(p,h,{'kind':'claim','version':version,'question_id':c['id'],
                        'category':c['category'],'claim_index':index,'evidence_id':e.get('id'),
                        'source_url':e.get('source_url'),'original':original,
                        'raw_alignment':alignment,
                        'stored_effective_label':item.get('label'),'answer_mode':result.get('answer_coverage',{}).get('answer_provenance',{}).get('mode','generated')})
                    found+=1
                if not found:
                    skipped['verdict_without_replayable_raw_pair']+=1
                    if v.get('verification_method')=='insufficient_evidence':
                        skipped['insufficient_evidence_not_a_model_prediction']+=1
            # Reconstruct a saved source pair only if source identifiers uniquely
            # identify the original text. Never guess between same-URL windows.
            by_source=defaultdict(set)
            for e in result.get('question_evidence',[]):
                if e.get('source') and e.get('text'):by_source[e['source']].add(e['text'])
            for retrieval in result.get('answer_coverage',{}).get('retrieval',[]):
                local=defaultdict(set,{k:set(v) for k,v in by_source.items()})
                for e in retrieval.get('conflicting_evidence',[]):
                    if e.get('source') and e.get('text'):local[e['source']].add(e['text'])
                for j,pair in enumerate(retrieval.get('comparisons',[])):
                    if not pair.get('forward',{}).get('model') or not pair.get('reverse',{}).get('model'):
                        skipped['source_comparison_without_raw_predictions']+=1;continue
                    if 'input_snapshot' in pair:
                        snapshot=pair['input_snapshot']
                        if not valid_input_snapshot(snapshot):
                            skipped['invalid_source_input_snapshot']+=1;continue
                        l=snapshot['premise'];r=snapshot['hypothesis']
                    else:
                        left=local[pair['left']];right=local[pair['right']]
                        if len(left)!=1 or len(right)!=1:
                            skipped['ambiguous_or_missing_source_text']+=1;continue
                        l=next(iter(left));r=next(iter(right))
                    common={'kind':'source','version':version,'question_id':c['id'],'category':c['category']}
                    f=add_pair(l,r,{**common,'direction':'forward','original':pair['forward']})
                    b=add_pair(r,l,{**common,'direction':'reverse','original':pair['reverse']})
                    sources.append({'version':version,'question_id':c['id'],'forward_id':f,'reverse_id':b,
                        'old_conflict':pair.get('conflict',False),'old_directional_disagreement':pair.get('directional_disagreement',False)})
        coverage[version]={'records':len(version_records),
            'status_counts':dict(Counter(r['result']['status'] for r in version_records)),
            'quote_records':sum(r['result'].get('answer_coverage',{}).get('answer_provenance',{}).get('mode')=='source_quote' for r in version_records)}
    # Optional context probes use longer CONTIGUOUS logged text with the same URL.
    # Selection is frozen before inference, based on previously non-decisive pairs.
    probes=[]
    for key,row in sorted(list(pairs.items())):
        occurrences=[x for x in row['occurrences'] if x['kind']=='claim' and x['original'].get('label')!='supported']
        for old in occurrences:
            url=old.get('source_url')
            candidates=[(text,origin) for text,origin in catalog.get(url,{}).items()
                if row['premise']!=text and row['premise'] in text and len(text)<=650]
            if not candidates:continue
            text,origin=min(candidates,key=lambda x:(len(x[0]),x[0]))
            pid=add_pair(text,row['hypothesis'],{'kind':'context_probe','base_pair_id':key,'source_url':url,'origin':origin})
            probes.append({'base_pair_id':key,'context_pair_id':pid,'question_id':old['question_id'],'version':old['version'],
                'source_url':url,'origin':origin,'note':'저장된 동일 URL의 연속 문맥. 새로운 정답·생성 문장 아님.'})
            break
        if len(probes)>=24:break
    return {'pairs':pairs,'source_pairs':sources,'records':records,'source_sha256':hashes,
            'logged_coverage':coverage,'skipped':dict(skipped),'context_probes':probes}


def quote_replay(records):
    rows=[]
    for r in records:
        v=r['result'];c=v.get('answer_coverage',{})
        if c.get('answer_provenance',{}).get('mode')!='source_quote':continue
        requirements=c.get('checks',[])
        item=SimpleNamespace(text=v['answer'])
        checks=[]
        for req in requirements:
            eligible=choose_quote([item],req) is not None
            reason=quote_quality_reason(item.text)
            if not reason and not literal_subject(req['subject'],item.text):reason='대상 명칭 일치 검사에서 탈락(별칭·띄어쓰기 차이도 포함 가능)'
            if not reason and not eligible:reason='직접 주어·속성 구문 검사에서 탈락'
            checks.append({'subject':req['subject'],'kind':req.get('plan_kind'),'eligible':eligible,'reason':reason})
        rows.append({'version':r['version'],'id':r['id'],'question':r['question'],'answer':v['answer'],
            'original_status':v['status'],'checks':checks,'eligible':bool(checks) and all(x['eligible'] for x in checks),
            'note':'옛 전체 인용 답변에 대한 자격 검사. 사실 오답 판정·최신 전체 파이프라인 상태 예측이 아님.'})
    return rows


def run(args):
    if os.environ.get('NLI_MODE')!='transformers' or os.environ.get('HF_HUB_OFFLINE')!='1':
        raise RuntimeError('Real local transformer and explicit offline mode required')
    if any(os.environ.get(k) for k in ('GEMINI_API_KEY','OPENAI_API_KEY','TAVILY_API_KEY')):
        raise RuntimeError('Do not pass API credentials to offline diagnostics')
    out=Path(args.output)
    out.mkdir(parents=True,exist_ok=True)
    if (out/'manifest.json').exists():raise FileExistsError('Refusing to overwrite prior diagnostics')
    prepared=prepare(Path(args.logs))
    code_root=Path(__file__).resolve().parents[1]/'app'
    manifest={'frozen_at':datetime.now(timezone.utc).isoformat(),'docker_image_id':args.image_id,
        'network_isolation':'docker --network none; no API credentials; HF_HUB_OFFLINE=1; TRANSFORMERS_OFFLINE=1',
        'scope':'Three exposed development logs. Final claims and unambiguously reconstructable source comparisons only. No human gold.',
        'model':os.environ.get('NLI_MODEL'),'pair_count':len(prepared['pairs']),
        'context_probe_count':len(prepared['context_probes']),'logged_coverage':prepared['logged_coverage'],
        'source_sha256':prepared['source_sha256'],
        'code_sha256':{name:sha((code_root/name).read_bytes()) for name in [
            'services/nli.py','services/answer_extraction.py','services/question_planning.py',
            'services/relation_audit.py','services/verification_policy.py']},
        'runner_sha256':sha(Path(__file__).read_bytes()),'skipped':prepared['skipped']}
    write_new(out/'manifest.json',manifest)
    write_new(out/'frozen_pairs.json',list(prepared['pairs'].values()))
    write_new(out/'quote_replay.json',quote_replay(prepared['records']))
    import torch
    torch.set_num_threads(2)
    svc=NLIService();svc.warmup()
    if svc._model is None:raise RuntimeError('Heuristic fallback is forbidden')
    write_new(out/'model_runtime.json',{'model':os.environ['NLI_MODEL'],
        'commit_hash':getattr(svc._model.config,'_commit_hash',None),'device':str(svc._device),
        'torch_version':torch.__version__,'threads':torch.get_num_threads(),'transformers_offline':True})
    results={};start=time.monotonic()
    for index,(key,row) in enumerate(prepared['pairs'].items(),1):
        before=time.monotonic();prediction=svc.predict(row['premise'],row['hypothesis'])
        results[key]={'id':key,'prediction':prediction,'policy':policy(prediction,row['hypothesis'],row['premise']),
            'elapsed_ms':round((time.monotonic()-before)*1000,2)}
        if index%20==0 or index==len(prepared['pairs']):
            print(json.dumps({'completed':index,'planned':len(prepared['pairs']),'elapsed_s':round(time.monotonic()-start,1)}),flush=True)
    write_new(out/'local_predictions.json',list(results.values()))
    comparisons=[]
    for key,row in prepared['pairs'].items():
        fresh=results[key]['prediction']
        for occurrence in row['occurrences']:
            old=occurrence.get('original')
            if old is None:continue
            delta=max(abs(old['probabilities'][label]-fresh['probabilities'][label]) for label in ('supported','refuted','neutral'))
            comparisons.append({'pair_id':key,**occurrence,'fresh':fresh,
                'same_label':old['label']==fresh['label'],'max_probability_delta':delta,
                'old_decisive_support':old['label']=='supported' and old['confidence']>=.8,
                'fresh_decisive_support':fresh['label']=='supported' and fresh['confidence']>=.8})
    write_new(out/'prediction_comparison.json',comparisons)
    contexts=[]
    for p in prepared['context_probes']:
        old=results[p['base_pair_id']]['prediction'];new=results[p['context_pair_id']]['prediction']
        contexts.append({**p,'isolated':old,'contextual':new,
            'policy_isolated':results[p['base_pair_id']]['policy'],'policy_contextual':results[p['context_pair_id']]['policy']})
    write_new(out/'context_probes.json',contexts)
    source_comparison=[]
    for p in prepared['source_pairs']:
        f=results[p['forward_id']]['prediction'];r=results[p['reverse_id']]['prediction']
        a=f['label']=='refuted' and f['confidence']>=.8;b=r['label']=='refuted' and r['confidence']>=.8
        incomplete=bool(f.get('requires_review') or r.get('requires_review'))
        source_comparison.append({**p,'fresh_conflict':a and b,'fresh_directional_disagreement':a!=b or incomplete})
    write_new(out/'source_pair_comparison.json',source_comparison)
    summary={'unique_pairs':len(results),'stored_prediction_occurrences':len(comparisons),
        'same_label_occurrences':sum(x['same_label'] for x in comparisons),
        'changed_label_occurrences':sum(not x['same_label'] for x in comparisons),
        'probability_delta_over_001':sum(x['max_probability_delta']>.001 for x in comparisons),
        'fresh_label_counts':dict(Counter(x['prediction']['label'] for x in results.values())),
        'input_limit_held':sum(x['prediction'].get('requires_review',False) for x in results.values()),
        'reconstructed_source_pairs':len(source_comparison),
        'source_conflict_changed':sum(p['old_conflict']!=p['fresh_conflict'] for p in source_comparison),
        'source_directional_disagreement_changed':sum(p['old_directional_disagreement']!=p['fresh_directional_disagreement'] for p in source_comparison),
        'context_probe_count':len(contexts),
        'context_became_decisive_support':sum(x['contextual']['label']=='supported' and x['contextual']['confidence']>=.8 and not (x['isolated']['label']=='supported' and x['isolated']['confidence']>=.8) for x in contexts),
        'elapsed_s':round(time.monotonic()-start,2),'external_api_calls':0,
        'human_gold_n':0,'accuracy':None,'human_agreement':None,'production_modified':False,
        'scope':'Reproducibility and structural diagnostics, NOT accuracy, new web validation, or complete pipeline rerun.',
        'logged_coverage':prepared['logged_coverage'],'skipped':prepared['skipped']}
    summary['by_version']={version:{'n':len(group:=[x for x in comparisons if x['version']==version]),
        'same_label':sum(x['same_label'] for x in group),'changed_label':sum(not x['same_label'] for x in group)} for version in RUNS}
    write_new(out/'summary.json',summary)
    print(json.dumps(summary,ensure_ascii=False),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--logs',required=True);parser.add_argument('--output',required=True)
    parser.add_argument('--image-id',required=True)
    run(parser.parse_args())
