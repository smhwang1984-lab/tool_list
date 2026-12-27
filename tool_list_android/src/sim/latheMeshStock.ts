// 선반 '초고정밀' 솔리드 소재 — 원본 nc_lathe_mesh.LatheMeshStock (데스크톱 v3.0.0)
//   1) 선삭: 소재 반단면(CrossSection)에서 이동마다 공구 단면이 쓸고 간 볼록 껍질을 뺀다. 3D 계산이 없다.
//   2) 턴밀(M35): 단면을 돌린 솔리드(Z 구간 × 사분면 조각)에서 밀링 솔리드 엔진의 공구 스윕을 뺀다.
//   3) 턴밀 뒤의 선삭: 단면이 달라진 구간만 새 회전체와 겹치는 부분을 남긴다.
// 급속 규칙: 선삭 급속은 경고만, 턴밀 급속은 깎고 경고한다. 식을 바꾸면 데스크톱과 함께 고친다.
// 좌표: 단면 (r, z), 월드 (x, y, z) = (기계 Z, r sin C, r cos C).
// WebAssembly 객체는 GC 가 치우지 않으므로 delete() 로 직접 놓는다(스냅샷이 쥔 것은 남긴다).
import type { CrossSection, Manifold as MManifold, ManifoldToplevel, Mat4 } from 'manifold-3d';
import { DEFAULT_STOCK_COLOR, SIM_EDGE_SEGMENT_LIMIT } from './mesh';
import { boxOf, MESH_CHORD_TOL, MESH_CREASE_DEG, MESH_LIGHT, MESH_MIN_SEGMENTS, MESH_RAPID_EPS, MESH_SHADE_MIN, mergeCollinear, pathTolerance, thinPath, toolProfile, ToolSolid, WHOLE } from './meshStock';
import { LATHE_CAP_COLOR, RAPID_HIT_MIN_AREA, UNCUT, type LatheBounds, type SectionMode } from './latheStock';
import type { LatheProgram } from './latheSegments';
import { convexHull, type LatheTool } from './latheTool';
import type { ToolShape } from './toolShape';

export const LATHE_MAX_SEGMENTS = 1024;
const TURN_FLUSH = 64;
const MILL_FLUSH = 128;
const SLAB_TARGET = 64;
const SLAB_MIN_MM = 4;
const MILL_ROTATE_MAX_DEG = 5;
export const MILL_RAPID_MIN_VOLUME = 0.05;
const OWNER_TOL = 5e-4;
const SECTION_EPS = 1e-5;
const DISPLAY_TRI_LIMIT = 900_000;
/** 조각 경계면 판정 거리 — WASM 메쉬는 float32 라 데스크톱(1e-7)보다 넓게 본다 */
const SEAM_TOL = 2e-5;
/** 이보다 작은(mm²) 드러난 경계면은 그리지 않는다 */
const SEAM_AREA_MIN = 0.01;

/** 사분면 조각의 좌표 변환(열 우선 4x4). 회전체 (r cos φ, r sin φ, z) → 월드 (z, -r sin(φ+90k), r cos(φ+90k)) */
const SECTOR_MATRIX: Mat4[] = [
  [0, 0, 1, 0, 0, -1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 1],
  [0, -1, 0, 0, 0, 0, -1, 0, 1, 0, 0, 0, 0, 0, 0, 1],
  [0, 0, -1, 0, 0, 1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 1],
  [0, 1, 0, 0, 0, 0, 1, 0, 1, 0, 0, 0, 0, 0, 0, 1],
];
const SECTOR_SIGN: [number, number][] = [[-1, 1], [-1, -1], [1, -1], [1, 1]];
const HIDDEN: Record<SectionMode, number[]> = { '3q': [0], half: [0, 1], full: [] };
const THETA: Record<SectionMode, [number, number]> = { '3q': [0, 270], half: [0, 180], full: [0, 360] };

type Pt = [number, number];
type V3 = [number, number, number];
interface Cut { poly: Pt[]; color: number; r0: number; r1: number; z0: number; z1: number }
interface Box { min: readonly number[]; max: readonly number[] }
interface Sweep { m: MManifold; box: Box }
interface Snap { section: CrossSection; cuts: Cut[]; tiles: MManifold[] | null; slabs: CrossSection[] | null; ids: Map<number, number>; milled: boolean; threads: number }
interface Edges { e: Float64Array; colors: Int32Array; count: number }
/** 다른 계산 스레드가 맡은 조각과 맞닿은 면. 두 쪽을 받은 화면 층이 비교해 같으면 버리고, 다르면(드러난 면) 그린다 */
export interface SeamWall { key: string; moments: V3; positions: Float32Array; milled: readonly [number, number, number]; shade: number }
export interface LatheMeshData { positions: Float32Array; colors: Float32Array; indices: Uint32Array; edges: Float32Array; walls?: SeamWall[] }

/** 반지름을 현 오차 안에서 도는 원주 분할 수(4의 배수) */
export function revolveSegments(radius: number, tol = MESH_CHORD_TOL): number {
  const half = Math.acos(Math.max(-1, 1 - tol / Math.max(radius, 1e-6)));
  return Math.ceil(Math.max(MESH_MIN_SEGMENTS, Math.min(LATHE_MAX_SEGMENTS, Math.ceil(Math.PI / half))) / 4) * 4;
}

/** 솔리드 엔진이 쓸 선삭 단면 (r, z) */
function solidPolygon(tool: LatheTool, tol: number): Pt[] | null {
  if (!tool.poly) return null;
  if (tool.millShape) {
    const prof = toolProfile(tool.millShape, tool.millShape.cutLength, tol);
    return [...prof, [0, prof[prof.length - 1]![1]]];
  }
  const p = tool.solidPoly ?? tool.poly;
  const out: Pt[] = [];
  for (let i = 0; i < p.length; i += 2) out.push([p[i + 1]!, p[i]!]);
  return out;
}

