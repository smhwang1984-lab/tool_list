// 단계별 계산(v2.7.0, 원본 v3.3.0): 긴 밀링은 거친 솔리드를 먼저 보이고 구역별로 고른 오차까지 바로잡는다.
// 도중에 목표가 바뀌거나 뒤로 가도 마지막 형상은 한 번에 깎은 것과 같아야 한다.
import { beforeAll, describe, expect, it } from 'vitest';
import type { ManifoldToplevel } from 'manifold-3d';
import { processNcLines } from '../src/core/toolpath';
import { COARSE_TOL, loadMeshModule, MeshStock, REFINE_MIN_SEGMENTS } from '../src/sim/meshStock';
import { buildSimProgram } from '../src/sim/segments';
import { SimEngine, type OutMsg } from '../src/sim/simEngine';
import type { ToolValues } from '../src/sim/toolShape';

const M3 = '3축 MCT (X Y Z)';
const lines = ['M6T1', 'G43 H1 Z10.', 'G00 X-40. Y-20.', 'G00 Z5.'];
for (let row = 0; row < 26; row++) {
  if (row === 13) lines.push('G00 Z10.', 'M6T2', 'G43 H2 Z10.', 'G00 X-40. Y0.', 'G00 Z5.');
  const y = -20 + row * 1.5;
  for (let i = 0; i <= 60; i++) {
    const x = -40 + (row % 2 ? 60 - i : i) * (80 / 60);
    lines.push(`G1 X${x.toFixed(3)} Y${y.toFixed(3)} Z${(-3 - 2 * Math.sin(x / 7 + y / 5)).toFixed(3)} F800`);
  }
}
lines.push('G0 Z20.', 'M30');
const shapes = new Map<string, ToolValues>();
for (const k of ['T1', 'T01', '1']) shapes.set(k, { type: 'BALL E/M', D: 8, FL: 20, R: null, SIG: null, PL: null, SO: 30 } as never);
for (const k of ['T2', 'T02', '2']) shapes.set(k, { type: 'FLAT E/M', D: 6, FL: 20, R: null, SIG: null, PL: null, SO: 30 } as never);
const res = processNcLines(lines, M3, {});
const prog = buildSimProgram(res, shapes);
const bounds = { X: [-45, 45], Y: [-25, 25], Z: [-20, 0] } as never;
const end = res.seq_to_line.length;

let M: ManifoldToplevel;
beforeAll(async () => { M = await loadMeshModule(); });
const direct = (seq: number, tol: number): number => {
  const s = new MeshStock(M, bounds, true, tol);
  let n = 0;
  while (n < prog.seg.count && prog.seg.seq1[n]! <= seq) n++;
  s.cutRange(prog.seg, prog.tools as never, 0, n);
  const v = s.volume();
  s.dispose();
  return v;
};
const wait = (ms: number): Promise<void> => new Promise((r) => setTimeout(r, ms));

describe('단계별 솔리드 계산', () => {
  it('거친 형상을 먼저 보이고, 도중에 목표가 바뀌어도 고른 오차의 형상으로 끝난다', async () => {
    expect(prog.seg.count).toBeGreaterThan(REFINE_MIN_SEGMENTS);
    const tol = 0.1, got: OutMsg[] = [];
    const e = new SimEngine((m) => got.push(m));
    const stock = (): MeshStock => (e as unknown as { stock: MeshStock }).stock;
    const reach = async (id: number): Promise<void> => {
      const t = performance.now();
      while (!got.some((m) => 'status' in m && m.status.ack === id && m.status.fresh)) { if (performance.now() - t > 60_000) throw new Error('시간 초과'); await wait(5); }
    };
    e.handle({ t: 'program', source: { kind: 'mill', res, shapes } });
    e.handle({ t: 'stock', bounds, resolution: null, enabled: true, mesh: tol, quiet: true });
    e.handle({ t: 'target', seq: end, show: true, id: 1 });
    await reach(1);
    const meshes = got.filter((m): m is Extract<OutMsg, { t: 'mesh' }> => m.t === 'mesh' && m.status.rough === 1);
    expect(meshes.length).toBeGreaterThanOrEqual(3);                 // 거친 것 → 구역마다 → 완성
    expect(meshes[0]!.status.ack).not.toBe(1);
    expect(meshes.every((m) => m.mesh!.positions.length > 0)).toBe(true);
    const pct = got.flatMap((m) => (m.t === 'progress' && m.busy ? [m.pct] : []));
    expect(pct.every((p, i) => p >= (pct[i - 1] ?? 0) - 1e-9 && p <= 1)).toBe(true);
    expect(stock().resolution).toBe(tol);
    expect(stock().volume() / direct(end, tol)).toBeCloseTo(1, 4);
    expect(Math.abs(direct(end, COARSE_TOL) / direct(end, tol) - 1)).toBeLessThan(0.02);

    // 뒤로 갔다가, 다 깎기 전에 다시 앞으로
    const mid = Math.floor(end * 0.6);
    e.handle({ t: 'target', seq: mid, show: false, id: 2 });
    await reach(2);
    expect(stock().volume() / direct(mid, tol)).toBeCloseTo(1, 4);
    e.handle({ t: 'target', seq: 200, show: false, id: 3 });
    await reach(3);
    e.handle({ t: 'target', seq: end, show: false, id: 4 });
    await wait(40);
    e.handle({ t: 'target', seq: mid + 300, show: false, id: 5 });
    await reach(5);
    expect(stock().volume() / direct(mid + 300, tol)).toBeCloseTo(1, 4);
    e.release();
  }, 120_000);
});
