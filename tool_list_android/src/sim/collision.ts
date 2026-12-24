// 밀링 충돌 검사 — 원본 nc_collision.py / nc_collision_numba.py (v2.9.6). 식·상수·묶는 규칙이 같아야 한다.
//   홀더와 소재: 실행 순서대로 Z-map 을 깎으며 그 순간 남은 소재보다 홀더 아랫면이 낮아지는지 본다.
//   급속과 소재: G00 이 깎은 깊이.  공구·홀더와 바이스: 조(jaw) 상자와 이동 선분의 거리를 식으로 구한다.
// 3축(공구 축 = +Z) 전용. 화면에 보이는 소재 엔진과 별개로 돈다.
import type { Solid } from '../core/holderSpec';
import type { Bounds } from './stock';
import { autoResolution } from './stock';
import type { ToolShape } from './toolShape';
import { ZMapStock, type SimSegments } from './zmap';

export const EPS = 0.01;
export const GROUP_GAP = 5;
export const TOOL_STEPS = 64;
export const TARGET_CELLS = 1_000_000;
const CHUNK = 500;
const BLOCK = 16;

export const KINDS = ['holder', 'rapid', 'vise_tool', 'vise_holder'] as const;
export type CollisionKind = (typeof KINDS)[number];
export const KIND_LABELS: Record<CollisionKind, string> = {
  holder: '홀더와 소재', rapid: '급속과 소재', vise_tool: '공구와 바이스', vise_holder: '홀더와 바이스',
};

export interface CollisionOptions {
  holder: boolean; vise: boolean; rapid: boolean; stop: boolean; clearance: number;
  vise_axis: 'X' | 'Y'; vise_grip: number; vise_width: number; vise_thick: number;
}
export const DEFAULT_OPTIONS: Readonly<CollisionOptions> = {
  holder: true, vise: false, rapid: true, stop: true, clearance: 0.5,
  vise_axis: 'Y', vise_grip: 8, vise_width: 150, vise_thick: 40,
};

export function cleanOptions(raw: unknown): CollisionOptions {
  const src = (raw && typeof raw === 'object' ? raw : {}) as Record<string, unknown>;
  const flag = (k: 'holder' | 'vise' | 'rapid' | 'stop'): boolean =>
    !(k in src) ? DEFAULT_OPTIONS[k] : typeof src[k] === 'boolean' ? (src[k] as boolean) : ['true', '1'].includes(String(src[k]).toLowerCase());
  const num = (k: 'clearance' | 'vise_grip' | 'vise_width' | 'vise_thick'): number => {
    const v = src[k];
    const n = typeof v === 'number' || (typeof v === 'string' && v.trim()) ? Number(v) : NaN;
    return Number.isFinite(n) && n >= 0 ? n : DEFAULT_OPTIONS[k];
  };
  return {
    holder: flag('holder'), vise: flag('vise'), rapid: flag('rapid'), stop: flag('stop'), clearance: num('clearance'),
    vise_axis: src.vise_axis === 'X' || src.vise_axis === 'Y' ? src.vise_axis : DEFAULT_OPTIONS.vise_axis,
    vise_grip: num('vise_grip'), vise_width: num('vise_width'), vise_thick: num('vise_thick'),
  };
}
export const optionsActive = (o: CollisionOptions): boolean => o.holder || o.vise || o.rapid;

export interface CollisionGroup {
  kind: CollisionKind; slot: number; seq: number; line: number; last_seq: number; last_line: number;
  /** false 면 닿지는 않았고 여유 거리만 모자란다 */
  hit: boolean; hit_seq: number | null; depth: number;
}

type Face = readonly [radius: number, zb: number];
type Box = readonly [x0: number, x1: number, y0: number, y1: number, top: number];

/** 걸릴 수 있는 아랫면만 — 아래 원통보다 좁은 단은 가려진다 */
export function undersides(solids: readonly Solid[]): Face[] {
  const out: Face[] = [];
  let widest = 0;
  for (const [r, bottom] of [...solids].sort((a, b) => a[1] - b[1])) if (r > widest) { out.push([r, bottom]); widest = r; }
  return out;
}

/** 공구 날 형상을 원판으로 나눈 것(바이스 검사용) */
export function toolUndersides(shape: ToolShape): Face[] {
  const out: Face[] = [];
  for (let k = 0; k <= TOOL_STEPS; k++) {
    const r = (shape.radius * k) / TOOL_STEPS;
    const h = shape.heightAt(Math.min(r, shape.radius));
    if (out.length && Math.abs(out[out.length - 1]![1] - h) < 1e-12) out[out.length - 1] = [r, h];
    else out.push([r, h]);
  }
  return out;
}

