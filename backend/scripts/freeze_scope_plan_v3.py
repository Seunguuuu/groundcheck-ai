"""Freeze unreviewed data and policy hashes before annotation or inference."""
import hashlib
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
source=ROOT/'public/evaluation/nli-scope-v3.json'
data=json.loads(source.read_text(encoding='utf-8'))
rows=data['cases']
assert len(rows)==12 and len({r['id'] for r in rows})==12
assert all(not r['label_a'] and not r['label_b'] for r in rows)
old=[]
for path in [ROOT/'public/evaluation/nli-review-v2.json',ROOT/'examples/nli-evaluation/dev-v1.json',ROOT/'examples/nli-evaluation/holdout-v1.json']:
    d=json.loads(path.read_text(encoding='utf-8'));old.extend(d['cases'] if isinstance(d,dict) else d)
assert not {(r['premise'],r['hypothesis']) for r in rows}&{(r['premise'],r['hypothesis']) for r in old}
assert not {r['family'] for r in rows}&{r['family'] for r in old}
files=[source,ROOT/'backend/app/services/attribute_scope.py',ROOT/'backend/app/services/verification_policy.py',
    ROOT/'backend/app/services/relation_audit.py',ROOT/'examples/nli-evaluation/models-v1.json']
plan={'version':'scope-v3-plan-20261010','cases':12,'status':'awaiting_human_review_no_inference',
    'data_and_code_sha256':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
    'threshold':.8,'comparison':'Same cached raw model predictions under the attribute guard enabled vs disabled; all other policies fixed.',
    'primary_metrics':{
        'new_guard_false_hold_rate':'Among human supported/refuted cases, count the new attribute guard rejecting the pair / all human supported/refuted cases.',
        'additional_policy_abstention':'Among human supported/refuted cases decided without the new guard, count cases newly abstained with it / those previously decided cases.',
        'false_decision_rate':'Wrong policy decisions / non-abstained policy decisions.',
        'abstention_rate':'Abstained / all cases.'},
    'constraints':['Do not tune policy on these results and call a rerun independent.',
        'Author-created diagnostic cases; new IDs and subjects do not establish independence.',
        'No model predictions or suggested labels shown before review.',
        'Record actual reviewer provenance; do not reuse B agreement from a different dataset.']}
out=ROOT/'examples/nli-evaluation/scope-v3-plan.json'
with out.open('x',encoding='utf-8') as stream:json.dump(plan,stream,ensure_ascii=False,indent=2)
print(json.dumps({'cases':12,'overlap':0,'inference_run':False,'plan':str(out)},ensure_ascii=False))
