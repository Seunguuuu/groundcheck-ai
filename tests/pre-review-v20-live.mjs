// Same-version review preparation. Only question text enters the live API.
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {hasGeneratedAnswer,blockingError,visibleSearchUsage} from './lib/no-answer-recovery.mjs';
const validateOnly=process.argv.includes('--validate-only');
if(!validateOnly&&process.env.LIVE_API_TEST!=='1')throw new Error('LIVE_API_TEST=1 required');
const full=process.argv.includes('--full');
const tag=process.env.LIVE_RUN_TAG??(full?'full':'pilot');
if(!/^[a-z0-9-]{1,60}$/.test(tag))throw new Error('Invalid tag');
const out=`test-results/pre-review-v20-20261025-${tag}`;
const ids=full?Array.from({length:100},(_,i)=>'R'+String(i+1).padStart(3,'0')):
  ['R001','R002','R003','R006','R056','R059','R078','R100'];
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const codeHashes={};
async function collect(dir){for(const d of await fs.readdir(dir,{withFileTypes:true})){
  const name=`${dir}/${d.name}`;if(d.isDirectory()&&d.name!=='__pycache__')await collect(name);
  else if(d.isFile()&&name.endsWith('.py'))codeHashes[name]=sha(await fs.readFile(name));}}
await collect('backend/app');
const cases=[];
for(const id of ids){const raw=await fs.readFile(`test-results/feedback-random-100-v17.1-20261015/${id}.json`);
  const old=JSON.parse(raw);cases.push({id,question:old.question,inputSHA256:sha(raw)});}
const base='http://127.0.0.1:8000';
const health=await(await fetch(`${base}/health`,{signal:AbortSignal.timeout(30000)})).json();
if(health.pipeline_version!=='question-first-v20.1-pre-review-20261025'||!health.sql||health.nli_mode!=='transformers'
  || !health.web_search?.configured || health.retrieval_profile!=='general')throw new Error('Backend not ready');
const resume=process.argv.includes('--resume');
if(validateOnly&&!resume)throw new Error('Read-only validation requires --resume');
let workspaceMatchesFrozen=true;
if(resume){
  const old=JSON.parse(await fs.readFile(`${out}/plan-before-inference.json`));
  if(JSON.stringify(old.cases)!==JSON.stringify(cases)||old.health.pipeline_version!==health.pipeline_version)
    throw new Error('Frozen inputs/version changed; resume forbidden');
  workspaceMatchesFrozen=JSON.stringify(old.codeHashes)===JSON.stringify(codeHashes);
  if(!workspaceMatchesFrozen){
    if(!process.argv.includes('--frozen-container'))throw new Error('Workspace code changed; explicit frozen container verification required');
    const script='import hashlib,json; from pathlib import Path; print(json.dumps({"backend/"+str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path("/app/app").rglob("*.py")}))';
    const actual=JSON.parse(execFileSync('docker',['exec','groundcheckai-api-1','python','-c',script],{encoding:'utf8'}));
    if(Object.keys(actual).length!==Object.keys(old.codeHashes).length||Object.entries(old.codeHashes).some(([p,h])=>actual[p]!==h))
      throw new Error('Running container code differs from frozen plan');
    console.log('FROZEN_CONTAINER_VERIFIED workspace contains unreleased changes');
  }
  for(const key of ['llm_mode','nli_mode','nli_model','retrieval_profile'])
    if(old.health[key]!==health[key])throw new Error('Frozen engine changed');
  const image=execFileSync('docker',['image','inspect','groundcheckai-api','--format','{{.Id}}'],{encoding:'utf8'}).trim();
  if(image!==old.imageId)throw new Error('Frozen Docker image changed');
}else{
await fs.mkdir(out);
await fs.writeFile(`${out}/plan-before-inference.json`,JSON.stringify({cases,codeHashes,health,
  imageId:execFileSync('docker',['image','inspect','groundcheckai-api','--format','{{.Id}}'],{encoding:'utf8'}).trim(),
  createdAt:new Date().toISOString(),workers:2,use:'development_regression',humanLabelsAdded:0,
  note:'No expected answers or previous reviewer labels are supplied to the model.'},null,2));
}
if(validateOnly){console.log(JSON.stringify({validated:true,paidRequests:0,resume,workspaceMatchesFrozen}));process.exit(0);}
const records=[];let cursor=0,stop=null;
if(resume){for(const c of cases){try{
  const r=JSON.parse(await fs.readFile(`${out}/${c.id}.json`));
  if(r.question!==c.question||r.pipelineVersion!==health.pipeline_version)
    throw new Error('Existing record inputs/version invalid');
  if(r.httpStatus!==200&&process.argv.includes('--retry-failed')){
    const archive=`${out}/failed-attempts`;await fs.mkdir(archive,{recursive:true});
    const target=`${archive}/${c.id}-${Date.now()}.json`;
    await fs.rename(`${out}/${c.id}.json`,target);
    console.log(`ARCHIVED_FAILED ${c.id} ${target}`);continue;
  }
  if(r.httpStatus!==200||!r.savedAnswerMatches)
    throw new Error('Existing record invalid; do not silently rerun');
  records.push(r);
}catch(e){if(e.code!=='ENOENT')throw e;}}}
const seedRun=process.env.LIVE_SEED_RUN;
if(seedRun&&!resume){
  if(!full||!/^test-results\/pre-review-v20-20261025-[a-z0-9-]+$/.test(seedRun))throw new Error('Invalid seed');
  const seedPlan=JSON.parse(await fs.readFile(`${seedRun}/plan-before-inference.json`));
  if(JSON.stringify(seedPlan.codeHashes)!==JSON.stringify(codeHashes)||seedPlan.health.pipeline_version!==health.pipeline_version)
    throw new Error('Pilot code/version differ');
  for(const c of seedPlan.cases){
    const target=cases.find(t=>t.id===c.id);
    if(!target||target.question!==c.question||target.inputSHA256!==c.inputSHA256)throw new Error('Pilot inputs differ');
    const r=JSON.parse(await fs.readFile(`${seedRun}/${c.id}.json`));
    if(r.httpStatus!==200||r.pipelineVersion!==health.pipeline_version||!r.savedAnswerMatches||blockingError(200,r.result))
      throw new Error('Pilot record not reusable');
    await fs.writeFile(`${out}/${c.id}.json`,JSON.stringify({...r,seededFrom:seedRun},null,2),{flag:'wx'});
    records.push({...r,seededFrom:seedRun});
  }
}
const pending=cases.filter(c=>!records.some(r=>r.id===c.id));
const maxNew=Number(process.env.LIVE_MAX_NEW??cases.length);
if(!Number.isInteger(maxNew)||maxNew<0||pending.length>maxNew)throw new Error('New request count exceeds explicitly approved limit');
if(resume)await fs.writeFile(`${out}/resume-${Date.now()}.json`,JSON.stringify({resumedAt:new Date().toISOString(),
  savedIds:records.map(r=>r.id),pendingIds:pending.map(r=>r.id),runtimeCodeVerified:true,workspaceMatchesFrozen,
  note:'No saved answer is rerun; existing input and engine version are frozen.'},null,2),{flag:'wx'});
