// 가공 형상 계산 엔진 — THREE 에 의존하지 않는다. Web Worker 안에서(못 쓰는 환경에서는 메인 스레드에서) 돈다.
// 절삭 진행(pump)·스냅샷·메시 생성은 예전 simLayer 의 로직 그대로다.
import type { ToolpathResult } from '../core/toolpath';
import type { ToolGeometry } from '../core/latheInsertSpec';
import { toolColorForIndex } from '../viewer/segments';
import { buildSimMesh, finishMesh, SIM_DISPLAY_GRID_MAX_SAFE } from './mesh';
import { buildSimProgram, type SimProgram } from './segments';
import { autoResolution, type Bounds } from './stock';
import type { ToolValues } from './toolShape';
import { autoResolution3d, clampResolution3d, VoxelStock } from './voxel';
import { buildVoxelMesh } from './voxelMesh';
import { SIM_CHUNK_SEGMENTS, ZMapStock } from './zmap';
import { GPU_AUTO_CELLS, maxQualityCells, resolutionForCells } from './gpuCells';
import { ZOOM_MIN_RESOLUTION } from './zoomRegion';
import { buildLatheMesh, LatheStock, latheAutoResolution, type LatheBounds, type SectionMode } from './latheStock';
import { buildTurnMillMesh, TURNMILL_PREVIEW_VOXELS, TURNMILL_TARGET_VOXELS, TurnMillStock, turnmillVoxelResolution } from './turnMillStock';
import { buildLatheProgram, type LatheProgram } from './latheSegments';
import type { LatheTool } from './latheTool';
import { LatheMeshStock, type SeamWall } from './latheMeshStock';
import { loadMeshModule, MESH_CHORD_TOL, meshLoadError, meshModule, MeshStock, REFINE_MIN_SEGMENTS, REFINE_ZONES, WHOLE, type StockPart } from './meshStock';

const SNAPSHOT_MEMORY_BYTES = 200 * 1024 * 1024;
const LIVE_MESH_INTERVAL_MS = 120;
const LATHE_MESH_SLICE_MS = 600;
const MESH_CHUNK_MAX = 192;
/** 목표가 이 시간 동안 그대로일 때만 거친 솔리드 메쉬를 만들어 보낸다(재생 중에는 깎기만 이어 간다) */
const ROUGH_SETTLE_MS = 250;
/** 단계별 계산에서 거친 단계가 차지하는 진행률 */
const ROUGH_SHARE = 0.3;
const errorText = (e: unknown): string => (e instanceof Error ? e.message : String(e));

/** 프로그램을 엔진 안에서 다시 만들기 위한 입력 (구조적 복제가 되는 값만) */
export type SimSource =
  | { kind: 'mill'; res: ToolpathResult; shapes: Map<string, ToolValues> }
  | { kind: 'lathe'; res: ToolpathResult; geometry: Record<string, ToolGeometry> };

export interface MeshData { positions: Float32Array; colors: Float32Array; indices: Uint32Array; edges: Float32Array; walls?: SeamWall[] }

/** GPU 소재(zmapGpu.GpuZMapStock)가 엔진에 보여 주는 모양 — 엔진은 three 를 가져오지 않는다 */
export interface GpuStockLike extends ZMapStock {
  readonly isGpu: true;
  readonly chunk: number;
  settle(): Promise<void>;
  dispose(): void;
}
const isGpuStock = (s: unknown): s is GpuStockLike => !!s && (s as { isGpu?: boolean }).isGpu === true;
/** GPU 소재를 만든다. 못 만들면 null(엔진은 기본 엔진으로 간다). 메인 스레드 엔진만 받는다. */
export type GpuStockFactory = (bounds: Bounds, resolution: number) => GpuStockLike | null;

