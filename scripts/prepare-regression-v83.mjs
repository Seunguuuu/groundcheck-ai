// Offline only: freeze questions/code for the existing approval-gated runner.
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
const dir='outputs/v83-typed-source-paths-20261109';await fs.mkdir(dir,{recursive:true});
const destination=process.argv[2]??dir+'/fixed-24-plan.json';
const datasetBytes=await fs.readFile(process.argv[3]??'examples/verification-regression-v83.json');
const dataset=JSON.parse(datasetBytes);
const sort=x=>Array.isArray(x)?x.map(sort):x&&typeof x==='object'?Object.fromEntries(Object.keys(x).sort().map(k=>[k,sort(x[k])])):x;
const sha=x=>crypto.createHash('sha256').update(x).digest('hex');
const hashes={};
async function collect(d){for(const e of await fs.readdir(d,{withFileTypes:true})){
 const p=d+'/'+e.name;if(e.isDirectory()&&e.name!=='__pycache__')await collect(p);
 else if(e.isFile()&&/\.(py|ts|tsx|css|sql)$/.test(p))hashes[p]=sha(await fs.readFile(p));}}
for(const d of ['backend/app','app','db'])await collect(d);
const version=(await fs.readFile('backend/app/version.py','utf8')).match(/PIPELINE_VERSION\s*=\s*['"]([^'"]+)/)[1];
const plan={schema:'final-evaluation-plan-v1',dataset_role:'development_regression',pipeline_version:version,
 planned_cases:dataset.cases.length,cases:dataset.cases.map(c=>({...c,document_sha256:null,document_name:null})),
 code_hashes:hashes,code_sha256:sha(JSON.stringify(sort(hashes))),
 source_dataset_sha256:sha(datasetBytes),
 prepared_not_executed:true,human_labels_included:false};
plan.plan_sha256=sha(JSON.stringify(sort(plan)));
await fs.writeFile(destination,JSON.stringify(plan,null,2),{flag:'wx'});
console.log(JSON.stringify({prepared_cases:plan.planned_cases,paid_requests:0,plan:destination}));
