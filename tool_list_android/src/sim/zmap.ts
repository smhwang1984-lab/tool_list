// Z-map 소재 — 원본 nc_sim.py ZMapStock (3축, 공구 축 = +Z). numpy 경로와 같은 산식·같은 순서.
import type { Bounds } from './stock';
import { PROFILE_CONE, PROFILE_CORNER, PROFILE_FLAT, type ProfileParams, type ToolShape } from './toolShape';

// 경사 이동을 조각으로 나누는 것은 형상 매개변수를 모르는 공구(profileParams() = null)뿐이다(원본 v2.9.4).
export const SUB_Z = 0.25;
export const MAX_SUB = 400;
export const SIM_CHUNK_SEGMENTS = 2000;

/** 코너 R 공구 최저점 이분법 횟수 — 원본 nc_sim.CORNER_ITER */
const CORNER_ITER = 24;

/**
 * 경사 이동에서 칸의 최저점이 수선의 발에서 내리막 쪽으로 얼마나(mm) 떨어져 있나 — 원본 nc_sim._low_offset_numpy 와 같은 식.
 * m = |dz|/수평 길이, dp2 = 칸-직선 거리의 제곱.
 */
function lowOffset(params: ProfileParams, m: number, dp2: number, r2: number): number {
  const [kind, a, b] = params;
  if (kind === PROFILE_FLAT) return Infinity; // 닿는 구간의 낮은 끝
  if (kind === PROFILE_CORNER) {
    if (a <= 1e-9) return m * Math.sqrt(Math.max(b * b - dp2, 0) / (1 + m * m)); // 볼
    let lo = Math.sqrt(Math.max(a * a - dp2, 0)); // 평평한 바닥 안에서는 계속 내려간다
    let hi = Math.sqrt(Math.max(r2 - dp2, 0));
    for (let i = 0; i < CORNER_ITER; i++) {
      const u = 0.5 * (lo + hi);
      const d = Math.sqrt(dp2 + u * u);
      const w = d - a;
      const den = b * b - w * w;
      if (den <= 0 || (w > 0 && w * u >= m * d * Math.sqrt(den))) hi = u;
      else lo = u;
    }
    return 0.5 * (lo + hi);
  }
  const flat = kind === PROFILE_CONE ? 0 : a;
  const slope = kind === PROFILE_CONE ? a : b;
  if (slope <= m) return Infinity;
  return Math.max(m * Math.sqrt(dp2 / (slope * slope - m * m)), Math.sqrt(Math.max(flat * flat - dp2, 0)));
}

export interface SimSegments {
  count: number;
  p0: Float64Array; // count*3
  p1: Float64Array;
  seq1: Int32Array;
  src: Int32Array;
  rapid: Uint8Array;
  slot: Int32Array;
  color: Int16Array;
}

export class ZMapStock {
  readonly resolution: number;
  readonly x0: number;
  readonly y0: number;
  readonly nx: number;
  readonly ny: number;
  readonly zlo: number;
  readonly ztop: number;
  heights: Float32Array;
  colorIds: Int16Array;
  rapidWarnings: { src: number | null; seq: number | null }[] = [];

  /** allocate=false: 높이·색 배열을 만들지 않는다(GPU 소재가 필요할 때만 읽어 채운다) */
  constructor(bounds: Bounds, resolution: number, allocate = true) {
    this.resolution = resolution;
    this.x0 = bounds.X[0];
    this.y0 = bounds.Y[0];
    this.nx = Math.max(2, Math.round((bounds.X[1] - bounds.X[0]) / resolution) + 1);
    this.ny = Math.max(2, Math.round((bounds.Y[1] - bounds.Y[0]) / resolution) + 1);
    this.zlo = bounds.Z[0];
    this.ztop = bounds.Z[1];
    const n = allocate ? this.nx * this.ny : 0;
    this.heights = new Float32Array(n).fill(Math.fround(this.ztop));
    this.colorIds = new Int16Array(n).fill(-1);
  }

  gridX(i: number): number { return this.x0 + i * this.resolution; }
  gridY(j: number): number { return this.y0 + j * this.resolution; }
  cellCount(): number { return this.nx * this.ny; }

