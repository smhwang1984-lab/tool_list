// '초고정밀' 소재 — 원본 nc_sim_mesh.py MeshStock (데스크톱 v2.9.0). 기존 엔진(zmap/voxel/zmapGpu)은 그대로 두고
// 따로 붙인 엔진이다. 격자 없이 솔리드(삼각형 메쉬) 불리언으로 깎는다 — 오픈소스 Manifold 의 WebAssembly 판(manifold-3d,
// Apache-2.0)을 쓴다. 데스크톱은 같은 라이브러리의 Python 판(manifold3d)이다. 공구 다면체·스윕 식을 바꾸면 두 곳을 함께 고친다.
//   1) 공구(회전체, 팁 = 원점, 축 = +Z)를 현 오차 MESH_CHORD_TOL 안의 볼록 다면체로 만든다.
//   2) 볼록 다면체의 직선 이동 스윕 = 민코프스키 합: 뒤를 보는 면은 시작점, 앞을 보는 면은 끝점, 실루엣 모서리는 사각형으로 잇는다.
//   3) 소재(XYZ 타일로 나눈 직육면체)에서 스윕을 뺀다. 면마다 원본 ID 로 '그 면을 만든 공구'의 색을 안다.
// WebAssembly 객체는 GC 가 치우지 않으므로 delete() 로 직접 놓는다(스냅샷이 쥔 타일은 남긴다).
import type { ManifoldToplevel, Manifold as MManifold } from 'manifold-3d';
import type { Bounds } from './stock';
import { PROFILE_CHAMFER, PROFILE_CONE, PROFILE_CORNER, PROFILE_FLAT, type ToolShape } from './toolShape';
import type { SimSegments } from './zmap';
import { DEFAULT_STOCK_COLOR, SIM_EDGE_SEGMENT_LIMIT } from './mesh';

export const MESH_ENGINE_KEY = 'mesh:ultra';
export const MESH_CHORD_TOL = 0.005;
/** 툴패스가 원호를 나눌 때 이미 쓴 현 오차 — 경로를 줄일 때는 남은 만큼(오차 - 이 값)만 쓴다 */
const PATH_ARC_TOL = 0.005;
const THIN_MAX = 64;
/** 형상 오차 tol 에서 경로를 줄일 때 허용하는 벗어남(mm). 0.005 mm 는 0 — 툴패스를 그대로 쓴다 */
export const pathTolerance = (tol: number): number => Math.max(0, tol - PATH_ARC_TOL);
/** 여러 계산 스레드가 조각을 나눠 맡을 때 이 스레드의 번호와 전체 수 */
export interface StockPart { i: number; n: number }
export const WHOLE: StockPart = { i: 0, n: 1 };
export const MESH_MIN_SEGMENTS = 24;
export const MESH_MAX_SEGMENTS = 160;
export const MESH_CHUNK_SEGMENTS = 192;
// 원본 v3.3.0: 소재를 정육면체에 가까운 타일로 나눈다(Z 방향 포함). 경계는 조금 어긋나게 둬서 가공면과 겹치지 않게 한다.
export const MESH_TILE_TARGET = 1000;
export const MESH_TILE_MIN_MM = 4;
export const MESH_TILE_SHIFT = 0.0137;
/** 긴 계산은 공구 R과 원 둘레를 거칠게 나눈 솔리드를 먼저 만들어 보이고, 구역별로 고른 오차까지 바로잡는다 */
export const COARSE_TOL = 0.3;
export const COARSE_MIN_SEGMENTS = 8;
export const REFINE_MIN_SEGMENTS = 1500;
export const REFINE_ZONES = 4;
export const MESH_CREASE_DEG = 35;
export const MESH_RAPID_EPS = 1e-6;
export const MESH_LIGHT: readonly [number, number, number] = [0.35, -0.45, 0.82];
export const MESH_SHADE_MIN = 0.62;
const COLLINEAR_EPS = 1e-9;

// ---------------------------------------------------------------- 라이브러리 불러오기(한 번)
let wasm: ManifoldToplevel | null = null;
let loading: Promise<ManifoldToplevel> | null = null;
let loadError = '';

export function meshModule(): ManifoldToplevel | null { return wasm; }
export function meshLoadError(): string { return loadError; }

/** manifold-3d(WebAssembly)를 불러온다. 이미 불렀으면 같은 약속을 돌려준다. */
export function loadMeshModule(): Promise<ManifoldToplevel> {
  if (wasm) return Promise.resolve(wasm);
  if (!loading) {
    loading = import('manifold-3d').then(async (mod) => {
      const m = await mod.default();
      m.setup();
      wasm = m;
      return m;
    }).catch((e: unknown) => {
      loadError = e instanceof Error ? e.message : String(e);
      loading = null;
      throw e;
    });
  }
  return loading;
}

// ---------------------------------------------------------------- 공구 다면체
export function circleSegments(radius: number, tol = MESH_CHORD_TOL): number {
  const r = Math.max(radius, 1e-6);
  const ratio = Math.max(-1, Math.min(1, 1 - tol / r));
  const half = Math.acos(ratio);
  let n = half > 1e-9 ? Math.ceil(Math.PI / half) : MESH_MAX_SEGMENTS;
  n = Math.max(tol >= COARSE_TOL ? COARSE_MIN_SEGMENTS : MESH_MIN_SEGMENTS, Math.min(MESH_MAX_SEGMENTS, n));
  return Math.ceil(n / 4) * 4;
}

