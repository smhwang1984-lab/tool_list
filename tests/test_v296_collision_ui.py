# -*- coding: utf-8 -*-
"""v2.9.6: 충돌 검사 화면 — 소재 창 옵션, 홀더 등록 창, 재생 멈춤, 충돌 목록."""
import json
import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt5.QtTest import QTest  # noqa: E402
from PyQt5.QtWidgets import QApplication, QMessageBox  # noqa: E402

import NC_Tool_List as app_module  # noqa: E402

NC = '''%
O1000
N1 (#1: Tool Change)
( T1 // D10 F.EM [SO 25.0] // T1 BT40-SK16-120 )
M06 T1
G90 G54 G00 X-90. Y0.
G43 H1 Z50. S3000 M03
Z5.
G01 Z-20. F300.
X90.
G00 Z5.
X-90.
G01 Z-28. F300.
X90.
G00 Z50.
N2 (#2: Tool Change)
( T2 // D6 F.EM [SO 60.0] // T2 BT40-FMC22-90 )
M06 T2
G00 X-60. Y30.
G43 H2 Z50. S6000 M03
G00 Z-2.
G01 X60. F500.
G00 Z50.
M30
%
'''
HIT_LINE, RAPID_LINE = 12, 20          # 0부터: G01 Z-28. / G00 Z-2.


@pytest.fixture
def window(tmp_path):
    qapp = QApplication.instance() or QApplication([])
    win = app_module.App(tmp_path)
    win.viewer._sim_sync = True
    win.viewer.set_machine_type('3축 MCT (X Y Z)')
    win.src.setPlainText(NC)
    win.set_mode('viewer')
    qapp.processEvents()
    yield win
    win.pause_playback()
    for dialog in (win.viewer._holder_dialog, win.viewer._stock_dialog):
        if dialog is not None:
            dialog.close()
    win.close()
    win.deleteLater()


def settle(window):
    for _ in range(100):
        QTest.qWait(10)
        if window.viewer.collision_state != 'running':
            return
    raise AssertionError('검사가 끝나지 않음')


def apply_stock(window, **options):
    dialog = window.viewer.open_stock_dialog(window)
    for key, value in dict(T=40, W=100, L=150).items():
        dialog.dim_spins[key].setValue(value)
    for key, value in options.items():
        (dialog.collision_checks[key].setChecked if key in dialog.collision_checks
         else dialog.collision_spins[key].setValue)(value)
    dialog._apply()
    settle(window)
    return dialog


def test_unregistered_holder_is_never_silently_passed(window):
    dialog = apply_stock(window)
    viewer = window.viewer
    assert [g['kind'] for g in viewer.collision_groups] == ['rapid']
    assert [(no, why) for no, _h, why in viewer.collision_unchecked] == [
        ('T01', '홀더 치수가 없습니다'), ('T02', '홀더 치수가 없습니다')]
    assert '검사 안 함 2개' in dialog.collision_label.text()
    panel = viewer._collision_panel
    assert not panel.unchecked.isHidden() and not panel.holder_button.isHidden()


def test_register_chuck_saves_file_and_rechecks(window, tmp_path):
    apply_stock(window)
    viewer = window.viewer
    dialog = viewer.open_holder_dialog(window)
    assert dialog._current[0] == 'T01' and len(dialog._rows) == 2 and not dialog.save_button.isEnabled()
    dialog._rows[0][1].setValue(40)
    dialog._rows[0][2].setValue(35)
    dialog._rows[1][1].setValue(44)
    assert dialog.save_button.isEnabled() and dialog._rows[1][2].value() == pytest.approx(58)
    dialog._save()
    settle(window)
    saved = json.loads((tmp_path / 'holder_specs.json').read_text(encoding='utf-8'))
    assert saved['chuck'] == {'SK16': {'stages': [[40.0, 35.0], [44.0, None]]}}
    assert [(g['kind'], g['line']) for g in viewer.collision_groups] == [('holder', HIT_LINE), ('rapid', RAPID_LINE)]
    assert viewer.collision_groups[0]['depth'] == pytest.approx(3.0, abs=1e-3)
    # 다음에 프로그램을 켜도 그대로 쓴다
    again = app_module.App(tmp_path)
    try:
        assert again.viewer.holder_store.resolve('BT40-SK16-90', 30)['ok']
    finally:
        again.close()
        again.deleteLater()


