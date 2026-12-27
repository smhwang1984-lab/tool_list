// 선반 초고정밀(솔리드, v2.4.0): 해상도 고르기 → 계산 → 단면 보기 → STL 저장. 사용: npm run build 뒤 node tools/ui_check7.mjs <캡처폴더> [NC 파일] [해상도 키]
import { chromium } from 'playwright-core';
import { spawn } from 'node:child_process';
import { mkdirSync, readFileSync } from 'node:fs';
const out = process.argv[2] ?? 'shots';
const nc = process.argv[3] ?? 'tests/fixtures/O4812.nc';
const key = process.argv[4] ?? 'mesh:ultra';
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
  // 계산 스레드가 보낸 형상(깎은 선분 수)을 적어 둔다
  await page.addInitScript(() => {
    const W = window.Worker;
    window.__m = [];
    window.Worker = class extends W {
      constructor(...a) { super(...a); this.__k = window.__k = (window.__k ?? 0) + 1; this.addEventListener('message', (e) => { if (e.data?.t === 'mesh') window.__m.push({ cut: e.data.status.cutSegments, solid: e.data.status.mesh, worker: this.__k }); }); }
    };
  });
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
  const sel = page.locator('dialog select:has(option[value="mesh:ultra"])');
  const labels = await sel.locator('option').allTextContents();
  check('해상도는 솔리드 오차 다섯 가지', labels.join() === '0.2 mm,0.1 mm,0.05 mm,0.01 mm,0.005 mm', labels.join());
  await page.click('dialog button:has-text("툴패스 범위에 맞추기")');
  await sel.selectOption(key);
  await page.screenshot({ path: `${out}/lathe_dialog.png` });
  await page.click('dialog .dlg-foot button:has-text("적용")');
  await page.locator('.tool-btn:has(span:text-is("소재"))').click();
  await page.evaluate(() => { window.__total = Number(/깎은 선분 \d+\/(\d+)/.exec(document.querySelector('.stock-status').textContent)[1]); });
  await page.click('dialog .dlg-foot button:has-text("닫기")');
  // 앱은 커서 위치까지만 깎는다 — [가공형상 즉시 보기]로 끝까지 깎는다
  await page.locator('button:has-text("옵션 열기")').click();
  // 정지 옵션을 끄고 재생한다: 형상이 재생을 따라와야 한다. 재생 중에 즉시 보기를 눌러도 끝까지 깎은 형상이 나와야 한다(v2.4.1)
  for (const t of ['정지', '옵션정지']) await page.locator(`label:has(span:text-is("${t}")) input, label:text-is("${t}") input`).first().uncheck();
  await page.locator('.v-play select').selectOption('50');
  await page.evaluate(() => { window.__m = []; });
  await page.locator('button.v-playbtn').click();
  await page.waitForTimeout(4000);
  const during = await page.evaluate(() => window.__m.map((x) => x.cut));
  check('재생 중 형상 갱신', new Set(during).size >= 4, JSON.stringify(during));
  await page.evaluate(() => { window.__m = []; });
  await page.evaluate(() => { const b = document.querySelector('.v-progress'); window.__p = []; const f = () => { const t = b.hidden ? '' : b.textContent; if (t !== window.__p.at(-1)) window.__p.push(t); }; f(); new MutationObserver(f).observe(b, { attributes: true, childList: true, characterData: true, subtree: true }); });
  const t0 = Date.now();
  await page.click('button:has-text("가공형상 즉시 보기")');
  const total = await page.evaluate(() => window.__total);
  await page.waitForFunction((n) => window.__m.some((x) => x.cut === n), total, { timeout: 30000 }).then(
    () => console.log(`즉시 보기 첫 형상 ${((Date.now() - t0) / 1000).toFixed(1)}초`), () => check('재생 중 즉시 보기', false));
  await page.screenshot({ path: `${out}/lathe_instant.png` });
  // 솔리드를 나눠 맡은 모든 스레드가 끝까지 깎은 형상을 보낼 때까지 기다린다
  await page.waitForFunction((n) => { const w = (f) => new Set(window.__m.filter(f).map((x) => x.worker)).size; return w((x) => x.solid && x.cut === n) >= Math.max(1, Math.min(4, navigator.hardwareConcurrency - 2)); }, total, { timeout: 110000 });
  console.log(`계산 ${((Date.now() - t0) / 1000).toFixed(1)}초`);
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${out}/lathe_solid.png` });
  const shown = await page.evaluate(() => window.__p);
  console.log(`진행률 문구 ${shown.length}번 바뀜: ${shown.slice(0, 4).join(' / ')} … ${shown.slice(-3).join(' / ')}`);
  check('계산이 끝나면 진행률 문구가 사라진다', await page.locator('.v-progress').isHidden());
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
  check('고른 해상도가 남는다', (await sel.inputValue()) === key);
} finally {
  await browser?.close();
  server.kill();
}
process.exitCode = bad ? 1 : 0;
