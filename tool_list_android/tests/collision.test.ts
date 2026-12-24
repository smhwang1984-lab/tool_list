// 충돌 검사 — 원본 nc_collision(v2.9.6) 골든 비교 + 홀더 사양 저장소 · 경계값 시험
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { buildHolder, HolderSpecStore, parseHolderName } from '../src/core/holderSpec';
import { parseProgram } from '../src/core/millParser';
import { processNcLines } from '../src/core/toolpath';
import { cleanOptions, DEFAULT_OPTIONS, nextStop, runCheck, type CollisionGroup } from '../src/sim/collision';
import { buildSimProgram, toolpathBounds } from '../src/sim/segments';
import type { Bounds } from '../src/sim/stock';
import { toolShapeFromValues, toolShapeMapFromRows, type ToolValues } from '../src/sim/toolShape';
import type { SimSegments } from '../src/sim/zmap';
import { toolProfile } from '../src/viewer/toolMesh';

const DIR = join(__dirname, 'golden', 'collision');
const FIX = join(__dirname, 'fixtures');
const M3 = '3축 MCT (X Y Z)';
const TYPES = ['FLAT E/M', 'BALL E/M', 'FILLET E/M', 'DRILL', 'CHAMFER MILL'];
const HOLDERS = ['BT40-SK16-120', 'BT40- SK10-90', 'BT40-FMC22-90', 'ER25', ''];

function shapeMap(): Map<string, ToolValues> {
  const map = new Map<string, ToolValues>();
  for (let n = 1; n < 100; n++) {
    const v: ToolValues = {
      type: TYPES[n % 5]!, D: 6 + (n % 5), FL: 20 + (n % 7), R: n % 5 === 2 ? 1 : null, SIG: n % 5 === 3 ? 118 : null,
      PL: n % 5 === 4 ? 0.5 : null, SO: 8 + (n % 9), HOLDER: HOLDERS[n % 5]!,
    };
    for (const key of [`T${String(n).padStart(2, '0')}`, `T${n}`, String(n)]) map.set(key, v);
  }
  return map;
}

describe('충돌 검사 골든', () => {
  const files = readdirSync(DIR);
  it('골든이 있다', () => expect(files.length).toBeGreaterThanOrEqual(2));
  for (const file of files) it(file, () => {
    const g = JSON.parse(readFileSync(join(DIR, file), 'utf-8'));
    const lines = readFileSync(join(FIX, g.file), 'utf-8').split(/\r\n|\r|\n/).slice(0, 700);
    const res = processNcLines(lines, M3, {});
    const shapes = shapeMap();
    const prog = buildSimProgram(res, shapes);
    expect(prog.seg.count).toBe(g.segments);
    expect(prog.toolNos).toEqual(g.tool_nos);
    const store = new HolderSpecStore(JSON.stringify(g.store));
    const holders = prog.toolNos.map((no) => { const f = store.resolve(shapes.get(no)!.HOLDER, shapes.get(no)!.SO); return f.ok ? f.solids : null; });
    expect(holders).toEqual(g.holders);
    const out = runCheck(prog.seg, prog.tools, holders, toolpathBounds(res, 2)!, g.options, g.resolution);
    const key = ({ depth: _d, ...rest }: CollisionGroup) => rest;
    expect(out.map(key)).toEqual((g.groups as CollisionGroup[]).map(key));
    out.forEach((o, i) => expect(Math.abs(o.depth - g.groups[i].depth)).toBeLessThanOrEqual(1e-3));
  });
});

const BOUNDS: Bounds = { X: [-50, 50], Y: [-30, 30], Z: [-30, 0] };
const FLAT = toolShapeFromValues({ type: 'FLAT E/M', D: 10, FL: 20, R: null, SIG: null, PL: null, SO: 25 });
type Move = [a: number[], b: number[], rapid?: boolean];
function segments(moves: Move[]): SimSegments {
  const n = moves.length;
  return {
    count: n, p0: Float64Array.from(moves.flatMap((m) => m[0])), p1: Float64Array.from(moves.flatMap((m) => m[1])),
    seq1: Int32Array.from(moves.map((_, i) => i + 1)), slot: new Int16Array(n), src: Int32Array.from(moves.map((_, i) => i)),
    rapid: Uint8Array.from(moves.map((m) => (m[2] ? 1 : 0))), color: new Int16Array(n),
  } as unknown as SimSegments;
}
const holder = (so: number) => [[20, so, so + 80] as [number, number, number]];

