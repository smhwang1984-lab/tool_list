// 충돌 검사 실행·결과 목록 — 원본 nc_collision_ui.py 의 CollisionMixin + CollisionPanel (v2.9.6). 문구가 같아야 한다.
import { HolderSpecStore, type ResolvedHolder, type Solid } from '../core/holderSpec';
import type { ToolpathResult } from '../core/toolpath';
import { icon } from '../icons';
import { getPref, setPref } from '../platform/prefs';
import { cleanOptions, KIND_LABELS, nextStop, optionsActive, type CollisionGroup, type CollisionOptions } from '../sim/collision';
import type { CollisionJob, CollisionReply } from '../sim/collisionWorker';
import type { SimProgram } from '../sim/segments';
import type { Bounds } from '../sim/stock';
import type { ToolValues } from '../sim/toolShape';
import { el } from './dialog';

const OPTIONS_KEY = 'collision_options';
const STORE_KEY = 'holder_specs';
const MAX_LISTED = 200;
export const fmtMm = (v: number): string => String(+v.toFixed(2));

export interface CollisionProgram {
  res: ToolpathResult; shapes: ReadonlyMap<string, ToolValues>; prog: SimProgram; names: Readonly<Record<string, string>>;
}
export interface CollisionTool { no: string; name: string; so: number | null; d: number | null; holder: string; found: ResolvedHolder }
export type CollisionState = 'off' | 'running' | 'done' | 'unsupported' | 'error';

export interface CollisionHooks {
  lineText: (line: number) => string;
  /** 실행 위치로 이동(재생 중이면 멈춘다) */
  gotoSeq: (seq: number) => void;
  seq: () => number;
  play: () => void;
  openHolders: (toolNo?: string) => void;
  /** 홀더 치수가 바뀜 → 공구 모양을 다시 만든다 */
  onHolders: () => void;
}

export class CollisionController {
  readonly root = el('div', { class: 'v-collision' });
  readonly store = new HolderSpecStore(getPref(STORE_KEY));
  options: CollisionOptions;
  state: CollisionState = 'off';
  reason = '';
  groups: CollisionGroup[] = [];
  unchecked: { no: string; holder: string; why: string }[] = [];
  private program: CollisionProgram | null = null;
  private bounds: Bounds | null = null;
  private worker: Worker | null = null;
  private timer = 0;
  private closed = false;
  private stopped: CollisionGroup | null = null;
  private title = el('b');

  constructor(private readonly hooks: CollisionHooks) {
    let raw: unknown = null;
    try { raw = JSON.parse(getPref(OPTIONS_KEY) || 'null'); } catch { /* 기본값 */ }
    this.options = cleanOptions(raw);
    this.root.hidden = true;
  }

  // ---- 입력이 바뀔 때마다 다시 검사 ----
  /** 밀링 프로그램(선반이거나 비었으면 null) */
  setProgram(program: CollisionProgram | null): void { this.program = program; this.request(); }
  setStock(bounds: Bounds | null): void { this.bounds = bounds; this.request(); }
  setOptions(raw: CollisionOptions): void {
    const next = cleanOptions(raw);
    const same = JSON.stringify({ ...next, stop: true }) === JSON.stringify({ ...this.options, stop: true });
    this.options = next;
    setPref(OPTIONS_KEY, JSON.stringify(next));
    if (!same) this.request();
  }
  saveStore(): void {
    setPref(STORE_KEY, JSON.stringify(this.store.toJson()));
    this.hooks.onHolders();
    this.request();
  }

  tools(): CollisionTool[] {
    const p = this.program;
    const out: CollisionTool[] = [];
    if (!p) return out;
    const seen = new Set<string>();
    for (const key of p.res.tool_paths.keys()) {
      const no = p.res.process_tool_map.get(key);
      if (!no || seen.has(no)) continue;
      seen.add(no);
      const v = p.shapes.get(no);
      const holder = v?.HOLDER ?? '';
      out.push({ no, name: p.names[no] ?? '', so: v?.SO ?? null, d: v?.D ?? null, holder, found: this.store.resolve(holder, v?.SO ?? null) });
    }
    return out;
  }
  /** 공구의 홀더 원통(공구 끝 = 0). 등록되지 않았으면 null */
  holderOf(v: ToolValues | undefined): Solid[] | null {
    const found = this.store.resolve(v?.HOLDER ?? '', v?.SO ?? null);
    return found.ok ? found.solids : null;
  }

