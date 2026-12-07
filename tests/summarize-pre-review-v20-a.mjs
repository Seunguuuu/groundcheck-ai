// Run only with the user's actual reviewed JSON, no API/model calls.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import {restoreSession,reviewSummary} from '../app/lib/blindReview.ts';
import {reviewPatternSummary} from '../app/lib/reviewPatterns.ts';
if(!process.argv[2])throw new Error('검수 JSON 파일 경로를 지정하세요.');
const variant=process.env.LIVE_VARIANT??'v22';
assert.ok(['v21','v22'].includes(variant));
const official=await restoreSession(JSON.parse(await fs.readFile(`outputs/pre-review-${variant}-20261025/GroundCheck_A_최종검수_100문항_${variant}_20261025.json`)));
const session=await restoreSession(JSON.parse(await fs.readFile(process.argv[2])));
assert.equal(session.cases.length,100);
for(const c of session.cases)assert.equal(c.fingerprint,official.cases.find(x=>x.id===c.id)?.fingerprint,'검수 입력 버전이 다릅니다.');
const out=`outputs/pre-review-${variant}-20261025/A실제검수_집계_${Date.now()}.json`;
await fs.writeFile(out,JSON.stringify({createdAt:new Date().toISOString(),source:process.argv[2],
  summary:reviewSummary(session),patterns:reviewPatternSummary(session),apiCalls:0},null,2),{flag:'wx'});
console.log(out);