async function run(c){const t=Date.now();console.log('START '+c.id);
  let r={id:c.id,question:c.question,startedAt:new Date().toISOString(),pipelineVersion:health.pipeline_version};
  try{const response=await fetch(`${base}/verify`,{method:'POST',headers:{'content-type':'application/json'},
    body:JSON.stringify({question:c.question}),signal:AbortSignal.timeout(600000)});
    r.httpStatus=response.status;r.result=await response.json();r.visibleUsage=visibleSearchUsage(r.result);
    stop=blockingError(r.httpStatus,r.result)||stop;
    if(response.ok&&r.result.thread_id){const saved=await fetch(`${base}/verify/${r.result.thread_id}`);
      r.savedAnswerMatches=saved.ok&&(await saved.json()).answer===r.result.answer;}
  }catch(e){r.error=e.name;stop='transport_error';}
  r.elapsedMs=Date.now()-t;
  await fs.writeFile(`${out}/${c.id}.json`,JSON.stringify(r,null,2),{flag:'wx'});records.push(r);
  await fs.writeFile(`${out}/progress.json`,JSON.stringify({planned:cases.length,finished:records.length,
    stopReason:stop,updatedAt:new Date().toISOString()}));
  console.log(JSON.stringify({id:c.id,http:r.httpStatus,status:r.result?.status,answer:hasGeneratedAnswer(r),stop}));}
if(pending.length)await run(pending[cursor++]);
async function worker(){while(cursor<pending.length&&!stop)await run(pending[cursor++]);}
await Promise.all([worker(),worker()]);
const statuses={};for(const r of records){let k=r.result?.status??'error';statuses[k]=(statuses[k]??0)+1;}
const summary={planned:cases.length,attempted:records.length,seededSameVersion:records.filter(r=>r.seededFrom).length,
  recoveredFromDatabase:records.filter(r=>r.recoveredFromDatabase).length,resumed:resume,
  statuses,withAnswer:records.filter(hasGeneratedAnswer).length,
  savedMatches:records.filter(r=>r.savedAnswerMatches).length,stopReason:stop,humanGoldAdded:0,
  sameVersion100:full&&records.length===100&&records.every(r=>r.httpStatus===200),
  reportedVisibleCredits:records.reduce((s,r)=>s+(r.visibleUsage?.visibleReportedCredits??0),0),completeBilling:false};
try{summary.archivedFailedAttempts=(await fs.readdir(`${out}/failed-attempts`)).filter(f=>f.endsWith('.json')).length;}
catch(e){if(e.code!=='ENOENT')throw e;summary.archivedFailedAttempts=0;}
await fs.writeFile(`${out}/summary.json`,JSON.stringify(summary,null,2));console.log(JSON.stringify(summary));
