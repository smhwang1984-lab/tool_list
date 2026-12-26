// v2.5.0: 솔리드(초고정밀)를 여러 계산 스레드로 나눠도 한 스레드와 같은 형상·같은 급속 경고가 나온다
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import type { ManifoldToplevel } from 'manifold-3d';
import * as THREE from 'three';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import type { ToolGeometry } from '../src/core/latheInsertSpec';
import { processNcLines } from '../src/core/toolpath';
import { LatheMeshStock } from '../src/sim/latheMeshStock';
import { buildLatheProgram, type LatheProgram } from '../src/sim/latheSegments';
import { LatheStockSpec, type SectionMode } from '../src/sim/latheStock';
import { loadMeshModule, MeshStock, thinPath } from '../src/sim/meshStock';
import { buildSimProgram, toolpathBounds } from '../src/sim/segments';
import type { MeshData, SimSource } from '../src/sim/simEngine';
import { toolShapeFromValues, type ToolValues } from '../src/sim/toolShape';
import { createSimLayer, mergeMeshes } from '../src/viewer/simLayer';

const LATHE = 'CNC 선반 (턴밀 포함)';
const linesOf = (f: string): string[] => readFileSync(join(__dirname, 'fixtures', f)).toString('latin1').split(/\r\n|\r|\n/);
const geometry: Record<string, ToolGeometry> = {};
const shapes = new Map<string, ToolValues>();
for (let n = 1; n < 100; n++) {
  const g: ToolGeometry = {
    kind: '엔드밀', hand: 'R', tip: 3, diameter: 10, so: 30, mill_type: 'FLAT E/M', chamfer_angle: null, nose_r: null, width: null, pitch: null,
    shape: null, tip_angle: 80, clearance_angle: null, ic: 12.7, edge_length: 12, thickness: 4.76, thread_angle: null, approach_angle: 95, shank: null,
  };
  if (n % 2) Object.assign(g, { kind: '외경', diameter: null, mill_type: null, nose_r: 0.4, shape: 'C' });
  for (const k of [`T${String(n).padStart(2, '0')}`, `T${n}`, String(n)]) { geometry[k] = g; shapes.set(k, { type: 'FLAT E/M', D: 10, FL: 20, R: null, SIG: null, PL: null, SO: 30 }); }
}
const wait = (ms: number): Promise<void> => new Promise((r) => setTimeout(r, ms));
const until = async (ok: () => boolean, ms = 40_000): Promise<void> => {
  const t = performance.now();
  while (!ok()) { if (performance.now() - t > ms) throw new Error('시간 초과'); await wait(5); }
};
const area = (m: MeshData): number => {
  let sum = 0;
  const P = m.positions;
  for (let i = 0; i < m.indices.length; i += 3) {
    const [a, b, c] = [m.indices[i]! * 3, m.indices[i + 1]! * 3, m.indices[i + 2]! * 3] as [number, number, number];
    const u = [0, 1, 2].map((k) => P[b + k]! - P[a + k]!), v = [0, 1, 2].map((k) => P[c + k]! - P[a + k]!);
    sum += Math.hypot(u[1]! * v[2]! - u[2]! * v[1]!, u[2]! * v[0]! - u[0]! * v[2]!, u[0]! * v[1]! - u[1]! * v[0]!) / 2;
  }
  return sum;
};
const stlVolume = (b: Uint8Array): number => {
  const d = new DataView(b.buffer, b.byteOffset), n = d.getUint32(80, true);
  let v = 0;
  for (let i = 0; i < n; i++) {
    const q = (k: number): number => d.getFloat32(96 + i * 50 + k * 4, true);
    v += (q(0) * (q(4) * q(8) - q(5) * q(7)) - q(1) * (q(3) * q(8) - q(5) * q(6)) + q(2) * (q(3) * q(7) - q(4) * q(6))) / 6;
  }
  return v;
};

