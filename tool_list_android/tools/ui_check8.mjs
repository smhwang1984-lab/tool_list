// 회전 표시(v2.6.0): 5축은 G69 뒤에도 마지막 각도에서 이어서 돌고, 선반 턴밀은 소재가 C축만큼 함께 돈다.
// 사용: npm run build 뒤 node tools/ui_check8.mjs <캡처폴더>
import { chromium } from 'playwright-core';
import { spawn } from 'node:child_process';
import { mkdirSync } from 'node:fs';
const out = process.argv[2] ?? 'shots';
mkdirSync(out, { recursive: true });
const server = spawn(process.execPath, ['node_modules/vite/bin/vite.js', 'preview', '--port', '4188', '--strictPort'], { stdio: 'ignore' });
let bad = 0;
const check = (name, ok, got = '') => { console.log(ok ? 'OK  ' : 'FAIL', name, ok ? '' : got); if (!ok) bad++; };
/** "A -0.5° → -90.0°" 에서 축·시작·끝. 첫 프레임은 이미 조금 돈 뒤라 시작 각도는 15° 안이면 맞다고 본다 */
const turn = (t, axis, from, to) => { const m = /^([ABC]) (-?[\d.]+)° → (-?[\d.]+)°$/.exec(t ?? ''); return !!m && m[1] === axis && Math.abs(m[2] - from) < 15 && Number(m[3]) === to; };
const INDEX = `M6 T6
G0 G90 G54
G69
A-90. C0.
G68.2 X0. Y0. Z0. I0. J-90. K0.
G53.1
G43 Z50. H6
G0 X0. Y0.
G1 Z-5. F5000
G0 Z50.
G49
G69
G28 G91 Z0.
G0 G90
A-90. C-90.
G68.2 X0. Y0. Z0. I-90. J-90. K0.
G53.1
G43 Z50. H6
G1 Z-5. F5000
G0 Z50.
M30`;
const TURNMILL = `N1
T0101
M35
G0X60.Z5.C0.
G1Z-10.F2000
G0C90.
G1Z-20.F2000
G0C180.
G1Z-30.F2000
M1
M30`;
let browser;
try {
  await new Promise((r) => setTimeout(r, 2500));
  browser = await chromium.launch({ channel: 'msedge', args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const run = async (name, text, machine) => {
    const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
    page.setDefaultTimeout(8000);
    page.on('pageerror', (e) => check(`${name} 페이지 오류`, false, e.message));
    await page.goto('http://localhost:4188/');
    const [chooser] = await Promise.all([page.waitForEvent('filechooser'), page.click('text=파일 열기')]);
    await chooser.setFiles({ name: `${name}.nc`, mimeType: 'text/plain', buffer: Buffer.from(text) });
    await page.waitForTimeout(500);
    await page.click('button:has-text("Viewer")');
    await page.locator('button[title="장비 타입 및 스펙 설정"]').click();
    const sel = page.locator('select[aria-label="장비 타입"]');
    await sel.selectOption(await sel.locator('option').evaluateAll((o, m) => o.find((x) => x.textContent.includes(m) || x.value.includes(m)).value, machine));
    await page.keyboard.press('Escape');
    await page.waitForTimeout(400);
    await page.locator('.tool-btn:has(span:text-is("소재"))').click();
    await page.click('dialog button:has-text("툴패스 범위에 맞추기")');
    await page.click('dialog .dlg-foot button:has-text("적용")');
    await page.waitForTimeout(1500);
    await page.evaluate(() => { const b = document.querySelector('.v-rot'); window.__r = []; new MutationObserver(() => { if (!b.hidden && b.textContent) window.__r.push(b.textContent); }).observe(b, { attributes: true, childList: true, characterData: true, subtree: true }); });
    await page.locator('.v-play select').selectOption('10').catch(() => {});
    await page.locator('button.v-playbtn').click();
    return page;
  };
  const read = (page) => page.evaluate(() => window.__r.map((t) => t.replace('회전 중 ', '')));
  const ax = await run('INDEX', INDEX, '5축 MCT (A to C)');
  await ax.waitForTimeout(8500);
  const a = await read(ax);
  const second = a.filter((t) => /→ -90\.0°$/.test(t) && /C /.test(t));
  console.log('5축:', a[0], '|', second[0], '|', a.at(-1));
  check('첫 인덱스는 A0에서 A-90으로', turn(a[0], 'A', 0, -90), a[0]);
  check('둘째 인덱스는 C만 이어서 돈다', turn(second[0], 'C', 0, -90), second[0]);
  check('0°로 되돌아가는 회전이 없다', !a.some((t) => /→ 0\.0°/.test(t)));
  await ax.screenshot({ path: `${out}/index_end.png` });
  const tm = await run('TURNMILL', TURNMILL, '선반');
  await tm.waitForTimeout(1700);
  await tm.screenshot({ path: `${out}/turnmill_mid.png` });
  await tm.waitForTimeout(6500);
  const t = await read(tm);
  console.log('선반:', t[0], '|', t.at(-1));
  check('선반 C축: 0→90, 90→180으로 이어서 돈다', turn(t[0], 'C', 0, 90) && turn(t.find((x) => x.endsWith('→ 180.0°')), 'C', 90, 180), JSON.stringify(t.slice(0, 2)));
  check('선반 진행률 문구가 남지 않는다', await tm.locator('.v-progress').isHidden());
  await tm.screenshot({ path: `${out}/turnmill_end.png` });
} finally {
  await browser?.close();
  server.kill();
}
process.exitCode = bad ? 1 : 0;
