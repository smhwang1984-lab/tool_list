// 원본 v3.0.0: 선반 초고정밀(솔리드) 엔진 — 이론 체적·원호/C축 분할 오차·원본 nc_lathe_mesh 골든 비교
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import type { ManifoldToplevel } from 'manifold-3d';
import { beforeAll, describe, expect, it } from 'vitest';
import type { ToolGeometry } from '../src/core/latheInsertSpec';
import { latheCStepDeg, processNcLines } from '../src/core/toolpath';
import { LatheMeshStock, revolveSegments } from '../src/sim/latheMeshStock';
import { buildLatheProgram, type LatheProgram } from '../src/sim/latheSegments';
import { LatheStockSpec, type SectionMode } from '../src/sim/latheStock';
import { loadMeshModule } from '../src/sim/meshStock';
import { LATHE_RES_CPU_KEYS, normalizeLatheResolutionKey } from '../src/sim/resolutionKeys';
import { toolShapeFromValues } from '../src/sim/toolShape';
import { SimEngine, type OutMsg } from '../src/sim/simEngine';

const DIR = join(__dirname, 'golden', 'lathe_mesh');
const FIX = join(__dirname, 'fixtures');
const LATHE = 'CNC 선반 (턴밀 포함)';

function decode(buf: Buffer): string {
  try { return new TextDecoder('utf-8', { fatal: true }).decode(buf).replace(/^\uFEFF/, ''); } catch { return new TextDecoder('euc-kr').decode(buf); }
}
/** tools/golden/export_lathe.py 의 fake_geometry 와 같은 식 */
function fakeGeometry(): Record<string, ToolGeometry> {
  const out: Record<string, ToolGeometry> = {};
  for (let n = 1; n < 100; n++) {
    const g: ToolGeometry = {
      kind: '', hand: 'R', tip: 3, diameter: null, so: null, mill_type: null, chamfer_angle: null, nose_r: 0.4, width: null, pitch: null,
      shape: 'C', tip_angle: 80, clearance_angle: null, ic: 12.7, edge_length: 12, thickness: 4.76, thread_angle: null, approach_angle: 95, shank: null,
    };
    switch (n % 7) {
      case 0: g.kind = '외경'; break;
      case 1: g.kind = '내경'; g.tip = 4; break;
      case 2: Object.assign(g, { kind: '외경홈', width: 3, nose_r: 0.2, shape: null, tip_angle: null }); break;
      case 3: Object.assign(g, { kind: '외경나사', thread_angle: 60, pitch: 1.5, shape: 'T', tip_angle: 60, nose_r: 0.1 }); break;
      case 4: Object.assign(g, { kind: '드릴', diameter: 8, so: 40, mill_type: 'DRILL', shape: null }); break;
      case 5: Object.assign(g, { kind: '엔드밀', diameter: 10, so: 30, mill_type: 'FLAT E/M', shape: null, nose_r: null }); break;
      default: g.kind = '외경'; g.tip = 3; g.nose_r = 0.8;
    }
    for (const key of [`T${String(n).padStart(2, '0')}`, `T${n}`, String(n)]) out[key] = g;
  }
  return out;
}
/** 닫힌 메쉬의 부피(발산 정리) — 모서리마다 짝이 있는지도 센다 */
function closedVolume(p: Float32Array, idx: Uint32Array): { volume: number; open: number } {
  let v = 0;
  const half = new Map<string, number>();
  for (let i = 0; i < idx.length; i += 3) {
    const [a, b, c] = [idx[i]!, idx[i + 1]!, idx[i + 2]!].map((k) => [p[k * 3]!, p[k * 3 + 1]!, p[k * 3 + 2]!]) as [number[], number[], number[]];
    v += (a[0]! * (b[1]! * c[2]! - b[2]! * c[1]!) - a[1]! * (b[0]! * c[2]! - b[2]! * c[0]!) + a[2]! * (b[0]! * c[1]! - b[1]! * c[0]!)) / 6;
    for (let q = 0; q < 3; q++) { const s = idx[i + q]!, e = idx[i + ((q + 1) % 3)]!; half.set(`${s},${e}`, (half.get(`${s},${e}`) ?? 0) + 1); }
  }
  let open = 0;
  for (const k of half.keys()) { const [s, e] = k.split(','); if (!half.has(`${e},${s}`)) open++; }
  return { volume: v, open };
}
const programOf = (lines: string[]): LatheProgram => buildLatheProgram(processNcLines(lines, LATHE, {}), fakeGeometry());