export interface EngineStatus {
  hasStock: boolean; busy: boolean; cells: number; nx: number; ny: number; nz: number; resolution: number;
  cutSegments: number; rapidLines: number[];
  /** 고해상도 엔진(GPU)으로 깎고 있나 */
  gpu: boolean;
  /** 고해상도 엔진을 요청했지만 못 써서 기본 엔진으로 갔을 때의 이유(아니면 빈 글자) */
  gpuFallback: string;
  /** v2.3.0(원본 v2.9.0): 초고정밀 엔진(솔리드)으로 깎고 있나 · 그 삼각형 수 · 못 쓸 때 이유 */
  mesh: boolean;
  meshTris: number;
  meshError: string;
  /** 조각을 나눠 맡은 스레드의 턴밀 급속 기록(선분|조각 → 줄·깎은 부피) */
  rapidHits?: [string, { src: number[]; v: number }][];
  /** 마지막 메쉬를 만들 때의 단면 보기 */
  section?: SectionMode;
  /** 마지막으로 목표까지 다 깎은 target 요청 번호 (재생이 계산을 기다리게 하는 용도) */
  ack: number;
  /** 이 target 요청의 위치까지 거친 솔리드라도 만들어 보냈다(원본 v3.3.0 단계별 계산). 다 다듬으면 ack 와 같다 */
  rough: number;
  /** 마지막으로 보낸 메쉬가 지금까지 깎은 모양 그대로인가 */
  fresh: boolean;
}

export type InMsg =
  | { t: 'program'; source: SimSource | null }
  | { t: 'stock'; bounds: Bounds | LatheBounds | null; resolution: number | null; enabled: boolean; gpu?: { cells: number | null; zoom?: boolean; max?: boolean } | null; /** 초고정밀(솔리드)의 형상 오차(mm) */ mesh?: number; part?: StockPart; preview?: boolean; /** 미리 보기 뒤에서 계산 중 — 도중 메쉬를 만들지 않는다 */ quiet?: boolean }
  | { t: 'enabled'; on: boolean }
  | { t: 'live'; on: boolean }
  | { t: 'section'; m: SectionMode }
  /** STL 용 전체 형상 요청(선반 솔리드) */
  | { t: 'solid'; id: number; others?: { positions: Float32Array; indices: Uint32Array }[] }
  | { t: 'target'; seq: number | null; show: boolean; id: number };

export type OutMsg =
  /** gpu: GPU 소재를 화면 층이 직접 그린다(mesh 는 null) */
  | { t: 'mesh'; mesh: MeshData | null; status: EngineStatus; gpu?: GpuStockLike }
  | { t: 'status'; status: EngineStatus }
  | { t: 'solid'; id: number; positions: Float32Array | null; indices: Uint32Array | null }
  | { t: 'progress'; busy: boolean; pct: number };

type AnyStock = ZMapStock | VoxelStock | LatheStock | TurnMillStock | MeshStock | LatheMeshStock;
type Post = (m: OutMsg, transfer?: Transferable[]) => void;

export class SimEngine {
  private program: SimProgram | LatheProgram | null = null;
  private stock: AnyStock | null = null;
  private stockBounds: Bounds | LatheBounds | null = null;
  private stockResolution: number | null = null;
  private gpuRequest: { cells: number | null; zoom?: boolean; max?: boolean } | null = null;
  private gpuFallback = '';
  /** 초고정밀의 형상 오차(mm). null 이면 쓰지 않는다 */
  private meshRequest: number | null = null;
  private part = WHOLE;
  private quiet = false;
  private meshSection: SectionMode = '3q';
  private meshError = '';
  private enabled = false;
  private section: SectionMode = '3q';
  private live = false;
  private cutIdx = 0;
  private target: number | null = null;
  private running = false;
  private showProgress = false;
  private lastYield = 0;
  private dirty = false;
  private hasMesh = false;
  private lastMesh = 0;
  private snapshots = new Map<number, unknown>();
  private snapBytes = 0;
  private targetId = 0;
  private ackId = 0;
  /** 솔리드가 한 번에 깎는 선분 수 — 기기 속도에 맞춰 한 번이 LATHE_MESH_SLICE_MS 안팎이 되게 바꾼다 */
  private meshChunk = 8;
  private stockReq = 0;
  // 단계별 계산(원본 v3.3.0, 밀링 솔리드): 구역마다 어디까지 깎았는지 따로 가지고, 멀리 뒤처지면 거친 소재를 먼저 깎아 보인다
  private zones: number[] = [];
  private zoneSnaps = new Map<number, (ReturnType<MeshStock['snapshotZone']> | undefined)[]>();
  private coarse: MeshStock | null = null;
  private coarseIdx = 0;
  private coarseFrom = 0;
  private coarseChunk = 32;
  private roughSeq: number | null | undefined = undefined;      // 거친 메쉬를 보낸 목표
  private targetAt = 0;
  private statusId = 0;
  private preview = false;
  private meshTimer: ReturnType<typeof setTimeout> | undefined;
  private meshCost = 0;
  private lastStatus = 0;
  /** 초고정밀 라이브러리를 불러오는 중 — 아직 깎지 않았으므로 목표에 닿았다고 알리지 않는다 */
  private loading = false;

