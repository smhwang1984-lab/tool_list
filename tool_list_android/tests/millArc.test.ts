// 원본 v3.0.2: 밀링 원호의 현 오차 0.005 mm — 작은 R부터 큰 온원까지, 평면 G17/G18/G19 모두
import { describe, expect, it } from 'vitest';
import { processNcLines } from '../src/core/toolpath';

describe('밀링 원호 분할', () => {
  for (const [plane, u, v, off] of [['G17', 0, 1, 'I'], ['G18', 2, 0, 'K'], ['G19', 1, 2, 'J']] as const) {
    it.each([0.5, 10, 50, 1000])(`${plane} R%s`, (r) => {
      const ax = 'XYZ'[u]!;
      const lines = ['M6T1', 'G43', 'G00 X0 Y0 Z0', plane, `G01 ${ax}${r} F500`, `G03 ${ax}${r} ${off}-${r}`];
      const path = [...processNcLines(lines, '3축 MCT (X Y Z)', {}).tool_paths.values()][0]!;
      const pts = [[0, 1, 2].map((k) => (k === u ? r : 0)), ...path.filter((n) => n.type === 'G03').map((n) => [...n.pt])];
      let worst = 0;
      for (let i = 1; i < pts.length; i++) worst = Math.max(worst, r - Math.hypot((pts[i - 1]![u]! + pts[i]![u]!) / 2, (pts[i - 1]![v]! + pts[i]![v]!) / 2));
      expect(worst).toBeLessThanOrEqual(0.005 + 1e-9);
      expect(worst).toBeGreaterThan(r >= 10 ? 0.001 : 0);        // 쓸데없이 잘게 나누지 않는다
    });
  }
});
