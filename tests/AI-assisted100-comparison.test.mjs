import test from 'node:test';import assert from 'node:assert/strict';import fs from 'node:fs/promises';import crypto from 'node:crypto';
import {agreement} from '../scripts/lib/human-answer-comparison.mjs';
const hash=b=>crypto.createHash('sha256').update(b).digest('hex');
const dir='outputs/AI-assisted100-20261109';
const r=JSON.parse(await fs.readFile(dir+'/A_B_AI_100건_비교.json'));
const packet=JSON.parse(await fs.readFile('outputs/independent-review100-20261108/B_100건_입력자료.json'));
test('100 explicit AI annotations remain AI, exposed and non-blind, not a third human',()=>{
 assert.equal(r.rows.length,100);assert.equal(new Set(r.rows.map(x=>x.id)).size,100);
 assert.equal(r.humanReviewerCount,2);assert.equal(r.AIAssessorCount,1);
 assert.equal(r.AIExposedToHumanResults,true);assert.equal(r.AIIsIndependentBlindReviewer,false);
 assert.equal(r.measuresFactualAccuracy,false);assert.equal(r.measuresHumanNliAgreement,false);
 assert.equal(r.additionalGeminiCalls,0);assert.equal(r.searchCalls,0);
});
test('all AI judgments bind to the same immutable answers and full evidence hashes',()=>{
 for(const row of r.rows){const c=packet.cases.find(x=>x.id===row.id);assert.ok(c);
  assert.equal(row.AI.fingerprint,c.fingerprint);assert.equal(row.answer,c.answer);
  assert.deepEqual(row.AI.evidenceTextHashes,c.evidence.map(e=>hash(e.text)));
  assert.ok(row.AI.reason.length>5);}
});
test('missing stored sources are unknown, not fabricated factual mistakes',()=>{
 const missing=r.rows.filter(x=>x.AI.sourceSupport==='no_stored_evidence');
 assert.equal(missing.length,11);assert.ok(missing.every(x=>x.AI.adequacy==='unverifiable'));
 assert.equal(r.counts.AI.appropriate+r.counts.AI.inappropriate+r.counts.AI.unverifiable,100);
 assert.equal(r.counts.AI.full+r.counts.AI.partial+r.counts.AI.missing,100);
});
test('human judgments and pairwise agreement are preserved and recomputed exactly',async()=>{
 const file='outputs/review-B100-20261109/A_B_100건_비교.json',raw=await fs.readFile(file),human=JSON.parse(raw);
 assert.equal(hash(raw),r.sourceHashes.humanComparison);
 for(const row of r.rows){const old=human.rows.find(x=>x.id===row.id);assert.deepEqual(row.A,old.A);assert.deepEqual(row.B,old.B);}
 for(const [l,b]of [['A','B'],['A','AI'],['B','AI']]){
  const mapped=r.rows.map(x=>({A:x[l],B:x[b]}));assert.deepEqual(agreement(mapped,'adequacy',['appropriate','inappropriate','unverifiable']),r.pairwise[l+'_'+b].adequacy);}
 assert.equal(r.pairwise.A_B.adequacy.observedAgreement,.99);
});
