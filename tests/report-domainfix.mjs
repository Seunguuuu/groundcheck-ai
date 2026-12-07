// Local follow-up evidence. No inference/search calls; one safe health GET.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
const p='outputs/v23-approved12-20261026';
const probe=JSON.parse(await fs.readFile('test-results/tavily-domain-probe-two-20261026/result.json'));
assert.equal(probe.observedStarts,2);assert.equal(probe.results[0].http_status,400);assert.equal(probe.results[1].http_status,200);
assert.equal(probe.geminiCalls,0);assert.equal(probe.extractionCalls,0);
const health=await(await fetch('http://127.0.0.1:8000/health')).json();
assert.equal(health.pipeline_version,'question-first-v23-1-domainfix-20261026');
const proof={createdAt:new Date().toISOString(),sourceCohort:'v23 selected12',followupVersion:health.pipeline_version,
  deployedImage:execFileSync('docker',['inspect','groundcheckai-api-1','--format','{{.Image}}'],{encoding:'utf8'}).trim(),
  probes:probe,fullQuestionReruns:0,newHumanLabels:0,old12Unchanged:true,
  interpretation:'Observed old wildcard/suffix request400 versus concrete-domain request200. End-to-end answer recovery after domainfix not measured.'};
await fs.writeFile(p+'/검색400_후속수정_증거.json',JSON.stringify(proof,null,2),{flag:'wx'});
console.log(JSON.stringify({version:health.pipeline_version,searchProbeStatuses:probe.results.map(r=>r.http_status),
  fullQuestionReruns:0,geminiCalls:0}));
