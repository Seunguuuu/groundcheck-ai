import test from 'node:test';
import assert from 'node:assert/strict';
import {describeBackendFailure,describeTransportFailure} from '../app/lib/backendErrors.ts';
test('external protocol/billing errors are not attributed to NLI verdicts',()=>{
  assert.match(describeBackendFailure(502,JSON.stringify({detail:'RemoteProtocolError: Server disconnected without sending a response.'})),/NLI가 지지·모순을 판정한 결과가 아닙니다/);
  assert.match(describeBackendFailure(502,JSON.stringify({detail:'402 prepayment credits are depleted'})),/선불 크레딧/);
  assert.match(describeBackendFailure(502,JSON.stringify({detail:'429 quota exceeded'})),/한도 또는 호출 속도/);
});
test('unknown bodies stay diagnostic and timeouts do not trigger retry',()=>{
  assert.match(describeBackendFailure(502,'unexpected error'),/상세: unexpected error/);
  const e=new Error('timeout');e.name='TimeoutError';
  assert.match(describeTransportFailure(e),/검증 기록을 먼저 확인/);
  assert.match(describeTransportFailure(e),/자동으로 재요청하지 않습니다/);
});
