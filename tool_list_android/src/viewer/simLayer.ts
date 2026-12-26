// 가공 형상(소재) 층 — 계산은 Web Worker(SimEngine)에서 하고, 여기서는 결과 메시를 화면(THREE)에 올린다.
// Worker 를 못 만드는 환경이면 같은 엔진을 메인 스레드에서 돌린다.
import * as THREE from 'three';
import type { SimProgram } from '../sim/segments';
import type { Bounds } from '../sim/stock';
import type { LatheBounds, SectionMode } from '../sim/latheStock';
import type { LatheProgram } from '../sim/latheSegments';
import { SimEngine, type EngineStatus, type GpuStockLike, type InMsg, type MeshData, type OutMsg, type SimSource } from '../sim/simEngine';
import { writeStlBinary } from '../sim/stl';
import { clipZoomBounds, ZOOM_CELLS, ZOOM_CPU_CELLS, type ZoomRegion } from '../sim/zoomRegion';
import { resolutionForCells } from '../sim/gpuCells';
import { setGpuAvailability, type SimResolution } from '../sim/resolutionKeys';
import { buildSimMesh } from '../sim/mesh';
import { GpuSurface, GpuZMapStock, gpuProbe, type GpuProbe } from '../sim/zmapGpu';
import { toolColorForIndex } from './segments';

export type { SimSource } from '../sim/simEngine';

export interface SimStatus {
  enabled: boolean;
  live: boolean;
  busy: boolean;
  cells: number;
  nx: number;
  ny: number;
  nz: number;
  engine: 'zmap' | 'voxel' | 'lathe' | 'lathe3d';
  resolution: number;
  /** 고해상도 엔진(GPU)으로 깎고 있나 / 요청했지만 못 써서 기본 엔진으로 간 이유 */
  gpu: boolean;
  gpuFallback: string;
  /** 초고정밀 엔진(솔리드)인가 · 삼각형 수 · 못 쓸 때 이유 (원본 v2.9.0) */
  mesh: boolean;
  meshTris: number;
  meshError: string;
  /** 확대 고정밀(보이는 영역만 더 작은 셀) 중인가 */
  zoom: boolean;
  cutSegments: number;
  totalSegments: number;
  tilted: number;
  excluded: string[];
  noToolMoves: number;
  rapidLines: number[];
  hasStock: boolean;
}

export interface SimLayer {
  /** p: 화면 쪽 요약(구간 수·제외 공구 등), source: 엔진이 같은 프로그램을 다시 만들 입력 */
  setProgram(p: SimProgram | LatheProgram | null, source: SimSource | null): void;
  /** resolution null = 기본 엔진 자동, 숫자 = 기본 엔진 셀 크기(mm), { gpu } = 고해상도 엔진(긴 변 칸 수, null이면 자동) */
  setStock(bounds: Bounds | LatheBounds | null, resolution: SimResolution, enabled: boolean): void;
  /** 확대 고정밀: region(XY)만 더 작은 셀로 다시 계산. 쓸 수 없으면(경사·5축·선반·소재 밖) false */
  setZoom(region: ZoomRegion | null): boolean;
  canZoom(): boolean;
  setEnabled(on: boolean): void;
  setLive(on: boolean): void;
  /** 선반 소재 단면: 3/4 · 1/2 · 원통(전체) */
  setSection(m: SectionMode): void;
  /** 가공 형상을 바이너리 STL 로. 형상이 없으면 null. 선반 솔리드는 단면 보기와 상관없이 전체 형상이다 */
  exportStl(): Promise<Uint8Array | null>;
  /** 목표 seq 까지 깎는다(null 이면 아무 것도 안 깎은 상태) */
  setTarget(seq: number | null, showProgress?: boolean): void;
  status(): SimStatus;
  hasStock(): boolean;
  /** 계산이 목표 위치를 아직 못 따라온 상태 (재생을 잠깐 기다리게 하는 용도) */
  lagging(): boolean;
  /** 계산 스레드가 마지막으로 소식을 보낸 시각(performance.now) — 멈춘 것과 느린 것을 가른다 */
  heardAt(): number;
  dispose(): void;
}

/** pct: 0~1, busy=false 이면 끝난 것. solid: 기본 엔진 형상을 먼저 보여 주고 솔리드를 마저 계산하는 중 */
export type SimProgress = (busy: boolean, pct: number, solid: boolean) => void;

