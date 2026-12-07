import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import {restoreSession} from '../app/lib/blindReview.ts';
import {identifyReview,importVersionWarning,safePipelineVersion} from '../app/lib/reviewProvenance.ts';
import {reviewCatalog,developmentPipelineVersion,latestRegisteredReviewId} from '../app/lib/reviewCatalog.generated.ts';
import {reviewContextResponse} from '../app/lib/reviewContext.ts';

const catalog=[
  {id:'old',label:'구버전',pipelineVersion:null,caseCount:2,fingerprints:{A:'a',B:'b'}},
  {id:'current',label:'현재 자료',pipelineVersion:'question-first-v2',caseCount:2,fingerprints:{A:'a2',B:'b'}}];
const session=(...rows)=>({cases:rows.map(([id,fingerprint])=>({id,fingerprint}))});
test('full input identity, not identical question/answer, determines the known cohort',()=>{
  const old=identifyReview(session(['A','a'],['B','b']),catalog,'current');
  assert.equal(old.kind,'known');assert.equal(old.cohortId,'old');assert.equal(old.isLatestRegistered,false);
  assert.match(importVersionWarning(old,'question-first-v2'),/구버전/);
  const current=identifyReview(session(['A','a2'],['B','b']),catalog,'current');
  assert.equal(importVersionWarning(current,'question-first-v2'),null);
  assert.match(importVersionWarning(current,'question-first-v3'),/실행 서버/);
  assert.match(importVersionWarning(current,null),/오프라인으로 검수/);
});
test('ambiguous subsets, mixed inputs, and unknown inputs never inherit server version',()=>{
  const ambiguous=identifyReview(session(['B','b']),catalog,'current');
  assert.equal(ambiguous.kind,'ambiguous');assert.equal(ambiguous.pipelineVersion,null);
  const mixed=identifyReview(session(['A','a'],['B','other']),catalog,'current');
  assert.equal(mixed.kind,'mixed');assert.equal(mixed.matchedCases,1);assert.equal(mixed.cohortId,null);
  const unknown=identifyReview(session(['X','x']),catalog,'current');
  assert.equal(unknown.kind,'unknown');assert.match(importVersionWarning(unknown,'question-first-v2'),/추정하지 않습니다/);
});
test('public catalog is restricted to identities, labels and pipeline metadata',async()=>{
  assert.ok(reviewCatalog.length>=3);
  for(const c of reviewCatalog){
    assert.deepEqual(Object.keys(c).sort(),['caseCount','fingerprints','id','label','pipelineVersion'].sort());
    assert.equal(Object.keys(c.fingerprints).length,c.caseCount);
    for(const [id,fp] of Object.entries(c.fingerprints)){assert.match(id,/^R\d{3}$/);assert.match(fp,/^[0-9a-f]{64}$/);}
  }
  const code=await fs.readFile('backend/app/version.py','utf8');
  assert.equal(developmentPipelineVersion,code.match(/^PIPELINE_VERSION\s*=\s*['"]([^'"]+)['"]/m)?.[1]);
});
test('a selected12 cohort is distinct from full100 even when server version matches',()=>{
  const selected={...catalog[1],id:'selected12',label:'v23 선별 12문항',caseCount:12};
  const p=identifyReview(session(['A','a2']),[selected],'full100');
  assert.match(importVersionWarning(p,'question-first-v2'),/전체 100건 검수셋과 별개/);
});
test('actual old backup and final-v22 are recognized without changing either file',async t=>{
  const oldFile='outputs/review-A-20261025-upload3/A_첨부원본_보존.json';
  const freshFile='outputs/pre-review-v22-20261025/GroundCheck_A_최종검수_100문항_v22_20261025.json';
  for(const [file,id] of [[oldFile,'original-v17.1'],[freshFile,'v22']]){
    let bytes;
    try { bytes=await fs.readFile(file); }
    catch(e) { if(e.code==='ENOENT' && process.env.GROUNDCHECK_REQUIRE_PRIVATE_REPLAYS!=='1') {t.skip('Private review backup unavailable');return;} throw e; }
    const s=await restoreSession(JSON.parse(bytes));
    assert.equal(identifyReview(s).cohortId,id);assert.deepEqual(await fs.readFile(file),bytes);
  }
});

test('completed v23.1 export, when present, is registered as the latest full100 without changing human labels',async t=>{
  const file='outputs/final-v23-1-100-20261026/GroundCheck_A_v23_1_최종100문항_20261026.json';
  let bytes;try{bytes=await fs.readFile(file);}catch(e){if(e.code==='ENOENT'){t.skip('Final100 not completed yet');return;}throw e;}
  const s=await restoreSession(JSON.parse(bytes));
  assert.equal(s.cases.length,100);assert.equal(latestRegisteredReviewId,'v23.1-final100');
  const identity=identifyReview(s);assert.equal(identity.cohortId,'v23.1-final100');
  assert.equal(identity.isLatestRegistered,true);assert.equal(importVersionWarning(identity,'question-first-v23-1-domainfix-20261026'),null);
  assert.ok(Object.values(s.reviews).every(r=>!r.adequacy&&!r.coverage&&!r.lockedAt&&!r.revealedAt));
  assert.deepEqual(await fs.readFile(file),bytes);
});
test('health proxy is a GET-only read and exposes no other health or credential fields',async()=>{
  const seen=[];const response=await reviewContextResponse('http://127.0.0.1:8000/',async(url,options)=>{
    seen.push({url,method:options.method});
    return Response.json({pipeline_version:'question-first-v23-clean-context-20261025',sql:true,
      api_key:'never-return-this',configured_llm_model:'hidden'});
  });
  assert.equal(response.status,200);assert.deepEqual(seen,[{url:'http://127.0.0.1:8000/health',method:'GET'}]);
  assert.deepEqual(await response.json(),{pipeline_version:'question-first-v23-clean-context-20261025'});
  assert.equal(response.headers.get('cache-control'),'no-store');
});
test('unavailable or malformed health is explicit unknown, never a guessed current version',async()=>{
  assert.deepEqual(await(await reviewContextResponse(undefined,()=>assert.fail())).json(),{pipeline_version:null});
  for(const value of [undefined,{},'bad\nversion','x'.repeat(121)]){
    assert.equal(safePipelineVersion(value),null);
    const response=await reviewContextResponse('http://127.0.0.1:8000',async()=>Response.json({pipeline_version:value,secret:'never-return'}));
    assert.equal(response.status,503);assert.deepEqual(await response.json(),{pipeline_version:null});
  }
});
