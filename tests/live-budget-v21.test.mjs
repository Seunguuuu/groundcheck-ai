import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import {LiveBudget} from './lib/live-budget.mjs';
test('durable budget refuses duplicate first calls and limits authorized retries',async()=>{
  const dir='test-results/live-budget-unit-'+Date.now();await fs.mkdir(dir,{recursive:true});
  const policy={maxUniqueQuestions:2,maxConnectionRetries:1,code:'synthetic'};
  const b=await LiveBudget.open(dir+'/budget.json',policy);
  await b.request('1','h1');await b.request('2','h2');
  await assert.rejects(()=>b.request('1','h1'),/Duplicate/);
  await assert.rejects(()=>b.request('3','h3'),/questions exhausted/);
  await b.request('1','h1',{retry:true});
  await assert.rejects(()=>b.request('2','h2',{retry:true}),/retries exhausted/);
  const restored=await LiveBudget.open(dir+'/budget.json',policy);
  assert.equal(restored.data.events.length,3);
  await assert.rejects(()=>LiveBudget.open(dir+'/budget.json',{...policy,code:'changed'}),/code changed/);
});