  anyCut(): boolean {
    const lim = this.ztop - 1e-6;
    for (let i = 0; i < this.heights.length; i++) if (this.heights[i]! < lim) return true;
    return false;
  }

  reset(): void {
    this.heights.fill(Math.fround(this.ztop));
    this.colorIds.fill(-1);
    this.rapidWarnings = [];
  }

  snapshot(): { h: Float32Array; c: Int16Array } {
    return { h: this.heights.slice(), c: this.colorIds.slice() };
  }

  restore(s: { h: Float32Array; c: Int16Array }): void {
    this.heights.set(s.h);
    this.colorIds.set(s.c);
  }

  /** 수평 선분 (ax,ay)->(bx,by) 를 팁 높이 z 로 훑는다. 깎인 칸이 있으면 true. */
  private stamp(
    ax: number, ay: number, bx: number, by: number, z: number,
    lut: Float64Array, radius: number, invStep: number, color: number, zlo32: number,
  ): boolean {
    const res = this.resolution;
    const dx = bx - ax;
    const dy = by - ay;
    const len2 = dx * dx + dy * dy;
    const r2 = radius * radius + 1e-9;
    const ix0 = Math.max(Math.floor((Math.min(ax, bx) - radius - this.x0) / res), 0);
    const ix1 = Math.min(Math.ceil((Math.max(ax, bx) + radius - this.x0) / res), this.nx - 1);
    const iy0 = Math.max(Math.floor((Math.min(ay, by) - radius - this.y0) / res), 0);
    const iy1 = Math.min(Math.ceil((Math.max(ay, by) + radius - this.y0) / res), this.ny - 1);
    if (ix0 > ix1 || iy0 > iy1) return false;
    const nx = this.nx;
    const last = lut.length - 2;
    let any = false;
    for (let iy = iy0; iy <= iy1; iy++) {
      const py = this.y0 + iy * res - ay;
      const row = iy * nx;
      for (let ix = ix0; ix <= ix1; ix++) {
        const px = this.x0 + ix * res - ax;
        let qx = px;
        let qy = py;
        if (len2 > 0) {
          let t = (px * dx + py * dy) / len2;
          t = t < 0 ? 0 : t > 1 ? 1 : t;
          qx = px - t * dx;
          qy = py - t * dy;
        }
        const d2 = qx * qx + qy * qy;
        if (!(d2 <= r2)) continue;
        const pos = Math.sqrt(d2) * invStep;
        let k = Math.trunc(pos);
        if (k > last) k = last;
        const frac = pos - k;
        const h = lut[k]! * (1 - frac) + lut[k + 1]! * frac;
        let nv = Math.fround(z + h);
        if (nv < zlo32) nv = zlo32;
        const idx = row + ix;
        if (nv < this.heights[idx]!) {
          this.heights[idx] = nv;
          this.colorIds[idx] = color;
          any = true;
        }
      }
    }
    return any;
  }

