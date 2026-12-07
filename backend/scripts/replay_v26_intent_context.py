"""Saved-input policy replay only; no web, LLM, NLI or review mutations."""
import os
os.environ['LLM_PROVIDER']='demo'
os.environ['NLI_MODE']='heuristic'
os.environ['GEMINI_API_KEY']=''
os.environ['OPENAI_API_KEY']=''
os.environ['TAVILY_API_KEY']=''
import hashlib
import json
from pathlib import Path
from app.services.question_planning import audited_plan, validate_plan, retrieval_query
from app.services.supplemental_research import plan_research
from app.services.passage_quality import valid_key_value_table
from app.services.completion_policy import repair_plan, evidence_quality_reason
from app.services.verification_policy import comparison_guard
from app.version import PIPELINE_VERSION

root=Path(__file__).resolve().parents[2]
run=root/'test-results/v25-no-answer22-20261026'
read=lambda p:json.loads(p.read_text(encoding='utf-8'))
digest=lambda b:hashlib.sha256(b).hexdigest()
summary=read(run/'summary.json')
records={}
for case_id,expected in summary['recordHashes'].items():
    raw=(run/f'{case_id}.json').read_bytes()
    assert digest(raw)==expected
    records[case_id]=json.loads(raw)
checks=[]
for case_id in ('R004','R022','R026','R052'):
    r=records[case_id];question=r['question']
    p=audited_plan(question,None,failure_reason='simulated_invalid_json_no_original_plan_available')
    assert p and p.audit['recovered']
    repair=repair_plan({'question':question,'question_intents':p})
    assert repair
    checks.append({'id':case_id,'check':'local_metadata_recovery_and_repair_route',
        'fixture':'Simulated invalid JSON; original rejected metadata was NOT stored.',
        'intents':p,'audit':p.audit,'repairAvailable':bool(repair),'newGeneratedAnswer':None})
for case_id in ('R045','R057','R089'):
    r=records[case_id];question=r['question'];old=r['result']['answer_coverage']['question_plan']['intents'][0]
    p=validate_plan(question,{'intents':[{'subject':old['subject'],'kind':old['plan_kind'],
        'keywords':old['focus_terms'],'search_keywords':old['discovery_terms'],'condition_keywords':[]}]})
    assert p
    queries=plan_research(question,{'status':'abstained'},set(),requirements=p)
    assert queries and all(p[0]['subject'] in x['query'] for x in queries)
    if case_id=='R045':assert ' A ' in ' '+retrieval_query(p[0])+' '
    if case_id=='R057':assert '두 번' in retrieval_query(p[0])
    checks.append({'id':case_id,'check':'saved_intent_query_rebuild_no_inference',
        'oldQuery':r['result']['answer_coverage']['retrieval'][0]['query'],
        'newQuery':retrieval_query(p[0]),'researchQueries':[x['query'] for x in queries],
        'newGeneratedAnswer':None})
r=records['R030']
samples=r['result']['answer_coverage']['retrieval'][0]['semantic_relevance']['rejected_window_samples']
table=next(x['text'] for x in samples if '128비트' in x['text'] and x['text'].startswith('|'))
assert valid_key_value_table(table) and evidence_quality_reason(table) is None
assert comparison_guard('IPv6 주소 길이는 128비트입니다.',table,semantic_confirmed=True)
checks.append({'id':'R030','check':'saved_original_field_value_table',
    'originalSHA256':digest(table.encode()),'originalText':table,
    'candidateQualityAccepted':True,'automaticNLIStillHeld':True,'newGeneratedAnswer':None})
for case_id,expected in summary['recordHashes'].items():
    assert digest((run/f'{case_id}.json').read_bytes())==expected
result={'pipelineVersion':PIPELINE_VERSION,'apiCalls':0,'modelInferences':0,
    'sourceRecordsUnchanged':22,'humanLabelsAdded':0,'checks':checks,
    'codeHashes':{str(p.relative_to(root)).replace('\\','/'):digest(p.read_bytes())
                  for p in (root/'backend/app').rglob('*.py')},
    'limitations':['Routing/query/table policy replay only, not measured answer recovery.',
        'Invalid question plan inputs are synthetic because rejected raw metadata was not saved.',
        'No NLI accuracy or live response count can be inferred.']}
out=root/'outputs/v26-local-20261026';out.mkdir(parents=True,exist_ok=True)
with (out/'v26_저장로그_로컬재생.json').open('x',encoding='utf-8') as f:
    json.dump(result,f,ensure_ascii=False,indent=2)
print(json.dumps({'checks':len(checks),'apiCalls':0,'unchangedRecords':22}))