  private request(): void {
    this.worker?.terminate();
    this.worker = null;
    window.clearTimeout(this.timer);
    this.groups = [];
    this.unchecked = [];
    this.stopped = null;
    this.closed = false;
    if (!this.program || !this.bounds || !optionsActive(this.options)) { this.set('off'); return; }
    this.set('running');
    this.timer = window.setTimeout(() => this.run(), 0);
  }

  private run(): void {
    const p = this.program!;
    if (!p.prog.seg.count) { this.set('unsupported', '검사할 공구 경로가 없습니다'); return; }
    if (p.prog.engine === 'voxel') { this.set('unsupported', '경사면·5축 프로그램은 아직 충돌을 검사하지 않습니다'); return; }
    const holders = new Map<string, Solid[]>();
    for (const t of this.tools()) {
      if (p.prog.excluded.includes(t.no)) this.unchecked.push({ no: t.no, holder: t.holder, why: '공구 지름(D)이 없습니다' });
      else if (t.found.ok) holders.set(t.no, t.found.solids);
      else if (this.options.holder || this.options.vise) this.unchecked.push({ no: t.no, holder: t.holder, why: t.found.reason });
    }
    if (p.prog.noToolMoves) this.unchecked.push({ no: '', holder: '', why: `공구 번호(T)가 없는 이동 ${p.prog.noToolMoves}개` });
    const worker = new Worker(new URL('../sim/collisionWorker.ts', import.meta.url), { type: 'module' });
    this.worker = worker;
    const finish = (state: CollisionState, reason = ''): void => {
      worker.terminate();
      if (this.worker !== worker) return; // 그 사이 입력이 바뀐 옛 계산
      this.worker = null;
      this.set(state, reason);
    };
    worker.onmessage = (e: MessageEvent<CollisionReply>) => {
      if (this.worker !== worker) return;
      const m = e.data;
      if (m.t === 'progress') this.title.textContent = `충돌 검사 중 ${m.pct}%`;
      else if (m.t === 'done') { this.groups = m.groups; finish('done'); } else finish('error', m.message);
    };
    worker.onerror = (e) => finish('error', e.message || '계산이 중단됐습니다');
    const job: CollisionJob = { res: p.res, shapes: p.shapes, holders, bounds: this.bounds!, options: this.options };
    worker.postMessage(job);
    this.paint();
  }

  // ---- 재생 ----
  stopSeq(from: number, to: number): number | null {
    return this.options.stop && this.groups.length ? nextStop(this.groups, from, to) : null;
  }
  showStop(seq: number): void {
    this.stopped = this.groups.find((g) => g.hit_seq === seq) ?? null;
    this.closed = false;
    this.paint();
  }
  clearStop(): void { if (this.stopped) { this.stopped = null; this.paint(); } }

  private go(g: CollisionGroup): void {
    this.hooks.gotoSeq(g.hit_seq ?? g.seq);
    this.stopped = g.hit ? g : null;
    this.paint();
  }
  private next(): void {
    const hits = this.groups.filter((g) => g.hit);
    const g = hits.find((x) => x.hit_seq! > this.hooks.seq()) ?? hits[0];
    if (g) this.go(g);
  }

