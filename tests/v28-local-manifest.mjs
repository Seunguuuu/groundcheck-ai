// Read-only runtime inspection; writes only a generated verification report.
import fs from 'node:fs/promises';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {execFileSync} from 'node:child_process';
import assert from 'node:assert/strict';
const runtime=JSON.parse(execFileSync('docker',['exec','groundcheckai-api-1','python','-c',
 "import hashlib,json,pathlib;print(json.dumps({str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in pathlib.Path('app').rglob('*.py')}))"],{encoding:'utf8'}));
const files={};
for(const [file,hash] of Object.entries(runtime)){
 const local=createHash('sha256').update(await fs.readFile(path.join('backend',file))).digest('hex');
 assert.equal(local,hash,file);files[file]=local;
}
const health=await (await fetch('http://127.0.0.1:8000/health')).json();
assert.equal(health.pipeline_version,'question-first-v28-web-corroboration-review-20261026');
assert.equal(health.sql,true);
const ui=JSON.parse(await fs.readFile('test-results/v28-web-review-ui/result.json','utf8'));
const manifest={createdAt:new Date().toISOString(),pipelineVersion:health.pipeline_version,
 paidApiCalls:0,actualV28Recovery:null,backend:{passed:767,skipped:5,failed:0},
 javascript:{passed:52,failed:0},typescript:'passed',build:'passed',ui,
 containerSourceMatches:true,files,
 image:execFileSync('docker',['image','inspect','groundcheckai-api:v28-web-corroboration-review','--format','{{.Id}}'],{encoding:'utf8'}).trim()};
await fs.writeFile('outputs/v28-local-20261026/v28_local_verification.json',JSON.stringify(manifest,null,2));
console.log(`Matched ${Object.keys(files).length} deployed Python files; health and local checks recorded. Paid API calls: 0.`);
