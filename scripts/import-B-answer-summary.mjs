/** Import submitted judgments exactly; never change them to match A. */
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import {parseSummaryMarkdown,agreement} from './lib/human-answer-comparison.mjs';
const submitted='C:/Users/doris/OneDrive/문서/카카오톡 받은 파일/b_100건_검수확인.md';
const aFile='outputs/recovery100-human-final-20261026/100건_A검수_최종비교.json';
const pFile='outputs/independent-review100-20261108/B_100건_입력자료.json';
const dir='outputs/review-B100-20261109',hash=b=>crypto.createHash('sha256').update(b).digest('hex');
const [raw,aRaw,pRaw]=await Promise.all([fs.readFile(submitted),fs.readFile(aFile),fs.readFile(pFile)]);
const B=parseSummaryMarkdown(raw.toString('utf8')),A=JSON.parse(aRaw),packet=JSON.parse(pRaw);
assert.equal(B.length,100);assert.equal(packet.datasetSha256,hash(JSON.stringify(packet.cases)));
const rows=packet.cases.map(c=>{
 const b=B.find(r=>r.id===c.id),old=A.cases.find(r=>r.id===c.id);assert.ok(b&&old);assert.equal(old.currentDeliveredText,c.answer);
 if(old.finalHumanReview.reviewedTextSHA256)assert.equal(hash(c.answer),old.finalHumanReview.reviewedTextSHA256);
 const {fingerprint,...base}=c;assert.equal(fingerprint,hash(JSON.stringify(base)));
 return {id:c.id,question:c.question,answer:c.answer,deliveredKind:c.deliveredKind,systemStatus:old.currentStatus,
  fingerprint:c.fingerprint,A:{...old.finalHumanReview},B:{reviewer:'B',adequacy:b.adequacy,coverage:b.coverage,
   reason:b.reason,reviewedAt:null,reviewTimeProvenance:'not_provided',source:'B_제출원본_보존.md'},
  adequacyAgrees:old.finalHumanReview.adequacy===b.adequacy,coverageAgrees:old.finalHumanReview.coverage===b.coverage};
});
assert.ok(B.every(b=>packet.cases.some(c=>c.id===b.id)));
const aa=agreement(rows,'adequacy',['appropriate','inappropriate','unverifiable']);
const ac=agreement(rows,'coverage',['full','partial','missing']);
const groups={};for(const row of rows){const key=row.deliveredKind==='unverified_draft'?'unverified_draft':row.systemStatus==='completed'?'automatic_verified_group':'needs_review_group';
 const g=groups[key]??={total:0,aAppropriate:0,bAppropriate:0,bFullCoverage:0,agreedAdequacy:0};g.total++;g.aAppropriate+=Number(row.A.adequacy==='appropriate');
 g.bAppropriate+=Number(row.B.adequacy==='appropriate');g.bFullCoverage+=Number(row.B.coverage==='full');g.agreedAdequacy+=Number(row.adequacyAgrees);}
const result={schema:'groundcheck-human-AB-answer-comparison-v1',receivedDateKorea:'2026-11-09',
 datasetId:packet.datasetId,datasetSha256:packet.datasetSha256,caseCount:100,
 provenance:{submittedFileSha256:hash(raw),sourceA:aFile,sourceASha256:hash(aRaw),packetSha256:hash(pRaw),
  BAuthorship:'user_confirmed_separate_human_B',BPriorALabelExposure:'user_reported_not_seen',
  identityVerification:'self_reported_not_independently_verified',BInputBinding:'R_ids_plus_user_confirmation_of_same_packet',
  BSummaryIncludesAnswersOrFingerprints:false,BActualReviewDate:null},
 reportedHumanReviewers:2,completedHumanA:100,completedHumanB:100,completedAI:0,paidApiCalls:0,
 adequacy:aa,coverage:ac,bothFieldsAgree:rows.filter(r=>r.adequacyAgrees&&r.coverageAgrees).length,
 disagreements:rows.filter(r=>!r.adequacyAgrees||!r.coverageAgrees),groups,rows,
 measuresFactualAccuracy:false,measuresHumanNliAgreement:false,latestV77Benchmark:false,
 note:'Historical mixed-version answer assessment. Raw agreement is not factual accuracy. B has one constant category, so kappa is zero despite 99% raw agreement. No adjudication or AI review applied.'};
await fs.mkdir(dir,{recursive:true});
await fs.writeFile(dir+'/B_제출원본_보존.md',raw,{flag:'wx'});
await fs.writeFile(dir+'/B_검수_정규화.json',JSON.stringify({schema:'groundcheck-imported-human-answer-review-v1',reviewer:'B',reviewerType:'human',
 datasetId:packet.datasetId,datasetSha256:packet.datasetSha256,receivedDateKorea:'2026-11-09',
 actualReviewDate:null,sourceSha256:hash(raw),identityVerification:result.provenance.identityVerification,
 priorALabelExposure:result.provenance.BPriorALabelExposure,sourceInputBinding:result.provenance.BInputBinding,decisions:B},null,2),{flag:'wx'});
await fs.writeFile(dir+'/A_B_100건_비교.json',JSON.stringify(result,null,2),{flag:'wx'});
assert.equal(hash(await fs.readFile(submitted)),hash(raw));assert.equal(hash(await fs.readFile(aFile)),hash(aRaw));
console.log(JSON.stringify({cases:100,adequacy:aa,coverage:ac,disagreements:result.disagreements.map(r=>r.id),groups,AI:0}));
