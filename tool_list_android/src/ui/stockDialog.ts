// 소재(STOCK) 창 — 원본 StockDialog(밀링). T/W/L 치수 · 축 배정 · 기준 위치 · 추가 이동 · 해상도 · 형상 켜기.
import { getPref, setPref } from '../platform/prefs';
import {
  RES_CPU_KEYS, RES_GPU_KEYS, RES_GROUP_CPU, RES_GROUP_GPU, RES_GROUP_MESH, RES_MESH_KEYS, gpuAvailability,
  dialogResolutionKey, meshTolOf, normalizeResolutionKey, RES_SHOW_ALL, resolutionLabel, simResolutionOf, type SimResolution,
} from '../sim/resolutionKeys';
import { AXES, DIM_KEYS, StockSpec, parseStockSizeComment, type Axis, type Bounds, type DimKey, type Reference } from '../sim/stock';
import type { CollisionOptions } from '../sim/collision';
import type { SimStatus } from '../viewer/simLayer';
import { el, showDialog, toast } from './dialog';

export interface StockDialogContext {
  /** 프로그램 줄(주석에서 소재 치수를 읽는다) */
  lines: () => string[];
  /** 툴패스 범위 + 여유(mm). 경로가 없으면 null */
  toolpathBounds: (margin: number) => Bounds | null;
  /** resolution null = 기본 엔진 자동, { gpu } = 고해상도 엔진 */
  apply: (spec: StockSpec, resolution: SimResolution, enabled: boolean) => void;
  clear: () => void;
  status: () => SimStatus;
  /** 급속 절삭 줄로 이동 */
  gotoLine: (line: number) => void;
  /** 확대 고정밀(보이는 영역만 더 작은 셀로 다시 계산) 켜기/끄기. 쓸 수 없으면 false */
  zoom: (on: boolean) => boolean;
  canZoom: () => boolean;
  /** 툴패스 선 표시/숨김 */
  setToolpathVisible: (on: boolean) => void;
  /** 원본 v2.9.6: 충돌 검사 옵션 · 결과 한 줄 · 홀더 등록 창 */
  collision: { options: () => CollisionOptions; setOptions: (o: CollisionOptions) => void; summary: () => string; openHolders: () => void };
}

const XY_REFS: [Reference, string][] = [['center', '중심'], ['neg', '-쪽 끝 = 0'], ['pos', '+쪽 끝 = 0']];
const Z_REFS: [Reference, string][] = [['top', '윗면 = 0'], ['bottom', '바닥 = 0'], ['center', '중심']];
const DIM_LABEL: Record<DimKey, string> = { T: 'T (두께)', W: 'W (폭)', L: 'L (길이)' };
const KEY = 'sim_stock_v1';

interface Saved {
  dims: Record<DimKey, number>;
  axisOf: Record<DimKey, Axis>;
  ref: Record<Axis, Reference>;
  offset: Record<Axis, number>;
  resolution: string;
  enabled: boolean;
  seenComment: string;
}

const defaults = (): Saved => ({
  dims: { T: 50, W: 100, L: 100 }, axisOf: { T: 'Z', W: 'Y', L: 'X' }, ref: { X: 'center', Y: 'center', Z: 'top' },
  offset: { X: 0, Y: 0, Z: 0 }, resolution: '자동', enabled: true, seenComment: '',
});

function load(): Saved {
  try {
    const raw = getPref(KEY);
    if (raw) return { ...defaults(), ...(JSON.parse(raw) as Partial<Saved>) };
  } catch { /* 저장값이 깨졌으면 기본값 */ }
  return defaults();
}

let openDialog: HTMLDialogElement | null = null;