  constructor(private readonly post: Post, private readonly gpuFactory: GpuStockFactory | null = null) {}

  handle(m: InMsg): void {
    switch (m.t) {
      case 'program': this.setProgram(m.source); break;
      case 'stock': this.preview = !!m.preview; this.quiet = !!m.quiet; this.part = m.part ?? WHOLE; this.setStock(m.bounds, m.resolution, m.enabled, m.gpu ?? null, m.mesh ?? null); break;
      case 'enabled': this.setEnabled(m.on); break;
      case 'live': this.live = m.on; break;
      case 'section':
        if (m.m !== this.section) { this.section = m.m; if (this.stock && this.enabled && !this.running) this.refreshMesh(); }
        break;
      case 'solid': this.postSolid(m.id, m.others); break;
      case 'target': this.setTarget(m.seq, m.show, m.id); break;
    }
  }

  private postSolid(id: number, others: { positions: Float32Array; indices: Uint32Array }[] = []): void {
    const s = this.stock instanceof LatheMeshStock && this.enabled ? this.stock.solidMesh(others) : null;
    this.post({ t: 'solid', id, positions: s?.positions ?? null, indices: s?.indices ?? null }, s ? [s.positions.buffer, s.indices.buffer] as Transferable[] : []);
  }

  private makeStock(): AnyStock | null {
    const program = this.program, bounds = this.stockBounds, res = this.stockResolution;
    if (!bounds) return null;
    const tol = this.meshRequest ?? MESH_CHORD_TOL;
    if (this.meshRequest !== null && program && (program.engine === 'lathe' || program.engine === 'lathe3d') && !('X' in bounds)) {
      const mm = meshModule();
      if (mm) return new LatheMeshStock(mm, bounds, program.engine === 'lathe3d', tol, this.part);
    }
    if (program?.engine === 'lathe3d') {
      const lb = bounds as LatheBounds;
      if ('X' in lb) return null;
      return new TurnMillStock(lb, res === null ? latheAutoResolution(lb) : res, turnmillVoxelResolution(lb, this.preview ? TURNMILL_PREVIEW_VOXELS : TURNMILL_TARGET_VOXELS));
    }
    if (program?.engine === 'lathe') {
      const lb = bounds as LatheBounds;
      return new LatheStock(lb, res === null ? latheAutoResolution(lb) : res);
    }
    const sb = bounds as Bounds;
    if (!('X' in sb)) return null; // 선반 소재 사양인데 밀링 프로그램: 만들지 않는다
    if (this.meshRequest !== null) {
      // 초고정밀 엔진: 3축은 Z-map처럼 생크까지, 경사면/5축은 복셀처럼 날장까지 깎는다(원본 MeshStock tall_tools)
      const mm = meshModule();
      if (mm) return new MeshStock(mm, sb, program?.engine !== 'voxel', tol, this.part);
    }
    if (program?.engine === 'voxel') return new VoxelStock(sb, res === null ? autoResolution3d(sb) : clampResolution3d(sb, res));
    if (this.gpuRequest) {
      const gs = this.gpuFactory?.(sb, resolutionForCells(sb, this.gpuRequest.max ? maxQualityCells(sb) : this.gpuRequest.cells ?? GPU_AUTO_CELLS, this.gpuRequest.zoom ? ZOOM_MIN_RESOLUTION : undefined)) ?? null;
      if (gs) { this.gpuFallback = ''; return gs; }
      this.gpuFallback = this.gpuFactory ? '이 기기에서 GPU를 쓸 수 없습니다' : '이 계산 경로는 GPU를 쓰지 않습니다';
    }
    return new ZMapStock(sb, res === null ? autoResolution(sb, 1_000_000, true) : res);
  }

  private static engineOf(s: AnyStock | null): string {
    if (s instanceof LatheMeshStock) return s.turnmill ? 'lathe3d' : 'lathe';
    if (s instanceof MeshStock) return s.tallTools ? 'zmap' : 'voxel';
    return s instanceof TurnMillStock ? 'lathe3d' : s instanceof LatheStock ? 'lathe' : s instanceof VoxelStock ? 'voxel' : s ? 'zmap' : '';
  }