const touch = (a: Box, b: Box): boolean => [0, 1, 2].every((k) => a.min[k]! < b.max[k]! && b.min[k]! < a.max[k]!);
function pointSegment(r: number, z: number, r1: number, z1: number, r2: number, z2: number): number {
  const dr = r2 - r1, dz = z2 - z1;
  const t = Math.max(0, Math.min(1, ((r - r1) * dr + (z - z1) * dz) / Math.max(dr * dr + dz * dz, 1e-30)));
  return Math.hypot(r - (r1 + t * dr), z - (z1 + t * dz));
}
function lowerBound(a: Float64Array, v: number): number {
  let lo = 0, hi = a.length;
  while (lo < hi) { const m = (lo + hi) >> 1; if (a[m]! < v) lo = m + 1; else hi = m; }
  return lo;
}
const vec = (a: Float64Array, i: number): V3 => [a[i * 3]!, a[i * 3 + 1]!, a[i * 3 + 2]!];
const lerp = (a: V3, b: V3, t: number): V3 => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
const maxDiff = (a: Float64Array, i: number, b: Float64Array, j: number): number =>
  Math.max(Math.abs(a[i * 3]! - b[j * 3]!), Math.abs(a[i * 3 + 1]! - b[j * 3 + 1]!), Math.abs(a[i * 3 + 2]! - b[j * 3 + 2]!));

export class LatheMeshStock {
  readonly isLatheMesh = true;
  /** 형상 오차(mm) */
  readonly resolution: number;
  readonly nx = 0; readonly ny = 0;
  readonly zlo: number; readonly ztop: number; readonly rMin: number; readonly rMax: number;
  readonly nTheta: number;
  readonly slabZ: number[];
  rapidWarnings: { src: number | null; seq: number | null }[] = [];
  /** 조각을 여러 스레드로 나눴을 때 턴밀 급속이 깎은 부피 — 화면 층이 스레드끼리 더해 MILL_RAPID_MIN_VOLUME 과 비교한다 */
  readonly rapidHits = new Map<string, { src: number[]; v: number }>();
  threadCutCount = 0;
  milled = false;
  section: CrossSection;
  tiles: MManifold[] | null = null;
  private slabs: CrossSection[] | null = null;
  private cuts: Cut[] = [];
  private idColor = new Map<number, number>();
  private pendingTurn: Cut[] = [];
  private pending: Sweep[][] = [];
  private queued = new Set<Sweep>();
  private shared = false;                                  // twin() — held 는 본래 소재의 것이다
  private held = new Set<{ delete(): void }>();   // 스냅샷이 쥔 객체
  private readonly boxes: Box[] = [];
  private readonly solids = new Map<ToolShape, ToolSolid>();
  private readonly polys = new Map<LatheTool, Pt[] | null>();
  private synced = false;
  private edgeCache: Edges | null = null;
  private readonly area0: number;

  constructor(private readonly m: ManifoldToplevel, b: LatheBounds, readonly turnmill: boolean, tol = MESH_CHORD_TOL, readonly part = WHOLE) {
    this.resolution = tol;
    [this.zlo, this.ztop] = b.z; [this.rMin, this.rMax] = b.r;
    this.nTheta = revolveSegments(this.rMax, tol);
    const n = Math.max(1, Math.min(SLAB_TARGET, Math.trunc((this.ztop - this.zlo) / SLAB_MIN_MM)));
    this.slabZ = Array.from({ length: n + 1 }, (_, i) => (i === n ? this.ztop : this.zlo + ((this.ztop - this.zlo) * i) / n));
    for (let i = 0; i < n; i++) for (const [sy, sz] of SECTOR_SIGN) {
      this.boxes.push({
        min: [this.slabZ[i]!, sy > 0 ? 0 : -this.rMax, sz > 0 ? 0 : -this.rMax],
        max: [this.slabZ[i + 1]!, sy > 0 ? this.rMax : 0, sz > 0 ? this.rMax : 0],
      });
    }
    this.section = this.rect(this.rMin, this.rMax, this.zlo, this.ztop);
    this.area0 = this.section.area();
  }

  // ---------------------------------------------------------------- 상태
  private poly(p: Pt[]): CrossSection { return new this.m.CrossSection([p]); }
  private rect(r0: number, r1: number, z0: number, z1: number): CrossSection { return this.poly([[r0, z0], [r1, z0], [r1, z1], [r0, z1]]); }
  private drop(o: { delete(): void }): void { if (!this.held.has(o)) o.delete(); }
  private touchAll(): void { this.synced = false; this.edgeCache = null; }

  private dropState(): void {
    this.discardPending();
    this.drop(this.section);
    for (const t of this.tiles ?? []) this.drop(t);
    for (const s of this.slabs ?? []) this.drop(s);
    this.tiles = null; this.slabs = null;
  }

  private discardPending(): void {
    this.pendingTurn = [];
    for (const s of this.queued) s.m.delete();
    this.queued.clear();
    this.pending = (this.tiles ?? []).map(() => []);
  }

  dispose(): void {
    this.dropState();
    if (!this.shared) { for (const o of this.held) o.delete(); this.held.clear(); }
    this.solids.clear(); this.polys.clear();
  }

  reset(): void {
    this.dispose();
    this.section = this.rect(this.rMin, this.rMax, this.zlo, this.ztop);
    this.cuts = []; this.idColor = new Map(); this.rapidWarnings = []; this.rapidHits.clear();
    this.milled = false; this.threadCutCount = 0;
    this.touchAll();
  }

  /** 미리 계산(v2.8.0)용 소재: 스냅샷이 쥔 객체를 이 소재와 함께 쓴다. 이 소재보다 먼저 놓아야 한다 */
  twin(): LatheMeshStock {
    const c = new LatheMeshStock(this.m, { z: [this.zlo, this.ztop], r: [this.rMin, this.rMax] }, this.turnmill, this.resolution, this.part);
    c.held = this.held;
    c.shared = true;
    c.restore(this.snapshot());
    return c;
  }

  snapshot(): Snap {
    for (const o of [this.section, ...(this.tiles ?? []), ...(this.slabs ?? [])]) this.held.add(o);
    return {
      section: this.section, cuts: [...this.cuts], tiles: this.tiles && [...this.tiles], slabs: this.slabs && [...this.slabs],
      ids: new Map(this.idColor), milled: this.milled, threads: this.threadCutCount,
    };
  }

  restore(s: Snap): void {
    this.dropState();                 // 스냅샷이 쥔 객체는 지워지지 않는다
    this.section = s.section; this.cuts = [...s.cuts];
    this.tiles = s.tiles && [...s.tiles]; this.slabs = s.slabs && [...s.slabs];
    this.pending = (this.tiles ?? []).map(() => []);
    this.idColor = new Map(s.ids); this.milled = s.milled; this.threadCutCount = s.threads;
    this.touchAll();
  }