describe('경계값', () => {
  const run = (z: number, so: number, options = {}) =>
    runCheck(segments([[[-60, 0, z], [60, 0, z]]]), [FLAT], [holder(so)], BOUNDS, { ...DEFAULT_OPTIONS, clearance: 0, ...options }, 0.5);
  it('홀더가 0.1mm 들어가면 잡고 0.1mm 뜨면 잡지 않는다', () => {
    const hit = run(-20.1, 20);
    expect(hit.map((g) => [g.kind, g.hit])).toEqual([['holder', true]]);
    expect(hit[0]!.depth).toBeCloseTo(0.1, 3);
    expect(run(-19.9, 20)).toEqual([]);
  });
  it('여유 부족은 따로 표시하고 재생을 멈추지 않는다', () => {
    const near = run(-19.8, 20, { clearance: 0.5 });
    expect(near.map((g) => [g.kind, g.hit, g.hit_seq])).toEqual([['holder', false, null]]);
    expect(nextStop(near, -1, 99)).toBeNull();
  });
  it('바이스 조 윗면', () => {
    const vise = (z: number) => runCheck(segments([[[-40, 34, z], [40, 34, z]]]), [FLAT], [null], BOUNDS,
      { ...DEFAULT_OPTIONS, holder: false, rapid: false, vise: true, clearance: 0 }, 0.5);
    expect(vise(-22.1).map((g) => g.kind)).toEqual(['vise_tool']);
    expect(vise(-21.9)).toEqual([]);
  });
  it('급속이 소재를 깎으면 깊이를 잰다', () => {
    const out = runCheck(segments([[[-60, 0, -2], [60, 0, -2], true]]), [FLAT], [null], BOUNDS, DEFAULT_OPTIONS, 0.5);
    expect(out.map((g) => [g.kind, +g.depth.toFixed(3)])).toEqual([['rapid', 2]]);
  });
  it('nextStop 은 (from, to] 에서 처음 닿는 곳', () => {
    const g = (hit_seq: number | null) => ({ hit_seq }) as CollisionGroup;
    expect(nextStop([g(9), g(null), g(5)], 5, 9)).toBe(9);
    expect(nextStop([g(9), g(5)], 4, 20)).toBe(5);
  });
  it('깨진 옵션은 기본값', () => {
    expect(cleanOptions({ clearance: -1, vise_axis: 'Q', holder: 'false', vise_grip: 'x' })).toEqual({ ...DEFAULT_OPTIONS, holder: false });
  });
});

describe('홀더 사양', () => {
  it('이름 해석과 단 쌓기', () => {
    expect(parseHolderName('bt40- sk16-120')).toEqual({ key: 'BT40-SK16-120', taper: 'BT40', chuck: 'SK16', gauge: 120 });
    expect(buildHolder([[40, 35], [44, null]], 120, [63, 27])).toEqual([[20, 0, 35], [22, 35, 93], [31.5, 93, 120]]);
    expect(() => buildHolder([[40, 95], [44, null]], 120, [63, 27])).toThrow('깁니다');
  });
  it('저장 → 다시 읽기 → 가져오기', () => {
    const a = new HolderSpecStore();
    a.setSpec('chuck', 'sk16', [[40, 35], [44, null]]);
    a.setFlange('BT40', 64, 27);
    const b = new HolderSpecStore(JSON.stringify(a.toJson()));
    expect(b.toJson()).toEqual(a.toJson());
    expect(b.resolve('BT40-SK16-90', 30).ok).toBe(true);
    b.setSpec('holder', 'BT40-SK16-90', [[50, null]]);
    expect(b.resolve('BT40-SK16-90', 30).solids[0]).toEqual([25, 30, 93]);
    a.merge(b);
    expect(a.savedSpecs().map((s) => s.key)).toEqual(['SK16', 'BT40-SK16-90']);
    expect(new HolderSpecStore('{깨짐').savedSpecs()).toEqual([]);
  });
  it('NC 주석의 홀더 이름·SO 가 공구값으로 온다', () => {
    const rows = parseProgram('%\nO1\nN1 (#1: Tool Change)\n( T1 // D10 F.EM [SO 25.0] // T1 BT40-SK16-120 )\nM06 T1\nG90 G00 X0. Y0.\nM30\n%');
    const v = toolShapeMapFromRows(rows as unknown as Record<string, unknown>[]).get('T01')!;
    expect([v.HOLDER, v.SO]).toEqual(['BT40-SK16-120', 25]);
  });
  it('공구 모양에 홀더를 붙여 그린다', () => {
    const prof = toolProfile(FLAT!, [[20, 25, 60], [22, 60, 118]]);
    expect(prof.slice(-5)).toEqual([[20, 25], [20, 60], [22, 60], [22, 118], [0, 118]]);
  });
});
