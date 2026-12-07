// Read only saved logs; import compatibility is NOT 100 new model executions.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import {parseSavedCases,newSession,restoreSession,reviewSummary} from '../app/lib/blindReview.ts';
const values=[];
for(let i=1;i<=100;i++)values.push(JSON.parse(await fs.readFile(`test-results/feedback-random-100-v17.1-20261015/R${String(i).padStart(3,'0')}.json`,'utf8')));
const session=newSession(await parseSavedCases(values));
assert.equal(session.cases.length,100);
const restored=await restoreSession(JSON.parse(JSON.stringify(session)));
const summary=reviewSummary(restored);
assert.equal(summary.locked,0);assert.equal(summary.agreement,null);
await fs.mkdir('test-results/blind-review-ui-20261017',{recursive:true});
const result={savedRecordsImported:100,newModelExecutions:0,apiCalls:0,humanGoldN:0,
  casesWithPairs:session.cases.filter(c=>c.pairs.length).length,
  pairs:session.cases.reduce((n,c)=>n+c.pairs.length,0),draftBytes:Buffer.byteLength(JSON.stringify(session)),summary};
await fs.writeFile('test-results/blind-review-ui-20261017/saved-100-import.json',JSON.stringify(result,null,2));
console.log(JSON.stringify(result,null,2));
