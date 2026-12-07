/** Isolated in-memory UI tests. Never write a real B judgment or call a model. */
import fs from 'node:fs/promises';
import vm from 'node:vm';
import crypto from 'node:crypto';
import test from 'node:test';
import assert from 'node:assert/strict';
const root='outputs/independent-review100-20261108';
const html=await fs.readFile(root+'/B_100건_검수.html','utf8');
const packet=JSON.parse(html.match(/<script id="packet" type="application\/json">([\s\S]*?)<\/script>/)[1]);
const script=html.match(/<\/script><script>([\s\S]*?)<\/script>/)[1];
const hash=s=>crypto.createHash('sha256').update(s).digest('hex');
class Element{
 constructor(){this.value='';this.textContent='';this.disabled=false;this.children=[];this.events={};this.files=[]}
 addEventListener(name,fn){this.events[name]=fn}replaceChildren(){this.children=[]}append(child){this.children.push(child)}click(){}
}
function ui(){const nodes=new Map(),storage=new Map();const get=id=>{if(!nodes.has(id))nodes.set(id,new Element());return nodes.get(id)};
 get('packet').textContent=JSON.stringify(packet);
 const context=vm.createContext({document:{getElementById:get,createElement:()=>new Element()},
  localStorage:{getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,v)},confirm:()=>true,
  URL:Object.assign(URL,{createObjectURL:()=> 'blob:test',revokeObjectURL:()=>{}}),Blob,setTimeout:()=>0});
 new vm.Script(script).runInContext(context);
 return {get,storage,context,run:code=>vm.runInContext(code,context),state:()=>JSON.parse(vm.runInContext('JSON.stringify(state)',context))};
}
test('B material freezes all 100 actually A-reviewed answers without A/system labels',async()=>{
 const source=JSON.parse(await fs.readFile('outputs/recovery100-human-final-20261026/100건_A검수_최종비교.json','utf8'));
 assert.equal(packet.cases.length,100);assert.equal(new Set(packet.cases.map(c=>c.id)).size,100);
 assert.equal(hash(JSON.stringify(packet.cases)),packet.datasetSha256);
 for(const c of packet.cases){const old=source.cases.find(r=>r.id===c.id);assert.equal(c.answer,old.currentDeliveredText);
  const {fingerprint,...base}=c;assert.equal(hash(JSON.stringify(base)),fingerprint);}
 function check(x){if(!x||typeof x!=='object')return;for(const [k,v]of Object.entries(x)){
  assert.ok(!['finalHumanReview','oldHumanReview','currentHumanReview','prediction','originalStatus','currentStatus','raw_prediction'].includes(k));check(v)}}check(packet);
 assert.doesNotMatch(script,/\bfetch\s*\(/);
});
test('fresh B screen is unreviewed, independent from A storage and requires no API',()=>{
 const app=ui();assert.equal(app.get('jump').children.length,100);assert.equal(app.get('finish').disabled,true);
 assert.equal(Object.keys(app.state().decisions).length,0);assert.equal(app.state().reviewer,'B');
 assert.match(app.get('question').textContent,/1\./);assert.equal(app.storage.size,0);
});
test('two explicit selections complete only one B draft; blank 99 stay blank',()=>{
 const app=ui();app.get('adequacy').value='appropriate';app.get('adequacy').events.change();
 app.get('coverage').value='full';app.get('coverage').events.change();
 const state=app.state();assert.equal(Object.keys(state.decisions).length,1);
 assert.equal(state.decisions.R001.adequacy,'appropriate');assert.equal(state.decisions.R001.reason,'');
 assert.equal(app.get('finish').disabled,true);assert.match([...app.storage.keys()][0],/^groundcheck-human-B-/);
});
test('A files, different input hashes and fabricated complete sessions are rejected',()=>{
 const app=ui();app.run('globalThis.example=JSON.parse(JSON.stringify(state))');
 assert.throws(()=>app.run("validate({...example,reviewer:'A'})"));
 assert.throws(()=>app.run("validate({...example,datasetSha256:'0'.repeat(64)})"));
 assert.throws(()=>app.run("validate({...example,status:'confirmed',reviewerIdentity:'B-test',priorLabelExposure:'not_seen',confirmedAt:new Date().toISOString()})"));
 const altered={...app.state(),decisions:{R001:{fingerprint:'changed',adequacy:'appropriate',coverage:'full',reason:'',reviewedAt:new Date().toISOString()}}};
 app.context.altered=altered;assert.throws(()=>app.run('validate(altered)'));
});
test('preparation report counts only A as completed; B and AI are pending',async()=>{
 const summary=JSON.parse(await fs.readFile(root+'/준비확인.json','utf8'));
 assert.equal(summary.reviewerCountCompleted,1);assert.equal(summary.participants.human_B.completed,0);
 assert.equal(summary.participants.AI_assisted.completed,0);assert.equal(summary.paidApiCalls,0);
 assert.equal(summary.htmlSha256,hash(html));
});
test('B Markdown contains all fixed inputs with 100 genuinely blank judgment slots',async()=>{
 const md=await fs.readFile(root+'/B_100건_검수지.md','utf8');
 assert.equal((md.match(/^## R\d{3}$/gm)??[]).length,100);
 assert.equal((md.match(/^- 답변 적절성: 미작성$/gm)??[]).length,100);
 assert.equal((md.match(/^- 질문 충족 여부: 미작성$/gm)??[]).length,100);
 for(const c of packet.cases){assert.ok(md.includes(c.fingerprint));assert.ok(md.includes(c.question));assert.ok(md.includes(c.answer));
  for(const e of c.evidence)assert.ok(md.includes(e.text));}
 const summary=JSON.parse(await fs.readFile(root+'/준비확인.json','utf8'));
 assert.equal(hash(await fs.readFile(summary.source)),summary.sourceSha256);
});