/** 이 시간 동안 목표가 그대로면(재생이 멈추면) 기본 엔진 형상을 솔리드로 바꾼다 */
const SETTLE_MS = 400;
/** 솔리드가 이만큼 못 따라오면 기본 엔진 형상으로 바꿔 보인다 */
const BEHIND_MS = 500;

const EMPTY: EngineStatus = { hasStock: false, busy: false, cells: 0, nx: 0, ny: 0, nz: 1, resolution: 0, cutSegments: 0, rapidLines: [], gpu: false, gpuFallback: '', mesh: false, meshTris: 0, meshError: '', ack: 0, fresh: false };

/** 소재 범위가 지금 프로그램 종류에 맞아 소재를 만들 수 있나 (SimEngine.makeStock 의 null 조건과 같다) */
function canMake(program: SimProgram | LatheProgram | null, bounds: Bounds | LatheBounds | null): boolean {
  if (!bounds) return false;
  const lathe = program?.engine === 'lathe' || program?.engine === 'lathe3d';
  return lathe ? !('X' in bounds) : 'X' in bounds;
}

/** 프로그램에 나오는 색 id 개수(팔레트 크기) */
function colorCountOf(program: SimProgram | LatheProgram | null): number {
  if (!program) return 1;
  let max = 0;
  const c = program.seg.color;
  for (let i = 0; i < program.seg.count; i++) if (c[i]! > max) max = c[i]!;
  return Math.min(max + 1, 4096);
}

