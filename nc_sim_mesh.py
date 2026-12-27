"""nc_sim_mesh.py — '초고정밀' 가공 시뮬레이션 엔진 (v2.9.0).

기존 엔진(nc_sim Z-map / nc_sim3d 복셀 / nc_sim_gpu)과 완전히 따로 있는 추가 엔진이다. 기존 엔진의
코드는 하나도 바꾸지 않고, 같은 소재 약속(cut_batch / snapshot / restore / clone / reset /
display_mesh / to_mesh / rapid_cut_warnings ...)만 지켜서 뷰어가 엔진을 바꿔 끼울 수 있게 한다.

방식 — 격자(셀) 없이 **솔리드(B-rep 삼각형 메쉬) 불리언**으로 깎는다. 상용 CAM 검증 프로그램처럼
결과 형상의 정밀도가 셀 크기에 묶이지 않는다. 오차는 공구 회전체를 다각형으로 나눌 때의 현 오차
(기본 MESH_CHORD_TOL 0.005 mm)뿐이다. v3.2.0부터 0.2 / 0.1 / 0.05 / 0.01 / 0.005 mm 중에서 고른다(ENGINE_TOLS, 방식은 같다).
  1) 공구(회전체, 팁 = 원점, 축 = +Z)를 현 오차 안의 볼록 다면체로 만든다(ToolSolid).
  2) 볼록 다면체가 직선으로 움직이며 쓸고 간 부피(스윕)는 정확히 민코프스키 합 P ⊕ [0, d]이다.
     앞을 보는 면은 끝점으로, 뒤를 보는 면은 시작점에 두고, 두 무리의 경계(실루엣) 모서리를 d 방향으로
     늘인 사각형으로 이어 붙이면 닫힌 다면체가 된다 — 볼록 껍질 계산 없이 numpy로 바로 만든다.
  3) 소재(직육면체)에서 스윕들을 뺀다. 불리언은 오픈소스 Manifold(manifold3d, Apache-2.0)가 한다.
     소재를 XYZ 타일로 나눠 타일마다 따로 빼서(스레드 병렬) 큰 프로그램도 계산량이 덜 불어나게 한다.

공구 색: 스윕마다 Manifold 고유 ID를 붙여 두면, 불리언 뒤에도 각 삼각형이 어느 스윕의 면에서 왔는지
남는다(run_original_id). 그래서 '그 면을 만든 공구'의 색으로 칠한다.

안드로이드(tool_list_android/src/sim/meshStock.ts)는 같은 라이브러리의 WebAssembly 판(manifold-3d)으로
같은 계산을 한다. 공구 다면체·스윕 만드는 식이 바뀌면 두 곳을 함께 고친다(CLAUDE.md 4절).
"""

from __future__ import annotations

import math
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np

import nc_sim

try:
    import manifold3d as _mf
    IMPORT_ERROR = None
except Exception as _exc:  # noqa: BLE001 - 배포본에 없으면 이 엔진만 못 쓴다
    _mf = None
    IMPORT_ERROR = _exc

ENGINE_KEY = 'mesh:ultra'
MESH_CHORD_TOL = 0.005          # 공구 회전체를 다각형으로 나눌 때 허용하는 현 오차(mm). 상용 CAM 검증 기본값(0.0127)보다 작다
# v3.1.0: 저장 키 → 형상 오차(mm). 오차를 크게 잡으면 공구 다면체의 면 수와 스윕 수가 줄어 빨리 끝난다.
# 목록에 보이는 순서이기도 하다(v3.2.0: 0.2, 0.05 추가).
ENGINE_TOLS = {'mesh:0.2': 0.2, 'mesh:0.1': 0.1, 'mesh:0.05': 0.05, 'mesh:0.01': 0.01, ENGINE_KEY: MESH_CHORD_TOL}
DEFAULT_KEY = 'mesh:0.1'        # 저장된 값이 없거나 숨긴 엔진의 값일 때 고르는 오차
PATH_ARC_TOL = 0.005            # 툴패스가 원호를 나눌 때 이미 쓴 현 오차 — 경로를 줄일 때는 남은 만큼(오차 - 이 값)만 쓴다
MESH_MIN_SEGMENTS = 24          # 원 둘레 최소/최대 분할 수
MESH_MAX_SEGMENTS = 160
MESH_CHUNK_SEGMENTS = 192       # 취소·진행 확인 단위(선분 묶음 수)
# 불리언 한 번의 비용은 소재(타일) 메쉬 크기에 비례한다. 그래서 소재를 정육면체에 가까운 타일로 잘게 나눈다
# (v3.3.0: Z 방향으로도 나눈다. 긴 5축 프로그램에서 절반 이하로 줄었다).
MESH_TILE_TARGET = 1000         # 타일 수의 기준
MESH_TILE_MIN_MM = 4.0          # 타일 한 변 최소 길이
MESH_TILE_SHIFT = 0.0137        # 타일 경계를 어긋나게 하는 양(mm) — 딱 떨어지는 치수의 가공면이 경계와 겹치지 않게 한다
MESH_BATCH_SWEEPS = 1024        # 스윕을 이만큼, 또는 삼각형 MESH_BATCH_TRIS만큼 만들 때마다 타일에서 뺀다(메모리 상한)
MESH_BATCH_TRIS = 400_000
# v3.3.0: 긴 계산은 공구 R과 원 둘레를 거칠게 나눈 솔리드를 먼저 만들어 보이고, 구역별로 고른 오차까지 바로잡는다.
COARSE_TOL = 0.3
COARSE_MIN_SEGMENTS = 8
REFINE_MIN_SEGMENTS = 1500      # 이보다 긴 계산만 나눠서 보인다
REFINE_ZONES = 4
MESH_CREASE_DEG = 35.0          # 이 각도보다 꺾인 모서리에 선을 그린다
MESH_RAPID_EPS = 1e-6           # 급속 이동이 이 부피(mm³)보다 많이 깎으면 경고
MESH_LIGHT = (0.35, -0.45, 0.82)
MESH_SHADE_MIN = 0.62           # 화면 색의 가장 어두운 비율(면 법선과 빛이 직각일 때)
_COLLINEAR_EPS = 1e-9
THIN_MAX = 64                   # 경로를 줄일 때 한 번에 합치는 묶음 수의 상한


