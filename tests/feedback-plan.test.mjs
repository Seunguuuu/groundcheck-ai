import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import crypto from 'node:crypto';

test('frozen random plan has 100 distinct fact items and no fabricated human labels',async()=>{
 const plan=JSON.parse(await fs.readFile('examples/feedback-random-100-20261015.json','utf8'));
 const pool=await fs.readFile('examples/feedback-100-pool-20261015.tsv');
 assert.equal(plan.pool_sha256,crypto.createHash('sha256').update(pool).digest('hex'));
 assert.equal(plan.cases.length,100);
 assert.equal(new Set(plan.cases.map(r=>r.family)).size,100);
 assert.equal(new Set(plan.cases.map(r=>r.question)).size,100);
 for(const category of ['event','number','negation','classification'])assert.equal(plan.cases.filter(r=>r.category===category).length,25);
 assert.ok(plan.cases.every(r=>r.human_outcome===null&&r.human_initial_outcome===null));
 assert.equal(plan.reviewer_policy.B,'not_performed');
 assert.equal(plan.human_verified,false);
});
