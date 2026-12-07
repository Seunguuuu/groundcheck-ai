"""Prepare A-only review of all attempts and one randomly chosen raw pair/run."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.prepare_feedback_study import sha
from app.services.study_metrics import PATTERNS

SEED = '20261015-one-raw-candidate-per-question-v1'


def extract_candidates(result):
    found = {}
    for step in result.get('revision_history', []):
        for verdict in step.get('verdicts', []):
            raw = {r.get('evidence_id'): r.get('raw_prediction', {}) for r in verdict.get('relation_checks', [])}
            for comparison in verdict.get('comparison_items', []):
                e = comparison.get('evidence') or {}
                prediction = raw.get(e.get('id'), {})
                p, h = e.get('text'), verdict.get('claim')
                probabilities = prediction.get('probabilities')
                if (not isinstance(p, str) or not p.strip() or not isinstance(h, str) or not h.strip()
                        or not isinstance(probabilities, dict) or set(probabilities) != {'supported','refuted','neutral'}
                        or prediction.get('input_limit_exceeded')):
                    continue
                found.setdefault((p,h), {'premise':p,'hypothesis':h,'prediction':prediction,
                    'source_url':e.get('source_url'), 'policy_label':verdict.get('label'),
                    'iteration':step.get('iteration')})
    return list(found.values())


def prepare(input_dir, output_dir):
    directory = Path(input_dir)
    summary = json.loads((directory/'summary.json').read_text(encoding='utf-8'))
    plan = json.loads((directory/'plan-before-inference.json').read_text(encoding='utf-8'))['plan']
    output = Path(output_dir)
    if output.exists():
        raise ValueError('Output exists; refuse overwriting human review')
    questions, pairs, predictions, private_answers, markdown = [], [], {}, [], []
    for c in plan['cases']:
        record = json.loads((directory/f'{c["id"]}.json').read_text(encoding='utf-8'))
        result = record.get('result', {})
        success = record.get('httpStatus') == 200 and isinstance(result.get('answer'), str)
        candidate = None
        candidates = extract_candidates(result) if success else []
        if candidates:
            # Selection uses only frozen seed + text, never score or predicted label.
            candidate = min(candidates, key=lambda r: sha([SEED,c['id'],r['premise'],r['hypothesis']]))
            ident = 'PAIR-' + sha([c['id'],candidate['premise'],candidate['hypothesis']])[:12]
            pairs.append({'id':ident,'family':c['id'],'category':c['category'],
                          'premise':candidate['premise'],'hypothesis':candidate['hypothesis']})
            probabilities = candidate['prediction']['probabilities']
            predictions[ident] = {'label':max(probabilities,key=probabilities.get),
                'policy_label':candidate['policy_label'],'raw_prediction':candidate['prediction'],
                'candidate_count':len(candidates),'source_url':candidate['source_url']}
        # Record all planned questions, even errors or missing NLI evidence.
        responses = [('initial',result.get('initial_answer') or result.get('answer','')),
                     ('final',result.get('answer',''))] if success else []
        random.Random(sha([SEED,c['id']])).shuffle(responses)
        slots = [{'slot':f'S{i+1}','text':text} for i,(_,text) in enumerate(responses)]
        urls = {r['source_url'] for r in candidates if r.get('source_url')}
        for retrieval in result.get('answer_coverage', {}).get('retrieval', []):
            urls.update(retrieval.get('search_diagnostics', {}).get('providers', {}).get('tavily', {}).get('allowed_urls', []))
        urls = sorted(urls)
        public = {'id':c['id'],'category':c['category'],'family':c['family'],'question':c['question'],
            'execution_ok':success,'http_status':record.get('httpStatus'),'not_run':record.get('notRun',False),
            'reviewable_relation':bool(candidate),'responses':slots,'reference_urls':urls,
            'judgments':{s['slot']:{'outcome':'','patterns':[],'note':'','checked_source_urls':[]} for s in slots}}
        questions.append(public)
        private_answers.append({**public,'slot_mapping_private':{f'S{i+1}':stage for i,(stage,_) in enumerate(responses)},
            'completion_kind_private':result.get('completion_kind'),'stop_reason_private':result.get('stop_reason')})
        md = f'## {c["id"]}. {c["question"]}\n\n'
        if success:
            for s in slots:
                md += f'### {s["slot"]}\n\n{s["text"]}\n\n사실 판정: 미검수\n\n확인한 출처 URL: \n\n이유: \n\n오류 유형: \n\n'
            md += '검색 후보 링크(검증 근거로 채택되지 않았을 수 있으며 정답 보증 아님): '+ (' / '.join(urls) if urls else '직접 공식 출처 확인 필요')+'\n'
        else:
            md += '실행 실패 또는 미실행. 답변 사실 평가 대상이 아닙니다. 실행 실패 분모에는 보존합니다.\n'
        markdown.append(md)
    output.mkdir(parents=True);(output/'private').mkdir();(output/'reviewer-A').mkdir()
    manifest = {'scope':'A-only randomized-topic live diagnostic; not human gold or independent population benchmark',
        'selection_seed':SEED,'source_execution_summary':summary,'cases':pairs,'dataset_sha256':sha(pairs),
        'predictions':predictions,'answers':private_answers,
        'source_file_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in directory.glob('*.json')}}
    (output/'private/manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    relations = {'reviewer_id':'','review_mode':'single_pending','dataset_sha256':manifest['dataset_sha256'],
        'cases':[{**c,'label':'','note':''} for c in pairs]}
    (output/'reviewer-A/relations.json').write_text(json.dumps(relations,ensure_ascii=False,indent=2),encoding='utf-8')
    relation_md = '# A 단독 NLI 관계 검수\n\n전제만으로 주장을 지지·모순·중립으로 판정하세요. 원시 모델 예측과 최종 정책 판정은 숨겼습니다. 모델 점수와 무관한 고정 시드로 질문별 원시 비교 후보 한 쌍을 뽑았습니다. 근거가 없는 질문에는 쌍을 만들지 않았습니다.\n\n'
    relation_md += '\n\n'.join(f'## {i+1}. {c["id"]}\n\n전제: {c["premise"]}\n\n주장: {c["hypothesis"]}\n\n판정: 미검수\n\n이유: ' for i,c in enumerate(pairs))
    (output/'reviewer-A/관계검수용.md').write_text(relation_md,encoding='utf-8')
    answers = {'reviewer_id':'','review_mode':'single_pending','planned':100,'allowed_patterns':list(PATTERNS),'cases':questions}
    (output/'reviewer-A/answers.json').write_text(json.dumps(answers,ensure_ascii=False,indent=2),encoding='utf-8')
    header = '# A 단독 실제 답변 검수\n\nS1/S2는 초기·최종 단계를 숨긴 순서입니다. 정답 / 오답 / 보류로 각각 판정하고 공식 원문 URL과 이유를 적어주세요. 동일한 답변도 각 단계에 기록합니다. B는 미실시입니다. 관계 판정과 사실 판정은 별개입니다.\n\n'
    (output/'reviewer-A/답변사실검수_100질문.md').write_text(header+'\n'.join(markdown),encoding='utf-8')
    chunks = output/'reviewer-A/10건씩_검수'
    chunks.mkdir()
    for start in range(0,len(markdown),10):
        (chunks/f'{start+1:03}-{min(start+10,len(markdown)):03}.md').write_text(header+'\n'.join(markdown[start:start+10]),encoding='utf-8')
    diagnostics = {'planned_questions':100,'execution':summary,'relation_reviewable':len(pairs),
        'relation_unavailable':100-len(pairs),'human_A_reviewed':0,'reviewer_B':'not_performed',
        'human_NLI_agreement':None,'factual_accuracy':None,'hallucination_reduction':None,
        'pair_selection':'One score-independent hash-random candidate per eligible question, no fabricated missing evidence'}
    (output/'검수준비현황.json').write_text(json.dumps(diagnostics,ensure_ascii=False,indent=2),encoding='utf-8')
    return diagnostics


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',required=True);parser.add_argument('--output',required=True)
    args=parser.parse_args()
    print(json.dumps(prepare(args.input,args.output),ensure_ascii=False))