def mesh_engine_available():
    """manifold3d를 불러올 수 있는가(배포본에 포함됐는가)."""
    return _mf is not None


def unavailable_reason():
    return '' if _mf is not None else 'manifold3d 모듈이 없습니다 (%s)' % (IMPORT_ERROR,)


def engine_tolerance(key):
    """해상도 키의 형상 오차(mm). 솔리드 엔진 키가 아니면 None."""
    return ENGINE_TOLS.get(key) if isinstance(key, str) else None


def engine_key(tol):
    """형상 오차(mm) → 해상도 키."""
    return next((key for key, value in ENGINE_TOLS.items() if abs(value - tol) < 1e-12), ENGINE_KEY)


def path_tolerance(tol):
    """형상 오차 tol에서 경로를 줄일 때 허용하는 벗어남(mm). 0.005 mm는 0 — 툴패스를 그대로 쓴다."""
    return max(0.0, float(tol) - PATH_ARC_TOL)


def circle_segments(radius, tol=MESH_CHORD_TOL):
    """반지름 radius 원을 현 오차 tol 안에서 나누는 다각형 변 수(4의 배수)."""
    radius = max(float(radius), 1e-6)
    ratio = max(-1.0, min(1.0, 1.0 - tol / radius))
    half = math.acos(ratio)
    n = int(math.ceil(math.pi / half)) if half > 1e-9 else MESH_MAX_SEGMENTS
    n = max(COARSE_MIN_SEGMENTS if tol >= COARSE_TOL else MESH_MIN_SEGMENTS, min(MESH_MAX_SEGMENTS, n))
    return int(math.ceil(n / 4.0) * 4)


def tool_profile(tool, height, tol=MESH_CHORD_TOL):
    """공구 단면(반경 r, 팁 기준 높이 z) 점 목록 — 축에서 바깥으로, 마지막은 (R, height).
    nc_sim.ToolShape의 형상 매개변수(profile_params)로 정확히 만들고, 모르면 height_at으로 샘플한다."""
    R = float(tool.radius)
    params = tool.profile_params()
    pts = [(0.0, 0.0)]
    if params is not None and int(params[0]) == nc_sim.PROFILE_FLAT:
        pts.append((R, 0.0))
    elif params is not None and int(params[0]) == nc_sim.PROFILE_CORNER:
        flat_r, corner_r = float(params[1]), float(params[2])
        if flat_r > 1e-9:
            pts.append((flat_r, 0.0))
        steps = max(2, int(math.ceil(circle_segments(corner_r, tol) / 4.0)))
        for k in range(1, steps + 1):
            t = (math.pi / 2.0) * k / steps
            pts.append((flat_r + corner_r * math.sin(t), corner_r - corner_r * math.cos(t)))
    elif params is not None and int(params[0]) == nc_sim.PROFILE_CONE:
        pts.append((R, R * float(params[1])))
    elif params is not None and int(params[0]) == nc_sim.PROFILE_CHAMFER:
        flat_r = float(params[1])
        if flat_r > 1e-9:
            pts.append((flat_r, 0.0))
        pts.append((R, (R - flat_r) * float(params[2])))
    else:
        for k in range(1, 33):
            r = R * k / 32.0
            h = tool.height_at(r)
            pts.append((r, 0.0 if h is None else float(h)))
    top = max(float(height), pts[-1][1] + 1e-3)
    pts.append((R, top))
    return pts


class ToolSolid:
    """공구 하나의 볼록 다면체(팁 = 원점, 축 = +Z)와 스윕 계산에 쓰는 모서리 표."""

    def __init__(self, tool, height, tol=MESH_CHORD_TOL):
        self.radius = float(tool.radius)
        self.height = float(height)
        prof = tool_profile(tool, height, tol)
        n = circle_segments(self.radius, tol)
        th = 2.0 * np.pi * np.arange(n) / n
        cos_t, sin_t = np.cos(th), np.sin(th)
        pts = []
        for r, z in prof:
            if r < 1e-9:
                pts.append(np.array([[0.0, 0.0, z]]))
            else:
                pts.append(np.stack([r * cos_t, r * sin_t, np.full(n, z)], axis=1))
        pts.append(np.array([[0.0, 0.0, prof[-1][1]]]))
        cloud = np.concatenate(pts)
        mesh = _mf.Manifold.hull_points(cloud).to_mesh()
        self.V = np.asarray(mesh.vert_properties, dtype=np.float64)[:, :3].copy()
        self.F = np.asarray(mesh.tri_verts, dtype=np.int64).copy()
        self._prepare()

    def _prepare(self):
        V, F = self.V, self.F
        a, b, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
        N = np.cross(b - a, c - a)
        N /= np.maximum(np.linalg.norm(N, axis=1), 1e-30)[:, None]
        self.N = N
        nv = V.shape[0]
        he = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
        hf = np.tile(np.arange(F.shape[0]), 3)
        key = he[:, 0] * nv + he[:, 1]
        rkey = he[:, 1] * nv + he[:, 0]
        order = np.argsort(key, kind='stable')
        pos = np.searchsorted(key[order], rkey)
        twin = order[np.minimum(pos, order.size - 1)]
        if not np.array_equal(key[twin], rkey):
            raise RuntimeError('공구 다면체가 닫혀 있지 않습니다')
        sel = he[:, 0] < he[:, 1]
        self.E = he[sel]              # 모서리 a→b (면 Ef 안의 방향)
        self.Ef = hf[sel]
        self.Eg = hf[twin[sel]]

    def oriented(self, axis):
        """공구 축을 axis(단위벡터)로 돌린 꼭짓점·법선. +Z면 그대로."""
        R = rotation_to(axis)
        if R is None:
            return self.V, self.N
        return self.V @ R.T, self.N @ R.T

    def sweep_arrays(self, p0, p1, V=None, N=None):
        """p0 → p1 직선 이동의 스윕(민코프스키 합) — (verts (2nv,3), tris (k,3))."""
        V = self.V if V is None else V
        N = self.N if N is None else N
        nv = V.shape[0]
        d = np.asarray(p1, dtype=np.float64) - np.asarray(p0, dtype=np.float64)
        if float(d @ d) < 1e-18:
            return V + p0, self.F
        front = (N @ d) > 0.0
        F = self.F.copy()
        F[front] += nv
        sil = front[self.Ef] != front[self.Eg]
        a, b = self.E[sil, 0], self.E[sil, 1]
        ef_front = front[self.Ef[sil]]
        A = np.where(ef_front, b, a)          # A→B: 뒤쪽 면 안의 모서리 방향
        B = np.where(ef_front, a, b)
        q1 = np.stack([B, A, A + nv], axis=1)
        q2 = np.stack([B, A + nv, B + nv], axis=1)
        verts = np.concatenate([V + p0, V + p1])
        return verts, np.concatenate([F, q1, q2])