let M: ManifoldToplevel;
beforeAll(async () => { M = await loadMeshModule(); });
afterEach(() => { vi.restoreAllMocks(); });

describe('솔리드 나눠 계산 — 소재', () => {
  it('턴밀: 조각을 나눠도 표면적이 같다(세 단면 보기)', () => {
    const prog = buildLatheProgram(processNcLines(linesOf('O4811.nc'), LATHE, {}), geometry);
    expect(prog.engine).toBe('lathe3d');
    const b = new LatheStockSpec(60, 80, 5).bounds();
    const make = (i: number, n: number): LatheMeshStock => { const s = new LatheMeshStock(M, b, true, 0.01, { i, n }); s.cutRange(prog, 0, prog.seg.count); return s; };
    const whole = make(0, 1), parts = [0, 1, 2, 3].map((i) => make(i, 4));
    expect(Math.abs(parts.reduce((v, s) => v + s.volume(), 0) / whole.volume() - 1)).toBeLessThan(1e-6);
    for (const sec of ['3q', 'half', 'full'] as SectionMode[]) {
      const one = area(whole.buildMesh(() => [0, 0, 0], sec)), many = area(mergeMeshes(parts.map((s) => s.buildMesh(() => [0, 0, 0], sec))));
      expect(Math.abs(many / one - 1), sec).toBeLessThan(1e-3);
    }
    for (const s of [whole, ...parts]) s.dispose();
  }, 60_000);

  it('스레드 경계에 정확히 놓인 평면도 보인다', () => {
    const shape = toolShapeFromValues({ type: 'FLAT E/M', D: 60, FL: null, R: null, SIG: null, PL: null, SO: 50 });
    const prog: LatheProgram = {
      ...buildLatheProgram(processNcLines([], LATHE, {}), geometry),
      seg: { count: 1, p0: Float64Array.of(-20, -80, 0), p1: Float64Array.of(-20, 80, 0), seq1: Int32Array.of(0), src: Int32Array.of(0), rapid: Uint8Array.of(0), slot: Int32Array.of(0), color: Int16Array.of(0) },
      tools: [null], millTools: [shape], mill: Uint8Array.of(1), axes0: Float64Array.of(0, 0, 1), axes1: Float64Array.of(0, 0, 1),
    };
    const parts = [0, 1, 2, 3].map((i) => { const s = new LatheMeshStock(M, new LatheStockSpec(40, 40, 0).bounds(), true, 0.005, { i, n: 4 }); s.cutRange(prog, 0, 1); return s; });
    const got = area(mergeMeshes(parts.map((s) => s.buildMesh(() => [0, 0, 0], 'full'))));
    expect(Math.abs(got / (Math.PI * 800 + 1600 + Math.PI * 400) - 1)).toBeLessThan(1e-3);
    for (const s of parts) s.dispose();
  });

  it('밀링: 타일을 나눠도 부피·급속 경고가 같다', () => {
    const res = processNcLines(linesOf('zmap3_plain.nc'), '3축 MCT (X Y Z)', {});
    const prog = buildSimProgram(res, shapes), bounds = toolpathBounds(res, 2)! as never;
    const make = (i: number, n: number): MeshStock => { const s = new MeshStock(M, bounds, true, 0.01, { i, n }); s.cutRange(prog.seg, prog.tools as never, 0, prog.seg.count); return s; };
    const whole = make(0, 1), parts = [0, 1, 2].map((i) => make(i, 3));
    expect(parts.reduce((v, s) => v + s.tiles.length, 0)).toBe(whole.tiles.length);
    expect(Math.abs(parts.reduce((v, s) => v + s.volume(), 0) / whole.volume() - 1)).toBeLessThan(1e-6);
    const lines = (l: MeshStock[]): number[] => [...new Set(l.flatMap((s) => s.rapidWarnings.map((w) => w.src!)))].sort((a, b) => a - b);
    expect(lines(parts)).toEqual(lines([whole]));
    expect(area(mergeMeshes(parts.map((s) => s.buildMesh(() => [0, 0, 0]))))).toBeCloseTo(area(whole.buildMesh(() => [0, 0, 0])), 1);
    for (const s of [whole, ...parts]) s.dispose();
  }, 60_000);

  it('경로 줄이기는 허용값 안에서만 합치고 급속은 두고, 오차 0이면 그대로다', () => {
    const n = 200, p0 = new Float64Array(n * 3), p1 = new Float64Array(n * 3);
    const at = (i: number): number[] => [20 * Math.cos((Math.PI * i) / n), 20 * Math.sin((Math.PI * i) / n), 0];
    for (let i = 0; i < n; i++) { p0.set(at(i), i * 3); p1.set(at(i + 1), i * 3); }
    const groups = Array.from({ length: n }, (_, i): [number, number] => [i, i + 1]);
    expect(thinPath(p0, p1, groups, () => 'a', 0)).toBe(groups);
    expect(thinPath(p0, p1, groups, () => '', 0.095)).toEqual(groups);
    const out = thinPath(p0, p1, groups, () => 'a', 0.095);
    expect(out.length).toBeLessThan(40);
    expect(out[0]![0]).toBe(0); expect(out[out.length - 1]![1]).toBe(n);
    for (const [s, e] of out) expect(20 * (1 - Math.cos((Math.PI * (e - s)) / n / 2))).toBeLessThanOrEqual(0.095 + 1e-9);
  });
});

