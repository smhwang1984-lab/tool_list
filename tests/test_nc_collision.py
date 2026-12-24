# -*- coding: utf-8 -*-
"""v2.9.6: 홀더 이름 해석·사양 저장소·충돌 검사 코어."""
import json

import numpy as np
import pytest

import nc_collision as col
import nc_holder as nh
import nc_sim

BOUNDS = {'X': (0.0, 100.0), 'Y': (0.0, 60.0), 'Z': (-30.0, 0.0)}


def flat(d, so=100.0):
    return nc_sim.tool_shape_from_values('FLAT E/M', d, fl=20.0, so=so)


def make_seg(points, rapid=None, slot=None):
    pts = np.array(points, dtype=np.float64)
    n = len(pts) - 1
    return {'p0': pts[:-1], 'p1': pts[1:], 'seq1': np.arange(1, n + 1), 'src': np.arange(1, n + 1) + 100,
            'rapid': np.array(rapid if rapid is not None else [False] * n, dtype=bool),
            'slot': np.array(slot if slot is not None else [0] * n, dtype=np.int32),
            'color': np.zeros(n, dtype=np.int16)}


def check(seg, tools, holders, numba=False, **options):
    base = dict(holder=True, rapid=False, vise=False, clearance=0.0)
    base.update(options)
    return col.run_check(seg, tools, holders, BOUNDS, base, resolution=0.5, use_numba=numba)


# ---------- 이름과 사양 ----------
@pytest.mark.parametrize('name, taper, chuck, gauge', [
    ('BT40-SK16-120', 'BT40', 'SK16', 120.0), ('BT40- FMC22-90', 'BT40', 'FMC22', 90.0),
    ('bt40-dmg32-105', 'BT40', 'DMG32', 105.0), ('HSK-A63-SK10-100', 'HSKA63', 'SK10', 100.0),
    ('ER25-75', '', '', None), ('ER25', '', '', None), ('', '', '', None)])
def test_holder_name(name, taper, chuck, gauge):
    info = nh.parse_holder_name(name)
    assert (info['taper'], info['chuck'], info['gauge']) == (taper, chuck, gauge)


def test_top_stage_length_is_automatic():
    solids = nh.build_holder([[40, 35], [44, 999]], 120, (63, 27))
    assert solids == [(20.0, 0.0, 35.0), (22.0, 35.0, 93.0), (31.5, 93.0, 120.0)]
    # 단을 줄이고 늘려도 전체 길이는 기준면 길이와 같다
    assert nh.build_holder([[40, None]], 120, (63, 27))[0] == (20.0, 0.0, 93.0)
    assert nh.build_holder([[30, 10], [40, 20], [44, None]], 90, (63, 27))[-1][2] == 90.0
    with pytest.raises(ValueError):
        nh.build_holder([[40, 95], [44, None]], 120, (63, 27))


def test_store_reuses_chuck_and_prefers_exact_holder(tmp_path):
    path = nh.holder_specs_path(tmp_path)
    store = nh.HolderSpecStore(path)
    assert store.resolve('BT40-SK16-120', 40)['reason'] == '홀더 치수가 없습니다'
    store.set_spec('chuck', 'SK16', [[40, 35], [44, None]])
    store.set_spec('holder', 'BT40-SK16-90', [[41, None]])
    store.set_flange('BT40', 64, 27)
    store.save()
    again = nh.HolderSpecStore(path)
    solids = again.resolve('BT40- SK16-120', 40)['solids']
    assert solids[0] == (20.0, 40.0, 75.0) and solids[-1] == (32.0, 133.0, 160.0)
    assert again.resolve('BT40-SK16-90', 40)['solids'][0] == (20.5, 40.0, 103.0)
    assert again.resolve('BT40-SK16-120', None)['reason'] == '돌출 길이(SO)가 없습니다'
    assert again.resolve('', 40)['ok'] is False
    again.remove_spec('chuck', 'sk16')
    assert not again.resolve('BT40-SK16-120', 40)['ok']


def test_name_without_length_needs_gauge(tmp_path):
    store = nh.HolderSpecStore()
    store.set_spec('holder', 'ER25', [[42, None]])
    assert not store.resolve('ER25', 30)['ok']
    store.set_spec('holder', 'ER25', [[42, None]], gauge=75)
    assert store.resolve('ER25', 30)['solids'] == [(21.0, 30.0, 105.0)]