/** 공구 단면 (r, z) 점 목록 — 원본 tool_profile */
export function toolProfile(tool: ToolShape, height: number, tol = MESH_CHORD_TOL): [number, number][] {
  const R = tool.radius;
  const p = tool.profileParams();
  const pts: [number, number][] = [[0, 0]];
  const kind = p ? Math.round(p[0]) : PROFILE_FLAT;
  if (!p || kind === PROFILE_FLAT) pts.push([R, 0]);
  else if (kind === PROFILE_CORNER) {
    const flatR = p[1], cr = p[2];
    if (flatR > 1e-9) pts.push([flatR, 0]);
    const steps = Math.max(2, Math.ceil(circleSegments(cr, tol) / 4));
    for (let k = 1; k <= steps; k++) {
      const t = (Math.PI / 2) * k / steps;
      pts.push([flatR + cr * Math.sin(t), cr - cr * Math.cos(t)]);
    }
  } else if (kind === PROFILE_CONE) pts.push([R, R * p[1]]);
  else if (kind === PROFILE_CHAMFER) {
    const flatR = p[1];
    if (flatR > 1e-9) pts.push([flatR, 0]);
    pts.push([R, (R - flatR) * p[2]]);
  } else pts.push([R, 0]);
  const top = Math.max(height, pts[pts.length - 1]![1] + 1e-3);
  pts.push([R, top]);
  return pts;
}

export class ToolSolid {
  readonly radius: number;
  readonly height: number;
  V: Float64Array;   // nv*3
  F: Uint32Array;    // nf*3
  N: Float64Array;   // nf*3
  E: Uint32Array;    // ne*2 (면 Ef 안의 방향 a→b)
  Ef: Uint32Array;
  Eg: Uint32Array;

  constructor(m: ManifoldToplevel, tool: ToolShape, height: number, tol = MESH_CHORD_TOL) {
    this.radius = tool.radius;
    this.height = height;
    const prof = toolProfile(tool, height, tol);
    const n = circleSegments(this.radius, tol);
    const cloud: [number, number, number][] = [];
    for (const [r, z] of prof) {
      if (r < 1e-9) cloud.push([0, 0, z]);
      else for (let k = 0; k < n; k++) { const t = 2 * Math.PI * k / n; cloud.push([r * Math.cos(t), r * Math.sin(t), z]); }
    }
    cloud.push([0, 0, prof[prof.length - 1]![1]]);
    const hull = m.Manifold.hull(cloud);
    const mesh = hull.getMesh();
    hull.delete();
    const np = mesh.numProp;
    const nv = mesh.vertProperties.length / np;
    this.V = new Float64Array(nv * 3);
    for (let i = 0; i < nv; i++) for (let c = 0; c < 3; c++) this.V[i * 3 + c] = mesh.vertProperties[i * np + c]!;
    this.F = Uint32Array.from(mesh.triVerts);
    const nf = this.F.length / 3;
    this.N = new Float64Array(nf * 3);
    const V = this.V, F = this.F;
    for (let f = 0; f < nf; f++) {
      const a = F[f * 3]! * 3, b = F[f * 3 + 1]! * 3, c = F[f * 3 + 2]! * 3;
      const ux = V[b]! - V[a]!, uy = V[b + 1]! - V[a + 1]!, uz = V[b + 2]! - V[a + 2]!;
      const vx = V[c]! - V[a]!, vy = V[c + 1]! - V[a + 1]!, vz = V[c + 2]! - V[a + 2]!;
      let x = uy * vz - uz * vy, y = uz * vx - ux * vz, z = ux * vy - uy * vx;
      const l = Math.max(Math.hypot(x, y, z), 1e-30); x /= l; y /= l; z /= l;
      this.N[f * 3] = x; this.N[f * 3 + 1] = y; this.N[f * 3 + 2] = z;
    }
    // 모서리 표: 반쪽 모서리 a→b 의 짝 b→a
    const owner = new Map<number, number>();
    for (let f = 0; f < nf; f++) for (let q = 0; q < 3; q++) owner.set(F[f * 3 + q]! * nv + F[f * 3 + (q + 1) % 3]!, f);
    const E: number[] = [], Ef: number[] = [], Eg: number[] = [];
    for (let f = 0; f < nf; f++) for (let q = 0; q < 3; q++) {
      const a = F[f * 3 + q]!, b = F[f * 3 + (q + 1) % 3]!;
      if (a >= b) continue;
      const g = owner.get(b * nv + a);
      if (g === undefined) throw new Error('공구 다면체가 닫혀 있지 않습니다');
      E.push(a, b); Ef.push(f); Eg.push(g);
    }
    this.E = Uint32Array.from(E); this.Ef = Uint32Array.from(Ef); this.Eg = Uint32Array.from(Eg);
  }

  /** 공구 축을 axis 로 돌린 꼭짓점·법선 (+Z 면 그대로) */
  oriented(axis: readonly number[]): { V: Float64Array; N: Float64Array } {
    const R = rotationTo(axis);
    if (!R) return { V: this.V, N: this.N };
    return { V: rotate(this.V, R), N: rotate(this.N, R) };
  }