  private static isSolid(s: AnyStock | null): s is MeshStock | LatheMeshStock { return s instanceof MeshStock || s instanceof LatheMeshStock; }

  private stockMatches(): boolean { return !!this.stock && SimEngine.engineOf(this.stock) === (this.program?.engine ?? 'zmap'); }

  private status(): EngineStatus {
    const s = this.stock;
    return {
      hasStock: !!s, busy: this.running, cells: s?.cellCount() ?? 0, nx: s?.nx ?? 0, ny: s?.ny ?? 0,
      nz: s instanceof VoxelStock || s instanceof TurnMillStock ? s.nz : 1, resolution: s?.resolution ?? 0, cutSegments: this.cutIdx,
      ack: this.ackId, rough: this.ackId === this.targetId || (this.roughSeq !== undefined && this.roughSeq === this.target) ? this.targetId : 0, fresh: !this.dirty && this.hasMesh, gpu: isGpuStock(s), gpuFallback: this.gpuFallback,
      mesh: SimEngine.isSolid(s), meshTris: SimEngine.isSolid(s) ? s.triangleCount() : 0, meshError: this.meshError, section: this.meshSection,
      ...(s instanceof LatheMeshStock && s.rapidHits.size ? { rapidHits: [...s.rapidHits] } : {}),
      rapidLines: s ? [...new Set(s.rapidWarnings.flatMap((w) => (w.src !== null ? [w.src] : [])))].sort((a, b) => a - b) : [],
    };
  }

  private postStatus(): void { this.statusId = this.targetId; this.post({ t: 'status', status: this.status() }); }

  /** 솔리드 계산 실패(메모리 부족 등) — 이유를 알리고 기본 엔진으로 처음부터 다시 한다 */
  private leaveSolid(e: unknown): void {
    this.meshRequest = null;
    this.fallBackToCpu('');
    this.meshError = `초고정밀 계산에 실패해 기본 엔진으로 계산합니다: ${errorText(e)}`;
  }

  private refreshMesh(): void {
    try { this.buildAndPost(); }
    catch (e) {
      if (SimEngine.isSolid(this.stock)) { this.leaveSolid(e); if (!this.running) void this.pump(); return; }
      this.dirty = false;
      this.meshError = `가공 형상 표시 오류: ${errorText(e)}`;
      this.postStatus();
    }
  }

  private buildAndPost(): void {
    const stock = this.stock;
    if (!stock || !this.enabled) { this.hasMesh = false; this.post({ t: 'mesh', mesh: null, status: this.status() }); return; }
    const colorOf = (id: number): readonly [number, number, number] => toolColorForIndex(id);
    if (isGpuStock(stock)) {
      this.hasMesh = true;
      this.lastMesh = performance.now();
      this.dirty = false;
      this.post({ t: 'mesh', mesh: null, gpu: stock, status: this.status() });
      return;
    }
    const live = this.live, t0 = performance.now();
    this.meshSection = this.section;
    let m: MeshData;
    if (stock instanceof LatheMeshStock) m = stock.buildMesh(colorOf, this.section);
    else if (stock instanceof MeshStock) m = stock.buildMesh(colorOf);
    else if (stock instanceof TurnMillStock) m = buildTurnMillMesh(stock, colorOf, live ? 50_000 : 150_000, this.section);
    else if (stock instanceof LatheStock) m = buildLatheMesh(stock, colorOf, live ? 300 : 500, this.section);
    else if (stock instanceof VoxelStock) {
      const vm = buildVoxelMesh(stock, live ? 50_000 : 150_000, true);
      const fin = finishMesh(vm.positions, vm.cid, vm.faces, colorOf);
      m = { ...fin, edges: vm.edges };
    } else m = buildSimMesh(stock, colorOf, SIM_DISPLAY_GRID_MAX_SAFE, true);
    this.hasMesh = true;
    this.lastMesh = performance.now();
    this.meshCost = this.lastMesh - t0;
    this.dirty = false;
    this.post({ t: 'mesh', mesh: m, status: this.status() }, [m.positions.buffer, m.colors.buffer, m.indices.buffer, m.edges.buffer, ...(m.walls ?? []).map((w) => w.positions.buffer)] as Transferable[]);
  }

