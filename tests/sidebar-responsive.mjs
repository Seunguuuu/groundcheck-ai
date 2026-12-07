// Actual local app, no LLM/search requests or human review writes.
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import {pathToFileURL} from 'node:url';
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE).href);
const browser=await chromium.launch({channel:'msedge',headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[],requests=[];
page.on('pageerror',e=>errors.push(e.message));
await page.route('**/api/**',r=>{requests.push(r.request().url());return r.abort();});
await fs.mkdir('test-results/sidebar-responsive-20261024',{recursive:true});
try {
  await page.goto('http://127.0.0.1:3000/',{waitUntil:'networkidle',timeout:120000});
  const nav=page.getByRole('navigation',{name:'주요 메뉴'});
  assert.equal(await nav.isVisible(),true);
  assert.equal(await nav.getByRole('button').count(),5);
  assert.equal(await page.getByRole('button',{name:'☰ 전체 메뉴',exact:true}).isVisible(),false);
  await page.screenshot({path:'test-results/sidebar-responsive-20261024/desktop.png'});
  for(const width of [700,560,390]) {
    await page.setViewportSize({width,height:844});
    const toggle=page.getByRole('button',{name:'☰ 전체 메뉴',exact:true});
    await toggle.waitFor();await toggle.click();
    const drawer=page.getByRole('dialog',{name:'전체 메뉴',exact:true});await drawer.waitFor();
    assert.equal(await drawer.getByRole('navigation').getByRole('button').count(),5);
    assert.equal(await page.getByRole('region',{name:'검증 파이프라인'}).isVisible(),true);
    await page.keyboard.press('Shift+Tab');
    assert.equal(await page.evaluate(()=>document.activeElement?.textContent?.includes('반복 평가')),true);
    await page.keyboard.press('Escape');
    assert.equal(await toggle.getAttribute('aria-expanded'),'false');
    assert.equal(await toggle.evaluate(e=>document.activeElement===e),true);
    await toggle.click();
    await drawer.getByRole('button',{name:/A 블라인드 검수/}).click();
    await page.getByRole('heading',{name:'A 검수 · 판정 먼저 숨기기'}).waitFor();
    assert.equal(await toggle.getAttribute('aria-expanded'),'false');
    assert.equal(await page.evaluate(()=>document.body.style.overflow),'');
    await toggle.click();
    if(width===390)await page.screenshot({path:'test-results/sidebar-responsive-20261024/narrow-menu.png'});
    await page.getByRole('button',{name:'메뉴 바깥 영역 닫기',exact:true}).click({position:{x:380,y:600}});
    assert.equal(await toggle.getAttribute('aria-expanded'),'false');
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  }
  await page.getByRole('button',{name:'☰ 전체 메뉴',exact:true}).click();
  await page.setViewportSize({width:1440,height:1000});
  await page.waitForFunction(()=>document.querySelector('.sidebar')?.getAttribute('aria-modal')===null);
  assert.equal(await nav.isVisible(),true);
  assert.equal(await page.evaluate(()=>document.body.style.overflow),'');
  assert.deepEqual(errors,[]);assert.deepEqual(requests,[]);
  await fs.writeFile('test-results/sidebar-responsive-20261024/result.json',JSON.stringify({passed:true,
    widths:[1440,700,560,390],apiRequests:0,checks:['desktop-sidebar','all-menu-items','mobile-drawer','keyboard-focus','escape-close','navigation-close','backdrop-close','resize-cleanup','no-overflow']},null,2));
  console.log('Responsive sidebar passed at 1440/700/560/390 px; zero API requests.');
} finally {await browser.close();}
