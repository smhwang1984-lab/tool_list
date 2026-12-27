"""형상 시뮬레이션의 뷰어 통합 테스트(v1.9.2): 선분 배열, 백그라운드 계산, 스냅샷
되돌리기, 취소, 표시 메쉬·모서리 선, 색상 모드.

실제 사용자 QSettings를 건드리지 않는다 — 장비 종류는 속성만 바꾸고(저장하지
않음), 소재 팝업의 [적용]/저장 경로는 호출하지 않는다."""
import os
import time
import sys
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ['NC_TOOL_LIST_GL_SAFE_MODE'] = '0'
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np

try:
    from PyQt5.QtWidgets import QApplication
    import nc_sim
    from nc_viewer_widget import NCViewerWidget, tool_color_for_index
    IMPORT_ERROR = None
except Exception as exc:  # noqa: BLE001
    IMPORT_ERROR = exc

MILLING = '3축 MCT (X Y Z)'
LATHE = 'CNC 선반 (턴밀 포함)'
SHAPES = {
    'T01': {'type': 'FLAT E/M', 'D': 6.0, 'FL': 20.0, 'R': None, 'SIG': None, 'PL': None, 'SO': 30.0},
    'T1': {'type': 'FLAT E/M', 'D': 6.0, 'FL': 20.0, 'R': None, 'SIG': None, 'PL': None, 'SO': 30.0},
    'T02': {'type': 'BALL E/M', 'D': 4.0, 'FL': 10.0, 'R': None, 'SIG': None, 'PL': None, 'SO': 20.0},
    'T2': {'type': 'BALL E/M', 'D': 4.0, 'FL': 10.0, 'R': None, 'SIG': None, 'PL': None, 'SO': 20.0},
}
NAMES = {'T01': 'D6 F.EM', 'T1': 'D6 F.EM', 'T02': 'D4 B.EM', 'T2': 'D4 B.EM'}

PROGRAM = """M6T1
G43 H1 Z10.
G00 X-20. Y-20.
G00 Z2.
G01 Z-2. F500
G01 X20.
G01 Y-10.
G01 X-20.
G01 Y0.
G01 X20.
G00 Z10.
M6T2
G43 H2 Z10.
G00 X0. Y10.
G01 Z-3. F300
G01 X15. Y15.
G01 X-15. Y5.
G00 Z10.
M30
"""


def make_spec():
    return nc_sim.StockSpec({'T': 8.0, 'W': 60.0, 'L': 60.0}, {'T': 'Z', 'W': 'Y', 'L': 'X'})


