# -*- coding: utf-8 -*-
"""v2.9.6: 충돌 검사 화면 — 뷰어에 붙는 계산 관리(CollisionMixin), 충돌 목록 패널, 홀더 등록 창.

계산은 nc_collision(순수 numpy)이 하고 여기서는 백그라운드 실행·표시·입력만 맡는다.
시안: 2026-12-24 승인(단 추가·빼기와 사양 저장 요청 반영)."""
import json
import threading

from PyQt5.QtCore import QObject, QPointF, QRectF, QSignalBlocker, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFontMetrics, QPainter, QPen, QPolygonF
from PyQt5.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFrame, QGridLayout,
                             QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton, QTableWidget,
                             QTableWidgetItem, QVBoxLayout, QWidget)

import nc_collision
import nc_holder
import ui_icons

SETTINGS_GROUP = 'collision'
PANEL_WIDTH = 372
PANEL_ROWS = 6
MAX_LISTED = 500

_FALLBACK_THEME = {
    'window_bg': '#eef0f2', 'panel_bg': '#ffffff', 'text': '#1d2125', 'muted_text': '#5c636b', 'faint_text': '#878d94',
    'border': '#d9dcdf', 'border_strong': '#b4b9be', 'accent': '#2f6fb0', 'error': '#b03a2e',
    'primary_button': '#1d2125', 'primary_button_text': '#ffffff', 'primary_hover': '#383d43', 'info_bg': '#f4f5f6',
}


def theme_of(widget):
    while widget is not None:
        theme = getattr(widget, 'theme', None)
        if isinstance(theme, dict) and 'primary_button' in theme:
            return theme
        widget = widget.parentWidget()
    return _FALLBACK_THEME


def primary_button_style(theme):
    return ('QPushButton { background: %(primary_button)s; color: %(primary_button_text)s;'
            ' border: 1px solid %(primary_button)s; border-radius: 3px; padding: 4px 8px; }'
            'QPushButton:hover { background: %(primary_hover)s; }'
            'QPushButton:disabled { background: transparent; color: %(faint_text)s; border-color: %(border)s; }') % theme


def fmt_mm(value):
    return ('%.2f' % value).rstrip('0').rstrip('.')


# --------------------------------------------------------------------------
# 백그라운드 계산
# --------------------------------------------------------------------------

class _Bridge(QObject):
    done = pyqtSignal(object)
    progress = pyqtSignal(object, int)


class _Job:
    def __init__(self, inputs, bridge):
        self.inputs = inputs
        self.bridge = bridge
        self.cancelled = False
        self.groups = None
        self.error = ''
        self._last = -1

    def _progress(self, done, total):
        pct = int(done * 100 / max(total, 1))
        if pct != self._last:
            self._last = pct
            self.bridge.progress.emit(self, pct)

    def run(self):
        try:
            self.groups = nc_collision.run_check(cancel=lambda: self.cancelled, progress=self._progress,
                                                 **self.inputs)
        except RuntimeError as exc:        # 앱이 닫혀 신호 객체가 사라진 경우를 포함한다
            self.error = str(exc)
        except Exception as exc:  # noqa: BLE001 - 화면에 이유를 보인다
            self.error = '%s: %s' % (type(exc).__name__, exc)

    def thread_main(self):
        self.run()
        try:
            self.bridge.done.emit(self)
        except RuntimeError:
            pass


