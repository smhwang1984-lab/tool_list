// 밀링 홀더 이름 해석과 홀더 치수 저장소 — 원본 nc_holder.py (v2.9.6). 규칙·상수가 같아야 한다.
//
// `BT40-SK16-120` = 테이퍼-척 종류-길이. 길이는 기준면(게이지 라인)에서 홀더 끝까지다.
// 홀더는 아래(공구 쪽)부터 쌓은 원통: 1단(앞부분) - 2단(몸통) - ... - 맨 위 단(길이 자동) - 플랜지 - 기준면.
// 홀더 끝은 공구 끝에서 돌출 길이(SO)만큼 위에 있다.

export const MIN_STAGES = 1;
export const DEFAULT_STAGES = 2;
export const MAX_STAGES = 6;

/** 테이퍼 → [플랜지 지름, 기준면에서 플랜지 아랫면까지] */
export const DEFAULT_FLANGES: Readonly<Record<string, readonly [number, number]>> = {
  BT30: [46, 22], BT40: [63, 27], BT50: [100, 38], BBT30: [46, 22], BBT40: [63, 27], BBT50: [100, 38],
  HSKA63: [63, 26], HSKA100: [100, 29],
};

/** [지름, 길이]. 맨 위 단의 길이는 null(자동) */
export type Stage = [diameter: number, length: number | null];
/** [반경, 아랫면 높이, 윗면 높이] */
export type Solid = [radius: number, bottom: number, top: number];
export interface HolderEntry { stages: Stage[]; gauge?: number }
export type SpecSection = 'chuck' | 'holder';
export interface HolderName { key: string; taper: string; chuck: string; gauge: number | null }
export interface ResolvedHolder { ok: boolean; reason: string; solids: Solid[] }

const NAME_RE = /^((?:BT|BBT|CAT|SK|DIN|HSK-?[A-F]?)\d+)-(.+)-(\d+(?:\.\d+)?)L?$/;

export const normalizeHolder = (name: unknown): string => String(name ?? '').replace(/\s+/g, '').toUpperCase();

export function parseHolderName(name: unknown): HolderName {
  const key = normalizeHolder(name);
  const m = NAME_RE.exec(key);
  if (!m || !(Number(m[3]) > 0)) return { key, taper: '', chuck: '', gauge: null };
  return { key, taper: m[1]!.replace(/-/g, ''), chuck: m[2]!, gauge: Number(m[3]) };
}

function positive(value: unknown): number | null {
  if (typeof value !== 'number' && typeof value !== 'string') return null;
  if (typeof value === 'string' && !value.trim()) return null;
  const n = Number(value);
  return Number.isFinite(n) && n > 0 ? n : null;
}

export function cleanStages(raw: unknown): Stage[] | null {
  if (!Array.isArray(raw) || raw.length < MIN_STAGES || raw.length > MAX_STAGES) return null;
  const out: Stage[] = [];
  for (let i = 0; i < raw.length; i++) {
    const item = raw[i] as unknown;
    if (!Array.isArray(item) || item.length !== 2) return null;
    const d = positive(item[0]), l = positive(item[1]);
    const top = i === raw.length - 1;
    if (d === null || (l === null && !top)) return null;
    out.push([d, top ? null : l]);
  }
  return out;
}

/** 홀더 원통 목록(홀더 끝 = 0). 치수가 안 맞으면 Error */
export function buildHolder(rawStages: unknown, rawGauge: unknown, flange: readonly [number, number] | null = null): Solid[] {
  const stages = cleanStages(rawStages);
  const gauge = positive(rawGauge);
  if (!stages) throw new Error('단 치수를 모두 넣어야 합니다');
  if (gauge === null) throw new Error('기준면에서 홀더 끝까지 길이가 필요합니다');
  let used = 0;
  for (const [, l] of stages.slice(0, -1)) used += l!;
  const rest = gauge - (flange ? flange[1] : 0) - used;
  if (rest <= 1e-9) throw new Error('단 길이의 합이 홀더 길이보다 깁니다');
  const out: Solid[] = [];
  let z = 0;
  for (const [d, l] of stages) {
    const h = l ?? rest;
    out.push([d / 2, z, z + h]);
    z += h;
  }
  if (flange) out.push([flange[0] / 2, z, gauge]);
  return out;
}

const isDict = (v: unknown): v is Record<string, unknown> => v !== null && typeof v === 'object' && !Array.isArray(v);
const sortedObject = <T>(m: Map<string, T>): Record<string, T> => Object.fromEntries([...m].sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)));

export class HolderSpecStore {
  chuck = new Map<string, HolderEntry>();
  holder = new Map<string, HolderEntry>();
  flange = new Map<string, [number, number]>();

  constructor(json?: string) { if (json) this.load(json); }

