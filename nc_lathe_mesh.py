"""nc_lathe_mesh.py — 선반 '초고정밀' 솔리드 시뮬레이션 엔진 (v3.0.0).

기존 선반 엔진(nc_lathe_sim.LatheStock / TurnMillStock)과 같은 소재 약속(cut_batch / snapshot / restore / clone /
reset / display_mesh / to_mesh / rapid_cut_warnings ...)을 지키는 추가 엔진이다. 격자가 없다.

  1) 선삭 — 소재 반단면을 다각형(Manifold CrossSection)으로 들고, 이동마다 공구 단면이 쓸고 간 볼록 껍질을 뺀다.
     3D 계산이 없어 빠르다. 나사(G76)는 LatheStock._cut_thread와 같은 위치·각도·높이의 V홈을 뺀다.
  2) 턴밀(M35) — 단면을 주축 둘레로 돌린 솔리드에서 밀링 솔리드 엔진(nc_sim_mesh)의 공구 스윕을 뺀다. 솔리드는
     Z 방향 구간 x 사분면 조각으로 나눠, 큰 프로그램도 조각마다 따로(병렬로) 계산한다.
  3) 턴밀 뒤의 선삭 — 단면이 달라진 구간만 새 회전체와 겹치는 부분을 남긴다.

급속 규칙은 기존 엔진과 같다: 선삭 급속은 깎지 않고 경고만, 턴밀 급속은 깎고 경고한다.

색: 선삭 면은 단면의 변마다 처음 그 자리를 깎은 이동의 공구 색, 턴밀 면은 Manifold 원본 ID로 안다.
좌표: 단면은 (r, z), 월드는 (x, y, z) = (기계 Z, r sin C, r cos C).

안드로이드(tool_list_android/src/sim/latheMeshStock.ts)가 같은 계산을 한다. 식을 바꾸면 두 곳을 함께 고친다.
"""

from __future__ import annotations

import math
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np

import nc_lathe_sim
import nc_sim
import nc_sim_mesh
from nc_lathe_sim import CAP_COLOR, RAPID_HIT_MIN_AREA, THREAD_TOOL_HEIGHT_FACTOR, UNCUT_COLOR
from nc_sim_mesh import MESH_CHORD_TOL, MESH_CREASE_DEG, MESH_LIGHT, MESH_RAPID_EPS, MESH_SHADE_MIN

_mf = nc_sim_mesh._mf

LATHE_MAX_SEGMENTS = 1024       # 원주 분할 상한(밀링 공구의 160으로는 Ø205에서 0.02 mm가 남는다)
TURN_FLUSH = 64                 # 선삭 껍질을 이만큼 모아 한 번에 뺀다
MILL_FLUSH = 128                # 조각 하나에 턴밀 스윕이 이만큼 모이면 모든 조각을 비운다
SLAB_TARGET = 64                # Z 방향 구간 수(v3.4.0: 8 → 64, 턴밀이 많은 프로그램이 약 2배 빠르고 부피는 같다)
SLAB_MIN_MM = 4.0
MILL_ROTATE_MAX_DEG = 5.0       # C축이 도는 선분을 나누는 각도의 상한(공구 반경·깊이로 더 줄인다, _rotate_parts)
MILL_RAPID_MIN_VOLUME = 0.05    # 턴밀 급속이 이보다 많이(mm³) 깎아야 경고한다(다각형 오차로 스치는 것은 제외)
OWNER_TOL = 5e-4                # 단면의 변이 어느 이동의 껍질 위에 있는지 볼 때의 거리
SECTION_EPS = 1e-5              # 거의 일직선인 단면 꼭짓점을 지우는 거리
SEAM_TOL = 2e-5                 # 조각 경계 평면 위의 면인지 볼 때의 거리
SEAM_AREA_MIN = 0.01            # 이보다 작은(mm²) 드러난 경계면은 그리지 않는다
DISPLAY_TRI_LIMIT = 900_000     # 선삭만 한 소재의 화면 메쉬 삼각형 상한(넘으면 원주 분할만 줄인다)

# 회전체 사분면 조각 → 월드. 회전체 (r cos φ, r sin φ, z), φ = 0~90° → 월드 (z, -r sin(φ+90k), r cos(φ+90k))
_SECTOR_MATRIX = (
    ((0, 0, 1, 0), (0, -1, 0, 0), (1, 0, 0, 0)),
    ((0, 0, 1, 0), (-1, 0, 0, 0), (0, -1, 0, 0)),
    ((0, 0, 1, 0), (0, 1, 0, 0), (-1, 0, 0, 0)),
    ((0, 0, 1, 0), (1, 0, 0, 0), (0, 1, 0, 0)),
)
_SECTOR_SIGN = ((-1, 1), (-1, -1), (1, -1), (1, 1))          # 조각이 있는 (y, z) 쪽
_HIDDEN_SECTORS = {'3q': (0,), 'half': (0, 1), 'full': ()}    # 단면 보기에서 떼어 내는 조각
_THETA_RANGE = {'3q': (0.0, 270.0), 'half': (0.0, 180.0), 'full': (0.0, 360.0)}


def revolve_segments(radius, tol=MESH_CHORD_TOL):
    """반지름 radius를 현 오차 tol 안에서 도는 원주 분할 수(4의 배수)."""
    radius = max(float(radius), 1e-6)
    half = math.acos(max(-1.0, 1.0 - tol / radius))
    n = max(nc_sim_mesh.MESH_MIN_SEGMENTS, min(LATHE_MAX_SEGMENTS, int(math.ceil(math.pi / half))))
    return int(math.ceil(n / 4.0) * 4)


def solid_polygon(tool, tol=MESH_CHORD_TOL):
    """솔리드 엔진이 쓸 선삭 단면 [z, r]. 중심 드릴·엔드밀은 공구 형상 매개변수로 정확히 만든다."""
    if tool.poly is None:
        return None
    if tool.mill_shape is not None:
        profile = nc_sim_mesh.tool_profile(tool.mill_shape, float(tool.mill_shape.cut_length), tol)
        pts = [(z, r) for r, z in profile] + [(profile[-1][1], 0.0)]
        return np.array(pts, dtype=np.float64)
    return tool.solid_poly


