// 초고정밀 엔진(manifold-3d WebAssembly)이 실제 브라우저 계산 스레드에서 도는지 본다. 사용: node tools/mesh_check.mjs
import { chromium } from 'playwright-core';
import { spawn } from 'node:child_process';

const server = spawn('npx', ['vite', '--port', '4182', '--strictPort', '--host', '127.0.0.1'], { shell: true, stdio: 'ignore' });
for (let i = 0; i < 60; i++) {
  try { if ((await fetch('http://127.0.0.1:4182/')).ok) break; } catch { /* 아직 안 떴다 */ }
  await new Promise((r) => setTimeout(r, 500));
}
const browser = await chromium.launch({ channel: 'msedge' });
try {
  const page = await browser.newPage();
  page.on('console', (m) => console.log('[브라우저]', m.text()));
  page.on('pageerror', (e) => console.log('[pageerror]', e.message));
  await page.goto('http://127.0.0.1:4182/tools/mesh/mesh_check.html');
  await page.waitForFunction(() => window.__meshCheck !== undefined, null, { timeout: 120000 });
  const r = await page.evaluate(() => window.__meshCheck);
  console.log(JSON.stringify(r));
  process.exitCode = r.error || !(r.triangles > 12) || !(r.positions > 0) ? 1 : 0;
} finally {
  await browser.close();
  server.kill();
}