  /** JSON 글자에서 읽는다. 깨졌으면 빈 저장소. 읽은 사양 수를 돌려준다. */
  load(json: string): number {
    let data: unknown = null;
    try { data = JSON.parse(json); } catch { /* 빈 저장소 */ }
    return this.replaceWith(data);
  }

  replaceWith(data: unknown): number {
    this.chuck = new Map(); this.holder = new Map(); this.flange = new Map();
    if (!isDict(data)) return 0;
    for (const section of ['chuck', 'holder'] as const) {
      const entries = data[section];
      if (!isDict(entries)) continue;
      for (const [rawKey, value] of Object.entries(entries)) {
        const stages = isDict(value) ? cleanStages(value.stages) : null;
        const key = normalizeHolder(rawKey);
        if (!stages || !key) continue;
        const entry: HolderEntry = { stages };
        const gauge = positive((value as Record<string, unknown>).gauge);
        if (section === 'holder' && gauge !== null) entry.gauge = gauge;
        this[section].set(key, entry);
      }
    }
    if (isDict(data.flange)) {
      for (const [key, value] of Object.entries(data.flange)) {
        if (!Array.isArray(value) || value.length !== 2) continue;
        const d = positive(value[0]), h = positive(value[1]);
        if (d !== null && h !== null) this.flange.set(normalizeHolder(key), [d, h]);
      }
    }
    return this.chuck.size + this.holder.size;
  }

  /** 다른 저장소의 사양을 더한다(가져오기). 이름이 같으면 가져온 값으로 바꾼다. */
  merge(other: HolderSpecStore): void {
    for (const [k, v] of other.chuck) this.chuck.set(k, v);
    for (const [k, v] of other.holder) this.holder.set(k, v);
    for (const [k, v] of other.flange) this.flange.set(k, v);
  }

  /** 데스크톱의 holder_specs.json 과 같은 내용 */
  toJson(): { version: number; chuck: Record<string, HolderEntry>; holder: Record<string, HolderEntry>; flange: Record<string, [number, number]> } {
    return { version: 1, chuck: sortedObject(this.chuck), holder: sortedObject(this.holder), flange: sortedObject(this.flange) };
  }

  flangeFor(taper: string): readonly [number, number] | null {
    return taper ? this.flange.get(taper) ?? DEFAULT_FLANGES[taper] ?? null : null;
  }

  find(name: unknown): { where: SpecSection | ''; entry: HolderEntry | null } {
    const info = parseHolderName(name);
    const exact = this.holder.get(info.key);
    if (exact) return { where: 'holder', entry: exact };
    const chuck = info.chuck ? this.chuck.get(info.chuck) : undefined;
    return chuck ? { where: 'chuck', entry: chuck } : { where: '', entry: null };
  }

  /** 공구 하나의 홀더. solids 는 공구 끝이 0 */
  resolve(name: unknown, rawSo: unknown): ResolvedHolder {
    const fail = (reason: string): ResolvedHolder => ({ ok: false, reason, solids: [] });
    const info = parseHolderName(name);
    if (!info.key) return fail('홀더 이름이 없습니다');
    const { entry } = this.find(name);
    if (!entry) return fail('홀더 치수가 없습니다');
    const so = positive(rawSo);
    if (so === null) return fail('돌출 길이(SO)가 없습니다');
    try {
      const solids = buildHolder(entry.stages, info.gauge ?? entry.gauge, this.flangeFor(info.taper));
      return { ok: true, reason: '', solids: solids.map(([r, a, b]) => [r, so + a, so + b]) };
    } catch (e) { return fail((e as Error).message); }
  }

  setSpec(section: SpecSection, rawKey: string, rawStages: unknown, rawGauge: unknown = null): void {
    const stages = cleanStages(rawStages);
    const key = normalizeHolder(rawKey);
    if (!stages || !key) throw new Error('단 치수를 모두 넣어야 합니다');
    const entry: HolderEntry = { stages };
    const gauge = positive(rawGauge);
    if (section === 'holder' && gauge !== null) entry.gauge = gauge;
    this[section].set(key, entry);
  }

  removeSpec(section: SpecSection, key: string): void { this[section].delete(normalizeHolder(key)); }

  setFlange(taper: string, diameter: number, height: number): void {
    if (!taper || positive(diameter) === null || positive(height) === null) return;
    const def = DEFAULT_FLANGES[taper];
    if (def && def[0] === diameter && def[1] === height) this.flange.delete(taper);
    else this.flange.set(taper, [diameter, height]);
  }

  savedSpecs(): { section: SpecSection; key: string; entry: HolderEntry }[] {
    const list = (section: SpecSection) => [...this[section]].sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)).map(([key, entry]) => ({ section, key, entry }));
    return [...list('chuck'), ...list('holder')];
  }
}
