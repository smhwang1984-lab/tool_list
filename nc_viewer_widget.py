# -*- coding: utf-8 -*-
"""Embedded PyQt 3D NC path viewer widget."""
import bisect
import json
from math import cos, radians, sin, tan
import re
import os
import threading
import time
import weakref

import numpy as np
import pyqtgraph.opengl as gl
from OpenGL import GL
from pyqtgraph import Vector
from PyQt5.QtCore import (
    Qt, QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSettings, QSignalBlocker, QSize, QTimer,
    pyqtSignal,
)
from PyQt5.QtGui import (
    QBrush, QColor, QFont, QIcon, QKeySequence, QMatrix4x4, QPainter, QPainterPath, QPen, QPixmap,
    QPolygonF, QVector3D,
)
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QMenu,
    QProgressBar,
    QToolButton,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QRubberBand,
    QShortcut,
    QSlider,
    QStyle,
    QStyleOptionSlider,
    QVBoxLayout,
    QWidget,
)

import nc_collision
import nc_collision_ui
import nc_modal
import nc_process_marker
import nc_tool_marker
import nc_sim
import nc_sim3d
import nc_sim_gpu
import nc_sim_mesh
import nc_lathe_mesh
import nc_sim_surface
import nc_lathe_sim
import ui_icons


# 96 DPI(윈도우 100% 배율) 기준 1cm의 픽셀 근사값. 오버레이 여백을 "몇 cm"
# 단위로 요청받았을 때 쓴다 — 실제 배율이 다르면 다소 어긋나지만 "정도"
# 수준의 여백 지정이라 크게 문제되지 않는다.
PX_PER_CM = 96.0 / 2.54

# PG 매칭 자동 재생 최대 배속. NC_Tool_List.py의 동일 상수와 값을 맞춰서 유지한다.
MAX_PLAYBACK_SPEED = 5000
# v2.3.6: 배속 표기만 이 값으로 나눠 보인다(최대 5000 -> "x50"). 내부 값은 그대로.
PLAYBACK_SPEED_DISPLAY_DIVISOR = 100
# v2.4.2: 재생바 앞 드롭업에서 고르는 배속(= 초당 실행 줄 수). 5000x가 이전 최대(슬라이더 5000)와 같다.
PLAYBACK_SPEED_CHOICES = (1, 5, 10, 50, 100, 500, 1000, 5000)
# v2.6.0: 지난 경로 숨김 — 재생 중 현재 줄(실행 순서) 기준 앞쪽 N블록만 보인다. 설정 창에서 100~500(50 단위).
TRAIL_BLOCKS_MIN = 100
TRAIL_BLOCKS_MAX = 500
TRAIL_BLOCKS_STEP = 50
TRAIL_BLOCKS_DEFAULT = 200
# v2.6.7: 회전축(A·B·C) 인덱스 속도 — 한 번에 제어하는 °/초 값. G0(급속) 인덱스 회전에만 적용하고,
# 여러 축은 가장 큰 회전량 기준으로 동시에 끝난다. 회전이 끝날 때까지 재생은 다음 줄로 넘어가지 않는다.
# G43.4 동시 5축 절삭 이동은 이 값과 상관없이 재생(이송 · 배속)을 그대로 따른다.
ROTARY_SPEED_MIN = 5
ROTARY_SPEED_MAX = 180
ROTARY_SPEED_STEP = 5
ROTARY_SPEED_DEFAULT = 30


def clamp_rotary_speed(value):
    """회전축 속도(°/초)를 5~180, 5 단위로 맞춘다. 읽을 수 없으면 기본값(30)."""
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError):
        return ROTARY_SPEED_DEFAULT
    number = max(ROTARY_SPEED_MIN, min(ROTARY_SPEED_MAX, number))
    return ROTARY_SPEED_MIN + int(round((number - ROTARY_SPEED_MIN) / ROTARY_SPEED_STEP)) * ROTARY_SPEED_STEP


def clamp_trail_blocks(value):
    """지난 경로 숨김의 표시 블록 수를 100~500, 50 단위로 맞춘다. 읽을 수 없으면 기본값."""
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError):
        return TRAIL_BLOCKS_DEFAULT
    number = max(TRAIL_BLOCKS_MIN, min(TRAIL_BLOCKS_MAX, number))
    return TRAIL_BLOCKS_MIN + int(round((number - TRAIL_BLOCKS_MIN) / TRAIL_BLOCKS_STEP)) * TRAIL_BLOCKS_STEP


def snap_playback_speed(value):
    """저장돼 있던 임의 배속을 가장 가까운 선택지로 맞춘다."""
    try:
        value = float(value)
    except (TypeError, ValueError):
        value = 1.0
    return min(PLAYBACK_SPEED_CHOICES, key=lambda choice: abs(choice - value))

# v1.6.2: 1920x1080 실사용에서 뷰어 컨트롤(감도/큐브 바, 재생바 버튼, 다크
# 모드 아이콘)이 지나치게 크다는 피드백으로 크기를 40% 줄인다(= 0.6배).
CONTROL_SHRINK = 0.6

# 좌표/투영 오버레이를 3D 화면 왼쪽 위 모서리에서 띄우는 여백과, 그 둘
# 사이의 세로 간격(v1.6.3).
TOP_LEFT_OVERLAY_MARGIN_PX = 10
TOP_LEFT_OVERLAY_STACK_GAP_PX = 6

# v2.3.4: 줌 중심 십자 표시는 마지막 휠 입력(또는 휠 버튼을 놓은 뒤) 이만큼 뒤에 사라진다(ms).
ZOOM_MARKER_HIDE_MS = 800
# v2.3.4: 휠 누른 채 끌기 줌 — 1픽셀 아래로 끌 때 카메라 거리 배율(위로 끌면 역수 = 확대).
MIDDLE_DRAG_ZOOM_BASE = 1.01

# v1.6.5: 선반 뷰에서는 좌표 오버레이를 화면 하단(재생 속도바 바로 위)으로
# 옮긴다 — 그 사이 세로 간격.
BOTTOM_COORD_OVERLAY_GAP_PX = 8

# 다크모드 토글 버튼/아이콘 크기(v1.6.1의 52px에서 40% 감축).
DARK_MODE_BUTTON_PX = round(52 * CONTROL_SHRINK)


def shrink(value):
    """v1.6.2 크기 감축 비율(0.6배)을 적용한 정수 픽셀 값."""
    return max(1, round(value * CONTROL_SHRINK))

TOOL_COLOR_MAPS = [
    [1.0, 0.45, 0.10], [0.0, 0.70, 1.0], [0.20, 0.90, 0.25],
    [1.0, 0.25, 0.65], [0.95, 0.85, 0.10], [0.60, 0.35, 1.0],
    [0.00, 0.85, 0.70], [1.0, 0.55, 0.00], [0.65, 0.85, 1.0],
    [0.90, 0.45, 0.95], [0.45, 1.0, 0.45], [1.0, 0.80, 0.55],
]

RAPID_MOVE_COLOR = [1.0, 0.0, 0.0]
RAPID_MOVE_ALPHA = 1.0

# v2.2.8: 툴패스 선 굵기(설정 창 드롭다운). 아래 기준 굵기가 "90%"다.
# OpenGL은 1px보다 가늘게 그리지 못하므로 10%를 1px에 두고 90%까지 고르게
# 나눈다(10단계가 모두 눈에 다르게 보이도록, 사용자 승인 D-1 (a)). 100%는
# 기준의 1.1배다.
TOOLPATH_LINE_WIDTH_STEPS = tuple(range(10, 101, 10))
TOOLPATH_LINE_WIDTH_DEFAULT_PCT = 90
TOOLPATH_LINE_WIDTH_MIN_PX = 1.0
RAPID_WIDTH_RATIO = 0.5       # v3.3.0: 급속(G00) 선은 설정된 절삭 경로선 굵기의 50%, 빨간 점선
RAPID_DASH_PX = 5             # 점 길이 = 간격(화면 픽셀)
CUT_LINE_BASE_WIDTH = 2.5
TRACE_CUT_LINE_BASE_WIDTH = 3.5

# 마우스 감도·방향 큐브 크기 기본값(설정 창의 "기본값으로"도 이 값을 쓴다).
DEFAULT_NAVIGATION_SENSITIVITY = 0.4
DEFAULT_VIEW_CUBE_SIZE = 160


def clamp_line_width_pct(value):
    """저장값/입력값을 10~100 사이 10 단위로 맞춘다. 읽을 수 없으면 기본값."""
    try:
        pct = int(round(float(value) / 10.0)) * 10
    except (TypeError, ValueError):
        return TOOLPATH_LINE_WIDTH_DEFAULT_PCT
    return max(TOOLPATH_LINE_WIDTH_STEPS[0], min(TOOLPATH_LINE_WIDTH_STEPS[-1], pct))


class DashedLineItem(gl.GLLinePlotItem):
    """점선으로 그리는 경로선(v3.3.0). 점선을 못 쓰는 그래픽 드라이버에서는 실선으로 그린다."""
    sp_dashed = True

    def paint(self):
        stipple = False
        if self.sp_dashed:
            try:
                GL.glLineStipple(max(1, int(round(RAPID_DASH_PX / 8.0 * self.devicePixelRatio()))), 0x0F0F)
                GL.glEnable(GL.GL_LINE_STIPPLE)
                stipple = True
            except Exception:  # noqa: BLE001 - 드라이버마다 오류 종류가 다르다
                self.sp_dashed = False
        try:
            super().paint()
        finally:
            if stipple:
                GL.glDisable(GL.GL_LINE_STIPPLE)

    def devicePixelRatio(self):
        view = self.view()
        return float(view.devicePixelRatioF()) if view is not None else 1.0


def aligned_dash_segments(pts):
    """선분(점 두 개씩)마다 늘 같은 쪽 끝점에서 점선이 시작하게 순서를 맞춘다 — 같은 자리를 왕복해도 실선처럼 겹치지 않는다."""
    pairs = np.array(pts[:len(pts) // 2 * 2], dtype=np.float32).reshape(-1, 2, 3)
    diff = np.round(pairs[:, 1] - pairs[:, 0], 4)
    first = np.where(diff[:, 0] != 0, diff[:, 0], np.where(diff[:, 1] != 0, diff[:, 1], diff[:, 2]))
    pairs[first < 0] = pairs[first < 0][:, ::-1]
    return pairs.reshape(-1, 3)


def toolpath_line_width(base_width, pct):
    """기준 굵기(=90%)를 pct(10~100)에 맞춘 실제 픽셀 굵기."""
    pct = clamp_line_width_pct(pct)
    base = float(base_width)
    default = TOOLPATH_LINE_WIDTH_DEFAULT_PCT
    if pct >= default:
        return base * (1.0 + 0.1 * (pct - default) / (100.0 - default))
    low = TOOLPATH_LINE_WIDTH_STEPS[0]
    floor = min(TOOLPATH_LINE_WIDTH_MIN_PX, base)
    return floor + (base - floor) * (pct - low) / float(default - low)

# G17/G18/G19 arc-plane axis mapping: (u_axis_idx, v_axis_idx, w_axis_idx, u_offset_letter, v_offset_letter)
# u/v span the arc plane, w is interpolated linearly (helical move); letters pick which of I/J/K
# supplies the plane's center offsets, following the Fanuc convention (G18 uses I/K, G19 uses J/K).
ARC_PLANE_AXES = {
    "G17": (0, 1, 2, "i", "j"),
    "G18": (2, 0, 1, "k", "i"),
    "G19": (1, 2, 0, "j", "k"),
    # 선반 전용 평면(v1.6.4). 밀링의 G17/G18/G19 항목은 손대지 않고 새 키만
    # 추가한다 — 선반 좌표는 월드 X = 기계 Z(수평), 월드 Z = 기계 X 반경(수직)로
    # 스왑해서 올리므로, 원호 평면의 u축은 월드 X(중심 오프셋 K), v축은
    # 월드 Z(중심 오프셋 I)가 되고 남는 월드 Y가 선형 보간 축이 된다.
    # 이 (u=오른쪽, v=위) 배치에서 각도가 줄어드는 방향이 화면상 시계 방향이라
    # 기존 보간 루틴의 G02 규약이 선반 뷰에서도 그대로 시계 방향이 된다.
    "LATHE": (0, 2, 1, "k", "i"),
    # v1.6.6: M35(구동공구) 턴밀 전용 평면 — lathe_local_point()의 로컬
    # (월드 X=기계Z, 월드 Y=기계Y, 월드 Z=반경) 좌표계에서 계산한 뒤
    # lathe_rotate_c()로 C만큼 통째로 회전시킨다(밀링 4/5축 원호와 같은
    # "로컬로 그리고 배치로 회전" 방식, v1.4.5). G17(기계 X-Y 평면)은
    # 반경(I)-Y(J), G19(기계 Y-Z 평면)는 Y(J)-기계Z(K).
    "LATHE_G17": (2, 1, 0, "i", "j"),
    "LATHE_G19": (1, 0, 2, "j", "k"),
}
# v3.0.2: 밀링 원호도 선반(v3.0.0)과 같이 솔리드 엔진의 형상 오차 0.005 mm로 나눈다(전에는 0.05).
ARC_CHORD_TOLERANCE_MM = 0.005
ARC_MIN_SEGMENTS = 6
ARC_MAX_SEGMENTS = 2880           # 온원 기준 반경 약 8,400 mm까지 0.005 mm를 지킨다
# v3.0.0: 선반 경로(원호 · C축 회전 절삭)의 현 오차.
LATHE_CHORD_TOLERANCE_MM = 0.005


# v1.6.7: 장비 명칭 변경 — "5축 밀링" -> "5축 MCT", "2축 선반 ..." ->
# "CNC 선반 (턴밀 포함)". A to C / B to C 구분은 설정이 서로 달라 유지한다.
MACHINE_5AXIS_AC = "5축 MCT (A to C)"
MACHINE_5AXIS_BC = "5축 MCT (B to C)"
MACHINE_LATHE = "CNC 선반 (턴밀 포함)"

# 이전 버전 이름으로 저장된 QSettings를 새 이름으로 읽어 들이기 위한 표.
# 이게 없으면 업데이트 직후 사용자가 고른 장비와 입력해 둔 행정값이
# 통째로 초기화된다.
RENAMED_MACHINE_TYPES = {
    "5축 밀링 (A to C)": MACHINE_5AXIS_AC,
    "5축 밀링 (B to C)": MACHINE_5AXIS_BC,
    "2축 선반 (X Z 평면, X 2배)": MACHINE_LATHE,
}


def add_incremental_word(previous, word):
    """v2.6.5: G91 증분 워드를 이전 좌표 문자열에 더한 표시용 문자열('-90' + '-5.' → '-95')."""
    try:
        value = float(previous) + float(word)
    except (TypeError, ValueError):
        return word
    text = ("%.4f" % value).rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def migrate_machine_type_name(machine_type):
    """이전 버전의 장비 이름을 v1.6.7 이름으로 바꿔 준다(모르는 이름은 그대로)."""
    return RENAMED_MACHINE_TYPES.get(str(machine_type or ""), machine_type)


SPEC_RAPID = "급속 속도"            # v2.6.5: mm/min, 가공시간의 G00 속도(없으면 RAPID_FEED_MM_PER_MIN)

DEFAULT_MACHINE_SPECS = {
    MACHINE_5AXIS_AC: {
        "X 행정": "800", "Y 행정": "800", "Z 행정": "600",
        "A축 범위": "-120~+30", "C축 범위": "360", SPEC_RAPID: "24000",
    },
    "3축 MCT (X Y Z)": {"X 행정": "1000", "Y 행정": "600", "Z 행정": "600", SPEC_RAPID: "24000"},
    "4축 MCT (B-Type)": {
        "X 행정": "1200", "Y 행정": "800", "Z 행정": "800", "B축 범위": "-120~+120", SPEC_RAPID: "24000",
    },
    MACHINE_LATHE: {"X 행정": "300", "Z 행정": "500", "최대 RPM": "4000", SPEC_RAPID: "24000"},
    MACHINE_5AXIS_BC: {
        "X 행정": "600", "Y 행정": "600", "Z 행정": "500",
        "B축 범위": "-110~+110", "C축 범위": "360", SPEC_RAPID: "24000",
    },
    # v2.6.5: 실제 장비(VERICUT 장비 파일의 행정 · 회전축 범위). 이름에 장비 종류 문구가 들어 있어
    # A→C / B→C / 3축 판정은 위 기본 장비와 같다.
    MACHINE_5AXIS_AC + " 화천 M2": {
        "X 행정": "750", "Y 행정": "650", "Z 행정": "500",
        "A축 범위": "-120~+30", "C축 범위": "360", SPEC_RAPID: "24000",
    },
    MACHINE_5AXIS_AC + " 화천 M4": {
        "X 행정": "950", "Y 행정": "1000", "Z 행정": "651",
        "A축 범위": "-120~+120", "C축 범위": "360", SPEC_RAPID: "24000",
    },
    MACHINE_5AXIS_BC + " 화천 D2": {
        "X 행정": "650", "Y 행정": "500", "Z 행정": "500",
        "B축 범위": "-30~+110", "C축 범위": "360", SPEC_RAPID: "24000",
    },
    "3축 MCT 화천 VESTA-2000": {"X 행정": "2004", "Y 행정": "850", "Z 행정": "801", SPEC_RAPID: "24000"},
}


# --------------------------------------------------------------------------
# 선반(Lathe) 전용 헬퍼 (v1.6.4) — LATHE_MODE_GUIDELINES.md 참고.
# 선반은 밀링과 완전히 별개로 취급한다. 여기 있는 함수는 선반 분기에서만
# 호출되며, 밀링 경로 계산에는 절대 끼어들지 않는다.
# --------------------------------------------------------------------------

LATHE_MACHINE_KEYWORD = "선반"


def is_lathe_machine(machine_type):
    """장비 이름으로 선반 여부를 판정한다(밀링 판정에는 쓰지 않는다)."""
    return LATHE_MACHINE_KEYWORD in str(machine_type or "")


def lathe_local_point(z_value, x_diameter, y_value=0.0):
    """선반 기계 좌표를 C 회전을 걸기 전의 "로컬" 월드 좌표로 바꾼다
    (v1.6.6, M35 구동공구 밀링). 기계 Z -> 월드 X, 기계 X(지름) -> 월드
    Z(반경 = X/2), 기계 Y(구동공구 밀링) -> 월드 Y. C 회전은
    lathe_rotate_c()가 따로 건다 — 밀링의 4/5축 원호가 로컬 좌표로 그린
    뒤 한꺼번에 회전시키는 것과 같은 방식(v1.4.5)으로, 원호 I/J/K
    오프셋이 회전 전 로컬 좌표계 기준이기 때문이다."""
    return [float(z_value), float(y_value or 0.0), float(x_diameter) / 2.0]


LATHE_C_ARC_STEP_DEG = 5.0      # v2.2.2: C축 회전 이동을 원호로 그릴 때의 각도 간격(v3.0.0: 상한)


def lathe_c_step_deg(start_local, end_local):
    """v3.0.0: C축이 도는 절삭 이동의 각도 간격 — 현 오차가 LATHE_CHORD_TOLERANCE_MM 이하가 되게 한다.
    반경은 시작·끝 중 큰 쪽. 급속(G00)은 형상을 만들지 않으므로 5도 간격을 그대로 쓴다."""
    radius = max(float(np.hypot(start_local[1], start_local[2])), float(np.hypot(end_local[1], end_local[2])))
    if radius <= LATHE_CHORD_TOLERANCE_MM:
        return LATHE_C_ARC_STEP_DEG
    step = float(np.degrees(2.0 * np.arccos(1.0 - LATHE_CHORD_TOLERANCE_MM / radius)))
    return min(step, LATHE_C_ARC_STEP_DEG)


def lathe_c_arc_points(start_local, end_local, start_c, end_c, step_deg=LATHE_C_ARC_STEP_DEG):
    """v2.2.2: C가 start_c → end_c로 도는 선반 이동의 월드 경로 점들(시작점 제외, 끝점 포함).

    실제 기계는 공구가 제자리(또는 X/Z 직선 이동)에 있고 소재가 돌므로, 소재 좌표계에서 본 공구 경로는
    주축 둘레의 원호(X/Z가 함께 바뀌면 나선)다. 로컬(회전 전) 좌표는 선형으로 옮기고 C는 선형으로 돌린다.
    회전 방향·크기는 end_c - start_c 그대로 — 절대 C 지령의 롤오버(최단 경로)는 호출부가
    lathe_c_rollover_end()로 end_c를 먼저 맞춘다(v2.2.3)."""
    delta = float(end_c) - float(start_c)
    steps = max(1, int(np.ceil(abs(delta) / float(step_deg))))
    start = np.asarray(start_local, dtype=np.float64)
    end = np.asarray(end_local, dtype=np.float64)
    points = []
    for k in range(1, steps + 1):
        t = k / steps
        points.append(lathe_rotate_c((start + (end - start) * t).tolist(), float(start_c) + delta * t))
    return points


def lathe_c_rollover_end(start_c, end_c):
    """v2.2.3: 절대 C 지령의 실제 회전 끝 각도 — C축 롤오버(최단 경로, ±180° 이내).
    TurnMill Test.nc 3·4공정처럼 C355.23 → C0.으로 0°를 건너 이어지는 C축 윤곽 가공에서, 지령 차이
    그대로(-355.23°) 돌면 거의 한 바퀴를 거꾸로 돌아 축 반대편을 가로질렀다(실제 기계는 +4.77°)."""
    delta = (float(end_c) - float(start_c) + 180.0) % 360.0 - 180.0
    return float(start_c) + delta


def lathe_c_arc_angles(start_c, end_c, step_deg=LATHE_C_ARC_STEP_DEG):
    """lathe_c_arc_points와 같은 분할의 각 점 C 각도(도)."""
    delta = float(end_c) - float(start_c)
    steps = max(1, int(np.ceil(abs(delta) / float(step_deg))))
    return [float(start_c) + delta * k / steps for k in range(1, steps + 1)]


def lathe_rotate_c(point, c_deg):
    """로컬 선반 좌표(lathe_local_point)를 주축(월드 X) 둘레로 C도 만큼
    돌린다(v1.6.6)."""
    c_deg = float(c_deg or 0.0)
    if not c_deg:
        return list(point)
    rad = np.radians(c_deg)
    y, z = point[1], point[2]
    return [point[0], y * np.cos(rad) + z * np.sin(rad), -y * np.sin(rad) + z * np.cos(rad)]


def lathe_world_point(z_value, x_diameter, c_deg=0.0, y_value=0.0):
    """선반 기계 좌표를 3D 월드 좌표로 바꾼다.

    - 기계 Z(주축 방향)  -> 월드 X (화면 수평)
    - 기계 X(지름 지령)  -> 월드 Z (화면 수직). **X는 지름이므로 반경 = X / 2.**
    - 기계 C(주축 회전)  -> 반경(+Y, v1.6.6)을 주축(월드 X) 둘레로 돌린 성분.
    - 기계 Y(v1.6.6, M35 구동공구 밀링) -> 회전 전 로컬 좌표의 월드 Y.
      y_value=0이면 기존(v1.6.4) 결과와 완전히 동일하다.

    C가 0이면 선반 평면(월드 XZ) 위에 그대로 놓인다.
    """
    return lathe_rotate_c(lathe_local_point(z_value, x_diameter, y_value), c_deg)


# --------------------------------------------------------------------------
# 가공시간 계산 (v1.6.7) — v1.6.7.md 2항의 규칙을 그대로 옮긴 것.
#
# MCT(밀링)와 선반이 F를 다르게 읽는다는 점만 빼면 계산은 같다:
#   세그먼트 시간 = 이동거리(mm) / 유효 이송속도(mm/min).
# 유효 이송속도만 아래 두 함수가 정하고, 거리는 이미 계산된 툴패스에서
# 그대로 잰다(경로 계산 로직에는 손대지 않는다).
# --------------------------------------------------------------------------

# G00은 프로그램의 F와 무관하게 항상 이 속도로 움직이는 것으로 본다.
# v2.6.5: 7000 -> 24000(사용자 지정). 장비 설정의 "급속 속도"가 있으면 그 값을 쓴다.
RAPID_FEED_MM_PER_MIN = 24000.0
# 이 이하 간격의 미세 이동은 가감속 때문에 지령 속도가 다 안 나온다.
SHORT_SEGMENT_MM = 0.5
# 원호(G02/G03)와 위 미세 이동에 적용하는 실효 비율.
SLOW_FEED_RATIO = 0.7


def machine_rapid_feed(spec):
    """v2.6.5: 장비 설정의 "급속 속도"(mm/min). 비었거나 숫자가 아니면 RAPID_FEED_MM_PER_MIN."""
    try:
        value = float(str((spec or {}).get(SPEC_RAPID, "")).replace(",", "").strip())
    except (TypeError, ValueError):
        return RAPID_FEED_MM_PER_MIN
    return value if value > 0.0 else RAPID_FEED_MM_PER_MIN


def effective_feed_mm_per_min(motion, feed_mm_per_min, distance_mm, rapid_mm_per_min=RAPID_FEED_MM_PER_MIN):
    """세그먼트 하나에 실제로 적용할 이송속도(mm/min)를 돌려준다.

    - G00: F를 무시하고 항상 rapid_mm_per_min(장비의 급속 속도, 기본 RAPID_FEED_MM_PER_MIN).
    - G02/G03: F의 70% (원호는 지령 속도가 다 나오지 않는다).
    - G01: 이동량이 SHORT_SEGMENT_MM 이하면 70%, 그보다 크면 100%.
    F가 아직 한 번도 안 나온 절삭 이동은 0을 돌려준다 — 호출부가
    시간 0으로 넘긴다(추정으로 시간을 부풀리지 않는다).
    """
    if motion == "G00":
        return rapid_mm_per_min
    try:
        feed = float(feed_mm_per_min or 0.0)
    except (TypeError, ValueError):
        feed = 0.0
    if feed <= 0.0:
        return 0.0
    if motion in ("G02", "G03") or float(distance_mm) <= SHORT_SEGMENT_MM:
        return feed * SLOW_FEED_RATIO
    return feed


# v2.2.5: G4(G04) 휴즈(드웰). 비모달 1회성 코드라 같은 줄의 X/U/P는 좌표가
# 아니라 정지 시간이다. 이 블록에서 축 이동은 없다.
DWELL_RE = re.compile(r"G0?4(?![\d.])")
# 값은 "1." 처럼 소수점으로 끝나는 Fanuc 표기도 받는다. F는 일부 컨트롤러의
# 초 단위 휴즈(G4 F2.5)라 이송속도로 오인되지 않게 함께 읽는다.
DWELL_WORD_RE = re.compile(r"([XUPF])([+-]?(?:\d+\.?\d*|\.\d+))")


def parse_dwell(code_upper):
    """주석을 뗀 대문자·공백 제거 블록에서 G4 휴즈를 읽는다(v2.2.5).

    돌려줌: (휴즈 초 | None, 휴즈 워드를 지운 블록). G4가 없으면 (None, 그대로).
    Fanuc 규칙:
      - P: 밀리초(정수) — G4 P1000 = 1초, G4 P500 = 0.5초
      - X/U: 소수점이 있으면 초(G4 X1.0 / X1. = 1초), 없으면 밀리초(G4 X1000 = 1초)
      - F: 초(일부 컨트롤러 표기, G4 F2.5 = 2.5초)
      - 시간 워드가 없으면 0초
    지운 블록에는 G4와 X/U/P 워드가 없어서, 뒤따르는 경로 계산이 휴즈 시간을
    X 좌표(선반은 지름)로 잘못 읽어 공구가 움직이는 일이 없다."""
    match = DWELL_RE.search(code_upper or "")
    if not match:
        return None, code_upper
    rest = code_upper[:match.start()] + code_upper[match.end():]
    seconds = 0.0
    word = DWELL_WORD_RE.search(rest)
    if word:
        letter, text = word.group(1), word.group(2)
        try:
            value = abs(float(text))
        except ValueError:
            value = 0.0
        if letter == "P" or (letter != "F" and "." not in text):
            seconds = value / 1000.0
        else:
            seconds = value
        # 시간 워드 하나만 지운다(같은 줄의 다른 워드는 그대로).
        rest = rest[:word.start()] + rest[word.end():]
    return seconds, rest


def lathe_spindle_rpm(spindle_mode, spindle_value, diameter_mm, max_rpm):
    """선반 주축 회전수(rev/min)를 돌려준다(v1.6.7).

    - G97(정회전): S가 곧 회전수다.
    - G96(정속절삭): S는 절삭속도 V(m/min)이고 V = D x 3.14 x N / 1000
      이므로 N = V x 1000 / (pi x D). 지름 D가 0에 가까우면(센터 근처)
      회전수가 발산하므로 G50 상한으로 잘린다.
    어느 모드든 G50에 걸린 최대 회전수를 넘지 못한다.
    """
    try:
        spindle_value = float(spindle_value or 0.0)
    except (TypeError, ValueError):
        spindle_value = 0.0
    try:
        max_rpm = float(max_rpm or 0.0)
    except (TypeError, ValueError):
        max_rpm = 0.0
    if spindle_value <= 0.0:
        return 0.0
    if str(spindle_mode).upper() == "G96":
        diameter_mm = abs(float(diameter_mm or 0.0))
        if diameter_mm <= 1e-6:
            rpm = max_rpm
        else:
            rpm = spindle_value * 1000.0 / (np.pi * diameter_mm)
    else:
        rpm = spindle_value
    if max_rpm > 0.0:
        rpm = min(rpm, max_rpm)
    return rpm


# 좌표 오버레이의 "진행중 / 전체" 시간이 아직 없을 때 보여줄 값.
TIME_OVERLAY_PLACEHOLDER = "00:00 / 00:00"


def format_elapsed_over_total(elapsed_sec, total_sec):
    """좌표 오버레이 끝에 붙는 "진행중인 시간 / 전체 시간" 문자열(v1.6.7)."""
    return "%s / %s" % (format_duration(elapsed_sec), format_duration(total_sec))


def format_duration(seconds):
    """초를 화면 표기용 문자열로 바꾼다 — 1시간 미만은 MM:SS,
    1시간 이상은 H:MM:SS (v1.6.7)."""
    try:
        total = int(round(float(seconds or 0.0)))
    except (TypeError, ValueError):
        total = 0
    total = max(0, total)
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return "%d:%02d:%02d" % (hours, minutes, secs)
    return "%02d:%02d" % (minutes, secs)


def tool_color_for_index(index):
    return TOOL_COLOR_MAPS[index % len(TOOL_COLOR_MAPS)]


def qcolor_from_float_rgb(rgb):
    return QColor(*(max(0, min(255, int(channel * 255))) for channel in rgb))


def color_chip_icon(rgb, size=14):
    """Small solid-color square used as a per-tool legend swatch in the filter list."""
    pixmap = QPixmap(size, size)
    pixmap.fill(qcolor_from_float_rgb(rgb))
    return QIcon(pixmap)


def _make_icon(size, paint_fn):
    """Renders an icon via QPainter into a transparent pixmap and wraps it as a
    QIcon. Buttons use these (rather than image files or plain unicode glyphs)
    so they stay crisp at any DPI/theme without adding assets to the PyInstaller
    build, and read more clearly than font-dependent symbols like '◀◀'/'▶'."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, True)
    try:
        paint_fn(painter, size)
    finally:
        painter.end()
    return QIcon(pixmap)


def moon_icon(color, size=20):
    """Crescent moon (light-mode indicator: click to switch to dark)."""
    def paint(painter, s):
        r = s * 0.34
        cx = cy = s / 2.0
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(QColor(color)))
        painter.drawEllipse(QPointF(cx, cy), r, r)
        painter.setCompositionMode(QPainter.CompositionMode_Clear)
        painter.drawEllipse(QPointF(cx + r * 0.55, cy - r * 0.30), r * 0.82, r * 0.82)
    return _make_icon(size, paint)


def sun_icon(color, size=20):
    """Sun with rays (dark-mode indicator: click to switch to light)."""
    def paint(painter, s):
        cx = cy = s / 2.0
        r = s * 0.20
        pen = QPen(QColor(color))
        pen.setWidthF(max(1.2, s * 0.09))
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.setBrush(QBrush(QColor(color)))
        painter.drawEllipse(QPointF(cx, cy), r, r)
        inner = r * 1.55
        outer = s * 0.46
        for i in range(8):
            angle = radians(i * 45.0)
            x1, y1 = cx + inner * cos(angle), cy + inner * sin(angle)
            x2, y2 = cx + outer * cos(angle), cy + outer * sin(angle)
            painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))
    return _make_icon(size, paint)


def play_icon(color, size=22):
    def paint(painter, s):
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(QColor(color)))
        m = s * 0.24
        painter.drawPolygon(QPolygonF([
            QPointF(m, m * 0.65), QPointF(m, s - m * 0.65), QPointF(s - m * 0.8, s / 2.0),
        ]))
    return _make_icon(size, paint)


def pause_icon(color, size=22):
    def paint(painter, s):
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(QColor(color)))
        bar_w, gap, top = s * 0.20, s * 0.16, s * 0.20
        h, cx = s - 2 * top, s / 2.0
        painter.drawRect(QRectF(cx - gap / 2.0 - bar_w, top, bar_w, h))
        painter.drawRect(QRectF(cx + gap / 2.0, top, bar_w, h))
    return _make_icon(size, paint)


def rewind_icon(color, size=22):
    """Two left-pointing triangles (⏪-style double-back)."""
    def paint(painter, s):
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(QColor(color)))
        top, bottom, mid = s * 0.22, s * 0.78, s / 2.0
        for cx in (s * 0.34, s * 0.70):
            painter.drawPolygon(QPolygonF([
                QPointF(cx + s * 0.16, top), QPointF(cx + s * 0.16, bottom), QPointF(cx - s * 0.16, mid),
            ]))
    return _make_icon(size, paint)


def skip_icon(color, size=22, forward=True):
    """Triangle + bar (⏭/⏮-style skip-to-next/previous), used for the prev/next-tool buttons."""
    def paint(painter, s):
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(QColor(color)))
        top, bottom, mid = s * 0.20, s * 0.80, s / 2.0
        if forward:
            tri = QPolygonF([QPointF(s * 0.28, top), QPointF(s * 0.28, bottom), QPointF(s * 0.70, mid)])
            bar = QRectF(s * 0.72, top, s * 0.12, bottom - top)
        else:
            tri = QPolygonF([QPointF(s * 0.72, top), QPointF(s * 0.72, bottom), QPointF(s * 0.30, mid)])
            bar = QRectF(s * 0.16, top, s * 0.12, bottom - top)
        painter.drawPolygon(tri)
        painter.drawRect(bar)
    return _make_icon(size, paint)


_AXIS_GLYPH_COLORS = {"X": "#FF3333", "Y": "#33AA33", "Z": "#4D68FF", "C": "#219999"}


def plane_icon(letters, size=16):
    """Two short perpendicular strokes colored like the two axes of a view
    plane (e.g. 'XY'), used in front of the ISO/XY/XZ/YZ projection buttons."""
    def paint(painter, s):
        cx = cy = s / 2.0
        pen_w = max(1.4, s * 0.14)
        pen1 = QPen(QColor(_AXIS_GLYPH_COLORS.get(letters[0], "#888888")))
        pen1.setWidthF(pen_w)
        pen1.setCapStyle(Qt.RoundCap)
        painter.setPen(pen1)
        painter.drawLine(QPointF(cx - s * 0.34, cy), QPointF(cx + s * 0.34, cy))
        pen2 = QPen(QColor(_AXIS_GLYPH_COLORS.get(letters[1], "#888888")))
        pen2.setWidthF(pen_w)
        pen2.setCapStyle(Qt.RoundCap)
        painter.setPen(pen2)
        painter.drawLine(QPointF(cx, cy - s * 0.34), QPointF(cx, cy + s * 0.34))
    return _make_icon(size, paint)


def iso_icon(color, size=16):
    """Small 3-axis gizmo for the ISO view button."""
    def paint(painter, s):
        cx, cy = s * 0.5, s * 0.62
        pen = QPen(QColor(color))
        pen.setWidthF(max(1.3, s * 0.12))
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.drawLine(QPointF(cx, cy), QPointF(cx, cy - s * 0.42))
        painter.drawLine(QPointF(cx, cy), QPointF(cx - s * 0.36, cy + s * 0.20))
        painter.drawLine(QPointF(cx, cy), QPointF(cx + s * 0.36, cy + s * 0.20))
    return _make_icon(size, paint)


class OrthographicGLViewWidget(gl.GLViewWidget):
    """GL viewer that keeps 3D navigation but removes perspective distortion."""

    # Fired after every mouse-drag orbit/pan, wheel zoom, or setCameraPosition() call
    # so an overlay (e.g. ViewCubeWidget) can repaint itself to match.
    camera_changed = pyqtSignal()
    # Fired on a left-button press+release that didn't drag past _CLICK_DRAG_PX —
    # so it's a genuine click, not the start/end of an orbit. Carries local
    # (logical-pixel) coordinates for NCViewerWidget.pick_source_line().
    left_clicked = pyqtSignal(float, float)
    # v2.3.4: 우클릭을 끌지 않고 놓았을 때(그냥 우클릭) 놓은 위치(논리 픽셀)로 쏜다 —
    # 뷰어가 위치 찍기 모드를 끄는 데 쓴다. (v1.5.7~v2.3.3: 누를 때 쏴서 돋보기를 열었다.)
    right_clicked = pyqtSignal(float, float)
    # v2.3.4: 우클릭 드래그 사각형으로 확대한 직후 — 뷰어가 위치 찍기 모드를 켠다.
    right_drag_zoomed = pyqtSignal()
    # Fired on every mouse move over the widget (any button state).
    mouse_moved = pyqtSignal(float, float)
    # v1.6.5: 드래그줌 토글이 내부적으로(사각형 확정 후 자동 해제 포함)
    # 바뀔 때마다 쏜다 — 오버레이의 체크 버튼을 실제 상태와 맞추는 데 쓴다.
    drag_zoom_state_changed = pyqtSignal(bool)

    _CLICK_DRAG_PX = 4.0

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.use_orthographic_projection = True
        # Multiplies mouse-drag/wheel movement before it reaches pyqtgraph's own
        # orbit/pan/zoom handling. 1.0 = library default; lower = less sensitive.
        self.navigation_sensitivity = 1.0
        # v1.6.0: Alt+휠로 감도 바를 조정할 수 있게 하는 콜백(호스트 위젯이
        # 주입한다). Ctrl+휠(FOV 줌)은 기존 동작을 그대로 유지한다.
        self.alt_wheel_callback = None
        self.overlay_widget = None
        self.options_dock_widget = None     # v2.6.2: 큐브 아래 [« 옵션] 창
        self.bottom_bar_widget = None
        # v1.6.2: 투영(ISO/XY/XZ/YZ) 표기부를 3D 화면 왼쪽 위에 반투명하게
        # 얹어, 별도 행이 차지하던 자리에도 공구 경로가 보이게 한다.
        # v1.6.3: "좌표" 표시도 같은 자리(왼쪽 위)로 옮겨 위→아래로 쌓으므로
        # 단일 위젯이 아니라 순서 있는 목록으로 관리한다(위쪽부터 좌표,
        # 투영 순).
        self.top_left_widgets = []
        # v1.6.5: 선반 뷰에서는 좌표 오버레이가 top_left_widgets 목록을
        # 떠나 이 위젯으로 옮겨온다(화면 하단, 재생 속도바 바로 위).
        # v1.6.8: 이제 밀링/선반 공통으로 항상 하단이고, 투영 오버레이도
        # 같은 줄의 왼쪽에 나란히 붙는다(top_left_widgets는 더 이상 쓰지
        # 않는다 — 사용자 확정).
        self.bottom_coord_widget = None
        self.center_widget = None             # v2.4.6: 화면 가운데 진행률(%)
        self.bottom_projection_widget = None
        # 렌더된 경로 전체를 감싸는 구의 반지름(원점 기준) — projectionMatrix()가
        # 깊이 클리핑 범위를 카메라 거리 대신 이 값으로 산정해, 확대해도 긴
        # 경로가 far 평면에 잘리지 않게 한다. 경로가 없으면 0(거리 기반 fallback).
        self.scene_radius = 0.0
        self._left_press_pos = None
        self._left_press_was_drag = False
        # v1.6.5: 선반 평면 뷰("선반" 투영)에서는 좌드래그가 화면을 돌리지
        # 않고 상하좌우로만 움직이게 잠근다(지침 3항 — 회전하면 Z-수평/
        # X-수직 평면이 깨진다). ISO나 밀링에서는 항상 False(자유 회전).
        self.orbit_locked = False
        # v1.6.5: 선반 전용 "드래그줌" 버튼이 켜져 있는 동안 좌드래그는
        # 화면에 사각형을 그리는 데만 쓰이고, 손을 떼면 그 영역이 화면에
        # 꽉 차도록 한 번 확대한 뒤 자동으로 꺼진다.
        self.drag_zoom_active = False
        self._drag_zoom_rubber_band = None
        self._drag_zoom_origin = None
        # v2.3.4: 우클릭 드래그 줌 — 누른 위치와 끌었는지(_CLICK_DRAG_PX 넘게) 여부.
        self._right_press_pos = None
        self._right_dragging = False
        # v2.3.4: 휠(가운데 버튼) 누르기 = 줌 중심 고정, 누른 채 위아래로 끌기 = 줌.
        self._middle_anchor = None
        self._middle_last_y = 0.0
        self._middle_last_x = 0.0
        # v2.3.5: 좌드래그 회전의 중심(월드 좌표). 누른 자리에서 정해 놓을 때까지 쓴다 —
        # None이면 pyqtgraph 기본(opts['center']) 기준 회전. 호스트가 경로 위 지점을
        # 돌려주는 콜백을 주입한다(view_x, view_y) -> (x, y, z) 또는 None.
        self.orbit_pivot_provider = None
        self._orbit_pivot = None
        self._orbit_pivot_screen = None
        # 줌 중심 표시(십자). 휠 줌·휠 드래그 줌 뒤 ZOOM_MARKER_HIDE_MS 지나면 숨긴다.
        self.zoom_marker = ZoomCenterMarker(self)
        self.zoom_marker.hide()
        self._zoom_marker_timer = QTimer(self)
        self._zoom_marker_timer.setSingleShot(True)
        self._zoom_marker_timer.setInterval(ZOOM_MARKER_HIDE_MS)
        self._zoom_marker_timer.timeout.connect(self.zoom_marker.hide)
        # pyqtgraph's GLViewWidget defaults to ClickFocus and steals arrow keys for
        # camera orbit (its own keyPressEvent) the moment this widget is clicked,
        # which silently breaks program-cursor arrow-key stepping. Keyboard focus
        # must always stay on the program editor.
        self.setFocusPolicy(Qt.NoFocus)

    def set_drag_zoom_active(self, active):
        """드래그줌 모드를 켜고 끈다. 진행 중인 드래그가 있으면 취소한다."""
        active = bool(active)
        if active == self.drag_zoom_active:
            return
        self.drag_zoom_active = active
        if not active:
            self._drag_zoom_origin = None
            if self._drag_zoom_rubber_band is not None:
                self._drag_zoom_rubber_band.hide()
        self.drag_zoom_state_changed.emit(active)

    def _ensure_drag_zoom_band(self):
        if self._drag_zoom_rubber_band is None:
            self._drag_zoom_rubber_band = QRubberBand(QRubberBand.Rectangle, self)
        return self._drag_zoom_rubber_band

    def _apply_drag_zoom(self, rect):
        """드래그한 사각형이 화면에 꽉 차도록 카메라를 이동·확대한다(v1.6.5).
        직교 투영이라 화면 픽셀과 카메라 거리가 선형 관계라 정확히 맞출 수
        있다 — 원근 투영이었다면 사각형 중심의 실제 3D 위치가 거리마다
        달라져 이렇게 간단히 계산할 수 없다."""
        width = max(float(self.width()), 1.0)
        height = max(float(self.height()), 1.0)
        rect_w = max(float(rect.width()), 4.0)
        rect_h = max(float(rect.height()), 4.0)
        center = rect.center()
        # 사각형 중심을 화면 정중앙으로 가져온다. pan(dx, dy, 0, 'view')는
        # "내용이 드래그를 따라간다"는 규약이므로(Ctrl+드래그 팬과 동일),
        # 중심을 화면 가운데로 되돌리려면 그 반대 방향(-오프셋)만큼 이동한다.
        offset_x = center.x() - width / 2.0
        offset_y = center.y() - height / 2.0
        if offset_x or offset_y:
            self.pan_pixels(-offset_x, -offset_y)
        scale = max(rect_w / width, rect_h / height)
        scale = min(max(scale, 0.02), 1.0)
        self.opts['distance'] = max(float(self.opts.get('distance', 200.0)) * scale, 1.0)
        self.update()
        self.camera_changed.emit()
        self.set_drag_zoom_active(False)

    def _apply_right_drag_zoom(self, rect):
        """v2.3.4: 우클릭 드래그 사각형 확대 — [드래그줌] 버튼과 같은 계산이고, 끝나면
        right_drag_zoomed를 쏜다(버튼 모드는 건드리지 않는다)."""
        was_active = self.drag_zoom_active
        self._apply_drag_zoom(rect)
        if was_active:
            self.set_drag_zoom_active(True)
        self.right_drag_zoomed.emit()

    # -- 줌 중심 표시 / 점 기준 줌 (v2.3.4) ------------------------------------
    def show_zoom_marker(self, x, y, hold=False):
        """줌 중심(x, y)에 십자를 띄운다. hold=False면 ZOOM_MARKER_HIDE_MS 뒤 사라진다."""
        marker = self.zoom_marker
        marker.move(int(round(x - marker.width() / 2.0)), int(round(y - marker.height() / 2.0)))
        marker.show()
        marker.raise_()
        if hold:
            self._zoom_marker_timer.stop()
        else:
            self._zoom_marker_timer.start()

    def zoom_about_point(self, x, y, factor):
        """카메라 거리를 factor배로 바꾸되 화면 점 (x, y) 아래 지점이 제자리에 남게 한다."""
        old_distance = max(float(self.opts.get('distance', 200.0)), 1e-9)
        self.opts['distance'] = old_distance * factor
        applied = max(float(self.opts['distance']), 1e-9) / old_distance
        self._pan_to_keep_point(x, y, applied)
        self.update()
        self.camera_changed.emit()

    # -- 클릭 위치 기준 회전 (v2.3.5) ------------------------------------------
    def _view_rotation(self):
        """월드 -> 뷰 회전(3x3, numpy). viewMatrix()에서 거리·중심 이동을 뺀 부분."""
        rot = QMatrix4x4()
        if self.opts.get('rotationMethod') == 'quaternion':
            rot.rotate(self.opts['rotation'])
        else:
            rot.rotate(self.opts['elevation'] - 90.0, 1, 0, 0)
            rot.rotate(self.opts['azimuth'] + 90.0, 0, 0, -1)
        cols = [rot.column(i) for i in range(3)]
        return np.array([[c.x(), c.y(), c.z()] for c in cols]).T

    def _screen_point_at_center_depth(self, x, y):
        """화면 점 (x, y) 아래, 현재 회전 중심과 같은 깊이에 있는 월드 지점(직교 투영)."""
        center = self.opts['center']
        c = np.array([center.x(), center.y(), center.z()], dtype=np.float64)
        if not self.use_orthographic_projection:
            return c
        height = max(float(self.height()), 1.0)
        distance = max(float(self.opts.get('distance', 200.0)), 1.0)
        fov = max(float(self.opts.get('fov', 60.0)), 1.0)
        unit = 2.0 * distance * tan(0.5 * radians(fov)) / height
        rot = self._view_rotation()
        right, up = rot[0], rot[1]
        ox = float(x) - self.width() / 2.0
        oy = float(y) - height / 2.0
        return c + right * (ox * unit) - up * (oy * unit)

    def _begin_orbit_pivot(self, lpos, modifiers):
        """좌클릭을 누른 자리를 회전 중심으로 정한다. 경로 위면 그 지점, 아니면 그 화면
        위치(현재 중심 깊이)를 쓴다. Ctrl(이동)·선반 평면 잠금에서는 정하지 않는다."""
        self._orbit_pivot = None
        self._orbit_pivot_screen = None
        if self.orbit_locked or (modifiers & Qt.ControlModifier):
            return
        pivot = None
        if self.orbit_pivot_provider is not None:
            try:
                pivot = self.orbit_pivot_provider(lpos.x(), lpos.y())
            except Exception:
                pivot = None
        try:
            if pivot is None:
                pivot = self._screen_point_at_center_depth(lpos.x(), lpos.y())
            self._orbit_pivot = np.asarray(pivot, dtype=np.float64).reshape(3)
            self._orbit_pivot_screen = (float(lpos.x()), float(lpos.y()))
        except Exception:
            self._orbit_pivot = None

    def _end_orbit_pivot(self):
        if self._orbit_pivot is not None and self.zoom_marker.isVisible():
            self._zoom_marker_timer.start()
        self._orbit_pivot = None
        self._orbit_pivot_screen = None

    def orbit(self, azim, elev):
        """회전 중심(_orbit_pivot)이 정해져 있으면 그 지점이 화면 같은 자리에 남도록
        카메라 중심을 함께 옮긴다. 회전 전 pivot의 뷰 좌표 v를 기억했다가, 회전 뒤
        R_new·(pivot - c') = v 가 되게 c' = pivot - R_newᵀ·v 로 둔다(거리 항은 양쪽에서 같다)."""
        pivot = self._orbit_pivot
        if pivot is None:
            super().orbit(azim, elev)
            return
        center = self.opts['center']
        c = np.array([center.x(), center.y(), center.z()], dtype=np.float64)
        v = self._view_rotation() @ (pivot - c)
        super().orbit(azim, elev)
        new_c = pivot - self._view_rotation().T @ v
        self.opts['center'] = QVector3D(float(new_c[0]), float(new_c[1]), float(new_c[2]))
        if self._orbit_pivot_screen is not None:
            self.show_zoom_marker(self._orbit_pivot_screen[0], self._orbit_pivot_screen[1], hold=True)
        self.update()

    def mousePressEvent(self, ev):
        lpos = ev.position() if hasattr(ev, 'position') else ev.localPos()
        if ev.button() == Qt.LeftButton:
            if self.drag_zoom_active:
                self._drag_zoom_origin = lpos
                self._ensure_drag_zoom_band().setGeometry(QRect(lpos.toPoint(), QSize()))
                self._drag_zoom_rubber_band.show()
                return
            self._left_press_pos = lpos
            self._left_press_was_drag = False
            self._begin_orbit_pivot(lpos, ev.modifiers())
        elif ev.button() == Qt.RightButton:
            self._right_press_pos = lpos
            self._right_dragging = False
        elif ev.button() == Qt.MiddleButton:
            # v2.3.7: 휠 버튼 누른 채 드래그 = 화면 이동(pan). 확대/축소는 휠 굴리기만.
            self._middle_anchor = lpos
            self._middle_last_y = float(lpos.y())
            self._middle_last_x = float(lpos.x())
        super().mousePressEvent(ev)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.RightButton and self._right_press_pos is not None:
            lpos = ev.position() if hasattr(ev, 'position') else ev.localPos()
            origin = self._right_press_pos
            dragged = self._right_dragging
            self._right_press_pos = None
            self._right_dragging = False
            if dragged:
                if self._drag_zoom_rubber_band is not None:
                    self._drag_zoom_rubber_band.hide()
                self._apply_right_drag_zoom(QRect(origin.toPoint(), lpos.toPoint()).normalized())
            else:
                self.right_clicked.emit(lpos.x(), lpos.y())
            return
        if ev.button() == Qt.MiddleButton and self._middle_anchor is not None:
            self._middle_anchor = None
            return
        if ev.button() == Qt.LeftButton and self.drag_zoom_active and self._drag_zoom_origin is not None:
            lpos = ev.position() if hasattr(ev, 'position') else ev.localPos()
            rect = QRect(self._drag_zoom_origin.toPoint(), lpos.toPoint()).normalized()
            self._drag_zoom_origin = None
            if self._drag_zoom_rubber_band is not None:
                self._drag_zoom_rubber_band.hide()
            self._apply_drag_zoom(rect)
            return
        if ev.button() == Qt.LeftButton and self._left_press_pos is not None:
            lpos = ev.position() if hasattr(ev, 'position') else ev.localPos()
            if not self._left_press_was_drag:
                self.left_clicked.emit(lpos.x(), lpos.y())
            self._left_press_pos = None
        if ev.button() == Qt.LeftButton:
            self._end_orbit_pivot()
        super().mouseReleaseEvent(ev)

    def mouseMoveEvent(self, ev):
        lpos = ev.position() if hasattr(ev, 'position') else ev.localPos()
        if self.drag_zoom_active and (ev.buttons() & Qt.LeftButton) and self._drag_zoom_origin is not None:
            rect = QRect(self._drag_zoom_origin.toPoint(), lpos.toPoint()).normalized()
            self._ensure_drag_zoom_band().setGeometry(rect)
            return
        if (ev.buttons() & Qt.RightButton) and self._right_press_pos is not None:
            # v2.3.4: 우클릭 드래그 — 사각형만 그린다(카메라는 놓을 때 한 번 움직인다).
            moved = lpos - self._right_press_pos
            if not self._right_dragging and (moved.x() ** 2 + moved.y() ** 2) ** 0.5 > self._CLICK_DRAG_PX:
                self._right_dragging = True
                self._ensure_drag_zoom_band().show()
            if self._right_dragging:
                rect = QRect(self._right_press_pos.toPoint(), lpos.toPoint()).normalized()
                self._ensure_drag_zoom_band().setGeometry(rect)
            self.mousePos = lpos
            self.mouse_moved.emit(lpos.x(), lpos.y())
            return
        if (ev.buttons() & Qt.MiddleButton) and self._middle_anchor is not None:
            # v2.3.7: 휠 누른 채 끌면 화면 이동(Ctrl+좌드래그 팬과 같은 pan 호출).
            dx = float(lpos.x()) - self._middle_last_x
            dy = float(lpos.y()) - self._middle_last_y
            self._middle_last_x = float(lpos.x())
            self._middle_last_y = float(lpos.y())
            if dx or dy:
                self.pan(dx * self.navigation_sensitivity, dy * self.navigation_sensitivity, 0, relative='view')
                self.camera_changed.emit()
            self.mousePos = lpos
            self.mouse_moved.emit(lpos.x(), lpos.y())
            return
        if (ev.buttons() & Qt.LeftButton) and self._left_press_pos is not None:
            moved = lpos - self._left_press_pos
            if (moved.x() ** 2 + moved.y() ** 2) ** 0.5 > self._CLICK_DRAG_PX:
                self._left_press_was_drag = True
        if not hasattr(self, 'mousePos'):
            self.mousePos = lpos
        prev_pos = self.mousePos
        # pyqtgraph's own handler computes diff = lpos - self.mousePos and then
        # overwrites self.mousePos with the true lpos. Pulling the stored point
        # toward lpos by (1 - sensitivity) shrinks that diff without touching
        # pyqtgraph's orbit()/pan() math, so it keeps working across library versions.
        self.mousePos = lpos - (lpos - self.mousePos) * self.navigation_sensitivity
        if self.orbit_locked and ev.buttons() == Qt.LeftButton and not (ev.modifiers() & Qt.ControlModifier):
            # v1.6.5: 선반 평면 뷰는 좌드래그를 orbit 대신 pan으로 바꿔치기
            # 한다 — 기존 Ctrl+좌드래그 팬(pyqtgraph 기본 동작)과 같은 호출.
            diff = lpos - prev_pos
            self.pan(diff.x() * self.navigation_sensitivity, diff.y() * self.navigation_sensitivity, 0, relative='view')
            self.camera_changed.emit()
            self.mouse_moved.emit(lpos.x(), lpos.y())
            return
        super().mouseMoveEvent(ev)
        self.camera_changed.emit()
        self.mouse_moved.emit(lpos.x(), lpos.y())

    def wheelEvent(self, ev):
        delta = ev.angleDelta().x()
        if delta == 0:
            delta = ev.angleDelta().y()
        # v1.6.0: Alt+휠은 카메라 줌 대신 감도 바를 조정한다. Ctrl+휠(FOV 줌)은
        # 기존 동작 그대로 둔다(요청에 따라 겹치지 않게 다른 키를 사용).
        if ev.modifiers() & Qt.AltModifier and self.alt_wheel_callback is not None:
            self.alt_wheel_callback(delta)
            return
        delta *= self.navigation_sensitivity
        if ev.modifiers() & Qt.ControlModifier:
            self.opts['fov'] *= 0.999 ** delta
        else:
            # v1.6.7: 화면 중앙이 아니라 **마우스 커서 위치**를 기준으로
            # 확대/축소한다. 픽셀당 월드 거리가 distance에 정비례하므로
            # (projectionMatrix의 view_height = 2*distance*tan(fov/2)),
            # 커서가 중앙에서 px 픽셀 떨어져 있으면 거리가 f배로 바뀔 때
            # 그 지점은 px/f로 밀린다. 되돌리려면 화면 내용을 px*(1 - 1/f)
            # 만큼 옮기면 된다 — pan(dx, dy, 0, 'view')가 드래그 팬과 같은
            # "내용이 따라온다" 규약이라 그 값을 그대로 넘긴다.
            # distance를 바꾼 **뒤에** 불러야 픽셀 규약이 1:1로 맞는다.
            factor = 0.999 ** delta
            old_distance = max(float(self.opts.get('distance', 200.0)), 1e-9)
            self.opts['distance'] = old_distance * factor
            applied = max(float(self.opts['distance']), 1e-9) / old_distance
            self._zoom_toward_cursor(ev, applied)
            # v2.3.4: 줌 중심(커서 위치)을 잠깐 십자로 보인다.
            try:
                pos = ev.position() if hasattr(ev, 'position') else ev.posF()
                self.show_zoom_marker(pos.x(), pos.y())
            except Exception:
                pass
        self.update()
        self.camera_changed.emit()

    def _zoom_toward_cursor(self, ev, factor):
        """휠 줌 뒤 커서 아래 지점이 같은 화면 위치에 남도록 팬 보정한다
        (v1.6.7). 보정에 실패해도 줌 자체는 살아 있어야 하므로 조용히
        넘어간다 — 최악이라도 기존(화면 중앙 기준) 줌으로 되돌아간다."""
        if not factor or factor <= 0.0:
            return
        try:
            pos = ev.position() if hasattr(ev, 'position') else ev.posF()
            self._pan_to_keep_point(pos.x(), pos.y(), factor)
        except Exception:
            pass

    def _pan_to_keep_point(self, x, y, factor):
        """거리가 factor배가 된 뒤 화면 점 (x, y) 아래 지점이 제자리에 남도록 팬한다."""
        if not factor or factor <= 0.0:
            return
        offset_x = float(x) - self.width() / 2.0
        offset_y = float(y) - self.height() / 2.0
        shift = 1.0 - 1.0 / factor
        if offset_x or offset_y:
            self.pan_pixels(offset_x * shift, offset_y * shift)

    def pan_pixels(self, dx, dy):
        """화면 내용을 정확히 (dx, dy) 화면 픽셀만큼 옮긴다(v2.3.4).

        pyqtgraph pan(relative='view')은 픽셀 크기를 '화면 폭' 기준(거리*2*tan(fov/2)/폭)으로
        잡지만, 이 위젯의 직교 투영은 '화면 높이' 기준(projectionMatrix의 view_height)이라
        그대로 넘기면 높이/폭 비율(800x600이면 0.75)만큼 덜 움직인다. 그래서 v1.6.7~v2.3.3의
        휠 줌은 커서 아래 지점이 바깥으로 밀렸고, [드래그줌] 사각형 중심도 화면 정중앙에서
        조금 어긋났다."""
        ratio = 1.0
        if self.use_orthographic_projection:
            ratio = max(float(self.width()), 1.0) / max(float(self.height()), 1.0)
        self.pan(dx * ratio, dy * ratio, 0, relative='view')

    def setCameraPosition(self, *args, **kwargs):
        super().setCameraPosition(*args, **kwargs)
        self.camera_changed.emit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._reposition_overlay()
        self._reposition_bottom_bar()
        self._reposition_top_left()
        self._reposition_bottom_coord()
        self._reposition_center()

    def _reposition_center(self):
        widget = self.center_widget
        if widget is None:
            return
        widget.move(max(0, (self.width() - widget.width()) // 2),
                    max(0, (self.height() - widget.height()) // 2))

    # v1.6.2: 재생바 폭도 버튼 크기와 같은 비율(40% 감축)로 줄인다 — 버튼은
    # 가로로 늘어나는 위젯이라 바 폭을 그대로 두면 패딩만 줄어들고 실제
    # 버튼 크기는 그대로이기 때문이다(0.7 -> 0.42).
    _BOTTOM_BAR_WIDTH_RATIO = 0.42

    def _reposition_bottom_bar(self):
        """Keeps the playback bar centered near the bottom, 42% of the view's width,
        floating about 2cm above the very bottom edge."""
        if self.bottom_bar_widget is None:
            return
        bar = self.bottom_bar_widget
        # v2.6.4: 좌표 · 모달 정보가 한 판에 들어가 최소 640px(화면이 좁으면 화면 폭 - 24px).
        width = max(round(640 * ui_scale()), round(self.width() * self._BOTTOM_BAR_WIDTH_RATIO))
        width = max(200, min(width, self.width() - 24))
        bar.setFixedWidth(width)
        height = bar.sizeHint().height()
        margin_bottom = round(2 * PX_PER_CM)
        y = self.height() - height - margin_bottom
        bar.move((self.width() - width) // 2, max(0, y))

    def _reposition_bottom_coord(self):
        """v1.6.8: 좌표 오버레이는 이제 밀링/선반 공통으로 항상 화면 하단,
        재생 속도바 바로 위에 뜬다(이전엔 선반일 때만). 투영 오버레이가
        있으면 그 왼쪽에 나란히 붙는다(투영이 왼쪽, 좌표가 오른쪽 —
        사용자 확정, 2026-09-06). 두 위젯을 하나의 묶음으로 보고 가로
        중앙에 맞추며, 각자 자기 높이만큼만 속도바 위로 띄워 높이가
        달라도 바닥선이 맞게 정렬한다."""
        widget = self.bottom_coord_widget
        projection = self.bottom_projection_widget
        if widget is None and projection is None:
            return
        bar = self.bottom_bar_widget
        bar_top_y = bar.y() if bar is not None else self.height() - round(2 * PX_PER_CM)

        total_width = 0
        if projection is not None:
            total_width += projection.width()
        if widget is not None:
            if projection is not None:
                total_width += BOTTOM_COORD_OVERLAY_GAP_PX
            total_width += widget.width()
        cursor_x = max(0, (self.width() - total_width) // 2)

        if projection is not None:
            proj_y = bar_top_y - projection.height() - BOTTOM_COORD_OVERLAY_GAP_PX
            projection.move(cursor_x, max(0, proj_y))
            cursor_x += projection.width() + BOTTOM_COORD_OVERLAY_GAP_PX
        if widget is not None and widget.parent() is not bar:
            coord_y = bar_top_y - widget.height() - BOTTOM_COORD_OVERLAY_GAP_PX
            widget.move(cursor_x, max(0, coord_y))

    def _reposition_overlay(self):
        if self.overlay_widget is None:
            return
        margin = round(2 * PX_PER_CM)
        self.overlay_widget.move(
            max(0, self.width() - self.overlay_widget.width() - margin), margin
        )
        dock = getattr(self, "options_dock_widget", None)
        if dock is not None:
            need = dock.sizeHint().expandedTo(dock.minimumSizeHint())
            if dock.width() < need.width() or dock.height() < need.height():
                dock.resize(need)
            dock.move(
                max(0, self.width() - dock.width() - margin),
                margin + self.overlay_widget.height() + 8,
            )
            dock.raise_()

    def _reposition_top_left(self):
        """좌표/투영 오버레이를 3D 화면 왼쪽 위 모서리에 위→아래로 쌓아 붙인다
        (v1.6.3: "좌표" 박스도 이 자리로 옮겨오면서 목록으로 관리)."""
        y = TOP_LEFT_OVERLAY_MARGIN_PX
        for widget in self.top_left_widgets:
            if widget is None:
                continue
            widget.move(TOP_LEFT_OVERLAY_MARGIN_PX, y)
            y += widget.height() + TOP_LEFT_OVERLAY_STACK_GAP_PX

    def projectionMatrix(self, region, viewport):
        if not self.use_orthographic_projection:
            return super().projectionMatrix(region, viewport)

        x0, y0, width, height = viewport
        width = max(float(width), 1.0)
        height = max(float(height), 1.0)
        distance = max(float(self.opts.get("distance", 200.0)), 1.0)
        fov = max(float(self.opts.get("fov", 60.0)), 1.0)
        # 깊이 클리핑 범위를 카메라 거리(distance)에만 비례시키면, 확대해서
        # distance가 작아질 때 far 평면도 함께 줄어들어 카메라에서 멀리 뻗은
        # 긴 경로가 화면 중간에서 잘려 보인다(v1.5.6에서 발견된 회귀). 실제
        # 렌더된 경로 전체 크기(scene_radius)를 하한으로 삼아, 확대 배율과
        # 무관하게 전체 경로가 항상 깊이 범위 안에 들어오게 한다.
        depth = max(distance, self.scene_radius) * 20.0 + 1000.0
        view_height = 2.0 * distance * tan(0.5 * radians(fov))
        view_width = view_height * width / height

        left = view_width * ((region[0] - x0) / width - 0.5)
        right = view_width * ((region[0] + region[2] - x0) / width - 0.5)
        bottom = view_height * ((region[1] - y0) / height - 0.5)
        top = view_height * ((region[1] + region[3] - y0) / height - 0.5)

        transform = QMatrix4x4()
        transform.ortho(left, right, bottom, top, -depth, depth)
        return transform


def _cube_face_corners(normal):
    """Return the 4 corners (as (x, y, z) tuples) of an axis-aligned unit cube's
    face whose outward normal is *normal*, walked around the perimeter so the
    result is a valid (non-self-intersecting) quad in any winding direction."""
    nx, ny, nz = normal
    if nx != 0:
        u, v = (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)
    elif ny != 0:
        u, v = (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)
    else:
        u, v = (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)
    corners = []
    for su, sv in ((1, 1), (-1, 1), (-1, -1), (1, -1)):
        corners.append(tuple(
            normal[axis] + su * u[axis] + sv * v[axis] for axis in range(3)
        ))
    return corners


class ViewCubeWidget(QWidget):
    """CAD-style orientation cube overlaid on the viewer's top-right corner.

    Drawn with QPainter rather than OpenGL — this app has a field history of
    OpenGL init failures on some plant PCs (v1.4.3→v1.4.4), so a second GL
    surface is avoided; a schematic cube from 8 projected points doesn't need one.
    Clicking a face snaps the camera to that view via face_clicked(elevation, azimuth).
    A circular ring drawn around the cube (v1.5.10) offers a second, non-snapping
    interaction: dragging inside that ring band orbits the camera live via
    gl_view.orbit(), the same way dragging the 3D viewport itself does — added
    because a plain cube-face click always snaps instantly, which made it easy to
    accidentally jump to the wrong view while only trying to nudge the angle.
    """

    face_clicked = pyqtSignal(float, float)

    # (outward normal, elevation, azimuth, label) — angles match
    # NCViewerWidget.set_camera_angles's convention (same as the ISO/XY/XZ/YZ
    # buttons) so a face click snaps to the same view those buttons produce.
    _FACES = (
        ((0.0, 0.0, 1.0), 90.0, -90.0, "XY"),
        ((0.0, 0.0, -1.0), -90.0, -90.0, "-XY"),
        ((0.0, -1.0, 0.0), 0.0, -90.0, "XZ"),
        ((0.0, 1.0, 0.0), 0.0, 90.0, "-XZ"),
        ((1.0, 0.0, 0.0), 0.0, 0.0, "YZ"),
        ((-1.0, 0.0, 0.0), 0.0, 180.0, "-YZ"),
    )

    def __init__(self, gl_view, parent=None):
        super().__init__(parent)
        self._gl_view = gl_view
        self._face_polygons = []
        # 큐브 바깥을 감싸는 고리(십자 눈금이 있는 원형 띠) 반경 — _paint()에서
        # 큐브 반경(half)에 맞춰 매 프레임 갱신된다. 고리 드래그 판정에 쓴다.
        self._ring_inner_radius = 0.0
        self._ring_outer_radius = 0.0
        self._ring_dragging = False
        self._ring_last_pos = None
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setToolTip('고리 드래그: 부드럽게 회전 | 큐브 면 클릭: 해당 뷰로 즉시 전환')

    def paintEvent(self, _event):
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.Antialiasing, True)
            self._paint(painter)
        finally:
            painter.end()

    def _paint(self, painter):
        opts = getattr(self._gl_view, 'opts', None)
        if opts is None:
            return
        try:
            elevation = float(opts.get('elevation', 30.0))
            azimuth = float(opts.get('azimuth', -45.0))
        except (TypeError, ValueError):
            return

        # Mirrors GLViewWidget.viewMatrix()'s rotation (translation dropped — this
        # only needs orientation) so the cube always matches the real 3D view.
        rotation = QMatrix4x4()
        rotation.rotate(elevation - 90.0, 1, 0, 0)
        rotation.rotate(azimuth + 90.0, 0, 0, -1)

        # Inset and label metrics are proportional to the widget's own half-extent
        # (not fixed pixel counts) so the cube stays legible at any configured size
        # — the 0.65/0.35 split reproduces the original 80px look (half=40-14=26).
        raw_half = min(self.width(), self.height()) / 2.0
        half = raw_half * 0.65
        if half <= 4:
            return
        cx, cy = self.width() / 2.0, self.height() / 2.0
        # 큐브 바깥 ~ 위젯 가장자리 사이 띠를 드래그용 고리로 쓴다(v1.5.10).
        self._ring_inner_radius = half
        self._ring_outer_radius = raw_half

        def project(point):
            v = rotation.map(QVector3D(*point))
            # Qt's Y grows downward; view space here has Y growing toward the camera.
            return (cx + v.x() * half, cy - v.y() * half), v.z()

        faces = []
        for normal, elevation_target, azimuth_target, label in self._FACES:
            projected = [project(corner) for corner in _cube_face_corners(normal)]
            depth = sum(z for _xy, z in projected) / 4.0
            cx_face = sum(xy[0] for xy, _z in projected) / 4.0
            cy_face = sum(xy[1] for xy, _z in projected) / 4.0
            polygon = QPolygonF([QPointF(x, y) for (x, y), _z in projected])
            faces.append((depth, polygon, cx_face, cy_face, elevation_target, azimuth_target, label))

        # Farthest first so nearer faces paint on top, like a solid object.
        faces.sort(key=lambda item: item[0])
        self._face_polygons = [
            (polygon, elevation_target, azimuth_target)
            for _depth, polygon, _cx, _cy, elevation_target, azimuth_target, _label in faces
        ]

        # Same 80px-derived ratios as `half` above, so labels scale with the cube
        # instead of shrinking (in proportion) as the widget grows.
        label_half_w = half * (18.0 / 26.0)
        label_half_h = half * (8.0 / 26.0)
        pen_width = max(1, round(half / 26.0))
        # 테두리(폴리곤 외곽선)는 그대로 두고 라벨 폰트만 0.8배로 낮춘다(v1.6.0).
        font = painter.font()
        font.setPointSizeF(max(6.0, half * (7.2 / 26.0)))
        painter.setFont(font)

        # v1.6.0: 큐브는 기본 50% 반투명으로 그리고, 고리를 드래그해 회전하는
        # 동안에는 불투명(alpha=255)으로 바뀌어 또렷하게 보이게 한다.
        face_alpha = 255 if self._ring_dragging else 128
        max_depth = max((depth for depth, *_ in faces), default=1.0) or 1.0
        for depth, polygon, cx_face, cy_face, _elev, _azim, label in faces:
            facing = depth > 0.05 * max_depth
            painter.setPen(QPen(QColor(55, 65, 80), pen_width))
            painter.setBrush(QBrush(
                QColor(120, 165, 210, face_alpha) if facing else QColor(72, 80, 94, face_alpha)
            ))
            painter.drawPolygon(polygon)
            painter.setPen(QColor(255, 255, 255) if facing else QColor(150, 155, 165))
            painter.drawText(
                QRectF(cx_face - label_half_w, cy_face - label_half_h,
                       label_half_w * 2.0, label_half_h * 2.0),
                Qt.AlignCenter, label,
            )

        self._paint_drag_ring(painter, cx, cy)

    def _paint_drag_ring(self, painter, cx, cy):
        """큐브를 감싸는 원형 고리(십자 눈금)를 그린다. 큐브 면을 직접 클릭하면
        지금처럼 그 뷰로 즉시 스냅되지만, 큐브 클릭만으로 원하는 각도를 정밀
        조준하기 어렵고 자칫 건드리면 화면이 확 튀어버린다는 피드백(v1.5.9)에
        따라, 이 고리를 드래그하면 스냅 없이 부드럽게(라이브로) 회전한다."""
        outer = self._ring_outer_radius
        inner = self._ring_inner_radius
        if outer <= inner:
            return
        ring_color = QColor(150, 200, 255, 130) if self._ring_dragging else QColor(150, 165, 185, 90)
        pen = QPen(ring_color)
        # v1.6.0: 고리가 더 두껍고 잘 보이도록 폭 계수를 키운다(0.22 -> 0.36).
        pen.setWidthF(max(1.5, (outer - inner) * 0.36))
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        mid = (inner + outer) / 2.0
        painter.drawEllipse(QPointF(cx, cy), mid, mid)
        # "십자로" — 상/하/좌/우 4곳에 짧은 눈금을 그려 고리를 잡는 위치임을 암시한다.
        tick_pen = QPen(QColor(210, 225, 245, 200) if self._ring_dragging else QColor(170, 180, 195, 150))
        # v1.6.0: 눈금 두께도 고리와 같은 비율로 키운다(0.14 -> 0.22).
        tick_pen.setWidthF(max(1.2, (outer - inner) * 0.22))
        painter.setPen(tick_pen)
        for angle_deg in (0.0, 90.0, 180.0, 270.0):
            angle = radians(angle_deg)
            dx, dy = sin(angle), -cos(angle)
            painter.drawLine(
                QPointF(cx + dx * inner, cy + dy * inner),
                QPointF(cx + dx * outer, cy + dy * outer),
            )

    def _ring_hit(self, pos):
        """pos(위젯 로컬 좌표)가 드래그 고리 띠 안에 있으면 True."""
        if self._ring_outer_radius <= self._ring_inner_radius:
            return False
        dx = pos.x() - self.width() / 2.0
        dy = pos.y() - self.height() / 2.0
        dist = (dx * dx + dy * dy) ** 0.5
        return self._ring_inner_radius <= dist <= self._ring_outer_radius

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            super().mousePressEvent(event)
            return
        point = QPointF(event.pos())
        # Iterate nearest-painted-first (reverse of paint order) so an overlapping
        # click resolves to whatever's visually on top.
        for polygon, elevation_target, azimuth_target in reversed(self._face_polygons):
            if polygon.containsPoint(point, Qt.OddEvenFill):
                self.face_clicked.emit(elevation_target, azimuth_target)
                return
        # 큐브 면 바깥, 고리 띠 안을 눌렀으면 스냅 대신 드래그 회전을 시작한다.
        if self._ring_hit(point):
            self._ring_dragging = True
            self._ring_last_pos = point
            self.update()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if not self._ring_dragging:
            super().mouseMoveEvent(event)
            return
        point = QPointF(event.pos())
        diff = point - self._ring_last_pos
        self._ring_last_pos = point
        sensitivity = getattr(self._gl_view, "navigation_sensitivity", 1.0)
        # pyqtgraph GLViewWidget.orbit()과 같은 부호 규약(수평 드래그 반대 방향
        # = azimuth, 수직 드래그 = elevation)을 써서 메인 뷰포트를 직접 드래그할
        # 때와 같은 방향감으로 움직인다.
        self._gl_view.orbit(-diff.x() * sensitivity, diff.y() * sensitivity)
        # orbit()은 opts만 바꾸고 camera_changed는 쏘지 않으므로, 돋보기 등
        # 카메라 변경에 반응하는 다른 오버레이도 함께 갱신되도록 직접 emit한다.
        camera_changed = getattr(self._gl_view, "camera_changed", None)
        if camera_changed is not None:
            camera_changed.emit()

    def mouseReleaseEvent(self, event):
        if self._ring_dragging and event.button() == Qt.LeftButton:
            self._ring_dragging = False
            self.update()
            return
        super().mouseReleaseEvent(event)


class ZoomCenterMarker(QWidget):
    """v2.3.4: 줌 중심 표시 — 노란 십자 + 원(어두운 테두리로 밝은 소재 위에서도 보인다).
    마우스 입력은 아래 3D 화면으로 그대로 흘려보낸다."""

    SIZE = 30

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(self.SIZE, self.SIZE)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        c = self.SIZE / 2.0
        arm = self.SIZE / 2.0 - 2.0
        radius = self.SIZE / 4.0
        for color, width in ((QColor(20, 24, 30, 200), 4.0), (QColor(255, 214, 64), 2.0)):
            pen = QPen(color)
            pen.setWidthF(width)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawLine(QPointF(c - arm, c), QPointF(c - radius + 2, c))
            painter.drawLine(QPointF(c + radius - 2, c), QPointF(c + arm, c))
            painter.drawLine(QPointF(c, c - arm), QPointF(c, c - radius + 2))
            painter.drawLine(QPointF(c, c + radius - 2), QPointF(c, c + arm))
            painter.drawEllipse(QPointF(c, c), radius, radius)
        painter.end()


class ProjectionOverlayWidget(QWidget):
    """ISO/XY/XZ/YZ 투영 전환 버튼을 3D 화면 왼쪽 위에 얹는 오버레이.

    v1.6.2 요청: 기존에 뷰어 상단에 별도 행(view_bar)을 차지하던 "투영"
    라벨/버튼들을 3D 화면 안쪽으로 옮기고, 배경을 투명하게 해서 뒤에 그려진
    공구 경로가 버튼 사이로 그대로 비치게 한다.
    """

    projection_clicked = pyqtSignal(str)
    # v1.6.5: 선반 전용 "드래그줌" 토글 버튼의 체크 상태가 바뀔 때(사용자
    # 클릭이든, 드래그 확정 후 자동 해제든) 쏜다.
    drag_zoom_toggled = pyqtSignal(bool)
    # v2.4.1: [위치 찍기] 버튼(투영 ISO 앞) 토글.
    pick_toggled = pyqtSignal(bool)
    # v2.4.6: [가공형상즉시보기] 버튼(투영 버튼 옆) 토글.
    shape_toggled = pyqtSignal(bool)
    # v3.0.1: 선반 [단면 3/4] 버튼 — 누를 때마다 3/4 → 1/2 → 원통(안드로이드와 같다).
    section_changed = pyqtSignal(str)
    # v2.5.9: [테이블 회전] 버튼 토글(5축 재생 중 공구 고정·테이블 회전 표시).
    table_toggled = pyqtSignal(bool)
    # v2.6.0: [>>] 접이식 옵션 줄 — 펼침/접힘, 지난 경로 숨김 켜기/끄기, 표시 블록 수.
    more_toggled = pyqtSignal(bool)
    trail_toggled = pyqtSignal(bool)
    trail_blocks_changed = pyqtSignal(int)
    rotary_speed_changed = pyqtSignal(int)      # v2.6.7: 회전축(A·B·C) 속도 °/초

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TranslucentBackground)
        # 버튼 자체만 옅게 보이는 배경을 주고, 위젯 전체(라벨 주변 여백)는
        # 완전히 투명하게 둬 공구 경로를 가리지 않는다.
        # v2.4.2: 버튼 크기를 이전의 2.5배로 키우고, 눌린(활성) 버튼은 파란색으로 보인다.
        self.setStyleSheet(
            "ProjectionOverlayWidget { background: transparent; }"
            " QLabel { background: transparent; color: white; font-size: 12px; }"
            " QPushButton { color: white; background-color: rgba(44, 46, 51, 90);"
            " border: 1px solid rgba(228, 229, 231, 82); border-radius: 5px;"
            " padding: 3px 7px; font-size: 12px; }"
            " QPushButton:hover { background-color: rgba(255, 255, 255, 65); }"
            " QPushButton:checked { background-color: #3a78c2; border-color: #3a78c2; color: white; }"
            " QToolButton { color: white; background-color: rgba(44, 46, 51, 90);"
            " border: 1px solid rgba(228, 229, 231, 82); border-radius: 5px;"
            " padding: 3px 7px; font-size: 12px; }"
            " QToolButton:hover { background-color: rgba(255, 255, 255, 65); }"
            " QToolButton::menu-indicator { image: none; }"
            " QWidget#moreRow { background-color: rgba(22, 24, 28, 200);"
            " border: 1px solid rgba(228, 229, 231, 46); border-radius: 10px; }"
            " QLabel#optionsSection { color: rgba(255, 255, 255, 130); font-size: 11px; padding-top: 4px; }"
            " QCheckBox { color: white; font-size: 12px; spacing: 8px; background: transparent; }"
            " QLineEdit { color: white; background-color: rgba(0, 0, 0, 90);"
            " border: 1px solid rgba(228, 229, 231, 82); border-radius: 4px; padding: 2px 6px; }"
            " QLineEdit:disabled { color: rgba(255, 255, 255, 90); }"
            # v2.6.3: 옵션 창 안 글자 크기·버튼 높이를 한 가지로 맞춘다(앱 글꼴 배율과 섞여 겹쳐 보였다).
            " QWidget#moreRow QPushButton { padding: 6px 12px; min-height: 16px; }"
            " QWidget#moreRow QCheckBox, QWidget#moreRow QLineEdit, QWidget#moreRow QPushButton { font-size: 12px; }"
            " QWidget#moreRow QCheckBox { min-height: 24px; }"
            # v2.4.3: 버튼은 모두 본래 크기(위치 찍기 포함). 눌린 버튼만 파랗게.
            # v2.6.4: 켜짐 색은 강조색 하나(가공형상즉시보기도 초록 대신 같은 파랑).
            " QPushButton#shapeButton:checked { background-color: #3a78c2; border-color: #3a78c2; }"
            " QCheckBox::indicator { width: 16px; height: 16px; border-radius: 4px;"
            " border: 1.5px solid #8a8e95; background: transparent; }"
            " QCheckBox::indicator:checked { border-color: #3a78c2; background: #3a78c2; image: url(%s); }"
            " QCheckBox::indicator:disabled { border-color: rgba(228, 229, 231, 46); }"
            % ui_icons.check_mark_png("#ffffff")
        )
        # v2.6.0: 첫 줄(투영 버튼들) 아래에 [>>]로 여닫는 옵션 줄을 둔다.
        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 4, 6, 4)
        outer.setSpacing(8)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        # v1.6.3: 버튼끼리 너무 붙어 있다는 피드백으로 간격을 4 -> 10px로
        # 넓힌다. "투영" 라벨과 첫 버튼 사이에는 조금 더 띄운다.
        row.setSpacing(10)
        outer.addLayout(row, 0)
        outer.setAlignment(row, Qt.AlignLeft)
        self._outer = outer
        self.pick_button = QPushButton("위치 찍기")
        self.pick_button.setIcon(ui_icons.icon("pin", "#e4e5e7", 14))
        self.pick_button.setIconSize(QSize(14, 14))
        self.pick_button.setObjectName("pickButton")
        self.pick_button.setCheckable(True)
        self.pick_button.setFocusPolicy(Qt.NoFocus)
        self.pick_button.setToolTip("위치 찍기 — 켠 뒤 경로를 클릭하면 그 프로그램 줄로 이동 (Esc 끝)")
        self.pick_button.toggled.connect(self.pick_toggled.emit)
        row.addWidget(self.pick_button)
        label = QLabel("투영")
        row.addWidget(label)
        row.addSpacing(4)
        self._row = row
        # 라벨 + 여백 2칸은 고정이고, 그 뒤 버튼만 모드에 따라 갈아 끼운다.
        self._fixed_item_count = row.count()
        self._lathe_mode = False
        self.drag_zoom_button = None
        self.section_button = None
        self._section_mode = '3q'
        self._view_group = QButtonGroup(self)
        self._view_buttons = {}
        self.shape_button = QPushButton("가공형상즉시보기")
        self.shape_button.setObjectName("shapeButton")
        self.shape_button.setCheckable(True)
        self.shape_button.setFocusPolicy(Qt.NoFocus)
        self.shape_button.setToolTip("소재를 깎은 가공 형상을 바로 계산해서 보기 (진행률 %는 화면 가운데)")
        self.shape_button.toggled.connect(self.shape_toggled.emit)
        # v2.5.9: 5축(A·B·C 회전) 재생 중에 공구는 고정하고 테이블이 도는 것처럼 보이게 하는 토글. 기본 켜짐.
        self.table_button = QPushButton("테이블 회전")
        self.table_button.setObjectName("tableButton")
        self.table_button.setCheckable(True)
        self.table_button.setChecked(True)
        self.table_button.setFocusPolicy(Qt.NoFocus)
        self.table_button.setToolTip("5축 재생 중 공구는 고정하고 테이블·소재가 A/B/C 회전축 값만큼 돌게 보기")
        self.table_button.toggled.connect(self.table_toggled.emit)
        self.table_button.toggled.connect(lambda _checked: self._update_more_text())

        # v2.6.2: [« 옵션] — 큐브 아래 오른쪽 가장자리에서 왼쪽으로 열리는 별도 창.
        # 테이블 회전 · 정지 옵션(풀어서) · 지난 경로 숨김 · 가공형상 즉시 보기를 모두 나열한다.
        self.dock = QWidget(parent)
        self.dock.setObjectName("optionsDock")
        self.dock.setAttribute(Qt.WA_TranslucentBackground)
        self.dock.setStyleSheet(self.styleSheet())
        dock_layout = QVBoxLayout(self.dock)
        dock_layout.setContentsMargins(0, 0, 0, 0)
        dock_layout.setSpacing(8)
        self._dock_layout = dock_layout
        self.more_button = QPushButton("옵션 열기")
        self.more_button.setObjectName("moreButton")
        self.more_button.setCheckable(True)
        self.more_button.setFocusPolicy(Qt.NoFocus)
        self.more_button.setToolTip("옵션 창 열기 / 닫기 — 테이블 회전 · 정지 옵션 · 지난 경로 숨김 · 가공형상 즉시 보기")
        self.more_button.toggled.connect(self._on_more_toggled)
        dock_layout.addWidget(self.more_button, 0, Qt.AlignRight)
        self.more_row = QWidget()
        self.more_row.setObjectName("moreRow")
        self.more_row.setAttribute(Qt.WA_StyledBackground, True)
        self._more_layout = QVBoxLayout(self.more_row)
        self._more_layout.setContentsMargins(12, 12, 12, 12)
        self._more_layout.setSpacing(8)

        def section(title):
            label = QLabel(title)
            label.setObjectName("optionsSection")
            self._more_layout.addWidget(label)

        section("뷰")
        self._more_layout.addWidget(self.table_button)
        self._more_layout.addWidget(self.shape_button)
        section("재생 정지")
        self._stop_section_index = self._more_layout.count()
        section("회전축 속도 (A·B·C, G0)")
        rotary_row = QHBoxLayout()
        rotary_row.setSpacing(8)
        self.rotary_minus = QPushButton("−")
        self.rotary_plus = QPushButton("+")
        self.rotary_label = QLabel("%d °/초" % ROTARY_SPEED_DEFAULT)
        self.rotary_label.setMinimumWidth(64)
        self.rotary_label.setAlignment(Qt.AlignCenter)
        self.rotary_label.setToolTip("A·B·C 회전축 인덱스 속도 — G0 이동에만 적용, G43.4 동시 5축은 재생을 따름")
        for step_button, delta in ((self.rotary_minus, -ROTARY_SPEED_STEP), (self.rotary_plus, ROTARY_SPEED_STEP)):
            step_button.setFocusPolicy(Qt.NoFocus)
            step_button.setFixedWidth(32)
            step_button.setToolTip("회전축 속도 %+d °/초" % delta)
            step_button.clicked.connect(lambda _checked=False, d=delta: self._step_rotary_speed(d))
        rotary_row.addWidget(self.rotary_minus)
        rotary_row.addWidget(self.rotary_label, 1)
        rotary_row.addWidget(self.rotary_plus)
        self._more_layout.addLayout(rotary_row)
        self._rotary_speed = ROTARY_SPEED_DEFAULT
        section("지난 경로")
        self.trail_button = QPushButton("지난 경로 숨김")
        self.trail_button.setCheckable(True)
        self.trail_button.setFocusPolicy(Qt.NoFocus)
        self.trail_button.setToolTip("켜면 재생 중 지금 줄 기준 앞쪽 N블록만 보입니다 (블록 수는 − + 또는 설정 창)")
        self.trail_button.toggled.connect(self._on_trail_button_toggled)
        self._more_layout.addWidget(self.trail_button)
        step_row = QHBoxLayout()
        step_row.setSpacing(8)
        self.trail_minus = QPushButton("−")
        self.trail_plus = QPushButton("+")
        self.trail_label = QLabel("%d 블록" % TRAIL_BLOCKS_DEFAULT)
        self.trail_label.setMinimumWidth(64)
        self.trail_label.setAlignment(Qt.AlignCenter)
        for step_button, delta in ((self.trail_minus, -TRAIL_BLOCKS_STEP), (self.trail_plus, TRAIL_BLOCKS_STEP)):
            step_button.setFocusPolicy(Qt.NoFocus)
            step_button.setFixedWidth(32)
            step_button.setToolTip("표시 블록 수 %+d" % delta)
            step_button.clicked.connect(lambda _checked=False, d=delta: self._step_trail_blocks(d))
        step_row.addWidget(self.trail_minus)
        step_row.addWidget(self.trail_label, 1)
        step_row.addWidget(self.trail_plus)
        self._more_layout.addLayout(step_row)
        self._trail_blocks = TRAIL_BLOCKS_DEFAULT
        self._trail_on = False
        self._stop_widgets = []
        self.shape_button.toggled.connect(lambda _checked: self._update_more_text())
        self.more_row.setVisible(False)
        dock_layout.addWidget(self.more_row, 0, Qt.AlignRight)
        self._set_trail_enabled_look()
        self._update_more_text()
        self._rebuild_buttons(self.MILL_BUTTONS)

    # 밀링과 선반은 축 개념 자체가 달라 투영 버튼 구성을 다르게 쓴다(v1.6.4).
    # 선반은 XY/XZ/YZ가 의미가 없으므로 ISO(축이 바뀐 상태)와 선반 평면 뷰만 둔다.
    MILL_BUTTONS = (("ISO", "ISO"), ("XY", "XY"), ("XZ", "XZ"), ("YZ", "YZ"))
    # v1.7.1: "XC" 버튼 추가 — 극좌표(G12.1) 형상은 월드 Y(=C)×월드 Z(=X
    # 반경) 평면에 그려지는데(LATHE_MODE_GUIDELINES.md §4-1 하위 G12.1 절),
    # 기존 "선반"(월드 XZ 정면) 뷰는 그 평면이 화면 깊이라 선으로 눌려
    # 보였다. 주축 방향에서 보는 이 뷰를 추가해 형상을 그대로 보여준다
    # (사용자 확정, 2026-09-06). 기존 "선반" 뷰/계산은 변경 없음.
    SECTION_LABELS = {'3q': '단면 3/4', 'half': '단면 1/2', 'full': '원통'}
    LATHE_BUTTONS = (("ISO", "ISO"), ("선반", "LATHE"), ("XC", "LATHE_XC"))

    def set_projection_checked(self, view_type):
        """현재 투영 뷰 버튼을 파란색(활성)으로. None이면 모두 해제."""
        self._view_group.setExclusive(False)
        for key, button in self._view_buttons.items():
            button.setChecked(key == view_type)
        self._view_group.setExclusive(True)

    def set_table_checked(self, checked):
        if self.table_button.isChecked() != bool(checked):
            with QSignalBlocker(self.table_button):
                self.table_button.setChecked(bool(checked))
        self._update_more_text()

    # ---- v2.6.0: [>>] 접이식 옵션 줄 ----
    def _on_more_toggled(self, expanded):
        self.more_row.setVisible(bool(expanded))
        self._update_more_text()
        self._fit_to_contents()
        # v2.6.3: 화면 배율이 큰 PC에서는 글꼴·스타일이 늦게 잡혀 첫 계산이 작게 나온다 — 한 번 더 맞춘다.
        QTimer.singleShot(0, self._fit_to_contents)
        self.more_toggled.emit(bool(expanded))

    def _fit_dock(self):
        """v2.6.3: 옵션 창을 내용이 필요한 크기 그대로 둔다(작게 눌리면 글자가 겹친다)."""
        for widget in self.dock.findChildren(QWidget):
            widget.ensurePolished()
        self._more_layout.invalidate()
        self._dock_layout.invalidate()
        QApplication.sendPostedEvents(self.more_row, QEvent.LayoutRequest)
        QApplication.sendPostedEvents(self.dock, QEvent.LayoutRequest)
        self._more_layout.activate()
        self._dock_layout.activate()
        self.dock.resize(self.dock.sizeHint().expandedTo(self.dock.minimumSizeHint()))

    def set_more_expanded(self, expanded):
        if self.more_button.isChecked() != bool(expanded):
            self.more_button.setChecked(bool(expanded))

    def _active_option_count(self):
        count = 0
        if self.table_button.isChecked() and not self._lathe_mode:
            count += 1
        if self._trail_on:
            count += 1
        if self.shape_button.isChecked():
            count += 1
        count += sum(1 for widget in self._stop_widgets if widget.isChecked())
        return count

    def _update_more_text(self):
        """접혀 있는 동안은 켜진 옵션 수를 >> 옆에 보인다."""
        if not hasattr(self, "more_button"):
            return
        count = self._active_option_count()
        suffix = "  %d" % count if (count and not self.more_button.isChecked()) else ""
        self.more_button.setText(("옵션 닫기" if self.more_button.isChecked() else "옵션 열기") + suffix)

    def set_stop_widgets(self, text_check, text_input, m00_check, m01_check, live_check):
        """앱이 만든 정지 옵션 위젯을 옵션 창의 [재생 정지] 구역에 풀어서 늘어놓는다(v2.6.2)."""
        layout = self._more_layout
        index = self._stop_section_index
        text_row = QHBoxLayout()
        text_row.setSpacing(8)
        text_row.addWidget(text_check)
        text_row.addWidget(text_input, 1)
        layout.insertLayout(index, text_row)
        for offset, widget in enumerate((m00_check, m01_check, live_check), start=1):
            layout.insertWidget(index + offset, widget)
        self._stop_widgets = [text_check, m00_check, m01_check, live_check]
        for widget in self._stop_widgets:
            widget.toggled.connect(lambda _checked: self._update_more_text())
        self._update_more_text()
        self._fit_to_contents()

    def _set_trail_enabled_look(self):
        for widget in (self.trail_minus, self.trail_plus, self.trail_label):
            widget.setEnabled(self._trail_on)

    def set_trail_state(self, on, blocks):
        """뷰어의 지난 경로 숨김 상태를 버튼에 맞춘다(신호는 내보내지 않는다)."""
        self._trail_on = bool(on)
        self._trail_blocks = int(blocks)
        with QSignalBlocker(self.trail_button):
            self.trail_button.setChecked(self._trail_on)
        self.trail_label.setText("%d 블록" % self._trail_blocks)
        self._set_trail_enabled_look()
        self._update_more_text()

    def _on_trail_button_toggled(self, checked):
        self._trail_on = bool(checked)
        self._set_trail_enabled_look()
        self._update_more_text()
        self.trail_toggled.emit(bool(checked))

    def _step_trail_blocks(self, delta):
        blocks = max(TRAIL_BLOCKS_MIN, min(TRAIL_BLOCKS_MAX, self._trail_blocks + int(delta)))
        if blocks != self._trail_blocks:
            self._trail_blocks = blocks
            self.trail_label.setText("%d 블록" % blocks)
            self.trail_blocks_changed.emit(blocks)

    def set_rotary_speed(self, speed):
        """뷰어의 회전축 속도를 라벨에 맞춘다(신호는 내보내지 않는다)."""
        self._rotary_speed = int(speed)
        self.rotary_label.setText("%d °/초" % self._rotary_speed)

    def _step_rotary_speed(self, delta):
        speed = max(ROTARY_SPEED_MIN, min(ROTARY_SPEED_MAX, self._rotary_speed + int(delta)))
        if speed != self._rotary_speed:
            self._rotary_speed = speed
            self.rotary_label.setText("%d °/초" % speed)
            self.rotary_speed_changed.emit(speed)

    def set_shape_checked(self, checked):
        if self.shape_button.isChecked() != bool(checked):
            blocker = QSignalBlocker(self.shape_button)
            self.shape_button.setChecked(bool(checked))
            del blocker

    def _rebuild_buttons(self, buttons):
        for old in list(self._view_buttons.values()):
            self._view_group.removeButton(old)
        self._view_buttons = {}
        row = self._row
        while row.count() > self._fixed_item_count:
            item = row.takeAt(self._fixed_item_count)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        for text, view_type in buttons:
            button = QPushButton(text)
            if view_type == "ISO":
                button.setIcon(iso_icon("#e4e5e7"))
            elif view_type == "LATHE":
                button.setIcon(plane_icon("ZX"))
            elif view_type == "LATHE_XC":
                button.setIcon(plane_icon("CX"))
            else:
                button.setIcon(plane_icon(view_type))
            button.setIconSize(QSize(14, 14))
            button.setCheckable(True)
            self._view_group.addButton(button)
            self._view_buttons[view_type] = button
            # 방향키로 프로그램 커서를 옮기는 도중 이 버튼이 포커스를 가져가면
            # 다음 방향키가 커서 대신 버튼 포커스 이동에 쓰이므로 항상 막아둔다.
            button.setFocusPolicy(Qt.NoFocus)
            button.clicked.connect(lambda _checked=False, value=view_type: self._on_view_clicked(value))
            # 스타일시트(폰트/패딩)가 적용되기 전에는 버튼의 sizeHint가 거의
            # 0이라, 지금 바로 크기를 재면 오버레이가 찌그러진다. 새 버튼을
            # 즉시 polish 해서 제대로 된 hint를 갖게 한다.
            button.ensurePolished()
            row.addWidget(button)
            # 이미 화면에 떠 있는 오버레이에 나중에 끼워 넣는 위젯은 숨김
            # 상태로 들어와, 그대로 두면 레이아웃 크기 계산에서 아예 빠진다
            # (그래서 선반 전환 시 오버레이가 라벨 폭까지만 줄어들었다).
            if self.isVisible():
                button.show()
        self.drag_zoom_button = None
        self.section_button = None
        if buttons is self.LATHE_BUTTONS:
            # v1.6.5: 선반 뷰 전용 — 드래그로 그린 사각형만큼 한 번에
            # 확대하는 토글 버튼(밀링에는 없음, 기존 오빗/휠줌 그대로).
            drag_zoom_button = QPushButton("드래그줌")
            drag_zoom_button.setIcon(ui_icons.icon("drag_zoom", "#e4e5e7", 14))
            drag_zoom_button.setIconSize(QSize(14, 14))
            drag_zoom_button.setCheckable(True)
            drag_zoom_button.setFocusPolicy(Qt.NoFocus)
            drag_zoom_button.toggled.connect(self.drag_zoom_toggled.emit)
            drag_zoom_button.ensurePolished()
            row.addWidget(drag_zoom_button)
            if self.isVisible():
                drag_zoom_button.show()
            self.drag_zoom_button = drag_zoom_button
            section_button = QPushButton(self.SECTION_LABELS[self._section_mode])
            section_button.setFocusPolicy(Qt.NoFocus)
            section_button.setToolTip("선반 가공 형상 단면: 3/4 → 1/2 → 원통(전체)")
            section_button.clicked.connect(self._on_section_clicked)
            section_button.ensurePolished()
            row.addWidget(section_button)
            if self.isVisible():
                section_button.show()
            self.section_button = section_button
        # v2.4.6: [가공형상즉시보기]는 투영 버튼들 맨 끝(옆)에 둔다.
        # v2.5.9: [테이블 회전]은 밀링(5축)에만 둔다 — 선반은 C축 회전 시뮬레이션을 따로 쓴다.
        # v2.6.0: [테이블 회전]은 [>>] 안의 옵션 줄로 옮겼다(선반에서는 숨김).
        self.table_button.setVisible(buttons is not self.LATHE_BUTTONS)
        self._update_more_text()
        self._fit_to_contents()

    def _fit_to_contents(self):
        """버튼 구성이 바뀐 뒤 오버레이 크기를 다시 잡는다.

        버튼을 갈아 끼운 직후에는 레이아웃이 들고 있는 sizeHint 캐시가 아직
        옛 구성 기준이라, 그대로 adjustSize()를 부르면 오버레이가 40x20으로
        찌그러져 버튼이 2px 폭으로 잘려 보인다(선반 전환 시 실제 앱에서 재현).
        캐시는 LayoutRequest 이벤트가 배달돼야 갱신되므로, 이벤트 루프를
        기다리지 않고 그 이벤트를 동기로 흘려보낸 뒤 크기를 잡는다."""
        self._row.invalidate()
        self._outer.invalidate()
        self.updateGeometry()
        QApplication.sendPostedEvents(self, QEvent.LayoutRequest)
        self._row.activate()
        self._outer.activate()
        self.adjustSize()
        self._fit_dock()
        gl_parent = self.parent()
        dock_reposition = getattr(gl_parent, "_reposition_overlay", None)
        if callable(dock_reposition):
            dock_reposition()
        # 크기가 바뀌었으니 부모(3D 화면) 안에서의 위치도 다시 잡아준다.
        parent = self.parent()
        reposition = getattr(parent, "_reposition_top_left", None)
        if callable(reposition):
            reposition()

    def set_lathe_mode(self, enabled):
        """선반 모드에서는 투영 버튼을 ISO/선반 2개로 바꾼다(v1.6.4)."""
        enabled = bool(enabled)
        if enabled == self._lathe_mode:
            return
        self._lathe_mode = enabled
        self._rebuild_buttons(self.LATHE_BUTTONS if enabled else self.MILL_BUTTONS)

    def button_labels(self):
        """현재 노출 중인 투영 버튼 텍스트(테스트/디버그용). 드래그줌
        토글과 단면 버튼은 투영 버튼이 아니므로 제외한다."""
        return [
            self._row.itemAt(index).widget().text()
            for index in range(self._fixed_item_count, self._row.count())
            if self._row.itemAt(index).widget() is not None
            and self._row.itemAt(index).widget() not in (self.drag_zoom_button, self.section_button)
        ]

    def _on_section_clicked(self):
        order = list(self.SECTION_LABELS)
        self.set_section_mode(order[(order.index(self._section_mode) + 1) % len(order)])
        self.section_changed.emit(self._section_mode)

    def set_section_mode(self, mode):
        """단면 버튼 글자를 지금 보기에 맞춘다(신호는 내지 않는다)."""
        if mode not in self.SECTION_LABELS or mode == self._section_mode:
            return
        self._section_mode = mode
        if self.section_button is not None:
            self.section_button.setText(self.SECTION_LABELS[mode])
            self._fit_to_contents()

    def _on_view_clicked(self, value):
        self.set_projection_checked(value)
        self.projection_clicked.emit(value)

    def set_pick_checked(self, checked):
        with QSignalBlocker(self.pick_button):
            self.pick_button.setChecked(bool(checked))

    def set_drag_zoom_checked(self, checked):
        """gl_view의 실제 drag_zoom_active 상태에 버튼 체크를 맞춘다(v1.6.5).
        버튼이 없는(밀링) 상태에서 호출돼도 안전하다."""
        if self.drag_zoom_button is not None:
            with QSignalBlocker(self.drag_zoom_button):
                self.drag_zoom_button.setChecked(bool(checked))


class CoordOverlayWidget(QWidget):
    """현재 좌표(X~C)를 3D 화면 왼쪽 위에 얹는 오버레이(v1.6.3).

    이전에는 QGroupBox("좌표")로 3D 화면 위 별도 행에 그려졌는데, 그 박스
    배경이 3D 화면을 가려 공구 경로가 안 보인다는 피드백으로 이 오버레이로
    바꾼다 — 박스 테두리/배경 없이 글자만 3D 화면 위에 떠 있다. 축 프리픽스
    글자(X:, Y: 등)는 항상 어두운 3D 캔버스 위에 떠 있으므로 테마와 무관하게
    흰색으로 고정한다 — 값 자체는 기존 축별 색상을 그대로 유지한다.
    """

    _AXIS_COLORS = {
        "X": "#FF3333", "Y": "#33AA33", "Z": "#4D68FF",
        "A": "#9A8500", "B": "#AA33AA", "C": "#229999",
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TranslucentBackground)
        # v2.6.4: 재생 정보 묶음의 첫 줄. 축 이름은 흐리게, 값은 한 가지 글자색 · 고정폭 숫자(축마다 다른 색 제거).
        self.setStyleSheet(
            "CoordOverlayWidget { background: transparent; }"
            " QLabel { background: transparent; color: #e4e5e7; font-family: Consolas; font-size: 10pt; }"
        )
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.value_labels = {}
        for index, axis in enumerate(("X", "Y", "Z", "A", "B", "C")):
            if index:
                row.addSpacing(12)
            axis_label = QLabel(axis)
            axis_label.setStyleSheet("color: #8a8e95;")
            row.addWidget(axis_label)
            value = QLabel("0.000")
            value.setStyleSheet("color: #e4e5e7;")
            self.value_labels[axis] = value
            row.addWidget(value)
        # v1.6.7: 좌표 끝에 "진행중인 시간 / 전체 시간"(v2.6.4: 오른쪽 끝, 옅게).
        row.addStretch(1)
        row.addSpacing(12)
        self.time_label = QLabel(TIME_OVERLAY_PLACEHOLDER)
        self.time_label.setStyleSheet("color: #a6aab1;")
        row.addWidget(self.time_label)
        # v2.5.9: 장비 설정과 다르게 계산했을 때(예: 3축 설정인데 G43.4 프로그램) 안내문을 붙인다.
        self.note_label = QLabel("")
        self.note_label.setStyleSheet(
            "font-family: '맑은 고딕'; font-size: 9pt; color: #F0B24A;"
        )
        self.note_label.setVisible(False)
        row.addWidget(self.note_label)
        self.adjustSize()

    def set_time_text(self, text):
        self.time_label.setText(text)
        self.adjustSize()

    def set_note_text(self, text):
        self.note_label.setText(text)
        self.note_label.setVisible(bool(text))
        self.adjustSize()


def ui_scale():
    """v2.6.4: 윈도우 화면 배율(논리 DPI / 96, 최소 1). 이 앱은 Qt 고해상도 배율을 켜지 않아 pt 글자만
    배율을 따르므로, 글자와 함께 놓이는 px 여백·폭은 이 값을 곱한다."""
    try:
        from PyQt5.QtGui import QGuiApplication
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            return max(1.0, float(screen.logicalDotsPerInch()) / 96.0)
    except Exception:
        pass
    return 1.0


def format_playback_speed(value):
    """v2.4.2: 배속 표기 — 초당 줄 수 그대로 '5000x'처럼 보인다."""
    return "%dx" % int(value)


class PlaybackBarWidget(QWidget):
    """PG 매칭 모드에서 프로그램을 자동으로 넘겨주는 재생 컨트롤 바.

    뷰어 하단 중앙(폭 = 뷰어 폭의 70%)에 반투명하게 떠 있다. 실제 재생 로직(타이머,
    커서 이동, M00/M01 정지)은 호스트 앱(NC_Tool_List.App)이 갖고 있고, 이 위젯은
    버튼/슬라이더 UI와 시그널만 담당한다.
    """

    play_clicked = pyqtSignal()
    pause_clicked = pyqtSignal()
    rewind_clicked = pyqtSignal()
    prev_tool_clicked = pyqtSignal()
    next_tool_clicked = pyqtSignal()
    speed_changed = pyqtSignal(int)

    # v2.6.4: 재생 정보 묶음(좌표 · 모달 정보 · 진행 막대 · 재생 버튼) — 3D 화면은 늘 어두워 테마와 무관한 다크 디자인.
    _HUD_TEXT = "#e4e5e7"
    _HUD_MUTED = "#8a8e95"
    _HUD_SOFT = "#a6aab1"
    _HUD_ACCENT = "#3a78c2"
    _HUD_CHANGED = "#8fc0ff"
    _MONO = "Consolas"
    modal_toggled = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_StyledBackground, True)
        # v1.6.1: 앱 전역 테마 스타일시트의 QWidget 배경 규칙이 자식에 번지지 않게, 이 바 안의 모든 위젯 색을 직접 정한다.
        # v2.6.4: 글자는 pt(윈도우 배율을 따라 앱 글자와 같은 크기), 여백·폭은 배율을 곱한 px.
        s = ui_scale()
        self._ui_scale = s
        px = lambda value: max(1, int(round(value * s)))
        self._px = px
        self.setStyleSheet(
            "QWidget { background: transparent; }"
            " QLabel { color: #e4e5e7; font-size: 10pt; }"
            " QLabel#muted { color: #8a8e95; font-size: 9pt; }"
            " QLabel#groupName { color: #8a8e95; font-size: 8pt; }"
            " QLabel#mono { font-family: Consolas; font-size: 10pt; color: #e4e5e7; }"
            " QLabel#peek { font-family: Consolas; font-size: 9pt; color: #c9ccd1; }"
            " QLabel#pct { font-family: Consolas; font-size: 9pt; color: #a6aab1; }"
            " QLabel#toolNow { font-family: Consolas; font-size: 9pt; color: #a6aab1; }"
            " QPushButton { color: #e4e5e7; background-color: rgba(228, 229, 231, 10);"
            " border: 1px solid rgba(228, 229, 231, 46); border-radius: %(r8)dpx;"
            " padding: 0px %(p12)dpx; min-height: %(h34)dpx; font-size: 10pt; }"
            " QPushButton:hover { background-color: rgba(228, 229, 231, 26); }"
            " QPushButton:disabled { color: rgba(228, 229, 231, 90); border-color: rgba(228, 229, 231, 26); }"
            " QPushButton#iconButton { padding: 0px; min-width: %(w40)dpx; max-width: %(w40)dpx; }"
            " QPushButton#playButton { padding: 0px; min-width: %(w56)dpx; max-width: %(w56)dpx;"
            " background-color: #e4e5e7; border-color: #e4e5e7; }"
            " QPushButton#playButton:hover { background-color: #ffffff; }"
            " QPushButton#playButton:disabled { background-color: rgba(228, 229, 231, 60); border-color: transparent; }"
            " QToolButton { color: #e4e5e7; background: transparent;"
            " border: 1px solid rgba(228, 229, 231, 46); border-radius: %(r6)dpx;"
            " padding: %(p2)dpx %(p8)dpx; font-family: Consolas; font-size: 9pt; }"
            " QToolButton:hover { background-color: rgba(228, 229, 231, 20); }"
            " QToolButton::menu-indicator { image: none; }"
            " QToolButton#modalToggle { border: none; color: #a6aab1; font-family: '맑은 고딕';"
            " padding: %(p2)dpx %(p6)dpx %(p2)dpx %(p2)dpx; }"
            " QToolButton#modalToggle:hover { color: #e4e5e7; }"
            " QProgressBar { background: #26282c; border: none; border-radius: %(r3)dpx; }"
            " QProgressBar::chunk { background: #3a78c2; border-radius: %(r3)dpx; }"
            " QMenu { background: #1a1b1e; color: #e4e5e7; border: 1px solid #2b2d31; font-family: Consolas; }"
            " QMenu::item { padding: %(p6)dpx %(p12)dpx; }"
            " QMenu::item:selected { background: #3a78c2; color: #ffffff; }"
            % {"r12": px(12), "r8": px(8), "r6": px(6), "r3": px(3), "p12": px(12), "p8": px(8),
               "p6": px(6), "p2": px(2), "h34": px(32), "w40": px(40), "w56": px(56)}
        )
        self._playing = False
        # v2.3.6: 바 위의 마우스·휠은 (꺼져 있을 때도) 아래 3D 화면으로 넘기지 않는다.
        self.setAttribute(Qt.WA_NoMousePropagation, True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(px(14), px(12), px(14), px(12))
        outer.setSpacing(px(8))
        self._outer = outer
        # 좌표 오버레이를 여기 첫 줄에 넣는다(set_coord_widget).
        self._coord_slot = QVBoxLayout()
        self._coord_slot.setContentsMargins(0, 0, 0, 0)
        outer.addLayout(self._coord_slot)

        # 모달 정보: [▸ 모달 정보] + 한 줄 요약, 펼치면 아래 표. 기본 접힘.
        toggle_row = QHBoxLayout()
        toggle_row.setSpacing(4)
        self.modal_toggle = QToolButton()
        self.modal_toggle.setObjectName("modalToggle")
        self.modal_toggle.setFocusPolicy(Qt.NoFocus)
        self.modal_toggle.setCheckable(True)
        self.modal_toggle.setToolTip("주축 · 이송 · 마지막으로 적용된 G코드(그룹별)와 M코드 보기 / 숨기기")
        self.modal_toggle.toggled.connect(self._on_modal_toggled)
        self.modal_peek = QLabel("")
        self.modal_peek.setObjectName("peek")
        toggle_row.addWidget(self.modal_toggle)
        toggle_row.addWidget(self.modal_peek)
        toggle_row.addStretch(1)
        outer.addLayout(toggle_row)
        self.modal_panel = QWidget()
        self.modal_panel.setObjectName("modalPanel")
        self.modal_panel.setAttribute(Qt.WA_StyledBackground, True)
        panel_layout = QHBoxLayout(self.modal_panel)
        panel_layout.setContentsMargins(0, px(10), 0, px(4))
        panel_layout.setSpacing(px(16))
        kv = QGridLayout()
        kv.setContentsMargins(0, 0, 0, 0)
        kv.setHorizontalSpacing(px(12))
        kv.setVerticalSpacing(px(6))
        self._kv_values = {}
        for row_index, (key, name) in enumerate((("S", "주축"), ("spindle", "회전"), ("F", "이송"), ("unit", "단위"))):
            name_label = QLabel(name)
            name_label.setObjectName("muted")
            value_label = QLabel("—")
            value_label.setObjectName("mono")
            value_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            kv.addWidget(name_label, row_index, 0)
            kv.addWidget(value_label, row_index, 1)
            self._kv_values[key] = value_label
        kv_box = QWidget()
        kv_box.setLayout(kv)
        kv_box.setFixedWidth(px(148))
        panel_layout.addWidget(kv_box, 0, Qt.AlignTop)
        right = QVBoxLayout()
        right.setSpacing(px(8))
        self._group_grid = QGridLayout()
        self._group_grid.setHorizontalSpacing(px(10))
        self._group_grid.setVerticalSpacing(px(6))
        right.addLayout(self._group_grid)
        self._m_label = QLabel("")
        self._m_label.setObjectName("muted")
        self._m_label.setTextFormat(Qt.RichText)
        right.addWidget(self._m_label)
        panel_layout.addLayout(right, 1)
        outer.addWidget(self.modal_panel)
        self._group_cells = {}
        self._group_lathe = None
        self._build_group_cells(False)
        self.modal_panel.setVisible(False)
        self._refresh_modal_toggle()

        speed_row = QHBoxLayout()
        speed_row.setSpacing(px(10))
        # v2.4.2: 배속은 재생바 앞의 드롭업(위로 펼침)에서 고르고, 바는 시뮬레이션 진행 상태를 보인다.
        self._speed_value = 1
        self._speed_cap = None
        self.speed_button = QToolButton()
        self.speed_button.setFocusPolicy(Qt.NoFocus)
        self.speed_button.clicked.connect(self._show_speed_menu)
        self.speed_menu = QMenu(self)
        self._speed_actions = {}
        for choice in PLAYBACK_SPEED_CHOICES:
            action = self.speed_menu.addAction(format_playback_speed(choice))
            action.setCheckable(True)
            action.triggered.connect(lambda _c=False, value=choice: self._on_speed_chosen(value))
            self._speed_actions[choice] = action
        speed_row.addWidget(self.speed_button)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 1000)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFocusPolicy(Qt.NoFocus)
        self.progress_bar.setFixedHeight(px(6))
        self.progress_bar.setToolTip("시뮬레이션 진행 상태")
        speed_row.addWidget(self.progress_bar, 1)
        self.progress_label = QLabel("0%")
        self.progress_label.setObjectName("pct")
        self.progress_label.setFixedWidth(px(44))
        self.progress_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        speed_row.addWidget(self.progress_label)
        self._refresh_speed_label()
        outer.addLayout(speed_row)

        # [이전 공구]  ⟮처음으로⟯ ⟮재생⟯ 지금 공구  [다음 공구]
        icon_size = QSize(px(16), px(16))
        button_row = QHBoxLayout()
        button_row.setSpacing(px(8))
        self.prev_tool_button = QPushButton("이전 공구")
        self.prev_tool_button.setIcon(skip_icon(self._HUD_SOFT, forward=False))
        self.prev_tool_button.setToolTip("이전 공구 (F6)")
        self.rewind_button = QPushButton()
        self.rewind_button.setObjectName("iconButton")
        self.rewind_button.setIcon(rewind_icon(self._HUD_SOFT))
        self.rewind_button.setToolTip("처음으로")
        self.play_pause_button = QPushButton()
        self.play_pause_button.setObjectName("playButton")
        self.play_pause_button.setIcon(play_icon("#11141a"))
        self.play_pause_button.setToolTip("재생 (F7)")
        self.next_tool_button = QPushButton("다음 공구")
        self.next_tool_button.setIcon(skip_icon(self._HUD_SOFT, forward=True))
        self.next_tool_button.setLayoutDirection(Qt.RightToLeft)      # 아이콘을 글자 오른쪽에
        self.next_tool_button.setToolTip("다음 공구 (F8)")
        self.tool_label = QLabel("")
        self.tool_label.setObjectName("toolNow")
        self.tool_label.setTextFormat(Qt.RichText)
        for button in (self.prev_tool_button, self.rewind_button, self.play_pause_button, self.next_tool_button):
            button.setFocusPolicy(Qt.NoFocus)
            button.setIconSize(icon_size)
        button_row.addWidget(self.prev_tool_button)
        button_row.addStretch(1)
        button_row.addWidget(self.rewind_button)
        button_row.addWidget(self.play_pause_button)
        button_row.addWidget(self.tool_label)
        button_row.addStretch(1)
        button_row.addWidget(self.next_tool_button)
        outer.addLayout(button_row)

        self.prev_tool_button.clicked.connect(self.prev_tool_clicked)
        self.next_tool_button.clicked.connect(self.next_tool_clicked)
        self.rewind_button.clicked.connect(self.rewind_clicked)
        self.play_pause_button.clicked.connect(self._on_play_pause_clicked)
        # v2.4.1: 속도 슬라이더는 PG 매칭이 꺼져 있어도 움직인다(미리 맞춰 둘 수 있게).
        # 재생·이동 버튼만 PG 매칭일 때 켠다.
        self.set_controls_enabled(False)

    def paintEvent(self, event):
        """v2.6.4: 묶음 판(반투명 흑연 + 얇은 선). 자식 위젯이라 스타일시트 배경이 그려지지 않아 직접 그린다."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        radius = self._px(12)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(QColor(228, 232, 240, 34), 1))
        painter.setBrush(QColor(20, 23, 29, 228))
        painter.drawRoundedRect(rect, radius, radius)
        if self.modal_panel.isVisible():
            y = self.modal_panel.geometry().top() + 0.5
            painter.setPen(QPen(QColor(228, 232, 240, 22), 1))
            painter.drawLine(QPointF(self.modal_panel.geometry().left(), y),
                             QPointF(self.modal_panel.geometry().right(), y))
        painter.end()

    # ---- v2.6.4: 좌표 · 모달 정보 · 지금 공구 ----
    def set_coord_widget(self, widget):
        """좌표 오버레이를 이 묶음의 첫 줄로 넣는다."""
        if widget is None or widget.parent() is self:
            return
        widget.setParent(self)
        self._coord_slot.addWidget(widget)
        widget.show()

    def _refresh_modal_toggle(self):
        expanded = self.modal_toggle.isChecked()
        self.modal_toggle.setText(("▾ " if expanded else "▸ ") + "모달 정보")
        self.modal_peek.setVisible(not expanded)

    def _on_modal_toggled(self, expanded):
        self.modal_panel.setVisible(bool(expanded))
        self._refresh_modal_toggle()
        self.modal_toggled.emit(bool(expanded))
        parent = self.parent()
        reposition = getattr(parent, "_reposition_bottom_bar", None)
        if callable(reposition):
            self.adjustSize()
            reposition()

    def set_modal_expanded(self, expanded):
        if self.modal_toggle.isChecked() != bool(expanded):
            self.modal_toggle.setChecked(bool(expanded))

    def _build_group_cells(self, lathe):
        if self._group_lathe == bool(lathe):
            return
        self._group_lathe = bool(lathe)
        while self._group_grid.count():
            item = self._group_grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self._group_cells = {}
        for index, (gid, name, _codes) in enumerate(nc_modal.group_table(lathe)):
            cell = QWidget()
            cell_layout = QVBoxLayout(cell)
            cell_layout.setContentsMargins(0, 0, 0, 0)
            cell_layout.setSpacing(0)
            title = QLabel("%s %s" % (gid, name))
            title.setObjectName("groupName")
            value = QLabel("—")
            value.setObjectName("mono")
            cell_layout.addWidget(title)
            cell_layout.addWidget(value)
            self._group_grid.addWidget(cell, index // 4, index % 4)
            self._group_cells[gid] = value

    def set_modal_state(self, state, changed, lathe):
        """모달 상태(nc_modal)를 표시한다. 이 줄에서 바뀐 값은 파랗게."""
        self._build_group_cells(lathe)
        changed = changed or frozenset()

        def paint(label, text, is_changed):
            label.setText(text or "—")
            color = self._HUD_CHANGED if is_changed else (self._HUD_TEXT if text else self._HUD_MUTED)
            label.setStyleSheet("color: %s;" % color)

        s_text = ("S" + state["S"]) if state["S"] else ""
        if lathe and state["groups"].get("02") == "G96" and s_text:
            s_text += " (주속)"
        paint(self._kv_values["S"], s_text, "S" in changed)
        paint(self._kv_values["spindle"], state["m"].get("spindle"), "m:spindle" in changed)
        paint(self._kv_values["F"], ("F" + state["F"]) if state["F"] else "", "F" in changed)
        paint(self._kv_values["unit"], nc_modal.feed_unit(state, lathe), False)
        for gid, label in self._group_cells.items():
            paint(label, state["groups"].get(gid), gid in changed)
        parts = []
        for key, name in nc_modal.M_CATEGORIES:
            code = state["m"].get(key)
            color = self._HUD_CHANGED if ("m:" + key) in changed else (self._HUD_TEXT if code else self._HUD_MUTED)
            parts.append('%s <span style="font-family:Consolas; font-size:10pt; color:%s">%s</span>'
                         % (name, color, code or "—"))
        self._m_label.setText("&nbsp;&nbsp;&nbsp;".join(parts))
        self.modal_peek.setText(nc_modal.summary_text(state, lathe))

    def set_tool_text(self, number, name, comments=()):
        """재생 버튼 옆 지금 공구 — 'T03 D6 B.EM' + 공정 머리말 주석 최대 2줄(v2.6.6)."""
        if not number:
            self.tool_label.setText("")
            return
        text = '%s <span style="color:#e4e5e7">%s</span>' % (number, name or "")
        for comment in list(comments or ())[:2]:
            text += ('<br><span style="color:#8fc99b;font-size:small">%s</span>'
                     % str(comment).replace("&", "&amp;").replace("<", "&lt;"))
        self.tool_label.setText(text)

    def set_controls_enabled(self, enabled):
        for button in (self.prev_tool_button, self.rewind_button,
                       self.play_pause_button, self.next_tool_button):
            button.setEnabled(bool(enabled))

    def _refresh_speed_label(self):
        """배속 버튼 글자. [실시간 형상] 상한이 걸려 있으면 실제로 도는 배속(상한)을 주황색으로
        보이고, 툴팁에 고른 배속과 상한을 함께 적는다."""
        value = self._speed_value
        cap = self._speed_cap
        if cap is not None and value > cap:
            self.speed_button.setText("%s ▲" % format_playback_speed(cap))
            self.speed_button.setStyleSheet("QToolButton { color: #ffb74d; }")
            self.speed_button.setToolTip(
                "실시간 형상: 최대 %s로 재생합니다 (고른 배속 %s)"
                % (format_playback_speed(cap), format_playback_speed(value)))
        else:
            self.speed_button.setText("%s ▲" % format_playback_speed(value))
            self.speed_button.setStyleSheet("")
            self.speed_button.setToolTip(
                "배속 선택" if cap is None else "배속 선택 (실시간 형상: 최대 %s)" % format_playback_speed(cap))
        for choice, action in self._speed_actions.items():
            action.setChecked(choice == value)

    def _show_speed_menu(self):
        menu = self.speed_menu
        menu.ensurePolished()
        height = menu.sizeHint().height()
        menu.popup(self.speed_button.mapToGlobal(QPoint(0, -height)))

    def _on_speed_chosen(self, value):
        self._speed_value = int(value)
        self._refresh_speed_label()
        self.speed_changed.emit(self._speed_value)

    def set_speed_cap(self, cap):
        self._speed_cap = None if cap is None else int(cap)
        self._refresh_speed_label()

    def set_progress(self, current, total):
        """시뮬레이션 진행(실행 순서 current / 전체 total) 표시."""
        if not total or total <= 1:
            ratio = 0.0
        else:
            ratio = max(0.0, min(1.0, float(current) / float(total - 1)))
        self.progress_bar.setValue(int(round(ratio * 1000)))
        self.progress_label.setText("%d%%" % int(round(ratio * 100)))

    def _on_play_pause_clicked(self):
        if self._playing:
            self.pause_clicked.emit()
        else:
            self.play_clicked.emit()

    def set_playing(self, playing):
        self._playing = bool(playing)
        self.play_pause_button.setIcon(pause_icon("#11141a") if self._playing else play_icon("#11141a"))
        self.play_pause_button.setToolTip("일시정지 (F7)" if self._playing else "재생 (F7)")

    def set_speed(self, value):
        self._speed_value = snap_playback_speed(value)
        self._refresh_speed_label()


# ------------------------------------------------------------------------ v1.9.2
# 형상 시뮬레이션 백그라운드 계산. 워커는 자기 소재 복사본(stock)만 건드리고,
# 끝나면 UI 스레드가 결과를 넘겨받는다(취소되면 복사본을 그냥 버린다).
class _SimBridge(QObject):
    """워커 스레드 -> UI 스레드 신호 중계(큐 연결)."""
    job_done = pyqtSignal(object)
    progress = pyqtSignal(int, int, int)      # 세대, 끝낸 선분 수, 전체 선분 수
    preview = pyqtSignal(object, object)      # v3.3.0: 작업, 아직 다 다듬지 않은 소재


class _SimJob:
    def __init__(self, generation, stock, seg, tools, start_idx, end_idx, snap_positions,
                 have_snapshots, to_seq, bridge):
        self.generation = generation
        self.stock = stock
        self.seg = seg
        self.tools = tools
        self.start_idx = start_idx
        self.end_idx = end_idx
        self.snap_positions = snap_positions
        self.have_snapshots = have_snapshots
        self.to_seq = to_seq
        self.bridge = bridge
        self.snapshots = {}
        self.completed = False
        self.error = None
        self.thread = None
        self._cancelled = False
        self._threaded = False

    def cancel(self):
        self._cancelled = True

    def start(self):
        self._threaded = True
        self.thread = threading.Thread(target=self._thread_main, daemon=True)
        self.thread.start()

    def _thread_main(self):
        self.run()
        try:
            self.bridge.job_done.emit(self)
        except RuntimeError:
            pass        # 앱이 이미 종료돼 신호 객체가 사라졌다 — 결과는 버려도 된다

    def run(self, use_numba=None):
        """[start_idx, end_idx) 선분을 순서대로 깎는다. 공정 시작 선분 앞에서는
        스냅샷을 남긴다(뒤로 이동할 때 거기서 다시 시작하기 위해)."""
        try:
            seg = self.seg
            total = self.end_idx - self.start_idx
            if (seg is not None and self._threaded and total >= nc_sim_mesh.REFINE_MIN_SEGMENTS
                    and hasattr(self.stock, 'coarse_clone')):
                self.completed = self._run_staged() and not self._cancelled
                return
            if seg is not None and total > 0:
                cuts = [int(p) for p in self.snap_positions
                        if self.start_idx <= p < self.end_idx]
                bounds = sorted(set([self.start_idx, self.end_idx] + cuts))
                snap_set = set(cuts)
                done_before = 0
                for a, b in zip(bounds[:-1], bounds[1:]):
                    if a in snap_set:
                        seq0 = int(seg['seq0'][a])
                        if seq0 not in self.have_snapshots and seq0 not in self.snapshots:
                            self.snapshots[seq0] = (self.stock.snapshot(),
                                                    len(self.stock.rapid_cut_warnings))

                    def progress(done, _total, offset=done_before):
                        if self._threaded:
                            try:
                                self.bridge.progress.emit(self.generation, offset + done, total)
                            except RuntimeError:
                                self._cancelled = True     # 신호 객체가 사라짐 — 그만 계산

                    extra = {}
                    if getattr(self.stock, 'is_voxel', False):
                        extra = self._axes(a, b)
                    elif getattr(self.stock, 'wants_axes', False) and 'axis0' in seg:
                        # v2.9.0 초고정밀 엔진: 경사면/5축 프로그램일 때만 공구 축을 넘긴다(3축은 +Z)
                        if bool(np.any(seg['tilt'][a:b])):
                            extra = self._axes(a, b)
                    elif getattr(self.stock, 'is_lathe', False):
                        extra = {'thread_pitch': seg['thread_pitch'][a:b],
                                 'thread_height': seg['thread_height'][a:b]}
                        if getattr(self.stock, 'is_turnmill', False):
                            extra.update(mill=seg['mill'][a:b], axes0=seg['axis0'][a:b],
                                         axes1=seg['axis1'][a:b])
                    finished = self.stock.cut_batch(
                        seg['p0'][a:b], seg['p1'][a:b], self.tools, seg['slot'][a:b],
                        seg['rapid'][a:b], seg['color'][a:b],
                        src_lines=seg['src'][a:b], seqs=seg['seq1'][a:b],
                        cancel=lambda: self._cancelled, progress=progress, use_numba=use_numba,
                        **extra,
                    )
                    if not finished:
                        return
                    done_before += b - a
            self.completed = not self._cancelled
        except Exception as exc:  # noqa: BLE001 - UI 스레드가 상태 줄에 보여준다
            self.error = '%s: %s' % (type(exc).__name__, exc)

    def _axes(self, a, b):
        return {'axes0': self.seg['axis0'][a:b], 'axes1': self.seg['axis1'][a:b]}

    def _run_staged(self):
        """v3.3.0 솔리드 긴 계산: 공구 R을 거칠게 나눈 형상을 먼저 만들어 보이고, 구역별로 고른 오차까지 바로잡는다.
        마지막 형상은 한 번에 깎은 것과 같다."""
        seg, fine = self.seg, self.stock
        cuts = sorted({int(p) for p in self.snap_positions if self.start_idx <= p < self.end_idx})
        bounds = sorted({self.start_idx, self.end_idx, *cuts})
        parts = [(a, b, self._axes(a, b) if bool(np.any(seg['tilt'][a:b])) else {}) for a, b in zip(bounds[:-1], bounds[1:])]
        zones = fine.zones()
        total = (self.end_idx - self.start_idx) * (len(zones) + 1)
        done = 0

        def cut(stock, only=None, before=None):
            nonlocal done
            for a, b, extra in parts:
                if before is not None:
                    before(a)
                ok = stock.cut_batch(
                    seg['p0'][a:b], seg['p1'][a:b], self.tools, seg['slot'][a:b], seg['rapid'][a:b], seg['color'][a:b],
                    src_lines=seg['src'][a:b], seqs=seg['seq1'][a:b], cancel=lambda: self._cancelled,
                    progress=lambda n, _t, base=done: self.bridge.progress.emit(self.generation, base + n, total),
                    only=only, **extra)
                if not ok:
                    return False
                done += b - a
            return True

        shown = fine.coarse_clone()
        if not cut(shown):
            return False
        self.bridge.preview.emit(self, shown.clone())
        old_warnings, snaps = list(fine.rapid_cut_warnings), {}
        for number, zone in enumerate(zones):
            def keep(a, zone=zone):
                if a in cuts:
                    seq0 = int(seg['seq0'][a])
                    if seq0 not in self.have_snapshots:
                        tiles, ids = snaps.setdefault(seq0, ([None] * len(fine.tiles), {}))
                        for idx in zone:
                            tiles[int(idx)] = fine.tiles[int(idx)]
                        ids.update(fine.id_color)
            if not cut(fine, zone, keep):
                return False
            if number < len(zones) - 1:
                shown.adopt_tiles(fine, zone)
                self.bridge.preview.emit(self, shown.clone())
        fresh = sorted(set(fine.rapid_cut_warnings[len(old_warnings):]), key=lambda w: -1 if w[1] is None else w[1])
        fine.rapid_cut_warnings = old_warnings + fresh
        for seq0, (tiles, ids) in snaps.items():
            count = len(old_warnings) + sum(1 for w in fresh if w[1] is not None and w[1] <= seq0)
            self.snapshots[seq0] = ((tiles, ids, 1), count)
        return True


class _SimAhead:
    """v3.4.0 미리 계산: 재생과 상관없이 솔리드를 프로그램 끝까지 뒤에서 깎아 두고, 도중 형상(표시점)을 남긴다.
    재생을 멈추면 뷰어가 그 자리 이하에서 가장 가까운 표시점부터 이어 깎으므로 멈춘 뒤에 할 일이 거의 없다."""
    BLOCK_SEC = 1.5             # 표시점 간격 — 그만둘 때 버리는 계산도 많아야 이만큼이다
    BLOCK_MIN, BLOCK_MAX = 32, 4096
    MARKS_MAX = 64

    def __init__(self, blank, seg, keys, tools):
        self.blank = blank.clone()
        self.blank.reset()
        self.seg, self.keys, self.tools = seg, keys, tools
        self.last = int(keys[-1])
        self.marks = {}             # 여기까지 깎은 seq -> (스냅샷, 급속 경고, 앞 표시점과 다른 조각의 바이트)
        self.gentle = False         # 재생 중 — CPU를 절반만 쓴다
        self.failed = False
        self._lock = threading.Lock()
        self._run = None            # 지금 도는 스레드의 표(바꾸면 그 스레드는 멈춘다)
        self._go = threading.Event()        # 화면 형상을 만드는 동안 꺼 둔다(파이썬 실행권을 다투지 않게)
        self._go.set()

    def best(self, seq):
        """seq 이하에서 가장 뒤 표시점 (seq, 스냅샷, 급속 경고). 없으면 None."""
        with self._lock:
            seqs = [s for s in self.marks if s <= seq]
            return None if not seqs else (max(seqs),) + self.marks[max(seqs)][:2]

    def done(self):
        return self.failed or self.last in self.marks

    def running(self):
        return self._run is not None

    def cancel(self):
        self._run = None

    def hold(self, on):
        """on이면 다음 이동부터 쉬고, 아니면 이어서 깎는다."""
        self._go.clear() if on else self._go.set()

    def _stopped(self, token):
        self._go.wait(10.0)
        return self._run is not token

    @staticmethod
    def _tiles(snap):
        return snap[0] if isinstance(snap[0], list) else snap[2] or []

    def put(self, seq, stock):
        """seq까지 깎은 소재를 표시점으로 남긴다."""
        snap = stock.snapshot()
        with self._lock:
            before = [s for s in self.marks if s < seq]
            known = {id(t) for t in self._tiles(self.marks[max(before)][0])} if before else set()
            size = 60 * sum(t.num_tri() for t in self._tiles(snap) if id(t) not in known)
            self.marks[seq] = (snap, list(stock.rapid_cut_warnings), size)
            limit = nc_sim.SIM_SNAPSHOT_MEMORY_MB * 1024 * 1024
            while len(self.marks) > 2 and (len(self.marks) > self.MARKS_MAX or sum(m[2] for m in self.marks.values()) > limit):
                order = sorted(self.marks)          # 양옆이 가장 가까운 것부터 버린다(맨 앞·맨 뒤는 남긴다)
                self.marks.pop(order[min(range(1, len(order) - 1), key=lambda i: order[i + 1] - order[i - 1])])

    def start(self):
        if self._run is not None or self.done():
            return
        self._run = token = object()
        threading.Thread(target=self._main, args=(token,), name='nc-sim-ahead', daemon=True).start()

    def _main(self, token):
        nc_sim_mesh.lower_thread_priority()
        try:
            self._cut(token)
        except Exception:  # noqa: BLE001 - 미리 계산은 없어도 된다. 같은 오류는 본 계산이 화면에 알린다
            self.failed = self.failed or self._run is token
        finally:
            if self._run is token:
                self._run = None

    def _cut(self, token):
        stock, seg = self.blank.clone(), self.seg
        stock._solids = {}
        stock.low_priority = True
        at = self.best(self.last)
        if at is not None:
            stock.restore(at[1])
            stock.rapid_cut_warnings = list(at[2])
        a = 0 if at is None else int(np.searchsorted(self.keys, at[0], side='right'))
        total, block = len(self.keys), 256
        while a < total and self._run is token:
            workers = max(1, (os.cpu_count() or 2) // 2) if self.gentle else None
            if workers != stock.max_workers:
                stock.max_workers, stock._pool = workers, None
            # 한 줄에서 나온 선분(원호)은 나누지 않는다
            b = int(np.searchsorted(self.keys, self.keys[min(a + block, total) - 1], side='right'))
            started = time.monotonic()
            if not stock.cut_batch(
                    seg['p0'][a:b], seg['p1'][a:b], self.tools, seg['slot'][a:b], seg['rapid'][a:b], seg['color'][a:b],
                    src_lines=seg['src'][a:b], seqs=seg['seq1'][a:b], cancel=lambda: self._stopped(token),
                    **_solid_cut_extra(stock, seg, a, b)):
                return
            spent = time.monotonic() - started
            block = int(np.clip(block * min(2.0, max(0.5, self.BLOCK_SEC / max(spent, 1e-3))), self.BLOCK_MIN, self.BLOCK_MAX))
            self.put(int(self.keys[b - 1]), stock)
            a = b


def _solid_cut_extra(stock, seg, a, b):
    """솔리드 소재의 cut_batch에 더 넘길 값: 경사면/5축은 공구 축, 선반은 나사·턴밀 값(3축은 없음)."""
    axes = {'axes0': seg['axis0'][a:b], 'axes1': seg['axis1'][a:b]} if 'axis0' in seg else {}
    if getattr(stock, 'is_lathe', False):
        extra = {'thread_pitch': seg['thread_pitch'][a:b], 'thread_height': seg['thread_height'][a:b]}
        if getattr(stock, 'is_turnmill', False):
            extra.update(axes, mill=seg['mill'][a:b])
        return extra
    return axes if bool(np.any(seg['tilt'][a:b])) else {}


# ------------------------------------------------------------------------ v2.7.1
# 해상도 목록은 엔진별 두 묶음이다(시안 승인 2026-11-21). 묶음 안에서 항목을 고르면 엔진도
# 같이 정해진다.
#   기본 엔진 · CPU  — 지금 쓰는 Z-map/복셀(셀 크기 mm). 저장 키는 예전과 같은 '자동', '0.05' ...
#   고해상도 엔진 · GPU — 소재 긴 변의 칸 수(2048/4096/8192). 저장 키는 'gpu:auto', 'gpu:4096' ...
# 고해상도 엔진(PLAN_gpu_sim_and_licensing.md 4장 G)은 아직 없어서 GPU 묶음은 흐리게 두고 고를 수 없다.
# v2.8.0: 고해상도 엔진(GpuZMapStock, nc_sim_gpu.py)이 들어와서, 이 PC가 쓸 수 있으면(OpenGL 3.3 이상 하드웨어
# 그래픽, 그래픽 안전 모드 아님) GPU 묶음이 열린다. 안드로이드는 src/ui/stockDialog.ts가 같은 약속이다.
def gpu_engine_available(safe_mode=False):
    """고해상도 엔진을 쓸 수 있는가. 안전 모드(그래픽 문제 회피)면 늘 False."""
    if safe_mode:
        return False
    try:
        return bool(nc_sim_gpu.gpu_usable())
    except Exception:  # noqa: BLE001 - 감지 실패는 "쓸 수 없음"
        return False


SIM_RES_CPU_KEYS = ('자동', '0.05', '0.1', '0.2', '0.5', '1.0')
SIM_RES_GPU_KEYS = ('gpu:auto', 'gpu:2048', 'gpu:4096', 'gpu:8192', 'gpu:max')
SIM_RES_GROUP_CPU = '기본 엔진 · CPU'
SIM_RES_GROUP_GPU = '고해상도 엔진 · GPU'
# v2.9.0 초고정밀 엔진(nc_sim_mesh.MeshStock): 격자 없이 솔리드 불리언(오픈소스 Manifold)으로 깎는다.
# 기존 두 엔진은 그대로 두고 묶음 하나를 더 붙인다. 저장 키는 'mesh:ultra'(0.005 mm)와 'mesh:0.01' 등(nc_sim_mesh.ENGINE_TOLS).
SIM_RES_MESH_KEYS = tuple(nc_sim_mesh.ENGINE_TOLS)
SIM_RES_GROUP_MESH = '초고정밀 엔진 · 솔리드'
# v3.0.0 선반 소재 창: 기본 엔진과 초고정밀(솔리드) 두 묶음. 선삭은 단면 계산이라 GPU 묶음이 없다.
LATHE_RES_CPU_KEYS = ('자동', '0.02', '0.05', '0.1', '0.2')
# v3.2.0(사용자 요청): 소재 창에는 솔리드 오차 다섯 가지만 보인다. 기본·고해상도 엔진은 지우지 않고 목록에서만 숨긴다 —
# 솔리드를 못 쓰거나 계산이 실패했을 때, 안드로이드에서 먼저 보여 주는 거친 형상에 계속 쓴다. True면 예전 묶음도 보인다.
SIM_RES_SHOW_ALL = False
LATHE_MESH_SLOW_MOVES = 3000          # 턴밀 이동이 이보다 많으면 초고정밀 계산이 오래 걸린다고 알린다


def mesh_engine_available():
    try:
        return bool(nc_sim_mesh.mesh_engine_available())
    except Exception:  # noqa: BLE001
        return False


def sim_resolution_label(key):
    """목록에 보이는 글자."""
    if key == '자동':
        return '자동'
    if key == 'gpu:auto':
        return '자동 (그래픽 메모리에 맞춤)'
    if key == 'gpu:max':
        return '최고 (CAM 수준 · 목표 0.01 mm)'
    if key in SIM_RES_MESH_KEYS:
        return '초고정밀 (솔리드 · 오차 %.3g mm)' % nc_sim_mesh.engine_tolerance(key)
    if key.startswith('gpu:'):
        return '%s 칸' % key[4:]
    return '%s mm' % key


def normalize_resolution_key(key, gpu_available=None):
    """저장돼 있던 값을 지금 쓸 수 있는 키로 바로잡는다. 모르는 값이거나 쓸 수 없는 엔진이면 '자동'."""
    if gpu_available is None:
        gpu_available = gpu_engine_available()
    key = str(key) if key is not None else '자동'
    if key in SIM_RES_CPU_KEYS:
        return key
    if key in SIM_RES_GPU_KEYS and gpu_available:
        return key
    if key in SIM_RES_MESH_KEYS and mesh_engine_available():
        return key
    return '자동'


def normalize_lathe_resolution_key(key):
    """선반 소재 창의 저장값을 지금 쓸 수 있는 키로 바로잡는다(예전 값 '자동', '0.05' 등은 그대로 읽는다)."""
    key = str(key) if key is not None else '자동'
    if key in LATHE_RES_CPU_KEYS or (key in SIM_RES_MESH_KEYS and mesh_engine_available()):
        return key
    return '자동'


def dialog_resolution_key(key):
    """v3.2.0: 소재 창 목록에 있는 키로 바로잡는다. 예전에 저장한 셀 크기(0.05/0.1/0.2)는 같은 숫자의 솔리드 오차로,
    그 밖의 값은 기본 오차(0.1 mm)로 연다. 솔리드 엔진을 못 쓰면 기본 엔진 '자동'."""
    if not mesh_engine_available():
        return '자동'
    key = str(key) if key is not None else ''
    if key in SIM_RES_MESH_KEYS:
        return key
    return 'mesh:' + key if 'mesh:' + key in SIM_RES_MESH_KEYS else nc_sim_mesh.DEFAULT_KEY


def fill_solid_resolution_combo(combo):
    """v3.2.0: 해상도 목록을 솔리드 오차만으로 채운다(머리글 없음). 솔리드를 못 쓰는 PC는 기본 엔진 '자동' 하나."""
    if not mesh_engine_available():
        combo.addItem(sim_resolution_label('자동'), '자동')
        combo.setToolTip('초고정밀(솔리드)을 쓸 수 없어 기본 엔진으로 계산합니다 — %s.' % nc_sim_mesh.unavailable_reason())
        return
    for key in SIM_RES_MESH_KEYS:
        combo.addItem('%.3g mm' % nc_sim_mesh.engine_tolerance(key), key)
    combo.setToolTip('초고정밀(솔리드)의 형상 오차입니다. 공구가 쓸고 간 입체를 소재에서 빼는 방식이라 벽·모서리가 정확합니다.\n'
                     '값이 클수록 빨리 끝납니다. 이동이 많은 프로그램은 계산이 수 분 걸릴 수 있습니다.')
    combo.setCurrentIndex(combo.findData(nc_sim_mesh.DEFAULT_KEY))


def table_hold_angles(entries, cut_seqs):
    """v3.2.0: 경사면(G68.2)·G43.4가 풀린 구간에서 테이블이 멈춰 있는 각도 — {seq: (종류, A, B, C)}.

    entries: [(seq, 회전 상태 또는 None, (종류, A, B, C) 실제 각도)] 실행 순서. G69는 좌표계만 취소하고 회전축은
    그대로 두므로, 다음 A/B/C 지령이나 다음 경사면까지 마지막 각도를 유지한다(예전에는 0°로 돌아갔다가 다시 돌았다).
    그 구간에서 기운 채로 깎는 프로그램은 형상 계산이 +Z 축으로 보므로 소재를 세워 둔다(유지하지 않는다)."""
    hold = {}
    run, keep, turned = {}, True, False
    for seq, rot, angles in list(entries) + [(None, True, None)]:
        if rot is not None:
            if keep:
                hold.update(run)
            run, keep, turned = {}, True, True
            continue
        tilted = any(abs(v) >= 0.05 for v in angles[1:])
        turned = turned or tilted
        if turned:
            run[seq] = angles
        if tilted and seq in cut_seqs:
            keep = False
    return hold


def resolution_choice(key):
    """키 → (엔진, 값). 엔진은 'cpu' | 'gpu'. cpu의 값은 셀 크기(mm, 자동이면 None),
    gpu의 값은 긴 변 칸 수(자동이면 None). v2.9.0: 'mesh:ultra' → ('mesh', 'ultra')."""
    if key.startswith('mesh:'):
        return 'mesh', key[5:]
    if key.startswith('gpu:'):
        tail = key[4:]
        if tail == 'max':
            return 'gpu', 'max'      # 소재 크기에 맞춰 목표 셀 0.01mm, 그래픽이 허용하는 가장 큰 격자
        return 'gpu', (None if tail == 'auto' else int(tail))
    if key == '자동':
        return 'cpu', None
    return 'cpu', float(key)


# ------------------------------------------------------------------------ v1.9.0
# 소재(STOCK) 설정 팝업 — 밀링 모드 전용. T/W/L 치수, 축 배정(T=Y, W=Z, L=X
# 처럼 서로 바꿀 수 있음), 기준 위치(중심/한쪽 끝/윗면), 추가 이동, 해상도를
# 정하고 [적용]으로 뷰어에 반영한다. [STL 내보내기]도 여기서 한다.
class StockDialog(QDialog):
    _DIM_KEYS = ('T', 'W', 'L')
    _AXES = ('X', 'Y', 'Z')
    _XY_REF_ITEMS = [('center', '중심'), ('neg', '-쪽 끝 = 0'), ('pos', '+쪽 끝 = 0')]
    _Z_REF_ITEMS = [('top', '윗면 = 0'), ('bottom', '바닥 = 0'), ('center', '중심')]
    _RESOLUTION_ITEMS = list(SIM_RES_CPU_KEYS)   # 예전 이름 유지(저장값 검사용)

    def __init__(self, viewer, parent=None):
        super().__init__(parent)
        self.viewer = viewer
        self.setWindowTitle('소재 설정')
        # v1.9.0: 아래에서 콤보를 채우는 동안(addItems 등)에도
        # currentIndexChanged가 곧바로 울리는데, 그 시점엔 ref_combos 등이
        # 아직 없어 _on_axis_changed가 죽는다 — 생성이 끝날 때까지 막아둔다.
        self._updating = True

        # v2.9.6: 왼쪽 = 소재, 오른쪽 = 충돌 검사·바이스. 아래 버튼 줄은 둘이 함께 쓴다.
        outer = QVBoxLayout(self)
        columns = QHBoxLayout()
        columns.setSpacing(24)
        outer.addLayout(columns)
        layout = QVBoxLayout()
        columns.addLayout(layout, 1)
        columns.addLayout(self._build_collision_column(), 1)
        # v2.4.6: 화면의 "소재 / 가공 시뮬레이션 표시" 체크는 없앴다. 가공 시뮬레이션 켜기/끄기는
        # 뷰어의 [가공형상즉시보기] 버튼이 맡고, [적용] 때 확인해서 전환한다(내부 상태로만 둔다).
        self.enable_check = QCheckBox()
        self.enable_check.setVisible(False)

        # v2.2.9: 프로그램 상단 주석 `(STOCK SIZE : T.. W.. L..)`에서 치수를 가져온다
        self._comment_dims = None        # 지금 프로그램의 주석 값 {'T','W','L'} 또는 None
        self._comment_seen = None        # 마지막으로 칸을 채운 주석 값(프로그램이 바뀌었는지 판단)
        self._from_comment = False       # 칸이 주석 값 그대로인가(True면 QSettings에 저장하지 않음)
        comment_bar = QHBoxLayout()
        self.comment_label = QLabel('')
        self.comment_label.setVisible(False)
        comment_bar.addWidget(self.comment_label)
        self.comment_reload_button = QPushButton('주석 값 다시 불러오기')
        self.comment_reload_button.setVisible(False)
        self.comment_reload_button.clicked.connect(self._reload_comment_dims)
        comment_bar.addWidget(self.comment_reload_button)
        comment_bar.addStretch()
        layout.addLayout(comment_bar)

        grid = QGridLayout()
        grid.addWidget(QLabel(''), 0, 0)
        grid.addWidget(QLabel('치수(mm)'), 0, 1)
        grid.addWidget(QLabel('축 배정'), 0, 2)
        grid.addWidget(QLabel('기준 위치'), 0, 3)
        grid.addWidget(QLabel('추가 이동(mm)'), 0, 4)

        self.dim_spins = {}
        self.axis_combos = {}
        for row, key in enumerate(self._DIM_KEYS, start=1):
            grid.addWidget(QLabel(key), row, 0)
            spin = QDoubleSpinBox()
            spin.setRange(0.1, 5000.0)
            spin.setDecimals(2)
            spin.setValue(100.0)
            grid.addWidget(spin, row, 1)
            self.dim_spins[key] = spin

            axis_combo = QComboBox()
            axis_combo.addItems(self._AXES)
            axis_combo.currentIndexChanged.connect(
                lambda _idx, k=key: self._on_axis_changed(k)
            )
            grid.addWidget(axis_combo, row, 2)
            self.axis_combos[key] = axis_combo
        default_axis = {'T': 'Z', 'W': 'Y', 'L': 'X'}
        for key, axis in default_axis.items():
            self.axis_combos[key].setCurrentText(axis)

        self.ref_combos = {}
        self.offset_spins = {}
        for row, axis in enumerate(self._AXES, start=len(self._DIM_KEYS) + 2):
            grid.addWidget(QLabel(axis + ' 기준'), row, 0)
            ref_combo = QComboBox()
            grid.addWidget(ref_combo, row, 1, 1, 2)
            self.ref_combos[axis] = ref_combo
            offset_spin = QDoubleSpinBox()
            offset_spin.setRange(-5000.0, 5000.0)
            offset_spin.setDecimals(2)
            grid.addWidget(QLabel('이동'), row, 3)
            grid.addWidget(offset_spin, row, 4)
            self.offset_spins[axis] = offset_spin
        layout.addLayout(grid)

        self._rebuild_ref_items()

        self.bounds_label = QLabel('')
        layout.addWidget(self.bounds_label)

        fit_bar = QHBoxLayout()
        self.fit_button = QPushButton('툴패스 범위에 맞추기')
        self.fit_button.clicked.connect(self._fit_to_toolpath)
        fit_bar.addWidget(self.fit_button)
        fit_bar.addWidget(QLabel('여유(mm)'))
        self.margin_spin = QDoubleSpinBox()
        self.margin_spin.setRange(0.0, 200.0)
        self.margin_spin.setValue(2.0)
        fit_bar.addWidget(self.margin_spin)
        fit_bar.addStretch()
        layout.addLayout(fit_bar)

        res_bar = QHBoxLayout()
        res_bar.addWidget(QLabel('해상도'))
        self.resolution_combo = QComboBox()
        self._fill_resolution_combo()
        res_bar.addWidget(self.resolution_combo)
        res_bar.addSpacing(12)
        self.quality_label = QLabel('품질')
        res_bar.addWidget(self.quality_label)
        self.quality_combo = QComboBox()
        for value, label in NCViewerWidget.SIM_QUALITY_ITEMS:
            self.quality_combo.addItem(label, value)
        self.quality_combo.setCurrentIndex(max(0, self.quality_combo.findData(self.viewer.sim_quality)))
        self.quality_combo.setToolTip('빠름: 소재 격자를 거칠게 잡아 빠르게 계산합니다(안드로이드와 비슷).\n'
                                      '정밀: 격자를 4배 촘촘히 잡아 표면이 곱지만 느립니다. [적용] 때 반영됩니다.\n'
                                      '기본 엔진(CPU)을 고른 때만 씁니다.')
        res_bar.addWidget(self.quality_combo)
        res_bar.addStretch()
        layout.addLayout(res_bar)
        self.resolution_combo.currentIndexChanged.connect(self._on_resolution_changed)
        self._on_resolution_changed()

        color_bar = QHBoxLayout()
        color_bar.addWidget(QLabel('소재 색'))
        self.color_mode_combo = QComboBox()
        for value, label in NCViewerWidget.SIM_COLOR_MODES:
            self.color_mode_combo.addItem(label, value)
        color_bar.addWidget(self.color_mode_combo)
        color_bar.addStretch()
        layout.addLayout(color_bar)

        self.toolpath_check = QCheckBox('가공 경로 선 표시')
        self.toolpath_check.setChecked(True)
        layout.addWidget(self.toolpath_check)

        self.status_label = QLabel('')
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.rapid_button = QPushButton('급속 절삭 위치 보기...')
        self.rapid_button.clicked.connect(self._show_rapid_list)
        self.rapid_button.setVisible(False)
        layout.addWidget(self.rapid_button)

        zoom_bar = QHBoxLayout()
        self.zoom_button = QPushButton('보는 영역 정밀 계산')
        self.zoom_button.setToolTip('지금 화면에 보이는 영역만 더 작은 셀로 다시 계산합니다(고해상도 GPU 엔진이면 0.01mm 이하까지).')
        self.zoom_button.clicked.connect(self._apply_quality_zoom)
        zoom_bar.addWidget(self.zoom_button)
        self.zoom_clear_button = QPushButton('전체로 되돌리기')
        self.zoom_clear_button.clicked.connect(self._clear_quality_zoom)
        zoom_bar.addWidget(self.zoom_clear_button)
        zoom_bar.addStretch()
        layout.addLayout(zoom_bar)

        layout.addStretch(1)
        button_bar = QHBoxLayout()
        self.export_button = QPushButton('STL 내보내기...')
        self.export_button.clicked.connect(self._export_stl)
        button_bar.addWidget(self.export_button)
        button_bar.addStretch()
        self.apply_button = QPushButton('적용')
        self.apply_button.clicked.connect(self._apply)
        button_bar.addWidget(self.apply_button)
        self.close_button = QPushButton('닫기')
        self.close_button.clicked.connect(self.hide)
        button_bar.addWidget(self.close_button)
        outer.addLayout(button_bar)

        for spin in list(self.dim_spins.values()) + list(self.offset_spins.values()):
            spin.valueChanged.connect(self._update_bounds_preview)
        for spin in self.dim_spins.values():
            spin.valueChanged.connect(self._on_dim_edited)
        for combo in list(self.ref_combos.values()):
            combo.currentIndexChanged.connect(self._update_bounds_preview)
        self.toolpath_check.toggled.connect(self._on_toolpath_toggled)
        self.color_mode_combo.currentIndexChanged.connect(self._on_color_mode_changed)

        self._load_settings()
        self._update_bounds_preview()

    # -- v2.9.6: 충돌 검사·바이스 ---------------------------------------------
    def _build_collision_column(self):
        column = QVBoxLayout()
        column.setSpacing(8)
        options = self.viewer.collision_options

        def heading(text):
            label = QLabel(text)
            label.setStyleSheet('font-weight: 600;')
            column.addWidget(label)

        def field(grid, row, text, key, maximum=2000.0):
            spin = QDoubleSpinBox()
            spin.setRange(0.0, maximum)
            spin.setDecimals(2)
            spin.setSuffix(' mm')
            spin.setValue(options[key])
            grid.addWidget(QLabel(text), row, 0)
            grid.addWidget(spin, row, 1)
            return spin

        heading('충돌 검사')
        self.collision_checks = {}
        for key, text in (('holder', '홀더와 소재'), ('vise', '공구·홀더와 바이스'),
                          ('rapid', '급속(G00)과 소재'), ('stop', '충돌하면 재생 멈추기')):
            check = QCheckBox(text)
            check.setChecked(options[key])
            column.addWidget(check)
            self.collision_checks[key] = check
        grid = QGridLayout()
        grid.setColumnStretch(1, 1)
        self.collision_spins = {'clearance': field(grid, 0, '여유 거리', 'clearance', 50.0)}
        self.collision_spins['clearance'].setToolTip(
            '홀더(바이스 검사는 공구 포함)가 이 거리 안으로 가까워지면 목록에 "여유 부족"으로 표시합니다. 재생은 실제로 닿는 곳에서만 멈춥니다.')
        column.addLayout(grid)
        holder_button = QPushButton('홀더 등록...')
        holder_button.clicked.connect(lambda: self.viewer.open_holder_dialog(self.parentWidget()))
        column.addWidget(holder_button, 0, Qt.AlignLeft)
        self.collision_label = QLabel('')
        self.collision_label.setWordWrap(True)
        column.addWidget(self.collision_label)
        column.addSpacing(16)
        heading('바이스')
        grid = QGridLayout()
        grid.setColumnStretch(1, 1)
        grid.addWidget(QLabel('조 방향'), 0, 0)
        self.vise_axis_combo = QComboBox()
        for axis in ('Y', 'X'):
            self.vise_axis_combo.addItem('%s 방향으로 물림' % axis, axis)
        self.vise_axis_combo.setCurrentIndex(self.vise_axis_combo.findData(options['vise_axis']))
        grid.addWidget(self.vise_axis_combo, 0, 1)
        for row, (key, text) in enumerate((('vise_grip', '물림 깊이'), ('vise_width', '조 폭'),
                                           ('vise_thick', '조 두께')), start=1):
            self.collision_spins[key] = field(grid, row, text, key)
        self.collision_spins['vise_grip'].setToolTip('소재 바닥에서 조 윗면까지 높이')
        column.addLayout(grid)
        self._vise_widgets = [self.vise_axis_combo] + [self.collision_spins[k]
                                                       for k in ('vise_grip', 'vise_width', 'vise_thick')]
        self.collision_checks['vise'].toggled.connect(self._sync_vise_enabled)
        self._sync_vise_enabled(options['vise'])
        note = QLabel('검사 항목은 [적용]을 누르면 반영됩니다. 경사면·5축과 선반은 아직 검사하지 않습니다.')
        note.setWordWrap(True)
        column.addWidget(note)
        column.addStretch(1)
        return column

    def _sync_vise_enabled(self, checked):
        for widget in self._vise_widgets:
            widget.setEnabled(checked)

    def _collision_options(self):
        options = {key: check.isChecked() for key, check in self.collision_checks.items()}
        options.update({key: spin.value() for key, spin in self.collision_spins.items()})
        options['vise_axis'] = self.vise_axis_combo.currentData()
        return options

    # -- v2.2.9: NC 주석 STOCK SIZE -------------------------------------------
    def _set_dims_from_comment(self, dims):
        self._updating = True
        for key in self._DIM_KEYS:
            self.dim_spins[key].setValue(dims[key])
        self._updating = False
        self._from_comment = True
        self._show_comment_note()
        self._update_bounds_preview()

    def _show_comment_note(self):
        dims = self._comment_dims
        if dims is None:
            self.comment_label.setVisible(False)
            self.comment_reload_button.setVisible(False)
            return
        text = 'T%g / W%g / L%g' % (dims['T'], dims['W'], dims['L'])
        if self._from_comment:
            self.comment_label.setText('NC 주석에서 가져옴: ' + text)
        else:
            self.comment_label.setText('NC 주석 값(%s)에서 바꿈' % text)
        self.comment_label.setVisible(True)
        self.comment_reload_button.setVisible(True)

    def _on_dim_edited(self, _value):
        if self._updating or not self._from_comment:
            return
        if self._comment_dims is not None and self._dims() != self._comment_dims:
            self._from_comment = False
            self._show_comment_note()

    def _reload_comment_dims(self):
        if self._comment_dims is not None:
            self._set_dims_from_comment(self._comment_dims)

    def _sync_comment_dims(self):
        """창을 열 때 프로그램 주석을 다시 읽는다. 프로그램(주석 값)이 바뀌었을 때만
        칸을 채우고, 같은 프로그램에서 고친 값은 그대로 둔다."""
        dims = nc_sim.parse_stock_size_comment(self.viewer.raw_lines)
        self._comment_dims = dims
        if dims is None:
            self._comment_seen = None
            self._from_comment = False
            self._show_comment_note()
            return
        if dims != self._comment_seen:
            self._comment_seen = dims
            self._set_dims_from_comment(dims)
        else:
            self._show_comment_note()

    # -- 축 배정 스왑 -----------------------------------------------------
    def _on_axis_changed(self, changed_key):
        """T/W/L 중 하나를 바꿔 두 키가 같은 축을 가리키게 되면, 그 축을
        원래 쓰던 다른 키를 지금 비어 버린 축으로 돌려 준다(2-way swap)."""
        if self._updating:
            return
        values = {key: self.axis_combos[key].currentText() for key in self._DIM_KEYS}
        counts = {}
        for axis in values.values():
            counts[axis] = counts.get(axis, 0) + 1
        duplicated = [axis for axis, count in counts.items() if count > 1]
        if duplicated:
            missing_axis = next(a for a in self._AXES if a not in values.values())
            other_key = next(
                key for key in self._DIM_KEYS
                if key != changed_key and values[key] == duplicated[0]
            )
            self._updating = True
            self.axis_combos[other_key].setCurrentText(missing_axis)
            self._updating = False
        self._rebuild_ref_items()
        self._update_bounds_preview()

    def _rebuild_ref_items(self):
        self._updating = True
        for axis in self._AXES:
            combo = self.ref_combos[axis]
            current = combo.currentData()
            combo.clear()
            items = self._Z_REF_ITEMS if axis == 'Z' else self._XY_REF_ITEMS
            for value, label in items:
                combo.addItem(label, value)
            if current:
                idx = combo.findData(current)
                if idx >= 0:
                    combo.setCurrentIndex(idx)
        self._updating = False

    def _axis_of(self):
        return {key: self.axis_combos[key].currentText() for key in self._DIM_KEYS}

    def _dims(self):
        return {key: self.dim_spins[key].value() for key in self._DIM_KEYS}

    def _reference(self):
        return {axis: self.ref_combos[axis].currentData() for axis in self._AXES}

    def _offset(self):
        return {axis: self.offset_spins[axis].value() for axis in self._AXES}

    def _build_spec(self):
        return nc_sim.StockSpec(self._dims(), self._axis_of(), self._reference(), self._offset())

    def _update_bounds_preview(self):
        try:
            bounds = self._build_spec().bounds()
        except ValueError as exc:
            self.bounds_label.setText(str(exc))
            return
        self.bounds_label.setText(
            'X %.1f ~ %.1f  /  Y %.1f ~ %.1f  /  Z %.1f ~ %.1f' % (
                bounds['X'][0], bounds['X'][1], bounds['Y'][0], bounds['Y'][1],
                bounds['Z'][0], bounds['Z'][1],
            )
        )

    def _fit_to_toolpath(self, silent=False):
        bounds = self.viewer.toolpath_bounds(margin=self.margin_spin.value())
        if bounds is None:
            if not silent:
                QMessageBox.information(self, '소재 설정', '절삭 이송(G01/G02/G03) 경로가 없습니다.')
            return
        axis_of = self._axis_of()
        self._updating = True
        for key in self._DIM_KEYS:
            axis = axis_of[key]
            lo, hi = bounds[axis]
            self.dim_spins[key].setValue(max(hi - lo, 0.1))
        for axis in self._AXES:
            lo, hi = bounds[axis]
            idx = self.ref_combos[axis].findData('center')
            if idx >= 0:
                self.ref_combos[axis].setCurrentIndex(idx)
            self.offset_spins[axis].setValue((lo + hi) / 2.0)
        self._updating = False
        self._update_bounds_preview()

    def _fill_resolution_combo(self):
        """해상도 목록을 엔진별 두 묶음으로 채운다. 머리글 줄은 고를 수 없고,
        이 PC가 고해상도 엔진을 쓸 수 없으면(gpu_engine_available) 그 묶음 항목도 흐리게 둔다.
        v3.2.0: SIM_RES_SHOW_ALL이 꺼져 있으면(기본) 솔리드 오차만 보인다."""
        combo = self.resolution_combo
        if not SIM_RES_SHOW_ALL:
            fill_solid_resolution_combo(combo)
            return
        model = combo.model()

        def add_header(text):
            combo.addItem(text, None)
            model.item(combo.count() - 1).setEnabled(False)

        add_header(SIM_RES_GROUP_CPU)
        for key in SIM_RES_CPU_KEYS:
            combo.addItem(sim_resolution_label(key), key)
        self._gpu_ok = gpu_engine_available(bool(getattr(self.viewer, 'safe_mode', False)))
        add_header(SIM_RES_GROUP_GPU + ('' if self._gpu_ok else ' — 사용할 수 없음'))
        for key in SIM_RES_GPU_KEYS:
            combo.addItem(sim_resolution_label(key), key)
            if not self._gpu_ok:
                model.item(combo.count() - 1).setEnabled(False)
        if self._gpu_ok:
            gpu_tip = ('고해상도 엔진(GPU): 소재 긴 변의 칸 수로 고릅니다. 그래픽카드가 계산하고 그립니다. (%s)\n'
                       '최고: 상용 CAM 검증 프로그램 수준(목표 셀 0.01mm)으로 소재 크기에 맞춰 칸 수를 자동으로 키웁니다'
                       '(최대 8192칸). 계산이 오래 걸리고 그래픽 메모리를 많이 씁니다.'
                       % nc_sim_gpu.gpu_probe().get('renderer', ''))
        elif getattr(self.viewer, 'safe_mode', False):
            gpu_tip = '고해상도 엔진(GPU): 그래픽 안전 모드에서는 쓸 수 없습니다.'
        else:
            gpu_tip = ('고해상도 엔진(GPU): 지금은 쓸 수 없습니다 — %s.'
                       % (nc_sim_gpu.gpu_probe().get('reason') or 'OpenGL 3.3 이상의 그래픽카드가 필요합니다'))
        mesh_ok = mesh_engine_available()
        add_header(SIM_RES_GROUP_MESH + ('' if mesh_ok else ' — 사용할 수 없음'))
        for key in SIM_RES_MESH_KEYS:
            combo.addItem(sim_resolution_label(key), key)
            if not mesh_ok:
                model.item(combo.count() - 1).setEnabled(False)
        mesh_tip = ('초고정밀 엔진(솔리드): 격자 없이 공구가 쓸고 간 입체를 소재에서 빼는 방식(오픈소스 Manifold)입니다.\n'
                    '상용 CAM 검증 프로그램처럼 벽·모서리·스캘럽이 셀 크기와 상관없이 정확합니다.\n'
                    '형상 오차는 0.005 / 0.01 / 0.1 mm 중에서 고르고, 값이 클수록 빨리 끝납니다.\n'
                    '이동이 많은 프로그램은 계산이 수 분 걸릴 수 있습니다.'
                    if mesh_ok else '초고정밀 엔진(솔리드): 지금은 쓸 수 없습니다 — %s.' % nc_sim_mesh.unavailable_reason())
        combo.setToolTip('기본 엔진(CPU): 셀 크기(mm)로 고릅니다. 지금 쓰는 방식입니다.\n' + gpu_tip + '\n' + mesh_tip)
        self._set_resolution_key('자동')

    def _resolution_key(self):
        key = self.resolution_combo.currentData()
        if not SIM_RES_SHOW_ALL:
            return dialog_resolution_key(key)
        return normalize_resolution_key(key, gpu_available=getattr(self, '_gpu_ok', False))

    def _set_resolution_key(self, key):
        if not SIM_RES_SHOW_ALL:
            self.resolution_combo.setCurrentIndex(max(0, self.resolution_combo.findData(dialog_resolution_key(key))))
            return
        idx = self.resolution_combo.findData(normalize_resolution_key(key, gpu_available=getattr(self, '_gpu_ok', False)))
        if idx >= 0:
            self.resolution_combo.setCurrentIndex(idx)

    def _on_resolution_changed(self, _index=None):
        # 품질(빠름·정밀)은 기본 엔진에만 있는 설정이다.
        engine, _value = resolution_choice(self._resolution_key())
        self._show_quality(engine == 'cpu')

    def _show_quality(self, on):
        self.quality_combo.setEnabled(on)
        for widget in (self.quality_label, self.quality_combo):
            widget.setVisible(on or SIM_RES_SHOW_ALL)      # v3.2.0: 솔리드만 고를 때는 쓸 일이 없는 칸이다

    def _resolution_value(self):
        """뷰어(apply_stock_spec)에 넘기는 해상도. 기본 엔진은 셀 크기(mm, 자동이면 None),
        고해상도 엔진은 키 문자열('gpu:4096' 등)."""
        key = self._resolution_key()
        engine, value = resolution_choice(key)
        return value if engine == 'cpu' else key      # gpu:..., mesh:ultra 는 키 그대로

    def _on_toolpath_toggled(self, checked):
        self.viewer.set_toolpath_visible(checked)

    def _on_color_mode_changed(self, _index):
        if self._updating:
            return
        self.viewer.set_sim_color_mode(self.color_mode_combo.currentData())
        self._save_settings()

    def _show_rapid_list(self):
        """급속(G00) 이동이 소재를 깎은 줄 목록. 항목을 누르면 프로그램
        편집기의 커서가 그 줄로 이동한다(line_activated)."""
        lines = self.viewer.rapid_cut_warning_lines()
        dialog = QDialog(self)
        dialog.setWindowTitle('급속 이동 절삭 위치')
        box = QVBoxLayout(dialog)
        box.addWidget(QLabel('급속(G00) 이동이 소재를 깎은 줄입니다. 누르면 그 줄로 이동합니다.'))
        listing = QListWidget()
        for line in lines:
            item = QListWidgetItem('%d행' % (line + 1))
            item.setData(Qt.UserRole, line)
            listing.addItem(item)
        listing.itemClicked.connect(
            lambda item: self.viewer.line_activated.emit(int(item.data(Qt.UserRole))))
        box.addWidget(listing)
        close = QPushButton('닫기')
        close.clicked.connect(dialog.accept)
        box.addWidget(close)
        dialog.resize(280, 360)
        dialog.exec_()

    def _apply(self):
        try:
            spec = self._build_spec()
        except ValueError as exc:
            QMessageBox.warning(self, '소재 설정', str(exc))
            return
        self.viewer.set_sim_quality(self.quality_combo.currentData())
        self.viewer.set_collision_options(self._collision_options())
        enabled = self._decide_run_simulation()
        self.enable_check.setChecked(enabled)
        self.viewer.apply_stock_spec(spec, self._resolution_value(), enabled)
        self._save_settings()
        self._refresh_status()

    def _decide_run_simulation(self):
        """v2.6.6: 소재 [적용]은 묻지 않고 바로 가공 시뮬레이션을 켠다. 작업자가 PG 매칭·실시간
        형상을 빠뜨리지 않게 viewer.stock_applied를 받은 앱이 둘 다 켠다. [가공형상 즉시 보기]는
        켜지 않는다(꺼짐)."""
        return True

    def _apply_quality_zoom(self):
        if self.viewer.sim_stock is None:
            QMessageBox.information(self, '정밀 계산', '먼저 [적용]으로 소재를 만들어야 합니다.')
            return
        if not self.viewer.apply_quality_zoom():
            QMessageBox.information(self, '정밀 계산', '이 소재(경사면·5축·선반)는 영역 정밀 계산을 쓸 수 없거나 보이는 영역이 소재 밖입니다.')
        self._refresh_status()

    def _clear_quality_zoom(self):
        self.viewer.clear_quality_zoom()
        self._refresh_status()

    def _export_stl(self):
        if self.viewer.sim_stock is None:
            QMessageBox.information(self, 'STL 내보내기', '먼저 [적용]으로 소재를 만들어야 합니다.')
            return
        path, _filter = QFileDialog.getSaveFileName(self, 'STL로 내보내기', 'sim.stl', 'STL (*.stl)')
        if not path:
            return
        try:
            self.viewer.export_stock_stl(path)
        except Exception as exc:  # noqa: BLE001 - 사용자에게 그대로 보여준다
            QMessageBox.warning(self, 'STL 내보내기 실패', str(exc))
            return
        QMessageBox.information(self, 'STL 내보내기', '저장했습니다:\n%s' % path)

    def refresh_status(self):
        parts = []
        info = self.viewer.sim_engine_info_text()
        if info:
            parts.append(info)
        if self.viewer.sim_progress_text:
            parts.append(self.viewer.sim_progress_text)
        if self.viewer.sim_notice_text:
            parts.append(self.viewer.sim_notice_text)
        if self.viewer.sim_status_text:
            parts.append(self.viewer.sim_status_text)
        rapid_count = self.viewer.rapid_cut_warning_count()
        if rapid_count:
            parts.append('급속 이동(G00) 절삭 경고 %d건' % rapid_count)
        self.status_label.setText(' / '.join(parts))
        self.rapid_button.setVisible(rapid_count > 0)
        self.apply_button.setStyleSheet(nc_collision_ui.primary_button_style(nc_collision_ui.theme_of(self)))
        if hasattr(self, 'collision_label'):
            self.collision_label.setText(self.viewer.collision_summary())
        if hasattr(self, 'zoom_button'):             # 선반 소재 창에는 확대 고정밀이 없다
            zoomed = getattr(self.viewer, 'sim_zoom_region', None) is not None
            self.zoom_button.setEnabled(self.viewer.can_quality_zoom())
            # v3.2.0: 솔리드는 셀이 없어 확대 계산을 쓰지 않는다 — 기본 엔진으로 계산할 때만 보인다
            self.zoom_button.setVisible(SIM_RES_SHOW_ALL or self.viewer.can_quality_zoom())
            self.zoom_clear_button.setVisible(zoomed)

    _refresh_status = refresh_status

    def refresh_from_viewer(self):
        self.enable_check.setChecked(self.viewer.sim_enabled)
        if hasattr(self, '_sync_comment_dims'):    # 선반 창은 STOCK SIZE 주석을 쓰지 않는다
            self._sync_comment_dims()
        self.refresh_status()

    # -- QSettings 저장(전역 하나만 기억, F 결정) ------------------------------
    _SETTINGS_GROUP = 'stock'
    _COLOR_MIGRATED_KEY = 'color_mode_migrated_v2'

    def _save_settings(self):
        settings = self.viewer.settings
        settings.beginGroup(self._SETTINGS_GROUP)
        for key in self._DIM_KEYS:
            if not self._from_comment:     # v2.2.9: 주석에서 가져온 치수는 저장하지 않는다
                settings.setValue('dim_%s' % key, self.dim_spins[key].value())
            settings.setValue('axis_%s' % key, self.axis_combos[key].currentText())
        for axis in self._AXES:
            settings.setValue('ref_%s' % axis, self.ref_combos[axis].currentData())
            settings.setValue('offset_%s' % axis, self.offset_spins[axis].value())
        settings.setValue('resolution', self._resolution_key())
        settings.setValue('enabled', self.enable_check.isChecked())
        settings.setValue('toolpath_visible', self.toolpath_check.isChecked())
        settings.setValue('color_mode', self.color_mode_combo.currentData())
        settings.endGroup()

    def _load_settings(self):
        settings = self.viewer.settings
        settings.beginGroup(self._SETTINGS_GROUP)
        self._updating = True
        any_dim_saved = False
        for key in self._DIM_KEYS:
            dim_val = settings.value('dim_%s' % key, None)
            if dim_val is not None:
                any_dim_saved = True
                try:
                    self.dim_spins[key].setValue(float(dim_val))
                except (TypeError, ValueError):
                    pass
            axis_val = settings.value('axis_%s' % key, None)
            if axis_val in self._AXES:
                self.axis_combos[key].setCurrentText(axis_val)
        self._rebuild_ref_items()
        for axis in self._AXES:
            ref_val = settings.value('ref_%s' % axis, None)
            if ref_val is not None:
                idx = self.ref_combos[axis].findData(ref_val)
                if idx >= 0:
                    self.ref_combos[axis].setCurrentIndex(idx)
            off_val = settings.value('offset_%s' % axis, None)
            if off_val is not None:
                try:
                    self.offset_spins[axis].setValue(float(off_val))
                except (TypeError, ValueError):
                    pass
        # v2.7.1: 저장값이 쓸 수 없는 엔진(고해상도 엔진이 없는 PC·버전)이면 '자동'으로 연다.
        self._set_resolution_key(settings.value('resolution', '자동'))
        enabled_val = settings.value('enabled', False)
        self.enable_check.setChecked(str(enabled_val).lower() in ('1', 'true'))
        mode_val = settings.value('color_mode', 'tool')
        # v2.0.1: 절삭면 색이 공정 목록 색과 같아진 v2.0.0 기능을 저장된 '단색'/'깎인 깊이'
        # 선택이 가려 "색이 안 입혀진다"로 보이던 문제 — 한 번만 공정 색으로 되돌린다.
        # 이후 사용자가 다시 고른 값은 그대로 유지한다.
        if settings.value(self._COLOR_MIGRATED_KEY, None) is None:
            if mode_val != 'tool':
                mode_val = 'tool'
                settings.setValue('color_mode', mode_val)
            settings.setValue(self._COLOR_MIGRATED_KEY, True)
        mode_idx = self.color_mode_combo.findData(mode_val)
        self.color_mode_combo.setCurrentIndex(mode_idx if mode_idx >= 0 else 0)
        self.viewer.sim_color_mode = self.color_mode_combo.currentData()
        visible_val = settings.value('toolpath_visible', True)
        self.toolpath_check.setChecked(str(visible_val).lower() in ('1', 'true'))
        settings.endGroup()
        self._updating = False
        # v1.9.3: 소재는 사용자가 정한 값만 쓴다 — 예전(v1.9.0 결정 E)처럼 처음 열 때
        # 툴패스 범위로 자동 확장해 채우지 않는다("소재는 내가 선택한 걸로 지정돼야
        # 함", 2026-09-24). 툴패스 범위 맞추기는 [툴패스 범위에 맞추기]를 눌렀을 때만.
        # 한 번도 저장한 적이 없으면 기본 소재(L100 x W100 x T50, 윗면 = 0)로 시작한다.
        if not any_dim_saved:
            for key, value in (('L', 100.0), ('W', 100.0), ('T', 50.0)):
                self.dim_spins[key].setValue(value)


# ------------------------------------------------------------------------ v2.2.0
# 선반 소재(STOCK) 설정 팝업 — 선반 모드 전용. 지름·길이·앞면 Z·내경, 해상도, 소재 색,
# 단면 보기를 정하고 [적용]으로 뷰어에 반영한다. 밀링 소재 설정과 따로 저장한다
# (QSettings 그룹 'lathe_stock').
class LatheStockDialog(QDialog):
    _SETTINGS_GROUP = 'lathe_stock'

    def __init__(self, viewer, parent=None):
        super().__init__(parent)
        self.viewer = viewer
        self.setWindowTitle('소재 설정 (선반)')
        self._updating = True

        layout = QVBoxLayout(self)
        # v2.4.6: 화면의 "소재 / 가공 시뮬레이션 표시" 체크는 없앴다. 가공 시뮬레이션 켜기/끄기는
        # 뷰어의 [가공형상즉시보기] 버튼이 맡고, [적용] 때 확인해서 전환한다(내부 상태로만 둔다).
        self.enable_check = QCheckBox()
        self.enable_check.setVisible(False)

        grid = QGridLayout()
        self.dim_spins = {}
        for row, (key, label, low, high, default) in enumerate((
                ('diameter', '소재 지름(mm)', 0.1, 5000.0, 100.0),
                ('length', '소재 길이(mm)', 0.1, 5000.0, 60.0),
                ('front_z', '앞면 Z 위치(mm)', -5000.0, 5000.0, 0.0),
                ('bore', '내경(mm, 0 = 봉재)', 0.0, 5000.0, 0.0))):
            grid.addWidget(QLabel(label), row, 0)
            spin = QDoubleSpinBox()
            spin.setRange(low, high)
            spin.setDecimals(2)
            spin.setValue(default)
            grid.addWidget(spin, row, 1)
            self.dim_spins[key] = spin
        layout.addLayout(grid)

        self.bounds_label = QLabel('')
        layout.addWidget(self.bounds_label)

        fit_bar = QHBoxLayout()
        self.fit_button = QPushButton('툴패스 범위에 맞추기')
        self.fit_button.clicked.connect(self._fit_to_toolpath)
        fit_bar.addWidget(self.fit_button)
        fit_bar.addWidget(QLabel('여유(mm)'))
        self.margin_spin = QDoubleSpinBox()
        self.margin_spin.setRange(0.0, 200.0)
        self.margin_spin.setValue(2.0)
        fit_bar.addWidget(self.margin_spin)
        fit_bar.addStretch()
        layout.addLayout(fit_bar)

        res_bar = QHBoxLayout()
        res_bar.addWidget(QLabel('해상도'))
        self.resolution_combo = QComboBox()
        self._fill_resolution_combo()
        self.resolution_combo.currentIndexChanged.connect(self._on_resolution_changed)
        res_bar.addWidget(self.resolution_combo)
        res_bar.addSpacing(12)
        self.quality_label = QLabel('품질')
        res_bar.addWidget(self.quality_label)
        self.quality_combo = QComboBox()
        for value, label in NCViewerWidget.SIM_QUALITY_ITEMS:
            self.quality_combo.addItem(label, value)
        self.quality_combo.setCurrentIndex(max(0, self.quality_combo.findData(self.viewer.sim_quality)))
        self.quality_combo.setToolTip('빠름: 소재 격자를 거칠게 잡아 빠르게 계산합니다(안드로이드와 비슷).\n'
                                      '정밀: 격자를 4배 촘촘히 잡아 표면이 곱지만 느립니다. [적용] 때 반영됩니다.')
        res_bar.addWidget(self.quality_combo)
        res_bar.addStretch()
        layout.addLayout(res_bar)

        view_bar = QHBoxLayout()
        view_bar.addWidget(QLabel('소재 색'))
        self.color_mode_combo = QComboBox()
        for value, label in NCViewerWidget.SIM_COLOR_MODES:
            self.color_mode_combo.addItem(label, value)
        view_bar.addWidget(self.color_mode_combo)
        view_bar.addWidget(QLabel('보기'))
        self.section_combo = QComboBox()
        for value, label in nc_lathe_sim.SECTION_MODES:
            self.section_combo.addItem(label, value)
        view_bar.addWidget(self.section_combo)
        view_bar.addStretch()
        layout.addLayout(view_bar)

        self.toolpath_check = QCheckBox('가공 경로 선 표시')
        self.toolpath_check.setChecked(True)
        layout.addWidget(self.toolpath_check)

        self.status_label = QLabel('')
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.rapid_button = QPushButton('급속 절삭 위치 보기...')
        self.rapid_button.clicked.connect(self._show_rapid_list)
        self.rapid_button.setVisible(False)
        layout.addWidget(self.rapid_button)

        button_bar = QHBoxLayout()
        self.export_button = QPushButton('STL 내보내기...')
        self.export_button.clicked.connect(self._export_stl)
        button_bar.addWidget(self.export_button)
        button_bar.addStretch()
        self.apply_button = QPushButton('적용')
        self.apply_button.clicked.connect(self._apply)
        button_bar.addWidget(self.apply_button)
        self.close_button = QPushButton('닫기')
        self.close_button.clicked.connect(self.hide)
        button_bar.addWidget(self.close_button)
        layout.addLayout(button_bar)

        for spin in self.dim_spins.values():
            spin.valueChanged.connect(self._update_bounds_preview)
        self.toolpath_check.toggled.connect(self._on_toolpath_toggled)
        self.color_mode_combo.currentIndexChanged.connect(self._on_color_mode_changed)
        self.section_combo.currentIndexChanged.connect(self._on_section_changed)

        self._load_settings()
        self._update_bounds_preview()

    # 밀링 소재 창과 같은 viewer/위젯 이름만 쓰는 동작은 그대로 빌려 쓴다(중복 방지)
    _show_rapid_list = StockDialog._show_rapid_list
    _decide_run_simulation = StockDialog._decide_run_simulation
    _on_toolpath_toggled = StockDialog._on_toolpath_toggled
    refresh_from_viewer = StockDialog.refresh_from_viewer
    _export_stl = StockDialog._export_stl

    def refresh_status(self):
        StockDialog.refresh_status(self)
        moves = getattr(self.viewer, '_sim_turnmill_moves', 0)
        if self._resolution_key() in SIM_RES_MESH_KEYS and moves > LATHE_MESH_SLOW_MOVES:
            text = self.status_label.text()
            hint = '턴밀 이동이 %s개라 초고정밀 계산이 수 분 걸릴 수 있습니다' % format(moves, ',')
            self.status_label.setText(text + ' / ' + hint if text else hint)
        solid = getattr(self.viewer.sim_stock, 'engine_name', None) == 'mesh'
        self.export_button.setEnabled(solid)
        self.export_button.setToolTip('' if solid else '초고정밀(솔리드)로 [적용]한 소재만 STL로 저장할 수 있습니다.')

    _refresh_status = refresh_status

    def _fill_resolution_combo(self):
        """밀링 소재 창과 같은 묶음 머리글 목록(고해상도 GPU 묶음은 선반에 없다). v3.2.0: 기본은 솔리드 오차만."""
        combo = self.resolution_combo
        if not SIM_RES_SHOW_ALL:
            fill_solid_resolution_combo(combo)
            return
        model = combo.model()

        def add_header(text):
            combo.addItem(text, None)
            model.item(combo.count() - 1).setEnabled(False)

        add_header(SIM_RES_GROUP_CPU)
        for key in LATHE_RES_CPU_KEYS:
            combo.addItem(sim_resolution_label(key), key)
        mesh_ok = mesh_engine_available()
        add_header(SIM_RES_GROUP_MESH + ('' if mesh_ok else ' — 사용할 수 없음'))
        for key in SIM_RES_MESH_KEYS:
            combo.addItem(sim_resolution_label(key), key)
            if not mesh_ok:
                model.item(combo.count() - 1).setEnabled(False)
        mesh_tip = ('초고정밀 엔진(솔리드): 격자 없이 단면과 입체에서 공구가 지나간 부분을 정확히 뺍니다.\n'
                    '형상 오차는 0.005 / 0.01 / 0.1 mm 중에서 고르고, 값이 클수록 빨리 끝납니다.\n'
                    '턴밀 이동이 많은 프로그램은 계산이 수 분 걸릴 수 있습니다.'
                    if mesh_ok else '초고정밀 엔진(솔리드): 지금은 쓸 수 없습니다 — %s.' % nc_sim_mesh.unavailable_reason())
        combo.setToolTip('기본 엔진(CPU): 셀 크기(mm)로 고릅니다.\n' + mesh_tip)
        self._set_resolution_key('자동')

    def _resolution_key(self):
        key = self.resolution_combo.currentData()
        return normalize_lathe_resolution_key(key) if SIM_RES_SHOW_ALL else dialog_resolution_key(key)

    def _set_resolution_key(self, key):
        if not SIM_RES_SHOW_ALL:
            self.resolution_combo.setCurrentIndex(max(0, self.resolution_combo.findData(dialog_resolution_key(key))))
            return
        idx = self.resolution_combo.findData(normalize_lathe_resolution_key(key))
        if idx >= 0:
            self.resolution_combo.setCurrentIndex(idx)

    def _on_resolution_changed(self, _index=None):
        engine, _value = resolution_choice(self._resolution_key())
        self._show_quality(engine == 'cpu')      # 품질(빠름·정밀)은 기본 엔진에만 있다
        if not self._updating:
            self.refresh_status()

    _resolution_value = StockDialog._resolution_value
    _show_quality = StockDialog._show_quality

    def _build_spec(self):
        d = {key: spin.value() for key, spin in self.dim_spins.items()}
        return nc_lathe_sim.LatheStockSpec(d['diameter'], d['length'], d['front_z'], d['bore'])

    def _update_bounds_preview(self):
        spec = self._build_spec()
        bounds = spec.bounds()
        text = 'Z %.1f ~ %.1f  /  지름 %.1f' % (bounds['z'][0], bounds['z'][1], spec.diameter)
        if spec.bore >= spec.diameter and spec.bore > 0:
            text += '  ·  내경이 지름보다 작아야 합니다'
        elif spec.bore > 0:
            text += ' (내경 %.1f)' % spec.bore
        invalid = spec.bore >= spec.diameter and spec.bore > 0
        self.bounds_label.setStyleSheet('color: #e06a5a;' if invalid else '')   # 오류 색(테마 error)
        self.bounds_label.setText(text)

    def _fit_to_toolpath(self, silent=False):
        bounds = self.viewer.lathe_toolpath_bounds(margin=self.margin_spin.value())
        if bounds is None:
            if not silent:
                QMessageBox.information(self, '소재 설정', '깎을 수 있는 절삭 이송 경로가 없습니다.')
            return
        self.dim_spins['diameter'].setValue(max(bounds['diameter'], 0.1))
        self.dim_spins['length'].setValue(max(bounds['length'], 0.1))
        self.dim_spins['front_z'].setValue(bounds['front_z'])
        self._update_bounds_preview()

    def _on_color_mode_changed(self, _index):
        if self._updating:
            return
        self.viewer.set_sim_color_mode(self.color_mode_combo.currentData())
        self._save_settings()

    def _on_section_changed(self, _index):
        if self._updating:
            return
        self.viewer.set_sim_section_mode(self.section_combo.currentData())
        self._save_settings()

    def _apply(self):
        spec = self._build_spec()
        if spec.bore >= spec.diameter and spec.bore > 0:
            QMessageBox.warning(self, '소재 설정', '내경은 소재 지름보다 작아야 합니다.')
            return
        self.viewer.set_sim_quality(self.quality_combo.currentData())
        enabled = self._decide_run_simulation()
        self.enable_check.setChecked(enabled)
        self.viewer.apply_stock_spec(spec, self._resolution_value(), enabled)
        self._save_settings()
        self._refresh_status()

    def _save_settings(self):
        settings = self.viewer.settings
        settings.beginGroup(self._SETTINGS_GROUP)
        for key, spin in self.dim_spins.items():
            settings.setValue(key, spin.value())
        settings.setValue('resolution', self._resolution_key())
        settings.setValue('enabled', self.enable_check.isChecked())
        settings.setValue('toolpath_visible', self.toolpath_check.isChecked())
        settings.setValue('color_mode', self.color_mode_combo.currentData())
        settings.setValue('section', self.section_combo.currentData())
        settings.endGroup()

    def _load_settings(self):
        settings = self.viewer.settings
        settings.beginGroup(self._SETTINGS_GROUP)
        self._updating = True
        for key, spin in self.dim_spins.items():
            value = settings.value(key, None)
            if value is not None:
                try:
                    spin.setValue(float(value))
                except (TypeError, ValueError):
                    pass
        res_val = settings.value('resolution', None)
        self._set_resolution_key(res_val)
        enabled_val = settings.value('enabled', False)
        self.enable_check.setChecked(str(enabled_val).lower() in ('1', 'true'))
        mode_idx = self.color_mode_combo.findData(settings.value('color_mode', 'tool'))
        self.color_mode_combo.setCurrentIndex(mode_idx if mode_idx >= 0 else 0)
        section_idx = self.section_combo.findData(settings.value('section', '3q'))
        self.section_combo.setCurrentIndex(section_idx if section_idx >= 0 else 0)
        self.viewer.sim_color_mode = self.color_mode_combo.currentData()
        self.viewer.sim_section_mode = self.section_combo.currentData()
        if getattr(self.viewer, 'projection_overlay', None) is not None:
            self.viewer.projection_overlay.set_section_mode(self.viewer.sim_section_mode)
        visible_val = settings.value('toolpath_visible', True)
        self.toolpath_check.setChecked(str(visible_val).lower() in ('1', 'true'))
        settings.endGroup()
        self._updating = False


class NCViewerWidget(nc_collision_ui.CollisionMixin, QWidget):
    """Viewer-only widget used inside the main tool-list application."""

    # Emitted with the source line index where a clicked process-filter entry begins,
    # so the host window can move the program editor's cursor there.
    process_activated = pyqtSignal(int)
    # Emitted when the dark-mode button (next to the view-cube size slider) is
    # clicked. The host App owns the theme and calls set_dark_mode() back once
    # it has re-themed the rest of the app, so the app-wide setting stays the
    # single source of truth rather than this widget's own QSettings group.
    dark_mode_toggled = pyqtSignal(bool)
    # Emitted with the source line index of a 3D path segment the user clicked
    # on, so the host window can move the program editor's cursor there —
    # same contract as process_activated, just picked from the drawn path
    # itself instead of the process filter list.
    line_activated = pyqtSignal(int)
    # v2.3.3: 소재 적용/해제·PG 매칭 전환처럼 [실시간 형상]을 쓸 수 있는지가 바뀔 때.
    sim_state_changed = pyqtSignal()
    seq_requested = pyqtSignal(int)  # v2.9.6: 충돌 목록에서 고른 실행 위치로 이동
    play_requested = pyqtSignal()    # v2.9.6: 충돌로 멈춘 뒤 [이어서 재생]
    stock_applied = pyqtSignal()     # v2.6.6: 소재 [적용] 직후 — 앱이 PG 매칭·실시간 형상을 자동으로 켠다
    # v2.6.0: 테이블 회전·지난 경로 숨김 옵션이 바뀌었다(설정 창이 따라 간다).
    view_options_changed = pyqtSignal()

    # 3D 캔버스는 앱 라이트/다크 테마와
    # 무관하게 항상 이 어두운 배경을 쓴다 — 경로 선 색이 밝은색 위주라
    # 흰 배경에서는 시인성이 크게 떨어지는 사용자 피드백 반영(v1.5.7).
    _VIEWER_BG = (33, 37, 43, 255)
    # 클릭 판정은 위치 찍기 모드(우클릭 드래그 줌 뒤)에서만 동작한다. 반경을 좁게 두어
    # "근처 다른 라인이 잘못 집히는" 문제를 줄인다(v1.5.7: 4px, 돋보기 3배 렌즈 기준).
    # v2.3.4: 돋보기가 없어져 렌즈 없이 조준하므로 조금 넓힌다 — 대신 드래그 줌으로 이미
    # 확대된 화면에서 찍는다.
    _PICK_RADIUS_PX = 6.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self.settings = QSettings("NC Tool List", "EmbeddedViewer")
        self._dark_mode = False
        self._pick_cache_key = None
        self._pick_world_pts = np.zeros((0, 2, 3), dtype=np.float64)
        self._pick_src_lines = np.zeros((0,), dtype=np.int64)
        # v2.3.4: 위치 찍기 모드(우클릭 드래그 줌 뒤 켜짐) — 켜져 있을 때만 좌클릭이 경로를 찍는다.
        self.pick_mode = False
        self.pick_mode_label = None
        self.machine_specs = self._load_machine_specs()
        self.current_machine_type = migrate_machine_type_name(
            self.settings.value("machine_type", next(iter(self.machine_specs)))
        )
        if self.current_machine_type not in self.machine_specs:
            self.current_machine_type = next(iter(self.machine_specs))

        self.tool_paths = {}
        self.plot_items = {}
        # v2.4.3: 공정별 공구 모양 + 진입 방향 화살표 (공정 키 -> GL 아이템 목록)
        self.tool_marker_items = {}
        self.raw_lines = []
        self.tool_name_map = {}
        # v1.9.0: 형상 시뮬레이션용 공구 값(TYPE/D/FL/R/SIG/PL/SO) — 키는
        # tool_name_map과 같다(T01/T1/1). 밀링 전용, 선반이면 항상 빈 맵.
        self.tool_shape_map = {}
        # v1.10.0: 줄 인덱스 -> 공구 축 방향(월드, 단위벡터). +Z가 아닌 줄만 든다.
        self.line_axis_map = {}
        # v2.2.0: 줄 인덱스 -> (M35 구간 여부, 평면 G17/G18/G19, 나사(G76) 정보 또는 None).
        # 선반 분기에서만 채운다. 나사 정보 = (리드 F, 나사산 높이 mm 또는 0).
        self.line_lathe_map = {}
        self._init_sim_state()
        self.process_tool_map = {}
        self.tool_filter_list = None
        self.last_source_text = None
        self.last_render_signature = None
        self.line_to_coord_map = {}
        self.line_to_tool_map = {}
        self.process_first_line = {}
        # v1.7.6: process_first_line과 같은 키(공정)를 들지만 값은 그 공정이
        # 시작되는 실행 순서(seq_pos) — 재생/방향키가 seq 기준으로 도는
        # 동안 F6/F8·되감기가 공정 경계로 점프할 때 쓴다.
        self.process_first_seq = {}
        self._seq_line_texts = []
        self._process_markers = None      # v2.6.6: {공정: (시작 N 줄 seq, [주석])} — 처음 쓸 때 만든다
        self.modal_state_map = {}
        # v1.7.4: 원본 줄번호(idx) -> 실행 순서(seq_pos). M98/M99 서브프로그램
        # 확장으로 같은 idx가 여러 번 실행되면 마지막 실행의 seq가 남는다
        # (modal_state_map과 같은 "마지막 실행" 계약). 서브프로그램이 없는
        # 파일에서는 seq_pos == idx라 이 맵을 거쳐도 값이 그대로다.
        self.line_to_seq = {}
        # v1.7.6: 위와 같은 idx -> seq 관계지만 "마지막 실행"이 아니라 그
        # 줄이 실행된 **모든** seq를 순서대로 담는다 — 반복 호출(M98 P..
        # L<n>)로 같은 원본 줄이 여러 번 실행됐을 때, 지금 재생 위치에
        # "가장 가까운" 실행 회차를 찾는 데 쓴다(resolve_seq_for_line).
        self.line_to_seq_all = {}
        # v1.7.6: seq_pos -> 원본 줄번호(idx). 재생기가 "다음 seq가 문서의
        # 몇 번째 줄인가"를 물을 때 쓰는 역방향 테이블 — line_sequence
        # 자체를 그대로 저장한 것과 같다(process_nc_lines가 채운다).
        self.seq_to_line = []
        self.modal_timeline = None          # v2.6.4: 재생 바 [모달 정보](nc_modal.ModalTimeline)
        # v1.7.6: 아래 4개는 위 line_to_* 맵들의 "seq 키" 짝이다. 서브프로그램
        # 반복 구간에서 같은 원본 줄(idx)이 여러 번 실행되면 line_to_* 쪽은
        # 마지막 실행 값만 남지만, 이 맵들은 실행 회차마다 다른 키(seq_pos)를
        # 쓰므로 회차별 값이 전부 보존된다. set_cursor_seq()가 이 맵들을
        # 읽어 재생 중 "그 시점의" 좌표/공구/모달/C각을 보여준다.
        self.seq_to_tool_map = {}
        self.seq_to_coord_map = {}
        self.seq_to_modal_state = {}
        self.seq_to_c_rot = {}
        # v1.6.6: 선반 C축 회전 시뮬레이션 — 줄마다 "그 시점에 유효한 C
        # 회전각"(lathe_rotate_c에 넘긴 cc_deg)을 들고 있는다. is_lathe가
        # 아니면 항상 채워지지 않고(get() 기본값 0), 밀링 재생에는 쓰이지
        # 않는다.
        self.line_to_c_rot = {}
        # v1.6.7 가공시간. line_feed_state는 줄마다 "그 줄에서 유효한 이송
        # 상태"(F, 선반 G99 여부, G96/G97 모드, S, G50 상한)를 들고 있고,
        # 나머지 셋은 파싱이 끝난 뒤 _compute_machining_times()가 채운다.
        # v1.7.4: 누적 시간은 seq(실행 순서) 기준으로 쌓는다 — 서브프로그램
        # 반복 구간에서 src_line 기준이면 시간이 되감기는 것처럼 보인다.
        self.line_feed_state = {}
        self.seq_to_elapsed_sec = {}
        self._elapsed_seq_keys = []
        self.process_time_sec = {}
        self.total_time_sec = 0.0
        # v2.2.5: seq -> G4 휴즈 시간(초). 가공시간에 더하고, 자동 재생이 그
        # 줄에서 이 시간만큼 멈춘다.
        self.seq_to_dwell_sec = {}
        self.dynamic_trace_items = []
        self.current_cursor_line = 0
        # "PG 매칭" 모드: 정적 경로를 모두 감추고, 커서가 위치한 공정의 실시간
        # 트레이스만 남겨 프로그램 줄과 경로를 1:1로 대조할 수 있게 한다.
        # 일시적인 확인용 모드라 QSettings에 저장하지 않는다.
        self.pg_match_mode = False
        # v2.5.9: 5축 재생 중 공구 고정·테이블 회전 표시(기본 켜짐, 설정에 기억)
        self.table_rotation_on = str(self.settings.value("table_rotation", "true")).lower() not in ("false", "0")
        self.seq_to_table_rot = {}
        self.seq_table_follow = set()     # v2.6.5: 동시 5축 이동 seq(회전이 재생을 그대로 따른다)
        self._table_rot_keys = []
        # v2.6.0: 테이블 회전은 천천히 따라 돈다. 재생 틱이 table_anim_speed(초당 줄 수)를 걸어 두면
        # 목표 각도를 rotary_speed(°/초) 일정 속도로 따라가고, 걸려 있지 않으면(방향키·클릭 이동) 바로 맞춘다.
        self.table_anim_speed = None
        self.rotary_speed = clamp_rotary_speed(self.settings.value("rotary_speed", ROTARY_SPEED_DEFAULT))
        self.seq_table_hold = {}          # v3.2.0: 경사면이 풀린 구간에서 테이블이 멈춰 있는 각도(table_hold_angles)
        self._lathe_cut_seqs = set()      # v3.2.0: 선반 절삭 이동 seq(C축이 재생을 그대로 따른다)
        self._table_goal = None
        self._table_disp = None
        self._table_anim_start = None     # v2.6.7: 일정 속도 회전 — 시작 각도 / 각도 변화량 / 걸리는 시간 / 지난 시간
        self._table_anim_delta = (0.0, 0.0, 0.0)
        self._table_anim_duration = 0.0
        self._table_anim_elapsed = 0.0
        self._table_anim_clock = 0.0
        self._table_anim_timer = QTimer(self)
        self._table_anim_timer.setInterval(33)
        self._table_anim_timer.timeout.connect(self._table_anim_step)
        self._axis_table_matrix = None
        # v2.6.0: 지난 경로 숨김(기본 꺼짐) — 켜면 재생 중 현재 줄 앞쪽 N블록만 그린다.
        self.trail_hide_on = str(self.settings.value("trail_hide", "false")).lower() in ("true", "1")
        self.trail_blocks = clamp_trail_blocks(self.settings.value("trail_blocks", TRAIL_BLOCKS_DEFAULT))
        # 마우스 감도는 PC/마우스마다 맞는 값이 달라 PG 매칭과 달리 저장한다.
        self._initial_sensitivity = self._load_navigation_sensitivity()
        self._initial_cube_size = self._load_view_cube_size()
        # v2.2.8: 툴패스 선 굵기(%) — 설정 창에서 바꾸고 PC마다 저장한다.
        self.toolpath_line_width_pct = self._load_toolpath_line_width_pct()

        self._build_ui()
        self.set_machine_type(self.current_machine_type, init_camera=True)

    def _load_navigation_sensitivity(self):
        raw = self.settings.value("navigation_sensitivity", DEFAULT_NAVIGATION_SENSITIVITY)
        try:
            value = float(raw)
        except (TypeError, ValueError):
            value = DEFAULT_NAVIGATION_SENSITIVITY
        return max(0.05, min(2.0, value))

    def _load_view_cube_size(self):
        raw = self.settings.value("view_cube_size", DEFAULT_VIEW_CUBE_SIZE)
        try:
            value = int(float(raw))
        except (TypeError, ValueError):
            value = DEFAULT_VIEW_CUBE_SIZE
        return max(60, min(240, value))

    def _load_machine_specs(self):
        raw = self.settings.value("machine_specs", "")
        if raw:
            try:
                saved = json.loads(raw)
                if isinstance(saved, dict):
                    specs = json.loads(json.dumps(DEFAULT_MACHINE_SPECS, ensure_ascii=False))
                    for machine_type, values in saved.items():
                        if isinstance(values, dict):
                            # v1.6.7: 예전 이름으로 저장된 항목은 새 이름으로
                            # 옮겨 받는다(사용자가 고쳐 둔 행정값 보존).
                            # v2.6.5: 저장값에 없는 새 항목(급속 속도 등)은 기본값으로 채운다.
                            name = migrate_machine_type_name(machine_type)
                            merged = dict(specs.get(name, {}))
                            merged.update({str(key): str(value) for key, value in values.items()})
                            specs[name] = merged
                    return specs
            except (TypeError, ValueError):
                pass
        return json.loads(json.dumps(DEFAULT_MACHINE_SPECS, ensure_ascii=False))

    def _save_machine_specs(self):
        self.settings.setValue(
            "machine_specs", json.dumps(self.machine_specs, ensure_ascii=False)
        )
        self.settings.setValue("machine_type", self.current_machine_type)

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        view_bar = QHBoxLayout()
        # v1.6.1: 다크모드 아이콘을 2배로 키우며 행 높이 증가를 최소화하기
        # 위해 상하 여백을 5px -> 0px로 줄였다.
        # v1.6.2: 투영 버튼(3D 화면 오버레이로 이동)과 다크모드 버튼(앱 상단
        # 바로 이동)이 이 행에서 빠져, 남은 감도/큐브 바만 오른쪽에 둔다.
        view_bar.setContentsMargins(6, 0, 6, 0)
        view_bar.addStretch()
        # "감도"/"큐브" 라벨과 슬라이더(바)는 기존(설정 안 된 기본 폰트, 폭
        # 110/90px)의 1.5배로 키웠다(v1.5.8 요청).
        # v1.6.2: "감도" 쪽만 1920x1080에서 너무 크다는 피드백으로 폰트/폭을
        # 40% 줄였다 — 당시 "큐브"는 실제 3D 오리엔테이션 큐브 자체를 손대지
        # 말라는 요청으로 그 슬라이더/라벨(UI 크롬)까지 그대로 뒀었다.
        # v1.6.3: 큐브 UI(라벨/슬라이더 바) 크기가 줄지 않았다는 재요청으로,
        # 감도와 같은 비율로 폰트·바 폭만 줄인다 — 큐브의 기본 픽셀 크기
        # (_initial_cube_size)와 범위(60~240)는 실제 3D 큐브 그래픽 크기를
        # 결정하는 값이라 여기서 손대지 않는다(요청 취지 유지).
        sensitivity_font = QFont("맑은 고딕")
        sensitivity_font.setPointSizeF(14 * CONTROL_SHRINK)
        cube_font = QFont("맑은 고딕")
        cube_font.setPointSizeF(14 * CONTROL_SHRINK)
        sensitivity_label = QLabel("감도")
        sensitivity_label.setFont(sensitivity_font)
        view_bar.addWidget(sensitivity_label)
        self.sensitivity_slider = QSlider(Qt.Horizontal)
        self.sensitivity_slider.setRange(5, 200)
        self.sensitivity_slider.setFixedWidth(shrink(165))
        self.sensitivity_slider.setValue(round(self._initial_sensitivity * 100))
        self.sensitivity_slider.setToolTip("마우스 드래그/휠 회전·확대 감도")
        self.sensitivity_slider.setFocusPolicy(Qt.NoFocus)
        self.sensitivity_slider.valueChanged.connect(self._on_sensitivity_changed)
        view_bar.addWidget(self.sensitivity_slider)
        self.sensitivity_value_label = QLabel("%d%%" % self.sensitivity_slider.value())
        self.sensitivity_value_label.setFont(sensitivity_font)
        self.sensitivity_value_label.setFixedWidth(shrink(57))
        view_bar.addWidget(self.sensitivity_value_label)
        # 감도 값 라벨과 "큐브" 라벨이 커진 폰트/바 폭 탓에 붙어 보이는(겹침)
        # 문제가 있어 그 사이에 여유 간격을 더 준다(v1.5.9 요청).
        view_bar.addSpacing(18)
        cube_label = QLabel("큐브")
        cube_label.setFont(cube_font)
        view_bar.addWidget(cube_label)
        self.view_cube_size_slider = QSlider(Qt.Horizontal)
        # 범위(60~240)와 초기값은 3D 큐브 자체의 실제 픽셀 크기를 그대로
        # 결정하므로 손대지 않는다 — 여기서 줄이는 건 이 슬라이더 바/라벨의
        # 화면 UI 크기뿐이다.
        self.view_cube_size_slider.setRange(60, 240)
        self.view_cube_size_slider.setFixedWidth(shrink(135))
        self.view_cube_size_slider.setValue(self._initial_cube_size)
        self.view_cube_size_slider.setToolTip("방향 큐브 크기")
        self.view_cube_size_slider.setFocusPolicy(Qt.NoFocus)
        self.view_cube_size_slider.valueChanged.connect(self._on_view_cube_size_changed)
        view_bar.addWidget(self.view_cube_size_slider)
        self.view_cube_size_label = QLabel("%dpx" % self.view_cube_size_slider.value())
        self.view_cube_size_label.setFont(cube_font)
        self.view_cube_size_label.setFixedWidth(shrink(57))
        view_bar.addWidget(self.view_cube_size_label)
        # v1.6.2: 다크모드 버튼은 이 행이 아니라 앱 상단 바(About/도움말/모드
        # 버튼 줄)로 옮겨 달라는 요청에 따라, 여기서는 만들어 두기만 하고
        # 레이아웃에는 넣지 않는다. 호스트(App)가 take_dark_mode_button()으로
        # 가져가 자기 상단 바에 배치한다. 가져가지 않으면 숨은 채로 남는다.
        self.dark_mode_button = QPushButton(self)
        self.dark_mode_button.setCheckable(True)
        # 다크/라이트 아이콘이 잘 안 보인다는 요청으로 버튼·아이콘 크기를
        # 키웠다(v1.5.9: 26 -> 36px, v1.6.1: 52px). v1.6.2에서 다른 컨트롤과
        # 같은 비율로 40% 줄인다(52 -> 31px) — 상단 바 버튼 줄에 맞는 높이다.
        self.dark_mode_button.setFixedSize(DARK_MODE_BUTTON_PX, DARK_MODE_BUTTON_PX)
        self.dark_mode_button.setToolTip("다크모드 전환")
        self.dark_mode_button.setFocusPolicy(Qt.NoFocus)
        self.dark_mode_button.setFlat(True)
        self.dark_mode_button.hide()
        self.dark_mode_button.clicked.connect(
            lambda: self.dark_mode_toggled.emit(self.dark_mode_button.isChecked())
        )
        self._refresh_dark_mode_button()
        # "감도 바~큐브 바" 그룹 전체를 오른쪽 끝에서 2cm 정도 안쪽(왼쪽)으로
        # 옮겨 배치한다(v1.5.9 요청) — 그룹 뒤에 고정폭 여백을 둬서 패널
        # 오른쪽 가장자리에서 살짝 띄운다.
        view_bar.addSpacing(round(2 * PX_PER_CM))
        # v2.2.8: 감도·큐브 줄은 3D 화면 위에서 빼고 앱의 ⚙ 설정 창이 대신
        # 보여 준다(사용자 승인 D-2). 슬라이더 자체는 그대로 두고(저장·복원·
        # Alt+휠 연동이 이 위젯에 걸려 있다) 숨긴 컨테이너에만 담는다.
        self.view_controls = QWidget(self)
        self.view_controls.setLayout(view_bar)
        self.view_controls.hide()

        # v1.6.3: "좌표"를 별도 행(QGroupBox, 불투명 배경)이 아니라 3D 화면
        # 왼쪽 위의 반투명 오버레이로 옮긴다 — 그 박스 배경이 3D 화면을
        # 가려 공구 경로가 안 보인다는 피드백 반영. 실제 위젯은 gl_view가
        # 만들어진 뒤 _build_coord_overlay()에서 만든다(self.coord_labels는
        # 거기서 채워진다).

        self.gl_view = OrthographicGLViewWidget()
        self.gl_view.setBackgroundColor(*self._VIEWER_BG)
        self.gl_view.navigation_sensitivity = self._initial_sensitivity
        # v1.6.0: Alt+휠로 감도 슬라이더를 조정할 수 있게 콜백을 연결한다.
        self.gl_view.alt_wheel_callback = self._on_alt_wheel_sensitivity
        layout.addWidget(self.gl_view, 1)
        self._build_view_cube()
        self._build_coord_overlay()
        self._build_projection_overlay()
        self._build_playback_bar()
        self.gl_view.left_clicked.connect(self._on_gl_left_clicked)
        self.gl_view.orbit_pivot_provider = self.orbit_pivot_at
        self.gl_view.right_clicked.connect(self._on_gl_right_clicked)
        self.gl_view.right_drag_zoomed.connect(self._on_gl_right_drag_zoomed)
        self._pick_mode_shortcut = QShortcut(QKeySequence("Escape"), self)
        self._pick_mode_shortcut.setContext(Qt.ApplicationShortcut)
        self._pick_mode_shortcut.activated.connect(lambda: self.set_pick_mode(False))

        # 격자판은 넓은 프로그램에서 시야를 가려 제거했다(v1.5.6) — 방향
        # 기준은 축선(_add_axis_lines)만으로 충분하다.
        self._add_axis_lines()
        # v1.6.1: 화살표를 화면 고정 크기로 유지하려면 카메라가 움직일
        # 때마다(줌 포함) 좌표를 다시 계산해야 한다.
        self.gl_view.camera_changed.connect(self._update_axis_lines_live)

        self.cursor_sphere = gl.GLMeshItem(
            meshdata=gl.MeshData.sphere(rows=10, cols=20, radius=0.5),   # v2.4.5: 거의 안 보일 만큼 작게
            smooth=True,
            color=(1.0, 1.0, 0.0, 1.0),
            shader="shaded",
        )
        self.cursor_sphere.setVisible(False)
        self.gl_view.addItem(self.cursor_sphere)

        # 라인 클릭으로 행 이동했을 때 어느 지점이 집혔는지 잠깐 보여주는
        # 표시(자동재생 커서 표시용 cursor_sphere와는 별개 — 상태를 두고
        # 다투지 않도록 전용 구를 하나 더 둔다).
        self._pick_flash_sphere = gl.GLMeshItem(
            meshdata=gl.MeshData.sphere(rows=10, cols=20, radius=2.6),
            smooth=True,
            color=(1.0, 0.85, 0.15, 1.0),
            shader="shaded",
        )
        self._pick_flash_sphere.setVisible(False)
        self.gl_view.addItem(self._pick_flash_sphere)
        self._pick_flash_timer = QTimer(self)
        self._pick_flash_timer.setSingleShot(True)
        self._pick_flash_timer.setInterval(700)
        self._pick_flash_timer.timeout.connect(lambda: self._pick_flash_sphere.setVisible(False))

    def _build_view_cube(self):
        """Create the corner orientation cube. Any failure here is swallowed —
        losing the cube overlay beats losing the whole 3D viewer on a PC where
        this doesn't work for some reason."""
        try:
            view_cube = ViewCubeWidget(self.gl_view, parent=self.gl_view)
            view_cube.setFixedSize(self._initial_cube_size, self._initial_cube_size)
            self.gl_view.overlay_widget = view_cube
            self.gl_view._reposition_overlay()
            self.gl_view.camera_changed.connect(view_cube.update)
            view_cube.face_clicked.connect(self.set_camera_angles)
            view_cube.raise_()
        except Exception:
            self.gl_view.overlay_widget = None
            view_cube = None
        self.view_cube = view_cube

    def _build_coord_overlay(self):
        """3D 화면 왼쪽 위에 "좌표"(X~C) 오버레이를 만든다(v1.6.3).
        실패해도 뷰어 전체를 잃지 않는다."""
        try:
            coord_overlay = CoordOverlayWidget(self.gl_view)
            self.gl_view.top_left_widgets.append(coord_overlay)
            self.gl_view._reposition_top_left()
            coord_overlay.raise_()
            self.coord_labels = coord_overlay.value_labels
        except Exception:
            coord_overlay = None
            self.coord_labels = {}
        self.coord_overlay = coord_overlay

    def _build_projection_overlay(self):
        """3D 화면 왼쪽 위, 좌표 오버레이 아래에 투영(ISO/XY/XZ/YZ) 오버레이를
        만든다(v1.6.2). 실패해도 뷰어 전체를 잃지 않는다."""
        try:
            overlay = ProjectionOverlayWidget(self.gl_view)
            self.gl_view.top_left_widgets.append(overlay)
            self.gl_view._reposition_top_left()
            overlay.projection_clicked.connect(self.set_camera_projection)
            overlay.pick_toggled.connect(self.set_pick_mode)
            overlay.shape_toggled.connect(self._on_shape_button_toggled)
            overlay.section_changed.connect(self._on_section_button)
            overlay.set_section_mode(self._saved_section_mode())
            overlay.set_table_checked(self.table_rotation_on)
            overlay.table_toggled.connect(self._on_table_rotation_toggled)
            overlay.trail_toggled.connect(self.set_trail_hide)
            overlay.trail_blocks_changed.connect(self.set_trail_blocks)
            overlay.rotary_speed_changed.connect(self.set_rotary_speed)
            overlay.set_rotary_speed(self.rotary_speed)
            overlay.more_toggled.connect(self._on_more_options_toggled)
            overlay.set_trail_state(self.trail_hide_on, self.trail_blocks)
            if str(self.settings.value("overlay_more_open", "false")).lower() in ("true", "1"):
                overlay.set_more_expanded(True)
            self.sim_state_changed.connect(self._sync_shape_button)
            # v1.6.5: 선반 전용 "드래그줌" 버튼 <-> gl_view의 실제 상태를
            # 양방향으로 맞춘다(버튼 클릭 -> gl_view 활성화, 드래그 확정 후
            # 자동 해제 -> 버튼 체크 해제).
            overlay.drag_zoom_toggled.connect(self.gl_view.set_drag_zoom_active)
            self.gl_view.drag_zoom_state_changed.connect(overlay.set_drag_zoom_checked)
            overlay.raise_()
            self.gl_view.options_dock_widget = overlay.dock
            overlay.dock.show()
            overlay._fit_to_contents()
        except Exception:
            overlay = None
        self.projection_overlay = overlay
        # 저장된 장비가 이미 선반이면 처음부터 선반용 버튼으로 띄운다(v1.6.4).
        if overlay is not None:
            try:
                overlay.set_lathe_mode(self.is_lathe_mode())
            except Exception:
                pass

    def _on_modal_info_toggled(self, expanded):
        try:
            self.settings.setValue("modal_info_open", "true" if expanded else "false")
        except Exception:
            pass
        if expanded:
            self._update_modal_info(getattr(self, "current_seq", 0))

    def _update_modal_info(self, seq):
        """v2.6.4: 재생 위치의 주축 · 이송 · G/M 모달과 지금 공구를 재생 바에 보인다."""
        bar = getattr(self, "playback_bar", None)
        timeline = getattr(self, "modal_timeline", None)
        if bar is None:
            return
        try:
            if timeline is None:
                state, changed = nc_modal.empty_state(), frozenset()
                lathe = self.is_lathe_mode()
            else:
                state, changed = timeline.at(seq)
                lathe = timeline.lathe
            bar.set_modal_state(state, changed, lathe)
            # v2.6.6: 공정 시작 N 줄부터 그 공정의 공구·주석을 보인다(공구 교체 줄 도착 전에도).
            key = self.process_key_at(seq) or self.seq_to_tool_map.get(seq)
            number, name = self._tool_number_and_name(key)
            comments = self.process_markers().get(key, (0, []))[1] if key else []
            bar.set_tool_text(number, name, comments)
        except Exception:
            pass

    def process_markers(self):
        """{공정 키: (시작 N 줄 seq, [주석 최대 2개])} — 공구 교체 줄 위쪽 첫 N 시퀀스(v2.6.6)."""
        if self._process_markers is None:
            markers = {}
            ordered = sorted(self.process_first_seq.items(), key=lambda kv: kv[1])
            floor = -1
            for key, change_seq in ordered:
                if key == "Initial":
                    markers[key] = (0, [])
                else:
                    markers[key] = nc_process_marker.find_process_marker(
                        self._seq_line_texts, change_seq, floor)
                floor = change_seq
            self._process_markers = markers
        return self._process_markers

    def process_marker_list(self, processes=None):
        """시작 N 줄 seq 순서의 [(seq, 공정 키)]. processes가 있으면 그 공정만."""
        items = [(seq, key) for key, (seq, _c) in self.process_markers().items()
                 if processes is None or key in processes]
        items.sort()
        return items

    def process_key_at(self, seq):
        """이 재생 위치가 속한 공정(= 시작 N 줄이 seq 이하인 마지막 공정). 없으면 None."""
        found = None
        for marker_seq, key in self.process_marker_list():
            if marker_seq <= seq:
                found = key
            else:
                break
        return found

    def _tool_number_and_name(self, tool_no):
        if not tool_no:
            return "", ""
        match = re.search(r"T(\d+)", str(tool_no), re.I)
        if not match:
            return str(tool_no), ""
        number = int(match.group(1))
        if self.is_lathe_mode():
            return "T%04d" % number if number >= 100 else "T%02d" % number, ""
        name = (self.tool_name_map.get("T%02d" % number) or self.tool_name_map.get("T%d" % number)
                or self.tool_name_map.get(str(number)) or "")
        return "T%02d" % number, name

    def _on_more_options_toggled(self, expanded):
        """[>>] 옵션 줄을 펼쳤는지 기억한다(기본 접힘)."""
        try:
            self.settings.setValue("overlay_more_open", "true" if expanded else "false")
        except Exception:
            pass

    def _build_playback_bar(self):
        """PG 매칭 자동 재생 컨트롤 바를 만든다. 실패해도 뷰어 전체를 잃지 않는다."""
        try:
            bar = PlaybackBarWidget(self.gl_view)
            self.gl_view.bottom_bar_widget = bar
            coord_overlay = getattr(self, "coord_overlay", None)
            if coord_overlay is not None:
                bar.set_coord_widget(coord_overlay)
            # v2.6.4: [모달 정보] 펼침 상태 기억(기본 접힘).
            try:
                bar.set_modal_expanded(str(self.settings.value("modal_info_open", "false")).lower() == "true")
            except Exception:
                pass
            bar.modal_toggled.connect(self._on_modal_info_toggled)
            self.gl_view._reposition_bottom_bar()
            bar.raise_()
        except Exception:
            self.gl_view.bottom_bar_widget = None
            bar = None
        self.playback_bar = bar

    # -- 우클릭 드래그 줌 / 위치 찍기 모드 (v2.3.4) ------------------------------
    _PICK_LABEL_STYLE = (
        'QLabel { background: rgba(18,19,21,210); color: #ffd640;'
        ' border-radius: 4px; padding: 4px 8px; }')

    def _on_gl_right_drag_zoomed(self):
        self.set_pick_mode(True)

    def _on_gl_right_clicked(self, _x, _y):
        """끌지 않은 우클릭 — 위치 찍기 모드를 끈다(D-2)."""
        self.set_pick_mode(False)

    def set_pick_mode(self, enabled):
        """위치 찍기 모드를 켜고 끈다. 켜져 있으면 왼쪽 위에 안내를 띄운다."""
        enabled = bool(enabled)
        if enabled == self.pick_mode:
            return
        self.pick_mode = enabled
        overlay = getattr(self, "projection_overlay", None)
        if overlay is not None:
            overlay.set_pick_checked(enabled)
        label = self.pick_mode_label
        widgets = self.gl_view.top_left_widgets
        if enabled:
            if label is None:
                label = QLabel(self.gl_view)
                label.setStyleSheet(self._PICK_LABEL_STYLE)
                label.setText('위치 찍기: 경로를 클릭하면 프로그램 줄로 이동 (Esc 끝)')
                label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
                label.adjustSize()
                self.pick_mode_label = label
            if label not in widgets:
                widgets.insert(0, label)
            label.show()
            label.raise_()
        elif label is not None:
            label.hide()
            if label in widgets:
                widgets.remove(label)
        self.gl_view._reposition_top_left()

    def _on_gl_left_clicked(self, x, y):
        # 라인 픽킹은 위치 찍기 모드(우클릭 드래그 줌 뒤, v2.3.4)에서만 동작한다 — 꺼진
        # 상태에서는 순수 카메라 조작(좌클릭 드래그로 궤도 회전)만 한다. 아무 때나 찍히면
        # 회전하려다 근처 라인으로 커서가 넘어가던 문제(v1.5.6)가 다시 생긴다.
        if not self.pick_mode:
            return
        line_index = self.pick_source_line(x, y)
        if line_index is None:
            return
        self._flash_pick(line_index)
        self.line_activated.emit(line_index)

    def _flash_pick(self, line_index):
        pt = self.line_to_coord_map.get(line_index)
        if pt is None:
            return
        self._pick_flash_sphere.resetTransform()
        self._pick_flash_sphere.translate(pt[0], pt[1], pt[2])
        self._pick_flash_sphere.setVisible(True)
        self._pick_flash_timer.start()

    def _collect_pick_segments(self, path_data, segments, lines, seq_limit=None):
        """path_data를 (세계좌표 선분, 도착 지점 src_line) 쌍으로 뽑아
        segments/lines에 이어붙인다. seq_limit이 주어지면 그 실행 순서를
        넘는 지점부터는 _render_segments()와 똑같이 잘라낸다 — 클릭 판정
        대상이 실제로 화면에 그려진 구간과 정확히 일치해야 하기 때문이다.

        v1.7.4: 자르는 기준은 seq(실행 순서)지만, 클릭으로 되돌려주는
        값은 여전히 src_line(원본 줄번호)이다 — 에디터가 그 줄로 이동하는
        데 쓰는 값이라 실행 순서가 아니라 원본 줄번호여야 한다."""
        previous_pt = None
        for node in path_data:
            src_line = node.get("src_line", -1)
            if seq_limit is not None and node.get("seq", -1) > seq_limit:
                break
            if not node.get("valid"):
                previous_pt = None
                continue
            pt = node.get("pt")
            if pt is None:
                previous_pt = None
                continue
            if previous_pt is not None:
                segments.append((previous_pt, pt))
                lines.append(int(src_line))
            previous_pt = pt

    def _pick_cache_scope_key(self):
        """현재 화면에 실제로 그려진 경로 범위를 식별하는 키. PG 매칭
        모드에서는 커서 라인이 바뀔 때마다(= 진행된 구간이 늘어날 때마다)
        픽 캐시도 함께 갱신되어야 한다."""
        if self.pg_match_mode:
            return (
                self.last_render_signature, True, self.current_cursor_line,
                frozenset(self.selected_tools()),
            )
        return (self.last_render_signature, False, frozenset(self.selected_tools()))

    def _build_pick_cache(self):
        """화면에 실제로 그려진 경로만, 클릭 판정에 쓸 (세계좌표 선분, 도착
        지점의 src_line) 목록으로 미리 뽑아 둔다. 일반 모드에서는 필터로
        선택된 공정들의 정적 경로 전체가 대상이고, PG 매칭 모드에서는
        커서가 위치한 공정의 커서 이전(진행된) 구간만 대상이다 — 그 외
        구간이나 다른 공정의 경로는 화면에 보이지 않으므로 클릭으로 집혀서도
        안 된다(v1.5.7: 진행 중인 필터와 다른 값의 공구경로가 잘못 집히던
        문제 수정). set_source_text로 새로 그리거나 필터 선택/커서 위치가
        바뀌면 pick_source_line()이 자동으로 다시 만든다."""
        segments = []
        lines = []
        if self.pg_match_mode:
            current_tool = self.line_to_tool_map.get(self.current_cursor_line)
            if current_tool and current_tool in self.tool_paths and self._tool_selected(current_tool):
                seq_limit = self.line_to_seq.get(
                    self.current_cursor_line, self.current_cursor_line
                )
                self._collect_pick_segments(
                    self.tool_paths[current_tool], segments, lines,
                    seq_limit=seq_limit,
                )
        else:
            selected = self.selected_tools()
            for tool, path_data in self.tool_paths.items():
                if tool not in selected:
                    continue
                self._collect_pick_segments(path_data, segments, lines)
        if segments:
            self._pick_world_pts = np.array(segments, dtype=np.float64)
            self._pick_src_lines = np.array(lines, dtype=np.int64)
        else:
            self._pick_world_pts = np.zeros((0, 2, 3), dtype=np.float64)
            self._pick_src_lines = np.zeros((0,), dtype=np.int64)
        self._pick_cache_key = self._pick_cache_scope_key()

    def pick_source_line(self, view_x, view_y, radius_px=None):
        """gl_view 위의 논리 픽셀 좌표 (view_x, view_y)에서 radius_px 안에 있는
        가장 가까운 경로 선분을 찾아 그 도착 지점의 src_line을 반환한다.
        없으면 None."""
        radius_px = self._PICK_RADIUS_PX if radius_px is None else radius_px
        hit = self._nearest_pick_segment(view_x, view_y)
        if hit is None or hit[1] > radius_px:
            return None
        return int(self._pick_src_lines[hit[0]])

    # v2.3.5: 좌드래그 회전 중심을 잡을 때 경로를 찾는 반경(px). 위치 찍기보다 넉넉하게 둔다.
    _ORBIT_PIVOT_RADIUS_PX = 24.0

    def orbit_pivot_at(self, view_x, view_y, radius_px=None):
        """화면 점 근처(radius_px 안)의 그려진 경로 위 월드 지점 — 좌드래그 회전 중심.
        없으면 None(그때는 gl_view가 현재 중심 깊이의 화면 지점을 쓴다)."""
        radius_px = self._ORBIT_PIVOT_RADIUS_PX if radius_px is None else radius_px
        hit = self._nearest_pick_segment(view_x, view_y)
        if hit is None or hit[1] > radius_px:
            return None
        index, _dist, t = hit
        p0, p1 = self._pick_world_pts[index]
        return p0 + (p1 - p0) * t

    def _nearest_pick_segment(self, view_x, view_y):
        """화면 점에서 가장 가까운 그려진 경로 선분 (번호, 화면 거리 px, 선분 위 비율 t).
        경로가 없으면 None. 직교 투영이라 화면 위 비율 t가 월드 선분 위 비율과 같다."""
        key = self._pick_cache_scope_key()
        if key != self._pick_cache_key:
            self._build_pick_cache()
        if self._pick_world_pts.shape[0] == 0:
            return None

        viewport = self.gl_view.getViewport()
        width, height = max(1, viewport[2]), max(1, viewport[3])
        mvp = self.gl_view.projectionMatrix(viewport, viewport) * self.gl_view.viewMatrix()
        # QMatrix4x4는 열(column) 우선으로 저장되므로, column(i)들을 모아
        # 전치(.T)하면 통상적인 "M @ 열벡터" 규약의 4x4 행렬이 된다.
        cols = [mvp.column(i) for i in range(4)]
        m = np.array([[c.x(), c.y(), c.z(), c.w()] for c in cols]).T

        pts = self._pick_world_pts.reshape(-1, 3)
        ones = np.ones((pts.shape[0], 1), dtype=np.float64)
        homogeneous = np.concatenate([pts, ones], axis=1)
        mapped = homogeneous @ m.T
        w = mapped[:, 3]
        w_safe = np.where(w == 0, 1.0, w)
        ndc_x = mapped[:, 0] / w_safe
        ndc_y = mapped[:, 1] / w_safe
        screen_x = (ndc_x + 1.0) / 2.0 * width
        screen_y = (1.0 - ndc_y) / 2.0 * height
        screen = np.stack([screen_x, screen_y], axis=1).reshape(-1, 2, 2)

        p0, p1 = screen[:, 0, :], screen[:, 1, :]
        d = p1 - p0
        denom = d[:, 0] ** 2 + d[:, 1] ** 2
        denom_safe = np.where(denom == 0, 1.0, denom)
        t = np.clip(
            ((view_x - p0[:, 0]) * d[:, 0] + (view_y - p0[:, 1]) * d[:, 1]) / denom_safe,
            0.0, 1.0,
        )
        closest_x = p0[:, 0] + t * d[:, 0]
        closest_y = p0[:, 1] + t * d[:, 1]
        dist = np.sqrt((closest_x - view_x) ** 2 + (closest_y - view_y) ** 2)
        point_dist = np.sqrt((p0[:, 0] - view_x) ** 2 + (p0[:, 1] - view_y) ** 2)
        dist = np.where(denom == 0, point_dist, dist)

        best = int(np.argmin(dist))
        return best, float(dist[best]), float(0.0 if denom[best] == 0 else t[best])

    def _on_sensitivity_changed(self, percent):
        ratio = max(0.05, min(2.0, percent / 100.0))
        self.gl_view.navigation_sensitivity = ratio
        self.sensitivity_value_label.setText("%d%%" % percent)
        self.settings.setValue("navigation_sensitivity", ratio)

    def _on_alt_wheel_sensitivity(self, delta):
        # v1.6.0: 화면에서 Alt+휠로 감도 바를 조정한다. 슬라이더 값을 바꾸면
        # valueChanged가 _on_sensitivity_changed를 호출해 실제 감도 반영/저장까지
        # 기존 로직을 그대로 재사용한다.
        step = 5 if delta > 0 else -5
        new_value = self.sensitivity_slider.value() + step
        new_value = max(self.sensitivity_slider.minimum(), min(self.sensitivity_slider.maximum(), new_value))
        self.sensitivity_slider.setValue(new_value)

    def _on_view_cube_size_changed(self, size):
        self.view_cube_size_label.setText("%dpx" % size)
        self.settings.setValue("view_cube_size", size)
        if self.view_cube is not None:
            self.view_cube.setFixedSize(size, size)
            self.gl_view._reposition_overlay()
            self.view_cube.update()
        # v1.6.0: 원점 화살표 길이를 큐브 크기에 맞춰 다시 계산한다.
        self._add_axis_lines()

    def _refresh_dark_mode_button(self):
        # v2.5.6: 상단바가 다시 테마를 따라가는 흑연색 한 줄이 됐다(남색 고정 제목 줄 폐지).
        # 그래서 아이콘 색도 테마에 맞춘다 — 다크일 때는 밝은 회색, 라이트일 때는 어두운 회색.
        # (v1.6.3의 "항상 밝게" 고정은 항상 어두운 남색 바 때문이었다.)
        icon_color = "#e6e9ee" if self._dark_mode else "#4a5561"
        # v1.5.9: 아이콘이 잘 안 보인다는 요청으로 26px로 확대.
        # v1.6.1: 다시 정확히 2배인 52px로 확대(소스 픽스맵도 같이 키워야
        # 확대해도 흐려지지 않는다).
        # v1.6.2: 상단 바로 옮기며 다른 컨트롤과 같은 비율로 40% 줄인다.
        size = DARK_MODE_BUTTON_PX
        icon = sun_icon(icon_color, size=size) if self._dark_mode else moon_icon(icon_color, size=size)
        self.dark_mode_button.setIcon(icon)
        self.dark_mode_button.setIconSize(QSize(size, size))
        with QSignalBlocker(self.dark_mode_button):
            self.dark_mode_button.setChecked(self._dark_mode)

    def take_dark_mode_button(self, new_parent):
        """다크모드 버튼을 앱 상단 바(new_parent)로 옮긴다(v1.6.2 요청).

        호스트 App이 자기 top_bar 레이아웃에 이 버튼을 addWidget()하기 직전에
        호출한다 — setParent() 후에도 시그널 연결과 상태는 그대로 유지된다."""
        self.dark_mode_button.setParent(new_parent)
        self.dark_mode_button.show()
        return self.dark_mode_button

    def set_dark_mode(self, enabled):
        """App(NC_Tool_List.py)이 다크모드 토글 시(또는 시작 시 저장된 값으로)
        호출한다 — 이 위젯 자체는 상태를 저장하지 않고 항상 App이 넘겨주는
        값을 그대로 반영만 한다. 3D 캔버스 배경은 테마와 무관하게 항상
        어둡게 고정되어 있으므로(v1.5.7) 여기서는 토글 버튼 아이콘만 갱신한다."""
        self._dark_mode = bool(enabled)
        self._refresh_dark_mode_button()

    # v1.6.0: 원점 표기를 원점을 관통하는 양방향 무한선 대신, +X/+Y/+Z
    # 방향으로만 뻗는 화살표로 바꾼다.
    # v1.6.1: 길이를 큐브 크기(px) 자체와 "화면상 같은 크기"로 보이도록
    # 바꾼다 — 직교 투영에서는 화면 픽셀당 월드 단위가 화면 전체에서
    # 균일하므로, 큐브 크기(px)에 그 값을 곱하면 줌 정도와 무관하게
    # 화살표가 항상 큐브와 같은 픽셀 크기로 보인다.
    _AXIS_ARROW_HEAD_RATIO = 0.12
    _AXIS_LABELS = ("X", "Y", "Z")
    # 선반은 축을 스왑해서 그리므로(월드 X = 기계 Z, 월드 Z = 기계 X) 화살표
    # 문자도 그에 맞춰 바꾼다. 남는 월드 Y는 주축 회전 C축이다(v1.6.4).
    _LATHE_AXIS_LABELS = ("Z", "C", "X")
    # 문자를 바꾸면 색도 같이 따라가야 한다 — 좌표 오버레이가 X를 빨강, Z를
    # 파랑, C를 청록으로 쓰므로 화살표도 "글자에 맞는 색"이 되도록 맞춘다.
    # (그러지 않으면 수평 화살표가 "Z"인데 빨강이라 밀링과 헷갈린다.)
    _LATHE_AXIS_COLORS = (
        (0.2, 0.2, 1.0, 0.9),    # 월드 X = 기계 Z -> 파랑
        (0.13, 0.6, 0.6, 0.9),   # 월드 Y = 주축 회전 C -> 청록
        (1.0, 0.2, 0.2, 0.9),    # 월드 Z = 기계 X(지름) -> 빨강
    )
    _AXIS_DIRECTIONS = (
        ((1.0, 0.0, 0.0), (1.0, 0.2, 0.2, 0.9), ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0))),
        ((0.0, 1.0, 0.0), (0.2, 1.0, 0.2, 0.9), ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0))),
        ((0.0, 0.0, 1.0), (0.2, 0.2, 1.0, 0.9), ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0))),
    )

    def _screen_units_per_pixel(self):
        opts = getattr(self.gl_view, "opts", None)
        if not opts:
            return 1.0
        try:
            distance = max(float(opts.get("distance", 200.0)), 1.0)
            fov = max(float(opts.get("fov", 60.0)), 1.0)
        except (TypeError, ValueError):
            return 1.0
        height_px = max(self.gl_view.height(), 1)
        return 2.0 * distance * tan(radians(fov) / 2.0) / height_px

    def _axis_cube_size_px(self):
        slider = getattr(self, "view_cube_size_slider", None)
        return slider.value() if slider is not None else self._initial_cube_size

    def _axis_arrow_length(self):
        return self._axis_cube_size_px() * self._screen_units_per_pixel()

    def _axis_label_font(self):
        # ViewCubeWidget._paint()의 면 라벨 폰트 크기와 같은 비율(큐브
        # half-extent의 7.2/26.0배)을 써서, 원점 화살표의 축 문자가 큐브
        # 라벨과 같은 크기로 보이고 큐브 크기 조정에 함께 반응하게 한다.
        cube_px = self._axis_cube_size_px()
        half = (cube_px / 2.0) * 0.65
        point_size = max(6.0, half * (7.2 / 26.0))
        font = QFont("맑은 고딕")
        font.setPointSizeF(point_size)
        return font

    def _remove_axis_lines(self):
        for item in getattr(self, "_axis_items", []):
            self.gl_view.removeItem(item)
        self._axis_items = []
        self._axis_label_items = []

    def is_lathe_mode(self):
        """현재 선택된 장비가 선반인가(v1.6.4)."""
        return is_lathe_machine(getattr(self, "current_machine_type", ""))

    def current_axis_labels(self):
        return self._LATHE_AXIS_LABELS if self.is_lathe_mode() else self._AXIS_LABELS

    def current_axis_colors(self):
        if self.is_lathe_mode():
            return self._LATHE_AXIS_COLORS
        return tuple(color for _direction, color, _wings in self._AXIS_DIRECTIONS)

    def _add_axis_lines(self):
        self._remove_axis_lines()
        length = self._axis_arrow_length()
        head_len = length * self._AXIS_ARROW_HEAD_RATIO
        font = self._axis_label_font()
        for (direction, _default_color, wing_axes), color, label in zip(
            self._AXIS_DIRECTIONS, self.current_axis_colors(), self.current_axis_labels()
        ):
            d = np.array(direction)
            tip = d * length
            # v1.6.1: 선 굵기를 기존의 2배로 키운다(2.0 -> 4.0).
            shaft = gl.GLLinePlotItem(
                pos=np.array([[0.0, 0.0, 0.0], tip]), color=color, width=4.0, antialias=True
            )
            self.gl_view.addItem(shaft)
            self._axis_items.append(shaft)
            # 화살촉: 끝점에서 진행 방향의 반대 + 옆(대각선) 방향으로 짧은
            # 선 4개를 그려 어느 각도에서 봐도 화살표처럼 보이게 한다.
            for wing_axis in wing_axes:
                w = np.array(wing_axis)
                for sign in (1.0, -1.0):
                    wing_dir = -d + sign * w
                    norm = np.linalg.norm(wing_dir)
                    if norm > 1e-9:
                        wing_dir = wing_dir / norm
                    head = gl.GLLinePlotItem(
                        pos=np.array([tip, tip + wing_dir * head_len]),
                        color=color, width=4.0, antialias=True,
                    )
                    self.gl_view.addItem(head)
                    self._axis_items.append(head)
            # v1.6.1: 화살표 끝에 X/Y/Z 축 문자를 표기한다.
            text_color = tuple(int(max(0.0, min(1.0, c)) * 255) for c in color[:3])
            label_pos = tip + d * (length * 0.06)
            text_item = gl.GLTextItem(pos=label_pos, text=label, color=text_color, font=font)
            self.gl_view.addItem(text_item)
            self._axis_items.append(text_item)
            self._axis_label_items.append(text_item)
        # v2.6.0: 다시 만든 축 표기에도 지금의 테이블 회전을 건다.
        try:
            self._apply_table_rotation(getattr(self, "current_seq", 0))
        except AttributeError:
            pass

    def _update_axis_lines_live(self):
        """카메라가 움직일 때(줌 포함) 호출된다. 화살표를 화면 고정
        크기로 유지하려면 매 프레임 좌표를 다시 계산해야 하므로, 아이템을
        지웠다 새로 만들지 않고 기존 아이템의 좌표만 갱신해 드래그 중
        끊김 없이 갱신한다."""
        axis_items = getattr(self, "_axis_items", None)
        label_items = getattr(self, "_axis_label_items", None)
        if not axis_items or not label_items:
            return
        length = self._axis_arrow_length()
        head_len = length * self._AXIS_ARROW_HEAD_RATIO
        font = self._axis_label_font()
        self._refresh_tool_marker()      # 진입 방향 화살표는 원점 표기의 50%로 같이 따라간다
        index = 0
        for (direction, _color, wing_axes), label_item in zip(self._AXIS_DIRECTIONS, label_items):
            d = np.array(direction)
            tip = d * length
            axis_items[index].setData(pos=np.array([[0.0, 0.0, 0.0], tip]))
            index += 1
            for wing_axis in wing_axes:
                w = np.array(wing_axis)
                for sign in (1.0, -1.0):
                    wing_dir = -d + sign * w
                    norm = np.linalg.norm(wing_dir)
                    if norm > 1e-9:
                        wing_dir = wing_dir / norm
                    axis_items[index].setData(pos=np.array([tip, tip + wing_dir * head_len]))
                    index += 1
            label_pos = tip + d * (length * 0.06)
            if self._axis_table_matrix is not None:
                label_pos = self._axis_table_matrix @ label_pos      # v2.6.0: 축 원점 표기도 테이블과 같이 돈다
            label_item.setData(pos=label_pos, font=font)
            # 문자 아이템도 axis_items 안의 한 칸을 차지하므로(shaft + 4개
            # 화살촉 + 문자 = 축 하나당 6개), 다음 축으로 넘어가기 전에
            # 인덱스를 그만큼 건너뛰어야 한다.
            index += 1

    def attach_tool_filter(self, list_widget):
        if self.tool_filter_list is not None:
            try:
                self.tool_filter_list.itemSelectionChanged.disconnect(self.update_visible_paths)
            except TypeError:
                pass
            try:
                self.tool_filter_list.itemClicked.disconnect(self._on_tool_filter_item_clicked)
            except TypeError:
                pass
        self.tool_filter_list = list_widget
        self.tool_filter_list.setSelectionMode(QAbstractItemView.MultiSelection)
        self.tool_filter_list.itemSelectionChanged.connect(self.update_visible_paths)
        # A user click (not a programmatic 전체/해제 selection) also jumps the program
        # editor to where that process starts.
        self.tool_filter_list.itemClicked.connect(self._on_tool_filter_item_clicked)
        self._refresh_tool_filter()

    def _on_tool_filter_item_clicked(self, item):
        # v2.3.9: 클릭해서 선택(켜짐)할 때만 그 공정 위치로 이동한다. 켜진 항목을 눌러
        # 끄면 그냥 꺼지고, 프로그램 위치는 마지막 선택 위치 그대로 둔다.
        if not item.isSelected():
            return
        process_key = item.data(Qt.UserRole)
        line_index = self.process_first_line.get(process_key)
        if line_index is not None:
            self.process_activated.emit(line_index)

    def set_tool_name_map(self, tool_name_map):
        self.tool_name_map = dict(tool_name_map or {})
        self._refresh_tool_filter(keep_selection=True)

    def set_source_text(self, text, tool_name_map=None, tool_shape_map=None):
        previous_tool_name_map = dict(self.tool_name_map)
        previous_shape_map = self.tool_shape_map
        if tool_name_map is not None:
            self.tool_name_map = dict(tool_name_map)
        if tool_shape_map is not None:
            self.tool_shape_map = dict(tool_shape_map)
        text = text or ""
        signature = self._render_signature(text)
        if signature == self.last_render_signature:
            if previous_tool_name_map != self.tool_name_map:
                self._refresh_tool_filter(keep_selection=True)
            if self.is_lathe_mode() and previous_shape_map != self.tool_shape_map:
                # v2.2.0: 프로그램은 그대로인데 툴리스트의 공구 값(인선·T·D·R ...)만 바뀌었다 —
                # 선반 시뮬레이션은 그 값으로 공구 단면을 만들므로 다시 만들어 다시 깎는다.
                self._rebuild_sim_nodes()
                self._sim_recompute_for_selection()
                self._sim_request_mesh_refresh(force=True)
            elif previous_shape_map != self.tool_shape_map:
                self.holder_specs_changed()         # v2.9.6: SO·홀더 이름만 바뀐 경우
            self.set_cursor_line(self.current_cursor_line)
            return False
        self.last_source_text = text
        self.raw_lines = text.splitlines()
        # v2.4.7: 뷰어에서 편집해 다시 그릴 때, 사용자가 고른 공정만 보던 상태(일부 선택)를 지켜서
        # 전체가 다시 선택돼 모든 경로가 보이는 일이 없게 한다.
        self._restore_filter_keys = self._partial_filter_selection()
        try:
            self.process_nc_lines(self.raw_lines)
        finally:
            self._restore_filter_keys = None
        self.last_render_signature = signature
        # v2.4.2: 다시 그리면 투영 뷰 버튼(파란 활성)은 풀린다. 위치 찍기는 유지.
        overlay = getattr(self, "projection_overlay", None)
        if overlay is not None:
            overlay.set_projection_checked(None)
        self._rebuild_sim_nodes()
        self.request_collision_check()
        self.set_cursor_line(self.current_cursor_line)
        return True

    def clear(self):
        self.last_source_text = ""
        self.last_render_signature = None
        self.raw_lines = []
        self._clear_path_items()
        self.gl_view.scene_radius = 0.0
        self.tool_paths.clear()
        self.plot_items.clear()
        self.process_tool_map.clear()
        self.line_to_coord_map.clear()
        self.line_to_tool_map.clear()
        self.process_first_line.clear()
        self.process_first_seq.clear()
        self._seq_line_texts = []
        self._process_markers = None
        self.modal_state_map.clear()
        self.line_to_seq.clear()
        self.line_to_seq_all.clear()
        self.seq_to_line = []
        self.modal_timeline = None
        self.seq_to_tool_map.clear()
        self.seq_to_coord_map.clear()
        self.seq_to_modal_state.clear()
        self.seq_to_c_rot.clear()
        self.line_to_c_rot.clear()
        self.current_cursor_line = 0
        self._refresh_tool_filter()
        self._set_coordinate_labels(("0.000",) * 6)
        self._sim_cancel_job()
        self._reset_sim_stock_progress()
        self.sim_seg = None
        self._sim_seq_keys = np.zeros(0, dtype=np.int64)
        self._sim_snap_positions = np.zeros(0, dtype=np.int64)
        self._sim_tool_shapes = {}
        self._sim_tools = []
        self._sim_excluded = set()

    def _render_signature(self, text):
        specs = tuple(sorted(self.machine_specs.get(self.current_machine_type, {}).items()))
        return (text, self.current_machine_type, specs)

    # ---------------------------------------------------------------- v1.9.0
    # 밀링 3축 형상 가공 시뮬레이션(공구 형상 · STOCK · Z-map 절삭 · STL).
    # 계산은 nc_sim.py(순수 numpy, numba가 있으면 가속)에 맡기고, 여기서는
    # 툴패스 → 절삭 세그먼트 변환, 공정 선택과의 연동, 백그라운드 계산(v1.9.2),
    # 메쉬 표시만 담당한다. 선반 모드에서는 항상 꺼져 있다
    # (LATHE_MODE_GUIDELINES.md — 밀링 툴패스와 완전 분리).
    # 이 개수 이하의 선분은 UI 스레드에서 바로 계산한다(스레드 준비 비용이 더 큼).
    _SIM_SYNC_SEGMENTS = 300
    # v2.3.3: PG 매칭 [실시간 형상] — 화면 메쉬는 이 간격(ms)보다 자주 다시 그리지 않고(D-3),
    # 재생 배속은 상한(줄/초)으로 묶는다(D-4). 5축·경사면(복셀)과 선반은 더 무겁다.
    SIM_LIVE_MESH_INTERVAL_MS = 200
    SIM_LIVE_MESH_INTERVAL_MS_SAFE = 500
    SIM_LIVE_SPEED_CAP = 200
    SIM_LIVE_SPEED_CAP_HEAVY = 50
    # 복셀 소재(5축·경사면·턴밀)는 메쉬 만들기가 수백 ms~1.5초라, 재생 중에는 표면 사각형을
    # 이 상한으로 거칠게 그리고 움직임이 멈추면(SIM_LIVE_SETTLE_MS 뒤) 원래 품질로 다시 그린다.
    # 다음 갱신까지는 지난 갱신 시간의 SIM_LIVE_MESH_COST_FACTOR배 이상 쉰다(화면이 멈춰 있는
    # 시간을 1/3 이하로).
    SIM_LIVE_VOXEL_QUADS_MAX = 100_000
    SIM_LIVE_SETTLE_MS = 600
    SIM_LIVE_MESH_COST_FACTOR = 2.0
    _SIM_SYNC_SEGMENTS_3D = 8
    # v3.3.0: 솔리드 소재는 재생이 계산을 기다리지 않게, 재생 중에는 가벼운 기본 엔진 형상을 깎아 보이고
    # 멈추면 솔리드로 채운다. 솔리드가 한 틱에 이 시간(초) 안에 끝나는 느린 배속이면 솔리드 그대로 쓴다.
    SIM_LIVE_SOLID_BUDGET = 0.015
    SIM_LIVE_LIGHT_VOXELS = 1_500_000
    SIM_LIVE_LIGHT_LAG_SEC = 2.0          # 가벼운 형상이 재생보다 이만큼 넘게 뒤처지면 재생이 기다린다
    SIM_KEEP_JOB_SEGMENTS = 200           # 앞으로 이만큼만 더 가면 하던 계산을 버리지 않고 끝낸 뒤 이어 간다
    INDEX_TURN_SECONDS_X1 = 100.0         # 재생 배속 N에서 인덱스 회전 한 번의 상한 = 이 값 / N 초(500배속 0.2초)
    # 색상 모드 이름 -> nc_sim.display_mesh(mode=...)
    SIM_COLOR_MODES = (('tool', '공정 색'), ('depth', '깎인 깊이'), ('solid', '단색'))

    SIM_QUALITY_ITEMS = (('fast', '빠름 (권장 · 안드로이드와 비슷)'), ('precise', '정밀 (느림)'))
    SIM3D_FAST_TARGET_VOXELS = 3_000_000

    def _init_sim_state(self):
        self._sim_instant = False
        self._sim_live_wanted = False
        try:
            q = str(self.settings.value('sim_quality', 'fast'))
        except Exception:  # noqa: BLE001
            q = 'fast'
        self.sim_quality = q if q in ('fast', 'precise') else 'fast'
        self.sim_enabled = False
        self._toolpath_visible = True
        self.sim_stock_spec = None
        self.sim_stock = None
        self.sim_resolution = None
        self.sim_zoom_region = None
        self._sim_res_request = None
        self.sim_seg = None                   # 절삭 선분 배열 묶음(_rebuild_sim_nodes)
        self._sim_solid = None                # 재생 중 잠시 둔 솔리드 (소재, seq, 스냅샷) — None이면 sim_stock이 결과
        self._sim_light_saved = None          # 다음 재생에서 이어 쓸 가벼운 소재
        self._sim_shown = None                # 솔리드를 다 채우기 전에 대신 보이는 소재
        self._sim_solid_cost = 0.0
        self._sim_play_speed = 1.0
        self._sim_ahead = None                # v3.4.0: 솔리드를 끝까지 미리 깎는 작업(_SimAhead)
        self.sim_engine = 'zmap'              # 'zmap'(공구 축 +Z만) / '3d'(경사면·5축 포함)
        self._sim_seq_keys = np.zeros(0, dtype=np.int64)
        self._sim_tool_shapes = {}
        self._sim_tools = []
        self._sim_tool_nos = []               # _sim_tools와 같은 순서의 공구 번호
        self._sim_excluded = set()
        self._sim_process_start_seqs = set()
        self._sim_snap_positions = np.zeros(0, dtype=np.int64)
        self._sim_snapshots = {}              # seq0 -> ((heights, color_ids), 경고 수)
        self.sim_last_seq = -1
        self.sim_mesh_item = None
        self.sim_edge_item = None
        self.sim_surface_item = None          # v2.8.0: GPU 소재 표시(ZMapSurfaceItem)
        self._sim_gpu_display_failed = False
        self.sim_color_mode = 'tool'
        self._sim_mesh_refresh_pending = False
        self.sim_status_text = ''
        self.sim_progress_text = ''
        self.sim_notice_text = ''
        self._sim_no_tool_moves = 0
        self._stock_dialog = None
        self._lathe_stock_dialog = None
        self.sim_section_mode = self._saved_section_mode()   # 선반 단면 보기: '3q'/'half'/'full'
        self._sim_lathe_excluded = {}         # 공구번호 -> 제외 사유(선반)
        self._sim_lathe_notes = []            # 선반 진단 안내(날장 무제한 등)
        self._sim_turnmill_moves = 0          # 선반의 M35(턴밀) 절삭 이동 수
        self._sim_turnmill_skipped = 0        # 턴밀 형상(D·종류)이 없어 못 깎은 턴밀 절삭 이동 수
        self._sim_axis_corrected = 0          # 진입 벡터가 평면과 어긋나 평면 코드로 보정한 가공 묶음 수
        self._sim_lathe_unusable = {}         # 공구번호 -> (사유, 못 깎은 절삭 이동 수)
        self._sim_thread_moves = 0
        self._sim_lathe_cutters = False
        # 백그라운드 계산(v1.9.2)
        self._sim_target_seq = None
        self._sim_generation = 0
        self._sim_job = None
        self._sim_sync = False                # True면 항상 UI 스레드에서(테스트용)
        self._sim_bridge = _SimBridge()
        self._sim_bridge.job_done.connect(self._sim_on_job_done)
        self._sim_bridge.progress.connect(self._sim_on_progress)
        self._sim_bridge.preview.connect(self._sim_on_preview)
        self.sim_progress_label = None
        # v2.3.3: PG 매칭 [실시간 형상]
        self.sim_live_enabled = False
        self.current_seq = 0
        self._sim_mesh_last_time = 0.0
        self._sim_mesh_last_cost = 0.0
        self._sim_mesh_coarse_shown = False
        self._sim_live_settle_timer = QTimer(self)
        self._sim_live_settle_timer.setSingleShot(True)
        self._sim_live_settle_timer.setInterval(self.SIM_LIVE_SETTLE_MS)
        self._sim_live_settle_timer.timeout.connect(self._sim_live_settle)
        self._init_collision_state()

    # -- PG 매칭 실시간 형상(v2.3.3) -------------------------------------------
    def sim_live_active(self):
        """[실시간 형상]이 켜져 있고 PG 매칭 중이며 소재가 적용돼 있으면 True —
        이때 소재는 공정 필터 선택이 아니라 커서(재생) 위치까지 깎는다."""
        return bool(self.sim_live_enabled and getattr(self, 'pg_match_mode', False)
                    and self.sim_enabled and self.sim_stock is not None)

    def set_sim_live_enabled(self, enabled):
        self.sim_live_enabled = bool(enabled)
        self._sim_recompute_for_selection()
        self._sim_request_mesh_refresh(force=True)
        self.sim_state_changed.emit()

    def sim_live_busy(self):
        """실시간 형상 계산이 백그라운드에서 아직 돌고 있으면 True — 재생은 기다린다."""
        if not self.sim_live_active() or self._sim_job is None:
            return False
        if self._sim_solid is None:
            return not self._sim_can_go_light()
        return self._sim_target_seq - self.sim_last_seq > max(50.0, self._sim_play_speed * self.SIM_LIVE_LIGHT_LAG_SEC)

    def sim_live_heavy(self):
        stock = self.sim_stock
        return bool(self.is_lathe_mode() or self.sim_engine == '3d'
                    or getattr(stock, 'is_voxel', False) or getattr(stock, 'heavy', False))

    def sim_live_speed_cap(self):
        """v2.5.2: 재생 배속 상한을 없앴다(항상 None). 계산이 못 따라오면 재생이 기다리는
        것(sim_live_busy)만 남는다."""
        return None

    def _sim_live_mesh_interval(self):
        base = (self.SIM_LIVE_MESH_INTERVAL_MS_SAFE if getattr(self, 'safe_mode', False)
                else self.SIM_LIVE_MESH_INTERVAL_MS)
        return max(base, self.SIM_LIVE_MESH_COST_FACTOR * 1000.0 * self._sim_mesh_last_cost)

    def _sim_stock_is_voxel(self):
        stock = self._sim_shown or self.sim_stock
        return bool(getattr(stock, 'is_voxel', False) or getattr(stock, 'is_turnmill', False))

    def _sim_live_settle(self):
        """실시간 형상: 움직임이 멈췄다 — 거칠게 그려 둔 복셀 메쉬를 원래 품질로 다시 그린다."""
        if self._sim_solid is not None:
            if self._sim_job is not None or self.table_anim_active():
                self._sim_live_settle_timer.start()      # 따라오는 중이거나 테이블이 도는 중 — 아직 멈춘 것이 아니다
            else:
                self._sim_use_solid()
            return
        if not self._sim_mesh_coarse_shown:
            return
        if self._sim_job is not None:
            self._sim_live_settle_timer.start()          # 아직 계산 중 — 끝난 뒤 다시 본다
            return
        self._sim_do_mesh_refresh()

    def _sim_desired_seq(self):
        """지금 소재를 어디까지 깎아 보여 줄지: 실시간 형상이면 커서 위치, 아니면
        공정 필터에서 고른 공정들 중 가장 뒤 공정의 끝(선택이 없으면 None)."""
        if self.sim_live_active():
            return self.current_seq
        return self._sim_target_seq_for_selection()

    def set_selected_tools(self, keys):
        """v2.3.3: 공정 필터 선택을 keys로 맞춘다(파일 새로고침 뒤 선택 복원). 목록에 남은
        공정이 하나도 없으면 지금 선택(전체)을 그대로 둔다."""
        if self.tool_filter_list is None:
            return
        keys = set(keys)
        items = [self.tool_filter_list.item(row) for row in range(self.tool_filter_list.count())]
        if not any(item.data(Qt.UserRole) in keys for item in items):
            return
        with QSignalBlocker(self.tool_filter_list):
            for item in items:
                item.setSelected(item.data(Qt.UserRole) in keys)
        self.update_visible_paths()

    def is_sim_available(self):
        """형상 시뮬레이션은 밀링(nc_sim/nc_sim3d)과 선반(nc_lathe_sim) 모두 지원한다(v2.2.0)."""
        return True

    def _rebuild_sim_nodes(self):
        """process_nc_lines() 직후 호출 — 절삭 선분 배열과 공구 형상 캐시를
        새로 만든다. 프로그램이 바뀌었으니 지금까지 깎은 결과도 버리고 다시
        시작한다. (v1.9.2: 선분을 dict 목록 대신 numpy 배열로 들고 있어
        절삭 커널이 한꺼번에 받을 수 있다.)"""
        self._sim_cancel_job()
        self._sim_tool_shapes = {}
        self._sim_tools = []
        self._sim_tool_nos = []
        self._sim_excluded = set()
        self._sim_no_tool_moves = 0
        self._sim_drop_mismatched_stock()
        if self.is_lathe_mode():
            self._rebuild_lathe_sim_nodes()
            return
        cols = {key: [] for key in
                ('p0', 'p1', 'seq0', 'seq1', 'src', 'rapid', 'ax0', 'ax1', 'slot', 'color')}
        slot_of_tool = {}
        z_axis = (0.0, 0.0, 1.0)
        if self.is_sim_available():
            for color_idx, (process_key, path_data) in enumerate(self.tool_paths.items()):
                tool_no = self.process_tool_map.get(process_key)
                if tool_no not in self._sim_tool_shapes:
                    values = self.tool_shape_map.get(tool_no)
                    shape = None
                    if values:
                        shape = nc_sim.tool_shape_from_values(
                            values.get('type'), values.get('D'), fl=values.get('FL'),
                            r=values.get('R'), sig=values.get('SIG'), pl=values.get('PL'),
                            so=values.get('SO'),
                            tip_d=values.get('TIP_D'), tip_angle=values.get('ANGLE'),
                        )
                    self._sim_tool_shapes[tool_no] = shape
                    if shape is None and tool_no:
                        self._sim_excluded.add(tool_no)
                shape = self._sim_tool_shapes.get(tool_no)
                if shape is None:
                    if not tool_no:
                        # 공구 번호(T)가 잡히지 않은 공정 — 어떤 공구인지 몰라 깎을 수 없다
                        self._sim_no_tool_moves += sum(
                            1 for node in path_data
                            if node.get("valid") and node.get("type") != "G00")
                    continue
                if tool_no not in slot_of_tool:
                    slot_of_tool[tool_no] = len(self._sim_tools)
                    self._sim_tools.append(shape)
                    self._sim_tool_nos.append(tool_no)
                slot = slot_of_tool[tool_no]
                previous = None
                for node in path_data:
                    if not node.get("valid"):
                        previous = None
                        continue
                    if previous is not None:
                        src0 = previous.get('src_line')
                        src1 = node.get('src_line')
                        cols['p0'].append(previous['pt'])
                        cols['p1'].append(node['pt'])
                        cols['seq0'].append(previous.get('seq', 0))
                        cols['seq1'].append(node.get('seq', 0))
                        cols['src'].append(-1 if src1 is None else src1)
                        cols['rapid'].append(node.get('type') == 'G00')
                        # v1.10.0: 이동 시작/끝 줄의 공구 축(G68.2 경사면·G43.4 회전축
                        # 값에서 파서가 기록). 없으면 +Z.
                        cols['ax0'].append(self.line_axis_map.get(src0, z_axis))
                        cols['ax1'].append(self.line_axis_map.get(src1, z_axis))
                        cols['slot'].append(slot)
                        # v1.9.1: 절삭면 색 — 공정 색(tool_color_for_index)과 같은
                        # 인덱스라 툴패스 선 색과 그대로 맞아떨어진다.
                        cols['color'].append(color_idx)
                    previous = node
        count = len(cols['seq1'])
        order = np.argsort(np.array(cols['seq1'], dtype=np.int64), kind='stable') if count else []
        if count:
            axis0 = np.array(cols['ax0'], dtype=np.float64).reshape(-1, 3)[order]
            axis1 = np.array(cols['ax1'], dtype=np.float64).reshape(-1, 3)[order]
            # 공구 축이 +Z가 아닌 이동(경사면 3+2 / 동시 5축) — 3D 소재 엔진이 필요하다
            tilt = (np.abs(axis0[:, 2] - 1.0) > 1e-9) | (np.abs(axis1[:, 2] - 1.0) > 1e-9)
            slot = np.array(cols['slot'], dtype=np.int32)[order]
            self.sim_seg = {
                'p0': np.array(cols['p0'], dtype=np.float64).reshape(-1, 3)[order],
                'p1': np.array(cols['p1'], dtype=np.float64).reshape(-1, 3)[order],
                'seq0': np.array(cols['seq0'], dtype=np.int64)[order],
                'seq1': np.array(cols['seq1'], dtype=np.int64)[order],
                'src': np.array(cols['src'], dtype=np.int64)[order],
                'rapid': np.array(cols['rapid'], dtype=bool)[order],
                'tilt': tilt,
                'axis0': axis0,
                'axis1': axis1,
                'slot': slot,
                'color': np.array(cols['color'], dtype=np.int16)[order],
            }
            rapid_arr = self.sim_seg['rapid']
            self.sim_engine = '3d' if bool((tilt & ~rapid_arr).any()) else 'zmap'
            self._sim_seq_keys = self.sim_seg['seq1']
        else:
            self.sim_seg = None
            self.sim_engine = 'zmap'
            self._sim_seq_keys = np.zeros(0, dtype=np.int64)
        self._sim_process_start_seqs = set(self.process_first_seq.values())
        if self.sim_seg is not None:
            # 스냅샷은 공정마다 "첫 절삭 선분" 앞에서 남긴다(color 값 = 공정 순번). 예전에는
            # 공정 시작 줄(M6)의 seq와 정확히 같은 선분만 골라, M6 뒤에 G43 이전 이동이 끼는
            # 실제 프로그램에서는 스냅샷이 하나도 안 잡혔다(v1.10.0 수정).
            _colors, first_idx = np.unique(self.sim_seg['color'], return_index=True)
            self._sim_snap_positions = np.sort(first_idx).astype(np.int64)
        else:
            self._sim_snap_positions = np.zeros(0, dtype=np.int64)
        self._reset_sim_stock_progress()
        self._refresh_sim_status_text()

    def _refresh_sim_status_text(self):
        if self.is_lathe_mode():
            self._refresh_lathe_status_text()
            return
        parts = []
        if self._sim_excluded:
            names = ', '.join(sorted(self._sim_excluded))
            parts.append('D 값 없어 제외: %s' % names)
        if self.sim_seg is not None and self.sim_engine == '3d':
            tilt_count = int(self.sim_seg['tilt'].sum())
            parts.append('3D 소재 방식 — 경사면(G68.2)/5축(G43.4) 이동 %d개 포함' % tilt_count)
        if self._sim_no_tool_moves:
            parts.append('공구 번호(T) 없는 이동 %d개 제외' % self._sim_no_tool_moves)
        self.sim_status_text = ' / '.join(parts)

    def sim_engine_info_text(self):
        """v2.8.1(G7): 소재 창에 보일 계산 엔진·셀 크기·칸 수. 소재가 없으면 빈 글자."""
        stock = self.sim_stock
        if stock is None:
            return ''
        try:
            if getattr(stock, 'engine_name', None) == 'mesh':
                return '엔진 초고정밀(솔리드) · 공구 형상 오차 %.3g mm · 삼각형 %s개' % (
                    stock.tol, format(stock.triangle_count(), ','))
            if getattr(stock, 'is_lathe', False):
                lathe = getattr(stock, 'lathe', stock)
                text = '엔진 CPU · 단면 셀 %.4g mm · %d x %d 칸' % (lathe.resolution, lathe.nz, lathe.nr)
                voxel = getattr(stock, 'voxel_resolution', None)
                return text + (' · 턴밀 복셀 %.3g mm' % voxel if voxel else '')
            if isinstance(stock, nc_sim_gpu.GpuZMapStock):
                engine = 'GPU'
            elif hasattr(stock, 'nz'):
                engine = '복셀(CPU)'
            else:
                engine = 'CPU'
            res = float(self.sim_resolution or 0.0)
            if hasattr(stock, 'nz'):
                return '엔진 %s · 셀 %.4g mm · %d x %d x %d 칸' % (engine, res, stock.nx, stock.ny, stock.nz)
            zoom = ' · 확대 고정밀' if getattr(self, 'sim_zoom_region', None) else ''
            return '엔진 %s · 셀 %.4g mm · %d x %d 칸%s' % (engine, res, stock.nx, stock.ny, zoom)
        except Exception:  # noqa: BLE001 - 정보 줄이 화면을 막으면 안 된다
            return ''

    def _sim_light(self):
        """v2.5.1: 가볍게 계산할지 — 그래픽 안전 모드이거나 품질이 '빠름'(기본)이면 True."""
        return bool(getattr(self, 'safe_mode', False) or self.sim_quality == 'fast')

    def set_sim_quality(self, quality):
        if quality not in ('fast', 'precise'):
            return
        self.sim_quality = quality
        try:
            self.settings.setValue('sim_quality', quality)
        except Exception:  # noqa: BLE001
            pass

    def _sim_display_grid_max(self):
        if self._sim_light():
            return nc_sim.SIM_DISPLAY_GRID_MAX_SAFE
        return nc_sim.SIM_DISPLAY_GRID_MAX

    # -- STOCK 배치 -----------------------------------------------------------
    def apply_stock_spec(self, spec, resolution=None, enabled=True, zoom_region=None):
        """StockDialog의 [적용]이 부른다. spec: nc_sim.StockSpec(선반이면 nc_lathe_sim.LatheStockSpec).
        zoom_region: v2.8.1(G8) 확대 고정밀 — {'X': (lo, hi), 'Y': (lo, hi)}. 소재 XY를 이 영역으로 잘라
        그 안만 더 작은 셀로 다시 계산한다(Z-map 엔진 전용)."""
        if self.is_lathe_mode():
            self._apply_lathe_stock_spec(spec, resolution, enabled)
            return
        self._sim_cancel_job()
        self.sim_stock_spec = spec
        bounds = spec.bounds()
        safe = self._sim_light()
        if zoom_region is None:
            self.sim_zoom_region = None
            self._sim_res_request = resolution
        else:
            bounds = self._clip_zoom_bounds(bounds, zoom_region)
            if bounds is None or self.sim_engine == '3d':
                self.sim_zoom_region = None
                bounds = spec.bounds()
            else:
                self.sim_zoom_region = {'X': tuple(bounds['X']), 'Y': tuple(bounds['Y'])}
        mesh_tol = nc_sim_mesh.engine_tolerance(resolution)
        use_mesh = mesh_tol is not None
        if use_mesh and (zoom_region is not None or not mesh_engine_available()):
            use_mesh = False
            resolution = None           # 초고정밀을 못 쓰면 기본 엔진 자동으로
        if use_mesh:
            # v2.9.0 초고정밀 엔진 — 3축·경사면·5축 모두 같은 솔리드 엔진. 3축 프로그램은 Z-map처럼
            # 공구 위쪽(생크)도 깎고, 경사면/5축 프로그램은 복셀 엔진처럼 날장(FL)까지만 깎는다.
            self.sim_zoom_region = None
            self.sim_resolution = mesh_tol
            self.sim_stock = nc_sim_mesh.MeshStock(bounds, tall_tools=(self.sim_engine != '3d'), tol=mesh_tol)
            nc_sim.preload_numba()              # 재생 중 가벼운 형상이 쓴다
        elif self.sim_engine == '3d':
            # 경사면/5축 이동이 있는 프로그램 — 3D 복셀 소재. numba가 없으면(배포 exe)
            # 계산이 수십 배 느리므로 자동 해상도를 거칠게 잡는다.
            target = nc_sim3d.SIM3D_TARGET_VOXELS
            if safe:
                target = min(target, self.SIM3D_FAST_TARGET_VOXELS)
            if not nc_sim.numba_available():
                target //= 8
            if isinstance(resolution, str) and resolution.startswith('gpu:'):
                resolution = None       # 경사면·5축 소재는 복셀 엔진(CPU)만 쓴다
            if resolution in (None, 'auto'):
                resolution = nc_sim3d.auto_resolution_3d(bounds, target)
            else:
                resolution = nc_sim3d.clamp_resolution_3d(bounds, resolution)
            self.sim_resolution = float(resolution)
            self.sim_stock = nc_sim3d.VoxelStock(bounds, self.sim_resolution)
        else:
            gpu_cells = None
            if getattr(self, 'sim_zoom_region', None):
                if gpu_engine_available(bool(getattr(self, 'safe_mode', False))):
                    resolution = 'gpu:%d' % self.ZOOM_CELLS      # 확대 고정밀은 GPU가 되면 항상 GPU 4096칸
                else:
                    resolution = max(nc_sim_gpu.resolution_for_cells(bounds, self.ZOOM_CELLS_CPU), 0.01)
            if isinstance(resolution, str) and resolution.startswith('gpu:'):
                _engine, value = resolution_choice(resolution)
                if gpu_engine_available(bool(getattr(self, 'safe_mode', False))):
                    if value == 'max':
                        gpu_cells = nc_sim_gpu.max_quality_cells(bounds, nc_sim_gpu.max_quality_cap())
                    else:
                        gpu_cells = value or (2048 if getattr(self, 'safe_mode', False) else 4096)
                resolution = None
            if gpu_cells is not None:
                # 고해상도 엔진: 긴 변이 gpu_cells 칸. 0.01mm보다 잘게는 나누지 않는다.
                # 확대 고정밀(zoom_region)은 0.002mm까지 허용한다.
                floor = 0.002 if getattr(self, 'sim_zoom_region', None) else 0.01
                self.sim_resolution = max(nc_sim_gpu.resolution_for_cells(bounds, gpu_cells), floor)
                self.sim_stock = nc_sim_gpu.GpuZMapStock(bounds, self.sim_resolution)
            else:
                if resolution in (None, 'auto'):
                    resolution = nc_sim.auto_resolution(bounds, safe_mode=safe)
                self.sim_resolution = float(resolution)
                self.sim_stock = nc_sim.ZMapStock(bounds, self.sim_resolution)
        self.sim_enabled = bool(enabled) and self.is_sim_available()
        self._note_sim_request(enabled)
        self._reset_sim_stock_progress()
        for name in ('sim_mesh_item', 'sim_edge_item', 'sim_surface_item'):
            item = getattr(self, name, None)
            if item is not None:
                self.gl_view.removeItem(item)
                setattr(self, name, None)
        seq = self._sim_desired_seq()
        if seq is None:
            seq = self.line_to_seq.get(self.current_cursor_line, self.current_cursor_line)
        self._sim_advance_to_seq(seq)
        self._sim_request_mesh_refresh(force=True)
        if zoom_region is None:
            self.request_collision_check()      # 확대 고정밀은 보는 범위만 바뀌므로 다시 검사하지 않는다
        self.sim_state_changed.emit()
        self.stock_applied.emit()

    ZOOM_CELLS = 4096        # 확대 고정밀: GPU 긴 변 칸 수
    ZOOM_CELLS_CPU = 1200    # GPU를 못 쓰면 CPU 엔진 긴 변 칸 수

    @staticmethod
    def _clip_zoom_bounds(bounds, region):
        """소재 bounds를 zoom_region(XY)으로 자른다. 겹치지 않거나 너무 작으면 None."""
        out = dict(bounds)
        for axis in ('X', 'Y'):
            lo = max(bounds[axis][0], region[axis][0])
            hi = min(bounds[axis][1], region[axis][1])
            if hi - lo < 0.05:
                return None
            out[axis] = (lo, hi)
        return out

    def visible_region(self):
        """지금 화면에 보이는 영역의 XY 범위(카메라 중심 ± 보이는 반폭). 위에서 볼 때 정확하다."""
        import math
        center = self.gl_view.opts['center']
        dist = float(self.gl_view.opts.get('distance', 100.0))
        fov = float(self.gl_view.opts.get('fov', 60.0))
        half = max(dist * math.tan(math.radians(fov) / 2.0), 0.1)
        w = max(self.gl_view.width(), 1)
        h = max(self.gl_view.height(), 1)
        hx = half * w / h if w >= h else half
        hy = half if w >= h else half * h / w
        cx, cy = float(center.x()), float(center.y())
        return {'X': (cx - hx, cx + hx), 'Y': (cy - hy, cy + hy)}

    def can_quality_zoom(self):
        return (self.sim_stock_spec is not None and not self.is_lathe_mode() and self.sim_engine != '3d'
                and self.sim_seg is not None
                and getattr(self.sim_stock, 'engine_name', None) != 'mesh')    # 초고정밀은 이미 셀이 없다

    def apply_quality_zoom(self, region=None):
        """v2.8.1(G8) 확대 고정밀: 보이는 영역(또는 region)만 더 작은 셀로 다시 계산한다. 성공하면 True."""
        if not self.can_quality_zoom():
            return False
        region = region or self.visible_region()
        full = self.sim_stock_spec.bounds()
        if self._clip_zoom_bounds(full, region) is None:
            return False
        self.apply_stock_spec(self.sim_stock_spec, getattr(self, '_sim_res_request', None), self.sim_enabled, zoom_region=region)
        return self.sim_zoom_region is not None

    def clear_quality_zoom(self):
        """확대 고정밀을 풀고 소재 전체를 원래 해상도로 되돌린다."""
        if getattr(self, 'sim_zoom_region', None) is None or self.sim_stock_spec is None:
            return
        self.apply_stock_spec(self.sim_stock_spec, getattr(self, '_sim_res_request', None), self.sim_enabled)

    def toolpath_bounds(self, margin=2.0):
        """절삭 이송(G01/G02/G03) 노드의 XYZ 범위 + 여유(mm). 점이 없으면
        None — [툴패스 범위에 맞추기]가 이걸로 채울 값을 만든다."""
        pts = []
        for path_data in self.tool_paths.values():
            for node in path_data:
                if node.get("valid") and node.get("type") != "G00":
                    pts.append(node["pt"])
        if not pts:
            return None
        arr = np.array(pts, dtype=np.float64)
        lo = arr.min(axis=0) - margin
        hi = arr.max(axis=0) + margin
        return {'X': (float(lo[0]), float(hi[0])), 'Y': (float(lo[1]), float(hi[1])),
                'Z': (float(lo[2]), float(hi[2]))}

    def set_toolpath_visible(self, visible):
        self._toolpath_visible = bool(visible)
        self.update_visible_paths()

    # -- 절삭/공정 선택 연동 --------------------------------------------------
    def _reset_sim_stock_progress(self):
        self.sim_last_seq = -1
        self._sim_snapshots = {}
        if self.sim_stock is not None:
            self.sim_stock.reset()

    def _process_end_seq(self, process_key):
        """그 공정(process_key)의 마지막 유효 노드 seq. 없으면 None."""
        nodes = self.tool_paths.get(process_key) or []
        seqs = [node.get('seq', 0) for node in nodes if node.get('valid')]
        return max(seqs) if seqs else None

    def _sim_target_seq_for_selection(self):
        """공정 필터에서 선택된 공정들 중 가장 뒤(seq가 큰) 공정의 끝
        seq. 선택이 없으면 None."""
        ends = [self._process_end_seq(key) for key in self.selected_tools()]
        ends = [end for end in ends if end is not None]
        return max(ends) if ends else None

    def _sim_recompute_for_selection(self):
        """v1.9.1: 공정 필터 선택이 바뀔 때(update_visible_paths, 사용자
        조작)만 계산한다 — 재생 중 매 프레임(seq) 갱신은 너무 무겁다는
        사용자 피드백(2026-09-24)으로 뺐다. 선택된 공정 중 가장 뒤까지
        누적 절삭 결과 하나만 계산해 보여준다(전체 공정 기준은 그대로,
        결정 G)."""
        if not self.sim_enabled or self.sim_stock is None:
            return
        seq = self._sim_desired_seq()
        if seq is not None:
            self._sim_advance_to_seq(seq)

    def _sim_advance_to_seq(self, seq):
        """목표 seq까지의 누적 절삭 결과를 만들도록 요청한다. 긴 계산은
        백그라운드 스레드에서 하고, 도중에 새 요청이 오면 진행 중인 계산을
        선분 청크 사이에서 취소한다(v1.9.2)."""
        if not self.sim_enabled or self.sim_stock is None:
            return
        if self._sim_solid is not None and not self.sim_live_active():
            self._sim_use_solid(pump=False)
        self._sim_target_seq = seq
        self._sim_pump()
        self._sim_ahead_kick()

    # -- 미리 계산(v3.4.0) -------------------------------------------------------
    def _sim_ahead_kick(self):
        """솔리드를 뒤에서 끝까지 깎게 한다. 멈춘 자리의 긴 솔리드 계산이 도는 동안에는 쉰다(같은 일을 두 번 하지 않게)."""
        seg, solid = self.sim_seg, self._sim_solid_stock()
        if (self._sim_sync or not self.sim_enabled or seg is None or not len(self._sim_seq_keys)
                or getattr(solid, 'engine_name', None) != 'mesh'):
            return
        ahead = self._sim_ahead
        if ahead is None or ahead.seg is not seg or ahead.tools is not self._sim_tools:
            self._sim_drop_ahead()
            ahead = self._sim_ahead = _SimAhead(solid, seg, self._sim_seq_keys, self._sim_tools)
            weakref.finalize(self, ahead.cancel)            # 뷰어가 사라지거나 앱이 끝나면 멈춘다
        ahead.gentle = self._sim_solid is not None
        job = self._sim_job
        if (self._sim_solid is None and job is not None
                and job.end_idx - job.start_idx >= nc_sim_mesh.REFINE_MIN_SEGMENTS):
            ahead.cancel()
        else:
            ahead.start()

    def _sim_drop_ahead(self):
        if self._sim_ahead is not None:
            self._sim_ahead.cancel()
            self._sim_ahead = None

    # -- 재생 중 가벼운 형상(v3.3.0) --------------------------------------------
    def _sim_can_go_light(self):
        return (getattr(self.sim_stock, 'engine_name', None) == 'mesh' and self.sim_stock_spec is not None
                and not self._sim_sync and nc_sim.numba_loaded())   # 불러오는 동안은 재생이 기다린다

    def _sim_make_light(self):
        """재생 중에 깎아 보일 기본 엔진 소재(솔리드보다 거칠지만 재생을 따라간다)."""
        bounds, safe = self.sim_stock_spec.bounds(), self._sim_light()
        if getattr(self.sim_stock, 'is_lathe', False):
            res = nc_lathe_sim.auto_resolution(bounds, safe_mode=safe)
            if self.sim_engine != 'lathe3d':
                return nc_lathe_sim.LatheStock(bounds, res)
            return nc_lathe_sim.TurnMillStock(bounds, res, nc_lathe_sim.turnmill_voxel_resolution(
                bounds, safe_mode=True, numba_ok=nc_sim.numba_available()))
        if self.sim_engine == '3d':
            return nc_sim3d.VoxelStock(bounds, nc_sim3d.auto_resolution_3d(bounds, self.SIM_LIVE_LIGHT_VOXELS))
        return nc_sim.ZMapStock(bounds, nc_sim.auto_resolution(bounds, target_cells=300_000, safe_mode=safe))

    def _sim_detach_job(self):
        if self._sim_job is not None:
            self._sim_job.cancel()
            self._sim_job = None            # 늦게 끝나도 _sim_on_job_done이 버린다

    def _sim_use_light(self):
        """솔리드 소재를 잠시 두고 가벼운 소재로 바꾼다. 화면은 가벼운 형상이 따라올 때까지 그대로 둔다."""
        light = self._sim_light_saved or (self._sim_make_light(), -1, {})
        self._sim_detach_job()
        self._sim_shown = self._sim_shown or self.sim_stock
        self._sim_solid = (self.sim_stock, self.sim_last_seq, self._sim_snapshots)
        self.sim_stock, self.sim_last_seq, self._sim_snapshots = light
        self._sim_light_saved = None

    def _sim_use_solid(self, pump=True):
        """재생이 멈췄다 — 솔리드로 돌아와 지금 위치까지 채운다. 끝날 때까지 가벼운 형상을 보인다."""
        if self._sim_solid is None:
            return
        self._sim_detach_job()
        self._sim_shown = self.sim_stock
        self._sim_light_saved = (self.sim_stock, self.sim_last_seq, self._sim_snapshots)
        self.sim_stock, self.sim_last_seq, self._sim_snapshots = self._sim_solid
        self._sim_solid = None
        if not pump:
            return
        seq = self._sim_desired_seq()
        if seq == self.sim_last_seq:
            self._sim_shown = None
            self._sim_request_mesh_refresh(force=True)
            self._sim_ahead_kick()
        elif seq is not None:
            self._sim_advance_to_seq(seq)

    def _sim_clear_shown(self):
        if self._sim_shown is not None:
            self._sim_shown = None
            self._sim_request_mesh_refresh()

    def _sim_drop_light(self):
        self._sim_use_solid(pump=False)
        self._sim_light_saved = None
        self._sim_shown = None

    def _sim_solid_stock(self):
        """결과(급속 경고·STL)를 읽을 소재 — 재생 중에는 잠시 둔 솔리드."""
        return self._sim_solid[0] if self._sim_solid is not None else self.sim_stock

    def _sim_on_preview(self, job, stock):
        if job is not self._sim_job or job.generation != self._sim_generation:
            return
        self._sim_shown = stock
        self._sim_request_mesh_refresh()

    def _sim_segments_between(self, seq0, seq1):
        if self.sim_seg is None:
            return 0
        a, b = np.searchsorted(self._sim_seq_keys, (seq0, seq1), side='right')
        return int(b - a)

    def _sim_pump(self):
        if self.table_anim_speed is not None:
            self._sim_play_speed = float(self.table_anim_speed)
            if self._sim_solid is None and self.sim_live_active() and self._sim_can_go_light():
                gap = self._sim_segments_between(self.sim_last_seq, self._sim_target_seq)
                if (self._sim_job is not None or self._sim_target_seq < self.sim_last_seq
                        or gap > self._SIM_SYNC_SEGMENTS_3D or gap and self._sim_solid_cost > self.SIM_LIVE_SOLID_BUDGET):
                    self._sim_use_light()
        if self._sim_job is not None:
            job = self._sim_job
            if job.to_seq != self._sim_target_seq:
                ahead = self._sim_target_seq is not None and self._sim_target_seq > job.to_seq
                if ahead and self.sim_live_active() and (
                        self._sim_solid is not None
                        or self._sim_segments_between(job.to_seq, self._sim_target_seq) <= self.SIM_KEEP_JOB_SEGMENTS):
                    return                  # 이어지는 요청 — 하던 계산을 끝내고 이어서 깎는다
                job.cancel()                # 끝나면 _sim_on_job_done이 다시 pump
            return
        seq = self._sim_target_seq
        if seq is None or self.sim_stock is None or not self.sim_enabled:
            return
        if seq == self.sim_last_seq:
            self._sim_clear_shown()
            self._sim_set_progress(self.sim_diagnosis(), warn=True)
            return
        seg = self.sim_seg
        base = self.sim_stock.clone()
        start_seq = self.sim_last_seq
        if seq < self.sim_last_seq:
            # 뒤로 — 목표 이하에서 가장 가까운 공정 시작 스냅샷에서 다시 깎는다
            snap_seq = None
            for candidate in sorted(self._sim_snapshots):
                if candidate <= seq:
                    snap_seq = candidate
                else:
                    break
            if snap_seq is not None:
                snap, warn_count = self._sim_snapshots[snap_seq]
                base.restore(snap)
                base.rapid_cut_warnings = base.rapid_cut_warnings[:warn_count]
                start_seq = snap_seq - 1
            else:
                base.reset()
                start_seq = -1
        ahead = self._sim_ahead if self._sim_solid is None and getattr(base, 'engine_name', None) == 'mesh' else None
        mark = ahead.best(seq) if ahead is not None else None
        if mark is not None and mark[0] > start_seq:        # v3.4.0: 미리 깎아 둔 형상에서 이어 간다
            start_seq = mark[0]
            base.restore(mark[1])
            base.rapid_cut_warnings = list(mark[2])
        if seg is None:
            start_idx = end_idx = 0
        else:
            start_idx = int(np.searchsorted(self._sim_seq_keys, start_seq, side='right'))
            end_idx = int(np.searchsorted(self._sim_seq_keys, seq, side='right'))
        if start_idx == end_idx and start_seq == self.sim_last_seq and self.sim_live_active():
            # v2.3.3: 실시간 형상 재생 — 새로 깎을 선분이 없는 줄(G0·M코드 등)은 계산도
            # 메쉬 갱신도 없이 위치만 옮긴다.
            self.sim_last_seq = seq
            self._sim_clear_shown()
            return
        job = _SimJob(self._sim_generation, base, seg, self._sim_tools, start_idx, end_idx,
                      self._sim_snap_positions, set(self._sim_snapshots), seq, self._sim_bridge)
        heavy = getattr(base, 'is_voxel', False) or getattr(base, 'heavy', False)
        sync_limit = self._SIM_SYNC_SEGMENTS_3D if heavy else self._SIM_SYNC_SEGMENTS
        if self._sim_sync or (end_idx - start_idx) <= sync_limit:
            # 턴밀 소재의 복셀 절삭은 선분이 적어도 무겁다(페이스커터 한 번에 수백만 복셀) — numba를 쓴다
            started = time.monotonic()
            light = self._sim_solid is not None
            job.run(use_numba=None if light or getattr(base, 'is_turnmill', False) else False)
            if not light:
                self._sim_solid_cost = time.monotonic() - started
            self._sim_adopt(job)
            self._sim_request_mesh_refresh()
            self._sim_pump()                 # 실행 중 목표가 바뀌었을 수 있다
            return
        self._sim_job = job
        if not self.sim_live_active():
            self._sim_set_progress('형상 계산 중… 0%')
        job.start()

    def _sim_adopt(self, job):
        """끝난 계산 결과를 받아들인다(취소·오래된 세대·오류는 버린다)."""
        if job.generation != self._sim_generation or not job.completed or job.error:
            return False
        self.sim_stock = job.stock
        self.sim_last_seq = job.to_seq
        self._sim_shown = None
        for key, value in job.snapshots.items():
            self._sim_snapshots[key] = value
        self._sim_trim_snapshots()
        return True

    def _sim_trim_snapshots(self):
        """스냅샷 총 메모리가 상한(SIM_SNAPSHOT_MEMORY_MB)을 넘으면 오래된 것부터
        버린다(가장 앞의 것은 남겨 처음부터 다시 깎는 일을 줄인다)."""
        if self.sim_stock is None:
            return
        limit = nc_sim.SIM_SNAPSHOT_MEMORY_MB * 1024 * 1024
        size_of = self.sim_stock.snapshot_bytes
        total = sum(size_of(v[0]) for v in self._sim_snapshots.values())
        keys = list(self._sim_snapshots)
        first = min(keys) if keys else None
        for key in keys:
            if total <= limit:
                break
            if key == first:
                continue
            total -= size_of(self._sim_snapshots.pop(key)[0])

    def _sim_cancel_job(self):
        """진행 중인 계산이 있으면 결과를 버리도록 세대를 올리고 취소한다."""
        self._sim_generation += 1
        if self._sim_job is not None:
            self._sim_job.cancel()
        self._sim_drop_ahead()
        self._sim_drop_light()

    def _sim_on_job_done(self, job):
        """워커가 끝났을 때(UI 스레드, 큐 연결) 호출된다."""
        if job is not self._sim_job:
            return
        self._sim_job = None
        if self._sim_adopt(job):
            self._sim_request_mesh_refresh()
            if self._sim_ahead is not None and self._sim_solid is None and job.end_idx > job.start_idx:
                self._sim_ahead.put(int(self._sim_seq_keys[job.end_idx - 1]), job.stock)
        if job.error:
            self.sim_status_text = '형상 계산 오류: %s' % job.error
        self._sim_set_progress('')
        self._sim_pump()
        self._sim_ahead_kick()

    def _sim_on_progress(self, generation, done, total):
        if generation != self._sim_generation or self._sim_job is None:
            return
        if self._sim_solid is not None or self.sim_live_active() and total < nc_sim_mesh.REFINE_MIN_SEGMENTS:
            return                           # 재생 중에는 진행률 표시가 깜빡이기만 한다
        percent = int(100 * done / max(total, 1))
        self._sim_set_progress('형상 계산 중… %d%%' % percent)

    _SIM_LABEL_PROGRESS_STYLE = (
        'QLabel { background: rgba(18,19,21,200); color: #ffe082;'
        ' border-radius: 4px; padding: 4px 8px; }')
    _SIM_LABEL_WARN_STYLE = (
        'QLabel { background: rgba(120,40,30,225); color: #ffffff;'
        ' border-radius: 4px; padding: 4px 8px; }')

    def _sim_set_progress(self, text, warn=False):
        """계산 진행은 화면 가운데에 큰 "NN%"로, "깎이지 않은 이유"(빨강)는 왼쪽 위에 보인다.
        빈 문자열이면 숨긴다. (v2.4.6: 진행률을 왼쪽 위 노란 상자에서 화면 중앙으로 옮김)"""
        self.sim_progress_text = text if not warn else ''
        self.sim_notice_text = text if warn else ''
        self._sim_show_notice(text if warn else '')
        self._sim_show_center_progress(text if not warn else '')
        self._sim_notify_dialog()

    def _sim_show_notice(self, text):
        label = getattr(self, 'sim_notice_label', None)
        if not text:
            if label is not None and not label.isHidden():
                label.hide()
                if label in self.gl_view.top_left_widgets:
                    self.gl_view.top_left_widgets.remove(label)
                self.gl_view._reposition_top_left()
            return
        if label is None:
            label = QLabel(self.gl_view)
            self.sim_notice_label = label
        label.setStyleSheet(self._SIM_LABEL_WARN_STYLE)
        label.setText(text)
        label.adjustSize()
        if label not in self.gl_view.top_left_widgets:
            self.gl_view.top_left_widgets.append(label)
        label.show()
        label.raise_()
        self.gl_view._reposition_top_left()

    def _sim_show_center_progress(self, text):
        label = self.sim_progress_label
        if not text:
            if label is not None and not label.isHidden():
                label.hide()
            return
        if label is None:
            label = QLabel(self.gl_view)
            label.setAlignment(Qt.AlignCenter)
            label.setAttribute(Qt.WA_TransparentForMouseEvents)
            self.sim_progress_label = label
            self.gl_view.center_widget = label
        match = re.search(r'(\d+)\s*%', text)
        shown = '%s%%' % match.group(1) if match else text
        # 글자 크기 = 뷰 큐브 크기(px)의 50% (v2.4.7: 너무 크다는 피드백으로 100% -> 50%)
        label.setStyleSheet(
            'QLabel { background: rgba(18,19,21,170); color: #ffe082; border-radius: 14px;'
            ' padding: 6px 24px; font-size: %dpx; font-weight: bold; }' % max(12, round(self._axis_cube_size_px() * 0.5)))
        label.setText(shown)
        label.adjustSize()
        label.show()
        label.raise_()
        self.gl_view._reposition_center()

    # -- 선반(v2.2.0) ----------------------------------------------------------
    def _sim_drop_mismatched_stock(self):
        """밀링<->선반 전환으로 소재 종류가 안 맞으면 지금 소재와 화면 메쉬를 버린다."""
        stock = self.sim_stock
        if stock is None:
            return
        if bool(getattr(stock, 'is_lathe', False)) == bool(self.is_lathe_mode()):
            return
        self.sim_stock = None
        self.sim_enabled = False
        self.sim_stock_spec = None
        self._sim_snapshots = {}
        self.sim_last_seq = -1
        for name in ('sim_mesh_item', 'sim_edge_item', 'sim_surface_item'):
            item = getattr(self, name, None)
            if item is not None:
                self.gl_view.removeItem(item)
                setattr(self, name, None)
        self.sim_state_changed.emit()

    def _rebuild_lathe_sim_nodes(self):
        """선반: 축대칭(선삭) 절삭 선분 배열과 공구 형상 캐시를 만든다. M35(턴밀) 이동은
        축대칭이 아니므로 여기서는 세고만 한다. G76 나사는 (피치, 높이)를 함께 든다."""
        cols = {key: [] for key in ('p0', 'p1', 'seq0', 'seq1', 'src', 'rapid', 'slot', 'color',
                                    'tpitch', 'theight', 'mill', 'plane', 'brk', 'cdeg', 'c0', 'c1')}
        slot_of_tool = {}
        self._sim_lathe_excluded = {}
        self._sim_lathe_notes = []
        self._sim_turnmill_moves = 0
        self._sim_turnmill_skipped = 0
        self._sim_axis_corrected = 0
        self._sim_lathe_unusable = {}
        self._sim_thread_moves = 0
        self._sim_lathe_cutters = False
        geometry_map = self.tool_shape_map or {}
        for color_idx, (process_key, path_data) in enumerate(self.tool_paths.items()):
            tool_no = self.process_tool_map.get(process_key)
            if tool_no not in self._sim_tool_shapes:
                geometry = geometry_map.get(tool_no)
                shape, reason = None, ''
                if geometry is None:
                    reason = '툴리스트에 공구 정보가 없음'
                else:
                    try:
                        shape = nc_lathe_sim.tool_from_geometry(geometry, name=str(tool_no))
                    except nc_lathe_sim.ToolShapeError as exc:
                        reason = str(exc)
                self._sim_tool_shapes[tool_no] = shape
                if shape is None and tool_no:
                    self._sim_lathe_excluded[tool_no] = reason
                elif shape is not None:
                    for note in shape.notes:
                        self._sim_lathe_notes.append('%s: %s' % (tool_no, note))
            shape = self._sim_tool_shapes.get(tool_no)
            moves = [node for node in path_data if node.get("valid") and node.get("type") != "G00"]
            if shape is None:
                if not tool_no:
                    self._sim_no_tool_moves += len(moves)
                continue
            if tool_no not in slot_of_tool:
                slot_of_tool[tool_no] = len(self._sim_tools)
                self._sim_tools.append(shape)
            slot = slot_of_tool[tool_no]
            previous = None
            process_start = True              # 공정이 바뀌는 곳은 가공 묶음의 경계(진입 벡터 계산)
            for index, node in enumerate(path_data):
                if not node.get("valid"):
                    previous = None
                    continue
                if color_idx == 0 and index == 0 and not np.any(node['pt']):
                    continue        # 프로그램 첫 공정의 가상 시작점(0,0,0) — 실제 이동이 아니다
                if previous is not None:
                    src1 = node.get('src_line')
                    mill, plane, thread = self.line_lathe_map.get(src1, (False, None, None))
                    cutting = node.get('type') != 'G00'
                    if mill and cutting:
                        self._sim_turnmill_moves += 1
                    usable = shape.mill_shape is not None if mill else shape.poly is not None
                    if not usable:
                        if mill and cutting:
                            self._sim_turnmill_skipped += 1
                        if cutting:
                            reason = ('선삭 공구라 턴밀(M35) 구간에서는 깎지 않음' if mill else
                                      '턴밀 전용 공구라 선삭 구간(M35 밖)에서는 깎지 않음')
                            _why, moves = self._sim_lathe_unusable.get(tool_no, (reason, 0))
                            self._sim_lathe_unusable[tool_no] = (reason, moves + 1)
                    else:
                        cols['mill'].append(bool(mill))
                        cols['plane'].append(plane)
                        cols['cdeg'].append(self.line_to_c_rot.get(src1))
                        # v2.2.2: 선분 시작·끝의 C(원호 점은 자기 각도, 그 밖은 그 줄의 C) — 턴밀 공구 축을 C와 함께 돌린다
                        cols['c0'].append(previous.get('c', self.line_to_c_rot.get(previous.get('src_line'), 0.0)))
                        cols['c1'].append(node.get('c', self.line_to_c_rot.get(src1, 0.0)))
                        cols['brk'].append(process_start)
                        process_start = False
                        cols['p0'].append(previous['pt'])
                        cols['p1'].append(node['pt'])
                        cols['seq0'].append(previous.get('seq', 0))
                        cols['seq1'].append(node.get('seq', 0))
                        cols['src'].append(-1 if src1 is None else src1)
                        cols['rapid'].append(node.get('type') == 'G00')
                        cols['slot'].append(slot)
                        cols['color'].append(color_idx)
                        cols['tpitch'].append(thread[0] if thread else 0.0)
                        cols['theight'].append(thread[1] if thread else 0.0)
                        if thread:
                            self._sim_thread_moves += 1
                            # G76 사이클은 끝나면 시작점으로 자동 복귀한다(뷰어는 공구가 나사 끝점에
                            # 남은 것으로 기록) — 다음 이동은 시작점에서 출발한 것으로 계산해야
                            # 급속 후퇴가 나사산 위를 지나는 것으로 오인되지 않는다.
                            previous = dict(node, pt=previous['pt'])
                            continue
                previous = node
        count = len(cols['seq1'])
        order = np.argsort(np.array(cols['seq1'], dtype=np.int64), kind='stable') if count else []
        self.sim_engine = 'lathe'
        if count:
            mill_arr = np.array(cols['mill'], dtype=bool)
            rapid_arr = np.array(cols['rapid'], dtype=bool)
            axes = np.tile([1.0, 0.0, 0.0], (count, 1))
            axes_end = axes.copy()
            if mill_arr.any():
                # 턴밀 공구 축 = 가공 묶음 진입 벡터의 반대 방향(결정 I). 공정 순서(수집 순서)로 계산한다.
                p0 = np.array(cols['p0'], dtype=np.float64).reshape(-1, 3)
                p1 = np.array(cols['p1'], dtype=np.float64).reshape(-1, 3)
                idx = np.nonzero(mill_arr)[0]
                brk = np.array(cols['brk'], dtype=bool)
                gap = np.concatenate([[True], np.diff(idx) > 1])      # 선삭이 끼어들면 새 묶음
                c0 = np.array([cols['c0'][i] or 0.0 for i in idx], dtype=np.float64)
                c1 = np.array([cols['c1'][i] or 0.0 for i in idx], dtype=np.float64)
                mill_axes0, mill_axes1, corrected = nc_lathe_sim.entry_axes(
                    p0[idx], p1[idx], rapid_arr[idx], brk[idx] | gap, [cols['plane'][i] for i in idx],
                    [cols['cdeg'][i] for i in idx], c_start=c0, c_end=c1)
                axes[idx] = mill_axes0
                axes_end[idx] = mill_axes1
                self._sim_axis_corrected = corrected
                if (mill_arr & ~rapid_arr).any():
                    self.sim_engine = 'lathe3d'
            self.sim_seg = {
                'p0': np.array(cols['p0'], dtype=np.float64).reshape(-1, 3)[order],
                'p1': np.array(cols['p1'], dtype=np.float64).reshape(-1, 3)[order],
                'seq0': np.array(cols['seq0'], dtype=np.int64)[order],
                'seq1': np.array(cols['seq1'], dtype=np.int64)[order],
                'src': np.array(cols['src'], dtype=np.int64)[order],
                'rapid': np.array(cols['rapid'], dtype=bool)[order],
                'slot': np.array(cols['slot'], dtype=np.int32)[order],
                'color': np.array(cols['color'], dtype=np.int16)[order],
                'thread_pitch': np.array(cols['tpitch'], dtype=np.float64)[order],
                'thread_height': np.array(cols['theight'], dtype=np.float64)[order],
                'mill': mill_arr[order],
                'axis0': axes[order],
                'axis1': axes_end[order],
            }
            self._sim_seq_keys = self.sim_seg['seq1']
            _colors, first_idx = np.unique(self.sim_seg['color'], return_index=True)
            self._sim_snap_positions = np.sort(first_idx).astype(np.int64)
        else:
            self.sim_seg = None
            self._sim_seq_keys = np.zeros(0, dtype=np.int64)
            self._sim_snap_positions = np.zeros(0, dtype=np.int64)
        self._sim_process_start_seqs = set(self.process_first_seq.values())
        self._reset_sim_stock_progress()
        self._refresh_sim_status_text()
        stock = self.sim_stock
        if stock is not None and self.sim_stock_spec is not None and \
                bool(getattr(stock, 'is_turnmill', False)) != (self.sim_engine == 'lathe3d'):
            # 프로그램·툴리스트가 바뀌어 턴밀 유무가 달라졌다 — 같은 소재 사양으로 알맞은 소재를 다시 만든다
            # (그대로 두면 턴밀 선분이 축대칭 엔진으로 들어가 축 둘레를 통째로 깎는다)
            # 고른 엔진(솔리드)도 그대로 이어 쓴다 — sim_resolution은 숫자라 엔진을 모른다
            resolution = (nc_sim_mesh.engine_key(stock.tol) if getattr(stock, 'engine_name', None) == 'mesh'
                          else self.sim_resolution)
            self._apply_lathe_stock_spec(self.sim_stock_spec, resolution, self.sim_enabled)

    def _refresh_lathe_status_text(self):
        parts = []
        if self._sim_lathe_excluded:
            parts.append('형상 정보 없어 제외: ' + ', '.join(
                '%s(%s)' % (no, reason) for no, reason in sorted(self._sim_lathe_excluded.items())))
        if self._sim_turnmill_moves:
            done = self._sim_turnmill_moves - self._sim_turnmill_skipped
            if done > 0 and getattr(self.sim_stock, 'engine_name', None) == 'mesh':
                text = '턴밀(M35) 이동 %d개 — 솔리드로 계산' % done
            elif done > 0 and self.sim_engine == 'lathe3d':
                voxel_res = getattr(self.sim_stock, 'voxel_resolution', None)
                size = (' %.2fmm' % voxel_res) if voxel_res else ''
                text = '턴밀(M35) 이동 %d개 — 3D 복셀%s로 계산(선삭 세부는 복셀 크기로 표시)' % (done, size)
            else:
                text = '턴밀(M35) 이동 %d개 — 계산할 수 있는 턴밀 공구가 없음' % self._sim_turnmill_moves
            if self._sim_turnmill_skipped and done > 0:
                text += ', 공구 형상이 없어 제외 %d개' % self._sim_turnmill_skipped
            parts.append(text)
        for no, (why, moves) in sorted(self._sim_lathe_unusable.items()):
            parts.append('%s: %s(이동 %d개)' % (no, why, moves))
            if self._sim_axis_corrected:
                parts.append('진입 방향이 평면과 어긋나 평면 기준으로 공구 축을 정한 가공 %d곳' % self._sim_axis_corrected)
        if self._sim_thread_moves:
            parts.append('G76 나사 %d구간 — 피치 간격 V홈으로 근사(나선은 표시 안 함)' % self._sim_thread_moves)
        if self._sim_no_tool_moves:
            parts.append('공구 번호(T) 없는 이동 %d개 제외' % self._sim_no_tool_moves)
        parts.extend(self._sim_lathe_notes[:3])
        if re.search(r"G4[12](?!\d)", self.last_source_text or ''):
            parts.append('G41/G42 인선 R 보정은 적용하지 않음(테이퍼·원호에서 최대 R·(1-cosθ) 오차)')
        self.sim_status_text = ' / '.join(parts)

    def _apply_lathe_stock_spec(self, spec, resolution=None, enabled=True):
        """LatheStockDialog의 [적용] — spec: nc_lathe_sim.LatheStockSpec."""
        self._sim_cancel_job()
        self.sim_stock_spec = spec
        bounds = spec.bounds()
        safe = self._sim_light()
        mesh_tol = nc_sim_mesh.engine_tolerance(resolution)
        use_mesh = mesh_tol is not None and mesh_engine_available()
        if resolution in (None, 'auto') or isinstance(resolution, str) and resolution in SIM_RES_MESH_KEYS:
            resolution = nc_lathe_sim.auto_resolution(bounds, safe_mode=safe)
        self.sim_resolution = mesh_tol if use_mesh else float(resolution)
        if use_mesh:
            # v3.0.0 초고정밀 엔진 — 선삭은 단면 다각형, 턴밀은 솔리드에서 뺀다
            self.sim_stock = nc_lathe_mesh.LatheMeshStock(bounds, turnmill=self.sim_engine == 'lathe3d', tol=mesh_tol)
            nc_sim.preload_numba()
        elif self.sim_engine == 'lathe3d':
            voxel_res = nc_lathe_sim.turnmill_voxel_resolution(
                bounds, safe_mode=safe, numba_ok=nc_sim.numba_available())
            self.sim_stock = nc_lathe_sim.TurnMillStock(bounds, self.sim_resolution, voxel_res)
        else:
            self.sim_stock = nc_lathe_sim.LatheStock(bounds, self.sim_resolution)
        self._refresh_sim_status_text()             # 복셀 해상도가 정해졌으니 안내 문구를 다시 만든다
        self.sim_enabled = bool(enabled)
        self._note_sim_request(enabled)
        self._reset_sim_stock_progress()
        for name in ('sim_mesh_item', 'sim_edge_item', 'sim_surface_item'):
            item = getattr(self, name, None)
            if item is not None:
                self.gl_view.removeItem(item)
                setattr(self, name, None)
        seq = self._sim_desired_seq()
        if seq is None:
            seq = self.line_to_seq.get(self.current_cursor_line, self.current_cursor_line)
        self._sim_advance_to_seq(seq)
        self._sim_request_mesh_refresh(force=True)
        self.sim_state_changed.emit()
        self.stock_applied.emit()

    def lathe_toolpath_bounds(self, margin=2.0):
        """선삭 절삭 이송의 소재 범위 — {'diameter','length','front_z'}(mm). 없으면 None.
        지름 = 최대 반경 x 2 + 여유, 앞면 Z = 절삭 이송의 최대 Z, 길이 = Z 범위 + 여유."""
        seg = self.sim_seg
        if seg is None:
            return None
        cutting = ~seg['rapid'] & (seg['slot'] >= 0) & (seg['thread_pitch'] <= 0) & ~seg['mill']
        if not cutting.any():
            return None
        pts = np.concatenate([seg['p0'][cutting], seg['p1'][cutting]])
        z_hi, z_lo = float(pts[:, 0].max()), float(pts[:, 0].min())
        radius = float(np.hypot(pts[:, 1], pts[:, 2]).max())
        return {'diameter': 2.0 * (radius + margin), 'length': (z_hi - z_lo) + margin,
                'front_z': z_hi}

    def set_sim_section_mode(self, mode):
        """선반 단면 보기('3q' 3/4 / 'half' 반 / 'full' 전체). 계산은 다시 하지 않는다."""
        if mode not in dict(nc_lathe_sim.SECTION_MODES):
            return
        self.sim_section_mode = mode
        overlay = getattr(self, 'projection_overlay', None)
        if overlay is not None:
            overlay.set_section_mode(mode)
        self._sim_request_mesh_refresh(force=True)

    def _saved_section_mode(self):
        mode = self.settings.value(LatheStockDialog._SETTINGS_GROUP + '/section', '3q')
        return mode if mode in dict(nc_lathe_sim.SECTION_MODES) else '3q'

    def _on_section_button(self, mode):
        """v3.0.1: 뷰어의 단면 버튼. 소재 창의 [보기]와 같은 값이라 저장하고 열린 창에도 맞춘다."""
        self.set_sim_section_mode(mode)
        self.settings.setValue(LatheStockDialog._SETTINGS_GROUP + '/section', mode)
        dialog = self._lathe_stock_dialog
        if dialog is not None:
            with QSignalBlocker(dialog.section_combo):
                dialog.section_combo.setCurrentIndex(dialog.section_combo.findData(mode))

    def _lathe_sim_diagnosis(self):
        """선반 소재가 하나도 깎이지 않았을 때 이유(사람이 읽는 문장)."""
        seg = self.sim_seg
        stock = self.sim_stock
        if seg is None:
            if self._sim_lathe_excluded:
                return '깎을 수 있는 공구가 없습니다 — ' + ', '.join(
                    '%s(%s)' % (no, why) for no, why in sorted(self._sim_lathe_excluded.items()))
            if self._sim_turnmill_skipped:
                return ('턴밀(M35) 공구의 지름(D)·종류를 몰라 깎지 못했습니다 — 툴리스트 D·종류 칸을 확인하세요')
            return '깎을 이동(G01/G02/G03)이 없습니다.'
        upto = int(np.searchsorted(self._sim_seq_keys, self.sim_last_seq, side='right'))
        if upto == 0:
            if self.sim_live_active():
                return ''        # v2.4.10: 커서가 아직 절삭 전이면 경고하지 않는다
            return '선택한 공정까지 깎을 이동이 없습니다.'
        usable = (seg['slot'][:upto] >= 0) & ~seg['rapid'][:upto]
        if not usable.any():
            if self.sim_live_active():
                return ''
            return '선택한 공정까지 절삭 이동이 없습니다(급속 이동뿐).'
        pts = np.concatenate([seg['p0'][:upto][usable], seg['p1'][:upto][usable]])
        z_lo, z_hi = float(pts[:, 0].min()), float(pts[:, 0].max())
        radii = np.hypot(pts[:, 1], pts[:, 2])
        r_lo, r_hi = float(radii.min()), float(radii.max())
        (s_lo, s_hi), (_a, s_r) = stock.extent()
        if z_hi < s_lo or z_lo > s_hi:
            return ('툴패스 Z %.1f~%.1f 가 소재 Z %.1f~%.1f 와 겹치지 않습니다 — 소재 앞면 Z 위치·길이를 확인하세요'
                    % (z_lo, z_hi, s_lo, s_hi))
        if r_lo >= s_r:
            return ('툴패스 반경 %.1f 이상이 소재 반경 %.1f 보다 커서 소재에 닿지 않습니다 — 소재 지름을 확인하세요'
                    % (r_lo, s_r))
        return '툴패스가 소재를 깎지 못했습니다 (공구가 소재에 닿지 않음)'

    def sim_diagnosis(self):
        """소재가 하나도 깎이지 않았을 때 그 이유를 사람이 읽을 문장으로 돌려준다.
        깎였거나 시뮬레이션이 꺼져 있으면 빈 문자열."""
        stock = self.sim_stock
        if stock is None or not self.sim_enabled:
            return ''
        if stock.any_cut():
            return ''
        if getattr(stock, 'is_lathe', False):
            return self._lathe_sim_diagnosis()
        seg = self.sim_seg
        if seg is None:
            if self._sim_excluded:
                return '공구 지름(D) 값이 없어 제외됨: %s' % ', '.join(sorted(self._sim_excluded))
            if self._sim_no_tool_moves:
                return ('공구 번호(T)가 잡히지 않아 이동 %d개가 제외됐습니다 (M6 T.. 공구 교환 확인)'
                        % self._sim_no_tool_moves)
            return '깎을 이동(G01/G02/G03)이 없습니다.'
        upto = int(np.searchsorted(self._sim_seq_keys, self.sim_last_seq, side='right'))
        if upto == 0:
            if self.sim_live_active():
                return ''        # v2.4.10: 커서가 아직 절삭 전이면 경고하지 않는다
            return '선택한 공정까지 깎을 이동이 없습니다.'
        usable = seg['slot'][:upto] >= 0
        if not usable.any():
            if self.sim_live_active():
                return ''
            return '시뮬레이션할 수 있는 이동이 없습니다.'
        pts = np.concatenate([seg['p0'][:upto][usable], seg['p1'][:upto][usable]])
        lo = pts.min(axis=0)
        hi = pts.max(axis=0)
        radius = max((shape.radius for shape in self._sim_tools), default=0.0)
        reach = radius + max((shape.cut_length for shape in self._sim_tools), default=0.0)
        (x_lo, x_hi), (y_lo, y_hi) = stock.extent()
        if not stock.is_voxel and lo[2] >= stock.ztop:
            return ('툴패스의 가장 낮은 Z(%.1f)가 소재 윗면(Z %.1f)보다 위입니다 — '
                    '소재 Z 기준 위치/이동값을 확인하세요' % (lo[2], stock.ztop))
        if (hi[0] + radius < x_lo or lo[0] - radius > x_hi
                or hi[1] + radius < y_lo or lo[1] - radius > y_hi):
            return ('툴패스 X %.1f~%.1f / Y %.1f~%.1f 가 소재 X %.1f~%.1f / Y %.1f~%.1f 와 '
                    '겹치지 않습니다 — 소재 XY 기준 위치를 확인하세요'
                    % (lo[0], hi[0], lo[1], hi[1], x_lo, x_hi, y_lo, y_hi))
        if stock.is_voxel and (hi[2] + reach < stock.zlo or lo[2] - reach > stock.ztop):
            return ('툴패스 Z %.1f~%.1f 가 소재 Z %.1f~%.1f 와 겹치지 않습니다 — '
                    '소재 Z 기준 위치/이동값을 확인하세요' % (lo[2], hi[2], stock.zlo, stock.ztop))
        return '툴패스가 소재를 깎지 못했습니다 (공구가 소재 범위 안에서 소재에 닿지 않음)'

    def _sim_notify_dialog(self):
        for attr in ('_stock_dialog', '_lathe_stock_dialog'):
            dialog = getattr(self, attr, None)
            if dialog is None:
                continue
            try:
                if dialog.isVisible():
                    dialog.refresh_status()
            except RuntimeError:
                setattr(self, attr, None)        # 부모와 함께 이미 파괴된 창 — 참조를 버린다

    def sim_wait(self, timeout_ms=60000):
        """(테스트/스크립트용) 진행 중인 백그라운드 계산이 끝날 때까지 기다린다."""
        waited = 0
        while waited < timeout_ms:
            job = self._sim_job
            if job is None:
                break
            if job.thread is not None:
                job.thread.join(0.01)
            QApplication.processEvents()
            waited += 10
        QApplication.processEvents()
        return self._sim_job is None

    def rapid_cut_warning_count(self):
        stock = self._sim_solid_stock()
        return len(stock.rapid_cut_warnings) if stock is not None else 0

    def rapid_cut_warning_lines(self):
        """급속(G00) 이동이 소재를 깎은 곳의 원본 줄 인덱스(0부터) 목록 —
        중복 없이 오름차순."""
        stock = self._sim_solid_stock()
        if stock is None:
            return []
        lines = {line for line, _seq in stock.rapid_cut_warnings
                 if line is not None and line >= 0}
        return sorted(lines)

    # -- 메쉬 표시 ------------------------------------------------------------
    def _sim_request_mesh_refresh(self, force=False):
        """같은 이벤트 루프 틱 안에서 여러 번 불려도(재생 중 연속 seq 갱신)
        실제 메쉬 재생성은 한 번만 하도록 다음 idle 시점으로 미룬다."""
        if self.sim_stock is None or not self.sim_enabled:
            return
        if force:
            self._sim_do_mesh_refresh()
            return
        live = self.sim_live_active()
        if live:
            self._sim_live_settle_timer.start()
        if self._sim_mesh_refresh_pending:
            return
        self._sim_mesh_refresh_pending = True
        delay = 0
        if live:
            # v2.3.3: 실시간 형상 — 메쉬 다시 만들기가 가장 무겁다. 마지막 갱신 뒤
            # 간격이 차지 않았으면 그만큼 미룬다(그 사이 깎은 것은 다음 갱신에 한꺼번에).
            elapsed_ms = (time.monotonic() - self._sim_mesh_last_time) * 1000.0
            delay = max(0, int(self._sim_live_mesh_interval() - elapsed_ms))
        QTimer.singleShot(delay, lambda: self._sim_do_mesh_refresh(live=True) if live
                          else self._sim_do_mesh_refresh())

    def _sim_color_map(self):
        """color_idx(공정 순번) -> RGBA(0~1). 공정 목록 칩·툴패스 선과 같은
        tool_color_for_index() 색을 그대로 쓴다(v2.0.0 — 섞지 않는다)."""
        return {idx: tuple(float(c) for c in tool_color_for_index(idx)[:3]) + (1.0,)
                for idx in range(len(self.tool_paths))}

    # 소재 면은 조명 없이 정점 색 그대로 그린다. 모서리 선과 겹칠 때 깜빡이지
    # 않도록 면만 살짝 뒤로 민다(polygon offset).
    _SIM_MESH_GL_OPTIONS = {
        GL.GL_DEPTH_TEST: True,
        GL.GL_BLEND: False,
        GL.GL_CULL_FACE: False,
        GL.GL_POLYGON_OFFSET_FILL: True,
        'glPolygonOffset': (1.0, 1.0),
    }
    _SIM_EDGE_GL_OPTIONS = {
        GL.GL_DEPTH_TEST: True,
        GL.GL_BLEND: False,
        GL.GL_CULL_FACE: False,
        GL.GL_POLYGON_OFFSET_FILL: False,
    }

    def _sim_gpu_surface_wanted(self):
        """고해상도 엔진 소재는 셰이더로 직접 그린다(메쉬 600칸 제한 없음). 표시를 못 하면 메쉬로."""
        return (getattr(self.sim_stock, 'engine_name', None) == 'gpu'
                and not self._sim_gpu_display_failed and nc_sim_surface.ZMapSurfaceItem is not None
                and nc_sim_surface._gl is not None)

    def _sim_on_gpu_display_failed(self):
        """GPU 표시를 못 만들었다(GL 3.3 미만 등) — 기존 메쉬 표시로 돌아간다."""
        self._sim_gpu_display_failed = True
        if self.sim_surface_item is not None:
            self.gl_view.removeItem(self.sim_surface_item)
            self.sim_surface_item = None
        self._sim_request_mesh_refresh(force=True)

    def _sim_refresh_gpu_surface(self):
        stock = self.sim_stock
        cap = (nc_sim_surface.SURFACE_GRID_MAX_SAFE if getattr(self, 'safe_mode', False)
               else nc_sim_surface.SURFACE_GRID_MAX)
        xs, ys, Z, C = stock.display_grid(cap)
        palette = nc_sim_surface.build_palette(self._sim_color_map())
        for name in ('sim_mesh_item', 'sim_edge_item'):     # 메쉬 표시에서 넘어왔으면 치운다
            item = getattr(self, name, None)
            if item is not None:
                self.gl_view.removeItem(item)
                setattr(self, name, None)
        if self.sim_surface_item is None:
            self.sim_surface_item = nc_sim_surface.ZMapSurfaceItem(
                glOptions=dict(self._SIM_MESH_GL_OPTIONS), on_failure=self._sim_on_gpu_display_failed)
            self.gl_view.addItem(self.sim_surface_item)
        self.sim_surface_item.set_surface(xs, ys, Z, C, palette, stock.zlo, stock.ztop, mode=self.sim_color_mode)
        self.sim_surface_item.setVisible(self.sim_enabled)

    def _sim_do_mesh_refresh(self, live=False):
        """live=True: 실시간 형상 재생 중 갱신 — 복셀 소재는 거칠게 그린다(v2.3.3)."""
        self._sim_mesh_refresh_pending = False
        if self.sim_stock is None or not self.sim_enabled:
            return
        if self._sim_gpu_surface_wanted():
            self._sim_refresh_gpu_surface()
            self._sim_mesh_last_time = time.monotonic()
            return
        if self.sim_surface_item is not None:        # GPU 표시에서 메쉬 표시로 돌아왔다
            self.gl_view.removeItem(self.sim_surface_item)
            self.sim_surface_item = None
        started = time.monotonic()
        extra = {}
        stock = self._sim_shown or self.sim_stock           # v3.3.0: 다 채우기 전이면 거친 형상
        coarse = bool(live and self.sim_live_active() and self._sim_stock_is_voxel())
        if coarse:
            extra['quads_max'] = self.SIM_LIVE_VOXEL_QUADS_MAX
        ahead = self._sim_ahead
        if ahead is not None:
            ahead.hold(True)
        try:
            if getattr(stock, 'is_lathe', False):
                verts, faces, colors, edge_verts = stock.display_mesh(
                    self._sim_display_grid_max(), color_map=self._sim_color_map(),
                    mode=self.sim_color_mode, section=self.sim_section_mode, **extra
                )
            else:
                verts, faces, colors, edge_verts = stock.display_mesh(
                    self._sim_display_grid_max(), color_map=self._sim_color_map(),
                    mode=self.sim_color_mode, **extra
                )
        finally:
            if ahead is not None:
                ahead.hold(False)
        self._sim_mesh_coarse_shown = coarse
        meshdata = gl.MeshData(vertexes=verts, faces=faces, vertexColors=colors)
        if self.sim_mesh_item is None:
            # 셰이더·조명·법선 없이 정점 색만으로 채운다(구형 GL 드라이버 호환)
            self.sim_mesh_item = gl.GLMeshItem(
                meshdata=meshdata, smooth=True, computeNormals=False, shader=None,
                drawEdges=False, glOptions=dict(self._SIM_MESH_GL_OPTIONS),
            )
            self.gl_view.addItem(self.sim_mesh_item)
        else:
            self.sim_mesh_item.setMeshData(meshdata=meshdata)
        self.sim_mesh_item.setVisible(self.sim_enabled)
        # 모서리 선 — 소재 외곽과 절삭 단차 경계
        if self.sim_edge_item is None:
            self.sim_edge_item = gl.GLLinePlotItem(
                pos=edge_verts, mode='lines', color=nc_sim.EDGE_COLOR, width=1.0,
                antialias=False, glOptions=dict(self._SIM_EDGE_GL_OPTIONS),
            )
            self.gl_view.addItem(self.sim_edge_item)
            self._apply_table_rotation(getattr(self, 'current_seq', 0))    # v3.2.0: 새로 만든 형상도 지금 각도로
        else:
            self.sim_edge_item.setData(pos=edge_verts)
        self.sim_edge_item.setVisible(self.sim_enabled)
        now = time.monotonic()
        self._sim_mesh_last_time = now
        if live:
            self._sim_mesh_last_cost = now - started

    def clear_stock(self):
        """v2.4.6: [소재 지우기] — 소재·가공 형상(메쉬)·진행 표시를 모두 지우고 시뮬레이션을 끈다."""
        self._sim_cancel_job()
        self.sim_stock = None
        self.sim_stock_spec = None
        self.sim_enabled = False
        self._sim_instant = False
        self._sim_live_wanted = False
        self._sim_snapshots = {}
        self.sim_last_seq = -1
        for name in ('sim_mesh_item', 'sim_edge_item', 'sim_surface_item'):
            item = getattr(self, name, None)
            if item is not None:
                self.gl_view.removeItem(item)
                setattr(self, name, None)
        self.request_collision_check()
        self.sim_status_text = ''
        self._sim_set_progress('')
        self.sim_state_changed.emit()

    def _on_shape_button_toggled(self, checked):
        """v2.4.6: [가공형상즉시보기] — 켜면 소재를 깎은 가공 형상을 바로 계산해 보인다."""
        if checked and self.sim_stock is None:
            self._sync_shape_button()
            QMessageBox.information(self, '가공형상즉시보기', '먼저 상단 [소재]에서 소재를 설정하세요.')
            return
        self.set_sim_enabled(checked)

    def _sync_shape_button(self):
        overlay = getattr(self, 'projection_overlay', None)
        if overlay is not None:
            overlay.set_shape_checked(bool(self.sim_enabled and self.sim_stock is not None))

    def _note_sim_request(self, enabled):
        """v2.5.3: 소재 적용 때 [예]였는지 기억한다. PG 매칭 중의 [예]는 실시간 형상(PG 매칭을
        끄면 같이 꺼짐), PG 매칭이 꺼진 채 켠 것은 [가공형상즉시보기]로 본다(안드로이드와 같다)."""
        self._sim_live_wanted = bool(enabled)
        self._sim_instant = False       # v2.6.6: 소재를 적용하면 [가공형상 즉시 보기]는 늘 꺼짐으로 시작

    def set_sim_enabled(self, enabled, _auto=False):
        if not _auto:
            self._sim_instant = bool(enabled)       # 사용자가 직접(즉시보기 버튼 등) 켜고 끈 것
            if enabled:
                self._sim_live_wanted = True
        self.sim_enabled = bool(enabled) and self.is_sim_available() and self.sim_stock is not None
        if self.sim_mesh_item is not None:
            self.sim_mesh_item.setVisible(self.sim_enabled)
        if self.sim_edge_item is not None:
            self.sim_edge_item.setVisible(self.sim_enabled)
        if self.sim_surface_item is not None:
            self.sim_surface_item.setVisible(self.sim_enabled)
        if self.sim_enabled:
            # 꺼져 있는 동안 공정 선택이 바뀌었을 수 있으니 결과를 다시 맞춘다
            self._sim_recompute_for_selection()
            self._sim_request_mesh_refresh(force=True)
        self.sim_state_changed.emit()

    def set_sim_color_mode(self, mode):
        """소재 색상 모드('tool' 공정 색 / 'depth' 깎인 깊이 / 'solid' 단색).
        계산은 다시 하지 않고 색만 바꿔 다시 그린다."""
        if mode not in dict(self.SIM_COLOR_MODES):
            return
        self.sim_color_mode = mode
        self._sim_request_mesh_refresh(force=True)

    # -- STL 내보내기 ---------------------------------------------------------
    def export_stock_stl(self, path):
        if getattr(self.sim_stock, 'is_lathe', False) and getattr(self.sim_stock, 'engine_name', None) != 'mesh':
            raise ValueError('선반 소재는 해상도를 초고정밀(솔리드)로 [적용]해야 STL로 내보낼 수 있습니다.')
        if self.sim_stock is None:
            raise ValueError('먼저 소재를 설정해야 합니다.')
        if self._sim_job is not None or self._sim_solid is not None:
            raise ValueError('형상 계산이 진행 중입니다. 끝난 뒤 다시 시도하세요.')
        verts, faces, _colors = self.sim_stock.to_mesh()
        nc_sim.write_stl_binary(path, verts, faces)

    # -- 팝업 -----------------------------------------------------------------
    def open_stock_dialog(self, parent=None):
        if self.is_lathe_mode():
            if self._lathe_stock_dialog is None:
                self._lathe_stock_dialog = LatheStockDialog(self, parent or self)
            dialog = self._lathe_stock_dialog
        else:
            if self._stock_dialog is None:
                self._stock_dialog = StockDialog(self, parent or self)
            dialog = self._stock_dialog
        dialog.refresh_from_viewer()
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        return dialog

    def machine_types(self):
        return list(self.machine_specs.keys())

    def machine_spec(self, machine_type=None):
        machine_type = machine_type or self.current_machine_type
        return dict(self.machine_specs.get(machine_type, {}))

    def set_machine_type(self, machine_type, init_camera=False):
        if machine_type not in self.machine_specs:
            return
        self.current_machine_type = machine_type
        # v1.6.4: 선반은 축 배치가 달라 투영 버튼 구성과 축 화살표 문자를
        # 함께 갈아 끼운다. 밀링으로 되돌아오면 원래대로 복구된다.
        self._apply_lathe_mode_ui()
        if is_lathe_machine(machine_type):
            if init_camera:
                self.set_camera_projection("LATHE")
                init_camera = False
        if init_camera:
            self.set_camera_projection("XY")
        self._save_machine_specs()
        if self.last_source_text:
            self.last_render_signature = None
            self.set_source_text(self.last_source_text)

    def _apply_lathe_mode_ui(self):
        """선반/밀링 전환에 따라 투영 버튼과 축 화살표 문자를 갱신한다(v1.6.4).

        오버레이가 만들어지지 않았거나(생성 실패) 축이 아직 없을 수도 있으므로
        어느 쪽이 실패해도 뷰어 전체를 잃지 않게 감싼다."""
        lathe = self.is_lathe_mode()
        overlay = getattr(self, "projection_overlay", None)
        if overlay is not None:
            try:
                overlay.set_lathe_mode(lathe)
                self.gl_view._reposition_top_left()
            except Exception:
                pass
        if not lathe:
            # v1.6.5: 밀링으로 돌아오면 선반 뷰에서 걸어 둔 회전 잠금/
            # 드래그줌이 남아있지 않게 확실히 되돌린다(콤보에서 장비만
            # 바꾸고 투영 버튼은 안 눌렀을 수도 있으므로 여기서도 정리).
            gl_view = getattr(self, "gl_view", None)
            if gl_view is not None:
                gl_view.orbit_locked = False
                try:
                    gl_view.set_drag_zoom_active(False)
                except Exception:
                    pass
            view_cube = getattr(self, "view_cube", None)
            if view_cube is not None:
                try:
                    view_cube.setVisible(True)
                except Exception:
                    pass
        try:
            self._place_coord_overlay(lathe)
        except Exception:
            pass
        try:
            if getattr(self, "_axis_items", None):
                self._add_axis_lines()
        except Exception:
            pass

    def _place_coord_overlay(self, lathe):
        """v1.6.8: 좌표 오버레이와 투영 오버레이 모두 화면 하단(재생
        속도바 바로 위)에 나란히 뜬다 — 밀링/선반 공통(사용자 확정,
        2026-09-06). 이전에는 선반일 때만 좌표가 하단으로 내려가고
        밀링은 좌상단에 남았지만, 이제 lathe 인자는 배치에 더 이상
        쓰이지 않는다(호출부 호환을 위해 시그니처만 유지). 투영 버튼
        세트(ISO/XY/XZ/YZ vs ISO/선반) 자체는 set_lathe_mode()가
        그대로 갈아 끼운다 — 손대지 않는다."""
        gl_view = getattr(self, "gl_view", None)
        if gl_view is None:
            return
        coord_overlay = getattr(self, "coord_overlay", None)
        if coord_overlay is not None:
            if coord_overlay in gl_view.top_left_widgets:
                gl_view.top_left_widgets.remove(coord_overlay)
            gl_view.bottom_coord_widget = coord_overlay
            # v2.6.4: 좌표는 재생 정보 묶음(재생 바)의 첫 줄로 들어간다.
            bar = getattr(self, "playback_bar", None)
            if bar is not None:
                bar.set_coord_widget(coord_overlay)
                gl_view._reposition_bottom_bar()
        projection_overlay = getattr(self, "projection_overlay", None)
        if projection_overlay is not None:
            # v2.4.1: 투영(위치 · ISO · XY · XZ · YZ) 오버레이는 3D 화면 왼쪽 위에 둔다.
            # 좌표 오버레이와 재생바는 하단 그대로.
            gl_view.bottom_projection_widget = None
            if projection_overlay not in gl_view.top_left_widgets:
                gl_view.top_left_widgets.append(projection_overlay)
        gl_view._reposition_top_left()
        gl_view._reposition_bottom_coord()

    def update_machine_spec(self, machine_type, specs):
        if machine_type not in self.machine_specs:
            self.machine_specs[machine_type] = {}
        self.machine_specs[machine_type] = {
            str(key): str(value).strip() for key, value in specs.items()
        }
        self.set_machine_type(machine_type)

    # 뷰 큐브의 6개 면과 같은 각도 규약: elevation/azimuth는
    # GLViewWidget.cameraPosition()의 구면 좌표와 동일하게 해석된다.
    _VIEW_PROJECTIONS = {
        "ISO": (30, -45),
        "XY": (90, -90),
        "XZ": (0, -90),
        "YZ": (0, 0),
        # 선반 평면 뷰(v1.6.4). 월드 XZ 평면을 정면에서 보므로 화면에서
        # 기계 Z가 수평(오른쪽 +), 기계 X(지름)가 수직(위 +)으로 보인다.
        "LATHE": (0, -90),
        # v1.7.1: 극좌표(G12.1) 전용 뷰 — 주축 방향(월드 X)에서 정면으로
        # 본다. 월드 YZ 평면이 화면에 오므로 화면 가로가 월드 Y(=C),
        # 세로가 월드 Z(=X 반경)다 — G12.1 형상이 놓인 평면 그대로.
        "LATHE_XC": (0, 0),
    }

    def set_camera_angles(self, elevation, azimuth, distance=None, recenter=False):
        """카메라 방향만 바꾼다. distance를 안 주면 현재 줌 배율을 유지한다.
        v2.4.2: 뷰를 바꿔도 위치 찍기 모드는 그대로 유지한다.

        recenter=True면 카메라 중심(pos)을 원점으로 되돌려, 그동안 드래그로
        치우쳐 있던 좌표가 화면 정중앙으로 다시 온다(v1.6.2, ISO 버튼 요청)."""
        kwargs = {"elevation": elevation, "azimuth": azimuth}
        if distance is not None:
            kwargs["distance"] = distance
        if recenter:
            kwargs["pos"] = Vector(0, 0, 0)
        self.gl_view.setCameraPosition(**kwargs)

    # v1.6.3: 투영 버튼을 누르면 경로 전체가 화면 안에 들어오도록 거리도
    # 함께 맞춘다(줌 전체 보기). 여유 배율(경로가 화면 가장자리에 딱 붙지
    # 않게) — 값이 클수록 더 축소되어 보인다.
    _ZOOM_TO_FIT_MARGIN = 1.25
    _ZOOM_TO_FIT_FALLBACK_DISTANCE = 200

    def _distance_for_radius(self, radius):
        """반지름 radius인 구가 화면 안에 다 들어오는 카메라 거리. radius가
        없거나 0 이하면 None(호출자가 고정 기본값을 쓰게 한다)."""
        if not radius or radius <= 0.0:
            return None
        view = self.gl_view
        width = max(float(view.width()), 1.0)
        height = max(float(view.height()), 1.0)
        aspect = width / height
        fov = max(float(view.opts.get("fov", 60.0)), 1.0)
        half_tan = tan(radians(fov) / 2.0)
        # 세로/가로 중 더 좁은 쪽(aspect와 1 중 작은 값)에 맞춰 거리를 정해야
        # 두 방향 모두 경로가 화면 밖으로 벗어나지 않는다.
        limiting_ratio = min(1.0, aspect)
        distance = radius / (half_tan * limiting_ratio) * self._ZOOM_TO_FIT_MARGIN
        return max(distance, 10.0)

    def _zoom_to_fit_distance(self):
        """현재 로드된 경로 전체(gl_view.scene_radius, 원점 기준)가 화면
        안에 다 들어오는 카메라 거리. 경로가 없으면(반지름 0) None."""
        radius = getattr(self.gl_view, "scene_radius", 0.0) or 0.0
        return self._distance_for_radius(radius)

    def _lathe_path_center_and_radius(self):
        """선반 경로 전체를 감싸는 바운딩박스의 중심과, 그 중심에서 화면에
        다 들어오는 데 필요한 반지름(대각선의 절반)을 반환한다(v1.6.5).

        선반은 X(지름)가 반경으로 변환되어 항상 화면 절반(월드 Z>=0)에만
        그려지므로, 원점 기준 scene_radius/recenter(0,0,0)를 그대로 쓰면
        경로가 화면 위쪽에 쏠려 보인다(v1.6.4에서 보고된 문제). 밀링 경로는
        건드리지 않도록 이 메서드는 선반 투영에서만 호출한다."""
        min_pt = None
        max_pt = None
        for path_data in self.tool_paths.values():
            for node in path_data:
                if not node.get("valid"):
                    continue
                pt = node.get("pt")
                if pt is None:
                    continue
                if min_pt is None:
                    min_pt = [float(v) for v in pt]
                    max_pt = [float(v) for v in pt]
                else:
                    for axis in range(3):
                        value = float(pt[axis])
                        if value < min_pt[axis]:
                            min_pt[axis] = value
                        if value > max_pt[axis]:
                            max_pt[axis] = value
        if min_pt is None:
            return None, None
        center = [(min_pt[axis] + max_pt[axis]) / 2.0 for axis in range(3)]
        half_diagonal = sum(((max_pt[axis] - min_pt[axis]) / 2.0) ** 2 for axis in range(3)) ** 0.5
        return center, max(half_diagonal, 1.0)

    def set_camera_projection(self, view_type):
        preset = self._VIEW_PROJECTIONS.get(view_type)
        if preset is None:
            return
        elevation, azimuth = preset
        lathe = self.is_lathe_mode()
        # v1.6.5: 다른 투영으로 바꾸면 드래그줌 사각형 진행 상태가 애매해
        # 지므로 취소한다. 선반 평면 뷰("선반"/"XC" 버튼)에서만 좌드래그를
        # 회전 대신 팬으로 잠근다(지침 3항 — 회전하면 평면이 깨짐). v1.7.1:
        # "XC"도 정면 평면 뷰이므로 같은 잠금을 적용한다.
        self.gl_view.set_drag_zoom_active(False)
        self.gl_view.orbit_locked = lathe and view_type in ("LATHE", "LATHE_XC")
        view_cube = getattr(self, "view_cube", None)
        if view_cube is not None:
            # v1.6.6: 선반 ISO에서도 뷰 큐브를 숨긴다 — orbit_locked는
            # "선반" 평면 뷰에서만 켜지므로, ISO에서는 뷰 큐브가 그대로
            # 보이고 클릭돼 임의 각도로 돌아갈 수 있었다(항목6: 선반
            # 시뮬레이션은 ISO/선반 두 각도로만 봐야 한다). 밀링은
            # lathe가 항상 False라 기존 동작(뷰 큐브 항상 보임) 그대로다.
            view_cube.setVisible(not (lathe or self.gl_view.orbit_locked))
        if lathe:
            # v1.6.5: 원점이 아니라 경로 바운딩박스 중심으로 맞춰야 지름이
            # 반경으로 변환된 경로가 화면 정중앙에 온다(밀링은 원래대로
            # 원점 recenter를 그대로 쓴다 — 아래 else 분기, 동작 불변).
            center, radius = self._lathe_path_center_and_radius()
            distance = self._distance_for_radius(radius) or self._ZOOM_TO_FIT_FALLBACK_DISTANCE
            self.set_camera_angles(elevation, azimuth, distance=distance, recenter=False)
            self.gl_view.setCameraPosition(pos=Vector(*center) if center is not None else Vector(0, 0, 0))
        else:
            # v1.6.3: ISO뿐 아니라 4개 투영 버튼 전부 같은 동작 — 좌표를 화면
            # 중앙으로 되돌리고(recenter), 로드된 경로 전체가 한눈에 들어오도록
            # 자동으로 줌 아웃/인 한다(경로가 없으면 기존 고정값 200을 쓴다).
            distance = self._zoom_to_fit_distance() or self._ZOOM_TO_FIT_FALLBACK_DISTANCE
            self.set_camera_angles(elevation, azimuth, distance=distance, recenter=True)

    def _clear_path_items(self):
        for item_list in self.tool_marker_items.values():
            for item in item_list:
                self.gl_view.removeItem(item)
        self.tool_marker_items = {}
        for item_list in self.plot_items.values():
            for item in item_list:
                self.gl_view.removeItem(item)
        self._clear_dynamic_trace_items()
        self.cursor_sphere.setVisible(False)

    def _clear_dynamic_trace_items(self):
        for item in self.dynamic_trace_items:
            self.gl_view.removeItem(item)
        self.dynamic_trace_items = []

    def _normalize_tool_no(self, value):
        try:
            return "T%02d" % int(value)
        except (TypeError, ValueError):
            return ""

    def _make_process_key(self, process_no, tool_no):
        return "P%03d_%s" % (process_no, tool_no or "T00")

    def _code_without_comments(self, line):
        code = str(line or "").split(";", 1)[0]
        return re.sub(r"\([^()]*\)", "", code)

    _M30_RE = re.compile(r"M30(?!\d)")
    _M98_RE = re.compile(r"M98(?!\d)")
    _M99_RE = re.compile(r"M99(?!\d)")
    _M98_P_RE = re.compile(r"P0*(\d+)(?!\d)")
    _M98_L_RE = re.compile(r"L0*(\d+)(?!\d)")
    _SUBPROGRAM_HEADER_RE = re.compile(r"^\s*O0*(\d+)\b")
    # v1.7.4: N 라벨 점프(M99 P<n>)용 — 뒤에 지령이 붙어도 잡는다
    # ("N1 (COMMENT)", "N1 G0X0" 모두 매치). 공정 경계 판정용
    # LATHE_N_LINE_RE(= "N만 있는 줄"만 매치, 아래)와는 목적이 달라
    # 재사용하지 않는다.
    _N_LABEL_RE = re.compile(r"^\s*N0*(\d+)")
    _SUBPROGRAM_MAX_DEPTH = 10
    # 무한 루프(M99 Pn이 자기 앞으로 되돌아오는 프로그램 등) 방지용 스텝
    # 상한. 실사용 최대치(사용자 제공 1111.nc 확장 결과 19,653줄)의 10배
    # 이상 여유를 둔다.
    _SUBPROGRAM_MAX_STEPS = 200_000

    # v1.6.9: 선반 공정 경계를 Tnn00에서 "N번호 ~ M0/M1/M30"으로 옮긴다
    # (사용자 확정, 2026-09-06) — 복귀+다음공구 예약을 한 줄에 쓰는
    # 프로그램(예: "G00 X200. Z200. T0300")에서 그 T워드가 새 공정을
    # 열어버려, 복귀 이동이 이전 위치가 아니라 새 공정 쪽에 붙어 그려지던
    # 버그를 고친다. LATHE_N_LINE_RE/LATHE_ANY_T_LINE_RE는
    # NC_Tool_List.LATHE_N_RE/LATHE_ANY_T_RE(공구리스트 파서)와 반드시
    # 같은 패턴이어야 한다 — 두 모듈은 순환 임포트를 피하려 상수를
    # 공유하지 않고 복제해 두며, 드리프트는
    # test_lathe_n_line_pattern_matches_tool_list_parser로 막는다.
    LATHE_N_LINE_RE = re.compile(r"^\s*N(\d+)\s*$")
    LATHE_ANY_T_LINE_RE = re.compile(r"T(\d{4})(?!\d)", re.I)
    # N 라인이 하나도 없어 Tnn00 기준으로 폴백할 때가 아니면, 공정이 닫혀
    # 있는 동안(M0/M1/M30 ~ 다음 N) 생기는 경로 노드는 전부 이 더미
    # 버킷으로 흘려보낸 뒤 파싱 끝에서 통째로 버린다 — "공정 = 수행하는
    # 부분"이라는 정의대로, 그 구간의 잔여 이동이 어느 공정에도 딸려
    # 붙지 않게 하기 위해서다(process_nc_lines의 tool_paths[current_tool]
    # .append 호출 지점을 전부 건드리지 않고, current_tool 자체를 이
    # 버킷으로 잠깐 돌려놓는 방식).
    _LATHE_CLOSED_PROCESS_KEY = "__lathe_closed_gap__"

    def _lathe_n_blocks(self, sequence):
        """v1.6.9: `sequence`(process_nc_lines가 실제로 순회할, 원본 줄번호
        보존된 (idx, line) 목록 — _expand_lathe_subprograms 결과와 완전히
        같은 것이어야 한다)를 훑어 N 블록 경계와 블록별 대표 공구번호를
        구한다. 서브프로그램 반복 호출로 같은 원본 줄번호가 여러 번 나올
        수 있어 원본 줄번호가 아니라 **시퀀스 안에서의 위치**로 블록을
        나눈다 — 그래야 반복된 두 번째 실행도 별도 공정으로 잡힌다.

        블록 안 공구번호 선택 우선순위는 NC_Tool_List.parse_lathe_program()
        과 동일하다: ① 옵셋이 살아있는 Tnnnn(뒤 두 자리 != '00', T0000
        제외) 중 첫 번째, ② 없으면 Tnn00(T0000 제외) 중 첫 번째.

        반환값 (block_start_positions: set[int], block_tool_at_position:
        dict[int, str]) — N 라인이 하나도 없으면 둘 다 빈 채로 반환되고,
        호출부는 기존 Tnn00 기준으로 자동 폴백한다(2026-09-06 확정)."""
        n_positions = [
            pos for pos, (_, raw) in enumerate(sequence)
            if self.LATHE_N_LINE_RE.match(raw)
        ]
        block_tool_at_position = {}
        for order, start in enumerate(n_positions):
            end = n_positions[order + 1] if order + 1 < len(n_positions) else len(sequence)
            tool_digits = ""
            fallback_digits = ""
            for pos in range(start + 1, end):
                code = self._code_without_comments(sequence[pos][1]).upper()
                found = False
                for match in self.LATHE_ANY_T_LINE_RE.finditer(code):
                    digits = match.group(1)
                    if digits == "0000":
                        continue
                    if digits[2:] != "00":
                        tool_digits = digits
                        found = True
                        break
                    if not fallback_digits:
                        fallback_digits = digits
                if found:
                    break
            digits = tool_digits or fallback_digits
            block_tool_at_position[start] = self._normalize_tool_no(digits[:2]) if digits else ""
        return set(n_positions), block_tool_at_position

    class _SubprogramFrame:
        """v1.7.4: `_expand_subprograms()`의 호출 스택 한 칸. `start`/`end`는
        이 프레임이 실행 중인 프로그램 구간(본 프로그램 또는 서브프로그램
        본문)의 [start, end) 원본 줄 범위, `pc`는 다음에 실행할 줄
        번호(원본 idx), `repeat_left`는 `M98 P… L<n>`으로 남은 반복 횟수
        (본 프로그램 프레임은 항상 1 — 반복 개념이 없다)."""
        __slots__ = ("start", "end", "pc", "repeat_left")

        def __init__(self, start, end, pc, repeat_left):
            self.start = start
            self.end = end
            self.pc = pc
            self.repeat_left = repeat_left

    def _expand_subprograms(self, lines):
        """v1.7.4: M98 P<번호> [L<반복>] 서브프로그램 호출을 그 자리에
        펼치고, M99 / M99 P<n>을 해석한다. **선반·밀링 공용**(사용자 확정
        — 요구 3). Fanuc 표준(사용자 확인): M30 뒤에 O<번호> 헤더로
        시작하는 서브프로그램이 붙고, 본문은 다음 O헤더(또는 파일 끝)까지,
        단 그 안에서 실제로 실행되는 범위는 M99를 만나는 곳까지다.

        규칙(전부 사용자 확정, 2026-09-07):
        - 파일 전체에 M98이 하나도 없으면 확장을 **하지 않고**
          `list(enumerate(lines))`를 그대로 돌려준다(확정 A) — 밀링 기존
          동작은 완전히 그대로고, 선반은 M30 뒤 내용도 그려지게 된다
          (append_nc_programs로 이어붙인 여러 프로그램을 포함해서).
        - 반복은 `L` 워드가 있을 때만이다(확정 E) — `M98 P0001 L2`처럼.
          `P51002` 같은 "앞자리가 반복수" 축약형은 쓰지 않는다.
        - `M99 P<n>`은 **`N<n>` 라벨로 점프**한다(확정 D): 서브프로그램
          안이면 그 호출자(caller)의 N<n>으로, 본 프로그램 안이면 자기
          자신의 N<n>으로. 라벨이 없으면: 서브프로그램은 일반 M99(= 호출자
          복귀)로 폴백하고, 본 프로그램은 그 자리에서 끝낸다.
        - 본 프로그램의 P 없는 `M99`은 무시하고 다음 줄로 진행한다
          (확정 F) — "M99 = N번호를 찾는 호출"인데 찾을 N이 없으면 지시가
          없는 것이고, 여기서 끝내면 뒤에 남은 본 프로그램이 안 그려져
          그림이 사라지는 쪽으로 틀린다.
        - `M99 P<n>`은 반복(`repeat_left`)을 적용하지 않고 그 자리에서
          즉시 빠져나간다 — 제어가 다른 지점으로 명시적으로 넘어가므로
          "이 서브프로그램을 다시 도는" 개념이 없다(Fanuc 실기와 동일).

        반환값은 (원본 줄번호, 줄 텍스트) 쌍의 리스트다 — 서브프로그램
        본문은 같은 원본 줄번호로 여러 번 나올 수 있는데(반복 호출), 원본
        줄번호를 그대로 들고 있어야 src_line 기반 커서/공정 동기화가
        깨지지 않는다(에디터에서 그 줄을 클릭하면 그 줄이 '마지막으로
        실행된' 위치로 맞춰진다).

        정의되지 않은 P번호나 `_SUBPROGRAM_MAX_DEPTH`를 넘는 중첩 호출은
        조용히 무시한다(파싱이 죽지 않게) — U/W 증분 지령이나 G90/G92/G94
        선반 고정 사이클은 그대로 미구현으로 둔다(LATHE_MODE_GUIDELINES.md
        §8, 승인 후 별도 단계)."""
        code_cache = [self._code_without_comments(raw).upper() for raw in lines]

        if not any(self._M98_RE.search(code) for code in code_cache):
            return list(enumerate(lines))

        m30_idx = None
        for i, code in enumerate(code_cache):
            if self._M30_RE.search(code):
                m30_idx = i
                break

        subprograms = {}
        if m30_idx is not None:
            headers = []
            for i in range(m30_idx + 1, len(lines)):
                header_match = self._SUBPROGRAM_HEADER_RE.match(self._code_without_comments(lines[i]))
                if header_match:
                    headers.append((int(header_match.group(1)), i))
            for pos, (prog_no, start) in enumerate(headers):
                end = headers[pos + 1][1] if pos + 1 < len(headers) else len(lines)
                subprograms.setdefault(prog_no, (start + 1, end))

        main_start = 0
        main_end = m30_idx + 1 if m30_idx is not None else len(lines)

        n_label_cache = {}

        def n_labels(scope):
            """scope = (start, end) 범위 안의 {N번호: 줄번호}. 같은 N이
            두 번 나오면 먼저 나온 것(Fanuc 관례)."""
            table = n_label_cache.get(scope)
            if table is not None:
                return table
            start, end = scope
            table = {}
            for i in range(start, end):
                match = self._N_LABEL_RE.match(lines[i])
                if match:
                    table.setdefault(int(match.group(1)), i)
            n_label_cache[scope] = table
            return table

        Frame = self._SubprogramFrame
        frames = [Frame(main_start, main_end, main_start, 1)]
        result = []
        steps = 0

        while frames and steps < self._SUBPROGRAM_MAX_STEPS:
            frame = frames[-1]
            if frame.pc >= frame.end:
                # 본문(또는 본 프로그램) 끝 = 암묵적 M99. L 반복이 남아
                # 있으면 처음부터 다시 돈다 — M98 P… L<n>은 "본문 전체를
                # n번" 돈다는 뜻이라, M99가 본문 중간에 있어도 다음 반복은
                # 항상 본문 시작으로 되돌아간다.
                # steps도 여기서 반드시 센다 — 본문이 빈 채로(start==end)
                # L이 아주 큰 값이면 줄을 한 번도 못 내면서 이 분기만
                # 무한히 도는 진짜 무한루프가 된다.
                steps += 1
                frame.repeat_left -= 1
                if frame.repeat_left > 0:
                    frame.pc = frame.start
                else:
                    frames.pop()
                continue

            idx = frame.pc
            code = code_cache[idx]
            result.append((idx, lines[idx]))
            frame.pc += 1
            steps += 1

            m99_match = self._M99_RE.search(code)
            if m99_match:
                p_match = self._M98_P_RE.search(code)
                is_main = len(frames) == 1
                if p_match:
                    n = int(p_match.group(1))
                    if is_main:
                        target = n_labels((frame.start, frame.end)).get(n)
                        if target is not None:
                            frame.pc = target
                        else:
                            # 확정 D: 라벨이 없으면 그 자리에서 끝낸다.
                            frames.pop()
                    else:
                        # 서브프로그램의 M99 P<n> — 반복 미적용, 즉시 반환.
                        frames.pop()
                        if frames:
                            caller = frames[-1]
                            target = n_labels((caller.start, caller.end)).get(n)
                            if target is not None:
                                caller.pc = target
                            # else: 라벨 없음 -> 폴백 = 이미 일반 복귀 지점
                elif is_main:
                    # 확정 F: 본 프로그램의 P 없는 M99은 무시하고 계속.
                    pass
                else:
                    # 서브프로그램의 일반 M99 — 반복(L) 적용 후 반환/재실행.
                    frame.repeat_left -= 1
                    if frame.repeat_left > 0:
                        frame.pc = frame.start
                    else:
                        frames.pop()
                continue

            if len(frames) < self._SUBPROGRAM_MAX_DEPTH and self._M98_RE.search(code):
                p_match = self._M98_P_RE.search(code)
                if p_match:
                    body = subprograms.get(int(p_match.group(1)))
                    if body is not None:
                        l_match = self._M98_L_RE.search(code)
                        repeat = max(1, int(l_match.group(1))) if l_match else 1
                        frames.append(Frame(body[0], body[1], body[0], repeat))

        return result

    def _process_time_suffix(self, process_key):
        """v1.6.7: 공정별 경로 필터 항목 끝에 붙일 " | MM:SS" 조각.

        시간이 0초인 공정도 "00:00"으로 함께 적는다 — 공정마다 시간이
        붙었다 말았다 하면 목록을 훑을 때 오히려 헷갈린다. 아직 시간을
        계산하지 않았을 때(경로 파싱 전)만 빈 문자열이다."""
        if not self.process_time_sec:
            return ""
        seconds = self.process_time_sec.get(process_key)
        if seconds is None:
            return ""
        return " | %s" % format_duration(seconds)

    def _tool_display_text(self, process_key):
        tool_no = self.process_tool_map.get(process_key)
        if not tool_no:
            return "초기 구간"
        match = re.search(r"T(\d+)", tool_no, re.I)
        if not match:
            return "공정 | %s | 이름 없음%s" % (tool_no, self._process_time_suffix(process_key))
        number = int(match.group(1))
        normalized_tool_no = "T%02d" % number
        name = (
            self.tool_name_map.get(normalized_tool_no)
            or self.tool_name_map.get("T%d" % number)
            or self.tool_name_map.get(str(number))
            or "이름 없음"
        )
        process_match = re.match(r"P(\d+)_", process_key)
        process_label = "공정 %02d" % int(process_match.group(1)) if process_match else "공정"
        return "%s | %s | %s%s" % (
            process_label, normalized_tool_no, name, self._process_time_suffix(process_key)
        )

    def _partial_filter_selection(self):
        """공정 필터에서 일부만 선택돼 있으면 그 키 집합, 아니면(전체/없음) None."""
        lst = self.tool_filter_list
        if lst is None or lst.count() == 0:
            return None
        keys = {lst.item(row).data(Qt.UserRole) for row in range(lst.count())}
        chosen = {item.data(Qt.UserRole) for item in lst.selectedItems()}
        if not chosen or chosen == keys:
            return None
        return chosen

    def _refresh_tool_filter(self, keep_selection=False):
        if self.tool_filter_list is None:
            return
        selected = set()
        restore = getattr(self, '_restore_filter_keys', None)
        if restore and not keep_selection and (set(restore) & set(self.tool_paths)):
            keep_selection = True
            selected = set(restore)
        if keep_selection and not selected:
            for item in self.tool_filter_list.selectedItems():
                selected.add(item.data(Qt.UserRole))
        with QSignalBlocker(self.tool_filter_list):
            self.tool_filter_list.clear()
            for idx, tool in enumerate(self.tool_paths):
                item = QListWidgetItem(color_chip_icon(tool_color_for_index(idx)), self._tool_display_text(tool))
                item.setData(Qt.UserRole, tool)
                self.tool_filter_list.addItem(item)
                if not keep_selection or tool in selected:
                    item.setSelected(True)
        self.update_visible_paths()

    def select_all_tools(self, selected=True):
        if self.tool_filter_list is None:
            return
        with QSignalBlocker(self.tool_filter_list):
            for row in range(self.tool_filter_list.count()):
                self.tool_filter_list.item(row).setSelected(selected)
        self.update_visible_paths()

    @staticmethod
    def tool_axis_from_rotary(is_ac, a_deg, b_deg, c_deg):
        """G43.4(공구 중심점 제어)에서 회전축 값이 정하는 공구 축(월드, 단위벡터).

        A→C 장비: Rz(C)·Rx(A)·z, B→C 장비: Rz(C)·Ry(B)·z. 규칙은 G68.2의 I=C/J=A 대응과
        O3210.NC의 벡터 방향 진입 이동(-축 방향, 오차 0.001°)으로 확인했다. G43.4는
        I/J/K를 쓰지 않는다 — 방향은 회전축 값만으로 결정된다."""
        c = np.radians(c_deg)
        if is_ac:
            a = np.radians(a_deg)
            return (float(np.sin(a) * np.sin(c)), float(-np.sin(a) * np.cos(c)), float(np.cos(a)))
        b = np.radians(b_deg)
        return (float(np.sin(b) * np.cos(c)), float(np.sin(b) * np.sin(c)), float(np.cos(b)))

    @staticmethod
    def _axis_rotation(axis, deg):
        """좌표축(0=X, 1=Y, 2=Z) 둘레 회전 행렬(오른손 법칙)."""
        r = np.radians(deg)
        c, s = np.cos(r), np.sin(r)
        if axis == 0:
            return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
        if axis == 1:
            return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
        return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])

    def get_5axis_rotation_matrix(self, machine_type, i_deg, j_deg, k_deg, p_mode=0, q_order=None):
        """G68.2 특징 좌표계 회전(월드 = 원점 + R · 로컬). 장비 종류(A→C / B→C)와 무관하다.

        v2.5.4: Fanuc G68.2 기본(P0)은 오일러각 Z-X-Z — R = Rz(I)·Rx(J)·Rz(K).
        K는 기울어진 Z' 둘레 회전이라 공구 축은 바꾸지 않고 면 안의 X/Y 방향만 돌린다.
        예전 A→C 계산(Rz(K)·Rz(I)·Rx(J))은 K를 월드 Z 둘레로 돌려 I와 같은 효과가 났고,
        I0 J35 K180이 반대편 면(공구 축 Y 부호 반대)으로 그려졌다. 실제 기계에서는
        I0 J35 K180 = I180 J-35 K0 이 같은 평면이다.
        예전 B→C 계산(Rz(K)·Ry(J)·Rx(I))은 롤-피치-요 지령(G68.2 P1)의 정의라 P1에만 쓴다.
        P1의 Q는 회전 순서(1=X/I, 2=Y/J, 3=Z/K, 기본 Q123)이며 공작물 고정축 기준이다.
        P2/P3 등 다른 지령 방식은 아직 해석하지 않고 P0으로 계산한다."""
        if p_mode == 1:
            angles = {1: (0, i_deg), 2: (1, j_deg), 3: (2, k_deg)}
            order = str(q_order or "123")
            if sorted(order) != ["1", "2", "3"]:
                order = "123"
            matrix = np.eye(3)
            for digit in order:
                axis, deg = angles[int(digit)]
                matrix = self._axis_rotation(axis, deg) @ matrix   # 고정축: 나중 회전이 왼쪽
            return matrix
        return self._axis_rotation(2, i_deg) @ self._axis_rotation(0, j_deg) @ self._axis_rotation(2, k_deg)

    def a_axis_prefers_negative(self):
        """v2.6.1: 장비의 A축 범위가 음수 쪽으로 더 넓은가(기본 5축 A to C: -120~+30 → True).
        3축 설정에서 프로그램으로 읽은 5축이면 마지막으로 쓴 5축 A to C 설정을 본다. 범위를 못 읽으면 True."""
        spec = self.machine_spec()
        text = spec.get("A축 범위")
        if text is None:
            text = (self.machine_specs.get(MACHINE_5AXIS_AC) or {}).get("A축 범위")
        try:
            low, high = (float(part) for part in str(text).replace("+", "").split("~"))
            return abs(low) >= abs(high)
        except (TypeError, ValueError):
            return True

    _TCP_OR_TILT_RE = re.compile(r"G43\.4(?!\d)|G68\.2(?!\d)")
    _B_WORD_RE = re.compile(r"(?<![A-Z])B\s*[+-]?\.?\d")
    _A_WORD_RE = re.compile(r"(?<![A-Z])A\s*[+-]?\.?\d")

    def detect_rotary_machine(self, lines):
        """v2.5.9: 장비 설정이 3축인데 프로그램이 G43.4(공구 중심점)/G68.2(경사면)를 쓰면
        회전축 워드로 5축 구성을 읽는다. B 워드가 있으면 B→C, A 워드가 있으면 A→C.
        해당 없으면 None. 반환: MACHINE_5AXIS_BC / MACHINE_5AXIS_AC / None."""
        uses_5axis = has_b = has_a = False
        for line in lines:
            code = self._code_without_comments(line).upper().replace(" ", "")
            if not code:
                continue
            if self._TCP_OR_TILT_RE.search(code):
                uses_5axis = True
            if self._B_WORD_RE.search(code):
                has_b = True
            if self._A_WORD_RE.search(code):
                has_a = True
        if not uses_5axis:
            return None
        if has_b:
            return MACHINE_5AXIS_BC
        if has_a:
            return MACHINE_5AXIS_AC
        return None

    def process_nc_lines(self, lines):
        self._clear_path_items()
        self.tool_paths.clear()
        self.plot_items.clear()
        self.process_tool_map.clear()
        self.line_to_coord_map.clear()
        self.line_to_tool_map.clear()
        self.process_first_line.clear()
        self.process_first_seq.clear()
        self.modal_state_map.clear()
        self.line_to_seq.clear()
        self.line_to_seq_all.clear()
        self.seq_to_line = []
        self.modal_timeline = None
        self.seq_to_tool_map.clear()
        self.seq_to_coord_map.clear()
        self.seq_to_modal_state.clear()
        self.seq_to_c_rot.clear()
        self.line_to_c_rot.clear()
        self.seq_to_table_rot = {}
        self.seq_table_follow = set()     # v2.6.5: 동시 5축 이동 seq(회전이 재생을 그대로 따른다)
        self._table_rot_keys = []
        self.seq_table_hold = {}
        self._lathe_cut_seqs = set()
        table_angles = [0.0, 0.0, 0.0]    # v3.2.0: 지금까지의 지령으로 본 회전축의 실제 각도(A, B, C)
        table_entries = []
        self._table_goal = None
        self._table_disp = None
        self._table_anim_stop()
        self.line_feed_state.clear()
        self.seq_to_elapsed_sec.clear()
        self._elapsed_seq_keys = []
        self.process_time_sec.clear()
        self.total_time_sec = 0.0
        self.seq_to_dwell_sec.clear()

        machine_type = self.current_machine_type
        is_lathe = is_lathe_machine(machine_type)
        is_4axis = "4축" in machine_type
        is_5axis_ac = MACHINE_5AXIS_AC in machine_type
        is_5axis_bc = MACHINE_5AXIS_BC in machine_type
        # v2.5.9: 3축 설정인데 프로그램이 G43.4/G68.2 + 회전축을 쓰면 프로그램에서 축 구성을 읽는다.
        # 장비 설정(행정 등)은 그대로 두고, 공구 축·경사면 계산만 5축으로 한다.
        self.machine_auto_note = ""
        a_negative = self.a_axis_prefers_negative()          # v2.6.1: G68.2 경사면을 A 음수 해로 읽는지
        if not is_lathe and not is_4axis and not (is_5axis_ac or is_5axis_bc):
            detected = self.detect_rotary_machine(lines)
            if detected == MACHINE_5AXIS_BC:
                is_5axis_bc = True
            elif detected == MACHINE_5AXIS_AC:
                is_5axis_ac = True
            if detected:
                self.machine_auto_note = "%s로 계산 · 장비 설정 %s" % (
                    detected.replace("5축 MCT ", "5축 ").replace("(A to C)", "A→C").replace("(B to C)", "B→C").strip(),
                    machine_type.split(" (")[0].replace(" MCT", ""))
        overlay = getattr(self, "coord_overlay", None)
        if overlay is not None:
            overlay.set_note_text(self.machine_auto_note)

        try:
            m_x = float(self.machine_specs[machine_type].get("X 행정", "500")) / 2.0
            m_y = float(self.machine_specs[machine_type].get("Y 행정", "500")) / 2.0
            m_z = float(self.machine_specs[machine_type].get("Z 행정", "500"))
        except (TypeError, ValueError):
            m_x, m_y, m_z = 250.0, 250.0, 300.0

        # v1.6.7 가공시간: 선반 G96/G97 회전수는 장비의 "최대 RPM"을 넘지
        # 못한다. 프로그램에 G50 S___가 나오면 그 값으로 다시 좁혀진다.
        try:
            spec_max_rpm = float(self.machine_specs[machine_type].get("최대 RPM", "0") or 0.0)
        except (TypeError, ValueError, KeyError):
            spec_max_rpm = 0.0

        current_tool = "Initial"
        self.tool_paths[current_tool] = []
        self.process_tool_map[current_tool] = ""
        self.process_first_line[current_tool] = 0
        self.process_first_seq[current_tool] = 0

        cx, cy, cz = 0.0, 0.0, 0.0
        cc_deg = 0.0
        cb_deg = 0.0
        # v1.6.6: M35(구동공구) 턴밀 중 실제 기계 Y 워드(또는 G12.1 극좌표
        # 보간 중의 C 워드, 아래 참고)가 들어갈 자리. 선삭(M35 이전/M34
        # 이후)에는 항상 0으로 유지되어 v1.6.4 동작과 완전히 같다.
        cy_lathe = 0.0
        # v1.7.0: 극좌표(G12.1) 시뮬레이션용 "물리 회전각" — C 워드가 실제로
        # 갱신될 때만(=새 좌표를 지정할 때만) 그 시점의 (Y, 반경)으로
        # 다시 계산하고, C가 없는 줄(연속 X 펙/플런지)에서는 그대로
        # 유지한다. 매 줄마다 그 순간의 반경으로 다시 atan2를 걸면, C
        # 없이 X만 바뀌는 연속 가공(예: X36→X29.9→X17.7 …)에서 반경이
        # 작아질수록 각도가 크게 흔들려 "회전이 X만 바뀌는데도 같이
        # 도는" 것처럼 보였다 — 실제로는 C가 안 바뀌었으니 X(반경)만
        # 움직여야 한다(사용자 확정, 2026-09-06).
        lathe_polar_theta_deg = 0.0
        modal_values = ["0.000", "0.000", "0.000", "0.000", "0.000", "0.000"]
        mill_incremental = False      # v2.6.5: 밀링 G91(증분) 모달

        g43_active = False
        current_motion = "G00"
        current_plane = "G17"
        polar_interpolation = False
        # v1.6.6: M35(구동공구 ON, 밀링 가공) ~ M34(선삭 복귀) 사이 상태.
        # is_lathe 분기 안에서만 세팅되며, 밀링 경로는 이 값을 전혀 읽지 않는다.
        # v1.7.1 가공 모드 구간 원칙(사용자 확정, 2026-09-06):
        #   - M35 ~ 다음 M34 전 = 밀링 가공 구간 (이 값 True)
        #   - M34 ~ 다음 M35 전 = 선반 가공 구간 (이 값 False)
        #   - 둘 다 없는 프로그램은 처음부터 끝까지 선반 가공 구간
        #     — 아래 초기값 False가 그대로 이 규칙을 만족한다.
        lathe_milling_active = False
        g68_pending = False
        pending_i, pending_j, pending_k = 0.0, 0.0, 0.0
        pending_p, pending_q = 0, None
        active_matrix = np.eye(3)
        # v1.10.0: G68.2 특징 좌표계 원점(X Y Z) — 월드 = 원점 + R · 로컬. G43.4(공구
        # 중심점 제어) 활성 여부 — 켜져 있는 동안 A/B/C 값이 공구 축 방향을 정한다.
        pending_origin = np.zeros(3)
        active_origin = np.zeros(3)
        tcp_active = False
        table_c = 0.0
        self.line_axis_map = {}
        self.line_lathe_map = {}
        # v1.8.4: Fanuc 전원 투입 기본값은 G98(초기점 복귀)이다. 예전에는
        # False로 두고 "G98이 없으면 복귀 자체를 그리지 않는" 모델이었는데,
        # 실제 기계에서 복귀를 안 하는 경우는 없다(G98=초기점, G99=R점).
        # 복귀를 안 그리면 공구가 구멍 바닥에 남은 것으로 계산돼, 뒤따르는
        # 구멍이 전부 깊이에 붙어버린다(아래 mill_cycle_* 주석 참고).
        g98_active = True
        cycle_active = False
        detected_t = ""
        process_no = 0

        # v1.8.4: 밀링/MCT 고정 사이클 모달 상태. G81 등이 한 번 켜지면
        # G80까지 유지되고, 좌표만 적힌 뒤 줄들은 **같은 사이클 동작을 그
        # 위치에서 반복**한다(사용자 리포트: "g80을 만날 때까지는 동일한
        # 동작"). 예전에는 이 세 값이 없어서, 사이클 줄 끝에서 cz를 가공
        # 깊이로 남겨 둔 채 다음 줄이 그 깊이를 그대로 물려받았다. 그래서
        # 접근/R점/깊이/복귀 네 점이 전부 같은 Z에 겹쳤고, 화면에는 구멍
        # 사이를 잇는 급속 직선 하나로만 보였다.
        # 선반은 이 변수들을 전혀 읽지 않는다(가이드라인 0항) — 선반 전용
        # 상태는 아래 lathe_cycle_* 쪽이다.
        mill_cycle_initial_z = 0.0   # 사이클 진입 시점의 Z(= G98 복귀 높이)
        mill_cycle_r = 0.0           # 모달 R 평면(밀링은 절대 Z)
        mill_cycle_depth = 0.0       # 모달 가공 깊이(절대 Z)

        # v1.6.8: 선반 고정 사이클 전용 모달 상태. G81~G89(v1.7.1부터 —
        # G73/G74/G76은 선반에서 별개의 복합형 사이클이라 제외, 아래
        # lathe_cycle_pattern 참고) 중 어느 것이든 활성화된 동안(G80까지)
        # 유지된다. 밀링은 이 변수들을 전혀 읽지 않는다(가이드라인 0항).
        lathe_cycle_axis = None      # "Z"(주축 방향, G17) 또는 "X"(지름 방향, G19)
        lathe_cycle_ref = None       # 사이클 진입 직전 위치 — Z축은 mm, X축은 반경(mm)
        lathe_cycle_r = 0.0          # 마지막 R 워드(반경 공간 증분값, 모달)
        lathe_cycle_depth = 0.0      # 마지막 구멍 바닥(절대 — Z축=Z mm, X축=X 지름/2 반경, 모달)
        # 이 프로그램에서 G17/G18/G19가 한 번이라도 명시됐는가 — 명시됐다면
        # 사이클 방향 판정에서 평면이 워드 판정보다 우선한다(사용자 확정).
        lathe_plane_explicit = False

        # v1.6.7 가공시간용 모달 상태. F는 한 번 나오면 계속 유지되고
        # (G00 구간만 F를 무시하고 급속으로 본다), 선반은 여기에 더해
        # 이송 단위(G98 mm/min vs G99 mm/rev)와 회전 모드(G96/G97)를 든다.
        current_feed = 0.0
        lathe_feed_per_rev = True   # 선반 기본은 G99(mm/rev).
        # v1.6.7: 지금 진행 중인 선반 공정의 공구 번호(옵셋 취소용 Tnn00을
        # 새 공정으로 오인하지 않기 위한 기억). N 라인이 없어 Tnn00
        # 폴백으로 갈 때만 쓰인다. 밀링에서는 쓰이지 않는다.
        active_lathe_tool = None
        # v1.6.9: N번호 기준 공정이 지금 열려 있는가(M0/M1/M30 ~ 다음 N
        # 사이는 닫힘). N 라인이 없는 폴백 모드에서는 항상 True로 둬
        # v1.6.7 동작(Tnn00 기준, 닫힘 구간 없음)을 그대로 유지한다.
        lathe_process_open = True
        spindle_mode = "G97"
        spindle_value = 0.0
        max_rpm = spec_max_rpm

        t_pattern = re.compile(r"T0*(\d+)")
        m6_pattern = re.compile(r"M0?6(?!\d)")
        # 선반 툴체인지 기준은 Tnn00 (앞 두 자리 = 공구 번호, 뒤 두 자리 =
        # 옵셋 번호). 옵셋 00인 블록만 교체 지점이고, T0101처럼 옵셋이 살아
        # 있는 블록은 교체가 아니다. T0000은 옵셋 취소라 제외한다(v1.6.4).
        lathe_tool_change_pattern = re.compile(r"T(?!0000)(\d{2})00(?!\d)")
        # v1.6.6: M35 = 구동공구 ON(밀링 가공 진입), M34 = 선삭 복귀.
        # is_lathe 분기에서만 읽는다 — 밀링에는 애초에 이 코드가 없다.
        m35_pattern = re.compile(r"M35(?!\d)")
        m34_pattern = re.compile(r"M34(?!\d)")
        # v1.6.7: 선반 공정의 끝을 알리는 코드(M00/M01 옵셔널 스톱, M30 종료).
        # 여기서 "지금 물고 있는 공구" 기억을 지워, 같은 공구를 연속된 두
        # 공정에 다시 써도 각각 따로 잡히게 한다.
        lathe_process_end_pattern = re.compile(r"M(?:0?[01]|30)(?!\d)")
        x_pattern = re.compile(r"X\s*([+-]?\d*\.?\d+)")
        y_pattern = re.compile(r"Y\s*([+-]?\d*\.?\d+)")
        z_pattern = re.compile(r"Z\s*([+-]?\d*\.?\d+)")
        a_pattern = re.compile(r"A\s*([+-]?\d*\.?\d+)")
        b_pattern = re.compile(r"B\s*([+-]?\d*\.?\d+)")
        c_pattern = re.compile(r"C\s*([+-]?\d*\.?\d+)")
        # v1.6.9: (?!\d) 가드 추가 — 기존 "G28"은 G28.1(원점복귀 세팅) 같은
        # 다른 코드에도 우연히 매칭됐다.
        g28_pattern = re.compile(r"G28(?!\d)")
        g91_pattern = re.compile(r"G91")
        # v2.6.5(VERICUT fan30im 비교): 밀링 G90/G91은 모달이다 — G91이면 축 워드가 증분이다.
        # G30(2·3·4번째 원점 복귀)은 G28처럼 원점으로 간다(장비별 원점 위치는 모르므로 같은 자리).
        g90_mode_pattern = re.compile(r"G90(?![\d.])")
        g91_mode_pattern = re.compile(r"G91(?![\d.])")
        g30_pattern = re.compile(r"G30(?![\d.])")
        g68_pattern = re.compile(r"G68\.2")
        g69_pattern = re.compile(r"G69")
        g53_1_pattern = re.compile(r"G53\.1")
        # v1.6.9: (?!\d) 가드 추가 — 기존 정규식은 "G1123" 같은 값에도
        # 우연히 매칭될 수 있었다.
        g12_1_pattern = re.compile(r"G12\.1(?!\d)|G112(?!\d)")
        g13_1_pattern = re.compile(r"G13\.1(?!\d)|G113(?!\d)")
        # v1.6.9: G28 H0(C축 원점 복귀, H=C의 증분값)에서 H 워드를 읽는다.
        h_pattern = re.compile(r"H\s*([+-]?\d*\.?\d+)")
        motion_pattern = re.compile(r"(G0[0-3]|G[0-3])(?![\.\d])")
        g17_pattern = re.compile(r"G17(?!\d)")
        g18_pattern = re.compile(r"G18(?!\d)")
        g19_pattern = re.compile(r"G19(?!\d)")
        i_pattern = re.compile(r"I\s*([+-]?\d*\.?\d+)")
        j_pattern = re.compile(r"J\s*([+-]?\d*\.?\d+)")
        k_pattern = re.compile(r"K\s*([+-]?\d*\.?\d+)")
        r_pattern = re.compile(r"R\s*([+-]?\d*\.?\d+)")
        g43_pattern = re.compile(r"G43")
        g43_4_pattern = re.compile(r"G43\.4(?!\d)")
        g49_pattern = re.compile(r"G49")
        g98_pattern = re.compile(r"G98")
        g99_pattern = re.compile(r"G99")
        # v1.6.8: 드릴링 계열 고정 사이클을 전부 인식한다. 밀링은 코드별
        # 동작을 구분하지 않고 전부 동일한 4점(접근/R점/깊이/복귀) 전개다
        # (Q 펙·P 드웰·G76/G87의 I/J 시프트는 이번 범위 밖, 사용자 확정).
        cycle_pattern = re.compile(
            r"(G73|G74|G76|G81|G82|G83|G84|G85|G86|G87|G88|G89|G80)"
        )
        # v1.7.1: 선반은 이 중 G81~G89/G80(그룹 10, 드릴 계열)만 고정
        # 사이클로 본다. G70~G76은 선반에서 **복합형 반복 사이클**(그룹
        # 00, one-shot)이라 밀링의 동명 코드(G73 고속 펙/G74 역태핑/G76
        # 파인보링)와 전혀 다르고, 무엇보다 **G80으로 취소되지 않는다**
        # (O3230.nc 실사례: G76 나사가공 뒤 G80이 한 번도 안 나와 파일
        # 끝까지 사이클로 오인되며, 그 뒤의 사이클 코드 없는 평범한 X
        # 왕복 홈 펙과 G12.1 극좌표 구간까지 통째로 4점 전개로 깨졌다 —
        # 사용자 확정 2026-09-06). 밀링/MCT는 위 cycle_pattern을 그대로
        # 쓴다(가이드라인 §0 — 밀링 경로 불변).
        lathe_cycle_pattern = re.compile(
            r"(G81|G82|G83|G84|G85|G86|G87|G88|G89|G80)"
        )
        # v1.6.7 가공시간. G50S___(최대 회전수)는 먼저 떼어내고 나서 S를
        # 찾아야 "G50S2500G96S180" 같은 줄에서 상한을 절삭속도로 오인하지
        # 않는다.
        f_pattern = re.compile(r"F\s*([+-]?\d*\.?\d+)")
        s_pattern = re.compile(r"S\s*(\d*\.?\d+)")
        g50_s_pattern = re.compile(r"G50\s*S\s*(\d*\.?\d+)")
        g96_pattern = re.compile(r"G96(?!\d)")
        g97_pattern = re.compile(r"G97(?!\d)")

        # v1.7.4: M98/M99 서브프로그램 호출을 그 자리에 펼친 시퀀스를 선반과
        # 밀링 모두에서 돈다(사용자 확정 — 요구 3). 단 `_expand_subprograms`
        # 내부에서 파일 전체에 M98이 하나도 없으면 확장을 하지 않고
        # `list(enumerate(lines))`를 그대로 돌려주므로, M98을 안 쓰는 기존
        # 밀링/선반 파일은 시퀀스가 지금과 완전히 동일하다(회귀 없음).
        line_sequence = self._expand_subprograms(lines)
        # v2.6.4: 재생 바 [모달 정보] — 실행 순서대로 주축 · 이송 · G/M 모달을 읽어 둔다(표시 전용).
        try:
            self.modal_timeline = nc_modal.ModalTimeline(line_sequence, lathe=is_lathe)
        except Exception:
            self.modal_timeline = None
        # v1.7.6: seq_pos -> 원본 줄번호(idx) 역방향 테이블. 재생기가
        # "다음 seq가 문서의 몇 번째 줄인가"를 알아야 커서를 옮길 수 있다.
        self.seq_to_line = [idx for idx, _ in line_sequence]
        self._seq_line_texts = [text for _, text in line_sequence]   # v2.6.6: 공정 시작 N 줄 탐색용
        self._process_markers = None
        # v1.6.9: N 블록 사전 스캔(선반만). N 라인이 하나도 없으면 둘 다
        # 비어 있고, 아래 루프는 기존 Tnn00 기준으로 자동 폴백한다.
        n_block_starts, n_block_tool_at_position = (
            self._lathe_n_blocks(line_sequence) if is_lathe else (set(), {})
        )
        for seq_pos, (idx, line) in enumerate(line_sequence):
            line_upper_with_comments = line.upper().replace(" ", "")
            line_upper = self._code_without_comments(line).upper().replace(" ", "")
            # v2.2.5: G4 휴즈 — 시간 워드를 지워 좌표로 읽히지 않게 한다.
            dwell_sec, line_upper = parse_dwell(line_upper)
            if dwell_sec is not None:
                self.seq_to_dwell_sec[seq_pos] = dwell_sec

            # v2.6.5: 밀링 G90/G91 모달과 원점 복귀(G28/G30) 줄. 선반은 G91 개념이 없다(v1.7.3).
            mill_ref_return = False
            if not is_lathe:
                if g91_mode_pattern.search(line_upper):
                    mill_incremental = True
                elif g90_mode_pattern.search(line_upper):
                    mill_incremental = False
                mill_ref_return = bool(g28_pattern.search(line_upper) or g30_pattern.search(line_upper))
            for pos, pattern in enumerate((x_pattern, y_pattern, z_pattern, a_pattern, b_pattern, c_pattern)):
                match = pattern.search(line_upper)
                if match:
                    if mill_ref_return and pos >= 3:
                        modal_values[pos] = "0"          # 회전축 원점 복귀 — 원점은 0°
                    elif mill_incremental and not mill_ref_return:
                        modal_values[pos] = add_incremental_word(modal_values[pos], match.group(1))
                    else:
                        modal_values[pos] = match.group(1)
                    if pos >= 3 and not is_lathe:
                        word = float(match.group(1))
                        table_angles[pos - 3] = (
                            0.0 if mill_ref_return else word + (table_angles[pos - 3] if mill_incremental else 0.0))
            self.modal_state_map[idx] = self.seq_to_modal_state[seq_pos] = tuple(modal_values)
            # v1.7.4: 같은 idx가 서브프로그램 반복으로 여러 번 실행되면
            # 마지막 실행의 seq가 남는다(modal_state_map과 같은 계약).
            self.line_to_seq[idx] = seq_pos
            # v1.7.6: line_to_seq와 달리 이 줄이 실행된 모든 seq를 순서대로
            # 쌓아 둔다 — resolve_seq_for_line()이 "지금 위치에 가장 가까운
            # 실행 회차"를 고를 때 쓴다.
            self.line_to_seq_all.setdefault(idx, []).append(seq_pos)
            # v1.6.6: 이 줄 시작 시점의 C 회전각으로 우선 채워 두고, 이 줄에서
            # 실제로 C가 갱신되면(아래 is_lathe 모션 블록) 그 값으로 덮어쓴다
            # — G12.1 극좌표 중에는 cc_deg가 그대로라 자연히 이전 값이 유지된다.
            self.line_to_c_rot[idx] = self.seq_to_c_rot[seq_pos] = cc_deg

            comment_t_match = t_pattern.search(line_upper_with_comments)
            if comment_t_match:
                detected_t = self._normalize_tool_no(comment_t_match.group(1))

            if not line_upper:
                self.line_to_tool_map[idx] = self.seq_to_tool_map[seq_pos] = current_tool
                continue

            self.line_to_tool_map[idx] = self.seq_to_tool_map[seq_pos] = current_tool

            # v1.6.7 가공시간: 이 줄에서 유효한 이송/회전 상태를 갱신해
            # 둔다. 경로 계산에는 전혀 관여하지 않고, 파싱이 끝난 뒤
            # _compute_machining_times()가 src_line으로 되읽는다.
            f_match = f_pattern.search(line_upper)
            if f_match:
                try:
                    feed_value = float(f_match.group(1))
                except ValueError:
                    feed_value = 0.0
                if feed_value > 0.0:
                    current_feed = feed_value
            if is_lathe:
                # 선반만 이송 단위와 회전 모드를 읽는다 — 밀링의 G98/G99는
                # 고정 사이클 복귀 레벨이라 뜻이 다르다(가이드라인 0항).
                prev_feed_per_rev = lathe_feed_per_rev
                if g99_pattern.search(line_upper):
                    lathe_feed_per_rev = True
                elif g98_pattern.search(line_upper):
                    lathe_feed_per_rev = False
                if lathe_feed_per_rev != prev_feed_per_rev and not f_match:
                    # v1.7.2: 이송 단위가 실제로 바뀐 줄에 새 F가 없으면
                    # 이전 F 숫자를 무효화한다 — mm/rev로 지정된 F는
                    # mm/min에서(그 반대도) 의미가 다르므로, 단위째
                    # 바뀐 상태에서 옛 숫자를 그대로 쓰면 시간이 크게
                    # 어긋난다(사용자 확정, 2026-09-06). F를 모르는 절삭
                    # 이동은 시간 0으로 넘기는 기존 설계 철학(아래
                    # effective_feed_mm_per_min 참고)과 같은 원칙이다.
                    # 같은 줄에 새 F가 있으면(f_match) 그 값이 이미
                    # current_feed에 반영돼 있으므로 건드리지 않는다.
                    current_feed = 0.0
                spindle_scan = line_upper
                g50_s_match = g50_s_pattern.search(spindle_scan)
                if g50_s_match:
                    try:
                        max_rpm = float(g50_s_match.group(1))
                    except ValueError:
                        pass
                    spindle_scan = (
                        spindle_scan[:g50_s_match.start()] + spindle_scan[g50_s_match.end():]
                    )
                if g96_pattern.search(spindle_scan):
                    spindle_mode = "G96"
                elif g97_pattern.search(spindle_scan):
                    spindle_mode = "G97"
                s_match = s_pattern.search(spindle_scan)
                if s_match:
                    try:
                        spindle_value = float(s_match.group(1))
                    except ValueError:
                        pass
                self.line_feed_state[idx] = (
                    current_feed, lathe_feed_per_rev, spindle_mode, spindle_value, max_rpm
                )
            else:
                self.line_feed_state[idx] = (current_feed, False, "", 0.0, 0.0)

            if g17_pattern.search(line_upper):
                current_plane = "G17"
                plane_seen_this_line = True
            elif g18_pattern.search(line_upper):
                current_plane = "G18"
                plane_seen_this_line = True
            elif g19_pattern.search(line_upper):
                current_plane = "G19"
                plane_seen_this_line = True
            else:
                plane_seen_this_line = False
            if is_lathe and plane_seen_this_line:
                # v1.6.8: 선반 고정 사이클의 방향(Z축/X축) 판정에만 쓰인다 —
                # 평면 자체의 의미나 밀링 원호 처리는 손대지 않는다.
                lathe_plane_explicit = True

            # v1.6.6: M35(구동공구 ON, 밀링 가공 모드) ~ M34(선삭 복귀, 선반
            # 가공 모드) — is_lathe 분기에서만.
            if is_lathe:
                if m35_pattern.search(line_upper):
                    lathe_milling_active = True
                    # v1.7.1: M35~M34 전환은 "가공 모드"가 바뀌는 경계이므로
                    # 이전 모드에서 남은 선반 고정 사이클 모달을 비운다 —
                    # G80 없이 M35/M34가 오가면(방어선, 실사례는 O3230.nc의
                    # G76 나사가공 오인식이었고 변경1로 이미 잡혔다) 다음
                    # 모드의 평범한 이동까지 4점 사이클로 새는 것을 막는다.
                    # G80에 의한 정상 취소(위 cycle_match 분기)는 그대로 둔다.
                    cycle_active = False
                    lathe_cycle_axis = None
                    lathe_cycle_ref = None
                    lathe_cycle_r = 0.0
                    lathe_cycle_depth = 0.0
                    lathe_plane_explicit = False
                    if lathe_cycle_pattern.fullmatch(current_motion or ""):
                        current_motion = "G00"
                elif m34_pattern.search(line_upper):
                    lathe_milling_active = False
                    cycle_active = False
                    lathe_cycle_axis = None
                    lathe_cycle_ref = None
                    lathe_cycle_r = 0.0
                    lathe_cycle_depth = 0.0
                    lathe_plane_explicit = False
                    if lathe_cycle_pattern.fullmatch(current_motion or ""):
                        current_motion = "G00"
                    # v1.7.0: G12.1~G13.1 극좌표 블록 "안에서" M34가 나올 수
                    # 있다(예: 폴리곤 윤곽을 밀링하다 잠깐 M34로 선반 가공
                    # 모드로 바꿔 X만으로 펙/플런지한 뒤 다시 M35로 돌아가는
                    # 구성 — 사용자 확정, 2026-09-06). 이때 cy_lathe(극좌표
                    # Y)를 0으로 밀어버리면 그 순간 좌표가 갑자기 꺾여
                    # 보였다. G12.1~G13.1은 M35/M34와 별개의 모달 상태이므로,
                    # 극좌표가 아직 열려 있는 동안은 cy_lathe를 리셋하지
                    # 않는다 — G13.1이 나올 때만(위 참고) 리셋된다.
                    if not polar_interpolation:
                        cy_lathe = 0.0

            if g12_1_pattern.search(line_upper):
                polar_interpolation = True
                # v1.6.9: G12.1은 M35(구동공구 ON)와 무관하게 인식한다
                # (사용자 확정, 2026-09-06) — G17 평면 지령이 없어도 극좌표
                # 가공은 성립한다. 같은 블록에 모션 워드가 붙을 수 있어
                # (예: "G1X0.C0.F5000.") 선반이면 그냥 넘기지 않는다.
                # 밀링만 기존처럼 스킵(선반 전용 코드라 밀링에서는 의미 없음).
                if not is_lathe:
                    continue
            if g13_1_pattern.search(line_upper):
                polar_interpolation = False
                # v1.6.9: G13.1로 극좌표를 빠져나오면 cy_lathe(로컬 Y)도
                # 같이 0으로 되돌려야 이후 선삭 경로가 Y로 밀리지 않는다.
                if is_lathe:
                    cy_lathe = 0.0
                    lathe_polar_theta_deg = 0.0  # v1.7.0: 물리 회전각도 리셋
                else:
                    continue

            if g43_pattern.search(line_upper):
                g43_active = True
                tcp_active = g43_4_pattern.search(line_upper) is not None
            if g49_pattern.search(line_upper):
                g43_active = False
                tcp_active = False
                continue

            # v2.2.0: 선반 형상 시뮬레이션용 줄 정보 — M35 구간 여부, 평면, G76 나사(둘째 줄:
            # X/Z가 있는 줄)의 리드 F·나사산 높이 P(µm). 노드 생성부는 건드리지 않고 노드의
            # src_line으로 조회한다. 뷰어는 G76 둘째 줄을 직전 모달(급속)의 이동으로 그리므로
            # 시뮬레이션이 이 표시로 나사 구간을 구분한다.
            if is_lathe:
                lathe_thread = None
                if re.search(r"G76(?!\d)", line_upper) and re.search(r"[XZ][+-]?[\d.]", line_upper):
                    thread_f = f_pattern.search(line_upper)
                    thread_p = re.search(r"P(\d+)", line_upper)
                    if thread_f:
                        try:
                            lathe_thread = (float(thread_f.group(1)),
                                            float(thread_p.group(1)) / 1000.0 if thread_p else 0.0)
                        except ValueError:
                            lathe_thread = None
                # v2.2.2: 극좌표(G12.1~G13.1)는 M35 없이도 구동공구 밀링이다 — 턴밀(3D)로 계산한다
                self.line_lathe_map[idx] = (bool(lathe_milling_active or polar_interpolation),
                                            current_plane, lathe_thread)

            # v1.10.0: 이 줄에서 공구 축이 +Z가 아니면 기록한다(형상 시뮬레이션용).
            # 위치(pt)는 그대로이고 방향만 따로 든다 — 노드 생성부는 건드리지 않고
            # 노드의 src_line으로 조회한다.
            if not is_lathe:
                tool_axis = None
                if is_4axis:
                    rad_b = np.radians(float(modal_values[4]))
                    tool_axis = (float(np.sin(rad_b)), 0.0, float(np.cos(rad_b)))
                elif is_5axis_ac or is_5axis_bc:
                    if not np.allclose(active_matrix, np.eye(3)):
                        column = active_matrix[:, 2]
                        tool_axis = (float(column[0]), float(column[1]), float(column[2]))
                    elif tcp_active:
                        tool_axis = self.tool_axis_from_rotary(
                            is_5axis_ac, float(modal_values[3]), float(modal_values[4]),
                            float(modal_values[5]),
                        )
                if tool_axis is not None and (abs(tool_axis[0]) > 1e-9 or abs(tool_axis[1]) > 1e-9):
                    self.line_axis_map[idx] = tool_axis

                # v2.5.9: 테이블 회전 표시용 — 이 줄 시점의 회전축 상태(종류, A, B, C 도). 없으면 None.
                table_rot = None
                if is_4axis:
                    table_rot = ('b4', 0.0, float(modal_values[4]), 0.0)
                elif is_5axis_ac or is_5axis_bc:
                    kind = 'ac' if is_5axis_ac else 'bc'
                    if not np.allclose(active_matrix, np.eye(3)):
                        ax, ay, az = (float(v) for v in active_matrix[:, 2])
                        tilt = float(np.degrees(np.arctan2(np.hypot(ax, ay), az)))
                        # v2.6.1: 같은 공구 축을 만드는 A·C 해가 둘이다(A+tilt·C+180° / A-tilt·C).
                        # 장비 A축 범위 안에 드는 쪽을 쓴다 — 5축 A to C(A -120~+30)는 A가 음수라
                        # I0 J-90 K0 = A-90 C0(소재가 바로 앞으로 넘어옴), I180 J-90 K0 = A-90 C180(테이블 회전 후 앞으로).
                        a_signed = tilt
                        if is_5axis_ac and a_negative:
                            a_signed = -tilt
                        if np.hypot(ax, ay) > 1e-9:
                            if is_5axis_ac:
                                table_c = float(np.degrees(
                                    np.arctan2(ax, -ay) if a_signed > 0 else np.arctan2(-ax, ay)))
                            else:
                                table_c = float(np.degrees(np.arctan2(ay, ax)))
                        table_rot = (kind, a_signed if is_5axis_ac else 0.0, 0.0 if is_5axis_ac else tilt, table_c)
                    elif tcp_active:
                        table_rot = (kind, float(modal_values[3]), float(modal_values[4]), float(modal_values[5]))
                        table_c = table_rot[3]
                    if table_rot is not None:
                        table_angles[:] = table_rot[1:]
                    table_entries.append((seq_pos, table_rot, (
                        kind, table_angles[0] if is_5axis_ac else 0.0, 0.0 if is_5axis_ac else table_angles[1],
                        table_angles[2])))
                self.seq_to_table_rot[seq_pos] = table_rot

            if not is_lathe:
                # v1.7.2: 선반의 G98/G99는 밀링/MCT의 "고정 사이클 복귀
                # 레벨"과 전혀 다른 뜻(이송 단위, mm/min vs mm/rev)이라 이
                # 블록을 타면 안 된다 — 선반 전용 이송 단위 판정은 이미
                # 위(2875행 부근)에서 따로 한다. 이 블록을 선반에도 그대로
                # 적용하면 G98/G99가 나온 줄의 current_motion이 "G98"로
                # 덮여 그 줄의 모달 이동(보통 G00 위치 복귀)이 절삭 이동으로
                # 오인되고, 그 결과 직전 나사가공 F(mm/rev 값, 예 1.5875)가
                # mm/min으로 잘못 적용돼 가공시간이 수백~수천 배 부풀었다
                # (실사례: O3230.nc:486 "G98X100.Z10.T0404" 뒤 13공정 시간이
                # 2시간을 넘김 — 사용자 리포트, 2026-09-06). g98_active
                # 자체는 선반에서 아무도 읽지 않는다(v1.6.8부터 선반 사이클은
                # G98/G99와 무관하게 항상 초기점 복귀이고, g43_active 게이트
                # 분기는 밀링 전용).
                if g98_pattern.search(line_upper):
                    g98_active = True
                    current_motion = "G98"
                elif g99_pattern.search(line_upper):
                    g98_active = False

            # v1.7.1: 선반은 드릴 계열(G81~G89/G80)만 고정 사이클로 본다 —
            # 위 lathe_cycle_pattern 주석 참고. 밀링/MCT는 기존 cycle_pattern
            # 그대로(가이드라인 §0 — 밀링 경로 불변).
            cycle_match = (lathe_cycle_pattern if is_lathe else cycle_pattern).search(line_upper)
            if cycle_match:
                cycle_code = cycle_match.group(1)
                was_cycle_active = cycle_active
                cycle_active = cycle_code != "G80"
                current_motion = cycle_code
                if not is_lathe:
                    if cycle_active and not was_cycle_active:
                        # 사이클을 **새로 여는** 줄에서만 초기점을 잡는다.
                        # 사이클 도중 다시 G81이 적히는(깊이/R만 바꾸는)
                        # 줄에서는 초기점이 그대로 유지돼야 한다.
                        mill_cycle_initial_z = cz
                    elif not cycle_active:
                        # G80 취소 — 다음 사이클에 이전 값이 새지 않게 비운다.
                        mill_cycle_r = 0.0
                        mill_cycle_depth = 0.0
                        # v1.8.4: 취소 줄의 모션 타입을 "G80"으로 남기면 그
                        # 줄의 이동이 절삭(CUT)으로 분류돼 빨간 선으로
                        # 그려진다. G80은 이동 지령이 아니므로 급속으로
                        # 되돌린다.
                        current_motion = "G00"
                if is_lathe and cycle_code == "G80":
                    # v1.6.8: 취소 시 사이클 모달 상태를 전부 비운다 — 다음
                    # 사이클이 R/깊이를 빠뜨린 기형 프로그램이어도 이전
                    # 사이클의 값이 새지 않도록.
                    lathe_cycle_axis = None
                    lathe_cycle_ref = None
                    lathe_cycle_r = 0.0
                    lathe_cycle_depth = 0.0

            # 공구 교체/공정 판정 — 밀링/MCT는 M6 Tnn, 선반은 N번호 기준
            # (v1.6.9, N 라인이 있으면) 또는 Tnn00 기준(폴백). 세 갈래를
            # 완전히 분리해 밀링 경로에는 선반 규칙이 끼어들지 않는다.
            if is_lathe:
                if n_block_starts:
                    # v1.6.9: 공정 경계 = N번호 ~ M0/M1/M30. 복귀+다음공구
                    # 예약이 한 줄에 있는 프로그램(예: "G00 X200. Z200.
                    # T0300")에서 그 T워드가 새 공정을 열어버려 복귀 이동이
                    # 이전 위치가 아니라 새 공정 쪽에 그려지던 버그를
                    # 고친다 — Tnn00은 더 이상 공정 경계가 아니다.
                    tool_changed = seq_pos in n_block_starts
                    if tool_changed:
                        detected_t = n_block_tool_at_position[seq_pos]
                        lathe_process_open = True
                    elif not lathe_process_open:
                        # 공정이 닫힌 구간(M0/M1/M30 ~ 다음 N)의 경로 노드는
                        # 어느 공정에도 딸려 붙지 않아야 한다 — current_tool을
                        # 잠깐 더미 버킷으로 돌려, 아래 모든
                        # tool_paths[current_tool].append 호출이 여기로만
                        # 흘러들게 한다. 파싱 끝에서 이 버킷은 통째로 버려진다.
                        current_tool = self._LATHE_CLOSED_PROCESS_KEY
                        self.tool_paths.setdefault(current_tool, [])
                    if lathe_process_end_pattern.search(line_upper):
                        lathe_process_open = False
                else:
                    # N 라인이 하나도 없는 프로그램은 기존 Tnn00 기준으로
                    # 자동 폴백한다(2026-09-06 사용자 확정) — v1.6.7 동작
                    # 그대로, 닫힘 구간 없이 항상 열려 있다.
                    lathe_tool_change = lathe_tool_change_pattern.search(line_upper)
                    tool_changed = lathe_tool_change is not None
                    if tool_changed:
                        detected_t = self._normalize_tool_no(lathe_tool_change.group(1))
                        # v1.6.7: 선반 공정은 T0100으로 시작해 옵셋 취소용
                        # T0100으로 끝난다 — 같은 공구 번호의 Tnn00이 다시
                        # 나온 것은 공정의 끝이지 새 공정이 아니므로 필터에
                        # 두 번 올리지 않는다. M00/M01/M30을 지난 뒤라면
                        # 기억이 지워져 있어 같은 공구라도 새 공정이 된다.
                        if detected_t == active_lathe_tool:
                            tool_changed = False
                        else:
                            active_lathe_tool = detected_t
                    if lathe_process_end_pattern.search(line_upper):
                        active_lathe_tool = None
            else:
                t_match = t_pattern.search(line_upper)
                if t_match:
                    detected_t = self._normalize_tool_no(t_match.group(1))
                tool_changed = m6_pattern.search(line_upper) is not None

            if tool_changed:
                process_no += 1
                current_tool = self._make_process_key(process_no, detected_t)
                self.tool_paths[current_tool] = []
                self.process_tool_map[current_tool] = detected_t
                self.process_first_line[current_tool] = idx
                self.process_first_seq[current_tool] = seq_pos
                start_point = (
                    lathe_world_point(cz, cx, cc_deg) if is_lathe else [cx, cy, cz]
                )
                self.tool_paths[current_tool].append({
                    "pt": start_point, "type": current_motion,
                    "valid": True if is_lathe else g43_active, "src_line": idx, "seq": seq_pos,
                })
                self.line_to_tool_map[idx] = self.seq_to_tool_map[seq_pos] = current_tool

            motion_match = motion_pattern.search(line_upper)
            if motion_match and cycle_active and not cycle_match:
                # v2.6.5: 01그룹(G00~G03)은 고정 사이클을 해제한다(Fanuc · VERICUT fan30im과 같게).
                # 예전에는 G80이 나올 때까지 사이클로 계속 그렸다.
                cycle_active = False
                if is_lathe:
                    lathe_cycle_axis = None
                    lathe_cycle_ref = None
                    lathe_cycle_r = 0.0
                    lathe_cycle_depth = 0.0
                else:
                    mill_cycle_r = 0.0
                    mill_cycle_depth = 0.0
            if motion_match and not cycle_active:
                mot = motion_match.group(1)
                if mot in ("G0", "G00"):
                    current_motion = "G00"
                elif mot in ("G1", "G01"):
                    current_motion = "G01"
                elif mot in ("G2", "G02"):
                    current_motion = "G02"
                elif mot in ("G3", "G03"):
                    current_motion = "G03"

            # v2.6.5: 동시 5축 — G43.4(공구 중심점) 중 회전축 워드가 들어간 절삭 이동. 테이블 회전 표시가
            # 따로 천천히 돌지 않고 재생(이송 · 배속)을 그대로 따른다.
            if (not is_lathe and tcp_active and current_motion in ("G01", "G02", "G03")
                    and (a_pattern.search(line_upper) or b_pattern.search(line_upper)
                         or c_pattern.search(line_upper))):
                self.seq_table_follow.add(seq_pos)

            if is_5axis_ac or is_5axis_bc:
                if g69_pattern.search(line_upper):
                    active_matrix = np.eye(3)
                    active_origin = np.zeros(3)
                    g68_pending = False
                elif g68_pattern.search(line_upper):
                    g68_pending = True
                    i_m = i_pattern.search(line_upper)
                    j_m = j_pattern.search(line_upper)
                    k_m = k_pattern.search(line_upper)
                    pending_i = float(i_m.group(1)) if i_m else 0.0
                    pending_j = float(j_m.group(1)) if j_m else 0.0
                    pending_k = float(k_m.group(1)) if k_m else 0.0
                    # v2.5.4: P(지령 방식: 0=오일러, 1=롤-피치-요), Q(P1 회전 순서)
                    p_m = re.search(r"P\s*\+?(\d+)", line_upper)
                    q_m = re.search(r"Q\s*\+?(\d+)", line_upper)
                    pending_p = int(p_m.group(1)) if p_m else 0
                    pending_q = q_m.group(1) if q_m else None
                    ox_m = x_pattern.search(line_upper)
                    oy_m = y_pattern.search(line_upper)
                    oz_m = z_pattern.search(line_upper)
                    pending_origin = np.array([
                        float(ox_m.group(1)) if ox_m else 0.0,
                        float(oy_m.group(1)) if oy_m else 0.0,
                        float(oz_m.group(1)) if oz_m else 0.0,
                    ])

                if g53_1_pattern.search(line_upper) and g68_pending:
                    active_matrix = self.get_5axis_rotation_matrix(
                        machine_type, pending_i, pending_j, pending_k, pending_p, pending_q
                    )
                    active_origin = pending_origin.copy()
                    g68_pending = False
                    if np.allclose(active_matrix, np.eye(3)):
                        table_angles[:] = (0.0, 0.0, 0.0)      # v3.2.0: 기울지 않은 면으로 인덱스 — 원점으로 돈다

            if is_4axis:
                b_m = b_pattern.search(line_upper)
                if b_m:
                    cb_deg = float(b_m.group(1))
                    rad_b = np.radians(cb_deg)
                    active_matrix = np.array([
                        [np.cos(rad_b), 0, np.sin(rad_b)],
                        [0, 1, 0],
                        [-np.sin(rad_b), 0, np.cos(rad_b)],
                    ])

            g28_here = g28_pattern.search(line_upper)
            # v1.7.3: 선반에는 G91(증분 모드) 개념이 없다(사용자 확정) —
            # G28 H.. 는 G91 유무와 무관하게 C축 기계원점 복귀다. 밀링/MCT는
            # G91(증분)일 때 이 분기를 탄다 — v2.6.5부터 G91은 앞 줄에서 이어진 모달이어도 되고,
            # G30(2번째 원점 복귀)도 같은 원점으로 본다.
            g28_c_home = is_lathe and g28_here and h_pattern.search(line_upper)
            if is_lathe:
                ref_return_incremental = bool(g91_pattern.search(line_upper))
            else:
                g28_here = mill_ref_return
                ref_return_incremental = mill_incremental
            if g28_here and (ref_return_incremental or g28_c_home):
                if is_lathe:
                    # v1.6.4: 선반의 원점 복귀. cx는 지름 값을 들고 있으므로
                    # 반쪽(m_x)이 아니라 X 행정 전체를 지름으로 넣어야 반경이
                    # 행정의 절반이 된다.
                    if re.search(r"X\s*0", line_upper):
                        cx = m_x * 2.0
                    if re.search(r"Z\s*0", line_upper):
                        cz = m_z
                    # v1.6.9: G28 H0.은 C축(스핀들 회전각) 원점 복귀 —
                    # H는 C의 증분값이다(사용자 확정). v1.7.3: 선반에는 G91
                    # 개념이 없으므로 G91 없이도(위 g28_c_home) 이 분기를
                    # 탄다. U/W(X/Z 증분)는 LATHE_MODE_GUIDELINES.md §8에
                    # 따라 여전히 별도 승인 단계로 남겨 둔다.
                    if h_pattern.search(line_upper):
                        cc_deg = 0.0
                        self.line_to_c_rot[idx] = self.seq_to_c_rot[seq_pos] = 0.0
                    final_pt = lathe_world_point(cz, cx, cc_deg)
                    self.tool_paths[current_tool].append({
                        "pt": final_pt, "type": "G00", "valid": True, "src_line": idx, "seq": seq_pos,
                    })
                    self.line_to_coord_map[idx] = self.seq_to_coord_map[seq_pos] = final_pt
                    continue
                if re.search(r"X\s*0", line_upper):
                    cx = m_x
                if re.search(r"Y\s*0", line_upper):
                    cy = m_y
                if re.search(r"Z\s*0", line_upper):
                    cz = m_z
                if g43_active:
                    final_pt = [cx, cy, cz]
                    self.tool_paths[current_tool].append({
                        "pt": final_pt, "type": "G00", "valid": True, "src_line": idx, "seq": seq_pos,
                    })
                    self.line_to_coord_map[idx] = self.seq_to_coord_map[seq_pos] = final_pt
                continue

            x_match = x_pattern.search(line_upper)
            y_match = y_pattern.search(line_upper)
            z_match = z_pattern.search(line_upper)
            c_match = c_pattern.search(line_upper)
            r_cycle_match = r_pattern.search(line_upper)
            # v1.7.3: 선반 G0/G1(비극좌표) 모드에서 단독 H 워드는 "현재 C
            # 위치에서의 증분 회전"이다(사용자 확정) — 사이클이 모달로 열려
            # 있는 동안 나오면 그 사이클을 새 C 각도에서 반복한다(예:
            # O4811.nc N5 "G87X..Z..R.." 다음 줄 "H-180."). G28(C축 원점
            # 복귀, 위에서 이미 처리·continue됨)이나 G43(공구장보정, H가
            # 옵셋 번호로 쓰임)이 있는 줄은 제외한다.
            h_match = h_pattern.search(line_upper) if is_lathe else None
            h_incr_match = (
                h_match
                if (
                    h_match
                    and not polar_interpolation
                    and not g28_here
                    and not g43_pattern.search(line_upper)
                )
                else None
            )

            # A full-circle arc (e.g. "G02 I50 J0") carries no X/Y/Z word at all, so it needs
            # its own entry into this block. Guard against G68.2/G53.1 tilt-plane lines, which
            # reuse I/J/K for an unrelated rotation vector while current_motion is still
            # modally G02/G03 from an earlier line.
            is_arc_motion = current_motion in ("G02", "G03")
            arc_center_present = (
                is_arc_motion
                and not (g68_pattern.search(line_upper) or g53_1_pattern.search(line_upper))
                and (i_pattern.search(line_upper) or j_pattern.search(line_upper) or k_pattern.search(line_upper))
            )

            if x_match or y_match or z_match or c_match or h_incr_match or (cycle_active and r_cycle_match) or arc_center_present:
                start_pt = [cx, cy, cz]

                if is_lathe:
                    # v1.6.4 선반 모드: cx는 프로그램에 적힌 **지름** 값을 그대로
                    # 들고 있고, 월드 좌표로 내릴 때만 반경(X/2)으로 환산한다
                    # (lathe_local_point). 축도 여기서 스왑된다 — 기계 Z가 월드
                    # X(수평), 기계 X 반경이 월드 Z(수직).
                    # v1.6.6: M35(구동공구) 중에는 로컬(회전 전) 좌표도 같이
                    # 들고 있는다 — 원호를 로컬 평면에서 그린 뒤 C만큼 통째로
                    # 회전시키기 위해서다(4/5축 밀링과 같은 방식, v1.4.5).
                    start_local = lathe_local_point(cz, cx, cy_lathe)
                    start_pt = lathe_rotate_c(start_local, cc_deg)
                    start_cc = cc_deg          # v2.2.2: C 회전 이동을 원호로 그리기 위한 시작 각도
                    c_absolute = c_match is not None   # v2.2.3: 절대 C는 롤오버(최단 경로), H(증분)는 지령 그대로
                    if x_match:
                        cx = float(x_match.group(1))
                    if z_match:
                        cz = float(z_match.group(1))
                    if is_lathe and polar_interpolation:
                        # v1.6.9: G12.1 극좌표 보간은 M35(구동공구)와 무관하게
                        # 적용한다(사용자 확정) — C 워드는 각도가 아니라
                        # Y(직선, mm)로 해석한다(회전각 cc_deg는 그대로 유지)
                        # — O4006.nc:107 "X-.076Z-11.C-.067R.077"처럼 R.077짜리
                        # 원호에 C가 mm 단위로 붙는 것이 근거.
                        if c_match:
                            cy_lathe = float(c_match.group(1))
                            # v1.7.0: 실제 C(각도) 재계산은 C가 "새로
                            # 지정된" 순간에만 한다 — 이 시점의 반경(cx/2,
                            # 이미 위에서 갱신됨)과 새 Y로 (r, theta)를
                            # 구해 두면, 다음에 C 없이 X만 바뀌는 줄들은
                            # 이 값을 그대로 물려받아 회전 없이 반경만
                            # 움직인 것처럼 시뮬레이션된다.
                            radius_now = cx / 2.0
                            lathe_polar_theta_deg = (
                                float(np.degrees(np.arctan2(cy_lathe, radius_now)))
                                if (cy_lathe or radius_now) else 0.0
                            )
                    else:
                        if c_match:
                            cc_deg = float(c_match.group(1))
                            self.line_to_c_rot[idx] = self.seq_to_c_rot[seq_pos] = cc_deg
                        elif h_incr_match:
                            # v1.7.3: H는 절대각(C)과 달리 현재 cc_deg에
                            # 더하는 증분 회전이다(사용자 확정).
                            cc_deg += float(h_incr_match.group(1))
                            self.line_to_c_rot[idx] = self.seq_to_c_rot[seq_pos] = cc_deg
                        if lathe_milling_active and y_match:
                            # M35 구동공구 밀링의 실제 기계 Y워드(예: O1699.nc
                            # "C270.Y0." 이후 구간) — C는 고정 인덱스 각도로
                            # 유지되고 Y만 갱신된다.
                            cy_lathe = float(y_match.group(1))
                    target_local = lathe_local_point(cz, cx, cy_lathe)
                    target_pt = lathe_rotate_c(target_local, cc_deg)
                    local_target_pt = target_local
                    if polar_interpolation:
                        # v1.6.9(재구현), v1.7.0(수정): 정적 전체 경로
                        # (target_pt)는 그대로 X-C(Y) 평면에 납작하게
                        # 그린다("먼저 xy평면에 라인을 그리고" — 사용자
                        # 확정). 재생 커서/동적 트레이스(시뮬레이션)는
                        # lathe_polar_theta_deg(C가 새로 지정될 때만 그
                        # 시점의 반경으로 다시 계산되는 물리 회전각, 위
                        # 참고)를 v1.6.6 "C축 회전 시뮬레이션"이 쓰는
                        # line_to_c_rot에 얹는다. set_cursor_line()의 기존
                        # "lathe_rotate_c(pt, -c_rot)"이 이를 되돌려 커서를
                        # +X(반경, 항상 0 이상) 축 위에 고정한다. C가 안
                        # 바뀐 연속 X 펙/플런지 줄들은 같은 theta를 그대로
                        # 물려받으므로 회전 없이 반경만 움직인 것처럼
                        # 보인다(사용자 확정, v1.6.10에서는 매 줄 반경으로
                        # theta를 다시 구해 반경이 작아질수록 회전이 크게
                        # 흔들리는 문제가 있었다).
                        self.line_to_c_rot[idx] = self.seq_to_c_rot[seq_pos] = (
                            cc_deg + lathe_polar_theta_deg
                        )
                else:
                    # v2.6.5: G91(증분)이면 X/Y/Z를 지금 위치에 더한다. 고정 사이클의 Z는
                    # 사이클 깊이라 아래 사이클 분기가 그대로 읽는다.
                    if x_match:
                        cx = cx + float(x_match.group(1)) if mill_incremental else float(x_match.group(1))
                    if y_match:
                        cy = cy + float(y_match.group(1)) if mill_incremental else float(y_match.group(1))
                    if z_match:
                        cz = (cz + float(z_match.group(1))
                              if (mill_incremental and not cycle_active) else float(z_match.group(1)))
                    # Keep the pre-rotation ("local") point around so arcs can be built in the
                    # same unrotated coordinate space as start_pt, then rotate the whole arc as
                    # a batch below — mixing an unrotated start with a rotated end (as before)
                    # produced garbled 4/5-axis arcs.
                    local_target_pt = [cx, cy, cz]
                    coord_vec = np.array(local_target_pt)
                    target_pt = (
                        active_matrix @ coord_vec + active_origin
                    ).tolist() if (is_5axis_ac or is_5axis_bc or is_4axis) else list(local_target_pt)

                if cycle_active and is_lathe:
                    # v1.6.8 재작성: 선반 사이클의 R 워드는 밀링과 달리
                    # 사이클 진입 직전 위치에서의 **증분**이다(사용자 확정,
                    # 2026-09-06). v2.2.1: 깊이(Z/X 워드)는 Fanuc 선반 규격대로
                    # **구멍 바닥의 절대 좌표**다(사용자 확정, 2026-09-26 — 증분으로
                    # 보면 실제 샘플 O1699 G83Z-4.95R-9.2의 바닥이 R점 위가 되어
                    # 드릴이 소재 밖으로 뒤로 갔다). 방향은 평면이 한 번이라도 명시됐으면
                    # G19=X축(지름 방향)/그 외=Z축(주축 방향)을 그대로
                    # 따르고, 평면이 전혀 없었으면 이 사이클 블록에 Z 워드가
                    # 있는지로 자동 판정한다(Z 있으면 Z축, X만 있으면 X축).
                    # start_local은 이 줄의 X/Z 갱신 **이전** 위치라 기준점으로
                    # 그대로 쓸 수 있다.
                    is_cycle_def_line = cycle_match is not None
                    if lathe_plane_explicit:
                        axis = "X" if current_plane == "G19" else "Z"
                    elif is_cycle_def_line:
                        axis = "Z" if z_match else "X"
                    else:
                        axis = lathe_cycle_axis or "Z"

                    if is_cycle_def_line or lathe_cycle_axis != axis or lathe_cycle_ref is None:
                        lathe_cycle_axis = axis
                        lathe_cycle_ref = start_local[0] if axis == "Z" else start_local[2]

                    if r_cycle_match:
                        lathe_cycle_r = float(r_cycle_match.group(1))
                    if axis == "Z" and z_match:
                        lathe_cycle_depth = float(z_match.group(1))          # 절대 Z
                    elif axis == "X" and x_match:
                        lathe_cycle_depth = float(x_match.group(1)) / 2.0    # 절대 지름 → 반경

                    # R은 반경 공간(X축) 또는 Z 길이(Z축) 증분값 — 절반으로 나누지
                    # 않고 기준점에 그대로 더한다(§2의 I/R 반경값 규약과 동일).
                    # 깊이는 위에서 이미 절대 좌표(반경)로 바꿔 두었다.
                    r_target = lathe_cycle_ref + lathe_cycle_r
                    depth_target = lathe_cycle_depth

                    if axis == "Z":
                        # 반대축(X, 지름)은 보통의 절대 위치 — 이 줄에서 이미
                        # 갱신된 cx를 그대로 쓴다.
                        approach_pt = lathe_world_point(start_local[0], cx, cc_deg)
                        r_point_pt = lathe_world_point(r_target, cx, cc_deg)
                        final_pt = lathe_world_point(depth_target, cx, cc_deg)
                        cz = start_local[0]  # 사이클은 항상 초기점으로 복귀(아래)
                    else:
                        # 반대축(Z)은 보통의 절대 위치 — 이 줄에서 이미 갱신된
                        # cz를 그대로 쓴다. r_target/depth_target은 반경값이라
                        # lathe_world_point(지름 인자)에 넘기려면 x2 한다.
                        approach_pt = lathe_world_point(cz, start_local[2] * 2.0, cc_deg)
                        r_point_pt = lathe_world_point(cz, r_target * 2.0, cc_deg)
                        final_pt = lathe_world_point(cz, depth_target * 2.0, cc_deg)
                        cx = start_local[2] * 2.0  # 사이클은 항상 초기점으로 복귀(아래)

                    if not polar_interpolation and start_cc != cc_deg:
                        # v2.2.2: 사이클 반복 줄(C60. / H-180. 등)은 이전 구멍의 복귀점(옛 C)에서 새 구멍의
                        # 접근점(새 C)까지 소재가 도는 것이다 — 직선(현)이 아니라 주축 둘레 원호로 잇는다.
                        if axis == "Z":
                            approach_local = lathe_local_point(start_local[0], cx)
                        else:
                            approach_local = lathe_local_point(cz, start_local[2] * 2.0)
                        arc_end = lathe_c_rollover_end(start_cc, cc_deg) if c_absolute else cc_deg
                        arc = zip(lathe_c_arc_points(start_local, approach_local, start_cc, arc_end),
                                  lathe_c_arc_angles(start_cc, arc_end))
                        for arc_pt, arc_c in list(arc)[:-1]:
                            self.tool_paths[current_tool].append({"pt": arc_pt, "type": "G00", "valid": True, "src_line": idx, "seq": seq_pos, "c": arc_c})
                    self.tool_paths[current_tool].append({"pt": approach_pt, "type": "G00", "valid": True, "src_line": idx, "seq": seq_pos})
                    self.tool_paths[current_tool].append({"pt": r_point_pt, "type": "G00", "valid": True, "src_line": idx, "seq": seq_pos})
                    self.tool_paths[current_tool].append({"pt": final_pt, "type": "G01", "valid": True, "src_line": idx, "seq": seq_pos})
                    # v1.6.8: 선반은 g98_active(=이송 단위 G98/G99와 같은
                    # 변수) 상태와 무관하게 항상 초기점으로 복귀한다 — 기존
                    # 코드가 G99(선반 기본)에서 복귀 경로를 그리지 않던
                    # 문제를 바로잡는다.
                    self.tool_paths[current_tool].append({"pt": approach_pt, "type": "G00", "valid": True, "src_line": idx, "seq": seq_pos})
                    self.line_to_coord_map[idx] = self.seq_to_coord_map[seq_pos] = final_pt
                    continue

                if cycle_active and g43_active:
                    target_x = cx
                    target_y = cy
                    # R과 깊이는 모달이다 — 좌표만 적힌 뒤 줄들은 사이클을 연
                    # 줄의 값을 그대로 물려받는다. 예전에는 R을 "현재 Z"로,
                    # 깊이를 "직전 줄의 cz"로 폴백해서, 한 번 깊이에 내려가면
                    # 그 뒤 모든 구멍이 깊이에 눌러앉았다.
                    if z_match:
                        mill_cycle_depth = float(z_match.group(1))
                    if r_cycle_match:
                        mill_cycle_r = float(r_cycle_match.group(1))
                    target_z = mill_cycle_depth
                    r_val = mill_cycle_r
                    # 복귀 높이: G98=초기점, G99=R점. 이 값이 다음 구멍의
                    # 출발 높이(접근 급속을 그리는 Z)가 된다.
                    return_z = mill_cycle_initial_z if g98_active else r_val
                    raw_points = (
                        np.array([target_x, target_y, start_pt[2]]),
                        np.array([target_x, target_y, r_val]),
                        np.array([target_x, target_y, target_z]),
                        np.array([target_x, target_y, return_z]),
                    )
                    if is_5axis_ac or is_5axis_bc:
                        xy_approach_pt, r_point_pt, final_z_pt, return_pt = [
                            (active_matrix @ raw + active_origin).tolist() for raw in raw_points
                        ]
                    else:
                        xy_approach_pt, r_point_pt, final_z_pt, return_pt = [
                            raw.tolist() for raw in raw_points
                        ]
                    self.tool_paths[current_tool].append({"pt": xy_approach_pt, "type": "G00", "valid": True, "src_line": idx, "seq": seq_pos})
                    self.tool_paths[current_tool].append({"pt": r_point_pt, "type": "G00", "valid": True, "src_line": idx, "seq": seq_pos})
                    self.tool_paths[current_tool].append({"pt": final_z_pt, "type": "G01", "valid": True, "src_line": idx, "seq": seq_pos})
                    self.tool_paths[current_tool].append({"pt": return_pt, "type": "G00", "valid": True, "src_line": idx, "seq": seq_pos})
                    # 공구는 구멍 바닥이 아니라 복귀 높이에 있다. 이 한 줄이
                    # 빠져 있어서 뒤따르는 구멍들이 전부 깊이에 붙었다.
                    cz = return_z
                    self.line_to_coord_map[idx] = self.seq_to_coord_map[seq_pos] = final_z_pt
                    continue

                if is_arc_motion and is_lathe:
                    if polar_interpolation:
                        # v1.6.9: 극좌표(G12.1~G13.1) 원호는 G17/G18/G19
                        # 평면 지령이나 M35와 무관하게 X(반경)-C(Y) 평면
                        # (LATHE_G17: I=반경 오프셋, J=C(Y) 오프셋)으로
                        # 강제 보간한다(사용자 확정) — 로컬 평면에서 그린
                        # 뒤 cc_deg만큼 통째로 배치 회전(M35 G17/G19 분기와
                        # 같은 방식).
                        local_arc_pts = self._arc_points(
                            line_upper, start_local, target_local, current_motion, "LATHE_G17",
                            i_pattern, j_pattern, k_pattern, r_pattern, LATHE_CHORD_TOLERANCE_MM,
                        )
                        for local_pt in local_arc_pts:
                            self.tool_paths[current_tool].append({
                                "pt": lathe_rotate_c(local_pt, cc_deg), "type": current_motion,
                                "valid": True, "src_line": idx, "seq": seq_pos,
                            })
                    elif lathe_milling_active and current_plane in ("G17", "G19"):
                        # v1.6.6: M35(구동공구) 중 G17/G19 평면 원호 — I/J/K가
                        # 회전 전 로컬 좌표계 기준이므로, 로컬(start_local/
                        # target_local) 평면에서 보간한 뒤 4/5축 밀링과 같은
                        # 방식으로 결과 전체를 C만큼 통째로 회전시킨다.
                        # G17=기계 X-Y(반경-Y), G19=기계 Y-Z(Y-기계Z) 평면.
                        plane_key = "LATHE_G17" if current_plane == "G17" else "LATHE_G19"
                        local_arc_pts = self._arc_points(
                            line_upper, start_local, target_local, current_motion, plane_key,
                            i_pattern, j_pattern, k_pattern, r_pattern, LATHE_CHORD_TOLERANCE_MM,
                        )
                        for local_pt in local_arc_pts:
                            self.tool_paths[current_tool].append({
                                "pt": lathe_rotate_c(local_pt, cc_deg), "type": current_motion,
                                "valid": True, "src_line": idx, "seq": seq_pos,
                            })
                    else:
                        # v1.6.4: 선삭 원호는 전용 "LATHE" 평면으로 보간한다
                        # (극좌표는 위 polar_interpolation 분기로 이미
                        # 갈라졌다, v1.6.9). start_pt/target_pt가 이미 반경
                        # 공간(월드 Z = X/2)이라 지름 개념이 원호에도 그대로
                        # 반영되고, 중심 오프셋 I(X방향)와 R은 선반 관례대로
                        # 반경 값이므로 다시 나누지 않는다. 회전행렬이
                        # 개입하지 않으므로 밀링 경로와는 무관하다.
                        arc_pts = self._arc_points(
                            line_upper, start_pt, target_pt, current_motion, "LATHE",
                            i_pattern, j_pattern, k_pattern, r_pattern, LATHE_CHORD_TOLERANCE_MM,
                        )
                        for pt in arc_pts:
                            self.tool_paths[current_tool].append({
                                "pt": pt, "type": current_motion, "valid": True, "src_line": idx, "seq": seq_pos,
                            })
                    self.line_to_coord_map[idx] = self.seq_to_coord_map[seq_pos] = target_pt
                elif is_arc_motion:
                    local_arc_pts = self._arc_points(
                        line_upper, start_pt, local_target_pt, current_motion, current_plane,
                        i_pattern, j_pattern, k_pattern, r_pattern,
                    )
                    point_valid = g43_active
                    last_pt = None
                    for local_pt in local_arc_pts:
                        rotated_pt = (
                            (active_matrix @ np.array(local_pt) + active_origin).tolist()
                            if (is_5axis_ac or is_5axis_bc or is_4axis) else local_pt
                        )
                        self.tool_paths[current_tool].append({
                            "pt": rotated_pt, "type": current_motion, "valid": point_valid, "src_line": idx, "seq": seq_pos,
                        })
                        last_pt = rotated_pt
                    if point_valid:
                        self.line_to_coord_map[idx] = self.seq_to_coord_map[seq_pos] = (
                            last_pt if last_pt is not None else target_pt
                        )
                elif is_lathe and not polar_interpolation and start_cc != cc_deg:
                    # v2.2.2: C축이 도는 선반 이동(G0 C90. / H-180. / G1 X.. C..)은 직선(현)이 아니라 주축 둘레
                    # 원호(X/Z가 함께 바뀌면 나선)로 그린다 — 직선이면 반경 방향으로 축을 가로지르는 경로가 되어
                    # 형상 시뮬레이션이 공구가 소재를 관통한 것으로 계산했다.
                    arc_end = lathe_c_rollover_end(start_cc, cc_deg) if c_absolute else cc_deg
                    step_deg = (LATHE_C_ARC_STEP_DEG if current_motion == "G00"
                                else lathe_c_step_deg(start_local, target_local))
                    for arc_pt, arc_c in zip(lathe_c_arc_points(start_local, target_local, start_cc, arc_end, step_deg),
                                             lathe_c_arc_angles(start_cc, arc_end, step_deg)):
                        self.tool_paths[current_tool].append({
                            "pt": arc_pt, "type": current_motion, "valid": True,
                            "src_line": idx, "seq": seq_pos, "c": arc_c,
                        })
                    self.line_to_coord_map[idx] = self.seq_to_coord_map[seq_pos] = target_pt
                else:
                    self.tool_paths[current_tool].append({
                        "pt": target_pt,
                        "type": current_motion,
                        "valid": True if is_lathe else g43_active,
                        "src_line": idx, "seq": seq_pos,
                    })
                    if g43_active or is_lathe:
                        self.line_to_coord_map[idx] = self.seq_to_coord_map[seq_pos] = target_pt

        # v1.6.9: 공정이 닫혀 있던 구간(M0/M1/M30 ~ 다음 N)에 흘러든 노드는
        # 있다면 통째로 버린다 — 어느 공정에도 딸려 붙지 않아야 하므로
        # 아래 "빈 공정 제거"와 별개로 이 더미 버킷은 내용 유무와 무관하게
        # 항상 지운다.
        self.tool_paths.pop(self._LATHE_CLOSED_PROCESS_KEY, None)
        self.tool_paths = {key: value for key, value in self.tool_paths.items() if value}
        self.process_tool_map = {
            key: value for key, value in self.process_tool_map.items()
            if key in self.tool_paths
        }
        cut_seqs = {node.get("seq") for nodes in self.tool_paths.values() for node in nodes
                    if node.get("valid") and node.get("type") != "G00"}
        if is_lathe:
            self._lathe_cut_seqs = cut_seqs
        else:
            self.seq_table_hold = table_hold_angles(table_entries, cut_seqs)
        self._compute_machining_times(is_lathe)
        self._build_path_items()
        self._refresh_tool_filter()
        self.set_cursor_line(self.current_cursor_line)

    def _compute_machining_times(self, is_lathe):
        """v1.6.7: 다 만들어진 tool_paths를 훑어 공정별/줄별 가공시간을 낸다.

        경로 계산에는 일절 손대지 않고 결과 좌표만 읽는다 — 세그먼트
        거리는 이미 그려진 점 사이 거리이고, 이송 상태는 점에 붙어 있는
        src_line으로 line_feed_state에서 되읽는다. 선반은 여기에 더해
        G99(mm/rev)를 그 순간의 회전수로 mm/min으로 환산한다.

        v1.7.4: 누적 시간은 점의 "seq"(실행 순서) 기준으로 쌓는다 —
        M98/M99 서브프로그램 반복 구간에서 src_line 기준이면 두 번째
        실행이 첫 번째 실행 시점의 누적값으로 되감기는 것처럼 보인다.
        """
        self.seq_to_elapsed_sec.clear()
        self.process_time_sec.clear()
        self.total_time_sec = 0.0

        # v2.2.5: G4 휴즈 시간은 그 줄이 속한 공정에서, 휴즈 뒤 첫 이동보다
        # 먼저 더한다(휴즈 줄 자체에는 경로 점이 없다). 경로가 없는 구간
        # (선반 M01~다음 N 사이 등)의 휴즈는 다음에 실행되는 공정에 붙여
        # 누적 시간과 전체 시간이 어긋나지 않게 한다.
        process_starts = []
        for process_key, points in self.tool_paths.items():
            seqs = [p.get("seq") for p in points if p.get("seq") is not None]
            if seqs:
                process_starts.append((min(seqs), process_key))
        process_starts.sort()
        start_seqs = [start for start, _ in process_starts]
        dwells_by_process = {}
        for dwell_seq in sorted(self.seq_to_dwell_sec):
            owner = self.seq_to_tool_map.get(dwell_seq)
            if owner not in self.tool_paths and process_starts:
                position = bisect.bisect_right(start_seqs, dwell_seq)
                owner = process_starts[min(position, len(process_starts) - 1)][1]
            dwells_by_process.setdefault(owner, []).append(dwell_seq)

        rapid = machine_rapid_feed(self.machine_spec())      # v2.6.5: 장비별 급속 속도
        elapsed = 0.0
        for process_key, points in self.tool_paths.items():
            process_start = elapsed
            prev_pt = None
            dwell_seqs = dwells_by_process.pop(process_key, [])
            dwell_pos = 0
            for point in points:
                pt = point.get("pt")
                if pt is None or len(pt) < 3:
                    continue
                src_line = point.get("src_line")
                seq = point.get("seq")
                while seq is not None and dwell_pos < len(dwell_seqs) and dwell_seqs[dwell_pos] < seq:
                    elapsed += self.seq_to_dwell_sec[dwell_seqs[dwell_pos]]
                    self.seq_to_elapsed_sec[dwell_seqs[dwell_pos]] = elapsed
                    dwell_pos += 1
                if prev_pt is not None:
                    distance = float(np.linalg.norm(np.array(pt, dtype=float) - prev_pt))
                    if distance > 0.0:
                        feed_state = self.line_feed_state.get(src_line)
                        if feed_state is None:
                            feed = 0.0
                        elif is_lathe:
                            feed, per_rev, mode, spindle_value, max_rpm = feed_state
                            if per_rev:
                                # G99: F는 1회전당 이송량이라 회전수를 곱해야
                                # mm/min이 된다. G96 정속절삭이면 회전수가
                                # 지름에 따라 달라지므로 세그먼트 양 끝
                                # 지름의 평균으로 잡는다(선반 월드 좌표에서
                                # 반경 = hypot(Y, Z), 지름은 그 2배).
                                mean_diameter = (
                                    float(np.hypot(prev_pt[1], prev_pt[2]))
                                    + float(np.hypot(pt[1], pt[2]))
                                )
                                rpm = lathe_spindle_rpm(
                                    mode, spindle_value, mean_diameter, max_rpm
                                )
                                feed = feed * rpm
                        else:
                            feed = feed_state[0]
                        speed = effective_feed_mm_per_min(
                            point.get("type"), feed, distance, rapid
                        )
                        if speed > 0.0:
                            elapsed += distance / speed * 60.0
                if seq is not None:
                    self.seq_to_elapsed_sec[seq] = elapsed
                elif src_line is not None:
                    # 방어적 폴백 — 이론상 tool_paths 노드는 전부 "seq"를
                    # 들고 있어야 한다(process_nc_lines가 항상 채운다).
                    self.seq_to_elapsed_sec[src_line] = elapsed
                prev_pt = np.array(pt, dtype=float)
            # 공정 마지막 이동 뒤의 휴즈(예: 이동 없이 끝나는 휴즈 줄)
            for dwell_seq in dwell_seqs[dwell_pos:]:
                elapsed += self.seq_to_dwell_sec[dwell_seq]
                self.seq_to_elapsed_sec[dwell_seq] = elapsed
            self.process_time_sec[process_key] = elapsed - process_start
        # 경로가 없는 공정에 속한 휴즈(방어적) — 전체 시간에만 더한다.
        for dwell_seqs in dwells_by_process.values():
            for dwell_seq in dwell_seqs:
                elapsed += self.seq_to_dwell_sec[dwell_seq]
        self.total_time_sec = elapsed
        self._elapsed_seq_keys = sorted(self.seq_to_elapsed_sec)

    def _arc_points(self, line_upper, start_pt, target_pt, current_motion, plane,
                     i_pattern, j_pattern, k_pattern, r_pattern, tolerance=None):
        """Interpolate a G02/G03 arc in the given plane (G17/G18/G19).

        Returns points in the SAME coordinate space as start_pt/target_pt — the caller is
        responsible for rotating the result if it needs to live in a 4/5-axis rotated frame.
        The third (out-of-plane) axis is interpolated linearly, so this also covers helical
        moves that change Z (or the plane's equivalent) while arcing.
        tolerance: 허용 현 오차(mm). None이면 밀링 기본값 ARC_CHORD_TOLERANCE_MM.
        """
        if tolerance is None:
            tolerance = ARC_CHORD_TOLERANCE_MM
        u_idx, v_idx, w_idx, u_letter, v_letter = ARC_PLANE_AXES.get(plane, ARC_PLANE_AXES["G17"])
        offset_patterns = {"i": i_pattern, "j": j_pattern, "k": k_pattern}
        u_match = offset_patterns[u_letter].search(line_upper)
        v_match = offset_patterns[v_letter].search(line_upper)
        u_off = float(u_match.group(1)) if u_match else 0.0
        v_off = float(v_match.group(1)) if v_match else 0.0

        start_u, start_v, start_w = start_pt[u_idx], start_pt[v_idx], start_pt[w_idx]
        target_u, target_v, target_w = target_pt[u_idx], target_pt[v_idx], target_pt[w_idx]

        center_u = start_u + u_off
        center_v = start_v + v_off

        r_match = r_pattern.search(line_upper)
        if r_match:
            radius_spec = float(r_match.group(1))
            du = target_u - start_u
            dv = target_v - start_v
            dist = np.hypot(du, dv)
            if dist > 0:
                h = np.sqrt(max(0.0, radius_spec ** 2 - (dist / 2) ** 2))
                sign = 1 if (current_motion == "G03" if radius_spec > 0 else current_motion == "G02") else -1
                center_u = start_u + du / 2 - sign * h * (dv / dist)
                center_v = start_v + dv / 2 + sign * h * (du / dist)

        radius_start = np.hypot(start_u - center_u, start_v - center_v)
        radius_end = np.hypot(target_u - center_u, target_v - center_v)
        radius = (radius_start + radius_end) / 2.0
        if radius <= 1e-9:
            # Degenerate spec (I/J/K/R all resolve to zero radius) — nothing sensible to draw.
            point = [0.0, 0.0, 0.0]
            point[u_idx], point[v_idx], point[w_idx] = target_u, target_v, target_w
            return [point]

        angle_start = np.arctan2(start_v - center_v, start_u - center_u)
        angle_end = np.arctan2(target_v - center_v, target_u - center_u)
        if current_motion == "G02" and angle_end >= angle_start:
            angle_end -= 2 * np.pi
        elif current_motion == "G03" and angle_end <= angle_start:
            angle_end += 2 * np.pi
        delta_angle = angle_end - angle_start

        # Chord-error-based adaptive resolution: bigger arcs get finer angular steps so the
        # rendered chord never strays far from the true circle, small arcs get coarser steps
        # (clamped by ARC_MIN_SEGMENTS below) so point count stays bounded either way.
        if radius > tolerance:
            max_step = 2 * np.arccos(max(-1.0, 1.0 - tolerance / radius))
        else:
            max_step = np.pi / 6
        segments = int(np.ceil(abs(delta_angle) / max_step)) + 1 if max_step > 0 else ARC_MIN_SEGMENTS
        segments = max(ARC_MIN_SEGMENTS, min(ARC_MAX_SEGMENTS, segments))

        angles = np.linspace(angle_start, angle_end, segments)
        points = []
        last_index = segments - 1
        for step, angle in enumerate(angles[1:], start=1):
            ratio = step / last_index
            point = [0.0, 0.0, 0.0]
            if step == last_index:
                # Snap the final point to the commanded target exactly, rather than the
                # parametric circle formula, so small I/J rounding never leaves a visible gap
                # to the next segment.
                point[u_idx], point[v_idx] = target_u, target_v
            else:
                point[u_idx] = center_u + np.cos(angle) * radius
                point[v_idx] = center_v + np.sin(angle) * radius
            point[w_idx] = start_w + (target_w - start_w) * ratio
            points.append(point)
        return points

    def _build_path_items(self):
        self.gl_view.scene_radius = self._compute_scene_radius()
        for idx, (tool, path_data) in enumerate(self.tool_paths.items()):
            base_color = tool_color_for_index(idx)
            self.plot_items[tool] = []
            for motion_type, pts_list in self._render_segment_buckets(path_data).items():
                self.create_segment_item(tool, pts_list, motion_type, base_color)
        self._build_tool_markers()

    # v2.5.1: 진입 방향 화살표는 소재(가공 형상) 안·표면에 묻혀도 보이도록 깊이 검사를 끈다.
    _ARROW_GL_OPTIONS = {
        GL.GL_DEPTH_TEST: False,
        GL.GL_BLEND: True,
        GL.GL_ALPHA_TEST: False,
        'glBlendFunc': (GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA),
    }

    def _build_tool_markers(self):
        """v2.4.3: 공정마다 공구 모양 메시(원점·+Z 기준)와 진입 방향 화살표 아이템을 만들어 숨겨 둔다.
        공구 모양은 PG 매칭 재생 중에만 현재 위치에 보인다(_refresh_tool_marker)."""
        self.tool_marker_items = {}
        self._tool_marker_data = {}
        if self.is_lathe_mode():
            return
        for idx, (process_key, path_data) in enumerate(self.tool_paths.items()):
            tool_no = self.process_tool_map.get(process_key)
            data = nc_tool_marker.marker_for_process(
                path_data, self.tool_shape_map.get(tool_no), self.line_axis_map,
                holder=self.holder_solids(tool_no))
            if data is None:
                continue
            base = tuple(tool_color_for_index(idx))[:3]
            # v2.4.5: 공구는 밝은 톤(공정 색을 흰색 쪽으로 섞는다). v2.4.7: 음영 없이(shader=None) 평평하게.
            color = tuple(0.6 + 0.4 * c for c in base)
            mesh = gl.GLMeshItem(
                vertexes=data['verts'], faces=data['faces'], smooth=True,
                color=(color[0], color[1], color[2], 0.95), shader=None, glOptions='translucent')
            arrow = gl.GLLinePlotItem(
                pos=np.zeros((2, 3), dtype=np.float32), color=(1.0, 0.85, 0.1, 1.0),
                width=3.0, antialias=True, mode='lines', glOptions=dict(self._ARROW_GL_OPTIONS))
            arrow.setDepthValue(20)         # 소재 메쉬 위에 늦게 그린다
            for item in (mesh, arrow):
                item.setVisible(False)
                self.gl_view.addItem(item)
            self.tool_marker_items[process_key] = [mesh, arrow]
            self._tool_marker_data[process_key] = data

    def _rebuild_tool_markers(self):
        """v2.9.6: 홀더 치수가 바뀌면 재생 때 보이는 공구 모양만 다시 만든다."""
        for items in self.tool_marker_items.values():
            for item in items:
                self.gl_view.removeItem(item)
        self._build_tool_markers()
        self._refresh_tool_marker()

    def _hide_tool_markers(self):
        for items in self.tool_marker_items.values():
            for item in items:
                item.setVisible(False)

    def _refresh_tool_marker(self, seq=None):
        """PG 매칭(재생) 중에만, 현재 공정의 공구 모양을 재생 위치에 세우고 진입 방향 화살표를 그린다.
        화살표 길이 = 원점 표기(축 화살표) 길이의 50%."""
        if not getattr(self, "tool_marker_items", None):
            return
        if seq is None:
            seq = getattr(self, "current_seq", 0)
        process_key = self.seq_to_tool_map.get(seq)
        pt = self.seq_to_coord_map.get(seq)
        data = getattr(self, "_tool_marker_data", {}).get(process_key)
        if (not self.pg_match_mode or data is None or pt is None
                or not self._tool_selected(process_key)):
            self._hide_tool_markers()
            return
        for key, items in self.tool_marker_items.items():
            if key != process_key:
                for item in items:
                    item.setVisible(False)
        mesh, arrow = self.tool_marker_items[process_key]
        axis = self.line_axis_map.get(self.seq_to_line[seq] if self.seq_to_line else seq, (0.0, 0.0, 1.0))
        # v2.5.9: 테이블 회전 표시 — 공구는 기계 방향에 두고(위치·방향 모두 테이블 회전을 적용), 소재가 돈다.
        table = None if self.is_lathe_mode() else self._table_rotation_matrices(seq)
        if table is not None:
            pt = self._tool_world_point(seq, pt)
            axis = table[1][:, 2]
        mesh.setTransform(QMatrix4x4(*nc_tool_marker.placement_matrix(pt, axis)))
        mesh.setVisible(True)
        # v2.4.5: 진입 방향 화살표는 같은 축으로 처음 만난 절삭(G1/G2/G3/사이클) 위치에,
        # 축 회전(공구 축 변경)이나 공정이 끝나면 지운다.
        group = nc_tool_marker.group_at(data['groups'], seq)
        if group is None:
            arrow.setVisible(False)
            return
        length = self._axis_arrow_length() * 0.5
        entry, direction = group['entry'], group['direction']
        if table is not None:
            entry = table[0] @ np.asarray(entry, dtype=np.float64)
            direction = table[0] @ np.asarray(direction, dtype=np.float64)
        arrow.setData(pos=nc_tool_marker.build_entry_arrow(entry, direction, length))
        arrow.setVisible(True)

    def _compute_scene_radius(self):
        """모든 경로 점을 감싸는 구의 반지름(원점 기준). 경로가 없으면 0을
        반환해 projectionMatrix()가 거리 기반 기본값으로 되돌아가게 한다."""
        max_sq = 0.0
        for path_data in self.tool_paths.values():
            for node in path_data:
                if not node.get("valid"):
                    continue
                pt = node.get("pt")
                if pt is None:
                    continue
                sq = float(pt[0]) ** 2 + float(pt[1]) ** 2 + float(pt[2]) ** 2
                if sq > max_sq:
                    max_sq = sq
        return max_sq ** 0.5

    def create_segment_item(self, tool, pts_list, motion_type, base_color):
        if len(pts_list) < 2:
            return
        pts = np.array(pts_list, dtype=np.float32)
        if motion_type == "G00":
            pts = aligned_dash_segments(pts)
            color = RAPID_MOVE_COLOR + [RAPID_MOVE_ALPHA]
            ratio, make_line = RAPID_WIDTH_RATIO, DashedLineItem
        else:
            color = [base_color[0], base_color[1], base_color[2], 1.0]
            ratio, make_line = 1.0, gl.GLLinePlotItem
        base_width = CUT_LINE_BASE_WIDTH
        width = toolpath_line_width(base_width, self.toolpath_line_width_pct) * ratio
        line_item = make_line(pos=pts, color=color, width=width, antialias=True, mode="lines")
        # v2.2.8: 선 굵기 설정을 바꿀 때 다시 계산하려고 기준 굵기를 붙여 둔다.
        line_item.sp_base_width, line_item.sp_width_ratio = base_width, ratio
        self.gl_view.addItem(line_item)
        self.plot_items[tool].append(line_item)

    def _render_segments(self, path_data, seq_limit=None, seq_from=None):
        """path_data(경로 노드 목록)를 이어진 세그먼트로 묶어 낸다.
        seq_limit이 주어지면 노드의 "seq"(실행 순서)가 그 값을 넘는
        지점부터 잘라낸다.

        v1.7.4: 예전에는 "src_line"(원본 줄번호) 기준으로 잘랐는데, M98
        서브프로그램 확장이 들어오면 src_line이 단조 증가하지 않아
        (서브프로그램 본문이 본 프로그램보다 뒤쪽 줄번호다) 첫 M98에서
        엉뚱하게 끊겼다. "seq"는 확장된 시퀀스 안에서의 실행 순서라 항상
        단조 증가이므로 이 문제가 없다. 서브프로그램이 없는 파일은
        seq == src_line이라 동작이 그대로다."""
        current_seg = []
        current_type = None
        previous_node = None
        for node in path_data:
            if seq_limit is not None and node.get("seq", -1) > seq_limit:
                break
            if seq_from is not None and node.get("seq", -1) < seq_from:
                continue            # v2.6.0: 지난 경로 숨김 — 이 줄(블록)보다 앞선 경로는 그리지 않는다
            if not node["valid"]:
                if current_seg:
                    yield current_seg, current_type
                current_seg = []
                current_type = None
                previous_node = None
                continue
            if previous_node is None:
                previous_node = node
                continue

            motion_type = node["type"]
            if current_type is not None and motion_type == current_type:
                current_seg.append(node["pt"])
            else:
                if current_seg:
                    yield current_seg, current_type
                current_seg = [previous_node["pt"], node["pt"]]
                current_type = motion_type
            previous_node = node
        if current_seg:
            yield current_seg, current_type

    def _render_segment_buckets(self, path_data, seq_limit=None, seq_from=None):
        buckets = {"G00": [], "CUT": []}
        for pts_list, motion_type in self._render_segments(path_data, seq_limit, seq_from):
            if len(pts_list) < 2:
                continue
            key = "G00" if motion_type == "G00" else "CUT"
            for index in range(1, len(pts_list)):
                buckets[key].append(pts_list[index - 1])
                buckets[key].append(pts_list[index])
        return buckets

    def selected_tools(self):
        if self.tool_filter_list is None:
            return set(self.plot_items)
        return {item.data(Qt.UserRole) for item in self.tool_filter_list.selectedItems()}

    def _tool_selected(self, tool):
        return tool in self.selected_tools()

    def set_pg_match_mode(self, enabled):
        """정적 경로를 숨기고 커서 공정의 실시간 트레이스만 남기는 모드를 토글한다."""
        self.pg_match_mode = bool(enabled)
        # v2.5.3: PG 매칭을 끄면 실시간 형상은 같이 꺼지고, [가공형상즉시보기]를 눌러야 보인다
        # (안드로이드와 같은 방식). 다시 PG 매칭을 켜면 실시간 형상이 되살아난다.
        if self.sim_stock is not None:
            if not self.pg_match_mode:
                if self.sim_enabled and not getattr(self, '_sim_instant', False):
                    self.set_sim_enabled(False, _auto=True)
            elif getattr(self, '_sim_live_wanted', False) and not self.sim_enabled:
                self.set_sim_enabled(True, _auto=True)
        if self.playback_bar is not None:
            self.playback_bar.set_controls_enabled(self.pg_match_mode)
        # update_visible_paths()가 끝에서 set_cursor_line()을 부르므로 트레이스도 함께 갱신된다.
        self.update_visible_paths()
        self.sim_state_changed.emit()

    def toolpath_lines_visible(self, selected=None):
        """v2.3.3(D-1): 경로선을 그릴지. '가공 경로 선 표시'가 켜져 있으면 늘 그린다.
        꺼져 있어도 공정 필터에서 일부 공정만 골랐으면 그 공정 선은 그린다(전체를 고르면
        옵션대로 소재만 보인다)."""
        if self._toolpath_visible:
            return True
        if selected is None:
            selected = self.selected_tools()
        all_tools = set(self.plot_items)
        chosen = set(selected) & all_tools
        return 0 < len(chosen) < len(all_tools)

    def update_visible_paths(self):
        selected_items = self.selected_tools()
        lines_visible = self.toolpath_lines_visible(selected_items)
        for tool, plot_item_list in self.plot_items.items():
            visible = (not self.pg_match_mode) and (tool in selected_items) and lines_visible
            for item in plot_item_list:
                item.setVisible(visible)
        self.set_cursor_line(self.current_cursor_line)
        # v1.9.1: 공정 필터 선택이 바뀔 때만 STOCK 절삭을 다시 계산한다
        # (재생 프레임마다 계산하던 것보다 훨씬 가볍다).
        self._sim_recompute_for_selection()

    def update_trace_item(self, index, pts_list, motion_type, base_color, visible=None):
        if len(pts_list) < 2:
            return False
        if visible is None:
            visible = self.toolpath_lines_visible()
        pts = np.array(pts_list, dtype=np.float32)
        if motion_type == "G00":
            pts = aligned_dash_segments(pts)
            color = RAPID_MOVE_COLOR + [RAPID_MOVE_ALPHA]
            ratio = RAPID_WIDTH_RATIO
        else:
            color = [base_color[0], base_color[1], base_color[2], 1.0]
            ratio = 1.0
        base_width = TRACE_CUT_LINE_BASE_WIDTH
        width = toolpath_line_width(base_width, self.toolpath_line_width_pct) * ratio
        if index < len(self.dynamic_trace_items):
            item = self.dynamic_trace_items[index]
            item.setData(pos=pts, color=color, width=width)
            item.setVisible(visible)
        else:
            item = DashedLineItem(pos=pts, color=color, width=width, antialias=True, mode="lines")
            item.setVisible(visible)
            self.gl_view.addItem(item)
            self.dynamic_trace_items.append(item)
        item.sp_dashed = motion_type == "G00"      # 궤적 항목은 급속·절삭이 번갈아 다시 쓴다
        item.sp_base_width, item.sp_width_ratio = base_width, ratio
        return True

    def set_toolpath_line_width_pct(self, pct):
        """v2.2.8: 툴패스 선 굵기(10~100%, 기본 90%)를 바꾸고 저장한다.

        경로를 다시 계산하지 않고, 이미 그린 정적 경로와 재생 궤적의 굵기만
        바꾼다(축 화살표·STOCK 모서리선은 툴패스가 아니라 그대로 둔다)."""
        pct = clamp_line_width_pct(pct)
        self.toolpath_line_width_pct = pct
        self.settings.setValue("toolpath_line_width_pct", pct)
        items = [item for plot_item_list in self.plot_items.values() for item in plot_item_list]
        items.extend(self.dynamic_trace_items)
        for item in items:
            base_width = getattr(item, "sp_base_width", None)
            if base_width is not None:
                item.setData(width=toolpath_line_width(base_width, pct) * getattr(item, "sp_width_ratio", 1.0))
        return pct

    def _load_toolpath_line_width_pct(self):
        return clamp_line_width_pct(
            self.settings.value("toolpath_line_width_pct", TOOLPATH_LINE_WIDTH_DEFAULT_PCT)
        )

    def _hide_dynamic_trace_from(self, start_index=0):
        empty = np.empty((0, 3), dtype=np.float32)
        for item in self.dynamic_trace_items[start_index:]:
            item.setData(pos=empty)
            item.setVisible(False)

    def _rotate_gl_items(self, items, c_rot):
        """v1.6.6: GLLinePlotItem들을 주축(월드 X) 둘레로 c_rot도 만큼
        회전시킨다 — QMatrix4x4.rotate(angle, 1,0,0)은 lathe_rotate_c(pt, θ)의
        "표준 회전 by -θ"와 반대 부호라, θ=c_rot을 그대로 넘기면 그 점을
        만들 때 baked된 C 회전이 정확히 상쇄된다(선반 C축 시뮬레이션 —
        공구는 +X 센터에 고정되고 축(소재/경로)이 도는 것처럼 보이게).
        정적 전체 경로(plot_items)는 손대지 않는다 — 항목5 "툴패스를 볼 시에는
        지금과 같이 표현" 요구대로 항상 현재(v1.6.4~5) 모습 그대로 두고,
        회전은 시뮬레이션 커서를 따라 움직이는 동적 트레이스/커서 구에만 건다."""
        for item in items:
            item.resetTransform()
            item._sp_table_key = None         # 밀링으로 바꾸면 테이블 회전을 다시 건다
            if c_rot:
                item.rotate(c_rot, 1, 0, 0)

    @staticmethod
    def _mat3_to_qmatrix(m):
        return QMatrix4x4(
            float(m[0][0]), float(m[0][1]), float(m[0][2]), 0.0,
            float(m[1][0]), float(m[1][1]), float(m[1][2]), 0.0,
            float(m[2][0]), float(m[2][1]), float(m[2][2]), 0.0,
            0.0, 0.0, 0.0, 1.0)

    def _table_target_info(self, seq):
        """seq 시점 회전축 상태 (종류, A, B, C 도). 테이블 회전을 보이지 않는 상황이면 None.
        v3.2.0: 선반은 ('lathe', 0, 0, C) — 공구는 +X에 고정하고 경로·가공 형상이 주축(월드 X) 둘레로 함께 돈다."""
        if self.is_lathe_mode():
            return ('lathe', 0.0, 0.0, float(self.seq_to_c_rot.get(seq, 0.0))) if self.pg_match_mode else None
        if (not self.table_rotation_on or not self.pg_match_mode or self.is_lathe_mode()
                or not self.seq_to_table_rot):
            return None
        if len(self._table_rot_keys) != len(self.seq_to_table_rot):
            self._table_rot_keys = sorted(self.seq_to_table_rot)
        pos = bisect.bisect_right(self._table_rot_keys, seq) - 1
        if pos < 0:
            return None
        key = self._table_rot_keys[pos]
        return self.seq_to_table_rot.get(key) or self.seq_table_hold.get(key)

    def _tool_world_point(self, seq, pt):
        """v3.2.0: 재생 위치의 공구 끝 좌표 pt를 화면(기계 쪽) 좌표로 옮긴다. 경사면이 풀린 구간의 좌표는
        이미 기계 쪽 좌표라, 소재가 기운 채 멈춰 있어도 돌리지 않는다."""
        if self.is_lathe_mode():
            return lathe_rotate_c(pt, -self.seq_to_c_rot.get(seq, 0.0))
        table = self._table_rotation_matrices(seq)
        if table is None or seq in self.seq_table_hold:
            return pt
        return table[0] @ np.asarray(pt, dtype=np.float64)

    def _table_rotation_matrices(self, seq):
        """v2.5.9: 테이블 회전 표시 — seq 시점의 (소재 회전 3x3, 공구 방향 3x3). 해당 없으면 None.

        재생(PG 매칭) 중 [테이블 회전]이 켜져 있을 때만 적용한다. 회전축 값으로 만든 공구 방향 R을
        공구 쪽에서 소재 쪽으로 옮긴다 — A→C: 소재 = (Rz(C)·Rx(A))ᵀ, 공구는 수직 /
        B→C(v2.6.2): 소재 = (Rz(C)·Ry(B))ᵀ, 공구는 수직(B-90이면 소재 윗면이 오른쪽 +X로) / 4축: 소재 = Ry(B)ᵀ. 회전 중심은 공작물 원점.

        공구 축(tool_axis_from_rotary = Rz(C)·Rx(A)·z)이 소재 쪽에서 정확히 +Z(수직)로 오는 관계라서
        공구 모양·진입 화살표·가공면이 항상 같은 방향이다. (v2.6.0 첫 빌드는 A 부호만 뒤집어 이 관계를
        깨뜨렸다 — 공구 방향과 진입 방향이 어긋남. v2.6.1에서 되돌리고, G68.2가 A를 장비 범위 안의
        해로 읽게 해서 보이는 방향을 바꿨다.)
        천천히 따라 도는 중이면(_table_disp) 그 도중의 각도로 계산한다."""
        target = self._table_target_info(seq)
        if target is None:
            return None
        info = self._table_disp if (self._table_disp is not None and self._table_goal == target) else target
        kind, a_deg, b_deg, c_deg = info
        rot = self._axis_rotation
        if kind == 'lathe':
            return rot(0, c_deg), np.eye(3)
        if kind == 'ac':
            return (rot(2, c_deg) @ rot(0, a_deg)).T, np.eye(3)
        if kind == 'bc':
            return (rot(2, c_deg) @ rot(1, b_deg)).T, np.eye(3)     # v2.6.2: B도 A처럼 공구 수직 고정, 소재가 기운다
        return rot(1, b_deg).T, np.eye(3)

    def _table_sync(self, seq):
        """v2.6.0: 이 seq의 목표 회전을 잡는다. 재생 중이면 일정 속도로 따라 돌고, 아니면 바로 맞춘다.
        v2.6.7: 도는 속도는 rotary_speed(°/초) 하나로 A·B·C가 함께 정하고, 가장 큰 회전량 기준으로 동시에 끝난다."""
        target = self._table_target_info(seq)
        if target is None:
            self._table_goal = None
            self._table_disp = None
            self._table_anim_stop()
            return
        if target == self._table_goal:
            return
        self._table_goal = target
        speed = self.table_anim_speed
        follow = seq in self.seq_table_follow or seq in self._lathe_cut_seqs   # v2.6.5: 동시 5축은 재생을 그대로 따른다
        if speed is None or follow:
            self._table_disp = target
            self._table_anim_stop()
            return
        if self._table_disp is None:
            # v2.6.9: 재생 중 처음 나타나는 회전도 같은 속도로 — 장비 원점(A0 B0 C0)에서 출발한다.
            self._table_disp = (target[0], 0.0, 0.0, 0.0)
        elif self._table_disp[0] != target[0]:
            self._table_disp = target
            self._table_anim_stop()
            return
        start = self._table_disp
        delta = []
        for index in (1, 2, 3):
            d = target[index] - start[index]
            if index == 3:
                d = (d + 180.0) % 360.0 - 180.0           # C는 가까운 쪽으로 돈다
            delta.append(d)
        biggest = max(abs(d) for d in delta)
        if biggest < 0.05:
            self._table_disp = target
            self._table_anim_stop()
            return
        self._table_anim_start = start
        self._table_anim_delta = tuple(delta)
        # v3.3.0: 높은 배속에서는 인덱스 회전이 재생 시간을 다 차지하지 않게 한 번의 시간에 상한을 둔다
        self._table_anim_duration = min(biggest / float(max(1, self.rotary_speed)),
                                        self.INDEX_TURN_SECONDS_X1 / max(1.0, float(speed)))
        self._table_anim_elapsed = 0.0
        self._table_anim_clock = time.monotonic()
        if not self._table_anim_timer.isActive():
            self._table_anim_timer.start()
        self._table_anim_show_status()

    def _table_anim_stop(self):
        self._table_anim_timer.stop()
        self._table_anim_start = None
        self._rotary_show_status('')

    def table_anim_active(self):
        """v2.6.7: 회전축이 아직 목표 각도로 돌고 있는가 — 재생은 회전이 끝날 때까지 다음 줄로 넘어가지 않는다."""
        return bool(self._table_anim_timer.isActive())

    def table_anim_finish(self):
        """v2.6.7: 돌고 있는 회전을 바로 목표 각도로 맞추고 끝낸다(재생 정지·일시정지 때)."""
        if not self._table_anim_timer.isActive():
            return
        if self._table_goal is not None:
            self._table_disp = self._table_goal
        self._table_anim_stop()
        seq = getattr(self, "current_seq", 0)
        self._apply_table_rotation(seq)
        self._refresh_tool_marker(seq)
        self._reposition_cursor_sphere(seq)

    def table_rotation_changes_at(self, seq):
        """v2.6.7: 이 seq에서 A·B·C 인덱스 회전(G43.4 동시 5축 제외)이 새로 일어나는가.
        재생은 이런 줄에서 한 번 멈추고 회전이 끝난 뒤 이어 간다."""
        seq = int(seq)
        if seq <= 0 or seq in self.seq_table_follow or seq in self._lathe_cut_seqs:
            return False
        now = self._table_target_info(seq)
        if now is None:
            return False
        before = self._table_target_info(seq - 1)
        if before is None:
            before = (now[0], 0.0, 0.0, 0.0)             # v2.6.9: 처음 나타나는 회전은 원점(A0 B0 C0)에서 출발
        elif now[0] != before[0]:
            return False
        turn = (now[3] - before[3] + 180.0) % 360.0 - 180.0       # v3.2.0: C는 가까운 쪽으로 도는 양으로 본다
        return any(abs(d) >= 0.05 for d in (now[1] - before[1], now[2] - before[2], turn))

    def set_rotary_speed(self, speed):
        """v2.6.7: A·B·C 회전축 속도(°/초, 5~180, 5 단위). G0 인덱스 회전에만 적용된다."""
        speed = clamp_rotary_speed(speed)
        changed = speed != self.rotary_speed
        self.rotary_speed = speed
        try:
            self.settings.setValue("rotary_speed", speed)
        except Exception:
            pass
        overlay = getattr(self, "projection_overlay", None)
        if overlay is not None:
            overlay.set_rotary_speed(speed)
        if changed and self._table_anim_timer.isActive() and self._table_anim_start is not None:
            # 도는 중에 바꾸면 남은 회전량을 새 속도로 이어 간다.
            frac = min(1.0, self._table_anim_elapsed / max(self._table_anim_duration, 1e-9))
            biggest = max(abs(d) for d in self._table_anim_delta) * (1.0 - frac)
            total = max(abs(d) for d in self._table_anim_delta)
            if total > 0:
                self._table_anim_duration = self._table_anim_elapsed + biggest / float(speed)
        self.view_options_changed.emit()

    def _table_anim_show_status(self):
        start, delta, goal = self._table_anim_start, self._table_anim_delta, self._table_goal
        if start is None or goal is None:
            return
        frac = min(1.0, self._table_anim_elapsed / max(self._table_anim_duration, 1e-9))
        parts = []
        for name, index in (("A", 1), ("B", 2), ("C", 3)):
            if abs(delta[index - 1]) >= 0.05:
                parts.append("%s %.1f° → %.1f°" % (name, start[index] + delta[index - 1] * frac, goal[index]))
        if parts:
            self._rotary_show_status("회전 중… " + "   ".join(parts))

    def _rotary_show_status(self, text):
        """회전 중 안내를 왼쪽 위에 보인다. 빈 문자열이면 숨긴다."""
        label = getattr(self, "rotary_status_label", None)
        if not text:
            if label is not None and not label.isHidden():
                label.hide()
                if label in self.gl_view.top_left_widgets:
                    self.gl_view.top_left_widgets.remove(label)
                self.gl_view._reposition_top_left()
            return
        if label is None:
            label = QLabel(self.gl_view)
            label.setAttribute(Qt.WA_TransparentForMouseEvents)
            self.rotary_status_label = label
        label.setStyleSheet(self._SIM_LABEL_PROGRESS_STYLE)
        label.setText(text)
        label.adjustSize()
        if label not in self.gl_view.top_left_widgets:
            self.gl_view.top_left_widgets.append(label)
        label.show()
        label.raise_()
        self.gl_view._reposition_top_left()

    def _table_anim_step(self):
        """돌고 있는 표시 각도를 일정 속도로 한 걸음 옮기고 소재·공구·축 표시를 다시 건다."""
        goal, start = self._table_goal, self._table_anim_start
        if goal is None or start is None:
            self._table_anim_stop()
            return
        now = time.monotonic()
        dt = max(0.0, min(0.2, now - self._table_anim_clock))
        self._table_anim_clock = now
        self._table_anim_elapsed += dt
        frac = min(1.0, self._table_anim_elapsed / max(self._table_anim_duration, 1e-9))
        if frac >= 1.0:
            self._table_disp = goal
            self._table_anim_stop()
        else:
            self._table_disp = (goal[0],) + tuple(
                start[i] + self._table_anim_delta[i - 1] * frac for i in (1, 2, 3))
            self._table_anim_show_status()
        seq = getattr(self, "current_seq", 0)
        self._apply_table_rotation(seq)
        self._refresh_tool_marker(seq)
        self._reposition_cursor_sphere(seq)

    def _reposition_cursor_sphere(self, seq):
        """테이블 회전이 걸린 동안 커서 구를 돌아간 소재 위 현재 점에 둔다."""
        table = self._table_rotation_matrices(seq)
        pt = self.seq_to_coord_map.get(seq)
        if table is None or pt is None or not self.cursor_sphere.visible():
            return
        sphere_pt = self._tool_world_point(seq, pt)
        self.cursor_sphere.resetTransform()
        self.cursor_sphere.translate(sphere_pt[0], sphere_pt[1], sphere_pt[2])

    def _apply_table_rotation(self, seq):
        """소재 쪽 3D 아이템(툴패스·실시간 트레이스·가공 형상·축 원점 표기)에 테이블 회전을 건다.
        꺼져 있으면 되돌린다. v3.2.0: 선반은 실시간 트레이스와 가공 형상만 C축만큼 돈다(축 표기는 기계 좌표)."""
        table = self._table_rotation_matrices(seq)
        key = None if table is None else tuple(round(float(v), 6) for v in table[0].ravel())
        items = [self.sim_mesh_item, self.sim_edge_item, self.sim_surface_item]
        if self.is_lathe_mode():
            shown = self.seq_to_c_rot.get(seq, 0.0)
            if table is not None and self._table_disp is not None:
                shown = self._table_disp[3]                # G0 인덱스로 천천히 도는 중이면 그 각도
            self._rotate_gl_items(self.dynamic_trace_items, shown)
        else:
            items.extend(self.dynamic_trace_items)
            items.extend(item for group in self.plot_items.values() for item in group)
            items.extend(getattr(self, "_axis_items", []))
        matrix = None if table is None else self._mat3_to_qmatrix(table[0])
        axis_changed = False
        for item in items:
            if item is None or getattr(item, "_sp_table_key", None) == key:
                continue
            if matrix is None:
                item.resetTransform()
            else:
                item.setTransform(matrix)
            item._sp_table_key = key
            axis_changed = axis_changed or item in getattr(self, "_axis_items", [])
        # 축 문자는 GLTextItem이라 변환이 먹지 않는다 — 위치를 직접 돌려 놓는다.
        self._axis_table_matrix = None if table is None or self.is_lathe_mode() else table[0]
        if axis_changed:
            self._update_axis_lines_live()

    def _on_table_rotation_toggled(self, checked):
        self.table_rotation_on = bool(checked)
        try:
            self.settings.setValue("table_rotation", "true" if self.table_rotation_on else "false")
        except Exception:
            pass
        if self.seq_to_line:
            self.set_cursor_seq(getattr(self, "current_seq", 0))
        self.view_options_changed.emit()

    def set_table_rotation(self, checked):
        """설정 창에서 테이블 회전을 켜고 끈다(화면 >> 안의 버튼도 같이 따라 간다)."""
        checked = bool(checked)
        if checked == self.table_rotation_on:
            return
        overlay = getattr(self, "projection_overlay", None)
        if overlay is not None:
            overlay.set_table_checked(checked)
        self._on_table_rotation_toggled(checked)

    def set_trail_hide(self, enabled):
        """v2.6.0: 지난 경로 숨김 켜기/끄기. 재생 중 현재 줄 앞쪽 trail_blocks 블록만 그린다."""
        enabled = bool(enabled)
        changed = enabled != self.trail_hide_on
        self.trail_hide_on = enabled
        try:
            self.settings.setValue("trail_hide", "true" if enabled else "false")
        except Exception:
            pass
        overlay = getattr(self, "projection_overlay", None)
        if overlay is not None:
            overlay.set_trail_state(self.trail_hide_on, self.trail_blocks)
        if changed and self.seq_to_line and self.pg_match_mode:
            self.set_cursor_seq(getattr(self, "current_seq", 0))
        self.view_options_changed.emit()

    def set_trail_blocks(self, blocks):
        """v2.6.0: 지난 경로 숨김에서 남길 블록 수(100~500, 50 단위)."""
        blocks = clamp_trail_blocks(blocks)
        changed = blocks != self.trail_blocks
        self.trail_blocks = blocks
        try:
            self.settings.setValue("trail_blocks", blocks)
        except Exception:
            pass
        overlay = getattr(self, "projection_overlay", None)
        if overlay is not None:
            overlay.set_trail_state(self.trail_hide_on, self.trail_blocks)
        if changed and self.trail_hide_on and self.seq_to_line and self.pg_match_mode:
            self.set_cursor_seq(getattr(self, "current_seq", 0))
        self.view_options_changed.emit()

    def _trail_seq_from(self, seq):
        """지난 경로 숨김이 켜져 있으면 그릴 첫 실행 순서(seq). 꺼져 있으면 None."""
        if not self.trail_hide_on or not self.pg_match_mode:
            return None
        return max(0, int(seq) - self.trail_blocks + 1)

    def sequence_length(self):
        """v1.7.6: 실행 시퀀스(M98/M99 확장 결과)의 길이. 재생기가 "seq가
        몇까지 갈 수 있는가"를 물을 때 쓴다. 파싱 전이면 0."""
        return len(self.seq_to_line)

    def line_at_seq(self, seq):
        """v1.7.6: seq(실행 순서 위치) -> 원본 줄번호(idx). 범위를 벗어나면
        마지막(또는 첫) 유효 위치로 자른다. 시퀀스가 비어 있으면(파싱 전)
        seq를 그대로 돌려준다(호출부가 문서 줄로 바로 써도 안전하도록)."""
        if not self.seq_to_line:
            return max(0, int(seq))
        seq = max(0, min(int(seq), len(self.seq_to_line) - 1))
        return self.seq_to_line[seq]

    def resolve_seq_for_line(self, line_index, near_seq=None):
        """v1.7.6: 원본 줄번호(line_index)가 실행된 seq 후보 중 하나를
        고른다. `near_seq`가 없으면 **마지막 실행**(기존
        `set_cursor_line()` 계약과 동일) — 회귀 없음. `near_seq`가 있으면
        그 값에 **가장 가까운** 실행 회차를 고른다(동률이면 앞선 쪽) —
        반복 호출(`M98 P.. L<n>`) 구간에서 지금 보고 있는 회차 맥락을
        유지하기 위해서다(§3.5). 그 줄이 한 번도 실행되지 않았으면
        `None`(호출부가 "시뮬레이션 위치는 바꾸지 않는다"로 처리한다)."""
        seqs = self.line_to_seq_all.get(line_index)
        if not seqs:
            return None
        if near_seq is None:
            return seqs[-1]
        best = seqs[0]
        best_dist = abs(seqs[0] - near_seq)
        for candidate in seqs[1:]:
            dist = abs(candidate - near_seq)
            if dist < best_dist:
                best, best_dist = candidate, dist
        return best

    def set_cursor_line(self, line_index, near_seq=None):
        """읽기전용 소스 커서가 옮겨간 원본 줄번호로 시뮬레이션을 갱신한다.
        내부적으로 seq(실행 순서)를 찾아 `set_cursor_seq()`에 위임한다
        (v1.7.6) — 실제 갱신 로직은 거기 하나뿐이다. 그 줄이 한 번도
        실행되지 않았으면(예: M30 뒤 서브프로그램 본문을 호출 없이 클릭)
        시뮬레이션 위치는 그대로 두고 표시용 줄 번호만 기록한다.

        반환값은 실제로 반영한 seq(찾지 못했으면 `None`) — 호출부(재생기)가
        `playback_seq`를 이 결과로 재동기화할 때 쓴다."""
        try:
            line_index = max(0, int(line_index))
        except (TypeError, ValueError):
            line_index = 0
        seq = self.resolve_seq_for_line(line_index, near_seq)
        if seq is None:
            self.current_cursor_line = line_index
            return None
        self.set_cursor_seq(seq)
        return seq

    def set_cursor_seq(self, seq):
        """v1.7.6: 시뮬레이션 갱신의 실체 — seq(실행 순서 위치)를 직접
        받아 그 시점의 좌표/공구/모달/C각을 seq 키 맵에서 읽는다. 반복
        호출 구간에서도 같은 원본 줄이 회차마다 다른 seq를 가지므로 회차별
        값이 섞이지 않는다(§2.3). `set_cursor_line()`이 원본 줄번호를 이
        seq로 변환해 위임하는 얇은 래퍼가 됐다."""
        try:
            seq = max(0, int(seq))
        except (TypeError, ValueError):
            seq = 0
        if self.seq_to_line:
            seq = min(seq, len(self.seq_to_line) - 1)
            self.current_cursor_line = self.seq_to_line[seq]
        else:
            self.current_cursor_line = seq
        self.current_seq = seq
        self._table_sync(seq)
        self._refresh_tool_marker(seq)
        if self.sim_live_active():
            # v2.3.3: [실시간 형상] — 커서(재생) 위치까지 깎는다. 앞으로는 새 선분만
            # 이어 깎고, 메쉬는 SIM_LIVE_MESH_INTERVAL_MS 간격으로만 다시 그린다.
            self._sim_advance_to_seq(seq)
            if self._sim_mesh_coarse_shown or self._sim_solid is not None:
                self._sim_live_settle_timer.start()     # 아직 움직이는 중 — 고품질 갱신은 미룬다

        modal_values = self.seq_to_modal_state.get(seq)
        if modal_values:
            self._set_coordinate_labels(modal_values)
        self._update_time_overlay_seq(seq)
        self._update_modal_info(seq)
        # v1.9.1: STOCK 절삭 계산은 여기(재생/커서 이동 프레임마다)서 더는
        # 하지 않는다 — 너무 무겁다는 피드백으로, 공정 필터 선택이 바뀔 때만
        # 계산하도록 옮겼다(update_visible_paths -> _sim_recompute_for_selection).

        # v1.6.6: 선반 C축 회전 시뮬레이션. 밀링에서는 항상 0(변화 없음) —
        # is_lathe_mode()가 아니면 0만 들어 있다(_tool_world_point, _apply_table_rotation).

        current_tool = self.seq_to_tool_map.get(seq)
        current_pt = self.seq_to_coord_map.get(seq)
        if current_tool and current_pt is not None and self._tool_selected(current_tool):
            self.cursor_sphere.resetTransform()
            # 커서 구는 회전 성분을 뺀 위치에 둔다 — 화면상 항상 +X 센터
            # (주축 수직 위, M35 Y밀링이면 거기서 Y만큼 오프셋)에 고정된다.
            sphere_pt = self._tool_world_point(seq, current_pt)
            self.cursor_sphere.translate(sphere_pt[0], sphere_pt[1], sphere_pt[2])
            self.cursor_sphere.setVisible(True)
        else:
            self.cursor_sphere.setVisible(False)

        if not current_tool or current_tool not in self.tool_paths or not self._tool_selected(current_tool):
            self._hide_dynamic_trace_from(0)
            self._apply_table_rotation(seq)
            return

        try:
            tool_index = list(self.tool_paths.keys()).index(current_tool)
        except ValueError:
            tool_index = 0
        base_color = tool_color_for_index(tool_index)
        trace_index = 0
        trace_visible = self.toolpath_lines_visible()
        for motion_type, pts_list in self._render_segment_buckets(
            self.tool_paths[current_tool], seq, self._trail_seq_from(seq)
        ).items():
            if self.update_trace_item(trace_index, pts_list, motion_type, base_color, trace_visible):
                trace_index += 1
        self._hide_dynamic_trace_from(trace_index)
        # v1.6.6: 새로 만들어진 동적 트레이스 아이템은 항등 변환으로
        # 시작하므로, 매 틱마다 커서 구와 같은 C 역회전을 걸어준다 —
        # 시뮬레이션 진행 중에만 보이는 트레이스라 정적 경로(plot_items)와
        # 달리 항목4의 "공구 고정" 요구가 그대로 적용된다.
        # v3.2.0: 가공 형상도 같은 각도로 함께 돈다(_apply_table_rotation).
        self._apply_table_rotation(seq)

    def elapsed_seconds_at_seq(self, seq):
        """v1.7.6: `elapsed_seconds_at_line()`과 같은 계산을 seq(실행
        순서 위치)를 직접 받아서 한다 — 줄번호 변환이 필요 없는
        `set_cursor_seq()` 경로가 이 메서드를 쓴다. 경로 점이 없는
        seq(주석, 공구 교체 블록 등)는 그보다 앞선 것 중 가장 가까운
        값을 쓴다."""
        if not self.seq_to_elapsed_sec:
            return 0.0
        value = self.seq_to_elapsed_sec.get(seq)
        if value is not None:
            return value
        # 재생 중 매 틱마다 불리므로 미리 정렬해 둔 키에 이분 탐색을 건다.
        position = bisect.bisect_right(self._elapsed_seq_keys, seq)
        if position == 0:
            return 0.0
        return self.seq_to_elapsed_sec[self._elapsed_seq_keys[position - 1]]

    def dwell_seconds_at_seq(self, seq):
        """v2.2.5: 그 seq 줄의 G4 휴즈 시간(초). 휴즈 줄이 아니면 0."""
        return self.seq_to_dwell_sec.get(seq, 0.0)

    def elapsed_seconds_at_line(self, line_index):
        """v1.6.7: 그 줄까지의 누적 가공시간(초).

        v1.7.4: 원본 줄번호(line_index)를 실행 순서(seq)로 바꾼 뒤
        `elapsed_seconds_at_seq()`에 위임한다 — 서브프로그램 반복으로
        같은 줄번호가 여러 번 나와도(line_to_seq는 마지막 실행) 시간이
        되감기지 않는다. line_to_seq에 없으면(서브프로그램이 없어 seq를
        따로 채울 필요가 없었던 파일) seq_pos == idx이므로 그대로 쓴다."""
        seq = self.line_to_seq.get(line_index, line_index)
        return self.elapsed_seconds_at_seq(seq)

    def _update_time_overlay_seq(self, seq):
        """좌표 오버레이 끝의 "진행중인 시간 / 전체 시간"을 갱신한다(v1.6.7).
        v1.7.6: seq를 직접 받는다 — `set_cursor_seq()`가 이걸 쓴다."""
        overlay = getattr(self, "coord_overlay", None)
        if overlay is None:
            return
        try:
            overlay.set_time_text(
                format_elapsed_over_total(
                    self.elapsed_seconds_at_seq(seq), self.total_time_sec
                )
            )
        except Exception:
            pass

    def _set_coordinate_labels(self, values):
        for axis, value in zip(("X", "Y", "Z", "A", "B", "C"), values):
            label = self.coord_labels.get(axis)
            if label is not None:
                label.setText(str(value))
