// 원본 v2.9.0 / 안드로이드 v2.3.0: 초고정밀 엔진(솔리드) — 원본 nc_sim_mesh.MeshStock 골든과 비교
// 같은 오픈소스(Manifold)의 Python 판과 WebAssembly 판이라 부피·공구 색별 표면적·급속 경고가 같아야 한다.
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { beforeAll, describe, expect, it } from 'vitest';
import type { ManifoldToplevel } from 'manifold-3d';
import { processNcLines } from '../src/core/toolpath';
import { buildSimProgram, toolpathBounds } from '../src/sim/segments';
import { toolShapeFromValues, type ToolValues } from '../src/sim/toolShape';
import { circleSegments, loadMeshModule, mergeCollinear, MESH_CHORD_TOL, MeshStock, REFINE_ZONES, ToolSolid } from '../src/sim/meshStock';
import { dialogResolutionKey, meshTolOf, normalizeResolutionKey, RES_MESH_KEYS, resolutionLabel, simResolutionOf } from '../src/sim/resolutionKeys';

const DIR = join(__dirname, 'golden', 'mesh');
const FIX = join(__dirname, 'fixtures');
const TYPES = ['FLAT E/M', 'BALL E/M', 'FILLET E/M', 'DRILL', 'CHAMFER MILL'];

function decode(buf: Buffer): string {
  try { return new TextDecoder('utf-8', { fatal: true }).decode(buf).replace(/^\uFEFF/, ''); } catch { return new TextDecoder('euc-kr').decode(buf); }
}
function fakeShapeMap(): Map<string, ToolValues> {
  const map = new Map<string, ToolValues>();
  for (let n = 1; n < 100; n++) {
    const v: ToolValues = {
      type: TYPES[n % 5]!, D: 6 + (n % 5), FL: 20 + (n % 7), R: n % 5 === 2 ? 1 : null, SIG: n % 5 === 3 ? 118 : null,
      PL: n % 5 === 4 ? 0.5 : null, SO: null,
    };
    for (const key of [`T${String(n).padStart(2, '0')}`, `T${n}`, String(n)]) map.set(key, v);
  }
  return map;
}

let M: ManifoldToplevel;
beforeAll(async () => { M = await loadMeshModule(); });

describe('초고정밀 엔진 — 단위', () => {
  it('해상도 목록 키', () => {
    expect(normalizeResolutionKey('mesh:ultra', false)).toBe('mesh:ultra');
    expect(RES_MESH_KEYS.map(meshTolOf)).toEqual([0.2, 0.1, 0.05, 0.01, 0.005]);
    // v2.6.0: 소재 창에는 솔리드 오차만 보인다. 숨긴 엔진으로 저장된 값도 솔리드 오차로 연다
    for (const [saved, key] of [['자동', 'mesh:0.1'], ['0.05', 'mesh:0.05'], ['0.2', 'mesh:0.2'], ['0.02', 'mesh:0.1'], ['gpu:max', 'mesh:0.1'],
      ['mesh:ultra', 'mesh:ultra'], [undefined, 'mesh:0.1']] as const) expect(dialogResolutionKey(saved)).toBe(key);
    for (const [key, tol] of [['mesh:0.2', 0.2], ['mesh:0.1', 0.1], ['mesh:0.05', 0.05], ['mesh:0.01', 0.01], ['mesh:ultra', 0.005]] as const) {
      expect(normalizeResolutionKey(key, false)).toBe(key);
      expect(simResolutionOf(key)).toEqual({ mesh: tol });
      expect(resolutionLabel(key)).toBe(`초고정밀 (솔리드 · 오차 ${tol} mm)`);
    }
  });

  it('원 분할 수는 현 오차 0.005mm 를 지킨다', () => {
    for (const r of [0.5, 3, 5, 25]) {
      const n = circleSegments(r);
      expect(n % 4).toBe(0);
      if (n < 160) expect(r * (1 - Math.cos(Math.PI / n))).toBeLessThanOrEqual(0.005 + 1e-12);
    }
  });

  it('직선 스윕은 두 자세의 볼록 껍질과 같은 부피', () => {
    const tool = toolShapeFromValues({ type: 'BALL E/M', D: 6, FL: 20, R: null, SIG: null, PL: null, SO: null })!;
    const solid = new ToolSolid(M, tool, 30);
    for (const d of [[5, 0, 0], [0, 0, -3], [3, 2, -1]]) {
      const s = solid.sweepArrays([0, 0, 0], d);
      const a = new M.Manifold(new M.Mesh({ numProp: 3, vertProperties: s.verts, triVerts: s.tris }));
      const pts: [number, number, number][] = [];
      for (let i = 0; i < solid.V.length; i += 3) { pts.push([solid.V[i]!, solid.V[i + 1]!, solid.V[i + 2]!]); pts.push([solid.V[i]! + d[0]!, solid.V[i + 1]! + d[1]!, solid.V[i + 2]! + d[2]!]); }
      const b = M.Manifold.hull(pts);
      expect(Math.abs(a.volume() - b.volume()) / b.volume()).toBeLessThan(1e-5);
      a.delete(); b.delete();
    }
  });

  it('같은 방향으로 이어진 선분만 합친다', () => {
    const p0 = Float64Array.from([0, 0, 0, 1, 0, 0, 2, 0, 0, 2, 1, 0]);
    const p1 = Float64Array.from([1, 0, 0, 2, 0, 0, 2, 1, 0, 2, 2, 0]);
    expect(mergeCollinear(p0, p1, 0, 4, ['a', 'a', 'a', 'a'])).toEqual([[0, 2], [2, 4]]);
    expect(mergeCollinear(p0, p1, 0, 4, ['a', 'b', 'b', 'b'])).toEqual([[0, 1], [1, 2], [2, 4]]);
  });
});

