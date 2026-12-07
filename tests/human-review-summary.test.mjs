import test,{before,after} from 'node:test';
import assert from 'node:assert/strict';
import {createElement} from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {createServer} from 'vite';
import react from '@vitejs/plugin-react';
import {humanReviewHeading,humanReviewSummary} from '../app/lib/humanReviewSummary.ts';

const auto=(text,label='supported')=>({text,label,confidence:.95,
  automaticVerdict:{label,confidence:.95,explanation:''}});
const human=(text,label,automatic='supported')=>({...auto(text,automatic),label,humanReviewed:true,
  humanDecision:{label,comment:''}});

test('human counts follow only explicit or legacy-marked decisions, not automatic results',()=>{
  const claims=[human('반박된 문장','refuted'),auto('모델만 모순인 문장','refuted'),
    {text:'구형 검수 문장',label:'neutral',confidence:.9,humanReviewed:true}];
  assert.deepEqual(humanReviewSummary(claims),{supported:0,refuted:1,neutral:1,reviewed:2,total:3});
  assert.equal(humanReviewHeading(claims),'사람 검수 완료 · 모순 1건 · 중립 1건 · 판정 미기록 1건');
  assert.equal(humanReviewHeading([claims[1]],'automatic_verified'),null);
  assert.equal(humanReviewHeading([claims[1]],'human_reviewed'),'사람 검수 완료 · 판정 미기록 1건');
});

let server, ReviewAnswer;
before(async()=>{
  server=await createServer({configFile:false,plugins:[react()],cacheDir:'test-results/human-review-visibility-render-cache',
    server:{middlewareMode:true,hmr:false},appType:'custom'});
  ({ReviewAnswer}=await server.ssrLoadModule('/app/components/ReviewAnswer.tsx'));
});
after(async()=>{await server?.close();});
const render=(props)=>renderToStaticMarkup(createElement(ReviewAnswer,{status:'completed',completionKind:'human_reviewed',...props}));

test('a saved human refutation is apparent before opening the original draft',()=>{
  const accepted='첫 번째 문장은 지지됐습니다.', refused='두 번째 문장은 사람이 반박했습니다.';
  const data={answer:accepted+' '+refused,claims:[human(accepted,'supported'),{
    ...human(refused,'refuted'),evidence:'검수할 원문',sourceUrl:'https://example.org/evidence'}]};
  const before=structuredClone(data);
  const html=render(data), [visible,original]=html.split('<summary>검수 대상 원본 답변 보기</summary>');
  assert.match(visible,/사람이 모순으로 판정한 문장 1건/);
  assert.match(visible,/사람이 지지한 문장/);
  assert.ok(visible.includes(accepted));
  assert.ok(!visible.includes(refused));
  assert.ok(original.includes(refused));
  assert.match(html,/검수 대상 문장에 연결된 원문/);
  assert.doesNotMatch(html,/aria-label="검증 답변"/);
  assert.deepEqual(data,before);
});

test('overlapping or absent human decisions are not promoted to accepted content',()=>{
  const all='앞부분에 뒤의 조건이 붙습니다.';
  const html=render({answer:all,claims:[human('앞부분에','supported'),human(all,'neutral')]});
  assert.doesNotMatch(html,/사람이 지지한 문장/);
  assert.match(html,/중립 1건/);
  assert.match(html,/검수 대상 원본 답변 보기/);
  const absent=render({answer:all,claims:[auto(all)]});
  assert.match(absent,/판정을 확인할 수 없는 문장 1건/);
  assert.doesNotMatch(absent,/사람이 지지한 문장|모순으로 판정/);
});

test('automatic completion remains separate from human review',()=>{
  const answer='모델 비교가 완료된 문장입니다.';
  const html=render({completionKind:'automatic_verified',answer,claims:[auto(answer)]});
  assert.match(html,/aria-label="검증 답변"/);
  assert.doesNotMatch(html,/검수 대상 원본|사람 검수 결과/);
});

test('failed official-source search is visible without opening the stored diagnostics',()=>{
  const html=render({status:'no_claims',claims:[],answer:'검색 결과를 찾지 못했습니다.',
    coverage:{verification_progress:{bottleneck:'processing_or_provider_error',
      search_observation:{official_recall_error:true}}}});
  const [visible,archived]=html.split('<summary>저장된 종료 안내 보기</summary>');
  assert.match(visible,/공식 원문 검색 오류로 답변을 보류했어요/);
  assert.doesNotMatch(visible,/검색 결과를 찾지 못했습니다/);
  assert.match(archived,/검색 결과를 찾지 못했습니다/);
});