def test_broken_store_file_is_ignored(tmp_path):
    path = tmp_path / 'holder_specs.json'
    path.write_text(json.dumps({'chuck': {'SK16': {'stages': [[0, 1], [2, None]]}, 'SK10': {'stages': [[30, None]]},
                                          'X': 3}, 'flange': {'BT40': [1]}}), encoding='utf-8')
    store = nh.HolderSpecStore(str(path))
    assert list(store.chuck) == ['SK10'] and store.flange == {}
    path.write_text('{broken', encoding='utf-8')
    assert nh.HolderSpecStore(str(path)).chuck == {}


# ---------- 홀더와 소재 ----------
@pytest.mark.parametrize('numba', [False, True])
@pytest.mark.parametrize('stickout, touches', [(19.9, True), (20.1, False)])
def test_holder_touch_versus_gap_of_0_1(numba, stickout, touches):
    """깊이 20 홈: 돌출 19.9는 0.1 닿고, 20.1은 0.1 떨어진다."""
    seg = make_seg([[-30, 30, 10], [-30, 30, -20], [50, 30, -20]])
    groups = check(seg, [flat(10)], [[(20.0, stickout, stickout + 50)]], numba=numba)
    assert [g['hit'] for g in groups] == ([True] if touches else [])
    if touches:
        assert groups[0]['line'] == 102 and groups[0]['depth'] == pytest.approx(0.1, abs=1e-4)


@pytest.mark.parametrize('numba', [False, True])
def test_clearance_is_reported_but_not_a_hit(numba):
    seg = make_seg([[-30, 30, 10], [-30, 30, -20], [50, 30, -20]])
    groups = check(seg, [flat(10)], [[(20.0, 20.1, 60)]], numba=numba, clearance=0.5)
    assert [(g['hit'], g['depth'], g['hit_seq']) for g in groups] == [(False, 0.0, None)]
    assert col.next_stop(groups, 0, 99) is None


@pytest.mark.parametrize('numba', [False, True])
def test_side_gap_to_wall(numba):
    """먼저 넓게 파 둔 자리(벽 Y=40)에서 홀더 옆면과 벽 사이 거리로 갈린다."""
    clear = [[-60, 20, 20], [-60, 20, -10], [160, 20, -10], [160, 20, 40], [-60, 0, 40]]
    slot = [0, 0, 0, 0]
    for y, hits in ((19.4, 0), (21.0, 1)):
        path = clear + [[-60, y, 40], [-60, y, -25], [160, y, -25]]
        seg = make_seg(path, slot=slot + [1] * (len(path) - 1 - len(slot)))
        groups = check(seg, [flat(40), flat(6)], [None, [(20.0, 18.0, 60.0)]], numba=numba)
        assert len(groups) == hits, y


@pytest.mark.parametrize('numba', [False, True])
def test_drill_below_does_not_report_the_hole_it_makes(numba):
    """공구 바로 아래 칸은 공구가 이미 깎는다 — 홀더가 공구보다 가늘면 홀 안에서 닿지 않는다."""
    seg = make_seg([[50, 30, 5], [50, 30, -25]])
    assert check(seg, [flat(20)], [[(8.0, 10.0, 60.0)]], numba=numba) == []
    assert len(check(seg, [flat(20)], [[(15.0, 10.0, 60.0)]], numba=numba)) == 1


def test_wider_upper_stage_is_checked_and_hidden_one_is_not():
    assert col.undersides([(20, 0, 30), (15, 30, 60), (31, 60, 90)]) == [(20.0, 0.0), (31.0, 60.0)]


def test_numba_matches_numpy_on_random_paths():
    rng = np.random.default_rng(3)
    pts = np.column_stack([rng.uniform(-10, 110, 260), rng.uniform(-10, 70, 260), rng.uniform(-28, 4, 260)])
    seg = make_seg(pts, rapid=rng.random(259) < 0.2, slot=rng.integers(0, 2, 259))
    tools = [flat(10), nc_sim.tool_shape_from_values('BALL E/M', 8, fl=15)]
    holders = [[(18.0, 14.0, 40.0), (25.0, 40.0, 60.0)], [(12.0, 9.0, 30.0)]]
    opts = dict(rapid=True, vise=True, clearance=0.5)
    a = check(seg, tools, holders, numba=False, **opts)
    b = check(seg, tools, holders, numba=True, **opts)
    assert len(a) > 5 and len(a) == len(b)
    for x, y in zip(a, b):
        assert {k: v for k, v in x.items() if k != 'depth'} == {k: v for k, v in y.items() if k != 'depth'}
        assert x['depth'] == pytest.approx(y['depth'], abs=1e-6)