let M: ManifoldToplevel;
beforeAll(async () => { M = await loadMeshModule(); });

describe('선반 초고정밀 — 단위', () => {
  it('해상도 키', () => {
    for (const k of [...LATHE_RES_CPU_KEYS, 'mesh:ultra', 'mesh:0.01', 'mesh:0.1']) expect(normalizeLatheResolutionKey(k)).toBe(k);
    for (const k of ['gpu:auto', '1.0', undefined, 3]) expect(normalizeLatheResolutionKey(k)).toBe('자동');
  });

  it('소재 원기둥의 원주 오차와 부피', () => {
    for (const d of [20, 100, 205]) {
      const n = revolveSegments(d / 2);
      expect((d / 2) * (1 - Math.cos(Math.PI / n))).toBeLessThanOrEqual(0.005 + 1e-12);
      const s = new LatheMeshStock(M, new LatheStockSpec(d, 40, 0, d / 4).bounds(), false);
      const ideal = (Math.PI / 4) * (d * d - (d * d) / 16) * 40;
      expect(Math.abs(s.volume() / ideal - 1)).toBeLessThan(1e-3);
      const c = closedVolume(...(Object.values(s.solidMesh()) as [Float32Array, Uint32Array]));
      expect(c.open).toBe(0);
      expect(Math.abs(c.volume / s.volume() - 1)).toBeLessThan(1e-5);
      s.dispose();
    }
  });

  it('평면이 조각 경계(중심선)와 정확히 겹쳐도 화면 메쉬에 그 면이 있다', () => {
    const shape = toolShapeFromValues({ type: 'FLAT E/M', D: 60, FL: null, R: null, SIG: null, PL: null, SO: 50 });
    const prog: LatheProgram = {
      ...programOf([]),
      seg: {
        count: 1, p0: Float64Array.of(-20, -80, 0), p1: Float64Array.of(-20, 80, 0), seq1: Int32Array.of(0), src: Int32Array.of(0),
        rapid: Uint8Array.of(0), slot: Int32Array.of(0), color: Int16Array.of(0),
      },
      tools: [null], millTools: [shape], mill: Uint8Array.of(1), axes0: Float64Array.of(0, 0, 1), axes1: Float64Array.of(0, 0, 1),
    };
    const s = new LatheMeshStock(M, new LatheStockSpec(40, 40, 0).bounds(), true);
    s.cutRange(prog, 0, 1);
    expect(Math.abs(s.volume() / (Math.PI * 400 * 20) - 1)).toBeLessThan(5e-4);
    const m = s.buildMesh(() => [0, 0, 0], 'full'), P = m.positions;
    let area = 0;
    for (let i = 0; i < P.length; i += 9) {
      const u = [0, 1, 2].map((k) => P[i + 3 + k]! - P[i + k]!), v = [0, 1, 2].map((k) => P[i + 6 + k]! - P[i + k]!);
      area += Math.hypot(u[1]! * v[2]! - u[2]! * v[1]!, u[2]! * v[0]! - u[0]! * v[2]!, u[0]! * v[1]! - u[1]! * v[0]!) / 2;
    }
    expect(Math.abs(area / (Math.PI * 800 + 1600 + Math.PI * 400) - 1)).toBeLessThan(1e-3);
    s.dispose();
  });

  it('선반 원호·C축 회전 절삭은 현 오차 0.005 mm 안에서 나눈다(급속은 5도)', () => {
    for (const r of [5, 25, 100]) expect(r * (1 - Math.cos((latheCStepDeg([0, 0, r], [0, 0, r]) * Math.PI) / 360))).toBeLessThanOrEqual(0.005 + 1e-9);
    const radial = (code: string): { n: number; dev: number } => {
      const pts = [...processNcLines(['T0101', 'M35', 'G00 X100. Z-10. C0.', code], LATHE, {}).tool_paths.values()].flat().filter((p) => p.src_line === 3);
      let dev = 0;
      for (let i = 1; i < pts.length; i++) dev = Math.max(dev, 50 - Math.hypot((pts[i]!.pt[1] + pts[i - 1]!.pt[1]) / 2, (pts[i]!.pt[2] + pts[i - 1]!.pt[2]) / 2));
      return { n: pts.length, dev };
    };
    const cut = radial('G01 C90. F100');
    expect(cut.dev).toBeLessThanOrEqual(0.005 + 1e-9);
    expect(cut.n).toBeGreaterThan(50);
    expect(radial('G00 C90.').n).toBe(18);
  });
});

