// 원본 v2.9.1: 챔퍼 엔드밀 D<끝날 지름>X<각도>X<지름> — tests/test_v291_chamfer_mill.py 와 같은 검사
import { describe, expect, it } from 'vitest';
import { parseChamferName } from '../src/core/latheInsertSpec';
import { parseProgram } from '../src/core/millParser';
import { deriveD, deriveType } from '../src/core/nameTypes';
import { toolShapeFromValues, toolShapeMapFromRows } from '../src/sim/toolShape';

describe('챔퍼 엔드밀 표기', () => {
  it('D는 마지막 숫자, TYPE은 챔퍼밀, 경고 없음', () => {
    const row = parseProgram('N1\n(T01 // D1X90X6 CH.EM // BT40)\n(DC 6.000000)\nM6 T1\n')[0]!;
    expect([row.TYPE, row.D, row.D_ALERT]).toEqual(['CHAMF MILL', '6', '']);
    expect(deriveType('D1X90X6 CH.EM', [['F.EM', 'FLAT E/M']])).toBe('CHAMF MILL');
    expect(deriveD('D1X90X6 CHAMF E/M')).toBe('6');
    expect(parseChamferName('D10 X 90 NC DRILL')).toBeNull();
    expect(deriveD('D10 F.EM')).toBe('10');
  });

  it('형상은 끝 평면 + 챔퍼', () => {
    const v = toolShapeMapFromRows([{ NO: 'T01', TYPE: 'CHAMF MILL', NAME: 'D1X90X6 CH.EM', D: '6' }]).get('T1')!;
    const lut = toolShapeFromValues(v)!.radialLut(0.1).lut;
    expect(lut[0]).toBe(0);
    expect(lut.at(-2)).toBeCloseTo(2.5, 6);
  });
});
