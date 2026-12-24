// 홀더 등록 창 — 원본 nc_collision_ui.HolderDialog (v2.9.6). 저장한 사양은 다른 프로그램에서도 그대로 쓴다.
import { buildHolder, DEFAULT_STAGES, HolderSpecStore, MAX_STAGES, MIN_STAGES, parseHolderName, type Solid, type SpecSection, type Stage } from '../core/holderSpec';
import { openFile, saveAs } from '../platform/files';
import { confirmDialog, el, showDialog, toast } from './dialog';
import { fmtMm, type CollisionController, type CollisionTool } from './collisionPanel';

const STAGE_NAMES = ['앞부분', '몸통'];
type Draft = [d: number, l: number | null][];
const emptyStages = (): Draft => Array.from({ length: DEFAULT_STAGES }, () => [0, null] as [number, null]);

/** 옆모습 그림(SVG). 위가 기준면, 아래가 공구 끝 */
export function holderSketch(solids: readonly Solid[], labels: readonly string[], so: number, toolD: number): string {
  const W = 300, H = 320, top = 28, bottom = 12, left = 12, right = 124;
  const zTop = solids[solids.length - 1]![2];
  const widest = Math.max(toolD, ...solids.map((s) => s[0] * 2), 1);
  const k = Math.min((H - top - bottom) / Math.max(zTop + so, 1), (W - left - right) / widest);
  const cx = left + (W - left - right) / 2;
  const y = (z: number): number => top + (zTop - z) * k;
  const f = (n: number): string => n.toFixed(1);
  let out = '';
  let used = -Infinity;
  for (let i = solids.length - 1; i >= 0; i--) {
    const [r, a, b] = solids[i]!;
    const mid = (y(a) + y(b)) / 2;
    const ty = Math.max(mid, used + 18);
    used = ty;
    out += `<rect class="body" x="${f(cx - r * k)}" y="${f(y(b))}" width="${f(r * 2 * k)}" height="${f((b - a) * k)}"/>`
      + `<polyline class="lead" points="${f(cx + r * k)},${f(mid)} ${W - right + 4},${f(ty)}"/><text x="${W - right + 8}" y="${f(ty + 4)}">${labels[i]}</text>`;
  }
  if (so > 0) {
    const half = (Math.max(toolD, 1) / 2) * k;
    out += `<rect class="tool" x="${f(cx - half)}" y="${f(y(0))}" width="${f(half * 2)}" height="${f(so * k)}"/>`
      + `<text class="dim" x="${W - right + 8}" y="${f(Math.max(y(0) + (so * k) / 2, used + 18) + 4)}">SO ${fmtMm(so)}</text>`;
  }
  out += `<line class="gauge" x1="${left}" y1="${top}" x2="${W - right}" y2="${top}"/><text class="gauge-t" x="${left}" y="${top - 8}">기준면</text>`;
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="홀더 옆모습">${out}</svg>`;
}

let openDialog: HTMLDialogElement | null = null;

export function showHolderDialog(ctl: CollisionController, toolNo?: string): void {
  if (openDialog?.isConnected) return;
  const store = ctl.store;
  let tools: CollisionTool[] = [];
  let current: CollisionTool | null = null;
  let stages: Draft = emptyStages();

  const body = el('div', { class: 'holder-body' });
  const intro = el('div', { class: 'stock-note' });
  intro.textContent = '홀더 이름과 SO는 NC 주석에서 읽습니다. 치수는 척 종류(SK10, SK16 등)마다 한 번 저장하면 다른 프로그램에서도 씁니다.';
  const list = el('div', { class: 'holder-list' });
  const sketch = el('div', { class: 'holder-sketch' });
  const form = el('div', { class: 'holder-form' });
  const cols = el('div', { class: 'holder-cols' });
  cols.append(sketch, form);
  body.append(intro, list, cols);

  const name = el('b'), info = el('div', { class: 'stock-note' }), error = el('div', { class: 'holder-error' });
  const button = (label: string, onClick: () => void): HTMLButtonElement => {
    const b = el('button', { type: 'button' });
    b.textContent = label;
    b.addEventListener('click', onClick);
    return b;
  };
  const number = (label: string, value: number | null, onInput: (v: number) => void): HTMLInputElement => {
    const i = el('input', { type: 'number', step: '0.1', min: '0', inputmode: 'decimal', 'aria-label': label, placeholder: '입력' });
    i.value = value ? fmtMm(value) : '';
    i.addEventListener('input', () => { onInput(parseFloat(i.value) || 0); preview(); });
    return i;
  };
  const row = (label: string, cls: string, ...nodes: HTMLElement[]): HTMLElement => {
    const r = el('div', { class: `holder-row ${cls}` });
    const n = el('span');
    n.textContent = label;
    r.append(n, ...nodes);
    return r;
  };
  const saved = el('select', { 'aria-label': '저장된 사양' });
  const loadBtn = button('불러오기', () => { const e = picked()?.entry; if (e) { stages = e.stages.map(([d, l]) => [d, l]); paintStages(); } });
  const delBtn = button('삭제', () => {
    const p = picked();
    if (!p) return;
    void confirmDialog('홀더 등록', `저장된 사양 ${p.key}을(를) 지울까요?`, '지우기').then((ok) => {
      if (!ok) return;
      store.removeSpec(p.section, p.key);
      ctl.saveStore();
      refresh();
    });
  });
  const stageBox = el('div', { class: 'holder-stages' });
  const addBtn = button('단 추가', () => { if (stages.length < MAX_STAGES) { stages = [...stages, [0, null]]; paintStages(); } });
  addBtn.title = `맨 위에 단을 하나 더 둡니다(최대 ${MAX_STAGES}단). 맨 위 단의 길이는 남는 길이로 자동 계산됩니다.`;
  let flangeD = 0, flangeH = 0, gauge = 0;
  const extra = el('div', { class: 'holder-stages' });
  const scope = el('select', { 'aria-label': '저장 범위' });
  const scopeRow = row('저장 범위', 'wide', scope);
  form.append(name, info, row('저장된 사양', 'saved', saved, loadBtn, delBtn), stageBox, addBtn, extra, scopeRow, error);

  const picked = (): { section: SpecSection; key: string; entry: { stages: Stage[] } } | undefined => store.savedSpecs()[Number(saved.value)];
  const parsed = () => parseHolderName(current?.holder ?? '');
  let topLength: HTMLInputElement | null = null;

  const preview = (): void => {
    let solids: Solid[] = [];
    let message = '';
    const last = stages.length - 1;
    if (stages.some(([d, l], i) => !d || (i < last && !l))) message = '지름과 길이를 넣으면 옆모습이 보입니다';
    else {
      try {
        const p = parsed();
        solids = buildHolder(stages, p.gauge ?? gauge, p.taper && flangeD > 0 && flangeH > 0 ? [flangeD, flangeH] : null);
      } catch (e) { message = (e as Error).message; }
    }
    error.textContent = !solids.length && !message.startsWith('지름') ? message : '';
    if (solids.length) {
      const labels = solids.map(([r, a, b], i) => `${i <= last ? `${i + 1}단` : '플랜지'} Ø${fmtMm(r * 2)} × ${fmtMm(b - a)}`);
      sketch.innerHTML = holderSketch(solids, labels, current?.so ?? 0, current?.d ?? 0);
    } else sketch.textContent = message;
    if (topLength) topLength.value = solids.length ? fmtMm(solids[last]![2] - solids[last]![1]) : '';
    if (saveBtn) saveBtn.disabled = !solids.length || !current?.holder;
  };

  const paintStages = (): void => {
    stageBox.replaceChildren();
    const head = el('div', { class: 'holder-row head' });
    for (const t of ['단 (공구 쪽부터)', '지름', '길이', '']) { const s = el('span'); s.textContent = t; head.append(s); }
    stageBox.append(head);
    stages.forEach((stage, i) => {
      const label = `${i + 1}단${STAGE_NAMES[i] ? ` ${STAGE_NAMES[i]}` : ''}`;
      const d = number(`${i + 1}단 지름`, stage[0], (v) => { stage[0] = v; });
      const top = i === stages.length - 1;
      const l = number(`${i + 1}단 길이`, top ? null : stage[1], (v) => { stage[1] = v; });
      if (top) { stage[1] = null; l.disabled = true; l.placeholder = '자동'; l.title = '맨 위 단의 길이는 홀더 길이에서 나머지를 뺀 값입니다.'; topLength = l; }
      const del = button('빼기', () => { stages = stages.filter((_, k) => k !== i); paintStages(); });
      del.disabled = stages.length <= MIN_STAGES;
      stageBox.append(row(label, '', d, l, del));
    });
    addBtn.disabled = stages.length >= MAX_STAGES;
    preview();
  };

  const show = (tool: CollisionTool | null): void => {
    current = tool;
    for (const [i, node] of [...list.children].entries()) node.classList.toggle('on', tools[i] === tool);
    const p = parsed();
    const { where, entry } = store.find(tool?.holder ?? '');
    name.textContent = tool ? tool.holder || `${tool.no}: 홀더 이름이 없습니다` : '프로그램에 공구가 없습니다';
    info.textContent = !tool ? '' : p.gauge ? `테이퍼 ${p.taper} · 척 종류 ${p.chuck} · 기준면에서 홀더 끝까지 ${fmtMm(p.gauge)} mm`
      : tool.holder ? '이름에서 길이를 읽을 수 없습니다. 기준면에서 홀더 끝까지 길이를 직접 넣으세요.'
        : '공구표의 HOLDER 칸이나 NC 주석에 홀더 이름을 넣으면 등록할 수 있습니다.';
    const flange = store.flangeFor(p.taper);
    flangeD = flange?.[0] ?? 0;
    flangeH = flange?.[1] ?? 0;
    gauge = entry?.gauge ?? 0;
    extra.replaceChildren();
    if (p.taper) extra.append(row(`${p.taper} 플랜지`, 'two', number('플랜지 지름', flangeD, (v) => { flangeD = v; }), number('플랜지 높이', flangeH, (v) => { flangeH = v; })));
    if (tool?.holder && !p.gauge) extra.append(row('기준면에서 홀더 끝', 'wide', number('기준면에서 홀더 끝까지 길이', gauge, (v) => { gauge = v; })));
    scope.replaceChildren();
    if (p.chuck) scope.append(new Option(`${p.chuck} 전체 (길이가 달라도 함께 씀)`, 'chuck'));
    if (tool?.holder) scope.append(new Option(`${p.key}만`, 'holder'));
    scope.value = where || (p.chuck ? 'chuck' : 'holder');
    scopeRow.hidden = !tool?.holder;
    stages = entry ? entry.stages.map(([d, l]) => [d, l]) : emptyStages();
    paintStages();
  };

  const refresh = (keep = current?.no): void => {
    tools = ctl.tools();
    list.replaceChildren(...tools.map((t) => {
      const b = button('', () => show(t));
      for (const [cls, v] of [['n', t.no], ['', t.name], ['n', t.so === null ? '' : `SO ${fmtMm(t.so)}`], ['', t.holder], [t.found.ok ? 'ok' : 'bad', t.found.ok ? '등록됨' : t.found.reason]] as const) {
        const s = el('span', cls ? { class: cls } : {});
        s.textContent = v;
        b.append(s);
      }
      return b;
    }));
    const specs = store.savedSpecs();
    saved.replaceChildren(...(specs.length ? specs.map((s, i) => new Option(`${s.key}${s.section === 'chuck' ? ' 전체' : ''} · ${s.entry.stages.length}단`, String(i))) : [new Option('없음', '')]));
    saved.disabled = loadBtn.disabled = delBtn.disabled = !specs.length;
    show(tools.find((t) => t.no === keep) ?? tools.find((t) => !t.found.ok) ?? tools[0] ?? null);
  };

  const save = (): void => {
    if (!current) return;
    const p = parsed();
    try {
      if (scope.value === 'chuck') {
        store.setSpec('chuck', p.chuck, stages);
        store.removeSpec('holder', p.key); // 이 이름만의 치수가 남아 있으면 그쪽이 먼저 쓰인다
      } else store.setSpec('holder', p.key, stages, p.gauge ? null : gauge);
      store.setFlange(p.taper, flangeD, flangeH);
    } catch (e) { error.textContent = (e as Error).message; return; }
    ctl.saveStore();
    refresh();
    toast('홀더 사양을 저장했습니다.');
  };
  const exportSpecs = async (): Promise<void> => {
    const done = await saveAs('holder_specs.json', new TextEncoder().encode(JSON.stringify(store.toJson(), null, 2)));
    if (done) toast('홀더 사양을 저장했습니다.');
  };
  const importSpecs = async (): Promise<void> => {
    const file = await openFile();
    if (!file) return;
    const incoming = new HolderSpecStore();
    const count = incoming.load(new TextDecoder().decode(file.bytes).replace(/^\uFEFF/, ''));
    if (!count) { toast('홀더 사양이 들어 있지 않은 파일입니다.'); return; }
    if (!(await confirmDialog('홀더 등록', `사양 ${count}개를 가져옵니다. 이름이 같은 사양은 이 파일 내용으로 바뀝니다. 계속할까요?`, '가져오기'))) return;
    store.merge(incoming);
    ctl.saveStore();
    refresh();
  };
  const failed = (e: unknown): void => toast(`파일을 처리하지 못했습니다: ${(e as Error).message ?? e}`);

  let saveBtn: HTMLButtonElement | null = null;
  const dlg = showDialog('홀더 등록', body, [
    { label: '사양 내보내기', onClick: () => { void exportSpecs().catch(failed); return false; } },
    { label: '사양 가져오기', onClick: () => { void importSpecs().catch(failed); return false; } },
    { label: '닫기' },
    { label: '저장', primary: true, onClick: () => { save(); return false; } },
  ]);
  dlg.classList.add('holder');
  saveBtn = dlg.querySelector<HTMLButtonElement>('.dlg-foot button.primary');
  openDialog = dlg;
  refresh(toolNo);
}
