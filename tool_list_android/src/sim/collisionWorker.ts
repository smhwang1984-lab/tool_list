// 충돌 검사 Web Worker — 화면용 simWorker 와 따로 돈다. 취소는 부르는 쪽이 terminate 한다.
import type { Solid } from '../core/holderSpec';
import type { ToolpathResult } from '../core/toolpath';
import { runCheck, type CollisionGroup, type CollisionOptions } from './collision';
import { buildSimProgram } from './segments';
import type { Bounds } from './stock';
import type { ToolValues } from './toolShape';

export interface CollisionJob {
  res: ToolpathResult; shapes: ReadonlyMap<string, ToolValues>; holders: ReadonlyMap<string, Solid[]>;
  bounds: Bounds; options: CollisionOptions;
}
export type CollisionReply = { t: 'progress'; pct: number } | { t: 'done'; groups: CollisionGroup[] } | { t: 'error'; message: string };

const ctx = self as unknown as { postMessage(m: CollisionReply): void; onmessage: ((e: MessageEvent<CollisionJob>) => void) | null };
ctx.onmessage = (e) => {
  try {
    const { res, shapes, holders, bounds, options } = e.data;
    const prog = buildSimProgram(res, shapes);
    let last = -1;
    const groups = runCheck(prog.seg, prog.tools, prog.toolNos.map((no) => holders.get(no) ?? null), bounds, options, null, (done, total) => {
      const pct = total ? Math.floor((done / total) * 100) : 100;
      if (pct !== last) { last = pct; ctx.postMessage({ t: 'progress', pct }); }
    });
    ctx.postMessage({ t: 'done', groups });
  } catch (error) { ctx.postMessage({ t: 'error', message: String((error as Error).message ?? error) }); }
};