  // ---------------------------------------------------------------- 정보
  anyCut(): boolean { return this.milled || this.section.area() < this.area0 - 1e-6; }
  triangleCount(): number {
    if (this.tiles) { let n = 0; for (const t of this.tiles) n += t.numTri(); return n; }
    return this.part.i > 0 ? 0 : this.section.numVert() * 2 * this.nTheta;
  }
  cellCount(): number { return this.tiles ? this.triangleCount() : this.section.numVert(); }

  /** 원주를 nTheta 로 나눈 회전체의 부피 */
  private revolvedVolume(s: CrossSection): number {
    let mom = 0;
    for (const p of s.toPolygons()) for (let i = 0; i < p.length; i++) {
      const a = p[i]!, b = p[(i + 1) % p.length]!;
      mom += (a[0] + b[0]) * (a[0] * b[1] - b[0] * a[1]) / 6;
    }
    return mom * this.nTheta * Math.sin((2 * Math.PI) / this.nTheta);
  }
  volume(): number {
    if (!this.tiles) return this.revolvedVolume(this.section);
    this.syncTiles();
    return this.tileVolume();
  }
  private tileVolume(): number { let v = 0; for (const t of this.tiles ?? []) v += t.volume(); return v; }

  // ---------------------------------------------------------------- 선삭
  private flushTurn(): void {
    if (!this.pendingTurn.length) return;
    const raw = this.m.CrossSection.difference([this.section, ...this.pendingTurn.map((c) => [c.poly])]);
    const next = raw.simplify(SECTION_EPS);
    raw.delete();
    this.drop(this.section);
    this.section = next;
    this.cuts.push(...this.pendingTurn);
    this.pendingTurn = [];
    this.touchAll();
  }

  private makeCut(points: Pt[], color: number): Cut | null {
    const poly = convexHull(points);
    if (poly.length < 3) return null;
    let r0 = Infinity, r1 = -Infinity, z0 = Infinity, z1 = -Infinity;
    for (const [r, z] of poly) { r0 = Math.min(r0, r); r1 = Math.max(r1, r); z0 = Math.min(z0, z); z1 = Math.max(z1, z); }
    if (r1 <= this.rMin || r0 >= this.rMax || z1 <= this.zlo || z0 >= this.ztop) return null;
    return { poly, color, r0, r1, z0, z1 };
  }

  private queueTurn(c: Cut | null): void {
    if (!c) return;
    this.pendingTurn.push(c);
    if (this.pendingTurn.length >= TURN_FLUSH) this.flushTurn();
  }

  /** G76 — LatheStock.cutThread 와 같은 위치·각도·높이의 V홈 고리 */
  private cutThread(zA: number, zB: number, rEnd: number, tool: LatheTool, pitch: number, height: number, color: number): void {
    const tan = Math.tan(((tool.threadAngle || 60) * Math.PI) / 360);
    const end = Math.abs(rEnd), flat = pitch / 8;
    const reach = (height > 0 ? height : pitch * 0.6134) * 2;
    const far = tool.internal ? end - reach : end + reach;
    const wide = flat / 2 + reach * tan;
    const sign = zA >= zB ? 1 : -1;
    const count = Math.floor(Math.abs(zA - zB) / pitch + 1e-9) + 1;
    for (let k = 0; k < count; k++) {
      const zk = zB + sign * pitch * k;
      this.queueTurn(this.makeCut([[end, zk - flat / 2], [end, zk + flat / 2], [far, zk + wide], [far, zk - wide]], color));
    }
    this.threadCutCount++;
  }

  private polyOf(tool: LatheTool): Pt[] | null {
    let p = this.polys.get(tool);
    if (p === undefined) { p = solidPolygon(tool, this.resolution); this.polys.set(tool, p); }
    return p;
  }

  private overlapArea(c: Cut): number {
    const x = this.section.intersect([c.poly]);
    const a = x.area();
    x.delete();
    return a;
  }

  private turn(p: LatheProgram, a: number, b: number): void {
    const { seg } = p;
    const radius = (P: Float64Array, i: number): number => (Math.abs(P[i * 3 + 1]!) < 1e-9 ? P[i * 3 + 2]! : Math.hypot(P[i * 3 + 1]!, P[i * 3 + 2]!));
    for (let i = a; i < b; i++) {
      const tool = p.tools[seg.slot[i]!] ?? null;
      const color = Math.min(Math.max(seg.color[i]!, 0), UNCUT - 1);
      const z0 = seg.p0[i * 3]!, z1 = seg.p1[i * 3]!, r0 = radius(seg.p0, i), r1 = radius(seg.p1, i);
      if (p.threadPitch[i]! > 0) {
        if (tool?.poly) this.cutThread(z0, z1, r1, tool, p.threadPitch[i]!, p.threadHeight[i]!, color);
        continue;
      }
      const poly = tool && this.polyOf(tool);
      if (!poly) continue;
      const pts: Pt[] = [];
      for (const [r, z] of poly) pts.push([r + r0, z + z0], [r + r1, z + z1]);
      const cut = this.makeCut(pts, color);
      if (!cut) continue;
      if (!seg.rapid[i]) { this.queueTurn(cut); continue; }
      // 급속: 겹친 넓이만 본다. 아직 안 뺀 껍질이 있어도 안 겹치면 뺄 필요가 없다.
      if (this.overlapArea(cut) < RAPID_HIT_MIN_AREA) continue;
      this.flushTurn();
      if (this.overlapArea(cut) >= RAPID_HIT_MIN_AREA) this.warn(p, i);
    }
    this.flushTurn();
  }

  private warn(p: LatheProgram, i: number): void { this.rapidWarnings.push({ src: p.seg.src[i]! >= 0 ? p.seg.src[i]! : null, seq: p.seg.seq1[i]! }); }

  // ---------------------------------------------------------------- 턴밀
  private slabSection(i: number): CrossSection {
    const box = this.rect(-1, this.rMax + 1, this.slabZ[i]!, this.slabZ[i + 1]!);
    const out = this.section.intersect(box);
    box.delete();
    return out;
  }