def rotation_to(axis):
    """+Z를 axis로 보내는 회전 행렬. 거의 +Z면 None."""
    a = np.asarray(axis, dtype=np.float64)
    n = float(np.linalg.norm(a))
    if n < 1e-12:
        return None
    a = a / n
    if a[2] > 1.0 - 1e-12:
        return None
    if a[2] < -1.0 + 1e-12:
        return np.diag([1.0, -1.0, -1.0])
    v = np.array([-a[1], a[0], 0.0])          # z × a
    s = float(np.linalg.norm(v))
    c = float(a[2])
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + vx + vx @ vx * ((1 - c) / (s * s))


def _manifold_from(verts, tris):
    mesh = _mf.Mesh(vert_properties=np.ascontiguousarray(verts, dtype=np.float32),
                    tri_verts=np.ascontiguousarray(tris, dtype=np.uint32))
    return _mf.Manifold(mesh)


def merge_collinear(P0, P1, keys):
    """이어지고 방향이 같은 선분을 하나로 합친다(결과 형상이 똑같다 — 같은 공구의 볼록 스윕 합).
    keys: 합쳐도 되는지 가를 값(공구·색·급속·축 등이 다르면 안 된다). 돌려줌: 각 묶음의 (시작, 끝) 위치."""
    count = P0.shape[0]
    keys = np.asarray(keys)
    D = P1 - P0
    L = np.linalg.norm(D, axis=1)
    U = D / np.where(L > 1e-9, L, 1.0)[:, None]
    # 앞 선분 끝과 이 선분 시작이 붙어 있는가(이 조건이 깨지면 무조건 끊는다)
    joined = np.zeros(count, dtype=bool)
    if count > 1:
        joined[1:] = np.all(np.abs(P0[1:] - P1[:-1]) <= 1e-9, axis=1)
    joined_l = joined.tolist()
    long_l = (L > 1e-9).tolist()
    keys_l = keys.tolist()
    groups = []
    start = 0
    for i in range(1, count + 1):
        if i < count and joined_l[i] and keys_l[i] == keys_l[start] and long_l[start] and long_l[i]:
            a, b = U[start], U[i]
            cx = a[1] * b[2] - a[2] * b[1]
            cy = a[2] * b[0] - a[0] * b[2]
            cz = a[0] * b[1] - a[1] * b[0]
            if math.sqrt(cx * cx + cy * cy + cz * cz) < _COLLINEAR_EPS * 1e3 and a @ b > 0:
                continue
        groups.append((start, i))
        start = i
    return groups


def thin_path(P0, P1, groups, keys, tol, A0=None, A1=None, reach=0.0):
    """merge_collinear가 만든 묶음 중 이어진 것끼리, 사이 점이 한 직선에서 tol 안에 있으면 더 합친다.
    keys가 음수인 선분(급속 등)은 합치지 않는다. 공구 축(A0/A1)이 있으면 사이 자세도 공구 끝에서 reach 떨어진
    곳의 어긋남까지 더해 tol 안이어야 한다. tol이 0이면 그대로 돌려준다."""
    if tol <= 0.0 or len(groups) < 2:
        return groups
    P0, P1, keys = P0.tolist(), P1.tolist(), np.asarray(keys).tolist()
    if A0 is not None:
        A0, A1 = A0.tolist(), A1.tolist()

    def near(a, b):
        return abs(a[0] - b[0]) <= 1e-9 and abs(a[1] - b[1]) <= 1e-9 and abs(a[2] - b[2]) <= 1e-9

    def fits(first, last):
        """groups[first..last]를 직선 하나로 바꿔도 되는가."""
        s, e = groups[first][0], groups[last][1] - 1
        a, b = P0[s], P1[e]
        d = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
        dd = d[0] * d[0] + d[1] * d[1] + d[2] * d[2]
        if dd < 1e-12:
            return False
        before = 0.0
        for g in range(first, last):
            m = groups[g][1] - 1
            p = P1[m]
            v = (p[0] - a[0], p[1] - a[1], p[2] - a[2])
            t = (v[0] * d[0] + v[1] * d[1] + v[2] * d[2]) / dd
            if t < before or t > 1.0:
                return False                       # 되돌아가는 경로는 합치지 않는다
            before = t
            off = math.sqrt((v[0] - t * d[0]) ** 2 + (v[1] - t * d[1]) ** 2 + (v[2] - t * d[2]) ** 2)
            if A0 is not None:
                u, w, x = A0[s], A1[e], A1[m]
                off += reach * math.sqrt(sum((u[k] + (w[k] - u[k]) * t - x[k]) ** 2 for k in range(3)))
            if off > tol:
                return False
        return True

    out = []
    i, count = 0, len(groups)
    while i < count:
        j = i + 1
        while (j < count and j - i < THIN_MAX and keys[groups[i][0]] >= 0
               and keys[groups[j][0]] == keys[groups[i][0]]
               and near(P0[groups[j][0]], P1[groups[j][0] - 1])
               and (A0 is None or near(A0[groups[j][0]], A1[groups[j][0] - 1]))
               and fits(i, j)):
            j += 1
        out.append((groups[i][0], groups[j - 1][1]))
        i = j
    return out