const files = existsSync(DIR) ? readdirSync(DIR).filter((f) => f.endsWith('.json')) : [];
describe('선반 초고정밀 — 원본 골든', () => {
  it('골든 파일이 있다', () => expect(files.length).toBeGreaterThan(5));
  for (const file of files) {
    it(file, () => {
      const g = JSON.parse(readFileSync(join(DIR, file), 'utf-8'));
      const prog = programOf(decode(readFileSync(join(FIX, g.file))).split(/\r\n|\r|\n/).slice(0, g.line_count));
      expect([prog.engine, prog.seg.count]).toEqual([g.engine, g.segments]);
      const s = new LatheMeshStock(M, new LatheStockSpec(g.spec.diameter, g.spec.length, g.spec.front_z, g.spec.bore).bounds(), prog.engine === 'lathe3d');
      expect(s.nTheta).toBe(g.n_theta);
      s.cutRange(prog, 0, g.cut_segments);
      expect(Math.abs(s.volume() / g.volume - 1), '체적').toBeLessThan(1e-4);
      expect(s.threadCutCount).toBe(g.thread_cut_count);
      expect(s.rapidWarnings.map((w) => [w.src ?? -1, w.seq])).toEqual(g.rapid_warnings);
      const solid = s.solidMesh();
      expect(closedVolume(solid.positions, solid.indices).open, '열린 모서리').toBe(0);
      for (const sec of ['3q', 'half', 'full'] as SectionMode[]) {
        const m = s.buildMesh((id) => [id, 0, 0], sec);
        expect(m.positions.every(Number.isFinite)).toBe(true);
        let area = 0;
        for (let i = 0; i < m.indices.length; i += 3) {
          const [a, b, c] = [m.indices[i]! * 3, m.indices[i + 1]! * 3, m.indices[i + 2]! * 3] as [number, number, number], P = m.positions;
          const u = [0, 1, 2].map((k) => P[b + k]! - P[a + k]!), v = [0, 1, 2].map((k) => P[c + k]! - P[a + k]!);
          area += Math.hypot(u[1]! * v[2]! - u[2]! * v[1]!, u[2]! * v[0]! - u[0]! * v[2]!, u[0]! * v[1]! - u[1]! * v[0]!) / 2;
        }
        // TurnMill_Test 는 공구 옆면이 z=0 조각 경계에 정확히 닿아, 두께 0 의 안쪽 벽(보이지 않는다)을 세는지가 float32 반올림으로 달라진다
        expect(Math.abs(area / g.display_area[sec] - 1), `${sec} 표시 면적`).toBeLessThan(file.startsWith('TurnMill') ? 1e-2 : 1e-3);
      }
      s.dispose();
    }, 60_000);
    it(`${file} — 다른 오차의 체적`, () => {
      const g = JSON.parse(readFileSync(join(DIR, file), 'utf-8'));
      const prog = programOf(decode(readFileSync(join(FIX, g.file))).split(/\r\n|\r|\n/).slice(0, g.line_count));
      expect(Object.keys(g.tol_volume).map(Number).sort((a, b) => a - b)).toEqual([0.01, 0.05, 0.1, 0.2]);
      for (const [tol, volume] of Object.entries(g.tol_volume as Record<string, number>)) {
        const other = new LatheMeshStock(M, new LatheStockSpec(g.spec.diameter, g.spec.length, g.spec.front_z, g.spec.bore).bounds(), prog.engine === 'lathe3d', Number(tol));
        other.cutRange(prog, 0, g.cut_segments);
        expect(Math.abs(other.volume() / volume - 1), `오차 ${tol}`).toBeLessThan(1e-4);
        other.dispose();
      }
    }, 60_000);
  }
});