  /** p0 → p1 직선 이동의 스윕(민코프스키 합): 꼭짓점(2nv) · 삼각형 */
  sweepArrays(p0: readonly number[], p1: readonly number[], V = this.V, N = this.N): { verts: Float32Array; tris: Uint32Array } {
    const nv = V.length / 3;
    const dx = p1[0]! - p0[0]!, dy = p1[1]! - p0[1]!, dz = p1[2]! - p0[2]!;
    if (dx * dx + dy * dy + dz * dz < 1e-18) {
      const verts = new Float32Array(nv * 3);
      for (let i = 0; i < nv; i++) { verts[i * 3] = V[i * 3]! + p0[0]!; verts[i * 3 + 1] = V[i * 3 + 1]! + p0[1]!; verts[i * 3 + 2] = V[i * 3 + 2]! + p0[2]!; }
      return { verts, tris: this.F };
    }
    const nf = this.F.length / 3;
    const front = new Uint8Array(nf);
    for (let f = 0; f < nf; f++) front[f] = N[f * 3]! * dx + N[f * 3 + 1]! * dy + N[f * 3 + 2]! * dz > 0 ? 1 : 0;
    const tris: number[] = [];
    for (let f = 0; f < nf; f++) {
      const o = front[f] ? nv : 0;
      tris.push(this.F[f * 3]! + o, this.F[f * 3 + 1]! + o, this.F[f * 3 + 2]! + o);
    }
    const ne = this.Ef.length;
    for (let e = 0; e < ne; e++) {
      const ff = front[this.Ef[e]!]!, fg = front[this.Eg[e]!]!;
      if (ff === fg) continue;
      const a = this.E[e * 2]!, b = this.E[e * 2 + 1]!;
      const A = ff ? b : a, B = ff ? a : b;      // A→B: 뒤쪽 면 안의 모서리 방향
      tris.push(B, A, A + nv, B, A + nv, B + nv);
    }
    const verts = new Float32Array(nv * 6);
    for (let i = 0; i < nv; i++) {
      for (let c = 0; c < 3; c++) {
        verts[i * 3 + c] = V[i * 3 + c]! + p0[c]!;
        verts[(i + nv) * 3 + c] = V[i * 3 + c]! + p1[c]!;
      }
    }
    return { verts, tris: Uint32Array.from(tris) };
  }
}

/** +Z 를 axis 로 보내는 회전 행렬(행 우선 9개). 거의 +Z 면 null. */
export function rotationTo(axis: readonly number[]): number[] | null {
  const n = Math.hypot(axis[0]!, axis[1]!, axis[2]!);
  if (n < 1e-12) return null;
  const a = [axis[0]! / n, axis[1]! / n, axis[2]! / n];
  if (a[2]! > 1 - 1e-12) return null;
  if (a[2]! < -1 + 1e-12) return [1, 0, 0, 0, -1, 0, 0, 0, -1];
  const v = [-a[1]!, a[0]!, 0];
  const s = Math.hypot(v[0]!, v[1]!, v[2]!);
  const c = a[2]!;
  const k = (1 - c) / (s * s);
  const vx = [0, -v[2]!, v[1]!, v[2]!, 0, -v[0]!, -v[1]!, v[0]!, 0];
  const out = [1, 0, 0, 0, 1, 0, 0, 0, 1];
  for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) {
    let sq = 0;
    for (let t = 0; t < 3; t++) sq += vx[i * 3 + t]! * vx[t * 3 + j]!;
    out[i * 3 + j] = out[i * 3 + j]! + vx[i * 3 + j]! + sq * k;
  }
  return out;
}

function rotate(P: Float64Array, R: number[]): Float64Array {
  const out = new Float64Array(P.length);
  for (let i = 0; i < P.length; i += 3) {
    const x = P[i]!, y = P[i + 1]!, z = P[i + 2]!;
    out[i] = R[0]! * x + R[1]! * y + R[2]! * z;
    out[i + 1] = R[3]! * x + R[4]! * y + R[5]! * z;
    out[i + 2] = R[6]! * x + R[7]! * y + R[8]! * z;
  }
  return out;
}

/** 이어지고 방향이 같은 선분 묶음 [시작, 끝) — 원본 merge_collinear */
export function mergeCollinear(p0: Float64Array, p1: Float64Array, from: number, to: number, keys: string[]): [number, number][] {
  const groups: [number, number][] = [];
  let start = from;
  for (let i = from + 1; i <= to; i++) {
    if (i < to && keys[i - from] === keys[start - from]
      && Math.abs(p0[i * 3]! - p1[(i - 1) * 3]!) <= 1e-9 && Math.abs(p0[i * 3 + 1]! - p1[(i - 1) * 3 + 1]!) <= 1e-9
      && Math.abs(p0[i * 3 + 2]! - p1[(i - 1) * 3 + 2]!) <= 1e-9) {
      const d0 = [p1[start * 3]! - p0[start * 3]!, p1[start * 3 + 1]! - p0[start * 3 + 1]!, p1[start * 3 + 2]! - p0[start * 3 + 2]!];
      const d1 = [p1[i * 3]! - p0[i * 3]!, p1[i * 3 + 1]! - p0[i * 3 + 1]!, p1[i * 3 + 2]! - p0[i * 3 + 2]!];
      const n0 = Math.hypot(d0[0]!, d0[1]!, d0[2]!), n1 = Math.hypot(d1[0]!, d1[1]!, d1[2]!);
      if (n0 > 1e-9 && n1 > 1e-9) {
        const a = d0.map((x) => x / n0), b = d1.map((x) => x / n1);
        const cross = Math.hypot(a[1]! * b[2]! - a[2]! * b[1]!, a[2]! * b[0]! - a[0]! * b[2]!, a[0]! * b[1]! - a[1]! * b[0]!);
        if (cross < COLLINEAR_EPS * 1e3 && d0[0]! * d1[0]! + d0[1]! * d1[1]! + d0[2]! * d1[2]! > 0) continue;
      }
    }
    groups.push([start, i]);
    start = i;
  }
  return groups;
}