  // ---- 화면 ----
  private counts(): [hits: number, near: number] {
    const hits = this.groups.filter((g) => g.hit).length;
    return [hits, this.groups.length - hits];
  }
  private headline(): string {
    if (this.state === 'running') return '충돌 검사 중';
    if (this.state === 'unsupported') return '충돌 검사 안 함';
    if (this.state === 'error') return '충돌 검사 실패';
    const [hits, near] = this.counts();
    return (hits ? `충돌 ${hits}곳` : '닿는 곳 없음') + (near ? ` · 여유 부족 ${near}곳` : '');
  }
  /** 소재 창에 보일 한 줄 */
  summary(): string {
    if (this.state === 'off') return '';
    return this.headline() + (this.reason ? `: ${this.reason}` : '')
      + (this.state === 'done' && this.unchecked.length ? ` · 검사 안 함 ${this.unchecked.length}개` : '');
  }
  private label(g: CollisionGroup): string {
    const p = this.program!;
    const no = p.prog.toolNos[g.slot] ?? '';
    return `${no} ${g.kind.endsWith('holder') ? p.shapes.get(no)?.HOLDER ?? '' : p.names[no] ?? ''}`.trim();
  }
  private set(state: CollisionState, reason = ''): void { this.state = state; this.reason = reason; this.paint(); }

  private paint(): void {
    const root = this.root;
    root.hidden = this.state === 'off' || this.closed;
    if (root.hidden) return;
    const button = (label: string, cls: string, onClick: () => void): HTMLButtonElement => {
      const b = el('button', { type: 'button', class: cls });
      b.textContent = label;
      b.addEventListener('click', onClick);
      return b;
    };
    const text = (cls: string, value: string): HTMLElement => { const n = el('div', { class: cls }); n.textContent = value; return n; };
    const scroll = root.querySelector('.vc-list')?.scrollTop ?? 0;
    root.replaceChildren();
    const head = el('div', { class: 'vc-head' });
    this.title = el('b');
    this.title.textContent = this.headline();
    const close = button('', 'vc-close', () => { this.closed = true; this.paint(); });
    close.innerHTML = icon('close');
    close.title = '충돌 목록 닫기 (소재를 다시 적용하면 열립니다)';
    close.setAttribute('aria-label', '충돌 목록 닫기');
    head.append(this.title, close);
    root.append(head);
    const s = this.stopped;
    if (s) root.append(text('vc-hit', `${s.line + 1}행 충돌: ${KIND_LABELS[s.kind]}, 깊이 ${fmtMm(s.depth)} mm\n${this.hooks.lineText(s.line).trim()}`));
    else if (this.reason) root.append(text('vc-hit', this.reason));
    if (this.groups.length) {
      const list = el('div', { class: 'vc-list' });
      for (const g of this.groups.slice(0, MAX_LISTED)) {
        const row = button('', 'vc-row' + (g === s ? ' on' : ''), () => this.go(g));
        const depth = g.hit ? `${fmtMm(g.depth)} mm` : '여유 부족';
        for (const [cls, value] of [['n', String(g.line + 1)], ['', KIND_LABELS[g.kind]], ['t', this.label(g)], [g.hit ? 'd hit' : 'd', depth]] as const) {
          const c = el('span', cls ? { class: cls } : {});
          c.textContent = value;
          row.append(c);
        }
        list.append(row);
      }
      root.append(list);
      list.scrollTop = scroll;
      if (this.counts()[0]) {
        const bar = el('div', { class: 'vc-bar' });
        if (s) bar.append(button('이어서 재생', 'primary', () => this.hooks.play()));
        bar.append(button('다음 충돌', '', () => this.next()));
        root.append(bar);
      }
    }
    const notes: string[] = [];
    if (this.groups.length > MAX_LISTED) notes.push(`목록에는 앞의 ${MAX_LISTED}건만 보입니다`);
    if (this.unchecked.length) {
      notes.push(`검사 안 함 ${this.unchecked.length}개`);
      for (const u of this.unchecked.slice(0, 3)) notes.push([[u.no, u.holder].filter(Boolean).join(' '), u.why].filter(Boolean).join(': '));
      if (this.unchecked.length > 3) notes.push(`외 ${this.unchecked.length - 3}개`);
    }
    if (notes.length) {
      const foot = el('div', { class: 'vc-foot' });
      foot.append(text('vc-note', notes.join('\n')));
      const missing = this.unchecked.find((u) => u.no && /홀더|SO|단 /.test(u.why));
      if (missing) foot.append(button('치수 넣기', '', () => this.hooks.openHolders(missing.no)));
      root.append(foot);
    }
  }
}
