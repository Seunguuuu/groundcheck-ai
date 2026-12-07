// Durable reservation for precisely two human-approved search calls, no retries.
import fs from 'node:fs/promises';
import {execFileSync} from 'node:child_process';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
if(process.env.LIVE_SEARCH_PROBE_APPROVED!=='2')throw new Error('Two-search human approval required');
const out='test-results/tavily-domain-probe-two-20261026';await fs.mkdir(out);
const source=await fs.readFile('backend/scripts/probe_tavily_domains_two.py','utf8');
await fs.writeFile(out+'/reserved-before-network.json',JSON.stringify({approvedSearchCalls:2,maxRetries:0,
  reservedAt:new Date().toISOString(),ids:['original_wildcard_filter','concrete_domain_filter'],
  scriptSHA256:crypto.createHash('sha256').update(source).digest('hex'),
  prompt:'버섯 분류 공식 원문',extractionAllowed:false,geminiAllowed:false},null,2),{flag:'wx'});
const output=execFileSync('docker',['exec','-i','-e','LIVE_SEARCH_PROBE_APPROVED=2','groundcheckai-api-1','python','-'],
  {input:source,encoding:'utf8',timeout:80000});
await fs.writeFile(out+'/safe-output.jsonl',output,{flag:'wx'});
const events=output.trim().split(/\r?\n/).map(s=>JSON.parse(s));
const starts=events.filter(e=>e.event==='start'),results=events.filter(e=>e.event==='result');
assert.equal(starts.length,2);assert.equal(results.length,2);
await fs.writeFile(out+'/result.json',JSON.stringify({approvedSearchCalls:2,observedStarts:starts.length,
  results,extractionCalls:0,geminiCalls:0,retries:0,completeBilling:false},null,2),{flag:'wx'});
console.log(JSON.stringify(results));
