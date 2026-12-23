"""v2.9.2: [CATIA로 보내기] 버튼 — 표를 클립보드에 담고 catia_table 도구를 실행한다."""
import os
import subprocess
import sys

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

import NC_Tool_List as app  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class FakeProcess:
    code = None

    def poll(self):
        return self.code


@pytest.fixture
def window(tmp_path):
    qapp = app.QApplication.instance() or app.QApplication([])
    win = app.App(_root=str(tmp_path))
    yield win
    win.deleteLater()
    qapp.processEvents()


@pytest.fixture
def calls(monkeypatch):
    started, messages = [], []
    monkeypatch.setattr(app, 'launch_catia_table_fill', lambda: started.append(FakeProcess()) or started[-1])
    monkeypatch.setattr(app.QMessageBox, 'information', lambda *args: messages.append(args[2]))
    monkeypatch.setattr(app.QMessageBox, 'critical', lambda *args: messages.append(args[2]))
    return started, messages


def _put_row(window):
    window.table.setRowCount(1)          # add_row()는 입력 창을 띄우므로 직접 넣는다
    window.table.setItem(0, 0, app.QTableWidgetItem('T01'))


def test_empty_table_does_not_launch(window, calls):
    window.table.setRowCount(0)
    window.catia_button.click()
    assert calls[0] == [] and len(calls[1]) == 1


def test_sends_rows_without_header_and_blocks_second_window(window, calls):
    _put_row(window)
    window.with_header.setChecked(True)
    window.catia_button.click()
    cells = app.QApplication.clipboard().text().split('\t')
    assert cells[0] == 'T01' and len(cells) == len(window.active_columns())
    window.catia_button.click()
    assert len(calls[0]) == 1 and len(calls[1]) == 1       # 창이 열려 있으면 또 띄우지 않는다
    calls[0][0].code = 0
    window.catia_button.click()
    assert len(calls[0]) == 2


def test_launch_error_is_shown(window, calls, monkeypatch):
    def fail():
        raise FileNotFoundError('없음')
    monkeypatch.setattr(app, 'launch_catia_table_fill', fail)
    _put_row(window)
    window.catia_button.click()
    assert calls[1] == ['없음']


def test_launch_command(monkeypatch):
    seen = {}
    monkeypatch.setattr(subprocess, 'Popen', lambda args, **kw: seen.update(args=args, **kw))
    monkeypatch.setenv('PSModulePath', 'x')
    app.launch_catia_table_fill()
    assert os.path.isfile(seen['args'][seen['args'].index('-File') + 1]) and seen['args'][-1] == '-Pause'
    assert 'PSMODULEPATH' not in {key.upper() for key in seen['env']}


def test_button_collapses_to_icon(window):
    button = window.catia_button
    assert button.minimumSizeHint().width() < button.sizeHint().width() / 2
    button.resize(button.minimumSizeHint())
    assert button.is_collapsed()
    button.resize(button.sizeHint())
    assert not button.is_collapsed()


def test_tool_is_bundled():
    with open(os.path.join(ROOT, 'NC_Tool_List.spec'), encoding='utf-8') as spec:
        assert "('catia_table/catia_table_fill.ps1', 'catia_table')" in spec.read()


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows PowerShell 전용')
def test_fill_script_with_fake_drawing():
    script = os.path.join(ROOT, 'catia_table', 'test_catia_table_fill.ps1')
    env = {key: value for key, value in os.environ.items() if key.upper() != 'PSMODULEPATH'}
    result = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', script],
                            capture_output=True, env=env, timeout=120)
    assert result.returncode == 0, result.stdout.decode('utf-8', 'replace')