describe('초고정밀 엔진 골든', () => {
  for (const file of readdirSync(DIR).filter((f) => f.endsWith('__mesh.json'))) {
    it(file, () => {
      const g = JSON.parse(readFileSync(join(DIR, file), 'utf-8'));
      const lines = decode(readFileSync(join(FIX, g.file))).split(/\r\n|\r|\n/).slice(0, 700);
      const res = processNcLines(lines, g.machine, g.specs ?? {});
      const prog = buildSimProgram(res, fakeShapeMap());
      expect(prog.engine === 'voxel').toBe(g.tilted);
      const b = toolpathBounds(res, 2)!;
      const stock = new MeshStock(M, b, !g.tilted);
      expect(stock.tiles.length).toBe(g.tiles);
      const n = Math.min(g.limit, prog.seg.count);
      // 엔진처럼 192개씩 나눠 깎는다(묶음 크기가 달라도 결과 형상은 같아야 한다)
      for (let from = 0; from < n; from += 192) {
        stock.cutRange(prog.seg, prog.tools, from, Math.min(n, from + 192), g.tilted ? prog.axes0 : null, g.tilted ? prog.axes1 : null);
      }
      expect(Math.abs(stock.volume() - g.volume) / g.volume).toBeLessThan(1e-6);
      expect(stock.cutCount).toBe(g.cut_count);
      // 원본 v3.1.0: 오차 0.01 / 0.1 mm 도 데스크톱과 같은 부피
      for (const [tol, volume] of Object.entries(g.tol_volume as Record<string, number>)) {
        const other = new MeshStock(M, b, !g.tilted, Number(tol));
        other.cutRange(prog.seg, prog.tools, 0, n, g.tilted ? prog.axes0 : null, g.tilted ? prog.axes1 : null);
        expect(Math.abs(other.volume() / volume - 1), `오차 ${tol}`).toBeLessThan(1e-6);
        other.dispose();
      }
      // v2.7.0: 스레드·구역으로 나눠 따로 깎아도 합치면 같은 형상이다
      let split = 0, warned = 0;
      for (let i = 0; i < 2; i++) {
        const part = new MeshStock(M, b, !g.tilted, MESH_CHORD_TOL, { i, n: 2 });
        const rough = part.coarse();
        for (let zone = REFINE_ZONES - 1; zone >= 0; zone--) part.cutRange(prog.seg, prog.tools, 0, n, g.tilted ? prog.axes0 : null, g.tilted ? prog.axes1 : null, zone);
        expect(rough.anyCut()).toBe(false);
        split += part.volume();
        warned += part.rapidWarnings.length;
        rough.dispose(); part.dispose();
      }
      expect(Math.abs(split - stock.volume()) / g.volume).toBeLessThan(1e-9);
      expect(warned > 0).toBe(g.rapid_warnings.length > 0);
      expect(stock.rapidWarnings.map((w) => [w.src, w.seq])).toEqual(g.rapid_warnings);
      // 공구 색별 표면적
      const mesh = stock.buildMesh(() => [1, 1, 1]);
      expect(mesh.positions.length).toBeGreaterThan(0);
      const areas = new Map<string, number>();
      for (const t of stock.tiles) {
        const m = t.getMesh();
        const np = m.numProp, V = m.vertProperties, T = m.triVerts;
        const cid = new Int32Array(T.length / 3).fill(-1);
        for (let k = 0; k < m.runOriginalID.length; k++) {
          const c = stock.idColor.get(m.runOriginalID[k]!);
          if (c !== undefined) for (let f = m.runIndex[k]! / 3; f < m.runIndex[k + 1]! / 3; f++) cid[f] = c;
        }
        for (let f = 0; f < T.length / 3; f++) {
          const a = T[f * 3]!, bb = T[f * 3 + 1]!, c = T[f * 3 + 2]!;
          let seam = false;
          for (const [axis, edges] of [[0, stock.tileX], [1, stock.tileY], [2, stock.tileZ]] as [number, number[]][]) for (let k = 1; k < edges.length - 1; k++) {
            if ([a, bb, c].every((v) => Math.abs(V[v * np + axis]! - edges[k]!) < 1e-5)) seam = true;
          }
          if (seam) continue;
          const ux = V[bb * np]! - V[a * np]!, uy = V[bb * np + 1]! - V[a * np + 1]!, uz = V[bb * np + 2]! - V[a * np + 2]!;
          const vx = V[c * np]! - V[a * np]!, vy = V[c * np + 1]! - V[a * np + 1]!, vz = V[c * np + 2]! - V[a * np + 2]!;
          const area = 0.5 * Math.hypot(uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx);
          areas.set(String(cid[f]), (areas.get(String(cid[f])) ?? 0) + area);
        }
      }
      for (const [k, v] of Object.entries(g.color_area as Record<string, number>)) {
        expect(Math.abs((areas.get(k) ?? 0) - v)).toBeLessThan(Math.max(1e-3 * v, 0.01));
      }
      stock.dispose();
    }, 120_000);
  }
});
