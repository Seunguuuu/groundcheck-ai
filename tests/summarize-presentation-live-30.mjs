import fs from 'node:fs/promises';
const dir='test-results/presentation-live-30-20261010';
const data=JSON.parse(await fs.readFile('examples/presentation-live-30-20261010.json'));
const rows=[];
for(const c of data.cases){try{const r=JSON.parse(await fs.readFile(`${dir}/${c.id}.json`));rows.push({...c,http:r.httpStatus,seconds:Math.round(r.elapsedMs/1000),status:r.result?.status,initial:r.result?.initial_answer,final:r.result?.answer,iteration:r.result?.iteration,stop:r.result?.stop_reason,coverage:r.result?.answer_coverage?.status,labels:r.result?.verdicts?.map(v=>({claim:v.claim,label:v.label,reason:v.explanation})),evidence:r.result?.question_evidence?.map(e=>({text:e.text,url:e.source_url})),persisted:r.result?.persisted,savedAnswerMatches:r.savedAnswerMatches,error:r.error||r.result?.detail});}catch{}}
console.log(JSON.stringify(rows,null,2));
