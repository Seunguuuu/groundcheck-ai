// Isolated browser storage and readonly status mock. Actual human files remain unchanged.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {mockReviewContext} from './lib/mock-review-context.mjs';
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE).href);
const oldPath='outputs/review-A-20261025-upload3/A_첨부원본_보존.json';
const newPath='outputs/pre-review-v22-20261025/GroundCheck_A_최종검수_100문항_v22_20261025.json';
const oldBytes=await fs.readFile(oldPath),newBytes=await fs.readFile(newPath);
const old=JSON.parse(oldBytes),fresh=JSON.parse(newBytes);
const selectedPath='outputs/v23-approved12-20261026/GroundCheck_A_v23_12문항_검수.json';
let selectedBytes;
try{selectedBytes=await fs.readFile(selectedPath);}catch(error){if(error.code!=='ENOENT')throw error;}
const browser=await chromium.launch({channel:'msedge',headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1100}}),forbidden=[],errors=[];
page.on('pageerror',e=>errors.push(e.message));
await page.route('**/api/**',async r=>{
  if(await mockReviewContext(r,'question-first-v23-clean-context-20261025'))return;
  forbidden.push({url:r.request().url(),method:r.request().method()});return r.abort();
});
await page.addInitScript(value=>localStorage.setItem('groundcheck-a-blind-v1',JSON.stringify(value)),old);
const out='test-results/review-version-ui-20261026';await fs.mkdir(out,{recursive:true});
async function backup(panel){const event=page.waitForEvent('download');await panel.getByRole('button',{name:'검수 JSON 백업'}).click();return JSON.parse(await fs.readFile(await(await event).path()));}
try{
  await page.goto('http://127.0.0.1:3000/',{waitUntil:'networkidle',timeout:120000});
  await page.getByRole('button',{name:/A 블라인드 검수/}).click();
  const panel=page.getByRole('region',{name:'A 블라인드 검수'});
  const banner=panel.getByRole('complementary',{name:'검수 자료 버전 안내'});
  await banner.getByText(/현재 검수 자료:.*구버전 v17.1 자료/).waitFor();
  await banner.getByText(/실행 서버:.*question-first-v23/).waitFor();
  await panel.getByText('확정 100/100 · 미검수 0',{exact:true}).waitFor();
  assert.deepEqual(await backup(panel),old);
  await banner.screenshot({path:out+'/old-review-warning.png'});
  await panel.getByLabel(/현재 검수를 보존하며 합치기/).uncheck();
  page.once('dialog',d=>d.dismiss());
  await panel.locator('input[type=file]').setInputFiles({name:'v22-latest.json',mimeType:'application/json',buffer:newBytes});
  assert.deepEqual(await backup(panel),old,'cancel replacement preserves all prior reviews');
  const dialogs=[];
  const accept=d=>{dialogs.push(d.message());return d.accept();};page.on('dialog',accept);
  await panel.locator('input[type=file]').setInputFiles({name:'misleading-old-name.json',mimeType:'application/json',buffer:newBytes});
  await panel.getByText('확정 0/100 · 미검수 100',{exact:true}).waitFor();
  page.off('dialog',accept);
  assert.equal(dialogs.length,2,'replacement and version mismatch require explicit confirmation');
  assert.match(dialogs[1],/v22 최종 100건/);
  await banner.getByText(/현재 검수 자료:.*v22 최종 100건/).waitFor();
  assert.deepEqual(await backup(panel),fresh,'import/export does not add metadata or change input/reviews');
  assert.equal(await panel.getByText(/원래 NLI:/).count(),0);
  assert.deepEqual(errors,[]);assert.deepEqual(forbidden,[]);
  assert.deepEqual(await fs.readFile(oldPath),oldBytes);assert.deepEqual(await fs.readFile(newPath),newBytes);
  if(selectedBytes){
    const selected=JSON.parse(selectedBytes);assert.equal(selected.cases.length,12);
    const selectedDialogs=[];
    const acceptSelected=d=>{selectedDialogs.push(d.message());return d.accept();};page.on('dialog',acceptSelected);
    await panel.locator('input[type=file]').setInputFiles({name:'v23-selected12.json',mimeType:'application/json',buffer:selectedBytes});
    await panel.getByText('확정 0/12 · 미검수 12',{exact:true}).waitFor();page.off('dialog',acceptSelected);
    assert.equal(selectedDialogs.length,2);
    assert.match(selectedDialogs[1],/총 12문항의 선별 자료/);
    await banner.getByText(/현재 검수 자료:.*v23 선별 12문항/).waitFor();
    await banner.getByText(/선별 표본 12문항:/).waitFor();
    assert.deepEqual(await backup(panel),selected,'selected12 input/review export is identical');
    assert.deepEqual(await fs.readFile(selectedPath),selectedBytes);
    await banner.screenshot({path:out+'/v23-selected12-scope.png'});
  }
  const offline=await browser.newPage({viewport:{width:1440,height:1000}});
  offline.on('pageerror',e=>errors.push(e.message));
  await offline.route('**/api/**',async r=>{
    if(r.request().method()==='GET'&&new URL(r.request().url()).pathname==='/api/review-context')
      return r.fulfill({status:503,contentType:'application/json',body:JSON.stringify({pipeline_version:null})});
    forbidden.push({url:r.request().url(),method:r.request().method()});return r.abort();
  });
  await offline.goto('http://127.0.0.1:3000/',{waitUntil:'networkidle',timeout:120000});
  await offline.getByRole('button',{name:/A 블라인드 검수/}).click();
  const offlinePanel=offline.getByRole('region',{name:'A 블라인드 검수'});
  await offlinePanel.getByText(/연결 미확인 · 버전을 추정하지 않음/).waitFor();
  const canceled=offline.waitForEvent('dialog').then(async d=>{assert.match(d.message(),/서버 버전을 확인하지 못했습니다/);await d.dismiss();});
  await offlinePanel.locator('input[type=file]').setInputFiles({name:'latest.json',mimeType:'application/json',buffer:newBytes});
  await canceled;
  assert.equal(await offlinePanel.getByRole('button',{name:'검수 JSON 백업'}).count(),0);
  const accepted=offline.waitForEvent('dialog').then(d=>d.accept());
  await offlinePanel.locator('input[type=file]').setInputFiles({name:'latest.json',mimeType:'application/json',buffer:newBytes});
  await accepted;
  await offlinePanel.getByText('확정 0/100 · 미검수 100',{exact:true}).waitFor();
  assert.deepEqual(errors,[]);assert.deepEqual(forbidden,[]);
  await fs.writeFile(out+'/result.json',JSON.stringify({passed:true,serverContextMocked:true,
    originalFileBytesUnchanged:true,old100JudgmentsPreserved:true,cancelPreservesDrafts:true,
    versionWarningRequired:true,offlineConfirmationRequired:true,offlineReviewStillAllowed:true,
    selected12Recognized:!!selectedBytes,selected12ImportExportIdentical:!!selectedBytes,
    inputFingerprintUnchanged:true,forbiddenAPICalls:0,humanLabelsAdded:0},null,2));
  console.log('Version guard UI passed: v17.1 recognized, mismatch confirmed, cancel/export preserve reviews; no inference/review mutations.');
}finally{await browser.close();}