class CollisionMixin:
    """NCViewerWidget에 섞는다. 소재·프로그램·홀더 치수·옵션이 바뀔 때마다 프로그램 전체를 다시 검사한다."""

    def _init_collision_state(self):
        self.holder_store = nc_holder.HolderSpecStore()
        self.collision_options = self._load_collision_options()
        self.collision_state = 'off'            # off / running / done / unsupported / error
        self.collision_reason = ''
        self.collision_groups = []
        self.collision_unchecked = []           # [(공구 번호, 홀더 이름, 이유)]
        self.collision_stopped_at = None        # 재생을 멈춘 충돌 묶음
        self._collision_job = None
        self._collision_panel = None
        self._collision_panel_closed = False
        self._holder_dialog = None
        self._collision_bridge = _Bridge()
        self._collision_bridge.done.connect(self._collision_done)
        self._collision_bridge.progress.connect(self._collision_progress)
        self._collision_timer = QTimer(self)
        self._collision_timer.setSingleShot(True)
        self._collision_timer.setInterval(0)
        self._collision_timer.timeout.connect(self.run_collision_check)

    # -- 옵션 -----------------------------------------------------------------
    def _load_collision_options(self):
        raw = {}
        for key in nc_collision.DEFAULT_OPTIONS:
            value = self.settings.value('%s/%s' % (SETTINGS_GROUP, key), None)
            if value is not None:
                raw[key] = value
        return nc_collision.clean_options(raw)

    def set_collision_options(self, options):
        options = nc_collision.clean_options(options)
        if options == self.collision_options:
            return
        keep = {k: v for k, v in options.items() if k != 'stop'}
        same = keep == {k: v for k, v in self.collision_options.items() if k != 'stop'}
        self.collision_options = options
        for key, value in options.items():
            self.settings.setValue('%s/%s' % (SETTINGS_GROUP, key), value)
        if not same:
            self.request_collision_check()

    def set_holder_store(self, store):
        self.holder_store = store
        self.request_collision_check()

    def holder_specs_changed(self):
        """홀더 사양이나 공구표의 SO·홀더 이름이 바뀌었다."""
        self._rebuild_tool_markers()
        self.request_collision_check()

    def holder_solids(self, tool_no):
        """공구의 홀더 원통 목록(공구 끝 = 0). 등록되지 않았으면 None."""
        values = self.tool_shape_map.get(tool_no) or {}
        found = self.holder_store.resolve(values.get('HOLDER'), values.get('SO'))
        return found['solids'] if found['ok'] else None

    # -- 실행 -----------------------------------------------------------------
    def request_collision_check(self):
        """입력이 바뀌었다 — 하던 계산을 버리고 이번 이벤트가 끝나면 다시 검사한다."""
        self._collision_cancel()
        self.collision_groups = []
        self.collision_stopped_at = None
        self._collision_panel_closed = False
        if not self._collision_wanted():
            self._collision_timer.stop()
            self._set_collision_state('off')
            return
        self._set_collision_state('running')
        self._collision_timer.start()

    def _collision_wanted(self):
        """밀링 소재가 적용돼 있고 검사 항목이 하나라도 켜져 있나(선반은 검사하지 않는다)."""
        return (self.sim_stock is not None and self.sim_stock_spec is not None and not self.is_lathe_mode()
                and nc_collision.options_active(self.collision_options))

    def _collision_cancel(self):
        if self._collision_job is not None:
            self._collision_job.cancelled = True
            self._collision_job = None

    def _set_collision_state(self, state, reason=''):
        self.collision_state, self.collision_reason = state, reason
        self._refresh_collision_panel()
        self._sim_notify_dialog()

    def collision_tools(self):
        """프로그램에 나오는 순서대로 [(공구 번호, 이름, SO, 홀더 이름, resolve 결과)]."""
        out, seen = [], set()
        for key in self.tool_paths:
            tool_no = self.process_tool_map.get(key)
            if not tool_no or tool_no in seen:
                continue
            seen.add(tool_no)
            values = self.tool_shape_map.get(tool_no) or {}
            holder = values.get('HOLDER') or ''
            out.append((tool_no, self.tool_name_map.get(tool_no, ''), values.get('SO'), holder,
                        self.holder_store.resolve(holder, values.get('SO'))))
        return out

    def run_collision_check(self):
        """지금 프로그램·소재로 검사를 시작한다."""
        self._collision_timer.stop()
        self._collision_cancel()
        self.collision_unchecked = []
        if not self._collision_wanted():
            self._set_collision_state('off')
            return
        if self.sim_seg is None:
            self._set_collision_state('unsupported', '검사할 공구 경로가 없습니다')
            return
        if self.sim_engine == '3d':
            self._set_collision_state('unsupported', '경사면·5축 프로그램은 아직 충돌을 검사하지 않습니다')
            return
        uses_holder = self.collision_options['holder'] or self.collision_options['vise']
        solids = {}
        for tool_no, _name, _so, holder, found in self.collision_tools():
            if tool_no in self._sim_excluded:
                self.collision_unchecked.append((tool_no, holder, '공구 지름(D)이 없습니다'))
            elif found['ok']:
                solids[tool_no] = found['solids']
            elif uses_holder:
                self.collision_unchecked.append((tool_no, holder, found['reason']))
        if self._sim_no_tool_moves:
            self.collision_unchecked.append(
                ('', '', '공구 번호(T)가 없는 이동 %d개' % self._sim_no_tool_moves))
        job = _Job({'seg': self.sim_seg, 'tools': list(self._sim_tools),
                    'holders': [solids.get(no) for no in self._sim_tool_nos],
                    'bounds': self.sim_stock_spec.bounds(), 'options': dict(self.collision_options)},
                   self._collision_bridge)
        self._collision_job = job
        if self._sim_sync:
            job.run()
            self._collision_done(job)
            return
        self._set_collision_state('running')
        threading.Thread(target=job.thread_main, daemon=True).start()

    def _collision_progress(self, job, pct):
        if job is self._collision_job and self._collision_panel is not None:
            self._collision_panel.set_progress(pct)

    def _collision_done(self, job):
        if job is not self._collision_job:
            return                              # 그 사이 입력이 바뀐 옛 계산
        self._collision_job = None
        if job.error or job.groups is None:
            self._set_collision_state('error', job.error or '계산이 중단됐습니다')
            return
        self.collision_groups = job.groups
        self._set_collision_state('done')

    # -- 결과 -----------------------------------------------------------------
    def collision_tool_label(self, group):
        """충돌한 쪽 이름: 홀더 충돌이면 홀더 이름, 아니면 공구 이름."""
        tool_no = self._sim_tool_nos[group['slot']]
        if group['kind'].endswith('holder'):
            name = (self.tool_shape_map.get(tool_no) or {}).get('HOLDER') or ''
        else:
            name = self.tool_name_map.get(tool_no, '')
        return ('%s %s' % (tool_no, name)).strip()

    def collision_counts(self):
        hits = sum(1 for g in self.collision_groups if g['hit'])
        return hits, len(self.collision_groups) - hits

    def collision_summary(self):
        """소재 창에 보일 한 줄."""
        if self.collision_state == 'off':
            return ''
        if self.collision_state == 'running':
            return '충돌 검사 중'
        if self.collision_state == 'unsupported':
            return '충돌 검사 안 함: ' + self.collision_reason
        if self.collision_state == 'error':
            return '충돌 검사 실패: ' + self.collision_reason
        hits, near = self.collision_counts()
        text = '충돌 %d곳' % hits if hits else '닿는 곳 없음'
        if near:
            text += ' · 여유 부족 %d곳' % near
        if self.collision_unchecked:
            text += ' · 검사 안 함 %d개' % len(self.collision_unchecked)
        return text

    def collision_stop_seq(self, seq_from, seq_to):
        """재생이 (seq_from, seq_to]를 지날 때 멈출 seq. 멈추지 않으면 None."""
        if not self.collision_options['stop'] or not self.collision_groups:
            return None
        return nc_collision.next_stop(self.collision_groups, seq_from, seq_to)

    def show_collision_stop(self, seq):
        """재생이 충돌 줄에서 멈췄다 — 패널에 그 충돌을 크게 보인다."""
        self.collision_stopped_at = next((g for g in self.collision_groups if g['hit_seq'] == seq), None)
        self._collision_panel_closed = False
        self._refresh_collision_panel()

    def clear_collision_stop(self):
        if self.collision_stopped_at is not None:
            self.collision_stopped_at = None
            self._refresh_collision_panel()

    def next_collision(self):
        """지금 위치 다음 충돌로 간다. 끝이면 처음으로 돌아간다."""
        hits = [g for g in self.collision_groups if g['hit']]
        if hits:
            group = next((g for g in hits if g['hit_seq'] > self.current_seq), hits[0])
            self.goto_collision(group)

    def goto_collision(self, group):
        self.seq_requested.emit(int(group['hit_seq'] if group['hit'] else group['seq']))
        self.collision_stopped_at = group if group['hit'] else None
        self._refresh_collision_panel()

    # -- 화면 -----------------------------------------------------------------
    def _refresh_collision_panel(self):
        panel = self._collision_panel
        widgets = self.gl_view.top_left_widgets
        if self.collision_state == 'off' or self._collision_panel_closed:
            if panel is not None:
                panel.hide()
                if panel in widgets:
                    widgets.remove(panel)
                self.gl_view._reposition_top_left()
            return
        if panel is None:
            panel = self._collision_panel = CollisionPanel(self, self.gl_view)
        panel.refresh()
        if panel not in widgets:
            widgets.append(panel)
        panel.show()
        panel.raise_()
        self.gl_view._reposition_top_left()

    def close_collision_panel(self):
        self._collision_panel_closed = True
        self._refresh_collision_panel()

    def open_holder_dialog(self, parent=None, tool_no=None):
        if self._holder_dialog is None:
            self._holder_dialog = HolderDialog(self, parent or self)
        dialog = self._holder_dialog
        dialog.refresh(tool_no)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        return dialog