def _stop_inner_threads():
    """Manifold 안의 병렬 처리(TBB)를 끈다(v3.4.0, Windows).

    타일마다 우리 스레드로 나눠 빼므로 불리언 하나를 또 나눌 일이 없다. 그런데 TBB는 작은 불리언마다 CPU 수만큼 스레드를
    깨워 헛돌린다(new.NC 앞 12,000이동, 1스레드: 55초·CPU 318초 → 32초·CPU 32초, 부피는 같다). TBB는 처음 쓸 때 한 번
    프로세스가 쓸 수 있는 CPU 수를 읽으므로, 그 순간만 하나로 줄였다가 바로 되돌린다. 실패하면 예전처럼 동작한다."""
    if _mf is None or os.name != 'nt' or os.environ.get('NC_MESH_INNER_THREADS') == '1':
        return
    try:
        import ctypes
        kernel = ctypes.WinDLL('kernel32')
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        pointer = ctypes.POINTER(ctypes.c_size_t)
        kernel.GetProcessAffinityMask.argtypes = (ctypes.c_void_p, pointer, pointer)
        kernel.SetProcessAffinityMask.argtypes = (ctypes.c_void_p, ctypes.c_size_t)
        process, mine, system = kernel.GetCurrentProcess(), ctypes.c_size_t(), ctypes.c_size_t()
        if not kernel.GetProcessAffinityMask(process, mine, system) or not mine.value:
            return
        kernel.SetProcessAffinityMask(process, mine.value & -mine.value)
        try:
            ball = _mf.Manifold.sphere(10.0, 256)
            (ball - ball.translate([3.0, 0.0, 0.0])).status()
        finally:
            kernel.SetProcessAffinityMask(process, mine.value)
    except Exception:  # noqa: BLE001 - 속도만 달라진다
        pass


_stop_inner_threads()


def lower_thread_priority():
    """지금 스레드가 화면·재생 스레드에 CPU를 양보하게 한다(Windows). 실패해도 계산은 그대로 된다."""
    try:
        import ctypes
        kernel = ctypes.WinDLL('kernel32')
        kernel.GetCurrentThread.restype = ctypes.c_void_p
        kernel.SetThreadPriority.argtypes = (ctypes.c_void_p, ctypes.c_int)
        kernel.SetThreadPriority(kernel.GetCurrentThread(), -1)          # THREAD_PRIORITY_BELOW_NORMAL
    except (ImportError, AttributeError, OSError):
        pass


def make_pool(tasks, limit=None, low_priority=False):
    """불리언을 나눠 할 스레드 묶음. 하나면 충분하고 양보할 것도 없으면 None."""
    workers = max(1, min(tasks, limit or os.cpu_count() or 2))
    if workers < 2:
        return None
    return ThreadPoolExecutor(max_workers=workers, initializer=lower_thread_priority if low_priority else None)


