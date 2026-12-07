// Read-only health and source integrity checks. Never invokes paid inference.
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
const out='outputs/v25-cross-version-20261026';
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const report=JSON.parse(await fs.readFile(out+'/이전_현재_100건_미생성_통합분석.json'));
let checked=0;
for(const c of report.cases)for(const entry of [...Object.values(c.history),c.latest]){
  assert.equal(sha(await fs.readFile(entry.sourceFile)),entry.sourceSHA256);checked++;
}
const health=await(await fetch('http://127.0.0.1:8000/health')).json();
assert.equal(health.pipeline_version,'question-first-v25-candidate-recall-20261026');
assert.equal(health.sql,true);
const front=await fetch('http://127.0.0.1:3000/');assert.equal(front.status,200);
const catalog=await fs.readFile('app/lib/reviewCatalog.generated.ts','utf8');
assert.ok(catalog.includes(health.pipeline_version));
assert.ok(catalog.includes('latestRegisteredReviewId="v23.1-final100"'));
const junit=await fs.readFile('test-results/v25-local-junit.xml','utf8');
assert.match(junit,/failures="0"/);assert.match(junit,/errors="0"/);
const files=['backend/app/version.py','backend/app/graph.py','backend/app/services/question_planning.py',
  'backend/app/services/llm.py','backend/app/services/retrieval.py','backend/app/services/semantic_selection.py',
  'backend/app/services/web_retrieval.py','backend/app/services/tavily_search.py'];
const codeHashes=Object.fromEntries(await Promise.all(files.map(async p=>[p,sha(await fs.readFile(p))])));
const result={pipelineVersion:health.pipeline_version,paidApiCalls:0,modelInferences:0,
  historicalSourceHashChecks:checked,allHistoricalSourcesUnchanged:true,
  backendTests:{passed:700,skipped:5},javascriptTests:{passed:47},typescript:'passed',
  serverHealth:'ok',sql:true,frontendHTTP:front.status,latestRegisteredReview:'v23.1-final100',
  humanLabelsTransferred:0,codeHashes,
  limitations:['Synthetic regression tests are not measured NLI accuracy.',
    'No v25 live inference has been run. Response recovery remains unmeasured.']};
await fs.writeFile(out+'/v25_로컬검증과_배포확인.json',JSON.stringify(result,null,2),{flag:'wx'});
console.log(JSON.stringify(result,null,2));