export function viseBoxes(bounds: Bounds, o: CollisionOptions): Box[] {
  const top = bounds.Z[0] + o.vise_grip;
  const alongX = o.vise_axis === 'X';
  const [lo, hi] = alongX ? bounds.X : bounds.Y;
  const cross = alongX ? bounds.Y : bounds.X;
  const mid = (cross[0] + cross[1]) / 2;
  const half = o.vise_width / 2;
  if (o.vise_thick <= 0 || half <= 0) return [];
  return ([[lo - o.vise_thick, lo], [hi, hi + o.vise_thick]] as const).map(([a, b]) =>
    (alongX ? [a, b, mid - half, mid + half, top] : [mid - half, mid + half, a, b, top]) as Box);
}

/** 선분이 지나는 동안 (반경, 높이 zb) 아랫면이 소재 안으로 들어간 최대 깊이. bmax = BLOCK 묶음마다의 최고 높이(건너뛰기용) */
function under(
  s: ZMapStock, bmax: Float64Array, bnx: number, ax: number, ay: number, az: number, bx: number, by: number, bz: number,
  radius: number, zb: number, toolRadius: number, start: number,
): number {
  let best = start;
  const { resolution: res, x0, y0, nx, ny, heights } = s;
  const dx = bx - ax, dy = by - ay, dz = bz - az;
  const floorZ = Math.min(az, bz) + zb;
  const ix0 = Math.max(Math.floor((Math.min(ax, bx) - radius - x0) / res), 0);
  const ix1 = Math.min(Math.ceil((Math.max(ax, bx) + radius - x0) / res), nx - 1);
  const iy0 = Math.max(Math.floor((Math.min(ay, by) - radius - y0) / res), 0);
  const iy1 = Math.min(Math.ceil((Math.max(ay, by) + radius - y0) / res), ny - 1);
  if (ix0 > ix1 || iy0 > iy1) return best;
  const r2 = radius * radius + 1e-9;
  const t2 = toolRadius * toolRadius + 1e-9;
  const len2 = dx * dx + dy * dy;
  const still = len2 < 1e-18;
  for (let jb = Math.floor(iy0 / BLOCK); jb <= Math.floor(iy1 / BLOCK); jb++) {
    for (let ib = Math.floor(ix0 / BLOCK); ib <= Math.floor(ix1 / BLOCK); ib++) {
      const high = bmax[jb * bnx + ib]!;
      if (high - floorZ <= best || high <= floorZ) continue;
      const j1 = Math.min(jb * BLOCK + BLOCK, ny), i1 = Math.min(ib * BLOCK + BLOCK, nx);
      let top = -Infinity;
      for (let yy = jb * BLOCK; yy < j1; yy++) {
        const py = y0 + yy * res - ay;
        for (let xx = ib * BLOCK; xx < i1; xx++) {
          const h = heights[yy * nx + xx]!;
          if (h > top) top = h;
          if (h - floorZ <= best || h <= floorZ) continue;
          if (xx < ix0 || xx > ix1 || yy < iy0 || yy > iy1) continue;
          const px = x0 + xx * res - ax;
          let low: number;
          if (still) {
            const d2 = px * px + py * py;
            if (d2 > r2 || d2 <= t2) continue;
            low = Math.min(az, bz);
          } else {
            const foot = (px * dx + py * dy) / len2;
            const qx = px - foot * dx, qy = py - foot * dy;
            const d2 = qx * qx + qy * qy;
            if (d2 > r2) continue;
            const half = Math.sqrt((r2 - d2) / len2);
            const lo = Math.max(foot - half, 0);
            let hi = Math.min(foot + half, 1);
            if (d2 <= t2) {
              // 같은 이동에서 공구가 먼저 깎는 칸: 공구가 닿기 전까지만 본다
              const th = Math.sqrt((t2 - d2) / len2);
              if (foot + th >= 0 && foot - th <= 1) {
                if (foot - th <= 0) continue;
                hi = Math.min(hi, foot - th);
              }
            }
            if (lo > hi) continue;
            low = az + dz * (dz < 0 ? hi : lo);
          }
          const pen = h - (low + zb);
          if (pen > best) best = pen;
        }
      }
      bmax[jb * bnx + ib] = top;
    }
  }
  return best;
}