  /** 이 스레드가 맡은 조각인가 — 구간·사분면을 엇갈려 나눠 한 곳에 몰린 가공도 고르게 나뉜다 */
  private owns(idx: number): boolean { return ((idx % 4) + (idx >> 2)) % this.part.n === this.part.i; }

  /** 한 구간의 사분면 조각 4개(맡지 않은 조각은 빈 것) */
  private slabTiles(s: CrossSection, slab: number): MManifold[] {
    if (s.isEmpty()) return SECTOR_MATRIX.map(() => this.m.Manifold.union([]));
    const quarter = s.revolve(this.nTheta, 90);
    const out = SECTOR_MATRIX.map((mat, k) => { if (!this.owns(slab * 4 + k)) return this.m.Manifold.union([]); const t = quarter.transform(mat); const o = t.asOriginal(); t.delete(); return o; });
    quarter.delete();
    return out;
  }

  /** 선삭으로 달라진 단면을 솔리드 조각에 반영한다 */
  private syncTiles(): void {
    this.flushTurn();
    const n = this.slabZ.length - 1;
    if (!this.tiles) {
      this.slabs = Array.from({ length: n }, (_, i) => this.slabSection(i));
      this.tiles = this.slabs.flatMap((s, i) => this.slabTiles(s, i));
      this.pending = this.tiles.map(() => []);
      this.synced = true;
      return;
    }
    if (this.synced) return;
    this.flushMill();
    for (let i = 0; i < n; i++) {
      const s = this.slabSection(i);
      if (Math.abs(s.area() - this.slabs![i]!.area()) <= 1e-9) { s.delete(); continue; }
      this.drop(this.slabs![i]!);
      this.slabs![i] = s;
      this.slabTiles(s, i).forEach((part, k) => {
        const old = this.tiles![i * 4 + k]!;
        const res = old.intersect(part);
        res.status();
        part.delete();
        this.drop(old);
        this.tiles![i * 4 + k] = res;
      });
    }
    this.synced = true;
  }

  /** 스윕을 조각마다 하나씩 뺀다(한꺼번에 빼면 스윕끼리의 합집합을 먼저 만들어 훨씬 느리다) */
  private flushMill(which?: number[]): void {
    if (!this.tiles) return;
    let done = false;
    for (const idx of which ?? this.pending.keys()) {
      const list = this.pending[idx]!;
      if (!list.length) continue;
      let cur = this.tiles[idx]!;
      for (const s of list) {
        if (cur.isEmpty()) break;
        if (!touch(cur.boundingBox(), s.box)) continue;
        const res = cur.subtract(s.m);
        res.status();
        this.drop(cur);
        cur = res;
      }
      this.tiles[idx] = cur;
      this.pending[idx] = [];
      done = true;
    }
    if (!done || !this.queued.size) return;
    const still = new Set<Sweep>();
    for (const l of this.pending) for (const s of l) still.add(s);
    for (const s of this.queued) if (!still.has(s)) s.m.delete();
    this.queued = still;
  }

  private tilesHit(box: Box): number[] {
    const out: number[] = [];
    this.boxes.forEach((b, i) => { if (touch(box, b) && !this.tiles![i]!.isEmpty()) out.push(i); });
    return out;
  }

  /** 공구 축을 axis 로 고정한 직선 이동의 스윕 */
  private pose(solid: ToolSolid, p0: V3, p1: V3, axis: V3): Sweep | null {
    const o = solid.oriented(axis);
    const s = solid.sweepArrays(p0, p1, o.V, o.N);
    if (!this.tilesHit(boxOf(s.verts)).length) return null;       // 맡은 조각에 닿지 않는다
    const m = new this.m.Manifold(new this.m.Mesh({ numProp: 3, vertProperties: s.verts, triVerts: s.tris }));
    return { m, box: m.boundingBox() };
  }

  /** C축이 도는 선분의 스윕 조각들 — 각도를 나눠 구간마다 가운데 자세로 직선 이동시킨다(원본 _rotate_parts) */
  private rotateParts(solid: ToolSolid, p0: V3, p1: V3, a0: V3, a1: V3, openStart: boolean, openEnd: boolean): (Sweep | null)[] {
    const angle = Math.acos(Math.max(-1, Math.min(1, a0[0] * a1[0] + a0[1] * a1[1] + a0[2] * a1[2])));
    const tip = Math.min(Math.hypot(p0[1], p0[2]), Math.hypot(p1[1], p1[2]));
    const depth = Math.max(Math.min(this.rMax - tip, solid.height), 1e-3);
    const limit = Math.min((MILL_ROTATE_MAX_DEG * Math.PI) / 180, Math.sqrt(8 * solid.radius * this.resolution) / depth);
    const steps = Math.max(1, Math.ceil(angle / limit - 1e-9));
    const parts = openStart ? [this.pose(solid, p0, p0, a0)] : [];
    for (let k = 0; k < steps; k++) {
      const ax = lerp(a0, a1, (k + 0.5) / steps);
      const l = Math.max(Math.hypot(...ax), 1e-12);
      parts.push(this.pose(solid, lerp(p0, p1, k / steps), lerp(p0, p1, (k + 1) / steps), [ax[0] / l, ax[1] / l, ax[2] / l]));
    }
    if (openEnd) parts.push(this.pose(solid, p1, p1, a1));
    return parts;
  }

  private overlap(s: Sweep): number {
    let v = 0;
    for (const i of this.tilesHit(s.box)) { const x = this.tiles![i]!.intersect(s.m); v += Math.max(0, x.volume()); x.delete(); }
    return v;
  }

  /** 급속의 조각 중 소재를 깎는 것만 돌려준다. 많이 깎으면 onHit 을 부른다. */
  private rapidParts(list: (Sweep | null)[], onHit: (volumes: Map<number, number>) => void): Sweep[] {
    const parts = list.filter((s): s is Sweep => !!s);
    const keepIf = (list: Sweep[], ok: (s: Sweep) => boolean): Sweep[] => list.filter((s) => { if (ok(s)) return true; s.m.delete(); return false; });
    const near = keepIf(parts, (s) => this.overlap(s) > MESH_RAPID_EPS);
    if (!near.length) return [];
    this.flushMill([...new Set(near.flatMap((s) => this.tilesHit(s.box)))]);
    const vol = new Map(near.map((s) => [s, this.overlap(s)] as const));
    onHit(new Map([...vol].map(([s, v]) => [list.indexOf(s), v])));
    return keepIf(near, (s) => vol.get(s)! > MESH_RAPID_EPS);
  }

