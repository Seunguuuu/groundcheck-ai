// Preserve supplied A judgments verbatim. No model, search or DB calls.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import {restoreSession,parseSavedCases,newSession,mergeSessions,reviewSummary,digest} from '../app/lib/blindReview.ts';
const sources=['groundcheck-A-blind-review.json','groundcheck-A-blind-review (1).json','groundcheck-A-blind-review (2).json'];
const backups=[],hashes={};
for(const name of sources){const raw=await fs.readFile(`C:/Users/doris/Downloads/${name}`,'utf8');
  hashes[name]=await digest(raw);backups.push(await restoreSession(JSON.parse(raw)));}
const records=[];
for(let i=1;i<=100;i++)records.push(JSON.parse(await fs.readFile(`test-results/feedback-random-100-v17.1-20261015/R${String(i).padStart(3,'0')}.json`,'utf8')));
const merged=mergeSessions([...backups,newSession(await parseSavedCases(records))]);
await restoreSession(merged);
for(const s of backups)for(const [id,review] of Object.entries(s.reviews))assert.deepEqual(merged.reviews[id],review);
const summary=reviewSummary(merged);
assert.equal(summary.planned,100);assert.equal(summary.locked,3);assert.equal(summary.detailedCases,3);
const out='outputs/a-review-continuation-20261025';await fs.mkdir(out,{recursive:true});
await fs.writeFile(`${out}/A검수_100문항_이어하기.json`,JSON.stringify(merged,null,2),{flag:'wx'});
await fs.writeFile(`${out}/보존확인.json`,JSON.stringify({sourceSHA256:hashes,summary,
  preservedReviewIds:Object.keys(merged.reviews),firstUnreviewed:merged.cases.find(c=>!merged.reviews[c.id]?.lockedAt)?.id,
  apiCalls:0,newHumanLabels:0,sourceFilesModified:false},null,2),{flag:'wx'});
console.log(JSON.stringify({summary,firstUnreviewed:merged.cases.find(c=>!merged.reviews[c.id]?.lockedAt)?.id},null,2));
