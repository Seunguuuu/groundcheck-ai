import test from 'node:test';
import assert from 'node:assert/strict';
import {questionPatterns,reviewPatternSummary,selectDetailedCases} from '../app/lib/reviewPatterns.ts';
test('question tags are overlapping descriptions, not verdict labels',()=>{
  assert.ok(questionPatterns('모든 위성의 거리는 몇 km인가요?').length>=3);
  assert.deepEqual(questionPatterns('관계를 설명해주세요'),['기타']);
});
test('unreviewed samples do not produce zero-percent measured performance',()=>{
  assert.deepEqual(reviewPatternSummary({cases:[{id:'1',question:'연도는?'}],reviews:{}}).groups,{});
});
test('only actual locked detailed judgments produce a disagreement matrix',()=>{
  const s={cases:[{id:'1',question:'기관 설립 연도는?',originalStatus:'completed',
    pairs:[{id:'p',prediction:'supported'}]}],reviews:{'1':{mode:'detailed',lockedAt:'2026-10-25',
      adequacy:'inappropriate',coverage:'full',reason:'연도가 다릅니다',pairs:{p:{label:'refuted',reason:'다른 날짜입니다'}}}}};
  const x=reviewPatternSummary(s);
  assert.equal(x.groups['사건·연도'].inappropriateCompletedRate,1);
  assert.equal(x.groups['사건·연도'].NLIDisagreementRate,1);
  assert.equal(x.confusion.supported.refuted,1);
  assert.equal(x.disagreements.length,1);
});
test('detailed sampling is unchanged when prediction labels are permuted',async()=>{
  const rows=Array.from({length:40},(_,i)=>({id:'R'+i,question:i%2?'설립 연도는?':'모든 위성의 거리는?',
    pairs:[{trace:'snapshot',prediction:'supported'}]}));
  const a=await selectDetailedCases(rows,30);
  const b=await selectDetailedCases(rows.map(c=>({...c,pairs:[{trace:'snapshot',prediction:'refuted'}]})),30);
  assert.deepEqual(a,b);assert.equal(a.length,30);assert.equal(new Set(a).size,30);
});
