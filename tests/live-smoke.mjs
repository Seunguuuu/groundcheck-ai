// Explicit opt-in: this calls the configured LLM and consumes its quota.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
if (process.env.LIVE_API_TEST !== '1') throw new Error('Set LIVE_API_TEST=1 to allow real API calls.');
const base = process.env.FRONTEND_URL || 'http://localhost:3000';
await fs.mkdir('test-results', {recursive:true});
const form = new FormData();
form.append('file', new File(['달은 지구의 자연위성이다.'], 'moon.txt', {type:'text/plain'}));
const upload = await fetch(`${base}/api/documents`, {method:'POST',body:form});
const document = await upload.json();
assert.equal(upload.status, 200, JSON.stringify(document));
assert.equal(document.text, '달은 지구의 자연위성이다.');
const start=Date.now();
const response=await fetch(`${base}/api/verify`, {method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({documentName:document.name,documentText:document.text,question:'달은 무엇인가요? 한 문장으로 답해주세요.'}),signal:AbortSignal.timeout(180000)});
const data=await response.json();
await fs.writeFile('test-results/live-verification.json',JSON.stringify({httpStatus:response.status,elapsedMs:Date.now()-start,result:data},null,2));
console.log(JSON.stringify({httpStatus:response.status,status:data.status,persisted:data.persisted,engine:data.engine,claims:data.claims?.length,sourceChecks:data.sourceChecks?.length,error:data.error}));
assert.equal(response.status,200);
assert.equal(data.persisted,true);
assert.equal(data.engine,'mDeBERTa NLI');
assert.ok(data.claims.length > 0, 'No verifiable claims: not a successful answer verification');
if(data.status==='needs_review') {
  const review=await fetch(`${base}/api/reviews`,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({runId:data.runId,decisions:data.claims.map(claim=>({claim_id:claim.id,label:claim.label,comment:'자동 통합 점검: 기존 판정 유지'}))})});
  const reviewed=await review.json();
  await fs.writeFile('test-results/live-review.json',JSON.stringify(reviewed,null,2));
  assert.equal(review.status,200);
  assert.equal(reviewed.status,'completed');
  assert.equal(reviewed.persisted,true);
  assert.ok(reviewed.claims.every(claim=>claim.humanReviewed));
  console.log('Frontend proxy -> real model -> PostgreSQL -> review resume: passed');
}
