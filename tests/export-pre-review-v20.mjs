// Exports only a complete frozen 100-case run. Human judgments are always blank.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import {parseSavedCases,newSession,blankReview,restoreSession,digest} from '../app/lib/blindReview.ts';
const run=process.argv[2];
if(!/^test-results\/pre-review-v20-20261025-[a-z0-9-]+$/.test(run??''))throw new Error('Specify frozen run directory');
const plan=JSON.parse(await fs.readFile(`${run}/plan-before-inference.json`));
const summary=JSON.parse(await fs.readFile(`${run}/summary.json`));
assert.equal(plan.cases.length,100);assert.equal(summary.sameVersion100,true);
const records=[];
for(const c of plan.cases){const r=JSON.parse(await fs.readFile(`${run}/${c.id}.json`));
  assert.equal(r.httpStatus,200);assert.equal(r.question,c.question);assert.equal(r.pipelineVersion,plan.health.pipeline_version);
  assert.equal(r.savedAnswerMatches,true);records.push(r);}
const cases=await parseSavedCases(records),session=newSession(cases);
// A reproducible NLI detailed subset, chosen without looking at predicted labels.
// Each selected case retains ALL its raw input pairs, not just agreeing ones.
const candidates=await Promise.all(cases.filter(c=>c.pairs.some(p=>p.trace!=='unmeasured')).map(async c=>({id:c.id,key:await digest(c.id+'-v20-detail')})));
candidates.sort((a,b)=>a.key.localeCompare(b.key));
const detailed=new Set(candidates.slice(0,30).map(c=>c.id));
for(const c of cases)session.reviews[c.id]=blankReview(detailed.has(c.id)?'detailed':'answer_only');
await restoreSession(session);
assert.ok(Object.values(session.reviews).every(r=>!r.lockedAt&&!r.revealedAt&&!r.adequacy&&!r.reason));
const out='outputs/pre-review-v20-20261025';await fs.mkdir(out,{recursive:true});
const name='GroundCheck_A_최종검수준비_100문항_v20_20261025.json',bytes=JSON.stringify(session,null,2);
await fs.writeFile(`${out}/${name}`,bytes,{flag:'wx'});
await fs.writeFile(`C:/Users/doris/Downloads/${name}`,bytes,{flag:'wx'});
await fs.writeFile(`${out}/검수셋_명세.json`,JSON.stringify({run,pipelineVersion:plan.health.pipeline_version,
  questionCount:100,reviewSHA256:await digest(bytes),humanJudgments:0,independentBlindTest:false,
  detailedCaseIds:[...detailed].sort(),detailedPairCount:cases.filter(c=>detailed.has(c.id)).reduce((n,c)=>n+c.pairs.length,0),
  note:'Development regression. Review all 100 answers; detailed subset selected by ID hash without labels. Unmeasured pairs excluded from agreement.',
  summary},null,2),{flag:'wx'});
console.log(JSON.stringify({name,detailedCases:detailed.size,total:100,humanJudgments:0}));
