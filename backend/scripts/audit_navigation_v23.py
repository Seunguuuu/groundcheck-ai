"""Read-only cached v22 text audit with v23 filters. No LLM/NLI/network calls."""
import hashlib
import json
from pathlib import Path
from app.services.passage_quality import content_runs,navigation_only
from app.services.semantic_selection import original_windows
from app.services.completion_policy import evidence_quality_reason


root=Path(__file__).resolve().parents[2]
run=root/'test-results/pre-review-v22-20261025-full'
summary=json.loads((run/'summary.json').read_text(encoding='utf-8'))
units=[]
for file in sorted(run.glob('R*.json')):
    raw=file.read_bytes()
    assert hashlib.sha256(raw).hexdigest()==summary['recordHashes'][file.stem]
    row=json.loads(raw);result=row['result']
    units.append((row['id'],'final_answer',result['answer']))
    for e in result.get('question_evidence',[]):units.append((row['id'],'selected_evidence',e['text']))
    for v in result.get('verdicts',[]):
        for pair in v.get('comparison_items',[]):
            if text:=pair.get('evidence',{}).get('text'):units.append((row['id'],'comparison_evidence',text))
    for coverage in [result.get('answer_coverage',{}),*[r.get('answer_coverage',{}) for r in result.get('revision_history',[])]]:
        for retrieval in coverage.get('retrieval',[]):
            for c in (retrieval.get('semantic_relevance') or {}).get('candidate_manifest',[]):
                units.append((row['id'],'candidate_window',c['text']))
units=list(dict.fromkeys(units));changed=[];by_kind={}
for id,kind,text in units:
    clean=content_runs(text)
    removed=[line.strip() for line in text.splitlines() if navigation_only(line)]
    prefix_removed='\n'.join(clean).strip()!=text.strip()
    if removed or prefix_removed:
        for span in clean:assert span in text,'cleanup invented a noncontiguous source span'
        by_kind[kind]=by_kind.get(kind,0)+1
        changed.append({'id':id,'kind':kind,'original':text,'verbatim_runs':clean,
            'removed_ui_lines':removed,'eligible_windows':[
                s for run in clean for s in original_windows(run) if not evidence_quality_reason(s)]})
manifest=json.loads((root/'outputs/pre-review-v22-20261025/검수셋_명세.json').read_text(encoding='utf-8'))
review=root/'outputs/pre-review-v22-20261025/GroundCheck_A_최종검수_100문항_v22_20261025.json'
assert hashlib.sha256(review.read_bytes()).hexdigest()==manifest['reviewSHA256']
out=root/'outputs/pre-review-v23-local-20261025';out.mkdir(exist_ok=True)
report={'source':'partial saved v22 text snapshots; not full original webpages',
    'units':len(units),'changedUnits':len(changed),'changedByKind':by_kind,'examples':changed,
    'paidAPICalls':0,'LLMCalls':0,'NLICalls':0,'humanLabelsAdded':0,
    'v22ReviewUnchanged':True,'answerRecoveryMeasured':False,'accuracyMeasured':False,
    'note':'Structural cleanup only. Candidate improvements are not actual semantic selection, retrieval recall, answer recovery, or factual correctness.'}
(out/'기존로그_메뉴정제_점검.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in report.items() if k!='examples'},ensure_ascii=False))
