"""Offline structural replay, not an NLI/LLM accuracy benchmark."""
import json
from pathlib import Path
from app.services.passage_quality import content_runs
from app.services.question_planning import validate_plan, retrieval_query

root=Path(__file__).resolve().parents[2]
folder=root/'test-results/recovery-no-answer-v19-20261025'
rows=[]
for path in sorted(folder.glob('R*.json')):
    record=json.loads(path.read_text(encoding='utf-8'))
    result=record['result']
    if result['status']!='no_claims':
        continue
    coverage=result['answer_coverage']; retrieval=coverage['retrieval'][-1]
    manifest=(retrieval.get('semantic_relevance') or {}).get('candidate_manifest',[])
    changed=sum(content_runs(c['text'])!=[c['text']] for c in manifest)
    removed=sum(not content_runs(c['text']) for c in manifest)
    query_updates=[]
    for intent in coverage.get('question_plan',{}).get('intents',[]):
        old_terms=intent.get('focus_terms',[])[:4]
        plans=validate_plan(record['question'],{'intents':[{'subject':intent['subject'],
            'kind':intent['plan_kind'],'keywords':old_terms}]})
        if plans:
            query_updates.append({'oldFinal':retrieval['query'],
                'newInitial':retrieval_query(plans[0]),'newRepair':retrieval_query(plans[0],True)})
    rows.append({'id':record['id'],'question':record['question'],
        'loggedCandidates':len(manifest),'structurallyChangedCandidates':changed,
        'navigationOnlyRemoved':removed,'queryUpdates':query_updates})
out=root/'outputs/evidence-recovery-v19.2-20261025'
out.mkdir(parents=True,exist_ok=True)
summary={'scope':'21 old no-answer logs; existing selected-candidate snapshots only',
    'apiCalls':0,'newAnswers':0,'newHumanLabels':0,
    'candidateInputs':sum(r['loggedCandidates'] for r in rows),
    'structurallyChangedCandidates':sum(r['structurallyChangedCandidates'] for r in rows),
    'navigationOnlyRemoved':sum(r['navigationOnlyRemoved'] for r in rows),
    'limitations':['This does not recreate new search results or LLM selections.',
        'Removed boilerplate is not a recovered answer or measured accuracy improvement.'],
    'details':rows}
(out/'로컬_구조재생.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps({k:v for k,v in summary.items() if k!='details'},ensure_ascii=False))
