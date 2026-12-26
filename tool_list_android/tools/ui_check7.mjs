// 선반 초고정밀(솔리드, v2.4.0): 해상도 고르기 → 계산 → 단면 보기 → STL 저장. 사용: npm run build 뒤 node tools/ui_check7.mjs <캡처폴더> [NC 파일]
import { chromium } from 'playwright-core';
import { spawn } from 'node:child_process';
import { mkdirSync, readFileSync } from 'node:fs';
const out = process.argv[2] ?? 'shots';
const nc = process.argv[3] ?? 'tests/fixtures/O4812.nc';
mkdirSync(out, { recursive: true });
const server = spawn(process.execPath, ['node_modules/vite/bin/vite.js', 'preview', '--port', '4187', '--strictPort'], { stdio: 'ignore' });
let bad = 0;
const check = (name, ok, got = '') => { console.log(ok ? 'OK  ' : 'FAIL', name, ok ? '' : got); if (!ok) bad++; };
let browser;
try {
  await new Promise((r) => setTimeout(r, 2500));
  browser = await chromium.launch({ channel: 'msedge', args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 }, acceptDownloads: true });
  page.setDefaultTimeout(8000);
  page.on('pageerror', (e) => check('페이지 오류', false, e.message));
  await page.goto('http://localhost:4187/');
  const [chooser] = await Promise.all([page.waitForEvent('filechooser'), page.click('text=파일 열기')]);
  await chooser.setFiles(nc);
  await page.waitForTimeout(500);
  await page.click('button:has-text("Viewer")');
  await page.locator('button[title="장비 타입 및 스펙 설정"]').click();
  await page.selectOption('select[aria-label="장비 타입"]', { label: 'CNC 선반 (턴밀 포함)' });
  await page.keyboard.press('Escape');
  await page.locator('.v-coord').click({ force: true });
  await page.waitForTimeout(800);
  const open = () => page.locator('.tool-btn:has(span:text-is("소재"))').click();
  await open();
  const sel = page.locator('dialog select:has(optgroup)');
  check('해상도 묶음 두 개', JSON.stringify(await sel.locator('optgroup').evaluateAll((g) => g.map((x) => [x.label, x.children.length]))) === '[["기본 엔진 · CPU",5],["초고정밀 엔진 · 솔리드",1]]');
  await page.click('dialog button:has-text("툴패스 범위에 맞추기")');
  await sel.selectOption('mesh:ultra');
  await page.screenshot({ path: `${out}/lathe_dialog.png` });
  await page.click('dialog .dlg-foot button:has-text("적용")');
  // 앱은 커서 위치까지만 깎는다 — [가공형상 즉시 보기]로 끝까지 깎는다
  await page.locator('button:has-text("옵션 열기")').click();
  const t0 = Date.now();
  await page.click('button:has-text("가공형상 즉시 보기")');
  // 진행률 표시가 나타났다 사라지면 끝난 것이다(소재 창을 다시 열면 처음부터 다시 그린다)
  await page.waitForTimeout(700);
  await page.waitForFunction(() => [...document.querySelectorAll('.v-progress')].every((x) => x.hidden || getComputedStyle(x).display === 'none'), null, { timeout: 90000 });
  console.log(`계산 ${((Date.now() - t0) / 1000).toFixed(1)}초`);
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${out}/lathe_solid.png` });
  await page.locator('button.v-section').click();
  await page.waitForTimeout(1500);
  await page.screenshot({ path: `${out}/lathe_half.png` });
  const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 60000 }), page.locator('.tool-btn:has(span:text-is("STL"))').click()]);
  const buf = readFileSync(await dl.path());
  const n = buf.readUInt32LE(80);
  const v = (o) => [buf.readFloatLE(o), buf.readFloatLE(o + 4), buf.readFloatLE(o + 8)];
  let volume = 0;
  for (let i = 0; i < n; i++) {
    const [a, b, c] = [v(96 + i * 50), v(108 + i * 50), v(120 + i * 50)];
    volume += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6;
  }
  console.log(`STL 삼각형 ${n}개, 부피 ${volume.toFixed(1)} mm³`);
  check('STL 부피', n > 100 && volume > 0 && buf.length === 84 + n * 50, `${n} ${volume}`);
  await open();
  check('고른 해상도가 남는다', (await sel.inputValue()) === 'mesh:ultra');
} finally {
  await browser?.close();
  server.kill();
}
process.exitCode = bad ? 1 : 0;
