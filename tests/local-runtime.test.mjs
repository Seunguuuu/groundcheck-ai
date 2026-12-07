import test from 'node:test';
import assert from 'node:assert/strict';
import {env} from '../build/local-cloudflare-bindings.ts';

test('local binding exposes only backend URL, never provider secrets or fake storage',()=>{
  assert.deepEqual(Object.keys(env),['BACKEND_URL']);
  assert.equal(env.DB,undefined);
  assert.equal(env.TAVILY_API_KEY,undefined);
  assert.equal(env.GEMINI_API_KEY,undefined);
});
test('local backend URL can be configured without changing stored credentials',()=>{
  const previous=process.env.BACKEND_URL;
  try {delete process.env.BACKEND_URL;assert.equal(env.BACKEND_URL,'http://127.0.0.1:8000');
    process.env.BACKEND_URL=' http://127.0.0.1:8765 ';assert.equal(env.BACKEND_URL,'http://127.0.0.1:8765');
  }finally{if(previous===undefined)delete process.env.BACKEND_URL;else process.env.BACKEND_URL=previous;}
});
