# -*- coding: utf-8 -*-
"""v2.9.6: 밀링 충돌 검사(순수 numpy, Qt 비의존). 화면에 보이는 소재 엔진과 별개로 돈다.

검사하는 것
- 홀더와 소재 : 실행 순서대로 소재(Z-map)를 깎으면서, 그 순간 남아 있는 소재보다 홀더가 낮아지는지 본다.
- 급속과 소재 : G00 이동이 소재를 깎는지와 깎인 깊이.
- 공구·홀더와 바이스 : 소재 양쪽 조(jaw)를 상자로 보고 이동 선분과의 거리를 식으로 구한다.

홀더는 원통을 쌓은 것이라 각 원통의 아랫면만 보면 된다(Z-map에서 아랫면 위의 옆면은 같은 칸에서 걸린다).
칸 하나에서 홀더 아랫면은 그 원통이 칸을 덮는 구간의 양 끝 중 낮은 쪽이 가장 낮다. 같은 이동에서 공구가
먼저 깎는 칸은 공구가 닿기 전까지만 본다.

3축(공구 축 = +Z) 전용이다. 경사면·5축과 선반은 호출하는 쪽이 "검사 안 함"으로 알린다.
안드로이드 앱의 src/sim/collision.ts와 같은 식·같은 상수여야 한다.
"""
import math

import numpy as np

import nc_sim

EPS = 0.01                  # 이보다 얕은 겹침은 닿은 것으로 보지 않는다(mm) — float32 높이의 반올림 여유
GROUP_GAP = 5               # 같은 공구·같은 종류의 충돌이 이 실행 줄 수 안에 이어지면 한 건으로 묶는다
TOOL_STEPS = 64             # 바이스 검사에서 공구 날 형상을 나누는 수
TARGET_CELLS = 1_000_000    # 검사용 소재 격자의 목표 칸 수
CHUNK = 500                 # 취소·진행률 확인 단위(선분 수)

KINDS = ('holder', 'rapid', 'vise_tool', 'vise_holder')
KIND_LABELS = {'holder': '홀더와 소재', 'rapid': '급속과 소재',
               'vise_tool': '공구와 바이스', 'vise_holder': '홀더와 바이스'}

DEFAULT_OPTIONS = {
    'holder': True, 'vise': False, 'rapid': True, 'stop': True, 'clearance': 0.5,
    'vise_axis': 'Y', 'vise_grip': 8.0, 'vise_width': 150.0, 'vise_thick': 40.0,
}


def clean_options(raw):
    out = dict(DEFAULT_OPTIONS)
    for key, default in DEFAULT_OPTIONS.items():
        value = (raw or {}).get(key, default)
        if isinstance(default, bool):
            out[key] = value if isinstance(value, bool) else str(value).lower() in ('true', '1')
        elif key == 'vise_axis':
            out[key] = value if value in ('X', 'Y') else default
        else:
            try:
                number = float(value)
            except (TypeError, ValueError):
                number = default
            out[key] = number if math.isfinite(number) and number >= 0 else default
    return out


def options_active(options):
    return bool(options['holder'] or options['vise'] or options['rapid'])


def undersides(solids):
    """원통 목록 → 걸릴 수 있는 아랫면만 [(반경, 공구 끝에서 높이)]. 아래 원통보다 좁은 단은 가려진다."""
    out = []
    widest = 0.0
    for radius, bottom, _top in sorted(solids, key=lambda s: s[1]):
        if radius > widest:
            out.append((float(radius), float(bottom)))
            widest = radius
    return out


def tool_undersides(shape):
    """공구 날 형상을 원판으로 나눈 것 [(반경, 공구 끝에서 높이)] — 바이스 검사용."""
    radii = [shape.radius * k / TOOL_STEPS for k in range(TOOL_STEPS + 1)]
    out = []
    for radius in radii:
        height = float(shape.height_at(min(radius, shape.radius)) or 0.0)
        if out and abs(out[-1][1] - height) < 1e-12:
            out[-1] = (radius, height)
        else:
            out.append((radius, height))
    return out


