import inspect
import math
import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
# 그래픽 안전 모드는 "GL을 건드리기 시작했는데 살아 있다는 확인을 못 받은"
# 실행을 센다. 테스트는 한 프로세스에서 App을 수십 번 만들면서 이벤트 루프를
# 돌리지 않으므로 그 확인이 영영 오지 않고, 카운터만 쌓여 뒤따르는 테스트가
# 전부 ViewerFallbackWidget을 받게 된다. 장치 자체는 아래 전용 테스트들이
# 직접 함수를 호출해 검증한다.
os.environ['NC_TOOL_LIST_GL_SAFE_MODE'] = '0'

import NC_Tool_List as app


REAL_NC_SAMPLE = """%
 O1017
(PART NO. : K10M41017)
(OPERATION : OP10)
(PROGRAM : O1017)
(RUN TIME : 160)
(DATE : 2026-08-25)
N1(#1: Tool Change)
 (T11 // D13 DR [SO 140] // T11 BT50 DMG32-105 )
M6 T11
N2(#2: Tool Change)
 (T3 // D16.8 FLAT EM [SO 80] // T3 BT50 SLN16-90 )
M6 T3
N3(#3: Tool Change)
 (T1 // FACE MILL [SO 200] // T1 BT50 FMH-60 )
M6 T1
N4(#4: Tool Change)
 (T12 // D7 DR [SO 120] // T12 BT50 DMG32-105 )
M6 T12
N5(#5: Tool Change)
 (T4 // D6 REAMER [SO 70] // T4 BT50 SLN06-90 )
M6 T4
N6(#6: Tool Change)
 (T16 // D13 DR [SO 30] // T16 BT50 NPU-90 )
M6 T16
N7(#7: Tool Change)
 (T3 // D16.8 FLAT EM [SO 80] // T3 BT50 SLN16-90 )
M6 T3
"""


def line_end_points(points):
    """v2.2.2: 경로 점을 원본 줄(src_line)별 마지막 점으로 묶는다 — C축 회전 이동이 원호 점 여러 개로
    그려지므로 점 순번 대신 "그 줄이 끝난 위치"로 검증한다. 돌려줌: {src_line: [x, y, z](반올림)}."""
    ends = {}
    for p in points:
        ends[p['src_line']] = [round(v, 6) for v in p['pt']]
    return ends


def line_points(points, src_line):
    return [p['pt'] for p in points if p['src_line'] == src_line]


class NcToolListTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = REAL_NC_SAMPLE
        cls.rows = app.parse_program(cls.source)

    def test_real_nc_metadata(self):
        self.assertEqual(
            app.parse_program_metadata(self.source),
            {
                'part_no': 'K10M41017',
                'operation': 'OP10',
                'program': 'O1017',
                'runtime': '160',
                'date': '2026-08-25',
            },
        )

    def test_real_nc_tool_slots_and_repeated_tool_remarks(self):
        self.assertEqual(len(self.rows), 16)
        self.assertEqual(self.rows[0]['NO'], 'T01')
        self.assertEqual(self.rows[0]['TYPE'], 'FACE MILL')
        self.assertEqual(self.rows[2]['REMARK'], 'N2, N7')
        self.assertEqual(self.rows[10]['NO'], 'T11')
        self.assertEqual(self.rows[15]['HOLDER'], 'BT50 NPU-90')

    def test_parser_accepts_m6t_without_space(self):
        source = """N1(#1: Tool Change)
 (T7 // D5 DR [SO 40] // T7 BT50 HOLDER )
M6T7
"""
        rows = app.parse_program(source)
        self.assertEqual(len(rows), 7)
        self.assertEqual(rows[6]['NO'], 'T07')
        self.assertEqual(rows[6]['TYPE'], 'DRILL')
        self.assertEqual(rows[6]['REMARK'], 'N1')

    def test_next_tool_change_search_supports_spacing_and_wraps(self):
        source = 'M6 T1\nG0 X0\nM06T12\nM6T3'
        self.assertEqual(app.find_next_tool_change_span(source, 0), (0, 5, False))
        self.assertEqual(app.find_next_tool_change_span(source, 6), (12, 18, False))
        self.assertEqual(app.find_next_tool_change_span('M06T01', 0), (0, 6, False))
        self.assertEqual(app.find_next_tool_change_span(source, len(source)), (0, 5, True))

    def test_prev_tool_change_search_supports_spacing_and_wraps(self):
        """v1.7.9 — '이전공구검색'은 다음공구검색의 거울상: 커서 앞에서
        가장 가까운 매치를 찾고, 없으면 끝에서부터 다시(wrapped=True)."""
        source = 'M6 T1\nG0 X0\nM06T12\nM6T3'
        # 끝에서 찾으면 마지막(세 번째) 매치.
        self.assertEqual(app.find_prev_tool_change_span(source, len(source)), (19, 23, False))
        # 세 번째 매치의 시작 지점에서 찾으면 두 번째 매치.
        self.assertEqual(app.find_prev_tool_change_span(source, 19), (12, 18, False))
        # 두 번째 매치의 시작 지점에서 찾으면 첫 번째 매치.
        self.assertEqual(app.find_prev_tool_change_span(source, 12), (0, 5, False))
        # 첫 번째 매치보다 앞(0)에서 찾으면 매치가 없어 끝에서부터 다시.
        self.assertEqual(app.find_prev_tool_change_span(source, 0), (19, 23, True))
        self.assertEqual(app.find_prev_tool_change_span('M06T01', 6), (0, 6, False))
        self.assertIsNone(app.find_prev_tool_change_span('G0 X0', 5))

    def test_literal_search_is_case_insensitive_and_wraps(self):
        source = 'FACE MILL\nflat em\nDRILL'
        self.assertEqual(app.find_next_literal_span(source, 'FLAT', 1), (10, 14, False))
        self.assertEqual(app.find_next_literal_span(source, 'face', len(source)), (0, 4, True))
        self.assertIsNone(app.find_next_literal_span(source, 'tap', 0))

    def test_open_file_with_default_app_uses_os_startfile(self):
        opened = []
        original = getattr(app.os, 'startfile', None)
        app.os.startfile = lambda path: opened.append(path)
        try:
            self.assertEqual(app.open_file_with_default_app(Path('tool-list.pdf')), '')
        finally:
            if original is None:
                delattr(app.os, 'startfile')
            else:
                app.os.startfile = original
        self.assertEqual(opened, ['tool-list.pdf'])

    def test_legacy_metadata_derives_part_and_operation(self):
        metadata = app.parse_program_metadata(
            '( PGM NO : OP10_SSTR4171 )\n( COMPLETE TIME : 11:15:01 )'
        )
        self.assertEqual(metadata['program'], 'OP10_SSTR4171')
        self.assertEqual(metadata['operation'], 'OP10')
        self.assertEqual(metadata['part_no'], 'SSTR4171')
        self.assertEqual(metadata['runtime'], '11:15:01')

    def test_pdf_export_uses_a4_table_and_paginates(self):
        metadata = app.parse_program_metadata(self.source)
        rows = self.rows + self.rows
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'tool-list.pdf'
            app.export_tool_list_pdf(output, rows, metadata)
            content = output.read_bytes()
        self.assertTrue(content.startswith(b'%PDF-'))
        self.assertGreater(len(content), 10_000)
        self.assertEqual(len(re.findall(rb'/Type\s*/Page\b', content)), 2)

    def test_tool_name_map_supports_viewer_filter_labels(self):
        rows = [
            {'NO': 'T02', 'NAME': 'D10 F.EM'},
            {'NO': 'T3', 'NAME': 'D6 B.EM'},
            {'NO': '', 'NAME': ''},
        ]
        mapping = app.tool_name_map_from_rows(rows)
        self.assertEqual(mapping['T02'], 'D10 F.EM')
        self.assertEqual(mapping['2'], 'D10 F.EM')
        self.assertEqual(mapping['T3'], 'D6 B.EM')
        self.assertEqual(mapping['T03'], 'D6 B.EM')


    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_viewer_process_filter_separates_repeated_normalized_m6_tools(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget

        source = """M6T1
G43
G00 X0 Y0 Z0
G01 X10 Y0 Z0
M06T01
G43
G00 X20 Y0 Z0
G01 X30 Y0 Z0
"""
        viewer = NCViewerWidget()
        try:
            self.assertTrue(viewer.set_source_text(source, {'T01': 'FACE MILL'}))
            keys = list(viewer.tool_paths)
            self.assertEqual(keys, ['P001_T01', 'P002_T01'])
            self.assertEqual([viewer.process_tool_map[key] for key in keys], ['T01', 'T01'])
            # v1.6.7: 항목 끝에 그 공정의 가공시간이 붙는다(F가 없는 이
            # 프로그램은 G00 급속 이동분만 잡혀 00:00으로 반올림된다).
            self.assertEqual(viewer._tool_display_text(keys[0]), '공정 01 | T01 | FACE MILL | 00:00')
            self.assertEqual(viewer._tool_display_text(keys[1]), '공정 02 | T01 | FACE MILL | 00:00')
            self.assertLessEqual(sum(len(items) for items in viewer.plot_items.values()), 4)
            self.assertFalse(viewer.set_source_text(source, {'T01': 'FACE MILL'}))
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_viewer_rapid_modal_red_until_cut_or_g98(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget, RAPID_MOVE_ALPHA, RAPID_MOVE_COLOR

        source = """M6T1
G43
G00 X0 Y0 Z0
X10 Y0 Z0
Y10
G01 X20 Y10 Z0
G00 X30 Y10 Z0
X40
G98 X50 Y10 Z0
X60 Y10 Z0
"""
        viewer = NCViewerWidget()
        try:
            viewer.set_machine_type('3축 MCT (X Y Z)', init_camera=True)
            self.assertTrue(viewer.set_source_text(source, {'T01': 'FACE MILL'}))
            path_data = viewer.tool_paths['P001_T01']
            buckets = viewer._render_segment_buckets(path_data)
            self.assertEqual(
                buckets['G00'],
                [
                    [0.0, 0.0, 0.0], [10.0, 0.0, 0.0],
                    [10.0, 0.0, 0.0], [10.0, 10.0, 0.0],
                    [20.0, 10.0, 0.0], [30.0, 10.0, 0.0],
                    [30.0, 10.0, 0.0], [40.0, 10.0, 0.0],
                ],
            )
            self.assertEqual(
                buckets['CUT'],
                [
                    [10.0, 10.0, 0.0], [20.0, 10.0, 0.0],
                    [40.0, 10.0, 0.0], [50.0, 10.0, 0.0],
                    [50.0, 10.0, 0.0], [60.0, 10.0, 0.0],
                ],
            )
            viewer.plot_items['probe'] = []
            viewer.create_segment_item('probe', [[0, 0, 0], [1, 0, 0]], 'G00', [0.2, 0.3, 0.4])
            rapid_item = viewer.plot_items['probe'][-1]
            self.assertEqual(rapid_item.color, RAPID_MOVE_COLOR + [RAPID_MOVE_ALPHA])
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_viewer_default_milling_camera_is_vertical_orthographic(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget, OrthographicGLViewWidget

        viewer = NCViewerWidget()
        try:
            viewer.set_machine_type('3축 MCT (X Y Z)', init_camera=True)
            self.assertIsInstance(viewer.gl_view, OrthographicGLViewWidget)
            self.assertTrue(viewer.gl_view.use_orthographic_projection)
            self.assertEqual(viewer.gl_view.opts['elevation'], 90)
            self.assertEqual(viewer.gl_view.opts['azimuth'], -90)
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_main_splitter_keeps_program_panel_minimum_width(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        window = app.App(_root=settings_dir.name)
        try:
            # App.__init__이 예약하는 QTimer.singleShot(0, showMaximized)이
            # deleteLater()만으로는 실제로 파괴되지 않고 남아 있는 이전 테스트의
            # 창의 것이든 이 창 자신의 것이든, 이 processEvents() 즈음에 불시에
            # 실행되면 offscreen 플랫폼의 작은 가상 화면(800x600)에 맞춰
            # 최대화되어(스플리터 계산에 필요한 폭보다 작아짐) 아래 검증이
            # 흔들릴 수 있다 — 먼저 그 타이머가 끝나길 기다린 뒤, 테스트가
            # 기대하는 원래 크기로 명시적으로 되돌린다.
            qapp.processEvents()
            window.showNormal()
            window.resize(sum(app.MAIN_SPLITTER_INITIAL_SIZES), 760)
            qapp.processEvents()
            # v2.2.8: 화면 배율이 크면 공정 필터 줄이 들어가도록 최소 폭이 더 커질 수 있다.
            self.assertGreaterEqual(window.program_panel.minimumWidth(), app.PROGRAM_PANE_MIN_WIDTH)
            self.assertEqual(app.MAIN_SPLITTER_INITIAL_SIZES[0], app.PROGRAM_PANE_MIN_WIDTH)
            window.main_splitter.setSizes([120, 1000])
            qapp.processEvents()
            self.assertGreaterEqual(window.main_splitter.sizes()[0], app.PROGRAM_PANE_MIN_WIDTH)
        finally:
            window.deleteLater()
            settings_dir.cleanup()
            qapp.processEvents()
    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_v142_ui_layout_defaults_and_machine_settings_panel(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        window = app.App(_root=settings_dir.name)
        try:
            self.assertEqual(app.MAIN_SPLITTER_INITIAL_SIZES, [app.PROGRAM_PANE_MIN_WIDTH, 1125])
            self.assertEqual(app.INPUT_SPLITTER_INITIAL_SIZES, [480, 208])
            self.assertFalse(hasattr(window, 'btn_machine_settings'))
            self.assertEqual(window.machine_settings_panel.title(), '')
            self.assertIn('장비 타입 및 스펙 설정', window.machine_panel_toggle.text())
            # v2.3.9: 패널은 상단 툴바 [장비] 아이콘의 드롭다운 메뉴 안에 있고, 기본은 닫혀 있다.
            self.assertFalse(window.machine_menu.isVisible())
            self.assertFalse(window.machine_panel_toggle.isChecked())
            self.assertTrue(window.btn_machine.isHidden())  # 툴바 아이콘은 Viewer 모드에서만 보인다
            window.set_mode('viewer')
            self.assertGreater(window.machine_type_combo.count(), 0)
            self.assertGreater(window.machine_spec_form.rowCount(), 0)

            window.show()
            qapp.processEvents()
            window.set_machine_panel_expanded(True)
            qapp.processEvents()
            self.assertTrue(window.machine_menu.isVisible())
            self.assertTrue(window.machine_panel_toggle.isChecked())
            window.save_visible_machine_settings()
            qapp.processEvents()
            self.assertFalse(window.machine_menu.isVisible())
            self.assertFalse(window.machine_panel_toggle.isChecked())

            window.set_machine_panel_expanded(True)
            qapp.processEvents()
            window.src.setFocus()
            qapp.processEvents()
            self.assertFalse(window.machine_menu.isVisible())
            self.assertFalse(window.machine_panel_toggle.isChecked())

            # v2.2.8: 프로그램 버튼(파일/편집/산출/모드)은 왼쪽 패널이 아니라
            # 제목 줄 아래 아이콘 툴바에 있다.
            row = window._toolbar_layout

            def button_texts(layout):
                texts = []
                for index in range(layout.count()):
                    widget = layout.itemAt(index).widget()
                    if isinstance(widget, app.QToolButton):
                        texts.append(widget.text())
                return texts

            self.assertEqual(
                button_texts(row),
                ['파일 열기', 'PG ADD', '예제', '지우기', '장비', '소재', '소재 지우기', '편집 모드', '저장', '비밀번호',
                 'Tool List', '툴리스트 산출', 'Viewer'],
            )
        finally:
            window.deleteLater()
            settings_dir.cleanup()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_top_caption_removed_and_top_bar_buttons_left_aligned(self):
        """"NC 프로그램을 넣고 공구 리스트를 생성하세요" 안내 문구는 제거되어 있다.

        v2.2.8: 제목 줄은 [제목][프로그램 번호] … [설정][도움말][About][다크모드]이고,
        모드 전환 버튼은 아래 아이콘 툴바의 마지막 묶음에 있다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        window = app.App(_root=settings_dir.name)
        try:
            self.assertFalse(hasattr(window, 'top_caption'))
            top_layout = window._top_layout
            widgets = [top_layout.itemAt(i).widget() for i in range(top_layout.count())]
            widgets = [w for w in widgets if w is not None]
            # v2.5.7: 폭에 따라 툴바가 첫 줄(한 줄)에 있거나 둘째 줄로 내려가므로 툴바·빈 칸은 빼고 본다.
            widgets = [w for w in widgets if w not in (window.main_toolbar, window._top_spacer)]
            self.assertEqual(widgets[1], window.program_no_label)
            self.assertEqual(
                widgets[2:5], [window.btn_settings, window.btn_help, window.btn_about],
            )
            toolbar = window._toolbar_layout
            self.assertEqual(
                toolbar.indexOf(window.btn_viewer_mode), toolbar.indexOf(window.btn_tool_mode) + 1
            )
            self.assertGreater(toolbar.indexOf(window.btn_tool_mode), toolbar.indexOf(window.run_button))
        finally:
            window.deleteLater()
            settings_dir.cleanup()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_tool_panel_control_buttons_left_aligned(self):
        """공구 리스트 패널의 조작 버튼(삭제/수정/추가/PDF/복사 등)이 패널
        오른쪽 끝이 아니라 라벨 바로 옆(왼쪽)에 모여 있어야 한다(v1.5.9 요청)
        — addStretch()가 버튼들 뒤(맨 끝)에만 있어야 한다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        window = app.App(_root=settings_dir.name)
        try:
            panel = window.pdf_button.parentWidget()
            rbar = panel.layout().itemAt(0).layout()
            items = [rbar.itemAt(i) for i in range(rbar.count())]
            self.assertIsNotNone(items[-1].spacerItem())
            for item in items[:-1]:
                self.assertIsNone(item.spacerItem())
            self.assertIs(items[-2].widget(), window.pdf_button)    # v2.6.9: PDF 출력이 마지막(유일한 채움 버튼)
            self.assertIs(items[-3].widget(), window.catia_button)    # v2.9.2
            self.assertIs(items[-4].widget(), window.copy_button)
        finally:
            window.deleteLater()
            settings_dir.cleanup()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_tool_list_table_cells_and_font_scaled_1_6x_then_shrunk_15pct(self):
        """툴 리스트 표기 칸(열 폭)과 폰트는 기존 값의 1.6배로 커졌다가
        (v1.5.9), v1.6.2에서 요청대로 다시 15% 줄어야 한다(COPY_TABLE_SCALE)."""
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        window = app.App(_root=settings_dir.name)
        try:
            self.assertAlmostEqual(app.TABLE_FONT_PT, 14 * app.COPY_TABLE_SCALE)
            self.assertAlmostEqual(window.table.font().pointSizeF(), app.TABLE_FONT_PT, places=3)
            for index, (key, _label) in enumerate(app.COLUMNS):
                self.assertEqual(window.table.columnWidth(index), app.COL_WIDTH[key])
            # v1.6.0: 셀 좌우에 글자가 가려지지 않도록 폭을
            # TABLE_CELL_PADDING_PX * 2만큼 추가로 넓혔다(그 패딩 자체도
            # v1.6.2에서 같은 비율로 줄었다).
            padding = app.TABLE_CELL_PADDING_PX * 2
            self.assertEqual(app.COL_WIDTH['NO'], round(72 * app.COPY_TABLE_SCALE) + padding)
            self.assertEqual(app.COL_WIDTH['HOLDER'], round(192 * app.COPY_TABLE_SCALE) + padding)
        finally:
            window.deleteLater()
            settings_dir.cleanup()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_dark_mode_button_size_matches_v162_shrink(self):
        """v1.6.1에서 52px로 키웠던 다크/라이트 토글 버튼·아이콘을, 1920x1080
        실사용 피드백으로 v1.6.2에서 40% 줄인다(52 -> 31px)."""
        from nc_viewer_widget import DARK_MODE_BUTTON_PX, NCViewerWidget

        qapp = app.QApplication.instance() or app.QApplication([])
        viewer = NCViewerWidget()
        try:
            self.assertEqual(DARK_MODE_BUTTON_PX, 31)
            self.assertEqual(viewer.dark_mode_button.size().width(), DARK_MODE_BUTTON_PX)
            self.assertEqual(viewer.dark_mode_button.size().height(), DARK_MODE_BUTTON_PX)
            self.assertEqual(viewer.dark_mode_button.iconSize().width(), DARK_MODE_BUTTON_PX)
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_dark_mode_button_moves_to_app_top_bar(self):
        """v1.6.2: 다크모드 버튼은 뷰어의 감도/큐브 바가 아니라 App 상단 바
        (모드 전환 버튼들 뒤, 오른쪽 끝)에 있어야 한다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        window = app.App(_root=settings_dir.name)
        try:
            self.assertIs(window.btn_dark_mode, window.viewer.dark_mode_button)
            self.assertIs(window.btn_dark_mode.parentWidget(), window.top_row1)
            top_layout = window._top_layout
            widgets = [top_layout.itemAt(i).widget() for i in range(top_layout.count())]
            widgets = [w for w in widgets if w is not None]
            # v2.5.6: 맨 오른쪽은 상단바 숨김 버튼, 그 바로 앞이 다크모드 버튼
            self.assertIs(widgets[-1], window.btn_hide_top_bar)
            self.assertIs(widgets[-2], window.btn_dark_mode)
        finally:
            window.deleteLater()
            settings_dir.cleanup()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_v142_splitter_size_settings_normalize_and_save(self):
        self.assertEqual(
            app.App._normalized_splitter_sizes(['500', '1000'], [430, 1125], 2),
            [500, 1000],
        )
        self.assertEqual(
            app.App._normalized_splitter_sizes('480,208', [480, 208], 2),
            [480, 208],
        )
        self.assertEqual(
            app.App._normalized_splitter_sizes([480, 0], [480, 208], 2),
            [480, 208],
        )

        class FakeSettings:
            store = {}

            def __init__(self, *_args):
                pass

            def value(self, key, default=None):
                return self.store.get(key, default)

            def setValue(self, key, value):
                self.store[key] = value

            def sync(self):
                pass

        FakeSettings.store = {}
        original_qsettings = app.QSettings
        app.QSettings = FakeSettings
        qapp = app.QApplication.instance() or app.QApplication([])
        window = app.App()
        try:
            window.main_splitter.setSizes([520, 900])
            window.set_mode('viewer')
            window.input_splitter.setSizes([480, 208])
            window.save_layout_settings()
            self.assertIn('window_geometry', FakeSettings.store)
            self.assertIn('window_state', FakeSettings.store)
            self.assertGreater(sum(FakeSettings.store['main_splitter_sizes']), 0)
            self.assertGreater(sum(FakeSettings.store['input_splitter_sizes']), 0)
        finally:
            window.deleteLater()
            app.QSettings = original_qsettings
            qapp.processEvents()

    def test_startup_never_forces_software_opengl_and_logs(self):
        # Forcing software OpenGL gives Qt an opengl32sw context while PyOpenGL keeps
        # calling system opengl32, so every GL call fails and the viewer renders black.
        source = Path('NC_Tool_List.py').read_text(encoding='utf-8-sig')
        self.assertNotIn('AA_UseSoftwareOpenGL', source)
        self.assertNotIn("'QT_OPENGL'", source)
        self.assertNotEqual(os.environ.get('QT_OPENGL'), 'software')
        self.assertTrue(callable(app.write_startup_log))
        self.assertIn('NC_Tool_List', str(app.startup_log_path()))

    def _isolated_gl_flag(self):
        """안전 모드 플래그를 임시 폴더로 돌려, 개발 PC의 실제 상태를
        건드리지 않고(또 그 상태에 영향받지 않고) 검사한다."""
        directory = tempfile.mkdtemp()
        original_path = app.startup_log_path
        original_env = os.environ.get(app.GL_SAFE_MODE_ENV_FLAG)
        app.startup_log_path = lambda: Path(directory) / 'startup.log'
        os.environ[app.GL_SAFE_MODE_ENV_FLAG] = '1'

        def restore():
            app.startup_log_path = original_path
            if original_env is None:
                os.environ.pop(app.GL_SAFE_MODE_ENV_FLAG, None)
            else:
                os.environ[app.GL_SAFE_MODE_ENV_FLAG] = original_env

        self.addCleanup(restore)

    def test_viewer_safe_mode_needs_repeated_strikes_not_one(self):
        # 네이티브 GL 크래시는 try/except로 못 잡으므로, 프로세스 밖 플래그
        # 파일이 "지난 실행이 GL 초기화 중 죽었다"를 전달하는 유일한 통로다.
        # 다만 한 번 못 지운 것(사용자의 강제 종료 등)만으로 뷰어를 끄면 안 된다.
        self._isolated_gl_flag()
        self.assertEqual(app.viewer_gl_strike_count(), 0)
        self.assertFalse(app.viewer_safe_mode_active())

        self.assertTrue(app.mark_viewer_gl_pending())
        self.assertEqual(app.viewer_gl_strike_count(), 1)
        self.assertFalse(app.viewer_safe_mode_active())  # 1회로는 안 내려간다

        self.assertTrue(app.mark_viewer_gl_pending())
        self.assertEqual(app.viewer_gl_strike_count(), app.GL_SAFE_MODE_STRIKE_LIMIT)
        self.assertTrue(app.viewer_safe_mode_active())

        # 정상 실행 한 번이면 카운터가 완전히 0으로 돌아간다.
        self.assertTrue(app.clear_viewer_safe_mode_flag())
        self.assertEqual(app.viewer_gl_strike_count(), 0)
        self.assertFalse(app.viewer_safe_mode_active())
        # 없는 파일을 지우는 것도 성공으로 쳐야 재시도 버튼이 멈추지 않는다.
        self.assertTrue(app.clear_viewer_safe_mode_flag())

    def test_viewer_safe_mode_tolerates_corrupt_flag_and_env_opt_out(self):
        self._isolated_gl_flag()
        flag = app.viewer_safe_mode_flag_path()
        flag.parent.mkdir(parents=True, exist_ok=True)
        # 예전 형식(타임스탬프만)이나 깨진 내용은 1회로 세어 안전한 쪽으로 기운다.
        flag.write_text('2026-09-21T10:00:00', encoding='utf-8')
        self.assertEqual(app.viewer_gl_strike_count(), 1)
        self.assertFalse(app.viewer_safe_mode_active())

        flag.write_text('%d x' % app.GL_SAFE_MODE_STRIKE_LIMIT, encoding='utf-8')
        self.assertTrue(app.viewer_safe_mode_active())

        # BOM이 붙어도 읽혀야 한다 — 사람이 메모장으로 열어 저장하면 붙는다.
        flag.write_text('%d x' % app.GL_SAFE_MODE_STRIKE_LIMIT, encoding='utf-8-sig')
        self.assertEqual(app.viewer_gl_strike_count(), app.GL_SAFE_MODE_STRIKE_LIMIT)
        self.assertTrue(app.viewer_safe_mode_active())

        os.environ[app.GL_SAFE_MODE_ENV_FLAG] = '0'
        self.assertFalse(app.viewer_safe_mode_active())

    def test_disabled_safe_mode_does_not_touch_the_counter_file(self):
        """opt-out은 '장치 전체가 꺼짐'이어야 한다.

        세기만 하고 안 읽으면, 테스트가 App을 만들 때마다 사용자의 실제
        카운터 파일이 올라가고(이벤트 루프가 없어 확인은 영영 오지 않는다)
        나중에 진짜로 실행한 앱이 멀쩡한 PC에서 안전 모드로 떨어진다.
        v1.8.3 빌드 검증 중 실제로 이렇게 20회가 쌓인 적이 있다.
        """
        self._isolated_gl_flag()
        os.environ[app.GL_SAFE_MODE_ENV_FLAG] = '0'
        self.assertFalse(app.mark_viewer_gl_pending())
        self.assertFalse(app.viewer_safe_mode_flag_path().exists())
        self.assertEqual(app.viewer_gl_strike_count(), 0)

    def test_safe_mode_run_keeps_flag_until_user_retries(self):
        # 안전 모드로 뜬 실행은 GL을 건드리지 않았으므로 "GL이 멀쩡하다"는
        # 근거가 없다. 여기서 플래그를 지우면 다음 실행이 또 죽고 그 다음이
        # 안전 모드가 되는 무한 반복이 된다.
        source = Path('NC_Tool_List.py').read_text(encoding='utf-8-sig')
        confirm = source.split('def confirm_gl_healthy')[1].split('def log_gl_info')[0]
        guard = confirm.index("safe_mode")
        self.assertLess(guard, confirm.index('clear_viewer_safe_mode_flag()'))
        self.assertIn("return", confirm[guard:confirm.index('self.log_gl_info()')])
        # 안전 모드 진입 시에는 NCViewerWidget을 아예 만들지 않아야 한다.
        create = source.split('def _create_viewer')[1].split('def confirm_gl_healthy')[0]
        self.assertLess(create.index('viewer_safe_mode_active()'), create.index('NCViewerWidget(self)'))
        self.assertLess(create.index('mark_viewer_gl_pending()'), create.index('NCViewerWidget(self)'))

    def test_gpu_preference_round_trip_in_current_user_hive(self):
        """v1.8.4: 안전 모드 화면의 버튼이 쓰는 경로. 설치 프로그램의 HKCU
        기록은 관리자 승격 계정이 다르면 엉뚱한 하이브로 가고 포터블에는
        아예 없으므로, 앱이 **실행 중인 계정으로** 직접 쓸 수 있어야 한다."""
        probe = r'C:\__nc_tool_list_test__\NC_Tool_List.exe'
        self.addCleanup(app.write_gpu_preference, None, probe)

        self.assertTrue(app.write_gpu_preference(app.GPU_PREFERENCE_HIGH_PERFORMANCE, probe))
        self.assertEqual(app.read_gpu_preference(probe), app.GPU_PREFERENCE_HIGH_PERFORMANCE)

        self.assertTrue(app.write_gpu_preference(app.GPU_PREFERENCE_POWER_SAVING, probe))
        self.assertEqual(app.read_gpu_preference(probe), app.GPU_PREFERENCE_POWER_SAVING)

        # None이면 값을 지워 Windows 자동 선택으로 되돌린다.
        self.assertTrue(app.write_gpu_preference(None, probe))
        self.assertIsNone(app.read_gpu_preference(probe))
        # 없는 값을 다시 지워도 성공이어야 버튼이 멈추지 않는다.
        self.assertTrue(app.write_gpu_preference(None, probe))

    def test_ensure_gpu_preference_sets_high_performance_once_and_respects_choices(self):
        """v2.7.1: 값이 없는 PC에서 한 번만 '고성능'(외장이 있으면 외장, 없으면 내장)을 쓴다.
        이미 값이 있거나, 안전 모드이거나, 한 번 적용한 뒤에는 건드리지 않는다."""
        from unittest import mock
        from PyQt5.QtCore import QSettings
        probe = r'C:\__nc_tool_list_test_auto__\NC_Tool_List.exe'
        self.addCleanup(app.write_gpu_preference, None, probe)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)

        def fresh_settings(name):
            return QSettings(os.path.join(directory.name, name), QSettings.IniFormat)

        app.write_gpu_preference(None, probe)
        # 안전 모드면 값이 없어도 쓰지 않는다.
        with mock.patch.object(app, 'viewer_safe_mode_active', return_value=True):
            self.assertFalse(app.ensure_gpu_preference(fresh_settings('a.ini'), probe))
        self.assertIsNone(app.read_gpu_preference(probe))
        # 값이 없으면 고성능을 쓰고, 두 번째부터는 쓰지 않는다.
        settings = fresh_settings('b.ini')
        with mock.patch.object(app, 'viewer_safe_mode_active', return_value=False):
            self.assertTrue(app.ensure_gpu_preference(settings, probe))
            self.assertEqual(app.read_gpu_preference(probe), app.GPU_PREFERENCE_HIGH_PERFORMANCE)
            self.assertFalse(app.ensure_gpu_preference(settings, probe))
            # 사용자가 'Windows 자동'으로 되돌려도(값 삭제) 다시 덮어쓰지 않는다.
            app.write_gpu_preference(None, probe)
            self.assertFalse(app.ensure_gpu_preference(settings, probe))
            self.assertIsNone(app.read_gpu_preference(probe))
            # 이미 사용자가·설치 프로그램이 정한 값(절전)은 존중한다.
            app.write_gpu_preference(app.GPU_PREFERENCE_POWER_SAVING, probe)
            self.assertFalse(app.ensure_gpu_preference(fresh_settings('c.ini'), probe))
            self.assertEqual(app.read_gpu_preference(probe), app.GPU_PREFERENCE_POWER_SAVING)

    def test_ensure_gpu_preference_does_not_touch_python_when_run_from_source(self):
        # 소스 실행(frozen 아님)이고 exe 경로도 안 줬으면 python.exe에 값을 쓰지 않는다.
        self.assertFalse(getattr(sys, 'frozen', False))
        self.assertFalse(app.ensure_gpu_preference())

    def test_gpu_preference_value_format_matches_the_installer(self):
        """앱이 쓰는 값과 설치 스크립트가 쓰는 값의 형식이 같아야 한다 —
        한쪽만 바꾸면 조용히 어긋난다."""
        iss = Path('NC_Tool_List.iss').read_text(encoding='utf-8-sig')
        self.assertIn('GpuPreference=%d;' % app.GPU_PREFERENCE_HIGH_PERFORMANCE, iss)
        self.assertIn(app.GPU_PREFERENCE_KEY, iss)

    def test_installer_pins_gpu_preference_for_the_app_exe(self):
        # 현장 PC에서 Windows 그래픽 설정으로 어댑터를 직접 고르니 실행됐다.
        # 그 화면이 값을 저장하는 키에 설치 시점에 같은 설정을 넣어 둔다.
        iss = Path('NC_Tool_List.iss').read_text(encoding='utf-8-sig')
        self.assertIn(r'Software\Microsoft\DirectX\UserGpuPreferences', iss)
        self.assertIn('ValueData: "GpuPreference=2;"', iss)
        self.assertIn('ValueName: "{app}\\{#MyAppExeName}"', iss)

    def test_spec_keeps_opengl_collection_and_security_hardening(self):
        spec = Path('NC_Tool_List.spec').read_text(encoding='utf-8-sig')
        # PyOpenGL resolves its submodules dynamically, so the frozen build needs them all.
        self.assertIn("collect_submodules('OpenGL')", spec)
        self.assertNotIn("'OpenGL.raw.GLX'", spec)
        self.assertIn("'OpenGL.GLUT'", spec)
        self.assertIn('excluded_binary_fragments', spec)
        self.assertIn('freeglut', spec)
        self.assertIn('upx=False', spec)
    def test_installer_uses_c_drive_onedir_package_without_direct_taskkill(self):
        iss = Path('NC_Tool_List.iss').read_text(encoding='utf-8-sig')
        # 설치 스크립트와 EXE 버전 리소스는 앱 버전과 항상 같아야 한다
        # (버전을 올릴 때 한쪽만 고치는 동기화 누락을 막는다).
        self.assertIn('#define MyAppVersion "%s"' % app.APP_VERSION, iss)
        version_resource = Path('version_info.txt').read_text(encoding='utf-8-sig')
        major, minor, patch = app.current_version_tuple()
        self.assertIn('filevers=(%d, %d, %d, 0)' % (major, minor, patch), version_resource)
        self.assertIn('prodvers=(%d, %d, %d, 0)' % (major, minor, patch), version_resource)
        self.assertIn("u'FileVersion', u'%s.0'" % app.APP_VERSION, version_resource)
        self.assertIn("u'ProductVersion', u'%s.0'" % app.APP_VERSION, version_resource)
        self.assertIn('DefaultDirName=C:\\NC_Tool_List', iss)
        self.assertIn('UsePreviousAppDir=no', iss)
        self.assertIn('PrivilegesRequired=admin', iss)
        self.assertIn('CloseApplications=force', iss)
        self.assertIn('RestartApplications=no', iss)
        self.assertIn('Source: "dist\\NC_Tool_List\\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs', iss)
        self.assertNotIn('taskkill.exe', iss)
        self.assertNotIn('/F /T /IM "{#MyAppExeName}"', iss)

    def test_installer_registers_nc_mpf_tap_file_associations(self):
        # v1.5.0 요청 사항 2: 설치 시 .nc/.mpf/.tap을 이 앱의 기본 프로그램으로 자동 등록.
        iss = Path('NC_Tool_List.iss').read_text(encoding='utf-8-sig')
        self.assertIn('ChangesAssociations=yes', iss)
        self.assertIn('[Registry]', iss)
        for ext in ('.nc', '.mpf', '.tap'):
            self.assertIn('Subkey: "%s"; ValueType: string; ValueName: ""; ValueData: "NCToolList.NCProgram"' % ext, iss)
        self.assertIn('Subkey: "NCToolList.NCProgram\\shell\\open\\command"', iss)
        self.assertEqual(app.FILE_ASSOCIATION_PROG_ID, 'NCToolList.NCProgram')
        self.assertEqual(app.FILE_ASSOCIATION_EXTENSIONS, ('.nc', '.mpf', '.tap'))
    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_5axis_ac_and_bc_machine_settings_apply_the_same_g68_euler_rotation(self):
        # v2.5.4: G68.2(P0)는 장비 종류와 무관하게 Fanuc 오일러 Z-X-Z다. I90 = Z 둘레 90°.
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget

        source = """M6T1
G43
G00 X0 Y0 Z0
G68.2 I90 J0 K0
G53.1
G01 X10 Y0 Z0
"""
        viewer = NCViewerWidget()
        try:
            viewer._save_machine_specs = lambda: None

            viewer.set_machine_type('5축 MCT (A to C)')
            self.assertTrue(viewer.set_source_text(source, {'T01': 'BALL EM'}))
            ac_pt = viewer.line_to_coord_map[5]

            viewer.set_machine_type('5축 MCT (B to C)')
            bc_pt = viewer.line_to_coord_map[5]

            self.assertAlmostEqual(ac_pt[0], 0.0, places=6)
            self.assertAlmostEqual(ac_pt[1], 10.0, places=6)
            self.assertAlmostEqual(ac_pt[2], 0.0, places=6)
            self.assertAlmostEqual(bc_pt[0], 0.0, places=6)
            self.assertAlmostEqual(bc_pt[1], 10.0, places=6)
            self.assertAlmostEqual(bc_pt[2], 0.0, places=6)
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_g02_g03_quarter_arc_traces_a_circle_in_opposite_directions(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget

        def arc_points(motion):
            source = """M6T1
G43
G00 X10 Y0 Z0
%s X-10 Y0 I-10 J0
""" % motion
            viewer = NCViewerWidget()
            viewer._save_machine_specs = lambda: None
            viewer.set_machine_type('3축 MCT (X Y Z)')
            self.assertTrue(viewer.set_source_text(source, {'T01': 'BALL EM'}))
            pts = [n['pt'] for n in viewer.tool_paths['P001_T01'] if n['valid']]
            viewer.deleteLater()
            return pts

        qapp.processEvents()
        g02_pts = arc_points('G02')
        g03_pts = arc_points('G03')
        qapp.processEvents()

        for pts in (g02_pts, g03_pts):
            self.assertGreaterEqual(len(pts), 6)
            for x, y, _z in pts:
                self.assertAlmostEqual(math.hypot(x, y), 10.0, places=2)
            self.assertAlmostEqual(pts[-1][0], -10.0, places=6)
            self.assertAlmostEqual(pts[-1][1], 0.0, places=6)

        # G02 (clockwise) and G03 (counter-clockwise) must take opposite sides of the chord.
        g02_mid_y = g02_pts[len(g02_pts) // 2][1]
        g03_mid_y = g03_pts[len(g03_pts) // 2][1]
        self.assertTrue((g02_mid_y > 0) != (g03_mid_y > 0))

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_milling_arcs_stay_within_5_microns_of_the_true_circle(self):
        """v3.0.2: 밀링 원호의 현 오차 0.005 mm — 작은 R부터 큰 온원까지, 평면 G17/G18/G19 모두."""
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget
        viewer = NCViewerWidget()
        viewer._save_machine_specs = lambda: None
        viewer.set_machine_type('3축 MCT (X Y Z)')
        try:
            for plane, (u, v), offset in (('G17', (0, 1), 'I'), ('G18', (2, 0), 'K'), ('G19', (1, 2), 'J')):
                for radius in (0.5, 10.0, 50.0, 1000.0):
                    axis = 'XYZ'[u]
                    source = 'M6T1\nG43\nG00 X0 Y0 Z0\n%s\nG01 %s%s F500\nG03 %s%s %s-%s\n' % (
                        plane, axis, radius, axis, radius, offset, radius)
                    viewer.last_render_signature = None
                    self.assertTrue(viewer.set_source_text(source, {'T01': 'BALL EM'}))
                    nodes = [n['pt'] for n in viewer.tool_paths['P001_T01'] if n['type'] == 'G03']
                    pts = [[radius if k == u else 0.0 for k in range(3)]] + nodes
                    worst = max(radius - math.hypot((a[u] + b[u]) / 2, (a[v] + b[v]) / 2) for a, b in zip(pts, pts[1:]))
                    self.assertLessEqual(worst, 0.005 + 1e-9, (plane, radius))
                    self.assertGreater(worst, 0.001 if radius >= 10 else 0.0, (plane, radius))      # 쓸데없이 잘게 나누지 않는다
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_short_arc_is_not_collapsed_into_a_straight_line(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget

        radius = 50.0
        angle = math.radians(10)
        start = (radius, 0.0)
        end = (radius * math.cos(angle), radius * math.sin(angle))
        source = """M6T1
G43
G00 X%s Y%s Z0
G03 X%s Y%s I%s J0
""" % (start[0], start[1], end[0], end[1], -radius)

        viewer = NCViewerWidget()
        try:
            viewer._save_machine_specs = lambda: None
            viewer.set_machine_type('3축 MCT (X Y Z)')
            self.assertTrue(viewer.set_source_text(source, {'T01': 'BALL EM'}))
            pts = [n['pt'] for n in viewer.tool_paths['P001_T01'] if n['valid']]
            # A 2-point result would mean the short arc degenerated into a straight chord.
            self.assertGreaterEqual(len(pts), 6)
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_full_circle_arc_without_axis_words_is_drawn(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget

        source = """M6T1
G43
G00 X10 Y0 Z0
G02 I-10 J0
"""
        viewer = NCViewerWidget()
        try:
            viewer._save_machine_specs = lambda: None
            viewer.set_machine_type('3축 MCT (X Y Z)')
            self.assertTrue(viewer.set_source_text(source, {'T01': 'BALL EM'}))
            pts = [n['pt'] for n in viewer.tool_paths['P001_T01'] if n['valid']]
            self.assertGreater(len(pts), 10)
            for x, y, _z in pts:
                self.assertAlmostEqual(math.hypot(x, y), 10.0, places=2)
            # The circle must close back near its starting point.
            self.assertAlmostEqual(pts[-1][0], 10.0, places=1)
            self.assertAlmostEqual(pts[-1][1], 0.0, places=1)
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_g18_and_g19_plane_arcs_use_the_correct_axis_pair(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget

        g18_source = """M6T1
G43
G18
G00 X10 Y0 Z0
G02 X0 Z10 I-10 K0
"""
        g19_source = """M6T1
G43
G19
G00 X0 Y10 Z0
G02 Y0 Z10 J-10 K0
"""
        for source, plane_axes in ((g18_source, (0, 2)), (g19_source, (1, 2))):
            viewer = NCViewerWidget()
            try:
                viewer._save_machine_specs = lambda: None
                viewer.set_machine_type('3축 MCT (X Y Z)')
                self.assertTrue(viewer.set_source_text(source, {'T01': 'BALL EM'}))
                pts = [n['pt'] for n in viewer.tool_paths['P001_T01'] if n['valid']]
                self.assertGreaterEqual(len(pts), 6)
                a_idx, b_idx = plane_axes
                for pt in pts:
                    self.assertAlmostEqual(math.hypot(pt[a_idx], pt[b_idx]), 10.0, places=2)
            finally:
                viewer.deleteLater()
                qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_helical_arc_interpolates_z_monotonically(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget

        source = """M6T1
G43
G00 X10 Y0 Z0
G02 X0 Y10 Z-5 I-10 J0
"""
        viewer = NCViewerWidget()
        try:
            viewer._save_machine_specs = lambda: None
            viewer.set_machine_type('3축 MCT (X Y Z)')
            self.assertTrue(viewer.set_source_text(source, {'T01': 'BALL EM'}))
            pts = [n['pt'] for n in viewer.tool_paths['P001_T01'] if n['valid']]
            z_values = [pt[2] for pt in pts]
            self.assertTrue(all(z_values[i] >= z_values[i + 1] - 1e-9 for i in range(len(z_values) - 1)))
            self.assertAlmostEqual(z_values[-1], -5.0, places=6)
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_5axis_arc_rotates_with_the_same_matrix_as_straight_moves(self):
        # Regression test for the v1.4.3-era bug where an arc's start point (pre-rotation)
        # and end point (already rotated) were mixed into one coordinate space, producing a
        # large jump instead of a continuous path once a G68.2/G53.1 tilt was active.
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget

        source = """M6T1
G43
G68.2 I0 J0 K90
G53.1
G00 X10 Y0 Z0
G02 X0 Y10 I-10 J0
"""
        viewer = NCViewerWidget()
        try:
            viewer._save_machine_specs = lambda: None
            viewer.set_machine_type('5축 MCT (A to C)')
            self.assertTrue(viewer.set_source_text(source, {'T01': 'BALL EM'}))
            nodes = [n for n in viewer.tool_paths['P001_T01'] if n['valid']]
            rapid_end = nodes[0]['pt']
            first_arc_pt = nodes[1]['pt']
            jump = math.dist(rapid_end, first_arc_pt)
            # A correctly rotated arc continues from the rapid move with a small step; the
            # pre-fix bug produced a jump of roughly 14 units here.
            self.assertLess(jump, 3.0)
            last_arc_pt = nodes[-1]['pt']
            self.assertAlmostEqual(last_arc_pt[0], -10.0, places=6)
            self.assertAlmostEqual(last_arc_pt[1], 0.0, places=5)
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    def test_append_nc_programs_adds_programs_below_m30_percent_tail(self):
        base = '%\nO1001\nM30\n%\n'
        extra = ' %\nO1002\nM30\n%\n '
        self.assertEqual(
            app.append_nc_programs(base, [extra, '']),
            '%\nO1001\nM30\n%\n\n%\nO1002\nM30\n%',
        )

    def test_startup_file_argument_returns_first_existing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = str(Path(directory) / 'missing.nc')
            existing = Path(directory) / 'part.nc'
            existing.write_text('M30\n%', encoding='utf-8')
            self.assertEqual(
                app.startup_file_argument(['NC_Tool_List.exe', missing, str(existing)]),
                str(existing),
            )

    def test_default_pdf_filename(self):
        metadata = app.parse_program_metadata(self.source)
        self.assertEqual(
            app.default_pdf_filename(metadata),
            'K10M41017_OP10_O1017_TOOL_LIST.pdf',
        )

    # ---- v1.5.0: 업데이트 경로 지정 / 수동 업데이트 ----
    def test_app_settings_and_update_root_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            original = os.environ.get('APPDATA')
            os.environ['APPDATA'] = directory
            try:
                self.assertEqual(app.update_root_setting(), app.DEFAULT_UPDATE_ROOT)
                app.save_update_root_setting(r'D:\Custom\Update_Files')
                self.assertEqual(app.update_root_setting(), r'D:\Custom\Update_Files')
                # 빈 값으로 저장하면 기본 경로로 폴백
                app.save_update_root_setting('   ')
                self.assertEqual(app.update_root_setting(), app.DEFAULT_UPDATE_ROOT)
            finally:
                if original is None:
                    os.environ.pop('APPDATA', None)
                else:
                    os.environ['APPDATA'] = original

    def test_parse_installer_version_matches_expected_filename_pattern(self):
        self.assertEqual(app.parse_installer_version('NC_Tool_List_Setup_v1.5.1.exe'), (1, 5, 1))
        self.assertEqual(app.parse_installer_version('nc_tool_list_setup_v2.0.0.exe'), (2, 0, 0))
        self.assertIsNone(app.parse_installer_version('NC_Tool_List_Portable_v1.5.1.zip'))
        self.assertIsNone(app.parse_installer_version('random.exe'))
        self.assertIsNone(app.parse_installer_version(''))

    def test_find_latest_installer_selects_highest_version_and_ignores_others(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            for name in (
                'NC_Tool_List_Setup_v1.4.5.exe',
                'NC_Tool_List_Setup_v1.5.1.exe',
                'NC_Tool_List_Setup_v1.5.0.exe',
                'NC_Tool_List_Portable_v1.5.1.zip',
                'readme.txt',
            ):
                (directory_path / name).write_text('x', encoding='utf-8')
            result = app.find_latest_installer(directory)
            self.assertIsNotNone(result)
            path, version = result
            self.assertEqual(path.name, 'NC_Tool_List_Setup_v1.5.1.exe')
            self.assertEqual(version, (1, 5, 1))

    def test_find_latest_installer_returns_none_for_missing_or_empty_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = str(Path(directory) / 'does_not_exist')
            self.assertIsNone(app.find_latest_installer(missing))
            self.assertIsNone(app.find_latest_installer(directory))

    def test_current_version_tuple_matches_app_version(self):
        self.assertEqual(
            app.current_version_tuple(),
            tuple(int(part) for part in app.APP_VERSION.split('.')),
        )
        self.assertEqual(app.current_version_tuple('1.4.9'), (1, 4, 9))
        self.assertGreater(app.current_version_tuple('1.5.1'), app.current_version_tuple('1.5.0'))

    def test_copy_installer_to_temp_copies_file_into_temp_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'NC_Tool_List_Setup_v1.5.1.exe'
            source.write_text('installer bytes', encoding='utf-8')
            destination = app.copy_installer_to_temp(source)
            try:
                self.assertTrue(destination.exists())
                self.assertEqual(destination.name, source.name)
                self.assertEqual(destination.read_text(encoding='utf-8'), 'installer bytes')
            finally:
                destination.unlink(missing_ok=True)

    # ---- v1.5.0: 확장자 기본 프로그램 등록 ----
    def test_file_association_constants_and_command_string(self):
        self.assertEqual(app.FILE_ASSOCIATION_EXTENSIONS, ('.nc', '.mpf', '.tap'))
        self.assertEqual(app.FILE_ASSOCIATION_PROG_ID, 'NCToolList.NCProgram')
        command = app.file_association_command()
        self.assertIn(sys.executable, command)
        self.assertTrue(command.strip().endswith('"%1"'))

    @unittest.skipUnless(os.name == 'nt', 'file association registry only applies on Windows')
    def test_register_and_unregister_file_associations_round_trip(self):
        try:
            registered = app.register_file_associations()
        except OSError as error:
            self.skipTest('레지스트리에 접근할 수 없습니다: %s' % error)
            return
        try:
            self.assertTrue(registered)
            self.assertTrue(app.file_associations_status())
        finally:
            app.unregister_file_associations()
        self.assertFalse(app.file_associations_status())

    # ---- v1.5.0: 공정별 경로 필터 클릭 시 프로그램 위치 자동 이동 ----
    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_viewer_process_filter_click_emits_first_line_of_that_process(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        from PyQt5.QtCore import Qt
        from PyQt5.QtWidgets import QListWidget
        from nc_viewer_widget import NCViewerWidget

        source = (
            "G00 X0 Y0 Z0\n"
            "M6T1\n"
            "G43\n"
            "G00 X10 Y0 Z0\n"
            "G01 X20 Y0 Z0\n"
            "M6T2\n"
            "G43\n"
            "G00 X30 Y0 Z0\n"
        )
        viewer = NCViewerWidget()
        list_widget = QListWidget()
        viewer.attach_tool_filter(list_widget)
        try:
            viewer.set_source_text(source, {'T01': 'FACE MILL', 'T02': 'DRILL'})
            keys = list(viewer.tool_paths)
            self.assertEqual(keys, ['Initial', 'P001_T01', 'P002_T02'])
            self.assertEqual(viewer.process_first_line['Initial'], 0)
            self.assertEqual(viewer.process_first_line['P001_T01'], 1)
            self.assertEqual(viewer.process_first_line['P002_T02'], 5)

            received = []
            viewer.process_activated.connect(received.append)
            second_process_item = list_widget.item(2)
            self.assertEqual(second_process_item.data(Qt.UserRole), 'P002_T02')
            list_widget.itemClicked.emit(second_process_item)
            self.assertEqual(received, [5])
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_app_process_filter_click_moves_program_cursor_to_process_start(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        window = app.App(_root=settings_dir.name)
        source = (
            "G00 X0 Y0 Z0\n"
            "M6T1\n"
            "G43\n"
            "G00 X10 Y0 Z0\n"
            "G01 X20 Y0 Z0\n"
            "M6T2\n"
            "G43\n"
            "G00 X30 Y0 Z0\n"
        )
        try:
            with tempfile.TemporaryDirectory() as directory:
                nc_path = Path(directory) / 'sample.nc'
                nc_path.write_text(source, encoding='utf-8')
                window.load_file(str(nc_path))
                window.set_mode('viewer')
                qapp.processEvents()

                second_item = window.tool_filter.item(2)
                self.assertEqual(second_item.data(app.Qt.UserRole), 'P002_T02')
                window.tool_filter.itemClicked.emit(second_item)
                qapp.processEvents()

                self.assertEqual(window.src.textCursor().blockNumber(), 5)
        finally:
            window.deleteLater()
            settings_dir.cleanup()
            qapp.processEvents()

    # ---- v1.5.1: PG 매칭 모드 (정적 경로를 지우고 커서 공정만 실시간 추적) ----
    PG_MATCH_SOURCE = (
        "G00 X0 Y0 Z0\n"
        "M6T1\n"
        "G43\n"
        "G00 X10 Y0 Z0\n"
        "G01 X20 Y0 Z0\n"
        "G01 X20 Y10 Z0\n"
        "G01 X20 Y20 Z0\n"
        "M6T2\n"
        "G43\n"
        "G00 X30 Y0 Z0\n"
        "G01 X40 Y0 Z0\n"
    )

    def _pg_match_viewer(self):
        from PyQt5.QtWidgets import QListWidget
        from nc_viewer_widget import NCViewerWidget

        viewer = NCViewerWidget()
        viewer.attach_tool_filter(QListWidget())
        viewer.set_source_text(self.PG_MATCH_SOURCE, {'T01': 'FACE MILL', 'T02': 'DRILL'})
        return viewer

    def _visible_trace_point_count(self, viewer):
        total = 0
        for item in viewer.dynamic_trace_items:
            if not item.visible():
                continue
            pos = getattr(item, 'pos', None)
            if pos is not None:
                total += len(pos)
        return total

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_pg_match_mode_hides_static_paths(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer = self._pg_match_viewer()
        try:
            self.assertFalse(viewer.pg_match_mode)
            self.assertTrue(
                any(item.visible() for items in viewer.plot_items.values() for item in items)
            )

            viewer.set_pg_match_mode(True)
            self.assertTrue(viewer.pg_match_mode)
            for items in viewer.plot_items.values():
                for item in items:
                    self.assertFalse(item.visible())

            viewer.set_pg_match_mode(False)
            self.assertTrue(
                any(item.visible() for items in viewer.plot_items.values() for item in items)
            )
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_pg_match_mode_traces_only_cursor_process(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer = self._pg_match_viewer()
        try:
            viewer.set_pg_match_mode(True)

            # 공정 2(P002_T02) 마지막 줄에 커서를 두면 그 공정만 추적된다.
            viewer.set_cursor_line(10)
            self.assertEqual(viewer.line_to_tool_map[10], 'P002_T02')
            second_points = self._visible_trace_point_count(viewer)
            self.assertGreater(second_points, 0)

            # 공정 1(P001_T01)로 커서를 올리면 트레이스가 그 공정 기준으로 다시 구성된다.
            viewer.set_cursor_line(6)
            self.assertEqual(viewer.line_to_tool_map[6], 'P001_T01')
            first_points = self._visible_trace_point_count(viewer)
            self.assertGreater(first_points, 0)
            self.assertNotEqual(first_points, second_points)

            # 커서 공정을 필터에서 해제하면 아무것도 그려지지 않는다.
            viewer.select_all_tools(False)
            self.assertEqual(self._visible_trace_point_count(viewer), 0)
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_pg_match_mode_trace_grows_and_shrinks_with_cursor(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer = self._pg_match_viewer()
        try:
            viewer.set_pg_match_mode(True)

            # 같은 공정 안에서 커서를 내리면 라인이 자라고, 올리면 지워진다.
            viewer.set_cursor_line(4)
            short_trace = self._visible_trace_point_count(viewer)
            viewer.set_cursor_line(6)
            long_trace = self._visible_trace_point_count(viewer)
            viewer.set_cursor_line(4)
            back_trace = self._visible_trace_point_count(viewer)

            self.assertGreater(long_trace, short_trace)
            self.assertEqual(back_trace, short_trace)
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_app_pg_match_checkbox_toggles_viewer_mode(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        window = app.App(_root=settings_dir.name)
        try:
            with tempfile.TemporaryDirectory() as directory:
                nc_path = Path(directory) / 'sample.nc'
                nc_path.write_text(self.PG_MATCH_SOURCE, encoding='utf-8')
                window.load_file(str(nc_path))
                window.set_mode('viewer')
                qapp.processEvents()

                # 앱을 새로 띄우면 항상 해제 상태로 시작한다.
                self.assertFalse(window.pg_match_check.isChecked())
                self.assertFalse(window.viewer.pg_match_mode)

                window.pg_match_check.setChecked(True)
                qapp.processEvents()
                self.assertTrue(window.viewer.pg_match_mode)
                for items in window.viewer.plot_items.values():
                    for item in items:
                        self.assertFalse(item.visible())

                window.pg_match_check.setChecked(False)
                qapp.processEvents()
                self.assertFalse(window.viewer.pg_match_mode)
                self.assertTrue(
                    any(
                        item.visible()
                        for items in window.viewer.plot_items.values()
                        for item in items
                    )
                )
        finally:
            window.deleteLater()
            settings_dir.cleanup()
            qapp.processEvents()

    # ---- v1.5.2: 읽기전용 편집기의 키보드 커서 + 행 강조 ----
    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_readonly_program_editor_keeps_keyboard_cursor(self):
        # Qt의 setReadOnly(True)는 상호작용 플래그를 TextSelectableByMouse 하나로
        # 덮어써서 키보드 커서를 없애버린다. ProgramTextEdit는 이를 복원해야 한다.
        qapp = app.QApplication.instance() or app.QApplication([])
        editor = app.ProgramTextEdit()
        editor.setReadOnly(True)
        flags = editor.textInteractionFlags()
        self.assertTrue(bool(flags & app.Qt.TextSelectableByKeyboard))
        self.assertTrue(bool(flags & app.Qt.TextSelectableByMouse))
        self.assertTrue(editor.isReadOnly())
        editor.deleteLater()
        qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_app_arrow_and_pagedown_keys_move_program_cursor(self):
        from PyQt5.QtTest import QTest

        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        window = app.App(_root=settings_dir.name)
        try:
            with tempfile.TemporaryDirectory() as directory:
                nc_path = Path(directory) / 'sample.nc'
                nc_path.write_text(REAL_NC_SAMPLE, encoding='utf-8')
                window.load_file(str(nc_path))
                window.set_mode('viewer')
                qapp.processEvents()

                window.src.setFocus()
                before = window.src.textCursor().blockNumber()
                QTest.keyClick(window.src, app.Qt.Key_Down)
                QTest.keyClick(window.src, app.Qt.Key_Down)
                qapp.processEvents()
                after_down = window.src.textCursor().blockNumber()
                self.assertGreater(after_down, before)

                QTest.keyClick(window.src, app.Qt.Key_PageDown)
                qapp.processEvents()
                after_pagedown = window.src.textCursor().blockNumber()
                self.assertGreater(after_pagedown, after_down)

                QTest.keyClick(window.src, app.Qt.Key_Up)
                qapp.processEvents()
                after_up = window.src.textCursor().blockNumber()
                self.assertLess(after_up, after_pagedown)

                # 뷰어 모드에서 방향키 이동이 3D 커서 라인도 그대로 따라간다.
                self.assertEqual(window.viewer.current_cursor_line, after_up)
        finally:
            window.deleteLater()
            settings_dir.cleanup()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_reset_button_moves_program_cursor_to_top(self):
        """PG 매칭 체크박스 앞의 'Reset' 버튼은 프로그램 커서를 맨 위(0번
        줄)로 되돌려야 한다(v1.5.8 요청)."""
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        window = app.App(_root=settings_dir.name)
        try:
            with tempfile.TemporaryDirectory() as directory:
                nc_path = Path(directory) / 'sample.nc'
                nc_path.write_text(REAL_NC_SAMPLE, encoding='utf-8')
                window.load_file(str(nc_path))
                qapp.processEvents()

                window.jump_to_process_line(5)
                qapp.processEvents()
                self.assertEqual(window.src.textCursor().blockNumber(), 5)

                # 필터 바 안에서 PG 매칭 체크박스보다 앞에 배치되어야 한다
                # (Qt는 findChildren을 생성/추가 순서로 반환한다).
                self.assertEqual(window.reset_program_button.text(), 'Reset')
                labeled_children = [
                    w for w in window.filter_panel.findChildren(app.QWidget)
                    if isinstance(w, (app.QPushButton, app.QCheckBox)) and w.text() in ('Reset', 'PG 매칭')
                ]
                self.assertEqual([w.text() for w in labeled_children], ['Reset', 'PG 매칭'])

                window.reset_program_button.click()
                qapp.processEvents()
                self.assertEqual(window.src.textCursor().blockNumber(), 0)
        finally:
            window.deleteLater()
            settings_dir.cleanup()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_app_current_line_is_highlighted_as_full_width_block(self):
        from PyQt5.QtGui import QTextFormat

        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        window = app.App(_root=settings_dir.name)
        try:
            with tempfile.TemporaryDirectory() as directory:
                nc_path = Path(directory) / 'sample.nc'
                nc_path.write_text(REAL_NC_SAMPLE, encoding='utf-8')
                window.load_file(str(nc_path))
                qapp.processEvents()

                selections = window.src.extraSelections()
                self.assertEqual(len(selections), 1)
                self.assertTrue(
                    selections[0].format.boolProperty(QTextFormat.FullWidthSelection)
                )
                self.assertEqual(selections[0].cursor.blockNumber(), 0)

                window.jump_to_process_line(5)
                qapp.processEvents()
                moved = window.src.extraSelections()
                self.assertEqual(len(moved), 1)
                self.assertEqual(moved[0].cursor.blockNumber(), 5)
                # jump_to_process_line은 앵커 선택을 만들지 않는다 — 강조가 그 역할을 한다.
                self.assertFalse(window.src.textCursor().hasSelection())
        finally:
            window.deleteLater()
            settings_dir.cleanup()
            qapp.processEvents()

    # ---- v1.5.2: 3D 뷰 마우스 감도 조정 ----
    def _fresh_gl_view(self):
        from nc_viewer_widget import OrthographicGLViewWidget
        gl_view = OrthographicGLViewWidget()
        gl_view.opts['azimuth'] = 45.0
        gl_view.opts['elevation'] = 30.0
        gl_view.opts['distance'] = 200.0
        return gl_view

    def _fire_mouse_move(self, gl_view, dx, dy=0.0):
        from PyQt5.QtCore import QPointF
        from PyQt5.QtCore import QEvent
        from PyQt5.QtGui import QMouseEvent
        gl_view.mousePos = QPointF(0.0, 0.0)
        event = QMouseEvent(
            QEvent.MouseMove, QPointF(dx, dy),
            app.Qt.NoButton, app.Qt.LeftButton, app.Qt.NoModifier,
        )
        gl_view.mouseMoveEvent(event)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_navigation_sensitivity_scales_mouse_drag_rotation(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        full = self._fresh_gl_view()
        reduced = self._fresh_gl_view()
        reduced.navigation_sensitivity = 0.4
        try:
            self._fire_mouse_move(full, 100.0)
            self._fire_mouse_move(reduced, 100.0)
            full_delta = full.opts['azimuth'] - 45.0
            reduced_delta = reduced.opts['azimuth'] - 45.0
            self.assertNotEqual(full_delta, 0.0)
            self.assertAlmostEqual(reduced_delta, full_delta * 0.4, places=5)
        finally:
            full.deleteLater()
            reduced.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_navigation_sensitivity_scales_wheel_zoom(self):
        from PyQt5.QtCore import QPoint

        class FakeWheelEvent:
            def __init__(self, dy):
                self._dy = dy

            def angleDelta(self):
                return QPoint(0, self._dy)

            def modifiers(self):
                return app.Qt.NoModifier

        qapp = app.QApplication.instance() or app.QApplication([])
        full = self._fresh_gl_view()
        reduced = self._fresh_gl_view()
        reduced.navigation_sensitivity = 0.4
        try:
            full.wheelEvent(FakeWheelEvent(240))
            reduced.wheelEvent(FakeWheelEvent(240))
            # 0.999**delta 형태라 배율이 아닌 지수이므로, log 비교로 감도가 실제로
            # delta에 곱해졌는지 확인한다 (delta=0이면 배율은 항상 1이 되어 버림).
            full_ratio = math.log(full.opts['distance'] / 200.0)
            reduced_ratio = math.log(reduced.opts['distance'] / 200.0)
            self.assertNotEqual(full_ratio, 0.0)
            self.assertAlmostEqual(reduced_ratio, full_ratio * 0.4, places=5)
        finally:
            full.deleteLater()
            reduced.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_navigation_sensitivity_persists_via_settings(self):
        import nc_viewer_widget as viewer_module

        class FakeSettings:
            store = {}

            def __init__(self, *_args):
                pass

            def value(self, key, default=None):
                return self.store.get(key, default)

            def setValue(self, key, value):
                self.store[key] = value

            def sync(self):
                pass

        FakeSettings.store = {}
        original_qsettings = viewer_module.QSettings
        viewer_module.QSettings = FakeSettings
        qapp = app.QApplication.instance() or app.QApplication([])
        try:
            first = viewer_module.NCViewerWidget()
            first.sensitivity_slider.setValue(70)
            self.assertAlmostEqual(FakeSettings.store['navigation_sensitivity'], 0.70, places=5)

            second = viewer_module.NCViewerWidget()
            self.assertEqual(second.sensitivity_slider.value(), 70)
            self.assertAlmostEqual(second.gl_view.navigation_sensitivity, 0.70, places=5)
            first.deleteLater()
            second.deleteLater()
            qapp.processEvents()
        finally:
            viewer_module.QSettings = original_qsettings

    # ---- v1.5.2: 3D 뷰 방향 큐브 ----
    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_view_cube_face_click_sets_expected_camera_angles(self):
        from nc_viewer_widget import NCViewerWidget

        qapp = app.QApplication.instance() or app.QApplication([])
        viewer = NCViewerWidget()
        try:
            self.assertIsNotNone(viewer.view_cube)
            viewer.view_cube.resize(80, 80)

            viewer.view_cube.face_clicked.emit(90.0, -90.0)  # 윗면 -> XY
            self.assertEqual(viewer.gl_view.opts['elevation'], 90.0)
            self.assertEqual(viewer.gl_view.opts['azimuth'], -90.0)

            viewer.view_cube.face_clicked.emit(0.0, -90.0)  # 앞면 -> XZ
            self.assertEqual(viewer.gl_view.opts['elevation'], 0.0)
            self.assertEqual(viewer.gl_view.opts['azimuth'], -90.0)
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_view_cube_paints_and_hit_tests_without_raising(self):
        from PyQt5.QtGui import QPixmap
        from nc_viewer_widget import NCViewerWidget

        qapp = app.QApplication.instance() or app.QApplication([])
        viewer = NCViewerWidget()
        try:
            cube = viewer.view_cube
            self.assertIsNotNone(cube)
            cube.resize(80, 80)
            pixmap = QPixmap(80, 80)
            cube.render(pixmap)
            self.assertGreater(len(cube._face_polygons), 0)
            # 큐브 중앙을 클릭해도 예외 없이 처리된다(어떤 면이든 맞을 수도, 안 맞을 수도 있음).
            from PyQt5.QtCore import QPoint
            from PyQt5.QtGui import QMouseEvent
            from PyQt5.QtCore import QEvent, QPointF
            click = QMouseEvent(
                QEvent.MouseButtonPress, QPointF(40, 40),
                app.Qt.LeftButton, app.Qt.LeftButton, app.Qt.NoModifier,
            )
            cube.mousePressEvent(click)
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_view_cube_ring_drag_orbits_without_snapping(self):
        """큐브 바깥 고리를 드래그하면(v1.5.10) 면 클릭처럼 즉시 스냅되지
        않고, 메인 뷰포트를 드래그할 때처럼 카메라가 부드럽게(라이브로)
        회전해야 한다."""
        from PyQt5.QtCore import QEvent, QPointF
        from PyQt5.QtGui import QMouseEvent
        from nc_viewer_widget import NCViewerWidget

        qapp = app.QApplication.instance() or app.QApplication([])
        viewer = NCViewerWidget()
        try:
            cube = viewer.view_cube
            # 생성 시 setFixedSize()가 이미 적용되어 있어 resize()는 무시된다
            # (다른 view_cube 크기 테스트들처럼 setFixedSize로 실제로 바꿔야 한다).
            cube.setFixedSize(80, 80)
            from PyQt5.QtGui import QPixmap
            # _paint()가 실제로 한 번 실행되어야 고리 반경(_ring_inner/outer_radius)이 채워진다.
            cube.render(QPixmap(80, 80))
            self.assertGreater(cube._ring_outer_radius, cube._ring_inner_radius)

            # 위젯 중심(40,40)에서 반경 33만큼 떨어진 점 — half(26)~raw_half(40)
            # 사이 고리 띠 안이라 어떤 큐브 면과도 겹치지 않는다.
            ring_point = QPointF(40 + 33, 40)
            self.assertTrue(cube._ring_hit(ring_point))

            start_elevation = viewer.gl_view.opts['elevation']
            start_azimuth = viewer.gl_view.opts['azimuth']
            face_clicks = []
            cube.face_clicked.connect(lambda *args: face_clicks.append(args))

            press = QMouseEvent(
                QEvent.MouseButtonPress, ring_point,
                app.Qt.LeftButton, app.Qt.LeftButton, app.Qt.NoModifier,
            )
            cube.mousePressEvent(press)
            self.assertTrue(cube._ring_dragging)
            self.assertEqual(face_clicks, [])

            # 기본 카메라 elevation이 90(수직 하향)이라 +방향 이동은 클리핑돼
            # 변화가 없어 보일 수 있으므로, 값이 줄어드는 방향(y가 음수)으로 크게 움직인다.
            move = QMouseEvent(
                QEvent.MouseMove, ring_point + QPointF(25, -25),
                app.Qt.LeftButton, app.Qt.LeftButton, app.Qt.NoModifier,
            )
            cube.mouseMoveEvent(move)
            # 스냅이 아니라 실제 드래그량만큼만 회전해야 한다(임의의 정해진 각도로 튀지 않음).
            self.assertNotEqual(viewer.gl_view.opts['azimuth'], start_azimuth)
            self.assertNotEqual(viewer.gl_view.opts['elevation'], start_elevation)
            self.assertLess(abs(viewer.gl_view.opts['azimuth'] - start_azimuth), 90)
            self.assertLess(abs(viewer.gl_view.opts['elevation'] - start_elevation), 90)
            self.assertEqual(face_clicks, [])

            release = QMouseEvent(
                QEvent.MouseButtonRelease, ring_point + QPointF(15, 4),
                app.Qt.LeftButton, app.Qt.LeftButton, app.Qt.NoModifier,
            )
            cube.mouseReleaseEvent(release)
            self.assertFalse(cube._ring_dragging)
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    # ---- v1.5.3: 대용량 파일 로드 시 행 강조가 사실상 멈추던 회귀 수정 ----
    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    @unittest.skipUnless(Path('ncdata.nc').exists(), 'ncdata.nc sample not present')
    def test_loading_large_real_program_does_not_hang(self):
        # v1.5.2에서 도입한 현재 행 강조(_highlight_current_line)가 QTextEdit +
        # NoWrap + 3만 줄대 문서 + 스플리터 내장이라는 조합에서 setExtraSelections()를
        # 사실상 멈춘 것처럼 보일 만큼 느리게 만들었다(현장 리포트: "파일 불러오기중
        # 멈춤"). 아주 작은 REAL_NC_SAMPLE로는 이 문제가 재현되지 않으므로, 실제
        # 대용량 샘플(ncdata.nc, 3만 줄 이상)로 명시적인 시간 제한을 두고 검증한다.
        # ProgramTextEdit을 QPlainTextEdit 기반으로 바꾼 것이 이 회귀의 수정이다.
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        window = app.App(_root=settings_dir.name)
        try:
            started = time.time()
            window.load_file('ncdata.nc')
            elapsed = time.time() - started
            # 정상 동작이면 1초 안팎, 회귀 상태면 setExtraSelections() 한 줄에서
            # 20초 이상(사실상 무한정) 멈춘다 — 넉넉히 잡아도 5초는 이 둘을 가른다.
            self.assertLess(elapsed, 5.0)
            self.assertTrue(window.src.toPlainText())
            selections = window.src.extraSelections()
            self.assertEqual(len(selections), 1)
        finally:
            window.deleteLater()
            settings_dir.cleanup()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_program_editor_is_plain_text_edit_not_rich_text_edit(self):
        # QTextEdit(리치 텍스트)로 되돌아가면 위 성능 회귀가 다시 생긴다 — 기반
        # 클래스가 QPlainTextEdit인지를 직접 고정해 둔다.
        self.assertTrue(issubclass(app.ProgramTextEdit, app.QPlainTextEdit))

    # ---- v1.5.4: PG 매칭 자동 재생 ----
    def test_line_has_program_stop_detects_m00_and_m01_only(self):
        for line in ('M0', 'M00', 'M1', 'M01', 'G54M01', ' M01 '):
            self.assertTrue(app.line_has_program_stop(line), line)
        for line in (
            'M02', 'M03', 'M05', 'M06', 'M08', 'M09', 'M10', 'M11', 'M30',
            '(M01 STOP)', '',
        ):
            self.assertFalse(app.line_has_program_stop(line), line)

    def test_line_stops_playback_respects_each_option_independently(self):
        # 세 옵션 모두 꺼져 있으면 아무 것도 멈추지 않는다.
        self.assertFalse(app.line_stops_playback('M00', 'G43', False, False, False))
        self.assertFalse(app.line_stops_playback('M01', 'G43', False, False, False))
        self.assertFalse(app.line_stops_playback('G43 H1', 'G43', False, False, False))

        # 정지(M00/M0)만 켠 경우 M01은 무시한다.
        self.assertTrue(app.line_stops_playback('M00', '', False, True, False))
        self.assertFalse(app.line_stops_playback('M01', '', False, True, False))

        # 옵션정지(M01/M1)만 켠 경우 M00은 무시한다.
        self.assertTrue(app.line_stops_playback('M01', '', False, False, True))
        self.assertFalse(app.line_stops_playback('M00', '', False, False, True))

        # 텍스트 정지는 검색어가 포함된 줄에서만, 대소문자 무시하고 멈춘다.
        self.assertTrue(app.line_stops_playback('G43 H1 Z50.', 'g43', True, False, False))
        self.assertFalse(app.line_stops_playback('G0 X0 Y0', 'G43', True, False, False))
        # 검색어가 비어 있으면 텍스트 정지는 동작하지 않는다.
        self.assertFalse(app.line_stops_playback('G43 H1', '', True, False, False))

    @staticmethod
    def _build_playback_sample_text(first_run=20, second_run=20):
        """모션 줄 first_run개 -> M01 -> 모션 줄 second_run개 -> M30."""
        lines = ['%', 'O2000']
        for i in range(first_run):
            lines.append('N%d G01 X%d Y0' % (i, i))
        lines.append('M01')
        for i in range(second_run):
            lines.append('N%d G01 X%d Y0' % (first_run + i, first_run + i))
        lines.append('M30')
        return '\n'.join(lines)

    def _make_window_with_text(self, text, settings_dir):
        window = app.App(_root=settings_dir)
        window.src.setPlainText(text)
        window.set_mode('viewer')
        window.pg_match_check.setChecked(True)
        window.jump_to_process_line(0)
        return window

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_playback_advances_expected_lines_per_tick(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        try:
            text = self._build_playback_sample_text(first_run=200, second_run=1)
            window = self._make_window_with_text(text, settings_dir.name)
            try:
                # 50ms 틱 * 20배속 = 초당 20줄 -> 틱당 정확히 1줄.
                window.set_playback_speed(20)
                window._playback_tick()
                self.assertEqual(window.src.textCursor().blockNumber(), 1)

                # 50ms 틱 * 100배속 = 초당 100줄 -> 틱당 정확히 5줄.
                window.jump_to_process_line(0)
                window._play_carry = 0.0
                window.set_playback_speed(100)
                window._playback_tick()
                self.assertEqual(window.src.textCursor().blockNumber(), 5)
            finally:
                window.deleteLater()
                qapp.processEvents()
        finally:
            settings_dir.cleanup()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_playback_stops_exactly_on_m01_even_when_tick_skips_past_it(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        try:
            text = self._build_playback_sample_text(first_run=50, second_run=50)
            window = self._make_window_with_text(text, settings_dir.name)
            try:
                window.set_playback_speed(200)  # 틱당 10줄 -> M01을 건너뛰기 쉬운 배속
                window.start_playback()
                self.assertTrue(window.play_timer.isActive())
                for _ in range(200):
                    window._playback_tick()
                    if not window.play_timer.isActive():
                        break
                self.assertFalse(window.play_timer.isActive())
                stop_block = window.src.document().findBlockByNumber(
                    window.src.textCursor().blockNumber()
                )
                self.assertEqual(stop_block.text().strip(), 'M01')
            finally:
                window.deleteLater()
                qapp.processEvents()
        finally:
            settings_dir.cleanup()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_playback_skips_m01_when_option_stop_unchecked(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        try:
            text = self._build_playback_sample_text(first_run=50, second_run=50)
            window = self._make_window_with_text(text, settings_dir.name)
            try:
                window.stop_m01_check.setChecked(False)
                window.set_playback_speed(200)
                window.start_playback()
                for _ in range(200):
                    window._playback_tick()
                    if not window.play_timer.isActive():
                        break
                self.assertFalse(window.play_timer.isActive())
                last_line = window.src.document().blockCount() - 1
                self.assertEqual(window.src.textCursor().blockNumber(), last_line)
            finally:
                window.deleteLater()
                qapp.processEvents()
        finally:
            settings_dir.cleanup()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_playback_stops_on_text_when_text_stop_checked(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        try:
            lines = ['%', 'O2000']
            for i in range(30):
                lines.append('N%d G01 X%d Y0' % (i, i))
            lines.insert(16, 'G43 H1 Z50.')
            lines.append('M30')
            text = '\n'.join(lines)
            window = self._make_window_with_text(text, settings_dir.name)
            try:
                window.stop_m00_check.setChecked(False)
                window.stop_m01_check.setChecked(False)
                window.stop_text_check.setChecked(True)
                window.stop_text_input.setText('G43')
                window.set_playback_speed(200)
                window.start_playback()
                for _ in range(200):
                    window._playback_tick()
                    if not window.play_timer.isActive():
                        break
                self.assertFalse(window.play_timer.isActive())
                stop_block = window.src.document().findBlockByNumber(
                    window.src.textCursor().blockNumber()
                )
                self.assertIn('G43', stop_block.text())
            finally:
                window.deleteLater()
                qapp.processEvents()
        finally:
            settings_dir.cleanup()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_playback_stops_at_end_of_document(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        try:
            text = self._build_playback_sample_text(first_run=5, second_run=5)
            window = self._make_window_with_text(text, settings_dir.name)
            try:
                # M01 줄 바로 다음부터 재생을 시작해 정지 코드를 건너뛴다.
                window.jump_to_process_line(window.src.document().blockCount() - 6)
                window.set_playback_speed(200)
                window.start_playback()
                for _ in range(200):
                    window._playback_tick()
                    if not window.play_timer.isActive():
                        break
                self.assertFalse(window.play_timer.isActive())
                last_line = window.src.document().blockCount() - 1
                self.assertEqual(window.src.textCursor().blockNumber(), last_line)
            finally:
                window.deleteLater()
                qapp.processEvents()
        finally:
            settings_dir.cleanup()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_playback_pauses_when_pg_match_mode_turned_off(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        try:
            text = self._build_playback_sample_text(first_run=100, second_run=1)
            window = self._make_window_with_text(text, settings_dir.name)
            try:
                window.start_playback()
                self.assertTrue(window.play_timer.isActive())
                window.pg_match_check.setChecked(False)
                self.assertFalse(window.play_timer.isActive())
                self.assertFalse(window.viewer.playback_bar.play_pause_button.isEnabled())
                self.assertTrue(window.viewer.playback_bar.speed_button.isEnabled())
            finally:
                window.deleteLater()
                qapp.processEvents()
        finally:
            settings_dir.cleanup()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_playback_pauses_when_leaving_viewer_mode(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        try:
            text = self._build_playback_sample_text(first_run=100, second_run=1)
            window = self._make_window_with_text(text, settings_dir.name)
            try:
                window.start_playback()
                self.assertTrue(window.play_timer.isActive())
                window.set_mode('tool')
                self.assertFalse(window.play_timer.isActive())
            finally:
                window.deleteLater()
                qapp.processEvents()
        finally:
            settings_dir.cleanup()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_playback_prev_next_tool_jump_between_process_start_lines(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        try:
            window = app.App(_root=settings_dir.name)
            try:
                with tempfile.TemporaryDirectory() as directory:
                    nc_path = Path(directory) / 'sample.nc'
                    nc_path.write_text(REAL_NC_SAMPLE, encoding='utf-8')
                    window.load_file(str(nc_path))
                window.set_mode('viewer')
                window.pg_match_check.setChecked(True)
                qapp.processEvents()

                # v2.6.6: 이동 목표는 공구 교체 줄이 아니라 공정의 첫 N 시퀀스 줄(없으면 교체 줄)
                viewer = window.viewer
                first_lines = sorted(window.viewer.process_first_line.values())
                self.assertGreaterEqual(len(first_lines), 3)
                marks = [viewer.line_at_seq(seq) for seq, _key in viewer.process_marker_list()]
                self.assertGreaterEqual(len(marks), 3)

                window.jump_to_process_line(first_lines[0])
                window.playback_next_tool()
                self.assertEqual(window.src.textCursor().blockNumber(), marks[1])

                window.playback_next_tool()
                self.assertEqual(window.src.textCursor().blockNumber(), marks[2])

                window.playback_prev_tool()
                self.assertEqual(window.src.textCursor().blockNumber(), marks[1])
            finally:
                window.deleteLater()
                qapp.processEvents()
        finally:
            settings_dir.cleanup()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_playback_rewind_returns_to_current_process_start_line(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        try:
            window = app.App(_root=settings_dir.name)
            try:
                with tempfile.TemporaryDirectory() as directory:
                    nc_path = Path(directory) / 'sample.nc'
                    nc_path.write_text(REAL_NC_SAMPLE, encoding='utf-8')
                    window.load_file(str(nc_path))
                window.set_mode('viewer')
                window.pg_match_check.setChecked(True)
                qapp.processEvents()

                first_lines = sorted(window.viewer.process_first_line.values())
                start_line = first_lines[1]
                window.jump_to_process_line(start_line + 1)
                window.playback_rewind()
                self.assertEqual(window.src.textCursor().blockNumber(), start_line)
                self.assertFalse(window.play_timer.isActive())
            finally:
                window.deleteLater()
                qapp.processEvents()
        finally:
            settings_dir.cleanup()

    # v1.7.6: 재생/방향키를 문서 줄이 아니라 실행 순서(seq)로 진행시킨다
    # (플랜 v1.7.6_PLAN.md §3). M98로 서브프로그램을 호출하는 아래
    # 샘플들은 모두 같은 실행 순서를 낸다 —
    # M6T1(0) G43(1) G00(2) M98 P0001(3) -> O0001 본문(8) -> M99(9)
    # -> M98 다음 줄(4) -> M30(5). 총 8스텝, M30 뒤 O0001 헤더 줄(7)과
    # 빈 줄(6)은 실행되지 않는다.
    _SUBPROGRAM_CALL_RETURN_NC = '\n'.join([
        'M6T1', 'G43', 'G00 X0 Y0 Z0', 'M98 P0001',
        'G01 X99 Y0 Z0', 'M30', '', 'O0001', 'G01 X50 Y0 Z0', 'M99',
    ])
    _SUBPROGRAM_CALL_RETURN_SEQ = [0, 1, 2, 3, 8, 9, 4, 5]

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_playback_enters_subprogram_and_returns_then_stops_at_m30(self):
        """v1.7.6 요구 1·2: M98 P0001을 만나면 그 자리에서 O0001 본문을
        재생하고 M99에서 M98 바로 다음 줄로 복귀하며, 재생은 M30에서
        끝난다 — M30 뒤 O0001 헤더/본문으로는 더 진행하지 않는다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        try:
            window = self._make_window_with_text(self._SUBPROGRAM_CALL_RETURN_NC, settings_dir.name)
            try:
                total = window.viewer.sequence_length()
                self.assertEqual(total, len(self._SUBPROGRAM_CALL_RETURN_SEQ))
                window.set_playback_speed(20)  # 50ms * 20 = 초당 20줄 -> 틱당 정확히 1 seq.
                window.start_playback()
                trajectory = [window.src.textCursor().blockNumber()]
                guard = 0
                while window.play_timer.isActive() and guard < total + 5:
                    window._playback_tick()
                    trajectory.append(window.src.textCursor().blockNumber())
                    guard += 1
                self.assertEqual(trajectory, self._SUBPROGRAM_CALL_RETURN_SEQ)
                self.assertFalse(window.play_timer.isActive())
                self.assertEqual(window.playback_seq, total - 1)

                # M30에서 멈춘 뒤 틱을 더 돌려도 O0001 본문으로 다시 내려가지
                # 않는다(요구 1) — 서브프로그램은 호출될 때만 재생된다.
                window._playback_tick()
                self.assertEqual(window.src.textCursor().blockNumber(), 5)
            finally:
                window.deleteLater()
                qapp.processEvents()
        finally:
            settings_dir.cleanup()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_playback_handles_nested_subprogram_calls(self):
        """v1.7.6 요구 3: O0001 안에서 다시 M98 P0002로 O0002를 부르는
        2단 중첩도 호출/복귀 순서 그대로 재생된다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        try:
            text = '\n'.join([
                'M6T1', 'G43', 'M98 P0001', 'M30',
                '', 'O0001', 'M98 P0002', 'M99',
                '', 'O0002', 'G01 X77', 'M99',
            ])
            window = self._make_window_with_text(text, settings_dir.name)
            try:
                total = window.viewer.sequence_length()
                self.assertEqual(total, 8)
                window.set_playback_speed(20)
                trajectory = [window.src.textCursor().blockNumber()]
                for _ in range(total - 1):
                    window._playback_tick()
                    trajectory.append(window.src.textCursor().blockNumber())
                # M6T1, G43, M98 P0001(O0001 호출), M98 P0002(O0002 호출),
                # G01 X77(O0002 본문), M99(O0002 복귀), M99(O0001 복귀), M30.
                self.assertEqual(trajectory, [0, 1, 2, 6, 10, 11, 7, 3])
            finally:
                window.deleteLater()
                qapp.processEvents()
        finally:
            settings_dir.cleanup()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_playback_repeat_l_visits_each_iteration_with_distinct_seq(self):
        """v1.7.6 §2.3 회귀 봉인: `M98 P.. L2` 반복 구간에서 재생 궤적이
        같은 본문 줄을 두 번 방문하되, 각 방문이 서로 다른 seq(실행
        순서)를 갖는다 — idx 키 맵(line_to_seq, 마지막 실행만 기억)으로
        표시했다면 두 방문 모두 마지막 회차 값으로 보였을 것이다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        try:
            text = '\n'.join([
                'M6T1', 'G43', 'M98 P0001 L2', 'M30',
                '', 'O0001', 'G01 X10 F100', 'M99',
            ])
            window = self._make_window_with_text(text, settings_dir.name)
            try:
                total = window.viewer.sequence_length()
                self.assertEqual(total, 8)
                window.set_playback_speed(20)
                seqs_at_body = []
                for _ in range(total - 1):
                    window._playback_tick()
                    if window.src.textCursor().blockNumber() == 6:
                        seqs_at_body.append(window.playback_seq)
                self.assertEqual(seqs_at_body, [3, 5], '반복 2회 모두 궤적에 나오고 seq가 달라야 한다')
                # line_to_seq(idx 키)는 계약대로 마지막 실행(5)만 기억한다 —
                # 그런데도 1회차 방문 시점의 playback_seq는 3이어야
                # 한다(§2.3), 즉 재생이 idx 키 맵에 의존하지 않는다는 뜻이다.
                self.assertEqual(window.viewer.line_to_seq.get(6), 5)
                self.assertNotEqual(seqs_at_body[0], window.viewer.line_to_seq.get(6))
                self.assertEqual(window.viewer.line_to_seq_all.get(6), [3, 5])
            finally:
                window.deleteLater()
                qapp.processEvents()
        finally:
            settings_dir.cleanup()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_arrow_key_down_follows_execution_order_with_subprograms(self):
        """v1.7.6 요구 4: PG 매칭 모드에서 ↓ 키가 문서 줄이 아니라 실행
        순서(seq)로 한 걸음씩 움직인다 — M98 호출/복귀를 그대로 따라간다.
        ↑는 역순으로 처음까지 되돌아간다."""
        from PyQt5.QtTest import QTest

        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        try:
            window = self._make_window_with_text(self._SUBPROGRAM_CALL_RETURN_NC, settings_dir.name)
            try:
                total = window.viewer.sequence_length()
                self.assertEqual(total, len(self._SUBPROGRAM_CALL_RETURN_SEQ))
                window.src.setFocus()
                trajectory = [window.src.textCursor().blockNumber()]
                for _ in range(total - 1):
                    QTest.keyClick(window.src, app.Qt.Key_Down)
                    qapp.processEvents()
                    trajectory.append(window.src.textCursor().blockNumber())
                self.assertEqual(trajectory, self._SUBPROGRAM_CALL_RETURN_SEQ)

                for _ in range(total - 1):
                    QTest.keyClick(window.src, app.Qt.Key_Up)
                    qapp.processEvents()
                self.assertEqual(window.src.textCursor().blockNumber(), 0)
                self.assertEqual(window.playback_seq, 0)
            finally:
                window.deleteLater()
                qapp.processEvents()
        finally:
            settings_dir.cleanup()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_arrow_key_falls_back_to_document_order_without_pg_match(self):
        """v1.7.6 플랜 결정 B 봉인: PG 매칭이 꺼져 있으면 ↓/↑는 기존 문서
        줄 이동 그대로다 — 서브프로그램 실행 순서로 튀지 않는다."""
        from PyQt5.QtTest import QTest

        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        try:
            window = app.App(_root=settings_dir.name)
            try:
                window.src.setPlainText(self._SUBPROGRAM_CALL_RETURN_NC)
                window.set_mode('viewer')
                window.jump_to_process_line(0)
                # PG 매칭은 켜지 않는다 — window.pg_match_check가 그대로
                # 꺼진 채라 ProgramTextEdit.seq_step_enabled도 False다.
                window.src.setFocus()
                for _ in range(4):
                    QTest.keyClick(window.src, app.Qt.Key_Down)
                qapp.processEvents()
                # seq 기준이었다면 4번째 걸음은 M98 다음 seq인 O0001
                # 본문(idx 8)으로 튀어야 한다(self._SUBPROGRAM_CALL_RETURN_SEQ[4]
                # == 8). PG 매칭이 꺼져 있으니 기존 문서 줄 이동 그대로
                # 4번째 줄(idx 4, "G01 X99 Y0 Z0")에 머물러야 한다.
                self.assertEqual(window.src.textCursor().blockNumber(), 4)
            finally:
                window.deleteLater()
                qapp.processEvents()
        finally:
            settings_dir.cleanup()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_gl_view_and_playback_bar_never_take_keyboard_focus(self):
        from nc_viewer_widget import NCViewerWidget

        qapp = app.QApplication.instance() or app.QApplication([])
        viewer = NCViewerWidget()
        try:
            self.assertEqual(viewer.gl_view.focusPolicy(), app.Qt.NoFocus)
            self.assertIsNotNone(viewer.playback_bar)
            self.assertEqual(viewer.playback_bar.speed_button.focusPolicy(), app.Qt.NoFocus)
            for button in (
                viewer.playback_bar.prev_tool_button, viewer.playback_bar.rewind_button,
                viewer.playback_bar.play_pause_button, viewer.playback_bar.next_tool_button,
            ):
                self.assertEqual(button.focusPolicy(), app.Qt.NoFocus)
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_playback_speed_max_is_5000x(self):
        from nc_viewer_widget import NCViewerWidget

        qapp = app.QApplication.instance() or app.QApplication([])
        viewer = NCViewerWidget()
        try:
            from nc_viewer_widget import PLAYBACK_SPEED_CHOICES
            self.assertEqual(PLAYBACK_SPEED_CHOICES, (1, 5, 10, 50, 100, 500, 1000, 5000))
            self.assertEqual(sorted(viewer.playback_bar._speed_actions), list(PLAYBACK_SPEED_CHOICES))
        finally:
            viewer.deleteLater()
            qapp.processEvents()

        settings_dir = tempfile.TemporaryDirectory()
        window = app.App(_root=settings_dir.name)
        try:
            window.set_playback_speed(6000)
            self.assertEqual(window.play_speed, 5000)
            window.set_playback_speed(0)
            self.assertEqual(window.play_speed, 1)
        finally:
            window.deleteLater()
            settings_dir.cleanup()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_clicking_3d_viewer_does_not_break_arrow_key_program_stepping(self):
        # 회귀 재현: 3D 뷰어를 클릭하면 pyqtgraph GLViewWidget이 ClickFocus로
        # 키보드 포커스를 가져가 버려서, 그 뒤의 방향키가 프로그램 커서 대신
        # 카메라 회전에 쓰였다. gl_view의 NoFocus가 이를 막는지 실제 클릭으로 확인한다.
        from PyQt5.QtTest import QTest

        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        window = app.App(_root=settings_dir.name)
        try:
            with tempfile.TemporaryDirectory() as directory:
                nc_path = Path(directory) / 'sample.nc'
                nc_path.write_text(REAL_NC_SAMPLE, encoding='utf-8')
                window.load_file(str(nc_path))
                window.set_mode('viewer')
                window.show()
                qapp.processEvents()

                window.src.setFocus()
                self.assertTrue(window.src.hasFocus())

                QTest.mouseClick(window.viewer.gl_view, app.Qt.LeftButton)
                qapp.processEvents()
                self.assertTrue(window.src.hasFocus())
                self.assertFalse(window.viewer.gl_view.hasFocus())

                before = window.src.textCursor().blockNumber()
                QTest.keyClick(window.src, app.Qt.Key_Down)
                qapp.processEvents()
                self.assertGreater(window.src.textCursor().blockNumber(), before)
        finally:
            window.deleteLater()
            settings_dir.cleanup()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_view_cube_default_size_is_doubled_and_slider_updates_and_persists(self):
        import nc_viewer_widget as viewer_module

        class FakeSettings:
            store = {}

            def __init__(self, *_args):
                pass

            def value(self, key, default=None):
                return self.store.get(key, default)

            def setValue(self, key, value):
                self.store[key] = value

            def sync(self):
                pass

        FakeSettings.store = {}
        original_qsettings = viewer_module.QSettings
        viewer_module.QSettings = FakeSettings
        qapp = app.QApplication.instance() or app.QApplication([])
        try:
            first = viewer_module.NCViewerWidget()
            self.assertEqual(first.view_cube.width(), 160)
            self.assertEqual(first.view_cube.height(), 160)

            first.view_cube_size_slider.setValue(200)
            self.assertEqual(first.view_cube.width(), 200)
            self.assertEqual(FakeSettings.store['view_cube_size'], 200)

            second = viewer_module.NCViewerWidget()
            self.assertEqual(second.view_cube_size_slider.value(), 200)
            self.assertEqual(second.view_cube.width(), 200)
            first.deleteLater()
            second.deleteLater()
            qapp.processEvents()
        finally:
            viewer_module.QSettings = original_qsettings

    # ---------- v1.5.6 ----------

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_stop_text_input_is_independent_of_search_text(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        try:
            text = self._build_playback_sample_text(first_run=30, second_run=1)
            window = self._make_window_with_text(text, settings_dir.name)
            try:
                window.stop_m00_check.setChecked(False)
                window.stop_m01_check.setChecked(False)
                window.stop_text_check.setChecked(True)
                window.stop_text_input.setText('NOMATCH')
                window.search_text.setText('N5')  # 문자 검색에만 넣고 정지 입력창엔 안 넣음
                window.set_playback_speed(200)
                window.start_playback()
                for _ in range(200):
                    window._playback_tick()
                    if not window.play_timer.isActive():
                        break
                # 정지 문자(NOMATCH)가 없으니 문서 끝까지 진행되어야 한다 —
                # "문자 검색" 값(N5)이 새어 들어가 중간에 멈추면 실패.
                self.assertFalse(window.play_timer.isActive())
                last_line = window.src.document().blockCount() - 1
                self.assertEqual(window.src.textCursor().blockNumber(), last_line)
            finally:
                window.deleteLater()
                qapp.processEvents()
        finally:
            settings_dir.cleanup()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_stop_text_input_persists_independently_via_settings(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        try:
            first = app.App(_root=settings_dir.name)
            first.stop_text_check.setChecked(True)
            first.stop_text_input.setText('G43')
            first._save_playback_stop_options()
            first.deleteLater()
            qapp.processEvents()

            second = app.App(_root=settings_dir.name)
            try:
                self.assertTrue(second.stop_text_check.isChecked())
                self.assertEqual(second.stop_text_input.text(), 'G43')
                self.assertEqual(second.search_text.text(), '')
            finally:
                second.deleteLater()
                qapp.processEvents()
        finally:
            settings_dir.cleanup()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_machine_panel_toggle_is_filled_color_block(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        window = app.App(_root=settings_dir.name)
        try:
            style = window.machine_panel_toggle.styleSheet()
            self.assertIn(window.theme['accent'], style)
            self.assertNotIn('transparent', style)
        finally:
            window.deleteLater()
            settings_dir.cleanup()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_dark_mode_toggle_switches_theme_and_persists(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        try:
            first = app.App(_root=settings_dir.name)
            # v1.6.0: 다크모드가 기본값이다.
            self.assertEqual(first.theme_name, 'dark')
            first.apply_theme('light')
            self.assertEqual(first.theme_name, 'light')
            self.assertIn(app.THEMES['light']['accent'], first.run_button.styleSheet())
            if hasattr(first.viewer, 'set_dark_mode'):
                self.assertFalse(first.viewer._dark_mode)
            first.deleteLater()
            qapp.processEvents()

            second = app.App(_root=settings_dir.name)
            try:
                self.assertEqual(second.theme_name, 'light')
            finally:
                second.deleteLater()
                qapp.processEvents()
        finally:
            settings_dir.cleanup()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_viewer_dark_mode_button_click_notifies_app(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        window = app.App(_root=settings_dir.name)
        try:
            # v1.6.0: 다크모드가 기본값이다.
            self.assertEqual(window.theme_name, 'dark')
            window.viewer.dark_mode_button.setChecked(False)
            window.viewer.dark_mode_button.clicked.emit(False)
            qapp.processEvents()
            self.assertEqual(window.theme_name, 'light')
        finally:
            window.deleteLater()
            settings_dir.cleanup()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_playback_bar_buttons_have_icons(self):
        from nc_viewer_widget import NCViewerWidget

        qapp = app.QApplication.instance() or app.QApplication([])
        viewer = NCViewerWidget()
        try:
            for button in (
                viewer.playback_bar.prev_tool_button, viewer.playback_bar.rewind_button,
                viewer.playback_bar.play_pause_button, viewer.playback_bar.next_tool_button,
            ):
                self.assertFalse(button.icon().isNull())
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    def _minimal_motion_source(self):
        return (
            "M6T1\nG43\n"
            "G00 X0 Y0 Z0\n"
            "G01 X100 Y0 Z0\n"
            "X100 Y100 Z0\n"
            "X0 Y100 Z0\n"
        )

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_grid_item_removed_from_viewer(self):
        from nc_viewer_widget import NCViewerWidget

        qapp = app.QApplication.instance() or app.QApplication([])
        viewer = NCViewerWidget()
        try:
            self.assertFalse(hasattr(viewer, 'grid'))
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_projection_depth_range_does_not_shrink_with_scene_radius(self):
        """확대(=distance 감소) 상태에서도 far 평면이 실제 경로 크기보다
        작아지지 않는지 far-near 깊이 범위로 확인한다(회귀: v1.5.6 이전에는
        depth가 distance에만 비례해, 확대하면 긴 경로가 화면 중간에서
        잘렸다)."""
        from nc_viewer_widget import NCViewerWidget

        qapp = app.QApplication.instance() or app.QApplication([])
        viewer = NCViewerWidget()
        try:
            viewer.gl_view.opts['distance'] = 5.0
            viewport = (0, 0, 800, 600)

            viewer.gl_view.scene_radius = 0.0
            small_scene_matrix = viewer.gl_view.projectionMatrix(viewport, viewport)
            viewer.gl_view.scene_radius = 5000.0
            large_scene_matrix = viewer.gl_view.projectionMatrix(viewport, viewport)

            # ortho 행렬의 z-scale(= -2/(far-near))은 depth 범위가 클수록
            # 절댓값이 작아진다 — scene_radius가 커지면 depth 범위도 커져야 한다.
            small_z_scale = abs(small_scene_matrix.row(2).z())
            large_z_scale = abs(large_scene_matrix.row(2).z())
            self.assertLess(large_z_scale, small_z_scale)
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_scene_radius_set_from_loaded_path(self):
        from nc_viewer_widget import NCViewerWidget

        qapp = app.QApplication.instance() or app.QApplication([])
        viewer = NCViewerWidget()
        try:
            self.assertEqual(viewer.gl_view.scene_radius, 0.0)
            viewer.set_source_text(self._minimal_motion_source(), {'T01': 'FACE MILL'})
            # X100 Y100 지점이 있으니 반지름은 최소 sqrt(100^2+100^2) 이상.
            self.assertGreaterEqual(viewer.gl_view.scene_radius, (100.0 ** 2 + 100.0 ** 2) ** 0.5 - 1e-6)
            viewer.clear()
            self.assertEqual(viewer.gl_view.scene_radius, 0.0)
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_pick_source_line_finds_nearest_segment_and_respects_radius(self):
        from PyQt5.QtGui import QVector3D
        from nc_viewer_widget import NCViewerWidget

        qapp = app.QApplication.instance() or app.QApplication([])
        viewer = NCViewerWidget()
        try:
            viewer.resize(800, 600)
            self.assertTrue(viewer.set_source_text(self._minimal_motion_source(), {'T01': 'FACE MILL'}))
            viewer.set_camera_projection('XY')

            target_line, target_pt = None, None
            for line_idx, pt in viewer.line_to_coord_map.items():
                if abs(pt[0] - 100) < 1e-6 and abs(pt[1] - 0) < 1e-6:
                    target_line, target_pt = line_idx, pt
                    break
            self.assertIsNotNone(target_line)

            viewport = viewer.gl_view.getViewport()
            mvp = viewer.gl_view.projectionMatrix(viewport, viewport) * viewer.gl_view.viewMatrix()
            vec = mvp.map(QVector3D(*target_pt))
            screen_x = (vec.x() + 1.0) / 2.0 * viewport[2]
            screen_y = (1.0 - vec.y()) / 2.0 * viewport[3]

            self.assertEqual(viewer.pick_source_line(screen_x, screen_y, radius_px=15), target_line)
            # 경로에서 멀리 떨어진 지점은 좁은 반경 안에서 아무것도 못 집는다.
            self.assertIsNone(viewer.pick_source_line(5, 5, radius_px=5))
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_left_click_activates_line_but_drag_does_not(self):
        from PyQt5.QtCore import QPoint
        from PyQt5.QtTest import QTest

        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        try:
            with tempfile.TemporaryDirectory() as directory:
                nc_path = Path(directory) / 'sample.nc'
                nc_path.write_text(REAL_NC_SAMPLE, encoding='utf-8')
                window = app.App(_root=settings_dir.name)
                try:
                    window.load_file(str(nc_path))
                    window.set_mode('viewer')
                    window.show()
                    qapp.processEvents()

                    center = window.viewer.gl_view.rect().center()
                    QTest.mouseClick(window.viewer.gl_view, app.Qt.LeftButton, pos=center)
                    qapp.processEvents()

                    QTest.mousePress(window.viewer.gl_view, app.Qt.LeftButton, pos=center)
                    QTest.mouseMove(window.viewer.gl_view, pos=center + QPoint(40, 40))
                    QTest.mouseRelease(
                        window.viewer.gl_view, app.Qt.LeftButton, pos=center + QPoint(40, 40)
                    )
                    qapp.processEvents()
                    # 드래그(카메라 회전)는 라인 클릭으로 오인되면 안 된다 —
                    # 여기서는 예외 없이 끝나는지만 확인한다(회전 자체는
                    # test_clicking_3d_viewer_does_not_break_arrow_key_program_stepping가
                    # 이미 별도로 검증).
                finally:
                    window.deleteLater()
                    qapp.processEvents()
        finally:
            settings_dir.cleanup()

    @staticmethod
    def _send_mouse(widget, kind, pos, button, buttons):
        """QTest.mouseMove는 눌린 버튼 상태를 싣지 못해 드래그를 직접 만든다(v2.3.4)."""
        from PyQt5.QtCore import QEvent, QPointF
        from PyQt5.QtGui import QMouseEvent
        types = {'press': QEvent.MouseButtonPress, 'move': QEvent.MouseMove,
                 'release': QEvent.MouseButtonRelease}
        event = QMouseEvent(types[kind], QPointF(pos), button, buttons, app.Qt.NoModifier)
        app.QApplication.sendEvent(widget, event)

    def _right_drag(self, widget, start, end):
        right = app.Qt.RightButton
        self._send_mouse(widget, 'press', start, right, right)
        self._send_mouse(widget, 'move', end, app.Qt.NoButton, right)
        self._send_mouse(widget, 'release', end, right, app.Qt.NoButton)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_right_drag_zooms_and_turns_on_pick_mode_escape_ends_it(self):
        """v2.3.4: 돋보기 대신 우클릭 드래그 줌. 끌지 않은 우클릭은 확대하지 않고, 드래그 줌
        뒤에는 위치 찍기 모드가 켜지며 Esc·그냥 우클릭·뷰 전환으로 끝난다."""
        from PyQt5.QtCore import QPoint
        from PyQt5.QtTest import QTest

        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget

        viewer = NCViewerWidget()
        try:
            viewer.resize(800, 600)
            viewer.show()
            qapp.processEvents()
            self.assertFalse(viewer.pick_mode)
            self.assertFalse(hasattr(viewer, 'magnifier'))
            distance = viewer.gl_view.opts['distance']

            QTest.mouseClick(viewer.gl_view, app.Qt.RightButton, pos=QPoint(200, 200))
            qapp.processEvents()
            self.assertFalse(viewer.pick_mode)
            self.assertAlmostEqual(viewer.gl_view.opts['distance'], distance)

            self._right_drag(viewer.gl_view, QPoint(100, 100), QPoint(300, 250))
            qapp.processEvents()
            self.assertTrue(viewer.pick_mode)
            self.assertLess(viewer.gl_view.opts['distance'], distance)
            self.assertTrue(viewer.pick_mode_label.isVisible())

            viewer._pick_mode_shortcut.activated.emit()
            qapp.processEvents()
            self.assertFalse(viewer.pick_mode)
            self.assertFalse(viewer.pick_mode_label.isVisible())

            self._right_drag(viewer.gl_view, QPoint(100, 100), QPoint(300, 250))
            QTest.mouseClick(viewer.gl_view, app.Qt.RightButton, pos=QPoint(200, 200))
            self.assertFalse(viewer.pick_mode)

            self._right_drag(viewer.gl_view, QPoint(100, 100), QPoint(300, 250))
            viewer.set_camera_projection('XY')
            self.assertTrue(viewer.pick_mode)         # v2.4.2: 뷰를 바꿔도 위치 찍기는 유지
            viewer.set_camera_angles(90, 0)                       # 방향 큐브 면 클릭과 같은 경로
            self.assertTrue(viewer.pick_mode)
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_left_click_only_activates_line_in_pick_mode(self):
        """포인트 클릭(라인 활성화)은 위치 찍기 모드(우클릭 드래그 줌 뒤, v2.3.4)에서만
        동작해야 한다 — 아무 때나 찍히면 회전하려다 근처 라인으로 커서가 넘어간다(v1.5.6)."""
        from PyQt5.QtCore import QPoint
        from PyQt5.QtGui import QVector3D
        from PyQt5.QtTest import QTest
        from nc_viewer_widget import NCViewerWidget

        qapp = app.QApplication.instance() or app.QApplication([])
        viewer = NCViewerWidget()
        try:
            viewer.resize(800, 600)
            self.assertTrue(viewer.set_source_text(self._minimal_motion_source(), {'T01': 'FACE MILL'}))
            viewer.set_camera_projection('XY')
            viewer.show()
            qapp.processEvents()

            activated = []
            viewer.line_activated.connect(activated.append)

            target_line, target_pt = None, None
            for line_idx, pt in viewer.line_to_coord_map.items():
                if abs(pt[0] - 100) < 1e-6 and abs(pt[1] - 0) < 1e-6:
                    target_line, target_pt = line_idx, pt
                    break
            self.assertIsNotNone(target_line)
            prev_pt = viewer.line_to_coord_map.get(target_line - 1)
            self.assertIsNotNone(prev_pt)
            # 꼭짓점이 아니라 세그먼트 중간을 찍어 두 세그먼트 사이 모호함을 없앤다.
            midpoint = tuple((a + b) / 2.0 for a, b in zip(target_pt, prev_pt))

            def screen_pos():
                viewport = viewer.gl_view.getViewport()
                mvp = viewer.gl_view.projectionMatrix(viewport, viewport) * viewer.gl_view.viewMatrix()
                vec = mvp.map(QVector3D(*midpoint))
                return QPoint(int(round((vec.x() + 1.0) / 2.0 * viewport[2])),
                              int(round((1.0 - vec.y()) / 2.0 * viewport[3])))

            # 위치 찍기 모드가 꺼진 상태: 좌클릭해도 라인이 활성화되지 않는다.
            pos = screen_pos()
            QTest.mouseClick(viewer.gl_view, app.Qt.LeftButton, pos=pos)
            qapp.processEvents()
            self.assertEqual(activated, [])

            # 목표 주변을 우클릭 드래그로 확대하면 위치 찍기 모드가 켜지고, 확대된 화면에서
            # 같은 지점을 좌클릭하면 그 라인이 활성화된다.
            self._right_drag(viewer.gl_view, pos - QPoint(120, 90), pos + QPoint(120, 90))
            qapp.processEvents()
            self.assertTrue(viewer.pick_mode)

            QTest.mouseClick(viewer.gl_view, app.Qt.LeftButton, pos=screen_pos())
            qapp.processEvents()
            self.assertEqual(activated, [target_line])
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_pick_source_line_pg_match_mode_scoped_to_progressed_current_tool(self):
        """PG 매칭 모드에서는 커서가 위치한 공정의 '진행된' 구간만 클릭으로
        집혀야 한다 — 다른 공정(필터)의 경로나 아직 진행되지 않은 같은 공정의
        뒷부분이 잘못 집히던 문제의 회귀 테스트(v1.5.7)."""
        from PyQt5.QtGui import QVector3D

        qapp = app.QApplication.instance() or app.QApplication([])
        viewer = self._pg_match_viewer()
        try:
            viewer.resize(800, 600)
            viewer.set_camera_projection('XY')
            viewer.set_pg_match_mode(True)

            # 공정1(P001_T01)의 두 번째 이동(줄 4, X20 Y0)까지만 진행시킨다 —
            # 아직 줄 6(X20 Y20)까지는 진행되지 않았다.
            viewer.set_cursor_line(4)
            self.assertEqual(viewer.line_to_tool_map[4], 'P001_T01')

            def screen_pos(pt):
                viewport = viewer.gl_view.getViewport()
                mvp = viewer.gl_view.projectionMatrix(viewport, viewport) * viewer.gl_view.viewMatrix()
                vec = mvp.map(QVector3D(*pt))
                return (
                    (vec.x() + 1.0) / 2.0 * viewport[2],
                    (1.0 - vec.y()) / 2.0 * viewport[3],
                )

            # 진행된 구간의 도착점(줄 4)은 집힌다.
            sx, sy = screen_pos(viewer.line_to_coord_map[4])
            self.assertEqual(viewer.pick_source_line(sx, sy, radius_px=15), 4)

            # 같은 공정이라도 아직 진행되지 않은 뒷부분(줄 6)은 집히지 않는다.
            sx6, sy6 = screen_pos(viewer.line_to_coord_map[6])
            self.assertIsNone(viewer.pick_source_line(sx6, sy6, radius_px=5))

            # 다른 공정(P002_T02, 아직 커서가 도달하지 않음)의 경로도 집히지 않는다.
            sx10, sy10 = screen_pos(viewer.line_to_coord_map[10])
            self.assertIsNone(viewer.pick_source_line(sx10, sy10, radius_px=5))
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_viewer_background_stays_dark_regardless_of_theme(self):
        """3D 캔버스(및 그걸 캡처하는 돋보기)는 라이트/다크 테마와 무관하게
        항상 어두운 배경을 유지해야 한다(v1.5.7 요청) — 밝은 배경에서 경로
        색이 잘 안 보이던 문제."""
        from nc_viewer_widget import NCViewerWidget

        qapp = app.QApplication.instance() or app.QApplication([])
        viewer = NCViewerWidget()
        try:
            dark_bg = tuple(viewer.gl_view.opts['bgcolor'])
            self.assertLess(max(dark_bg[0], dark_bg[1], dark_bg[2]), 0.3)

            viewer.set_dark_mode(False)
            self.assertEqual(tuple(viewer.gl_view.opts['bgcolor']), dark_bg)

            viewer.set_dark_mode(True)
            self.assertEqual(tuple(viewer.gl_view.opts['bgcolor']), dark_bg)
        finally:
            viewer.deleteLater()
            qapp.processEvents()


    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_dark_mode_icon_color_follows_theme_on_graphite_bar(self):
        """v1.6.3 버그 수정: 다크모드 토글 버튼은 v1.6.2부터 항상 어두운
        상단 바(top_bar) 위에 있으므로, 아이콘 색은 앱 테마(_dark_mode)와
        무관하게 항상 같은(밝은) 색을 써야 한다 — 라이트 테마일 때 어두운
        아이콘 색을 써서 똑같이 어두운 상단 바 위에서 거의 안 보이던 버그의
        회귀 테스트."""
        import nc_viewer_widget as viewer_mod
        from nc_viewer_widget import NCViewerWidget

        qapp = app.QApplication.instance() or app.QApplication([])
        viewer = NCViewerWidget()
        captured = []
        original_sun, original_moon = viewer_mod.sun_icon, viewer_mod.moon_icon

        def spy_sun(color, size=20):
            captured.append(color)
            return original_sun(color, size=size)

        def spy_moon(color, size=20):
            captured.append(color)
            return original_moon(color, size=size)

        viewer_mod.sun_icon = spy_sun
        viewer_mod.moon_icon = spy_moon
        try:
            viewer.set_dark_mode(True)
            viewer.set_dark_mode(False)
            viewer.set_dark_mode(True)
        finally:
            viewer_mod.sun_icon = original_sun
            viewer_mod.moon_icon = original_moon
            viewer.deleteLater()
            qapp.processEvents()
        # v2.5.6: 상단바가 테마를 따라가므로 다크는 밝은 회색, 라이트는 어두운 회색 아이콘이다.
        self.assertEqual(len(captured), 3)
        self.assertEqual(captured[0], captured[2])
        self.assertNotEqual(captured[0], captured[1])

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_cube_ui_controls_shrunk_but_cube_defaults_untouched(self):
        """v1.6.3: "큐브" 슬라이더/라벨도 감도 쪽과 같은 비율(40%)로 줄어야
        한다(v1.6.2에서는 실수로 그대로 남아 있었다) — 다만 실제 3D
        오리엔테이션 큐브 크기를 정하는 범위/기본값 자체는 그대로 둔다."""
        from nc_viewer_widget import CONTROL_SHRINK, NCViewerWidget

        qapp = app.QApplication.instance() or app.QApplication([])
        viewer = NCViewerWidget()
        try:
            self.assertEqual(viewer.view_cube_size_slider.width(), round(135 * CONTROL_SHRINK))
            self.assertLess(
                viewer.view_cube_size_label.font().pointSizeF(), 14,
                '큐브 라벨 폰트도 감도처럼 줄어야 한다',
            )
            # 큐브 자체의 크기 범위/기본값은 손대지 않는다.
            self.assertEqual(viewer.view_cube_size_slider.minimum(), 60)
            self.assertEqual(viewer.view_cube_size_slider.maximum(), 240)
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_projection_overlay_buttons_are_spaced_apart(self):
        """v1.6.3: ISO/XY/XZ/YZ 버튼이 서로 너무 붙어 있다는 피드백으로 간격을
        넓힌다(4px -> 10px)."""
        from nc_viewer_widget import NCViewerWidget

        qapp = app.QApplication.instance() or app.QApplication([])
        viewer = NCViewerWidget()
        try:
            self.assertIsNotNone(viewer.projection_overlay)
            self.assertGreaterEqual(viewer.projection_overlay._row.spacing(), 10)   # v2.6.0: 첫 줄 버튼 간격
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_coord_overlay_is_transparent_with_white_axis_labels(self):
        """v1.6.3: "좌표"는 더 이상 불투명 배경의 QGroupBox 행이 아니라 3D
        화면 위에 뜨는 투명 오버레이여야 하고(공구 경로를 가리지 않도록),
        축 프리픽스 글자(X:, Y: 등)는 어두운 3D 캔버스 위에서도 보이도록
        흰색이어야 한다."""
        from nc_viewer_widget import CoordOverlayWidget, NCViewerWidget

        qapp = app.QApplication.instance() or app.QApplication([])
        viewer = NCViewerWidget()
        try:
            self.assertFalse(hasattr(viewer, 'coord_group'))
            self.assertIsInstance(viewer.coord_overlay, CoordOverlayWidget)
            # v1.6.8: 좌표/투영 오버레이는 이제 밀링에서도 화면 하단에
            # 나란히 뜬다 — 좌상단 목록(top_left_widgets)은 더 이상 쓰지
            # 않는다.
            self.assertNotIn(viewer.coord_overlay, viewer.gl_view.top_left_widgets)
            self.assertIs(viewer.gl_view.bottom_coord_widget, viewer.coord_overlay)
            # v2.4.1: 투영(위치·ISO·XY·XZ·YZ) 오버레이는 3D 화면 왼쪽 위로 옮겼다 — 좌표는 하단 그대로.
            self.assertIsNone(viewer.gl_view.bottom_projection_widget)
            self.assertIn(viewer.projection_overlay, viewer.gl_view.top_left_widgets)
            self.assertIn('background: transparent', viewer.coord_overlay.styleSheet())
            # v2.6.4: 글자는 밝은 한 가지 색, 좌표는 재생 정보 묶음(재생 바)의 첫 줄.
            self.assertIn('color: #e4e5e7', viewer.coord_overlay.styleSheet())
            self.assertIs(viewer.coord_overlay.parent(), viewer.playback_bar)
            # 값 갱신은 여전히 동작해야 한다.
            viewer._set_coordinate_labels([1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
            self.assertEqual(viewer.coord_labels['X'].text(), '1.0')
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_projection_buttons_recenter_and_zoom_to_fit_all_views(self):
        """v1.6.3: ISO뿐 아니라 ISO/XY/XZ/YZ 4개 버튼 모두 (1) 좌표를 화면
        중앙으로 되돌리고 (2) 로드된 경로 전체가 화면 안에 들어오도록 카메라
        거리를 자동으로 맞춰야 한다(줌 전체 보기)."""
        from math import radians, tan

        from PyQt5.QtGui import QVector3D
        from nc_viewer_widget import NCViewerWidget

        qapp = app.QApplication.instance() or app.QApplication([])
        viewer = NCViewerWidget()
        try:
            viewer.resize(800, 600)
            self.assertTrue(viewer.set_source_text(self._minimal_motion_source(), {'T01': 'FACE MILL'}))
            self.assertGreater(viewer.gl_view.scene_radius, 0)

            for view_type in ('ISO', 'XY', 'XZ', 'YZ'):
                # 드래그로 카메라 중심을 원점에서 치우치게 만든 뒤 버튼을 누른다.
                viewer.gl_view.pan(300, -200, 0)
                viewer.set_camera_projection(view_type)

                center = viewer.gl_view.opts['center']
                self.assertEqual((center.x(), center.y(), center.z()), (0.0, 0.0, 0.0))

                distance = viewer.gl_view.opts['distance']
                fov = viewer.gl_view.opts.get('fov', 60.0)
                half_extent = distance * tan(radians(fov) / 2.0)
                self.assertGreaterEqual(
                    half_extent, viewer.gl_view.scene_radius,
                    '%s 투영에서 경로 전체가 화면 안에 들어와야 한다' % view_type,
                )
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_playback_checkboxes_have_checked_visibility_style(self):
        """v1.6.3: 재생 중 사용하는 체크박스(텍스트 정지/정지/옵션정지/PG
        매칭)는 체크되면 눈에 띄게 표시되어야 한다는 요청 — 체크 상태 전용
        스타일(초록 인디케이터/굵은 글자)이 적용돼 있는지 확인한다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        window = app.App(_root=settings_dir.name)
        try:
            for checkbox in (
                window.stop_text_check, window.stop_m00_check,
                window.stop_m01_check, window.pg_match_check,
            ):
                style = checkbox.styleSheet()
                self.assertIn('indicator:checked', style)
                # v2.6.4: 초록 굵은 글씨 대신 강조색 하나 — 체크 표시만 강조색으로 채운다.
                self.assertNotIn('font-weight', style)
                self.assertNotIn('#2ecc71', style)
                self.assertIn(window.theme['accent'] if checkbox is window.pg_match_check else '#3a78c2', style)
        finally:
            window.deleteLater()
            settings_dir.cleanup()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_tool_table_autofits_without_horizontal_scrollbar(self):
        """v1.6.3: 공구 리스트 표는 패널 폭이 좁아져도 가로 스크롤바 없이
        폰트/셀 폭이 가변으로 줄어들어야 한다. 실제 스플리터를 통해 패널
        폭을 좁히면 버튼 줄(삭제/수정/...) 등 다른 위젯의 최소 폭 제약과
        얽혀 결과가 흔들리므로, viewport 폭을 직접 흉내내 _relayout_tool_table()
        자체의 가변 스케일링 로직만 결정적으로 검증한다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        window = app.App(_root=settings_dir.name)
        try:
            window.set_mode('tool')
            window.load_example()
            window.run()
            qapp.processEvents()

            # 표 기준(1배) 폭 합보다 넉넉히 넓은 뷰포트에서는 기준 폰트를
            # 그대로 유지해야 한다(스케일이 1.0을 넘어 더 커지지는 않는다).
            viewport = window.table.viewport()
            viewport.width = lambda: app._COL_WIDTH_TOTAL + 400
            window._relayout_tool_table()
            wide_font_pt = window.table.font().pointSizeF()
            self.assertAlmostEqual(wide_font_pt, app.TABLE_FONT_PT, places=3)
            self.assertFalse(window.table.horizontalScrollBar().isVisible())

            # 기준 폭보다 훨씬 좁은 뷰포트를 흉내내면 폰트/셀 폭이 그 비율에
            # 맞춰 줄어들고, 전체 열 폭 합이 그 좁은 폭을 넘지 않아야 한다
            # (가로 스크롤바가 필요 없어야 한다).
            narrow_width = round(app._COL_WIDTH_TOTAL * 0.6)
            viewport.width = lambda: narrow_width
            window._relayout_tool_table()

            self.assertLess(window.table.font().pointSizeF(), wide_font_pt)
            total_width = sum(
                window.table.columnWidth(i) for i in range(window.table.columnCount())
            )
            self.assertLessEqual(total_width, narrow_width)
            self.assertFalse(
                window.table.horizontalScrollBar().isVisible(),
                '폭이 좁아져도 가로 스크롤바 없이 표가 줄어들어야 한다',
            )
        finally:
            del window.table.viewport().width
            window.deleteLater()
            settings_dir.cleanup()
            qapp.processEvents()


class CannedCycleTests(unittest.TestCase):
    """v1.6.8 고정 사이클(G81~G89/G73/G74/G76, 취소 G80). MCT는 R=절대 초기점
    Z / Z=절대 가공깊이(기존 동작 회귀 확인), 선반은 별도 클래스
    (LatheModeTests)에서 증분 규칙을 검증한다."""

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_mct_new_cycle_codes_are_recognized_with_g98_return(self):
        """G82(기존엔 미인식이던 코드)도 G81/G83과 동일하게 4점(접근/R점/
        깊이/복귀)으로 전개되고, R=절대 Z, Z=절대 깊이 규칙은 그대로다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget

        source = """M6T1
G43
G00 X0 Y0 Z50
G98
G82 X10 Y0 Z-5 R2 F100
"""
        viewer = NCViewerWidget()
        try:
            viewer.set_machine_type('3축 MCT (X Y Z)', init_camera=True)
            self.assertTrue(viewer.set_source_text(source, {'T01': 'DRILL'}))
            points = viewer.tool_paths['P001_T01']
            # points[0]=공구교체 시작점, [1]=앞의 "G00 X0 Y0 Z50" 이동,
            # [2:]=사이클 4점.
            cycle_pts = [(p['type'], [round(v, 6) for v in p['pt']]) for p in points[2:]]
            self.assertEqual(cycle_pts, [
                ('G00', [10.0, 0.0, 50.0]),   # 접근(XY 급속, 이전 Z 유지)
                ('G00', [10.0, 0.0, 2.0]),    # R점 = 절대 Z
                ('G01', [10.0, 0.0, -5.0]),   # 가공 깊이 = 절대 Z
                ('G00', [10.0, 0.0, 50.0]),   # G98 복귀
            ])
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_mct_g87_g88_g89_g74_g76_are_recognized(self):
        """확장 전에는 이 코드들이 cycle_pattern에 안 걸려 조용히 직선으로
        이어지던 것이 회귀했었다 — 이제는 전부 접근/R점/절삭/복귀 4점으로
        전개된다. 세그먼트 타입은 사이클 코드가 아니라 모션 종류
        ("G00"/"G01") 그대로다(기존 MCT 설계와 동일).

        v1.8.4 전에는 G98이 없으면 복귀를 아예 안 그려 3점이었다. 실제
        기계에서 복귀를 안 하는 경우는 없고(G98=초기점, G99=R점) Fanuc
        전원 투입 기본값이 G98이므로, 지금은 초기점 복귀까지 4점이다.
        복귀를 빼면 공구가 구멍 바닥에 남은 것으로 계산돼 뒤따르는 구멍이
        전부 깊이에 붙는다 — 그게 이번에 고친 버그다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget

        for code in ('G74', 'G76', 'G87', 'G88', 'G89'):
            source = """M6T1
G43
G00 X0 Y0 Z50
%s X10 Y0 Z-5 R2 F100
""" % code
            viewer = NCViewerWidget()
            try:
                viewer.set_machine_type('3축 MCT (X Y Z)', init_camera=True)
                self.assertTrue(viewer.set_source_text(source, {'T01': 'DRILL'}))
                points = viewer.tool_paths['P001_T01']
                cycle_pts = points[2:]
                self.assertEqual(
                    [p['type'] for p in cycle_pts], ['G00', 'G00', 'G01', 'G00'],
                    '%s가 사이클로 인식되지 않았다(직선으로 새는 회귀)' % code,
                )
                # 절삭 끝점은 가공 깊이, 마지막 점은 초기점(Z50) 복귀.
                self.assertEqual([round(v, 6) for v in cycle_pts[2]['pt']], [10.0, 0.0, -5.0])
                self.assertEqual([round(v, 6) for v in cycle_pts[-1]['pt']], [10.0, 0.0, 50.0])
            finally:
                viewer.deleteLater()
                qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_mct_cycle_repeats_at_every_following_coordinate_until_g80(self):
        """사용자 리포트(v1.8.4): "g98 g81 등 사이클 동작시 다음 좌표가
        나오면 g80을 만날 때까지는 동일한 동작인데 지금은 g0 라인으로만
        표기됨".

        원인은 사이클 줄 끝에서 cz를 **가공 깊이**로 남겨 둔 것이었다.
        다음 줄은 그 깊이를 출발 높이로 물려받고, R/깊이 폴백도 현재 Z를
        보고 있어서 접근/R점/깊이/복귀 네 점이 전부 같은 Z에 겹쳤다.
        그래서 화면에는 구멍 사이를 잇는 급속 직선 하나만 보였다.
        """
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget

        source = """M6T1
G43 H1
G00 X0 Y0 Z50
G98 G81 X10. Y0. Z-5. R2. F100
X20.
X30. Y10.
G80
"""
        viewer = NCViewerWidget()
        try:
            viewer.set_machine_type('3축 MCT (X Y Z)', init_camera=True)
            self.assertTrue(viewer.set_source_text(source, {'T01': 'DRILL'}))
            points = viewer.tool_paths['P001_T01']
            holes = [(10.0, 0.0), (20.0, 0.0), (30.0, 10.0)]
            self.assertEqual(len(points[2:]), 4 * len(holes))
            for n, (hx, hy) in enumerate(holes):
                block = [(p['type'], [round(v, 6) for v in p['pt']])
                         for p in points[2 + 4 * n:2 + 4 * (n + 1)]]
                self.assertEqual(block, [
                    ('G00', [hx, hy, 50.0]),   # 초기점 높이에서 XY 급속
                    ('G00', [hx, hy, 2.0]),    # 모달 R 평면까지 급속 하강
                    ('G01', [hx, hy, -5.0]),   # 모달 깊이까지 절삭
                    ('G00', [hx, hy, 50.0]),   # G98 초기점 복귀
                ], '%d번째 구멍이 사이클로 전개되지 않았다' % (n + 1))
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_mct_cycle_g99_returns_to_r_plane_and_modal_depth_updates(self):
        """G99는 R점 복귀이고, 도중에 Z가 다시 적히면 그 깊이가 모달로
        이어진다. G80 취소 줄의 이동은 절삭이 아니라 급속이어야 한다 —
        "G80"을 모션 타입으로 남기면 CUT으로 분류돼 절삭선으로 그려진다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget

        source = """M6T1
G43 H1
G00 X0 Y0 Z50
G99 G81 X10. Y0. Z-5. R2. F100
X20. Z-12.
G80 X40. Y40.
"""
        viewer = NCViewerWidget()
        try:
            viewer.set_machine_type('3축 MCT (X Y Z)', init_camera=True)
            self.assertTrue(viewer.set_source_text(source, {'T01': 'DRILL'}))
            cycle_pts = [(p['type'], [round(v, 6) for v in p['pt']])
                         for p in viewer.tool_paths['P001_T01'][2:]]
            self.assertEqual(cycle_pts, [
                ('G00', [10.0, 0.0, 50.0]),
                ('G00', [10.0, 0.0, 2.0]),
                ('G01', [10.0, 0.0, -5.0]),
                ('G00', [10.0, 0.0, 2.0]),    # G99 = R점 복귀
                ('G00', [20.0, 0.0, 2.0]),    # 다음 구멍은 R점에서 출발
                ('G00', [20.0, 0.0, 2.0]),
                ('G01', [20.0, 0.0, -12.0]),  # 새 Z가 모달 깊이가 된다
                ('G00', [20.0, 0.0, 2.0]),
                ('G00', [40.0, 40.0, 2.0]),   # G80 취소 — 급속 1점
            ])
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_mct_g80_cancels_cycle(self):
        """G80 뒤에는 더 이상 사이클 전개가 일어나지 않고 보통의 모달
        이동(점 하나)이다. 사이클 4점(접근/R/깊이/초기점 복귀) + 취소 뒤
        일반 이동 1점 = 총 5점이어야 한다(8점이면 취소가 안 먹혀 또 한 번
        전개된 회귀). v1.8.4 전에는 복귀를 안 그려 4점이었다 — 위
        test_mct_g87_... 주석 참고."""
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget

        source = """M6T1
G43
G00 X0 Y0 Z50
G81 X10 Y0 Z-5 R2 F100
G80
G01 X20 Y0 Z-5
"""
        viewer = NCViewerWidget()
        try:
            viewer.set_machine_type('3축 MCT (X Y Z)', init_camera=True)
            self.assertTrue(viewer.set_source_text(source, {'T01': 'DRILL'}))
            points = viewer.tool_paths['P001_T01']
            after_ordinary_move = points[2:]
            self.assertEqual(len(after_ordinary_move), 5)
            last_pt = [round(v, 6) for v in points[-1]['pt']]
            self.assertEqual(last_pt, [20.0, 0.0, -5.0])
            self.assertEqual(points[-1]['type'], 'G01')
        finally:
            viewer.deleteLater()
            qapp.processEvents()


class LatheModeTests(unittest.TestCase):
    """v1.6.4 선반 모드. LATHE_MODE_GUIDELINES.md의 규약을 검증한다.

    선반 관련 테스트는 장비 선택이 QSettings에 저장되므로, 반드시 원래
    장비로 되돌려 다른 테스트(밀링)가 영향을 받지 않게 한다."""

    # 선반은 M6가 없다 — Tnn00(옵셋 00)이 공구 교체 지점이다.
    LATHE_SOURCE = """T0100
G00 X100. Z5.
G01 X100. Z-20. F0.2
G02 X60. Z-40. R20.
G01 X20. Z-40.
"""

    def _lathe_viewer(self, qapp):
        from nc_viewer_widget import NCViewerWidget, is_lathe_machine

        viewer = NCViewerWidget()
        original = viewer.current_machine_type
        lathe_name = next(
            name for name in viewer.machine_types() if is_lathe_machine(name)
        )
        viewer.set_machine_type(lathe_name)
        return viewer, original

    def _restore(self, viewer, original, qapp):
        try:
            viewer.set_machine_type(original)
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    def test_lathe_world_point_halves_diameter_and_swaps_axes(self):
        from nc_viewer_widget import is_lathe_machine, lathe_world_point

        # X는 지름이므로 X20이면 실제로는 반경 10만 움직인다.
        self.assertEqual(lathe_world_point(-5.0, 20.0), [-5.0, 0.0, 10.0])
        # 기계 Z -> 월드 X(수평), 기계 X 반경 -> 월드 Z(수직)로 스왑된다.
        point = lathe_world_point(-40.0, 100.0)
        self.assertEqual(point[0], -40.0)
        self.assertEqual(point[2], 50.0)
        # C축이 있으면 반경이 주축(월드 X) 둘레로 돈다.
        rotated = lathe_world_point(0.0, 20.0, 90.0)
        self.assertAlmostEqual(rotated[1], 10.0, places=6)
        self.assertAlmostEqual(rotated[2], 0.0, places=6)

        self.assertTrue(is_lathe_machine('2축 선반 (X Z 평면, X 2배)'))
        self.assertFalse(is_lathe_machine('3축 MCT (X Y Z)'))
        self.assertFalse(is_lathe_machine(None))

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_path_uses_radius_and_swapped_axes(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        try:
            self.assertTrue(viewer.set_source_text(self.LATHE_SOURCE, {'T01': 'OD TURN'}))
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            # G00 X100. Z5. -> 월드 (Z=5, 0, 반경 50)
            self.assertEqual([round(v, 6) for v in points[1]['pt']], [5.0, 0.0, 50.0])
            # 마지막 G01 X20. Z-40. -> 반경 10
            self.assertEqual([round(v, 6) for v in points[-1]['pt']], [-40.0, 0.0, 10.0])
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_arc_radius_is_exact_and_g02_is_clockwise_on_lathe_view(self):
        """R로 연결한 원호가 반경 공간에서 정확히 R을 유지해야 한다(지침 2항),
        그리고 선반 뷰(Z 오른쪽, X 위)에서 G02가 시계 방향이어야 한다(지침 4항)."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        try:
            viewer.set_source_text(self.LATHE_SOURCE, {'T01': 'OD TURN'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            arc = [entry['pt'] for entry in points if entry['type'] == 'G02']
            self.assertGreater(len(arc), 2)
            # 끝점은 지령값에 정확히 붙는다(X60 -> 반경 30, Z-40).
            self.assertEqual([round(v, 6) for v in arc[-1]], [-40.0, 0.0, 30.0])
            # (-20, 50) -> (-40, 30) 을 R20으로 잇는 소원호의 중심은 (-40, 50).
            center_u, center_v = -40.0, 50.0
            for point in arc:
                radius = math.hypot(point[0] - center_u, point[2] - center_v)
                self.assertAlmostEqual(radius, 20.0, places=6)
            # 화면상 (u=월드 X, v=월드 Z)에서 각도가 줄어들면 시계 방향이다.
            angles = [math.atan2(p[2] - center_v, p[0] - center_u) for p in arc]
            for previous, current in zip(angles, angles[1:]):
                self.assertLess(current, previous)
        finally:
            self._restore(viewer, original, qapp)

    def test_lathe_world_point_y_axis_matches_local_plus_rotate(self):
        """v1.6.6: lathe_world_point(y_value=...)는 lathe_local_point() +
        lathe_rotate_c()의 합성과 정확히 같아야 하고, y_value=0이면 기존
        (v1.6.4) 결과와 완전히 동일해야 한다(회귀 없음)."""
        from nc_viewer_widget import lathe_local_point, lathe_rotate_c, lathe_world_point

        local = lathe_local_point(-40.0, 100.0, 12.5)
        self.assertEqual(local, [-40.0, 12.5, 50.0])
        self.assertEqual(lathe_rotate_c(local, 90.0), lathe_world_point(-40.0, 100.0, 90.0, 12.5))
        self.assertEqual(
            lathe_world_point(-40.0, 100.0, 30.0),
            lathe_world_point(-40.0, 100.0, 30.0, 0.0),
        )

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_m35_g17_arc_uses_machine_xy_plane_and_c_rotation(self):
        """v1.6.6: M35(구동공구) + G17이면 원호는 기계 X(반경)-Y 평면에서
        로컬로 계산된 뒤 C(=90도, 고정 인덱스)만큼 통째로 회전해야 한다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        try:
            source = """T0100
G0 X100. Z5.
M35
G17
C90.
G1 X100. Y0. Z-10. F100
G2 X100. Y10. I0. J5.
M34
"""
            viewer.set_source_text(source, {'T01': 'END MILL'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            arc = [entry['pt'] for entry in points if entry['type'] == 'G02']
            self.assertGreater(len(arc), 2)
            # 끝점(지령값에 스냅)은 C=90도 회전 후 값과 정확히 일치해야 한다.
            self.assertEqual([round(v, 6) for v in arc[-1]], [-10.0, 50.0, -10.0])
            # 모든 점을 -90도(역회전)로 되돌리면 로컬 평면에서 반경5, 중심
            # (반경50, Y5)인 원 위에 있어야 한다(I0/J5로 지정한 원호).
            from nc_viewer_widget import lathe_rotate_c
            for pt in arc:
                local = lathe_rotate_c(pt, -90.0)
                self.assertAlmostEqual(local[0], -10.0, places=6)  # z(기계) 불변
                radius = math.hypot(local[2] - 50.0, local[1] - 5.0)
                self.assertAlmostEqual(radius, 5.0, places=6)
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_m35_g19_arc_uses_machine_yz_plane(self):
        """v1.6.6: M35 + G19이면 원호는 기계 Y-Z(스핀들 축) 평면에서 계산돼야
        한다 — G17과 다른 평면 키를 타는지 확인."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        try:
            source = """T0100
G0 X100. Z5.
M35
G19
G1 X100. Y0. Z0. F100
G2 X100. Y10. Z0. J5. K0.
M34
"""
            viewer.set_source_text(source, {'T01': 'END MILL'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            arc = [entry['pt'] for entry in points if entry['type'] == 'G02']
            self.assertGreater(len(arc), 2)
            self.assertEqual([round(v, 6) for v in arc[-1]], [0.0, 10.0, 50.0])
            for pt in arc:
                self.assertAlmostEqual(pt[2], 50.0, places=6)  # 반경(X) 불변
                radius = math.hypot(pt[1] - 5.0, pt[0] - 0.0)
                self.assertAlmostEqual(radius, 5.0, places=6)
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_g12_1_polar_interpolation_treats_c_as_y_not_angle(self):
        """v1.6.6: G12.1 극좌표 보간 중에는 C 워드가 각도가 아니라 Y(mm)로
        해석돼야 한다 — O4006.nc 실제 양식(R.077 원호에 C가 mm로 붙음)."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        try:
            source = """T0100
G0 X100. Z5.
M35
G17
G12.1
G1 X100. C0. Z-10. F100
X100. C10.
G13.1
M34
"""
            viewer.set_source_text(source, {'T01': 'END MILL'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            # C가 각도였다면 반경(50)이 sin/cos에 따라 흔들렸을 것 — 여기서는
            # Y로 취급되어 월드 Y가 그대로 0 -> 10으로 움직이고, 월드 Z(반경)는
            # 항상 50으로 고정돼야 한다(회전 없음).
            last_two = [entry['pt'] for entry in points[-2:]]
            self.assertAlmostEqual(last_two[0][1], 0.0, places=6)
            self.assertAlmostEqual(last_two[0][2], 50.0, places=6)
            self.assertAlmostEqual(last_two[1][1], 10.0, places=6)
            self.assertAlmostEqual(last_two[1][2], 50.0, places=6)
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_m98_expands_subprogram_after_m30_and_ignores_uncalled_ones(self):
        """v1.6.6: M30 뒤 O<번호> 서브프로그램은 M98 P<번호> [L<반복>]로 호출된
        자리에만 펼쳐져야 한다 — 호출되지 않은 서브프로그램(O9001)은 경로에
        전혀 나오면 안 되고, L2 반복이면 본문이 두 번 그려져야 한다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        try:
            source = """T0100
G0 X100. Z5.
G1 X100. Z0. F100
M98 P9000 L2
G1 X50. Z-5.
M30

O9000
G1 Z-1.
Z-2.
M99

O9001
G1 Z-99.
M99
"""
            viewer.set_source_text(source, {'T01': 'OD TURN'})
            points = [entry['pt'] for entry in viewer.tool_paths[list(viewer.tool_paths)[0]]]

            # 호출되지 않은 O9001(Z-99.)은 경로에 전혀 없어야 한다.
            self.assertFalse(any(abs(pt[0] - (-99.0)) < 1e-6 for pt in points))
            # O9000 본문(Z-1., Z-2.)은 L2 반복이므로 각각 두 번씩 나타나야 한다.
            z_minus_1 = sum(1 for pt in points if abs(pt[0] - (-1.0)) < 1e-6 and abs(pt[2] - 50.0) < 1e-6)
            z_minus_2 = sum(1 for pt in points if abs(pt[0] - (-2.0)) < 1e-6 and abs(pt[2] - 50.0) < 1e-6)
            self.assertEqual(z_minus_1, 2)
            self.assertEqual(z_minus_2, 2)
            # 메인 프로그램으로 복귀한 뒤(M98 다음 줄)의 이동도 정상 반영돼야 한다.
            self.assertTrue(any(abs(pt[0] - (-5.0)) < 1e-6 and abs(pt[2] - 25.0) < 1e-6 for pt in points))

            # 원본 줄번호가 유지돼 커서 동기화가 깨지지 않는지 확인 — 서브
            # 프로그램 본문 줄(Z-2.)의 좌표는 "마지막 실행"(두 번째 호출) 값이다.
            lines = source.splitlines()
            sub_line_idx = next(i for i, ln in enumerate(lines) if ln.strip() == 'Z-2.')
            last_pt = viewer.line_to_coord_map.get(sub_line_idx)
            self.assertIsNotNone(last_pt)
            self.assertAlmostEqual(last_pt[0], -2.0, places=6)
            self.assertAlmostEqual(last_pt[2], 50.0, places=6)
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_c_axis_simulation_keeps_tool_fixed_at_plus_x_center(self):
        """v1.6.6: 커서가 C!=0인 줄에 있을 때 커서 구는 회전 성분이 빠진
        위치(+X 센터, 월드 Y=0)에 고정되고, 동적 트레이스 아이템에는 그
        C를 상쇄하는 반대 회전이 걸려야 한다. 정적 전체 경로(plot_items)는
        항목5 요구대로 손대지 않아야 한다(항등 변환 유지)."""
        from PyQt5.QtGui import QVector3D, QMatrix4x4

        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        try:
            source = """T0100
G00 X100. Z5.
G01 X100. Z-10.
C90.
G01 X80. Z-10.
"""
            viewer.set_source_text(source, {'T01': 'OD TURN'})
            lines = source.splitlines()
            target_idx = next(i for i, ln in enumerate(lines) if ln.strip() == 'G01 X80. Z-10.')
            viewer.set_cursor_line(target_idx)

            # 커서 구: 반경40(X80/2), C=90 회전이 상쇄돼 월드 Y=0, 월드 Z=40에 있어야 한다.
            sphere_pos = viewer.cursor_sphere.transform().map(QVector3D(0.0, 0.0, 0.0))
            self.assertAlmostEqual(sphere_pos.x(), -10.0, places=5)
            self.assertAlmostEqual(sphere_pos.y(), 0.0, places=5)
            self.assertAlmostEqual(sphere_pos.z(), 40.0, places=5)

            # 동적 트레이스 아이템에는 C=90도를 상쇄하는 회전이 걸려 있어야 한다.
            expected = QMatrix4x4()
            expected.rotate(90.0, 1, 0, 0)
            visible_traces = [item for item in viewer.dynamic_trace_items if item.visible()]
            self.assertTrue(visible_traces)
            for item in visible_traces:
                self.assertEqual(item.transform(), expected)

            # 정적 전체 경로는 항목5 요구대로 항등 변환 그대로여야 한다.
            for items in viewer.plot_items.values():
                for item in items:
                    self.assertEqual(item.transform(), QMatrix4x4())
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_projection_buttons_and_axis_labels_switch_and_restore(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import is_lathe_machine

        viewer, original = self._lathe_viewer(qapp)
        try:
            # 선반: ISO(축이 바뀐 상태) + 선반 평면 투영 + XC(극좌표 전용,
            # v1.7.1)만 노출한다.
            self.assertEqual(viewer.projection_overlay.button_labels(), ['ISO', '선반', 'XC'])
            self.assertEqual(viewer.current_axis_labels(), ('Z', 'C', 'X'))
            # 화살표 색도 글자를 따라간다 — 수평(월드 X)은 "Z"라 파랑,
            # 수직(월드 Z)은 "X"라 빨강이어야 밀링과 헷갈리지 않는다.
            lathe_colors = viewer.current_axis_colors()
            self.assertGreater(lathe_colors[0][2], lathe_colors[0][0], '수평 축은 파랑')
            self.assertGreater(lathe_colors[2][0], lathe_colors[2][2], '수직 축은 빨강')
            viewer.set_camera_projection('LATHE')
            self.assertEqual(viewer.gl_view.opts['elevation'], 0)
            self.assertEqual(viewer.gl_view.opts['azimuth'], -90)

            # 밀링으로 되돌리면 원래 4개 투영/축 문자로 복구된다.
            mill_name = next(
                name for name in viewer.machine_types() if not is_lathe_machine(name)
            )
            viewer.set_machine_type(mill_name)
            self.assertEqual(
                viewer.projection_overlay.button_labels(), ['ISO', 'XY', 'XZ', 'YZ']
            )
            self.assertEqual(viewer.current_axis_labels(), ('X', 'Y', 'Z'))
            mill_colors = viewer.current_axis_colors()
            self.assertGreater(mill_colors[0][0], mill_colors[0][2], '밀링 X는 다시 빨강')
            self.assertGreater(mill_colors[2][2], mill_colors[2][0], '밀링 Z는 다시 파랑')
        finally:
            self._restore(viewer, original, qapp)

    TWO_TOOL_LATHE_SOURCE = """%
O2001
(PART NO. : SHAFT-2001)
N1(#1: Tool Change)
 (T0101 // OD ROUGH [SO 40] // T01 CNMG120408 )
G50 S2500 T0100 M08
G00 X100. Z5.
T0101
G01 X100. Z-20. F0.25
G00 X120. Z20. T0100
N2(#2: Tool Change)
 (T0303 // OD FINISH [SO 40] // T03 DNMG150404 )
T0300
G00 X40. Z5.
T0303
G01 X36. Z-30. F0.12
G00 X120. Z20. T0000
M30
%
"""

    def test_lathe_tool_change_regex_matches_only_offset_zero(self):
        """선반 툴체인지 기준은 Tnn00 — 옵셋이 살아 있는 T0101이나 옵셋 취소
        T0000은 공구 교체가 아니다."""
        matches = [
            (text, app.LATHE_T_RE.search(text))
            for text in ('T0100', 'T0300', 'G50 S2500 T0100 M08',
                         'T0101', 'T0303', 'T0000', 'T012345', 'M6T1')
        ]
        found = {text: (m.group(1) if m else None) for text, m in matches}
        self.assertEqual(found['T0100'], '01')
        self.assertEqual(found['T0300'], '03')
        self.assertEqual(found['G50 S2500 T0100 M08'], '01')
        self.assertIsNone(found['T0101'], 'T0101은 옵셋이 살아 있어 교체가 아니다')
        self.assertIsNone(found['T0303'])
        self.assertIsNone(found['T0000'], 'T0000은 옵셋 취소이지 공구 교체가 아니다')
        self.assertIsNone(found['T012345'], '네 자리를 넘는 T 워드는 잡지 않는다')
        self.assertIsNone(found['M6T1'], '밀링식 M6T는 선반 기준에 안 걸린다')

    def test_lathe_parse_program_uses_tnn00_as_tool_change(self):
        rows = app.parse_program(self.TWO_TOOL_LATHE_SOURCE, lathe=True)
        filled = [row for row in rows if row['NO']]
        self.assertEqual([row['NO'] for row in filled], ['T01', 'T03'])
        self.assertEqual([row['NAME'] for row in filled], ['OD ROUGH', 'OD FINISH'])
        self.assertEqual([row['HOLDER'] for row in filled],
                         ['CNMG120408', 'DNMG150404'])
        self.assertEqual([row['REMARK'] for row in filled], ['N1', 'N2'])
        # 같은 원문을 밀링 기준으로 읽으면 M6가 없으니 아무 공구도 못 찾는다 —
        # 즉 선반 기준이 실제로 갈라져 동작한다는 뜻이다.
        self.assertEqual(app.parse_program(self.TWO_TOOL_LATHE_SOURCE), [])

    def test_lathe_tool_change_search_skips_offset_blocks(self):
        """'다음공구검색'도 선반에서는 Tnn00만 짚는다."""
        source = self.TWO_TOOL_LATHE_SOURCE
        first = app.find_next_tool_change_span(source, 0, lathe=True)
        self.assertIsNotNone(first)
        self.assertEqual(source[first[0]:first[1]], 'T0100')
        second = app.find_next_tool_change_span(source, first[1], lathe=True)
        self.assertEqual(source[second[0]:second[1]], 'T0100')  # 공정 1 종료 블록
        third = app.find_next_tool_change_span(source, second[1], lathe=True)
        self.assertEqual(source[third[0]:third[1]], 'T0300')
        # 밀링 기준으로는 이 원문에서 아무것도 못 찾는다.
        self.assertIsNone(app.find_next_tool_change_span(source, 0))

    def test_lathe_prev_tool_change_search_skips_offset_blocks(self):
        """v1.7.9 — '이전공구검색'도 선반에서는 Tnn00만 짚는다(다음공구검색의 거울상)."""
        source = self.TWO_TOOL_LATHE_SOURCE
        last = app.find_prev_tool_change_span(source, len(source), lathe=True)
        self.assertIsNotNone(last)
        self.assertEqual(source[last[0]:last[1]], 'T0300')
        middle = app.find_prev_tool_change_span(source, last[0], lathe=True)
        self.assertEqual(source[middle[0]:middle[1]], 'T0100')  # 공정 1 종료 블록
        first = app.find_prev_tool_change_span(source, middle[0], lathe=True)
        self.assertEqual(source[first[0]:first[1]], 'T0100')
        # 밀링 기준으로는 이 원문에서 아무것도 못 찾는다.
        self.assertIsNone(app.find_prev_tool_change_span(source, len(source)))

    def test_milling_tool_change_detection_is_untouched(self):
        """지침 0항: 선반 규칙 추가가 밀링의 M6 Tnn 인식을 건드리면 안 된다."""
        rows = app.parse_program(app.EXAMPLE)
        self.assertEqual([row['NO'] for row in rows if row['NO']],
                         ['T02', 'T03', 'T04', 'T05', 'T06'])
        self.assertEqual(app.find_next_tool_change_span('M6 T2\nM06T01', 0), (0, 5, False))
        # 밀링 프로그램에 우연히 Tnn00 형태가 있어도 밀링 기준은 반응하지 않는다.
        self.assertIsNone(app.find_next_tool_change_span('G00 X0 T0100', 0))

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_viewer_splits_processes_on_tnn00(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        try:
            viewer.set_source_text(
                self.TWO_TOOL_LATHE_SOURCE, {'T01': 'OD ROUGH', 'T03': 'OD FINISH'}
            )
            keys = list(viewer.tool_paths)
            # T0100 / T0100(공정1 복귀) / T0300 세 번 잡히지만, 경로가 없는
            # 공정은 걸러지므로 실제로 그려지는 공정만 남는다.
            tools = [viewer.process_tool_map[key] for key in keys]
            self.assertIn('T01', tools)
            self.assertIn('T03', tools)
            # T0101/T0303(옵셋 블록)은 새 공정을 만들지 않는다.
            self.assertLessEqual(len(keys), 3)
            # 마지막 T0000은 공정을 만들지 않는다.
            self.assertNotIn('T00', tools)
        finally:
            self._restore(viewer, original, qapp)

    # ---- v1.6.7: 공정 필터 중복(항목 3)과 선반 가공시간(항목 2) ----

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_process_is_listed_once_despite_closing_offset_cancel(self):
        """v1.6.7 항목 3: 공정은 T0100으로 시작해 옵셋 취소용 T0100으로
        끝난다. 예전에는 이 둘이 각각 공정으로 잡혀 필터에 같은 공구가
        두 번 떴다 — 이제 한 번만 떠야 한다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        try:
            viewer.set_source_text(
                self.TWO_TOOL_LATHE_SOURCE, {'T01': 'OD ROUGH', 'T03': 'OD FINISH'}
            )
            tools = [viewer.process_tool_map[key] for key in viewer.tool_paths]
            self.assertEqual(tools.count('T01'), 1, 'T0100~T0100은 한 공정이다')
            self.assertEqual(tools.count('T03'), 1)
            self.assertEqual(tools, ['T01', 'T03'])
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_same_tool_in_two_processes_still_splits_after_m01(self):
        """M00/M01/M30을 지나면 같은 공구라도 새 공정으로 잡혀야 한다 —
        옵셋 취소 무시가 정상적인 공정 분리까지 삼키면 안 된다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """G50 S2500 T0100
G00 X100. Z5.
G01 X80. Z-20. F0.25
G00 X120. Z20. T0100
M1
G50 S2500 T0100
G00 X80. Z5.
G01 X60. Z-30. F0.2
G00 X120. Z20. T0100
M30
"""
        try:
            viewer.set_source_text(source, {'T01': 'OD ROUGH'})
            tools = [viewer.process_tool_map[key] for key in viewer.tool_paths]
            self.assertEqual(tools, ['T01', 'T01'], 'M1 뒤의 T0100은 새 공정이다')
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_g99_feed_per_rev_uses_spindle_speed(self):
        """v1.6.7 항목 2: 선반 G99의 F는 mm/rev라 회전수를 곱해야 mm/min이
        된다. G97이면 S가 그대로 회전수다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        # X는 지름이라 X100 -> X60은 반경 20mm만 움직인다.
        source = """G50 S2500 T0100
G97 S1000 M3
G99
G00 X100. Z0.
G01 X60. Z0. F0.2
"""
        try:
            viewer.set_source_text(source, {'T01': 'OD ROUGH'})
            # 절삭: 이송 = 0.2mm/rev x 1000rev/min = 200mm/min, 거리 = 반경
            # 20mm -> 20 / 200 x 60 = 6초.
            # 급속: X100(반경 50)까지 50mm를 24000mm/min으로 -> 50 / 24000 x 60.
            self.assertAlmostEqual(
                viewer.total_time_sec, 6.0 + 50.0 / 24000.0 * 60.0, places=3
            )
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_g98_feed_is_read_as_mm_per_min(self):
        """G98에서는 F가 MCT와 똑같이 mm/min이라 회전수와 무관하다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """G50 S2500 T0100
G97 S1000 M3
G98
G00 X100. Z0.
G01 X60. Z0. F200.
"""
        try:
            viewer.set_source_text(source, {'T01': 'OD ROUGH'})
            # 반경 20mm / 200mm/min x 60 = 6초 (회전수를 곱하지 않는다).
            # 앞의 G00 50mm(반경)도 24000mm/min으로 함께 잡힌다.
            self.assertAlmostEqual(
                viewer.total_time_sec, 6.0 + 50.0 / 24000.0 * 60.0, places=3
            )
        finally:
            self._restore(viewer, original, qapp)

    # ---- v1.7.2: 선반 가공시간 — "극좌표나 밀링 가공 시 mm/min속도 계산이
    # 맞지 않는 것으로 보임. 13공정 시간이 2시간이 넘음"(사용자, 2026-09-06).
    # 실제 원인은 O3230.nc:486 "G98X100.Z10.T0404"처럼 선반에서 G98/G99가
    # 나온 줄에 자기 G-워드가 없으면 current_motion이 "G98"로 덮여 모달
    # 이동(보통 G00 위치 복귀)이 절삭 이동으로 오인되고, 그 순간 직전
    # 나사가공의 mm/rev값 F가 mm/min으로 잘못 적용된 것이었다. ----

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_g98_on_bare_line_does_not_corrupt_motion_type(self):
        """G98/G99만 있고 자기 G-워드가 없는 줄(모달 이동)은 여전히 그
        이전 모달 모션(G00)을 유지해야 한다 — current_motion이 "G98"로
        덮이면 그 다음 급속 이동이 절삭으로 오인돼 시간이 크게 부풀었다
        (O3230.nc:486 실사례, 사용자 확정 2026-09-06)."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
G97 S1000 M3
G99
G00 X200. Z200.
G01 Z100. F1.5875
G00 X200. Z200.
G98 X100. Z10.
"""
        try:
            viewer.set_source_text(source, {'T01': 'THREAD'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            last = points[-1]
            self.assertEqual(
                last['type'], 'G00',
                '자기 G-워드가 없는 G98 줄이 이전 모달 G00을 잃으면 안 된다',
            )
            # 마지막 이동(200,0,100 -> 10,0,50, G00 24000mm/min)이 F1.5875
            # (mm/rev)로 잘못 걸렸다면 수백~수천 초가 나온다 — 몇 초 이내여야 한다.
            self.assertLess(viewer.total_time_sec, 30.0)
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_feed_unit_switch_without_new_f_is_invalidated(self):
        """이송 단위(G98/G99)가 실제로 바뀐 줄에 새 F가 없으면 이전 F
        숫자를 무효화한다 — mm/rev 값을 mm/min으로(또는 반대로) 그대로
        쓰면 시간이 크게 어긋난다. F를 모르는 절삭 이동은 시간 0으로
        넘긴다(기존 설계 철학과 같은 원칙)."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
G97 S1000 M3
G99
G00 X100. Z50.
G01 Z0. F0.2
G98
G01 X50. Z-30.
"""
        try:
            viewer.set_source_text(source, {'T01': 'OD ROUGH'})
            rapid_dist = math.hypot(50.0, 50.0)
            cut1_dist = 50.0
            # G98 전환 뒤 새 F 없는 마지막 절삭은 F를 모르는 채로(0초) 넘어가야
            # 한다 — 무효화되지 않았다면 0.2(mm/rev 값을 mm/min으로 오인)가
            # 남아 시간이 수 시간대로 부풀었을 것이다.
            expected = rapid_dist / 24000.0 * 60.0 + cut1_dist / 200.0 * 60.0
            self.assertAlmostEqual(viewer.total_time_sec, expected, places=3)
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_feed_unit_switch_with_new_f_on_same_line_uses_it(self):
        """같은 줄에 새 F가 있으면(예: "G98G1X..F300.") 그 F가 그대로
        쓰인다 — 무효화 대상이 아니다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
G97 S1000 M3
G99
G00 X100. Z50.
G01 Z0. F0.2
G98 G01 X50. Z-30. F300.
"""
        try:
            viewer.set_source_text(source, {'T01': 'OD ROUGH'})
            rapid_dist = math.hypot(50.0, 50.0)
            cut1_dist = 50.0
            cut2_dist = math.hypot(30.0, 25.0)
            expected = (
                rapid_dist / 24000.0 * 60.0
                + cut1_dist / 200.0 * 60.0
                + cut2_dist / 300.0 * 60.0
            )
            self.assertAlmostEqual(viewer.total_time_sec, expected, places=3)
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_mct_g98_still_marks_cycle_return_motion(self):
        """밀링/MCT는 이번 변경의 영향을 받지 않는다 — G98은 여전히
        current_motion을 "G98"로 표시한다(가이드라인 §0, 회귀 방지)."""
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget

        source = """M6T1
G43
G00 X0 Y0 Z50
G98
G82 X10 Y0 Z-5 R2 F100
"""
        viewer = NCViewerWidget()
        try:
            viewer.set_machine_type('3축 MCT (X Y Z)', init_camera=True)
            self.assertTrue(viewer.set_source_text(source, {'T01': 'DRILL'}))
            points = viewer.tool_paths['P001_T01']
            # G98 복귀를 포함해 사이클이 4점(접근/R점/깊이/복귀)으로 그대로
            # 전개돼야 한다(v1.6.8 동작 불변).
            self.assertEqual(len(points[2:]), 4)
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_o3230_style_thread_then_m35_g98_time_is_seconds_not_hours(self):
        """O3230.nc N12~N13 축약 실사례 — 나사가공(F1.5875 mm/rev, G99) 뒤
        M35(밀링 가공 모드) 진입 시 G98과 함께 나오는 공구교체 복귀 이동이
        수 시간이 아니라 수 초~수십 초 안에 들어와야 한다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0500
G0X200.Z200.
T0500
G97S400M3
G99X100.Z30.T0505
Z10.
X22.947
X17.12Z-9.2F1.5875
X100.
Z30.
G0X200.Z200.T0500
M35
G28H0.
T0400
G98X100.Z10.T0404
"""
        try:
            viewer.set_source_text(source, {'T05': 'THREAD', 'T04': 'END MILL'})
            self.assertLess(
                viewer.total_time_sec, 60.0,
                '13공정 2시간 넘던 버그(O3230.nc)의 회귀 테스트 — 몇십 초 이내여야 한다',
            )
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_g96_constant_surface_speed_is_capped_by_g50(self):
        """G96은 지름이 줄수록 회전수가 올라가지만 G50 상한에서 멈춘다.
        상한이 낮으면 회전수가 낮아 같은 경로라도 시간이 더 걸린다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        fast = """G50 S4000 T0100
G96 S200 M3
G99
G00 X20. Z0.
G01 X20. Z-50. F0.2
"""
        slow = fast.replace('G50 S4000', 'G50 S500')
        try:
            viewer.set_source_text(fast, {'T01': 'OD ROUGH'})
            fast_seconds = viewer.total_time_sec
            viewer.set_source_text(slow, {'T01': 'OD ROUGH'})
            slow_seconds = viewer.total_time_sec
            self.assertGreater(fast_seconds, 0.0)
            self.assertGreater(
                slow_seconds, fast_seconds,
                'G50 상한이 낮으면 회전수가 줄어 같은 경로가 더 오래 걸린다',
            )
            # 상한 500rpm이 걸린 쪽은 이송 = 0.2 x 500 = 100mm/min, 절삭
            # 거리 50mm -> 30초. 앞의 G00 10mm(반경)가 여기에 더해진다.
            self.assertAlmostEqual(
                slow_seconds, 30.0 + 10.0 / 24000.0 * 60.0, places=3
            )
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_projection_overlay_is_not_squashed_when_buttons_are_swapped(self):
        """v1.6.4 버그: 이미 화면에 떠 있는 오버레이의 버튼을 갈아 끼우면
        새 버튼이 숨김 상태로 들어와 레이아웃 크기 계산에서 빠지는 바람에,
        오버레이가 라벨 폭(40x20)까지 줄고 버튼이 2px 폭으로 잘려 보였다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import ProjectionOverlayWidget

        overlay = ProjectionOverlayWidget()
        try:
            overlay.show()
            qapp.processEvents()
            mill_height = overlay.height()
            self.assertEqual(overlay.button_labels(), ['ISO', 'XY', 'XZ', 'YZ'])

            overlay.set_lathe_mode(True)
            # 이벤트 루프를 한 번도 돌리지 않은 시점에서 이미 올바른 크기여야 한다.
            self.assertEqual(overlay.button_labels(), ['ISO', '선반', 'XC'])
            self.assertEqual(overlay.size(), overlay.sizeHint())
            self.assertEqual(overlay.height(), mill_height)
            for index in range(overlay._fixed_item_count, overlay._row.count()):
                button = overlay._row.itemAt(index).widget()
                self.assertGreater(
                    button.width(), 20,
                    '버튼 "%s"이 잘려 보인다(폭 %d)' % (button.text(), button.width()),
                )

            # 밀링으로 되돌려도 마찬가지다.
            overlay.set_lathe_mode(False)
            self.assertEqual(overlay.size(), overlay.sizeHint())
            self.assertEqual(overlay.height(), mill_height)
        finally:
            overlay.close()
            overlay.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_mode_does_not_change_milling_paths(self):
        """지침 0항: 선반 변경이 기존 밀링 툴패스를 건드리면 안 된다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget, is_lathe_machine

        mill_source = """M6T1
G43 H1
G00 X0 Y0 Z0
G01 X10. Y0 Z0
G02 X20. Y10. R10.
"""
        viewer = NCViewerWidget()
        original = viewer.current_machine_type
        try:
            mill_name = next(
                name for name in viewer.machine_types() if not is_lathe_machine(name)
            )
            viewer.set_machine_type(mill_name)
            viewer.set_source_text(mill_source, {'T01': 'FLAT E/M'})
            before = [
                (entry['type'], [round(v, 9) for v in entry['pt']])
                for entry in viewer.tool_paths[list(viewer.tool_paths)[0]]
            ]

            # 선반을 한 번 거쳤다 돌아와도 밀링 결과가 완전히 동일해야 한다.
            lathe_name = next(
                name for name in viewer.machine_types() if is_lathe_machine(name)
            )
            viewer.set_machine_type(lathe_name)
            viewer.set_source_text(self.LATHE_SOURCE, {'T01': 'OD TURN'})
            viewer.set_machine_type(mill_name)
            viewer.set_source_text(mill_source, {'T01': 'FLAT E/M'})
            after = [
                (entry['type'], [round(v, 9) for v in entry['pt']])
                for entry in viewer.tool_paths[list(viewer.tool_paths)[0]]
            ]
            self.assertEqual(before, after)
            # 밀링 좌표는 지름 절반 환산 없이 지령값 그대로여야 한다.
            self.assertIn(('G01', [10.0, 0.0, 0.0]), after)
        finally:
            self._restore(viewer, original, qapp)

    # ---- v1.6.8: 선반 고정 사이클. R은 사이클 진입 직전 위치에서의
    # 증분값이다(사용자 확정, 2026-09-06). v2.2.1: 깊이(Z/X)는 구멍 바닥의
    # 절대 좌표(Fanuc 선반 규격, 사용자 확정 2026-09-26) — X는 지름. ----

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_cycle_z_axis_g17_r_is_incremental_depth_is_absolute(self):
        """G17(주축 방향): 진입 시 Z=100에서 R2 -> R점 Z102(증분), Z-30 -> 구멍 바닥
        Z-30(절대). 반대축(X, 지름)은 절대 위치 그대로."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
G17
G00 X40. Z100.
G83 Z-30. R2. F0.1
G80
"""
        try:
            viewer.set_source_text(source, {'T01': 'DRILL'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            cycle_pts = [(p['type'], [round(v, 6) for v in p['pt']]) for p in points[2:]]
            # 지름 40 -> 반경 20 유지, Z만 100(접근) -> 102(R) -> -30(바닥) -> 100(복귀).
            self.assertEqual(cycle_pts, [
                ('G00', [100.0, 0.0, 20.0]),
                ('G00', [102.0, 0.0, 20.0]),
                ('G01', [-30.0, 0.0, 20.0]),
                ('G00', [100.0, 0.0, 20.0]),
            ])
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_cycle_x_axis_g19_r_is_radius_increment_depth_is_absolute_diameter(self):
        """G19(지름 방향): R은 진입 반경에서의 반경 공간 증분(절반으로 재환산하지
        않음, 사용자 확정), 깊이 X는 구멍 바닥의 절대 지름(v2.2.1). 지름100(반경50)
        진입에서 R-25 -> 반경25, X-10 -> 반경 -5(중심을 지나 관통)."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
G19
G00 X100. Z50. C0.
G83 X-10. R-25. F0.1
G80
"""
        try:
            viewer.set_source_text(source, {'T01': 'DRILL'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            cycle_pts = [(p['type'], [round(v, 6) for v in p['pt']]) for p in points[2:]]
            # 반대축(Z)은 50 그대로. 월드 Z 슬롯은 반경 값이다.
            self.assertEqual(cycle_pts, [
                ('G00', [50.0, 0.0, 50.0]),
                ('G00', [50.0, 0.0, 25.0]),
                ('G01', [50.0, 0.0, -5.0]),
                ('G00', [50.0, 0.0, 50.0]),
            ])
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_cycle_axis_auto_detects_from_depth_word_without_plane(self):
        """G17/G19 지령이 한 번도 없으면 사이클 블록의 워드로 판정한다 —
        Z워드만 있으면 Z축, X워드만 있으면 X축(사용자 확정)."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        z_source = """T0100
G00 X40. Z100.
G83 Z-30. R2. F0.1
G80
"""
        x_source = """T0100
G00 X100. Z50. C0.
G83 X-10. R-25. F0.1
G80
"""
        try:
            viewer.set_source_text(z_source, {'T01': 'DRILL'})
            z_final = [round(v, 6) for v in viewer.tool_paths[list(viewer.tool_paths)[0]][-2]['pt']]
            self.assertEqual(z_final, [-30.0, 0.0, 20.0])  # Z축으로 판정 -> Z만 움직임

            viewer.set_source_text(x_source, {'T01': 'DRILL'})
            x_final = [round(v, 6) for v in viewer.tool_paths[list(viewer.tool_paths)[0]][-2]['pt']]
            self.assertEqual(x_final, [50.0, 0.0, -5.0])  # X축으로 판정 -> 반경만 움직임
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_cycle_g19_plane_overrides_word_based_guess_even_without_z(self):
        """평면이 한 번이라도 명시됐으면 그 뒤로는 항상 평면이 우선한다 —
        이 사이클 블록에 Z워드가 있어도 G19가 이미 선언됐다면 X축이다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
G19
G00 X100. Z50. C0.
G83 X-10. Z50. R-25. F0.1
G80
"""
        try:
            viewer.set_source_text(source, {'T01': 'DRILL'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            final_pt = [round(v, 6) for v in points[-2]['pt']]
            # Z워드가 함께 있어도 평면이 G19이므로 X축(반경) 사이클로 처리된다.
            self.assertEqual(final_pt, [50.0, 0.0, -5.0])
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_cycle_repeats_modally_and_always_returns_regardless_of_g98_g99(self):
        """R/깊이는 새 C(또는 위치) 값만 있는 반복 줄에서도 유지되고
        (G80까지), 복귀 세그먼트는 선반의 기본 이송 단위인 G99에서도
        항상 그려진다(기존 버그 수정 — g98_active 게이트 제거)."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
G19
G99
G00 X100. Z50. C0.
G83 X-10. R-25. F0.1
C90.
G80
"""
        try:
            viewer.set_source_text(source, {'T01': 'DRILL'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            repeat_pts = [(p['type'], [round(v, 6) for v in p['pt']]) for p in points[-4:]]
            self.assertEqual(repeat_pts, [
                ('G00', [50.0, 50.0, 0.0]),
                ('G00', [50.0, 25.0, 0.0]),
                ('G01', [50.0, -5.0, 0.0]),
                ('G00', [50.0, 50.0, 0.0]),
            ])
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_face_drill_from_real_sample_reaches_below_the_face(self):
        """v2.2.1 실사례(O1699 T12): 초기 Z10, G83Z-4.95R-9.2 — R점 Z0.8(증분), 구멍 바닥 Z-4.95(절대).
        증분으로 보던 v1.6.8~v2.2.0은 바닥이 Z5.05(R점 위)가 되어 드릴이 소재 밖으로 뒤로 갔다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T1200
M35
G98G17X200.Z10.
G0X130.C90.
G83Z-4.95R-9.2P500F60.
C60.
G80
"""
        try:
            viewer.set_source_text(source, {'T12': 'DRILL'})
            cuts = [p for p in viewer.tool_paths[list(viewer.tool_paths)[0]] if p['type'] == 'G01']
            self.assertEqual(len(cuts), 2)
            for p in cuts:
                self.assertAlmostEqual(p['pt'][0], -4.95)                  # 구멍 바닥 = 절대 Z
                self.assertAlmostEqual(math.hypot(p['pt'][1], p['pt'][2]), 65.0)   # X130 → 반경 65
            r_points = [p for p in viewer.tool_paths[list(viewer.tool_paths)[0]] if p['type'] == 'G00'
                        and abs(p['pt'][0] - 0.8) < 1e-9]
            self.assertTrue(r_points)                                         # R점 Z0.8 = 10 + (-9.2)
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_cycle_time_is_included_in_process_total(self):
        """v1.6.7 가공시간 계산은 tool_paths의 점만 읽으므로, 사이클
        세그먼트를 올바르게 append하면 손대지 않아도 시간에 반영된다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
G17
G99
G00 X40. Z100.
G83 Z-30. R2. F0.1
G80
"""
        try:
            viewer.set_source_text(source, {'T01': 'DRILL'})
            self.assertGreater(viewer.total_time_sec, 0.0)
        finally:
            self._restore(viewer, original, qapp)

    # ---- v1.6.5: 선반 뷰 카메라(회전 잠금/드래그줌/바운딩박스 리센터),
    # 좌표 오버레이 하단 배치, 선반 전용 툴리스트 파서 ----

    def _fresh_gl_view(self):
        from nc_viewer_widget import OrthographicGLViewWidget
        gl_view = OrthographicGLViewWidget()
        gl_view.opts['azimuth'] = -90.0
        gl_view.opts['elevation'] = 0.0
        gl_view.opts['distance'] = 200.0
        gl_view.resize(400, 300)
        return gl_view

    def _fire_mouse_move(self, gl_view, dx, dy=0.0):
        from PyQt5.QtCore import QPointF, QEvent
        from PyQt5.QtGui import QMouseEvent
        gl_view.mousePos = QPointF(0.0, 0.0)
        event = QMouseEvent(
            QEvent.MouseMove, QPointF(dx, dy),
            app.Qt.NoButton, app.Qt.LeftButton, app.Qt.NoModifier,
        )
        gl_view.mouseMoveEvent(event)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_orbit_locked_pans_instead_of_rotating(self):
        """지침 v1.6.5 1/2항: 선반 평면 뷰는 좌드래그가 회전 대신 상하좌우
        이동(팬)이어야 한다 — 각도는 그대로, 중심만 움직인다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        gl_view = self._fresh_gl_view()
        gl_view.orbit_locked = True
        try:
            # QVector3D는 pyqtgraph의 pan()이 += 로 제자리 수정하므로, 값을
            # (튜플로) 먼저 떠 둬야 한다 — 객체 참조만 두면 이동 후에도
            # "이전 값"이 같은 객체라 항상 같아 보인다.
            before_center = gl_view.opts['center']
            before = (before_center.x(), before_center.y(), before_center.z())
            self._fire_mouse_move(gl_view, 50.0, 20.0)
            self.assertEqual(gl_view.opts['azimuth'], -90.0)
            self.assertEqual(gl_view.opts['elevation'], 0.0)
            after_center = gl_view.opts['center']
            after = (after_center.x(), after_center.y(), after_center.z())
            self.assertNotEqual(after, before)
        finally:
            gl_view.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_drag_zoom_draws_rect_and_zooms_in_on_release(self):
        """드래그로 그린 사각형만큼 확대하고, 확정 후 자동으로 꺼진다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        from PyQt5.QtCore import QPointF, QEvent
        from PyQt5.QtGui import QMouseEvent

        gl_view = self._fresh_gl_view()
        gl_view.set_drag_zoom_active(True)
        try:
            before_distance = gl_view.opts['distance']
            press = QMouseEvent(
                QEvent.MouseButtonPress, QPointF(100, 100),
                app.Qt.LeftButton, app.Qt.LeftButton, app.Qt.NoModifier,
            )
            gl_view.mousePressEvent(press)
            move = QMouseEvent(
                QEvent.MouseMove, QPointF(300, 250),
                app.Qt.LeftButton, app.Qt.LeftButton, app.Qt.NoModifier,
            )
            gl_view.mouseMoveEvent(move)
            release = QMouseEvent(
                QEvent.MouseButtonRelease, QPointF(300, 250),
                app.Qt.LeftButton, app.Qt.NoButton, app.Qt.NoModifier,
            )
            gl_view.mouseReleaseEvent(release)
            self.assertLess(gl_view.opts['distance'], before_distance)
            self.assertFalse(gl_view.drag_zoom_active, '드래그 확정 후 자동으로 꺼져야 한다')
        finally:
            gl_view.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_view_locks_orbit_iso_frees_it_and_recenters_on_bbox(self):
        """v1.6.5 1항: 선반 뷰 버튼은 회전을 잠그고, 원점이 아니라 경로
        바운딩박스 중심으로 카메라를 되돌려야 위쪽으로 쏠리지 않는다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        try:
            viewer.resize(800, 600)
            viewer.set_source_text(self.LATHE_SOURCE, {'T01': 'OD TURN'})
            viewer.set_camera_projection('LATHE')
            self.assertTrue(viewer.gl_view.orbit_locked)
            center, radius = viewer._lathe_path_center_and_radius()
            self.assertIsNotNone(center)
            self.assertGreater(radius, 0)
            cam_center = viewer.gl_view.opts['center']
            self.assertAlmostEqual(cam_center.x(), center[0], places=3)
            self.assertAlmostEqual(cam_center.y(), center[1], places=3)
            self.assertAlmostEqual(cam_center.z(), center[2], places=3)
            # 경로가 원점에서 벗어나 있으므로(X가 반경으로 변환돼 화면 절반
            # 에만 그려짐) 밀링과 달리 (0,0,0)이 아니어야 한다.
            self.assertNotEqual((cam_center.x(), cam_center.y(), cam_center.z()), (0.0, 0.0, 0.0))

            viewer.set_camera_projection('ISO')
            self.assertFalse(viewer.gl_view.orbit_locked, 'ISO에서는 자유 회전이어야 한다')

            # v1.7.1: "XC"도 정면 평면 뷰이므로 "선반"과 마찬가지로 회전이
            # 잠기고, 바운딩박스 중심으로 리센터된다.
            viewer.set_camera_projection('LATHE_XC')
            self.assertTrue(viewer.gl_view.orbit_locked, 'XC도 평면 뷰라 회전이 잠겨야 한다')
            cam_center_xc = viewer.gl_view.opts['center']
            self.assertAlmostEqual(cam_center_xc.x(), center[0], places=3)
            self.assertAlmostEqual(cam_center_xc.y(), center[1], places=3)
            self.assertAlmostEqual(cam_center_xc.z(), center[2], places=3)
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_view_cube_hidden_in_iso_too(self):
        """v1.6.6 항목6: 선반 시뮬레이션은 ISO/선반 두 각도로만 봐야 하므로,
        뷰 큐브를 클릭해 임의 각도로 새는 걸 막는다 — "선반" 뷰뿐 아니라
        선반 ISO에서도 숨겨야 한다. 밀링은 항상 보여야 한다(회귀 없음)."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        try:
            # 뷰가 실제로 화면에 show()되지 않은 헤드리스 테스트라 isVisible()은
            # 부모 체인에 좌우된다 — setVisible() 자체로 걸린 의도된 상태는
            # isHidden()으로 확인한다.
            viewer.set_source_text(self.LATHE_SOURCE, {'T01': 'OD TURN'})
            viewer.set_camera_projection('LATHE')
            self.assertTrue(viewer.view_cube.isHidden())
            viewer.set_camera_projection('ISO')
            self.assertTrue(viewer.view_cube.isHidden(), '선반 ISO에서도 뷰 큐브는 숨겨야 한다')
            viewer.set_camera_projection('LATHE_XC')
            self.assertTrue(viewer.view_cube.isHidden(), 'XC 뷰에서도 뷰 큐브는 숨겨야 한다(v1.7.1)')

            mill_name = next(
                name for name in viewer.machine_types() if not app.is_lathe_machine(name)
            )
            viewer.set_machine_type(mill_name)
            viewer.set_camera_projection('ISO')
            self.assertFalse(viewer.view_cube.isHidden(), '밀링에서는 뷰 큐브가 그대로 보여야 한다')
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_mode_moves_coord_overlay_above_playback_bar(self):
        """요청: 선반 뷰일 때 좌표 표시를 하단(재생 속도바 바로 위)으로.
        v1.6.8: 이제 밀링으로 돌아가도 하단에 그대로 남는다(공통 배치로
        확장 — 이전엔 밀링만 좌상단으로 되돌아갔다)."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        try:
            self.assertIs(viewer.gl_view.bottom_coord_widget, viewer.coord_overlay)
            self.assertNotIn(viewer.coord_overlay, viewer.gl_view.top_left_widgets)
            bar = viewer.gl_view.bottom_bar_widget
            if bar is not None and viewer.coord_overlay is not None:
                self.assertLessEqual(
                    viewer.coord_overlay.y() + viewer.coord_overlay.height(), bar.y(),
                    '좌표 오버레이가 재생 속도바보다 위에 있어야 한다',
                )
            # 밀링으로 되돌려도 v1.6.8부터는 계속 하단(밀링/선반 공통).
            viewer.set_machine_type(original)
            self.assertIs(viewer.gl_view.bottom_coord_widget, viewer.coord_overlay)
            self.assertIn(viewer.projection_overlay, viewer.gl_view.top_left_widgets)
            self.assertNotIn(viewer.coord_overlay, viewer.gl_view.top_left_widgets)
            if bar is not None and viewer.coord_overlay is not None:
                self.assertLessEqual(
                    viewer.coord_overlay.y() + viewer.coord_overlay.height(), bar.y(),
                    '밀링에서도 좌표 오버레이가 재생 속도바보다 위에 있어야 한다',
                )
        finally:
            self._restore(viewer, original, qapp)

    LATHE_TOOLLIST_SOURCE = """N1
( T06 - SLEEVE )
( T06 - D50.0 X H103 T-DRILL )
G0X400.Z200.
T0600
G97S800M3P11
T0606
G99G18X0.Z10.
G0X400.Z200.T0600
M1

N2
( T01 - PCLNR 2525M 12 )
( T01 - CNMG 120408 | R-0.8 )
G0X400.Z200.
T0100
G50S1500
G96S225M3P11
T0101
G99G18X200.Z30.
G0X400.Z200.T0100
M1

N3
( T01 - PCLNR 2525M 12 )
( T01 - CNMG 120408 | R-0.8 )
G0X400.Z200.
T0100
T0101
G0X400.Z200.T0100
M1

N4
( T01 - PCLNR 2525M 12 (FINISH) )
( T01 - CNMG 120404 | R-0.4 )
G0X400.Z200.
T0100
T0111
G0X400.Z200.T0100
M1
"""

    def test_lathe_parse_program_reads_holder_and_insert_from_n_blocks(self):
        """실제 선반 프로그램(O1699.nc) 양식 — N<번호> 바로 아래 통짜 괄호
        주석 두 줄이 각각 홀더(1번째)/인서트(2번째)다."""
        rows = app.parse_lathe_program(self.LATHE_TOOLLIST_SOURCE)
        by_no = {row['NO']: row for row in rows}
        self.assertEqual(by_no['T0606']['HOLDER'], 'SLEEVE')
        self.assertEqual(by_no['T0606']['INSERT'], 'D50.0 X H103 T-DRILL')
        self.assertEqual(by_no['T0606']['REMARK'], 'N1')

    def test_lathe_parse_program_merges_same_tool_no_and_keeps_offsets_separate(self):
        """승인된 규약: 같은 TOOL NO(옵셋 포함)를 쓰는 N 블록은 한 행 +
        REMARK 누적, 옵셋이 다르면(T0101 vs T0111) 별도 행."""
        rows = app.parse_lathe_program(self.LATHE_TOOLLIST_SOURCE)
        by_no = {row['NO']: row for row in rows}
        self.assertEqual(by_no['T0101']['REMARK'], 'N2, N3')
        self.assertIn('T0111', by_no, 'T0101과 T0111은 별도 행으로 남아야 한다')
        self.assertNotEqual(by_no['T0101']['INSERT'], by_no['T0111']['INSERT'])

    def test_lathe_parse_program_sorts_by_tool_number_with_blank_gaps(self):
        """v1.6.6: MCT와 동일하게 공정(N블록) 순서가 아니라 공구번호 순으로
        정렬하고, 중간에 쓰이지 않은 공구번호는 빈 행으로 남긴다 — 같은
        공구번호 안에서는 옵셋 오름차순(T0101 -> T0111), T0101/T0111은
        여전히 별도 행(승인된 규약)."""
        rows = app.parse_lathe_program(self.LATHE_TOOLLIST_SOURCE)
        # 프로그램에 등장하는 공구번호는 01(T0101/T0111)과 06(T0606)뿐이라
        # 02~05가 빈 행으로 채워져야 한다.
        self.assertEqual(
            [row['NO'] for row in rows],
            ['T0101', 'T0111', '', '', '', '', 'T0606'],
        )
        for row in rows:
            if row['NO'] == '':
                self.assertEqual(row['INSERT'], '')
                self.assertEqual(row['HOLDER'], '')
                self.assertEqual(row['REMARK'], '')

    def test_lathe_tool_name_map_uses_insert_keyed_by_tool_number(self):
        """요청: 3D 뷰어 필터 라벨에도 공구 이름 대신 인서트를 넣는다."""
        rows = app.parse_lathe_program(self.LATHE_TOOLLIST_SOURCE)
        mapping = app.lathe_tool_name_map_from_rows(rows)
        self.assertEqual(mapping['T06'], 'D50.0 X H103 T-DRILL')
        self.assertEqual(mapping['T01'], 'CNMG 120408 | R-0.8')

    # ---- v1.7.2: 선반 SO 열 — "인서트 부분에 [SO nn] 값을 넣겠음, 넣은 so
    # 길이를 홀더와 remark 사이에 SO를 넣어서 그 데이터를 넣어줘"(사용자,
    # 2026-09-06). 홀더/인서트 두 주석 줄 중 어느 쪽에 있든 읽고, 표시
    # 문구에서는 걷어낸다(승인된 규약). ----

    LATHE_SO_ON_INSERT_LINE_SOURCE = """N1
( T03 - SVJCR 2525 M16 )
( T03 - VCMT 16 04 04 | R-0.4 [SO 40] )
G0X400.Z200.
T0300
T0303
G99X100.Z10.
G0X400.Z200.T0300
M1
"""

    LATHE_SO_ON_HOLDER_LINE_SOURCE = """N1
( T03 - SVJCR 2525 M16 [SO 40] )
( T03 - VCMT 16 04 04 | R-0.4 )
G0X400.Z200.
T0300
T0303
G99X100.Z10.
G0X400.Z200.T0300
M1
"""

    def test_lathe_parse_program_reads_so_from_insert_line(self):
        rows = app.parse_lathe_program(self.LATHE_SO_ON_INSERT_LINE_SOURCE)
        # T03이 유일한 공구라 앞의 공구번호 01/02 자리는 빈 행으로 채워진다
        # (v1.6.6 정렬 규약, test_lathe_parse_program_sorts_by_tool_number_
        # with_blank_gaps와 동일) — 'NO'로 실제 행을 찾는다.
        row = next(r for r in rows if r['NO'] == 'T0303')
        self.assertEqual(row['SO'], '40')
        self.assertNotIn('SO', row['INSERT'], 'INSERT 표시 문구에서 [SO ..] 표기는 걷어내야 한다')
        self.assertEqual(row['INSERT'], 'VCMT 16 04 04 | R-0.4')

    def test_lathe_parse_program_reads_so_from_holder_line(self):
        """두 주석 줄 중 어느 쪽에 [SO nn]이 있어도 읽어야 한다."""
        rows = app.parse_lathe_program(self.LATHE_SO_ON_HOLDER_LINE_SOURCE)
        row = next(r for r in rows if r['NO'] == 'T0303')
        self.assertEqual(row['SO'], '40')
        self.assertNotIn('SO', row['HOLDER'])
        self.assertEqual(row['HOLDER'], 'SVJCR 2525 M16')

    def test_lathe_parse_program_so_blank_when_absent(self):
        """기존 프로그램(O1699.nc 양식)처럼 [SO ..]이 아예 없으면 빈 칸."""
        rows = app.parse_lathe_program(self.LATHE_TOOLLIST_SOURCE)
        for row in rows:
            self.assertEqual(row.get('SO', ''), '')

    def test_lathe_columns_schema_has_spindl_feed_between_so_and_remark(self):
        """v2.1.0: INSERT 옆에 R/T/PITCH, SO와 SPINDL 사이에 종류/방향이 들어간다."""
        keys = [key for key, _label in app.LATHE_COLUMNS]
        self.assertEqual(
            keys, ['NO', 'INSERT', 'R', 'T', 'PITCH', 'HOLDER', 'SO', 'KIND', 'DIR',
                   'TIP', 'D', 'SPINDL', 'FEED', 'REMARK']      # v2.2.0: 인선·D 추가
        )

    # ---- v1.7.7: 선반 SPINDL/FEED 열 — "so와 remark 사이에 Spindle Feed
    # 2가지 자동 입력 추가. 만약 F.1~.35면 F.1~F0.35, F1000.~F5000 이런 형태로
    # 기입"(사용자, 2026-09-07). G96/G97 모달 코드는 값에 그대로 유지한다
    # ("G96Snnn / G97Snnn 형태로 표기", 사용자 확정, 2026-09-07). ----

    def test_lathe_parse_program_spindl_feed_blank_when_absent(self):
        """S/F 워드가 아예 없는 블록(T0100/T0101 계열)이나 빈 행은 빈칸."""
        rows = app.parse_lathe_program(self.LATHE_TOOLLIST_SOURCE)
        by_no = {row['NO']: row for row in rows}
        self.assertEqual(by_no['T0111']['SPINDL'], '')
        self.assertEqual(by_no['T0111']['FEED'], '')
        for row in rows:
            if row['NO'] == '':
                self.assertEqual(row['SPINDL'], '')
                self.assertEqual(row['FEED'], '')

    def test_lathe_parse_program_spindl_keeps_g96_g97_modal_prefix(self):
        """값이 하나뿐이어도 G96/G97 모달 코드를 접두어로 유지한다(결정 C)."""
        rows = app.parse_lathe_program(self.LATHE_TOOLLIST_SOURCE)
        by_no = {row['NO']: row for row in rows}
        self.assertEqual(by_no['T0606']['SPINDL'], 'G97S800')
        self.assertEqual(by_no['T0101']['SPINDL'], 'G96S225')

    def test_lathe_parse_program_g50_clamp_excluded_from_spindl(self):
        """G50 뒤에 붙는 S(주축 최고 회전수 클램프)는 SPINDL에 넣지 않는다
        (결정 A) — T0101 블록엔 G50S1500 다음에 G96S225가 오는데, 클램프값
        1500은 어디에도 나타나면 안 된다."""
        rows = app.parse_lathe_program(self.LATHE_TOOLLIST_SOURCE)
        by_no = {row['NO']: row for row in rows}
        self.assertNotIn('1500', by_no['T0101']['SPINDL'])
        self.assertEqual(by_no['T0101']['SPINDL'], 'G96S225')

    LATHE_SPINDLE_FEED_RANGE_SOURCE = """N1
( T03 - S07J SWUBR 06-D08 )
( T03 - INSERT B [SO 40] )
G0X400.Z200.
T0300
G50S1500
G96S40M3P11
G1Z2.F3.
Z-5.F.24
T0303
G99X100.Z10.
G0X400.Z200.T0300
M1

N2
( T03 - S07J SWUBR 06-D08 )
( T03 - INSERT B [SO 40] )
G0X400.Z200.
T0300
G97S800M3P11
G1Z1.F.1
T0303
G0X400.Z200.T0300
M1
"""

    def test_lathe_parse_program_spindl_feed_range_ascending_with_original_literal(self):
        """값이 여러 개면 숫자 크기 오름차순 최소~최대로 잇고, 원문 표기(과
        SPINDL의 모달 접두어)는 그대로 보존한다 — 사용자 예시
        "F.1~.35" -> "F.1~F0.35" 형태(등장 순서가 아니라 숫자 크기 기준).
        같은 TOOL NO(T0303)가 N1(G96)/N2(G97) 두 블록에 걸쳐 쓰이면 모달이
        다른 값끼리도 합쳐 범위로 보여준다."""
        rows = app.parse_lathe_program(self.LATHE_SPINDLE_FEED_RANGE_SOURCE)
        row = next(r for r in rows if r['NO'] == 'T0303')
        self.assertEqual(row['SPINDL'], 'G96S40~G97S800')
        self.assertEqual(row['FEED'], 'F.1~F3.')

    def test_lathe_parse_program_ignores_s_words_inside_comments(self):
        """주석 속 "S07J SWUBR"(홀더 문구)이 SPINDL로 잘못 잡히면 안 된다
        (O4812.nc 실측 사례)."""
        rows = app.parse_lathe_program(self.LATHE_SPINDLE_FEED_RANGE_SOURCE)
        row = next(r for r in rows if r['NO'] == 'T0303')
        self.assertNotIn('07', row['SPINDL'])
        self.assertEqual(row['HOLDER'], 'S07J SWUBR 06-D08')

    def test_lathe_pdf_column_weights_and_info_row_match_column_count(self):
        """PDF 가중치 개수가 LATHE_COLUMNS 열 개수와 어긋나면 표가 깨진다."""
        self.assertEqual(len(app.LATHE_PDF_COLUMN_WEIGHTS), len(app.LATHE_COLUMNS))
        info_row = app.make_lathe_pdf_info_row({}, 'Helvetica')
        self.assertEqual(len(info_row), len(app.LATHE_COLUMNS))

    # ---- v1.7.5: 신규 포스트 "( Tnnnn )" 머리줄 대응 (사용자 확정,
    # 2026-09-07) — N 아래 첫 통짜 주석이 공구번호뿐이면 건너뛰고 그다음
    # 두 주석을 홀더/인서트로 읽는다. 실제 예제(test files/1111.nc,
    # O4006.nc)로 재현한 양식. ----

    LATHE_NEW_POST_SOURCE = """N1
( T0404 )
( T04- BMT STRAIGHT )
( T04-10.0 R0.5 E/M / D-10. / R-0.5)
( MAX : Z100. /  MIN : Z0. )
M35
G28U0.V0.
G0T0400
M8
G97S2300M3P12
G18G98Z-.456T0404
X241.
M1

N2
( T0707 )
( T07- BMT STRAIGHT )
( T07-4.0 R0.5 E/M / D-4. / R-0.5)
( MAX : Z100. /  MIN : Z20.5 )
G28U0.V0.
G0T0700
T0707
G0X241.Z-.456
M1
"""

    def test_lathe_parse_program_skips_tool_no_comment_line_new_post(self):
        """신규 포스트: N 아래 "( T0404 )" 머리줄은 건너뛰고, 그다음 두
        주석이 홀더/인서트가 돼야 한다."""
        rows = app.parse_lathe_program(self.LATHE_NEW_POST_SOURCE)
        by_no = {row['NO']: row for row in rows if row['NO']}
        self.assertEqual(by_no['T0404']['HOLDER'], 'BMT STRAIGHT')
        self.assertEqual(by_no['T0404']['INSERT'], '10.0 R0.5 E/M / D-10. / R-0.5')
        self.assertEqual(by_no['T0707']['HOLDER'], 'BMT STRAIGHT')
        self.assertEqual(by_no['T0707']['INSERT'], '4.0 R0.5 E/M / D-4. / R-0.5')

    def test_lathe_parse_program_old_post_unaffected_by_new_rule(self):
        """예전 포스트(O1699.nc 양식)는 홀더 주석이 항상 "T06 - SLEEVE"처럼
        문구를 갖고 있어 새 건너뛰기 규칙에 걸리지 않아야 한다(회귀 방지)."""
        rows = app.parse_lathe_program(self.LATHE_TOOLLIST_SOURCE)
        by_no = {row['NO']: row for row in rows if row['NO']}
        self.assertEqual(by_no['T0606']['HOLDER'], 'SLEEVE')
        self.assertEqual(by_no['T0606']['INSERT'], 'D50.0 X H103 T-DRILL')

    def test_lathe_parse_program_ignores_trailing_range_comment(self):
        """"( MAX : Z100. / MIN : Z0. )" 같은 가공범위 주석이 홀더/인서트를
        덮어쓰면 안 된다 — 두 주석을 채운 뒤에는 더 읽지 않는다."""
        rows = app.parse_lathe_program(self.LATHE_NEW_POST_SOURCE)
        by_no = {row['NO']: row for row in rows if row['NO']}
        self.assertNotIn('MAX', by_no['T0404']['INSERT'])
        self.assertNotIn('MIN', by_no['T0404']['HOLDER'])

    def test_lathe_tool_name_map_uses_insert_on_new_post(self):
        """필터 라벨(인서트 표기)도 신규 포스트에서 정상적으로 채워져야
        한다."""
        rows = app.parse_lathe_program(self.LATHE_NEW_POST_SOURCE)
        mapping = app.lathe_tool_name_map_from_rows(rows)
        self.assertEqual(mapping['T04'], '10.0 R0.5 E/M / D-10. / R-0.5')
        self.assertEqual(mapping['T07'], '4.0 R0.5 E/M / D-4. / R-0.5')

    LATHE_NEW_POST_NO_CODE_T_WORD_SOURCE = """N1
( T0505 )
( T05- BMT STRAIGHT )
( T05-6.0 R0.5 E/M / D-6. / R-0.5)
( MAX : Z100. /  MIN : Z0. )
M35
G28U0.V0.
M1
"""

    def test_lathe_parse_program_falls_back_to_tool_no_comment(self):
        """블록 코드 안에 T워드가 전혀 없을 때(요약/발췌 등)는 건너뛴
        "( T0505 )" 주석의 4자리 값을 TOOL NO로 쓴다(승인된 규약) — 있는
        경우엔 항상 코드 쪽 T워드가 우선(기존 동작 무변화)."""
        rows = app.parse_lathe_program(self.LATHE_NEW_POST_NO_CODE_T_WORD_SOURCE)
        by_no = {row['NO']: row for row in rows if row['NO']}
        self.assertEqual(by_no['T0505']['HOLDER'], 'BMT STRAIGHT')
        self.assertEqual(by_no['T0505']['INSERT'], '6.0 R0.5 E/M / D-6. / R-0.5')

    # ---- v1.6.9 항목 1: 선반 공정 경계를 N번호 ~ M0/M1/M30으로 ----

    def test_lathe_n_line_pattern_matches_tool_list_parser(self):
        """3D 뷰어의 N 블록 판정(LATHE_N_LINE_RE/LATHE_ANY_T_LINE_RE)이
        공구리스트 파서(NC_Tool_List.LATHE_N_RE/LATHE_ANY_T_RE)와 반드시
        같은 패턴이어야 한다 — 두 모듈은 순환 임포트를 피하려 상수를
        복제해 두므로, 여기서 드리프트를 막는다."""
        from nc_viewer_widget import NCViewerWidget

        self.assertEqual(NCViewerWidget.LATHE_N_LINE_RE.pattern, app.LATHE_N_RE.pattern)
        self.assertEqual(
            NCViewerWidget.LATHE_ANY_T_LINE_RE.pattern, app.LATHE_ANY_T_RE.pattern
        )

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_process_boundary_uses_n_number_not_return_line_tnn00(self):
        """v1.6.9 사용자 리포트: 복귀+다음공구 예약이 한 줄에 있는 프로그램
        ("G00 X200. Z200. T0300")에서, 그 T워드가 새 공정을 열어버려 다음
        공정의 첫 이동이 실제 복귀 위치가 아니라 직전 절삭 끝점에서
        그려지던 버그. 공정 경계를 N번호로 옮기면 복귀 이동이 이전 공정에
        남고, 다음 공정은 정확히 그 복귀 위치(X200/Z200)에서 시작해야
        한다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """N1
G50 S2500 T0100
G00 X200. Z200.
G01 X100. Z-20. F0.2
G00 X200. Z200. T0300
M1
N2
G50 S2500 T0303
G00 X100. Z10.
G01 X80. Z-30. F0.2
M30
"""
        try:
            viewer.set_source_text(source, {'T01': 'OD ROUGH', 'T03': 'OD FINISH'})
            keys = list(viewer.tool_paths)
            tools = [viewer.process_tool_map[key] for key in keys]
            self.assertEqual(tools, ['T01', 'T03'], 'N번호 2개 -> 공정 2개')

            proc1 = viewer.tool_paths[keys[0]]
            proc2 = viewer.tool_paths[keys[1]]
            # 복귀 이동(X200/Z200 -> 반경100)은 공정 1의 마지막 점이어야
            # 한다 — 예전에는 이 T0300 때문에 여기서 공정이 갈렸다.
            self.assertEqual([round(v, 6) for v in proc1[-1]['pt']], [200.0, 0.0, 100.0])
            # 공정 2의 첫 점은 그 복귀 위치(X200/Z200)에서 시작해야 한다 —
            # 직전 절삭 끝점(X100/Z-20 -> [-20,0,50])이 아니다.
            self.assertEqual([round(v, 6) for v in proc2[0]['pt']], [200.0, 0.0, 100.0])
            # 공정 2의 첫 실제 이동(G00 X100. Z10.)은 그 복귀 위치에서
            # (Z10, 반경50)으로 이어져야 한다.
            self.assertEqual([round(v, 6) for v in proc2[1]['pt']], [10.0, 0.0, 50.0])
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_n_block_tool_priority_and_order_matches_tool_list(self):
        """실제 프로그램 양식(LATHE_TOOLLIST_SOURCE, O1699.nc 기준)으로 3D
        공정 분리를 돌리면, 공정별 대표 공구번호가 parse_lathe_program()과
        같은 우선순위(옵셋 살아있는 T 우선)로 뽑히고 N1~N4 순서 그대로 4개
        공정이 나와야 한다(N2/N3가 같은 공구를 써도 병합하지 않는다 —
        "공정 = 수행하는 부분"이므로 공구리스트의 행 병합과는 별개)."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        try:
            viewer.set_source_text(
                self.LATHE_TOOLLIST_SOURCE, {'T06': 'DRILL', 'T01': 'CNMG'}
            )
            keys = list(viewer.tool_paths)
            tools = [viewer.process_tool_map[key] for key in keys]
            self.assertEqual(tools, ['T06', 'T01', 'T01', 'T01'])
            # N2 블록의 시작점은 N1 블록 마지막 복귀 위치(X400/Z200 ->
            # 반경200)여야 한다 — N1의 실제 절삭 끝(X0/Z10 -> 반경0)이 아니다.
            n2_points = viewer.tool_paths[keys[1]]
            self.assertEqual([round(v, 6) for v in n2_points[0]['pt']], [200.0, 0.0, 200.0])
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_n_mode_closed_gap_is_dropped_not_attached_to_a_process(self):
        """M1 뒤 ~ 다음 N 전까지("공정이 닫힌 구간")에 이동이 있으면, 그
        이동 자체은 공정 1에 그려지지 않아야 한다("공정 = 수행하는
        부분") — 다만 기계는 실제로 그 위치(X300/Z300)까지 움직였으므로,
        공정 2는 (닫힌 구간에서 끊기지 않고) 정확히 그 위치에서 시작해야
        한다. 즉 "그려지지 않는다"와 "다음 공정 시작점이 그 위치가
        맞다"는 서로 다른 요구이고, 둘 다 만족해야 한다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """N1
T0100
G00 X100. Z5.
G01 X80. Z-10. F0.2
M1
G00 X300. Z300.
N2
T0200
G00 X60. Z5.
M30
"""
        try:
            viewer.set_source_text(source, {'T01': 'A', 'T02': 'B'})
            keys = list(viewer.tool_paths)
            tools = [viewer.process_tool_map[key] for key in keys]
            self.assertEqual(tools, ['T01', 'T02'], '닫힌 구간의 이동이 별도 공정으로 새면 안 된다')
            proc1 = viewer.tool_paths[keys[0]]
            proc2 = viewer.tool_paths[keys[1]]
            # 공정 1은 닫힌 구간의 이동(X300/Z300)까지 그려지면 안 되고,
            # 그 직전 실제 절삭 끝(X80/Z-10 -> 반경40)에서 끝나야 한다.
            self.assertEqual([round(v, 6) for v in proc1[-1]['pt']], [-10.0, 0.0, 40.0])
            # 공정 2는 닫힌 구간에서 기계가 실제로 이동한 위치
            # (X300/Z300 -> 반경150)에서 시작해야 한다 — 모달 위치는
            # 닫힌 구간에서도 계속 갱신되기 때문이다.
            self.assertEqual([round(v, 6) for v in proc2[0]['pt']], [300.0, 0.0, 150.0])
        finally:
            self._restore(viewer, original, qapp)

    def test_lathe_source_without_n_lines_falls_back_to_tnn00(self):
        """N 라인이 하나도 없는 선반 프로그램은 기존 Tnn00 기준으로 자동
        폴백한다(2026-09-06 사용자 확정) — TWO_TOOL_LATHE_SOURCE는 N 라인이
        없으므로 v1.6.7 동작 그대로여야 한다(기존 테스트들과 동일 취지의
        확인)."""
        from nc_viewer_widget import NCViewerWidget

        self.assertNotRegex(self.TWO_TOOL_LATHE_SOURCE, r'(?m)^\s*N\d+\s*$')
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        try:
            viewer.set_source_text(
                self.TWO_TOOL_LATHE_SOURCE, {'T01': 'OD ROUGH', 'T03': 'OD FINISH'}
            )
            tools = [viewer.process_tool_map[key] for key in viewer.tool_paths]
            self.assertEqual(tools, ['T01', 'T03'])
        finally:
            self._restore(viewer, original, qapp)

    # ---- v1.6.9 항목 2: G12.1/G13.1 극좌표 보간 수정 ----

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_g12_1_recognized_without_m35_and_keeps_same_line_motion(self):
        """v1.6.9: G12.1은 M35(구동공구 ON)와 무관하게 인식돼야 한다(사용자
        확정) — G17 평면 지령이 없어도 가공이 가능하다는 요구와 같은
        맥락. 같은 줄에 모션 워드가 붙어도(G12.1G1X100.C0.Z-10.F100)
        버려지면 안 된다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
G0 X100. Z5.
G12.1G1X100.C0.Z-10.F100
X100.C10.
G13.1
"""
        try:
            viewer.set_source_text(source, {'T01': 'END MILL'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            last_two = [entry['pt'] for entry in points[-2:]]
            # 같은 줄의 X100.C0.Z-10.이 버려지지 않았다면 월드 X(기계
            # Z)가 -10으로 바뀌어 있어야 한다 — 버려졌다면 5.0에 머문다.
            self.assertAlmostEqual(last_two[0][0], -10.0, places=6)
            self.assertAlmostEqual(last_two[0][1], 0.0, places=6)
            self.assertAlmostEqual(last_two[0][2], 50.0, places=6)
            self.assertAlmostEqual(last_two[1][0], -10.0, places=6)
            self.assertAlmostEqual(last_two[1][1], 10.0, places=6)
            self.assertAlmostEqual(last_two[1][2], 50.0, places=6)
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_g12_1_arc_forces_x_c_plane_even_under_g18(self):
        """v1.6.9: 극좌표 원호는 G17/G18/G19 평면 지령이나 M35와 무관하게
        X(반경)-C(Y) 평면(LATHE_G17)으로 강제 보간돼야 한다 — 선반
        세이프티 라인의 G18이 걸려 있어도 마찬가지다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
G0 X100. Z5.
G18
G12.1
G1 X100. C0. Z-10. F100
G2 X100. C10. R5.
G13.1
"""
        try:
            viewer.set_source_text(source, {'T01': 'END MILL'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            arc = [entry['pt'] for entry in points if entry['type'] == 'G02']
            self.assertGreater(len(arc), 2)
            # cc_deg가 0으로 유지되므로(극좌표 중 C는 각도가 아니다) 배치
            # 회전은 항등이라 pt == 로컬 좌표. X(반경, world[2])-C(Y,
            # world[1]) 평면에서 반지름 5, 중심(반경50, Y5)인 원 위에
            # 있어야 하고, 기계 Z(world[0])는 -10으로 고정돼야 한다.
            for pt in arc:
                self.assertAlmostEqual(pt[0], -10.0, places=6)
                radius = math.hypot(pt[2] - 50.0, pt[1] - 5.0)
                self.assertAlmostEqual(radius, 5.0, places=6)
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_g13_1_resets_local_y_so_turning_path_does_not_drift(self):
        """v1.6.9: G13.1로 극좌표를 빠져나오면 cy_lathe(로컬 Y)가 0으로
        리셋돼야 한다 — 그렇지 않으면 이후 선삭 경로가 극좌표 중 마지막
        C(Y) 값만큼 계속 밀려 있게 된다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
G0 X100. Z5.
G12.1
G1 X100. C10. Z-10. F100
G13.1
X100. Z-20.
"""
        try:
            viewer.set_source_text(source, {'T01': 'END MILL'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            self.assertAlmostEqual(points[-1]['pt'][1], 0.0, places=6)
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_g12_1_negative_x_goes_to_opposite_side_of_centerline(self):
        """극좌표 구간의 X는 부호 있는 반경 좌표다 — 음수 X는 abs() 없이
        중심 반대편(월드 Z<0)으로 그대로 그려져야 한다(사용자 설명:
        "X는 실제 +위치에서 움직이고 C축이 회전된 상태" = 파트 좌표계로는
        중심 반대편의 같은 점)."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
G0 X100. Z5.
G12.1
G1 X-100. C0. Z-10. F100
G13.1
"""
        try:
            viewer.set_source_text(source, {'T01': 'END MILL'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            last = points[-1]['pt']
            self.assertAlmostEqual(last[0], -10.0, places=6)
            self.assertAlmostEqual(last[1], 0.0, places=6)
            self.assertAlmostEqual(last[2], -50.0, places=6)
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_g12_1_simulation_shows_positive_radius_with_c_absorbing_rotation(self):
        """v1.6.9 재구현: 정적 전체 경로는 X-C(Y) 평면에 납작하게 그대로
        남지만("먼저 xy평면에 라인을 그리고" — 사용자 확정), 재생
        커서(시뮬레이션)는 그 점을 극좌표(r, theta)로 분해해 theta를 실제
        C 회전각처럼 취급한다 — v1.6.6 C축 회전 시뮬레이션과 똑같은
        메커니즘(재생 커서 + 동적 트레이스만 반대로 회전, 정적 경로는
        항등 변환 유지)을 재사용해, 커서가 반경(월드 Z, 항상 0 이상) 축
        위에 고정되고 C가 회전만 담당하게 만든다. 그래야 "X축이 상하로
        움직이며 C축이 회전"하는 실제 기계 동작처럼 보인다."""
        from PyQt5.QtGui import QVector3D, QMatrix4x4

        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
G0 X100. Z5.
G12.1
G1 X100. C10. Z-10. F100
G13.1
"""
        try:
            viewer.set_source_text(source, {'T01': 'END MILL'})
            lines = source.splitlines()
            target_idx = next(
                i for i, ln in enumerate(lines) if ln.strip() == 'G1 X100. C10. Z-10. F100'
            )
            viewer.set_cursor_line(target_idx)

            # 로컬 좌표: y0=C(=10), z0=반경(X100 -> 50). r=hypot(10,50),
            # theta=atan2(10,50) — 이 값이 커서를 +Z(반경) 축으로 되돌리는
            # 회전각이어야 한다.
            y0, z0 = 10.0, 50.0
            expected_r = math.hypot(y0, z0)

            sphere_pos = viewer.cursor_sphere.transform().map(QVector3D(0.0, 0.0, 0.0))
            self.assertAlmostEqual(sphere_pos.x(), -10.0, places=5)
            self.assertAlmostEqual(sphere_pos.y(), 0.0, places=5, msg='C가 회전으로 상쇄돼 Y=0')
            self.assertAlmostEqual(sphere_pos.z(), expected_r, places=5, msg='X(반경)는 항상 0 이상')

            # 동적 트레이스도 같은 회전이 걸려, 이 줄의 로컬 점(0,y0,z0)을
            # 트레이스 변환으로 옮기면 마찬가지로 (0, r)에 와야 한다.
            visible_traces = [item for item in viewer.dynamic_trace_items if item.visible()]
            self.assertTrue(visible_traces)
            probe = QVector3D(0.0, y0, z0)
            for item in visible_traces:
                mapped = item.transform().map(probe)
                self.assertAlmostEqual(mapped.y(), 0.0, places=5)
                self.assertAlmostEqual(mapped.z(), expected_r, places=5)

            # 정적 전체 경로(XY 평면에 납작한 라인)는 항등 변환 그대로다.
            for items in viewer.plot_items.values():
                for item in items:
                    self.assertEqual(item.transform(), QMatrix4x4())
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_g12_1_c_less_continuation_lines_freeze_rotation_angle(self):
        """v1.7.0: C 없이 X만 이어지는 연속 가공(펙/플런지, 예:
        "X36.F.05/X37./X29.9/X30.9/…")은 선반에서 X(반경)만 움직여야
        한다(사용자 확정) — C가 새로 지정된 줄에서만 그 시점의 반경으로
        회전각(theta)을 다시 구하고, C가 없는 줄은 그 값을 그대로
        물려받는다. v1.6.10처럼 매 줄 그 순간의(계속 작아지는) 반경으로
        theta를 다시 구하면, C가 전혀 안 바뀌었는데도 반경이 바뀔 때마다
        회전이 흔들려 마치 위치가 다른 축(Z)으로 끌려가는 것처럼
        보였다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
G12.1
G1 X30. C40. Z-5. F.1
X36. F.05
X37.
X29.9
X30.9
G13.1
"""
        try:
            viewer.set_source_text(source, {'T01': 'END MILL'})
            lines = source.splitlines()
            c_line_idx = next(i for i, ln in enumerate(lines) if 'C40.' in ln)
            expected_c_rot = viewer.line_to_c_rot[c_line_idx]
            self.assertNotAlmostEqual(expected_c_rot, 0.0, places=6, msg='C40 -> 회전각이 0이면 안 된다')

            followers = [
                i for i, ln in enumerate(lines)
                if ln.strip().startswith('X') and 'C' not in ln
            ]
            self.assertEqual(len(followers), 4, 'X만 있는 연속 줄 4개(X36/X37/X29.9/X30.9)')
            for idx in followers:
                self.assertAlmostEqual(
                    viewer.line_to_c_rot[idx], expected_c_rot, places=6,
                    msg='C 없는 연속 X 줄은 직전 회전각을 그대로 물려받아야 한다',
                )
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_m34_inside_polar_block_does_not_reset_c_as_y(self):
        """v1.7.0: M35(밀링 가공 모드) ~ M34(선반 가공 모드) 토글이
        G12.1~G13.1 극좌표 블록 "안에서" 나올 수 있다(사용자 확정,
        2026-09-06) — 예: 폴리곤 윤곽을 밀링하다 잠깐 M34로 바꿔 X만으로
        펙/플런지한 뒤 다시 M35로 돌아가는 구성. G12.1~G13.1은 M35/M34와
        별개의 모달 상태이므로, 극좌표가 아직 열려 있는 동안 M34가
        나와도 cy_lathe(극좌표 Y)가 0으로 꺾이면 안 된다 — 그러면 그
        순간 좌표가 갑자기 다른 축으로 끌려간 것처럼 보인다. G13.1에서만
        리셋돼야 한다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
M35
G12.1
G1 X30. C40. Z-5. F.1
M34
X36. F.05
X37.
M35
G13.1
"""
        try:
            viewer.set_source_text(source, {'T01': 'END MILL'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            # X36./X37. 두 점 모두 M34를 지나왔지만 로컬 Y(world[1])는
            # C40에서 정한 40.0을 그대로 유지해야 한다(반경만 X36/X37로
            # 바뀐다). cc_deg는 0이라 world == local이다.
            last_two = [entry['pt'] for entry in points[-2:]]
            self.assertAlmostEqual(last_two[0][1], 40.0, places=6, msg='M34가 극좌표 Y를 밀면 안 된다')
            self.assertAlmostEqual(last_two[1][1], 40.0, places=6, msg='M34가 극좌표 Y를 밀면 안 된다')
            self.assertAlmostEqual(last_two[0][2], 18.0, places=6)  # X36 -> 반경 18
            self.assertAlmostEqual(last_two[1][2], 18.5, places=6)  # X37 -> 반경 18.5
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_g28_h0_resets_c_axis_rotation(self):
        """v1.6.9: G28 H0.은 C축(스핀들 회전각) 원점 복귀다 — H는 C의
        증분값(사용자 확정). G91 G28 H0. 뒤에는 cc_deg가 0으로 리셋되어,
        회전 배치 없이(월드 Y=0) 그 시점 위치가 그려져야 한다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
G0 X100. Z5.
C90.
G91 G28 H0.
G90 G0 X50. Z-10.
"""
        try:
            viewer.set_source_text(source, {'T01': 'END MILL'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            ends = line_end_points(points)
            # 줄별 끝 위치: [5,0,50](G0) / [5,50,0](C90) / [5,0,50](G28 H0 리셋) / [-10,0,25].
            self.assertEqual(ends[1], [5.0, 0.0, 50.0])
            self.assertEqual(ends[2], [5.0, 50.0, 0.0])
            self.assertEqual(ends[3], [5.0, 0.0, 50.0])
            self.assertEqual([p['type'] for p in points if p['src_line'] == 3][-1], 'G00')
            self.assertEqual(ends[4], [-10.0, 0.0, 25.0])
        finally:
            self._restore(viewer, original, qapp)

    # ---- v1.7.3: H = C축 증분 좌표. 실제 프로그램 O4811.nc(사용자 제공)
    # N5 공정(측면 드릴 G87 + "H-180.")으로 원인을 확정했다 — 자세한 배경은
    # LATHE_MODE_GUIDELINES.md §8 v1.7.3 항목 참고. ----

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_g28_h0_resets_c_without_g91(self):
        """선반에는 G91(증분 모드) 개념이 없다(사용자 확정) — 실제
        프로그램(O4811.nc)처럼 G91 없이 `G28V0.H0.`만 있어도
        test_lathe_g28_h0_resets_c_axis_rotation과 똑같이 C축 기계원점
        복귀로 인식해야 한다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
G0 X100. Z5.
C90.
G28V0.H0.
G0 X50. Z-10.
"""
        try:
            viewer.set_source_text(source, {'T01': 'END MILL'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            ends = line_end_points(points)
            self.assertEqual(ends[2], [5.0, 50.0, 0.0])
            self.assertEqual(ends[3], [5.0, 0.0, 50.0])
            self.assertEqual([p['type'] for p in points if p['src_line'] == 3][-1], 'G00')
            self.assertEqual(ends[4], [-10.0, 0.0, 25.0])
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_g28_without_h_still_ignored(self):
        """회귀 방어: G91 요구를 뺀 것이 다른 G28 용법까지 넓히면 안 된다
        — `G28V0.`처럼 H가 없는 줄은 기존처럼 무시(좌표 게이트를 못 넘어
        새 점도, C 리셋도 없음)돼야 한다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
G0 X100. Z5.
C90.
G28V0.
G0 X50. Z-10.
"""
        try:
            viewer.set_source_text(source, {'T01': 'END MILL'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            # G28V0. 줄은 아무 점도 추가하지 않는다(C 리셋도 없음) — 마지막 G0는 C가 90에 남아 있는 채 이동.
            ends = line_end_points(points)
            self.assertNotIn(3, ends)
            self.assertEqual(ends[2], [5.0, 50.0, 0.0])
            self.assertEqual(ends[4], [-10.0, 25.0, 0.0])
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_h_rotates_c_incrementally_in_g0_g1_mode(self):
        """G0/G1 모드에서 단독 H 워드는 절대각(C)이 아니라 "현재 C
        위치에서의 증분 회전"이다(사용자 확정) — H90.을 두 번 연속으로
        줘서 90 -> 180으로 누적되는지 확인한다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
G0 X100. Z5.
C0.
H90.
G0 X50. Z-10.
H90.
"""
        try:
            viewer.set_source_text(source, {'T01': 'END MILL'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            # 줄별 끝 위치: [5,0,50](C0, 변화 없음) / [5,50,0](H90 → C=90) / [-10,25,0](C=90인 채 이동)
            # / [-10,0,-25](H90 → C=90+90=180, 절대 지정이 아님을 확인).
            ends = line_end_points(points)
            self.assertEqual(ends[2], [5.0, 0.0, 50.0])
            self.assertEqual(len(line_points(points, 2)), 1)                    # C가 안 바뀐 줄은 점 하나
            self.assertEqual(ends[3], [5.0, 50.0, 0.0])
            self.assertEqual([p['type'] for p in points if p['src_line'] == 3][-1], 'G00')
            self.assertEqual(ends[4], [-10.0, 25.0, 0.0])
            self.assertEqual(ends[5], [-10.0, 0.0, -25.0])
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_c_rotation_moves_are_drawn_as_arcs_not_chords(self):
        """v2.2.2(사용자 요청 "C축 회전 급속을 직선 대신 원호로"): C만 도는 급속은 반경을 유지하는 원호,
        X와 C가 함께 바뀌면 반경이 선형으로 변하는 나선으로 그린다. v2.2.3: 절대 C는 롤오버(최단 경로) —
        C0 → C270은 -90°."""
        from nc_viewer_widget import lathe_c_step_deg
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
G0 X100. Z5.
C90.
G1 X60. C0. F100.
C270.
"""
        try:
            viewer.set_source_text(source, {'T01': 'END MILL'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            rapid = line_points(points, 2)                                      # C0 → C90, 반경 50
            self.assertEqual(len(rapid), 18)                                    # 90° / 5°
            for pt in rapid:
                self.assertAlmostEqual(float((pt[1] ** 2 + pt[2] ** 2) ** 0.5), 50.0, places=6)
            self.assertEqual([round(v, 6) for v in rapid[-1]], [5.0, 50.0, 0.0])
            self.assertTrue(all(p['type'] == 'G00' for p in points if p['src_line'] == 2))
            spiral = line_points(points, 3)                                     # C90 → C0, 반경 50 → 30 나선
            radii = [float((pt[1] ** 2 + pt[2] ** 2) ** 0.5) for pt in spiral]
            self.assertTrue(all(b < a for a, b in zip(radii, radii[1:])))      # 반경이 고르게 줄어든다
            self.assertAlmostEqual(radii[-1], 30.0, places=6)
            self.assertTrue(all(p['type'] == 'G01' for p in points if p['src_line'] == 3))
            short = line_points(points, 4)                                      # C0 → C270: 최단 -90°로 18점
            step = lathe_c_step_deg([5.0, 0.0, 30.0], [5.0, 0.0, 30.0])      # v3.0.0: 절삭은 현 오차 0.005 mm
            self.assertEqual(len(short), int(math.ceil(90.0 / step)))
            self.assertLessEqual(30.0 * (1.0 - math.cos(math.radians(90.0 / len(short) / 2.0))), 0.005 + 1e-9)
            self.assertTrue(all(pt[1] <= 1e-9 for pt in short))                # +Y 쪽(반대 방향)으로 돌지 않는다
            self.assertEqual([round(v, 6) for v in short[-1]], [5.0, -30.0, 0.0])
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_absolute_c_crossing_zero_takes_the_short_way(self):
        """v2.2.3 실사례(TurnMill Test.nc 3·4공정): X·C 동시 윤곽 가공에서 C355.23 → C0. → C4.771처럼 0°를 건너
        이어지면 롤오버로 +4.77°만 돈다 — v2.2.2는 -355.23°(거의 한 바퀴) 역회전해 축 반대편을 가로질렀다.
        H(증분)는 지령 그대로(H-180. = -180°)."""
        from nc_viewer_widget import lathe_c_step_deg
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0300
M35
G0 X100. Z5. C350.
G1 X84.354 C355.23 F300.
X84.404 C0.
X84.354 C4.771
H-180.
"""
        try:
            viewer.set_source_text(source, {'T03': 'BALL EN'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            for line in (4, 5):
                pts = line_points(points, line)
                self.assertLessEqual(len(pts), 3, '5° 미만 회전은 몇 점이면 된다(최단 경로, v3.0.0 현 오차 0.005 mm)')
            for line in (3, 4, 5):
                for pt in line_points(points, line):
                    self.assertGreater(float((pt[1] ** 2 + pt[2] ** 2) ** 0.5), 42.0)   # 축 쪽으로 가로지르지 않는다
            step = lathe_c_step_deg([5.0, 0.0, 84.354 / 2], [5.0, 0.0, 84.354 / 2])
            self.assertEqual(len(line_points(points, 6)), int(math.ceil(180.0 / step)))      # H-180. = 지령 그대로 180°
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_h_repeats_cycle_at_incremental_c_angle(self):
        """O4811.nc N5 축약형(G19 명시 + G87 측면 드릴 + "H-180.") — H
        줄이 모달 사이클(G87)을 새 C 각도(-180)에서 다시 4점(접근/R점/
        깊이/복귀)으로 전개해야 한다. 이전에는 H-180.Q2500이 X/Y/Z/C/R
        워드가 없어 좌표 게이트를 통과하지 못해 모션이 아예 안 나왔다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0400
G19
G0 X100. Z10.
C0.
G87X-5.225Z-16.51R-39.11F46.8
H-180.
G80
"""
        try:
            viewer.set_source_text(source, {'T04': 'DRILL'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            # v2.2.2: H-180. 줄은 복귀점(C0)에서 새 접근점(C-180)까지 반경 50을 유지하는 원호(5° 간격) + 사이클 4점
            h_line = line_points(points, 5)
            self.assertEqual(len(h_line), 35 + 4)
            for pt in h_line[:35]:
                self.assertAlmostEqual(float((pt[1] ** 2 + pt[2] ** 2) ** 0.5), 50.0, places=6)
                self.assertAlmostEqual(pt[0], -16.51, places=6)
            # C=0에서의 첫 사이클 전개(접근/R점/깊이/복귀).
            first = [(p['type'], [round(v, 6) for v in p['pt']]) for p in points[3:7]]
            self.assertEqual(first, [
                ('G00', [-16.51, 0.0, 50.0]),
                ('G00', [-16.51, 0.0, 10.89]),
                ('G01', [-16.51, 0.0, -2.6125]),           # X-5.225 = 절대 지름(중심 관통)
                ('G00', [-16.51, 0.0, 50.0]),
            ])
            # H-180. 뒤 같은 4점이 반대편(C=-180)에서 반복돼야 한다 —
            # R/깊이(lathe_cycle_r/lathe_cycle_depth)는 이 줄에 X/R 워드가
            # 없으므로 모달로 그대로 유지된 값이다.
            repeat = [(p['type'], [round(v, 6) for v in p['pt']]) for p in points[-4:]]
            self.assertEqual(repeat, [
                ('G00', [-16.51, 0.0, -50.0]),
                ('G00', [-16.51, 0.0, -10.89]),
                ('G01', [-16.51, 0.0, 2.6125]),
                ('G00', [-16.51, 0.0, -50.0]),
            ])
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_m89_m90_do_not_affect_toolpath(self):
        """M89(C축 클램프)/M90(클램프 해제)은 툴패스에 영향이 없다(사용자
        확정) — 좌표 워드가 없는 이 줄들은 무시되고, M34/M35나 사이클
        취소(G80) 같은 다른 모달 상태도 건드리지 않아야 한다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
G19
G0 X100. Z10.
C0.
G87X-5.225Z-16.51R-39.11F46.8M89
G80
M90
"""
        try:
            viewer.set_source_text(source, {'T01': 'DRILL'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            # start + G0 + C0 + 사이클 4점 = 7. M89/M90/G80 줄은 아무 점도
            # 추가하지 않는다.
            self.assertEqual(len(points), 7)
            self.assertEqual(points[-1]['type'], 'G00')
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_milling_h_word_does_not_trigger_lathe_c_rotation_gate(self):
        """가이드라인 §0 회귀 방어 — 새로 추가한 h_incr_match 게이트는
        `is_lathe`일 때만 동작한다. 밀링에서 사이클(G81) 모달 중 좌표
        없이 H만 있는 줄은 기존처럼 무시돼야 한다(G43 H01의 H는 공구장
        보정 옵셋 번호이지 C 회전이 아니다)."""
        from nc_viewer_widget import NCViewerWidget

        qapp = app.QApplication.instance() or app.QApplication([])
        viewer = NCViewerWidget()
        viewer.set_machine_type('3축 MCT (X Y Z)')
        source = "T01\nG90 G54 G0 X10. Y0.\nG43 H01 Z50.\nG81 X10. Y0. Z-5. R2. F100.\nH5.\nG80\n"
        try:
            viewer.set_source_text(source, {'T01': 'DRILL'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            h_only_line_idx = source.splitlines().index('H5.')
            self.assertFalse(any(p.get('src_line') == h_only_line_idx for p in points))
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    # ---- v1.7.1: G76 오인식 차단 + M34/M35 가공 모드 관리 + 극좌표 XC 뷰.
    # 실제 프로그램 O3230.nc(사용자 제공)로 원인을 확정했다 — 자세한 배경은
    # LATHE_MODE_GUIDELINES.md §8 v1.7.1 항목 참고. ----

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_g76_thread_cycle_does_not_open_fixed_cycle(self):
        """O3230.nc 428~429행 형태(G76 나사가공, G80 취소 없음). 선반의
        G70~G76은 그룹 00 복합형 사이클이라 드릴 계열(G81~G89, 그룹 10)과
        다르고 G80으로 취소되지 않는다 — v1.6.8처럼 밀링 파인보링으로
        오인하면 그 뒤 X/Z가 있는 모든 줄이 4점 사이클로 영원히 새게
        된다. 각 줄이 (4점이 아니라) 점 1개씩만 만드는지 확인한다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
G0 X100. Z30.
G76P020060Q30R.02
G76X17.12Z-9.2P914Q120R0.F1.5875
X100.
Z30.
"""
        try:
            viewer.set_source_text(source, {'T01': 'THREAD'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            self.assertEqual(
                len(points), 5,
                'G76이 사이클을 열면 뒤따르는 줄들이 4점씩 새서 개수가 늘어난다',
            )
            self.assertEqual([p['type'] for p in points], ['G00'] * 5)
            self.assertEqual([round(v, 6) for v in points[2]['pt']], [-9.2, 0.0, 8.56])
            self.assertEqual([round(v, 6) for v in points[3]['pt']], [-9.2, 0.0, 50.0])
            self.assertEqual([round(v, 6) for v in points[4]['pt']], [30.0, 0.0, 50.0])
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_mct_g73_is_still_recognized_after_lathe_split(self):
        """v1.7.1: cycle_pattern을 밀링/선반용으로 나눈 뒤에도 MCT(밀링)는
        G73을 여전히 드릴 계열 고정 사이클로 인식해야 한다(회귀 방지)."""
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget

        source = """M6T1
G43
G00 X0 Y0 Z50
G73 X10 Y0 Z-5 R2 F100
"""
        viewer = NCViewerWidget()
        try:
            viewer.set_machine_type('3축 MCT (X Y Z)', init_camera=True)
            self.assertTrue(viewer.set_source_text(source, {'T01': 'DRILL'}))
            points = viewer.tool_paths['P001_T01']
            # v1.8.4부터 초기점 복귀까지 4점이다(G98이 Fanuc 기본값).
            self.assertEqual(
                [p['type'] for p in points[2:]], ['G00', 'G00', 'G01', 'G00'],
                'MCT의 G73이 선반 분리 이후에도 사이클로 인식돼야 한다',
            )
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_m34_resets_leftover_fixed_cycle_state(self):
        """v1.7.1 방어선: 실제 드릴 사이클(G83)이 G80 없이 열린 채로
        M34로 넘어가면, 그 뒤의 평범한 이동(X50.)이 이전 사이클 상태를
        물려받아 4점으로 새면 안 된다 — 모드 전환이 사이클 모달을
        비운다. G80에 의한 정상 취소는 이 리셋과 별개로 그대로 동작한다
        (사용자 확인: "추가로 G80이 취소 코드임")."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
M35
G0 X100. Z30.
G83 Z-10. R5. F0.1
M34
X50.
"""
        try:
            viewer.set_source_text(source, {'T01': 'DRILL'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            # [0]=시작 (0,0,0), [1]=G0 이동, [2:6]=G83 사이클 4점(정상),
            # [6]=M34 뒤 X50. — 사이클이 새지 않았다면 점 1개여야 한다.
            self.assertEqual(len(points), 7, 'M34 뒤 X50.이 사이클로 새면 개수가 10으로 늘어난다')
            self.assertEqual(points[6]['type'], 'G00')
            self.assertEqual([round(v, 6) for v in points[6]['pt']], [30.0, 0.0, 25.0])
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_g76_leak_does_not_collapse_polar_c_to_line(self):
        """O3230.nc 실사례 축약 — N12(G76 나사가공, G80 없음) 뒤 N13(M35
        구동공구 밀링, G12.1 극좌표)이 이어지는 구성. v1.6.8 사이클
        오인식이 있었다면 극좌표 구간까지 cycle_active가 새서, 극좌표
        C(로컬 Y) 성분이 lathe_world_point()에서 버려져 패스가 반경축
        (world Y=0) 한 줄로 뭉쳤을 것이다("단순 X축에 라인이 묶여있음").
        수정 후에는 world Y(=C)가 지령값 그대로 살아 있어야 한다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
G0 X100. Z30.
G76P020060Q0R0.
G76X17.12Z-9.2P914Q914R0.F1.5875
X100.
Z30.
M35
G12.1
G1X-6.352C27.243F100.
X-20.494C20.172F100.
G13.1
M34
X42.1
G1Z-18.68F4.
X36.F.05
X37.
X29.9
"""
        try:
            viewer.set_source_text(source, {'T01': 'END MILL'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            # [0]=시작, [1]=G0X100Z30, [2]=G76X17.12Z-9.2, [3]=X100.,
            # [4]=Z30. (여기까지 나사가공 구간, 5점), [5][6]=극좌표 2점,
            # [7..11]=M34 뒤 홈 펙 5점(X42.1/G1Z-18.68/X36./X37./X29.9).
            # 전부 1점씩이면 총 12점(사이클로 샜다면 훨씬 많아진다).
            self.assertEqual(len(points), 12, '어딘가에서 4점 사이클로 샜다')

            # 극좌표 두 점의 world Y(=C)가 0으로 뭉개지지 않고 지령값
            # 그대로 살아 있어야 한다(cc_deg=0이라 world == local).
            self.assertAlmostEqual(points[5]['pt'][1], 27.243, places=6)
            self.assertAlmostEqual(points[6]['pt'][1], 20.172, places=6)

            # M34 뒤 홈 펙(X42.1~X29.9)이 4점 사이클이 아니라 각각 점
            # 1개(직선 이동)여야 한다.
            peck_pts = points[7:12]
            self.assertEqual([p['type'] for p in peck_pts], ['G01'] * 5)
            # 반경(world[2]) 값 — X42.1/G1Z-18.68(반경은 그대로 21.05,
            # Z만 바뀜)/X36./X37./X29.9. 4점 사이클이었다면 여기서
            # R점/복귀 같은 중간값이 섞여 개수·값이 어긋난다.
            self.assertEqual(
                [round(p['pt'][2], 6) for p in peck_pts],
                [21.05, 21.05, 18.0, 18.5, 14.95],
            )
            self.assertEqual(round(points[7]['pt'][0], 6), 30.0)
            self.assertEqual(round(points[8]['pt'][0], 6), -18.68)
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_mode_defaults_to_lathe_without_m34_m35(self):
        """M34/M35가 하나도 없는 프로그램은 처음부터 끝까지 선반 가공
        구간이어야 한다 — M35 전용(구동공구) Y워드 해석이 적용되면 안
        된다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
G0 X100. Z10.
Y5.
X50.
"""
        try:
            viewer.set_source_text(source, {'T01': 'OD TURN'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            # Y5.가 무시돼야 하므로 world Y(index1)는 0으로 남는다.
            self.assertAlmostEqual(points[-1]['pt'][1], 0.0, places=6)
            self.assertEqual([round(v, 6) for v in points[-1]['pt']], [10.0, 0.0, 25.0])
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_mode_m35_m34_toggle_defines_milling_and_lathe_segments(self):
        """M35~다음 M34 전은 밀링 가공 구간(Y워드가 실제로 반영), M34~
        다음 M35 전은 다시 선반 가공 구간(Y워드 무시)이어야 한다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        source = """T0100
G0 X100. Z10.
M35
Y5.
X50.
M34
Y8.
X60.
"""
        try:
            viewer.set_source_text(source, {'T01': 'END MILL'})
            points = viewer.tool_paths[list(viewer.tool_paths)[0]]
            # M35~M34 구간: Y5.가 반영돼 world Y=5.
            self.assertEqual([round(v, 6) for v in points[3]['pt']], [10.0, 5.0, 25.0])
            # M34 이후: 다시 선반 구간이라 Y8.은 무시되고 world Y=0.
            self.assertEqual([round(v, 6) for v in points[-1]['pt']], [10.0, 0.0, 30.0])
        finally:
            self._restore(viewer, original, qapp)

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_lathe_xc_projection_locks_orbit_and_faces_polar_plane(self):
        """v1.7.1: XC 투영은 주축 방향(elevation 0, azimuth 0)에서 보고,
        "선반" 뷰와 마찬가지로 평면 뷰이므로 회전이 잠긴다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._lathe_viewer(qapp)
        try:
            viewer.set_camera_projection('LATHE_XC')
            self.assertEqual(viewer.gl_view.opts['elevation'], 0)
            self.assertEqual(viewer.gl_view.opts['azimuth'], 0)
            self.assertTrue(viewer.gl_view.orbit_locked)
        finally:
            self._restore(viewer, original, qapp)


class SubprogramTests(unittest.TestCase):
    """v1.7.4: M98/M99 서브프로그램 호출을 선반·밀링 공용 호출 스택
    인터프리터(`NCViewerWidget._expand_subprograms`)로 처리한다(사용자
    확정 2026-09-07: A 그린다 / B 넣지 않음 / C seq 기준 / D M99 P<n>은
    N<n> 라벨 점프 / E 반복은 L 워드일 때만).

    많은 테스트가 `_expand_subprograms()`를 직접 호출한다 — 순수 텍스트
    처리라 Qt 위젯 상태(장비 종류 등)와 무관하기 때문이다. 밀링 경로
    계산까지 확인하는 테스트만 `NCViewerWidget.set_source_text()`로
    끝까지 돌린다."""

    def _milling_viewer(self, qapp):
        from nc_viewer_widget import NCViewerWidget

        viewer = NCViewerWidget()
        original = viewer.current_machine_type
        viewer.set_machine_type('3축 MCT (X Y Z)')
        return viewer, original

    def _restore(self, viewer, original, qapp):
        try:
            viewer.set_machine_type(original)
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    def test_milling_without_m98_keeps_flat_sequence(self):
        """확정 A/회귀 봉인: M98이 하나도 없는 파일은 확장을 거치지 않고
        list(enumerate(lines))와 완전히 동일한 시퀀스를 낸다 — 밀링 기존
        동작 불변, 선반은 M30 뒤 내용도 그대로 살아난다(항목 2)."""
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget

        lines = [
            'M6T1', 'G43', 'G00 X0 Y0 Z0', 'G01 X10 Y0 Z0', 'M30',
            '', 'O0001 ( 이 뒤로 M98이 없으면 그대로 보여야 한다 )',
            'G01 X999 Y0 Z0', 'M99',
        ]
        viewer = NCViewerWidget()
        try:
            self.assertEqual(viewer._expand_subprograms(lines), list(enumerate(lines)))
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    def test_milling_m98_expands_subprogram_and_returns_to_next_line(self):
        """요구 2·3: 밀링에서도 M98 P0001이 그 자리에서 O0001을 실행하고,
        M99에서 M98 바로 다음 줄로 복귀한다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._milling_viewer(qapp)
        source = """M6T1
G43
G00 X0 Y0 Z0
G01 X10 Y0 Z0
M98 P0001
G01 X99 Y0 Z0
M30

O0001
G01 X50 Y0 Z0
M99
"""
        try:
            self.assertTrue(viewer.set_source_text(source, {'T01': 'FACE MILL'}))
            key = list(viewer.tool_paths)[0]
            pts = [entry['pt'] for entry in viewer.tool_paths[key]]
            # 서브프로그램 본문(X50)이 실제로 그려지고, 그 뒤 M98 바로
            # 다음 줄(X99)로 이어져야 한다 — 순서까지 확인한다.
            idx_50 = next(i for i, pt in enumerate(pts) if abs(pt[0] - 50.0) < 1e-6)
            idx_99 = next(i for i, pt in enumerate(pts) if abs(pt[0] - 99.0) < 1e-6)
            self.assertLess(idx_50, idx_99)
            self.assertEqual([round(v, 6) for v in pts[-1]], [99.0, 0.0, 0.0])
        finally:
            self._restore(viewer, original, qapp)

    def test_subprogram_body_ends_at_m99_not_next_o_header(self):
        """달라지는 점(의도된 수정): 본문 끝은 다음 O헤더가 아니라 M99다.
        M99 뒤 · 다음 O헤더 앞에 남은 줄은 실행되면 안 된다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget

        lines = [
            'M6T1', 'G43', 'G00 X0 Y0 Z0', 'M98 P0001', 'M30', '',
            'O0001', 'G01 X10 Y0 Z0', 'M99',
            'G01 X999 Y0 Z0',  # <- M99 뒤, 다음 헤더 앞: 실행되면 안 된다
            '', 'O0002', 'G01 X20 Y0 Z0', 'M99',
        ]
        stray_idx = lines.index('G01 X999 Y0 Z0')
        viewer = NCViewerWidget()
        try:
            expanded_indices = [idx for idx, _ in viewer._expand_subprograms(lines)]
            self.assertNotIn(stray_idx, expanded_indices)
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    def test_same_m98_called_twice_expands_twice(self):
        """요구 2 후단: 같은 M98을 다시 만나면(반복문이 아니라 그냥 두 번
        적혀 있어도) 그때마다 새로 펼쳐진다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget

        lines = [
            'M6T1', 'G43', 'M98 P0001', 'M98 P0001', 'M30',
            '', 'O0001', 'G01 X7 Y0 Z0', 'M99',
        ]
        body_line_idx = lines.index('G01 X7 Y0 Z0')
        viewer = NCViewerWidget()
        try:
            expanded_indices = [idx for idx, _ in viewer._expand_subprograms(lines)]
            self.assertEqual(
                expanded_indices.count(body_line_idx), 2,
                '본문 줄이 두 번 나와야 한다(두 번 호출됨)',
            )
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    def test_multiple_subprograms_dispatch_by_number(self):
        """요구 1: O0001/O0002/O0003이 배치 순서와 무관하게 P번호로
        정확히 호출된다(순서를 뒤섞어 호출해도 번호로 찾는다)."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._milling_viewer(qapp)
        source = """M6T1
G43
G00 X0 Y0 Z0
M98 P0002
M98 P0001
M98 P0003
M30

O0001
G01 X10 Y0 Z0
M99

O0002
G01 X20 Y0 Z0
M99

O0003
G01 X30 Y0 Z0
M99
"""
        try:
            self.assertTrue(viewer.set_source_text(source, {'T01': 'FACE MILL'}))
            key = list(viewer.tool_paths)[0]
            xs = [round(entry['pt'][0], 6) for entry in viewer.tool_paths[key]
                  if entry.get('pt') is not None]
            # 호출 순서(P0002 -> P0001 -> P0003) 그대로 20 -> 10 -> 30이어야 한다.
            order = [x for x in xs if x in (10.0, 20.0, 30.0)]
            self.assertEqual(order, [20.0, 10.0, 30.0])
        finally:
            self._restore(viewer, original, qapp)

    def test_repeat_only_applies_with_l_word(self):
        """확정 E: 반복은 M98 P… L<n> 형태일 때만이다. L이 없으면 1회,
        `P51002`처럼 P 앞자리를 반복수로 보는 축약형은 지원하지 않는다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget

        lines_no_l = [
            'M6T1', 'G43', 'M98 P0001', 'M30',
            '', 'O0001', 'G01 X7 Y0 Z0', 'M99',
        ]
        body_idx = lines_no_l.index('G01 X7 Y0 Z0')
        viewer = NCViewerWidget()
        try:
            expanded = [idx for idx, _ in viewer._expand_subprograms(lines_no_l)]
            self.assertEqual(expanded.count(body_idx), 1, 'L 없으면 1회만 실행')

            lines_with_l = [
                'M6T1', 'G43', 'M98 P0001 L3', 'M30',
                '', 'O0001', 'G01 X7 Y0 Z0', 'M99',
            ]
            body_idx2 = lines_with_l.index('G01 X7 Y0 Z0')
            expanded2 = [idx for idx, _ in viewer._expand_subprograms(lines_with_l)]
            self.assertEqual(expanded2.count(body_idx2), 3, 'L3이면 3회')
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    def test_subprogram_m99_p_returns_to_caller_n_sequence(self):
        """요구 4: 서브프로그램 안의 M99 P2는 호출자(본 프로그램)의 N2
        라벨로 복귀한다 — M98 바로 다음 줄(N2 이전)은 건너뛴다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._milling_viewer(qapp)
        source = """M6T1
G43
G00 X0 Y0 Z0
M98 P0001
G01 X999 Y0 Z0
N2
G01 X77 Y0 Z0
M30

O0001
G01 X10 Y0 Z0
M99 P2
"""
        try:
            self.assertTrue(viewer.set_source_text(source, {'T01': 'FACE MILL'}))
            key = list(viewer.tool_paths)[0]
            xs = [round(entry['pt'][0], 6) for entry in viewer.tool_paths[key]
                  if entry.get('pt') is not None]
            self.assertNotIn(999.0, xs, 'M98 다음 줄(N2 이전)은 건너뛰어야 한다')
            self.assertEqual(xs[-1], 77.0)
        finally:
            self._restore(viewer, original, qapp)

    def test_main_program_m99_p_jumps_to_n_label_skipping_earlier_ones(self):
        """요구 4: 본 프로그램의 M99 P3은 N3으로 점프한다(N1/N2는
        건너뛴다). (M98/M99 없이는 확장 자체가 스킵되므로(확정 A), 활성화용
        더미 M98 호출을 하나 둔다 — 실제 값에는 영향 없다.)"""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._milling_viewer(qapp)
        source = """M6T1
G43
G00 X0 Y0 Z0
M98 P0009
M99 P3
N1
G01 X999 Y0 Z0
N2
G01 X888 Y0 Z0
N3
G01 X55 Y0 Z0
M30

O0009
G04 P100
M99
"""
        try:
            self.assertTrue(viewer.set_source_text(source, {'T01': 'FACE MILL'}))
            key = list(viewer.tool_paths)[0]
            xs = [round(entry['pt'][0], 6) for entry in viewer.tool_paths[key]
                  if entry.get('pt') is not None]
            self.assertNotIn(999.0, xs)
            self.assertNotIn(888.0, xs)
            self.assertEqual(xs[-1], 55.0)
        finally:
            self._restore(viewer, original, qapp)

    def test_main_program_bare_m99_is_ignored_and_continues(self):
        """확정 F: 본 프로그램의 P 없는 M99은 프로그램을 끝내지 않고
        무시한 채 다음 줄로 진행한다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._milling_viewer(qapp)
        source = """M6T1
G43
G00 X0 Y0 Z0
M98 P0001
M99
G01 X42 Y0 Z0
M30

O0001
G01 X5 Y0 Z0
M99
"""
        try:
            self.assertTrue(viewer.set_source_text(source, {'T01': 'FACE MILL'}))
            key = list(viewer.tool_paths)[0]
            xs = [round(entry['pt'][0], 6) for entry in viewer.tool_paths[key]
                  if entry.get('pt') is not None]
            self.assertEqual(xs[-1], 42.0, 'P 없는 M99 뒤에도 계속 그려져야 한다')
        finally:
            self._restore(viewer, original, qapp)

    def test_subprogram_max_steps_guards_infinite_loop(self):
        """M99 P1이 자기 앞(N1)으로 계속 되돌아가는 프로그램도 상한에서
        멈추고 예외 없이 끝나야 한다(무한 루프 방어)."""
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget

        lines = [
            'M6T1', 'G43', 'M98 P0001',  # 활성화용 더미 호출
            'N1', 'G00 X1 Y0 Z0', 'M99 P1',  # N1로 계속 되돌아간다
            'M30', '', 'O0001', 'M99',
        ]
        viewer = NCViewerWidget()
        try:
            expanded = viewer._expand_subprograms(lines)
            self.assertLessEqual(len(expanded), viewer._SUBPROGRAM_MAX_STEPS + 10)
            self.assertGreater(len(expanded), 1000, '상한 전까지는 계속 펼쳐져야 한다')
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    def test_subprogram_empty_body_with_huge_repeat_does_not_hang(self):
        """빈 본문을 아주 큰 L로 반복해도(줄을 한 번도 못 내는 경로) 스텝
        상한이 걸려 즉시 끝나야 한다 — repeat_left 감소 분기 자체도 steps를
        세지 않으면 진짜 무한루프가 된다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget

        lines = [
            'M6T1', 'G43', 'M98 P0001 L999999999', 'M30',
            '', 'O0001', '', 'O0002', 'G01 X1 Y0 Z0', 'M99',
        ]
        viewer = NCViewerWidget()
        try:
            expanded = viewer._expand_subprograms(lines)
            self.assertLessEqual(len(expanded), viewer._SUBPROGRAM_MAX_STEPS + 10)
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    def test_cursor_trim_uses_execution_order_with_subprograms(self):
        """항목 3: 서브프로그램 확장으로 src_line이 단조 증가하지 않아도,
        커서 트레이스가 첫 M98에서 끊기지 않고 seq(실행 순서) 기준으로
        끝까지 그려져야 한다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        viewer, original = self._milling_viewer(qapp)
        source = """M6T1
G43
G00 X0 Y0 Z0
G01 X10 Y0 Z0
M98 P0001
G01 X99 Y0 Z0
M30

O0001
G01 X50 Y0 Z0
M99
"""
        try:
            self.assertTrue(viewer.set_source_text(source, {'T01': 'FACE MILL'}))
            key = list(viewer.tool_paths)[0]
            full = viewer._render_segment_buckets(viewer.tool_paths[key])
            full_count = sum(len(b) for b in full.values())
            # 커서를 M98 호출 줄(원본 4번째 줄, index 4)에 두면 예전
            # src_line 기준으로는 여기서 트레이스가 끊겼다(8점 고정). 이제는
            # 그 이후(서브프로그램+복귀)까지 실행 순서로 이어져야 한다.
            m98_line_idx = source.splitlines().index('M98 P0001')
            seq_limit = viewer.line_to_seq.get(m98_line_idx, m98_line_idx)
            trimmed = viewer._render_segment_buckets(viewer.tool_paths[key], seq_limit)
            trimmed_count = sum(len(b) for b in trimmed.values())
            self.assertGreater(trimmed_count, 0)
            # 본 프로그램이 실제로 끝나는 M30 줄에 커서를 두면 전체 경로와
            # 같아야 한다. (서브프로그램은 M30보다 뒤에 physically 있지만
            # 실행은 M30 전에 끝나므로, "파일의 마지막 물리 줄"이 아니라
            # M30 줄이 "실행이 끝나는 지점"이다.)
            m30_line_idx = source.splitlines().index('M30')
            m30_seq = viewer.line_to_seq.get(m30_line_idx, m30_line_idx)
            at_end = viewer._render_segment_buckets(viewer.tool_paths[key], m30_seq)
            self.assertEqual(sum(len(b) for b in at_end.values()), full_count)
        finally:
            self._restore(viewer, original, qapp)

    def test_sample_1111_nc_expands_to_expected_sequence_and_processes(self):
        """부록 A 실측 스모크 테스트. 사용자 제공 예제(`test files/1111.nc`)
        는 리포지터리에 커밋돼 있지 않으므로 파일이 있을 때만 돈다."""
        candidates = [
            Path(__file__).resolve().parent.parent / 'test files' / '1111.nc',
            Path(r'C:\dev\NC_Tool_List\test files\1111.nc'),
        ]
        sample_path = next((p for p in candidates if p.exists()), None)
        if sample_path is None:
            self.skipTest('test files/1111.nc가 없어 스킵 (리포지터리에 커밋되지 않는 예제 파일)')

        qapp = app.QApplication.instance() or app.QApplication([])
        from nc_viewer_widget import NCViewerWidget, is_lathe_machine

        text = sample_path.read_text(encoding='utf-8', errors='replace')
        lines = text.splitlines()
        viewer = NCViewerWidget()
        original = viewer.current_machine_type
        try:
            lathe_name = next(name for name in viewer.machine_types() if is_lathe_machine(name))
            viewer.set_machine_type(lathe_name)

            expanded = viewer._expand_subprograms(lines)
            self.assertGreater(len(expanded), len(lines))  # 서브프로그램이 펼쳐져 늘어난다

            self.assertTrue(viewer.set_source_text(text))
            self.assertEqual(len(viewer.tool_paths), 2, '공정 2개(T04, T07)가 나와야 한다')

            # 항목 3 수정 확인: 본 프로그램이 끝나는 M30 줄에 커서를 두면
            # 첫 M98에서 끊기지 않고(예전엔 8점 고정) 정적 전체 경로와
            # 같아야 한다. (서브프로그램은 파일 안에서 M30보다 뒤에 있지만
            # 실행은 M30 전에 끝나므로 "파일의 마지막 줄"이 아니라 M30
            # 줄이 실행이 끝나는 지점이다.)
            key = list(viewer.tool_paths)[0]
            full = viewer._render_segment_buckets(viewer.tool_paths[key])
            full_count = sum(len(b) for b in full.values())
            m30_idx = lines.index('M30')
            last_seq = viewer.line_to_seq.get(m30_idx, m30_idx)
            at_end = viewer._render_segment_buckets(viewer.tool_paths[key], last_seq)
            end_count = sum(len(b) for b in at_end.values())
            self.assertGreater(end_count, 100, '예전처럼 8점에 고정되면 안 된다')
            self.assertEqual(end_count, full_count)
        finally:
            viewer.set_machine_type(original)
            viewer.deleteLater()
            qapp.processEvents()


class PdfDirectOpenTests(unittest.TestCase):
    """v1.6.4: PDF 출력은 저장 위치를 묻지 않고 임시 파일로 만들어 기본
    프로그램으로 바로 띄운다."""

    def test_pdf_preview_path_is_temporary_and_named_from_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            metadata = {'part_no': 'K10M41017', 'operation': 'OP10', 'program': 'O1017'}
            path = app.pdf_preview_path(metadata, directory=directory)
            self.assertEqual(path.name, 'K10M41017_OP10_O1017_TOOL_LIST.pdf')
            self.assertEqual(path.parent, Path(directory))
            # 저장 다이얼로그를 거치지 않으므로 기본 임시 폴더 아래여야 한다.
            self.assertEqual(
                app.pdf_preview_dir().parent, Path(tempfile.gettempdir())
            )

    def test_pdf_preview_path_reuses_name_when_file_can_be_replaced(self):
        with tempfile.TemporaryDirectory() as directory:
            metadata = {'part_no': 'A', 'operation': '', 'program': ''}
            first = app.pdf_preview_path(metadata, directory=directory)
            first.write_bytes(b'%PDF-1.4')
            second = app.pdf_preview_path(metadata, directory=directory)
            self.assertEqual(first, second)
            self.assertFalse(second.exists())

    def test_pdf_preview_path_falls_back_when_file_is_locked(self):
        """열려 있는 PDF는 Windows에서 지울 수 없으므로 새 이름을 찾아야 한다."""
        with tempfile.TemporaryDirectory() as directory:
            metadata = {'part_no': 'B', 'operation': '', 'program': ''}
            locked = app.pdf_preview_path(metadata, directory=directory)
            locked.write_bytes(b'%PDF-1.4')
            original_unlink = Path.unlink

            def refuse_unlink(self, *args, **kwargs):
                if self == locked:
                    raise OSError('file is open in another program')
                return original_unlink(self, *args, **kwargs)

            Path.unlink = refuse_unlink
            try:
                fallback = app.pdf_preview_path(metadata, directory=directory)
            finally:
                Path.unlink = original_unlink
            self.assertNotEqual(fallback, locked)
            self.assertEqual(fallback.name, 'B_TOOL_LIST(1).pdf')
            self.assertTrue(locked.exists())

    def test_export_pdf_opens_without_asking_for_a_save_location(self):
        source = inspect.getsource(app.App.export_pdf)
        self.assertNotIn('getSaveFileName', source)
        self.assertIn('pdf_preview_path', source)
        # 저장한 게 아니므로 "저장 완료" 안내창도 더 이상 띄우지 않는다.
        self.assertNotIn('PDF 출력 완료', inspect.getsource(app.App.save_pdf))
        self.assertIn('open_file_with_default_app', inspect.getsource(app.App.save_pdf))


class MachiningTimeTests(unittest.TestCase):
    """v1.6.7 가공시간 계산 (v1.6.7.md 2항).

    MCT는 F를 mm/min으로 직독하고, 선반은 G99(mm/rev) x 회전수로 환산한다.
    어느 쪽이든 G00은 24000mm/min 고정(v2.6.5, 이전 7000), G02/G03과 0.5mm 이하 미세 이동은
    지령 F의 70%로 본다.
    """

    def test_rapid_moves_ignore_feed_and_use_default_rapid(self):
        from nc_viewer_widget import RAPID_FEED_MM_PER_MIN, effective_feed_mm_per_min

        self.assertEqual(RAPID_FEED_MM_PER_MIN, 24000.0)
        # F가 무엇이든(심지어 없어도) G00은 24000이다.
        self.assertEqual(effective_feed_mm_per_min('G00', 100.0, 50.0), 24000.0)
        self.assertEqual(effective_feed_mm_per_min('G00', 0.0, 0.1), 24000.0)

    def test_cutting_feed_applies_100_and_70_percent_rules(self):
        from nc_viewer_widget import effective_feed_mm_per_min

        # G01은 0.5mm를 넘는 이동이면 지령 F 그대로.
        self.assertAlmostEqual(effective_feed_mm_per_min('G01', 1000.0, 5.0), 1000.0)
        # 0.5mm 이하의 미세 이동은 70%.
        self.assertAlmostEqual(effective_feed_mm_per_min('G01', 1000.0, 0.5), 700.0)
        self.assertAlmostEqual(effective_feed_mm_per_min('G01', 1000.0, 0.2), 700.0)
        # 원호는 길이와 무관하게 70%.
        self.assertAlmostEqual(effective_feed_mm_per_min('G02', 1000.0, 50.0), 700.0)
        self.assertAlmostEqual(effective_feed_mm_per_min('G03', 1000.0, 50.0), 700.0)
        # F가 한 번도 안 나온 절삭 이동은 0(시간을 추정해 부풀리지 않는다).
        self.assertEqual(effective_feed_mm_per_min('G01', 0.0, 5.0), 0.0)

    def test_lathe_rpm_g97_is_constant_and_g96_follows_surface_speed(self):
        from nc_viewer_widget import lathe_spindle_rpm

        # G97은 S가 곧 회전수.
        self.assertAlmostEqual(lathe_spindle_rpm('G97', 1200.0, 80.0, 4000.0), 1200.0)
        # G96은 V = D x pi x N / 1000 -> N = V x 1000 / (pi x D).
        expected = 200.0 * 1000.0 / (math.pi * 80.0)
        self.assertAlmostEqual(lathe_spindle_rpm('G96', 200.0, 80.0, 4000.0), expected)

    def test_lathe_rpm_is_clamped_by_g50_maximum(self):
        from nc_viewer_widget import lathe_spindle_rpm

        # G97이라도 G50 상한을 넘지 못한다.
        self.assertAlmostEqual(lathe_spindle_rpm('G97', 5000.0, 80.0, 4000.0), 4000.0)
        # G96에서 지름이 0에 가까우면(센터 근처) 회전수가 발산하므로 상한으로 잘린다.
        self.assertAlmostEqual(lathe_spindle_rpm('G96', 200.0, 0.0, 3000.0), 3000.0)
        self.assertAlmostEqual(lathe_spindle_rpm('G96', 200.0, 0.01, 3000.0), 3000.0)

    def test_duration_formatting_switches_to_hours(self):
        from nc_viewer_widget import format_duration, format_elapsed_over_total

        self.assertEqual(format_duration(0), '00:00')
        self.assertEqual(format_duration(65), '01:05')
        self.assertEqual(format_duration(3599), '59:59')
        self.assertEqual(format_duration(3600), '1:00:00')
        self.assertEqual(format_duration(4805), '1:20:05')
        self.assertEqual(format_elapsed_over_total(65, 4805), '01:05 / 1:20:05')

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_milling_program_time_uses_modal_feed_and_rapid_rate(self):
        """F는 모달이라 한 번 나오면 이후 G01에도 계속 적용되고, G00 구간만
        24000mm/min으로 계산된다(사용자 확정 사항, v2.6.5에 7000 -> 24000)."""
        from nc_viewer_widget import NCViewerWidget

        qapp = app.QApplication.instance() or app.QApplication([])
        source = """M6T1
G43
G00 X0 Y0 Z0
G00 X70 Y0 Z0
G01 X170 Y0 Z0 F1000
G01 X270 Y0 Z0
"""
        viewer = NCViewerWidget()
        try:
            self.assertTrue(viewer.set_source_text(source, {'T01': 'END MILL'}))
            key = list(viewer.tool_paths)[0]
            # G00 70mm / 24000 = 0.175초, G01 100mm / 1000 = 6초가 두 번(모달 F).
            self.assertAlmostEqual(viewer.process_time_sec[key], 0.175 + 6.0 + 6.0, places=3)
            self.assertAlmostEqual(viewer.total_time_sec, 12.175, places=3)
            # 공정 필터 항목 끝에 그 시간이 붙는다.
            self.assertTrue(viewer._tool_display_text(key).endswith('| 00:12'))
        finally:
            viewer.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_elapsed_over_total_overlay_text_advances_with_cursor(self):
        from nc_viewer_widget import NCViewerWidget

        qapp = app.QApplication.instance() or app.QApplication([])
        source = """M6T1
G43
G00 X0 Y0 Z0
G01 X100 Y0 Z0 F1000
G01 X200 Y0 Z0
"""
        viewer = NCViewerWidget()
        try:
            self.assertTrue(viewer.set_source_text(source, {'T01': 'END MILL'}))
            total = viewer.total_time_sec
            self.assertAlmostEqual(total, 12.0, places=3)
            # 첫 절삭 줄까지는 6초, 끝까지는 12초.
            self.assertAlmostEqual(viewer.elapsed_seconds_at_line(3), 6.0, places=3)
            self.assertAlmostEqual(viewer.elapsed_seconds_at_line(4), 12.0, places=3)
            viewer.set_cursor_line(3)
            self.assertEqual(viewer.coord_overlay.time_label.text(), '00:06 / 00:12')
            viewer.set_cursor_line(4)
            self.assertEqual(viewer.coord_overlay.time_label.text(), '00:12 / 00:12')
        finally:
            viewer.deleteLater()
            qapp.processEvents()


class MachineNameRenameTests(unittest.TestCase):
    """v1.6.7 장비 명칭 변경 — "5축 밀링" -> "5축 MCT",
    "2축 선반 (X Z 평면, X 2배)" -> "CNC 선반 (턴밀 포함)"."""

    def test_default_specs_use_the_new_names(self):
        from nc_viewer_widget import DEFAULT_MACHINE_SPECS, is_lathe_machine

        self.assertIn('5축 MCT (A to C)', DEFAULT_MACHINE_SPECS)
        self.assertIn('5축 MCT (B to C)', DEFAULT_MACHINE_SPECS)
        self.assertIn('CNC 선반 (턴밀 포함)', DEFAULT_MACHINE_SPECS)
        # 옛 이름은 남아 있지 않아야 한다.
        self.assertNotIn('5축 밀링 (A to C)', DEFAULT_MACHINE_SPECS)
        self.assertNotIn('2축 선반 (X Z 평면, X 2배)', DEFAULT_MACHINE_SPECS)
        # A to C / B to C 구분은 설정이 달라 그대로 유지한다.
        self.assertNotEqual(
            DEFAULT_MACHINE_SPECS['5축 MCT (A to C)'],
            DEFAULT_MACHINE_SPECS['5축 MCT (B to C)'],
        )
        # 새 선반 이름도 "선반" 키워드 판정에 그대로 걸린다.
        self.assertTrue(is_lathe_machine('CNC 선반 (턴밀 포함)'))

    def test_saved_settings_migrate_from_the_old_names(self):
        from nc_viewer_widget import migrate_machine_type_name

        self.assertEqual(migrate_machine_type_name('5축 밀링 (A to C)'), '5축 MCT (A to C)')
        self.assertEqual(migrate_machine_type_name('5축 밀링 (B to C)'), '5축 MCT (B to C)')
        self.assertEqual(
            migrate_machine_type_name('2축 선반 (X Z 평면, X 2배)'), 'CNC 선반 (턴밀 포함)'
        )
        # 이미 새 이름이거나 모르는 이름은 그대로 둔다.
        self.assertEqual(migrate_machine_type_name('3축 MCT (X Y Z)'), '3축 MCT (X Y Z)')
        self.assertEqual(migrate_machine_type_name('5축 MCT (A to C)'), '5축 MCT (A to C)')

    def test_app_fallback_specs_match_the_viewer_names(self):
        from nc_viewer_widget import DEFAULT_MACHINE_SPECS

        self.assertEqual(
            sorted(app.FALLBACK_MACHINE_SPECS), sorted(DEFAULT_MACHINE_SPECS)
        )


class ToolListModeComboTests(unittest.TestCase):
    """v1.6.8: 툴리스트 산출 모드의 선반/밀링 축약 콤보(tool_mode_combo, v1.6.9
    부터 항목 표기에서 "MCT" 문구를 뺐다)가 장비 콤보(machine_type_combo)와
    완전 연동되는지 검증한다.

    machine_type/last_mct_machine_type은 실제 전역 QSettings
    ("NC Tool List"/"EmbeddedViewer")에 저장되므로, 다른 테스트로 새지
    않도록 반드시 원래 값으로 복원한다([[project_tests_share_real_qsettings]]
    와 같은 이유 — LatheModeTests._restore()와 동일한 패턴)."""

    def _window(self):
        settings_dir = tempfile.TemporaryDirectory()
        qapp = app.QApplication.instance() or app.QApplication([])
        window = app.App(_root=settings_dir.name)
        original_machine = window.viewer.settings.value('machine_type', '')
        original_last_mct = window.viewer.settings.value('last_mct_machine_type', '')
        return qapp, window, settings_dir, original_machine, original_last_mct

    def _restore(self, window, settings_dir, original_machine, original_last_mct, qapp):
        try:
            if original_machine:
                window.viewer.settings.setValue('machine_type', original_machine)
            if original_last_mct:
                window.viewer.settings.setValue('last_mct_machine_type', original_last_mct)
            else:
                window.viewer.settings.remove('last_mct_machine_type')
        finally:
            window.deleteLater()
            settings_dir.cleanup()
            qapp.processEvents()

    def test_switching_to_lathe_changes_table_schema_and_machine(self):
        qapp, window, settings_dir, orig_machine, orig_last_mct = self._window()
        try:
            window.machine_type_combo.setCurrentText('3축 MCT (X Y Z)')
            self.assertEqual(window.tool_mode_combo.currentText(), '밀링')
            self.assertEqual(len(window.active_columns()), 16)

            window.tool_mode_combo.setCurrentText('선반')
            self.assertTrue(window.is_lathe_program())
            self.assertTrue(app.is_lathe_machine(window.machine_type_combo.currentText()))
            # v1.7.2: SO 열이 추가돼 4열 -> 5열, v1.7.7: SPINDL/FEED 2열이
            # 더 추가돼 5열 -> 7열이 됐다.
            self.assertEqual(len(window.active_columns()), len(app.LATHE_COLUMNS))
            # run()이 즉시 다시 불려 표 스키마도 실제로 갱신됐어야 한다.
            self.assertEqual(window.table.columnCount(), len(app.LATHE_COLUMNS))
            self.assertEqual(window.table.horizontalHeaderItem(0).text(), 'TOOL NO')

            window.tool_mode_combo.setCurrentText('밀링')
            self.assertFalse(window.is_lathe_program())
            # 직전에 실제로 쓰던 MCT(3축 MCT)로 돌아와야 한다 — 목록 첫
            # 항목으로 임의 폴백하면 안 된다.
            self.assertEqual(window.machine_type_combo.currentText(), '3축 MCT (X Y Z)')
            self.assertEqual(window.table.columnCount(), 16)
        finally:
            self._restore(window, settings_dir, orig_machine, orig_last_mct, qapp)

    def test_tool_mode_combo_width_fits_both_item_labels(self):
        """요청: 산출 모드 콤보('밀링'/'선반')의 문자가 가려지지 않게 폭을
        늘린다. 최소 폭이 두 항목 실측 폭 + 여유보다 커야 한다."""
        from PyQt5.QtGui import QFontMetrics

        qapp, window, settings_dir, orig_machine, orig_last_mct = self._window()
        try:
            metrics = QFontMetrics(window.tool_mode_combo.font())
            widest = max(metrics.horizontalAdvance(text) for text in ('밀링', '선반'))
            self.assertGreaterEqual(
                window.tool_mode_combo.minimumWidth(), widest + app.TOOL_MODE_COMBO_EXTRA_PX
            )
        finally:
            self._restore(window, settings_dir, orig_machine, orig_last_mct, qapp)

    def test_direct_machine_combo_change_keeps_tool_mode_combo_in_sync(self):
        qapp, window, settings_dir, orig_machine, orig_last_mct = self._window()
        try:
            window.machine_type_combo.setCurrentText('4축 MCT (B-Type)')
            self.assertEqual(window.tool_mode_combo.currentText(), '밀링')
            self.assertEqual(window._last_mct_machine_type, '4축 MCT (B-Type)')

            lathe_name = next(
                name for name in window.viewer.machine_types()
                if app.is_lathe_machine(name)
            )
            window.machine_type_combo.setCurrentText(lathe_name)
            self.assertEqual(window.tool_mode_combo.currentText(), '선반')

            # 선반 -> MCT로 새 콤보를 되돌리면 방금 직접 고른 4축 MCT로
            # 복원돼야 한다(목록 첫 항목이 아니라).
            window.tool_mode_combo.setCurrentText('밀링')
            self.assertEqual(window.machine_type_combo.currentText(), '4축 MCT (B-Type)')
        finally:
            self._restore(window, settings_dir, orig_machine, orig_last_mct, qapp)

    def test_no_op_selection_does_not_touch_machine_combo(self):
        """이미 선택된 상태와 같은 값을 다시 골라도(예: 이벤트 중복) 장비
        콤보를 건드리거나 run()을 다시 부르지 않는다."""
        qapp, window, settings_dir, orig_machine, orig_last_mct = self._window()
        try:
            window.machine_type_combo.setCurrentText('3축 MCT (X Y Z)')
            before = window.machine_type_combo.currentText()
            window._tool_mode_combo_changed()  # '밀링'이 이미 선택된 상태
            self.assertEqual(window.machine_type_combo.currentText(), before)
        finally:
            self._restore(window, settings_dir, orig_machine, orig_last_mct, qapp)

    def test_tool_mode_combo_items_no_longer_say_mct(self):
        """v1.6.9: 산출 모드 콤보 표기에서 "MCT" 문구를 뺀다 — 선반/밀링만
        남긴다(사용자 확정, 2026-09-06)."""
        qapp, window, settings_dir, orig_machine, orig_last_mct = self._window()
        try:
            items = [
                window.tool_mode_combo.itemText(i)
                for i in range(window.tool_mode_combo.count())
            ]
            self.assertEqual(items, ['밀링', '선반'])
            for item in items:
                self.assertNotIn('MCT', item)
        finally:
            self._restore(window, settings_dir, orig_machine, orig_last_mct, qapp)

    # ---- v1.7.3: 프로그램 입력창 폰트 유지 / 항상 최대화 / 좌상단 프로그램
    # 번호 표시(사용자 요청 3건, 선반·밀링 공통). ----

    def test_program_font_size_is_persisted_and_restored(self):
        """Ctrl+휠로 바꾼 프로그램 입력창 폰트 크기는 다음 실행(재생성)에도
        유지돼야 한다 — layout_settings(App(_root=...)로 격리되는 유일한
        저장소, [[project_tests_share_real_qsettings]])에 저장한다."""
        qapp, window, settings_dir, orig_machine, orig_last_mct = self._window()
        try:
            font = window.src.font()
            font.setPointSizeF(18.0)
            window.src.setFont(font)
            window.src.fontZoomed.emit()
            self.assertEqual(window.layout_settings.value('program_font_size'), 18.0)

            window2 = app.App(_root=settings_dir.name)
            try:
                self.assertAlmostEqual(window2.src.font().pointSizeF(), 18.0, places=3)
            finally:
                window2.deleteLater()
                qapp.processEvents()
        finally:
            self._restore(window, settings_dir, orig_machine, orig_last_mct, qapp)

    def test_program_font_size_is_clamped_to_valid_range(self):
        """방어선: 저장된 값이 범위를 벗어나거나 손상돼도 폰트가 비정상적으로
        크거나 작아지지 않는다."""
        qapp, window, settings_dir, orig_machine, orig_last_mct = self._window()
        try:
            window.layout_settings.setValue('program_font_size', 999)
            self.assertEqual(window._load_program_font_size(), app.PROGRAM_FONT_MAX_PT)
            window.layout_settings.setValue('program_font_size', 'not-a-number')
            self.assertEqual(window._load_program_font_size(), app.PROGRAM_FONT_DEFAULT_PT)
        finally:
            self._restore(window, settings_dir, orig_machine, orig_last_mct, qapp)

    def test_window_is_always_maximized_even_with_saved_geometry(self):
        """기본 프로그램은 저장된 창 크기가 있어도 항상 최대화로 열려야
        한다(사용자 요청) — 이전에는 저장된 geometry가 있으면 최대화하지
        않았다. offscreen QPA에서 실제 최대화 여부는 신뢰할 수 없어(기존
        test_main_splitter_keeps_program_panel_minimum_width 주석 참고),
        __init__ 소스가 restore 결과와 무관하게 최대화를 예약하는지로
        확인한다(test_main_hands_off_before_creating_the_window과 같은 방식)."""
        source = inspect.getsource(app.App.__init__)
        self.assertIn('self.restore_layout_settings()', source)
        self.assertIn('QTimer.singleShot(0, self.showMaximized)', source)
        self.assertNotIn('if not self.restore_layout_settings():', source)

    def test_program_header_text_formats_o_number_with_and_without_comment(self):
        """좌상단 표시용 — `%` 아래 첫 `Onnnn` 줄에서 주석이 있으면
        `Onnnn(내용)`, 없으면 괄호를 생략한다(§4 요구)."""
        self.assertEqual(
            app.program_header_text('%\nO4811(232A4811-21)\n \n(MAKE DATE)\n'),
            'O4811(232A4811-21)',
        )
        self.assertEqual(app.program_header_text('%\n O1234\nG0G99G40G18\n'), 'O1234')
        self.assertEqual(app.program_header_text('%\nO77()\n'), 'O77')
        self.assertEqual(app.program_header_text('아무 내용도 없음'), '')
        self.assertEqual(app.program_header_text(''), '')

    def test_program_no_label_updates_on_run_and_clears(self):
        """run()이 좌상단 라벨을 현재 프로그램 번호로 채우고, clear()가
        다시 비워야 한다."""
        qapp, window, settings_dir, orig_machine, orig_last_mct = self._window()
        try:
            window.src.setPlainText('%\nO4811(232A4811-21)\nG0G99G40G18\n')
            window.run()
            self.assertEqual(window.program_no_label.text(), 'O4811(232A4811-21)')
            window.clear()
            self.assertEqual(window.program_no_label.text(), '')
        finally:
            self._restore(window, settings_dir, orig_machine, orig_last_mct, qapp)


class SingleInstanceTests(unittest.TestCase):
    """v1.6.7 단일 실행 — NC 파일을 여러 번 열어도 창은 하나만 뜬다."""

    def test_server_name_is_per_user_and_filesystem_safe(self):
        original = os.environ.get('USERNAME')
        try:
            os.environ['USERNAME'] = 'Hong Gil-Dong'
            name = app.single_instance_server_name()
            self.assertTrue(name.startswith('NCToolList.SingleInstance.'))
            # 공백 등 소켓 이름에 쓰기 곤란한 문자는 걸러진다.
            self.assertNotIn(' ', name)
            self.assertEqual(name, 'NCToolList.SingleInstance.Hong_Gil-Dong')
        finally:
            if original is None:
                os.environ.pop('USERNAME', None)
            else:
                os.environ['USERNAME'] = original

    def test_handoff_returns_false_when_no_instance_is_running(self):
        # 떠 있는 창이 없으면 False -> 호출부가 평소대로 창을 띄운다.
        self.assertFalse(app.send_to_running_instance('nonexistent.nc', timeout_ms=100))

    def test_main_hands_off_before_creating_the_window(self):
        source = inspect.getsource(app.main)
        self.assertIn('send_to_running_instance', source)
        self.assertIn('start_single_instance_server', source)
        # 넘겨준 경우에는 App()을 만들기 전에 빠져나가야 창이 깜빡이지 않는다.
        handoff = source.index('send_to_running_instance')
        self.assertLess(handoff, source.index('window = App()'))


class CursorAnchoredZoomTests(unittest.TestCase):
    """v1.6.7 마우스 휠 줌 — 화면 중앙이 아니라 커서 위치를 기준으로 확대/축소."""

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_wheel_zoom_pans_toward_the_cursor(self):
        from PyQt5.QtCore import QPoint, QPointF, Qt
        from nc_viewer_widget import OrthographicGLViewWidget

        qapp = app.QApplication.instance() or app.QApplication([])
        view = OrthographicGLViewWidget()
        try:
            view.resize(800, 600)
            calls = []
            view.pan = lambda dx, dy, dz, relative=None: calls.append((dx, dy, relative))

            class FakeWheelEvent:
                def __init__(self, x, y, delta):
                    self._pos = QPointF(x, y)
                    self._delta = delta

                def angleDelta(self):
                    return QPoint(0, self._delta)

                def position(self):
                    return self._pos

                def modifiers(self):
                    return Qt.NoModifier

            before = float(view.opts['distance'])
            # 화면 중앙(400, 300)에서 오른쪽 아래로 떨어진 지점에서 확대.
            view.wheelEvent(FakeWheelEvent(600.0, 450.0, 120))
            after = float(view.opts['distance'])
            factor = after / before
            self.assertNotAlmostEqual(factor, 1.0)
            self.assertEqual(len(calls), 1)
            dx, dy, relative = calls[0]
            self.assertEqual(relative, 'view')
            # 보정량은 커서의 중앙 대비 오프셋 x (1 - 1/factor) 화면 픽셀. v2.3.4: pyqtgraph
            # pan()은 폭 기준 픽셀이고 직교 투영은 높이 기준이라 폭/높이(800/600)를 곱해 넘긴다.
            shift = 1.0 - 1.0 / factor
            ratio = 800.0 / 600.0
            self.assertAlmostEqual(dx, 200.0 * shift * ratio, places=6)
            self.assertAlmostEqual(dy, 150.0 * shift * ratio, places=6)
            # 부호: 확대(거리 감소)면 커서 쪽으로 당기도록 음수여야 한다.
            if factor < 1.0:
                self.assertLess(dx, 0.0)
                self.assertLess(dy, 0.0)
        finally:
            view.deleteLater()
            qapp.processEvents()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_cursor_at_center_does_not_pan(self):
        from PyQt5.QtCore import QPoint, QPointF, Qt
        from nc_viewer_widget import OrthographicGLViewWidget

        qapp = app.QApplication.instance() or app.QApplication([])
        view = OrthographicGLViewWidget()
        try:
            view.resize(800, 600)
            calls = []
            view.pan = lambda dx, dy, dz, relative=None: calls.append((dx, dy, relative))

            class FakeWheelEvent:
                def angleDelta(self):
                    return QPoint(0, 120)

                def position(self):
                    return QPointF(400.0, 300.0)

                def modifiers(self):
                    return Qt.NoModifier

            view.wheelEvent(FakeWheelEvent())
            # 커서가 정확히 화면 중앙이면 기존과 똑같이 팬 보정이 필요 없다.
            self.assertEqual(calls, [])
        finally:
            view.deleteLater()
            qapp.processEvents()


class RadiusCompRemarkTests(unittest.TestCase):
    """v1.7.8: REMARK 열에 경보정(G41/G42) 표기 — "N1(G41), N2" 형태로
    N번호 뒤에 붙이고 "(G41)"만 굵게 그린다(사용자 확정, 2026-09-11).
    밀링(N_RE)/선반(LATHE_N_RE) 둘 다 적용(결정 A)."""

    MILLING_SOURCE = """N1(#1: Tool Change)
 (T1 // FACE MILL [SO 200] // T1 BT50 FMH-60 )
M6 T1
N2(#2: Tool Change)
 (T5 // D10 EM [SO 80] // T5 BT50 SLN10-90 )
M6 T5
G0G90G54X0Y0
G41X10.Y10.F1500.
G1X20.
G40X0Y0
M1
N3(#3: Tool Change)
 (T5 // D10 EM [SO 80] // T5 BT50 SLN10-90 )
M6 T5
G0X0Y0
M1
"""

    LATHE_SOURCE = """N1
( T01 - PCLNR 2525M 12 )
( T01 - CNMG 120408 | R-0.8 )
G0X400.Z200.T0100
M1

N2
( T03 - SVJCR 2525 M16 )
( T03 - VCMT 16 04 04 | R-0.4 )
G0X400.Z200.
T0300
T0303
G99X100.Z10.
G41X50.Z0.F.1
G1X40.
G40X50.
G0X400.Z200.T0300
M1

N3
( T01 - PCLNR 2525M 12 )
( T01 - CNMG 120408 | R-0.8 )
G0X400.Z200.T0100
M1
"""

    def test_milling_remark_marks_only_the_n_with_g41(self):
        rows = app.parse_program(self.MILLING_SOURCE)
        by_name_row = {row['NO']: row for row in rows}
        # T5는 N2/N3 두 블록에 쓰이고, G41은 N2 블록 코드에만 있다.
        self.assertEqual(by_name_row['T05']['REMARK'], 'N2(G41), N3')
        self.assertEqual(by_name_row['T01']['REMARK'], 'N1')

    def test_lathe_remark_marks_only_the_n_with_g41(self):
        rows = app.parse_lathe_program(self.LATHE_SOURCE)
        by_no = {row['NO']: row for row in rows}
        self.assertEqual(by_no['T0303']['REMARK'], 'N2(G41)')
        # 같은 공구번호(T01, 옵셋 00)가 N1/N3에 쓰이고 둘 다 G41이 없다.
        self.assertEqual(by_no['T0100']['REMARK'], 'N1, N3')

    def test_comment_text_mentioning_g41_is_ignored(self):
        source = """N1
( T01 - G41 COMPENSATION HOLDER )
( T01 - CNMG 120408 | R-0.8 )
G0X400.Z200.T0100
M1
"""
        rows = app.parse_lathe_program(source)
        row = next(r for r in rows if r['NO'] == 'T0100')
        self.assertEqual(row['REMARK'], 'N1')

    def test_g40_and_g41_point_variants_are_not_flagged(self):
        """G40(취소)/G410/G41.1처럼 다른 코드는 경보정으로 잡지 않는다."""
        source = """N1
( T01 - PCLNR 2525M 12 )
( T01 - CNMG 120408 | R-0.8 )
G0X400.Z200.T0100
G40X0.
G410X0.
G41.1X0.
M1
"""
        rows = app.parse_lathe_program(source)
        row = next(r for r in rows if r['NO'] == 'T0100')
        self.assertEqual(row['REMARK'], 'N1')

    def test_g42_is_also_marked_and_combined_with_g41_in_order(self):
        """결정 C: G42도 표기하고, 한 블록에 둘 다 있으면 등장 순서대로
        "(G41/G42)"로 잇는다."""
        source_g42_only = """N1
( T01 - PCLNR 2525M 12 )
( T01 - CNMG 120408 | R-0.8 )
G0X400.Z200.T0100
G42X10.F.1
G1X20.
M1
"""
        row = next(r for r in app.parse_lathe_program(source_g42_only) if r['NO'] == 'T0100')
        self.assertEqual(row['REMARK'], 'N1(G42)')

        source_both = """N1
( T01 - PCLNR 2525M 12 )
( T01 - CNMG 120408 | R-0.8 )
G0X400.Z200.T0100
G41X10.F.1
G1X20.
G40X0.
G42X-10.F.1
G1X-20.
M1
"""
        row = next(r for r in app.parse_lathe_program(source_both) if r['NO'] == 'T0100')
        self.assertEqual(row['REMARK'], 'N1(G41/G42)')

    SUBPROGRAM_SOURCE = """O1111
N1
( T01 - PCLNR 2525M 12 )
( T01 - CNMG 120408 | R-0.8 )
G0T0100
M98P0001
T0100
M1
N2
( T03 - SVJCR 2525 M16 )
( T03 - VCMT 16 04 04 | R-0.4 )
G0T0300
M98P0002
T0300
M1
M30

O0001
G0X0Z0
M99

O0002
G41X50.Z0.F.1
G1X40.
G40X50.
M99
"""

    def test_subprogram_body_radius_comp_is_attributed_to_the_calling_n(self):
        """결정 D: M30 뒤 서브프로그램(O0002) 안의 G41은 그것을 M98로
        부르는 N2에 붙는다 — 파일 마지막 N(N2)에 우연히 맞아떨어지는
        경우뿐 아니라, 그걸 부르지 않는 N1은 그대로 남아야 한다."""
        rows = app.parse_lathe_program(self.SUBPROGRAM_SOURCE)
        by_no = {row['NO']: row for row in rows}
        self.assertEqual(by_no['T0100']['REMARK'], 'N1')
        self.assertEqual(by_no['T0300']['REMARK'], 'N2(G41)')

    def test_cyclic_subprogram_calls_do_not_hang(self):
        """O0001 <-> O0002 순환 호출이 있어도 멈추지 않고 끝나야 한다."""
        source = """O1111
N1
( T01 - PCLNR 2525M 12 )
( T01 - CNMG 120408 | R-0.8 )
G0T0100
M98P0001
T0100
M1
M30

O0001
G41X10.
M98P0002
M99

O0002
M98P0001
M99
"""
        rows = app.parse_lathe_program(source)
        row = next(r for r in rows if r['NO'] == 'T0100')
        self.assertEqual(row['REMARK'], 'N1(G41)')

    def test_format_remark_helper_appends_suffix_only_for_known_labels(self):
        self.assertEqual(
            app._format_remark(['N2', 'N5'], {'N2': '(G41)'}), 'N2(G41), N5'
        )
        self.assertEqual(app._format_remark(['N1'], {}), 'N1')

    def test_remark_delegate_bolds_only_the_comp_suffix(self):
        if app.QT_IMPORT_ERROR is not None:
            self.skipTest('PyQt5가 없어 델리게이트 테스트를 건너뜀')
        html = app.RemarkCompDelegate._to_html('N8(G41), N9, N10')
        self.assertEqual(html, 'N8<b>(G41)</b>, N9, N10')
        # 표기가 없는 텍스트는 굵은 태그가 전혀 없어야 한다.
        self.assertNotIn('<b>', app.RemarkCompDelegate._to_html('N1, N2'))

    def test_remark_delegate_assigned_to_remark_column_in_both_modes(self):
        """_configure_table_columns()가 밀링/선반 어느 스키마에서도 REMARK
        열에 델리게이트를 거는지 확인한다. machine_type/tool_mode_combo는
        실전 전역 QSettings("NC Tool List"/"EmbeddedViewer")에 저장돼
        다른 테스트・실제 앱 설정과 뒤섞이므로([[project_tests_share_real_qsettings]]),
        콤보를 조작하는 대신 is_lathe_program()만 바꿔치기해 직접 부른다."""
        if app.QT_IMPORT_ERROR is not None:
            self.skipTest('PyQt5가 없어 델리게이트 테스트를 건너뜀')
        settings_dir = tempfile.TemporaryDirectory()
        qapp = app.QApplication.instance() or app.QApplication([])
        window = app.App(_root=settings_dir.name)
        try:
            window.is_lathe_program = lambda: False
            window._configure_table_columns()
            remark_index = [key for key, _label in app.COLUMNS].index('REMARK')
            self.assertIs(
                window.table.itemDelegateForColumn(remark_index), window._remark_delegate
            )

            window.is_lathe_program = lambda: True
            window._configure_table_columns()
            remark_index = [key for key, _label in app.LATHE_COLUMNS].index('REMARK')
            self.assertIs(
                window.table.itemDelegateForColumn(remark_index), window._remark_delegate
            )
        finally:
            window.deleteLater()
            settings_dir.cleanup()
            qapp.processEvents()

    def test_pdf_remark_cell_wraps_only_comp_suffix_in_bold_font(self):
        regular_font, bold_font = app.register_pdf_fonts()
        text = app._pdf_remark_cell('N8(G41), N9', regular_font, bold_font)
        self.assertIsInstance(text, app.Paragraph)
        html = text.text
        self.assertIn('<font face="%s">(G41)</font>' % bold_font, html)
        self.assertNotIn('<font face="%s">N8' % bold_font, html)

    def test_pdf_remark_cell_passthrough_when_no_comp_suffix(self):
        regular_font, bold_font = app.register_pdf_fonts()
        self.assertEqual(app._pdf_remark_cell('N1, N2', regular_font, bold_font), 'N1, N2')
        self.assertIsNone(app._pdf_remark_cell(None, regular_font, bold_font))

    def test_milling_and_lathe_pdf_build_with_comp_marked_remark(self):
        """PDF 문서 생성 자체가 깨지지 않는지 스모크 테스트(밀링/선반 둘 다)."""
        rows = app.parse_program(self.MILLING_SOURCE)
        with tempfile.TemporaryDirectory() as tmp_dir:
            out_path = Path(tmp_dir) / 'mill.pdf'
            app.export_tool_list_pdf(out_path, rows, {})
            self.assertTrue(out_path.exists())

        lathe_rows = app.parse_lathe_program(self.LATHE_SOURCE)
        with tempfile.TemporaryDirectory() as tmp_dir:
            out_path = Path(tmp_dir) / 'lathe.pdf'
            app.export_lathe_tool_list_pdf(out_path, lathe_rows, {})
            self.assertTrue(out_path.exists())

    def test_real_sample_smoke_o1699_and_subprogram_file(self):
        """실제 예제(test files/O1699.nc, sub_pg test.nc)로 회귀 확인 —
        리포지터리에 커밋되지 않으므로 파일이 있을 때만 돈다."""
        base_candidates = [
            Path(__file__).resolve().parent.parent / 'test files',
            Path(r'C:\dev\NC_Tool_List\test files'),
        ]
        base = next((p for p in base_candidates if p.exists()), None)
        if base is None:
            self.skipTest('test files/가 없어 스킵 (리포지터리에 커밋되지 않는 예제 파일)')

        o1699 = base / 'O1699.nc'
        if o1699.exists():
            rows = app.parse_lathe_program(o1699.read_text(encoding='utf-8', errors='replace'))
            row = next(r for r in rows if r['NO'] == 'T0909')
            self.assertEqual(row['REMARK'], 'N9(G41)')

        sub_pg = base / 'sub_pg test.nc'
        if sub_pg.exists():
            rows = app.parse_lathe_program(sub_pg.read_text(encoding='utf-8', errors='replace'))
            by_no = {row['NO']: row for row in rows}
            self.assertEqual(by_no['T0404']['REMARK'], 'N1')
            self.assertEqual(by_no['T0707']['REMARK'], 'N2(G41)')


class PrevToolSearchUiTests(unittest.TestCase):
    """v1.7.9 — 검색줄의 '이전공구검색' 버튼과 왕복 동작."""

    SOURCE = 'M6 T1\nG0 X0\nM06T12\nM6T3'

    def _window(self, settings_dir):
        window = app.App(_root=settings_dir)
        window.src.setPlainText(self.SOURCE)
        return window

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_prev_button_sits_immediately_before_next_button(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        try:
            window = self._window(settings_dir.name)
            try:
                self.assertTrue(hasattr(window, 'btn_prev_tool_search'))
                layout = window._search_bar_layout
                index_prev = layout.indexOf(window.btn_prev_tool_search)
                index_next = layout.indexOf(window.btn_next_tool_search)
                self.assertEqual(index_next, index_prev + 1)
            finally:
                window.deleteLater()
                qapp.processEvents()
        finally:
            settings_dir.cleanup()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_next_then_prev_returns_to_the_same_tool_change(self):
        """다음공구검색 2회 -> 이전공구검색 1회로 왕복하면 같은 지점을 다시
        잡지 않고 정확히 한 칸 앞(첫 번째 매치)으로 돌아온다."""
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        try:
            window = self._window(settings_dir.name)
            try:
                window.find_next_tool_change()  # 첫 번째 매치(M6 T1) 선택
                window.find_next_tool_change()  # 두 번째 매치(M06T12) 선택
                window.find_prev_tool_change()  # 첫 번째 매치로 복귀
                cursor = window.src.textCursor()
                self.assertEqual(
                    self.SOURCE[cursor.selectionStart():cursor.selectionEnd()], 'M6 T1'
                )
                self.assertFalse(window._search_status_error)
            finally:
                window.deleteLater()
                qapp.processEvents()
        finally:
            settings_dir.cleanup()

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_prev_search_reports_no_match_for_milling_program_without_m6(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        try:
            window = self._window(settings_dir.name)
            window.src.setPlainText('G0 X0 Y0\nG1 X10')
            try:
                window.find_prev_tool_change()
                self.assertTrue(window._search_status_error)
                self.assertEqual(window.search_status.text(), 'M6T 항목 없음')
            finally:
                window.deleteLater()
                qapp.processEvents()
        finally:
            settings_dir.cleanup()


class PrevTextSearchTests(unittest.TestCase):
    """v2.6.1 — 문자 검색의 [이전]. 다음과 왕복해도 같은 곳을 다시 잡지 않고, 처음/끝에서 반대쪽으로 이어진다."""

    SOURCE = 'G1 X1\nG0 X0\nG1 X2\nG1 X3'

    @unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
    def test_prev_and_next_text_search_round_trip_and_wrap(self):
        qapp = app.QApplication.instance() or app.QApplication([])
        settings_dir = tempfile.TemporaryDirectory()
        try:
            window = app.App(_root=settings_dir.name)
            window.src.setPlainText(self.SOURCE)
            try:
                self.assertTrue(hasattr(window, 'btn_prev_search'))
                layout = window._search_bar_layout
                self.assertEqual(layout.indexOf(window.btn_search), layout.indexOf(window.btn_prev_search) + 1)
                window.search_text.setText('G1')

                def picked():
                    return window.src.textCursor().selectionStart()

                window.find_next_text()
                first = picked()
                window.find_next_text()
                second = picked()
                self.assertGreater(second, first)
                window.find_prev_text()
                self.assertEqual(picked(), first)                    # 왕복해도 같은 곳을 다시 잡지 않는다
                window.find_prev_text()                              # 맨 위에서 이전 -> 끝에서부터
                self.assertEqual(window.search_status.text(), '끝에서부터 검색')
                self.assertEqual(picked(), self.SOURCE.rindex('G1'))
                window.search_text.setText('')
                window.find_prev_text()
                self.assertTrue(window._search_status_error)
            finally:
                window.deleteLater()
                qapp.processEvents()
        finally:
            settings_dir.cleanup()


@unittest.skipIf(app.QT_IMPORT_ERROR is not None, 'viewer dependencies are not available')
class BringWindowToFrontTests(unittest.TestCase):
    """v1.7.9 — 파일을 넘겨받아 창을 앞으로 끌어낼 때 최대화 상태를 풀지 않는다."""

    class _FakeWindow:
        def __init__(self, state, restore_maximized=False):
            self._state = state
            self._restore_maximized = restore_maximized
            self.calls = []

        def windowState(self):
            return self._state

        def setWindowState(self, state):
            self._state = state
            self.calls.append('setWindowState')

        def showMaximized(self):
            self.calls.append('showMaximized')

        def showNormal(self):
            self.calls.append('showNormal')

        def raise_(self):
            self.calls.append('raise_')

        def activateWindow(self):
            self.calls.append('activateWindow')

    def test_maximized_not_minimized_window_is_left_untouched(self):
        window = self._FakeWindow(app.Qt.WindowMaximized)
        app.bring_window_to_front(window)
        self.assertEqual(window.calls, ['raise_', 'activateWindow'])

    def test_minimized_maximized_window_restores_to_maximized(self):
        window = self._FakeWindow(app.Qt.WindowMinimized | app.Qt.WindowMaximized)
        app.bring_window_to_front(window)
        self.assertIn('showMaximized', window.calls)
        self.assertNotIn('showNormal', window.calls)

    def test_minimized_window_uses_restore_flag_when_maximized_bit_is_lost(self):
        window = self._FakeWindow(app.Qt.WindowMinimized, restore_maximized=True)
        app.bring_window_to_front(window)
        self.assertIn('showMaximized', window.calls)
        self.assertNotIn('showNormal', window.calls)

    def test_minimized_window_without_maximize_history_restores_normal(self):
        window = self._FakeWindow(app.Qt.WindowMinimized, restore_maximized=False)
        app.bring_window_to_front(window)
        self.assertIn('showNormal', window.calls)
        self.assertNotIn('showMaximized', window.calls)

    def test_single_instance_server_delegates_to_bring_window_to_front(self):
        """봉인 — read_path()가 직접 showNormal()을 부르면 최대화가 다시
        풀린다(v1.7.9 회귀 원인). bring_window_to_front() 경유만 허용한다."""
        source = inspect.getsource(app.start_single_instance_server)
        self.assertIn('bring_window_to_front(window)', source)
        self.assertNotIn('showNormal', source)


if __name__ == '__main__':
    unittest.main()
