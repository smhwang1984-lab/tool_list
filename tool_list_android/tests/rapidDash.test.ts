// 급속이송 선(v2.7.0): 빨간 점선. 같은 자리를 왕복해도 실선처럼 겹치지 않게 선분 방향을 맞춘다(원본 aligned_dash_segments)
import { expect, it } from 'vitest';
import { alignDashes, RAPID_MOVE_COLOR } from '../src/viewer/segments';

it('왕복한 급속 선분은 같은 끝점에서 시작한다', () => {
  const there = [0, 0, 5, 10, 0, 5], back = [10, 0, 5, 0, 0, 5], down = [3, 3, 9, 3, 3, 1];
  const out = Array.from(alignDashes([...there, ...back, ...down]));
  expect(out).toEqual([...there, ...there, 3, 3, 1, 3, 3, 9]);
  expect(RAPID_MOVE_COLOR).toEqual([1, 0, 0]);
});