/** mergeCollinear 가 만든 묶음 중 이어진 것끼리, 사이 점이 한 직선에서 tol 안에 있으면 더 합친다 — 원본 thin_path.
 *  keyOf 가 '' 인 선분(급속 등)은 합치지 않는다. 공구 축이 있으면 공구 끝에서 reach 떨어진 곳의 자세 어긋남도 더해 본다. */
export function thinPath(p0: Float64Array, p1: Float64Array, groups: [number, number][], keyOf: (i: number) => string, tol: number,
  a0: Float64Array | null = null, a1: Float64Array | null = null, reach = 0): [number, number][] {
  if (tol <= 0 || groups.length < 2) return groups;
  const near = (A: Float64Array, i: number, B: Float64Array, j: number): boolean =>
    Math.abs(A[i * 3]! - B[j * 3]!) <= 1e-9 && Math.abs(A[i * 3 + 1]! - B[j * 3 + 1]!) <= 1e-9 && Math.abs(A[i * 3 + 2]! - B[j * 3 + 2]!) <= 1e-9;
  const fits = (first: number, last: number): boolean => {
    const s = groups[first]![0] * 3, e = (groups[last]![1] - 1) * 3;
    const ax = p0[s]!, ay = p0[s + 1]!, az = p0[s + 2]!;
    const dx = p1[e]! - ax, dy = p1[e + 1]! - ay, dz = p1[e + 2]! - az, dd = dx * dx + dy * dy + dz * dz;
    if (dd < 1e-12) return false;
    let before = 0;
    for (let g = first; g < last; g++) {
      const m = (groups[g]![1] - 1) * 3;
      const vx = p1[m]! - ax, vy = p1[m + 1]! - ay, vz = p1[m + 2]! - az;
      const t = (vx * dx + vy * dy + vz * dz) / dd;
      if (t < before || t > 1) return false;             // 되돌아가는 경로는 합치지 않는다
      before = t;
      let off = Math.hypot(vx - t * dx, vy - t * dy, vz - t * dz);
      if (a0 && a1) {
        const q = (k: number): number => a0[s + k]! + (a1[e + k]! - a0[s + k]!) * t - a1[m + k]!;
        off += reach * Math.hypot(q(0), q(1), q(2));
      }
      if (off > tol) return false;
    }
    return true;
  };
  const out: [number, number][] = [];
  for (let i = 0; i < groups.length;) {
    const key = keyOf(groups[i]![0]);
    let j = i + 1;
    while (j < groups.length && j - i < THIN_MAX && key !== '' && keyOf(groups[j]![0]) === key
      && near(p0, groups[j]![0], p1, groups[j]![0] - 1) && (!a0 || !a1 || near(a0, groups[j]![0], a1, groups[j]![0] - 1)) && fits(i, j)) j++;
    out.push([groups[i]![0], groups[j - 1]![1]]);
    i = j;
  }
  return out;
}

type Snap = { tiles: MManifold[]; ids: Map<number, number>; count: number };
/** 꼭짓점 배열의 상자 */
export function boxOf(v: Float32Array): { min: [number, number, number]; max: [number, number, number] } {
  const min: [number, number, number] = [Infinity, Infinity, Infinity], max: [number, number, number] = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < v.length; i += 3) for (let c = 0; c < 3; c++) { const x = v[i + c]!; if (x < min[c]!) min[c] = x; if (x > max[c]!) max[c] = x; }
  return { min, max };
}
type Item = { m: MManifold; box: { min: number[]; max: number[] } };

interface MeshPart { positions: Float32Array; colors: Float32Array; edges: Float32Array }

export class MeshStock {
  readonly isMesh = true;
  readonly x0: number; readonly x1: number; readonly y0: number; readonly y1: number;
  readonly zlo: number; readonly ztop: number;
  /** 형상 오차(mm) */
  readonly resolution: number;
  readonly nx = 0; readonly ny = 0;
  readonly tallTools: boolean;
  readonly tileX: number[]; readonly tileY: number[]; readonly tileZ: number[];
  /** 타일마다 속한 구역(0..REFINE_ZONES-1) — 구역끼리는 따로 깎아도 결과가 같다 */
  readonly zoneOf: number[] = [];
  tiles: MManifold[] = [];
  idColor = new Map<number, number>();
  rapidWarnings: { src: number | null; seq: number | null }[] = [];
  cutCount = 0;
  private solids = new Map<string, ToolSolid>();
  private shared = false;                    // twin() — held 는 본래 소재의 것이다
  private held = new Set<MManifold>();       // 스냅샷이 쥐고 있는 타일(지우면 안 된다)
  /** 타일 상자 [x0,y0,z0,x1,y1,z1] × 타일 수 */
  private readonly tb: Float64Array;
  private zoneBox: number[][] = [];
  private raw = new Map<MManifold, MeshPart>();       // 바뀌지 않은 타일의 화면 메쉬
  private readonly m: ManifoldToplevel;

