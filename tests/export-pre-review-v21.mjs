import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import {parseSavedCases,newSession,blankReview,restoreSession,digest} from '../app/lib/blindReview.ts';
import {selectDetailedCases} from '../app/lib/reviewPatterns.ts';
const variant=process.env.LIVE_VARIANT??'v22';
assert.ok(['v21','v22'].includes(variant));
const run=`test-results/pre-review-${variant}-20261025-full`;
const plan=JSON.parse(await fs.readFile(run+'/plan-before-inference.json'));
const summary=JSON.parse(await fs.readFile(run+'/summary.json'));
assert.equal(summary.sameVersion100,true);assert.equal(summary.attempted,100);
const records=[];for(const c of plan.cases){const bytes=await fs.readFile(`${run}/${c.id}.json`),r=JSON.parse(bytes);
  assert.equal(crypto.createHash('sha256').update(bytes).digest('hex'),summary.recordHashes[c.id]);
  assert.equal(r.question,c.question);assert.equal(r.pipelineVersion,plan.health.pipeline_version);
  assert.equal(r.result.pipeline_version,plan.health.pipeline_version);assert.equal(r.savedAnswerMatches,true);records.push(r);}
const cases=await parseSavedCases(records),session=newSession(cases);
const detailed=new Set(await selectDetailedCases(cases,30));
for(const c of cases)session.reviews[c.id]=blankReview(detailed.has(c.id)?'detailed':'answer_only');
await restoreSession(session);assert.ok(Object.values(session.reviews).every(r=>!r.lockedAt&&!r.revealedAt&&!r.reason&&!r.adequacy));
const out=`outputs/pre-review-${variant}-20261025`;await fs.mkdir(out,{recursive:true});
const name=`GroundCheck_A_최종검수_100문항_${variant}_20261025.json`,bytes=JSON.stringify(session,null,2);
await fs.writeFile(`${out}/${name}`,bytes,{flag:'wx'});await fs.writeFile(`C:/Users/doris/Downloads/${name}`,bytes,{flag:'wx'});
await fs.writeFile(`${out}/검수셋_명세.json`,JSON.stringify({run,pipelineVersion:plan.health.pipeline_version,
  questionCount:100,reviewSHA256:await digest(bytes),humanJudgments:0,detailedCaseIds:[...detailed].sort(),
  detailedPairCount:cases.filter(c=>detailed.has(c.id)).reduce((n,c)=>n+c.pairs.length,0),
  independentBlindTest:false,sampling:'Overlapping question-pattern strata + ID hash; no prediction label used; all pairs retained per selected case.',summary},null,2),{flag:'wx'});
console.log(JSON.stringify({name,total:100,detailedCases:detailed.size,humanLabelsAdded:0}));
