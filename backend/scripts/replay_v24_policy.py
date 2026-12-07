"""Replay exact saved policy inputs only; no LLM, NLI inference or web requests."""
import hashlib
import json
import argparse
from pathlib import Path
from app.services.relation_audit import audit_relations, apply_relation_policy
from app.services.search_availability import overlapping_same_source
from app.services.passage_quality import content_runs
from app.version import PIPELINE_VERSION

root=Path(__file__).resolve().parents[2]
parser=argparse.ArgumentParser()
parser.add_argument('--output',default='정책회귀_로컬재생.json')
args=parser.parse_args()
assert Path(args.output).name==args.output and args.output.endswith('.json')
run=root/'test-results/final-v23-1-100-20261026'
out=root/'outputs/v24-local-20261026'
read=lambda p:json.loads(p.read_text(encoding='utf-8'))
summary=read(run/'summary.json')
rows=[]
for case_id in ('R005','R010','R048','R069'):
    raw=(run/f'{case_id}.json').read_bytes()
    assert hashlib.sha256(raw).hexdigest()==summary['recordHashes'][case_id]
    result=json.loads(raw)['result']
    if case_id=='R048':
        v=result['verdicts'][0]
        for check in v['relation_checks']:
            snapshot=check['input_snapshot']
            for key in ('premise','hypothesis'):
                assert hashlib.sha256(snapshot[key].encode()).hexdigest()==snapshot[key+'_sha256']
            audit=audit_relations(snapshot['hypothesis'],snapshot['premise'])
            _,held=apply_relation_policy(check['raw_prediction'],audit)
            rows.append({'id':case_id,'unit':'claim relation guard','previousHeld':check['held'],
                'v24Held':held,'newAudit':audit})
    else:
        for retrieval in result['answer_coverage']['retrieval']:
            for c in retrieval.get('comparisons',[]):
                if not (c.get('conflict') or c.get('directional_disagreement')):continue
                left,right=c['left_evidence'],c['right_evidence']
                rows.append({'id':case_id,'unit':'source comparison','previousConflict':c.get('conflict'),
                    'previousUncertain':c.get('directional_disagreement'),
                    'v24SkipIndependentComparison':overlapping_same_source(left,right),
                    'v24RelationAudit':audit_relations(left['text'],right['text'])})
diagnosis=read(root/'outputs/final-v23-1-no-answer-audit-20261026/로컬_원인재현_결과.json')
noise=diagnosis['obviousNonbodyCandidates']
artifact={'pipelineVersion':PIPELINE_VERSION,'apiCalls':0,'modelInferences':0,
    'codeHashes':{str(p.relative_to(root)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in (root/'backend/app').rglob('*.py')},
    'policyInputs':rows,'savedStructuralArtifacts':len(noise),
    'emptyAfterContentRuns':sum(not content_runs(r['text']) for r in noise),
    'note':'Policy-only replay of fixed saved inputs; not new generated answers, final statuses, factual accuracy or recovered-case count.'}
out.mkdir(parents=True,exist_ok=True)
with (out/args.output).open('x',encoding='utf-8') as f:json.dump(artifact,f,ensure_ascii=False,indent=2)
print(json.dumps(artifact,ensure_ascii=False))