  private mill(p: LatheProgram, a: number, b: number): void {
    this.syncTiles();
    const { seg, axes0: A0, axes1: A1 } = p;
    const before = this.milled ? null : this.tileVolume();
    const moving = (i: number): boolean => maxDiff(A0, i, A1, i) > 1e-9;
    /** 앞 선분과 같은 공구·색·급속으로 자세까지 이어진 회전 이동 */
    const chained = (i: number): boolean => i > a && i < b && moving(i) && moving(i - 1) && seg.slot[i] === seg.slot[i - 1]
      && seg.color[i] === seg.color[i - 1] && seg.rapid[i] === seg.rapid[i - 1] && maxDiff(seg.p0, i, seg.p1, i - 1) <= 1e-9 && maxDiff(A0, i, A1, i - 1) <= 1e-9;
    const keys: string[] = [];
    let turned = 0;
    for (let i = a; i < b; i++) {
      if (moving(i) || (i > a && (moving(i - 1) || maxDiff(A0, i, A1, i - 1) > 1e-9))) turned++;
      keys.push(`${seg.slot[i]}|${seg.color[i]}|${seg.rapid[i]}|${turned}`);
    }
    let most = 0;
    let groups = mergeCollinear(seg.p0, seg.p1, a, b, keys);
    const thin = pathTolerance(this.resolution);
    // 이어진 원호·회전 절삭을 형상 오차 안에서 더 긴 이동으로 합친다(급속은 그대로)
    if (thin > 0) {
      groups = thinPath(seg.p0, seg.p1, groups, (i) => (seg.rapid[i] ? '' : `${seg.slot[i]}|${seg.color[i]}|${moving(i)}`), thin,
        A0, A1, Math.min(this.rMax, Math.max(0, ...p.millTools.map((t) => t?.cutLength ?? 0))));
    }
    for (const [s, e] of groups) {
      const shape = p.millTools[seg.slot[s]!] ?? null;
      if (!shape) continue;
      let solid = this.solids.get(shape);
      if (!solid) { solid = new ToolSolid(this.m, shape, Math.max(shape.cutLength, 1e-3), this.resolution); this.solids.set(shape, solid); }
      let parts = moving(s)
        ? this.rotateParts(solid, vec(seg.p0, s), vec(seg.p1, e - 1), vec(A0, s), vec(A1, e - 1), !chained(s), !chained(e))
        : [this.pose(solid, vec(seg.p0, s), vec(seg.p1, e - 1), vec(A0, s))];
      if (seg.rapid[s]) {
        parts = this.rapidParts(parts, (volumes) => {
          if (this.part.n > 1) {
            const src = Array.from(seg.src.subarray(s, e)).filter((v) => v >= 0);
            for (const [k, v] of volumes) this.rapidHits.set(`${s}|${k}`, { src, v });
          } else if (Math.max(...volumes.values()) > MILL_RAPID_MIN_VOLUME) for (let i = s; i < e; i++) this.warn(p, i);
        });
      }
      for (const part of parts) {
        if (!part) continue;
        const hits = part.m.isEmpty() ? [] : this.tilesHit(part.box);
        if (!hits.length) { part.m.delete(); continue; }
        const it: Sweep = { m: part.m.asOriginal(), box: part.box };
        part.m.delete();
        this.idColor.set(it.m.originalID(), Math.min(Math.max(seg.color[s]!, 0), UNCUT - 1));
        this.queued.add(it);
        for (const i of hits) { this.pending[i]!.push(it); most = Math.max(most, this.pending[i]!.length); }
      }
      if (most >= MILL_FLUSH) { this.flushMill(); most = 0; }
    }
    this.flushMill();
    if (before !== null && this.tileVolume() < before - MESH_RAPID_EPS) this.milled = true;
  }

  /** [from, to) 선분을 순서대로 깎는다 */
  cutRange(p: LatheProgram, from: number, to: number): void {
    let a = from;
    while (a < to) {
      let b = a + 1;
      while (b < to && p.mill[b] === p.mill[a]) b++;
      if (p.mill[a]) this.mill(p, a, b); else this.turn(p, a, b);
      a = b;
    }
  }

  // ---------------------------------------------------------------- 색
  /** 단면의 변 [r1, z1, r2, z2] 와 변마다 처음 깎은 이동의 색. 축 위의 변은 뺀다. */
  private profileEdges(): Edges {
    this.flushTurn();
    if (this.edgeCache) return this.edgeCache;
    const rows: number[] = [];
    for (const p of this.section.toPolygons()) for (let i = 0; i < p.length; i++) {
      const a = p[i]!, b = p[(i + 1) % p.length]!;
      if (a[0] > 1e-9 || b[0] > 1e-9) rows.push(a[0], a[1], b[0], b[1]);
    }
    const e = Float64Array.from(rows), count = rows.length / 4;
    const mid = Array.from({ length: count }, (_, i): Pt => [(e[i * 4]! + e[i * 4 + 2]!) / 2, (e[i * 4 + 1]! + e[i * 4 + 3]!) / 2]);
    const order = mid.map((_, i) => i).sort((x, y) => mid[x]![1] - mid[y]![1]);
    const zs = Float64Array.from(order, (i) => mid[i]![1]);
    const colors = new Int32Array(count).fill(UNCUT);
    for (const c of this.cuts) {
      const end = lowerBound(zs, c.z1 + OWNER_TOL);
      for (let k = lowerBound(zs, c.z0 - OWNER_TOL); k < end; k++) {
        const i = order[k]!, r = mid[i]![0];
        if (colors[i] !== UNCUT || r < c.r0 - OWNER_TOL || r > c.r1 + OWNER_TOL) continue;
        for (let q = 0; q < c.poly.length; q++) {
          const u = c.poly[q]!, v = c.poly[(q + 1) % c.poly.length]!;
          if (pointSegment(r, mid[i]![1], u[0], u[1], v[0], v[1]) <= OWNER_TOL) { colors[i] = c.color; break; }
        }
      }
    }
    this.edgeCache = { e, colors, count };
    return this.edgeCache;
  }