  /** 엔진이 쥔 GPU 자원을 놓는다 */
  release(): void { this.disposeStock(); this.stock = null; }

  private dropCoarse(): void {
    try { this.coarse?.dispose(); } catch { /* 메모리 부족으로 멈춘 WebAssembly 객체 */ }
    this.coarse = null;
  }

  private disposeStock(): void {
    this.dropCoarse();
    if (!isGpuStock(this.stock) && !SimEngine.isSolid(this.stock)) return;
    try { this.stock.dispose(); } catch { /* 메모리 부족으로 멈춘 WebAssembly 객체는 놓지 못할 수 있다 */ }
  }

  /** GPU 소재가 계산 도중 실패했을 때(공구 형상을 모름·문맥 손실 등) 기본 엔진으로 처음부터 다시 한다 */
  private fallBackToCpu(why: string): void {
    this.disposeStock();
    this.gpuRequest = null;
    this.stock = this.makeStock();
    this.gpuFallback = why;
    this.resetState();
    this.dirty = true;
  }

  private resetState(): void {
    this.snapshots.clear();
    this.snapBytes = 0;
    this.cutIdx = 0;
    this.dropCoarse();
    this.zones = Array.from({ length: REFINE_ZONES }, () => 0);
    this.zoneSnaps.clear();
    this.roughSeq = undefined;
    this.stock?.reset();
  }

