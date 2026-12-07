// Human-approved scope: 100 questions including pilot; 2 connection retries total.
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {LiveBudget} from './lib/live-budget.mjs';
import {blockingError,hasGeneratedAnswer,visibleSearchUsage} from './lib/no-answer-recovery.mjs';
if(process.env.LIVE_API_TEST!=='1')throw new Error('Explicit live API approval required');
const variant=process.env.LIVE_VARIANT??'v21';
if(!['v21','v22'].includes(variant))throw new Error('Unsupported approved variant');
const VERSION=variant==='v22'?'question-first-v22-field-ranked-20261025':'question-first-v21-semantic-gates-20261025';
const full=process.argv.includes('--full'),tag=full?'full':'pilot';
const out=`test-results/pre-review-${variant}-20261025-${tag}`;
const ids=full?Array.from({length:100},(_,i)=>'R'+String(i+1).padStart(3,'0')):
  ['R001','R003','R056','R059','R063','R078','R085','R100'];
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const hashes={};async function collect(dir){for(const d of (await fs.readdir(dir,{withFileTypes:true})).sort((a,b)=>a.name.localeCompare(b.name))){
  const p=dir+'/'+d.name;if(d.isDirectory()&&d.name!=='__pycache__')await collect(p);
  else if(d.isFile()&&p.endsWith('.py'))hashes[p]=sha(await fs.readFile(p));}}
await collect('backend/app');
const base='http://127.0.0.1:8000',health=await(await fetch(base+'/health')).json();
if(health.pipeline_version!==VERSION||!health.sql||health.nli_mode!=='transformers'||!health.llm_mode?.startsWith('gemini:')
  ||!health.web_search?.configured||health.retrieval_profile!=='general')throw new Error('Real backend not ready');
const containerScript='import hashlib,json;from pathlib import Path;print(json.dumps({"backend/"+str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path("/app/app").rglob("*.py")}))';
const actual=JSON.parse(execFileSync('docker',['exec','groundcheckai-api-1','python','-c',containerScript],{encoding:'utf8'}));
if(Object.keys(actual).length!==Object.keys(hashes).length||Object.entries(hashes).some(([p,h])=>actual[p]!==h))throw new Error('Runtime/workspace code differ');
const codeFingerprint=sha(JSON.stringify(hashes));
let previousSubmissions=0,previousRetries=0;
if(variant==='v22'){
  const previous=JSON.parse(await fs.readFile('test-results/pre-review-v21-20261025-approved-budget.json'));
  if(!previous.retired||previous.events.filter(e=>!e.retry).length!==8)throw new Error('Prior version must be retired after its 8-case pilot');
  previousSubmissions=previous.events.length;previousRetries=previous.events.filter(e=>e.retry).length;
}
const budget=await LiveBudget.open(`test-results/pre-review-${variant}-20261025-approved-budget.json`,{
  pipelineVersion:VERSION,codeFingerprint,maxUniqueQuestions:100,maxConnectionRetries:2-previousRetries});
const cases=[];for(const id of ids){const bytes=await fs.readFile(`test-results/feedback-random-100-v17.1-20261015/${id}.json`);
  cases.push({id,question:JSON.parse(bytes).question,inputSHA256:sha(bytes)});}
await fs.mkdir(out);
await fs.writeFile(out+'/plan-before-inference.json',JSON.stringify({cases,codeHashes:hashes,codeFingerprint,
  health,imageId:execFileSync('docker',['image','inspect','groundcheckai-api','--format','{{.Id}}'],{encoding:'utf8'}).trim(),
  workers:2,createdAt:new Date().toISOString(),datasetUse:'development_regression',humanGoldAdded:0,
  approvedScope:'100 question submissions including pilot; max 2 total connection retries; internal external API calls may be multiple'},null,2));
const records=[];
if(full){const pilot=`test-results/pre-review-${variant}-20261025-pilot`;const p=JSON.parse(await fs.readFile(pilot+'/plan-before-inference.json'));
  const pilotSummary=JSON.parse(await fs.readFile(pilot+'/summary.json'));
  if(p.codeFingerprint!==codeFingerprint||p.health.pipeline_version!==VERSION)throw new Error('Pilot frozen code changed');
  for(const c of p.cases){const bytes=await fs.readFile(`${pilot}/${c.id}.json`),r=JSON.parse(bytes);
    const target=cases.find(t=>t.id===c.id);
    if(!target||target.question!==c.question||target.inputSHA256!==c.inputSHA256||sha(bytes)!==pilotSummary.recordHashes?.[c.id])throw new Error('Pilot input/record hash changed');
    if(r.httpStatus!==200||r.question!==c.question||r.pipelineVersion!==VERSION||!r.savedAnswerMatches||blockingError(200,r.result))throw new Error('Pilot not reusable');
    const seeded={...r,seededFrom:pilot};await fs.writeFile(`${out}/${c.id}.json`,JSON.stringify(seeded,null,2),{flag:'wx'});records.push(seeded);}}