  /** part: 여러 계산 스레드로 나눌 때 이 소재가 맡은 타일 묶음(타일끼리는 서로 상관없다) */
  constructor(m: ManifoldToplevel, bounds: Bounds, tallTools = true, tol = MESH_CHORD_TOL, private readonly part = WHOLE) {
    this.m = m;
    this.resolution = tol;
    [this.x0, this.x1] = bounds.X; [this.y0, this.y1] = bounds.Y; [this.zlo, this.ztop] = bounds.Z;
    this.tallTools = tallTools;
    const lo = [this.x0, this.y0, this.zlo], hi = [this.x1, this.y1, this.ztop];
    const len = lo.map((v, a) => hi[a]! - v);
    const size = Math.max(Math.cbrt((len[0]! * len[1]! * len[2]!) / MESH_TILE_TARGET), MESH_TILE_MIN_MM);
    const cut = lo.map((v, a) => {
      const n = Math.max(1, Math.floor(len[a]! / size + 0.5));
      return Array.from({ length: n + 1 }, (_, i) => (i === n ? hi[a]! : v + (len[a]! * i) / n + (i ? MESH_TILE_SHIFT : 0)));
    });
    [this.tileX, this.tileY, this.tileZ] = [cut[0]!, cut[1]!, cut[2]!];
    // 긴 변 방향으로 띠를 만들어 스레드가 번갈아 맡고, 스레드 안에서는 띠 하나가 구역 하나다 — 스윕 하나가 되도록 적은 스레드에 닿는다
    const long = len.indexOf(Math.max(...len));
    const bands = this.part.n * REFINE_ZONES, layers = cut[long]!.length - 1;
    const boxes: number[] = [];
    for (let k = 0; k < this.tileZ.length - 1; k++) for (let j = 0; j < this.tileY.length - 1; j++) for (let i = 0; i < this.tileX.length - 1; i++) {
      const at = [i, j, k][long]!;
      // 긴 변의 타일 수가 띠 수보다 적으면(정육면체에 가까운 작은 소재) 남는 띠가 없게 다른 방향도 섞는다
      const band = layers >= bands ? Math.floor((at * bands) / layers) : (i + j + k) % bands;
      if (band % this.part.n !== this.part.i) continue;
      this.zoneOf.push(Math.floor(band / this.part.n));
      boxes.push(this.tileX[i]!, this.tileY[j]!, this.tileZ[k]!, this.tileX[i + 1]!, this.tileY[j + 1]!, this.tileZ[k + 1]!);
    }
    this.tb = Float64Array.from(boxes);
    for (let z = -1; z < REFINE_ZONES; z++) {
      const b = [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity];
      this.zoneOf.forEach((q, t) => { if (z < 0 || q === z) for (let a = 0; a < 3; a++) { b[a] = Math.min(b[a]!, this.tb[t * 6 + a]!); b[a + 3] = Math.max(b[a + 3]!, this.tb[t * 6 + a + 3]!); } });
      this.zoneBox.push(b);
    }
    this.reset();
  }

  private drop(t: MManifold): void { if (!this.held.has(t)) t.delete(); }

  reset(): void {
    for (const t of this.tiles) this.drop(t);
    for (const t of this.held) t.delete();
    this.held.clear();
    this.tiles = [];
    this.raw.clear();
    for (let i = 0; i < this.zoneOf.length; i++) this.tiles.push(this.block(i));
    this.idColor = new Map();
    this.rapidWarnings = [];
    this.cutCount = 0;
  }

  /** 깎기 전의 타일 */
  private block(i: number): MManifold {
    const b = this.tb.subarray(i * 6, i * 6 + 6);
    const cube = this.m.Manifold.cube([b[3]! - b[0]!, b[4]! - b[1]!, b[5]! - b[2]!]);
    const moved = cube.translate([b[0]!, b[1]!, b[2]!]);
    cube.delete();
    const out = moved.asOriginal();
    moved.delete();
    return out;
  }

  /** 지금까지 깎은 모양에서 이어서 거칠게 깎을 소재. 타일을 따로 가지므로 서로 영향을 주지 않는다 */
  coarse(): MeshStock {
    const c = new MeshStock(this.m, { X: [this.x0, this.x1], Y: [this.y0, this.y1], Z: [this.zlo, this.ztop] }, this.tallTools, Math.max(this.resolution, COARSE_TOL), this.part);
    for (const t of c.tiles) t.delete();
    c.tiles = this.tiles.map((t) => t.translate([0, 0, 0]));
    c.idColor = new Map(this.idColor);
    c.cutCount = this.cutCount;
    return c;
  }

  /** 미리 계산(v2.8.0)용 소재: 같은 오차로 따로 깎되 스냅샷 타일과 공구 색은 이 소재와 함께 쓴다. 이 소재보다 먼저 놓아야 한다 */
  twin(): MeshStock {
    const c = new MeshStock(this.m, { X: [this.x0, this.x1], Y: [this.y0, this.y1], Z: [this.zlo, this.ztop] }, this.tallTools, this.resolution, this.part);
    for (const t of c.tiles) t.delete();
    for (const t of this.tiles) this.held.add(t);
    c.tiles = [...this.tiles];
    c.held = this.held;
    c.idColor = this.idColor;
    c.shared = true;
    return c;
  }

  /** 구역 하나의 지금 모양(뒤로 갈 때 쓴다) */
  snapshotZone(zone: number): MManifold[] {
    const out = this.tiles.filter((_, i) => this.zoneOf[i] === zone);
    for (const t of out) this.held.add(t);
    return out;
  }

  /** 구역 하나를 스냅샷으로(null이면 깎기 전으로) 되돌린다 */
  restoreZone(zone: number, snap: MManifold[] | null): void {
    let k = 0;
    this.zoneOf.forEach((z, i) => {
      if (z !== zone) return;
      const next = snap ? snap[k++]! : this.block(i);
      if (this.tiles[i] !== next) { this.drop(this.tiles[i]!); this.tiles[i] = next; }
    });
  }