# --------------------------------------------------------------------------
# 충돌 목록 패널 (3D 화면 왼쪽 위, 항상 어두운 바탕)
# --------------------------------------------------------------------------

class CollisionPanel(QFrame):
    def __init__(self, viewer, parent):
        super().__init__(parent)
        self.viewer = viewer
        self._groups = []
        self.setObjectName('collisionPanel')
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedWidth(PANEL_WIDTH)
        line = 'rgba(228, 229, 231, 46)'
        self.setStyleSheet(
            'QFrame#collisionPanel { background: rgba(22, 24, 28, 235); border: 1px solid %(line)s; border-radius: 8px; }'
            ' QWidget#row { background: transparent; }'
            ' QLabel { background: transparent; color: #e4e5e7; font-size: 12px; }'
            ' QLabel#title { font-size: 14px; font-weight: 600; }'
            ' QLabel#muted { color: #9a9ea5; }'
            ' QLabel#hit { color: #ff8a7a; }'
            ' QTableWidget { background: transparent; color: #e4e5e7; border: none; font-size: 12px;'
            ' selection-background-color: rgba(58, 120, 194, 110); selection-color: #ffffff; }'
            ' QHeaderView { background: transparent; }'
            ' QHeaderView::section { background: transparent; color: #9a9ea5; border: none;'
            ' border-bottom: 1px solid %(line)s; padding: 4px; font-size: 12px; }'
            ' QPushButton { background: transparent; color: #e4e5e7; border: 1px solid rgba(228, 229, 231, 82);'
            ' border-radius: 6px; padding: 4px 12px; font-size: 12px; }'
            ' QPushButton:hover { background: rgba(255, 255, 255, 40); }'
            ' QPushButton#primary { background: #e4e5e7; color: #121315; border-color: #e4e5e7; }'
            ' QPushButton#primary:hover { background: #ffffff; }'
            ' QPushButton#close { border: none; padding: 4px; }' % {'line': line})
        box = QVBoxLayout(self)
        box.setContentsMargins(12, 8, 12, 12)
        box.setSpacing(8)
        head = QHBoxLayout()
        self.title = QLabel()
        self.title.setObjectName('title')
        head.addWidget(self.title, 1)
        close = QPushButton()
        close.setObjectName('close')
        close.setIcon(ui_icons.icon('close', '#9a9ea5', 16))
        close.setToolTip('충돌 목록 닫기 (소재를 다시 적용하면 열립니다)')
        close.clicked.connect(viewer.close_collision_panel)
        head.addWidget(close)
        box.addLayout(head)
        self.stop_label = QLabel()
        self.stop_label.setObjectName('hit')
        self.stop_label.setWordWrap(True)
        box.addWidget(self.stop_label)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(['줄', '종류', '공구', '깊이'])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(24)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        header = self.table.horizontalHeader()
        for col in (0, 1, 3):
            header.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        header.setHighlightSections(False)
        self.table.cellClicked.connect(lambda row, _col: self.viewer.goto_collision(self._groups[row]))
        box.addWidget(self.table)
        self.buttons = QWidget()
        self.buttons.setObjectName('row')
        row = QHBoxLayout(self.buttons)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.play_button = QPushButton('이어서 재생')
        self.play_button.setObjectName('primary')
        self.play_button.clicked.connect(self.viewer.play_requested)
        row.addWidget(self.play_button)
        self.next_button = QPushButton('다음 충돌')
        self.next_button.clicked.connect(self.viewer.next_collision)
        row.addWidget(self.next_button)
        row.addStretch(1)
        box.addWidget(self.buttons)
        self.unchecked = QWidget()
        self.unchecked.setObjectName('row')
        row = QHBoxLayout(self.unchecked)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.unchecked_label = QLabel()
        self.unchecked_label.setObjectName('muted')
        self.unchecked_label.setWordWrap(True)
        row.addWidget(self.unchecked_label, 1)
        self.holder_button = QPushButton('치수 넣기')
        self.holder_button.clicked.connect(self._open_holder)
        row.addWidget(self.holder_button, 0, Qt.AlignTop)
        box.addWidget(self.unchecked)

    def _open_holder(self):
        missing = [no for no, _holder, _why in self.viewer.collision_unchecked if no]
        self.viewer.open_holder_dialog(tool_no=missing[0] if missing else None)

    def set_progress(self, pct):
        self.title.setText('충돌 검사 중 %d%%' % pct)

    def refresh(self):
        viewer = self.viewer
        done = viewer.collision_state == 'done'
        self._groups = viewer.collision_groups[:MAX_LISTED] if done else []
        hits, near = viewer.collision_counts() if done else (0, 0)
        if done:
            title = '충돌 %d곳' % hits if hits else '닿는 곳 없음'
            if near:
                title += ' · 여유 부족 %d곳' % near
        else:
            title = {'running': '충돌 검사 중', 'unsupported': '충돌 검사 안 함'}.get(
                viewer.collision_state, '충돌 검사 실패')
        self.title.setText(title)

        stopped = viewer.collision_stopped_at
        if stopped is not None:
            line = stopped['line']
            text = viewer.raw_lines[line].strip() if 0 <= line < len(viewer.raw_lines) else ''
            self.stop_label.setText('%d행 충돌: %s, 깊이 %s mm\n%s' % (
                line + 1, nc_collision.KIND_LABELS[stopped['kind']], fmt_mm(stopped['depth']), text))
        elif not done and viewer.collision_reason:
            self.stop_label.setText(viewer.collision_reason)
        self.stop_label.setVisible(stopped is not None or (not done and bool(viewer.collision_reason)))

        with QSignalBlocker(self.table):
            self.table.setRowCount(len(self._groups))
            metrics = QFontMetrics(self.table.font())
            for row, group in enumerate(self._groups):
                line = '%d' % (group['line'] + 1)
                label = viewer.collision_tool_label(group)
                cells = (line, nc_collision.KIND_LABELS[group['kind']], metrics.elidedText(label, Qt.ElideRight, 150),
                         '%s mm' % fmt_mm(group['depth']) if group['hit'] else '여유 부족')
                for col, value in enumerate(cells):
                    item = QTableWidgetItem(value)
                    if col in (0, 3):
                        item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    if col == 3:
                        item.setForeground(QColor('#ff8a7a' if group['hit'] else '#9a9ea5'))
                    if group['last_line'] != group['line']:
                        item.setToolTip('%s\n%d~%d행' % (label, group['line'] + 1, group['last_line'] + 1))
                    else:
                        item.setToolTip(label)
                    self.table.setItem(row, col, item)
            if stopped in self._groups:
                self.table.selectRow(self._groups.index(stopped))
            else:
                self.table.clearSelection()
        self.table.setVisible(bool(self._groups))
        self.table.setFixedHeight(min(len(self._groups), PANEL_ROWS) * 24
                                  + self.table.horizontalHeader().sizeHint().height() + 4)
        self.buttons.setVisible(hits > 0)
        self.play_button.setVisible(stopped is not None)

        missing = viewer.collision_unchecked if viewer.collision_state in ('done', 'running') else []
        lines = []
        for no, holder, why in missing[:3]:
            lines.append(': '.join(p for p in (' '.join(q for q in (no, holder) if q), why) if p))
        if len(missing) > 3:
            lines.append('외 %d개' % (len(missing) - 3))
        extra = len(viewer.collision_groups) - len(self._groups) if done else 0
        head = ['목록에는 앞의 %d건만 보입니다' % MAX_LISTED] if extra > 0 else []
        if missing:
            head.append('검사 안 함 %d개' % len(missing))
        self.unchecked_label.setText('\n'.join(head + lines))
        self.unchecked.setVisible(bool(head))
        self.holder_button.setVisible(any('홀더' in why or 'SO' in why or '단 ' in why for _n, _h, why in missing))
        self.unchecked_label.setFixedWidth(PANEL_WIDTH - 24 - (96 if not self.holder_button.isHidden() else 0))
        self.layout().activate()
        self.setFixedHeight(self.layout().totalHeightForWidth(PANEL_WIDTH)
                            if self.layout().hasHeightForWidth() else self.layout().sizeHint().height())