const pending=cases.filter(c=>!records.some(r=>r.id===c.id));let cursor=0,stop=null;
function connectionFailure(r){const text=JSON.stringify(r.result??{});
  return r.httpStatus===502&&/RemoteProtocolError|Server disconnected|ConnectTimeout/.test(text)
    ||r.httpStatus===200&&/"error_type":"(?:RemoteProtocolError|ConnectTimeout)"/.test(text);}
async function one(c){let attempt=0;
  for(;;){let r={id:c.id,question:c.question,pipelineVersion:VERSION,startedAt:new Date().toISOString()};const t=Date.now();
    try{await budget.request(c.id,sha(c.question),{retry:attempt>0,run:out});console.log(`START ${c.id} attempt=${attempt+1}`);
      const response=await fetch(base+'/verify',{method:'POST',headers:{'content-type':'application/json'},
        body:JSON.stringify({question:c.question}),signal:AbortSignal.timeout(600000)});
      r.httpStatus=response.status;r.result=await response.json();r.visibleUsage=visibleSearchUsage(r.result);
      if(response.ok&&r.result.pipeline_version!==VERSION)throw new Error('Response version mismatch');
      if(response.ok&&r.result.thread_id){const saved=await fetch(base+'/verify/'+r.result.thread_id);const copy=await saved.json();
        r.savedAnswerMatches=saved.ok&&copy.answer===r.result.answer&&copy.pipeline_version===VERSION;}
    }catch(e){r.error=e.name+': '+e.message;}
    r.elapsedMs=Date.now()-t;
    if(!r.error&&connectionFailure(r)&&budget.retriesUsed<budget.data.policy.maxConnectionRetries){
      await fs.mkdir(out+'/failed-attempts',{recursive:true});
      await fs.writeFile(`${out}/failed-attempts/${c.id}-${Date.now()}.json`,JSON.stringify(r,null,2),{flag:'wx'});
      attempt++;await new Promise(resolve=>setTimeout(resolve,2500));continue;
    }
    await fs.writeFile(`${out}/${c.id}.json`,JSON.stringify(r,null,2),{flag:'wx'});records.push(r);
    stop=r.error?'transport_or_budget_or_version_error':blockingError(r.httpStatus,r.result)||stop;
    if(r.httpStatus===200&&!r.savedAnswerMatches)stop='saved_answer_version_mismatch';
    await fs.writeFile(out+'/progress.json',JSON.stringify({planned:cases.length,finished:records.length,stopReason:stop,updatedAt:new Date().toISOString()}));
    console.log(JSON.stringify({id:c.id,http:r.httpStatus,status:r.result?.status,answer:hasGeneratedAnswer(r),stop}));break;
  }}
if(pending.length)await one(pending[cursor++]);
async function worker(){while(cursor<pending.length&&!stop)await one(pending[cursor++]);}
await Promise.all([worker(),worker()]);
const statuses={};for(const r of records){const k=r.result?.status??'error';statuses[k]=(statuses[k]??0)+1;}
const summary={planned:cases.length,attempted:records.length,statuses,withAnswer:records.filter(hasGeneratedAnswer).length,
  savedMatches:records.filter(r=>r.savedAnswerMatches).length,seededSameVersion:records.filter(r=>r.seededFrom).length,
  stopReason:stop,humanGoldAdded:0,sameVersion100:full&&records.length===100&&records.every(r=>r.httpStatus===200&&r.savedAnswerMatches),
  approvedBudgetSubmissions:budget.data.events.length,approvedConnectionRetriesUsed:budget.retriesUsed,
  previousVersionSubmissions:previousSubmissions,totalApprovalScopeSubmissions:previousSubmissions+budget.data.events.length,
  reportedVisibleCredits:records.reduce((n,r)=>n+(r.visibleUsage?.visibleReportedCredits??0),0),completeBilling:false};
summary.recordHashes={};for(const r of records)summary.recordHashes[r.id]=sha(await fs.readFile(`${out}/${r.id}.json`));
await fs.writeFile(out+'/summary.json',JSON.stringify(summary,null,2));console.log(JSON.stringify(summary));
