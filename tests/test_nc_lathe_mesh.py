"""선반 초고정밀(솔리드) 엔진 시험(v3.0.0) — 이론값·격자 엔진과의 비교, 급속, 스냅샷, 취소, 턴밀, 표시, STL."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np

import nc_lathe_mesh
import nc_lathe_sim
import nc_sim
import nc_sim_mesh
from nc_lathe_mesh import LatheMeshStock
from nc_lathe_sim import LatheStock, LatheStockSpec, LatheTool, TurnMillStock


def spec(diameter=40.0, length=40.0, front=0.0, bore=0.0):
    return LatheStockSpec(diameter, length, front, bore).bounds()


def box_tool(width=3.0, internal=False):
    """끝이 직각인 홈 공구(폭 width, 기준 = -z쪽 모서리)."""
    lo, hi = (-60.0, 0.0) if internal else (0.0, 60.0)
    return LatheTool([(0, lo), (width, lo), (width, hi), (0, hi)], kind='홈')


def mill_tool(kind='FLAT E/M', diameter=10.0, so=30.0):
    return LatheTool(None, kind='엔드밀', mill_shape=nc_sim.tool_shape_from_values(kind, diameter, so=so))


def cut(stock, moves, tools, **extra):
    """moves: [(p0(z, y, r), p1, 공구 번호, 급속)]"""
    n = len(moves)
    return stock.cut_batch([m[0] for m in moves], [m[1] for m in moves], tools, [m[2] for m in moves],
                           [m[3] for m in moves], [m[2] for m in moves],
                           src_lines=list(range(n)), seqs=list(range(n)), **extra)


def grid_volume(stock):
    rows = (np.arange(stock.nr) + 0.5) * stock.dr
    return float((stock.occ * rows[None, :]).sum()) * 2.0 * math.pi * stock.dz * stock.dr


@unittest.skipUnless(nc_sim_mesh.mesh_engine_available(), 'manifold3d가 없습니다')
class LatheMeshTests(unittest.TestCase):
    def assert_close(self, value, expected, ratio):
        self.assertLessEqual(abs(value - expected), ratio * abs(expected), (value, expected))

    def test_coarser_tolerance_turnmill_rotation(self):
        # C축이 도는 홈: 오차 0.01 / 0.1 mm로 계산해도 부피 차이가 (벽·바닥 넓이 x 오차) 안이다
        t = np.radians(np.linspace(0.0, 180.0, 181))
        axes = np.column_stack([np.zeros(t.size), np.sin(t), np.cos(t)])
        pts = axes * 16.0 + [-20.0, 0.0, 0.0]
        n, base = t.size - 1, None
        for tol in (0.005, 0.01, 0.1):
            stock = LatheMeshStock(spec(), turnmill=True, tol=tol)
            whole = stock.volume()
            stock.cut_batch(pts[:-1], pts[1:], [mill_tool(diameter=6.0)], np.zeros(n, int), np.zeros(n, bool), np.zeros(n, int),
                            mill=np.ones(n, bool), axes0=axes[:-1], axes1=axes[1:])
            removed = whole - stock.volume()
            base = base or removed
            self.assertLess(abs(removed - base), 2.0 * tol * (math.pi * 18 * 6 + 2 * math.pi * 18 * 4))

    def test_revolve_error_stays_within_tolerance(self):
        for radius in (5.0, 50.0, 102.5, 250.0):
            n = nc_lathe_mesh.revolve_segments(radius)
            self.assertEqual(n % 4, 0)
            self.assertLessEqual(radius * (1.0 - math.cos(math.pi / n)), 0.005 + 1e-9)

    def test_turned_cylinder_groove_and_bore_match_theory(self):
        stock = LatheMeshStock(spec(bore=10.0))
        moves = [((2, 0, 15), (-20, 0, 15), 0, False),              # Ø30, Z-20까지
                 ((-10, 0, 25), (-10, 0, 10), 0, False),            # 홈 Ø20, Z-10~-7
                 ((2, 0, 8), (-30, 0, 8), 1, False)]                # 내경 Ø16, Z-30까지
        self.assertTrue(cut(stock, moves, [box_tool(), box_tool(internal=True)]))
        expected = math.pi * (15 ** 2 * 17 + 10 ** 2 * 3 + 20 ** 2 * 20 - 8 ** 2 * 30 - 5 ** 2 * 10)
        self.assert_close(stock.volume(), expected, 5e-4)
        self.assertTrue(stock.any_cut())

    def test_insert_contour_matches_fine_grid(self):
        geometry = {'kind': '외경', 'shape': 'C', 'tip_angle': 80.0, 'edge_length': 12.0, 'nose_r': 0.8, 'tip': '3',
                    'approach_angle': 95.0, 'ic': 12.7}
        tool = nc_lathe_sim.tool_from_geometry(geometry)
        arc = [(-10 - 8 * math.sin(a), 0, 12 + 8 * (1 - math.cos(a))) for a in np.linspace(0, math.pi / 2, 60)]
        points = [(2, 0, 12), (-10, 0, 12)] + arc[1:]
        moves = [(a, b, 0, False) for a, b in zip(points[:-1], points[1:])]
        solid, grid = LatheMeshStock(spec()), LatheStock(spec(), 0.02)
        cut(solid, moves, [tool])
        cut(grid, moves, [tool])
        self.assert_close(solid.volume(), grid_volume(grid), 5e-4)

    def test_round_tools_use_finer_polygons_only_in_the_solid_engine(self):
        tool = nc_lathe_sim.tool_from_geometry({'kind': '외경', 'shape': 'R', 'ic': 12.0, 'tip': '9'})
        self.assertEqual(tool.poly.shape[0], 40)
        n = tool.solid_poly.shape[0]
        self.assertLessEqual(6.0 * (1.0 - math.cos(math.pi / n)), 0.005)
        groove = nc_lathe_sim.tool_from_geometry({'kind': '외경홈', 'width': 4.0, 'nose_r': 0.8, 'tip': '3'})
        self.assertGreater(groove.solid_poly.shape[0], groove.poly.shape[0])

    def test_thread_cuts_the_same_rings_as_the_grid(self):
        tool = LatheTool([(0, 0), (2, 4), (-2, 4)], kind='외경나사', thread_angle=60.0)
        extra = {'thread_pitch': [1.5], 'thread_height': [0.92]}
        solid, grid = LatheMeshStock(spec()), LatheStock(spec(), 0.01)
        for stock in (solid, grid):
            cut(stock, [((2, 0, 22), (-15, 0, 19.08), 0, True)], [tool], **extra)
            self.assertEqual(stock.thread_cut_count, 1)
        self.assertEqual(len(solid.cuts), 11)                       # Z+2의 마디까지 12개 중 소재에 닿는 것
        removed = solid._revolved_volume(solid._rect(0, 20, -40, 0)) - solid.volume()
        self.assertGreater(removed, 0)
        self.assert_close(solid.volume(), grid_volume(grid), 5e-4)
        self.assertEqual(solid.rapid_cut_warnings, [])

    def test_turning_rapid_only_warns(self):
        stock = LatheMeshStock(spec())
        before = stock.volume()
        cut(stock, [((5, 0, 10), (-10, 0, 10), 0, True), ((5, 0, 30), (-10, 0, 30), 0, True)], [box_tool()])
        self.assertEqual(stock.rapid_cut_warnings, [(0, 0)])
        self.assertAlmostEqual(stock.volume(), before)
        self.assertFalse(stock.any_cut())

    def test_snapshot_restore_clone_and_cancel(self):
        stock = LatheMeshStock(spec(), turnmill=True)
        tools = [box_tool(), mill_tool()]
        radial = {'axes0': [[0, 0, 1.0]], 'mill': [True]}
        cut(stock, [((2, 0, 15), (-20, 0, 15), 0, False)], tools)
        snap, volume = stock.snapshot(), stock.volume()
        copy = stock.clone()
        cut(stock, [((-10, 0, 25), (-10, 0, 8), 1, False)], tools, **radial)
        self.assertTrue(stock.milled)
        self.assertLess(stock.volume(), volume)
        self.assertAlmostEqual(copy.volume(), volume)
        self.assertGreater(stock.snapshot_bytes(stock.snapshot()), stock.snapshot_bytes(snap))
        stock.restore(snap)
        self.assertAlmostEqual(stock.volume(), volume)
        self.assertFalse(stock.milled)
        self.assertFalse(cut(stock, [((-10, 0, 25), (-10, 0, 8), 1, False)], tools, cancel=lambda: True, **radial))
        self.assertAlmostEqual(stock.volume(), volume)
        stock.reset()
        self.assertFalse(stock.any_cut())

    def test_milled_flat_matches_theory_and_order_does_not_matter(self):
        """Ø40에 축 방향(X) 엔드밀로 반경 15 평면을 낸다. 선삭이 뒤에 와도 결과가 같다."""
        tools = [box_tool(), mill_tool(diameter=60.0, so=50.0)]
        turn = ((2, 0, 18), (-20, 0, 18), 0, False)
        face = ((-20, -80, 15), (-20, 80, 15), 1, False)
        volumes = []
        for moves in ([turn, face], [face, turn]):
            stock = LatheMeshStock(spec(), turnmill=True)
            cut(stock, moves, tools, mill=[m[2] == 1 for m in moves], axes0=[[0, 0, 1.0]] * 2)
            volumes.append(stock.volume())
            self.assertEqual(stock.solid().status().name, 'NoError')
        self.assertAlmostEqual(volumes[0], volumes[1], places=3)

        def segment(r):
            return r * r * math.acos(15.0 / r) - 15.0 * math.sqrt(r * r - 225.0)
        expected = math.pi * (18 ** 2 * 20 + 20 ** 2 * 20) - segment(18.0) * 20 - segment(20.0) * 20
        self.assert_close(volumes[0], expected, 5e-4)

    def test_flat_milled_to_the_center_plane_has_no_hole(self):
        """평면이 조각 경계(중심선)와 정확히 겹쳐도 화면 메쉬에 그 면이 있다."""
        stock = LatheMeshStock(spec(), turnmill=True)
        cut(stock, [((-20, -80, 0), (-20, 80, 0), 0, False)], [mill_tool(diameter=60.0, so=50.0)], mill=[True],
            axes0=[[0, 0, 1.0]])
        self.assert_close(stock.volume(), math.pi * 400 * 40 / 2, 5e-4)
        verts, faces, _colors, _edges = stock.display_mesh(section='full')
        tri = np.asarray(verts, dtype=np.float64)[faces]
        area = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1).sum() / 2
        self.assert_close(area, math.pi * 20 * 40 + 40 * 40 + math.pi * 400, 1e-3)

    def test_rotating_c_groove_stays_on_the_true_circle(self):
        """C축이 90도 도는 키홈 바닥의 오차가 0.005 mm 수준이다(float32 반올림 여유 포함)."""
        from nc_viewer_widget import lathe_c_arc_angles, lathe_c_arc_points, lathe_c_step_deg, lathe_rotate_c
        local = [-10.0, 0.0, 12.0]
        step = lathe_c_step_deg(local, local)
        self.assertLessEqual(12.0 * (1.0 - math.cos(math.radians(step) / 2.0)), 0.005 + 1e-9)
        pts = [local] + lathe_c_arc_points(local, local, 0.0, 90.0, step)
        angles = [0.0] + lathe_c_arc_angles(0.0, 90.0, step)
        axes = [lathe_rotate_c([0.0, 0.0, 1.0], c) for c in angles]
        stock = LatheMeshStock(spec(), turnmill=True)
        n = len(pts) - 1
        moves = [(pts[i], pts[i + 1], 0, False) for i in range(n)]
        cut(stock, moves, [mill_tool(diameter=6.0, so=20.0)], mill=[True] * n, axes0=axes[:-1], axes1=axes[1:])
        V, _F, _c = stock.to_mesh()
        a = np.degrees(np.arctan2(V[:, 1], V[:, 2]))
        floor = V[(np.abs(V[:, 0] + 10) < 0.5) & (a > 5) & (a < 85) & (np.hypot(V[:, 1], V[:, 2]) < 15)]
        self.assertGreater(len(floor), 10)
        self.assertLess(abs(np.hypot(floor[:, 1], floor[:, 2]) - 12.0).max(), 0.0055)

    def test_milling_rapid_cuts_and_warns_like_turnmill_stock(self):
        tools = [mill_tool()]
        moves = [((-10, 0, 30), (-10, 0, 10), 0, True), ((-10, 0, 10), (-10, 0, 30), 0, True)]
        extra = {'mill': [True, True], 'axes0': [[0, 0, 1.0]] * 2}
        solid, voxel = LatheMeshStock(spec(), turnmill=True), TurnMillStock(spec(), 0.05, 0.25)
        cut(solid, moves, tools, **extra)
        cut(voxel, moves, tools, **extra)
        self.assertEqual(solid.rapid_cut_warnings, [(0, 0)])
        self.assertEqual(voxel.rapid_cut_warnings, solid.rapid_cut_warnings)
        removed = solid._revolved_volume(solid.section) - solid.volume()
        voxel_volume = float(np.count_nonzero(voxel.voxel.occ)) * float(np.prod(voxel.voxel.step))
        self.assert_close(solid.volume(), voxel_volume, 0.01)
        self.assertGreater(removed, 700.0)

    def test_colors_follow_the_tool_that_made_the_face(self):
        tools = [box_tool(), mill_tool()]
        color_map = {0: (1, 0, 0, 1), 1: (0, 1, 0, 1)}
        turn = ((2, 0, 15), (-20, 0, 15), 0, False)
        stock = LatheMeshStock(spec(), turnmill=True)
        cut(stock, [turn], tools)
        edges, cids = stock._profile_edges()
        for (r1, z1, r2, z2), cid in zip(edges, cids):
            made = (abs(r1 - 15) < 1e-6 and abs(r2 - 15) < 1e-6) or (abs(z1 + 20) < 1e-6 and abs(z2 + 20) < 1e-6)
            self.assertEqual(cid, 0 if made else nc_lathe_sim.UNCUT_COLOR, (r1, z1, r2, z2))
        cut(stock, [((-10, 0, 25), (-10, 0, 8), 1, False)], tools, mill=[True], axes0=[[0, 0, 1.0]])
        V, F, C, _e = stock.display_mesh(section='full', color_map=color_map, edges=False)
        center = V[F].mean(axis=1)
        rgb = C[F[:, 0]]
        floor = (np.abs(center[:, 2] - 8) < 1e-3) & (np.hypot(center[:, 0] + 10, center[:, 1]) < 4)
        self.assertTrue(floor.any())
        self.assertTrue((rgb[floor, 1] > 0).all() and (rgb[floor, 0] == 0).all())
        turned = (np.abs(np.hypot(center[:, 1], center[:, 2]) - 15) < 0.01) & (center[:, 0] > -4)
        self.assertTrue(turned.any())
        self.assertTrue((rgb[turned, 0] > 0).all() and (rgb[turned, 1] == 0).all())

    def test_section_views_and_stl(self):
        tools = [box_tool(), mill_tool()]
        cap = np.float32(nc_lathe_sim.CAP_COLOR)
        for milled in (False, True):
            stock = LatheMeshStock(spec(), turnmill=milled)
            cut(stock, [((2, 0, 15), (-20, 0, 15), 0, False)], tools)
            if milled:
                cut(stock, [((-10, 0, 25), (-10, 0, 8), 1, False)], tools, mill=[True], axes0=[[0, 0, 1.0]])
            for section in ('3q', 'half', 'full'):
                for mode in ('tool', 'depth', 'solid'):
                    V, F, C, E = stock.display_mesh(section=section, mode=mode, color_map={0: (1, 0, 0, 1)})
                    self.assertEqual(len(V), len(C))
                    self.assertLess(F.max(), len(V))
                    self.assertGreater(len(E), 0)
                capped = np.all(np.abs(C - cap) < 1e-6, axis=1)
                self.assertEqual(bool(capped.any()), section != 'full', (milled, section))
                center = V[F].mean(axis=1)
                if section != 'full':
                    hidden = center[:, 1] < -1e-3
                    if section == '3q':
                        hidden &= center[:, 2] > 1e-3
                    self.assertFalse(hidden.any())
                if capped.any():
                    area = 0.5 * np.linalg.norm(np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]]), axis=1)
                    cap_area = area[capped[F[:, 0]]].sum()
                    if not milled:
                        self.assertAlmostEqual(cap_area, 2 * stock.section.area(), places=2)
            V, F, _c = stock.to_mesh()
            tri = V[F].astype(np.float64)
            volume = np.einsum('ij,ij->i', tri[:, 0], np.cross(tri[:, 1], tri[:, 2])).sum() / 6.0
            self.assert_close(volume, stock.volume(), 1e-5)
            edges = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
            forward = {tuple(e) for e in edges.tolist()}
            self.assertEqual(len(forward), len(edges))
            self.assertTrue(all((b, a) in forward for a, b in forward))      # 닫힌 솔리드


if __name__ == '__main__':
    unittest.main()