  /** 회전면의 점 (r, z)마다 가장 가까운 단면 변의 색 */
  private nearestColors(r: Float64Array, z: Float64Array): Int32Array {
    const { e, colors, count } = this.profileEdges();
    const order = Array.from(z, (_, i) => i).sort((x, y) => z[x]! - z[y]!);
    const zs = Float64Array.from(order, (i) => z[i]!);
    const best = new Float64Array(r.length).fill(Infinity), out = new Int32Array(r.length).fill(UNCUT);
    const tol = 4 * this.resolution;
    for (let q = 0; q < count; q++) {
      const r1 = e[q * 4]!, z1 = e[q * 4 + 1]!, r2 = e[q * 4 + 2]!, z2 = e[q * 4 + 3]!;
      const end = lowerBound(zs, Math.max(z1, z2) + tol);
      for (let k = lowerBound(zs, Math.min(z1, z2) - tol); k < end; k++) {
        const i = order[k]!, d = pointSegment(r[i]!, z[i]!, r1, z1, r2, z2);
        if (d < best[i]!) { best[i] = d; out[i] = colors[q]!; }
      }
    }
    return out;
  }

  // ---------------------------------------------------------------- 표시 메쉬
  buildMesh(colorOf: (id: number) => readonly [number, number, number], section: SectionMode = '3q'): LatheMeshData {
    if (!this.tiles && this.part.i > 0) return { positions: new Float32Array(0), colors: new Float32Array(0), indices: new Uint32Array(0), edges: new Float32Array(0) };
    const rgbOf = (c: number): readonly [number, number, number] => (c === UNCUT ? DEFAULT_STOCK_COLOR : colorOf(c));
    return this.tiles ? this.milledMesh(rgbOf, section) : this.turnedMesh(rgbOf, section);
  }

  /** 선삭만 한 소재: 단면의 변을 바로 돌려 그린다(3D 불리언 없음) */
  private turnedMesh(rgbOf: (c: number) => readonly [number, number, number], section: SectionMode): LatheMeshData {
    const { e, colors: cids, count } = this.profileEdges();
    const [t0, t1] = THETA[section];
    let n = this.nTheta;
    if (count * 2 * n > DISPLAY_TRI_LIMIT) n = Math.max(72, Math.floor(Math.floor(DISPLAY_TRI_LIMIT / (count * 2)) / 4) * 4);
    const nt = Math.max(4, Math.round((n * (t1 - t0)) / 360));
    const th = Array.from({ length: nt + 1 }, (_, i) => ((t0 + ((t1 - t0) * i) / nt) * Math.PI) / 180);
    const sin = th.map(Math.sin), cos = th.map(Math.cos);
    const polys = this.section.toPolygons();
    const caps = section === 'full' || !polys.length ? [] : this.m.triangulate(polys);
    const pts = polys.flat();
    const nCap = caps.length ? 2 : 0;
    const positions = new Float32Array((count * 2 * (nt + 1) + nCap * pts.length) * 3), col = new Float32Array(positions.length);
    const indices = new Uint32Array(count * nt * 6 + nCap * caps.length * 3);
    const [lx, ly, lz] = unitLight();
    let v = 0, k = 0;
    for (let q = 0; q < count; q++) {
      const r1 = e[q * 4]!, z1 = e[q * 4 + 1]!, r2 = e[q * 4 + 2]!, z2 = e[q * 4 + 3]!;
      const l = Math.max(Math.hypot(r2 - r1, z2 - z1), 1e-30), dr = (r2 - r1) / l, dz = (z2 - z1) / l;
      const rgb = rgbOf(cids[q]!), base = v;
      for (const [r, z] of [[r1, z1], [r2, z2]] as const) for (let j = 0; j <= nt; j++, v++) {
        const shade = MESH_SHADE_MIN + (1 - MESH_SHADE_MIN) * Math.abs(-dr * lx + dz * (sin[j]! * ly + cos[j]! * lz));
        positions.set([z, r * sin[j]!, r * cos[j]!], v * 3);
        col.set([rgb[0] * shade, rgb[1] * shade, rgb[2] * shade], v * 3);
      }
      for (let j = 0; j < nt; j++, k += 6) { const a = base + j, b = a + nt + 1; indices.set([a, b, b + 1, a, b + 1, a + 1], k); }
    }
    const lines: number[] = [];
    if (nCap) for (const j of [0, nt]) {
      const base = v;
      for (const [r, z] of pts) { positions.set([z, r * sin[j]!, r * cos[j]!], v * 3); col.set(LATHE_CAP_COLOR, v * 3); v++; }
      for (const t of caps) { indices.set([base + t[0], base + t[1], base + t[2]], k); k += 3; }
      for (let q = 0; q < count; q++) lines.push(e[q * 4 + 1]!, e[q * 4]! * sin[j]!, e[q * 4]! * cos[j]!, e[q * 4 + 3]!, e[q * 4 + 2]! * sin[j]!, e[q * 4 + 2]! * cos[j]!);
    }
    // 꺾이는 꼭짓점의 둘레 고리
    const lim = Math.cos((MESH_CREASE_DEG * Math.PI) / 180);
    for (const p of polys) for (let i = 0; i < p.length; i++) {
      const o = p[(i + p.length - 1) % p.length]!, c = p[i]!, x = p[(i + 1) % p.length]!;
      const ar = c[0] - o[0], az = c[1] - o[1], br = x[0] - c[0], bz = x[1] - c[1];
      if (c[0] <= 1e-9 || ar * br + az * bz >= lim * Math.hypot(ar, az) * Math.hypot(br, bz)) continue;
      for (let j = 0; j < nt; j++) lines.push(c[1], c[0] * sin[j]!, c[0] * cos[j]!, c[1], c[0] * sin[j + 1]!, c[0] * cos[j + 1]!);
    }
    return { positions, colors: col, indices, edges: limitLines(lines) };
  }