def vise_boxes(bounds, options):
    """바이스 조 두 개 [(xlo, xhi, ylo, yhi, 윗면 z)]. 조 방향(조이는 방향) 축의 소재 양쪽에 붙는다."""
    top = float(bounds['Z'][0]) + options['vise_grip']
    along, across = ('X', 'Y') if options['vise_axis'] == 'X' else ('Y', 'X')
    lo, hi = (float(v) for v in bounds[along])
    mid = (float(bounds[across][0]) + float(bounds[across][1])) / 2.0
    half = options['vise_width'] / 2.0
    thick = options['vise_thick']
    if thick <= 0 or half <= 0:
        return []
    boxes = []
    for a, b in ((lo - thick, lo), (hi, hi + thick)):
        if along == 'X':
            boxes.append((a, b, mid - half, mid + half, top))
        else:
            boxes.append((mid - half, mid + half, a, b, top))
    return boxes


# --------------------------------------------------------------------------
# 홀더와 소재
# --------------------------------------------------------------------------

def _cell_range(lo, hi, origin, res, count):
    return (max(int(math.floor((lo - origin) / res)), 0),
            min(int(math.ceil((hi - origin) / res)), count - 1))


def _under_depth(stock, a, b, radius, zb, tool_radius):
    """선분 a→b를 지나는 동안 (반경, 높이 zb) 아랫면이 소재 안으로 들어간 최대 깊이. 안 닿으면 음수일 수 있다."""
    ax, ay, az = (float(v) for v in a)
    dx, dy, dz = (float(q) - float(p) for p, q in zip(a, b))
    if min(az, az + dz) + zb >= stock.ztop:
        return -math.inf
    res = stock.resolution
    ix0, ix1 = _cell_range(min(ax, ax + dx) - radius, max(ax, ax + dx) + radius, stock.x0, res, stock.nx)
    iy0, iy1 = _cell_range(min(ay, ay + dy) - radius, max(ay, ay + dy) + radius, stock.y0, res, stock.ny)
    if ix0 > ix1 or iy0 > iy1:
        return -math.inf
    px = (stock.x0 + np.arange(ix0, ix1 + 1) * res - ax)[None, :]
    py = (stock.y0 + np.arange(iy0, iy1 + 1) * res - ay)[:, None]
    heights = stock.heights[iy0:iy1 + 1, ix0:ix1 + 1].astype(np.float64)
    r2 = radius * radius + 1e-9
    t2 = tool_radius * tool_radius + 1e-9
    len2 = dx * dx + dy * dy
    if len2 < 1e-18:
        d2 = px * px + py * py
        ok = (d2 <= r2) & (d2 > t2)
        low = np.full(heights.shape, min(az, az + dz))
    else:
        foot = (px * dx + py * dy) / len2
        qx, qy = px - foot * dx, py - foot * dy
        d2 = qx * qx + qy * qy
        half = np.sqrt(np.maximum(r2 - d2, 0.0) / len2)
        lo = np.maximum(foot - half, 0.0)
        hi = np.minimum(foot + half, 1.0)
        thalf = np.sqrt(np.maximum(t2 - d2, 0.0) / len2)
        cut = (d2 <= t2) & (foot + thalf >= 0.0) & (foot - thalf <= 1.0)
        enter = foot - thalf
        hi = np.where(cut, np.minimum(hi, enter), hi)
        ok = (d2 <= r2) & (lo <= hi) & ~(cut & (enter <= 0.0))
        low = az + dz * (hi if dz < 0 else lo)
    if not ok.any():
        return -math.inf
    return float(np.max(heights[ok] - (low[ok] + zb)))


def _load_numba():
    if nc_sim._load_numba() is None:
        return None
    try:
        import nc_collision_numba
        return nc_collision_numba
    except Exception:  # noqa: BLE001 - 없으면 numpy로 계산한다
        return None


