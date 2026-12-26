// 원본 v2.9.0 / 안드로이드 v2.3.0: 초고정밀 엔진이 실제 계산 스레드(Web Worker)에서 WebAssembly(manifold-3d)를 불러
// 소재를 깎는지 본다. 결과는 window.__meshCheck 에 둔다. 실행: node tools/mesh_check.mjs
import { processNcLines } from '../../src/core/toolpath';
import { toolpathBounds } from '../../src/sim/segments';
import type { OutMsg } from '../../src/sim/simEngine';
import type { ToolValues } from '../../src/sim/toolShape';

const PROGRAM = `M6T1
G43 H1 Z10.
G00 X-20. Y-20.
G00 Z2.
G01 Z-2. F500
G01 X20.
G01 Y-10.
G01 X-20.
G00 Z10.
M30`.split('\n');

const out: Record<string, unknown> = {};
(window as unknown as { __meshCheck?: unknown }).__meshCheck = undefined;
try {
  const res = processNcLines(PROGRAM, '3축 MCT (X Y Z)', {});
  const shapes = new Map<string, ToolValues>();
  for (const k of ['T01', 'T1', '1']) shapes.set(k, { type: 'FLAT E/M', D: 6, FL: 20, R: null, SIG: null, PL: null, SO: 30 });
  const b = toolpathBounds(res, 2)!;
  const bounds = { X: b.X, Y: b.Y, Z: [-8, 0] as [number, number] };
  const worker = new Worker(new URL('../../src/sim/simWorker.ts', import.meta.url), { type: 'module' });
  const t0 = performance.now();
  worker.onmessage = (e: MessageEvent<OutMsg>) => {
    const m = e.data;
    if (m.t === 'mesh' && m.status.mesh && !m.status.busy && m.status.cutSegments > 0) {
      out.ms = Math.round(performance.now() - t0);
      out.triangles = m.status.meshTris;
      out.cutSegments = m.status.cutSegments;
      out.positions = m.mesh ? m.mesh.positions.length / 3 : 0;
      out.edges = m.mesh ? m.mesh.edges.length / 6 : 0;
      (window as unknown as { __meshCheck?: unknown }).__meshCheck = out;
    } else if (m.t === 'mesh' && m.status.meshError) {
      out.error = m.status.meshError;
      (window as unknown as { __meshCheck?: unknown }).__meshCheck = out;
    }
  };
  worker.postMessage({ t: 'program', source: { kind: 'mill', res, shapes } });
  worker.postMessage({ t: 'stock', bounds, resolution: null, enabled: true, mesh: 0.005 });
  worker.postMessage({ t: 'target', seq: 1e9, show: false, id: 1 });
} catch (e) {
  out.error = String(e);
  (window as unknown as { __meshCheck?: unknown }).__meshCheck = out;
}