  private milledMesh(rgbOf: (c: number) => readonly [number, number, number], section: SectionMode): LatheMeshData {
    this.syncTiles();
    const [lx, ly, lz] = unitLight();
    const lim = Math.cos((MESH_CREASE_DEG * Math.PI) / 180);
    const pos: number[] = [], col: number[] = [], lines: number[] = [];
    const near = (v: number, w: number): boolean => Math.abs(v - w) < SEAM_TOL;
    const seams: Pt[][][][] = this.tiles!.map(() => [[], [], [], []]);     // 조각마다 경계면 삼각형: x 아래, x 위, y=0, z=0
    const milledCount = this.tiles!.map(() => new Map<number, number>());
    this.tiles!.forEach((tile, idx) => {
      const sector = idx % 4, slab = idx >> 2;
      if (HIDDEN[section].includes(sector) || tile.isEmpty()) return;
      const mesh = tile.getMesh();
      const np = mesh.numProp, V = mesh.vertProperties, T = mesh.triVerts, nt = T.length / 3;
      const cid = new Int32Array(nt).fill(-1);
      for (let q = 0; q < mesh.runOriginalID.length; q++) {
        const c = this.idColor.get(mesh.runOriginalID[q]!);
        if (c !== undefined) cid.fill(c, mesh.runIndex[q]! / 3, mesh.runIndex[q + 1]! / 3);
      }
      const all = (f: number, axis: number, w: number): boolean => near(V[T[f * 3]! * np + axis]!, w) && near(V[T[f * 3 + 1]! * np + axis]!, w) && near(V[T[f * 3 + 2]! * np + axis]!, w);
      const keep = new Uint8Array(nt);          // 1 = 표면, 2 = 단면(떼어 낸 조각과 맞닿은 면)
      const turned: number[] = [], tr: number[] = [], tz: number[] = [];
      for (let f = 0; f < nt; f++) {
        // 턴밀로 깎은 면은 조각 경계 평면에 놓여도 진짜 표면이다 — 원래 조각의 면만 경계로 본다
        const own = cid[f]! < 0, onY = own && all(f, 1, 0), onZ = own && all(f, 2, 0);
        const cap = section === '3q' ? (sector === 1 ? onZ : sector === 3 && onY) : section === 'half' && onY;
        const xLo = own && slab > 0 && all(f, 0, this.slabZ[slab]!), xHi = own && slab < this.slabZ.length - 2 && all(f, 0, this.slabZ[slab + 1]!);
        const side = xLo ? 0 : xHi ? 1 : onY ? 2 : onZ ? 3 : -1;
        if (side >= 0) {
          const [u, w] = SEAM_AXES[side]!;
          const t = [0, 1, 2].map((q): Pt => { const o = T[f * 3 + q]! * np; return [V[o + u]!, V[o + w]!]; });
          seams[idx]![side]!.push(triArea(t) < 0 ? t.reverse() : t);
        }
        if (!own) milledCount[idx]!.set(cid[f]!, (milledCount[idx]!.get(cid[f]!) ?? 0) + 1);
        if (side >= 0 && !cap) continue;
        keep[f] = cap ? 2 : 1;
        if (cap || cid[f]! >= 0) continue;
        let x = 0, y = 0, z = 0, r = 0;
        for (let q = 0; q < 3; q++) { const o = T[f * 3 + q]! * np; x += V[o]! / 3; y += V[o + 1]! / 3; z += V[o + 2]! / 3; r = Math.max(r, Math.hypot(V[o + 1]!, V[o + 2]!)); }
        turned.push(f); tz.push(x); tr.push(Math.min(r, Math.hypot(y, z) / Math.cos(Math.PI / this.nTheta)));
      }
      if (turned.length) this.nearestColors(Float64Array.from(tr), Float64Array.from(tz)).forEach((c, i) => { cid[turned[i]!] = c; });
      const N = new Float64Array(nt * 3), half = new Map<number, number>(), nv = V.length / np;
      for (let f = 0; f < nt; f++) {
        if (!keep[f]) continue;
        const o = [T[f * 3]! * np, T[f * 3 + 1]! * np, T[f * 3 + 2]! * np] as const;
        const ux = V[o[1]]! - V[o[0]]!, uy = V[o[1] + 1]! - V[o[0] + 1]!, uz = V[o[1] + 2]! - V[o[0] + 2]!;
        const wx = V[o[2]]! - V[o[0]]!, wy = V[o[2] + 1]! - V[o[0] + 1]!, wz = V[o[2] + 2]! - V[o[0] + 2]!;
        let x = uy * wz - uz * wy, y = uz * wx - ux * wz, z = ux * wy - uy * wx;
        const l = Math.max(Math.hypot(x, y, z), 1e-30); x /= l; y /= l; z /= l;
        N[f * 3] = x; N[f * 3 + 1] = y; N[f * 3 + 2] = z;
        const shade = keep[f] === 2 ? 1 : MESH_SHADE_MIN + (1 - MESH_SHADE_MIN) * Math.abs(x * lx + y * ly + z * lz);
        const rgb = keep[f] === 2 ? LATHE_CAP_COLOR : rgbOf(cid[f]!);
        for (const i of o) { pos.push(V[i]!, V[i + 1]!, V[i + 2]!); col.push(rgb[0] * shade, rgb[1] * shade, rgb[2] * shade); }
        for (let q = 0; q < 3; q++) {
          const a = T[f * 3 + q]!, b = T[f * 3 + ((q + 1) % 3)]!, key = Math.min(a, b) * (nv + 1) + Math.max(a, b);
          const g = half.get(key);
          if (g === undefined) { half.set(key, f); continue; }
          half.delete(key);
          if (x * N[g * 3]! + y * N[g * 3 + 1]! + z * N[g * 3 + 2]! < lim) lines.push(V[a * np]!, V[a * np + 1]!, V[a * np + 2]!, V[b * np]!, V[b * np + 1]!, V[b * np + 2]!);
        }
      }
    });
    // 이웃 조각이 경계 평면까지 정확히 깎여 드러난 경계면(원본 _exposed_seams)
    const visible = (i: number): boolean => !HIDDEN[section].includes(i % 4);
    const pairs: [number, number, number, number, number][] = [];          // 조각, 이웃, 조각의 면, 이웃의 면, 위치
    this.tiles!.forEach((_, i) => {
      if (i + 4 < this.tiles!.length) pairs.push([i, i + 4, 1, 0, this.slabZ[(i >> 2) + 1]!]);
      if (i % 4 === 0) pairs.push([i, i + 1, 3, 3, 0], [i + 2, i + 3, 3, 3, 0], [i, i + 3, 2, 2, 0], [i + 1, i + 2, 2, 2, 0]);
    });
    const walls: SeamWall[] = [];
    const milledColor = (i: number): readonly [number, number, number] => {
      let best = UNCUT, most = 0;
      for (const [c, k] of milledCount[i]!) if (k > most) { best = c; most = k; }
      return rgbOf(best);
    };
    for (const [i, j, si, sj, at] of pairs) {
      if (!visible(i) || !visible(j)) continue;                            // 떼어 낸 조각 쪽은 단면으로 이미 그렸다
      if (this.owns(i) !== this.owns(j)) {                                 // 이웃을 다른 스레드가 맡았다 — 화면 층이 비교한다
        const [own, side] = this.owns(i) ? [i, si] as const : [j, sj] as const;
        const [u, w] = SEAM_AXES[side]!, n = 3 - u - w, wall: number[] = [];
        for (const t of seams[own]![side]!) for (const q of t) { const p = [0, 0, 0]; p[u] = q[0]; p[w] = q[1]; p[n] = at; wall.push(p[0]!, p[1]!, p[2]!); }
        walls.push({ key: `${i}|${j}|${si}`, moments: flatMoments(seams[own]![side]!), positions: Float32Array.from(wall), milled: milledColor(own), shade: MESH_SHADE_MIN + (1 - MESH_SHADE_MIN) * Math.abs([lx, ly, lz][n]!) });
        continue;
      }
      if (!this.owns(i)) continue;
      const a = seams[i]![si]!, b = seams[j]![sj]!, ma = flatMoments(a), mb = flatMoments(b);
      if (sameSeam(ma, mb)) continue;
      const ca = this.m.CrossSection.nonZero(a), cb = this.m.CrossSection.nonZero(b);
      const [u, w] = SEAM_AXES[si]!, n = 3 - u - w;
      for (const [mine, theirs, other] of [[ca, cb, j], [cb, ca, i]] as const) {
        const left = mine.subtract(theirs);
        if (left.area() >= SEAM_AREA_MIN) {
          const rgb = milledColor(other), shade = MESH_SHADE_MIN + (1 - MESH_SHADE_MIN) * Math.abs([lx, ly, lz][n]!);
          const polys = left.toPolygons(), pts = polys.flat();
          for (const t of this.m.triangulate(polys)) for (const k of t) {
            const p = [0, 0, 0]; p[u] = pts[k]![0]; p[w] = pts[k]![1]; p[n] = at;
            pos.push(p[0]!, p[1]!, p[2]!); col.push(rgb[0] * shade, rgb[1] * shade, rgb[2] * shade);
          }
        }
        left.delete();
      }
      ca.delete(); cb.delete();
    }
    const indices = new Uint32Array(pos.length / 3);
    for (let i = 0; i < indices.length; i++) indices[i] = i;
    return { positions: Float32Array.from(pos), colors: Float32Array.from(col), indices, edges: limitLines(lines), walls };
  }