/** 선분이 부풀린 상자(반경 r)에 걸치는 동안 아랫면이 상자 윗면 아래로 내려간 최대 깊이 */
function boxDepth(ax: number, ay: number, az: number, bx: number, by: number, bz: number, box: Box, r: number, zb: number): number {
  const [x0, x1, y0, y1, top] = box;
  const dx = bx - ax, dy = by - ay, dz = bz - az;
  let lo = 2, hi = -1;
  const add = (a: number, b: number): void => { if (a <= b) { lo = Math.min(lo, a); hi = Math.max(hi, b); } };
  const rect = (rx0: number, rx1: number, ry0: number, ry1: number): void => {
    let a = 0, b = 1;
    for (const [p, d, q0, q1] of [[ax, dx, rx0, rx1], [ay, dy, ry0, ry1]] as const) {
      if (Math.abs(d) < 1e-12) { if (!(p >= q0 && p <= q1)) return; continue; }
      const t0 = (q0 - p) / d, t1 = (q1 - p) / d;
      a = Math.max(a, Math.min(t0, t1));
      b = Math.min(b, Math.max(t0, t1));
    }
    add(a, b);
  };
  rect(x0 - r, x1 + r, y0, y1);
  rect(x0, x1, y0 - r, y1 + r);
  const len2 = dx * dx + dy * dy;
  const still = len2 < 1e-18;
  for (const cx of [x0, x1]) for (const cy of [y0, y1]) {
    const px = cx - ax, py = cy - ay;
    const foot = still ? 0 : (px * dx + py * dy) / len2;
    const qx = px - foot * dx, qy = py - foot * dy;
    const rest = r * r - (qx * qx + qy * qy);
    if (rest < 0) continue;
    if (still) add(0, 1);
    else { const half = Math.sqrt(rest / len2); add(Math.max(foot - half, 0), Math.min(foot + half, 1)); }
  }
  if (lo > hi) return -Infinity;
  return top - (az + dz * (dz < 0 ? hi : lo) + zb);
}

function scanVise(seg: SimSegments, boxes: readonly Box[], discsOfSlot: readonly (readonly Face[] | null)[], clearance: number): [Float64Array, Float64Array] {
  const depth = new Float64Array(seg.count).fill(-Infinity);
  const near = new Float64Array(seg.count).fill(-Infinity);
  if (!boxes.length) return [depth, near];
  const lowest = discsOfSlot.map((d) => (d?.length ? Math.min(...d.map((f) => f[1])) : Infinity));
  const top = boxes[0]![4];
  const { p0, p1 } = seg;
  for (let m = 0; m < seg.count; m++) {
    const s = seg.slot[m]!;
    const o = m * 3;
    if (!(Math.min(p0[o + 2]!, p1[o + 2]!) + lowest[s]! - clearance < top)) continue;
    for (const box of boxes) for (const [r, zb] of discsOfSlot[s]!) {
      depth[m] = Math.max(depth[m]!, boxDepth(p0[o]!, p0[o + 1]!, p0[o + 2]!, p1[o]!, p1[o + 1]!, p1[o + 2]!, box, r, zb));
      near[m] = Math.max(near[m]!, boxDepth(p0[o]!, p0[o + 1]!, p0[o + 2]!, p1[o]!, p1[o + 1]!, p1[o + 2]!, box, r + clearance, zb - clearance));
    }
  }
  return [depth, near];
}

/** 선분별 깊이 → 이어진 줄끼리 묶은 충돌 목록 */
export function groupHits(kind: CollisionKind, seg: Pick<SimSegments, 'count' | 'seq1' | 'slot' | 'src'>, depth: Float64Array, near: Float64Array | null): CollisionGroup[] {
  const groups: CollisionGroup[] = [];
  const open = new Map<number, CollisionGroup>();
  for (let m = 0; m < seg.count; m++) {
    const hit = depth[m]! > EPS;
    if (!hit && !(near && near[m]! > EPS)) continue;
    const seq = seg.seq1[m]!, slot = seg.slot[m]!, line = seg.src[m]!;
    let g = open.get(slot);
    if (!g || seq - g.last_seq > GROUP_GAP) {
      g = { kind, slot, seq, line, last_seq: seq, last_line: line, hit: false, hit_seq: null, depth: 0 };
      open.set(slot, g);
      groups.push(g);
    }
    g.last_seq = seq;
    g.last_line = line;
    if (hit) {
      if (!g.hit) { g.hit = true; g.hit_seq = seq; g.line = line; }
      g.depth = Math.max(g.depth, depth[m]!);
    }
  }
  return groups;
}

