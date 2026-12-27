// 미리 계산(v2.8.0, 원본 v3.4.0): 목표와 상관없이 솔리드를 끝까지 뒤에서 깎아 두고, 멈춘 자리에서는 가장 가까운 형상에서 이어 간다.
// 어디서 멈추든 형상과 급속 경고는 처음부터 깎은 것과 같아야 한다.
import { beforeAll, describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import type { ManifoldToplevel } from 'manifold-3d';
import type { ToolGeometry } from '../src/core/latheInsertSpec';
import { processNcLines } from '../src/core/toolpath';
import { LatheMeshStock } from '../src/sim/latheMeshStock';
import { buildLatheProgram } from '../src/sim/latheSegments';
import { LatheStockSpec } from '../src/sim/latheStock';
import { loadMeshModule, MeshStock } from '../src/sim/meshStock';
import { buildSimProgram } from '../src/sim/segments';
import { SimEngine, type InMsg, type OutMsg } from '../src/sim/simEngine';
import type { ToolValues } from '../src/sim/toolShape';

const wait = (ms: number): Promise<void> => new Promise((r) => setTimeout(r, ms));
type Inner = { stock: MeshStock | LatheMeshStock; aheadDone: boolean; zones: number[]; cutIdx: number; ahead: unknown };
let M: ManifoldToplevel;
beforeAll(async () => { M = await loadMeshModule(); });

function start(first: InMsg[]) {
  const got: OutMsg[] = [];
  const e = new SimEngine((m) => got.push(m)), inner = e as unknown as Inner;
  let id = 0;
  for (const m of first) e.handle(m);
  const until = async (ok: () => boolean): Promise<void> => {
    const t = performance.now();
    while (!ok()) { if (performance.now() - t > 60_000) throw new Error('시간 초과'); await wait(3); }
  };
  const go = (seq: number): void => e.handle({ t: 'target', seq, show: false, id: ++id });
  const reached = (): Promise<void> => until(() => got.some((m) => 'status' in m && m.status.ack === id && m.status.fresh));
  const lines = (): number[] => { const s = got.flatMap((m) => ('status' in m ? [m.status] : [])); return s[s.length - 1]!.rapidLines; };
  return { e, inner, go, reached, until, lines };
}

describe('밀링', () => {
  const src = ['M6T1', 'G43 H1 Z10.', 'G00 X-40. Y-20.', 'G00 Z5.'];
  for (let row = 0; row < 12; row++) {
    if (row === 6) src.push('G00 X0 Y0 Z-6.', 'G00 Z10.', 'M6T2', 'G43 H2 Z10.', 'G00 X-40. Y0.', 'G00 Z5.');
    for (let i = 0; i <= 40; i++) src.push(`G1 X${(-40 + (row % 2 ? 40 - i : i) * 2).toFixed(3)} Y${(-20 + row * 3).toFixed(3)} Z${(-3 - 2 * Math.sin(i / 4 + row)).toFixed(3)} F800`);
  }
  src.push('G0 Z20.', 'M30');
  const shapes = new Map<string, ToolValues>();
  for (const k of ['T1', 'T01', '1']) shapes.set(k, { type: 'BALL E/M', D: 8, FL: 20, R: null, SIG: null, PL: null, SO: 30 } as never);
  for (const k of ['T2', 'T02', '2']) shapes.set(k, { type: 'FLAT E/M', D: 6, FL: 20, R: null, SIG: null, PL: null, SO: 30 } as never);
  const res = processNcLines(src, '3축 MCT (X Y Z)', {}), prog = buildSimProgram(res, shapes), end = res.seq_to_line.length;
  const bounds = { X: [-45, 45], Y: [-25, 25], Z: [-20, 0] } as never;
  const direct = (seq: number): { v: number; lines: number[] } => {
    const s = new MeshStock(M, bounds, true, 0.1);
    let n = 0;
    while (n < prog.seg.count && prog.seg.seq1[n]! <= seq) n++;
    s.cutRange(prog.seg, prog.tools as never, 0, n);
    const out = { v: s.volume(), lines: [...new Set(s.rapidWarnings.map((w) => w.src!))].sort((a, b) => a - b) };
    s.dispose();
    return out;
  };
  const first: InMsg[] = [{ t: 'program', source: { kind: 'mill', res, shapes } }, { t: 'stock', bounds, resolution: null, enabled: true, mesh: 0.1, quiet: true }, { t: 'live', on: true }];

  it('기다리는 동안 끝까지 깎아 두고, 끝·중간 어디로 가도 바로 같은 형상이 된다', async () => {
    const t = start(first);
    t.go(0);
    await t.reached();
    expect(t.lines()).toEqual([]);
    await t.until(() => t.inner.aheadDone);
    expect(Math.min(...t.inner.zones)).toBe(0);                       // 본 소재는 아직 목표(맨 앞)에 있다
    expect(t.inner.ahead).toBeNull();
    for (const seq of [end, Math.floor(end * 0.37), Math.floor(end * 0.8), 3, end]) {
      t.go(seq);
      await t.reached();
      const want = direct(seq);
      expect(t.inner.stock.volume() / want.v).toBeCloseTo(1, 4);
      if (seq === end) { expect(want.lines.length).toBe(1); expect(t.lines()).toEqual(want.lines); }
    }
    t.e.release();
  }, 120_000);

  it('재생을 따라 목표가 계속 바뀌어도 앞쪽을 깎아 두고, 멈추면 같은 형상이 된다', async () => {
    const t = start(first);
    for (let s = 0; s <= end; s += 8) { t.go(s); await wait(4); }
    t.go(end);
    await t.reached();
    expect(t.inner.stock.volume() / direct(end).v).toBeCloseTo(1, 4);
    expect(t.lines()).toEqual(direct(end).lines);
    t.e.release();
  }, 120_000);
});

describe('선반 턴밀', () => {
  it('미리 깎은 형상으로 건너뛰어도 처음부터 깎은 것과 같다', async () => {
    const geometry: Record<string, ToolGeometry> = {};
    for (let n = 1; n < 100; n++) {
      const g = { kind: '엔드밀', hand: 'R', tip: 3, diameter: 10, so: 30, mill_type: 'FLAT E/M', chamfer_angle: null, nose_r: null, width: null, pitch: null, shape: null, tip_angle: 80, clearance_angle: null, ic: 12.7, edge_length: 12, thickness: 4.76, thread_angle: null, approach_angle: 95, shank: null } as ToolGeometry;
      if (n % 2) Object.assign(g, { kind: '외경', diameter: null, mill_type: null, nose_r: 0.4, shape: 'C' });
      for (const k of [`T${String(n).padStart(2, '0')}`, `T${n}`, String(n)]) geometry[k] = g;
    }
    const lines = readFileSync(join(__dirname, 'fixtures', 'O4812.nc')).toString('latin1').split(/\r\n|\r|\n/);
    const res = processNcLines(lines, 'CNC 선반 (턴밀 포함)', {}), prog = buildLatheProgram(res, geometry), end = res.seq_to_line.length;
    const bounds = new LatheStockSpec(100, 120, 2).bounds();
    const direct = (seq: number): number => {
      const s = new LatheMeshStock(M, bounds, true, 0.2);
      let n = 0;
      while (n < prog.seg.count && prog.seg.seq1[n]! <= seq) n++;
      s.cutRange(prog, 0, n);
      const v = s.volume();
      s.dispose();
      return v;
    };
    const t = start([{ t: 'program', source: { kind: 'lathe', res, geometry } }, { t: 'stock', bounds, resolution: null, enabled: true, mesh: 0.2, quiet: true }, { t: 'live', on: true }]);
    t.go(0);
    await t.reached();
    await t.until(() => t.inner.aheadDone);
    expect(t.inner.cutIdx).toBe(0);
    for (const seq of [end, Math.floor(end * 0.6), end]) {
      t.go(seq);
      await t.reached();
      expect((t.inner.stock as LatheMeshStock).volume() / direct(seq)).toBeCloseTo(1, 4);
    }
    t.e.release();
  }, 120_000);
});
