import test, {after} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {createElement} from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {createServer} from 'vite';
import react from '@vitejs/plugin-react';

const server = await createServer({configFile: false, plugins: [react()], optimizeDeps: {noDiscovery: true, include: []},
  server: {middlewareMode: true, watch: null, ws: false},
  appType: 'custom', logLevel: 'error'});
after(() => server.close());
const {VerificationJobPanel, jobPhaseLabel, showVerificationJobPanel} =
  await server.ssrLoadModule('/app/components/VerificationJobPanel.tsx');
const active = {jobId: 'fixture-id', question: '합성 질문', submittedAt: Date.now() - 2000};
const state = {active: null, phase: 'idle', message: '', canResubmit: false};
function markup(overrides) {
  return renderToStaticMarkup(createElement(VerificationJobPanel,{...state,...overrides}));
}

test('idle has no running card; startup, queued, running and connection delay are distinct', () => {
  assert.equal(showVerificationJobPanel(state), false);
  assert.equal(markup({}), '');
  assert.match(markup({ready:false}), /이전 작업 확인 중/);
  assert.match(markup({phase:'queued', active}), /검증 접수됨/);
  assert.match(markup({phase:'running', active}), /검증 중/);
  const delayed = '상태 조회 연결이 지연되고 있습니다 (1/3).';
  assert.equal(jobPhaseLabel('running',true,delayed), '상태 조회 지연');
  assert.match(markup({phase:'running',active,message:delayed}), /상태 조회 지연/);
});

test('elapsed clock is not an ARIA live announcement and technical details start collapsed', () => {
  const html = markup({active, phase:'running'});
  assert.equal([...html.matchAll(/role="status"/g)].length, 1);
  assert.match(html, /<\/div><p class="verification-job-clock">접수 후 \d+초/);
  assert.match(html, /<details class="verification-job-details"><summary>작업 정보<\/summary>/);
  assert.doesNotMatch(html, /진행률|예상 완료 시간/);
});

test('safe lookup, possible paid resubmission, and new draft are distinct recovery actions', () => {
  const paused = markup({active,phase:'paused'});
  assert.match(paused, /기존 작업 상태 다시 조회/);
  assert.doesNotMatch(paused,/원래 입력·같은 ID로 접수|새 요청 준비/);
  const missing = markup({active,phase:'not_found'});
  assert.match(missing,/기존 작업 상태 다시 조회/);
  assert.match(missing,/새 요청 준비만으로는 검증이 실행되지 않아요/);
  assert.doesNotMatch(missing,/원래 입력·같은 ID로 접수/);
  const resubmit = markup({active,phase:'not_found',canResubmit:true});
  assert.match(resubmit,/다시 접수하면 API 사용량이 발생할 수 있어요/);
  assert.match(resubmit,/원래 입력·같은 ID로 접수/);
});

test('mobile hiding applies to topbar controls only, not recovery actions', async () => {
  const css = await readFile(new URL('../app/globals.css',import.meta.url),'utf8');
  assert.match(css, /\.top-actions > \.ghost-button\s*\{\s*display:\s*none/);
  assert.doesNotMatch(css,/^\s+\.ghost-button\s*\{\s*display:\s*none/m);
  assert.match(css,/\.verification-job-card \.verification-job-action\s*\{\s*min-height:\s*44px/);
});
