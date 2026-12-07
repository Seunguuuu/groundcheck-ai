// Offline public identity catalog: IDs/fingerprints only, never review/model labels.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import {parseSavedCases,restoreSession} from '../app/lib/blindReview.ts';
const definitions=[
  {id:'original-v17.1',label:'구버전 v17.1 자료',pipelineVersion:null,dir:'test-results/feedback-random-100-v17.1-20261015'},
  {id:'v20.1',label:'v20.1 비교 기준 자료',pipelineVersion:null,dir:'test-results/pre-review-v20-20261025-full-v20-1'},
  {id:'v22',label:'v22 최종 100건 검수 자료',pipelineVersion:'question-first-v22-field-ranked-20261025',file:'outputs/pre-review-v22-20261025/GroundCheck_A_최종검수_100문항_v22_20261025.json'},
];
const optionalFile='outputs/v23-approved12-20261026/GroundCheck_A_v23_12문항_검수.json';
const optionalManifest='outputs/v23-approved12-20261026/검수셋_명세.json';
let optionalBytes;
try{optionalBytes=await fs.readFile(optionalFile);}catch(error){if(error.code!=='ENOENT')throw error;}
if(optionalBytes){
  const manifest=JSON.parse(await fs.readFile(optionalManifest));
  assert.equal(manifest.pipelineVersion,'question-first-v23-clean-context-20261025');
  assert.equal(manifest.questionCount,12);
  assert.equal(manifest.reviewSHA256,crypto.createHash('sha256').update(optionalBytes).digest('hex'));
  definitions.push({id:'v23-selected12',label:'v23 선별 12문항 검수 자료',
    pipelineVersion:manifest.pipelineVersion,file:optionalFile,expectedCount:12});
}
const finalFile='outputs/final-v23-1-100-20261026/GroundCheck_A_v23_1_최종100문항_20261026.json';
let finalBytes;
try{finalBytes=await fs.readFile(finalFile);}catch(error){if(error.code!=='ENOENT')throw error;}
if(finalBytes){
  const manifest=JSON.parse(await fs.readFile('outputs/final-v23-1-100-20261026/검수셋_명세.json'));
  assert.equal(manifest.pipelineVersion,'question-first-v23-1-domainfix-20261026');
  assert.equal(manifest.questionCount,100);assert.equal(manifest.humanLabelsAdded,0);
  assert.equal(manifest.reviewSHA256,crypto.createHash('sha256').update(finalBytes).digest('hex'));
  definitions.push({id:'v23.1-final100',label:'v23.1 최종 100문항 검수 자료',
    pipelineVersion:manifest.pipelineVersion,file:finalFile,expectedCount:100});
}
const catalog=[];
for(const definition of definitions){
  let cases;
  if(definition.file)cases=(await restoreSession(JSON.parse(await fs.readFile(definition.file)))).cases;
  else{
    const records=[];
    for(let i=1;i<=100;i++)records.push(JSON.parse(await fs.readFile(`${definition.dir}/R${String(i).padStart(3,'0')}.json`)));
    cases=await parseSavedCases(records);
  }
  assert.equal(cases.length,definition.expectedCount??100);
  const {id,label,pipelineVersion}=definition;
  catalog.push({id,label,pipelineVersion,caseCount:cases.length,fingerprints:Object.fromEntries(cases.map(c=>[c.id,c.fingerprint]))});
}
const version=(await fs.readFile('backend/app/version.py','utf8')).match(/^PIPELINE_VERSION\s*=\s*['"]([^'"\r\n]+)['"]/m)?.[1];
assert.ok(version&&/^[A-Za-z0-9._:-]{1,120}$/.test(version));
const source=`// Generated offline by scripts/generate-review-catalog.mjs. Public identity hashes only.\n`+
  `export const developmentPipelineVersion=${JSON.stringify(version)};\n`+
  `export const latestRegisteredReviewId=${JSON.stringify(finalBytes?'v23.1-final100':'v22')};\n`+
  `export type ReviewCatalogEntry={id:string;label:string;pipelineVersion:string|null;caseCount:number;fingerprints:Record<string,string>};\n`+
  `export const reviewCatalog:ReviewCatalogEntry[]=${JSON.stringify(catalog,null,2)};\n`;
await fs.writeFile('app/lib/reviewCatalog.generated.ts',source);
console.log(`Generated ${catalog.length} catalogs / ${catalog.reduce((n,c)=>n+c.caseCount,0)} input identities; no inference calls or human labels.`);