# ---------- 급속 ----------
def test_rapid_lines_match_existing_warning():
    seg = make_seg([[-20, 30, 5], [-20, 30, -3], [50, 30, -3], [50, 30, 5], [90, 30, 5]], rapid=[True] * 4)
    groups = check(seg, [flat(10)], [None], holder=False, rapid=True)
    stock = nc_sim.ZMapStock(BOUNDS, 0.5)
    stock.cut_batch(seg['p0'], seg['p1'], [flat(10)], seg['slot'], seg['rapid'], seg['color'], src_lines=seg['src'],
                    use_numba=False)
    assert [g['line'] for g in groups] == [s for s, _q in stock.rapid_cut_warnings] == [102]
    assert groups[0]['depth'] == pytest.approx(3.0, abs=1e-5)


# ---------- 바이스 ----------
def test_vise_tool_touch_and_side_gap_of_0_1():
    def run(x, z):
        seg = make_seg([[x, -300, 10], [x, -300, z], [x, 300, z]])
        return check(seg, [flat(10)], [None], holder=False, vise=True, vise_grip=8.0, vise_width=150.0)
    # 조 폭 150, 소재 가운데 X=50 → 조는 X -25~125, 윗면 Z -22
    assert run(130.1, -25.0) == []
    hit = run(129.9, -25.0)
    assert [(g['kind'], round(g['depth'], 3)) for g in hit] == [('vise_tool', 3.0)]
    assert run(50.0, -21.9) == []
    assert run(50.0, -22.1)[0]['depth'] == pytest.approx(0.1, abs=1e-6)


def test_vise_ball_uses_its_round_shape():
    ball = nc_sim.tool_shape_from_values('BALL E/M', 10, fl=20)
    seg = make_seg([[129.0, -300, -25.0], [129.0, 300, -25.0]])      # 조 옆면까지 4 → 볼 표면 높이 2
    hit = check(seg, [ball], [None], holder=False, vise=True)
    assert hit[0]['depth'] == pytest.approx(1.0, abs=0.1)


def test_vise_holder_and_axis():
    seg = make_seg([[-300, 30, 0], [300, 30, 0]])
    opts = dict(holder=False, vise=True, vise_grip=40.0)             # 조 윗면 Z +10
    solids = [[(20.0, 5.0, 50.0)]]
    both = check(seg, [flat(10)], solids, vise_axis='X', **opts)
    assert [g['kind'] for g in both] == ['vise_tool', 'vise_holder']
    assert both[1]['depth'] == pytest.approx(5.0)
    assert check(seg, [flat(10)], solids, vise_axis='Y', **opts) == []


# ---------- 묶기·멈춤 ----------
def test_groups_and_stops():
    n = 30
    seg = {'seq1': np.arange(n), 'src': np.arange(n) + 1, 'slot': np.zeros(n, dtype=int)}
    depth = np.full(n, -np.inf)
    near = np.full(n, -np.inf)
    near[3:8] = 0.2
    depth[5:7] = [0.3, 0.7]
    depth[20] = 1.0
    groups = col._group('holder', seg, depth, near, 0.5)
    assert [(g['seq'], g['hit_seq'], g['line'], g['last_line'], g['depth']) for g in groups] == [
        (3, 5, 6, 8, 0.7), (20, 20, 21, 21, 1.0)]
    assert col.next_stop(groups, 0, 30) == 5
    assert col.next_stop(groups, 5, 30) == 20
    assert col.next_stop(groups, 20, 30) is None


def test_cancel_returns_none():
    seg = make_seg([[0, 0, -5], [50, 30, -5]])
    assert col.run_check(seg, [flat(10)], [None], BOUNDS, {}, resolution=1.0, cancel=lambda: True) is None


def test_options_are_cleaned():
    o = col.clean_options({'clearance': 'x', 'vise_axis': 'Q', 'holder': 'false', 'vise_grip': -3})
    assert (o['clearance'], o['vise_axis'], o['holder'], o['vise_grip']) == (0.5, 'Y', False, 8.0)