  /** 엔진이 놓을 때 */
  dispose(): void { for (const t of this.tiles) this.drop(t); if (!this.shared) { for (const t of this.held) t.delete(); this.held.clear(); } this.tiles = []; this.raw.clear(); this.solids.clear(); }

  cellCount(): number { let n = 0; for (const t of this.tiles) n += t.numTri(); return n; }
  triangleCount(): number { return this.cellCount(); }
  anyCut(): boolean { return this.cutCount > 0; }
  volume(): number { let v = 0; for (const t of this.tiles) v += t.volume(); return v; }

  snapshot(): Snap {
    for (const t of this.tiles) this.held.add(t);
    return { tiles: [...this.tiles], ids: new Map(this.idColor), count: this.cutCount };
  }

  restore(s: Snap): void {
    for (const t of this.tiles) if (!s.tiles.includes(t)) this.drop(t);
    this.tiles = [...s.tiles];
    this.idColor = new Map(s.ids);
    this.cutCount = s.count;
  }

  private solidFor(tool: ToolShape, tall: boolean): ToolSolid {
    const height = tall ? (this.ztop - this.zlo) + Math.max(tool.length, tool.cutLength) + 1 : Math.max(tool.cutLength, 1e-3);
    const key = `${tool.radius}|${tool.typeName}|${JSON.stringify(tool.profileParams())}|${height.toFixed(6)}`;
    let s = this.solids.get(key);
    if (!s) { s = new ToolSolid(this.m, tool, height, this.resolution); this.solids.set(key, s); }
    return s;
  }

  private fromArrays(verts: Float32Array, tris: Uint32Array): MManifold {
    const mesh = new this.m.Mesh({ numProp: 3, vertProperties: verts, triVerts: tris });
    return new this.m.Manifold(mesh);
  }

  /** 꼭짓점들이 맡은 타일 중 하나라도 건드릴 수 있나 — 아니면 입체를 만들 필요가 없다 */
  private reaches(v: Float32Array, zone: number): boolean { return this.tilesHit(boxOf(v), zone).length > 0; }

  private sweep(solid: ToolSolid, p0: number[], p1: number[], a0: number[] | null, a1: number[] | null, zone: number): MManifold | null {
    if (!a0 || !a1) { const s = solid.sweepArrays(p0, p1); return this.reaches(s.verts, zone) ? this.fromArrays(s.verts, s.tris) : null; }
    const cos = Math.max(-1, Math.min(1, a0[0]! * a1[0]! + a0[1]! * a1[1]! + a0[2]! * a1[2]!));
    const angle = Math.acos(cos) * 180 / Math.PI;
    if (angle < 0.05) { const o = solid.oriented(a0); const s = solid.sweepArrays(p0, p1, o.V, o.N); return this.reaches(s.verts, zone) ? this.fromArrays(s.verts, s.tris) : null; }
    const steps = Math.max(1, Math.ceil(angle / 1.0));
    const parts: MManifold[] = [];
    let prevP = p0, prevA = a0;
    for (let k = 1; k <= steps; k++) {
      const t = k / steps;
      const p = [0, 1, 2].map((c) => p0[c]! + (p1[c]! - p0[c]!) * t);
      let a = [0, 1, 2].map((c) => a0[c]! * (1 - t) + a1[c]! * t);
      const l = Math.max(Math.hypot(a[0]!, a[1]!, a[2]!), 1e-12); a = a.map((x) => x / l);
      const V0 = solid.oriented(prevA).V, V1 = solid.oriented(a).V;
      const pts: [number, number, number][] = [];
      for (let i = 0; i < V0.length; i += 3) pts.push([V0[i]! + prevP[0]!, V0[i + 1]! + prevP[1]!, V0[i + 2]! + prevP[2]!]);
      for (let i = 0; i < V1.length; i += 3) pts.push([V1[i]! + p[0]!, V1[i + 1]! + p[1]!, V1[i + 2]! + p[2]!]);
      parts.push(this.m.Manifold.hull(pts));
      prevP = p; prevA = a;
    }
    if (parts.length === 1) return parts[0]!;
    const u = this.m.Manifold.union(parts);
    for (const q of parts) q.delete();
    return u;
  }

  private tilesHit(box: Item['box'], zone: number): number[] {
    if (box.min[2]! >= this.ztop) return [];
    const out: number[] = [], tb = this.tb, [ax, ay, az] = box.min, [bx, by, bz] = box.max;
    for (let i = 0, o = 0; i < this.zoneOf.length; i++, o += 6) {
      if (ax! < tb[o + 3]! && bx! > tb[o]! && ay! < tb[o + 4]! && by! > tb[o + 1]! && az! < tb[o + 5]! && bz! > tb[o + 2]! && (zone < 0 || this.zoneOf[i] === zone)) out.push(i);
    }
    return out;
  }

  /** 공구가 이 이동에서 구역에 닿을 수 있나 — 넉넉한 상자로 먼저 거른다(원본 _near) */
  private near(tool: ToolShape, p0: number[], p1: number[], up: boolean, tall: boolean, zone: number): boolean {
    const b = this.zoneBox[zone + 1]!;
    const side = tool.radius + (up ? 0 : tool.cutLength) + 1e-3, down = up ? 1e-3 : side;
    const top = tall ? Infinity : tool.radius + tool.cutLength + 1e-3;
    return Math.min(p0[0]!, p1[0]!) - side < b[3]! && Math.max(p0[0]!, p1[0]!) + side > b[0]!
      && Math.min(p0[1]!, p1[1]!) - side < b[4]! && Math.max(p0[1]!, p1[1]!) + side > b[1]!
      && Math.min(p0[2]!, p1[2]!) - down < b[5]! && Math.max(p0[2]!, p1[2]!) + top > b[2]!;
  }