describe('솔리드 나눠 계산 — 화면 층', () => {
  const res = processNcLines(linesOf('O4811.nc'), LATHE, {});
  const source: SimSource = { kind: 'lathe', res, geometry };
  const end = res.seq_to_line.length;
  const start = (parts: number): ReturnType<typeof createSimLayer> => {
    const sim = createSimLayer(new THREE.Group(), () => {}, () => {}, null, parts);
    sim.setProgram(buildLatheProgram(res, geometry), source);
    sim.setStock(new LatheStockSpec(60, 80, 5).bounds(), { mesh: 0.01 }, true);
    sim.setTarget(end, true);
    return sim;
  };

  it('STL 부피와 급속 줄이 한 스레드와 같고, 단면을 바꾸고 뒤로 갔다 와도 같다', async () => {
    const got: { volume: number; lines: number[] }[] = [];
    for (const n of [1, 3]) {
      const sim = start(n);
      await until(() => !sim.status().busy && sim.status().mesh);
      const volume = stlVolume((await sim.exportStl())!);
      got.push({ volume, lines: sim.status().rapidLines });
      sim.setSection('half');
      sim.setTarget(Math.floor(end / 2)); await until(() => !sim.status().busy);
      sim.setTarget(end); await until(() => !sim.status().busy);
      expect(Math.abs(stlVolume((await sim.exportStl())!) / volume - 1)).toBeLessThan(1e-5);
      sim.dispose();
    }
    expect(Math.abs(got[1]!.volume / got[0]!.volume - 1)).toBeLessThan(1e-5);
    expect(got[1]!.lines).toEqual(got[0]!.lines);
  }, 120_000);

  it('한 스레드가 실패하면 이유를 남기고 기본 엔진으로 끝낸다', async () => {
    const cut = LatheMeshStock.prototype.cutRange;
    vi.spyOn(LatheMeshStock.prototype, 'cutRange').mockImplementation(function (this: LatheMeshStock, p, a, b) {
      if (this.part.i === 2) throw new Error('메모리 부족');
      cut.call(this, p, a, b);
    });
    const sim = start(3);
    await until(() => sim.status().meshError.includes('메모리 부족') && !sim.status().busy && !sim.lagging());
    expect(sim.status().mesh).toBe(false);
    expect(sim.status().cutSegments).toBeGreaterThan(100);
    sim.dispose();
  }, 60_000);
});
