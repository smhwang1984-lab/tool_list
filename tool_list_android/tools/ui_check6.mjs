// 충돌 검사(v2.3.4): 홀더 등록 → 소재 적용 → 충돌 목록 → 재생 멈춤. 사용: npm run build 뒤 node tools/ui_check6.mjs <캡처폴더>
import { chromium } from 'playwright-core';
import { spawn } from 'node:child_process';
import { mkdirSync, writeFileSync } from 'node:fs';
const out = process.argv[2] ?? 'shots';
mkdirSync(out, { recursive: true });
const NC = `%
O1000
(STOCK SIZE : T40 W100 L150)
N1 (#1: Tool Change)
( T1 // D10 F.EM [SO 25.0] // T1 BT40-SK16-120 )
M06 T1
G90 G54 G00 X-90. Y0.
G43 H1 Z50. S3000 M03
Z5.
G01 Z-20. F3000.
X90.
G00 Z5.
X-90.
G01 Z-28. F3000.
X90.
G00 Z50.
N2 (#2: Tool Change)
( T2 // D6 B.EM R3 [SO 18.0] // T2 BT40-SK10-90 )
M06 T2
G90 G54 G00 X-60. Y30.
G43 H2 Z50. S6000 M03
G00 Z-2.
G01 X60. F5000.
G00 Z50.
Y65.
Z-36.
G01 X60.
G00 Z50.
M30
%
`;
writeFileSync(`${out}/collision.nc`, NC);
const server = spawn(process.execPath, ['node_modules/vite/bin/vite.js', 'preview', '--port', '4186', '--strictPort'], { stdio: 'ignore' });
let bad = 0;
const check = (name, ok, got = '') => { console.log(ok ? 'OK  ' : 'FAIL', name, ok ? '' : got); if (!ok) bad++; };
let browser;
try {
  await new Promise((r) => setTimeout(r, 2500));
  browser = await chromium.launch({ channel: 'msedge', args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
  page.setDefaultTimeout(8000);
  page.on('pageerror', (e) => check('페이지 오류', false, e.message));
  page.on('console', (m) => { if (m.type() === 'error') console.log('CONSOLE', m.text()); });
  await page.goto('http://localhost:4186/');
  const [chooser] = await Promise.all([page.waitForEvent('filechooser'), page.click('text=파일 열기')]);
  await chooser.setFiles(`${out}/collision.nc`);
  await page.waitForTimeout(500);
  await page.click('button:has-text("Viewer")');
  await page.locator('button[title="장비 타입 및 스펙 설정"]').click();
  await page.selectOption('select[aria-label="장비 타입"]', { label: '3축 MCT (X Y Z)' });
  await page.keyboard.press('Escape');
  await page.locator('.v-coord').click({ force: true });
  await page.waitForTimeout(800);
  await page.locator('.tool-btn:has(span:text-is("소재"))').click();
  await page.waitForSelector('.stock-sec');
  await page.locator('.stock-sec').first().scrollIntoViewIfNeeded();
  await page.check('label:has-text("공구·홀더와 바이스") input');
  await page.screenshot({ path: `${out}/a_stock.png` });
  await page.click('.stock-row button:has-text("홀더 등록")');
  await page.waitForSelector('dialog.holder');
  await page.screenshot({ path: `${out}/a_holder0.png` });
  const fill = (label, v) => page.fill(`dialog.holder [aria-label="${label}"]`, String(v));
  check('빈 치수는 저장 못 함', await page.locator('dialog.holder .dlg-foot .primary').isDisabled());
  await fill('1단 지름', 40); await fill('1단 길이', 35); await fill('2단 지름', 44);
  check('맨 위 단 자동 길이 58', (await page.inputValue('dialog.holder [aria-label="2단 길이"]')) === '58');
  await page.screenshot({ path: `${out}/a_holder1.png` });
  await page.click('dialog.holder .dlg-foot .primary');
  await page.click('dialog.holder button:has-text("단 추가")');
  check('단 추가 3단', (await page.locator('dialog.holder [aria-label$="단 지름"]').count()) === 3);
  await page.locator('dialog.holder button:has-text("빼기")').last().click();
  check('단 빼기 2단', (await page.locator('dialog.holder [aria-label$="단 지름"]').count()) === 2);
  check('등록 상태', (await page.locator('.holder-list .ok').count()) === 1);
  await page.click('dialog.holder .dlg-foot button:has-text("닫기")');
  await page.click('dialog .dlg-foot button:has-text("적용")');
  await page.waitForFunction(() => /곳/.test(document.querySelector('.v-collision .vc-head b')?.textContent ?? ''));
  const rows = await page.locator('.vc-row').allInnerTexts();
  console.log(await page.innerText('.vc-head b'), rows.map((r) => r.replace(/\s+/g, ' ')));
  check('홀더 14행 3mm', /^14 홀더와 소재 T01 BT40-SK16-120 3 mm$/.test(rows[0].replace(/\s+/g, ' ')), rows[0]);
  check('급속 22행 · 바이스 26행', rows.some((r) => /^22\s+급속/.test(r)) && rows.some((r) => /^26\s+공구와 바이스/.test(r)));
  check('검사 안 함 1개', (await page.innerText('.vc-note')).includes('T02 BT40-SK10-90: 홀더 치수가 없습니다'));
  await page.screenshot({ path: `${out}/a_list.png` });
  await page.selectOption('.v-play select', '1000');
  await page.locator('button.v-playbtn').click();
  await page.waitForSelector('.vc-bar .primary', { timeout: 15000 });
  check('14행에서 멈춤', (await page.innerText('.vc-hit')).startsWith('14행 충돌: 홀더와 소재'));
  await page.screenshot({ path: `${out}/a_stop.png` });
  await page.click('.vc-bar .primary');
  await page.waitForFunction(() => document.querySelector('.vc-hit')?.textContent?.startsWith('22행'), null, { timeout: 15000 });
  check('이어서 재생 → 22행', true);
  await page.click('.vc-bar button:has-text("다음 충돌")');
  check('다음 충돌 → 26행', (await page.innerText('.vc-hit')).startsWith('26행'));
  await page.reload();
  await page.waitForTimeout(500);
  check('사양이 저장돼 있다', await page.evaluate(() => (localStorage.getItem('sumpath.holder_specs') ?? '').includes('SK16')));
} catch (e) { check('진행', false, e.message); } finally { await browser?.close(); server.kill(); }
console.log(bad ? `실패 ${bad}` : '모두 통과');
process.exit(bad ? 1 : 0);
