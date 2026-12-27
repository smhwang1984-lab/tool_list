// 초고정밀(솔리드)을 고르면 기본 엔진 형상을 먼저 보이고, 다 깎으면 솔리드로 바꾼다(v2.4.1)
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import * as THREE from 'three';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { ToolGeometry } from '../src/core/latheInsertSpec';
import { processNcLines } from '../src/core/toolpath';
import { buildLatheProgram } from '../src/sim/latheSegments';
import { LatheMeshStock } from '../src/sim/latheMeshStock';
import { SimEngine } from '../src/sim/simEngine';
import { LatheStockSpec } from '../src/sim/latheStock';
import { createSimLayer, type SimProgress } from '../src/viewer/simLayer';

const lines = readFileSync(join(__dirname, 'fixtures', 'O4811.nc')).toString('latin1').split(/\r\n|\r|\n/);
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
const geometry = fakeGeometry();
const wait = (ms: number): Promise<void> => new Promise((r) => setTimeout(r, ms));
const until = async (ok: () => boolean, ms = 30_000): Promise<void> => {
  const t = performance.now();
  while (!ok()) { if (performance.now() - t > ms) throw new Error('시간 초과'); await wait(5); }
};
function layer(onProgress: SimProgress = () => {}, parts?: number): { sim: ReturnType<typeof createSimLayer>; tris: () => number; end: number } {
  const res = processNcLines(lines, 'CNC 선반 (턴밀 포함)', {});
  const parent = new THREE.Group();
  const sim = createSimLayer(parent, () => {}, onProgress, null, parts);
  sim.setLive(true);
  sim.setProgram(buildLatheProgram(res, geometry), { kind: 'lathe', res, geometry });
  sim.setStock(new LatheStockSpec(60, 80, 5).bounds(), { mesh: 0.005 }, true);
  const tris = (): number => {
    const g = parent.children[0]!, m = g.children.find((o) => (o as THREE.Mesh).isMesh) as THREE.Mesh | undefined;
    return g.visible && m ? m.geometry.getIndex()!.count / 3 : 0;
  };
  return { sim, tris, end: res.seq_to_line.length };
}

describe('초고정밀 미리 보기', () => {
  afterEach(() => { vi.restoreAllMocks(); });

  // 이 파일의 첫 시험이라 솔리드 라이브러리를 아직 불러오지 않았다 — 휴대폰에서 처음 [적용]할 때와 같다
  it('라이브러리를 불러오는 중에 요청해도 진행률이 오르고, 끝나면 사라진다', async () => {
    const seen: [boolean, number][] = [];
    const { sim, end } = layer((busy, pct) => seen.push([busy, pct]), 3);
    sim.setTarget(end, true);
    await until(() => !sim.status().busy);
    expect(seen.some(([busy, pct]) => busy && pct > 0.05 && pct < 1)).toBe(true);
    expect(seen.at(-1)![0]).toBe(false);
    sim.dispose();
  }, 60_000);

  it('진행률을 안 보내는 스레드가 있어도 계산이 끝나면 문구가 사라진다', async () => {
    const handle = SimEngine.prototype.handle, engines: SimEngine[] = [];
    vi.spyOn(SimEngine.prototype, 'handle').mockImplementation(function (this: SimEngine, m) {
      if (!engines.includes(this)) engines.push(this);
      handle.call(this, m.t === 'target' && engines.indexOf(this) === 1 ? { ...m, show: false } : m);
    });
    const seen: boolean[] = [];
    const { sim, end } = layer((busy) => seen.push(busy), 3);
    sim.setTarget(end, true);
    await until(() => !sim.status().busy);
    expect(seen).toContain(true);
    expect(seen.at(-1)).toBe(false);
    // 소재를 지우거나 다른 줄로 옮겨도 남지 않는다
    sim.setTarget(10, true);
    sim.setStock(null, null, false);
    expect(seen.at(-1)).toBe(false);
    sim.dispose();
  }, 60_000);

  it('솔리드가 느려도 형상이 바로 보이고 재생이 기다리지 않는다. 끝나면 솔리드로 바뀐다', async () => {
    const cut = LatheMeshStock.prototype.cutRange;
    vi.spyOn(LatheMeshStock.prototype, 'cutRange').mockImplementation(function (this: LatheMeshStock, p, a, b) {
      const t = performance.now() + (b - a) * 8;            // 느린 휴대폰 흉내: 선분당 8ms
      while (performance.now() < t) { /* 기다림 */ }
      cut.call(this, p, a, b);
    });
    const { sim, tris, end } = layer();
    sim.setTarget(end, true);
    await until(() => tris() > 0 && !sim.lagging());
    expect(sim.status().busy).toBe(true);                   // 재생은 이어지지만 솔리드는 아직 계산 중이다
    const preview = tris();
    await until(() => !sim.status().busy);
    await until(() => tris() !== preview, 3000);            // 솔리드로 바뀐다
    expect(sim.status().mesh).toBe(true);
    const stl = await sim.exportStl();
    expect(new DataView(stl!.buffer, stl!.byteOffset).getUint32(80, true)).toBeGreaterThan(100);
    sim.dispose();
  }, 60_000);

  it('솔리드 계산이 실패해도 형상이 보이고 이유가 남는다', async () => {
    vi.spyOn(LatheMeshStock.prototype, 'cutRange').mockImplementation(() => { throw new Error('메모리 부족'); });
    const { sim, tris, end } = layer();
    sim.setTarget(end, true);
    await until(() => sim.status().meshError.includes('메모리 부족'));
    await until(() => tris() > 0 && !sim.lagging());
    sim.dispose();
  }, 60_000);

  it('솔리드 표시 메쉬를 못 만들어도 기본 엔진으로 이어진다', async () => {
    vi.spyOn(LatheMeshStock.prototype, 'buildMesh').mockImplementation(() => { throw new Error('표시 실패'); });
    const { sim, tris, end } = layer();
    sim.setTarget(end, true);
    await until(() => sim.status().meshError.includes('표시 실패'));
    await until(() => tris() > 0 && !sim.status().busy);
    expect(sim.status().mesh).toBe(false);
    sim.dispose();
  }, 60_000);
});