  /** [from, to) 선분을 깎는다. zone: 이 구역의 타일만(-1이면 전부). axes0/axes1 를 주면(경사면/5축 프로그램) 공구 축을 따른다. */
  cutRange(seg: SimSegments, tools: readonly (ToolShape | null)[], from: number, to: number,
    axes0: Float64Array | null = null, axes1: Float64Array | null = null, zone = -1): void {
    if (to <= from) return;
    const tall = this.tallTools && !axes0;
    const vertical = (i: number): boolean => !axes0 || !axes1
      || (Math.abs(axes0[i * 3 + 2]!) > 1 - 1e-12 && Math.abs(axes1[i * 3 + 2]!) > 1 - 1e-12 && axes0[i * 3 + 2]! > 0 && axes1[i * 3 + 2]! > 0);
    const valid = (i: number): boolean => { const t = seg.slot[i]!; return t >= 0 && t < tools.length && !!tools[t]; };
    const keys: string[] = [];
    for (let i = from; i < to; i++) keys.push(`${seg.slot[i]}|${seg.color[i]}|${seg.rapid[i]}|${vertical(i) ? 1 : 0}|${valid(i) ? 1 : 0}`);
    let groups = to - from > 1 ? mergeCollinear(seg.p0, seg.p1, from, to, keys) : [[from, to] as [number, number]];
    const thin = pathTolerance(this.resolution);
    if (thin > 0) groups = thinPath(seg.p0, seg.p1, groups, (i) => (seg.rapid[i] || !valid(i) ? '' : keys[i - from]!), thin, axes0, axes1, Math.max(0, ...tools.map((t) => t?.cutLength ?? 0)));
    for (const [s, e] of groups) {
      if (!valid(s)) continue;
      const tool = tools[seg.slot[s]!]!;
      const p0 = [seg.p0[s * 3]!, seg.p0[s * 3 + 1]!, seg.p0[s * 3 + 2]!];
      const p1 = [seg.p1[(e - 1) * 3]!, seg.p1[(e - 1) * 3 + 1]!, seg.p1[(e - 1) * 3 + 2]!];
      if (!this.near(tool, p0, p1, vertical(s), tall, zone)) continue;
      let raw: MManifold | null;
      if (vertical(s)) raw = this.sweep(this.solidFor(tool, tall), p0, p1, null, null, zone);
      else raw = this.sweep(this.solidFor(tool, false), p0, p1,
        [axes0![s * 3]!, axes0![s * 3 + 1]!, axes0![s * 3 + 2]!], [axes1![(e - 1) * 3]!, axes1![(e - 1) * 3 + 1]!, axes1![(e - 1) * 3 + 2]!], zone);
      if (!raw) continue;
      if (raw.isEmpty()) { raw.delete(); continue; }
      const m = raw.asOriginal();
      raw.delete();
      const b = m.boundingBox();
      const box = { min: [b.min[0], b.min[1], b.min[2]], max: [b.max[0], b.max[1], b.max[2]] };
      if (box.min[2]! >= this.ztop - 1e-9 || box.min[0]! >= this.x1 || box.max[0]! <= this.x0 || box.min[1]! >= this.y1 || box.max[1]! <= this.y0 || box.max[2]! <= this.zlo) { m.delete(); continue; }
      this.idColor.set(m.originalID(), seg.color[s]!);
      let removed = 0;
      for (const idx of this.tilesHit(box, zone)) {
        const old = this.tiles[idx]!;
        if (old.isEmpty()) continue;
        if (seg.rapid[s]) {
          const inter = old.intersect(m), v = inter.volume();
          inter.delete();
          if (v <= MESH_RAPID_EPS) continue;
          removed += v;
        }
        // 원본 v3.0.2: 스윕을 하나씩 뺀다. 한꺼번에 넘기면 겹친 스윕끼리의 합집합을 먼저 만들어 훨씬 느리다(결과 부피는 같다)
        const res = old.subtract(m);
        res.status();
        this.tiles[idx] = res;
        this.drop(old);
      }
      m.delete();
      if (seg.rapid[s]) {
        if (removed <= MESH_RAPID_EPS) continue;
        for (let g = s; g < e; g++) this.rapidWarnings.push({ src: seg.src[g]!, seq: seg.seq1[g]! });
      }
      this.cutCount++;
    }
  }

  private seamKeep(V: Float32Array, np: number, a: number, b: number, c: number): boolean {
    for (const [axis, edges] of [[0, this.tileX], [1, this.tileY], [2, this.tileZ]] as [number, number[]][]) {
      for (let k = 1; k < edges.length - 1; k++) {
        const ed = edges[k]!;
        if (Math.abs(V[a * np + axis]! - ed) < 1e-5 && Math.abs(V[b * np + axis]! - ed) < 1e-5 && Math.abs(V[c * np + axis]! - ed) < 1e-5) return false;
      }
    }
    return true;
  }

