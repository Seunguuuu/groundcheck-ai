import test from 'node:test';import assert from 'node:assert/strict';
import {parseSummaryMarkdown,agreement} from '../scripts/lib/human-answer-comparison.mjs';
const row=(id='R001',a='적절',c='충족')=>`## ${id}\n- 답변 적절성: ${a}\n- 질문 충족 여부: ${c}\n- 이유·확인한 한계(선택): 직접 입력\n`;
test('summary parsing keeps actual labels and does not create missing judgments',()=>{
 const r=parseSummaryMarkdown(row()+row('R002','확인 불가','부분 충족'));
 assert.equal(r.length,2);assert.equal(r[1].adequacy,'unverifiable');assert.equal(r[1].coverage,'partial');
 assert.equal(r[0].reason,'직접 입력');
});
test('duplicates, blanks and ambiguous repeated fields fail closed',()=>{
 assert.throws(()=>parseSummaryMarkdown(row()+row()));assert.throws(()=>parseSummaryMarkdown(row('R001','미작성')));
 assert.throws(()=>parseSummaryMarkdown(row()+'- 답변 적절성: 부적절\n'));
});
test('99 percent agreement with a constant B category has zero kappa',()=>{
 const rows=Array.from({length:100},(_,i)=>({A:{adequacy:i===64?'unverifiable':'appropriate'},B:{adequacy:'appropriate'}}));
 const result=agreement(rows,'adequacy',['appropriate','inappropriate','unverifiable']);
 assert.equal(result.observedAgreement,.99);assert.equal(result.expectedAgreement,.99);assert.equal(result.cohensKappa,0);
 assert.equal(result.disagreed,1);
});
test('identical constant categories give undefined kappa, not a fabricated 1',()=>{
 const r=agreement([{A:{x:'yes'},B:{x:'yes'}}],'x',['yes','no']);assert.equal(r.observedAgreement,1);assert.equal(r.cohensKappa,null);
});
