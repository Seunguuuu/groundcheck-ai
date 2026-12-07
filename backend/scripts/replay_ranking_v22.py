"""No-network comparison on a UNION of saved candidate texts, not a full replay."""
import json
import subprocess
from pathlib import Path
from app.schemas import ExternalEvidence
from app.services.semantic_selection import select_passages
from app.services.tavily_search import classify_url

root=Path(__file__).resolve().parents[2]
records=[json.loads((root/p).read_text(encoding='utf-8')) for p in [
    'test-results/pre-review-v21-20261025-pilot/R078.json',
    'test-results/pre-review-v20-20261025-full-v20-1/R078.json']]
req=records[0]['result']['answer_coverage']['question_plan']['intents'][0]
items={}
for record in records:
    for step in record['result'].get('revision_history',[]):
        for retrieval in step.get('answer_coverage',{}).get('retrieval',[]):
            for c in (retrieval.get('semantic_relevance') or {}).get('candidate_manifest',[]):
                kind=(classify_url(c['url']) or ('','web',''))[1]
                items[(c['url'],c['text'])]={'title':c['title'],'url':c['url'],'text':c['text'],'score':.5,'source_type':kind}
payload={'question':records[0]['question'],'requirement':req,'items':list(items.values())}
program="""import json,sys
from app.schemas import ExternalEvidence
from app.services.semantic_selection import select_passages
x=json.load(sys.stdin)
_,a=select_passages(x['question'],x['requirement'],[ExternalEvidence(**i) for i in x['items']],lambda *a:[],require_literal_subject=False)
print(json.dumps(a,ensure_ascii=False))
"""
old=json.loads(subprocess.run(['docker','run','--rm','-i','--network','none','--entrypoint','python',
    'groundcheckai-api:v21-candidate','-c',program],input=json.dumps(payload,ensure_ascii=False),
    text=True,encoding='utf-8',capture_output=True,check=True).stdout)
_,new=select_passages(payload['question'],req,[ExternalEvidence(**i) for i in payload['items']],lambda *a:[],require_literal_subject=False)
probe=records[1]['result']['verdicts'][0]['comparison_items'][0]['evidence']['text']
def position(a):
    return next((i for i,c in enumerate(a['candidate_manifest']) if probe in c['text']),None)
out=root/'outputs/pre-review-v22-local-20261025';out.mkdir(parents=True,exist_ok=True)
result={'snapshotItems':len(items),'oldProbePosition':position(old),'newProbePosition':position(new),
    'probeFromSavedNLIPremise':probe,'probeIsHumanGold':False,'paidAPICalls':0,'LLMOrNLICalls':0,
    'reconstructedFullSearch':False,'note':'Union of saved text snapshots. Ranking diagnostic only, not real retrieval recall or factual accuracy.',
    'oldAudit':old,'newAudit':new}
(out/'캐시_후보선별_비교.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in result.items() if k not in {'oldAudit','newAudit','probeFromSavedNLIPremise'}},ensure_ascii=False))