/** 프로그램 전체 검사. holders = 슬롯별 원통 목록(없으면 그 홀더는 검사하지 않음). progress(끝낸 선분, 전체) */
export function runCheck(
  seg: SimSegments, tools: readonly (ToolShape | null)[], holders: readonly (readonly Solid[] | null)[], bounds: Bounds,
  rawOptions: unknown, resolution: number | null = null, progress?: (done: number, total: number) => void,
): CollisionGroup[] {
  const o = cleanOptions(rawOptions);
  const c = o.clearance;
  const faces = holders.map((h) => (h?.length ? undersides(h) : null));
  const groups: CollisionGroup[] = [];
  const n = seg.count;
  if (o.holder || o.rapid) {
    const s = new ZMapStock(bounds, resolution ?? autoResolution(bounds, TARGET_CELLS));
    const bnx = Math.ceil(s.nx / BLOCK);
    const bmax = new Float64Array(bnx * Math.ceil(s.ny / BLOCK)).fill(Math.fround(s.ztop));
    const depth = new Float64Array(n).fill(-Infinity);
    const near = new Float64Array(n).fill(-Infinity);
    const rapidDepth = new Float64Array(n);
    const { p0, p1 } = seg;
    const res = s.resolution;
    for (let m = 0; m < n; m++) {
      if (progress && m % CHUNK === 0) progress(m, n);
      const slot = seg.slot[m]!;
      const tool = slot >= 0 ? tools[slot] ?? null : null;
      if (!tool) continue;
      const k = m * 3;
      const ax = p0[k]!, ay = p0[k + 1]!, az = p0[k + 2]!, bx = p1[k]!, by = p1[k + 1]!, bz = p1[k + 2]!;
      const zmin = Math.min(az, bz);
      if (o.holder) for (const [r, zb] of faces[slot] ?? []) {
        if (zmin + zb - c >= s.ztop) continue;
        near[m] = under(s, bmax, bnx, ax, ay, az, bx, by, bz, r + c, zb - c, tool.radius, near[m]!);
        if (near[m]! > 0 && zmin + zb < s.ztop) depth[m] = under(s, bmax, bnx, ax, ay, az, bx, by, bz, r, zb, tool.radius, depth[m]!);
      }
      if (zmin >= s.ztop) continue;
      if (!seg.rapid[m]) { s.cutRange(seg, tools, m, m + 1); continue; }
      const r = tool.radius;
      const ix0 = Math.max(Math.floor((Math.min(ax, bx) - r - s.x0) / res), 0);
      const ix1 = Math.min(Math.ceil((Math.max(ax, bx) + r - s.x0) / res), s.nx - 1);
      const iy0 = Math.max(Math.floor((Math.min(ay, by) - r - s.y0) / res), 0);
      const iy1 = Math.min(Math.ceil((Math.max(ay, by) + r - s.y0) / res), s.ny - 1);
      if (ix0 > ix1 || iy0 > iy1) continue;
      const w = ix1 - ix0 + 1;
      const before = new Float32Array(w * (iy1 - iy0 + 1));
      for (let yy = iy0; yy <= iy1; yy++) before.set(s.heights.subarray(yy * s.nx + ix0, yy * s.nx + ix1 + 1), (yy - iy0) * w);
      s.cutRange(seg, tools, m, m + 1);
      let deepest = 0;
      for (let yy = iy0; yy <= iy1; yy++) for (let xx = ix0; xx <= ix1; xx++) {
        const drop = before[(yy - iy0) * w + xx - ix0]! - s.heights[yy * s.nx + xx]!;
        if (drop > deepest) deepest = drop;
      }
      rapidDepth[m] = deepest;
    }
    if (o.holder) groups.push(...groupHits('holder', seg, depth, near));
    if (o.rapid) groups.push(...groupHits('rapid', seg, rapidDepth, null));
  }
  if (o.vise) {
    const boxes = viseBoxes(bounds, o);
    groups.push(...groupHits('vise_tool', seg, ...scanVise(seg, boxes, tools.map((t) => (t ? toolUndersides(t) : null)), c)));
    groups.push(...groupHits('vise_holder', seg, ...scanVise(seg, boxes, faces, c)));
  }
  progress?.(n, n);
  const at = (g: CollisionGroup): number => g.hit_seq ?? g.seq;
  return groups.sort((a, b) => at(a) - at(b) || KINDS.indexOf(a.kind) - KINDS.indexOf(b.kind) || a.slot - b.slot);
}

/** (from, to] 안에서 처음 닿는 충돌의 seq. 여유만 모자란 곳에서는 멈추지 않는다. */
export function nextStop(groups: readonly CollisionGroup[], from: number, to: number): number | null {
  let best: number | null = null;
  for (const g of groups) if (g.hit_seq !== null && g.hit_seq > from && g.hit_seq <= to && (best === null || g.hit_seq < best)) best = g.hit_seq;
  return best;
}