class _Cut:
    """선삭 이동 하나가 쓸고 간 볼록 다각형과 공구 색."""

    __slots__ = ('shape', 'color', '_poly')

    def __init__(self, shape, color):
        self.shape = shape
        self.color = color
        self._poly = None

    def polygon(self):
        if self._poly is None:
            polys = self.shape.to_polygons()
            self._poly = np.asarray(polys[0], dtype=np.float64) if len(polys) else np.zeros((0, 2))
        return self._poly


class LatheMeshStock:
    """선반 초고정밀 소재 — 단면 다각형 + (턴밀이 있으면) 회전 솔리드 조각."""

    is_lathe = True
    is_voxel = False
    heavy = True
    engine_name = 'mesh'
    max_workers = None
    low_priority = False

    def __init__(self, bounds, turnmill=False, tol=MESH_CHORD_TOL):
        if _mf is None:
            raise RuntimeError(nc_sim_mesh.unavailable_reason())
        self.zlo, self.ztop = (float(v) for v in bounds['z'])
        self.r_min, self.r_max = (float(v) for v in bounds['r'])
        self.is_turnmill = bool(turnmill)
        self.tol = float(tol)               # 형상 오차(mm) — v3.1.0부터 0.005 / 0.01 / 0.1
        self.resolution = self.tol
        self.n_theta = revolve_segments(self.r_max, self.tol)
        length = self.ztop - self.zlo
        slabs = max(1, min(SLAB_TARGET, int(length / SLAB_MIN_MM)))
        self.slab_z = np.linspace(self.zlo, self.ztop, slabs + 1)
        boxes = []
        for i in range(slabs):
            for sy, sz in _SECTOR_SIGN:
                ys = (0.0, self.r_max) if sy > 0 else (-self.r_max, 0.0)
                zs = (0.0, self.r_max) if sz > 0 else (-self.r_max, 0.0)
                boxes.append((self.slab_z[i], self.slab_z[i + 1]) + ys + zs)
        self._boxes = np.array(boxes, dtype=np.float64)
        self._pool = None
        self.reset()

    # -- 상태 ---------------------------------------------------------------
    def reset(self):
        self._solids = {}
        self._polys = {}
        self.section = self._rect(self.r_min, self.r_max, self.zlo, self.ztop)
        self._area0 = self.section.area()
        self.cuts = []                     # 단면에서 뺀 껍질(색을 찾을 때 쓴다)
        self.tiles = None                  # 턴밀이 시작되기 전에는 없다
        self._slab_sections = None
        self.id_color = {}
        self.milled = False
        self.thread_cut_count = 0
        self.rapid_cut_warnings = []
        self._pending_turn = []
        self._pending = None
        self._touch()

    def _touch(self):
        self._cache = {}

    @staticmethod
    def _rect(r0, r1, z0, z1):
        return _mf.CrossSection([np.array([(r0, z0), (r1, z0), (r1, z1), (r0, z1)], dtype=np.float64)])

    def clone(self):
        other = type(self).__new__(type(self))
        other.__dict__.update(self.__dict__)
        other.cuts = list(self.cuts)
        other.tiles = None if self.tiles is None else list(self.tiles)
        other._slab_sections = None if self._slab_sections is None else list(self._slab_sections)
        other.id_color = dict(self.id_color)
        other.rapid_cut_warnings = list(self.rapid_cut_warnings)
        other._pending_turn = []
        other._pending = None if self.tiles is None else [[] for _ in self.tiles]
        other._cache = {}
        other._pool = None
        return other

    def snapshot(self):
        # Manifold 객체는 바뀌지 않으므로 참조만 남긴다.
        return (self.section, list(self.cuts), None if self.tiles is None else list(self.tiles),
                None if self._slab_sections is None else list(self._slab_sections),
                dict(self.id_color), self.milled, self.thread_cut_count)

    @staticmethod
    def snapshot_bytes(snap):
        tiles = snap[2] or ()
        return int(snap[0].num_vert() * 16 + len(snap[1]) * 8 + sum(t.num_tri() for t in tiles) * 60
                   + len(snap[4]) * 16 + 64)

    def restore(self, snap):
        section, cuts, tiles, slabs, ids, milled, threads = snap
        self.section = section
        self.cuts = list(cuts)
        self.tiles = None if tiles is None else list(tiles)
        self._slab_sections = None if slabs is None else list(slabs)
        self.id_color = dict(ids)
        self.milled = bool(milled)
        self.thread_cut_count = int(threads)
        self._pending_turn = []
        self._pending = None if tiles is None else [[] for _ in tiles]
        self._touch()

    # -- 정보 ---------------------------------------------------------------
    def any_cut(self):
        return self.milled or self.section.area() < self._area0 - 1e-6

    def extent(self):
        return ((self.zlo, self.ztop), (-self.r_max, self.r_max))

    def triangle_count(self):
        """솔리드의 삼각형 수(선삭만이면 회전체로 만들었을 때의 수)."""
        if self.tiles is not None:
            self._sync_tiles()
            return int(sum(t.num_tri() for t in self.tiles))
        return int(self._profile_edges()[0].shape[0] * 2 * self.n_theta)

    def cell_count(self):
        return self.triangle_count()

    def _revolved_volume(self, section):
        """원주를 n_theta로 나눈 회전체의 부피(다각기둥 합이라 솔리드의 volume()과 같다)."""
        moment = 0.0
        for poly in section.to_polygons():
            r, z = poly[:, 0], poly[:, 1]
            r2, z2 = np.roll(r, -1), np.roll(z, -1)
            moment += float(np.sum((r + r2) * (r * z2 - r2 * z))) / 6.0
        return moment * self.n_theta * math.sin(2.0 * math.pi / self.n_theta)

    def volume(self):
        if self.tiles is None:
            return self._revolved_volume(self.section)
        self._sync_tiles()
        return float(sum(t.volume() for t in self.tiles))

    def removed_fraction(self):
        total = self._revolved_volume(self._rect(self.r_min, self.r_max, self.zlo, self.ztop))
        return 1.0 - self.volume() / total if total > 0 else 0.0

    # -- 선삭 ---------------------------------------------------------------
    def _flush_turn(self):
        if not self._pending_turn:
            return
        shapes = [self.section] + [c.shape for c in self._pending_turn]
        self.section = _mf.CrossSection.batch_boolean(shapes, _mf.OpType.Subtract).simplify(SECTION_EPS)
        self.cuts.extend(self._pending_turn)
        self._pending_turn = []
        self._touch()

    def _outside(self, bounds):
        r0, z0, r1, z1 = bounds
        return r1 <= self.r_min or r0 >= self.r_max or z1 <= self.zlo or z0 >= self.ztop

    def _queue_turn(self, shape, color):
        if shape.is_empty() or self._outside(shape.bounds()):
            return
        self._pending_turn.append(_Cut(shape, color))
        if len(self._pending_turn) >= TURN_FLUSH:
            self._flush_turn()

    def _cut_thread(self, z_a, z_b, r_end, tool, pitch, height, color):
        """G76 — LatheStock._cut_thread와 같은 위치·각도·높이의 V홈 고리."""
        if tool is None or pitch <= 0:
            return
        tan_half = math.tan(math.radians((tool.thread_angle or 60.0) / 2.0))
        r_end = abs(float(r_end))
        depth = float(height) if height > 0 else pitch * 0.6134
        flat = pitch / 8.0
        reach = depth * THREAD_TOOL_HEIGHT_FACTOR
        r_far = r_end - reach if tool.internal else r_end + reach
        wide = flat / 2.0 + reach * tan_half
        sign = 1.0 if z_a >= z_b else -1.0
        for k in range(int(math.floor(abs(z_a - z_b) / pitch + 1e-9)) + 1):
            zk = z_b + sign * pitch * k
            self._queue_turn(_mf.CrossSection.hull_points(np.array(
                [(r_end, zk - flat / 2.0), (r_end, zk + flat / 2.0), (r_far, zk + wide), (r_far, zk - wide)],
                dtype=np.float64)), color)
        self.thread_cut_count += 1

    def _poly_rz(self, tool):
        key = id(tool)
        if key not in self._polys:
            poly = solid_polygon(tool, self.tol)
            self._polys[key] = (tool, None if poly is None else poly[:, ::-1].copy())
        return self._polys[key][1]

    def _turn(self, a, b, P0, P1, R0, R1, tools, tool_idx, rapid, color, pitch, height, warn, step):
        for m in range(a, b):
            if not step(m):
                return False
            t = int(tool_idx[m])
            tool = tools[t] if 0 <= t < len(tools) else None
            if pitch[m] > 0:
                self._cut_thread(float(P0[m, 0]), float(P1[m, 0]), R1[m],
                                 tool if tool is not None and tool.poly is not None else None,
                                 float(pitch[m]), float(height[m]), int(color[m]))
                continue
            poly = None if tool is None else self._poly_rz(tool)
            if poly is None:
                continue
            shape = _mf.CrossSection.hull_points(np.concatenate(
                [poly + (R0[m], P0[m, 0]), poly + (R1[m], P1[m, 0])]))
            if not rapid[m]:
                self._queue_turn(shape, int(color[m]))
                continue
            if shape.is_empty() or self._outside(shape.bounds()):
                continue
            # 급속: 지금 단면과 겹친 넓이만 본다. 아직 안 뺀 껍질이 있어도 안 겹치면 뺄 필요가 없다.
            if (self.section ^ shape).area() < RAPID_HIT_MIN_AREA:
                continue
            self._flush_turn()
            if (self.section ^ shape).area() >= RAPID_HIT_MIN_AREA:
                warn(m)
        self._flush_turn()
        return True

    # -- 턴밀 ---------------------------------------------------------------
    def _slab_section(self, i):
        return self.section ^ self._rect(-1.0, self.r_max + 1.0, self.slab_z[i], self.slab_z[i + 1])

    def _slab_tiles(self, section):
        """한 구간의 단면 → 사분면 조각 4개(월드 좌표)."""
        if section.is_empty():
            return [_mf.Manifold()] * 4
        quarter = section.revolve(self.n_theta, 90.0)
        return [quarter.transform(np.array(m, dtype=np.float64)).as_original() for m in _SECTOR_MATRIX]

    def _sync_tiles(self):
        """선삭으로 달라진 단면을 솔리드 조각에 반영한다."""
        self._flush_turn()
        slabs = len(self.slab_z) - 1
        if self.tiles is None:
            self._slab_sections = [self._slab_section(i) for i in range(slabs)]
            self.tiles = [t for sec in self._slab_sections for t in self._slab_tiles(sec)]
            self._pending = [[] for _ in self.tiles]
            self._touch()
            return
        if self._cache.get('synced'):
            return
        self._flush_mill()
        changed = {}
        for i in range(slabs):
            section = self._slab_section(i)
            if abs(section.area() - self._slab_sections[i].area()) > 1e-9:
                self._slab_sections[i] = section
                for k, part in enumerate(self._slab_tiles(section)):
                    changed[i * 4 + k] = part
        if changed:
            def work(idx):
                res = self.tiles[idx] ^ changed[idx]
                res.status()
                return idx, res
            for idx, res in self._map(work, list(changed)):
                self.tiles[idx] = res
            self._touch()
        self._cache['synced'] = True

    def _map(self, work, items):
        if len(items) < 2:
            return [work(i) for i in items]
        if self._pool is None:
            self._pool = nc_sim_mesh.make_pool(4 * SLAB_TARGET, self.max_workers, self.low_priority)
        return list((self._pool.map if self._pool is not None else map)(work, items))

    def _flush_mill(self, which=None):
        if self._pending is None:
            return
        if which is None:
            which = [i for i, lst in enumerate(self._pending) if lst]
        which = [i for i in which if self._pending[i]]
        if not which:
            return

        # 스윕을 하나씩 바로 뺀다. 한꺼번에 빼면(batch_boolean) 스윕끼리의 합집합을 조각 밖까지 먼저 만들어서,
        # 원호처럼 겹쳐 이어지는 이동에서 5~20배 느리다(실측 O2222: 19초 → 2초).
        def work(idx):
            res = self.tiles[idx]
            for man in self._pending[idx]:
                if res.is_empty():
                    break
                if _boxes_touch(res.bounding_box(), man.bounding_box()):
                    res = res - man
                    res.status()                    # 미뤄 두지 않고 지금 계산한다
            return idx, res
        for idx, res in self._map(work, which):
            self.tiles[idx] = res
            self._pending[idx] = []
        self._touch()

    def _tiles_hit(self, bb):
        t = self._boxes
        hits = np.nonzero((bb[0] < t[:, 1]) & (bb[3] > t[:, 0]) & (bb[1] < t[:, 3]) & (bb[4] > t[:, 2])
                          & (bb[2] < t[:, 5]) & (bb[5] > t[:, 4]))[0]
        return [int(i) for i in hits if not self.tiles[i].is_empty()]

    @staticmethod
    def _pose(solid, p0, p1, axis):
        """공구 축을 axis로 고정한 직선 이동의 스윕(정확한 민코프스키 합)."""
        return nc_sim_mesh._manifold_from(*solid.sweep_arrays(p0, p1, *solid.oriented(axis)))

    def _rotate_parts(self, solid, p0, p1, a0, a1, open_start, open_end):
        """C축이 도는 선분의 스윕 조각들. 각도를 나눠 구간마다 가운데 자세로 직선 이동시킨다.

        두 자세를 볼록 껍질로 이으면 평평한 공구가 바닥을 (공구 반경 x 각도 / 2)만큼 더 판다(Ø6, 3도에서 0.045 mm).
        가운데 자세로 옮기면 바닥 오차는 경로의 현 오차뿐이고, 옆 벽의 스캘럽은 (깊이 x 각도)² / (8 x 공구 반경)이라
        그 값이 형상 오차(self.tol) 이하가 되게 나눈다. 처음·끝 자세는 이어지는 회전이 없을 때만 더한다."""
        angle = math.acos(float(np.clip(np.dot(a0, a1), -1.0, 1.0)))
        tip = min(float(np.hypot(p0[1], p0[2])), float(np.hypot(p1[1], p1[2])))
        depth = max(min(self.r_max - tip, solid.height), 1e-3)
        limit = min(math.radians(MILL_ROTATE_MAX_DEG), math.sqrt(8.0 * solid.radius * self.tol) / depth)
        steps = max(1, int(math.ceil(angle / limit - 1e-9)))
        parts = [self._pose(solid, p0, p0, a0)] if open_start else []
        for k in range(steps):
            t = (k + 0.5) / steps
            axis = a0 * (1.0 - t) + a1 * t
            axis = axis / max(float(np.linalg.norm(axis)), 1e-12)
            parts.append(self._pose(solid, p0 + (p1 - p0) * (k / steps), p0 + (p1 - p0) * ((k + 1) / steps), axis))
        if open_end:
            parts.append(self._pose(solid, p1, p1, a1))
        return parts

    def _solid_for(self, shape):
        key = id(shape)
        if key not in self._solids:
            self._solids[key] = (shape, nc_sim_mesh.ToolSolid(shape, max(float(shape.cut_length), 1e-3), self.tol))
        return self._solids[key][1]

    def _overlap(self, man, hits):
        return sum(max(0.0, (self.tiles[i] ^ man).volume()) for i in hits)

    def _rapid_parts(self, parts, warn):
        """급속 이동의 조각 중 소재를 깎는 것만 돌려주고, 가장 많이 깎는 조각이 MILL_RAPID_MIN_VOLUME을 넘으면 warn()을 부른다."""
        parts = [m for m in parts if self._overlap(m, self._tiles_hit(m.bounding_box())) > MESH_RAPID_EPS]
        if not parts:
            return []
        self._flush_mill(sorted({i for m in parts for i in self._tiles_hit(m.bounding_box())}))
        volumes = [self._overlap(m, self._tiles_hit(m.bounding_box())) for m in parts]
        if max(volumes) > MILL_RAPID_MIN_VOLUME:
            warn()
        return [m for m, v in zip(parts, volumes) if v > MESH_RAPID_EPS]

    def _mill(self, a, b, P0, P1, A0, A1, tools, tool_idx, rapid, color, warn, step):
        self._sync_tiles()
        before = None if self.milled else sum(t.volume() for t in self.tiles)
        moving = np.abs(A0[a:b] - A1[a:b]).max(axis=1) > 1e-9
        # chained[i]: 바로 앞 선분과 같은 공구·색·급속으로 자세까지 이어진 회전 이동(그 사이의 자세를 따로 더할 필요가 없다)
        chained = np.zeros(b - a + 1, dtype=bool)
        chained[1:-1] = (moving[1:] & moving[:-1] & (tool_idx[a + 1:b] == tool_idx[a:b - 1])
                         & (color[a + 1:b] == color[a:b - 1]) & (rapid[a + 1:b] == rapid[a:b - 1])
                         & (np.abs(P0[a + 1:b] - P1[a:b - 1]).max(axis=1) <= 1e-9)
                         & (np.abs(A0[a + 1:b] - A1[a:b - 1]).max(axis=1) <= 1e-9))
        turned = np.zeros(b - a, dtype=bool)
        turned[1:] = np.abs(A0[a + 1:b] - A1[a:b - 1]).max(axis=1) > 1e-9
        turned |= moving
        turned[1:] |= moving[:-1]
        # 축이 같은 채 이어지는 같은 방향 이동은 한 번에 쓴다(결과가 같다)
        keys = (((tool_idx[a:b] + 1) * 65536 + color[a:b] + 1) * 2 + rapid[a:b]
                + np.cumsum(turned).astype(np.int64) * (1 << 40))
        queued = 0
        groups = nc_sim_mesh.merge_collinear(P0[a:b], P1[a:b], keys)
        thin = nc_sim_mesh.path_tolerance(self.tol)
        if thin > 0.0:
            # 이어진 원호·회전 절삭을 형상 오차 안에서 더 긴 이동으로 합친다(급속은 그대로)
            path_keys = ((tool_idx[a:b] + 1) * 65536 + color[a:b] + 1) * 2 + moving
            shapes = [t.mill_shape for t in tools if t is not None and t.mill_shape is not None]
            reach = min(self.r_max, max((float(t.cut_length) for t in shapes), default=0.0))
            groups = nc_sim_mesh.thin_path(P0[a:b], P1[a:b], groups, np.where(rapid[a:b], -1, path_keys), thin,
                                           A0[a:b], A1[a:b], reach)
        for s, e in groups:
            s, e = a + s, a + e
            if not step(s):
                return False
            t = int(tool_idx[s])
            tool = tools[t] if 0 <= t < len(tools) else None
            if tool is None or tool.mill_shape is None:
                continue
            solid = self._solid_for(tool.mill_shape)
            if moving[s - a]:
                parts = self._rotate_parts(solid, P0[s], P1[e - 1], A0[s], A1[e - 1],
                                           not chained[s - a], not chained[e - a])
            else:
                parts = [self._pose(solid, P0[s], P1[e - 1], A0[s])]
            if rapid[s]:
                parts = self._rapid_parts(parts, lambda: [warn(m) for m in range(s, e)])
            for man in parts:
                hits = self._tiles_hit(man.bounding_box())
                if man.is_empty() or not hits:
                    continue
                man = man.as_original()
                self.id_color[int(man.original_id())] = int(color[s])
                for i in hits:
                    self._pending[i].append(man)
                queued = max(queued, max(len(self._pending[i]) for i in hits))
            if queued >= MILL_FLUSH:
                self._flush_mill()              # 꽉 찬 조각만 빼면 병렬로 나눌 일이 적다 — 모두 함께 비운다
                queued = 0
        self._flush_mill()
        if before is not None and sum(t.volume() for t in self.tiles) < before - MESH_RAPID_EPS:
            self.milled = True
        return True

    # -- 절삭 ---------------------------------------------------------------
    def cut_batch(self, P0, P1, tools, tool_idx, rapid, color, src_lines=None, seqs=None,
                  cancel=None, progress=None, chunk=None, use_numba=None,
                  thread_pitch=None, thread_height=None, axes0=None, axes1=None, mill=None, **_ignored):
        """TurnMillStock.cut_batch와 같은 약속. 돌려줌: 끝까지 했으면 True, 취소로 멈췄으면 False."""
        P0 = np.ascontiguousarray(P0, dtype=np.float64).reshape(-1, 3)
        P1 = np.ascontiguousarray(P1, dtype=np.float64).reshape(-1, 3)
        total = P0.shape[0]
        if total == 0:
            return True
        tool_idx = np.asarray(tool_idx, dtype=np.int64)
        rapid = np.asarray(rapid, dtype=bool)
        color = np.clip(np.asarray(color, dtype=np.int64), 0, UNCUT_COLOR - 1)
        pitch = np.zeros(total) if thread_pitch is None else np.asarray(thread_pitch, dtype=np.float64)
        height = np.zeros(total) if thread_height is None else np.asarray(thread_height, dtype=np.float64)
        mill = np.zeros(total, dtype=bool) if mill is None else np.asarray(mill, dtype=bool)
        axes0 = np.tile([1.0, 0.0, 0.0], (total, 1)) if axes0 is None else np.asarray(axes0, dtype=np.float64)
        axes1 = axes0 if axes1 is None else np.asarray(axes1, dtype=np.float64)
        # 반경은 LatheStock.cut_batch와 같은 식: y = 0이면 부호 있는 z, 아니면 hypot(y, z)
        R0 = np.where(np.abs(P0[:, 1]) < 1e-9, P0[:, 2], np.hypot(P0[:, 1], P0[:, 2]))
        R1 = np.where(np.abs(P1[:, 1]) < 1e-9, P1[:, 2], np.hypot(P1[:, 1], P1[:, 2]))

        def warn(m):
            src = None if src_lines is None else int(src_lines[m])
            seq = None if seqs is None else int(seqs[m])
            self.rapid_cut_warnings.append((src, seq))

        mark = [0]

        def step(m):
            if m - mark[0] >= 16 or m == 0:
                mark[0] = m
                if cancel is not None and cancel():
                    self._drop_pending()
                    return False
                if progress is not None and m:
                    progress(m, total)
            return True

        edges = np.nonzero(np.diff(mill.astype(np.int8)))[0] + 1
        bounds = [0] + edges.tolist() + [total]
        for a, b in zip(bounds[:-1], bounds[1:]):
            if mill[a]:
                ok = self._mill(a, b, P0, P1, axes0, axes1, tools, tool_idx, rapid, color, warn, step)
            else:
                ok = self._turn(a, b, P0, P1, R0, R1, tools, tool_idx, rapid, color, pitch, height, warn, step)
            if not ok:
                return False
        if cancel is not None and cancel():
            self._drop_pending()
            return False
        if progress is not None:
            progress(total, total)
        return True

    def _drop_pending(self):
        self._pending_turn = []
        if self._pending is not None:
            self._pending = [[] for _ in self._pending]

    # -- 색 -----------------------------------------------------------------
    def _profile_edges(self):
        """단면의 변 (E, 4) [r1, z1, r2, z2]와 변마다 공구 색 id. 축 위의 변은 뺀다."""
        self._flush_turn()
        cached = self._cache.get('edges')
        if cached is not None:
            return cached
        rows = []
        for poly in self.section.to_polygons():
            poly = np.asarray(poly, dtype=np.float64)
            rows.append(np.concatenate([poly, np.roll(poly, -1, axis=0)], axis=1))
        edges = np.concatenate(rows) if rows else np.zeros((0, 4))
        edges = edges[(edges[:, 0] > 1e-9) | (edges[:, 2] > 1e-9)]
        colors = self._edge_owners((edges[:, 0] + edges[:, 2]) / 2.0, (edges[:, 1] + edges[:, 3]) / 2.0)
        self._cache['edges'] = (edges, colors)
        return edges, colors

    def _edge_owners(self, r, z):
        """점마다 그 자리를 처음 깎은 껍질의 색(없으면 UNCUT_COLOR)."""
        out = np.full(r.shape[0], UNCUT_COLOR, dtype=np.int64)
        order = np.argsort(z, kind='stable')
        rs, zs = r[order], z[order]
        found = np.full(r.shape[0], UNCUT_COLOR, dtype=np.int64)
        for cut in self.cuts:
            poly = cut.polygon()
            if not poly.shape[0]:
                continue
            i0 = int(np.searchsorted(zs, poly[:, 1].min() - OWNER_TOL))
            i1 = int(np.searchsorted(zs, poly[:, 1].max() + OWNER_TOL))
            if i0 >= i1:
                continue
            sel = i0 + np.nonzero((found[i0:i1] == UNCUT_COLOR) & (rs[i0:i1] >= poly[:, 0].min() - OWNER_TOL)
                                  & (rs[i0:i1] <= poly[:, 0].max() + OWNER_TOL))[0]
            if not sel.size:
                continue
            nxt = np.roll(poly, -1, axis=0)
            dist = _point_segment_distance(rs[sel][:, None], zs[sel][:, None], poly[None, :, 0], poly[None, :, 1],
                                           nxt[None, :, 0], nxt[None, :, 1]).min(axis=1)
            found[sel[dist <= OWNER_TOL]] = cut.color
        out[order] = found
        return out

    def _nearest_edge_colors(self, r, z):
        """회전면 삼각형(무게중심 r, z)마다 가장 가까운 단면 변의 색."""
        edges, colors = self._profile_edges()
        order = np.argsort(z, kind='stable')
        rs, zs = r[order], z[order]
        best = np.full(r.shape[0], np.inf)
        found = np.full(r.shape[0], UNCUT_COLOR, dtype=np.int64)
        tol = 4.0 * self.tol
        for (r1, z1, r2, z2), cid in zip(edges, colors):
            i0 = int(np.searchsorted(zs, min(z1, z2) - tol))
            i1 = int(np.searchsorted(zs, max(z1, z2) + tol))
            if i0 >= i1:
                continue
            dist = _point_segment_distance(rs[i0:i1], zs[i0:i1], r1, z1, r2, z2)
            better = dist < best[i0:i1]
            best[i0:i1][better] = dist[better]
            found[i0:i1][better] = cid
        out = np.empty_like(found)
        out[order] = found
        return out

    @staticmethod
    def _palette(cids, color_map, mode, default_color):
        return nc_lathe_sim._segment_colors(cids, color_map, mode, default_color)

    # -- 표시 메쉬 ------------------------------------------------------------
    def display_mesh(self, max_n=None, color_map=None, mode='tool', default_color=nc_sim.DEFAULT_STOCK_COLOR,
                     edges=True, section='3q', quads_max=None):
        """화면용 (verts, faces, colors, edge_verts). section: '3q' / 'half' / 'full'."""
        if section not in _THETA_RANGE:
            section = '3q'
        if self.tiles is None:
            return self._display_turned(color_map, mode, default_color, edges, section)
        return self._display_milled(color_map, mode, default_color, edges, section)

    def _display_turned(self, color_map, mode, default_color, want_edges, section):
        """선삭만 한 소재: 단면의 변을 바로 돌려 그린다(3D 불리언 없음)."""
        edges, cids = self._profile_edges()
        theta0, theta1 = _THETA_RANGE[section]
        count = edges.shape[0]
        n = self.n_theta
        if count * 2 * n > DISPLAY_TRI_LIMIT:
            n = max(72, DISPLAY_TRI_LIMIT // (count * 2) // 4 * 4)
        nt = max(4, int(round(n * (theta1 - theta0) / 360.0)))
        thetas = np.radians(np.linspace(theta0, theta1, nt + 1))
        segs = np.column_stack([edges[:, 1], edges[:, 0], edges[:, 3], edges[:, 2], cids])      # (z1, r1, z2, r2, 색)
        verts, faces, colors = nc_lathe_sim._revolve_segments(segs, thetas, color_map, mode, default_color, self.r_max)
        if count:
            # 면 법선(회전 방향으로 매끄러움)에 따른 밝기를 색에 굽는다 — 밀링 솔리드와 같은 빛
            d = edges[:, 2:] - edges[:, :2]
            d = d / np.maximum(np.linalg.norm(d, axis=1), 1e-30)[:, None]
            light = np.asarray(MESH_LIGHT) / np.linalg.norm(MESH_LIGHT)
            dot = (-d[:, 0] * light[0])[:, None] + d[:, 1][:, None] * (
                np.sin(thetas) * light[1] + np.cos(thetas) * light[2])[None, :]
            shade = MESH_SHADE_MIN + (1.0 - MESH_SHADE_MIN) * np.abs(dot)
            colors = np.array(colors, dtype=np.float32, copy=True)
            colors[:, :3] *= np.repeat(shade[:, None, :], 2, axis=1).reshape(-1, 1)
        lines = []
        if section != 'full':
            polys = [np.asarray(p, dtype=np.float64) for p in self.section.to_polygons()]
            tris = np.asarray(_mf.triangulate(polys), dtype=np.int64).reshape(-1, 3) if polys else np.zeros((0, 3), int)
            pts = np.concatenate(polys) if polys else np.zeros((0, 2))
            for theta in (theta0, theta1):
                t = math.radians(theta)
                cap = np.column_stack([pts[:, 1], pts[:, 0] * math.sin(t), pts[:, 0] * math.cos(t)])
                faces = np.concatenate([faces, tris + verts.shape[0]])
                verts = np.concatenate([verts, cap])
                colors = np.concatenate([colors, np.tile(np.array(CAP_COLOR, np.float32), (cap.shape[0], 1))])
                lines.append(_ring_points(edges, t))
        if want_edges and count:
            lines.append(self._crease_rings(thetas))
        edge_verts = np.concatenate(lines) if want_edges and lines else np.zeros((0, 3))
        return (verts.astype(np.float32), faces.astype(np.int32), colors.astype(np.float32),
                _limit_lines(edge_verts.astype(np.float32)))

    def _crease_rings(self, thetas):
        """단면이 MESH_CREASE_DEG보다 꺾이는 꼭짓점의 둘레 고리."""
        out = []
        cos_limit = math.cos(math.radians(MESH_CREASE_DEG))
        for poly in self.section.to_polygons():
            p = np.asarray(poly, dtype=np.float64)
            d_in, d_out = p - np.roll(p, 1, axis=0), np.roll(p, -1, axis=0) - p
            norm = np.linalg.norm(d_in, axis=1) * np.linalg.norm(d_out, axis=1)
            sharp = (np.sum(d_in * d_out, axis=1) < cos_limit * norm) & (p[:, 0] > 1e-9)
            for r, z in p[sharp]:
                ring = np.column_stack([np.full(thetas.size, z), r * np.sin(thetas), r * np.cos(thetas)])
                out.append(np.stack([ring[:-1], ring[1:]], axis=1).reshape(-1, 3))
        return np.concatenate(out) if out else np.zeros((0, 3))

    def _raw_tiles(self):
        """조각마다 (꼭짓점, 삼각형, 색 id, 바깥 면인가) — 조각끼리 맞닿은 면은 안쪽으로 표시한다."""
        self._sync_tiles()
        cached = self._cache.get('raw')
        if cached is not None:
            return cached
        raw = []
        for idx, tile in enumerate(self.tiles):
            mesh = tile.to_mesh64()
            V = np.asarray(mesh.vert_properties, dtype=np.float64)[:, :3]
            F = np.asarray(mesh.tri_verts, dtype=np.int64)
            if not F.shape[0]:
                raw.append(None)
                continue
            cids = np.full(F.shape[0], -1, dtype=np.int64)
            run_index = np.asarray(mesh.run_index, dtype=np.int64) // 3
            for k, oid in enumerate(np.asarray(mesh.run_original_id, dtype=np.int64)):
                cids[run_index[k]:run_index[k + 1]] = self.id_color.get(int(oid), -1)
            tri = V[F]
            center = tri.mean(axis=1)
            radius = np.hypot(tri[:, :, 1], tri[:, :, 2]).max(axis=1)
            radius = np.minimum(radius, np.hypot(center[:, 1], center[:, 2]) / math.cos(math.pi / self.n_theta))
            turned = cids < 0
            if turned.any():
                cids[turned] = self._nearest_edge_colors(radius[turned], center[turned, 0])
            # 턴밀로 깎은 면은 조각 경계 평면에 놓여도 진짜 표면이다 — 원래 조각의 면만 경계로 본다
            # (v3.4.0: 구간이 64개면 경계면이 몇 e-6 mm 어긋난다. 안드로이드와 같은 SEAM_TOL로 본다)
            on_y = turned & np.all(np.abs(tri[:, :, 1]) < SEAM_TOL, axis=1)
            on_z = turned & np.all(np.abs(tri[:, :, 2]) < SEAM_TOL, axis=1)
            slab = idx // 4
            seam_x = np.zeros(F.shape[0], dtype=bool)
            if slab > 0:
                seam_x |= np.all(np.abs(tri[:, :, 0] - self.slab_z[slab]) < SEAM_TOL, axis=1)
            if slab < len(self.slab_z) - 2:
                seam_x |= np.all(np.abs(tri[:, :, 0] - self.slab_z[slab + 1]) < SEAM_TOL, axis=1)
            raw.append((V, F, cids, on_y, on_z, seam_x & turned))
        self._cache['raw'] = raw
        return raw

    def _exposed_seams(self):
        """이웃 조각이 경계 평면까지 정확히 깎여 드러난 경계면 [(조각, 이웃, 삼각형 (N, 3, 3), 색 id)]."""
        raw = self._raw_tiles()
        cached = self._cache.get('exposed')
        if cached is not None:
            return cached
        pairs = [(i, i + 4, 0, float(self.slab_z[i // 4 + 1])) for i in range(len(raw) - 4)]
        for base in range(0, len(raw), 4):
            pairs += [(base, base + 1, 2, 0.0), (base + 2, base + 3, 2, 0.0), (base, base + 3, 1, 0.0), (base + 1, base + 2, 1, 0.0)]
        out = []
        for i, j, axis, at in pairs:
            uv = [k for k in range(3) if k != axis]
            faces = []
            for item in (raw[i], raw[j]):
                if item is None:
                    faces.append(np.zeros((0, 3, 2)))
                    continue
                V, F, _cids, on_y, on_z, seam_x = item
                mask = (seam_x, on_y, on_z)[axis]
                tri = V[F[mask]]
                tri = tri[np.all(np.abs(tri[:, :, axis] - at) < SEAM_TOL, axis=1)][:, :, uv]
                turn = ((tri[:, 1, 0] - tri[:, 0, 0]) * (tri[:, 2, 1] - tri[:, 0, 1])
                        - (tri[:, 1, 1] - tri[:, 0, 1]) * (tri[:, 2, 0] - tri[:, 0, 0]))
                tri[turn < 0] = tri[turn < 0][:, ::-1]
                faces.append(tri)
            moments = [_flat_moments(t) for t in faces]
            if np.all(np.abs(moments[0] - moments[1]) < (SEAM_AREA_MIN, 0.1, 0.1)):
                continue
            shapes = [_mf.CrossSection(list(t)) for t in faces]
            for own, other, a, b in ((i, j, 0, 1), (j, i, 1, 0)):
                left = shapes[a] - shapes[b]
                if left.area() < SEAM_AREA_MIN:
                    continue
                polys = [np.asarray(p, dtype=np.float64) for p in left.to_polygons()]
                flat = np.concatenate(polys)[np.asarray(_mf.triangulate(polys), dtype=np.int64).reshape(-1, 3)]
                tri = np.full(flat.shape[:2] + (3,), at)
                tri[:, :, uv] = flat
                milled = raw[other][2][raw[other][2] >= 0] if raw[other] is not None else np.zeros(0, np.int64)
                milled = milled[milled != UNCUT_COLOR]
                out.append((own, other, tri, int(np.bincount(milled).argmax()) if milled.size else UNCUT_COLOR))
        self._cache['exposed'] = out
        return out

    def _display_milled(self, color_map, mode, default_color, want_edges, section):
        hidden = _HIDDEN_SECTORS[section]
        light = np.asarray(MESH_LIGHT) / np.linalg.norm(MESH_LIGHT)
        all_v, all_c, all_e = [], [], []
        for idx, item in enumerate(self._raw_tiles()):
            sector = idx % 4
            if item is None or sector in hidden:
                continue
            V, F, cids, on_y, on_z, seam_x = item
            # 떼어 낸 조각과 맞닿은 면만 단면으로 보인다: 3/4은 조각 1의 z=0 면과 조각 3의 y=0 면, 반 단면은 2·3의 y=0 면
            cap = np.zeros(F.shape[0], dtype=bool)
            if section == '3q':
                cap = on_z if sector == 1 else on_y if sector == 3 else cap
            elif section == 'half':
                cap = on_y
            keep = ~(seam_x | on_y | on_z) | cap
            F, cids, cap = F[keep], cids[keep], cap[keep]
            if not F.shape[0]:
                continue
            tri = V[F]
            normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
            normal /= np.maximum(np.linalg.norm(normal, axis=1), 1e-30)[:, None]
            if mode == 'depth':
                center = tri.mean(axis=1)
                rgba = nc_sim.depth_colors(np.hypot(center[:, 1], center[:, 2]), self.r_max, 0.0, float(default_color[3]))
            else:
                rgba = self._palette(cids, color_map, mode, default_color)
            rgba = np.array(rgba, dtype=np.float32, copy=True)
            rgba[:, :3] *= (MESH_SHADE_MIN + (1.0 - MESH_SHADE_MIN) * np.abs(normal @ light))[:, None].astype(np.float32)
            rgba[cap] = CAP_COLOR
            all_v.append(tri.reshape(-1, 3).astype(np.float32))
            all_c.append(np.repeat(rgba, 3, axis=0))
            if want_edges:
                all_e.append(nc_sim_mesh.crease_edges_tri(V, F, MESH_CREASE_DEG))
        for own, other, tri, cid in self._exposed_seams():
            if own % 4 in hidden or other % 4 in hidden:
                continue                            # 떼어 낸 조각 쪽은 단면으로 이미 그렸다
            rgba = np.array(self._palette(np.array([cid]), color_map, 'tool' if mode == 'depth' else mode, default_color),
                            dtype=np.float32, copy=True)
            normal = np.cross(tri[0, 1] - tri[0, 0], tri[0, 2] - tri[0, 0])
            rgba[:, :3] *= MESH_SHADE_MIN + (1.0 - MESH_SHADE_MIN) * abs(float(normal @ light)) / max(float(np.linalg.norm(normal)), 1e-30)
            all_v.append(tri.reshape(-1, 3).astype(np.float32))
            all_c.append(np.repeat(rgba, tri.shape[0] * 3, axis=0))
        if not all_v:
            return (np.zeros((0, 3), np.float32), np.zeros((0, 3), np.int32),
                    np.zeros((0, 4), np.float32), np.zeros((0, 3), np.float32))
        verts = np.concatenate(all_v)
        faces = np.arange(verts.shape[0], dtype=np.int32).reshape(-1, 3)
        edge_verts = np.concatenate(all_e) if all_e else np.zeros((0, 3), np.float32)
        return verts, faces, np.concatenate(all_c), _limit_lines(edge_verts)

    # -- STL ----------------------------------------------------------------
    def solid(self):
        """단면 보기와 상관없는 전체 형상(닫힌 솔리드 하나)."""
        self._flush_turn()
        if self.tiles is None:
            if self.section.is_empty():
                return _mf.Manifold()
            return self.section.revolve(self.n_theta).transform(np.array(_SECTOR_MATRIX[0], dtype=np.float64))
        self._sync_tiles()
        return _mf.Manifold.batch_boolean(list(self.tiles), _mf.OpType.Add)

    def to_mesh(self, color_map=None, default_color=nc_sim.DEFAULT_STOCK_COLOR, mode='tool'):
        """STL 내보내기용 닫힌 메쉬: (verts float32, faces int32, colors float32)."""
        mesh = self.solid().to_mesh()
        V = np.asarray(mesh.vert_properties, dtype=np.float32)[:, :3].copy()
        F = np.asarray(mesh.tri_verts, dtype=np.int32).copy()
        return V, F, np.tile(np.asarray(default_color, dtype=np.float32), (V.shape[0], 1))


def _point_segment_distance(r, z, r1, z1, r2, z2):
    dr, dz = r2 - r1, z2 - z1
    length2 = np.maximum(dr * dr + dz * dz, 1e-30)
    t = np.clip(((r - r1) * dr + (z - z1) * dz) / length2, 0.0, 1.0)
    return np.hypot(r - (r1 + t * dr), z - (z1 + t * dz))


def _flat_moments(tri):
    """2D 삼각형들의 넓이와 1차 모멘트 — 두 면이 같은지 빠르게 보는 데 쓴다."""
    area = np.abs((tri[:, 1, 0] - tri[:, 0, 0]) * (tri[:, 2, 1] - tri[:, 0, 1])
                  - (tri[:, 1, 1] - tri[:, 0, 1]) * (tri[:, 2, 0] - tri[:, 0, 0])) / 2.0
    return np.array([area.sum(), *(area[:, None] * tri.mean(axis=1)).sum(axis=0)])


def _boxes_touch(a, b):
    return all(a[k] < b[k + 3] and b[k] < a[k + 3] for k in range(3))


def _ring_points(edges, theta):
    """단면 윤곽선(변마다 두 점)을 각도 theta 평면에 놓은 선분 점."""
    r = edges[:, [0, 2]].reshape(-1)
    z = edges[:, [1, 3]].reshape(-1)
    return np.column_stack([z, r * math.sin(theta), r * math.cos(theta)])


def _limit_lines(edge_verts):
    count = edge_verts.shape[0] // 2
    if count <= nc_sim.SIM_EDGE_SEGMENT_LIMIT:
        return edge_verts
    keep = np.linspace(0, count - 1, nc_sim.SIM_EDGE_SEGMENT_LIMIT).astype(np.int64)
    return edge_verts.reshape(-1, 2, 3)[keep].reshape(-1, 3)