  /** 화면용 메쉬 — 면마다 정점을 따로 둬서 면 색을 섞지 않고, 빛 방향 밝기를 색에 굽는다(원본 display_mesh). */
  private tileMesh(t: MManifold, ids: Map<number, number>, colorOf: (id: number) => readonly [number, number, number]): MeshPart {
    const L = MESH_LIGHT, ll = Math.hypot(L[0], L[1], L[2]);
    const lx = L[0] / ll, ly = L[1] / ll, lz = L[2] / ll;
    const pos: number[] = [], col: number[] = [], edges: number[] = [];
    const cosLim = Math.cos(MESH_CREASE_DEG * Math.PI / 180);
    {
      const mesh = t.getMesh();
      const np = mesh.numProp, V = mesh.vertProperties, T = mesh.triVerts;
      const nt = T.length / 3;
      const cid = new Int32Array(nt).fill(-1);
      const ri = mesh.runIndex, ro = mesh.runOriginalID;
      for (let k = 0; k < ro.length; k++) {
        const c = ids.get(ro[k]!);
        if (c === undefined) continue;
        for (let f = ri[k]! / 3; f < ri[k + 1]! / 3; f++) cid[f] = c;
      }
      const normals = new Float64Array(nt * 3);
      const keep = new Uint8Array(nt);
      for (let f = 0; f < nt; f++) {
        const a = T[f * 3]!, b = T[f * 3 + 1]!, c = T[f * 3 + 2]!;
        const ux = V[b * np]! - V[a * np]!, uy = V[b * np + 1]! - V[a * np + 1]!, uz = V[b * np + 2]! - V[a * np + 2]!;
        const vx = V[c * np]! - V[a * np]!, vy = V[c * np + 1]! - V[a * np + 1]!, vz = V[c * np + 2]! - V[a * np + 2]!;
        let x = uy * vz - uz * vy, y = uz * vx - ux * vz, z = ux * vy - uy * vx;
        const l = Math.max(Math.hypot(x, y, z), 1e-30); x /= l; y /= l; z /= l;
        normals[f * 3] = x; normals[f * 3 + 1] = y; normals[f * 3 + 2] = z;
        if (!this.seamKeep(V, np, a, b, c)) continue;
        keep[f] = 1;
        const shade = MESH_SHADE_MIN + (1 - MESH_SHADE_MIN) * Math.abs(x * lx + y * ly + z * lz);
        const rgb = cid[f]! < 0 ? DEFAULT_STOCK_COLOR : colorOf(cid[f]!);
        for (const v of [a, b, c]) {
          pos.push(V[v * np]!, V[v * np + 1]!, V[v * np + 2]!);
          col.push(rgb[0] * shade, rgb[1] * shade, rgb[2] * shade);
        }
      }
      // 꺾인 모서리(양쪽 면이 모두 남은 모서리만)
      const half = new Map<number, number>();
      const nv = V.length / np;
      for (let f = 0; f < nt; f++) {
        if (!keep[f]) continue;
        for (let q = 0; q < 3; q++) {
          const a = T[f * 3 + q]!, b = T[f * 3 + (q + 1) % 3]!;
          const key = Math.min(a, b) * (nv + 1) + Math.max(a, b);
          const g = half.get(key);
          if (g === undefined) { half.set(key, f); continue; }
          half.delete(key);
          const dot = normals[f * 3]! * normals[g * 3]! + normals[f * 3 + 1]! * normals[g * 3 + 1]! + normals[f * 3 + 2]! * normals[g * 3 + 2]!;
          if (dot < cosLim && edges.length / 6 < SIM_EDGE_SEGMENT_LIMIT) edges.push(V[a * np]!, V[a * np + 1]!, V[a * np + 2]!, V[b * np]!, V[b * np + 1]!, V[b * np + 2]!);
        }
      }
    }
    return { positions: Float32Array.from(pos), colors: Float32Array.from(col), edges: Float32Array.from(edges) };
  }

  /** from: 구역마다 이 소재 대신 보일 거친 소재(다 다듬은 구역은 null) */
  buildMesh(colorOf: (id: number) => readonly [number, number, number], from: (MeshStock | null)[] = []): { positions: Float32Array; colors: Float32Array; indices: Uint32Array; edges: Float32Array } {
    const parts = this.tiles.map((_, i) => {
      const s = from[this.zoneOf[i]!] ?? this, t = s.tiles[i]!;
      let q = s.raw.get(t);
      if (!q) { q = s.tileMesh(t, s.idColor, colorOf); s.raw.set(t, q); }
      return q;
    });
    for (const s of new Set([this, ...from.filter((x): x is MeshStock => !!x)])) {
      const live = new Set(s.tiles);
      for (const t of s.raw.keys()) if (!live.has(t)) s.raw.delete(t);
    }
    const size = (f: (q: MeshPart) => number): number => parts.reduce((n, q) => n + f(q), 0);
    const positions = new Float32Array(size((q) => q.positions.length)), colors = new Float32Array(positions.length);
    const edges = new Float32Array(Math.min(size((q) => q.edges.length), SIM_EDGE_SEGMENT_LIMIT * 6));
    let p = 0, e = 0;
    for (const q of parts) {
      positions.set(q.positions, p); colors.set(q.colors, p); p += q.positions.length;
      if (e + q.edges.length <= edges.length) { edges.set(q.edges, e); e += q.edges.length; }
    }
    const indices = new Uint32Array(positions.length / 3);
    for (let i = 0; i < indices.length; i++) indices[i] = i;
    return { positions, colors, indices, edges: edges.subarray(0, e).slice() };
  }
}