def _scan_stock(stock, seg, tools, holders, clearance, cancel, progress, use_numba):
    """선분마다 (홀더 깊이, 여유를 더한 홀더의 깊이, 급속이 깎은 깊이). 취소하면 None."""
    total = len(seg['seq1'])
    depth = np.full(total, -np.inf)
    near = np.full(total, -np.inf)
    rapid_depth = np.zeros(total)
    p0 = np.ascontiguousarray(seg['p0'], dtype=np.float64).reshape(-1, 3)
    p1 = np.ascontiguousarray(seg['p1'], dtype=np.float64).reshape(-1, 3)
    slot, rapid = seg['slot'], seg['rapid']
    kernel = _load_numba() if use_numba in (None, True) else None
    if use_numba is None and total < nc_sim.SIM_NUMBA_MIN_SEGMENTS:
        kernel = None
    if kernel is not None:
        packed = kernel.pack(stock, tools, holders)
    for start in range(0, total, CHUNK):
        if cancel is not None and cancel():
            return None
        end = min(start + CHUNK, total)
        if kernel is not None:
            kernel.scan(stock, packed, p0[start:end], p1[start:end], slot[start:end], rapid[start:end],
                        clearance, depth[start:end], near[start:end], rapid_depth[start:end])
        else:
            for m in range(start, end):
                k = int(slot[m])
                tool = tools[k]
                if tool is None:
                    continue
                for radius, zb in holders[k] or ():
                    depth[m] = max(depth[m], _under_depth(stock, p0[m], p1[m], radius, zb, tool.radius))
                    near[m] = max(near[m], _under_depth(stock, p0[m], p1[m], radius + clearance,
                                                        zb - clearance, tool.radius))
                before = stock.heights.copy() if rapid[m] else None
                stock.cut_batch(p0[m:m + 1], p1[m:m + 1], [tool], [0], [False], [0], use_numba=False)
                if before is not None:
                    rapid_depth[m] = float(np.max(before.astype(np.float64) - stock.heights))
        if progress is not None:
            progress(end, total)
    return depth, near, rapid_depth


# --------------------------------------------------------------------------
# 바이스
# --------------------------------------------------------------------------

def _span_box(ax, ay, dx, dy, x0, x1, y0, y1):
    """선분이 직사각형 안에 있는 t 구간 (lo, hi) 배열. 없으면 lo > hi."""
    lo = np.zeros_like(ax)
    hi = np.ones_like(ax)
    for p, d, a, b in ((ax, dx, x0, x1), (ay, dy, y0, y1)):
        still = np.abs(d) < 1e-12
        safe = np.where(still, 1.0, d)
        t0, t1 = (a - p) / safe, (b - p) / safe
        t0, t1 = np.minimum(t0, t1), np.maximum(t0, t1)
        inside = (p >= a) & (p <= b)
        lo = np.where(still, np.where(inside, lo, 2.0), np.maximum(lo, t0))
        hi = np.where(still, np.where(inside, hi, -1.0), np.minimum(hi, t1))
    return lo, hi


def _span_circle(ax, ay, dx, dy, cx, cy, radius):
    px, py = cx - ax, cy - ay
    len2 = dx * dx + dy * dy
    still = len2 < 1e-18
    safe = np.where(still, 1.0, len2)
    foot = np.where(still, 0.0, (px * dx + py * dy) / safe)
    qx, qy = px - foot * dx, py - foot * dy
    rest = radius * radius - (qx * qx + qy * qy)
    half = np.sqrt(np.maximum(rest, 0.0) / safe)
    lo = np.where(still, 0.0, np.maximum(foot - half, 0.0))
    hi = np.where(still, 1.0, np.minimum(foot + half, 1.0))
    return np.where(rest >= 0.0, lo, 2.0), np.where(rest >= 0.0, hi, -1.0)


def _box_depth(p0, p1, box, radius, zb):
    """선분마다 (반경, 높이 zb) 아랫면이 상자 윗면 아래로 내려간 최대 깊이(안 닿으면 -inf)."""
    x0, x1, y0, y1, top = box
    ax, ay, az = p0[:, 0], p0[:, 1], p0[:, 2]
    dx, dy, dz = p1[:, 0] - ax, p1[:, 1] - ay, p1[:, 2] - az
    spans = [_span_box(ax, ay, dx, dy, x0 - radius, x1 + radius, y0, y1),
             _span_box(ax, ay, dx, dy, x0, x1, y0 - radius, y1 + radius)]
    spans += [_span_circle(ax, ay, dx, dy, cx, cy, radius) for cx in (x0, x1) for cy in (y0, y1)]
    # 상자를 반경만큼 부풀린 모양은 볼록하므로 조각 구간들의 합도 한 구간이다
    lo = np.full(len(ax), 2.0)
    hi = np.full(len(ax), -1.0)
    for a, b in spans:
        ok = a <= b
        lo = np.where(ok, np.minimum(lo, a), lo)
        hi = np.where(ok, np.maximum(hi, b), hi)
    low = az + dz * np.where(dz < 0, hi, lo)
    return np.where(lo <= hi, top - (low + zb), -np.inf)