export function createSimLayer(parent: THREE.Object3D, onChange: () => void, onProgress: SimProgress = () => {}, renderer: THREE.WebGLRenderer | null = null): SimLayer {
  const group = new THREE.Group();
  group.renderOrder = -1;
  parent.add(group);
  let mesh: THREE.Mesh | null = null;
  let edges: THREE.LineSegments | null = null;

  let program: SimProgram | LatheProgram | null = null;
  let bounds: Bounds | LatheBounds | null = null;
  let enabled = false;
  let live = false;
  let remote: EngineStatus = EMPTY;
  let sentId = 0;
  let heardAt = 0;

  // 고해상도 엔진(GPU): 이 화면의 WebGL 문맥을 같이 써야 하므로 메인 스레드에서 돈다(기본 엔진은 Worker).
  const probe: GpuProbe | null = renderer ? gpuProbe(renderer) : null;
  setGpuAvailability(!!probe?.ok, probe ? probe.reason : 'WebGL 화면이 없습니다', probe?.renderer ?? '');
  let surface: GpuSurface | null = null;
  let gpuStock: GpuStockLike | null = null;
  let useGpu = false;
  let lastSource: SimSource | null = null;

  const disposeMesh = (): void => {
    for (const o of [mesh, edges]) {
      if (!o) continue;
      group.remove(o);
      o.geometry.dispose();
      (o.material as THREE.Material).dispose();
    }
    mesh = null;
    edges = null;
  };
  const hideGpu = (): void => { if (surface) surface.visible = false; gpuStock = null; };

  const showGpu = (stock: GpuStockLike): void => {
    disposeMesh();
    gpuStock = stock;
    if (!surface) { surface = new GpuSurface(); group.add(surface); }
    surface.visible = true;
    try { surface.update(stock as GpuZMapStock, toolColorForIndex, colorCountOf(program)); }
    catch { /* 그리기 실패는 화면만 비운다(다음 갱신에서 다시 시도) */ }
    group.visible = true;
  };

  const showMesh = (m: MeshData): void => {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(m.positions, 3));
    geo.setAttribute('color', new THREE.BufferAttribute(m.colors, 3));
    geo.setIndex(new THREE.BufferAttribute(m.indices, 1));
    const egeo = new THREE.BufferGeometry();
    egeo.setAttribute('position', new THREE.BufferAttribute(m.edges, 3));
    disposeMesh();
    mesh = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({
      vertexColors: true, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1,
    }));
    edges = new THREE.LineSegments(egeo, new THREE.LineBasicMaterial({ color: new THREE.Color(0.16, 0.22, 0.32) }));
    group.add(mesh, edges);
    group.visible = true;
  };

  const solidWait = new Map<number, (m: { positions: Float32Array | null; indices: Uint32Array | null }) => void>();
  let solidId = 0;

  const onMessage = (m: OutMsg, from: 'cpu' | 'gpu'): void => {
    heardAt = performance.now();
    if (m.t === 'solid') { solidWait.get(m.id)?.(m); solidWait.delete(m.id); return; }
    if ((from === 'gpu') !== useGpu) return;      // 지금 쓰지 않는 엔진의 늦은 메시지는 버린다
    if (m.t === 'progress') { onProgress(m.busy, m.pct, previewOn); return; }
    remote = m.status;
    if (previewOn) {
      if (m.t === 'mesh') solidData = m.mesh;
      pick();
      onChange();
      return;
    }
    if (m.t === 'mesh') {
      if (m.gpu && enabled) { showGpu(m.gpu); }
      else if (m.mesh && enabled) { hideGpu(); showMesh(m.mesh); }
      else { disposeMesh(); hideGpu(); group.visible = false; }
    }
    onChange();
  };

  // 초고정밀(솔리드)은 휴대폰에서 재생보다 훨씬 느리다. 기본 엔진을 따로 함께 돌려 재생·즉시 보기에는 그 형상을 바로
  // 보여 주고, 솔리드가 같은 위치까지 다 깎으면 솔리드로 바꾼다. 솔리드가 재생을 따라오면 계속 솔리드로 보인다.
  let previewOn = false;
  let previewData: MeshData | null = null, solidData: MeshData | null = null;
  let previewAck = 0;
  let shown: MeshData | null = null;
  let showingSolid = false;
  let targetAt = 0, behindSince = 0;
  let pickTimer: ReturnType<typeof setTimeout> | undefined;
  const pick = (): void => {
    clearTimeout(pickTimer);
    if (!previewOn) return;
    const now = performance.now();
    const caught = remote.ack === sentId && remote.fresh && !!solidData;
    if (caught) behindSince = 0; else if (!behindSince) behindSince = now;
    if (caught && now - targetAt >= SETTLE_MS) showingSolid = true;
    else if (!caught && now - behindSince >= BEHIND_MS) showingSolid = false;
    if (caught !== showingSolid) pickTimer = setTimeout(pick, 120);
    const want = (showingSolid ? solidData : null) ?? previewData ?? solidData;
    if (!enabled || !want) { disposeMesh(); group.visible = false; shown = null; dirtyView(); return; }
    if (want !== shown) { shown = want; hideGpu(); showMesh(want); dirtyView(); }
  };
  const dirtyView = (): void => onChange();
  let sendPreview: ((m: InMsg) => void) | null = null;
  let stopPreview = (): void => {};
  const onPreview = (m: OutMsg): void => {
    if (!previewOn || m.t === 'progress' || m.t === 'solid') return;
    previewAck = m.status.ack;
    heardAt = performance.now();
    if (m.t === 'mesh') previewData = m.mesh;
    pick();
  };
  const startPreview = (): ((m: InMsg) => void) => {
    if (!sendPreview) {
      const w = spawn(onPreview);
      sendPreview = w.send; stopPreview = w.stop;
      sendPreview({ t: 'live', on: live });
      if (sectionMode) sendPreview({ t: 'section', m: sectionMode });
      if (lastSource) sendPreview({ t: 'program', source: lastSource });
    }
    return sendPreview;
  };
  const endPreview = (): void => {
    clearTimeout(pickTimer);
    stopPreview(); stopPreview = () => {}; sendPreview = null;
    previewOn = false; previewData = null; solidData = null; shown = null; showingSolid = false;
  };
  let sectionMode: SectionMode | null = null;
  let crashed = '';

  // Worker 로 계산한다. 못 만들면(오래된 WebView 등) 같은 엔진을 메인 스레드에서 돌린다.
  function spawn(on: (m: OutMsg) => void): { send: (m: InMsg) => void; stop: () => void } {
    try {
      const worker = new Worker(new URL('../sim/simWorker.ts', import.meta.url), { type: 'module' });
      worker.onmessage = (e: MessageEvent<OutMsg>) => on(e.data);
      worker.onerror = (e) => { crashed = `가공 형상 계산 스레드 오류: ${e.message || '알 수 없음'}`; onChange(); };
      return { send: (m) => worker.postMessage(m), stop: () => worker.terminate() };
    } catch {
      const engine = new SimEngine(on);
      return { send: (m) => engine.handle(m), stop: () => engine.release() };
    }
  }
  const { send: sendCpu, stop: terminate } = spawn((m) => onMessage(m, 'cpu'));
  let gpuEngine: SimEngine | null = null;
  const gpuFactory = (b: Bounds, res: number): GpuStockLike | null => {
    if (!renderer || !probe?.ok) return null;
    try { return new GpuZMapStock(renderer, b, res); } catch { return null; }
  };
  const ensureGpuEngine = (): SimEngine => {
    if (!gpuEngine) {
      gpuEngine = new SimEngine((m) => onMessage(m, 'gpu'), gpuFactory);
      if (lastSource) gpuEngine.handle({ t: 'program', source: lastSource });
    }
    return gpuEngine;
  };
  /** 지금 쓰는 엔진으로 보낸다 */
  const send = (m: InMsg): void => { if (useGpu) ensureGpuEngine().handle(m); else sendCpu(m); };

  let req: { bounds: Bounds | LatheBounds | null; resolution: SimResolution; on: boolean } | null = null;
  let zoomed = false;
  let lastSeq: number | null = null;
  const isMeshRes = (r: SimResolution): boolean => typeof r === 'object' && r !== null && 'mesh' in r;
  const applyStock = (b: Bounds | LatheBounds | null, resolution: SimResolution, on: boolean, zoom: boolean): void => {
    bounds = b;
    enabled = on && canMake(program, b);
    if (!canMake(program, b)) { disposeMesh(); hideGpu(); group.visible = false; }
    const wantMesh = typeof resolution === 'object' && resolution !== null && 'mesh' in resolution && !zoom;
    const wantGpu = typeof resolution === 'object' && resolution !== null && 'gpu' in resolution && !!probe?.ok && !!b && 'X' in b;
    if (wantGpu !== useGpu) {
      // 엔진이 바뀌면 쓰던 쪽 소재를 놓는다
      send({ t: 'stock', bounds: null, resolution: null, enabled: false });
      disposeMesh(); hideGpu();
      useGpu = wantGpu;
    }
    const cpuRes = typeof resolution === 'object' ? null : resolution;
    crashed = '';
    endPreview();
    if (wantMesh && canMake(program, b)) {
      const go = startPreview();
      previewOn = true;
      go({ t: 'stock', bounds: b, resolution: null, enabled: on, preview: true });
    }
    send({ t: 'stock', bounds: b, resolution: cpuRes, enabled: on, mesh: wantMesh, gpu: wantGpu ? { cells: (resolution as { gpu: number | null }).gpu, zoom, max: !zoom && !!(resolution as { max?: boolean }).max } : null });
  };

  return {
    setProgram(p, source) {
      program = p;
      lastSource = source;
      if (bounds && !canMake(program, bounds)) enabled = false;
      sendCpu({ t: 'program', source });          // 두 엔진 모두 같은 프로그램을 가진다(엔진을 바꿔도 다시 보낼 필요가 없게)
      gpuEngine?.handle({ t: 'program', source });
      if (previewOn) { solidData = null; previewData = null; behindSince = 0; sendPreview?.({ t: 'program', source }); }
    },
    setStock(b, resolution, on) {
      req = { bounds: b, resolution, on };
      zoomed = false;
      applyStock(b, resolution, on, false);
    },
    // 초고정밀(솔리드)은 셀이 없어 확대 고정밀을 쓰지 않는다(원본 can_quality_zoom과 같다)
    canZoom: () => !!req && !!req.bounds && 'X' in req.bounds && program?.engine === 'zmap' && !isMeshRes(req.resolution),
    setZoom(region) {
      if (!region) {
        if (!zoomed || !req) return false;
        zoomed = false;
        applyStock(req.bounds, req.resolution, req.on, false);
        return true;
      }
      if (!req || !req.bounds || !('X' in req.bounds) || program?.engine !== 'zmap' || isMeshRes(req.resolution)) return false;
      const clipped = clipZoomBounds(req.bounds as Bounds, region);
      if (!clipped) return false;
      zoomed = true;
      // GPU가 되면 4096 칸(셀 0.002mm까지), 안 되면 기본 엔진 1200 칸
      const res: SimResolution = probe?.ok ? { gpu: ZOOM_CELLS } : resolutionForCells(clipped, ZOOM_CPU_CELLS, 0.01);
      applyStock(clipped, res, req.on, true);
      return true;
    },
    setEnabled(on) {
      enabled = on && canMake(program, bounds);
      group.visible = enabled;
      send({ t: 'enabled', on });
      if (previewOn) { sendPreview?.({ t: 'enabled', on }); pick(); }
      onChange();
    },
    setLive(on) { live = on; sendCpu({ t: 'live', on }); gpuEngine?.handle({ t: 'live', on }); sendPreview?.({ t: 'live', on }); },
    setSection(m) { sectionMode = m; sendPreview?.({ t: 'section', m }); sendCpu({ t: 'section', m }); gpuEngine?.handle({ t: 'section', m }); },
    setTarget(seq, show = false) {
      const m: InMsg = { t: 'target', seq, show, id: ++sentId };
      if (seq !== lastSeq) { lastSeq = seq; targetAt = performance.now(); }
      send(m);
      if (previewOn) { sendPreview?.(m); pick(); }
    },
    heardAt: () => heardAt,
    lagging: () => enabled && canMake(program, bounds) && remote.ack !== sentId && !(previewOn && previewAck === sentId),
    status() {
      const engine = (program?.engine ?? 'zmap') as SimStatus['engine'];
      return {
        enabled, live, busy: remote.busy || (previewOn && remote.ack !== sentId), cells: remote.cells, nx: remote.nx, ny: remote.ny, nz: remote.nz, engine,
        resolution: remote.resolution, gpu: remote.gpu, gpuFallback: remote.gpuFallback, mesh: remote.mesh, meshTris: remote.meshTris, meshError: remote.meshError || crashed, zoom: zoomed, cutSegments: remote.cutSegments, totalSegments: program?.seg.count ?? 0,
        tilted: program?.tilted ?? 0, excluded: program?.excluded ?? [], noToolMoves: program?.noToolMoves ?? 0,
        rapidLines: remote.rapidLines, hasStock: canMake(program, bounds),
      };
    },
    hasStock: () => canMake(program, bounds),
    async exportStl() {
      if (gpuStock && enabled && useGpu) {
        // GPU 상태를 읽어 와 기본 엔진과 같은 방식으로 메시로 만든다(STL은 표시보다 격자를 줄여 크기를 억제한다)
        (gpuStock as GpuZMapStock).sync();
        const m = buildSimMesh(gpuStock, toolColorForIndex, 1000, false);
        return writeStlBinary(m.positions, m.indices);
      }
      if (previewOn && enabled) {
        // 미리 보기 형상이 아니라 다 깎은 솔리드를 저장한다. 기다리는 사이 소재·프로그램이 바뀌면 그만둔다.
        const was = req, src = lastSource;
        while (remote.ack !== sentId || !remote.fresh || !solidData) {
          await new Promise((r) => setTimeout(r, 200));
          if (!previewOn || !enabled || req !== was || lastSource !== src || crashed) return null;
        }
        if (program?.engine !== 'lathe' && program?.engine !== 'lathe3d') return writeStlBinary(solidData.positions, solidData.indices);
      }
      for (let i = 0; i < 50 && enabled && mesh && !remote.fresh; i++) await new Promise((r) => setTimeout(r, 100));   // 재생 중 미뤄 둔 메쉬
      if (!mesh || !enabled) return null;
      if (remote.mesh && (program?.engine === 'lathe' || program?.engine === 'lathe3d')) {
        // 화면 메쉬는 단면을 잘라 낸 것이라 계산 스레드에 닫힌 전체 형상을 따로 받는다
        const id = ++solidId;
        const s = await new Promise<{ positions: Float32Array | null; indices: Uint32Array | null }>((r) => { solidWait.set(id, r); send({ t: 'solid', id }); });
        return s.positions?.length && s.indices ? writeStlBinary(s.positions, s.indices) : null;
      }
      const pos = mesh.geometry.getAttribute('position');
      const idx = mesh.geometry.getIndex();
      if (!idx) return null;
      return writeStlBinary(pos.array as Float32Array, idx.array as Uint32Array);
    },
    dispose() { endPreview(); terminate(); gpuEngine?.release(); surface?.dispose(); disposeMesh(); parent.remove(group); },
  };
}