  /** 경사 선분(Z와 XY가 함께 변함)을 칸마다 정확히 훑는다 — 원본 nc_sim._stamp_sloped_numpy. 깎인 칸이 있으면 true. */
  private stampSloped(
    ax: number, ay: number, az: number, bx: number, by: number, bz: number,
    lut: Float64Array, radius: number, invStep: number, params: ProfileParams, color: number, zlo32: number,
  ): boolean {
    const res = this.resolution;
    const dx = bx - ax, dy = by - ay, dz = bz - az;
    const len2 = dx * dx + dy * dy;
    const length = Math.sqrt(len2);
    const m = Math.abs(dz) / length;
    const down = dz < 0 ? 1 : -1;
    const r2 = radius * radius + 1e-9;
    const ix0 = Math.max(Math.floor((Math.min(ax, bx) - radius - this.x0) / res), 0);
    const ix1 = Math.min(Math.ceil((Math.max(ax, bx) + radius - this.x0) / res), this.nx - 1);
    const iy0 = Math.max(Math.floor((Math.min(ay, by) - radius - this.y0) / res), 0);
    const iy1 = Math.min(Math.ceil((Math.max(ay, by) + radius - this.y0) / res), this.ny - 1);
    const last = lut.length - 2;
    let any = false;
    for (let iy = iy0; iy <= iy1; iy++) {
      const py = this.y0 + iy * res - ay;
      const row = iy * this.nx;
      for (let ix = ix0; ix <= ix1; ix++) {
        const px = this.x0 + ix * res - ax;
        const foot = (px * dx + py * dy) / len2;
        const fx = px - foot * dx;
        const fy = py - foot * dy;
        const dp2 = fx * fx + fy * fy;
        if (!(dp2 <= r2)) continue;
        const half = Math.sqrt(r2 - dp2) / length; // 공구 안에 드는 t 구간 = foot ± half
        const lo = Math.max(foot - half, 0);
        const hi = Math.min(foot + half, 1);
        if (lo > hi) continue;
        const idx = row + ix;
        // 이 칸에서 나올 수 있는 가장 낮은 값(팁 높이)이 이미 깎인 높이 이상이면 볼 것이 없다
        if (az + dz * (dz < 0 ? hi : lo) >= this.heights[idx]!) continue;
        const t = Math.min(Math.max(foot + (down * lowOffset(params, m, dp2, r2)) / length, lo), hi);
        const qx = px - t * dx;
        const qy = py - t * dy;
        const pos = Math.sqrt(qx * qx + qy * qy) * invStep;
        const k = Math.min(Math.trunc(pos), last);
        const frac = pos - k;
        let nv = Math.fround(az + dz * t + lut[k]! * (1 - frac) + lut[k + 1]! * frac);
        if (nv < zlo32) nv = zlo32;
        if (nv < this.heights[idx]!) {
          this.heights[idx] = nv;
          this.colorIds[idx] = color;
          any = true;
        }
      }
    }
    return any;
  }

  /** seg[from, to) 를 순서대로 깎는다. */
  cutRange(seg: SimSegments, tools: readonly (ToolShape | null)[], from: number, to: number): void {
    const res = this.resolution;
    const ztop = this.ztop;
    const zlo32 = Math.fround(this.zlo);
    for (let m = from; m < to; m++) {
      const t = seg.slot[m]!;
      const tool = t >= 0 ? tools[t] ?? null : null;
      if (!tool) continue;
      const ax = seg.p0[m * 3]!, ay = seg.p0[m * 3 + 1]!, az = seg.p0[m * 3 + 2]!;
      const bx = seg.p1[m * 3]!, by = seg.p1[m * 3 + 1]!, bz = seg.p1[m * 3 + 2]!;
      if (Math.min(az, bz) >= ztop) continue;
      const dx = bx - ax, dy = by - ay, dz = bz - az;
      const sloped = dz !== 0 && dx * dx + dy * dy >= 1e-18;
      const params = sloped ? tool.profileParams() : null;
      // 조각 나누기는 형상을 모르는 공구의 경사 이동에만 쓴다(수직 이동은 낮은 끝점 한 번이면 된다)
      const nSub = !sloped ? 1 : Math.min(Math.max(1, Math.ceil(Math.abs(dz) / (res * SUB_Z))), MAX_SUB);
      const { lut, invStep } = tool.radialLut(res);
      const color = seg.color[m]!;
      let anyLow = false;
      if (params) anyLow = this.stampSloped(ax, ay, az, bx, by, bz, lut, tool.radius, invStep, params, color, zlo32);
      else for (let k = 0; k < nSub; k++) {
        const ta = k / nSub, tb = (k + 1) / nSub;
        const z = Math.min(az + dz * ta, az + dz * tb);
        if (z >= ztop) continue;
        if (this.stamp(ax + dx * ta, ay + dy * ta, ax + dx * tb, ay + dy * tb, z, lut, tool.radius, invStep, color, zlo32)) anyLow = true;
      }
      if (anyLow && seg.rapid[m]) this.rapidWarnings.push({ src: seg.src[m]! >= 0 ? seg.src[m]! : null, seq: seg.seq1[m]! });
    }
  }
}