def _scan_vise(seg, boxes, discs_of_slot, clearance):
    """선분마다 (깊이, 여유를 더한 깊이)."""
    total = len(seg['seq1'])
    depth = np.full(total, -np.inf)
    near = np.full(total, -np.inf)
    if not boxes:
        return depth, near
    zmin = np.minimum(seg['p0'][:, 2], seg['p1'][:, 2])
    top = boxes[0][4]
    for slot, discs in enumerate(discs_of_slot):
        if not discs:
            continue
        lowest = min(zb for _r, zb in discs)
        idx = np.nonzero((seg['slot'] == slot) & (zmin + lowest - clearance < top))[0]
        if not len(idx):
            continue
        p0, p1 = seg['p0'][idx], seg['p1'][idx]
        for box in boxes:
            for radius, zb in discs:
                depth[idx] = np.maximum(depth[idx], _box_depth(p0, p1, box, radius, zb))
                near[idx] = np.maximum(near[idx], _box_depth(p0, p1, box, radius + clearance, zb - clearance))
    return depth, near


# --------------------------------------------------------------------------
# 모으기
# --------------------------------------------------------------------------

def _group(kind, seg, depth, near, clearance):
    """선분별 깊이 → 이어진 줄끼리 묶은 충돌 목록. 여유만 모자란 묶음은 hit=False, 깊이 0."""
    groups = []
    open_of_slot = {}
    for m in np.nonzero((depth > EPS) | (near > EPS))[0]:
        seq, slot, src = int(seg['seq1'][m]), int(seg['slot'][m]), int(seg['src'][m])
        hit = bool(depth[m] > EPS)
        group = open_of_slot.get(slot)
        if group is None or seq - group['last_seq'] > GROUP_GAP:
            group = {'kind': kind, 'slot': slot, 'seq': seq, 'line': src, 'last_seq': seq, 'last_line': src,
                     'hit': False, 'hit_seq': None, 'depth': 0.0}
            open_of_slot[slot] = group
            groups.append(group)
        group['last_seq'], group['last_line'] = seq, src
        if hit:
            if not group['hit']:
                # 여유 부족으로 시작했다가 실제로 닿으면 닿은 줄을 대표로 한다
                group.update(hit=True, hit_seq=seq, line=src)
            group['depth'] = max(group['depth'], float(depth[m]))
    return groups


def run_check(seg, tools, holders, bounds, options, resolution=None, cancel=None, progress=None, use_numba=None):
    """프로그램 전체를 검사한다.

    seg     : 뷰어 sim_seg (p0, p1, seq1, src, rapid, slot)
    tools   : 슬롯별 ToolShape
    holders : 슬롯별 홀더 원통 목록(HolderSpecStore.resolve의 solids) 또는 None(그 홀더는 검사하지 않음)
    돌려줌  : 충돌 목록(실행 순서) — kind, slot, seq, line, last_seq, last_line, hit, hit_seq, depth. 취소하면 None."""
    options = clean_options(options)
    clearance = options['clearance']
    faces = [undersides(h) if h else None for h in holders]
    groups = []
    if options['holder'] or options['rapid']:
        stock = nc_sim.ZMapStock(bounds, resolution or nc_sim.auto_resolution(bounds, TARGET_CELLS))
        used = faces if options['holder'] else [None] * len(faces)
        scanned = _scan_stock(stock, seg, tools, used, clearance, cancel, progress, use_numba)
        if scanned is None:
            return None
        depth, near, rapid_depth = scanned
        if options['holder']:
            groups += _group('holder', seg, depth, near, clearance)
        if options['rapid']:
            groups += _group('rapid', seg, rapid_depth, np.full(len(depth), -np.inf), clearance)
    if options['vise']:
        boxes = vise_boxes(bounds, options)
        groups += _group('vise_tool', seg, *_scan_vise(
            seg, boxes, [None if t is None else tool_undersides(t) for t in tools], clearance), clearance)
        groups += _group('vise_holder', seg, *_scan_vise(seg, boxes, faces, clearance), clearance)
    groups.sort(key=lambda g: (g['hit_seq'] if g['hit'] else g['seq'], KINDS.index(g['kind']), g['slot']))
    return groups


def next_stop(groups, seq_from, seq_to):
    """(seq_from, seq_to] 안에서 처음 닿는 충돌의 seq. 없으면 None. 여유만 모자란 곳에서는 멈추지 않는다."""
    stops = [g['hit_seq'] for g in groups if g['hit'] and seq_from < g['hit_seq'] <= seq_to]
    return min(stops) if stops else None