# --------------------------------------------------------------------------
# 홀더 등록 창
# --------------------------------------------------------------------------

class HolderSketch(QWidget):
    """홀더 옆모습. 위가 기준면, 아래가 공구 끝."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(300, 340)
        self.solids = []            # 홀더 끝이 0
        self.labels = []
        self.stickout = 0.0
        self.tool_d = 0.0
        self.message = ''

    def set_model(self, solids, labels, stickout, tool_d, message=''):
        self.solids, self.labels = solids, labels
        self.stickout, self.tool_d, self.message = stickout or 0.0, tool_d or 0.0, message
        self.update()

    def paintEvent(self, _event):
        theme = theme_of(self)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor(theme['panel_bg']))
        text, muted, line = QColor(theme['text']), QColor(theme['muted_text']), QColor(theme['border_strong'])
        font = painter.font()
        font.setPixelSize(12)
        painter.setFont(font)
        if not self.solids:
            painter.setPen(muted)
            painter.drawText(self.rect().adjusted(16, 16, -16, -16), Qt.AlignCenter | Qt.TextWordWrap, self.message)
            return
        total = self.solids[-1][2] + self.stickout
        widest = max(max(r for r, _a, _b in self.solids) * 2.0, self.tool_d)
        top, bottom, left, right = 32, 16, 16, 128
        scale = min((self.height() - top - bottom) / max(total, 1.0),
                    (self.width() - left - right) / max(widest, 1.0))
        center = left + (self.width() - left - right) / 2.0

        def y_of(z):                             # z: 홀더 끝에서 위로
            return top + (self.solids[-1][2] - z) * scale

        # 단마다 이름표는 겹치지 않게 아래로 민다
        used = -1e9
        for (radius, a, b), label in zip(reversed(self.solids), reversed(self.labels)):
            rect = QRectF(center - radius * scale, y_of(b), radius * 2 * scale, (b - a) * scale)
            painter.setPen(QPen(line, 1))
            painter.setBrush(QColor(theme['info_bg']))
            painter.drawRect(rect)
            y = max(rect.center().y(), used + 18)
            used = y
            painter.setPen(QPen(line, 1, Qt.DotLine))
            painter.drawPolyline(QPolygonF([QPointF(rect.right(), rect.center().y()),
                                            QPointF(self.width() - right + 4, y)]))
            painter.setPen(text)
            painter.drawText(QRectF(self.width() - right + 8, y - 9, right - 8, 18),
                             Qt.AlignLeft | Qt.AlignVCenter, label)
        if self.stickout > 0:
            half = max(self.tool_d, 1.0) / 2.0 * scale
            rect = QRectF(center - half, y_of(0), half * 2, self.stickout * scale)
            painter.setPen(QPen(line, 1))
            painter.setBrush(QColor(theme['border_strong']))
            painter.drawRect(rect)
            y = max(rect.center().y(), used + 18)
            painter.setPen(muted)
            painter.drawText(QRectF(self.width() - right + 8, y - 9, right - 8, 18),
                             Qt.AlignLeft | Qt.AlignVCenter, 'SO %s' % fmt_mm(self.stickout))
        painter.setPen(QPen(QColor(theme['accent']), 1.5))
        painter.drawLine(QPointF(left, top), QPointF(self.width() - right, top))
        painter.drawText(QRectF(left, top - 22, 80, 18), Qt.AlignLeft | Qt.AlignVCenter, '기준면')


class HolderDialog(QDialog):
    """프로그램에 나온 홀더의 치수를 등록한다. 저장한 사양은 다른 프로그램에서도 그대로 쓴다."""

    _STAGE_NAMES = {0: '앞부분', 1: '몸통'}

    def __init__(self, viewer, parent=None):
        super().__init__(parent)
        self.viewer = viewer
        self.setWindowTitle('홀더 등록')
        self.resize(880, 720)
        self._tools = []
        self._current = None
        self._updating = False
        self._rows = []                 # [(이름표, 지름 칸, 길이 칸, 빼기 버튼)]
        theme = theme_of(self)
        muted = 'color: %s;' % theme['muted_text']

        box = QVBoxLayout(self)
        box.setContentsMargins(16, 16, 16, 16)
        box.setSpacing(12)
        intro = QLabel('홀더 이름과 SO는 NC 주석에서 읽습니다. 치수는 척 종류(SK10, SK16 등)마다 한 번 저장하면 '
                       '다른 프로그램에서도 씁니다.')
        intro.setWordWrap(True)
        intro.setStyleSheet(muted)
        box.addWidget(intro)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(['공구', '이름', 'SO', '홀더', '상태'])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        header = self.table.horizontalHeader()
        for col in (0, 2, 4):
            header.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        for col in (1, 3):
            header.setSectionResizeMode(col, QHeaderView.Stretch)
        self.table.setFixedHeight(180)
        self.table.itemSelectionChanged.connect(self._on_tool_selected)
        box.addWidget(self.table)

        body = QHBoxLayout()
        body.setSpacing(16)
        self.sketch = HolderSketch()
        body.addWidget(self.sketch, 1)
        form = QVBoxLayout()
        form.setSpacing(8)
        self.name_label = QLabel()
        self.name_label.setStyleSheet('font-size: 15px; font-weight: 600;')
        form.addWidget(self.name_label)
        self.info_label = QLabel()
        self.info_label.setStyleSheet(muted)
        self.info_label.setWordWrap(True)
        form.addWidget(self.info_label)

        load_bar = QHBoxLayout()
        load_bar.addWidget(QLabel('저장된 사양'))
        self.saved_combo = QComboBox()
        self.saved_combo.setMinimumWidth(160)
        load_bar.addWidget(self.saved_combo, 1)
        self.load_button = QPushButton('불러오기')
        self.load_button.setToolTip('고른 사양의 치수를 아래 칸에 채웁니다. [저장]을 눌러야 이 홀더에 적용됩니다.')
        self.load_button.clicked.connect(self._load_saved)
        load_bar.addWidget(self.load_button)
        self.delete_button = QPushButton('삭제')
        self.delete_button.clicked.connect(self._delete_saved)
        load_bar.addWidget(self.delete_button)
        form.addLayout(load_bar)

        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(8)
        self.grid.setVerticalSpacing(8)
        for col, title in enumerate(('단 (공구 쪽부터)', '지름', '길이')):
            label = QLabel(title)
            label.setStyleSheet(muted)
            self.grid.addWidget(label, 0, col)
        self.grid.setColumnStretch(1, 1)
        self.grid.setColumnStretch(2, 1)
        form.addLayout(self.grid)
        self.add_button = QPushButton('단 추가')
        self.add_button.setToolTip('맨 위에 단을 하나 더 둡니다(최대 %d단). 맨 위 단의 길이는 남는 길이로 자동 계산됩니다.'
                                   % nc_holder.MAX_STAGES)
        self.add_button.clicked.connect(self._add_stage)
        form.addWidget(self.add_button, 0, Qt.AlignLeft)

        other = QGridLayout()
        other.setHorizontalSpacing(8)
        other.setVerticalSpacing(8)
        self.flange_label = QLabel('플랜지')
        other.addWidget(self.flange_label, 0, 0)
        self.flange_d = self._spin('지름')
        self.flange_h = self._spin('높이')
        other.addWidget(self.flange_d, 0, 1)
        other.addWidget(self.flange_h, 0, 2)
        self.gauge_label = QLabel('기준면에서 홀더 끝')
        self.gauge_spin = self._spin('길이')
        other.addWidget(self.gauge_label, 1, 0)
        other.addWidget(self.gauge_spin, 1, 1, 1, 2)
        self.scope_label = QLabel('저장 범위')
        other.addWidget(self.scope_label, 2, 0)
        self.scope_combo = QComboBox()
        other.addWidget(self.scope_combo, 2, 1, 1, 2)
        other.setColumnStretch(1, 1)
        other.setColumnStretch(2, 1)
        form.addLayout(other)
        self.error_label = QLabel()
        self.error_label.setWordWrap(True)
        form.addWidget(self.error_label)
        form.addStretch(1)
        body.addLayout(form, 1)
        box.addLayout(body, 1)

        foot = QHBoxLayout()
        foot.setSpacing(8)
        export = QPushButton('사양 내보내기')
        export.setToolTip('저장된 홀더 사양을 파일로 저장합니다. 다른 PC와 안드로이드 앱에서 가져올 수 있습니다.')
        export.clicked.connect(self._export)
        foot.addWidget(export)
        load = QPushButton('사양 가져오기')
        load.clicked.connect(self._import)
        foot.addWidget(load)
        foot.addStretch(1)
        close = QPushButton('닫기')
        close.clicked.connect(self.hide)
        foot.addWidget(close)
        self.save_button = QPushButton('저장')
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self._save)
        foot.addWidget(self.save_button)
        box.addLayout(foot)
        for spin in (self.flange_d, self.flange_h, self.gauge_spin):
            spin.valueChanged.connect(self._preview)

    @staticmethod
    def _spin(what):
        spin = QDoubleSpinBox()
        spin.setRange(0.0, 999.0)
        spin.setDecimals(2)
        spin.setSpecialValueText('입력')
        spin.setSuffix(' mm')
        spin.setAccessibleName(what)
        return spin

    # -- 공구 표 ---------------------------------------------------------------
    def refresh(self, tool_no=None):
        theme = theme_of(self)
        self.save_button.setStyleSheet(primary_button_style(theme))
        self.error_label.setStyleSheet('color: %s;' % theme['error'])
        keep = tool_no or (self._current[0] if self._current else None)
        self._tools = self.viewer.collision_tools()
        with QSignalBlocker(self.table):
            self.table.setRowCount(len(self._tools))
            for row, (no, name, so, holder, found) in enumerate(self._tools):
                state = '등록됨' if found['ok'] else found['reason']
                for col, value in enumerate((no, name, '' if so is None else fmt_mm(so), holder, state)):
                    item = QTableWidgetItem(value)
                    if col == 2:
                        item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    if col == 4 and not found['ok']:
                        item.setForeground(QColor(theme['error']))
                    self.table.setItem(row, col, item)
        self._fill_saved()
        rows = [i for i, tool in enumerate(self._tools) if tool[0] == keep]
        if not rows:
            rows = [i for i, tool in enumerate(self._tools) if not tool[4]['ok']] or [0]
        if self._tools:
            with QSignalBlocker(self.table):
                self.table.selectRow(rows[0])
            self._show_tool(self._tools[rows[0]])
        else:
            self._current = None
            self._set_stages([[0, None]] * nc_holder.DEFAULT_STAGES)
            self.name_label.setText('프로그램에 공구가 없습니다')
            self.info_label.setText('')
            self._preview()

    def _on_tool_selected(self):
        row = self.table.currentRow()
        if 0 <= row < len(self._tools):
            self._show_tool(self._tools[row])

    def _show_tool(self, tool):
        self._current = tool
        no, _name, _so, holder, _found = tool
        info = nc_holder.parse_holder_name(holder)
        where, entry = self.viewer.holder_store.find(holder)
        self.name_label.setText(holder or '%s: 홀더 이름이 없습니다' % no)
        if info['gauge']:
            self.info_label.setText('테이퍼 %s · 척 종류 %s · 기준면에서 홀더 끝까지 %s mm' % (
                info['taper'], info['chuck'], fmt_mm(info['gauge'])))
        elif holder:
            self.info_label.setText('이름에서 길이를 읽을 수 없습니다. 기준면에서 홀더 끝까지 길이를 직접 넣으세요.')
        else:
            self.info_label.setText('공구표의 HOLDER 칸이나 NC 주석에 홀더 이름을 넣으면 등록할 수 있습니다.')
        self._updating = True
        self.scope_combo.clear()
        if info['chuck']:
            self.scope_combo.addItem('%s 전체 (길이가 달라도 함께 씀)' % info['chuck'], 'chuck')
        if holder:
            self.scope_combo.addItem('%s만' % info['key'], 'holder')
        self.scope_combo.setCurrentIndex(max(0, self.scope_combo.findData(where or 'chuck')))
        for widget in (self.scope_label, self.scope_combo):
            widget.setVisible(bool(holder))
        flange = self.viewer.holder_store.flange_for(info['taper'])
        for widget in (self.flange_label, self.flange_d, self.flange_h):
            widget.setVisible(bool(info['taper']))
        self.flange_label.setText('%s 플랜지' % info['taper'])
        self.flange_d.setValue(flange[0] if flange else 0.0)
        self.flange_h.setValue(flange[1] if flange else 0.0)
        for widget in (self.gauge_label, self.gauge_spin):
            widget.setVisible(bool(holder) and not info['gauge'])
        self.gauge_spin.setValue((entry or {}).get('gauge') or 0.0)
        self._set_stages(entry['stages'] if entry else [[0, None]] * nc_holder.DEFAULT_STAGES)
        self._updating = False
        self._preview()

    # -- 단 편집 ---------------------------------------------------------------
    def _set_stages(self, stages):
        for widgets in self._rows:
            for widget in widgets:
                self.grid.removeWidget(widget)
                widget.setParent(None)
                widget.deleteLater()
        self._rows = []
        for index, (diameter, length) in enumerate(stages):
            name = QLabel('%d단%s' % (index + 1, ' ' + self._STAGE_NAMES[index] if index in self._STAGE_NAMES else ''))
            d_spin, l_spin = self._spin('%d단 지름' % (index + 1)), self._spin('%d단 길이' % (index + 1))
            d_spin.setValue(float(diameter or 0))
            l_spin.setValue(float(length or 0))
            remove = QPushButton('빼기')
            remove.setEnabled(len(stages) > nc_holder.MIN_STAGES)
            remove.clicked.connect(lambda _checked=False, i=index: self._remove_stage(i))
            if index == len(stages) - 1:
                l_spin.setSpecialValueText('자동')
                l_spin.setEnabled(False)
                l_spin.setToolTip('맨 위 단의 길이는 홀더 길이에서 나머지를 뺀 값입니다.')
            for col, widget in enumerate((name, d_spin, l_spin, remove)):
                self.grid.addWidget(widget, index + 1, col)
            d_spin.valueChanged.connect(self._preview)
            l_spin.valueChanged.connect(self._preview)
            self._rows.append((name, d_spin, l_spin, remove))
        self.add_button.setEnabled(len(stages) < nc_holder.MAX_STAGES)

    def stages(self):
        last = len(self._rows) - 1
        return [[row[1].value(), None if i == last else row[2].value()] for i, row in enumerate(self._rows)]

    def _add_stage(self):
        stages = self.stages()
        if len(stages) < nc_holder.MAX_STAGES:
            self._set_stages(stages + [[0, None]])
            self._preview()

    def _remove_stage(self, index):
        stages = self.stages()
        if len(stages) > nc_holder.MIN_STAGES:
            del stages[index]
            self._set_stages(stages)
            self._preview()

    # -- 미리보기 ---------------------------------------------------------------
    def _gauge(self):
        info = nc_holder.parse_holder_name(self._current[3]) if self._current else {'gauge': None}
        return info['gauge'] or self.gauge_spin.value()

    def _flange(self):
        info = nc_holder.parse_holder_name(self._current[3]) if self._current else {'taper': ''}
        if not info['taper'] or self.flange_d.value() <= 0 or self.flange_h.value() <= 0:
            return None
        return self.flange_d.value(), self.flange_h.value()

    def _preview(self, *_args):
        if self._updating:
            return
        solids, message = [], ''
        stages = self.stages()
        holder = self._current[3] if self._current else ''
        if any(not d for d, _l in stages) or any(not length for _d, length in stages[:-1]):
            message = '지름과 길이를 넣으면 옆모습이 보입니다'
            error = ''
        else:
            error = ''
            try:
                solids = nc_holder.build_holder(stages, self._gauge(), self._flange())
            except ValueError as exc:
                error = message = str(exc)
        labels = []
        for index, (radius, a, b) in enumerate(solids):
            what = '%d단' % (index + 1) if index < len(stages) else '플랜지'
            labels.append('%s Ø%s × %s' % (what, fmt_mm(radius * 2), fmt_mm(b - a)))
        if solids:
            top = self._rows[-1][2]
            with QSignalBlocker(top):
                top.setValue(solids[len(stages) - 1][2] - solids[len(stages) - 1][1])
        so = self._current[2] if self._current else 0
        tool_d = (self.viewer.tool_shape_map.get(self._current[0]) or {}).get('D') if self._current else 0
        self.sketch.set_model(solids, labels, so, tool_d, message)
        self.error_label.setText(error)
        self.save_button.setEnabled(bool(solids) and bool(holder))

    # -- 저장 -----------------------------------------------------------------
    def _save(self):
        store = self.viewer.holder_store
        _no, _name, _so, holder, _found = self._current
        info = nc_holder.parse_holder_name(holder)
        section = self.scope_combo.currentData()
        try:
            if section == 'chuck':
                store.set_spec('chuck', info['chuck'], self.stages())
                store.remove_spec('holder', info['key'])       # 이 이름만의 치수가 남아 있으면 그쪽이 먼저 쓰인다
            else:
                store.set_spec('holder', info['key'], self.stages(), None if info['gauge'] else self.gauge_spin.value())
            store.set_flange(info['taper'], self.flange_d.value(), self.flange_h.value())
        except ValueError as exc:
            self.error_label.setText(str(exc))
            return
        if self._write():
            self.refresh()
            self.viewer.holder_specs_changed()

    def _write(self):
        try:
            self.viewer.holder_store.save()
        except OSError as exc:
            QMessageBox.warning(self, '홀더 등록', '사양 파일을 저장하지 못했습니다.\n%s' % exc)
            return False
        return True

    def _fill_saved(self):
        self.saved_combo.clear()
        for section, key, entry in self.viewer.holder_store.saved_specs():
            self.saved_combo.addItem('%s%s · %d단' % (key, ' 전체' if section == 'chuck' else '', len(entry['stages'])),
                                     (section, key))
        some = self.saved_combo.count() > 0
        if not some:
            self.saved_combo.addItem('없음', None)
        for widget in (self.saved_combo, self.load_button, self.delete_button):
            widget.setEnabled(some)

    def _picked(self):
        data = self.saved_combo.currentData()
        if not data:
            return None, None, None
        section, key = data
        return section, key, getattr(self.viewer.holder_store, section).get(key)

    def _load_saved(self):
        _section, _key, entry = self._picked()
        if entry:
            self._set_stages(entry['stages'])
            self._preview()

    def _delete_saved(self):
        section, key, entry = self._picked()
        if not entry:
            return
        if QMessageBox.question(self, '홀더 등록', '저장된 사양 %s을(를) 지울까요?' % key) != QMessageBox.Yes:
            return
        self.viewer.holder_store.remove_spec(section, key)
        if self._write():
            self.refresh()
            self.viewer.holder_specs_changed()

    def _export(self):
        path, _filter = QFileDialog.getSaveFileName(self, '홀더 사양 내보내기', 'holder_specs.json', 'JSON (*.json)')
        if not path:
            return
        try:
            self.viewer.holder_store.save(path)
        except OSError as exc:
            QMessageBox.warning(self, '홀더 등록', '파일을 저장하지 못했습니다.\n%s' % exc)

    def _import(self):
        path, _filter = QFileDialog.getOpenFileName(self, '홀더 사양 가져오기', '', 'JSON (*.json)')
        if not path:
            return
        try:
            with open(path, 'r', encoding='utf-8') as fp:
                data = json.load(fp)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, '홀더 등록', '파일을 읽지 못했습니다.\n%s' % exc)
            return
        incoming = nc_holder.HolderSpecStore()
        count = incoming.replace_with(data)
        if not count:
            QMessageBox.warning(self, '홀더 등록', '홀더 사양이 들어 있지 않은 파일입니다.')
            return
        if QMessageBox.question(self, '홀더 등록', '사양 %d개를 가져옵니다. 이름이 같은 사양은 이 파일 내용으로 바뀝니다. 계속할까요?'
                                % count) != QMessageBox.Yes:
            return
        self.viewer.holder_store.merge(incoming)
        if self._write():
            self.refresh()
            self.viewer.holder_specs_changed()
