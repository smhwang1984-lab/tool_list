"""v2.9.0 초고정밀 엔진(nc_sim_mesh.MeshStock, 솔리드 불리언) 시험.

기존 엔진(Z-map/복셀/GPU)과 따로 있는 엔진이라 기존 시험은 그대로 두고, 이 엔진의 정확도·약속(스냅샷·급속 경고·
색)·뷰어 연결만 본다."""
import math
import os
import sys
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ['NC_TOOL_LIST_GL_SAFE_MODE'] = '0'
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np

import nc_sim
import nc_sim_mesh as nm


@unittest.skipUnless(nm.mesh_engine_available(), 'manifold3d가 없습니다')
class MeshEngineTests(unittest.TestCase):
    def setUp(self):
        self.flat = nc_sim.tool_shape_from_values('FLAT E/M', 10.0, fl=20, so=30)
        self.ball = nc_sim.tool_shape_from_values('BALL E/M', 6.0, fl=20, so=30)
        self.bounds = {'X': (0.0, 100.0), 'Y': (0.0, 60.0), 'Z': (-20.0, 0.0)}

    def test_circle_segments_respect_chord_tolerance(self):
        for r in (0.5, 3.0, 5.0, 25.0):
            n = nm.circle_segments(r)
            self.assertEqual(n % 4, 0)
            if n < nm.MESH_MAX_SEGMENTS:
                self.assertLessEqual(r * (1 - math.cos(math.pi / n)), nm.MESH_CHORD_TOL + 1e-12)

    def test_sweep_matches_convex_hull(self):
        solid = nm.ToolSolid(self.ball, 30.0)
        for d in ([5.0, 0, 0], [0, 0, -3.0], [3.0, 2.0, -1.0]):
            d = np.array(d)
            verts, tris = solid.sweep_arrays(np.zeros(3), d)
            a = nm._manifold_from(verts, tris).volume()
            b = nm._mf.Manifold.hull_points(np.vstack([solid.V, solid.V + d])).volume()
            self.assertLess(abs(a - b) / b, 1e-5)

    def test_flat_slot_volume_is_exact_within_tool_tolerance(self):
        """평엔드밀 D10, 깊이 5, 길이 60 홈: 제거 부피 = (60x10 + 원 넓이) x 5."""
        stock = nm.MeshStock(self.bounds)
        p0 = np.array([[20.0, 30.0, -5.0]])
        p1 = np.array([[80.0, 30.0, -5.0]])
        stock.cut_batch(p0, p1, [self.flat], [0], [False], [0])
        removed = 100 * 60 * 20 - stock.volume()
        exact = (60 * 10 + math.pi * 25) * 5
        self.assertLess(abs(removed - exact), exact * 1e-3)
        self.assertTrue(stock.any_cut())

    def test_collinear_pieces_give_same_shape(self):
        whole = nm.MeshStock(self.bounds)
        whole.cut_batch(np.array([[10.0, 30, -3]]), np.array([[90.0, 30, -3]]), [self.ball], [0], [False], [0])
        xs = np.linspace(10, 90, 41)
        p0 = np.stack([xs[:-1], np.full(40, 30.0), np.full(40, -3.0)], axis=1)
        p1 = np.stack([xs[1:], np.full(40, 30.0), np.full(40, -3.0)], axis=1)
        pieces = nm.MeshStock(self.bounds)
        pieces.cut_batch(p0, p1, [self.ball], np.zeros(40, int), np.zeros(40, bool), np.zeros(40, int))
        self.assertAlmostEqual(whole.volume(), pieces.volume(), places=4)

    def test_snapshot_restore_and_rapid_warning(self):
        stock = nm.MeshStock(self.bounds)
        snap = stock.snapshot()
        full = stock.volume()
        stock.cut_batch(np.array([[50.0, 10, -2]]), np.array([[50.0, 50, -8]]), [self.ball], [0], [True], [1],
                        src_lines=[7], seqs=[3])
        self.assertEqual(stock.rapid_cut_warnings, [(7, 3)])
        self.assertLess(stock.volume(), full)
        stock.restore(snap)
        self.assertAlmostEqual(stock.volume(), full, places=6)
        # 소재 위 허공 급속은 경고 없음
        stock.cut_batch(np.array([[50.0, 10, 5]]), np.array([[50.0, 50, 5]]), [self.ball], [0], [True], [1],
                        src_lines=[9], seqs=[4])
        self.assertFalse(stock.any_cut())

    def test_clone_is_independent(self):
        stock = nm.MeshStock(self.bounds)
        other = stock.clone()
        other.cut_batch(np.array([[20.0, 30, -5]]), np.array([[80.0, 30, -5]]), [self.flat], [0], [False], [0])
        self.assertAlmostEqual(stock.volume(), 100 * 60 * 20, places=4)
        self.assertLess(other.volume(), 100 * 60 * 20)

    def test_display_mesh_colors_cut_faces_by_tool(self):
        stock = nm.MeshStock(self.bounds)
        stock.cut_batch(np.array([[20.0, 30, -5]]), np.array([[80.0, 30, -5]]), [self.flat], [0], [False], [2])
        red = (1.0, 0.0, 0.0, 1.0)
        verts, faces, colors, edges = stock.display_mesh(color_map={2: red})
        self.assertEqual(verts.shape[0], faces.size)
        self.assertGreater(edges.shape[0], 0)
        reddish = (colors[:, 0] > 0.5) & (colors[:, 1] < 0.1)
        self.assertTrue(reddish.any())
        self.assertFalse(reddish.all())
        # 타일 경계면은 보이지 않는다(옆면은 바깥 4면 + 바닥 + 윗면뿐)
        on_seam = np.zeros(verts.shape[0] // 3, dtype=bool)
        tri = verts.reshape(-1, 3, 3)
        for edge in stock.tile_x[1:-1]:
            on_seam |= np.all(np.abs(tri[:, :, 0] - edge) < 1e-5, axis=1)
        self.assertFalse(on_seam.any())

    def test_stl_mesh_is_closed(self):
        stock = nm.MeshStock(self.bounds)
        stock.cut_batch(np.array([[20.0, 30, -5]]), np.array([[80.0, 30, -5]]), [self.flat], [0], [False], [0])
        verts, faces, _c = stock.to_mesh()
        self.assertEqual(nm._mf.Manifold(nm._mf.Mesh(vert_properties=verts, tri_verts=faces.astype(np.uint32))).status(),
                         nm._mf.Error.NoError)

    def test_tilted_axis_cuts_with_cut_length(self):
        stock = nm.MeshStock(self.bounds, tall_tools=False)
        a = np.array([[0.0, -math.sin(math.radians(30)), math.cos(math.radians(30))]])
        stock.cut_batch(np.array([[30.0, 30, -4]]), np.array([[70.0, 30, -4]]), [self.ball], [0], [False], [0],
                        axes0=a, axes1=a)
        self.assertTrue(stock.any_cut())


@unittest.skipUnless(nm.mesh_engine_available(), 'manifold3d가 없습니다')
class MeshEngineViewerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PyQt5.QtWidgets import QApplication
        cls.qapp = QApplication.instance() or QApplication([])

    def test_resolution_key_and_viewer_integration(self):
        import nc_viewer_widget as nv
        from test_nc_sim_viewer import NAMES, PROGRAM, SHAPES, make_spec
        self.assertEqual(nv.normalize_resolution_key('mesh:ultra', gpu_available=False), 'mesh:ultra')
        self.assertEqual(nv.resolution_choice('mesh:ultra'), ('mesh', 'ultra'))
        self.assertIn('초고정밀', nv.sim_resolution_label('mesh:ultra'))
        viewer = nv.NCViewerWidget()
        viewer.current_machine_type = '3축 MCT (X Y Z)'
        viewer.set_source_text(PROGRAM, NAMES, SHAPES)
        self.addCleanup(viewer.deleteLater)
        viewer._sim_sync = True
        viewer.apply_stock_spec(make_spec(), 'mesh:ultra', True)
        self.assertTrue(viewer.sim_wait())
        self.assertIsInstance(viewer.sim_stock, nm.MeshStock)
        self.assertLess(viewer.sim_stock.volume(), 60 * 60 * 8 - 100)
        self.assertIn('초고정밀', viewer.sim_engine_info_text())
        self.assertFalse(viewer.can_quality_zoom())
        viewer._sim_do_mesh_refresh()
        self.assertIsNotNone(viewer.sim_mesh_item)
        end_volume = viewer.sim_stock.volume()
        viewer._sim_advance_to_seq(5)
        self.assertTrue(viewer.sim_wait())
        self.assertGreater(viewer.sim_stock.volume(), end_volume)
        # 기존 엔진 키는 그대로 기존 엔진
        viewer.apply_stock_spec(make_spec(), 0.5, True)
        self.assertTrue(viewer.sim_wait())
        self.assertIsInstance(viewer.sim_stock, nc_sim.ZMapStock)


if __name__ == '__main__':
    unittest.main()