def test_add_and_remove_stages(window):
    dialog = window.viewer.open_holder_dialog(window)
    dialog._set_stages([[40, 35], [44, None]])
    dialog._add_stage()
    assert len(dialog._rows) == 3 and not dialog.save_button.isEnabled()      # 새 단은 지름이 비어 있다
    dialog._rows[1][2].setValue(20)
    dialog._rows[2][1].setValue(50)
    assert dialog.save_button.isEnabled() and dialog.stages() == [[40, 35], [44, 20], [50, None]]
    dialog._remove_stage(0)
    dialog._remove_stage(0)
    assert dialog.stages() == [[50, None]] and not dialog._rows[0][3].isEnabled()
    for _ in range(9):
        dialog._add_stage()
    assert len(dialog._rows) == 6 and not dialog.add_button.isEnabled()


def test_too_long_stages_cannot_be_saved(window):
    dialog = window.viewer.open_holder_dialog(window)
    dialog._set_stages([[40, 95], [44, None]])
    dialog._preview()
    assert not dialog.save_button.isEnabled() and '깁니다' in dialog.error_label.text()


def test_holder_only_scope_load_and_delete(window, monkeypatch):
    store = window.viewer.holder_store
    dialog = window.viewer.open_holder_dialog(window)
    dialog._set_stages([[40, 35], [44, None]])
    dialog.scope_combo.setCurrentIndex(dialog.scope_combo.findData('holder'))
    dialog._preview()
    dialog._save()
    assert list(store.holder) == ['BT40-SK16-120'] and not store.chuck
    dialog.refresh('T02')
    dialog._load_saved()
    assert dialog.stages() == [[40, 35], [44, None]]
    monkeypatch.setattr(QMessageBox, 'question', staticmethod(lambda *a, **k: QMessageBox.Yes))
    dialog._delete_saved()
    assert not store.holder


def play(window):
    window.set_playback_speed(1000)
    window.start_playback()
    for _ in range(200):
        QTest.qWait(20)
        if not window.play_timer.isActive():
            return window.src.textCursor().blockNumber()
    raise AssertionError('재생이 끝나지 않음')


def test_playback_stops_at_each_collision_and_continues(window):
    window.viewer.holder_store.set_spec('chuck', 'SK16', [[40, 35], [44, None]])
    apply_stock(window)
    window._goto_seq(0)
    viewer = window.viewer
    assert play(window) == HIT_LINE
    panel = viewer._collision_panel
    assert viewer.collision_stopped_at['kind'] == 'holder' and not panel.play_button.isHidden()
    assert '13행 충돌' in panel.stop_label.text()
    assert play(window) == RAPID_LINE
    assert play(window) > RAPID_LINE and viewer.collision_stopped_at is None
    viewer.next_collision()                                                   # 끝에서는 첫 충돌로 돌아간다
    assert window.src.textCursor().blockNumber() == HIT_LINE


def test_stop_option_off_plays_through(window):
    apply_stock(window, stop=False)
    window._goto_seq(0)
    assert play(window) > RAPID_LINE


def test_options_are_remembered_and_all_off_hides_panel(window):
    apply_stock(window, vise=True, vise_grip=12.5, clearance=1.0)
    viewer = window.viewer
    assert viewer._load_collision_options()['vise_grip'] == 12.5 and viewer._load_collision_options()['vise'] is True
    apply_stock(window, holder=False, vise=False, rapid=False)
    assert viewer.collision_state == 'off' and viewer._collision_panel.isHidden()


def test_clear_stock_and_new_program_drop_old_results(window):
    apply_stock(window)
    viewer = window.viewer
    assert viewer.collision_groups
    window.src.setPlainText(NC.replace('G00 Z-2.', 'G00 Z2.'))
    window.sync_viewer_from_source()
    settle(window)
    assert viewer.collision_groups == []
    viewer.clear_stock()
    assert viewer.collision_state == 'off'


def test_tilted_program_says_not_checked(window):
    apply_stock(window)
    viewer = window.viewer
    viewer.sim_engine = '3d'
    viewer.run_collision_check()
    assert viewer.collision_state == 'unsupported' and '5축' in viewer.collision_reason
    assert not viewer._collision_panel.isHidden()


def test_marker_draws_registered_holder(window):
    viewer = window.viewer
    before = max(d['verts'][:, 2].max() for d in viewer._tool_marker_data.values())
    viewer.holder_store.set_spec('chuck', 'SK16', [[40, 35], [44, None]])
    viewer.holder_specs_changed()
    after = max(d['verts'][:, 2].max() for d in viewer._tool_marker_data.values())
    assert after == pytest.approx(145.0) and before < after
