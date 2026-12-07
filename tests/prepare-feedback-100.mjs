import fs from 'node:fs/promises';
import crypto from 'node:crypto';
const source='examples/feedback-100-pool-20261015.tsv';
const seed='20261015-professor-feedback-random-v1';
const bytes=await fs.readFile(source);
const pool=bytes.toString('utf8').trim().split(/\r?\n/).map(line=>{
 const [category,family,kind,question,expected_draft,source_search_hint]=line.split('|');
 if(!source_search_hint||!question)throw Error('Malformed candidate');
 return {category,family,kind,question,expected_draft,source_search_hint};
});
if(pool.length!==120||new Set(pool.map(c=>c.family)).size!==120)throw Error('120 distinct topics required');
const categories=['event','number','negation','classification'];
const hash=v=>crypto.createHash('sha256').update(v).digest('hex');
const cases=categories.flatMap(category=>pool.filter(c=>c.category===category)
 .sort((a,b)=>hash(seed+a.family).localeCompare(hash(seed+b.family))).slice(0,25))
 .sort((a,b)=>hash(seed+'order'+a.family).localeCompare(hash(seed+'order'+b.family)))
 .map((c,i)=>({id:`R${String(i+1).padStart(3,'0')}`,...c,reference_verified:false,human_outcome:null,human_initial_outcome:null}));
if(cases.length!==100||new Set(cases.map(c=>c.question)).size!==100)throw Error('Duplicate question');
const priorPaths=['examples/presentation-extra-12-20261014.json','examples/presentation-live-30-20261010.json',
 'examples/question-first-current-knowledge-10.json','examples/v14-new-6-20261014.json'];
const old=[];
for(const p of priorPaths){const j=JSON.parse(await fs.readFile(p));old.push(...(Array.isArray(j)?j:j.cases).map(c=>c.question));}
if(cases.some(c=>old.includes(c.question)))throw Error('Exact previous question reused');
const plan={version:'feedback-random-100-20261015',seed,pool_sha256:hash(bytes),
 scope:'120 AI-curated distinct fact topics, stratified random sample of 25 per category. A-only review. Not a population-random sample or a verified gold benchmark. Expected criteria are AI drafts and never sent to the service.',
 reviewer_policy:{A:'pending',B:'not_performed',human_human_agreement:null},
 category_counts:Object.fromEntries(categories.map(c=>[c,cases.filter(r=>r.category===c).length])),
 exact_prior_duplicate_count:0,novelty_limit:'Exact matches checked against four prior live sets; semantic novelty remains manual. Prior unused draft topics are not final evaluations.',
 human_verified:false,cases};
await fs.writeFile('examples/feedback-random-100-20261015.json',JSON.stringify(plan,null,2),{flag:'wx'});
await fs.mkdir('outputs/feedback-random-100-20261015',{recursive:true});
await fs.writeFile('outputs/feedback-random-100-20261015/새질문100건_무작위추출.md',
 '# 새로운 100문항\n\n120개 서로 다른 사실 주제에서 범주별 25개씩 추출. 시드: '+seed+'\n\nAI 작성 후보 풀 내부의 무작위 순서이며 세상의 모든 질문에 대한 무작위 표본은 아닙니다. 기대 기준은 사람 미검수 초안입니다. 기존 같은 주제의 5개 표현 반복 방식은 사용하지 않았습니다.\n\n'+
 cases.map(c=>`## ${c.id}. ${c.question}\n\n분류: ${c.category} / 주제 ID: ${c.family}\n`).join('\n'),{flag:'wx'});
console.log(JSON.stringify({n:cases.length,uniqueTopics:new Set(cases.map(c=>c.family)).size,categoryCounts:plan.category_counts}));