class MeshStock:
    """초고정밀 소재 — Manifold 솔리드(타일별) + 면 색 표. ZMapStock과 같은 약속으로 뷰어에 끼운다."""

    heavy = True                 # 짧은 계산도 백그라운드 스레드로
    max_workers = None                 # 불리언 스레드 수 상한(None이면 CPU 수)
    low_priority = False               # 미리 계산(v3.4.0)이 켠다
    engine_name = 'mesh'
    is_voxel = False
    wants_axes = True            # 뷰어 작업이 경사면/5축 공구 축(axes0/axes1)을 넘겨 준다

    def __init__(self, bounds, tall_tools=True, tol=MESH_CHORD_TOL):
        if _mf is None:
            raise RuntimeError(unavailable_reason())
        self.x0, self.x1 = (float(v) for v in bounds['X'])
        self.y0, self.y1 = (float(v) for v in bounds['Y'])
        self.zlo, self.ztop = (float(v) for v in bounds['Z'])
        self.tol = float(tol)
        self.resolution = self.tol                 # 정보 줄·호환용(셀이 아니라 현 오차)
        self.tall_tools = bool(tall_tools)         # 3축: 공구 위쪽(생크)도 소재 윗면 위까지 깎는다(Z-map과 같게)
        self._tile_edges()
        self._solids = {}
        self._pool = None
        self.reset()

    # -- 타일 ---------------------------------------------------------------
    def _tile_edges(self):
        lengths = [self.x1 - self.x0, self.y1 - self.y0, self.ztop - self.zlo]
        size = max((lengths[0] * lengths[1] * lengths[2] / MESH_TILE_TARGET) ** (1.0 / 3.0), MESH_TILE_MIN_MM)
        edges = []
        for lo, length in zip((self.x0, self.y0, self.zlo), lengths):
            n = max(1, int(math.floor(length / size + 0.5)))
            axis = lo + length * np.arange(n + 1) / n
            axis[1:-1] += MESH_TILE_SHIFT
            axis[-1] = lo + length
            edges.append(axis)
        self.tile_x, self.tile_y, self.tile_z = edges
        nx, ny, nz = (len(e) - 1 for e in edges)
        k, j, i = (a.ravel() for a in np.meshgrid(np.arange(nz), np.arange(ny), np.arange(nx), indexing='ij'))
        self._lo = np.column_stack([edges[0][i], edges[1][j], edges[2][k]])
        self._hi = np.column_stack([edges[0][i + 1], edges[1][j + 1], edges[2][k + 1]])

    def zones(self, count=REFINE_ZONES):
        """타일을 긴 변 방향으로 count개 구역으로 나눈 번호 목록 — 구역끼리는 따로 계산해도 결과가 같다."""
        axis = int(np.argmax([self.x1 - self.x0, self.y1 - self.y0, self.ztop - self.zlo]))
        order = np.argsort(self._lo[:, axis], kind='stable')
        return [np.sort(part) for part in np.array_split(order, min(count, len(order)))]

    def reset(self):
        self.tiles = []
        self._stock_id = None
        for lo, hi in zip(self._lo.tolist(), self._hi.tolist()):
            box = _mf.Manifold.cube((hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2])).translate(tuple(lo))
            box = box.as_original()
            if self._stock_id is None:
                self._stock_id = int(box.original_id())
            self.tiles.append(box)
        self._stock_ids = {int(t.original_id()) for t in self.tiles}
        self.id_color = {}                # Manifold 원본 ID → 공구 색 id
        self.rapid_cut_warnings = []
        self.cut_count = 0
        self._version = 0
        self._mesh_cache = None
        self._raw_cache = {}              # id(타일) → (타일, 정점, 면) — 바뀌지 않은 타일은 다시 꺼내지 않는다

    # -- 정보 ---------------------------------------------------------------
    def cell_count(self):
        return int(sum(t.num_tri() for t in self.tiles))

    def triangle_count(self):
        return self.cell_count()

    def any_cut(self):
        return self.cut_count > 0

    def extent(self):
        return ((self.x0, self.x1), (self.y0, self.y1))

    # -- 스냅샷 -------------------------------------------------------------
    def snapshot(self):
        # Manifold 객체는 바뀌지 않으므로 참조만 남긴다(복사 비용 없음).
        return (list(self.tiles), dict(self.id_color), self.cut_count)

    @staticmethod
    def snapshot_bytes(snap):
        return int(sum(t.num_tri() for t in snap[0]) * 60 + len(snap[1]) * 16 + 64)

    def snapshot_nbytes(self):
        return self.snapshot_bytes(self.snapshot())

    def restore(self, snap):
        tiles, ids, count = snap
        self.tiles = list(tiles)
        self.id_color = dict(ids)
        self.cut_count = int(count)
        self._version += 1
        self._mesh_cache = None

    def clone(self):
        other = type(self).__new__(type(self))
        other.__dict__.update(self.__dict__)
        other.tiles = list(self.tiles)
        other.id_color = dict(self.id_color)
        other.rapid_cut_warnings = list(self.rapid_cut_warnings)
        other._pool = None
        other._raw_cache = dict(self._raw_cache)
        return other

    def coarse_clone(self):
        """지금까지 깎은 모양에서 이어서 거칠게 깎을 사본."""
        other = self.clone()
        other.tol = max(self.tol, COARSE_TOL)
        other._solids = {}
        return other

    def adopt_tiles(self, other, which):
        """다른 소재(같은 타일 나눔)의 타일 which를 가져온다."""
        for idx in which:
            self.tiles[int(idx)] = other.tiles[int(idx)]
        self.id_color.update(other.id_color)
        self.cut_count = max(self.cut_count, other.cut_count)
        self._version += 1
        self._mesh_cache = None

    # -- 공구 ---------------------------------------------------------------
    def _solid_for(self, tool, tall):
        if tall:
            height = (self.ztop - self.zlo) + max(tool.length, tool.cut_length) + 1.0
        else:
            height = max(tool.cut_length, 1e-3)
        key = (id(tool), round(height, 6))
        solid = self._solids.get(key)
        if solid is None:
            solid = ToolSolid(tool, height, self.tol)
            self._solids[key] = solid
        return solid

    def _sweep(self, solid, p0, p1, a0, a1):
        """한 선분의 스윕 Manifold. 축이 같으면 정확한 민코프스키 합, 축이 바뀌면(동시 5축)
        잘게 나눠 두 자세의 볼록 껍질로 잇는다."""
        if a0 is None:
            verts, tris = solid.sweep_arrays(p0, p1)
            return _manifold_from(verts, tris)
        cosang = float(np.clip(np.dot(a0, a1), -1.0, 1.0))
        angle = math.degrees(math.acos(cosang))
        if angle < 0.05:
            V, N = solid.oriented(a0)
            verts, tris = solid.sweep_arrays(p0, p1, V, N)
            return _manifold_from(verts, tris)
        steps = max(1, int(math.ceil(angle / 1.0)))
        parts = []
        prev_p, prev_a = p0, a0
        for k in range(1, steps + 1):
            t = k / steps
            p = p0 + (p1 - p0) * t
            a = a0 * (1 - t) + a1 * t
            a = a / max(np.linalg.norm(a), 1e-12)
            V0, _n0 = solid.oriented(prev_a)
            V1, _n1 = solid.oriented(a)
            parts.append(_mf.Manifold.hull_points(np.concatenate([V0 + prev_p, V1 + p])))
            prev_p, prev_a = p, a
        return _mf.Manifold.batch_boolean(parts, _mf.OpType.Add) if len(parts) > 1 else parts[0]

    # -- 절삭 ---------------------------------------------------------------
    def _pool_get(self):
        if self._pool is None:
            self._pool = make_pool(len(self.tiles), self.max_workers, self.low_priority)
        return self._pool

    def _tiles_hit(self, bbox, only=None):
        if bbox[2] >= self.ztop:
            return np.zeros(0, dtype=np.int64)
        lo, hi = (self._lo, self._hi) if only is None else (self._lo[only], self._hi[only])
        hit = np.nonzero((bbox[0] < hi[:, 0]) & (bbox[3] > lo[:, 0]) & (bbox[1] < hi[:, 1]) & (bbox[4] > lo[:, 1])
                         & (bbox[2] < hi[:, 2]) & (bbox[5] > lo[:, 2]))[0]
        return hit if only is None else only[hit]

    def _subtract(self, items, only=None, cancel=None):
        """items: [(스윕, 상자, 급속인가)] — 타일마다 순서대로 뺀다. 급속마다 실제로 깎은 부피를 돌려준다.

        v3.3.0: 급속도 타일 안에서 순서대로 판정한다. 전에는 급속을 만날 때마다 모든 타일의 계산을 끝내야 해서
        급속이 많은 프로그램은 스레드가 거의 일하지 못했다(판정 결과는 같다)."""
        jobs = {}
        for n, (_man, bbox, _rapid) in enumerate(items):
            for idx in self._tiles_hit(bbox, only):
                jobs.setdefault(int(idx), []).append(n)

        def work(job):
            idx, order = job
            cur, removed = self.tiles[idx], []
            for n in order:
                if cur.is_empty() or (cancel is not None and cancel()):
                    break
                man, _bbox, rapid = items[n]
                if rapid:
                    volume = (cur ^ man).volume()
                    if volume <= MESH_RAPID_EPS:
                        continue
                    removed.append((n, volume))
                # v3.0.2: 스윕을 하나씩 뺀다. 한꺼번에 넘기면 겹친 스윕끼리의 합집합을 먼저 만들어 훨씬 느리다(결과 부피는 같다).
                cur = cur - man
                cur.status()
            return idx, cur, removed

        todo = sorted(jobs.items(), key=lambda job: -len(job[1]))
        pool = self._pool_get() if len(todo) > 1 else None
        rapid_volume = {}
        for idx, cur, removed in (pool.map(work, todo) if pool is not None else map(work, todo)):
            self.tiles[idx] = cur
            for n, volume in removed:
                rapid_volume[n] = rapid_volume.get(n, 0.0) + volume
        self._version += 1
        self._mesh_cache = None
        return rapid_volume

    def _near(self, P0, P1, tools, tool_idx, vertical, tall, only):
        """이동마다 공구가 구역(only, None이면 소재 전체)에 닿을 수 있는가 — 넉넉한 상자로 본다."""
        lo = self._lo[only].min(axis=0) if only is not None else self._lo.min(axis=0)
        hi = self._hi[only].max(axis=0) if only is not None else self._hi.max(axis=0)
        radius = np.array([0.0 if t is None else float(t.radius) for t in tools] + [0.0])
        length = np.array([0.0 if t is None else float(t.cut_length) for t in tools] + [0.0])
        slot = np.where((tool_idx >= 0) & (tool_idx < len(tools)), tool_idx, len(tools))
        side = radius[slot] + np.where(vertical, 0.0, length[slot]) + 1e-3
        up = np.inf if tall else radius[slot] + length[slot] + 1e-3
        a, b = np.minimum(P0, P1), np.maximum(P0, P1)
        down = np.where(vertical, 1e-3, side)
        return ((a[:, 0] - side < hi[0]) & (b[:, 0] + side > lo[0]) & (a[:, 1] - side < hi[1]) & (b[:, 1] + side > lo[1])
                & (a[:, 2] - down < hi[2]) & (b[:, 2] + up > lo[2]))

    def cut_batch(self, P0, P1, tools, tool_idx, rapid, color, src_lines=None, seqs=None,
                  cancel=None, progress=None, chunk=MESH_CHUNK_SEGMENTS, use_numba=None,
                  axes0=None, axes1=None, only=None):
        """ZMapStock.cut_batch와 같은 약속(+ 공구 축 axes0/axes1, None이면 +Z). only: 이 번호의 타일만 깎는다.
        돌려줌: 끝까지 했으면 True, 취소로 멈췄으면 False."""
        P0 = np.ascontiguousarray(P0, dtype=np.float64).reshape(-1, 3)
        P1 = np.ascontiguousarray(P1, dtype=np.float64).reshape(-1, 3)
        total = P0.shape[0]
        if total == 0:
            return True
        tool_idx = np.asarray(tool_idx, dtype=np.int64)
        rapid = np.asarray(rapid, dtype=bool)
        color = np.asarray(color, dtype=np.int64)
        tall = self.tall_tools and axes0 is None
        if axes0 is not None:
            axes0 = np.asarray(axes0, dtype=np.float64).reshape(-1, 3)
            axes1 = axes0 if axes1 is None else np.asarray(axes1, dtype=np.float64).reshape(-1, 3)
            vertical = (np.abs(axes0[:, 2]) > 1.0 - 1e-12) & (np.abs(axes1[:, 2]) > 1.0 - 1e-12) \
                & (axes0[:, 2] > 0) & (axes1[:, 2] > 0)
        else:
            vertical = np.ones(total, dtype=bool)
        valid = (tool_idx >= 0) & (tool_idx < len(tools))
        valid &= np.array([tools[int(t)] is not None if 0 <= t < len(tools) else False for t in tool_idx],
                          dtype=bool)
        chunk = max(1, int(chunk or MESH_CHUNK_SEGMENTS))

        # 합쳐도 되는지 가르는 값(공구·색·급속·수직·유효)을 정수 하나로
        keys = ((tool_idx + 1) * 65536 + (color + 1)) * 8 + rapid * 4 + vertical * 2 + valid
        groups = merge_collinear(P0, P1, keys) if total > 1 else [(0, 1)]
        thin = path_tolerance(self.tol)
        if thin > 0.0:
            reach = max((float(t.cut_length) for t in tools if t is not None), default=0.0)
            groups = thin_path(P0, P1, groups, np.where(rapid | ~valid, -1, keys), thin, axes0, axes1, reach)

        starts = np.array([s for s, _e in groups], dtype=np.int64)
        ends = np.array([e - 1 for _s, e in groups], dtype=np.int64)
        near = self._near(P0[starts], P1[ends], tools, tool_idx[starts], vertical[starts], tall, only) & valid[starts]
        items, owner, tris, done_mark = [], [], 0, 0
        warned = []

        def subtract():
            nonlocal items, owner, tris
            volumes = self._subtract(items, only, cancel)
            for n, (s, e) in enumerate(owner):
                if items[n][2]:
                    if volumes.get(n, 0.0) <= MESH_RAPID_EPS:
                        continue
                    for g in range(s, e):
                        src = None if src_lines is None else src_lines[g]
                        seq = None if seqs is None else seqs[g]
                        warned.append((None if src is None else int(src), None if seq is None else int(seq)))
                self.cut_count += 1
            items, owner, tris = [], [], 0

        for gi, (s, e) in enumerate(groups):
            if gi % 16 == 0:
                if cancel is not None and cancel():
                    return False
                if progress is not None and gi and s - done_mark >= chunk:
                    progress(s, total)
                    done_mark = s
            if not near[gi]:
                continue
            tool = tools[int(tool_idx[s])]
            p0, p1 = P0[s], P1[e - 1]
            if vertical[s]:
                man = self._sweep(self._solid_for(tool, tall), p0, p1, None, None)
            else:
                man = self._sweep(self._solid_for(tool, False), p0, p1, axes0[s], axes1[e - 1])
            if man.is_empty():
                continue
            man = man.as_original()
            bbox = man.bounding_box()
            if bbox[2] >= self.ztop - 1e-9 or bbox[0] >= self.x1 or bbox[3] <= self.x0 \
                    or bbox[1] >= self.y1 or bbox[4] <= self.y0 or bbox[5] <= self.zlo:
                continue                                    # 소재 밖(허공) 이동
            self.id_color[int(man.original_id())] = int(color[s])
            items.append((man, bbox, bool(rapid[s])))
            owner.append((s, e))
            tris += man.num_tri()
            if len(items) >= MESH_BATCH_SWEEPS or tris >= MESH_BATCH_TRIS:
                subtract()
        if cancel is not None and cancel():
            return False
        subtract()
        if cancel is not None and cancel():
            return False
        self.rapid_cut_warnings.extend(warned)
        if progress is not None and done_mark < total:
            progress(total, total)
        return True

    def cut_point(self, pt, tool, color_id=None):
        p = np.asarray(pt, dtype=np.float64).reshape(1, 3)
        self.cut_batch(p, p, [tool], [0], [False], [-1 if color_id is None else color_id])

    def cut_segment(self, p0, p1, tool, rapid=False, src_line=None, seq=None, color_id=None):
        self.cut_batch(np.asarray(p0, dtype=np.float64).reshape(1, 3),
                       np.asarray(p1, dtype=np.float64).reshape(1, 3),
                       [tool], [0], [rapid], [-1 if color_id is None else color_id],
                       src_lines=[src_line], seqs=[seq])

    # -- 결과 ---------------------------------------------------------------
    def volume(self):
        return float(sum(t.volume() for t in self.tiles))

    def solid(self):
        """타일을 하나로 합친 닫힌 솔리드(STL·검사용)."""
        if len(self.tiles) == 1:
            return self.tiles[0]
        return _mf.Manifold.batch_boolean(list(self.tiles), _mf.OpType.Add)

    def _face_color_ids(self, mesh):
        """삼각형마다 공구 색 id(-1 = 원래 소재 면)."""
        tri_count = len(mesh.tri_verts)
        out = np.full(tri_count, -1, dtype=np.int64)
        run_index = np.asarray(mesh.run_index, dtype=np.int64)
        run_ids = np.asarray(mesh.run_original_id, dtype=np.int64)
        for k in range(len(run_ids)):
            cid = self.id_color.get(int(run_ids[k]))
            if cid is None:
                continue
            out[run_index[k] // 3: run_index[k + 1] // 3] = cid
        return out

    def _raw_mesh(self):
        """모든 타일을 이어 붙인 (정점 float64, 면 int64, 색 id). 바뀌지 않은 타일은 전에 꺼낸 것을 쓴다."""
        cache = self._mesh_cache
        if cache is not None and cache[0] == self._version:
            return cache[1]
        keep, verts, faces, cids, base = {}, [], [], [], 0
        for t in self.tiles:
            entry = self._raw_cache.get(id(t))
            if entry is None or entry[0] is not t:
                mesh = t.to_mesh()
                entry = (t, np.asarray(mesh.vert_properties, dtype=np.float64)[:, :3].copy(),
                         np.asarray(mesh.tri_verts, dtype=np.int64).copy(), self._face_color_ids(mesh))
            keep[id(t)] = entry
            if len(entry[2]):
                verts.append(entry[1])
                faces.append(entry[2] + base)
                cids.append(entry[3])
                base += len(entry[1])
        self._raw_cache = keep
        raw = (np.concatenate(verts), np.concatenate(faces), np.concatenate(cids)) if verts else (
            np.zeros((0, 3)), np.zeros((0, 3), np.int64), np.zeros(0, np.int64))
        self._mesh_cache = (self._version, raw)
        return raw

    def _face_palette(self, cids, verts_z, color_map, mode, default_color):
        default_rgba = np.asarray(default_color, dtype=np.float32)
        count = cids.shape[0]
        if mode == 'solid' or (mode != 'depth' and not color_map):
            return np.tile(default_rgba, (count, 1))
        if mode == 'depth':
            return nc_sim.depth_colors(verts_z, self.ztop, self.zlo, default_rgba[3])
        max_id = max(color_map)
        palette = np.tile(default_rgba, (max_id + 2, 1))
        for cid, rgba in color_map.items():
            if 0 <= cid <= max_id:
                palette[cid + 1] = np.asarray(rgba, dtype=np.float32)
        return palette[np.clip(cids, -1, max_id) + 1]

    def _seam_mask(self, V, Fc):
        """타일끼리 맞닿은 안쪽 경계면(화면에 보이면 안 되는 면)."""
        keep = np.ones(Fc.shape[0], dtype=bool)
        for axis, edges in enumerate((self.tile_x, self.tile_y, self.tile_z)):
            if len(edges) <= 2:
                continue
            at = np.clip(np.searchsorted(edges, V[:, axis] + 1e-5) - 1, 0, len(edges) - 1)
            on = (np.abs(V[:, axis] - edges[at]) < 1e-5) & (at > 0) & (at < len(edges) - 1)
            seam = np.where(on, at, -1)[Fc]                     # 세 꼭짓점이 모두 같은 안쪽 경계 위
            keep &= ~((seam[:, 0] >= 0) & (seam[:, 0] == seam[:, 1]) & (seam[:, 0] == seam[:, 2]))
        return keep

    def display_mesh(self, max_n=None, color_map=None, mode='tool',
                     default_color=nc_sim.DEFAULT_STOCK_COLOR, edges=True, quads_max=None):
        """화면용 (verts, faces, colors, edge_verts). 면마다 정점을 따로 둬서(평면 음영) 면 색이
        섞이지 않고, 빛 방향에 따른 밝기를 색에 구워 넣어 곡면이 보이게 한다."""
        light = np.asarray(MESH_LIGHT, dtype=np.float64)
        light /= np.linalg.norm(light)
        V, Fc, cids = self._raw_mesh()
        if Fc.shape[0] == 0:
            return (np.zeros((0, 3), np.float32), np.zeros((0, 3), np.int32),
                    np.zeros((0, 4), np.float32), np.zeros((0, 3), np.float32))
        keep = self._seam_mask(V, Fc)
        F, ci = Fc[keep], cids[keep]
        tri = V[F]                                            # (k, 3, 3)
        n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        n /= np.maximum(np.linalg.norm(n, axis=1), 1e-30)[:, None]
        shade = MESH_SHADE_MIN + (1.0 - MESH_SHADE_MIN) * np.abs(n @ light)
        zc = tri[:, :, 2].mean(axis=1) if mode == 'depth' else None
        rgba = np.array(self._face_palette(ci, zc, color_map, mode, default_color), dtype=np.float32, copy=True)
        rgba[:, :3] *= shade[:, None].astype(np.float32)
        verts = tri.reshape(-1, 3).astype(np.float32)
        colors = np.repeat(rgba, 3, axis=0)
        faces = np.arange(verts.shape[0], dtype=np.int32).reshape(-1, 3)
        edge_verts = crease_edges_tri(V, F, MESH_CREASE_DEG) if edges else np.zeros((0, 3), np.float32)
        if edge_verts.shape[0] > 2 * nc_sim.SIM_EDGE_SEGMENT_LIMIT:
            keep = np.linspace(0, edge_verts.shape[0] // 2 - 1, nc_sim.SIM_EDGE_SEGMENT_LIMIT).astype(np.int64)
            edge_verts = edge_verts.reshape(-1, 2, 3)[keep].reshape(-1, 3)
        return verts, faces, colors, edge_verts

    def to_mesh(self, color_map=None, default_color=nc_sim.DEFAULT_STOCK_COLOR, mode='tool'):
        """닫힌 삼각형 메쉬(STL 내보내기): (verts float32, faces int32, colors float32)."""
        whole = self.solid()
        mesh = whole.to_mesh()
        V = np.asarray(mesh.vert_properties, dtype=np.float32)[:, :3].copy()
        F = np.asarray(mesh.tri_verts, dtype=np.int32).copy()
        colors = np.tile(np.asarray(default_color, dtype=np.float32), (V.shape[0], 1))
        return V, F, colors


def crease_edges_tri(V, F, angle_deg):
    """이웃한 두 삼각형의 법선이 angle_deg 넘게 꺾이는 모서리 — (2M, 3) float32. 한쪽 면만 있는
    모서리(타일 경계)는 그리지 않는다."""
    if F.shape[0] == 0:
        return np.zeros((0, 3), dtype=np.float32)
    tri = V[F]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-30)[:, None]
    a = np.concatenate([F[:, 0], F[:, 1], F[:, 2]])
    b = np.concatenate([F[:, 1], F[:, 2], F[:, 0]])
    owner = np.tile(np.arange(F.shape[0]), 3)
    lo = np.minimum(a, b)
    hi = np.maximum(a, b)
    key = lo * (V.shape[0] + 1) + hi
    order = np.argsort(key, kind='stable')
    ks = key[order]
    same = ks[1:] == ks[:-1]
    first = order[:-1][same]
    second = order[1:][same]
    cosang = np.einsum('ij,ij->i', n[owner[first]], n[owner[second]])
    sharp = cosang < math.cos(math.radians(angle_deg))
    e_lo, e_hi = lo[first][sharp], hi[first][sharp]
    pts = np.stack([V[e_lo], V[e_hi]], axis=1).reshape(-1, 3)
    return np.ascontiguousarray(pts, dtype=np.float32)
