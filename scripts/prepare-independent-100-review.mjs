/** Freeze B inputs, redact A/system labels, never invent a human decision. */
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
const source='outputs/recovery100-human-final-20261026/100건_A검수_최종비교.json';
const dir='outputs/independent-review100-20261108',publicDir='public/reviews';
const hash=b=>crypto.createHash('sha256').update(b).digest('hex');
const raw=await fs.readFile(source),original=JSON.parse(raw);
assert.equal(original.cases.length,100);const ids=new Set();
const cases=original.cases.map(row=>{
 assert.match(row.id,/^R\d{3}$/);assert.ok(!ids.has(row.id));ids.add(row.id);
 assert.equal(typeof row.currentDeliveredText,'string');assert.ok(row.currentDeliveredText.length);
 assert.ok(row.finalHumanReview);assert.equal(row.finalHumanReview.reviewer,'A');
 if(row.finalHumanReview.reviewedTextSHA256)assert.equal(hash(row.currentDeliveredText),row.finalHumanReview.reviewedTextSHA256,`${row.id}: reviewed text mismatch`);
 const base={id:row.id,question:row.question,answer:row.currentDeliveredText,deliveredKind:row.deliveredKind,
  evidence:(row.currentEvidence??[]).map(e=>({text:e.text,source:e.source,url:e.url??e.source_url??''}))};
 assert.ok(base.evidence.every(e=>typeof e.text==='string'&&typeof e.source==='string'&&typeof e.url==='string'));
 return {...base,fingerprint:hash(JSON.stringify(base))};
}).sort((a,b)=>a.id.localeCompare(b.id));
const packet={schema:'groundcheck-independent-answer-input-v1',datasetId:'recovery100-mixed-final-20261026',
 datasetSha256:hash(JSON.stringify(cases)),caseCount:100,reviewLevel:'answer_adequacy_and_coverage',
 purpose:'same_fixed_answers_for_separate_human_B_review',sourceSha256:hash(raw),cases};
const blank={schema:'groundcheck-independent-answer-review-v1',reviewer:'B',reviewerType:'human',
 datasetId:packet.datasetId,datasetSha256:packet.datasetSha256,reviewerIdentity:'',priorLabelExposure:'unknown',
 status:'in_progress',caseCount:100,decisions:{}};
const forbidden=new Set(['finalHumanReview','oldHumanReview','currentHumanReview','prediction','originalStatus','currentStatus','raw_prediction']);
function check(value){if(!value||typeof value!=='object')return;for(const [key,v]of Object.entries(value)){assert.ok(!forbidden.has(key),key);check(v)}}check(packet);
await fs.mkdir(dir,{recursive:true});await fs.mkdir(publicDir,{recursive:true});
const template=await fs.readFile('scripts/templates/independent-answer-review.html','utf8');
const html=template.replace('__REVIEW_PACKET__',JSON.stringify(packet).replace(/</g,'\\u003c'));
assert.equal((template.match(/__REVIEW_PACKET__/g)??[]).length,1);assert.ok(!html.includes('__REVIEW_PACKET__'));
await fs.writeFile(dir+'/B_100건_입력자료.json',JSON.stringify(packet,null,2),{flag:'wx'});
await fs.writeFile(dir+'/B_100건_빈검수.json',JSON.stringify(blank,null,2),{flag:'wx'});
await fs.writeFile(dir+'/B_100건_검수.html',html,{flag:'wx'});
await fs.writeFile(publicDir+'/recovery100-B-20261108.html',html,{flag:'wx'});
const manifest={datasetId:packet.datasetId,datasetSha256:packet.datasetSha256,source,sourceSha256:hash(raw),
 caseCount:100,sourceVersions:'mixed v23.1/v24/v25/v26/v29; NOT v77 100-case performance',
 participants:{human_A:{completed:100,source:'existing_actual_reviews'},human_B:{completed:0,status:'awaiting_actual_input'},
  AI_assisted:{completed:0,status:'not_run_user_requested_B_material_only'}},
 reviewerCountCompleted:1,plannedHumanReviewers:2,plannedAIAssessors:1,paidApiCalls:0,
 publicPacketOmitsHumanAndSystemDecisions:true,originalCasesFingerprints:cases.map(c=>({id:c.id,fingerprint:c.fingerprint})),
 htmlSha256:hash(html),localStorageIsSeparateFromA:true,humanNliAgreementMeasured:false};
await fs.writeFile(dir+'/준비확인.json',JSON.stringify(manifest,null,2),{flag:'wx'});
assert.equal(hash(await fs.readFile(source)),hash(raw));
console.log(JSON.stringify({datasetId:packet.datasetId,cases:100,humanA:100,humanB:0,ai:0,
 sourcePreserved:true,publicPage:'/reviews/recovery100-B-20261108.html',datasetSha256:packet.datasetSha256}));