describe('선반 초고정밀 — 엔진 연결', () => {
  it('솔리드를 골라 깎고, 뒤로 갔다 와도 같고, 전체 형상을 내보낸다', async () => {
    const lines = decode(readFileSync(join(FIX, 'O4811.nc'))).split(/\r\n|\r|\n/);
    const res = processNcLines(lines, LATHE, {});
    const msgs: OutMsg[] = [];
    const engine = new SimEngine((m) => msgs.push(m));
    let id = 0;
    const last = () => [...msgs].reverse().find((m) => 'status' in m) as Extract<OutMsg, { t: 'status' }>;
    const goto = async (seq: number): Promise<void> => {
      const want = ++id;
      engine.handle({ t: 'target', seq, show: false, id: want });
      while (last().status.ack !== want) await new Promise((r) => setTimeout(r, 2));
    };
    const solid = (): number => {
      engine.handle({ t: 'solid', id: 1 });
      const m = [...msgs].reverse().find((x) => x.t === 'solid') as Extract<OutMsg, { t: 'solid' }>;
      const c = closedVolume(m.positions!, m.indices!);
      expect(c.open).toBe(0);
      return c.volume;
    };
    engine.handle({ t: 'program', source: { kind: 'lathe', res, geometry: fakeGeometry() } });
    engine.handle({ t: 'stock', bounds: new LatheStockSpec(100, 120, 5).bounds(), resolution: null, enabled: true, mesh: 0.005 });
    const end = res.seq_to_line.length;
    await goto(end);
    expect(last().status.mesh).toBe(true);
    const full = solid();
    engine.handle({ t: 'section', m: 'half' });
    expect(solid()).toBeCloseTo(full, 6);
    await goto(Math.floor(end / 3));
    expect(solid()).toBeGreaterThan(full);
    await goto(end);
    expect(Math.abs(solid() / full - 1)).toBeLessThan(1e-6);
    engine.release();
  }, 60_000);

  it('솔리드 계산이 실패하면 이유를 알리고 기본 엔진으로 끝까지 깎는다', async () => {
    const res = processNcLines(decode(readFileSync(join(FIX, 'O4811.nc'))).split(/\r\n|\r|\n/), LATHE, {});
    const msgs: OutMsg[] = [];
    const engine = new SimEngine((m) => msgs.push(m));
    const last = () => [...msgs].reverse().find((m) => 'status' in m) as Extract<OutMsg, { t: 'status' }>;
    const cut = LatheMeshStock.prototype.cutRange;
    LatheMeshStock.prototype.cutRange = () => { throw new Error('메모리 부족'); };
    try {
      engine.handle({ t: 'program', source: { kind: 'lathe', res, geometry: fakeGeometry() } });
      engine.handle({ t: 'stock', bounds: new LatheStockSpec(100, 120, 5).bounds(), resolution: 0.2, enabled: true, mesh: 0.005 });
      engine.handle({ t: 'target', seq: res.seq_to_line.length, show: false, id: 7 });
      while (last().status.ack !== 7) await new Promise((r) => setTimeout(r, 2));
    } finally { LatheMeshStock.prototype.cutRange = cut; }
    const st = last().status;
    expect([st.mesh, st.busy]).toEqual([false, false]);
    expect(st.meshError).toContain('메모리 부족');
    expect(st.cutSegments).toBeGreaterThan(100);
    engine.release();
  }, 60_000);

  it('스냅샷 되돌리기를 되풀이해도 부피가 같다', () => {
    const prog = programOf(decode(readFileSync(join(FIX, 'O2222.nc'))).split(/\r\n|\r|\n/));
    const s = new LatheMeshStock(M, new LatheStockSpec(100, 120, 5).bounds(), prog.engine === 'lathe3d');
    const mid = prog.seg.count >> 1;
    s.cutRange(prog, 0, mid);
    const snap = s.snapshot();
    const volumes: number[] = [];
    for (let k = 0; k < 3; k++) { s.cutRange(prog, mid, prog.seg.count); volumes.push(s.volume()); s.restore(snap); }
    expect(volumes[1]).toBe(volumes[0]);
    expect(volumes[2]).toBe(volumes[0]);
    s.reset();
    expect(s.anyCut()).toBe(false);
    s.dispose();
  }, 60_000);
});
