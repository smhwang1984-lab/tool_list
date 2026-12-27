"""v2.9.0 초고정밀 엔진(nc_sim_mesh.MeshStock, 솔리드 불리언) 시험.

기존 엔진(Z-map/복셀/GPU)과 따로 있는 엔진이라 기존 시험은 그대로 두고, 이 엔진의 정확도·약속(스냅샷·급속 경고·
색)·뷰어 연결만 본다."""
import math
import os
import sys
import unittest
from unittest import mock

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

    def test_tolerance_options(self):
        self.assertEqual(nm.ENGINE_TOLS, {'mesh:0.2': 0.2, 'mesh:0.1': 0.1, 'mesh:0.05': 0.05, 'mesh:0.01': 0.01, 'mesh:ultra': 0.005})
        self.assertEqual(list(nm.ENGINE_TOLS.values()), [0.2, 0.1, 0.05, 0.01, 0.005])      # 목록 순서
        for key, tol in nm.ENGINE_TOLS.items():
            self.assertEqual(nm.engine_tolerance(key), tol)
            self.assertEqual(nm.engine_key(tol), key)
            for r in (3.0, 25.0):
                n = nm.circle_segments(r, tol)
                if n < nm.MESH_MAX_SEGMENTS:
                    self.assertLessEqual(r * (1 - math.cos(math.pi / n)), tol + 1e-12)
        for key in (None, 'auto', '0.1', 'gpu:max', 0.1):
            self.assertIsNone(nm.engine_tolerance(key))

    def _arc(self, count=200, radius=20.0):
        t = np.linspace(0.0, math.pi, count + 1)
        pts = np.column_stack([50 + radius * np.cos(t), 20 + radius * np.sin(t), np.full(t.size, -5.0)])
        return pts, pts[:-1], pts[1:]

    def test_thin_path_stays_within_tolerance(self):
        pts, P0, P1 = self._arc()
        groups = [(i, i + 1) for i in range(len(P0))]
        keys = np.zeros(len(P0), dtype=np.int64)
        self.assertEqual(nm.thin_path(P0, P1, groups, keys, 0.0), groups)
        self.assertEqual(nm.thin_path(P0, P1, groups, keys - 1, 0.1), groups)           # 급속은 합치지 않는다
        for tol in (0.005, 0.095):
            out = nm.thin_path(P0, P1, groups, keys, tol)
            self.assertLess(len(out), len(groups))
            self.assertEqual([out[0][0]] + [e for _s, e in out], [s for s, _e in out] + [len(P0)])
            for s, e in out:
                a, b = pts[s], pts[e]
                off = np.linalg.norm(np.cross(pts[s:e + 1] - a, (b - a) / np.linalg.norm(b - a)), axis=1)
                self.assertLessEqual(off.max(), tol + 1e-9)
        # 공구 축이 도는 구간은 자세 어긋남까지 본다: 축이 한 번에 꺾이면 합치지 않는다
        A0 = np.tile([0.0, 0.0, 1.0], (2, 1))
        A1 = np.array([[0.0, 0.0, 1.0], [0.0, math.sin(0.1), math.cos(0.1)]])
        line0, line1 = np.array([[0.0, 0, 0], [1, 0, 0]]), np.array([[1.0, 0, 0], [2, 0, 0]])
        self.assertEqual(nm.thin_path(line0, line1, [(0, 1), (1, 2)], [0, 0], 0.095, A0, A1, 20.0), [(0, 1), (1, 2)])

    def test_coarser_tolerance_keeps_volume_close(self):
        _pts, P0, P1 = self._arc()
        n, volumes = len(P0), {}
        for tol in nm.ENGINE_TOLS.values():
            stock = nm.MeshStock(self.bounds, tol=tol)
            self.assertEqual(stock.resolution, tol)
            stock.cut_batch(P0, P1, [self.flat], np.zeros(n, int), np.zeros(n, bool), np.zeros(n, int))
            volumes[tol] = stock.volume()
        wall = 2 * math.pi * 20 * 5 * 2                 # 홈 양쪽 벽 넓이보다 넉넉한 값
        for tol in (0.01, 0.1):
            self.assertLess(abs(volumes[tol] - volumes[0.005]), wall * 2 * tol)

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

    def test_zones_give_the_same_shape_as_one_pass(self):
        """v3.3.0: 구역별로 따로 깎아도, 거친 단계를 먼저 거쳐도 마지막 형상과 급속 경고는 한 번에 깎은 것과 같다."""
        p0 = np.array([[10.0, 10, -4], [90, 10, -4], [90, 50, -7], [50, 30, 5], [50, 30, -12]])
        p1 = np.array([[90.0, 10, -4], [90, 50, -7], [10, 50, -7], [50, 30, -12], [80, 30, -12]])
        args = (p0, p1, [self.ball], np.zeros(5, int), np.array([0, 0, 0, 1, 0], bool), np.arange(5))
        whole = nm.MeshStock(self.bounds, tol=0.05)
        whole.cut_batch(*args, src_lines=range(5), seqs=range(5))
        self.assertGreater(len(whole.tile_z), 2)                    # Z로도 나눈다
        parts = nm.MeshStock(self.bounds, tol=0.05)
        coarse = parts.coarse_clone()
        coarse.cut_batch(*args, src_lines=range(5), seqs=range(5))
        self.assertFalse(parts.any_cut())
        self.assertLess(abs(coarse.volume() - whole.volume()), 0.02 * whole.volume())
        zones = parts.zones()
        self.assertEqual(sorted(int(i) for z in zones for i in z), list(range(len(parts.tiles))))
        for zone in zones:
            parts.cut_batch(*args, src_lines=range(5), seqs=range(5), only=zone)
            coarse.adopt_tiles(parts, zone)
        self.assertAlmostEqual(parts.volume(), whole.volume(), places=5)
        self.assertAlmostEqual(coarse.volume(), whole.volume(), places=5)
        self.assertEqual(whole.rapid_cut_warnings, [(3, 3)])
        self.assertEqual(set(parts.rapid_cut_warnings), {(3, 3)})

    def test_cancelled_cut_reports_unfinished(self):
        stock = nm.MeshStock(self.bounds)
        calls = []
        done = stock.cut_batch(np.array([[20.0, 30, -5]]), np.array([[80.0, 30, -5]]), [self.flat], [0], [False], [0],
                               cancel=lambda: calls.append(1) or len(calls) > 1)
        self.assertFalse(done)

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
        # v3.2.0: 다른 오차도 같은 엔진
        for key, tol in (('mesh:0.2', 0.2), ('mesh:0.1', 0.1), ('mesh:0.05', 0.05), ('mesh:0.01', 0.01)):
            self.assertEqual(nv.normalize_resolution_key(key, gpu_available=False), key)
            self.assertIn('%g mm' % tol, nv.sim_resolution_label(key))
            viewer.apply_stock_spec(make_spec(), key, True)
            self.assertTrue(viewer.sim_wait())
            self.assertIsInstance(viewer.sim_stock, nm.MeshStock)
            self.assertEqual((viewer.sim_stock.tol, viewer.sim_resolution), (tol, tol))
            self.assertIn('%g mm' % tol, viewer.sim_engine_info_text())
        # 기존 엔진 키는 그대로 기존 엔진
        viewer.apply_stock_spec(make_spec(), 0.5, True)
        self.assertTrue(viewer.sim_wait())
        self.assertIsInstance(viewer.sim_stock, nc_sim.ZMapStock)

    def _viewer(self):
        import nc_viewer_widget as nv
        from test_nc_sim_viewer import NAMES, PROGRAM, SHAPES, make_spec
        viewer = nv.NCViewerWidget()
        viewer.current_machine_type = '3축 MCT (X Y Z)'
        viewer.set_source_text(PROGRAM, NAMES, SHAPES)
        self.addCleanup(viewer.deleteLater)
        return viewer, make_spec()

    def test_long_job_shows_coarse_solid_first(self):
        viewer, spec = self._viewer()
        viewer._sim_sync = True
        viewer.apply_stock_spec(spec, 'mesh:0.05', True)
        whole, warnings = viewer.sim_stock.volume(), viewer.sim_stock.rapid_cut_warnings
        viewer._sim_sync = False
        shown = []
        on_preview = viewer._sim_on_preview
        viewer._sim_bridge.preview.disconnect()
        viewer._sim_bridge.preview.connect(lambda job, stock: (on_preview(job, stock), shown.append(viewer._sim_shown)))
        with mock.patch.object(nm, 'REFINE_MIN_SEGMENTS', 1), mock.patch.object(viewer, '_SIM_SYNC_SEGMENTS_3D', 0):
            viewer.apply_stock_spec(spec, 'mesh:0.05', True)
            self.assertTrue(viewer.sim_wait())
        self.assertGreaterEqual(len(shown), 2)                      # 거친 것 하나 + 다듬은 구역마다
        self.assertEqual(shown[0].tol, nm.COARSE_TOL)
        self.assertIsNone(viewer._sim_shown)
        self.assertEqual(viewer.sim_stock.tol, 0.05)                # 끝나면 고른 오차
        self.assertAlmostEqual(viewer.sim_stock.volume(), whole, places=4)
        self.assertEqual(viewer.sim_stock.rapid_cut_warnings, warnings)
        self.assertTrue(viewer._sim_snapshots)

    def test_playback_uses_light_shape_and_returns_to_solid(self):
        viewer, spec = self._viewer()
        viewer._sim_sync = True
        viewer.apply_stock_spec(spec, 'mesh:0.1', True)
        whole = viewer.sim_stock.volume()
        viewer._sim_sync = False
        viewer.set_pg_match_mode(True)
        viewer.set_sim_live_enabled(True)
        viewer.set_cursor_seq(0)
        self.assertTrue(viewer.sim_wait())
        nc_sim.numba_available()                                    # 미리 불러오기를 마친 상태
        last = viewer.sequence_length() - 1
        with mock.patch.object(viewer, '_SIM_SYNC_SEGMENTS_3D', 0):
            for seq in (last // 2, last):
                viewer.table_anim_speed = 500                       # 재생 틱이 거는 값
                viewer.set_cursor_seq(seq)
                viewer.table_anim_speed = None
                self.assertNotEqual(getattr(viewer.sim_stock, 'engine_name', None), 'mesh')
                self.assertFalse(viewer.sim_live_busy())            # 재생은 솔리드를 기다리지 않는다
            self.assertTrue(viewer.sim_wait())
            with self.assertRaises(ValueError):
                viewer.export_stock_stl('unused.stl')               # 가벼운 형상은 저장하지 않는다
            viewer._sim_live_settle()
            self.assertTrue(viewer.sim_wait())
        self.assertIsInstance(viewer.sim_stock, nm.MeshStock)
        self.assertEqual((viewer.sim_stock.tol, viewer.sim_last_seq), (0.1, last))
        self.assertIsNone(viewer._sim_shown)
        self.assertAlmostEqual(viewer.sim_stock.volume(), whole, places=4)

    def _wait_ahead(self, viewer):
        import time
        from PyQt5.QtWidgets import QApplication
        limit = time.monotonic() + 40
        while not viewer._sim_ahead.done() and time.monotonic() < limit:
            QApplication.processEvents()
            time.sleep(0.01)
        self.assertTrue(viewer._sim_ahead.done())
        self.assertFalse(viewer._sim_ahead.failed)

    def test_solid_is_cut_ahead_while_waiting(self):
        """v3.4.0: 커서가 맨 앞이어도 뒤에서 끝까지 깎아 두고, 어디로 가든 거기서 이어 깎은 형상은 처음부터 깎은 것과 같다."""
        import nc_viewer_widget as nv
        viewer, spec = self._viewer()
        viewer._sim_sync = True
        viewer.apply_stock_spec(spec, 'mesh:0.1', True)
        viewer.set_pg_match_mode(True)
        viewer.set_sim_live_enabled(True)
        last = viewer.sequence_length() - 1
        spots, wanted = (last, last // 2, last // 3, last), {}
        for seq in set(spots):
            viewer.set_cursor_seq(seq)
            wanted[seq] = (viewer.sim_stock.volume(), sorted(viewer.sim_stock.rapid_cut_warnings))
        self.assertIsNone(viewer._sim_ahead)                        # 동기 계산(시험용)에서는 쓰지 않는다
        viewer.set_cursor_seq(0)
        viewer._sim_sync = False
        with mock.patch.object(nv._SimAhead, 'BLOCK_SEC', 0.001), mock.patch.object(nv._SimAhead, 'BLOCK_MIN', 1):
            viewer.apply_stock_spec(spec, 'mesh:0.1', True)
            self.assertTrue(viewer.sim_wait())
            self._wait_ahead(viewer)
            self.assertAlmostEqual(viewer.sim_stock.volume(), 60 * 60 * 8, delta=200)   # 보이는 소재는 아직 커서 자리
            for seq in spots:
                viewer.set_cursor_seq(seq)
                self.assertTrue(viewer.sim_wait())
                self.assertEqual(viewer.sim_last_seq, seq)
                self.assertAlmostEqual(viewer.sim_stock.volume() / wanted[seq][0], 1.0, places=4)
                self.assertEqual(sorted(viewer.sim_stock.rapid_cut_warnings), wanted[seq][1])
        ahead = viewer._sim_ahead
        viewer.clear_stock()
        self.assertIsNone(viewer._sim_ahead)
        self.assertFalse(ahead.running())

    def test_ahead_waits_while_the_display_mesh_is_built(self):
        import threading
        import nc_viewer_widget as nv
        ahead = nv._SimAhead.__new__(nv._SimAhead)
        ahead._go, ahead._run = threading.Event(), 'token'
        ahead.hold(True)
        done = threading.Event()
        threading.Thread(target=lambda: (ahead._stopped('token'), done.set()), daemon=True).start()
        self.assertFalse(done.wait(0.1))
        ahead.hold(False)
        self.assertTrue(done.wait(2.0))
        self.assertFalse(ahead._stopped('token'))
        ahead.cancel()
        self.assertTrue(ahead._stopped('token'))

    def test_ahead_marks_keep_first_and_last_under_the_limit(self):
        import nc_viewer_widget as nv
        stock = nm.MeshStock({'X': (0.0, 40.0), 'Y': (0.0, 40.0), 'Z': (-10.0, 0.0)}, tol=0.1)
        ahead = nv._SimAhead(stock, {}, np.arange(100), [])
        for seq in range(90):
            ahead.put(seq, stock)
        self.assertLessEqual(len(ahead.marks), ahead.MARKS_MAX)
        self.assertEqual((min(ahead.marks), max(ahead.marks)), (0, 89))
        self.assertLess(max(np.diff(sorted(ahead.marks))), 5)       # 고르게 남긴다
        self.assertIsNone(ahead.best(-1))
        self.assertLessEqual(ahead.best(50)[0], 50)
        self.assertFalse(ahead.done())
        ahead.put(99, stock)
        self.assertTrue(ahead.done())

    @unittest.skipUnless(os.name == 'nt', 'Windows만')
    def test_turning_off_inner_threads_restores_the_cpu_mask(self):
        import ctypes
        kernel = ctypes.WinDLL('kernel32')
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.GetProcessAffinityMask.argtypes = (ctypes.c_void_p,) + (ctypes.POINTER(ctypes.c_size_t),) * 2

        def mask():
            mine, system = ctypes.c_size_t(), ctypes.c_size_t()
            self.assertTrue(kernel.GetProcessAffinityMask(kernel.GetCurrentProcess(), mine, system))
            return mine.value
        before = mask()
        nm._stop_inner_threads()
        self.assertEqual(mask(), before)


if __name__ == '__main__':
    unittest.main()
