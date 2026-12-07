// Isolated browser; the only permitted backend operation is GET review-context.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE).href);
const file='outputs/review-A-v23-1-upload5-20261026/GroundCheck_A_v23_1_검수확정_R085정정_20261026.json';
const bytes=await fs.readFile(file),fixture=JSON.parse(bytes);
const browser=await chromium.launch({channel:'msedge',headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1050}}),forbidden=[],dialogs=[],errors=[];
page.on('pageerror',e=>errors.push(e.message));
page.on('dialog',async d=>{dialogs.push(d.message());await d.accept();});
await page.route('**/api/**',async r=>{
  if(r.request().method()==='GET'&&new URL(r.request().url()).pathname==='/api/review-context')return r.continue();
  forbidden.push(r.request().url());return r.abort();
});
try{
  await page.goto('http://127.0.0.1:3000/',{waitUntil:'networkidle',timeout:120000});
  await page.getByRole('button',{name:/A 블라인드 검수/}).click();
  const panel=page.getByRole('region',{name:'A 블라인드 검수'});
  await panel.locator('input[type=file]').setInputFiles(file);
  await panel.getByText('확정 100/100 · 미검수 0',{exact:true}).waitFor();
  await panel.getByText(/현재 검수 자료:.*v23.1 최종 100문항/).waitFor();
  await panel.getByText(/최근 확인한 실행 서버:.*question-first-v24/).waitFor();
  assert.equal(dialogs.length,1);assert.match(dialogs[0],/v23.1/);assert.match(dialogs[0],/v24/);
  const event=page.waitForEvent('download');await panel.getByRole('button',{name:'검수 JSON 백업'}).click();
  assert.deepEqual(JSON.parse(await fs.readFile(await(await event).path())),fixture);
  assert.deepEqual(await fs.readFile(file),bytes);assert.deepEqual(errors,[]);assert.deepEqual(forbidden,[]);
  const out='test-results/v24-preserved-review-ui';await fs.mkdir(out,{recursive:true});
  await page.screenshot({path:out+'/old-review-new-server.png'});
  await fs.writeFile(out+'/result.json',JSON.stringify({passed:true,old100ReviewUnchanged:true,
    mismatchedServerExplicit:true,inferenceCalls:0,realReadOnlyHealth:true}));
  console.log('Preserved v23.1 human100 + actual v24 server: version warning and unchanged export passed, inference0.');
}finally{await browser.close();}