@unittest.skipIf(IMPORT_ERROR is not None, 'viewer dependencies are not available')
class SimViewerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def make_viewer(self, machine=MILLING, program=PROGRAM):
        viewer = NCViewerWidget()
        viewer.current_machine_type = machine        # 저장 없이 속성만
        viewer.set_source_text(program, NAMES, SHAPES)
        self.addCleanup(viewer.deleteLater)
        return viewer

    def compute(self, viewer, seq, sync=True):
        viewer._sim_sync = sync
        viewer._sim_advance_to_seq(seq)
        self.assertTrue(viewer.sim_wait())
        return viewer.sim_stock.heights.copy(), viewer.sim_stock.color_ids.copy()

    # -- 선분 배열 ---------------------------------------------------------------
    def test_segment_arrays_are_built_with_tool_slots_and_colors(self):
        viewer = self.make_viewer()
        seg = viewer.sim_seg
        self.assertIsNotNone(seg)
        count = len(seg['seq1'])
        for key in ('p0', 'p1', 'seq0', 'seq1', 'src', 'rapid', 'tilt', 'slot', 'color'):
            self.assertEqual(len(seg[key]), count, key)
        self.assertTrue(np.all(np.diff(seg['seq1']) >= 0))
        self.assertEqual(len(viewer._sim_tools), 2)              # T1(평), T2(볼)
        self.assertEqual(set(seg['slot'].tolist()), {0, 1})
        self.assertEqual(seg['color'].dtype, np.int16)
        self.assertGreater(int(seg['rapid'].sum()), 0)
        self.assertEqual(int(seg['tilt'].sum()), 0)

    def test_lathe_mode_uses_its_own_engine_never_the_milling_ones(self):
        """v2.2.0: 선반도 시뮬레이션이 있지만 밀링 엔진(zmap/3d)과는 완전히 분리된다(지침 §0).
        밀링 소재 사양(StockSpec)을 선반 뷰어에 넣어도 밀링 소재가 만들어지면 안 된다."""
        viewer = self.make_viewer(machine=LATHE)
        self.assertTrue(viewer.is_sim_available())
        self.assertEqual(viewer.sim_engine, 'lathe')
        self.assertNotEqual(viewer.sim_engine, 'zmap')
        self.assertNotEqual(viewer.sim_engine, '3d')
        self.assertFalse(getattr(viewer.sim_stock, 'is_voxel', False))
        # 선반 뷰어에서는 선반 소재 사양만 소재가 된다
        import nc_lathe_sim
        viewer.apply_stock_spec(nc_lathe_sim.LatheStockSpec(40.0, 30.0), 0.2, True)
        self.assertTrue(viewer.sim_stock.is_lathe)
        self.assertNotIsInstance(viewer.sim_stock, nc_sim.ZMapStock)

    def test_tool_without_diameter_is_excluded_and_reported(self):
        viewer = NCViewerWidget()
        viewer.current_machine_type = MILLING
        shapes = dict(SHAPES)
        shapes['T02'] = dict(SHAPES['T02'], D=None)
        shapes['T2'] = dict(SHAPES['T2'], D=None)
        viewer.set_source_text(PROGRAM, NAMES, shapes)
        self.addCleanup(viewer.deleteLater)
        self.assertEqual(len(viewer._sim_tools), 1)
        self.assertIn('T02', viewer.sim_status_text)

    # -- 계산 ---------------------------------------------------------------
    def test_sync_computation_cuts_stock_and_records_progress(self):
        viewer = self.make_viewer()
        viewer.apply_stock_spec(make_spec(), 0.5, True)
        self.assertTrue(viewer.sim_wait())
        stock = viewer.sim_stock
        self.assertEqual(viewer.sim_last_seq, viewer._sim_target_seq_for_selection())
        self.assertLess(float(stock.heights.min()), -1.9)         # T1이 Z-2까지 깎음
        self.assertTrue(np.any(stock.color_ids == 0))
        self.assertTrue(np.any(stock.color_ids == 1))            # 공정 2(T2)의 색

    def test_async_job_matches_sync_result(self):
        viewer = self.make_viewer()
        viewer.apply_stock_spec(make_spec(), 0.5, True)
        self.assertTrue(viewer.sim_wait())
        target = viewer.sim_last_seq
        expected, expected_colors = viewer.sim_stock.heights.copy(), viewer.sim_stock.color_ids.copy()

        viewer._SIM_SYNC_SEGMENTS = 0            # 짧아도 백그라운드 스레드로
        viewer._sim_sync = False
        viewer.apply_stock_spec(make_spec(), 0.5, True)
        self.assertTrue(viewer.sim_wait())
        self.assertEqual(viewer.sim_last_seq, target)
        self.assertTrue(np.array_equal(viewer.sim_stock.heights, expected))
        self.assertTrue(np.array_equal(viewer.sim_stock.color_ids, expected_colors))

    def test_random_seeks_equal_fresh_computation(self):
        """무작위로 앞뒤 이동한 결과는 처음부터 한 번에 계산한 결과와 같아야 한다."""
        viewer = self.make_viewer()
        viewer.apply_stock_spec(make_spec(), 0.5, True)
        self.assertTrue(viewer.sim_wait())
        seqs = np.unique(viewer.sim_seg['seq1'])
        rng = np.random.default_rng(11)
        for target in rng.choice(seqs, size=20):
            got, got_colors = self.compute(viewer, int(target))
            fresh = self.make_viewer()
            fresh.apply_stock_spec(make_spec(), 0.5, True)
            fresh.sim_wait()
            want, want_colors = self.compute(fresh, int(target))
            self.assertTrue(np.array_equal(got, want), 'seq %d' % target)
            self.assertTrue(np.array_equal(got_colors, want_colors), 'seq %d' % target)

    def test_new_request_cancels_running_job_and_final_result_is_correct(self):
        viewer = self.make_viewer()
        viewer.apply_stock_spec(make_spec(), 0.5, True)
        self.assertTrue(viewer.sim_wait())
        seqs = np.unique(viewer.sim_seg['seq1'])
        early, late = int(seqs[len(seqs) // 3]), int(seqs[-1])

        viewer._SIM_SYNC_SEGMENTS = 0
        viewer._sim_sync = False
        viewer._sim_advance_to_seq(late)
        viewer._sim_advance_to_seq(early)        # 진행 중일 수 있는 계산을 취소하고 다시 요청
        self.assertTrue(viewer.sim_wait())
        got = viewer.sim_stock.heights.copy()
        self.assertEqual(viewer.sim_last_seq, early)

        fresh = self.make_viewer()
        fresh.apply_stock_spec(make_spec(), 0.5, True)
        fresh.sim_wait()
        want, _colors = self.compute(fresh, early)
        self.assertTrue(np.array_equal(got, want))

    def test_rapid_fire_requests_during_long_job_end_in_correct_state(self):
        """긴 프로그램을 스레드로 계산하는 도중 목표를 계속 바꿔도(취소가 실제로
        일어나도) 마지막 요청의 결과가 처음부터 계산한 것과 같아야 한다."""
        lines = ['M6T1', 'G43 H1 Z10.', 'G00 X-25. Y-25.', 'G00 Z2.']
        y = -25.0
        while len(lines) < 5000:
            lines += ['G01 Z-2. F800', 'G01 X25.', 'G01 Y%.2f' % (y + 0.4), 'G01 X-25.',
                      'G01 Y%.2f' % (y + 0.8)]
            y += 0.8
            if y > 24:
                y = -25.0
        lines += ['G00 Z10.', 'M30']
        program = '\n'.join(lines)
        viewer = self.make_viewer(program=program)
        spec = make_spec()
        viewer.apply_stock_spec(spec, 0.1, True)
        self.assertTrue(viewer.sim_wait(120000))
        seqs = np.unique(viewer.sim_seg['seq1'])
        viewer._SIM_SYNC_SEGMENTS = 0
        viewer._sim_sync = False
        rng = np.random.default_rng(5)
        targets = [int(seqs[int(i)]) for i in rng.integers(0, len(seqs), size=8)]
        for target in targets:
            viewer._sim_advance_to_seq(target)
            self.qapp.processEvents()
        self.assertTrue(viewer.sim_wait(120000))
        self.assertEqual(viewer.sim_last_seq, targets[-1])
        got = viewer.sim_stock.heights.copy()

        fresh = self.make_viewer(program=program)
        fresh.apply_stock_spec(spec, 0.1, True)
        fresh.sim_wait(120000)
        want, _colors = self.compute(fresh, targets[-1])
        self.assertTrue(np.array_equal(got, want))

    def test_stale_generation_result_is_discarded(self):
        viewer = self.make_viewer()
        viewer.apply_stock_spec(make_spec(), 0.5, True)
        self.assertTrue(viewer.sim_wait())
        before = viewer.sim_stock.heights.copy()
        job = nc_sim_job_for(viewer, generation=viewer._sim_generation - 1)
        job.run(use_numba=False)
        self.assertFalse(viewer._sim_adopt(job))
        self.assertTrue(np.array_equal(viewer.sim_stock.heights, before))

    def test_snapshots_are_taken_at_process_starts_and_bounded_by_memory(self):
        viewer = self.make_viewer()
        viewer.apply_stock_spec(make_spec(), 0.5, True)
        self.assertTrue(viewer.sim_wait())
        self.assertGreaterEqual(len(viewer._sim_snapshots), 1)
        (snap, warn_count) = next(iter(viewer._sim_snapshots.values()))
        self.assertEqual(snap[0].dtype, np.float32)
        self.assertEqual(warn_count, 0)
        original = nc_sim.SIM_SNAPSHOT_MEMORY_MB
        try:
            nc_sim.SIM_SNAPSHOT_MEMORY_MB = 0
            viewer._sim_trim_snapshots()
            self.assertEqual(len(viewer._sim_snapshots), 1)      # 가장 앞의 것만 남는다
        finally:
            nc_sim.SIM_SNAPSHOT_MEMORY_MB = original

    def test_rapid_cut_lines_are_reported_once_even_after_rewind(self):
        program = """M6T1
G43 H1 Z10.
G00 X0. Y0.
G00 Z-3.
G00 X10.
G01 Z5. F500
G00 Z10.
M30
"""
        viewer = self.make_viewer(program=program)
        viewer.apply_stock_spec(make_spec(), 0.5, True)
        self.assertTrue(viewer.sim_wait())
        lines = viewer.rapid_cut_warning_lines()
        self.assertTrue(lines)
        count = viewer.rapid_cut_warning_count()
        last = viewer.sim_last_seq
        self.compute(viewer, 0)                                 # 되감기
        self.compute(viewer, last)                              # 다시 끝까지
        self.assertEqual(viewer.rapid_cut_warning_count(), count)   # 중복으로 쌓이지 않는다
        self.assertEqual(viewer.rapid_cut_warning_lines(), lines)

    # -- 표시 ---------------------------------------------------------------
    def test_display_meshes_are_unlit_with_edges(self):
        viewer = self.make_viewer()
        viewer.apply_stock_spec(make_spec(), 0.5, True)
        self.assertTrue(viewer.sim_wait())
        viewer._sim_do_mesh_refresh()
        mesh, edges = viewer.sim_mesh_item, viewer.sim_edge_item
        self.assertIsNotNone(mesh)
        self.assertIsNotNone(edges)
        self.assertIsNone(mesh.opts['shader'])                  # 셰이더/조명 없음
        self.assertFalse(mesh.opts['computeNormals'])
        self.assertTrue(mesh.visible())
        self.assertTrue(edges.visible())
        self.assertGreater(len(edges.pos), 24)                  # 외곽 + 절삭 단차
        viewer.set_sim_enabled(False)
        self.assertFalse(mesh.visible())
        self.assertFalse(edges.visible())

    def test_color_mode_changes_colors_without_recomputing(self):
        viewer = self.make_viewer()
        viewer.apply_stock_spec(make_spec(), 0.5, True)
        self.assertTrue(viewer.sim_wait())
        heights = viewer.sim_stock.heights.copy()
        last = viewer.sim_last_seq

        def mesh_colors():
            return np.array(viewer.sim_mesh_item.opts['meshdata'].vertexColors())

        viewer.set_sim_color_mode('solid')
        solid = mesh_colors()
        viewer.set_sim_color_mode('depth')
        depth = mesh_colors()
        viewer.set_sim_color_mode('tool')
        tool = mesh_colors()
        self.assertTrue(np.allclose(solid, np.array(nc_sim.DEFAULT_STOCK_COLOR)))
        self.assertGreater(len(np.unique(depth.round(3), axis=0)), 1)
        self.assertGreater(len(np.unique(tool.round(3), axis=0)), 1)
        # v2.0.2: 공정 색은 색이 섞이는 면의 정점을 복제하므로 깊이 모드와 정점 수가 다를 수 있다
        self.assertFalse(depth.shape == tool.shape and np.allclose(depth, tool))
        self.assertTrue(np.array_equal(viewer.sim_stock.heights, heights))   # 재계산 없음
        self.assertEqual(viewer.sim_last_seq, last)
        viewer.set_sim_color_mode('없는 모드')
        self.assertEqual(viewer.sim_color_mode, 'tool')

    def test_sim_colors_match_process_list(self):
        viewer = self.make_viewer()
        color_map = viewer._sim_color_map()
        self.assertEqual(set(color_map), set(range(len(viewer.tool_paths))))
        for idx, rgba in color_map.items():
            self.assertEqual(tuple(rgba[:3]), tuple(float(c) for c in tool_color_for_index(idx)))
            self.assertEqual(rgba[3], 1.0)

    def test_stl_export_uses_full_resolution_mesh(self):
        import tempfile
        viewer = self.make_viewer()
        viewer.apply_stock_spec(make_spec(), 0.5, True)
        self.assertTrue(viewer.sim_wait())
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, 'out.stl')
            viewer.export_stock_stl(path)
            size = os.path.getsize(path)
        stock = viewer.sim_stock
        self.assertGreater(size, 80 + 4 + stock.cell_count() * 2 * 50 // 2)

    # -- 소재는 사용자가 정한 값 (v1.9.3) ----------------------------------------
    def _isolated_dialog(self, viewer):
        import tempfile
        from PyQt5.QtCore import QSettings
        from nc_viewer_widget import StockDialog
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        viewer.settings = QSettings(os.path.join(directory.name, 'iso.ini'), QSettings.IniFormat)
        dialog = StockDialog(viewer)
        self.addCleanup(dialog.deleteLater)
        return dialog

    def test_dialog_does_not_auto_fit_stock_to_toolpath(self):
        """소재 팝업은 처음 열어도 툴패스 범위로 자동 확장하지 않는다 — 기본 소재로 시작하고
        [툴패스 범위에 맞추기]를 눌러야만 맞춘다."""
        viewer = self.make_viewer()
        dialog = self._isolated_dialog(viewer)
        dims = {key: dialog.dim_spins[key].value() for key in 'TWL'}
        self.assertEqual(dims, {'T': 50.0, 'W': 100.0, 'L': 100.0})
        self.assertEqual([dialog.offset_spins[a].value() for a in 'XYZ'], [0.0, 0.0, 0.0])
        self.assertEqual(dialog.ref_combos['Z'].currentData(), 'top')
        self.assertEqual(dialog._build_spec().bounds()['Z'], (-50.0, 0.0))
        dialog._fit_to_toolpath()                       # 버튼을 눌렀을 때만 맞춘다
        self.assertNotEqual(dialog.dim_spins['L'].value(), 100.0)

    def test_user_stock_is_used_exactly_as_entered(self):
        viewer = self.make_viewer()
        dialog = self._isolated_dialog(viewer)
        dialog.dim_spins['L'].setValue(37.0)
        dialog.dim_spins['W'].setValue(29.0)
        dialog.dim_spins['T'].setValue(11.0)
        dialog.enable_check.setChecked(True)
        dialog._decide_run_simulation = lambda: True
        dialog._apply()
        viewer.sim_wait()
        self.assertEqual(viewer.sim_stock_spec.bounds(),
                         {'X': (-18.5, 18.5), 'Y': (-14.5, 14.5), 'Z': (-11.0, 0.0)})
        stock = viewer.sim_stock
        self.assertAlmostEqual(stock.x0, -18.5)
        self.assertAlmostEqual(stock.zlo, -11.0)
        self.assertAlmostEqual(stock.ztop, 0.0)

    # -- 저장된 색상 모드 마이그레이션 (v2.0.1) ------------------------------------
    def _dialog_with_saved_mode(self, mode, migrated=False):
        import tempfile
        from PyQt5.QtCore import QSettings
        from nc_viewer_widget import StockDialog
        viewer = self.make_viewer()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        settings = QSettings(os.path.join(directory.name, 'iso.ini'), QSettings.IniFormat)
        settings.setValue('stock/color_mode', mode)
        if migrated:
            settings.setValue('stock/color_mode_migrated_v2', True)
        viewer.settings = settings
        dialog = StockDialog(viewer)
        self.addCleanup(dialog.deleteLater)
        return viewer, dialog, settings

    def test_saved_solid_or_depth_mode_is_reset_to_tool_once(self):
        for mode in ('solid', 'depth'):
            viewer, dialog, settings = self._dialog_with_saved_mode(mode)
            self.assertEqual(dialog.color_mode_combo.currentData(), 'tool', mode)
            self.assertEqual(viewer.sim_color_mode, 'tool', mode)
            self.assertEqual(settings.value('stock/color_mode'), 'tool', mode)
            self.assertTrue(settings.value('stock/color_mode_migrated_v2', False, type=bool))

    # -- 해상도 엔진 묶음 (v2.7.1) -------------------------------------------------
    def test_resolution_keys_stay_compatible_and_gpu_group_is_closed_for_now(self):
        import nc_viewer_widget as w
        # 예전에 저장된 값('자동', '0.05' ...)은 그대로 읽힌다.
        for key in ('자동', '0.05', '0.1', '0.2', '0.5', '1.0'):
            self.assertEqual(w.normalize_resolution_key(key, gpu_available=False), key)
        # 고해상도 엔진이 없으면 그 키는 '자동'으로 바로잡고, 있으면 그대로 둔다. 모르는 값은 늘 '자동'.
        self.assertEqual(w.normalize_resolution_key('gpu:4096', gpu_available=False), '자동')
        self.assertEqual(w.normalize_resolution_key('gpu:4096', gpu_available=True), 'gpu:4096')
        self.assertEqual(w.normalize_resolution_key('7.7', gpu_available=True), '자동')
        self.assertEqual(w.normalize_resolution_key(None, gpu_available=True), '자동')
        self.assertEqual(w.resolution_choice('자동'), ('cpu', None))
        self.assertEqual(w.resolution_choice('0.2'), ('cpu', 0.2))
        self.assertEqual(w.resolution_choice('gpu:auto'), ('gpu', None))
        self.assertEqual(w.resolution_choice('gpu:8192'), ('gpu', 8192))
        # 안전 모드에서는 이 PC가 GPU를 쓸 수 있어도 고해상도 엔진은 없다.
        self.assertFalse(w.gpu_engine_available(safe_mode=True))

    def _with_gpu_available(self, value):
        import nc_viewer_widget as w
        original = w.gpu_engine_available
        w.gpu_engine_available = lambda safe_mode=False: bool(value) and not safe_mode
        self.addCleanup(setattr, w, 'gpu_engine_available', original)

    def _show_all_engines(self):
        import nc_viewer_widget as w
        original = w.SIM_RES_SHOW_ALL
        w.SIM_RES_SHOW_ALL = True
        self.addCleanup(setattr, w, 'SIM_RES_SHOW_ALL', original)

    def test_dialog_shows_only_the_five_solid_tolerances(self):
        """v3.2.0: 소재 창에는 솔리드 오차만 보인다. 숨긴 엔진으로 저장된 값도 솔리드 오차로 열린다."""
        import nc_sim_mesh
        import nc_viewer_widget as w
        if not nc_sim_mesh.mesh_engine_available():
            self.skipTest('manifold3d가 없습니다')
        for saved, expected in (('자동', 'mesh:0.1'), ('0.05', 'mesh:0.05'), ('0.2', 'mesh:0.2'), ('1.0', 'mesh:0.1'),
                                ('gpu:max', 'mesh:0.1'), ('mesh:ultra', 'mesh:ultra'), ('mesh:0.01', 'mesh:0.01')):
            _viewer, dialog, settings = self._dialog_with_saved_mode('tool', migrated=True)
            settings.setValue('stock/resolution', saved)
            dialog._load_settings()
            combo = dialog.resolution_combo
            self.assertEqual([combo.itemText(i) for i in range(combo.count())], ['0.2 mm', '0.1 mm', '0.05 mm', '0.01 mm', '0.005 mm'])
            self.assertEqual(dialog._resolution_value(), expected, saved)
            self.assertTrue(dialog.quality_combo.isHidden())
            dialog.refresh_status()
            self.assertTrue(dialog.zoom_button.isHidden())
        # 솔리드를 못 쓰는 PC는 기본 엔진 '자동' 하나
        original = w.mesh_engine_available
        w.mesh_engine_available = lambda: False
        self.addCleanup(setattr, w, 'mesh_engine_available', original)
        _viewer, dialog, _settings = self._dialog_with_saved_mode('tool', migrated=True)
        self.assertEqual([dialog.resolution_combo.itemData(i) for i in range(dialog.resolution_combo.count())], ['자동'])
        self.assertIsNone(dialog._resolution_value())

    def test_dialog_resolution_combo_has_two_groups_and_gpu_items_are_disabled(self):
        import nc_viewer_widget as w
        self._with_gpu_available(False)
        self._show_all_engines()
        dialog = self._isolated_dialog(self.make_viewer())
        combo = dialog.resolution_combo
        model = combo.model()
        keys = [combo.itemData(i) for i in range(combo.count())]
        # v2.9.0: 초고정밀 엔진(솔리드) 묶음이 맨 뒤에 붙는다
        self.assertEqual(keys, [None, *w.SIM_RES_CPU_KEYS, None, *w.SIM_RES_GPU_KEYS, None, *w.SIM_RES_MESH_KEYS])
        for i, key in enumerate(keys):
            enabled = model.item(i).isEnabled()
            if key is None or key in w.SIM_RES_GPU_KEYS:
                self.assertFalse(enabled, combo.itemText(i))
            else:
                self.assertTrue(enabled, combo.itemText(i))
        self.assertEqual(combo.currentData(), '자동')
        # 기본 엔진 묶음을 고르면 셀 크기(mm)가 엔진에 넘어가고 품질 칸이 켜진다.
        combo.setCurrentIndex(combo.findData('0.2'))
        self.assertEqual(dialog._resolution_value(), 0.2)
        self.assertTrue(dialog.quality_combo.isEnabled())

    # -- v2.8.0 고해상도(GPU) 엔진 ---------------------------------------------------
    def _gpu_viewer(self):
        import nc_sim_gpu
        if not nc_sim_gpu.gpu_usable():
            self.skipTest('이 PC에서 고해상도(GPU) 엔진을 쓸 수 없다')
        self._with_gpu_available(True)
        viewer = self.make_viewer()
        viewer.apply_stock_spec(make_spec(), 'gpu:2048', True)
        return viewer

    def test_gpu_resolution_key_builds_a_gpu_stock_and_shows_it_with_the_surface_item(self):
        import nc_sim_gpu
        viewer = self._gpu_viewer()
        self.assertIsInstance(viewer.sim_stock, nc_sim_gpu.GpuZMapStock)
        self.assertEqual(max(viewer.sim_stock.nx, viewer.sim_stock.ny), 2048)
        self.compute(viewer, int(viewer._sim_seq_keys[-1]))
        self.assertTrue(viewer.sim_stock.any_cut())
        self.assertTrue(viewer.sim_stock.last_cut_used_gpu)
        viewer._sim_do_mesh_refresh()
        self.assertIsNotNone(viewer.sim_surface_item)
        self.assertIsNone(viewer.sim_mesh_item)
        self.assertIsNone(viewer.sim_edge_item)
        # 메쉬 경로의 600칸 제한이 없다: 표시 격자가 계산 격자와 같다
        self.assertEqual(viewer.sim_surface_item.shape, viewer.sim_stock.heights.shape)
        for mode in ('solid', 'depth', 'tool'):
            viewer.set_sim_color_mode(mode)
            self.assertEqual(viewer.sim_surface_item._mode, {'tool': 0, 'depth': 1, 'solid': 2}[mode])

    def test_engine_info_text_shows_engine_cell_size_and_cell_count(self):
        """v2.8.1 G7: 소재 창 정보 줄 — 엔진, 셀 크기, 칸 수."""
        viewer = self.make_viewer()
        self.assertEqual(viewer.sim_engine_info_text(), '')
        viewer.apply_stock_spec(make_spec(), 0.5, True)
        text = viewer.sim_engine_info_text()
        stock = viewer.sim_stock
        self.assertIn('CPU', text)
        self.assertIn('셀 0.5 mm', text)
        self.assertIn('%d x %d 칸' % (stock.nx, stock.ny), text)
        viewer = self._gpu_viewer()
        text = viewer.sim_engine_info_text()
        self.assertIn('GPU', text)
        self.assertIn('%d x %d 칸' % (viewer.sim_stock.nx, viewer.sim_stock.ny), text)

    def test_max_quality_key_targets_a_cam_grade_cell_and_stays_within_the_gpu_limit(self):
        """v2.9.0 '최고' 해상도(gpu:max): 목표 셀 0.01mm, 그래픽이 허용하는 가장 큰 격자(최대 8192칸)까지."""
        import nc_sim_gpu
        import nc_viewer_widget as w
        self.assertEqual(w.resolution_choice('gpu:max'), ('gpu', 'max'))
        self.assertIn('gpu:max', w.SIM_RES_GPU_KEYS)
        self.assertEqual(w.normalize_resolution_key('gpu:max', gpu_available=True), 'gpu:max')
        self.assertEqual(w.normalize_resolution_key('gpu:max', gpu_available=False), '자동')
        self.assertIn('0.01', w.sim_resolution_label('gpu:max'))
        small = {'X': (0.0, 40.0), 'Y': (0.0, 30.0), 'Z': (-5.0, 0.0)}
        big = {'X': (0.0, 400.0), 'Y': (0.0, 300.0), 'Z': (-5.0, 0.0)}
        tiny = {'X': (0.0, 5.0), 'Y': (0.0, 5.0), 'Z': (-5.0, 0.0)}
        self.assertEqual(nc_sim_gpu.max_quality_cells(small), 4001)          # 40mm / 0.01mm + 1
        self.assertEqual(nc_sim_gpu.max_quality_cells(big), 8192)            # 한계 — 셀은 0.01mm보다 굵어진다
        self.assertEqual(nc_sim_gpu.max_quality_cells(tiny), 2048)           # 아주 작은 소재도 최소 2048칸
        self.assertEqual(nc_sim_gpu.max_quality_cells(big, cap=4096), 4096)  # 그래픽 한계가 낮으면 거기까지
        viewer = self._gpu_viewer()
        viewer.apply_stock_spec(make_spec(), 'gpu:max', True)
        stock = viewer.sim_stock
        self.assertIsInstance(stock, nc_sim_gpu.GpuZMapStock)
        self.assertLessEqual(viewer.sim_resolution, 0.0101)
        self.assertGreaterEqual(max(stock.nx, stock.ny), 2048)
        self.assertLessEqual(max(stock.nx, stock.ny), 8192)
        self.assertIn('GPU', viewer.sim_engine_info_text())

    def test_quality_zoom_recomputes_only_the_visible_region_with_smaller_cells(self):
        """v2.8.1 G8: 보이는 영역만 더 작은 셀로 다시 계산하고, 풀면 전체 소재로 돌아간다."""
        viewer = self._gpu_viewer()
        full_bounds = (viewer.sim_stock.x0, viewer.sim_stock.y0)
        full_res = viewer.sim_resolution
        self.assertTrue(viewer.can_quality_zoom())
        region = {'X': (-5.0, 5.0), 'Y': (-5.0, 5.0)}
        self.assertTrue(viewer.apply_quality_zoom(region))
        self.assertLessEqual(viewer.sim_resolution, 0.01)                 # 0.01mm 이하 표시
        self.assertLess(viewer.sim_resolution, full_res)
        self.assertEqual(max(viewer.sim_stock.nx, viewer.sim_stock.ny), viewer.ZOOM_CELLS)
        self.assertGreaterEqual(viewer.sim_stock.x0, -5.0 - 1e-6)
        self.assertLessEqual(viewer.sim_stock.x0 + (viewer.sim_stock.nx - 1) * viewer.sim_resolution, 5.0 + 1e-3)
        self.assertIn('확대 고정밀', viewer.sim_engine_info_text())
        self.compute(viewer, int(viewer._sim_seq_keys[-1]))
        self.assertTrue(viewer.sim_stock.any_cut())
        viewer.clear_quality_zoom()
        self.assertIsNone(viewer.sim_zoom_region)
        self.assertEqual((viewer.sim_stock.x0, viewer.sim_stock.y0), full_bounds)
        self.assertEqual(viewer.sim_resolution, full_res)
        # 소재와 겹치지 않는 영역은 거절하고 그대로 둔다
        self.assertFalse(viewer.apply_quality_zoom({'X': (900.0, 910.0), 'Y': (900.0, 910.0)}))
        self.assertIsNone(viewer.sim_zoom_region)

    def test_quality_zoom_without_gpu_uses_a_finer_cpu_grid(self):
        viewer = self.make_viewer()
        viewer.apply_stock_spec(make_spec(), 0.5, True)
        coarse = viewer.sim_resolution
        self.assertTrue(viewer.apply_quality_zoom({'X': (-6.0, 6.0), 'Y': (-6.0, 6.0)}))
        self.assertLess(viewer.sim_resolution, coarse)
        self.assertIsNotNone(viewer.sim_zoom_region)
        viewer.clear_quality_zoom()
        self.assertEqual(viewer.sim_resolution, coarse)

    def test_gpu_display_failure_returns_to_the_mesh_path(self):
        viewer = self._gpu_viewer()
        self.compute(viewer, int(viewer._sim_seq_keys[-1]))
        viewer._sim_do_mesh_refresh()
        self.assertIsNotNone(viewer.sim_surface_item)
        viewer._sim_on_gpu_display_failed()
        self.assertIsNone(viewer.sim_surface_item)
        self.assertIsNotNone(viewer.sim_mesh_item)
        viewer._sim_do_mesh_refresh()                       # 이후에도 계속 메쉬로
        self.assertIsNone(viewer.sim_surface_item)

    def test_gpu_key_without_gpu_falls_back_to_cpu_engine(self):
        import nc_sim_gpu
        self._with_gpu_available(False)
        viewer = self.make_viewer()
        viewer.apply_stock_spec(make_spec(), 'gpu:4096', True)
        self.assertNotIsInstance(viewer.sim_stock, nc_sim_gpu.GpuZMapStock)
        self.assertIsInstance(viewer.sim_stock, nc_sim.ZMapStock)

    def test_clearing_the_stock_removes_the_surface_item(self):
        viewer = self._gpu_viewer()
        self.compute(viewer, int(viewer._sim_seq_keys[-1]))
        viewer._sim_do_mesh_refresh()
        viewer.clear_stock()
        self.assertIsNone(viewer.sim_surface_item)

    def test_dialog_gpu_group_is_enabled_when_the_engine_is_available(self):
        import nc_viewer_widget as w
        self._with_gpu_available(True)
        self._show_all_engines()
        dialog = self._isolated_dialog(self.make_viewer())
        combo = dialog.resolution_combo
        model = combo.model()
        for i in range(combo.count()):
            key = combo.itemData(i)
            self.assertEqual(model.item(i).isEnabled(), key is not None, combo.itemText(i))
        combo.setCurrentIndex(combo.findData('gpu:2048'))
        self.assertEqual(dialog._resolution_value(), 'gpu:2048')       # 뷰어에는 키가 간다
        self.assertFalse(dialog.quality_combo.isEnabled())              # 품질(빠름·정밀)은 CPU 엔진 설정
        combo.setCurrentIndex(combo.findData('0.5'))
        self.assertEqual(dialog._resolution_value(), 0.5)

    def test_saved_resolution_is_restored_and_unknown_engine_falls_back_to_auto(self):
        self._with_gpu_available(False)
        self._show_all_engines()
        for saved, expected in (('0.1', '0.1'), ('gpu:4096', '자동'), ('못 알아보는 값', '자동')):
            viewer, dialog, settings = self._dialog_with_saved_mode('tool', migrated=True)
            settings.setValue('stock/resolution', saved)
            dialog._load_settings()
            self.assertEqual(dialog.resolution_combo.currentData(), expected, saved)
            dialog._save_settings()
            self.assertEqual(settings.value('stock/resolution'), expected, saved)

    # -- NC 주석 STOCK SIZE (v2.2.9) ---------------------------------------------
    COMMENT_PROGRAM = '(STOCK SIZE : T12 W34 L56)\n' + PROGRAM

    def _dims_of(self, dialog):
        return {key: dialog.dim_spins[key].value() for key in 'TWL'}

    def test_dialog_fills_dims_from_stock_size_comment(self):
        viewer = self.make_viewer(program=self.COMMENT_PROGRAM)
        dialog = self._isolated_dialog(viewer)
        dialog.refresh_from_viewer()
        self.assertEqual(self._dims_of(dialog), {'T': 12.0, 'W': 34.0, 'L': 56.0})
        self.assertFalse(dialog.comment_label.isHidden())
        self.assertIn('주석에서 가져옴', dialog.comment_label.text())

    def test_dialog_without_comment_keeps_manual_values(self):
        viewer = self.make_viewer()
        dialog = self._isolated_dialog(viewer)
        dialog.refresh_from_viewer()
        self.assertEqual(self._dims_of(dialog), {'T': 50.0, 'W': 100.0, 'L': 100.0})
        self.assertTrue(dialog.comment_label.isHidden())
        self.assertTrue(dialog.comment_reload_button.isHidden())

    def test_edited_dims_survive_reopen_and_reload_button_restores(self):
        viewer = self.make_viewer(program=self.COMMENT_PROGRAM)
        dialog = self._isolated_dialog(viewer)
        dialog.refresh_from_viewer()
        dialog.dim_spins['T'].setValue(20.0)
        self.assertIn('바꿈', dialog.comment_label.text())
        dialog.refresh_from_viewer()                       # 같은 프로그램 — 고친 값 유지
        self.assertEqual(dialog.dim_spins['T'].value(), 20.0)
        dialog._reload_comment_dims()
        self.assertEqual(dialog.dim_spins['T'].value(), 12.0)

    def test_new_program_refills_from_its_comment(self):
        viewer = self.make_viewer(program=self.COMMENT_PROGRAM)
        dialog = self._isolated_dialog(viewer)
        dialog.refresh_from_viewer()
        viewer.set_source_text('(STOCK SIZE : T7 W8 L9)\n' + PROGRAM, NAMES, SHAPES)
        dialog.refresh_from_viewer()
        self.assertEqual(self._dims_of(dialog), {'T': 7.0, 'W': 8.0, 'L': 9.0})

    def test_comment_dims_are_not_saved_but_edited_dims_are(self):
        viewer = self.make_viewer(program=self.COMMENT_PROGRAM)
        dialog = self._isolated_dialog(viewer)
        dialog.refresh_from_viewer()
        dialog._save_settings()
        self.assertIsNone(viewer.settings.value('stock/dim_T', None))
        dialog.dim_spins['T'].setValue(20.0)
        dialog._save_settings()
        self.assertEqual(float(viewer.settings.value('stock/dim_T')), 20.0)

    def test_color_mode_chosen_after_migration_is_kept(self):
        viewer, dialog, settings = self._dialog_with_saved_mode('solid')
        dialog.color_mode_combo.setCurrentIndex(dialog.color_mode_combo.findData('solid'))
        from nc_viewer_widget import StockDialog
        reopened = StockDialog(viewer)                 # 같은 설정으로 다시 연다
        self.addCleanup(reopened.deleteLater)
        self.assertEqual(reopened.color_mode_combo.currentData(), 'solid')
        self.assertEqual(viewer.sim_color_mode, 'solid')

    def test_already_migrated_settings_are_left_alone(self):
        viewer, dialog, settings = self._dialog_with_saved_mode('depth', migrated=True)
        self.assertEqual(dialog.color_mode_combo.currentData(), 'depth')
        self.assertEqual(settings.value('stock/color_mode'), 'depth')

    # -- 깎이지 않은 이유 진단 (v1.9.3) -------------------------------------------
    def _apply_and_diagnose(self, viewer, spec):
        viewer.apply_stock_spec(spec, 0.5, True)
        viewer.sim_wait()
        return viewer.sim_diagnosis()

    def test_diagnosis_is_empty_when_stock_is_cut(self):
        viewer = self.make_viewer()
        self.assertEqual(self._apply_and_diagnose(viewer, make_spec()), '')
        self.assertEqual(viewer.sim_notice_text, '')

    def test_diagnosis_toolpath_above_stock(self):
        viewer = self.make_viewer()
        spec = nc_sim.StockSpec({'T': 8.0, 'W': 60.0, 'L': 60.0}, {'T': 'Z', 'W': 'Y', 'L': 'X'},
                                offset={'Z': -20.0})           # 소재 Z -28 ~ -20, 툴패스는 -3
        text = self._apply_and_diagnose(viewer, spec)
        self.assertIn('Z', text)
        self.assertIn('위입니다', text)
        self.assertEqual(viewer.sim_notice_text, text)          # 화면 경고 표시
        self.assertFalse(viewer.sim_notice_label.isHidden())

    def test_diagnosis_toolpath_outside_stock_xy(self):
        viewer = self.make_viewer()
        spec = nc_sim.StockSpec({'T': 8.0, 'W': 60.0, 'L': 60.0}, {'T': 'Z', 'W': 'Y', 'L': 'X'},
                                offset={'X': 500.0})
        text = self._apply_and_diagnose(viewer, spec)
        self.assertIn('겹치지 않습니다', text)

    def test_diagnosis_moves_without_tool_number(self):
        program = """G00 X-20. Y-20.
G43 H1 Z10.
G01 Z-2. F500
G01 X20.
G01 Y-10.
M30
"""
        viewer = self.make_viewer(program=program)
        self.assertGreater(viewer._sim_no_tool_moves, 0)
        text = self._apply_and_diagnose(viewer, make_spec())
        self.assertIn('공구 번호', text)
        self.assertIn('공구 번호', viewer.sim_status_text)

    def test_diagnosis_tool_without_diameter(self):
        viewer = NCViewerWidget()
        viewer.current_machine_type = MILLING
        shapes = {key: dict(value, D=None) for key, value in SHAPES.items()}
        viewer.set_source_text(PROGRAM, NAMES, shapes)
        self.addCleanup(viewer.deleteLater)
        text = self._apply_and_diagnose(viewer, make_spec())
        self.assertIn('지름', text)

    def test_dialog_status_shows_progress_and_rapid_button(self):
        viewer = self.make_viewer()
        viewer.apply_stock_spec(make_spec(), 0.5, True)
        viewer.sim_wait()
        dialog = self._isolated_dialog(viewer)       # 실제 QSettings를 건드리지 않는다
        viewer.sim_progress_text = '형상 계산 중… 42%'
        dialog.refresh_status()
        self.assertIn('42%', dialog.status_label.text())
        self.assertEqual([dialog.color_mode_combo.itemData(i) for i in range(3)],
                         ['tool', 'depth', 'solid'])


AC_MACHINE = '5축 MCT (A to C)'
BC_MACHINE = '5축 MCT (B to C)'
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')
SHAPES_T6 = {key: {'type': 'FLAT E/M', 'D': 6.0, 'FL': 20.0, 'R': None, 'SIG': None, 'PL': None,
                   'SO': 30.0} for key in ('T06', 'T6', '6')}


def load_viewer(test, program, machine, shapes=None):
    viewer = NCViewerWidget()
    viewer.current_machine_type = machine        # 저장 없이 속성만
    viewer.set_source_text(program, {}, SHAPES if shapes is None else shapes)
    test.addCleanup(viewer.deleteLater)
    return viewer


@unittest.skipIf(IMPORT_ERROR is not None, 'viewer dependencies are not available')
class RotaryAxisParserTests(unittest.TestCase):
    """공구 축 기록(G68.2 경사면, G43.4 회전축 값), G68.2 원점."""

    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def test_tool_axis_formulas(self):
        f = NCViewerWidget.tool_axis_from_rotary
        self.assertTrue(np.allclose(f(True, -90.0, 0.0, 0.0), (0.0, 1.0, 0.0), atol=1e-9))      # A→C
        self.assertTrue(np.allclose(f(True, 0.0, 0.0, 33.0), (0.0, 0.0, 1.0), atol=1e-9))
        self.assertTrue(np.allclose(f(False, 0.0, 30.0, 90.0), (0.0, 0.5, np.sqrt(0.75)), atol=1e-9))  # B→C
        self.assertTrue(np.allclose(f(False, 0.0, 30.0, 0.0), (0.5, 0.0, np.sqrt(0.75)), atol=1e-9))

    def test_g68_g69_then_g43_4_sequence(self):
        """프로그램 기본 G68.2 → G69로 취소 → G43.4 보정: G43.4 구간에서만 회전축으로 축이 정해진다."""
        program = """M6 T1
G0 G90 G54
G68.2 P1 X+0. Y+0. Z+0. I+0. J+0. K+0.
G53.1
G49
G69
G0 G90 X0. Y0. B0. C0.
G43.4 Z100. H1
G0 X10. Y0. Z50. B30. C90.
G1 X20.
G49
G0 X30. B0. C0.
"""
        viewer = load_viewer(self, program, BC_MACHINE)
        axes = viewer.line_axis_map
        lines = program.splitlines()
        idx = {text: i for i, text in enumerate(lines)}
        self.assertNotIn(idx['G0 G90 X0. Y0. B0. C0.'], axes)                   # G43.4 이전
        self.assertNotIn(idx['G43.4 Z100. H1'], axes)                          # B0 C0 → 축 +Z
        want = np.array((np.sin(np.radians(30)) * np.cos(np.radians(90)),
                         np.sin(np.radians(30)) * np.sin(np.radians(90)), np.cos(np.radians(30))))
        self.assertTrue(np.allclose(axes[idx['G0 X10. Y0. Z50. B30. C90.']], want, atol=1e-9))
        self.assertTrue(np.allclose(axes[idx['G1 X20.']], want, atol=1e-9))     # 모달 유지
        self.assertNotIn(idx['G0 X30. B0. C0.'], axes)                          # G49 이후

    def test_plain_g43_cancels_tcp(self):
        program = """M6 T1
G43.4 Z100. H1
G0 X10. B30. C0.
G43 Z100. H1
G0 X20. B30. C0.
"""
        viewer = load_viewer(self, program, BC_MACHINE)
        lines = program.splitlines()
        self.assertIn(lines.index('G0 X10. B30. C0.'), viewer.line_axis_map)
        self.assertNotIn(lines.index('G0 X20. B30. C0.'), viewer.line_axis_map)

    def test_g68_2_axis_matches_rotary_words_for_ac_machine(self):
        program = """M6 T1
A-90. C20.
G68.2 X0. Y0. Z0. I20. J-90. K0.
G53.1
G43 Z50. H1
G1 X5. Y6. Z7.
G69
G1 X1.
"""
        viewer = load_viewer(self, program, AC_MACHINE)
        lines = program.splitlines()
        axis = viewer.line_axis_map[lines.index('G1 X5. Y6. Z7.')]
        self.assertTrue(np.allclose(axis, NCViewerWidget.tool_axis_from_rotary(True, -90.0, 0.0, 20.0)))
        self.assertNotIn(lines.index('G1 X1.'), viewer.line_axis_map)         # G69 이후

    def _g68_frame(self, machine, g68_line):
        """G68.2 한 줄을 적용한 뒤 로컬 Z(공구 축)과 로컬 X+10 이동의 월드 좌표."""
        program = """M6 T1
%s
G53.1
G43 Z0. H1
G1 X0. Y0. Z0.
G1 X10. Y0. Z0.
G69
""" % g68_line
        viewer = load_viewer(self, program, machine)
        lines = program.splitlines()
        axis = np.array(viewer.line_axis_map[lines.index('G1 X0. Y0. Z0.')])
        nodes = {n['src_line']: n for path in viewer.tool_paths.values() for n in path if n.get('valid')}
        x_pt = np.array(nodes[lines.index('G1 X10. Y0. Z0.')]['pt'])
        return axis, x_pt

    def test_g68_2_k_rotates_inside_the_tilted_plane_not_the_tool_axis(self):
        """v2.5.4: Fanuc 오일러 Z-X-Z. I0 J35 K180 = I180 J-35 K0(같은 평면),
        I0 J-35 K0은 반대편 면. A→C/B→C 모두 같은 결과."""
        s, c = np.sin(np.radians(35)), np.cos(np.radians(35))
        for machine in (AC_MACHINE, BC_MACHINE):
            axis1, x1 = self._g68_frame(machine, 'G68.2 X0. Y0. Z0. I0. J35. K180.')
            axis2, x2 = self._g68_frame(machine, 'G68.2 X0. Y0. Z0. I180. J-35. K0.')
            axis3, x3 = self._g68_frame(machine, 'G68.2 X0. Y0. Z0. I0. J-35. K0.')
            self.assertTrue(np.allclose(axis1, (0.0, -s, c), atol=1e-9), machine)
            self.assertTrue(np.allclose(axis2, axis1, atol=1e-9), machine)
            self.assertTrue(np.allclose(x1, (-10.0, 0.0, 0.0), atol=1e-6), machine)
            self.assertTrue(np.allclose(x2, x1, atol=1e-6), machine)
            self.assertTrue(np.allclose(axis3, (0.0, s, c), atol=1e-9), machine)
            self.assertTrue(np.allclose(x3, (10.0, 0.0, 0.0), atol=1e-6), machine)

    def test_g68_2_p1_is_roll_pitch_yaw(self):
        """G68.2 P1: 공작물 고정축 X(I)→Y(J)→Z(K) 순서 회전 = Rz(K)·Ry(J)·Rx(I)."""
        axis, x_pt = self._g68_frame(BC_MACHINE, 'G68.2 P1 X0. Y0. Z0. I0. J30. K90.')
        s, c = np.sin(np.radians(30)), np.cos(np.radians(30))
        self.assertTrue(np.allclose(axis, (0.0, s, c), atol=1e-9))         # Ry(30)z=(s,0,c) → Rz(90)
        self.assertTrue(np.allclose(x_pt, (0.0, 10.0 * c, -10.0 * s), atol=1e-6))

    def test_g68_2_feature_origin_is_applied(self):
        program = """M6 T1
G68.2 X10. Y20. Z30. I0. J0. K0.
G53.1
G43 Z5. H1
G1 X1. Y2. Z3.
G69
G1 X1. Y2. Z3.
"""
        viewer = load_viewer(self, program, AC_MACHINE)
        nodes = [n for path in viewer.tool_paths.values() for n in path if n.get('valid')]
        lines = program.splitlines()
        in_frame = [n for n in nodes if n['src_line'] == lines.index('G1 X1. Y2. Z3.')]
        self.assertTrue(np.allclose(in_frame[0]['pt'], (11.0, 22.0, 33.0)))       # 원점 + 로컬
        after_cancel = [n for n in nodes if n['src_line'] == 6]
        self.assertTrue(np.allclose(after_cancel[0]['pt'], (1.0, 2.0, 3.0)))      # G69 이후 원점 해제

    def test_real_program_vector_entry_moves_along_minus_tool_axis(self):
        """O3210.NC(B→C, G43.4)의 진입 이동은 -공구축 방향이다 — 회전 규칙의 근거."""
        text = open(os.path.join(DATA_DIR, 'O3210_excerpt.nc'), encoding='utf-8').read()
        viewer = load_viewer(self, text, BC_MACHINE, SHAPES_T6)
        lines = text.splitlines()
        first_move = next(i for i, l in enumerate(lines) if l.startswith('G0 X-114.977'))
        entry = first_move + 1
        nodes = {n['src_line']: n for path in viewer.tool_paths.values() for n in path if n.get('valid')}
        d = np.array(nodes[entry]['pt']) - np.array(nodes[first_move]['pt'])
        unit = d / np.linalg.norm(d)
        axis = np.array(viewer.line_axis_map[first_move])
        self.assertAlmostEqual(float(np.linalg.norm(d)), 100.0, places=2)
        self.assertLess(np.degrees(np.arccos(np.clip(unit @ -axis, -1, 1))), 0.01)


    def test_g43_4_program_on_three_axis_setting_reads_axis_from_program(self):
        """v2.5.9: 장비 설정이 3축이어도 G43.4+B 워드가 있으면 B→C로 읽어 공구가 기운다."""
        text = open(os.path.join(DATA_DIR, 'O3210_excerpt.nc'), encoding='utf-8').read()
        viewer = load_viewer(self, text, MILLING, SHAPES_T6)
        lines = text.splitlines()
        first_move = next(i for i, l in enumerate(lines) if l.startswith('G0 X-114.977'))
        axis = np.array(viewer.line_axis_map[first_move])
        reference = load_viewer(self, text, BC_MACHINE, SHAPES_T6)
        self.assertTrue(np.allclose(axis, reference.line_axis_map[first_move]))
        self.assertGreater(float(np.linalg.norm(axis[:2])), 0.1)          # 수직(+Z)이 아니다
        self.assertIn('B→C', viewer.machine_auto_note)
        self.assertEqual(reference.machine_auto_note, '')                  # 5축 설정이면 안내 없음

    def test_plain_three_axis_program_has_no_auto_note(self):
        viewer = load_viewer(self, PROGRAM, MILLING)
        self.assertEqual(viewer.machine_auto_note, '')
        self.assertIsNone(viewer.detect_rotary_machine(PROGRAM.splitlines()))
        self.assertEqual(viewer.detect_rotary_machine(['G43.4 Z150. H6', 'G1 A30. C10.']), '5축 MCT (A to C)')


@unittest.skipIf(IMPORT_ERROR is not None, 'viewer dependencies are not available')
class TableRotationTests(unittest.TestCase):
    """v2.5.9: 5축 재생 중 공구 고정·테이블 회전 표시."""

    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    @staticmethod
    def _z_column(item):
        m = item.transform()
        return np.array([m.row(r).z() for r in range(3)])

    def _play(self, program, machine, line_text):
        viewer = load_viewer(self, program, machine, SHAPES_T6)
        viewer.table_rotation_on = True
        viewer.pg_match_mode = True
        lines = program.splitlines()
        seq = viewer.line_to_seq[lines.index(line_text)]
        viewer.set_cursor_seq(seq)
        key = viewer.seq_to_tool_map.get(seq)
        return viewer, seq, viewer.tool_marker_items[key][0]

    @staticmethod
    def _part_matrix(item):
        m = item.transform()
        return np.array([[m.row(r).x(), m.row(r).y(), m.row(r).z()] for r in range(3)])

    def test_bc_tool_stays_vertical_and_table_tilts_like_a(self):
        """v2.6.2: B→C도 A→C처럼 공구는 수직, 소재가 (Rz(C)·Ry(B))ᵀ로 돈다. 공구 축 관계(Rᵀ·z = 공구 축) 유지."""
        program = """M6 T6
G43.4 Z150. H6
G0 X0. Y0. B30. C90.
G1 X10. Y0. Z5. F500
G1 X20. Y0. Z5.
M30
"""
        viewer, seq, mesh = self._play(program, BC_MACHINE, 'G1 X20. Y0. Z5.')
        self.assertTrue(np.allclose(self._z_column(mesh), (0.0, 0.0, 1.0), atol=1e-6))
        trace = next(i for i in viewer.dynamic_trace_items if i.visible())
        part = self._part_matrix(trace)
        tool_axis = (np.sin(np.radians(30)) * np.cos(np.radians(90)),
                     np.sin(np.radians(30)) * np.sin(np.radians(90)), np.cos(np.radians(30)))
        self.assertTrue(np.allclose(part.T @ np.array([0.0, 0.0, 1.0]), tool_axis, atol=1e-6))

    def test_v262_bc_b_minus_90_tips_part_top_to_the_right(self):
        program = """M6 T6
G43.4 Z150. H6
G0 X0. Y0. B-90. C0.
G1 X10. Y0. Z5. F500
G1 X20. Y0. Z5.
M30
"""
        viewer, seq, mesh = self._play(program, BC_MACHINE, 'G1 X20. Y0. Z5.')
        trace = next(i for i in viewer.dynamic_trace_items if i.visible())
        part = self._part_matrix(trace)
        self.assertTrue(np.allclose(part @ np.array([0.0, 0.0, 1.0]), (1.0, 0.0, 0.0), atol=1e-6))   # 윗면이 +X(오른쪽)

    def test_v262_bc_g682_p1_i0_j90_k_minus_90_reads_as_b90_c_minus_90(self):
        """B→C 장비에서 G68.2 P1 X0 Y0 Z0 I0 J90 K-90 = B90 C-90 (공구 축 (0,-1,0)). 소재 윗면이 왼쪽(-X)으로 눕는다."""
        program = """M6 T6
G68.2 P1 X0. Y0. Z0. I0. J90. K-90.
G53.1
G43 Z50. H6
G00 X-20. Y0.
G01 Z-5. F500
G01 X20.
G69
M30
"""
        viewer, seq, mesh = self._play(program, BC_MACHINE, 'G01 X20.')
        pos = max(k for k in viewer._table_rot_keys if k <= seq)
        kind, a_deg, b_deg, c_deg = viewer.seq_to_table_rot[pos]
        self.assertEqual(kind, 'bc')
        self.assertAlmostEqual(b_deg, 90.0, places=4)
        self.assertAlmostEqual(c_deg, -90.0, places=4)
        trace = next(i for i in viewer.dynamic_trace_items if i.visible())
        part = self._part_matrix(trace)
        self.assertTrue(np.allclose(part.T @ np.array([0.0, 0.0, 1.0]), (0.0, -1.0, 0.0), atol=1e-6))

    def test_ac_tool_stays_vertical_and_table_tilts(self):
        program = """M6 T6
G43.4 Z150. H6
G0 X0. Y0. A-30. C0.
G1 X10. Y0. Z5. F500
G1 X20. Y0. Z5.
M30
"""
        viewer, seq, mesh = self._play(program, AC_MACHINE, 'G1 X20. Y0. Z5.')
        self.assertTrue(np.allclose(self._z_column(mesh), (0.0, 0.0, 1.0), atol=1e-6))
        trace = next(i for i in viewer.dynamic_trace_items if i.visible())
        part_y = np.array([trace.transform().row(r).y() for r in range(3)])
        self.assertAlmostEqual(abs(part_y[2]), np.sin(np.radians(30)), places=5)   # 테이블이 A만큼 기운다

    def test_off_or_not_playing_keeps_workpiece_fixed(self):
        program = """M6 T6
G43.4 Z150. H6
G0 X0. Y0. B30. C90.
G1 X10. Y0. Z5. F500
G1 X20. Y0. Z5.
M30
"""
        viewer, seq, mesh = self._play(program, BC_MACHINE, 'G1 X20. Y0. Z5.')
        viewer.table_rotation_on = False
        viewer.set_cursor_seq(seq)
        trace = next(i for i in viewer.dynamic_trace_items if i.visible())
        self.assertTrue(trace.transform().isIdentity())
        axis = np.array(viewer.line_axis_map[viewer.seq_to_line[seq]])
        self.assertTrue(np.allclose(self._z_column(mesh), axis, atol=1e-6))        # 공작물 고정 — 공구가 기운 방향 그대로
        viewer.table_rotation_on = True
        viewer.pg_match_mode = False
        viewer.set_cursor_seq(seq)
        self.assertTrue(trace.transform().isIdentity())

    def _g682_program(self, i_value):
        return """M6 T6
A-90. C0.
G68.2 X0. Y0. Z0. I%s J-90. K0.
G53.1
G43 Z50. H6
G00 X-20. Y0.
G01 Z-5. F500
G01 X20.
G69
M30
""" % i_value

    def test_v261_g682_j_minus_90_comes_forward_in_both_cases_and_tool_stays_consistent(self):
        """G68.2 I0 J-90 K0 = A-90 C0(소재가 바로 앞으로), I180 J-90 K0 = A-90 C180(테이블 회전 후 앞으로).
        어느 쪽이든 공구 축이 소재 쪽에서 정확히 수직으로 와야 한다(공구 모양·진입 방향·가공면이 같은 방향)."""
        top = np.array([0.0, 0.0, 1.0])
        for i_value, expected_c in (('0.', 0.0), ('180.', 180.0)):
            program = self._g682_program(i_value)
            viewer, seq, mesh = self._play(program, AC_MACHINE, 'G01 X20.')
            pos = max(k for k in viewer._table_rot_keys if k <= seq)
            kind, a_deg, b_deg, c_deg = viewer.seq_to_table_rot[pos]
            self.assertEqual(kind, 'ac')
            self.assertAlmostEqual(a_deg, -90.0, places=4, msg=i_value)       # 장비 A 범위(-120~+30) 안의 해
            self.assertAlmostEqual(((c_deg - expected_c + 180.0) % 360.0) - 180.0, 0.0, places=4, msg=i_value)
            part = viewer._table_rotation_matrices(seq)[0]
            self.assertAlmostEqual((part @ top)[1], -1.0, places=6, msg=i_value)   # 윗면이 앞(-Y)으로
            tool_axis = np.array(viewer.line_axis_map[viewer.seq_to_line[seq]])
            self.assertTrue(np.allclose(part @ tool_axis, top, atol=1e-6), i_value)   # 공구 축 = 수직
            # 진입 방향 화살표(공구 축 쪽)도 같은 수직선 위에 있다
            self.assertTrue(np.allclose(self._z_column(mesh), top, atol=1e-6))

    def test_v260_table_turns_slowly_during_playback_and_snaps_otherwise(self):
        program = """M6 T6
G43.4 Z150. H6
G0 X0. Y0. A-30. C0.
G1 X10. Y0. Z5. F500
G1 X20. Y0. Z5.
M30
"""
        viewer, seq, _mesh = self._play(program, AC_MACHINE, 'G43.4 Z150. H6')
        lines = program.splitlines()
        later = viewer.line_to_seq[lines.index('G1 X20. Y0. Z5.')]
        self.assertIsNotNone(viewer._table_disp)
        viewer.table_anim_speed = 100                      # 재생 중(x1)
        viewer.set_cursor_seq(later)
        goal = viewer._table_goal
        self.assertNotEqual(goal[1], 0.0)
        self.assertNotAlmostEqual(viewer._table_disp[1], goal[1], places=3)      # 바로 가지 않고 따라간다
        self.assertTrue(viewer._table_anim_timer.isActive())
        # v2.6.7: 회전은 배속과 상관없이 rotary_speed(°/초) 일정 속도, 모든 축이 동시에 끝난다
        biggest = max(abs(d) for d in viewer._table_anim_delta)
        self.assertAlmostEqual(viewer._table_anim_duration, biggest / viewer.rotary_speed, places=6)
        self.assertTrue(viewer.table_anim_active())
        viewer._table_anim_clock = time.monotonic() - 0.1
        viewer._table_anim_step()
        done = [abs(viewer._table_disp[i] - viewer._table_anim_start[i]) / abs(viewer._table_anim_delta[i - 1])
                for i in (1, 2, 3) if abs(viewer._table_anim_delta[i - 1]) > 0.05]
        self.assertTrue(all(abs(f - done[0]) < 1e-6 for f in done))       # 축마다 같은 비율로 진행
        for _ in range(3000):
            viewer._table_anim_clock = time.monotonic() - 0.2
            viewer._table_anim_step()
        self.assertEqual(viewer._table_disp, goal)
        self.assertFalse(viewer._table_anim_timer.isActive())
        # 방향키·클릭 이동(table_anim_speed 없음)은 바로 맞춘다.
        viewer.table_anim_speed = None
        viewer.set_cursor_seq(seq)
        self.assertEqual(viewer._table_disp, viewer._table_goal)

    def test_v260_trail_window_keeps_only_the_last_blocks(self):
        viewer = load_viewer(self, PROGRAM, MILLING)
        nodes = [{'valid': True, 'type': 'G01', 'pt': (float(i), 0.0, 0.0), 'seq': i} for i in range(10)]
        full = viewer._render_segment_buckets(nodes, 9)['CUT']
        cut = viewer._render_segment_buckets(nodes, 9, 5)['CUT']
        self.assertEqual(len(full), 18)
        self.assertEqual(len(cut), 8)                      # 블록 5~9의 선분 4개
        self.assertEqual(cut[0], (5.0, 0.0, 0.0))
        viewer.pg_match_mode = True
        viewer.trail_hide_on = True
        viewer.trail_blocks = 200
        self.assertEqual(viewer._trail_seq_from(500), 301)
        self.assertEqual(viewer._trail_seq_from(50), 0)
        viewer.trail_hide_on = False
        self.assertIsNone(viewer._trail_seq_from(500))

    def test_v260_trail_blocks_are_clamped_to_100_500_in_steps_of_50(self):
        import nc_viewer_widget as module
        self.assertEqual(module.clamp_trail_blocks(0), 100)
        self.assertEqual(module.clamp_trail_blocks(999), 500)
        self.assertEqual(module.clamp_trail_blocks('x'), 200)
        self.assertEqual(module.clamp_trail_blocks(120), 100)
        self.assertEqual(module.clamp_trail_blocks(130), 150)
        self.assertEqual(module.clamp_trail_blocks(350), 350)

    def test_v260_axis_origin_turns_with_the_table(self):
        program = """M6 T6
G43.4 Z150. H6
G0 X0. Y0. A-30. C0.
G1 X10. Y0. Z5. F500
G1 X20. Y0. Z5.
M30
"""
        viewer, seq, _mesh = self._play(program, AC_MACHINE, 'G1 X20. Y0. Z5.')
        shaft = viewer._axis_items[0]
        self.assertFalse(shaft.transform().isIdentity())
        viewer.table_rotation_on = False
        viewer.set_cursor_seq(seq)
        self.assertTrue(shaft.transform().isIdentity())


@unittest.skipIf(IMPORT_ERROR is not None, 'viewer dependencies are not available')
class Sim3DViewerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def _apply(self, viewer, spec, res=1.0):
        viewer.apply_stock_spec(spec, res, True)
        self.assertTrue(viewer.sim_wait(120000))
        return viewer.sim_stock

    def test_plain_three_axis_program_keeps_the_zmap_engine(self):
        viewer = load_viewer(self, PROGRAM, MILLING)
        self.assertEqual(viewer.sim_engine, 'zmap')
        stock = self._apply(viewer, make_spec(), 0.5)
        self.assertFalse(stock.is_voxel)

    def test_tilted_plane_program_is_cut_by_the_3d_engine(self):
        """G68.2 J-90: 공구 축이 월드 +Y — 로컬 Z=-5 는 월드 Y=-5 이므로 Y ≥ -5 쪽 소재가 파인다."""
        program = """M6 T1
A-90. C0.
G68.2 X0. Y0. Z0. I0. J-90. K0.
G53.1
G43 Z50. H1
G00 X-20. Y0.
G01 Z-5. F500
G01 X20.
G69
M30
"""
        viewer = load_viewer(self, program, AC_MACHINE)
        self.assertEqual(viewer.sim_engine, '3d')
        self.assertGreater(int(viewer.sim_seg['tilt'].sum()), 0)
        self.assertIn('3D 소재 방식', viewer.sim_status_text)
        spec = nc_sim.StockSpec({'T': 40.0, 'W': 40.0, 'L': 60.0}, {'T': 'Z', 'W': 'Y', 'L': 'X'},
                                reference={'Z': 'center'})
        stock = self._apply(viewer, spec)
        self.assertTrue(stock.is_voxel)
        self.assertTrue(stock.any_cut())
        gx = stock.x0 + (np.arange(stock.nx) + 0.5) * stock.step[0]
        gy = stock.y0 + (np.arange(stock.ny) + 0.5) * stock.step[1]
        gz = stock.z0 + (np.arange(stock.nz) + 0.5) * stock.step[2]

        def removed_at(x, y, z):
            i = int(np.argmin(np.abs(gx - x)))
            j = int(np.argmin(np.abs(gy - y)))
            k = int(np.argmin(np.abs(gz - z)))
            return stock.occ[i, j, k] == 0

        self.assertTrue(removed_at(0.0, 5.0, 0.0))        # 공구 몸통(팁 Y=-5 에서 +Y 방향) 안
        self.assertTrue(removed_at(10.0, 10.0, 0.0))
        self.assertFalse(removed_at(0.0, -10.0, 0.0))     # 팁보다 -Y 쪽은 그대로
        self.assertFalse(removed_at(0.0, 5.0, 12.0))      # 반경(3) 밖은 그대로

    def test_g43_4_program_from_real_bc_file_is_cut_along_the_vector(self):
        text = open(os.path.join(DATA_DIR, 'O3210_excerpt.nc'), encoding='utf-8').read()
        viewer = load_viewer(self, text, BC_MACHINE, SHAPES_T6)
        self.assertEqual(viewer.sim_engine, '3d')
        spec = nc_sim.StockSpec({'T': 50.0, 'W': 80.0, 'L': 80.0}, {'T': 'Z', 'W': 'Y', 'L': 'X'},
                                reference={'X': 'center', 'Y': 'center', 'Z': 'bottom'},
                                offset={'X': -140.0, 'Y': 10.0, 'Z': -5.0})
        stock = self._apply(viewer, spec)
        self.assertTrue(stock.is_voxel)
        self.assertTrue(stock.any_cut())
        self.assertEqual(viewer.sim_diagnosis(), '')
        self.assertGreater(stock.removed_fraction(), 0.0005)

    def test_3d_engine_seek_equals_fresh_computation(self):
        program = """M6 T1
A-90. C0.
G68.2 X0. Y0. Z0. I0. J-90. K0.
G53.1
G43 Z50. H1
G00 X-20. Y0.
G01 Z-5. F500
G01 X20.
G01 Y3.
G01 X-20.
G01 Y6.
G01 X20.
G69
M6 T2
G68.2 X0. Y0. Z0. I30. J-60. K0.
G53.1
G43 Z50. H2
G01 X-10. Y0. Z-2.
G01 X10.
G69
M30
"""
        spec = nc_sim.StockSpec({'T': 40.0, 'W': 40.0, 'L': 60.0}, {'T': 'Z', 'W': 'Y', 'L': 'X'},
                                reference={'Z': 'center'})
        viewer = load_viewer(self, program, AC_MACHINE)
        self._apply(viewer, spec)
        seqs = np.unique(viewer.sim_seg['seq1'])
        rng = np.random.default_rng(2)
        for target in rng.choice(seqs, size=6):
            viewer._sim_sync = True
            viewer._sim_advance_to_seq(int(target))
            self.assertTrue(viewer.sim_wait())
            got = viewer.sim_stock.occ.copy()
            fresh = load_viewer(self, program, AC_MACHINE)
            self._apply(fresh, spec)
            fresh._sim_sync = True
            fresh._sim_advance_to_seq(int(target))
            self.assertTrue(fresh.sim_wait())
            self.assertTrue(np.array_equal(got, fresh.sim_stock.occ), 'seq %d' % target)

    def test_3d_engine_snapshots_and_display_mesh(self):
        text = open(os.path.join(DATA_DIR, 'O3210_excerpt.nc'), encoding='utf-8').read()
        viewer = load_viewer(self, text, BC_MACHINE, SHAPES_T6)
        spec = nc_sim.StockSpec({'T': 50.0, 'W': 80.0, 'L': 80.0}, {'T': 'Z', 'W': 'Y', 'L': 'X'},
                                reference={'X': 'center', 'Y': 'center', 'Z': 'bottom'},
                                offset={'X': -140.0, 'Y': 10.0, 'Z': -5.0})
        self._apply(viewer, spec)
        viewer._sim_do_mesh_refresh()
        self.assertIsNotNone(viewer.sim_mesh_item)
        self.assertIsNone(viewer.sim_mesh_item.opts['shader'])
        self.assertGreater(len(viewer.sim_edge_item.pos), 24)
        for mode in ('solid', 'depth', 'tool'):
            viewer.set_sim_color_mode(mode)
        for value in viewer._sim_snapshots.values():
            self.assertIsInstance(value[0][0], bytes)                 # 압축된 스냅샷

    def test_snapshots_are_taken_at_each_process_even_when_moves_precede_g43(self):
        """M6 뒤 G43 이전 이동이 끼어 있어도(실제 프로그램 형태) 공정마다 스냅샷이 잡힌다."""
        program = """M6 T1
G00 X0. Y0.
G43 H1 Z10.
G01 Z-1. F100
G01 X10.
M6 T2
G00 X0. Y0.
G43 H2 Z10.
G01 Z-1. F100
G01 X10.
M30
"""
        viewer = load_viewer(self, program, MILLING)
        self._apply(viewer, make_spec(), 0.5)
        self.assertEqual(len(viewer._sim_snap_positions), 2)
        self.assertEqual(len(viewer._sim_snapshots), 2)

    def test_3d_diagnosis_when_stock_is_far_from_the_toolpath(self):
        program = """M6 T1
A-90. C0.
G68.2 X0. Y0. Z0. I0. J-90. K0.
G53.1
G43 Z50. H1
G01 X-20. Y0. Z-5. F500
G01 X20.
G69
M30
"""
        viewer = load_viewer(self, program, AC_MACHINE)
        spec = nc_sim.StockSpec({'T': 20.0, 'W': 20.0, 'L': 20.0}, {'T': 'Z', 'W': 'Y', 'L': 'X'},
                                offset={'X': 900.0})
        stock = self._apply(viewer, spec)
        self.assertFalse(stock.any_cut())
        self.assertIn('겹치지 않습니다', viewer.sim_diagnosis())


def nc_sim_job_for(viewer, generation):
    """테스트용: 현재 상태에서 한 번 더 도는 작업(세대만 지정)."""
    from nc_viewer_widget import _SimJob
    return _SimJob(generation, viewer.sim_stock.clone(), viewer.sim_seg, viewer._sim_tools,
                   0, len(viewer.sim_seg['seq1']), viewer._sim_snap_positions, set(),
                   viewer.sim_last_seq, viewer._sim_bridge)


if __name__ == '__main__':
    unittest.main()