  /** STL 용 — 단면 보기와 상관없는 전체 형상(닫힌 솔리드 하나). others: 다른 스레드가 맡은 조각들의 같은 결과 */
  solidMesh(others: readonly { positions: Float32Array; indices: Uint32Array }[] = []): { positions: Float32Array; indices: Uint32Array } {
    this.flushTurn();
    let whole: MManifold;
    if (!this.tiles) {
      if (this.section.isEmpty() || this.part.i > 0) return { positions: new Float32Array(0), indices: new Uint32Array(0) };
      const r = this.section.revolve(this.nTheta);
      whole = r.transform(SECTOR_MATRIX[0]!);
      r.delete();
    } else {
      this.syncTiles();
      const more = others.filter((o) => o.indices.length).map((o) => new this.m.Manifold(new this.m.Mesh({ numProp: 3, vertProperties: o.positions, triVerts: o.indices })));
      whole = this.m.Manifold.union([...this.tiles, ...more]);
      for (const o of more) o.delete();
    }
    const mesh = whole.getMesh();
    whole.delete();
    const np = mesh.numProp, n = mesh.vertProperties.length / np;
    const positions = new Float32Array(n * 3);
    for (let i = 0; i < n; i++) for (let c = 0; c < 3; c++) positions[i * 3 + c] = mesh.vertProperties[i * np + c]!;
    return { positions, indices: Uint32Array.from(mesh.triVerts) };
  }
}

/** 경계면(x 아래, x 위, y=0, z=0)을 2D 로 펼칠 때의 두 축 */
const SEAM_AXES: [number, number][] = [[1, 2], [1, 2], [0, 2], [0, 1]];
const triArea = (t: Pt[]): number => ((t[1]![0] - t[0]![0]) * (t[2]![1] - t[0]![1]) - (t[1]![1] - t[0]![1]) * (t[2]![0] - t[0]![0])) / 2;
/** 2D 삼각형들의 넓이와 1차 모멘트 — 두 면이 같은지 빠르게 본다 */
function flatMoments(tris: Pt[][]): V3 {
  const out: V3 = [0, 0, 0];
  for (const t of tris) {
    const a = Math.abs(triArea(t));
    out[0] += a; out[1] += (a * (t[0]![0] + t[1]![0] + t[2]![0])) / 3; out[2] += (a * (t[0]![1] + t[1]![1] + t[2]![1])) / 3;
  }
  return out;
}

/** 두 조각의 경계면이 같은가(넓이와 1차 모멘트) */
export const sameSeam = (a: V3, b: V3): boolean => Math.abs(a[0] - b[0]) < SEAM_AREA_MIN && Math.abs(a[1] - b[1]) < 0.1 && Math.abs(a[2] - b[2]) < 0.1;

function unitLight(): V3 { const l = Math.hypot(...MESH_LIGHT); return [MESH_LIGHT[0] / l, MESH_LIGHT[1] / l, MESH_LIGHT[2] / l]; }

function limitLines(a: number[]): Float32Array {
  const n = a.length / 6;
  if (n <= SIM_EDGE_SEGMENT_LIMIT) return Float32Array.from(a);
  const out = new Float32Array(SIM_EDGE_SEGMENT_LIMIT * 6);
  for (let i = 0; i < SIM_EDGE_SEGMENT_LIMIT; i++) { const k = Math.floor((i * (n - 1)) / (SIM_EDGE_SEGMENT_LIMIT - 1)) * 6; for (let q = 0; q < 6; q++) out[i * 6 + q] = a[k + q]!; }
  return out;
}