  private targetIndex(): number {
    if (!this.program || this.target === null) return 0;
    const s = this.program.seg.seq1;
    let lo = 0, hi = this.program.seg.count;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (s[mid]! <= this.target) lo = mid + 1; else hi = mid; }
    return lo;
  }

  private setProgram(source: SimSource | null): void {
    this.program = !source ? null : source.kind === 'lathe' ? buildLatheProgram(source.res, source.geometry) : buildSimProgram(source.res, source.shapes);
    if (this.stockBounds && !this.stockMatches()) { this.disposeStock(); this.stock = this.makeStock(); this.enabled = this.enabled && !!this.stock; }
    if (this.stock) this.resetState();
    if (this.enabled) { this.ackId = 0; void this.pump(); }
    else this.postStatus();
  }

  private setStock(bounds: Bounds | LatheBounds | null, resolution: number | null, on: boolean, gpu: { cells: number | null; zoom?: boolean; max?: boolean } | null, mesh: number | null = null): void {
    if (mesh !== null && !meshModule() && bounds) {
      // 초고정밀 엔진 라이브러리(WebAssembly)를 처음 쓸 때 불러온 뒤 다시 정한다. 못 불러오면 기본 엔진으로.
      // 기다리는 동안 예전 소재를 깎아 보내지 않게 비워 두고, 그 사이 다른 소재 요청이 오면 이 요청은 버린다.
      const req = ++this.stockReq;
      this.meshError = '';
      this.disposeStock();
      this.stock = null; this.stockBounds = null; this.enabled = false; this.resetState();
      this.loading = true;
      loadMeshModule().then(
        () => { if (req === this.stockReq) this.setStock(bounds, resolution, on, gpu, mesh); },
        () => {
          if (req !== this.stockReq) return;
          this.setStock(bounds, resolution, on, gpu, null);
          this.meshError = `초고정밀 엔진을 불러오지 못했습니다: ${meshLoadError()}`;
          this.postStatus();
        },
      );
      return;
    }
    this.stockReq++;
    this.loading = false;
    this.ackId = 0;                 // 새 소재는 아직 목표까지 깎지 않았다
    this.meshRequest = mesh;
    this.meshError = '';
    this.stockBounds = bounds;
    this.stockResolution = resolution;
    this.gpuRequest = gpu;
    this.gpuFallback = '';
    this.disposeStock();
    this.stock = this.makeStock();
    this.resetState();
    this.enabled = on && !!this.stock;
    if (!this.enabled) this.showProgress = false;
    if (!this.stock) { this.hasMesh = false; this.post({ t: 'mesh', mesh: null, status: this.status() }); return; }
    this.refreshMesh();
    void this.pump();
  }

  private setEnabled(on: boolean): void {
    this.enabled = on && !!this.stock;
    if (!this.enabled) { this.post({ t: 'mesh', mesh: null, status: this.status() }); return; }
    void this.pump();
  }

  private setTarget(seq: number | null, show: boolean, id: number): void {
    this.targetId = id;
    if (show && (this.enabled || this.loading)) this.showProgress = true;   // 라이브러리를 불러오는 중에 온 요청도 진행률을 알린다
    if (this.target === seq && !show) { if (!this.running && !this.loading) { this.ackId = id; this.postStatus(); } return; }
    if (this.target !== seq) { this.targetAt = performance.now(); this.roughSeq = undefined; }
    this.target = seq;
    if (this.enabled) void this.pump();
    else if (!this.loading) { this.ackId = id; this.postStatus(); }
  }

  /** 밀링 솔리드를 조금 깎는다(한 번에 LATHE_MESH_SLICE_MS 안팎). 모든 구역이 목표까지 왔으면 true */
  private meshStep(stock: MeshStock, sp: SimProgram, want: number): boolean {
    const z = this.zones, tilted = sp.engine === 'voxel';
    const cut = (s: MeshStock, from: number, chunk: number, zone: number): number => {
      let end = Math.min(want, from + chunk);
      for (const pos of sp.snapPositions) if (pos > from && pos < end) { end = pos; break; }
      s.cutRange(sp.seg, sp.tools as never, from, end, tilted ? sp.axes0 : null, tilted ? sp.axes1 : null, zone);
      return end;
    };
    const paced = (chunk: number, max: number, run: () => void): number => {
      const t0 = performance.now();
      run();
      const ms = performance.now() - t0;
      return ms > LATHE_MESH_SLICE_MS ? Math.max(8, chunk >> 1) : ms < LATHE_MESH_SLICE_MS / 4 ? Math.min(max, chunk * 2) : chunk;
    };
    z.forEach((at, k) => {
      if (at <= want) return;
      // 뒤로: 이 구역의 가장 가까운 스냅샷에서 다시 시작
      let best = 0;
      for (const [pos, list] of this.zoneSnaps) if (pos <= want && pos > best && list[k]) best = pos;
      stock.restoreZone(k, best ? this.zoneSnaps.get(best)![k]! : null);
      z[k] = best;
      this.dirty = true;
    });
    if (this.coarse && this.coarseIdx > want) this.dropCoarse();
    this.cutIdx = Math.min(...z);
    if (this.cutIdx === want) { this.dropCoarse(); return true; }
    this.dirty = true;
    if (!this.coarse && want - this.cutIdx >= REFINE_MIN_SEGMENTS) { this.coarse = stock.coarse(); this.coarseIdx = this.coarseFrom = this.cutIdx; }
    if (this.coarse && this.coarseIdx < want) {
      this.coarseChunk = paced(this.coarseChunk, MESH_CHUNK_MAX, () => { this.coarseIdx = cut(this.coarse!, this.coarseIdx, this.coarseChunk, -1); });
      return false;
    }
    if (this.coarse && this.roughSeq !== this.target && (this.showProgress || performance.now() - this.targetAt >= ROUGH_SETTLE_MS)) { this.postRough(stock, want); return false; }
    const k = z.findIndex((at) => at < want);
    if (sp.snapPositions.includes(z[k]!) && z[k]! > 0) {
      const list = this.zoneSnaps.get(z[k]!) ?? [];
      const bytes = stock.cellCount() * 60 / REFINE_ZONES;
      if (!list[k] && this.snapBytes + bytes <= SNAPSHOT_MEMORY_BYTES) { list[k] = stock.snapshotZone(k); this.zoneSnaps.set(z[k]!, list); this.snapBytes += bytes; }
    }
    this.meshChunk = paced(this.meshChunk, MESH_CHUNK_MAX, () => { z[k] = cut(stock, z[k]!, this.meshChunk, k); });
    // 구역 하나를 다 다듬을 때마다 화면을 바꾼다(마지막 구역은 끝맺음에서 보낸다)
    if (z[k] === want && this.coarse && this.roughSeq === this.target && z.some((at) => at < want)) this.postRough(stock, want);
    this.cutIdx = Math.min(...z);
    return false;
  }

  /** 아직 다 다듬지 않은 형상을 보낸다: 끝난 구역은 고른 오차, 나머지는 거친 솔리드 */
  private postRough(stock: MeshStock, want: number): void {
    this.roughSeq = this.target;
    this.hasMesh = true;
    this.lastMesh = performance.now();
    const m = stock.buildMesh((id) => toolColorForIndex(id), this.zones.map((at) => (at === want ? null : this.coarse)));
    this.statusId = this.targetId;
    this.post({ t: 'mesh', mesh: m, status: this.status() }, [m.positions.buffer, m.colors.buffer, m.indices.buffer, m.edges.buffer] as Transferable[]);
  }

  private meshPct(want: number): number {
    const span = Math.max(1, want - (this.coarse ? this.coarseFrom : 0));
    const rough = this.coarse ? (this.coarseIdx - this.coarseFrom) / span : 1;
    const fine = this.zones.reduce((n, at) => n + Math.max(0, at - (this.coarse ? this.coarseFrom : 0)) / span, 0) / this.zones.length;
    return this.coarse ? ROUGH_SHARE * rough + (1 - ROUGH_SHARE) * fine : fine;
  }

  private async pump(): Promise<void> {
    if (this.running) return;
    this.running = true;
    let runFrom = this.cutIdx;
    this.lastYield = performance.now();
    try {
     for (;;) {
      while (this.stock && this.program && this.enabled) {
        const stock = this.stock, program = this.program;
        const want = this.targetIndex();
        if (stock instanceof MeshStock && this.quiet) {
          let done: boolean;
          try { done = this.meshStep(stock, program as SimProgram, want); }
          catch (e) { this.leaveSolid(e); runFrom = 0; continue; }
          if (done) break;
          const now = performance.now();
          if (now - this.lastYield > 30) {
            if (this.statusId !== this.targetId || (!this.showProgress && now - this.lastStatus > 250)) { this.lastStatus = now; this.postStatus(); }
            if (this.showProgress) this.post({ t: 'progress', busy: true, pct: Math.min(1, this.meshPct(want)) });
            await new Promise<void>((r) => setTimeout(r, 0));
            this.lastYield = performance.now();
          }
          continue;
        }
        if (want < this.cutIdx) runFrom = 0;
        if (want < this.cutIdx) {
          // 뒤로: 가장 가까운 스냅샷에서 다시 시작
          let best = -1;
          for (const pos of this.snapshots.keys()) if (pos <= want && pos > best) best = pos;
          if (best >= 0) { (stock as { restore(s: unknown): void }).restore(this.snapshots.get(best)); this.cutIdx = best; } else { stock.reset(); this.cutIdx = 0; }
          this.dirty = true;
        }
        if (this.cutIdx === want) break;
        const snapAt = program.snapPositions;
        const bytes = SimEngine.isSolid(stock) ? stock.cellCount() * 60 + 64 : stock.cellCount() * (stock instanceof VoxelStock || stock instanceof LatheStock || stock instanceof TurnMillStock ? 2 : 6);
        if (!isGpuStock(stock) && snapAt.includes(this.cutIdx) && !this.snapshots.has(this.cutIdx) && this.snapBytes + bytes <= SNAPSHOT_MEMORY_BYTES) {
          this.snapshots.set(this.cutIdx, stock.snapshot());
          this.snapBytes += bytes;
        }
        // 선삭은 빠르고 턴밀은 느리다: 바뀌는 자리에서 끊고 묶음을 다시 작게 시작한다
        const mill = stock instanceof LatheMeshStock ? (program as LatheProgram).mill : null;
        if (mill && mill[this.cutIdx] && (this.cutIdx === 0 || !mill[this.cutIdx - 1])) this.meshChunk = Math.min(this.meshChunk, 16);
        // 3D 복셀·턴밀은 한 선분이 무거워 작게 나눈다(메시지를 받을 틈을 주기 위해서이기도 하다)
        const chunk = SimEngine.isSolid(stock) ? this.meshChunk : stock instanceof VoxelStock || stock instanceof TurnMillStock ? 150 : isGpuStock(stock) ? stock.chunk : SIM_CHUNK_SEGMENTS;
        let end = Math.min(want, this.cutIdx + chunk);
        for (const pos of snapAt) if (pos > this.cutIdx && pos < end) { end = pos; break; }
        const from = this.cutIdx;
        if (mill) for (let i = from + 1; i < end; i++) if (mill[i] !== mill[from]) { end = i; break; }
        if (SimEngine.isSolid(stock)) {
          const t0 = performance.now();
          try {
            if (stock instanceof LatheMeshStock) stock.cutRange(program as LatheProgram, from, end);
            else {
              const sp = program as SimProgram, tilted = sp.engine === 'voxel';
              stock.cutRange(sp.seg, sp.tools as never, from, end, tilted ? sp.axes0 : null, tilted ? sp.axes1 : null);
            }
          } catch (e) { this.leaveSolid(e); runFrom = 0; continue; }
          const ms = performance.now() - t0;
          if (ms > LATHE_MESH_SLICE_MS * 1.5) this.meshChunk = Math.max(8, this.meshChunk >> 1);
          else if (ms < LATHE_MESH_SLICE_MS / 2 && end - from === this.meshChunk) this.meshChunk = Math.min(MESH_CHUNK_MAX, this.meshChunk * 2);
        } else if (stock instanceof TurnMillStock) stock.cutRange(program as LatheProgram, from, end);
        else if (stock instanceof LatheStock) stock.cutRange(program.seg, program.tools as (LatheTool | null)[], from, end, { pitch: (program as LatheProgram).threadPitch, height: (program as LatheProgram).threadHeight });
        else if (stock instanceof VoxelStock) stock.cutRange(program.seg, program.tools as never, (program as SimProgram).axes0, (program as SimProgram).axes1, from, end);
        else {
          try { stock.cutRange(program.seg, program.tools as never, from, end); }
          catch (e) {
            if (!isGpuStock(stock)) throw e;
            this.fallBackToCpu((e as Error).message);
            runFrom = 0;
            continue;
          }
        }
        this.cutIdx = end;
        this.dirty = true;
        const nowMs = performance.now();
        if ((this.live || this.showProgress) && !this.quiet && nowMs - this.lastMesh > (stock instanceof TurnMillStock || (stock instanceof LatheMeshStock && stock.tiles) ? 1500 : this.showProgress ? 350 : LIVE_MESH_INTERVAL_MS)) this.refreshMesh();
        // 30ms 마다 한 번 양보해 새 요청(목표 변경 등)을 받고 진행률을 알린다
        if (this.cutIdx !== want && nowMs - this.lastYield > 30) {
          if (!this.showProgress && nowMs - this.lastStatus > 250) { this.lastStatus = nowMs; this.postStatus(); }   // 재생이 '아직 계산 중'인 줄 알게
          if (this.showProgress) this.post({ t: 'progress', busy: true, pct: Math.min(1, (this.cutIdx - runFrom) / Math.max(1, want - runFrom)) });
          await new Promise<void>((r) => setTimeout(r, 0));
          this.lastYield = performance.now();
        }
      }
      // GPU 급속 선분 질의는 작업이 끝난 뒤에야 결과가 나온다 — 다 모일 때까지 기다린다
      const last = this.stock;
      if (isGpuStock(last)) { try { await last.settle(); } catch { /* 문맥이 사라졌으면 경고 없이 넘어간다 */ } }
      // 기다리는 사이 목표가 바뀌었으면(이 동안 들어온 요청은 running 때문에 무시됐다) 이어서 깎는다
      if (!this.stock || !this.program || !this.enabled || this.cutIdx === this.targetIndex()) break;
     }
    } catch (e) {
      this.meshError = `가공 형상 계산 오류: ${errorText(e)}`;      // 조용히 멈추지 않고 화면에 알린다
    } finally {
      this.running = false;
      this.ackId = this.targetId;
    }
    clearTimeout(this.meshTimer);
    const finished = this.showProgress;
    if (this.showProgress) { this.showProgress = false; this.post({ t: 'progress', busy: false, pct: 1 }); }
    // 재생 중에는 목표마다 메쉬를 다시 만들지 않는다: 깎은 것만 먼저 알려 재생을 잇고, 메쉬는 만드는 시간의 두 배 간격으로 보낸다
    const gap = Math.max(LIVE_MESH_INTERVAL_MS, this.meshCost * 2) - (performance.now() - this.lastMesh);
    if (this.live && !finished && this.hasMesh && this.dirty && !isGpuStock(this.stock) && gap > 0) {
      this.meshTimer = setTimeout(() => { if (!this.running && this.dirty && this.stock && this.enabled) this.refreshMesh(); }, gap);
      this.postStatus();
      return;
    }
    if (this.dirty || !this.hasMesh) this.refreshMesh();
    else this.postStatus();
  }
}
