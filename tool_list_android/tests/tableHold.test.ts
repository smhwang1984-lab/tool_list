// 원본 v3.2.0 table_hold_angles: G69 뒤에 0°로 돌아가지 않고 마지막 각도에서 이어서 돈다 (tests/test_v265_vericut.py와 같은 프로그램)
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { MACHINE_5AXIS_AC } from '../src/core/machines';
import { processNcLines, toolpathFromText, type ToolpathResult } from '../src/core/toolpath';

const PROGRAM = `M6 T6
G0 G90 G54
G49
G69
G28 G91 Z0.
G0 G90
A-90. C0.
G68.2 X0. Y0. Z0. I0. J-90. K0.
G53.1
G43 Z50. H6
G0 X0. Y0.
G1 Z-5. F500
G0 Z50.
G49
G69
G28 G91 Z0.
G0 G90
A-90. C-90.
G68.2 X0. Y0. Z0. I-90. J-90. K0.
G53.1
G43 Z50. H6
G1 Z-5. F500
G0 Z50.
G49
G69
G28 G91 Y0. A0. C0.
M30`;
const info = (r: ToolpathResult, line: number): number[] | null => {
  const seq = r.line_to_seq.get(line)!, key = [...r.seq_to_table_rot!.keys()].filter((k) => k <= seq).pop()!;
  const v = r.seq_to_table_rot!.get(key) ?? r.seq_table_hold!.get(key);
  return v ? (v.slice(1) as number[]).map((x) => Math.round(x * 1000) / 1000 + 0) : null;
};

describe('테이블 회전 유지', () => {
  it('경사면이 풀려도 마지막 각도, A0 C0 지령이 있을 때만 원점', () => {
    const r = toolpathFromText(PROGRAM, MACHINE_5AXIS_AC);
    expect(info(r, 4)).toBeNull();
    for (const k of [6, 11, 13, 14, 15, 16]) expect(info(r, k)).toEqual([-90, 0, 0]);
    for (const k of [17, 21, 24]) expect(info(r, k)).toEqual([-90, 0, -90]);
    expect(info(r, 25)).toEqual([0, 0, 0]);
  });
  it('경사면 없이 기운 채로 깎는 구간은 유지하지 않는다', () => {
    const r = toolpathFromText(PROGRAM.replace('G28 G91 Y0. A0. C0.', 'G43 Z50. H6\nG1 X5. F500'), MACHINE_5AXIS_AC);
    expect(info(r, 25)).toBeNull();
    expect(info(r, 14)).not.toBeNull();
  });
  it('실제 5축 프로그램: 공구 교환의 A0 C0 말고는 0°로 돌아가지 않는다', () => {
    const text = readFileSync('tests/fixtures/5ax_A_To_C.nc', 'utf8'), r = toolpathFromText(text, MACHINE_5AXIS_AC), lines = text.split(/\r?\n/);
    let last: number[] | null = null;
    const zero: string[] = [];
    for (const k of [...r.seq_to_table_rot!.keys()].sort((a, b) => a - b)) {
      const v = r.seq_to_table_rot!.get(k) ?? r.seq_table_hold!.get(k);
      expect(v || !last).toBeTruthy();                        // 한 번 돈 뒤에는 빈 구간이 없다
      if (!v) continue;
      if (last && last[1] !== 0 && v[1] === 0) zero.push(lines[r.seq_to_line[k]!]!.trim());
      last = v as unknown as number[];
    }
    expect(new Set(zero)).toEqual(new Set(['G28 G91 Y0. A0. C0.']));
  });
  it('선반은 절삭 이동에서 C축이 재생을 그대로 따른다', () => {
    const r = processNcLines(['N1', 'T0101', 'M35', 'G0X60.Z5.C0.', 'C90.', 'G1C120.F100'], 'CNC 선반 (턴밀 포함)', {});
    expect([...r.lathe_cut_seqs!]).toEqual([5]);
    expect([3, 4, 5].map((s) => r.seq_to_c_rot.get(s))).toEqual([0, 90, 120]);
  });
});