export function showStockDialog(ctx: StockDialogContext): void {
  if (openDialog?.isConnected) return;
  const s = load();
  const body = el('div', { class: 'stock-body' });
  const note = el('div', { class: 'stock-note' });
  const boundsLabel = el('div', { class: 'stock-bounds' });
  const statusLabel = el('div', { class: 'stock-status' });

  const fromComment = parseStockSizeComment(ctx.lines());
  const commentKey = fromComment ? JSON.stringify(fromComment) : '';
  if (fromComment && commentKey !== s.seenComment) {
    s.dims = { ...fromComment };
    s.seenComment = commentKey;
    note.textContent = `프로그램 주석 (STOCK SIZE) 에서 치수를 읽었습니다: T${fromComment.T} W${fromComment.W} L${fromComment.L}`;
  } else if (fromComment) note.textContent = '프로그램 주석에 STOCK SIZE 가 있습니다(고친 값은 그대로 둡니다).';
  else note.textContent = '프로그램 상단에 (STOCK SIZE : T50 W95 L385) 주석을 쓰면 치수를 자동으로 읽습니다.';

  const num = (value: number, step = '0.1'): HTMLInputElement => {
    const i = el('input', { type: 'number', step, inputmode: 'decimal' });
    i.value = String(value);
    return i;
  };
  const select = (items: readonly (readonly [string, string])[], value: string): HTMLSelectElement => {
    const sel = el('select');
    for (const [v, label] of items) sel.append(new Option(label, v));
    sel.value = value;
    return sel;
  };
  const row = (label: string, ...controls: HTMLElement[]): HTMLElement => {
    const r = el('div', { class: 'stock-row' });
    const name = el('span');
    name.textContent = label;
    r.append(name, ...controls);
    return r;
  };

  const dimInputs = {} as Record<DimKey, HTMLInputElement>;
  const axisSelects = {} as Record<DimKey, HTMLSelectElement>;
  for (const k of DIM_KEYS) {
    dimInputs[k] = num(s.dims[k]);
    axisSelects[k] = select(AXES.map((a) => [a, a] as const), s.axisOf[k]);
    body.append(row(DIM_LABEL[k], dimInputs[k], axisSelects[k]));
  }
  const refSelects = {} as Record<Axis, HTMLSelectElement>;
  const offInputs = {} as Record<Axis, HTMLInputElement>;
  for (const a of AXES) {
    refSelects[a] = select(a === 'Z' ? Z_REFS : XY_REFS, s.ref[a]);
    offInputs[a] = num(s.offset[a]);
    body.append(row(`${a} 기준 / 이동`, refSelects[a], offInputs[a]));
  }
  // 해상도: 엔진별 두 묶음(원본 v2.7.1). 고해상도 엔진(GPU)은 이 기기가 WebGL2 하드웨어 그래픽을 쓸 수 있을 때만 열린다.
  // v2.6.0: 기본은 초고정밀(솔리드) 오차만 보인다(RES_SHOW_ALL). 나머지 엔진은 숨기기만 했다.
  const resKey = RES_SHOW_ALL ? normalizeResolutionKey : dialogResolutionKey;
  const resSelect = el('select');
  if (!RES_SHOW_ALL) {
    for (const k of RES_MESH_KEYS) resSelect.append(new Option(`${meshTolOf(k)} mm`, k));
    resSelect.value = resKey(s.resolution);
    resSelect.title = '초고정밀(솔리드)의 형상 오차입니다. 값이 클수록 빨리 끝납니다. 이동이 많으면 오래 걸립니다.';
  } else {
    const group = (label: string, keys: readonly string[], disabled: boolean): void => {
      const g = document.createElement('optgroup');
      g.label = label;
      for (const k of keys) { const o = new Option(resolutionLabel(k), k); o.disabled = disabled; g.append(o); }
      resSelect.append(g);
    };
    group(RES_GROUP_CPU, RES_CPU_KEYS, false);
    const gpu = gpuAvailability();
    group(gpu.ok ? RES_GROUP_GPU : `${RES_GROUP_GPU} — 사용할 수 없음`, RES_GPU_KEYS, !gpu.ok);
    group(RES_GROUP_MESH, RES_MESH_KEYS, false);
    resSelect.value = resKey(s.resolution);
    resSelect.title = '기본 엔진(CPU): 셀 크기(mm)로 고릅니다.\n고해상도 엔진(GPU): 소재 긴 변의 칸 수로 고릅니다.'
      + '\n초고정밀 엔진(솔리드): 격자 없이 공구가 쓸고 간 입체를 빼는 방식이라 벽·모서리가 정확합니다(형상 오차는 클수록 빨리 끝납니다). 이동이 많으면 오래 걸립니다.'
      + (gpu.ok ? `\n그래픽: ${gpu.renderer || '확인됨'}` : `\nGPU 사용 불가: ${gpu.reason}`);
  }
  { const r = row('해상도', resSelect); r.classList.add('single'); body.append(r); }
  const margin = num(2, '1');
  const fitBtn = el('button', { type: 'button' });
  fitBtn.textContent = '툴패스 범위에 맞추기';
  body.append(row('여유(mm)', margin, fitBtn));
  const enable = el('input', { type: 'checkbox' });
  enable.checked = s.enabled;
  const enableLabel = el('label', { class: 'stock-enable' });
  enableLabel.append(enable, document.createTextNode(' 가공 형상 표시'));
  enableLabel.hidden = true; // 원본 v2.6.6: 적용하면 늘 가공 시뮬레이션을 켠다(묻지 않음)
  const lineLabel = el('label', { class: 'stock-enable' });
  const lineCheck = el('input', { type: 'checkbox' });
  lineCheck.checked = getPref('sim_toolpath_visible') !== '0';
  lineCheck.addEventListener('change', () => { setPref('sim_toolpath_visible', lineCheck.checked ? '1' : '0'); ctx.setToolpathVisible(lineCheck.checked); });
  lineLabel.append(lineCheck, document.createTextNode(' 툴패스 선 표시 (끄면 가공 형상이 잘 보입니다)'));
  const zoomBtn = el('button', { type: 'button' });
  zoomBtn.textContent = '보는 영역 정밀 계산';
  const zoomClearBtn = el('button', { type: 'button' });
  zoomClearBtn.textContent = '전체로 되돌리기';
  zoomBtn.addEventListener('click', () => {
    if (!ctx.zoom(true)) toast('이 소재(경사면·5축·선반)는 영역 정밀 계산을 쓸 수 없거나 보이는 영역이 소재 밖입니다.');
    refreshStatus();
  });
  zoomClearBtn.addEventListener('click', () => { ctx.zoom(false); refreshStatus(); });
  const zoomRow = row('확대 고정밀', zoomBtn, zoomClearBtn);
  body.append(enableLabel, lineLabel, boundsLabel, note, zoomRow);

  // ---- 원본 v2.9.6: 충돌 검사 · 바이스 ----
  const co = ctx.collision.options();
  const heading = (text: string): HTMLElement => { const h = el('div', { class: 'stock-sec' }); h.textContent = text; return h; };
  const checks = {} as Record<'holder' | 'vise' | 'rapid' | 'stop', HTMLInputElement>;
  body.append(heading('충돌 검사'));
  for (const [key, text] of [['holder', '홀더와 소재'], ['vise', '공구·홀더와 바이스'], ['rapid', '급속(G00)과 소재'], ['stop', '충돌하면 재생 멈추기']] as const) {
    const label = el('label', { class: 'stock-enable' });
    checks[key] = el('input', { type: 'checkbox' });
    checks[key].checked = co[key];
    label.append(checks[key], document.createTextNode(` ${text}`));
    body.append(label);
  }
  const clearance = num(co.clearance);
  clearance.title = '홀더(바이스 검사는 공구 포함)가 이 거리 안으로 가까워지면 목록에 "여유 부족"으로 표시합니다. 재생은 실제로 닿는 곳에서만 멈춥니다.';
  const holderBtn = el('button', { type: 'button' });
  holderBtn.textContent = '홀더 등록';
  holderBtn.addEventListener('click', () => ctx.collision.openHolders());
  const viseAxis = select([['Y', 'Y 방향으로 물림'], ['X', 'X 방향으로 물림']], co.vise_axis);
  const viseGrip = num(co.vise_grip), viseWidth = num(co.vise_width), viseThick = num(co.vise_thick);
  viseGrip.title = '소재 바닥에서 조 윗면까지 높이';
  const single = (r: HTMLElement): HTMLElement => { r.classList.add('single'); return r; };
  const collisionLabel = el('div', { class: 'stock-status' });
  const unsupported = el('div', { class: 'stock-note' });
  unsupported.textContent = '검사 항목은 [적용]을 누르면 반영됩니다. 경사면·5축과 선반은 아직 검사하지 않습니다.';
  body.append(row('여유 거리(mm)', clearance, holderBtn), collisionLabel, heading('바이스'), single(row('조 방향', viseAxis)),
    single(row('물림 깊이(mm)', viseGrip)), row('조 폭 / 두께(mm)', viseWidth, viseThick), unsupported, statusLabel);
  const syncVise = (): void => { for (const i of [viseAxis, viseGrip, viseWidth, viseThick]) i.disabled = !checks.vise.checked; };
  checks.vise.addEventListener('change', syncVise);
  syncVise();
  const readNumber = (input: HTMLInputElement, fallback: number): number => { const v = parseFloat(input.value); return Number.isFinite(v) && v >= 0 ? v : fallback; };
  const readCollision = (): CollisionOptions => ({
    holder: checks.holder.checked, vise: checks.vise.checked, rapid: checks.rapid.checked, stop: checks.stop.checked,
    clearance: readNumber(clearance, co.clearance), vise_axis: viseAxis.value === 'X' ? 'X' : 'Y',
    vise_grip: readNumber(viseGrip, co.vise_grip), vise_width: readNumber(viseWidth, co.vise_width), vise_thick: readNumber(viseThick, co.vise_thick),
  });

  const readSpec = (): StockSpec => {
    const dims = {} as Record<DimKey, number>;
    const axisOf = {} as Record<DimKey, Axis>;
    for (const k of DIM_KEYS) { dims[k] = parseFloat(dimInputs[k].value) || 0; axisOf[k] = axisSelects[k].value as Axis; }
    const reference = {} as Record<Axis, Reference>;
    const offset = {} as Record<Axis, number>;
    for (const a of AXES) { reference[a] = refSelects[a].value as Reference; offset[a] = parseFloat(offInputs[a].value) || 0; }
    return new StockSpec(dims, axisOf, reference, offset);
  };
  const updatePreview = (): void => {
    try {
      const b = readSpec().bounds();
      boundsLabel.textContent = `X ${b.X[0].toFixed(1)} ~ ${b.X[1].toFixed(1)}  /  Y ${b.Y[0].toFixed(1)} ~ ${b.Y[1].toFixed(1)}  /  Z ${b.Z[0].toFixed(1)} ~ ${b.Z[1].toFixed(1)}`;
    } catch (e) { boundsLabel.textContent = (e as Error).message; }
  };
  const refreshStatus = (): void => {
    const st = ctx.status();
    collisionLabel.textContent = ctx.collision.summary();
    zoomBtn.disabled = !ctx.canZoom();
    zoomRow.hidden = !RES_SHOW_ALL && zoomBtn.disabled && !st.zoom;     // 솔리드는 셀이 없어 확대 계산을 쓰지 않는다
    zoomClearBtn.hidden = !st.zoom;
    const parts: string[] = [];
    if (st.hasStock && st.mesh) parts.push(`초고정밀(솔리드) · 형상 오차 ${st.resolution}mm · 삼각형 ${st.meshTris.toLocaleString()}개 · 깎은 선분 ${st.cutSegments}/${st.totalSegments}${st.busy ? ' · 계산 중…' : ''}`);
    else if (st.hasStock) parts.push(`${st.engine === 'voxel' ? '3D 복셀' : st.gpu ? 'Z-map(GPU)' : 'Z-map'} 격자 ${st.nx}×${st.ny}${st.engine === 'voxel' ? '×' + st.nz : ''} (${(st.cells / 1000).toFixed(0)}천 칸, 셀 ${+st.resolution.toPrecision(4)}mm)${st.zoom ? ' · 확대 고정밀' : ''} · 깎은 선분 ${st.cutSegments}/${st.totalSegments}${st.busy ? ' · 계산 중…' : ''}`);
    if (st.engine === 'voxel' || st.tilted) parts.push(`공구 축이 기운 이동 ${st.tilted}개가 있어 3D 복셀로 깎습니다(자동 해상도는 거칠 수 있습니다).`);
    if (st.meshError) parts.push(st.meshError);
    if (st.gpuFallback) parts.push(`고해상도 엔진을 쓰지 못해 기본 엔진으로 계산합니다: ${st.gpuFallback}`);
    if (st.excluded.length) parts.push(`공구 형상을 못 만든 공구(지름 없음): ${st.excluded.join(', ')}`);
    if (st.noToolMoves) parts.push(`공구 번호가 없는 공정 이동 ${st.noToolMoves}개는 깎지 않습니다.`);
    if (st.rapidLines.length) parts.push(`급속(G00)이 소재를 깎은 줄: ${st.rapidLines.map((l) => l + 1).join(', ')}`);
    statusLabel.textContent = parts.join('\n');
  };

  // 축 배정이 겹치면 원래 쓰던 키를 비어 버린 축으로 돌려 준다(2-way swap)
  for (const k of DIM_KEYS) {
    axisSelects[k].addEventListener('change', () => {
      const counts: Record<string, number> = {};
      for (const kk of DIM_KEYS) counts[axisSelects[kk].value] = (counts[axisSelects[kk].value] ?? 0) + 1;
      const dup = Object.keys(counts).find((a) => counts[a]! > 1);
      if (dup) {
        const missing = AXES.find((a) => !(a in counts))!;
        const other = DIM_KEYS.find((kk) => kk !== k && axisSelects[kk].value === dup)!;
        axisSelects[other].value = missing;
      }
      updatePreview();
    });
  }
  for (const i of [...Object.values(dimInputs), ...Object.values(offInputs)]) i.addEventListener('input', updatePreview);
  for (const r of Object.values(refSelects)) r.addEventListener('change', updatePreview);
  fitBtn.addEventListener('click', () => {
    const b = ctx.toolpathBounds(parseFloat(margin.value) || 0);
    if (!b) { toast('절삭 이송(G01/G02/G03) 경로가 없습니다.'); return; }
    for (const k of DIM_KEYS) {
      const [lo, hi] = b[axisSelects[k].value as Axis];
      dimInputs[k].value = String(Math.max(Math.round((hi - lo) * 100) / 100, 0.1));
    }
    for (const a of AXES) {
      refSelects[a].value = 'center';
      offInputs[a].value = String(Math.round(((b[a][0] + b[a][1]) / 2) * 100) / 100);
    }
    updatePreview();
  });
  updatePreview();
  refreshStatus();

  const save = (): void => {
    const dims = {} as Record<DimKey, number>;
    const axisOf = {} as Record<DimKey, Axis>;
    for (const k of DIM_KEYS) { dims[k] = parseFloat(dimInputs[k].value) || 0; axisOf[k] = axisSelects[k].value as Axis; }
    const ref = {} as Record<Axis, Reference>;
    const offset = {} as Record<Axis, number>;
    for (const a of AXES) { ref[a] = refSelects[a].value as Reference; offset[a] = parseFloat(offInputs[a].value) || 0; }
    const saved: Saved = { dims, axisOf, ref, offset, resolution: resKey(resSelect.value), enabled: enable.checked, seenComment: commentKey || s.seenComment };
    setPref(KEY, JSON.stringify(saved));
  };

  const timer = window.setInterval(refreshStatus, 700);
  const dlg = showDialog('소재 (STOCK)', body, [
    { label: '소재 지우기', onClick: () => { ctx.clear(); } },
    { label: '닫기' },
    {
      label: '적용', primary: true,
      onClick: () => {
        let spec: StockSpec;
        try { spec = readSpec(); } catch (e) { toast((e as Error).message); return false; }
        const b = spec.bounds();
        if (!(b.X[1] > b.X[0] && b.Y[1] > b.Y[0] && b.Z[1] > b.Z[0])) { toast('소재 치수가 0 이하입니다.'); return false; }
        // 못 쓰는 gpu 키가 와도(저장값 등) normalize 가 기본 엔진 자동으로 바로잡는다.
        const res = simResolutionOf(resKey(resSelect.value));
        save();
        ctx.collision.setOptions(readCollision());
        ctx.apply(spec, res, enable.checked);
        return true;
      },
    },
  ]);
  dlg.addEventListener('close', () => { window.clearInterval(timer); save(); });
  openDialog = dlg;
}
