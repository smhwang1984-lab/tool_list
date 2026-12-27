# -*- coding: utf-8 -*-
"""
NC 공구 리스트 생성기
- 왼쪽: NC 프로그램(G코드) 입력
- 오른쪽: 공구 리스트 산출 화면과 3D Viewer 화면을 같은 창 안에서 교환
"""
import hashlib
import hmac
import json
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import time
import tempfile
import threading
import traceback
from datetime import date, datetime
from html import escape
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Table, TableStyle

import app_update
import lathe_insert_spec
import nc_holder
import sumpath_license
import third_party_notices


APP_VERSION = '3.4.0'
APP_NAME = 'Sum Path'
APP_BUILD_DATE = '2026-12-27'
APP_CREATOR = 'Hwang.seonmun'
APP_PURPOSE = 'NC 프로그램에서 공구 리스트를 산출하고 NC 경로를 Viewer로 확인하는 도구'
# v2.7.0: 목록과 라이선스는 third_party_notices.COMPONENTS 한 곳에서 관리한다.
OPEN_SOURCE_COMPONENTS = tuple(c[0] for c in third_party_notices.COMPONENTS)
DEFAULT_UPDATE_ROOT = r'\\192.168.0.210\생산부서\05. 생산자료\Update_Files'
UPDATE_INSTALLER_RE = re.compile(r'^NC_Tool_List_Setup_v(\d+)\.(\d+)\.(\d+)\.exe$', re.I)
FILE_ASSOCIATION_EXTENSIONS = ('.nc', '.mpf', '.tap')
FILE_ASSOCIATION_PROG_ID = 'NCToolList.NCProgram'

# v1.6.2: 프로그램 입력 패널을 최소 폭까지 좁히면 '지우기'~'Tool List' 버튼
# 줄(가로 합 468px + 간격 24px + 좌우 여백 14px = 506px)이 다 들어가지 못해
# 'Tool List' 버튼이 가려지던 문제를 고쳤다 — 최소 폭을 그 필요폭보다 넉넉히
# 크게 잡는다.
PROGRAM_PANE_MIN_WIDTH = 520
VIEWER_PANE_INITIAL_WIDTH = 1125
INPUT_SPLITTER_INITIAL_SIZES = [480, 208]
MAIN_SPLITTER_INITIAL_SIZES = [PROGRAM_PANE_MIN_WIDTH, VIEWER_PANE_INITIAL_WIDTH]

# v1.6.2: 상단 바 맨 끝(다크모드 버튼)과 창 오른쪽 가장자리 사이의 여백.
# v2.5.6: 한 줄 상단바 높이, 숨김 상태의 위쪽 손잡이 높이, 임시 표시가 닫히기까지의 지연(ms)
TOP_BAR_HEIGHT_PX = 48
TOP_BAR_ROW2_PX = 44
TOP_BAR_EDGE_PX = 8
TOP_BAR_PEEK_CLOSE_MS = 300
PROGRAM_LABEL_MAX_PX = 260

# v1.8.3: 창이 뜬 뒤 OpenGL 컨텍스트가 살아 있는지 확인하기까지의 지연.
# 창이 실제로 화면에 올라온 다음에 재야 의미가 있고, 이 시간이 그대로
# 그래픽 안전 모드의 crash 감시 구간 길이가 되므로 짧게 잡는다.
GL_HEALTH_CHECK_DELAY_MS = 400

# v2.2.8: 시작 후 이 시간 뒤에 창이 실제로 최대화됐는지 한 번 더 확인한다.
STARTUP_MAXIMIZE_RECHECK_MS = 300

# v1.6.2: 1920x1080에서 필터 영역(텍스트 정지~PG 매칭 전체/해제) 레이아웃과
# 폰트를 15% 키운다.
FILTER_SECTION_SCALE = 1.15


def scaled(value):
    """FILTER_SECTION_SCALE(1.15배)을 적용한 정수 픽셀/포인트 값."""
    return round(value * FILTER_SECTION_SCALE)


# v1.6.3: 재생 시 사용하는 체크박스(텍스트 정지/정지/옵션정지/실시간 형상)의 체크 모양.
# v2.6.4: 초록 + 굵은 글씨 대신 강조색 하나(글자는 그대로). 이 체크박스들은 늘 어두운
# 3D 화면 위 옵션 창에 있어 다크 강조색을 쓴다. PG 매칭은 테마를 따르는 pg_match_checkbox_style().
PLAYBACK_CHECKBOX_STYLE = (
    'QCheckBox::indicator { width: 16px; height: 16px; border-radius: 4px;'
    ' border: 1.5px solid #8a8e95; background: transparent; }'
    'QCheckBox::indicator:checked { background: #3a78c2; border: 1.5px solid #3a78c2; image: url(%s); }'
)


def _rgba(hex_color, alpha):
    value = hex_color.lstrip('#')
    return 'rgba(%d, %d, %d, %d)' % (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16), alpha)


def pg_match_checkbox_style(t):
    """v2.6.4: [PG 매칭] — 옆 버튼들과 같은 틀의 체크 버튼. 켜지면 옅은 강조색 면 + 강조색 선."""
    return (
        'QCheckBox { color: %(text)s; background: %(panel_bg)s; border: 1px solid %(border)s;'
        ' border-radius: 6px; padding: 4px 10px 4px 8px; spacing: 8px; }'
        'QCheckBox:hover { background: %(list_hover)s; }'
        'QCheckBox:checked { border-color: %(accent)s; background: %(soft)s; }'
        'QCheckBox::indicator { width: 16px; height: 16px; border-radius: 4px;'
        ' border: 1.5px solid %(faint_text)s; background: transparent; }'
        'QCheckBox::indicator:checked { background: %(accent)s; border: 1.5px solid %(accent)s; image: url(%(check)s); }'
    ) % dict(t, soft=_rgba(t['accent'], 46 if _is_dark(t) else 31), check=ui_icons.check_mark_png('#ffffff'))


def _is_dark(t):
    value = t['window_bg'].lstrip('#')
    return (int(value[0:2], 16) + int(value[2:4], 16) + int(value[4:6], 16)) < 3 * 128


def playback_checkbox_style():
    return PLAYBACK_CHECKBOX_STYLE % ui_icons.check_mark_png('#ffffff')

# 라이트/다크 테마 색상 토큰. 의미 기반 키로 두어 위젯 각각이 하드코딩된
# 색 대신 이 값을 참조하고, 다크모드 토글 시 App.apply_theme()이 전체를
# 다시 칠한다. 뷰어(nc_viewer_widget.py)의 3D 캔버스는 테마와 무관하게
# 항상 어두운 배경을 쓰므로 이 테마를 참조하지 않는다(v1.5.7).
THEMES = {
    # v2.6.7: 안드로이드와 같은 흑연 계열 — 바탕·패널·글자·테두리는 회색, 파랑은 선택과 주 버튼에만.
    'light': {
        'window_bg': '#eef0f2', 'panel_bg': '#ffffff', 'text': '#1d2125',
        'muted_text': '#5c636b', 'faint_text': '#878d94', 'border': '#d9dcdf',
        'accent': '#2f6fb0', 'accent_text': '#ffffff', 'accent_hover': '#285f97',
        'success': '#3f7a3a', 'success_text': '#ffffff',
        'neutral_button': '#34383d', 'neutral_button_text': '#ffffff',
        'editor_bg': '#ffffff', 'editor_text': '#1d2125', 'current_line': '#e8eef5',
        'list_bg': '#ffffff', 'list_text': '#1d2125', 'list_hover': '#f4f5f6',
        'list_selected_bg': '#2f6fb0', 'list_selected_text': '#ffffff',
        'info_bg': '#f4f5f6', 'info_text': '#5c636b', 'error': '#b03a2e',
        'mode_active_bg': '#e4e7ea', 'mode_active_text': '#1d2125',
        'mode_inactive_bg': '#f4f5f6', 'mode_inactive_text': '#1d2125',
        # v2.2.7: NC 코드 색(편집창 배경 #fff / 현재 줄 #e8eef5 모두에서 대비 4.5 이상)
        'nc_g0': '#b71c1c', 'nc_g1': '#256b29', 'nc_g2': '#1565c0', 'nc_g3': '#7b1fa2',
        'nc_cycle': '#8d4e1f', 'nc_spindle': '#7a6000', 'nc_coolant': '#a84300',
        # v2.2.8: 상단 툴바와 아이콘 색
        # v2.5.6: 상단바는 흑연색 한 줄(제목 줄과 툴바를 합침). 남색 제목 줄은 없앴다.
        'toolbar_bg': '#f7f8f9', 'toolbar_sep': '#dcdfe2', 'toolbar_hover': '#eceef0',
        'toolbar_active': '#e1e4e7', 'icon': '#4a5058',
        # v2.6.9: 화면당 채운 버튼은 하나(PDF 출력) — 글자색 계열 / 테두리 버튼 / 투명 버튼
        'primary_button': '#1d2125', 'primary_button_text': '#ffffff', 'primary_hover': '#383d43',
        'border_strong': '#b4b9be',
    },
    'dark': {
        'window_bg': '#121315', 'panel_bg': '#1a1b1e', 'text': '#e4e5e7',
        'muted_text': '#9a9ea5', 'faint_text': '#6c7077', 'border': '#2b2d31',
        'accent': '#3a78c2', 'accent_text': '#ffffff', 'accent_hover': '#4886d0',
        'success': '#4f9a38', 'success_text': '#ffffff',
        'neutral_button': '#3a3c41', 'neutral_button_text': '#ffffff',
        'editor_bg': '#161719', 'editor_text': '#dcdee1', 'current_line': '#24282f',
        'list_bg': '#17181b', 'list_text': '#dcdee1', 'list_hover': '#202125',
        'list_selected_bg': '#3a78c2', 'list_selected_text': '#ffffff',
        'info_bg': '#202125', 'info_text': '#a6aab1', 'error': '#e06a5a',
        'mode_active_bg': '#2c2e33', 'mode_active_text': '#f0f1f2',
        'mode_inactive_bg': '#202125', 'mode_inactive_text': '#c9ccd1',
        'nc_g0': '#ff7b7b', 'nc_g1': '#5fd068', 'nc_g2': '#6bb2ff', 'nc_g3': '#c792ff',
        'nc_cycle': '#d9a066', 'nc_spindle': '#ffd84d', 'nc_coolant': '#ffa040',
        'toolbar_bg': '#1a1b1e', 'toolbar_sep': '#2b2d31', 'toolbar_hover': '#26282c',
        'toolbar_active': '#303236', 'icon': '#b8bcc3',
        'primary_button': '#e4e5e7', 'primary_button_text': '#121315', 'primary_hover': '#ffffff',
        'border_strong': '#4a4d53',
    },
}

# ---------- 파싱 로직 ----------
# v2.2.6: 공구명 뒤 "[SO nn]"은 있어도 되고 없어도 된다(없으면 NAME/HOLDER는 그대로 읽고
# SO는 아래 주석 "(SO nn ...)"에서 가져온다). 그룹 3(SO)은 없으면 None.
# 홀더 앞 "T번호"도 선택 항목이다(지워도 NAME/HOLDER를 읽는다).
TOOL_RE = re.compile(r'\(\s*T(\d+)\s*//\s*(.*?)\s*(?:\[SO\s*([\d.]+)\]\s*)?//\s*(?:T\d+\s*)?([^)]*?)\s*\)', re.I)
# v2.2.6: 공구 정보 주석의 "(SO    90.000000 GL ...)" 줄에서 SO 값만 읽는다. 이 값이 실제 출력 기준이다.
COMMENT_SO_RE = re.compile(r'^\s*\(\s*SO\s+(-?\d+(?:\.\d+)?)', re.I | re.M)
N_RE    = re.compile(r'^\s*N(\d+)\s*\(\s*#\d+\s*:\s*Tool\s*Change', re.I)
M6_RE   = re.compile(r'^\s*M0?6\s*T0*(\d+)\b', re.I)
M6_SEARCH_RE = re.compile(r'^\s*M0?6\s*T0*\d+\b', re.I | re.M)

# ---------- 선반(Lathe) 전용 ----------
# 선반은 밀링과 달리 M6가 없고, 툴체인지 기준이 **Tnn00**이다(v1.6.4).
# T 뒤 네 자리에서 앞 두 자리가 공구 번호, 뒤 두 자리가 옵셋 번호이며,
# 옵셋이 00인 블록이 공구 교체 지점이다. T0101처럼 옵셋이 살아 있는 블록은
# 교체가 아니고, T0000은 공구 교체가 아니라 옵셋 취소이므로 제외한다.
# 자세한 규약은 LATHE_MODE_GUIDELINES.md 참고.
LATHE_MACHINE_KEYWORD = '선반'
LATHE_T_RE = re.compile(r'T(?!0000)(\d{2})00(?!\d)', re.I)
LATHE_T_SEARCH_RE = re.compile(r'T(?!0000)\d{2}00(?!\d)', re.I | re.M)
NC_COMMENT_RE = re.compile(r'\([^)]*\)')

# ---------- 선반 전용 툴리스트(v1.6.5) ----------
# 선반 툴리스트는 밀링 양식(TOOL_RE/N_RE/KV_RE 기반 COLUMNS)을 그대로 쓰지
# 않는다 — 실제 선반 프로그램(O1699.nc)은 N번호가 "N1" 단독으로만 오고,
# 그 바로 아래 통짜 괄호 주석 두 줄이 각각 홀더/인서트다. 밀링 파서가
# 기대하는 "[SO ..]" 표기나 "N#(#: Tool Change" 형식이 아예 없다.
LATHE_N_RE = re.compile(r'^\s*N(\d+)\s*$')
# 한 줄 전체가 괄호로만 된 주석("( T06 - SLEEVE )") — 홀더/인서트 두 줄을
# 여기서 읽는다. 코드와 주석이 섞인 줄(예: G코드 뒤 괄호 주석)은 대상이
# 아니다(그 시점에서 홀더/인서트 수집을 멈춘다).
LATHE_FULL_COMMENT_LINE_RE = re.compile(r'^\s*\((.*)\)\s*$')
# 주석 안의 "T01 - " 같은 공구번호 접두어는 TOOL NO 열과 중복이므로 걷어낸다.
LATHE_DESC_PREFIX_RE = re.compile(r'^\s*T\d+\s*-\s*(.*?)\s*$', re.I)
# 블록 안에서 옵셋이 살아있는 Tnnnn(T0000 제외)을 찾는다 — v1.6.4 규약과
# 같은 자리("옵셋 00만 있으면 그 값을 그대로 TOOL NO로 쓴다")를 여기서도 쓴다.
LATHE_ANY_T_RE = re.compile(r'T(\d{4})(?!\d)', re.I)
# TOOL NO(예: "T0101")를 공구번호(앞 두 자리)/옵셋(뒤 두 자리)로 쪼갠다 —
# 툴리스트 정렬(v1.6.6)과 3D 뷰어 필터 매핑(lathe_tool_name_map_from_rows)이
# 같은 규약을 쓴다.
LATHE_TOOL_NO_SPLIT_RE = re.compile(r'^T(\d{2})(\d{2})$', re.I)
# v1.7.2: 선반 주석에도 밀링 TOOL_RE와 같은 "[SO nn]" 표기가 들어올 예정
# (사용자 확정, 2026-09-06) — 홀더/인서트 두 주석 줄 중 어느 쪽에 있어도
# 찾는다. 값은 밀링과 같은 형식(숫자 문자열, 예 '40')으로 저장한다.
LATHE_SO_RE = re.compile(r'\[\s*SO\s*([\d.]+)\s*\]', re.I)
# v1.7.5: 신규 포스트는 N 시퀀스 바로 아래에 옵셋 포함 공구번호만 든
# 주석 한 줄("( T0404 )")을 먼저 찍는다(사용자 확정, 2026-09-07). 이 줄은
# 홀더/인서트가 아니므로 건너뛴다 — 예전 포스트(O1699.nc)의 홀더 주석은
# 항상 "T06 - SLEEVE"처럼 "-" 뒤에 문구가 붙어 이 패턴에 걸리지 않는다.
LATHE_TOOL_NO_COMMENT_RE = re.compile(r'^T\s*\d{2}(?:\d{2})?$', re.I)

# v1.7.7: SO와 REMARK 사이에 SPINDL/FEED 2열 추가(사용자 확정, 2026-09-07).
# 코드부(주석 걷어낸 뒤)를 훑으며 G96/G97(주속 모달)/G50/G92(주축 클램프)/
# S<숫자> 토큰을 등장 순서대로 잡는다 — 밀링 정규식(KV_RE 등)과는 완전히
# 별개(지침 §0-2, 재사용 금지). 그룹 1은 G96/G97의 뒤 숫자('6'/'7'),
# 그룹 2는 클램프가 아닌 단독 S 뒤 숫자값. G50/G92 뒤에 바로 붙는 S는
# 통째로 그룹 없이 매칭시켜 건너뛴다(주축 최고 회전수 클램프이지 절삭
# 회전수가 아니므로 — 결정 A). 대안(모달을 못 찾은 첫 S)도 안전하게
# 처리하도록 아래 _lathe_collect_spindle_feed()가 모달 상태를 직접 추적한다.
LATHE_SPINDLE_TOKEN_RE = re.compile(
    r'G9([67])(?!\d)|G(?:50|92)\s*S\s*[\d.]+|S\s*([\d.]+)', re.I
)
# FEED는 모달 구분 없이 코드부의 F<숫자> 워드 전부를 모은다(결정 D — 접근/
# 도피 이송, 나사 리드 F도 포함. G98/G99 단위 구분도 안 한다 — 결정 E).
LATHE_FEED_RE = re.compile(r'F\s*([\d.]+)', re.I)

# v2.1.0: 선반 시뮬레이션용 공구 데이터 — INSERT 옆에 R(노즈/코너 R)·T(홈 폭)·PITCH,
# SO와 SPINDL 사이에 종류(KIND)·방향(DIR)을 둔다(사용자 확정, 2026-09-26). 값은
# lathe_insert_spec이 ISO 규격 해석/주석 태그/프로그램(G76·G32)/직접 입력 저장값에서
# 자동으로 채우고, 모두 [수정] 창에서 고칠 수 있다.
# v2.2.0: 선반 형상 시뮬레이션용 — 종류/방향 옆에 인선(가상 인선 번호)과 D(턴밀·중심 드릴 지름).
LATHE_COLUMNS = [
    ('NO', 'TOOL NO'), ('INSERT', 'INSERT'), ('R', 'R'), ('T', 'T'), ('PITCH', 'PITCH'),
    ('HOLDER', '홀더'), ('SO', 'SO'), ('KIND', '종류'), ('DIR', '방향'), ('TIP', '인선'),
    ('D', 'D'), ('SPINDL', 'SPINDL'), ('FEED', 'FEED'), ('REMARK', 'REMARK'),
]
# 자동 추천 값을 사용자가 고칠 수 있는 열(수정 창에서 입력/콤보로 고른다)
LATHE_SPEC_KEYS = ('R', 'T', 'PITCH', 'KIND', 'DIR', 'TIP', 'D')


class LatheRow(dict):
    """선반 툴리스트 행 — 일반 dict처럼 쓰되, R/T/PITCH/KIND/DIR 값이 어디서 왔는지
    (`sources`: NC 주석 태그 / ISO 규격 해석 / 프로그램 / 직접 입력 ...)를 함께 든다."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.sources = {}


def _lathe_collect_spindle_feed(code):
    """코드부(주석 제외)에서 SPINDL 표시 문구 목록과 FEED 표시 문구 목록을
    등장 순서대로 뽑는다(v1.7.7).

    SPINDL: G96/G97을 만날 때마다 "현재 모달"로 기억해 두고, 그 뒤에 나오는
    단독 S<숫자>에 그 모달을 접두어로 붙인다(예: "G97S800"). G50/G92 바로
    뒤의 S(주축 클램프, 결정 A)는 건너뛰고 모달도 갱신하지 않는다 — 그
    다음에 나오는 G96/G97이 새 모달이 된다. 아직 모달을 한 번도 못 만난
    상태에서 단독 S가 나오면(실제 샘플엔 없는 경우) 모달 없이 "S<숫자>"만
    쓴다.

    FEED: 모달 구분 없이 F<숫자> 전부."""
    mode = ''
    spindle = []
    for m in LATHE_SPINDLE_TOKEN_RE.finditer(code):
        if m.group(1):
            mode = 'G9' + m.group(1)
            continue
        if m.group(2):
            spindle.append((mode + 'S' if mode else 'S') + m.group(2))
    feed = ['F' + m.group(1) for m in LATHE_FEED_RE.finditer(code)]
    return spindle, feed


def _lathe_numeric_value(word):
    """SPINDL/FEED 표시 문구에서 정렬용 숫자 크기만 뽑는다
    ("G97S800" -> 800.0, "F.07" -> 0.07)."""
    m = re.search(r'([\d.]+)$', word)
    try:
        return float(m.group(1)) if m else 0.0
    except ValueError:
        return 0.0


def _lathe_value_range(words):
    """SPINDL/FEED 표시 문구 목록을 3.3 표기 규칙(v1.7.7 플랜)으로 합친다.

    숫자 크기 기준 오름차순으로 최솟값/최댓값을 고르고, 크기가 전부
    같으면(값이 하나뿐이거나 반복만 됐으면) 단일 표기, 그렇지 않으면
    "최소~최대"로 잇는다. 원문 표기(및 SPINDL의 모달 접두어)는 그대로
    보존한다 — 정규화하지 않는다(결정 B)."""
    if not words:
        return ''
    ordered = sorted(words, key=_lathe_numeric_value)
    lo, hi = ordered[0], ordered[-1]
    if _lathe_numeric_value(lo) == _lathe_numeric_value(hi):
        return lo
    return '%s~%s' % (lo, hi)


def _strip_lathe_tool_prefix(text):
    """주석 텍스트에서 "T01 - " 식 공구번호 접두어를 걷어낸다."""
    text = (text or '').strip()
    match = LATHE_DESC_PREFIX_RE.match(text)
    return match.group(1) if match else text


def parse_lathe_program(text, store=None):
    """선반 전용 툴리스트 파서(v1.6.5). 밀링 parse_program()의
    N#(#: Tool Change)/[SO ..]/M6 규약과는 완전히 다른, 선반 실제 프로그램
    양식(O1699.nc)에 맞춘 별도 파서다 — 서로 재사용하지 않는다.

    N<번호> 라인 바로 다음에 오는(빈 줄은 건너뛴) 통짜 괄호 주석 최대 두
    줄을 각각 홀더(1번째)/인서트(2번째)로 읽는다. 그 블록(다음 N 라인
    전까지) 안에서 옵셋이 살아있는 Tnnnn(뒤 두 자리 != '00', T0000 제외)을
    TOOL NO로 삼고, 그런 T워드가 없으면 옵셋 00짜리 T워드를 그대로 쓴다
    (v1.6.4 Tnn00 규약과 같은 우선순위). 같은 TOOL NO가 여러 N 블록에서
    쓰이면 한 행으로 합치고 REMARK에 N번호를 누적한다 — 옵셋이 다르면
    (T0101 vs T0111) 별도 행으로 남는다(승인된 규약).

    v1.7.2: 두 주석 줄 중 어느 쪽이든 "[SO nn]"이 있으면 SO 열로 뽑아내고
    (먼저 나오는 줄의 값을 쓴다), INSERT/홀더 표시 문구에서는 그 표기를
    걷어낸다(사용자 확정, 2026-09-06).

    v1.7.5: 신규 포스트는 홀더/인서트보다 앞에 옵셋 포함 공구번호만 든
    통짜 주석("( T0404 )")을 한 줄 더 찍는다(사용자 확정, 2026-09-07).
    아직 홀더/인서트를 하나도 못 모은 상태에서 이 꼴의 주석이 나오면
    건너뛰고, 그다음 두 통짜 주석을 홀더/인서트로 읽는다 — 예전 포스트
    (O1699.nc, 이 머리줄이 없음)는 그대로 동작한다. 블록 코드 안에 T워드가
    하나도 없을 때에 한해, 건너뛴 이 주석의 4자리 값을 TOOL NO 폴백으로
    쓴다(승인된 규약).

    v2.1.0: R/T/PITCH/KIND/DIR 열을 자동으로 채운다(lathe_insert_spec.resolve_fields).
    주석의 [R 0.8] [T 3.0] [P 1.5] 태그는 SO처럼 읽어 표시 문구에서 걷어내고,
    블록 코드의 G76/G32(피치 F)·G75·G74·G70~G73은 종류/피치 힌트가 된다.
    store(LatheSpecStore)가 있으면 사용자가 [수정] 창에서 넣어 둔 값을 반영한다.
    돌려주는 행은 LatheRow(dict)이고 .sources에 값의 출처가 들어 있다."""
    lines = text.splitlines()
    n_indices = [i for i, line in enumerate(lines) if LATHE_N_RE.match(line)]
    # v1.7.8: REMARK에 붙일 경보정(G41/G42) 표기 — N번호 -> "(G41)" 등.
    radius_comp = _radius_comp_by_n(lines, LATHE_N_RE)
    tools = {}
    order = []
    for pos, start in enumerate(n_indices):
        n_label = 'N' + LATHE_N_RE.match(lines[start]).group(1)
        end = n_indices[pos + 1] if pos + 1 < len(n_indices) else len(lines)
        block = lines[start + 1:end]

        comments = []
        comment_tool_no = ''
        for line in block:
            if not line.strip():
                continue
            comment_match = LATHE_FULL_COMMENT_LINE_RE.match(line)
            if comment_match is None:
                break
            raw_comment = comment_match.group(1).strip()
            if not comments and LATHE_TOOL_NO_COMMENT_RE.match(raw_comment):
                comment_tool_no = raw_comment.replace(' ', '').upper()
                continue
            comments.append(_strip_lathe_tool_prefix(raw_comment))
            if len(comments) >= 2:
                break
        so_value = ''
        tags = {}
        cleaned_comments = []
        for comment_text in comments:
            so_match = LATHE_SO_RE.search(comment_text)
            if so_match and not so_value:
                so_value = so_match.group(1)
            for tag_key, tag_value in lathe_insert_spec.find_tags(comment_text).items():
                tags.setdefault(tag_key, tag_value)
            cleaned_comments.append(
                lathe_insert_spec.strip_tags(LATHE_SO_RE.sub('', comment_text)))
        comments = cleaned_comments
        holder = comments[0] if len(comments) >= 1 else ''
        insert = comments[1] if len(comments) >= 2 else ''

        tool_no = ''
        fallback_tool_no = ''
        for line in block:
            code = code_without_comments(line)
            found = False
            for match in LATHE_ANY_T_RE.finditer(code):
                digits = match.group(1)
                if digits == '0000':
                    continue
                if digits[2:] != '00':
                    tool_no = 'T' + digits
                    found = True
                    break
                if not fallback_tool_no:
                    fallback_tool_no = 'T' + digits
            if found:
                break
        if not tool_no:
            tool_no = fallback_tool_no
        # v1.7.5: 블록 코드에 T워드가 전혀 없을 때만, 건너뛴 "( T0404 )"
        # 주석의 4자리 값을 TOOL NO로 쓴다(2자리 "( T04 )"는 옵셋을 알 수
        # 없어 폴백에서 제외 — 승인된 규약).
        if not tool_no and len(comment_tool_no) == 5:
            tool_no = comment_tool_no

        # v1.7.7: SPINDL/FEED는 블록 전체 코드(여러 줄에 걸친 G96/G97 모달
        # 추적이 필요하므로)를 한 번에 이어붙여 스캔한다.
        block_code_lines = [code_without_comments(line) for line in block]
        block_code = '\n'.join(block_code_lines)
        block_spindle, block_feed = _lathe_collect_spindle_feed(block_code)
        block_hints = lathe_insert_spec.program_hints(block_code_lines)

        key = tool_no or ('__N%d__' % start)
        entry = tools.setdefault(
            key, {
                'tool_no': tool_no, 'holder': '', 'insert': '', 'so': '',
                'remarks': [], 'spindle': [], 'feed': [], 'tags': {}, 'hints': {},
            }
        )
        if not entry['holder']:
            entry['holder'] = holder
        if not entry['insert']:
            entry['insert'] = insert
        if not entry['so']:
            entry['so'] = so_value
        for tag_key, tag_value in tags.items():
            entry['tags'].setdefault(tag_key, tag_value)
        entry['hints'] = lathe_insert_spec.merge_hints(entry['hints'], block_hints)
        entry['spindle'].extend(block_spindle)
        entry['feed'].extend(block_feed)
        if n_label not in entry['remarks']:
            entry['remarks'].append(n_label)
        if key not in order:
            order.append(key)

    def _row_for(key):
        entry = tools[key]
        values, sources = lathe_insert_spec.resolve_fields(
            entry['insert'], entry['holder'], entry['tags'], entry['hints'], store)
        row = LatheRow({
            'NO': entry['tool_no'],
            'INSERT': entry['insert'],
            'R': values['R'],
            'T': values['T'],
            'PITCH': values['PITCH'],
            'HOLDER': entry['holder'],
            'SO': entry['so'],
            'KIND': values['KIND'],
            'DIR': values['DIR'],
            'TIP': values['TIP'],
            'D': values['D'],
            'SPINDL': _lathe_value_range(entry['spindle']),
            'FEED': _lathe_value_range(entry['feed']),
            'REMARK': _format_remark(entry['remarks'], radius_comp),
        })
        row.sources = sources
        return row

    # v1.6.6: MCT 툴리스트(공구번호 순 + 빠진 번호는 빈 행)와 같은 모양으로
    # 정렬한다 — 지금까지는 N블록(공정) 등장 순서 그대로였다. TOOL NO의 앞
    # 두 자리가 공구번호, 뒤 두 자리가 옵셋(같은 공구번호 안에서는 옵셋
    # 오름차순, T0101/T0111처럼 옵셋이 다르면 여전히 별도 행 — 승인된 규약).
    # T워드를 못 찾은 항목(키가 '__N<줄번호>__')은 번호를 매길 수 없으므로
    # 정렬된 본문 뒤에 원래 순서 그대로 붙여 데이터가 사라지지 않게 한다.
    numbered = []
    unnumbered_keys = []
    for key in order:
        split = LATHE_TOOL_NO_SPLIT_RE.match(str(tools[key]['tool_no'] or '').strip().upper())
        if split:
            numbered.append((int(split.group(1)), int(split.group(2)), key))
        else:
            unnumbered_keys.append(key)

    rows = []
    if numbered:
        numbered.sort(key=lambda item: (item[0], item[1]))
        keys_by_tool_num = {}
        for tool_num, _offset, key in numbered:
            keys_by_tool_num.setdefault(tool_num, []).append(key)
        for tool_num in range(1, max(keys_by_tool_num) + 1):
            keys_for_num = keys_by_tool_num.get(tool_num)
            if not keys_for_num:
                rows.append({column_key: '' for column_key, _label in LATHE_COLUMNS})
                continue
            rows.extend(_row_for(key) for key in keys_for_num)
    rows.extend(_row_for(key) for key in unnumbered_keys)
    return rows


def lathe_tool_name_map_from_rows(rows):
    """3D 뷰어 공정 필터 라벨용 — 밀링은 NAME을, 선반은 INSERT를 공구
    이름으로 쓴다(요청: "필터 선에도 공구 이름 인서트로 넣을 것"). 뷰어가
    쓰는 키(T01처럼 옵셋 없는 2자리 공구번호, v1.6.4)에 맞춰 TOOL NO의
    앞 두 자리만 취한다."""
    mapping = {}
    for row in rows or []:
        no = str(row.get('NO', '')).strip().upper()
        insert = str(row.get('INSERT', '')).strip()
        match = re.fullmatch(r'T(\d{2})\d{2}', no)
        if match and insert:
            mapping.setdefault('T' + match.group(1), insert)
    return mapping


def is_lathe_machine(machine_type):
    """장비 이름으로 선반 여부를 판정한다.

    뷰어(nc_viewer_widget)에도 같은 판정이 있지만, 뷰어 의존성(PyQt/OpenGL)이
    없어도 툴 리스트 산출은 동작해야 하므로 여기서 따로 들고 있는다."""
    return LATHE_MACHINE_KEYWORD in str(machine_type or '')


def code_without_comments(line):
    """괄호 주석을 걷어낸 코드 부분만 돌려준다(선반 T 워드 판정용)."""
    return NC_COMMENT_RE.sub(' ', line or '')


# v1.7.8: REMARK 열에 "N1(G41)"처럼 경보정(G41/G42) 표기를 덧붙인다(사용자
# 확정, 2026-09-11). 밀링(N_RE, "N1(#1: Tool Change)")/선반(LATHE_N_RE,
# "N1" 단독 줄) REMARK 조립에 공용으로 쓰며, 밀링/선반 각자의 파서/정규식은
# 건드리지 않는다 — REMARK 문자열을 최종 조립하는 지점만 바꾼다.
# G41/G042처럼 앞자리 0이 있어도 잡되(뒤에 숫자나 '.'이 오면 G410/G41.1
# 같은 다른 코드이므로 제외) G40(보정 취소)은 잡지 않는다.
RADIUS_COMP_RE = re.compile(r'G0*4([12])(?![\d.])', re.I)
# 화면/PDF에서 굵게 그릴 부분을 되짚어 찾을 때 쓰는, REMARK 표시 문구
# 안의 "(G41)"/"(G42)"/"(G41/G42)" 패턴.
RADIUS_COMP_DISPLAY_RE = re.compile(
    r'\(G4[12](?:/G4[12])*\)|\(M[23]00(?:H\d+(?:≠H\d+)?)?\)'
    r'|(?<![A-Za-z\d])M[23]00(?:H\d+(?:≠H\d+)?)?(?!\d)')
# v2.3.7: M300/M200(H번호) 표기 — "(M300H1)". 공정의 G43 H(없으면 M6 T)와 다르면
# "(M300H2≠H1)" 로 적고 화면/PDF에서 빨간 글씨로 그린다.
M_PROBE_RE = re.compile(r'(?<![A-Z])M0*([23]00)(?![\d.])\s*(?:H\s*0*(\d+)(?![\d.]))?', re.I)
RADIUS_COMP_MISMATCH_RE = re.compile(r'\(?M[23]00H\d+≠H\d+\)?')
# M98 P<n>로 부르는 서브프로그램(O<n> 헤더 ~ M99 또는 다음 O헤더) 안의
# G41/G42도 호출한 N에 포함한다(결정 D) — 뷰어의 상태 추적형
# _expand_subprograms()(nc_viewer_widget.py)는 재사용하지 않는다. 공구
# 리스트는 뷰어 import가 실패해도(폴백 화면) 동작해야 하므로, 여기서는
# "이 호출 사슬에 G41/G42가 있는가"만 보는 훨씬 단순한 헬퍼를 따로 둔다.
SUBPROGRAM_O_HEADER_RE = re.compile(r'^\s*O\s*0*(\d+)\b', re.I)
SUBPROGRAM_CALL_RE = re.compile(r'M98\s*P\s*0*(\d+)', re.I)
SUBPROGRAM_RETURN_RE = re.compile(r'M0?99\b', re.I)


def _subprogram_bodies(lines):
    """O<번호> -> (본문 시작 줄, 끝 줄) 매핑. 본문은 O헤더 다음 줄부터
    그 안의 첫 M99 줄까지(없으면 다음 O헤더 전까지)."""
    headers = []
    for i, line in enumerate(lines):
        match = SUBPROGRAM_O_HEADER_RE.match(line)
        if match:
            headers.append((i, int(match.group(1))))
    bodies = {}
    for index, (start, num) in enumerate(headers):
        next_start = headers[index + 1][0] if index + 1 < len(headers) else len(lines)
        end = next_start
        for j in range(start + 1, next_start):
            if SUBPROGRAM_RETURN_RE.search(code_without_comments(lines[j])):
                end = j + 1
                break
        bodies.setdefault(num, (start + 1, end))
    return bodies


def _collect_radius_comp_codes(code_text):
    """코드부(주석 제외) 문자열에서 G41/G42를 등장 순서대로 뽑는다."""
    return ['G4' + match.group(1) for match in RADIUS_COMP_RE.finditer(code_text)]


def _radius_comp_codes_for_block(block_lines, bodies, lines, visited):
    """블록(코드부) + 그 안에서 M98로 부르는 서브프로그램 본문(재귀, 순환
    호출 방어)까지 훑어 G41/G42 목록을 등장 순서대로 돌려준다."""
    code_text = '\n'.join(code_without_comments(line) for line in block_lines)
    codes = _collect_radius_comp_codes(code_text)
    for match in SUBPROGRAM_CALL_RE.finditer(code_text):
        num = int(match.group(1))
        if num in visited:
            continue
        visited.add(num)
        body_range = bodies.get(num)
        if not body_range:
            continue
        start, end = body_range
        codes.extend(_radius_comp_codes_for_block(lines[start:end], bodies, lines, visited))
    return codes


def _format_comp_suffix(codes):
    """G41/G42 목록을 "(G41)" / "(G41/G42)" 표시 문구로 합친다(등장 순서
    유지, 중복 제거) — 없으면 빈 문자열."""
    if not codes:
        return ''
    ordered = []
    for code in codes:
        if code not in ordered:
            ordered.append(code)
    return '(' + '/'.join(ordered) + ')'


def _probe_suffix(block_lines):
    """v2.3.7: 공정(N 블록) 안 M300/M200 → "(M300H1)(M200)" 표기. H가 있고 같은
    공정의 G43 H(없으면 M6 T 번호)와 다르면 "(M300H2≠H1)"."""
    g43_ref = t_ref = None
    found = []
    for line in block_lines:
        code = code_without_comments(line)
        hm = MILL_G43_RE.search(code) and MILL_H_WORD_RE.search(code)
        if hm and g43_ref is None:
            g43_ref = int(hm.group(1))
        tm = M6_RE.match(line)
        if tm and t_ref is None:
            t_ref = int(tm.group(1))
        for m in M_PROBE_RE.finditer(code):
            found.append((m.group(1), int(m.group(2)) if m.group(2) else None))
    ref = g43_ref if g43_ref is not None else t_ref
    out = []
    for code_no, h in found:
        if h is None:
            text = '(M%s)' % code_no
        elif ref is not None and h != ref:
            text = '(M%sH%d≠H%d)' % (code_no, h, ref)
        else:
            text = '(M%sH%d)' % (code_no, h)
        if text not in out:
            out.append(text)
    return ''.join(out)


def _radius_comp_by_n(lines, n_re):
    """N번호(예: "N8") -> 경보정 표시 문구("(G41)" 등, 없으면 "") 매핑.
    블록 범위는 n_re가 매치하는 줄부터 다음 매치 줄 전까지(밀링/선반 각자의
    N 헤더 규약 그대로 재사용, 지침 §0-2 — 새 정규식으로 다시 정의하지
    않는다)."""
    bodies = _subprogram_bodies(lines)
    positions = []
    for i, line in enumerate(lines):
        match = n_re.match(line)
        if match:
            positions.append((i, 'N' + match.group(1)))
    result = {}
    for index, (start, label) in enumerate(positions):
        end = positions[index + 1][0] if index + 1 < len(positions) else len(lines)
        codes = _radius_comp_codes_for_block(lines[start + 1:end], bodies, lines, set())
        result[label] = _format_comp_suffix(codes) + _probe_suffix(lines[start + 1:end])
    return result


PROBE_TOKEN_RE = re.compile(r'\(M[23]00(?:H\d+(?:≠H\d+)?)?\)')


def _format_remark(labels, comp_map):
    """REMARK 표시 문구를 만든다 — "N8(G41), N9, N10" 형태(v1.7.8).
    v2.5.9: M300/M200 표기는 같은 줄 안에 이어 적는다(사용자 확정, 2줄 표기 폐지).
      - 모든 N이 같은 코드를 쓰면 코드를 앞에 한 번: "M300 N1, N2, N3"
      - 안 쓰는 N이 섞이면 안 쓰는 N을 먼저 적고 "코드:" 뒤로 쓰는 N을 묶는다:
        "N1, M300:N2, N3" / H가 있으면 "N1, M300H1:N2, N3"
      - 코드가 둘이면 같은 N 묶음끼리 "·"로 잇고, 묶음이 다르면 " · "로 나눈다.
    comp_map에 없는 라벨은 접미어 없이 그대로 둔다."""
    heads = {}
    tokens_of = {}
    for label in labels:
        suffix = comp_map.get(label, '')
        tokens_of[label] = [t[1:-1] for t in PROBE_TOKEN_RE.findall(suffix)]
        heads[label] = label + PROBE_TOKEN_RE.sub('', suffix)
    plain = [heads[label] for label in labels if not tokens_of[label]]
    owners_of = {}
    for label in labels:
        for token in tokens_of[label]:
            owners = owners_of.setdefault(token, [])
            if label not in owners:
                owners.append(label)
    if not owners_of:
        return ', '.join(plain)
    groups = {}
    for token, owners in owners_of.items():
        groups.setdefault(tuple(owners), []).append(token)
    probe_labels = [label for label in labels if tokens_of[label]]
    if not plain and len(groups) == 1:
        (owners, codes), = groups.items()
        return '%s %s' % ('·'.join(codes), ', '.join(heads[label] for label in owners))
    parts = ['%s:%s' % ('·'.join(codes), ', '.join(heads[label] for label in owners))
             for owners, codes in groups.items()]
    return ', '.join(plain + [' · '.join(parts)]) if plain else ' · '.join(parts)


def _measure_remark_width(text, regular_metrics, bold_metrics):
    """REMARK 텍스트 폭을 잰다 — "(G41)" 표기 부분은 굵은 글꼴 폭으로,
    나머지는 보통 글꼴 폭으로 재서 합산한다(v1.7.8, 선반 표 동적 열 폭이
    굵은 글씨 때문에 셀을 잘라먹지 않도록)."""
    if '\n' in text:
        return max(_measure_remark_width(part, regular_metrics, bold_metrics)
                   for part in text.split('\n'))
    total = 0
    pos = 0
    for match in RADIUS_COMP_DISPLAY_RE.finditer(text):
        if match.start() > pos:
            total += regular_metrics.horizontalAdvance(text[pos:match.start()])
        total += bold_metrics.horizontalAdvance(match.group(0))
        pos = match.end()
    if pos < len(text):
        total += regular_metrics.horizontalAdvance(text[pos:])
    return total


M00_STOP_RE = re.compile(r'M0?0(?!\d)', re.I)
M01_STOP_RE = re.compile(r'M0?1(?!\d)', re.I)
MAX_PLAYBACK_SPEED = 5000
# v2.3.3: 파일 변경 알림 뒤 다시 읽기 전에 기다리는 시간(ms). 편집기·CAM은 파일을
# 여러 번 나눠 쓰므로 마지막 쓰기가 끝날 때까지 기다린다.
FILE_CHANGE_SETTLE_MS = 500
# v1.7.3: 프로그램 입력창 Ctrl+휠 확대/축소 폰트 크기 저장 범위(포인트).
PROGRAM_FONT_MIN_PT = 6
PROGRAM_FONT_MAX_PT = 48
PROGRAM_FONT_DEFAULT_PT = 10
# 키 뒤 숫자만 추출(값이 없으면 매칭 안 됨). 긴 키를 앞에 둬서 FL이 F로 잘못 잡히지 않게 함
KV_RE   = re.compile(r'\b(LCF|SPINDL|FEED|FL|GL|DC|RE|SIG|PL|F)\s+(-?\d+(?:\.\d+)?)', re.I)
COMMENT_RE = re.compile(r'\(([^()]*)\)', re.S)
PROGRAM_NO_RE = re.compile(r'^\s*(O\d+)\b', re.I | re.M)
# v1.7.3: 화면 좌상단 "운용 중인 프로그램 번호" 표시 전용 — `%` 아래 첫
# `Onnnn` 줄의 O번호(+있으면 같은 줄 괄호 주석)를 그대로 쓴다. 헤더 주석의
# `PROGRAM:` 값을 O번호보다 우선하는 parse_program_metadata()의 'program'
# 키(위 PROGRAM_NO_RE가 그 폴백)와는 표기 목적이 달라 재사용하지 않는다.
PROGRAM_HEADER_RE = re.compile(r'^\s*(O\d+)\s*(?:\(([^)\r\n]*)\))?', re.I | re.M)
OPERATION_FROM_PROGRAM_RE = re.compile(
    r'(?<![A-Z0-9])(OP(?:ERATION)?\s*[-_ ]?\d+[A-Z]?)(?=$|[^A-Z0-9])', re.I,
)

METADATA_ALIASES = {
    'part_no': {'PARTNO', 'PARTNUMBER', 'PART'},
    'operation': {'OPERATION', 'OPERATIONNO', 'OPER', 'OP'},
    'program': {'PROGRAM', 'PROGRAMNO', 'PGM', 'PGMNO'},
    'runtime': {'RUNTIME', 'COMPLETETIME', 'CYCLETIME', 'MACHININGTIME', 'TOTALTIME'},
    'date': {'DATE', 'PROGRAMDATE', 'CREATEDATE', 'CREATIONDATE'},
}

# (내부키, 표시라벨) — 엑셀 A~P 순서와 동일
COLUMNS = [
    ('NO', 'NO'), ('TYPE', 'TYPE'), ('NAME', 'NAME'), ('D', 'D'),
    ('FL', 'FL'), ('LCF', 'LCF'), ('F', 'F'), ('R', 'R'),
    ('SIG', 'SIG'), ('PL', 'PL'), ('SO', 'SO'), ('GL', 'GL'),
    ('HOLDER', '홀더'), ('SPINDL', 'SPINDL'), ('FEED', 'FEED'), ('REMARK', 'REMARK'),
]
# v1.5.9: 표기 셀(칸) 크기를 요청대로 기존 값의 1.6배로 키움.
_COL_WIDTH_BASE = {
    'NO': 72, 'TYPE': 128, 'NAME': 152, 'D': 72, 'FL': 72, 'LCF': 80, 'F': 56,
    'R': 72, 'SIG': 72, 'PL': 88, 'SO': 72, 'GL': 80, 'HOLDER': 192,
    'SPINDL': 96, 'FEED': 88, 'REMARK': 176,
}
# v1.6.0: 복사용 표 셀 좌우에 글자가 가려지지 않도록 폰트 한글자 폭의
# 절반(표 폰트 14pt 기준 근사치) 만큼 양쪽 여백을 추가한다. 여백은
# QTableWidget::item의 padding으로 그리므로, 실제 글자가 그려지는 폭이
# 줄어들지 않도록 칸 너비 자체도 그만큼 넓힌다.
# v1.6.2: 공구 리스트(복사용 표기) 폰트 크기와 셀 폭을 요청대로 15% 줄인다
# — 패딩도 같은 비율로 줄여 전체 칸 폭이 정확히 15% 작아지게 한다.
COPY_TABLE_SCALE = 0.85
TABLE_FONT_PT = 14 * COPY_TABLE_SCALE
TABLE_CELL_PADDING_PX = round(8 * COPY_TABLE_SCALE)
COL_WIDTH = {
    key: round(width * COPY_TABLE_SCALE) + TABLE_CELL_PADDING_PX * 2
    for key, width in _COL_WIDTH_BASE.items()
}
_COL_WIDTH_TOTAL = sum(COL_WIDTH.values())

# v1.6.5: 선반 전용 4열(TOOL NO/INSERT/홀더/REMARK) 표 칸 폭 — TOOL NO는
# 좁고, INSERT/홀더/REMARK는 실제 문구가 길어(예: "CNMG 120408 | R-0.8")
# 여유를 넉넉히 둔다. 같은 스케일/패딩 규칙을 적용해 밀링 표와 크기 감이
# 어긋나지 않게 한다.
# v1.7.7: SPINDL은 모달 접두어(예 "G96S40~G97S800")까지 붙어 SO보다
# 길어질 수 있어 FEED보다도 조금 더 넓게 잡는다.
# v2.1.0: R/T/PITCH/KIND/DIR 열 추가(짧은 값이라 좁게).
_LATHE_COL_WIDTH_BASE = {
    'NO': 88, 'INSERT': 220, 'R': 52, 'T': 52, 'PITCH': 68, 'HOLDER': 220, 'SO': 64,
    'KIND': 96, 'DIR': 56, 'TIP': 60, 'D': 56, 'SPINDL': 128, 'FEED': 104, 'REMARK': 140,
}
LATHE_COL_WIDTH = {
    key: round(width * COPY_TABLE_SCALE) + TABLE_CELL_PADDING_PX * 2
    for key, width in _LATHE_COL_WIDTH_BASE.items()
}
_LATHE_COL_WIDTH_TOTAL = sum(LATHE_COL_WIDTH.values())

# v1.6.3: 공구 리스트 표가 패널 폭보다 넓어져 가로 스크롤바가 생기지 않도록,
# 위 COL_WIDTH/TABLE_FONT_PT를 "기준값"으로 두고 실제 표시 폭에 맞춰 폰트와
# 셀 폭을 함께 가변으로 줄인다(App._relayout_tool_table). 너무 작아져
# 읽기 힘들어지는 것만 막는 하한.
TOOL_TABLE_MIN_SCALE = 0.45

# v1.7.2: 산출 모드 콤보('밀링'/'선반')의 보이는 창에서 글자가 화살표에
# 가려 잘려 보인다는 리포트 — 다크/라이트 공용 QSS가 QComboBox 테두리를
# 그려 네이티브 여백 계산이 어긋난 것으로 보인다. 항목 문구의 실측 폭에
# 이 여유(화살표 버튼 + 테두리 + 좌우 패딩)를 더해 최소 폭으로 못박는다.
TOOL_MODE_COMBO_EXTRA_PX = 46

# TOOL_LIST_PG.xlsx의 A:P 열 폭 비율
# v2.5.5: REMARK 88→130(프로브 2줄 표기 자리), NAME 150→135, 홀더 140→113 — 합계 동일.
PDF_COLUMN_WEIGHTS = [48, 100, 135, 40, 40, 40, 40, 40, 40, 40, 40, 60, 113, 70, 70, 130]
PDF_ROWS_PER_PAGE = 28
PDF_INFO_BLUE = colors.HexColor('#BDDDEE')
PDF_HEADER_GRAY = colors.HexColor('#BFBFBF')
PDF_ALT_GRAY = colors.HexColor('#D9D9D9')
PDF_FONT_BLUE = colors.HexColor('#002F60')
PDF_ALERT_RED = colors.HexColor('#D00000')
PDF_GRID_GRAY = colors.HexColor('#9A9A9A')
PDF_FONT_REGULAR = 'NCMalgun'
PDF_FONT_BOLD = 'NCMalgunBold'
PDF_METADATA_FIELDS = [
    (0, 'PART NO', 'part_no'), (3, 'OPERATION', 'operation'),
    (7, 'PROGRAM', 'program'), (11, 'RUN TIME', 'runtime'), (13, 'DATE', 'date'),
]


def normalize_metadata_key(value):
    return re.sub(r'[^A-Z0-9]', '', value.upper())


def parse_program_metadata(text):
    """NC 헤더 주석에서 PDF 정보행에 들어갈 값을 추출한다."""
    metadata = {key: '' for key in METADATA_ALIASES}
    for comment in COMMENT_RE.findall(text or ''):
        match = re.match(r'^\s*([^:=]+?)\s*[:=]\s*(.*?)\s*$', comment, re.S)
        if not match:
            continue
        source_key = normalize_metadata_key(match.group(1))
        value = ' '.join(match.group(2).split())
        if not value:
            continue
        for target, aliases in METADATA_ALIASES.items():
            if source_key in aliases and not metadata[target]:
                metadata[target] = value
                break

    program_match = PROGRAM_NO_RE.search(text or '')
    if not metadata['program'] and program_match:
        metadata['program'] = program_match.group(1).upper()
    program = metadata['program']
    operation_match = OPERATION_FROM_PROGRAM_RE.search(program)
    if operation_match and not metadata['operation']:
        operation = normalize_metadata_key(operation_match.group(1))
        metadata['operation'] = operation.replace('OPERATION', 'OP')
    if operation_match and not metadata['part_no']:
        remainder = program[:operation_match.start()] + program[operation_match.end():]
        metadata['part_no'] = remainder.strip(' _-/')
    return metadata


def program_header_text(text):
    """v1.7.3: 화면 좌상단에 표시할 문구 — `%` 아래 첫 `Onnnn` 줄을
    `Onnnn(내용)` 형태로 돌려준다. 주석이 없거나 공백뿐이면 괄호를 생략해
    `Onnnn`만 돌려준다. 해당 줄이 없으면 빈 문자열."""
    match = PROGRAM_HEADER_RE.search((text or '')[:2000])
    if not match:
        return ''
    program_no = match.group(1).upper()
    comment = (match.group(2) or '').strip()
    return '%s(%s)' % (program_no, comment) if comment else program_no


def register_pdf_fonts():
    registered = set(pdfmetrics.getRegisteredFontNames())
    if PDF_FONT_REGULAR in registered and PDF_FONT_BOLD in registered:
        return PDF_FONT_REGULAR, PDF_FONT_BOLD
    font_dir = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts'
    regular_path = font_dir / 'malgun.ttf'
    bold_path = font_dir / 'malgunbd.ttf'
    if regular_path.exists() and bold_path.exists():
        pdfmetrics.registerFont(TTFont(PDF_FONT_REGULAR, str(regular_path)))
        pdfmetrics.registerFont(TTFont(PDF_FONT_BOLD, str(bold_path)))
        return PDF_FONT_REGULAR, PDF_FONT_BOLD
    fallback = 'HYSMyeongJo-Medium'
    if fallback not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(UnicodeCIDFont(fallback))
    return fallback, fallback


def normalized_pdf_metadata(metadata):
    values = {key: str((metadata or {}).get(key, '')).strip() for key in METADATA_ALIASES}
    if not values['date']:
        values['date'] = date.today().isoformat()
    return values


def make_pdf_metadata_row(metadata, font_name):
    style = ParagraphStyle(
        'PdfInfo', fontName=font_name, fontSize=7.5, leading=9,
        textColor=colors.black, leftIndent=0, rightIndent=0,
    )
    row = [''] * len(COLUMNS)
    for column, label, key in PDF_METADATA_FIELDS:
        value = escape(str(metadata.get(key, '')))
        row[column] = Paragraph('%s : %s' % (label, value), style)
    return row


def pdf_column_widths(available_width):
    total = float(sum(PDF_COLUMN_WEIGHTS))
    return [available_width * weight / total for weight in PDF_COLUMN_WEIGHTS]


def _fit_remark_line(line, max_width, bold_font, size, min_size=4.2):
    """v2.5.8: PDF REMARK 한 줄이 셀 폭(max_width, pt)을 넘으면 글자를 줄이고,
    최소 크기에서도 넘으면 "M300H3: N3, N7, N12"의 N 나열을 "N3 외2"로
    줄인다 — 줄바꿈으로 다음 줄과 겹치는 것을 막는다. (줄, 글자 크기) 반환."""
    def width(text, pt):
        return pdfmetrics.stringWidth(text, bold_font, pt)

    if not max_width or width(line, size) <= max_width:
        return line, size
    fitted = max_width / width(line, size) * size
    if fitted >= min_size:
        return line, fitted
    items = []
    for item in line.split(' · '):
        match = re.search(r'(M[23]00[^:\s]*):(.*)$', item)
        names = match.group(2).split(', ') if match else []
        if len(names) > 1:
            item = '%s%s:%s 외%d' % (item[:match.start()], match.group(1), names[0], len(names) - 1)
        items.append(item)
    short = ' · '.join(items)
    return short, max(min_size, min(size, max_width / width(short, size) * size))


def _pdf_remark_cell(text, regular_font, bold_font, max_width=None):
    """REMARK 셀에 경보정 표기("(G41)" 등)가 있으면 그 부분만 굵게 그리는
    Paragraph로 바꾼다(v1.7.8) — PDF 본문은 이미 전체가 굵은 글꼴이라
    "(G41)"만으로는 구분되지 않으므로, N번호는 보통 글꼴로 되돌리고
    "(G41)"만 굵은 글꼴을 유지한다. 표기가 없으면 지금처럼 평문 문자열
    그대로(None 포함) 돌려줘 회귀가 없다."""
    if not text or not RADIUS_COMP_DISPLAY_RE.search(text):
        return text
    two_line = '\n' in text
    # v2.5.5: 2줄(N번호 / 프로브)이면 15.5pt 행에 들어가게 글자·줄간격을 줄인다.
    size, leading = (6.0, 6.6) if two_line else (6.5, 8)
    style = ParagraphStyle(
        'PdfRemarkComp', fontName=regular_font, fontSize=size, leading=leading,
        textColor=PDF_FONT_BLUE, leftIndent=0, rightIndent=0,
    )
    lines = []
    for index, line in enumerate(text.split('\n')):
        line_size = size - 0.6 if (two_line and index == 1) else size
        line, line_size = _fit_remark_line(line, max_width, bold_font, line_size)
        pos = 0
        chunks = []
        for match in RADIUS_COMP_DISPLAY_RE.finditer(line):
            chunks.append(escape(line[pos:match.start()]))
            color = ' color="#d00000"' if RADIUS_COMP_MISMATCH_RE.fullmatch(match.group(0)) else ''
            chunks.append('<font face="%s"%s>%s</font>' % (bold_font, color, escape(match.group(0))))
            pos = match.end()
        chunks.append(escape(line[pos:]))
        body = ''.join(chunks)
        if abs(line_size - size) > 0.05:
            body = '<font size="%.1f">%s</font>' % (line_size, body)
        lines.append(body)
    return Paragraph('<br/>'.join(lines), style)


def _pdf_row_cells(row, columns, regular_font, bold_font, remark_width=None):
    cells = []
    for key, _label in columns:
        value = row.get(key)
        if key == 'REMARK':
            value = _pdf_remark_cell(value, regular_font, bold_font, remark_width)
        cells.append(value)
    return cells


def make_pdf_table(rows, metadata, available_width, fonts):
    regular_font, bold_font = fonts
    page_rows = list(rows)
    blank_row = {key: None for key, _label in COLUMNS}
    while len(page_rows) < PDF_ROWS_PER_PAGE:
        page_rows.append(blank_row)
    data = [make_pdf_metadata_row(metadata, regular_font)]
    data.append([label for _key, label in COLUMNS])
    remark_width = pdf_column_widths(available_width)[-1] - 5.0   # 셀 좌우 여백 2.5×2
    data.extend([_pdf_row_cells(row, COLUMNS, regular_font, bold_font, remark_width)
                 for row in page_rows])
    # v2.2.6: 공구명 SO와 주석 SO가 다른 행은 SO 칸 글자를 붉은색으로 강조한다(데이터 행은 표의 3번째 줄부터).
    so_col = [key for key, _label in COLUMNS].index('SO')
    alerts = [(so_col, 2 + i) for i, row in enumerate(page_rows) if row.get('_SO_ALERT')]
    # v2.3.2: S값(SPINDL)·T↔H(NO) 불일치 칸도 붉은색
    keys = [key for key, _label in COLUMNS]
    for check_key in ('SPINDL', 'NO', 'D'):
        col = keys.index(check_key)
        alerts.extend((col, 2 + i) for i, row in enumerate(page_rows) if row.get('_%s_ALERT' % check_key))
    table = style_pdf_table(data, available_width, regular_font, bold_font, alerts)
    # v2.5.5: REMARK이 2줄인 행은 위·아래 여백을 줄여 15.5pt 행 안에 넣는다.
    remark_col = keys.index('REMARK')
    tight = [('TOPPADDING', (remark_col, 2 + i), (remark_col, 2 + i), 0.3)
             for i, row in enumerate(page_rows) if '\n' in str(row.get('REMARK') or '')]
    tight += [('BOTTOMPADDING', (remark_col, 2 + i), (remark_col, 2 + i), 0.3)
              for i, row in enumerate(page_rows) if '\n' in str(row.get('REMARK') or '')]
    if tight:
        table.setStyle(TableStyle(tight))
    return table


def style_pdf_table(data, available_width, regular_font, bold_font, so_alerts=()):
    heights = [16, 20] + [15.5] * PDF_ROWS_PER_PAGE
    table = Table(data, colWidths=pdf_column_widths(available_width), rowHeights=heights)
    commands = base_pdf_table_style(regular_font, bold_font)
    commands.extend(pdf_table_spans())
    commands.extend(pdf_table_row_backgrounds())
    for col, table_row in so_alerts:
        commands.append(('TEXTCOLOR', (col, table_row), (col, table_row), PDF_ALERT_RED))
    table.setStyle(TableStyle(commands))
    return table


def base_pdf_table_style(regular_font, bold_font):
    return [
        ('GRID', (0, 0), (-1, -1), 0.35, PDF_GRID_GRAY),
        ('BACKGROUND', (0, 0), (-1, 0), PDF_INFO_BLUE),
        ('BACKGROUND', (0, 1), (-1, 1), PDF_HEADER_GRAY),
        ('FONTNAME', (0, 0), (-1, 0), regular_font),
        ('FONTNAME', (0, 1), (-1, -1), bold_font),
        ('TEXTCOLOR', (0, 1), (-1, -1), PDF_FONT_BLUE),
        ('FONTSIZE', (0, 1), (-1, 1), 7.2),
        ('FONTSIZE', (0, 2), (-1, -1), 6.5),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN', (0, 1), (-1, -1), 'CENTER'),
        ('ALIGN', (0, 0), (-1, 0), 'LEFT'),
        ('ALIGN', (0, 1), (2, -1), 'LEFT'),
        ('ALIGN', (12, 2), (12, -1), 'LEFT'),
        ('ALIGN', (15, 2), (15, -1), 'LEFT'),
        ('LEFTPADDING', (0, 0), (-1, -1), 2.5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2.5),
        ('TOPPADDING', (0, 0), (-1, -1), 1.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1.5),
    ]


def pdf_table_spans():
    return [
        ('SPAN', (0, 0), (2, 0)),
        ('SPAN', (3, 0), (6, 0)),
        ('SPAN', (7, 0), (10, 0)),
        ('SPAN', (11, 0), (12, 0)),
        ('SPAN', (13, 0), (15, 0)),
    ]


def pdf_table_row_backgrounds():
    commands = []
    for table_row in range(3, PDF_ROWS_PER_PAGE + 2, 2):
        commands.append(('BACKGROUND', (0, table_row), (-1, table_row), PDF_ALT_GRAY))
    return commands


def export_tool_list_pdf(path, rows, metadata):
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fonts = register_pdf_fonts()
    document = make_pdf_document(output_path)
    metadata = normalized_pdf_metadata(metadata)
    document.build(make_pdf_story(rows, metadata, document.width, fonts))
    return output_path


def make_pdf_document(output_path):
    return SimpleDocTemplate(
        str(output_path), pagesize=landscape(A4),
        leftMargin=18 * mm, rightMargin=18 * mm,
        topMargin=19 * mm, bottomMargin=19 * mm,
    )


def make_pdf_story(rows, metadata, available_width, fonts):
    source_rows = list(rows)
    chunks = [source_rows[index:index + PDF_ROWS_PER_PAGE]
              for index in range(0, len(source_rows), PDF_ROWS_PER_PAGE)]
    if not chunks:
        chunks = [[]]
    story = []
    for index, chunk in enumerate(chunks):
        story.append(make_pdf_table(chunk, metadata, available_width, fonts))
        if index < len(chunks) - 1:
            story.append(PageBreak())
    return story


# ---------- 선반 전용 PDF(v1.6.5) ----------
# 밀링 PDF(16열, [SO]/[HOLDER] 등 고정 병합 칸)와 선반(7열: TOOL NO/INSERT/
# 홀더/SO/SPINDL/FEED/REMARK, v1.7.7)은 열 구성 자체가 다르므로 표/스타일을
# 따로 만든다. 문서 골격(register_pdf_fonts/make_pdf_document/
# PDF_ROWS_PER_PAGE 등)은 그대로 재사용한다.
# v1.6.6: NO는 "T0101"처럼 항상 짧고 REMARK도 "N1, N5"처럼 짧은 편인 반면
# INSERT/홀더 문구는 길어(예: "T10-D4 X R0.3 FILLET EN MILL, ANGLE / D-4.")
# 화면 표와 마찬가지로 말줄임이 나던 문제 — 두 열의 비중을 넓힌다.
# v1.7.2: SO(옵셋 번호 한두 자리, 예 "40")도 NO/REMARK처럼 짧으므로 좁게 둔다.
# v1.7.7: SPINDL/FEED 2열 추가. SPINDL은 모달 접두어(예 "G96S40~G97S800")가
# 붙어 SO보다 길어질 수 있어 FEED보다 조금 더 넓게 잡는다.
# v2.1.0: R/T/PITCH/KIND/DIR 5열 추가 — INSERT/홀더 비중을 줄여 한 페이지에 맞춘다.
# v2.2.0: TIP/D 2열 추가. 순서는 LATHE_COLUMNS와 같다
# (NO/INSERT/R/T/PITCH/HOLDER/SO/KIND/DIR/TIP/D/SPINDL/FEED/REMARK).
# v2.5.8: REMARK 74→130(M300/M200 2줄에 측정한 N번호가 붙어 길어짐), INSERT/홀더 합계 56 감소 — 합계 동일.
LATHE_PDF_COLUMN_WEIGHTS = [46, 148, 30, 30, 38, 146, 32, 60, 30, 32, 32, 80, 66, 130]


def lathe_pdf_column_widths(available_width):
    total = float(sum(LATHE_PDF_COLUMN_WEIGHTS))
    return [available_width * weight / total for weight in LATHE_PDF_COLUMN_WEIGHTS]


def make_lathe_pdf_info_row(metadata, font_name):
    style = ParagraphStyle(
        'LathePdfInfo', fontName=font_name, fontSize=7.5, leading=9,
        textColor=colors.black, leftIndent=0, rightIndent=0,
    )
    parts = []
    for _column, label, key in PDF_METADATA_FIELDS:
        value = str(metadata.get(key, '')).strip()
        if value:
            parts.append('%s : %s' % (label, escape(value)))
    # v1.7.2: 4칸으로 하드코딩돼 있던 것을 LATHE_COLUMNS 열 개수만큼
    # 만들도록 고쳤다 — SO 열 추가로 5칸이 됐을 때도 안 깨지게.
    return [Paragraph('   |   '.join(parts), style)] + [''] * (len(LATHE_COLUMNS) - 1)


def make_lathe_pdf_table(rows, metadata, available_width, fonts):
    regular_font, bold_font = fonts
    page_rows = list(rows)
    blank_row = {key: None for key, _label in LATHE_COLUMNS}
    while len(page_rows) < PDF_ROWS_PER_PAGE:
        page_rows.append(blank_row)
    data = [make_lathe_pdf_info_row(metadata, regular_font)]
    data.append([label for _key, label in LATHE_COLUMNS])
    remark_width = lathe_pdf_column_widths(available_width)[-1] - 5.0
    data.extend([_pdf_row_cells(row, LATHE_COLUMNS, regular_font, bold_font, remark_width)
                 for row in page_rows])
    return style_lathe_pdf_table(data, available_width, regular_font, bold_font)


def style_lathe_pdf_table(data, available_width, regular_font, bold_font):
    heights = [16, 20] + [15.5] * PDF_ROWS_PER_PAGE
    table = Table(data, colWidths=lathe_pdf_column_widths(available_width), rowHeights=heights)
    commands = base_pdf_table_style(regular_font, bold_font)
    commands.append(('SPAN', (0, 0), (-1, 0)))
    commands.extend(pdf_table_row_backgrounds())
    # INSERT/홀더/REMARK는 문구가 길어 왼쪽 정렬한다(TOOL NO만 가운데 유지).
    commands.append(('ALIGN', (1, 2), (-1, -1), 'LEFT'))
    # v1.7.2: SO(옵셋 "40")는 짧은 숫자라 TOOL NO와 같이 가운데 정렬한다
    # (뒤에 추가해 위 LEFT 지정을 이 열에서만 덮어쓴다). v1.7.7: SPINDL/FEED도
    # 코드 형태의 짧은 값이라 같은 이유로 가운데 정렬에 포함한다.
    column_keys = [key for key, _label in LATHE_COLUMNS]
    for centered_key in ('R', 'T', 'PITCH', 'SO', 'KIND', 'DIR', 'TIP', 'D', 'SPINDL', 'FEED'):
        col_index = column_keys.index(centered_key)
        commands.append(('ALIGN', (col_index, 2), (col_index, -1), 'CENTER'))
    table.setStyle(TableStyle(commands))
    return table


def make_lathe_pdf_story(rows, metadata, available_width, fonts):
    source_rows = list(rows)
    chunks = [source_rows[index:index + PDF_ROWS_PER_PAGE]
              for index in range(0, len(source_rows), PDF_ROWS_PER_PAGE)]
    if not chunks:
        chunks = [[]]
    story = []
    for index, chunk in enumerate(chunks):
        story.append(make_lathe_pdf_table(chunk, metadata, available_width, fonts))
        if index < len(chunks) - 1:
            story.append(PageBreak())
    return story


def export_lathe_tool_list_pdf(path, rows, metadata):
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fonts = register_pdf_fonts()
    document = make_pdf_document(output_path)
    metadata = normalized_pdf_metadata(metadata)
    document.build(make_lathe_pdf_story(rows, metadata, document.width, fonts))
    return output_path


def default_pdf_filename(metadata):
    parts = [metadata.get(key) for key in ('part_no', 'operation', 'program')]
    stem = '_'.join(str(value).strip() for value in parts if value)
    stem = re.sub(r'[^\w.-]+', '_', stem).strip('_.')
    return (stem or 'NC') + '_TOOL_LIST.pdf'


PDF_TEMP_DIR_NAME = 'NC_Tool_List_PDF'
PDF_TEMP_MAX_ATTEMPTS = 50


def pdf_preview_dir():
    """v1.6.4: 바로 보기용 PDF를 모아 두는 임시 폴더."""
    return Path(tempfile.gettempdir()) / PDF_TEMP_DIR_NAME


def pdf_preview_path(metadata, directory=None):
    """v1.6.4: 저장 위치를 묻지 않고 바로 기본 PDF 프로그램으로 띄우기 위한
    임시 파일 경로를 만든다.

    같은 이름의 PDF가 이미 뷰어에 열려 있으면 덮어쓸 수 없으므로(Windows에서
    잠김), 지울 수 없는 파일이면 뒤에 (1), (2)... 를 붙여 새 이름을 찾는다."""
    directory = Path(directory) if directory is not None else pdf_preview_dir()
    directory.mkdir(parents=True, exist_ok=True)
    base = Path(default_pdf_filename(metadata))
    candidate = directory / base.name
    for index in range(1, PDF_TEMP_MAX_ATTEMPTS + 1):
        if not candidate.exists():
            return candidate
        try:
            candidate.unlink()
            return candidate
        except OSError:
            candidate = directory / ('%s(%d)%s' % (base.stem, index, base.suffix))
    return candidate


def find_next_regex_span(text, pattern, start=0):
    text = text or ''
    if not text:
        return None
    try:
        start = int(start)
    except (TypeError, ValueError):
        start = 0
    start = max(0, min(start, len(text)))
    match = pattern.search(text, start)
    if match:
        return match.start(), match.end(), False
    match = pattern.search(text, 0, start)
    if match:
        return match.start(), match.end(), True
    return None


def find_prev_regex_span(text, pattern, start=0):
    """start보다 앞에서 시작하는 마지막 매치. 없으면 끝에서부터 다시(wrapped=True)."""
    text = text or ''
    if not text:
        return None
    try:
        start = int(start)
    except (TypeError, ValueError):
        start = 0
    start = max(0, min(start, len(text)))
    before = last = None
    for match in pattern.finditer(text):
        if match.start() < start:
            before = match
        last = match
    if before is not None:
        return before.start(), before.end(), False
    if last is not None:
        return last.start(), last.end(), True
    return None


def find_next_tool_change_span(text, start=0, lathe=False):
    """'다음공구검색'이 찾을 다음 공구 교체 지점. 선반은 Tnn00 기준이다."""
    return find_next_regex_span(
        text, LATHE_T_SEARCH_RE if lathe else M6_SEARCH_RE, start
    )


def find_prev_tool_change_span(text, start=0, lathe=False):
    """'이전공구검색' — 다음공구검색과 같은 기준(밀링 M6T, 선반 Tnn00)으로 위쪽을 찾는다."""
    return find_prev_regex_span(
        text, LATHE_T_SEARCH_RE if lathe else M6_SEARCH_RE, start
    )


def pick_relative_marker(ordered_seqs, current_seq, direction):
    """v2.6.6: 공정 시작 N 줄 seq 목록에서 이전/다음 이동 목표. 현재 공정 시작 줄(<= 현재 위치)에
    서 있으면 다음 = 다음 공정, 이전 = 앞 공정. 공정 중간이면 이전 = 그 공정 시작 줄."""
    ordered = sorted(ordered_seqs)
    index = -1
    for i, seq in enumerate(ordered):
        if seq <= current_seq:
            index = i
    if direction > 0:
        return ordered[min(index + 1, len(ordered) - 1)]
    if index < 0:
        return ordered[0]
    if ordered[index] < current_seq:
        return ordered[index]
    return ordered[max(index - 1, 0)]


def _stop_scan_code(line):
    """정지 코드 검사를 위해 주석(괄호/세미콜론 이후)을 제거하고 공백을 없앤다."""
    code = re.sub(r'\([^)]*\)', ' ', str(line or '')).split(';')[0]
    return code.replace(' ', '')


def line_has_m00_stop(line):
    """M00/M0 (프로그램 정지)가 있는 줄인지. 주석은 제외."""
    return M00_STOP_RE.search(_stop_scan_code(line)) is not None


def line_has_m01_stop(line):
    """M01/M1 (옵셔널 정지)이 있는 줄인지. 주석은 제외."""
    return M01_STOP_RE.search(_stop_scan_code(line)) is not None


def line_has_program_stop(line):
    """M00/M0/M01/M1 (프로그램 정지·옵셔널 정지)가 있는 줄인지. 주석은 제외."""
    return line_has_m00_stop(line) or line_has_m01_stop(line)


def line_stops_playback(line, needle='', stop_text=False, stop_m00=True, stop_m01=True):
    """PG 매칭 자동 재생이 이 줄에서 멈춰야 하는지. 세 옵션 모두 해제면 멈추지 않는다."""
    if stop_m00 and line_has_m00_stop(line):
        return True
    if stop_m01 and line_has_m01_stop(line):
        return True
    if stop_text and needle:
        return needle.lower() in str(line or '').lower()
    return False


def find_next_literal_span(text, needle, start=0):
    needle = str(needle or '')
    if not needle:
        return None
    return find_next_regex_span(text, re.compile(re.escape(needle), re.I), start)


def find_prev_literal_span(text, needle, start=0):
    """v2.6.1: 문자 검색 '이전' — start보다 앞에서 시작하는 마지막 일치. 없으면 끝에서부터 다시(wrapped=True)."""
    needle = str(needle or '')
    if not needle:
        return None
    return find_prev_regex_span(text, re.compile(re.escape(needle), re.I), start)


def open_file_with_default_app(path):
    try:
        os.startfile(os.fspath(path))
    except Exception as error:
        return str(error)
    return ''


def fmt_num(s):
    """'38.500000' -> '38.5', '10.000000' -> '10'"""
    try:
        f = float(s)
        return str(int(f)) if f == int(f) else str(f)
    except (ValueError, TypeError):
        return str(s).strip()


# 사용자용 표시 목록 (이름 약어 -> TYPE). "이름 경우의 수" 버튼에서 이 목록을 보여줌
DEFAULT_NAME_TYPES = [
    ('F.EM', 'FLAT E/M'),
    ('FLAT E/M', 'FLAT E/M'),
    ('FLAT END MILL', 'FLAT E/M'),
    ('R.EM', 'FILLET E/M'),
    ('FILLET E/M', 'FILLET E/M'),
    ('RADIUS E/M', 'FILLET E/M'),
    ('B.EM', 'BALL E/M'),
    ('BALL E/M', 'BALL E/M'),
    ('BALL END MILL', 'BALL E/M'),
    ('DR', 'DRILL'),
    ('DRILL', 'DRILL'),
    ('F.MIL', 'FACE MILL'),
    ('FACE MILL', 'FACE MILL'),
    ('CUT', 'CUTTER'),
    ('CUTTER', 'CUTTER'),
    ('RM', 'REAMER'),
    ('REAMER', 'REAMER'),
    ('C.D', 'CENTER'),
    ('CENTER DRILL', 'CENTER'),
    ('T.CUT', 'T-CUTTER'),
    ('T-CUTTER', 'T-CUTTER'),
    ('DY.EM', 'DYNAMIC E/M'),
    ('DYNAMIC E/M', 'DYNAMIC E/M'),
    ('C.MIL', 'CHAMF MILL'),
    ('CHAMF MILL', 'CHAMF MILL'),
    ('CH.EM', 'CHAMF MILL'),
    ('CH.E/M', 'CHAMF MILL'),
    ('CHAMF EM', 'CHAMF MILL'),
    ('CHAMF E/M', 'CHAMF MILL'),
    ('TAP', 'TAP'),                      # v2.6.9: 탭은 TYPE이 빈칸이었다
]

# 매칭 순서 (긴/구체적인 약어를 앞에 둬서 잘못 잡히지 않게 함) + 풀네임 대비
def settings_path():
    """Return a user-writable path even when installed in Program Files."""
    return Path(os.environ.get('APPDATA', str(Path.home()))) / 'NC Tool List' / 'name_type_mappings.json'


def clean_name_types(items):
    """Keep valid, unique mapping rows while preserving their display order."""
    if not isinstance(items, list):
        return []
    clean, seen = [], set()
    for item in items:
        if isinstance(item, dict):
            abbr, typ = item.get('name', ''), item.get('type', '')
        else:
            try:
                abbr, typ = item
            except (TypeError, ValueError):
                continue
        abbr, typ = str(abbr).strip(), str(typ).strip()
        if abbr and typ and abbr.upper() not in seen:
            clean.append((abbr, typ))
            seen.add(abbr.upper())
    return clean


def load_name_types():
    try:
        with settings_path().open('r', encoding='utf-8') as fp:
            saved = json.load(fp)
        if isinstance(saved, list):
            return clean_name_types(saved)
    except (OSError, ValueError, TypeError):
        pass
    return list(DEFAULT_NAME_TYPES)


def save_name_types(items):
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8') as fp:
        json.dump([{'name': abbr, 'type': typ} for abbr, typ in items], fp,
                  ensure_ascii=False, indent=2)


# ---------- 앱 설정(업데이트 경로 등) ----------
def app_settings_path():
    """Return a user-writable path even when installed in Program Files."""
    return Path(os.environ.get('APPDATA', str(Path.home()))) / 'NC Tool List' / 'app_settings.json'


def load_app_settings():
    try:
        with app_settings_path().open('r', encoding='utf-8') as fp:
            saved = json.load(fp)
        if isinstance(saved, dict):
            return saved
    except (OSError, ValueError, TypeError):
        pass
    return {}


def save_app_settings(settings):
    path = app_settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8') as fp:
        json.dump(settings, fp, ensure_ascii=False, indent=2)


# ---------- 편집 모드 비밀번호 (v2.2.7) ----------
# 기본값은 1234. 새로 설정하면 PBKDF2-SHA256 해시(+salt)만 app_settings.json에 저장한다.
# 키가 없거나 깨졌으면 기본값으로 되돌아간다(관리자가 키를 지우면 초기화).
EDIT_PASSWORD_DEFAULT = '1234'
EDIT_PASSWORD_ITERATIONS = 200000
_EDIT_PASSWORD_DEFAULT_SALT = b'NCToolList-edit-default'


def _edit_password_hash(password, salt, iterations):
    return hashlib.pbkdf2_hmac('sha256', str(password).encode('utf-8'), salt, iterations)


def verify_edit_password(password):
    entry = load_app_settings().get('edit_password')
    try:
        if isinstance(entry, dict) and entry.get('algo') == 'pbkdf2_sha256':
            iterations = int(entry['iter'])
            salt = bytes.fromhex(entry['salt'])
            expected = bytes.fromhex(entry['hash'])
            return hmac.compare_digest(_edit_password_hash(password, salt, iterations), expected)
    except (KeyError, ValueError, TypeError):
        pass
    return hmac.compare_digest(
        _edit_password_hash(password, _EDIT_PASSWORD_DEFAULT_SALT, 1000),
        _edit_password_hash(EDIT_PASSWORD_DEFAULT, _EDIT_PASSWORD_DEFAULT_SALT, 1000),
    )


def set_edit_password(password):
    salt = os.urandom(16)
    settings = load_app_settings()
    settings['edit_password'] = {
        'algo': 'pbkdf2_sha256', 'iter': EDIT_PASSWORD_ITERATIONS,
        'salt': salt.hex(),
        'hash': _edit_password_hash(password, salt, EDIT_PASSWORD_ITERATIONS).hex(),
    }
    save_app_settings(settings)


# ---------- 프로그램 파일 읽기/저장: 인코딩·줄바꿈 보존 (v2.2.7) ----------
def compose_program_texts(texts, first_raw=True):
    """v2.3.3: 여러 파일 내용을 [불러오기]/[추가]와 똑같이 이어 붙인다.

    first_raw=True면 첫 파일은 그대로(load_file), 나머지는 앞뒤 공백을 뗀 뒤 빈 줄 하나를
    사이에 두고 붙인다(add_program_files). 빈 문서에 [추가]로 시작했으면 first_raw=False."""
    rest = list(texts)
    text = rest.pop(0) if (first_raw and rest) else ''
    append = '\n\n'.join(part.strip() for part in rest if part.strip())
    if append:
        text = append if text == '' else text + '\n\n' + append
    return text


def program_text_digest(text):
    return hashlib.sha1(text.encode('utf-8', 'replace')).hexdigest()


def file_stamp(path):
    """(수정 시각 ns, 크기). 파일이 없으면 None."""
    try:
        info = os.stat(path)
    except OSError:
        return None
    return (info.st_mtime_ns, info.st_size)


def decode_program_bytes(raw):
    """바이트 -> (텍스트, 인코딩, 줄바꿈, 손실여부). 텍스트의 줄바꿈은 LF로 통일한다."""
    lossy = False
    for encoding in ('utf-8-sig', 'cp949'):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        encoding, lossy = 'utf-8', True
        text = raw.decode('utf-8', errors='replace')
    if encoding == 'utf-8-sig' and not raw.startswith(b'\xef\xbb\xbf'):
        encoding = 'utf-8'
    newline = '\r\n' if b'\r\n' in raw else '\n'
    return text.replace('\r\n', '\n').replace('\r', '\n'), encoding, newline, lossy


def save_program_text(path, text, encoding='utf-8', newline='\n'):
    """원래 인코딩/줄바꿈으로 저장한다. 기존 파일은 '<이름>.bak'으로 한 번 남긴다.
    인코딩할 수 없는 글자가 있으면 아무것도 쓰기 전에 UnicodeEncodeError를 낸다."""
    data = text.replace('\n', newline).encode(encoding)
    path = Path(path)
    if path.exists():
        shutil.copy2(str(path), str(path) + '.bak')
    temp = Path(str(path) + '.tmp')
    temp.write_bytes(data)
    os.replace(str(temp), str(path))


# ---------- NC 코드 색 (v2.2.7) ----------
# 모달 색: G0~G3/사이클을 만나면 다음 모달 색 코드(또는 G80/M30/%)까지 뒤 글자가 그 색이다.
# 스핀들(S, M3/4/5/19)·냉각(M8/M9)은 그 글자만 칠하고 모달 색은 바꾸지 않는다.
NC_COLOR_CODE_RE = re.compile(r'(?<![A-Za-z])(?:([GM])\s*0*(\d+)(?!\d)|(S\s*[-+]?(?:\d+\.?\d*|\.\d+))|(%))', re.I)
NC_MODAL_BY_G = {0: 'nc_g0', 1: 'nc_g1', 2: 'nc_g2', 3: 'nc_g3'}
NC_CYCLE_G_MILL = frozenset([73, 74, 76] + list(range(81, 90)))
NC_CYCLE_G_LATHE = frozenset(list(range(70, 77)) + [90, 92, 94])
NC_SPINDLE_M = frozenset([3, 4, 5, 19])
NC_COOLANT_M = frozenset([8, 9])
NC_RESET_M = frozenset([2, 30])
_NC_MODE_KEYS = (None, 'nc_g0', 'nc_g1', 'nc_g2', 'nc_g3', 'nc_cycle')


def nc_color_line(line, state, lathe=False):
    """한 줄의 색 구간 계산. state는 (모달 색 번호 0~5) + 8*(괄호 주석 안 여부).
    반환: ([(시작, 끝, 테마 색 키)], 다음 줄 state). 순수 함수라 Qt 없이 시험한다."""
    state = 0 if state is None or state < 0 else state
    mode = state & 7
    in_paren = bool(state & 8)
    cycles = NC_CYCLE_G_LATHE if lathe else NC_CYCLE_G_MILL
    spans = []

    def emit(start, end, mode_index):
        if end > start and mode_index:
            spans.append((start, end, _NC_MODE_KEYS[mode_index]))

    pos = 0
    length = len(line)
    while pos < length:
        if in_paren:
            close = line.find(')', pos)
            if close < 0:
                pos = length
                break
            pos = close + 1
            in_paren = False
            continue
        # 코드 구간: 다음 '(' 또는 ';' 까지
        stops = [i for i in (line.find('(', pos), line.find(';', pos)) if i >= 0]
        end = min(stops) if stops else length
        cursor = pos
        for match in NC_COLOR_CODE_RE.finditer(line, pos, end):
            emit(cursor, match.start(), mode)
            token_mode, token_key = mode, None
            if match.group(4):
                token_mode = 0
            elif match.group(3):
                token_key = 'nc_spindle'
            else:
                number = int(match.group(2))
                if match.group(1).upper() == 'G':
                    if number in NC_MODAL_BY_G:
                        token_mode = _NC_MODE_KEYS.index(NC_MODAL_BY_G[number])
                    elif number in cycles:
                        token_mode = 5
                    elif number == 80:
                        token_mode = 0
                elif number in NC_SPINDLE_M:
                    token_key = 'nc_spindle'
                elif number in NC_COOLANT_M:
                    token_key = 'nc_coolant'
                elif number in NC_RESET_M:
                    token_mode = 0
            mode = token_mode
            if token_key:
                spans.append((match.start(), match.end(), token_key))
            else:
                emit(match.start(), match.end(), mode)
            cursor = match.end()
        emit(cursor, end, mode)
        pos = end
        if pos < length:
            if line[pos] == ';':
                break
            in_paren = True
            pos += 1
    return spans, mode | (8 if in_paren else 0)


def update_root_setting():
    """PC별로 지정한 업데이트 경로. 지정된 값이 없으면 기본 공유 경로를 사용."""
    value = str(load_app_settings().get('update_root') or '').strip()
    return value or DEFAULT_UPDATE_ROOT


def save_update_root_setting(update_root):
    settings = load_app_settings()
    settings['update_root'] = str(update_root or '').strip()
    save_app_settings(settings)


# ---------- 수동 업데이트 ----------
def current_version_tuple(version=None):
    return tuple(int(part) for part in (version or APP_VERSION).split('.'))


def parse_installer_version(filename):
    """'NC_Tool_List_Setup_v1.5.1.exe' -> (1, 5, 1); 형식이 다르면 None."""
    match = UPDATE_INSTALLER_RE.match(str(filename or '').strip())
    if not match:
        return None
    return tuple(int(part) for part in match.groups())


def find_latest_installer(update_root):
    """update_root 아래에서 가장 높은 버전의 설치 파일을 찾아 (경로, 버전튜플)을 반환. 없으면 None."""
    try:
        entries = list(Path(update_root).iterdir())
    except OSError:
        return None
    best = None
    for entry in entries:
        try:
            if not entry.is_file():
                continue
        except OSError:
            continue
        version = parse_installer_version(entry.name)
        if version is None:
            continue
        if best is None or version > best[1]:
            best = (entry, version)
    return best


def copy_installer_to_temp(source_path):
    """네트워크 공유가 끊기거나 파일이 잠겨도 설치가 실패하지 않도록 임시 폴더로 먼저 복사."""
    source_path = Path(source_path)
    destination = Path(tempfile.gettempdir()) / source_path.name
    shutil.copy2(source_path, destination)
    return destination


# ---------- 확장자 기본 프로그램 등록 ----------
def file_association_command():
    """앱 실행 파일(또는 소스 실행 시 python.exe)을 인자와 함께 호출하는 명령 문자열."""
    if getattr(sys, 'frozen', False):
        return '"%s" "%%1"' % sys.executable
    return '"%s" "%s" "%%1"' % (sys.executable, os.path.abspath(__file__))


def file_association_icon_path():
    if getattr(sys, 'frozen', False):
        return sys.executable
    return resource_path('assets/nc_tool_list.ico')


def _delete_registry_tree(root, path):
    import winreg
    try:
        key = winreg.OpenKey(root, path, 0, winreg.KEY_ALL_ACCESS)
    except OSError:
        return
    with key:
        while True:
            try:
                subkey_name = winreg.EnumKey(key, 0)
            except OSError:
                break
            _delete_registry_tree(root, path + '\\' + subkey_name)
    try:
        winreg.DeleteKey(root, path)
    except OSError:
        pass


def notify_shell_associations_changed():
    try:
        import ctypes
        SHCNE_ASSOCCHANGED = 0x08000000
        SHCNF_IDLIST = 0x0000
        ctypes.windll.shell32.SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, None, None)
    except Exception:
        pass


def register_file_associations():
    """현재 사용자(HKCU) 범위로 .nc/.mpf/.tap을 이 앱의 기본 프로그램으로 등록. 관리자 권한 불필요."""
    if os.name != 'nt':
        return False
    import winreg
    root = winreg.HKEY_CURRENT_USER
    command = file_association_command()
    icon_path = file_association_icon_path()
    prog_id_key = r'Software\Classes\%s' % FILE_ASSOCIATION_PROG_ID
    with winreg.CreateKey(root, prog_id_key) as key:
        winreg.SetValueEx(key, '', 0, winreg.REG_SZ, 'NC 프로그램')
    with winreg.CreateKey(root, prog_id_key + r'\DefaultIcon') as key:
        winreg.SetValueEx(key, '', 0, winreg.REG_SZ, icon_path)
    with winreg.CreateKey(root, prog_id_key + r'\shell\open\command') as key:
        winreg.SetValueEx(key, '', 0, winreg.REG_SZ, command)
    for ext in FILE_ASSOCIATION_EXTENSIONS:
        ext_key = r'Software\Classes\%s' % ext
        with winreg.CreateKey(root, ext_key) as key:
            winreg.SetValueEx(key, '', 0, winreg.REG_SZ, FILE_ASSOCIATION_PROG_ID)
        with winreg.CreateKey(root, ext_key + r'\OpenWithProgids') as key:
            winreg.SetValueEx(key, FILE_ASSOCIATION_PROG_ID, 0, winreg.REG_SZ, '')
    notify_shell_associations_changed()
    return True


def unregister_file_associations():
    """About에서 등록한 HKCU 연결을 해제. 설치 프로그램이 등록한 HKLM 연결은 건드리지 않음."""
    if os.name != 'nt':
        return False
    import winreg
    root = winreg.HKEY_CURRENT_USER
    for ext in FILE_ASSOCIATION_EXTENSIONS:
        try:
            winreg.DeleteKey(root, r'Software\Classes\%s\OpenWithProgids' % ext)
        except OSError:
            pass
        try:
            with winreg.OpenKey(root, r'Software\Classes\%s' % ext, 0,
                                 winreg.KEY_READ | winreg.KEY_WRITE) as key:
                value, _kind = winreg.QueryValueEx(key, '')
                if value == FILE_ASSOCIATION_PROG_ID:
                    winreg.DeleteValue(key, '')
        except OSError:
            pass
    _delete_registry_tree(root, r'Software\Classes\%s' % FILE_ASSOCIATION_PROG_ID)
    notify_shell_associations_changed()
    return True


def file_associations_status():
    """확장자 3종이 모두 이 앱의 ProgId로 연결돼 있으면 True (HKCU/HKLM 어느 쪽이든 인정)."""
    if os.name != 'nt':
        return False
    import winreg
    for ext in FILE_ASSOCIATION_EXTENSIONS:
        try:
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, ext) as key:
                value, _kind = winreg.QueryValueEx(key, '')
        except OSError:
            return False
        if value != FILE_ASSOCIATION_PROG_ID:
            return False
    return True


def derive_type(name, name_types=None):
    """Return TYPE for the longest matching configured name expression."""
    u = (name or '').upper()
    mappings = name_types if name_types is not None else DEFAULT_NAME_TYPES
    for abbr, typ in sorted(mappings, key=lambda item: len(item[0]), reverse=True):
        if abbr.upper() in u:
            return typ
    # v2.9.1: 저장해 둔 약어 목록에 없어도 챔퍼 엔드밀 표기면 챔퍼밀
    return 'CHAMF MILL' if lathe_insert_spec.parse_chamfer_name(name) else ''

def derive_d(name):
    chamfer = lathe_insert_spec.parse_chamfer_name(name)
    if chamfer:
        return chamfer[2]
    m = re.search(r'D\s*([\d.]+)', name or '', re.I)
    return m.group(1) if m else ''


def _same_number(a, b):
    try:
        return abs(float(a) - float(b)) < 1e-9
    except (TypeError, ValueError):
        return str(a).strip() == str(b).strip()


# v2.3.2: 밀링 — 공구 블록(M6 Tn ~ 다음 M6)의 `S… M3/M4` 회전수와 SPINDL 주석, G43 H번호와 T번호 비교.
MILL_SPINDLE_M_RE = re.compile(r'(?<![A-Z])M0?[34](?!\d)', re.I)
MILL_S_WORD_RE = re.compile(r'(?<![A-Z])S\s*(\d+(?:\.\d*)?)', re.I)
MILL_G43_RE = re.compile(r'(?<![A-Z])G43(?:\.[0-9])?(?![0-9])', re.I)
MILL_H_WORD_RE = re.compile(r'(?<![A-Z])H\s*(\d+)(?![\d.])', re.I)
SPINDLE_TOLERANCE_RPM = 1.0  # D-3 (a): 1rpm 미만 차이는 같은 값(반올림 차이 무시)
ALERT_MAX_LINES = 4


def _line_list_text(line_numbers):
    shown = ', '.join(str(n) for n in line_numbers[:ALERT_MAX_LINES])
    extra = len(line_numbers) - ALERT_MAX_LINES
    return shown + ('행 외 %d곳' % extra if extra > 0 else '행')


def spindle_alert_text(checks, table_spindle):
    """v2.3.2: 공구 하나의 S 검사 목록 → 불일치 안내 문구(일치하면 '').

    checks: [(줄번호, 프로그램 S, 블록 SPINDL 주석 또는 None)] — None이면 표의 SPINDL 값과 비교한다
    (그 공구의 첫 SPINDL 블록, 또는 SPINDL 주석이 없는 블록). D-1 (a)."""
    groups = {}
    for line_no, program_s, block_ref in checks or ():
        ref = table_spindle if block_ref in (None, '') else block_ref
        try:
            if abs(float(program_s) - float(ref)) < SPINDLE_TOLERANCE_RPM:
                continue
        except (TypeError, ValueError):
            continue  # 비교할 SPINDL 값이 없음
        groups.setdefault((fmt_num(program_s), fmt_num(ref)), []).append(line_no)
    lines = ['프로그램 S%s (%s) / SPINDL %s' % (program_s, _line_list_text(nums), ref)
             for (program_s, ref), nums in groups.items()]
    if lines and table_spindle not in (None, '') and any(ref != fmt_num(table_spindle) for _s, ref in groups):
        lines.append('(툴리스트 SPINDL %s)' % fmt_num(table_spindle))
    return '\n'.join(lines)


def h_number_alert_text(tool_number, h_checks):
    """v2.3.2: T번호와 다른 G43 H번호가 있으면 안내 문구. h_checks: [(줄번호, H번호)]. G43 H가 없으면 ''(D-4 a)."""
    groups = {}
    for line_no, h_number in h_checks or ():
        if h_number != tool_number:
            groups.setdefault(h_number, []).append(line_no)
    return '\n'.join('T%02d 블록에서 H%02d 사용 (%s)' % (tool_number, h, _line_list_text(nums))
                     for h, nums in groups.items())


def d_alert_text(name_d, comment_dc):
    """v2.6.9: 공구명의 지름(D10)과 주석 DC가 둘 다 있고 값이 다르면 안내 문구, 아니면 빈 문자열."""
    if name_d in (None, '') or comment_dc in (None, ''):
        return ''
    if _same_number(name_d, comment_dc):
        return ''
    return '공구명 D%s / 주석 DC %s' % (name_d, comment_dc)


def so_alert_text(name_so, comment_so):
    """공구명 SO와 주석 SO가 둘 다 있고 값이 다르면 안내 문구, 아니면 빈 문자열."""
    if name_so in (None, '') or comment_so in (None, ''):
        return ''
    if _same_number(name_so, comment_so):
        return ''
    return '공구명 SO %s / 주석 SO %s' % (name_so, comment_so)


def parse_program(text, name_types=None, lathe=False):
    """N번호 ~ 공구 교체 사이의 괄호 주석만 읽어서 공구별로 정리해 행 목록 반환.

    공구 교체 지점은 장비에 따라 다르다 — 밀링/MCT는 `M6 Tnn`, 선반은
    `Tnn00`(옵셋 00)이다. lathe=False면 기존 밀링 동작 그대로다."""
    tools = {}          # 공구번호 -> {'f': {필드}, 'remarks': [...]}
    cur_n = [None]      # 리스트로 감싸 클로저에서 갱신값 참조
    buf = []
    # v2.3.2(밀링): 지금 공구 블록 — [공구번호, 이 블록 SPINDL 주석(표 값과 같으면 None)]
    cur_block = [None, None]

    def ensure(n):
        if n not in tools:
            tools[n] = {'f': {}, 'remarks': [], 's_checks': [], 'h_checks': []}
        return tools[n]

    def flush(num):
        t = ensure(num)
        block = '\n'.join(buf)
        if not lathe:
            spm = re.search(r'\bSPINDL\s+(-?\d+(?:\.\d+)?)', block, re.I)
            block_spindle = fmt_num(spm.group(1)) if spm else None
            # 표 SPINDL은 처음 SPINDL이 나온 블록 값이다 — 그 블록은 표 값과 비교(None)해야
            # [수정]으로 표 SPINDL을 고쳤을 때 다시 비교된다.
            if 'SPINDL' not in t['f']:
                block_spindle = None
            cur_block[0], cur_block[1] = num, block_spindle
        tm = TOOL_RE.search(block)
        if tm:
            t['f'].setdefault('NAME', tm.group(2).strip())
            if tm.group(3):
                t['f'].setdefault('SO_NAME', tm.group(3).strip())
            t['f'].setdefault('HOLDER', tm.group(4).strip())
        sm = COMMENT_SO_RE.search(block)
        if sm:
            t['f'].setdefault('SO_CMT', fmt_num(sm.group(1)))
        # 같은 공구가 여러 번 나올 때 어느 블록에서든 어긋나면 강조한다.
        if tm and tm.group(3) and sm and not t.get('alert'):
            t['alert'] = so_alert_text(tm.group(3).strip(), fmt_num(sm.group(1)))
        for m in KV_RE.finditer(block):
            key = m.group(1).upper()
            t['f'].setdefault(key, fmt_num(m.group(2)))
        if cur_n[0] and cur_n[0] not in t['remarks']:
            t['remarks'].append(cur_n[0])

    lines = text.splitlines()
    for line_no, line in enumerate(lines, 1):
        if not lathe and cur_block[0] is not None and not M6_RE.match(line):
            _collect_mill_block_checks(tools[cur_block[0]], cur_block, line_no, line)
        m = N_RE.match(line)
        if m:
            cur_n[0] = 'N' + m.group(1)
            buf = []
            continue
        if lathe:
            # 선반은 M6가 없고 Tnn00이 공구 교체 지점이다. T 워드가 블록
            # 어디에 있어도 되므로(예: "N1 G50 S2500 T0100 M08") 주석을
            # 걷어낸 코드 부분에서 찾는다.
            m = LATHE_T_RE.search(code_without_comments(line))
            if m:
                flush(int(m.group(1)))
                buf = []
                continue
        else:
            m = M6_RE.match(line)
            if m:
                flush(int(m.group(1)))
                buf = []
                # 같은 줄에 S/M3·G43 H가 함께 있어도 새 블록 기준으로 본다.
                _collect_mill_block_checks(tools[cur_block[0]], cur_block, line_no, line[m.end():])
                continue
        if '(' in line:
            buf.append(line)

    rows = []
    if not tools:
        return rows
    # v1.7.8: REMARK에 붙일 경보정(G41/G42) 표기 — N번호 -> "(G41)" 등.
    radius_comp = _radius_comp_by_n(lines, N_RE)
    # 번호 = 행 위치. 없는 공구번호는 그 행을 빈칸으로 비움
    # (T1 없으면 1행이 비고, T4 없으면 4행이 빔)
    for n in range(1, max(tools) + 1):
        if n not in tools:
            rows.append({k: '' for k, _ in COLUMNS})
            continue
        f = tools[n]['f']
        # R(코너R): RE 값이 있고 0이 아니면 표시, 아니면 빈칸
        re_val = f.get('RE', '')
        r = ''
        if re_val not in (None, ''):
            try:
                if float(re_val) != 0:
                    r = re_val
            except ValueError:
                r = re_val
        d = f.get('DC') or derive_d(f.get('NAME', ''))
        rows.append({
            'NO': 'T%02d' % n,
            'TYPE': derive_type(f.get('NAME', ''), name_types),
            'NAME': f.get('NAME', ''),
            'D': d,
            'FL': f.get('FL', ''),
            'LCF': f.get('LCF', ''),
            'F': f.get('F', ''),
            'R': r,
            'SIG': f.get('SIG', ''),
            'PL': f.get('PL', ''),
            # v2.2.6: 주석 SO가 있으면 그 값이 기준, 없으면 공구명 뒤 [SO] (이전 프로그램 그대로)
            'SO': f.get('SO_CMT') or f.get('SO_NAME', ''),
            'GL': f.get('GL', ''),
            'HOLDER': f.get('HOLDER', ''),
            'SPINDL': f.get('SPINDL', ''),
            'FEED': f.get('FEED', ''),
            'REMARK': _format_remark(tools[n]['remarks'], radius_comp),
            'SO_NAME': f.get('SO_NAME', ''),
            'SO_CMT': f.get('SO_CMT', ''),
            'SO_ALERT': tools[n].get('alert', ''),
            'D_ALERT': d_alert_text(derive_d(f.get('NAME', '')), f.get('DC', '')),
            # v2.3.2: S값·H번호 일치성(밀링). 검사 목록은 [수정] 후 다시 비교할 때 쓴다.
            'SPINDL_CHECKS': list(tools[n]['s_checks']),
            'SPINDL_ALERT': spindle_alert_text(tools[n]['s_checks'], f.get('SPINDL', '')),
            'NO_ALERT': h_number_alert_text(n, tools[n]['h_checks']),
        })
    return rows


def _collect_mill_block_checks(tool, cur_block, line_no, line):
    """v2.3.2: 밀링 공구 블록 안 한 줄에서 `S… M3/M4`(D-2 a)와 `G43 … H`를 모은다(괄호 주석 제외)."""
    code = code_without_comments(line)
    if 'S' in code.upper() and MILL_SPINDLE_M_RE.search(code):
        sm = MILL_S_WORD_RE.search(code)
        if sm:
            tool['s_checks'].append((line_no, fmt_num(sm.group(1)), cur_block[1]))
    if MILL_G43_RE.search(code):
        hm = MILL_H_WORD_RE.search(code)
        if hm:
            tool['h_checks'].append((line_no, int(hm.group(1))))


def tool_name_map_from_rows(rows):
    """Build lookup keys used by the embedded viewer filter labels."""
    mapping = {}
    for row in rows or []:
        no = str(row.get('NO', '')).strip().upper()
        name = str(row.get('NAME', '')).strip()
        match = re.fullmatch(r'T?(\d+)', no)
        if match:
            number = int(match.group(1))
            mapping['T%02d' % number] = name
            mapping['T%d' % number] = name
            mapping[str(number)] = name
    return mapping


def _safe_float(value):
    """숫자로 못 읽으면(빈 칸 포함) None — 공구 형상 값이 없다는 뜻으로 쓴다."""
    try:
        if value in (None, ''):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def tool_shape_map_from_rows(rows):
    """v1.9.0 형상 시뮬레이션용 — 3D 뷰어 필터 키(T01/T1/1)마다 공구 형상에
    필요한 값(TYPE/D/FL/R/SIG/PL/SO)을 묶어 돌려준다. 밀링 전용
    (nc_sim.tool_shape_from_values()가 그대로 받는 형태)."""
    mapping = {}
    for row in rows or []:
        no = str(row.get('NO', '')).strip().upper()
        match = re.fullmatch(r'T?(\d+)', no)
        if not match:
            continue
        number = int(match.group(1))
        values = {
            'type': str(row.get('TYPE', '')).strip(),
            'D': _safe_float(row.get('D')),
            'FL': _safe_float(row.get('FL')),
            'R': _safe_float(row.get('R')),
            'SIG': _safe_float(row.get('SIG')),
            'PL': _safe_float(row.get('PL')),
            'SO': _safe_float(row.get('SO')),
            'HOLDER': str(row.get('HOLDER') or '').strip(),      # v2.9.6: 충돌 검사용 홀더 이름
        }
        chamfer = lathe_insert_spec.parse_chamfer_name(row.get('NAME', ''))
        if chamfer:
            values['TIP_D'], values['ANGLE'] = chamfer[0], chamfer[1]
        for key in ('T%02d' % number, 'T%d' % number, str(number)):
            mapping[key] = values
    return mapping

def append_nc_programs(base_text, additions):
    """Append one or more NC programs below the current M30/% tail."""
    parts = []
    base = (base_text or '').rstrip()
    if base:
        parts.append(base)
    for addition in additions or []:
        text = (addition or '').strip()
        if text:
            parts.append(text)
    return '\n\n'.join(parts)


def startup_file_argument(argv):
    for arg in list(argv or [])[1:]:
        value = str(arg).strip().strip('"')
        if value and Path(value).is_file():
            return value
    return None

# --------------------------------------------------------------------------
# 단일 실행(v1.6.7) — .nc/.mpf/.tap을 이 앱의 기본 프로그램으로 등록해 두면
# 파일을 열 때마다 새 프로세스가 뜬다. 이미 떠 있는 창이 있으면 그 창에
# 파일 경로만 넘기고 새로 뜬 쪽은 즉시 종료해, 항상 창 하나로 유지한다.
# --------------------------------------------------------------------------

def single_instance_server_name():
    """사용자마다 다른 서버 이름 — 한 PC를 여러 계정이 동시에 쓰는
    (원격 데스크톱 등) 환경에서 서로의 창을 건드리지 않게 한다."""
    user = os.environ.get('USERNAME') or os.environ.get('USER') or 'user'
    return 'NCToolList.SingleInstance.%s' % re.sub(r'[^A-Za-z0-9_.-]', '_', user)


def send_to_running_instance(file_path, timeout_ms=800):
    """이미 떠 있는 인스턴스에 파일 경로를 넘긴다.

    넘겼으면 True(→ 이쪽 프로세스는 그냥 종료하면 된다), 떠 있는 창이
    없거나 QtNetwork를 못 쓰면 False를 돌려 평소대로 창을 띄우게 한다.
    """
    try:
        from PyQt5.QtNetwork import QLocalSocket
    except Exception:
        return False
    try:
        socket = QLocalSocket()
        socket.connectToServer(single_instance_server_name())
        if not socket.waitForConnected(timeout_ms):
            return False
        socket.write((file_path or '').encode('utf-8'))
        socket.flush()
        socket.waitForBytesWritten(timeout_ms)
        socket.disconnectFromServer()
        return True
    except Exception:
        return False


def bring_window_to_front(window):
    """넘겨받은 파일을 열기 전에 창을 앞으로 끌어낸다(v1.7.9).
    최소화돼 있을 때만 되살리고, 최대화 상태는 절대 풀지 않는다 — 이전에는
    항상 showNormal()을 불러 떠 있던 창이 최대화 상태였어도 일반 크기로
    풀려 버렸다."""
    state = window.windowState()
    if state & Qt.WindowMinimized:
        maximized = bool(state & Qt.WindowMaximized) or getattr(
            window, '_restore_maximized', False
        )
        window.setWindowState((state & ~Qt.WindowMinimized) | Qt.WindowActive)
        if maximized:
            window.showMaximized()
        else:
            window.showNormal()
    window.raise_()
    window.activateWindow()


def start_single_instance_server(window):
    """이 프로세스를 "주인" 인스턴스로 등록하고, 뒤이어 실행된 프로세스가
    보내오는 파일 경로를 받아 창에 연다.

    서버를 못 열어도(권한/환경 문제) 앱 실행 자체는 막지 않는다 —
    그때는 단일화만 안 될 뿐 예전과 똑같이 동작한다. 서버 객체는
    가비지 컬렉션되지 않도록 창에 붙여 둔다.
    """
    try:
        from PyQt5.QtNetwork import QLocalServer
    except Exception:
        return None

    def handle_connection():
        socket = server.nextPendingConnection()
        if socket is None:
            return

        def read_path():
            try:
                payload = bytes(socket.readAll()).decode('utf-8', 'ignore').strip()
            except Exception:
                payload = ''
            socket.disconnectFromServer()
            # 최소화되어 있거나 다른 창에 가려 있어도 앞으로 끌어낸다
            # (최대화 상태는 유지 — v1.7.9).
            try:
                bring_window_to_front(window)
            except Exception:
                pass
            if payload and Path(payload).is_file():
                window.load_file(payload)

        socket.readyRead.connect(read_path)
        socket.disconnected.connect(socket.deleteLater)

    try:
        name = single_instance_server_name()
        # 앞서 비정상 종료한 인스턴스가 남긴 소켓이 있으면 치우고 연다.
        QLocalServer.removeServer(name)
        server = QLocalServer(window)
        if not server.listen(name):
            return None
        server.newConnection.connect(handle_connection)
        window._single_instance_server = server
        return server
    except Exception:
        return None


def resource_path(relative_path):
    """Resolve bundled files both from source and PyInstaller one-file builds."""
    base = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
    return str(base / relative_path)


def launch_catia_table_fill():
    """v2.9.2: 클립보드의 툴리스트를 CATIA 드로잉 테이블에 넣는 도구를 새 콘솔 창으로 띄운다.

    도구는 Windows PowerShell 5.1이 필요하다(pwsh 7에는 GetActiveObject가 없다)."""
    script = resource_path('catia_table/catia_table_fill.ps1')
    if not os.path.isfile(script):
        raise FileNotFoundError('CATIA 입력 도구 파일이 없습니다.\n%s' % script)
    powershell = os.path.join(
        os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe')
    # pwsh 7에서 앱을 켰으면 그 모듈 경로가 넘어가 5.1의 Get-Clipboard가 깨질 수 있다.
    env = {key: value for key, value in os.environ.items() if key.upper() != 'PSMODULEPATH'}
    return subprocess.Popen(
        [powershell, '-NoProfile', '-STA', '-ExecutionPolicy', 'Bypass', '-File', script, '-Pause'],
        creationflags=getattr(subprocess, 'CREATE_NEW_CONSOLE', 0), env=env)



def startup_log_path():
    base = Path(os.environ.get('LOCALAPPDATA') or Path.home())
    return base / 'NC_Tool_List' / 'startup.log'


def write_startup_log(message):
    try:
        path = startup_log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('a', encoding='utf-8') as handle:
            handle.write('[%s] %s\n' % (datetime.now().isoformat(timespec='seconds'), message))
    except Exception:
        pass


# --------------------------------------------------------------------------
# 그래픽(OpenGL) 안전 모드 — v1.8.3
#
# 3D 뷰어의 GL 컨텍스트는 그래픽 드라이버 안에서 만들어진다. 드라이버가
# 그 과정에서 죽으면 Python 예외가 아니라 네이티브 크래시(ntdll,
# 0xC0000409)가 나므로 try/except로 잡을 수 없고 startup.log에도 흔적이
# 남지 않는다. 화면에는 "창이 깜박이고 그대로 종료"로만 보인다 — 현장에서
# 한 PC가 정확히 이 증상이었고, Windows 그래픽 설정에서 다른 어댑터를
# 지정하니(= 다른 OpenGL ICD를 로드하니) 정상 실행됐다.
#
# 프로세스 안에서 못 잡으므로 프로세스 밖에 흔적을 남긴다: GL을 건드리기
# 직전에 플래그 파일을 만들고, GL이 살아 있다는 것이 확인되면 지운다.
# 다음 실행에서 플래그가 남아 있으면 지난 실행이 GL 초기화 도중 죽었다는
# 뜻이므로 뷰어 없이(ViewerFallbackWidget) 시작한다. 최소한 "아예 켜지지
# 않는" 상태는 사라지고, 공구 리스트 기능은 그대로 쓸 수 있다.
#
# 한 번 못 지운 것만으로 뷰어를 끄지는 않는다. 사용자가 기동 직후 창을
# 강제로 닫거나 작업 관리자로 죽이면 드라이버가 멀쩡해도 흔적이 남기
# 때문이다. 연속 GL_SAFE_MODE_STRIKE_LIMIT회 "GL을 건드리기 시작했는데
# 살아 있다는 확인을 못 받은" 실행이 쌓였을 때만 안전 모드로 내려간다.
# 진짜 드라이버 크래시는 매번 재현되므로 금방 한계에 도달하고, 한 번의
# 강제 종료는 다음 정상 실행이 카운터를 0으로 되돌린다.
#
# 주의: 여기서 소프트웨어 OpenGL 강제(QT_OPENGL 환경변수나 Qt의 해당
# 속성)로 우회하면 안 된다. v1.4.4에서 검은 화면 회귀를 냈다 — Qt는
# opengl32sw.dll을, pyqtgraph의 PyOpenGL은 시스템 opengl32.dll을 쓰게 되어
# 모든 GL 호출이 GLError 1282로 실패한다. tests/test_nc_tool_list.py에
# 회귀 테스트가 있으니 그 쪽을 먼저 읽을 것.
# --------------------------------------------------------------------------

GL_SAFE_MODE_STRIKE_LIMIT = 2

# 테스트에서 이 장치를 끄는 통로. 테스트는 한 프로세스 안에서 App을 수십 번
# 만들며 이벤트 루프를 돌리지 않으므로, 카운터만 쌓이고 확인은 영영 오지
# 않는다. 패키징된 앱은 이 값을 건드리지 않는다.
GL_SAFE_MODE_ENV_FLAG = 'NC_TOOL_LIST_GL_SAFE_MODE'


def gl_safe_mode_enabled():
    return os.environ.get(GL_SAFE_MODE_ENV_FLAG, '1').strip() != '0'


# v1.8.4: Windows 설정 → 시스템 → 디스플레이 → 그래픽 화면이 앱별 GPU
# 선택을 저장하는 키. 값 이름은 실행 파일의 전체 경로, 값은 "GpuPreference=N;"
# (1=절전/내장, 2=고성능/외장)이다.
#
# 설치 프로그램도 같은 값을 쓰지만(v1.8.3) 그것만으로는 부족하다:
#   - 설치본은 관리자 권한으로 도는데 이 키는 HKCU 전용이다. 작업자가
#     관리자가 아니라 UAC에서 다른 관리자 계정으로 승격하면 값이 그
#     관리자 하이브에 들어가고, 정작 앱을 쓰는 계정에는 적용되지 않는다
#     (Inno Setup이 컴파일 때 이 점을 경고한다).
#   - 포터블 ZIP은 설치 과정 자체가 없다.
# 그래서 안전 모드 화면에서 **실행 중인 계정으로** 직접 쓸 수 있게 한다.
# v2.7.1부터는 값이 없는 PC에서 앱이 처음 한 번 "고성능"을 직접 쓴다(ensure_gpu_preference).
# 외장이 있으면 외장, 없으면 내장이 선택된다. 다만 외장 GPU 드라이버가 고장난 PC를 망가뜨리지
# 않도록, 안전 모드이거나 이미 값이 있거나 한 번 적용한 뒤에는 건드리지 않는다.
GPU_PREFERENCE_KEY = r'Software\Microsoft\DirectX\UserGpuPreferences'
GPU_PREFERENCE_HIGH_PERFORMANCE = 2
GPU_PREFERENCE_POWER_SAVING = 1


def current_executable_path():
    """GPU 선호도 값 이름으로 쓸 실행 파일 경로.

    패키징된 앱은 sys.executable이 곧 NC_Tool_List.exe다. 소스로 돌릴
    때는 python.exe가 되는데, 그때 이 기능을 쓸 일은 없지만 경로 자체는
    유효하므로 그대로 둔다.
    """
    return str(Path(sys.executable).resolve())


def read_gpu_preference(exe_path=None):
    """이 실행 파일에 지정된 GPU 선호도. 없으면 None(= Windows 자동)."""
    try:
        import winreg
    except ImportError:
        return None
    name = exe_path or current_executable_path()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, GPU_PREFERENCE_KEY) as key:
            value, _ = winreg.QueryValueEx(key, name)
    except OSError:
        return None
    match = re.search(r'GpuPreference=(\d+)', str(value))
    return int(match.group(1)) if match else None


def write_gpu_preference(preference, exe_path=None):
    """실행 중인 계정의 HKCU에 GPU 선호도를 쓴다.

    preference가 None이면 값을 지워 Windows 자동 선택으로 되돌린다.
    성공 여부를 bool로 돌려준다 — 실패해도 앱이 죽지는 않아야 한다.
    """
    try:
        import winreg
    except ImportError:
        return False
    name = exe_path or current_executable_path()
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, GPU_PREFERENCE_KEY) as key:
            if preference is None:
                try:
                    winreg.DeleteValue(key, name)
                except FileNotFoundError:
                    pass
            else:
                winreg.SetValueEx(key, name, 0, winreg.REG_SZ,
                                  'GpuPreference=%d;' % preference)
        write_startup_log('GPU preference set to %r for %s' % (preference, name))
        return True
    except OSError as error:
        write_startup_log('GPU preference write failed for %s: %r' % (name, error))
        return False


def viewer_safe_mode_flag_path():
    return startup_log_path().parent / 'viewer_gl_unsafe.flag'


def viewer_gl_strike_count():
    """GL 확인을 못 받고 끝난 실행이 연속 몇 번이나 쌓였는가."""
    try:
        # utf-8-sig: 이 파일을 사람이 메모장 등으로 열어 저장하면 BOM이
        # 붙는데, 그걸 못 읽으면 카운터가 조용히 리셋돼 안전 모드가 영영
        # 안 걸린다(v1.8.4 빌드 검증 중 BOM 붙은 파일로 실제로 겪음).
        raw = viewer_safe_mode_flag_path().read_text(encoding='utf-8-sig').strip()
    except Exception:
        return 0
    try:
        return int(raw.split(None, 1)[0])
    except (ValueError, IndexError):
        # 손상됐거나 예전 형식이면 1회로 셈한다(안전한 쪽으로 기운다).
        return 1


def viewer_safe_mode_active():
    """지난 실행들이 GL 초기화 도중 비정상 종료했는가?"""
    if not gl_safe_mode_enabled():
        return False
    return viewer_gl_strike_count() >= GL_SAFE_MODE_STRIKE_LIMIT


GPU_AUTOSET_FLAG = 'gpu_preference_autoset_v1'


def ensure_gpu_preference(settings=None, exe_path=None):
    """v2.7.1: 외장 그래픽카드가 있으면 외장을, 없으면 내장을 쓰게 Windows에 한 번 알려 둔다.

    "고성능"(GpuPreference=2)은 PC에서 가장 빠른 그래픽 장치를 고르라는 뜻이라 외장이 있으면 외장,
    내장뿐이면 내장이 그대로 선택된다(노트북 하이브리드 그래픽 포함). 설치 프로그램도 같은 값을 쓰지만
    포터블 ZIP이나 다른 관리자 계정으로 설치한 PC에는 없으므로, 앱이 실행 중인 계정에 직접 쓴다.
    Windows는 프로세스가 시작될 때 이 값을 읽으므로 **처음 쓴 실행이 아니라 다음 실행부터** 적용된다.

    건드리지 않는 경우(성공 여부와 무관하게 False):
      - 이 exe에 이미 값이 있다(설치 프로그램이나 사용자가 정한 선택을 존중).
      - 뷰어 안전 모드다(그래픽 드라이버가 의심스러운 PC — 안전 모드 화면의 버튼으로 직접 고른다).
      - 한 번 적용한 뒤다(사용자가 나중에 'Windows 자동'으로 되돌려도 다시 덮어쓰지 않는다).
      - 패키징되지 않은 실행(python.exe에 값을 쓰지 않는다. exe_path를 직접 준 테스트는 예외).
    값을 새로 썼으면 True.
    """
    if exe_path is None and not getattr(sys, 'frozen', False):
        return False
    if viewer_safe_mode_active():
        return False
    if read_gpu_preference(exe_path) is not None:
        return False
    if settings is None:
        settings = QSettings('NC Tool List', 'MainWindow')
    if str(settings.value(GPU_AUTOSET_FLAG, False)).lower() in ('1', 'true'):
        return False
    if not write_gpu_preference(GPU_PREFERENCE_HIGH_PERFORMANCE, exe_path):
        return False
    settings.setValue(GPU_AUTOSET_FLAG, True)
    return True


def mark_viewer_gl_pending():
    """GL을 건드리기 직전에 호출 — 여기서부터 crash 감시 구간이다."""
    if not gl_safe_mode_enabled():
        # 장치를 껐으면 세지도 않는다. 세기만 하면 테스트가 App을 만들 때마다
        # 사용자의 실제 카운터 파일이 올라가고(이벤트 루프가 없어 확인은 영영
        # 오지 않는다), 나중에 진짜로 실행한 앱이 멀쩡한 PC에서 안전 모드로
        # 떨어진다. 실제로 그렇게 한 번 당했다.
        return False
    try:
        path = viewer_safe_mode_flag_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            '%d %s' % (viewer_gl_strike_count() + 1,
                       datetime.now().isoformat(timespec='seconds')),
            encoding='utf-8',
        )
        return True
    except Exception:
        return False


def clear_viewer_safe_mode_flag():
    """GL이 살아 있음을 확인했거나, 사용자가 뷰어 재시도를 누를 때 호출."""
    try:
        viewer_safe_mode_flag_path().unlink()
        return True
    except FileNotFoundError:
        return True
    except Exception:
        return False


def missing_viewer_dependencies():
    if getattr(sys, 'frozen', False):
        return []
    return [name for name in ('PyQt5', 'pyqtgraph', 'numpy')
            if importlib.util.find_spec(name) is None]


QT_IMPORT_ERROR = None
VIEWER_IMPORT_ERROR = None
NCViewerWidget = None
try:
    from PyQt5.QtCore import Qt, QSettings, QSize, QTimer, QSignalBlocker, pyqtSignal, QEvent, QFileSystemWatcher, QRectF
    from PyQt5.QtGui import (
        QAbstractTextDocumentLayout, QColor, QCursor, QFont, QFontMetrics, QIcon, QKeySequence,
        QPainter, QPalette, QSyntaxHighlighter, QTextCharFormat, QTextCursor, QTextDocument, QTextFormat,
    )
    from PyQt5.QtWidgets import (
        QApplication, QAbstractItemView, QCheckBox, QComboBox, QDialog,
        QDialogButtonBox, QFileDialog, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout,
        QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
        QPlainTextEdit, QProgressDialog, QPushButton, QShortcut, QSplitter, QStackedWidget, QStyle,
        QStyledItemDelegate, QStyleOptionViewItem, QTableWidget, QTableWidgetItem, QTextEdit,
        QVBoxLayout, QWidget, QFrame, QSlider, QToolButton, QMenu, QWidgetAction, QSizePolicy,
        QStyleOptionButton, QStylePainter,
    )
    import ui_icons
except ImportError as error:
    QT_IMPORT_ERROR = error

if QT_IMPORT_ERROR is None:
    try:
        from nc_viewer_widget import NCViewerWidget
    except Exception as error:
        VIEWER_IMPORT_ERROR = error
        write_startup_log('Viewer import failed: %s\n%s' % (error, traceback.format_exc()))


# ---------- GUI ----------
if QT_IMPORT_ERROR is not None:
    class App:
        def __init__(self, *args, **kwargs):
            raise RuntimeError('GUI 실행에 필요한 패키지가 없습니다: %s' % QT_IMPORT_ERROR)
else:
    class CollapsingButton(QPushButton):
        """v2.9.2: 자리가 모자라면 글자를 빼고 아이콘만 그리는 버튼 — 줄의 최소 폭을 거의 늘리지 않는다."""

        def __init__(self, text):
            super().__init__(text)
            self.setAccessibleName(text)
            self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

        def minimumSizeHint(self):
            hint = super().sizeHint()
            return QSize(self.iconSize().width() + 26, hint.height())

        def is_collapsed(self):
            return self.width() < self.sizeHint().width()

        def paintEvent(self, _event):
            option = QStyleOptionButton()
            self.initStyleOption(option)
            if self.is_collapsed():
                option.text = ''
            QStylePainter(self).drawControl(QStyle.CE_PushButton, option)

    class ToolTableWidget(QTableWidget):
        """v1.6.3: 표 위젯 폭이 바뀔 때마다(스플리터 드래그, 창 크기 조절,
        프로그램적 setSizes() 호출 등 원인과 무관하게) resized 시그널을 내보내
        호스트가 폰트/셀 폭을 다시 맞추게 한다. QSplitter.splitterMoved는
        setSizes()처럼 프로그램적으로 크기를 바꿀 때는 발생하지 않아 이
        위젯 자체의 resizeEvent가 필요하다."""
        resized = pyqtSignal()
        # v2.5.5: Ctrl+휠 / Ctrl+(+,-,0)로 표 확대·축소. +1 확대, -1 축소, 0 처음 크기.
        zoom_requested = pyqtSignal(int)

        def resizeEvent(self, event):
            super().resizeEvent(event)
            self.resized.emit()

        def wheelEvent(self, event):
            if event.modifiers() & Qt.ControlModifier:
                self.zoom_requested.emit(1 if event.angleDelta().y() > 0 else -1)
                event.accept()
                return
            super().wheelEvent(event)

        def keyPressEvent(self, event):
            if event.modifiers() & Qt.ControlModifier:
                if event.key() in (Qt.Key_Plus, Qt.Key_Equal):
                    self.zoom_requested.emit(1)
                    return
                if event.key() == Qt.Key_Minus:
                    self.zoom_requested.emit(-1)
                    return
                if event.key() == Qt.Key_0:
                    self.zoom_requested.emit(0)
                    return
            super().keyPressEvent(event)

    class TopBarEdge(QWidget):
        """v2.5.6: 상단바를 숨기면 창 맨 위에 남는 8px 손잡이. 마우스를 올리면 상단바가
        임시로 내려오고(entered), 누르면 고정으로 펼친다(clicked)."""
        entered = pyqtSignal()
        clicked = pyqtSignal()

        def __init__(self, parent=None):
            super().__init__(parent)
            self.setFixedHeight(TOP_BAR_EDGE_PX)
            self.setCursor(Qt.PointingHandCursor)
            self.setToolTip('상단바 펼치기 (Ctrl+H)')
            self._color = QColor('#7b8693')

        def set_color(self, color):
            self._color = QColor(color)
            self.update()

        def enterEvent(self, event):
            super().enterEvent(event)
            self.entered.emit()

        def mousePressEvent(self, event):
            if event.button() == Qt.LeftButton:
                self.clicked.emit()
            else:
                super().mousePressEvent(event)

        def paintEvent(self, _event):
            painter = QPainter(self)
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(self._color)
            width = 72
            painter.drawRoundedRect(QRectF((self.width() - width) / 2.0, 2.0, width, 3.0), 1.5, 1.5)

    class RemarkCompDelegate(QStyledItemDelegate):
        """REMARK 열에서 "(G41)"/"(G42)" 같은 경보정 표기만 굵게 그린다
        (v1.7.8, 사용자 확정). 표기가 없는 셀은 기본 그리기를 그대로
        호출한다 — G41/G42가 없는 프로그램의 화면은 지금과 픽셀 단위로
        같다."""

        def paint(self, painter, option, index):
            text = index.data(Qt.DisplayRole) or ''
            if not RADIUS_COMP_DISPLAY_RE.search(text):
                super().paint(painter, option, index)
                return
            opt = QStyleOptionViewItem(option)
            self.initStyleOption(opt, index)
            widget = opt.widget
            style = widget.style() if widget else QApplication.style()
            opt.text = ''
            style.drawControl(QStyle.CE_ItemViewItem, opt, painter, widget)
            text_rect = style.subElementRect(QStyle.SE_ItemViewItemText, opt, widget)

            doc = QTextDocument()
            doc.setDocumentMargin(0)
            doc.setDefaultFont(opt.font)
            selected = bool(opt.state & QStyle.State_Selected)
            color = opt.palette.color(QPalette.HighlightedText if selected else QPalette.Text)
            doc.setHtml('<span style="color:%s;">%s</span>' % (color.name(), self._to_html(text)))
            doc.setTextWidth(-1)

            painter.save()
            painter.setClipRect(text_rect)
            y_offset = max(0.0, (text_rect.height() - doc.size().height()) / 2)
            painter.translate(text_rect.left(), text_rect.top() + y_offset)
            context = QAbstractTextDocumentLayout.PaintContext()
            context.palette = opt.palette
            doc.documentLayout().draw(painter, context)
            painter.restore()

        @staticmethod
        def _to_html(text):
            # v2.5.5: 2줄 표기(N번호 / M300·M200) — 줄바꿈은 <br>로 그린다.
            lines = []
            for line in text.split('\n'):
                pos = 0
                chunks = []
                for match in RADIUS_COMP_DISPLAY_RE.finditer(line):
                    chunks.append(escape(line[pos:match.start()]))
                    if RADIUS_COMP_MISMATCH_RE.fullmatch(match.group(0)):
                        chunks.append('<b style="color:#d00000;">%s</b>' % escape(match.group(0)))
                    else:
                        chunks.append('<b>%s</b>' % escape(match.group(0)))
                    pos = match.end()
                chunks.append(escape(line[pos:]))
                lines.append(''.join(chunks))
            return '<br>'.join(lines)

    class NcSyntaxHighlighter(QSyntaxHighlighter):
        """v2.2.7: NC 코드 모달 색 표시(글자색만 바꾼다). 계산은 nc_color_line()이 한다."""
        _KEYS = ('nc_g0', 'nc_g1', 'nc_g2', 'nc_g3', 'nc_cycle', 'nc_spindle', 'nc_coolant')

        def __init__(self, document, theme, lathe=False):
            super().__init__(document)
            self.lathe = bool(lathe)
            self._formats = {}
            self.set_theme(theme, rehighlight=False)

        def set_theme(self, theme, rehighlight=True):
            self._formats = {}
            for key in self._KEYS:
                fmt = QTextCharFormat()
                fmt.setForeground(QColor(theme[key]))
                self._formats[key] = fmt
            if rehighlight:
                self.rehighlight()

        def set_lathe(self, lathe):
            lathe = bool(lathe)
            if lathe != self.lathe:
                self.lathe = lathe
                self.rehighlight()

        def highlightBlock(self, text):
            spans, state = nc_color_line(text, self.previousBlockState(), self.lathe)
            for start, end, key in spans:
                self.setFormat(start, end - start, self._formats[key])
            self.setCurrentBlockState(state)

    class ProgramTextEdit(QPlainTextEdit):
        # QTextEdit(리치 텍스트)이 아닌 QPlainTextEdit을 쓴다 — 3만 줄대의 NoWrap
        # 문서를 실제 레이아웃(스플리터)에 얹은 채 setExtraSelections()를 호출하면
        # QTextEdit은 사실상 멈춘 것처럼 보일 정도로 느려진다(줄 강조 도입 후
        # 발견된 회귀, v1.5.2). QPlainTextEdit은 대용량 평문 문서를 위해 설계된
        # 위젯이라 같은 조건에서 즉시 끝난다. 공개 API가 거의 동일해 아래
        # toPlainText/setPlainText/textCursor/document 등은 그대로 쓸 수 있고,
        # ExtraSelection만 QPlainTextEdit에 별도 별칭이 없어 QTextEdit.ExtraSelection을
        # 계속 쓴다(Qt C++ 쪽에서도 QPlainTextEdit::ExtraSelection은 QTextEdit::
        # ExtraSelection의 typedef라 같은 타입이다).
        filesDropped = pyqtSignal(list)
        focusGained = pyqtSignal()
        # v1.7.3: Ctrl+휠로 확대/축소되는 폰트 크기를 다음 실행에도 유지하기
        # 위한 신호. 실제 확대/축소는 QPlainTextEdit 기본 wheelEvent가
        # Ctrl 상태에서 zoomIn/zoomOut을 이미 처리하므로 그대로 두고, 여기서는
        # 그 뒤에 바뀐 폰트를 저장하라는 신호만 올린다.
        fontZoomed = pyqtSignal()
        # v1.7.6: PG 매칭 모드에서 방향키(↓/↑)가 문서 줄이 아니라 시뮬레이션
        # 실행 순서(seq)로 한 걸음 움직여야 한다는 요청 신호. +1(다음 실행)
        # / -1(이전 실행). App._step_seq()가 받아서 처리한다.
        stepRequested = pyqtSignal(int)

        def __init__(self, parent=None):
            super().__init__(parent)
            self.setAcceptDrops(True)
            # v1.7.6: seq 스텝은 PG 매칭 모드에서만 켠다(플랜 결정 B) —
            # 그 밖에서는 ↓/↑가 기존 문서 줄 이동 그대로다. App이 PG 매칭
            # 토글에 맞춰 켜고 끈다.
            self.seq_step_enabled = False

        def wheelEvent(self, event):
            super().wheelEvent(event)
            if event.modifiers() & Qt.ControlModifier:
                self.fontZoomed.emit()

        def keyPressEvent(self, event):
            # v1.7.6: PG 매칭 모드에서는 ↓/↑(수정자 키 없이)가 서브프로그램
            # 호출/복귀까지 포함한 "실행 순서"로 한 걸음씩 움직인다(요구 4) —
            # 문서 줄 기준 기본 동작을 여기서 가로챈다. PgUp/PgDn/Home/End/
            # 마우스 클릭 등 다른 이동 수단은 그대로 둔다.
            if (
                self.seq_step_enabled
                and self.isReadOnly()  # v2.2.7: 편집 모드에서는 방향키가 일반 줄 이동
                and event.key() in (Qt.Key_Down, Qt.Key_Up)
                and event.modifiers() == Qt.NoModifier
            ):
                self.stepRequested.emit(1 if event.key() == Qt.Key_Down else -1)
                return
            super().keyPressEvent(event)

        def focusInEvent(self, event):
            super().focusInEvent(event)
            self.focusGained.emit()

        def setReadOnly(self, read_only):
            super().setReadOnly(read_only)
            self.setAcceptDrops(True)
            if read_only:
                # Qt의 setReadOnly(True)는 상호작용 플래그를 TextSelectableByMouse
                # 하나로 덮어써서 키보드 커서를 없애버린다. 방향키/PgUp/PgDn으로
                # 커서를 옮기려면 TextSelectableByKeyboard를 다시 켜줘야 한다.
                self.setTextInteractionFlags(
                    Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard
                )

        def _drop_paths(self, event):
            if not event.mimeData().hasUrls():
                return []
            return [url.toLocalFile() for url in event.mimeData().urls() if url.toLocalFile()]

        def dragEnterEvent(self, event):
            if self._drop_paths(event):
                event.acceptProposedAction()
            else:
                super().dragEnterEvent(event)

        def dragMoveEvent(self, event):
            if self._drop_paths(event):
                event.acceptProposedAction()
            else:
                super().dragMoveEvent(event)

        def dropEvent(self, event):
            paths = self._drop_paths(event)
            if paths:
                self.filesDropped.emit(paths)
                event.acceptProposedAction()
            else:
                super().dropEvent(event)


    # v1.6.7: 뷰어 모듈(DEFAULT_MACHINE_SPECS)과 같은 이름을 쓴다 —
    # "5축 밀링" -> "5축 MCT", "2축 선반 ..." -> "CNC 선반 (턴밀 포함)".
    FALLBACK_MACHINE_SPECS = {
        "5축 MCT (A to C)": {
            "X 행정": "800", "Y 행정": "800", "Z 행정": "600",
            "A축 범위": "-120~+30", "C축 범위": "360",
        },
        "3축 MCT (X Y Z)": {"X 행정": "1000", "Y 행정": "600", "Z 행정": "600"},
        "4축 MCT (B-Type)": {
            "X 행정": "1200", "Y 행정": "800", "Z 행정": "800", "B축 범위": "-120~+120",
        },
        "CNC 선반 (턴밀 포함)": {"X 행정": "300", "Z 행정": "500", "최대 RPM": "4000"},
        "5축 MCT (B to C)": {
            "X 행정": "600", "Y 행정": "600", "Z 행정": "500",
            "B축 범위": "-110~+110", "C축 범위": "360",
        },
        # v2.6.5: 실제 장비 — 뷰어 DEFAULT_MACHINE_SPECS와 같은 이름(급속 속도는 뷰어에서만 쓴다)
        "5축 MCT (A to C) 화천 M2": {
            "X 행정": "750", "Y 행정": "650", "Z 행정": "500", "A축 범위": "-120~+30", "C축 범위": "360",
        },
        "5축 MCT (A to C) 화천 M4": {
            "X 행정": "950", "Y 행정": "1000", "Z 행정": "651", "A축 범위": "-120~+120", "C축 범위": "360",
        },
        "5축 MCT (B to C) 화천 D2": {
            "X 행정": "650", "Y 행정": "500", "Z 행정": "500", "B축 범위": "-30~+110", "C축 범위": "360",
        },
        "3축 MCT 화천 VESTA-2000": {"X 행정": "2004", "Y 행정": "850", "Z 행정": "801"},
    }


    # v2.6.5: 장비 목록 표시 이름 — 실제 장비는 "화천 D2 · 5축 B→C"처럼 장비 이름을 앞에 둔다.
    # 저장 이름(5축 A→C/B→C · 3축 판정에 쓰는 문구가 들어 있음)은 그대로 두고 표시만 바꾼다.
    _MACHINE_KIND_SHORT = (
        ('5축 MCT (A to C)', '5축 A→C'), ('5축 MCT (B to C)', '5축 B→C'),
        ('4축 MCT (B-Type)', '4축'), ('3축 MCT (X Y Z)', '3축'), ('3축 MCT', '3축'),
    )

    def machine_display_name(name):
        name = str(name or '')
        if ' 화천 ' not in name:
            return name
        kind, model = name.split(' 화천 ', 1)
        for full, short in _MACHINE_KIND_SHORT:
            if kind == full:
                kind = short
                break
        return '화천 %s · %s' % (model, kind)

    def machine_spec_unit(key):
        # v2.6.5: 스펙 칸 오른쪽 단위
        key = str(key)
        if key.endswith('행정'):
            return 'mm'
        if key.endswith('범위'):
            return '°'
        if key == '최대 RPM':
            return 'rpm'
        if key == '급속 속도':
            return 'mm/min'
        return ''


    class ViewerFallbackWidget(QWidget):
        def __init__(self, error=None, parent=None, safe_mode=False):
            super().__init__(parent)
            self.error = error
            self.safe_mode = safe_mode
            self.settings = QSettings("NC Tool List", "EmbeddedViewer")
            self.machine_specs = json.loads(json.dumps(FALLBACK_MACHINE_SPECS, ensure_ascii=False))
            self.current_machine_type = self.settings.value(
                "machine_type", next(iter(self.machine_specs))
            )
            if self.current_machine_type not in self.machine_specs:
                self.current_machine_type = next(iter(self.machine_specs))
            self.tool_filter_list = None
            layout = QVBoxLayout(self)
            layout.setContentsMargins(12, 12, 12, 12)
            if safe_mode:
                headline = (
                    "그래픽 안전 모드로 시작했습니다 — 3D Viewer를 끄고 열었습니다.\n"
                    "지난 실행에서 이 PC의 그래픽 드라이버가 3D Viewer를 준비하는 도중\n"
                    "프로그램을 종료시켰습니다. 공구 리스트 생성, 복사, PDF 출력은\n"
                    "그대로 사용할 수 있습니다."
                )
                body = (
                    "아래 ①에서 그래픽 어댑터를 바꿔 지정한 다음 ②를 누르고\n"
                    "프로그램을 다시 시작하십시오. 그래도 안 되면 그래픽\n"
                    "드라이버를 최신 버전으로 업데이트해 보십시오.\n"
                    "로그: %s" % startup_log_path()
                )
            else:
                headline = (
                    "3D Viewer를 이 PC에서 시작하지 못했습니다.\n"
                    "공구 리스트 생성, 복사, PDF 출력은 계속 사용할 수 있습니다.\n"
                    "로그: %s" % startup_log_path()
                )
                body = str(error or VIEWER_IMPORT_ERROR or "OpenGL viewer unavailable")

            message = QLabel(headline)
            message.setWordWrap(True)
            message.setStyleSheet("color: #8a3b00; font-weight: bold;")
            layout.addWidget(message)
            detail = QLabel(body)
            detail.setWordWrap(True)
            detail.setStyleSheet("color: #5a6577;")
            layout.addWidget(detail)

            if safe_mode:
                self.gpu_label = QLabel()
                self.gpu_label.setWordWrap(True)
                layout.addWidget(self.gpu_label)

                gpu_row = QHBoxLayout()
                gpu_row.setContentsMargins(0, 0, 0, 0)
                self.btn_gpu_high = QPushButton("① 고성능 그래픽(외장)으로 지정")
                self.btn_gpu_high.clicked.connect(
                    lambda: self._set_gpu_preference(GPU_PREFERENCE_HIGH_PERFORMANCE))
                gpu_row.addWidget(self.btn_gpu_high)
                self.btn_gpu_power = QPushButton("① 절전 그래픽(내장)으로 지정")
                self.btn_gpu_power.clicked.connect(
                    lambda: self._set_gpu_preference(GPU_PREFERENCE_POWER_SAVING))
                gpu_row.addWidget(self.btn_gpu_power)
                self.btn_gpu_auto = QPushButton("Windows 자동 선택으로 되돌리기")
                self.btn_gpu_auto.clicked.connect(lambda: self._set_gpu_preference(None))
                gpu_row.addWidget(self.btn_gpu_auto)
                gpu_row.addStretch()
                layout.addLayout(gpu_row)

                self.btn_retry = QPushButton("② 3D Viewer 다시 사용 (재시작 필요)")
                self.btn_retry.clicked.connect(self._retry_viewer)
                layout.addWidget(self.btn_retry, 0, Qt.AlignLeft)
                self._refresh_gpu_label()
            layout.addStretch()

        # ---------- 안전 모드: 그래픽 어댑터 지정 ----------
        GPU_PREFERENCE_NAMES = {
            GPU_PREFERENCE_HIGH_PERFORMANCE: "고성능(외장 GPU)",
            GPU_PREFERENCE_POWER_SAVING: "절전(내장 그래픽)",
        }

        def _refresh_gpu_label(self):
            current = read_gpu_preference()
            name = self.GPU_PREFERENCE_NAMES.get(current, "Windows 자동 선택")
            self.gpu_label.setText(
                "① 현재 이 프로그램의 그래픽 어댑터: %s\n"
                "    (Windows 설정 → 시스템 → 디스플레이 → 그래픽과 같은 설정입니다.\n"
                "     지금 로그인한 계정에 바로 적용됩니다.)" % name
            )

        def _set_gpu_preference(self, preference):
            if write_gpu_preference(preference):
                self._refresh_gpu_label()
                QMessageBox.information(
                    self, "그래픽 어댑터 지정",
                    "그래픽 어댑터를 '%s'(으)로 지정했습니다.\n\n"
                    "이어서 아래 ② 버튼을 누른 뒤 프로그램을 다시 시작하면\n"
                    "3D Viewer를 새 설정으로 시도합니다."
                    % self.GPU_PREFERENCE_NAMES.get(preference, "Windows 자동 선택")
                )
            else:
                QMessageBox.warning(
                    self, "그래픽 어댑터 지정",
                    "설정을 저장하지 못했습니다.\n"
                    "Windows 설정 → 시스템 → 디스플레이 → 그래픽에서\n"
                    "이 프로그램을 직접 추가해 지정해 주십시오.\n\n"
                    "프로그램 경로: %s" % current_executable_path()
                )

        def _retry_viewer(self):
            """안전 모드 해제 — 플래그만 지운다. 다음 실행에서 3D Viewer를
            다시 만들어 보고, 또 죽으면 그 다음 실행이 다시 안전 모드가 된다."""
            cleared = clear_viewer_safe_mode_flag()
            write_startup_log('Viewer safe mode cleared by user (ok=%s)' % cleared)
            if cleared:
                self.btn_retry.setEnabled(False)
                self.btn_retry.setText("다음 실행부터 3D Viewer를 다시 시도합니다")
                QMessageBox.information(
                    self, "3D Viewer 다시 사용",
                    "프로그램을 종료한 뒤 다시 실행하면 3D Viewer를 한 번 더 시도합니다."
                )
            else:
                QMessageBox.warning(
                    self, "3D Viewer 다시 사용",
                    "안전 모드 표시 파일을 지우지 못했습니다.\n다음 파일을 직접 삭제해 주세요:\n%s"
                    % viewer_safe_mode_flag_path()
                )

        def attach_tool_filter(self, list_widget):
            self.tool_filter_list = list_widget
            self.tool_filter_list.setSelectionMode(QAbstractItemView.MultiSelection)

        def clear(self):
            if self.tool_filter_list is not None:
                self.tool_filter_list.clear()

        def set_source_text(self, text, tool_name_map=None, tool_shape_map=None):
            if self.tool_filter_list is None:
                return False
            self.tool_filter_list.clear()
            for tool_no in sorted(set((tool_name_map or {}).values())):
                self.tool_filter_list.addItem(QListWidgetItem(str(tool_no)))
            return False

        def set_cursor_line(self, _line):
            return None

        def set_pg_match_mode(self, _enabled):
            # 폴백에서는 그릴 경로 자체가 없으므로 아무 일도 하지 않는다.
            return None

        def set_dark_mode(self, _enabled):
            # 폴백 화면은 3D를 그리지 않아 배경 전환이 필요 없다.
            return None

        def select_all_tools(self, selected):
            if self.tool_filter_list is None:
                return
            for index in range(self.tool_filter_list.count()):
                self.tool_filter_list.item(index).setSelected(bool(selected))

        def machine_types(self):
            return list(self.machine_specs.keys())

        def machine_spec(self, machine_type=None):
            machine_type = machine_type or self.current_machine_type
            return dict(self.machine_specs.get(machine_type, {}))

        def set_machine_type(self, machine_type, init_camera=False):
            if machine_type in self.machine_specs:
                self.current_machine_type = machine_type
                self.settings.setValue("machine_type", machine_type)

        def update_machine_spec(self, machine_type, specs):
            self.machine_specs[str(machine_type)] = {
                str(key): str(value).strip() for key, value in specs.items()
            }
            self.set_machine_type(str(machine_type))


    class SettingsDialog(QDialog):
        """v2.2.8: ⚙ 설정 창 — 툴패스 선 굵기, 마우스 감도, 방향 큐브 크기.

        값은 뷰어가 들고 저장한다. 감도·큐브는 뷰어의 기존 슬라이더(숨김)를
        그대로 움직여서, 저장·Alt+휠 연동 같은 기존 동작을 하나도 바꾸지 않는다.
        뷰어를 못 쓰는 환경(대체 위젯)에서는 항목을 끄고 이유를 보여 준다."""

        def __init__(self, app_window):
            super().__init__(app_window)
            self.app_window = app_window
            self.setWindowTitle('설정')
            self.setModal(False)
            self.setMinimumWidth(420)
            try:
                import nc_viewer_widget as viewer_module
            except Exception:  # noqa: BLE001 - 뷰어 의존 패키지가 없는 환경
                viewer_module = None
            self.viewer_module = viewer_module

            layout = QVBoxLayout(self)
            group = QGroupBox('Viewer 표시')
            form = QFormLayout(group)
            form.setSpacing(10)

            # 굵기별 미리보기 선을 붙인 드롭다운(사용자 요청: 굵기를 보고 고른다)
            self.line_width_combo = QComboBox()
            self.line_width_combo.setIconSize(QSize(64, 16))
            self.line_width_combo.setToolTip('Viewer 모드 툴패스 선 굵기 (기본 90% = 이전 버전 굵기)')
            steps = viewer_module.TOOLPATH_LINE_WIDTH_STEPS if viewer_module else ()
            default_pct = viewer_module.TOOLPATH_LINE_WIDTH_DEFAULT_PCT if viewer_module else 90
            for pct in steps:
                label = '%d%%' % pct + ('  (기본)' if pct == default_pct else '')
                self.line_width_combo.addItem(label, pct)
            self.line_width_combo.currentIndexChanged.connect(self._on_line_width_changed)
            form.addRow('툴패스 선 굵기', self.line_width_combo)

            self.sensitivity_slider, self.sensitivity_label = self._slider_row(
                form, '마우스 감도', 5, 200, '%d%%', self._on_sensitivity_changed)
            self.cube_slider, self.cube_label = self._slider_row(
                form, '방향 큐브 크기', 60, 240, '%dpx', self._on_cube_changed)
            layout.addWidget(group)

            # v2.6.0: 5축 재생 표시 — 화면 왼쪽 위 [>>] 안의 옵션과 같은 값이다.
            play_group = QGroupBox('Viewer 5축 · 재생 경로')
            play_form = QFormLayout(play_group)
            play_form.setSpacing(10)
            self.table_rotation_check = QCheckBox('테이블 회전 사용')
            self.table_rotation_check.setToolTip(
                '5축 재생 중 공구는 고정하고 소재·테이블과 축 원점 표기가 A/B/C 값만큼 돕니다.\n'
                '도는 속도는 아래 [회전축 속도]를 따릅니다. 화면 왼쪽 위 [>>]의 [테이블 회전]과 같은 값입니다.')
            self.table_rotation_check.toggled.connect(self._on_table_rotation_changed)
            play_form.addRow(self.table_rotation_check)
            self.trail_hide_check = QCheckBox('지난 경로 숨김')
            self.trail_hide_check.setToolTip('켜면 재생 중 지금 줄 기준 앞쪽 N블록의 경로만 보입니다.')
            self.trail_hide_check.toggled.connect(self._on_trail_hide_changed)
            play_form.addRow(self.trail_hide_check)
            self.trail_blocks_slider, self.trail_blocks_label = self._slider_row(
                play_form, '표시 블록 수',
                viewer_module.TRAIL_BLOCKS_MIN if viewer_module else 100,
                viewer_module.TRAIL_BLOCKS_MAX if viewer_module else 500,
                '%d', self._on_trail_blocks_changed)
            step = viewer_module.TRAIL_BLOCKS_STEP if viewer_module else 50
            self.trail_blocks_slider.setSingleStep(step)
            self.trail_blocks_slider.setPageStep(step)
            self.trail_blocks_slider.setTickInterval(step)
            self.trail_blocks_slider.setTickPosition(QSlider.TicksBelow)
            self.rotary_speed_slider, self.rotary_speed_label = self._slider_row(
                play_form, '회전축 속도 (A·B·C)',
                viewer_module.ROTARY_SPEED_MIN if viewer_module else 5,
                viewer_module.ROTARY_SPEED_MAX if viewer_module else 180,
                '%d°/초', self._on_rotary_speed_changed)
            rstep = viewer_module.ROTARY_SPEED_STEP if viewer_module else 5
            self.rotary_speed_slider.setSingleStep(rstep)
            self.rotary_speed_slider.setPageStep(rstep)
            self.rotary_speed_slider.setToolTip(
                'A·B·C 회전축을 한 번에 제어하는 속도(°/초). G0 인덱스 회전에만 적용하고,\n'
                '여러 축은 동시에 끝납니다. 회전이 끝나야 다음 줄로 넘어가며, G43.4 동시 5축은 재생을 따릅니다.')
            self.rotary_speed_label.setMinimumWidth(64)
            layout.addWidget(play_group)

            # v2.5.7: 상단바 숨김은 선택 기능(기본 꺼짐). 켜면 상단바 오른쪽에 숨김 버튼이 생기고 Ctrl+H가 동작한다.
            layout_group = QGroupBox('화면')
            layout_form = QVBoxLayout(layout_group)
            self.hide_top_bar_check = QCheckBox('상단바 숨김 기능 사용 (숨김 버튼, Ctrl+H)')
            self.hide_top_bar_check.setToolTip('켜면 상단바 오른쪽에 숨김 버튼이 나타납니다. 꺼 두면 숨김 버튼과 Ctrl+H는 없습니다.')
            self.hide_top_bar_check.setChecked(bool(getattr(app_window, 'top_bar_hide_enabled', False)))
            self.hide_top_bar_check.toggled.connect(app_window.set_top_bar_hide_enabled)
            layout_form.addWidget(self.hide_top_bar_check)
            layout.addWidget(layout_group)

            self.unavailable_label = QLabel('3D Viewer를 사용할 수 없어 이 항목들을 바꿀 수 없습니다.')
            self.unavailable_label.setWordWrap(True)
            self.unavailable_label.hide()
            layout.addWidget(self.unavailable_label)

            buttons = QHBoxLayout()
            self.reset_button = QPushButton('기본값으로')
            self.reset_button.clicked.connect(self.reset_defaults)
            buttons.addWidget(self.reset_button)
            buttons.addStretch()
            close_button = QPushButton('닫기')
            close_button.clicked.connect(self.close)
            buttons.addWidget(close_button)
            layout.addLayout(buttons)

            viewer = self._viewer()
            if viewer is not None:
                # Alt+휠처럼 설정 창 밖에서 바뀐 값도 열린 창에 따라오게 한다.
                viewer.sensitivity_slider.valueChanged.connect(self._sync_sensitivity_from_viewer)
                viewer.view_cube_size_slider.valueChanged.connect(self._sync_cube_from_viewer)
                if hasattr(viewer, 'view_options_changed'):
                    viewer.view_options_changed.connect(self._sync_play_options_from_viewer)
            self.refresh_previews()
            self.load_from_viewer()

        @staticmethod
        def _slider_row(form, title, minimum, maximum, value_format, slot):
            row = QHBoxLayout()
            slider = QSlider(Qt.Horizontal)
            slider.setRange(minimum, maximum)
            label = QLabel(value_format % minimum)
            label.setMinimumWidth(48)
            slider.valueChanged.connect(lambda value: label.setText(value_format % value))
            slider.valueChanged.connect(slot)
            row.addWidget(slider, 1)
            row.addWidget(label)
            form.addRow(title, row)
            return slider, label

        def _viewer(self):
            viewer = getattr(self.app_window, 'viewer', None)
            if self.viewer_module is None or not hasattr(viewer, 'set_toolpath_line_width_pct'):
                return None
            return viewer

        def refresh_previews(self):
            """드롭다운 미리보기 선을 현재 테마 글자색으로 다시 그린다."""
            if self.viewer_module is None:
                return
            color = self.app_window.theme['text']
            base = self.viewer_module.CUT_LINE_BASE_WIDTH
            for index in range(self.line_width_combo.count()):
                pct = self.line_width_combo.itemData(index)
                width = self.viewer_module.toolpath_line_width(base, pct)
                self.line_width_combo.setItemIcon(
                    index, QIcon(ui_icons.line_width_pixmap(width, color)))

        def load_from_viewer(self):
            with QSignalBlocker(self.hide_top_bar_check):
                self.hide_top_bar_check.setChecked(bool(getattr(self.app_window, 'top_bar_hide_enabled', False)))
            viewer = self._viewer()
            enabled = viewer is not None
            for widget in (self.line_width_combo, self.sensitivity_slider, self.cube_slider, self.reset_button,
                           self.table_rotation_check, self.trail_hide_check, self.trail_blocks_slider,
                           self.rotary_speed_slider):
                widget.setEnabled(enabled)
            self.unavailable_label.setVisible(not enabled)
            if not enabled:
                return
            with QSignalBlocker(self.line_width_combo):
                index = self.line_width_combo.findData(viewer.toolpath_line_width_pct)
                self.line_width_combo.setCurrentIndex(max(0, index))
            self._sync_sensitivity_from_viewer(viewer.sensitivity_slider.value())
            self._sync_cube_from_viewer(viewer.view_cube_size_slider.value())
            self._sync_play_options_from_viewer()

        def _sync_play_options_from_viewer(self):
            """화면 [>>]에서 바꾼 테이블 회전·지난 경로 숨김 값을 설정 창에 맞춘다."""
            viewer = self._viewer()
            if viewer is None or not hasattr(viewer, 'trail_blocks'):
                return
            with QSignalBlocker(self.table_rotation_check):
                self.table_rotation_check.setChecked(bool(viewer.table_rotation_on))
            with QSignalBlocker(self.trail_hide_check):
                self.trail_hide_check.setChecked(bool(viewer.trail_hide_on))
            with QSignalBlocker(self.trail_blocks_slider):
                self.trail_blocks_slider.setValue(viewer.trail_blocks)
            self.trail_blocks_label.setText('%d' % viewer.trail_blocks)
            self.trail_blocks_slider.setEnabled(bool(viewer.trail_hide_on))
            self.trail_blocks_label.setEnabled(bool(viewer.trail_hide_on))
            with QSignalBlocker(self.rotary_speed_slider):
                self.rotary_speed_slider.setValue(viewer.rotary_speed)
            self.rotary_speed_label.setText('%d°/초' % viewer.rotary_speed)

        def _on_rotary_speed_changed(self, value):
            viewer = self._viewer()
            if viewer is None or self.viewer_module is None:
                return
            snapped = self.viewer_module.clamp_rotary_speed(value)
            if snapped != value:
                with QSignalBlocker(self.rotary_speed_slider):
                    self.rotary_speed_slider.setValue(snapped)
                self.rotary_speed_label.setText('%d°/초' % snapped)
            viewer.set_rotary_speed(snapped)

        def _on_table_rotation_changed(self, checked):
            viewer = self._viewer()
            if viewer is not None:
                viewer.set_table_rotation(checked)

        def _on_trail_hide_changed(self, checked):
            viewer = self._viewer()
            if viewer is not None:
                viewer.set_trail_hide(checked)

        def _on_trail_blocks_changed(self, value):
            viewer = self._viewer()
            if viewer is None or self.viewer_module is None:
                return
            snapped = self.viewer_module.clamp_trail_blocks(value)
            if snapped != value:
                with QSignalBlocker(self.trail_blocks_slider):
                    self.trail_blocks_slider.setValue(snapped)
                self.trail_blocks_label.setText('%d' % snapped)
            viewer.set_trail_blocks(snapped)

        def _sync_sensitivity_from_viewer(self, value):
            with QSignalBlocker(self.sensitivity_slider):
                self.sensitivity_slider.setValue(value)
            self.sensitivity_label.setText('%d%%' % value)

        def _sync_cube_from_viewer(self, value):
            with QSignalBlocker(self.cube_slider):
                self.cube_slider.setValue(value)
            self.cube_label.setText('%dpx' % value)

        def _on_line_width_changed(self, _index):
            viewer = self._viewer()
            pct = self.line_width_combo.currentData()
            if viewer is not None and pct is not None:
                viewer.set_toolpath_line_width_pct(pct)

        def _on_sensitivity_changed(self, value):
            viewer = self._viewer()
            if viewer is not None:
                viewer.sensitivity_slider.setValue(value)

        def _on_cube_changed(self, value):
            viewer = self._viewer()
            if viewer is not None:
                viewer.view_cube_size_slider.setValue(value)

        def reset_defaults(self):
            viewer = self._viewer()
            if viewer is None:
                return
            module = self.viewer_module
            self.line_width_combo.setCurrentIndex(
                self.line_width_combo.findData(module.TOOLPATH_LINE_WIDTH_DEFAULT_PCT))
            self.sensitivity_slider.setValue(round(module.DEFAULT_NAVIGATION_SENSITIVITY * 100))
            self.cube_slider.setValue(module.DEFAULT_VIEW_CUBE_SIZE)
            viewer.set_table_rotation(True)
            viewer.set_trail_hide(False)
            viewer.set_trail_blocks(module.TRAIL_BLOCKS_DEFAULT)
            viewer.set_rotary_speed(module.ROTARY_SPEED_DEFAULT)


    class App(QMainWindow):
        def __init__(self, _root=None):
            super().__init__()
            self.name_types = load_name_types()
            # v2.1.0: 선반 인서트별 R/T/PITCH·종류/방향 직접 입력 저장값(이름→TYPE 변환표와
            # 같은 사용자 설정 폴더). 테스트처럼 _root를 주면 그 폴더에 둔다.
            store_dir = Path(_root) if _root is not None else settings_path().parent
            self.lathe_store = lathe_insert_spec.LatheSpecStore(
                lathe_insert_spec.specs_path(store_dir))
            self.holder_specs_path = nc_holder.holder_specs_path(store_dir)
            self._lathe_notice = ''
            self.metadata = {key: '' for key in METADATA_ALIASES}
            self.current_file_path = None
            self.current_mode = 'tool'
            self._last_parsed_source = None
            self._last_parsed_lathe = False
            self._last_parsed_rows = []
            self._last_parsed_metadata = {key: '' for key in METADATA_ALIASES}
            # v1.6.6: 선반 툴리스트는 INSERT/홀더 문구가 고정폭(LATHE_COL_WIDTH)
            # 보다 길어 말줄임이 나던 문제 — 실제 표시 중인 행 내용 폭을 재서
            # 그때그때 넓힌다(run()에서 갱신). 비어 있으면 고정폭으로 되돌아감.
            self._lathe_dynamic_col_width = {}
            self._mill_remark_width = COL_WIDTH['REMARK']
            # v2.2.7: 편집 모드. 앱은 항상 읽기 모드로 시작한다(상태를 저장하지 않는다).
            self.edit_mode = False
            self._file_encoding = 'utf-8'
            self._file_newline = '\n'
            self._file_lossy = False
            self._edit_merged = False
            self._saved_text = ''
            self._table_manually_edited = False
            self._edit_refresh_paused = False
            self.edit_refresh_timer = QTimer(self)
            self.edit_refresh_timer.setSingleShot(True)
            self.edit_refresh_timer.timeout.connect(self._apply_edit_refresh)
            self.viewer_update_timer = QTimer(self)
            self.viewer_update_timer.setSingleShot(True)
            self.viewer_update_timer.timeout.connect(self.sync_viewer_from_source)
            # v2.3.3: 읽어 들인 파일이 바깥(CAM 재출력·다른 편집기)에서 바뀌면 다시
            # 불러올지 묻는다. _file_sources는 지금 프로그램 내용을 만든 파일들(읽은 순서),
            # _file_known_digest는 그 파일들로 만든 내용의 해시다.
            self._file_sources = []
            self._file_sources_first_raw = True
            self._file_known_digest = None
            self._file_ignored_digest = None
            self._file_stamps = {}
            self._file_prompt_open = False
            self._file_missing_notified = False
            self.file_watcher = QFileSystemWatcher(self)
            self.file_watcher.fileChanged.connect(self._on_watched_file_changed)
            self.file_change_timer = QTimer(self)
            self.file_change_timer.setSingleShot(True)
            self.file_change_timer.setInterval(FILE_CHANGE_SETTLE_MS)
            self.file_change_timer.timeout.connect(self.check_file_sources_changed)
            self._gl_info_logged = False
            if _root is None:
                self.layout_settings = QSettings('NC Tool List', 'MainWindow')
            else:
                self.layout_settings = QSettings(str(Path(_root) / 'ui_layout.ini'), QSettings.IniFormat)
            # PG 매칭 자동 재생: 50ms(20Hz) 고정 틱으로 배속과 무관하게 화면 갱신
            # 빈도를 일정하게 유지하고, 한 틱에 여러 줄을 건너뛰어 배속을 맞춘다.
            self.play_timer = QTimer(self)
            self.play_timer.setInterval(50)
            self.play_timer.timeout.connect(self._playback_tick)
            self.play_speed = self._load_playback_speed()
            self._play_carry = 0.0
            self._play_clock = None       # 앞 틱의 시각(v3.3.0)
            # v2.2.5: G4 휴즈 줄에서 실제로 멈춰 있을 남은 시간(초). 배속과
            # 무관하게 지령 시간 그대로 멈춘다(G4 X1.0/P1000 = 1초, P500 = 0.5초).
            self._dwell_remaining = 0.0
            # v1.7.6: 재생/방향키가 실제로 진행 중인 "실행 순서(seq)" 위치.
            # M98/M99 서브프로그램 확장이 있으면 문서 줄번호와 더 이상
            # 같지 않다(플랜 §3.2). _goto_seq()가 이 값과 에디터 커서를
            # 함께 옮기고, source_cursor_changed()는 그 이동 중에는
            # (_seq_driven=True) 재동기화를 건너뛴다.
            self.playback_seq = 0
            self._seq_driven = False
            self._search_status_error = False
            # v1.7.9: 최소화된 창을 되살릴 때 최대화 이력대로 복원하기 위한
            # 기록(bring_window_to_front). 기본 실행이 항상 최대화(v1.7.3)라
            # 초기값도 True — changeEvent()가 실제 상태 변화마다 갱신한다.
            self._restore_maximized = True

            # 다크모드: _build_ui()가 위젯을 만들 때부터 올바른 색을 쓰도록
            # UI 생성 전에 테마를 먼저 정한다. 큐브 크기 슬라이더 옆 토글
            # 버튼(뷰어 쪽)이 실제 전환을 담당한다.
            self.theme_name = 'dark' if self._load_dark_mode() else 'light'
            self.theme = THEMES[self.theme_name]

            self.setWindowTitle('%s v%s' % (APP_NAME, APP_VERSION))
            self.resize(sum(MAIN_SPLITTER_INITIAL_SIZES), 760)
            self.set_window_icon()
            # v2.2.8: ⚙ 설정 창(모달 아님) — 처음 열 때 만들고 다시 쓴다.
            self._settings_dialog = None
            self._build_ui()
            self._install_shortcuts()
            self.apply_theme(self.theme_name)
            # v1.7.3: 기본 프로그램은 항상 최대화로 연다(사용자 요청) —
            # 이전에는 저장된 창 기하가 없을 때만 최대화했다. 스플리터
            # 비율/저장된 창 크기(사용자가 최대화를 풀었을 때를 위한 값)는
            # restore_layout_settings()가 그대로 복원하고, 최대화만 항상
            # 뒤이어 예약한다.
            self.restore_layout_settings()
            # v2.5.6: 지난번에 상단바를 숨겼으면 그대로 시작한다.
            if self.top_bar_hide_enabled and self._as_bool_setting(
                    self.layout_settings.value('top_bar_hidden', False), False):
                self.set_top_bar_hidden(True, save=False)
            QTimer.singleShot(0, self.showMaximized)
            # v2.2.8: Windows는 프로세스의 첫 ShowWindow에 바로가기/실행 측의 창 상태를
            # 덮어쓸 수 있다. 창이 뜬 직후 실제 상태를 한 번 더 보고 최대화를 확정한다.
            QTimer.singleShot(STARTUP_MAXIMIZE_RECHECK_MS, self._ensure_maximized_on_start)
            # 창이 실제로 화면에 올라온 뒤 GL 컨텍스트를 확정한다. 이 호출이
            # 돌아오면 그래픽 안전 모드 감시 구간이 닫힌다(confirm_gl_healthy).
            QTimer.singleShot(GL_HEALTH_CHECK_DELAY_MS, self.confirm_gl_healthy)

            # v1.8.0: 라이선스 — 켜 둔 채로 사용 기한이 지나는지 1시간마다
            # 확인한다(결정 C). 시작 시점 검증은 main()의 run_license_gate()가
            # 이미 마쳤으므로(그 결과로 만료 임박 안내도 main()에서 한 번
            # 띄운다), 여기서는 실행 "중" 재확인 타이머만 둔다. 이 타이머는
            # 실제로 1시간이 지나야 발동하므로 테스트의 processEvents()로는
            # 절대 저절로 실행되지 않는다 — QTimer.singleShot(0, ...)처럼
            # 즉시 큐에 들어가는 방식은 기존 테스트(App() 생성 직후
            # processEvents() 호출)에서 라이선스 없음 모달을 띄워 멈추게
            # 만들므로 여기서는 쓰지 않는다.
            self._license_check_timer = QTimer(self)
            self._license_check_timer.setInterval(60 * 60 * 1000)
            self._license_check_timer.timeout.connect(self._recheck_license)
            self._license_check_timer.start()


        def _recheck_license(self):
            status = current_license_status()
            if not status.ok:
                QMessageBox.critical(self, '라이선스 만료', status.message)
                QApplication.instance().quit()
                return
            self.update_title_for_license(status)
            self._maybe_show_license_expiry_notice(status)

        def update_title_for_license(self, status):
            """v1.8.1: 체험판 사용 중에는 남은 일수를 제목 표시줄에 덧붙인다
            (결정 D). main()과 1시간 주기 재확인에서만 부르고, __init__의
            기본 제목은 그대로 둔다 — App()을 직접 만드는 기존 테스트는
            main()을 거치지 않으므로 영향이 없다."""
            if getattr(status, 'trial', False) and status.reason in ('trial', 'trial_started'):
                self.setWindowTitle('%s v%s — 체험판 (남은 %d일)' % (APP_NAME, APP_VERSION, status.days_left))
            else:
                self.setWindowTitle('%s v%s' % (APP_NAME, APP_VERSION))

        def _maybe_show_license_expiry_notice(self, status):
            if not sumpath_license.is_expiry_notice_due(status.license, status.days_left):
                return
            state = sumpath_license.load_license_state()
            today_str = date.today().isoformat()
            if state.get('last_notice_date') == today_str:
                return
            # 체험판은 라이선스 파일이 없어 status.license가 None이다 —
            # 종료일은 남은 일수로 계산한다.
            if status.license is None:
                trial_until = date.fromordinal(date.today().toordinal() + status.days_left)
                title = '체험판 만료 예정'
                text = '체험 기간이 %d일 남았습니다. (체험 종료일: %s)' % (
                    status.days_left, trial_until.isoformat(),
                )
            else:
                title = '라이선스 만료 예정'
                text = '라이선스 사용 기한이 %d일 남았습니다. (사용 기한: %s)' % (
                    status.days_left, status.license.get('valid_until'),
                )
            QMessageBox.information(self, title, text)
            state['last_notice_date'] = today_str
            sumpath_license.save_license_state(state)


        def _create_viewer(self):
            if NCViewerWidget is None:
                return ViewerFallbackWidget(VIEWER_IMPORT_ERROR, self)
            if viewer_safe_mode_active():
                # 지난 실행이 GL 초기화 구간에서 죽었다. 같은 일을 반복하면
                # 이번에도 창이 뜨기 전에 죽으므로, 뷰어를 아예 만들지 않는다.
                write_startup_log(
                    'Viewer safe mode: %d consecutive runs died during GL init (flag: %s)'
                    % (viewer_gl_strike_count(), viewer_safe_mode_flag_path())
                )
                return ViewerFallbackWidget(None, self, safe_mode=True)
            mark_viewer_gl_pending()
            try:
                return NCViewerWidget(self)
            except Exception as error:
                write_startup_log('Viewer startup failed: %s\n%s' % (error, traceback.format_exc()))
                # 파이썬 예외로 잡혔다는 것은 드라이버가 프로세스를 죽이지
                # 않았다는 뜻이다. 안전 모드로 넘길 사안이 아니므로 플래그를
                # 지우고, 평소처럼 대체 위젯을 보여 준다.
                clear_viewer_safe_mode_flag()
                return ViewerFallbackWidget(error, self)

        def confirm_gl_healthy(self):
            """창이 뜬 직후 GL 컨텍스트를 실제로 한 번 만들어 본다(v1.8.3).

            뷰어 모드에 들어가야만 GL이 초기화되면 감시 구간이 프로그램
            수명 내내 열려 있게 되고, 뷰어와 무관한 크래시까지 안전 모드로
            오인하게 된다. 시작 직후 여기서 컨텍스트를 확정해 두면 감시
            구간이 기동 몇 백 ms로 좁아지고, 덤으로 vendor/renderer 줄이
            (뷰어 모드에 한 번도 안 들어간 실행에서도) 항상 로그에 남는다.
            """
            if getattr(self.viewer, 'safe_mode', False):
                # 안전 모드로 뜬 실행이다. 이번엔 GL을 아예 건드리지 않았으므로
                # "GL이 멀쩡하다"는 근거가 없다. 여기서 플래그를 지우면 다음
                # 실행이 또 죽고 그 다음이 안전 모드가 되는 무한 반복이 된다.
                # 해제는 사용자가 재시도 버튼을 누를 때만 한다.
                return
            self.log_gl_info()
            clear_viewer_safe_mode_flag()

        def log_gl_info(self):
            """Record the live GL context once; the packaged app has no console."""
            if self._gl_info_logged:
                return
            self._gl_info_logged = True
            view = getattr(self.viewer, 'gl_view', None)
            if view is None:
                return
            try:
                from OpenGL.GL import glGetString, GL_RENDERER, GL_VENDOR, GL_VERSION
                view.makeCurrent()
                try:
                    values = []
                    for label, token in (('vendor', GL_VENDOR), ('renderer', GL_RENDERER),
                                         ('version', GL_VERSION)):
                        value = glGetString(token)
                        values.append('%s=%s' % (
                            label, value.decode('utf-8', 'replace') if isinstance(value, bytes) else value
                        ))
                    write_startup_log('OpenGL ' + ' '.join(values))
                finally:
                    view.doneCurrent()
            except Exception as error:
                write_startup_log('OpenGL context unavailable: %r' % (error,))

        # ---------- 다크모드 ----------
        def _load_dark_mode(self):
            # v1.6.0: 최초 실행(저장된 설정 없음) 시 다크모드를 기본값으로 시작한다.
            raw = self.layout_settings.value('dark_mode', True)
            if isinstance(raw, str):
                return raw.strip().lower() in ('1', 'true', 'yes')
            return bool(raw)

        def toggle_dark_mode(self, enabled):
            self.apply_theme('dark' if enabled else 'light')

        def apply_theme(self, name):
            """전체 앱 배색을 전환한다. QApplication 전역 스타일시트로 기본
            위젯들을 칠하고, 하드코딩된 색을 쓰던 개별 위젯들을 다시 그린다."""
            self.theme_name = name
            self.theme = THEMES[name]
            self.layout_settings.setValue('dark_mode', name == 'dark')

            app_instance = QApplication.instance()
            if app_instance is not None:
                app_instance.setStyleSheet(self._build_global_stylesheet(self.theme))

            self._apply_widget_themes()
            # 상태에 따라 달라지는 스타일은 해당 상태를 그대로 다시 넣어 갱신한다.
            self._style_mode_buttons()
            if hasattr(self, 'machine_panel_toggle'):
                self._style_machine_toggle()
            if hasattr(self, 'search_status'):
                self.set_search_status(self.search_status.text(), self._search_status_error)
            if hasattr(self, 'viewer') and hasattr(self.viewer, 'set_dark_mode'):
                self.viewer.set_dark_mode(name == 'dark')
            self._highlight_current_line()
            if hasattr(self, 'nc_highlighter'):
                self.nc_highlighter.set_theme(self.theme)
            self._apply_edit_mode_style()
            if self._settings_dialog is not None:
                self._settings_dialog.refresh_previews()
            self._update_program_pane_min_width()

        def _update_program_pane_min_width(self):
            """v2.2.8: 공정 필터 줄 버튼에 아이콘이 붙어, 화면 배율이 크면(150% 등) 고정
            최소 폭(520px)에서 버튼 글자가 잘렸다. 실제로 필요한 폭을 재서 최소 폭을
            그만큼 늘린다(100% 배율에서는 520px 그대로).

            버튼 여백은 전역 스타일시트가 정하므로 테마를 적용한 뒤에 잰다. 필터 패널은
            툴리스트 모드에서 숨겨지지만, 모드를 바꿀 때 패널 폭이 튀지 않게 항상 기준으로 쓴다."""
            filter_layout = self.filter_panel.layout()
            for index in range(filter_layout.count()):
                row = filter_layout.itemAt(index).layout()
                if row is not None:
                    row.invalidate()
            filter_layout.invalidate()
            margins = self.program_panel.layout().contentsMargins()
            needed = filter_layout.minimumSize().width() + margins.left() + margins.right()
            self.program_panel.setMinimumWidth(max(PROGRAM_PANE_MIN_WIDTH, needed))

        @staticmethod
        def _build_global_stylesheet(t):
            """QMainWindow/QDialog를 포함한 기본 위젯 전체에 적용되는 전역
            스타일시트. 개별 위젯의 setStyleSheet() 인스턴스 지정값이 항상
            우선하므로, 아래 규칙은 그 값이 없는 속성에만 실제로 적용된다."""
            t = dict(t, table_cell_padding=TABLE_CELL_PADDING_PX)
            return (
                'QMainWindow, QWidget, QDialog { background: %(window_bg)s; color: %(text)s; }'
                'QLabel { color: %(text)s; }'
                'QPlainTextEdit, QTextEdit, QLineEdit {'
                ' background: %(editor_bg)s; color: %(editor_text)s; border: 1px solid %(border)s; }'
                'QPushButton {'
                ' background: %(panel_bg)s; color: %(text)s; border: 1px solid %(border)s;'
                ' border-radius: 3px; padding: 4px 8px; }'
                'QPushButton:hover { background: %(list_hover)s; }'
                'QPushButton:disabled { color: %(faint_text)s; }'
                'QComboBox {'
                ' background: %(editor_bg)s; color: %(editor_text)s; border: 1px solid %(border)s; }'
                'QComboBox QAbstractItemView {'
                ' background: %(editor_bg)s; color: %(editor_text)s;'
                ' selection-background-color: %(list_selected_bg)s; selection-color: %(list_selected_text)s; }'
                'QCheckBox { color: %(text)s; }'
                'QGroupBox { color: %(text)s; }'
                'QTableWidget {'
                ' background: %(list_bg)s; color: %(list_text)s; gridline-color: %(border)s;'
                ' alternate-background-color: %(list_hover)s;'
                ' selection-background-color: %(list_selected_bg)s; selection-color: %(list_selected_text)s; }'
                'QTableWidget::item { padding: 0 %(table_cell_padding)dpx; }'
                'QHeaderView::section {'
                ' background: %(panel_bg)s; color: %(text)s; border: 1px solid %(border)s; padding: 3px; }'
                'QListWidget { background: %(list_bg)s; color: %(list_text)s; border: 1px solid %(border)s; }'
                'QSplitter::handle { background: %(border)s; }'
            ) % t

        def _apply_widget_themes(self):
            """하드코딩된 인라인 색을 쓰던 각 위젯을 현재 self.theme 값으로 다시 칠한다."""
            self._style_top_bar(self.top_bar)
            self.top_bar_edge.set_color(self.theme['faint_text'])
            self.program_no_label.setStyleSheet('color: %s;' % self.theme['muted_text'])
            # v2.5.6: 한 곳만 진하게 — 실행 버튼만 강조색으로 채운다.
            self.run_button.setStyleSheet(
                'background: %s; color: %s; padding: 5px 9px; border: 1px solid transparent; border-radius: 6px;'
                % (self.theme['accent'], self.theme['accent_text']))
            self._style_export_buttons()
            self._style_neutral_button(self.machine_save_button)
            for unit_label in getattr(self, '_machine_unit_labels', []):
                self._style_muted(unit_label)
            self._style_groupbox_border(self.machine_settings_panel)
            self._style_tool_filter_list(self.tool_filter)
            self.pg_match_check.setStyleSheet(pg_match_checkbox_style(self.theme))
            self._style_info_panel(self.metadata_summary)
            self._style_muted(self.count)
            self._style_muted(self.machine_settings_status)
            self._style_faint(self.tool_panel_hint)

        def _style_muted(self, widget):
            widget.setStyleSheet('color: %s;' % self.theme['muted_text'])

        def _style_faint(self, widget):
            widget.setStyleSheet('color: %s;' % self.theme['faint_text'])

        def _style_accent_button(self, widget):
            widget.setStyleSheet(
                'background: %s; color: %s; padding: 5px 9px;'
                % (self.theme['accent'], self.theme['accent_text'])
            )

        def _style_export_buttons(self):
            """v2.6.9: 공구 리스트 줄 버튼 위계 — PDF 출력만 채움, 표 복사는 테두리, 나머지 편집 버튼은 투명."""
            t = self.theme
            ghost = ('QPushButton { background: transparent; color: %(text)s; border: 1px solid transparent;'
                     ' border-radius: 8px; padding: 5px 10px; min-height: 22px; }'
                     'QPushButton:hover { background: %(toolbar_hover)s; }'
                     'QPushButton:pressed { background: %(toolbar_active)s; }') % t
            for button in getattr(self, '_ghost_buttons', []):
                button.setStyleSheet(ghost)
            outline = (
                'QPushButton { background: transparent; color: %(text)s; border: 1px solid %(border_strong)s;'
                ' border-radius: 8px; padding: 5px 12px; min-height: 22px; }'
                'QPushButton:hover { background: %(toolbar_hover)s; }'
                'QPushButton:pressed { background: %(toolbar_active)s; }') % t
            self.copy_button.setStyleSheet(outline)
            self.catia_button.setStyleSheet(outline)
            self.pdf_button.setStyleSheet(
                'QPushButton { background: %(primary_button)s; color: %(primary_button_text)s;'
                ' border: 1px solid %(primary_button)s; border-radius: 8px; padding: 5px 12px; min-height: 22px; }'
                'QPushButton:hover { background: %(primary_hover)s; border-color: %(primary_hover)s; }' % t)
            sep = getattr(self, '_rbar_separator', None)
            if sep is not None:
                sep.setStyleSheet('background: %s; border: none;' % t['border'])


        def _style_success_button(self, widget):
            widget.setStyleSheet(
                'background: %s; color: %s; padding: 5px 9px;'
                % (self.theme['success'], self.theme['success_text'])
            )


        def _style_neutral_button(self, widget):
            widget.setStyleSheet(
                'background: %s; color: %s; padding: 5px 9px;'
                % (self.theme['neutral_button'], self.theme['neutral_button_text'])
            )

        def _style_info_panel(self, widget):
            widget.setStyleSheet(
                'background: %s; color: %s; padding: 4px 6px;'
                % (self.theme['info_bg'], self.theme['info_text'])
            )

        def _style_groupbox_border(self, widget):
            widget.setStyleSheet(
                'QGroupBox { border: 1px solid %s; border-radius: 4px; margin-top: 0px; }'
                % self.theme['border']
            )

        def _style_tool_filter_list(self, widget):
            t = self.theme
            # v2.6.4: 선택한 공정은 옅은 강조색 면 + 왼쪽 강조색 막대(꽉 찬 파랑 대신), 글자는 그대로.
            widget.setStyleSheet(
                'QListWidget { background: %s; border: 1px solid %s; border-radius: 6px; }'
                'QListWidget::item { padding: 5px 6px; color: %s; border-left: 3px solid transparent; }'
                'QListWidget::item:hover { background: %s; }'
                'QListWidget::item:selected { background: %s; color: %s; border-left: 3px solid %s; }'
                % (t['list_bg'], t['border'], t['list_text'], t['list_hover'],
                   _rgba(t['accent'], 46 if _is_dark(t) else 31), t['list_text'], t['accent'])
            )

        def _build_ui(self):
            kfont = QFont('맑은 고딕', 10)
            mono = QFont('Consolas', 10)

            central = QWidget()
            root_layout = QVBoxLayout(central)
            root_layout.setContentsMargins(0, 0, 0, 0)
            root_layout.setSpacing(0)
            self.setCentralWidget(central)

            # v2.5.6: 제목 줄과 아이콘 툴바를 한 줄로 합친다(사용자 승인 시안, 흑연색).
            # [제목][프로그램 번호] | [파일 · 편집 · 산출 · 화면 모드 …] | [설정][도움말][About][다크][숨김]
            # 숨김 버튼은 항상 맨 오른쪽에 고정이라 창이 좁아져도 밖으로 나가지 않는다
            # (폭이 모자라면 글자를 줄이고 아이콘만 둔다 — _update_top_bar_density).
            self.top_bar = QWidget()
            self.top_bar.setObjectName('topBar')
            self.top_bar.setAttribute(Qt.WA_StyledBackground, True)
            self.top_bar.setFixedHeight(TOP_BAR_HEIGHT_PX)
            self._top_bar_height = TOP_BAR_HEIGHT_PX
            # v2.5.7: 모든 버튼에 이름을 보이고, 폭이 모자라면 툴바를 둘째 줄로 내린다(글자를 줄이지 않는다).
            bar_outer = QVBoxLayout(self.top_bar)
            bar_outer.setContentsMargins(0, 0, 0, 0)
            bar_outer.setSpacing(0)
            self.top_row1 = QWidget()
            self.top_row1.setFixedHeight(TOP_BAR_HEIGHT_PX)
            self.top_row2 = QWidget()
            self.top_row2.setFixedHeight(TOP_BAR_ROW2_PX)
            self.top_row2.hide()
            self._row2_layout = QHBoxLayout(self.top_row2)
            self._row2_layout.setContentsMargins(12, 0, 8, 4)
            self._row2_layout.setSpacing(0)
            bar_outer.addWidget(self.top_row1)
            bar_outer.addWidget(self.top_row2)
            top_layout = QHBoxLayout(self.top_row1)
            top_layout.setContentsMargins(12, 4, 8, 4)
            top_layout.setSpacing(4)
            self._top_layout = top_layout
            self._top_bar_two_rows = False
            self.top_bar_hide_enabled = self._as_bool_setting(
                self.layout_settings.value('top_bar_hide_enabled', False), False)
            self.title_label = QLabel('%s v%s' % (APP_NAME, APP_VERSION))
            self.title_label.setFont(QFont('맑은 고딕', 11, QFont.DemiBold))
            top_layout.addWidget(self.title_label)
            top_layout.addSpacing(12)

            # v1.7.3: 좌상단에 지금 운용 중인 프로그램 번호를 표기(사용자
            # 요청) — 제목 바로 옆, 선반/밀링 공통. run()/clear()에서
            # update_program_no_label()이 채우거나 비운다.
            self.program_no_label = QLabel('')
            self.program_no_label.setFont(QFont('맑은 고딕', 10))
            top_layout.addWidget(self.program_no_label)
            top_layout.addSpacing(8)

            # v2.2.8: 테마가 바뀌면 다시 그릴 아이콘 목록 —
            # (버튼, 아이콘 이름, 테마 색 키, 크기). _refresh_icons()가 쓴다.
            self._themed_icons = []

            self.main_toolbar = QWidget()
            self.main_toolbar.setObjectName('mainToolbar')
            toolbar_layout = QHBoxLayout(self.main_toolbar)
            toolbar_layout.setContentsMargins(0, 0, 0, 0)
            toolbar_layout.setSpacing(2)
            self._toolbar_layout = toolbar_layout  # 테스트에서 버튼 순서를 확인하는 용도
            icon_only = None  # v2.5.7: 아이콘만 두는 버튼은 없다(모든 버튼에 이름이 보인다)

            self.btn_open_file = self._make_tool_button('파일 열기', 'folder_open', self.open_file,
                                                        'NC 프로그램 파일 열기')
            self.btn_add_program = self._make_tool_button('PG ADD', 'folder_add', self.open_add_program_files,
                                                          '여러 프로그램 파일을 지금 프로그램 뒤에 이어 붙이기',
                                                          style=icon_only)
            self.btn_example = self._make_tool_button('예제', 'document', self.load_example,
                                                      '예제 프로그램 불러오기', style=icon_only)
            self.btn_clear = self._make_tool_button('지우기', 'eraser', self.clear,
                                                    '프로그램과 공구 리스트 지우기', style=icon_only)
            self._add_toolbar_group(toolbar_layout, (
                self.btn_open_file, self.btn_add_program, self.btn_example, self.btn_clear,
            ))

            # v2.3.10: 장비 / 정지 옵션 / 소재 아이콘은 상단 툴바, 편집 모드 앞에 둔다
            # (Viewer 모드에서만 보인다 — set_mode).
            self.btn_machine = self._make_tool_button(
                '장비', 'machine', lambda: None, '장비 타입 및 스펙 설정', style=icon_only)
            self.btn_machine.setPopupMode(QToolButton.InstantPopup)
            self.stock_button = self._make_tool_button(
                '소재', 'stock', self.open_stock_dialog, '소재(STOCK) 설정과 가공 형상 시뮬레이션', style=icon_only)
            # v2.4.6: [소재] 옆에 [소재 지우기] — 적용한 소재와 가공 형상을 지운다.
            self.stock_clear_button = self._make_tool_button(
                '소재 지우기', 'stock_clear', self.clear_stock, '적용한 소재와 가공 형상 시뮬레이션 지우기',
                style=icon_only)
            viewer_separator = self._add_toolbar_group(toolbar_layout, (
                self.btn_machine, self.stock_button, self.stock_clear_button,
            ))
            self._viewer_only_toolbar = [self.btn_machine, self.stock_button,
                                         self.stock_clear_button, viewer_separator]

            self.btn_edit_mode = self._make_tool_button(
                '편집 모드', 'pencil', self.toggle_edit_mode, '편집 모드 켜기/끄기 (비밀번호)', checkable=True)
            self.btn_edit_save = self._make_tool_button('저장', 'save', self.save_edit, '저장 (Ctrl+S)',
                                                        style=icon_only)
            self.btn_edit_save.hide()
            self.btn_edit_password = self._make_tool_button(
                '비밀번호', 'key', self.change_edit_password, '편집 모드 비밀번호 변경', style=icon_only)
            self.btn_edit_password.hide()
            self._add_toolbar_group(toolbar_layout, (
                self.btn_edit_mode, self.btn_edit_save, self.btn_edit_password,
            ))

            self.run_button = self._make_tool_button(
                'Tool List', 'run', self.run, '공구 리스트 산출', color_key='accent_text')
            self.run_button.setMinimumWidth(84)
            self._add_toolbar_group(toolbar_layout, (self.run_button,))

            self.btn_tool_mode = self._make_tool_button(
                '툴리스트 산출', 'table', lambda: self.set_mode('tool'), '툴리스트 산출 모드', checkable=True)
            self.btn_viewer_mode = self._make_tool_button(
                'Viewer', 'toolpath', lambda: self.set_mode('viewer'), 'Viewer 모드 (3D 공구 경로)',
                checkable=True)
            self._add_toolbar_group(toolbar_layout, (self.btn_tool_mode, self.btn_viewer_mode), separator=False)
            toolbar_layout.addStretch()
            top_layout.addWidget(self.main_toolbar, 1)
            self.main_toolbar.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            self._toolbar_slot = top_layout.indexOf(self.main_toolbar)
            # 둘째 줄일 때 보조 버튼을 오른쪽으로 미는 빈 칸(한 줄일 땐 숨김)
            self._top_spacer = QWidget()
            self._top_spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
            self._top_spacer.hide()
            top_layout.insertWidget(self._toolbar_slot + 1, self._top_spacer, 1)

            # 오른쪽 끝: 보조 버튼(아이콘만, 마우스를 올리면 설명) + 다크모드 + 숨김
            utility_font = QFont('맑은 고딕', 10)
            self.btn_settings = self._make_tool_button(
                '설정', 'gear', self.show_settings, '설정 — 툴패스 선 굵기, 마우스 감도, 방향 큐브 크기',
                font=utility_font, icon_size=self.HEADER_ICON_PX, style=icon_only,
            )
            # v1.6.1: 단축키 및 유용한 기능을 설명하는 도움말 팝업.
            self.btn_help = self._make_tool_button(
                '도움말', 'help', self.show_help, '단축키와 기능 설명',
                font=utility_font, icon_size=self.HEADER_ICON_PX, style=icon_only,
            )
            self.btn_about = self._make_tool_button(
                'About', 'info', self.show_about, '프로그램 정보, 업데이트, 라이선스',
                font=utility_font, icon_size=self.HEADER_ICON_PX, style=icon_only,
            )
            for button in (self.btn_settings, self.btn_help, self.btn_about):
                top_layout.addWidget(button)

            # v2.5.6: 상단바 숨김 버튼(맨 오른쪽, 항상 보임). 아이콘은 _refresh_hide_button()이 그린다.
            self.btn_hide_top_bar = QToolButton()
            self.btn_hide_top_bar.setText('숨김')
            self.btn_hide_top_bar.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            self.btn_hide_top_bar.setIconSize(QSize(self.HEADER_ICON_PX, self.HEADER_ICON_PX))
            self.btn_hide_top_bar.setAutoRaise(True)
            self.btn_hide_top_bar.setFocusPolicy(Qt.NoFocus)
            self.btn_hide_top_bar.clicked.connect(self.toggle_top_bar_hidden)
            root_layout.addWidget(self.top_bar)

            # 숨김 상태: 맨 위 8px 손잡이(마우스를 올리면 임시 표시, 누르면 고정 펼침)
            self._root_layout = root_layout
            self.top_bar_hidden = False
            self._top_bar_peeking = False
            self.top_bar_edge = TopBarEdge()
            self.top_bar_edge.hide()
            self.top_bar_edge.entered.connect(lambda: self._peek_top_bar(True))
            self.top_bar_edge.clicked.connect(lambda: self.set_top_bar_hidden(False))
            self._top_bar_peek_timer = QTimer(self)
            self._top_bar_peek_timer.setSingleShot(True)
            self._top_bar_peek_timer.setInterval(TOP_BAR_PEEK_CLOSE_MS)
            self._top_bar_peek_timer.timeout.connect(self._end_top_bar_peek)
            self.top_bar.installEventFilter(self)

            self.main_splitter = QSplitter(Qt.Horizontal)
            self.main_splitter.setChildrenCollapsible(False)
            root_layout.addWidget(self.main_splitter, 1)
            self.viewer = self._create_viewer()

            # v1.6.2: 다크모드 버튼(원래 뷰어 안 감도/큐브 바 옆)을 상단 바의
            # 맨 끝(오른쪽)으로 옮긴다 — self.viewer가 만들어진 뒤에야 가져올 수 있다.
            if hasattr(self.viewer, 'take_dark_mode_button'):
                self.btn_dark_mode = self.viewer.take_dark_mode_button(self.top_bar)
                # v2.5.7: 다크모드 버튼에도 이름을 붙인다(아이콘 옆 글자) — 크기 고정을 풀어 글자 폭에 맞춘다.
                self.btn_dark_mode.setText(' 다크')
                self.btn_dark_mode.setMinimumSize(0, 0)
                self.btn_dark_mode.setMaximumSize(16777215, 16777215)
                self.btn_dark_mode.setFixedHeight(32)
                top_layout.addWidget(self.btn_dark_mode)
            top_layout.addWidget(self.btn_hide_top_bar)
            self.btn_hide_top_bar.setVisible(self.top_bar_hide_enabled)
            self._refresh_hide_button()

            self.program_panel = QWidget()
            self.program_panel.setMinimumWidth(PROGRAM_PANE_MIN_WIDTH)
            left_layout = QVBoxLayout(self.program_panel)
            left_layout.setContentsMargins(8, 8, 6, 8)
            left_layout.setSpacing(5)
            self.main_splitter.addWidget(self.program_panel)

            lbar = QHBoxLayout()
            # v2.6.4: 굵기는 보통·중간 두 가지만 — 제목은 굵게 대신 중간(500).
            label = QLabel('① 프로그램 입력')
            label.setFont(QFont('맑은 고딕', 10, QFont.Medium))
            lbar.addWidget(label)
            self.edit_mode_label = QLabel('✎ 편집 중')
            self.edit_mode_label.setFont(QFont('맑은 고딕', 10, QFont.Bold))
            self.edit_mode_label.hide()
            lbar.addWidget(self.edit_mode_label)
            lbar.addStretch()
            # v2.2.8: 지우기/예제/파일 열기/PG ADD/Tool List와 편집 버튼들은 상단 툴바로 옮겼다.
            left_layout.addLayout(lbar)

            # 장비 타입 및 스펙 설정 패널을 다음공구검색 행보다 위쪽에
            # 배치한다(v1.6.0 요청 — 두 행의 상하 순서 교체).
            self.machine_settings_panel = self._build_machine_settings_panel(kfont)
            # v2.3.9: 패널은 3D 화면 왼쪽 위 [장비] 아이콘의 드롭다운 메뉴 안에 둔다
            # (장비 타입 콤보 + 스펙 + 저장).
            machine_action = QWidgetAction(self)
            machine_action.setDefaultWidget(self.machine_settings_panel)
            self.machine_menu = QMenu(self)
            self.machine_menu.addAction(machine_action)
            self.machine_menu.aboutToShow.connect(lambda: self._sync_machine_toggle(True))
            self.machine_menu.aboutToHide.connect(lambda: self._sync_machine_toggle(False))
            self.btn_machine.setMenu(self.machine_menu)

            search_bar = QHBoxLayout()
            self._search_bar_layout = search_bar  # 테스트에서 버튼 순서를 확인하는 용도
            # v2.2.8: 아이콘 버튼. 글자는 짧게 줄이고 원래 이름은 툴팁에 둔다.
            self.btn_prev_tool_search = self._add_button(
                search_bar, '이전 공구', self.find_prev_tool_change, kfont
            )
            self._set_button_icon(self.btn_prev_tool_search, 'tool_prev', '이전공구검색 — 위쪽 공구 교체 지점')
            self.btn_next_tool_search = self._add_button(
                search_bar, '다음 공구', self.find_next_tool_change, kfont
            )
            self._set_button_icon(self.btn_next_tool_search, 'tool_next', '다음공구검색 — 아래쪽 공구 교체 지점')
            self.search_text = QLineEdit()
            self.search_text.setFont(kfont)
            self.search_text.setPlaceholderText('문자 검색')
            self.search_text.setToolTip('문자 검색 — 입력한 문자열이 있는 다음 줄 (Enter), 이전 줄 (Shift+Enter)')
            self._search_text_action = self.search_text.addAction(QIcon(), QLineEdit.LeadingPosition)
            self._themed_icons.append((self._search_text_action, 'search', 'faint_text', 16))
            self.search_text.returnPressed.connect(self._on_search_return_pressed)
            search_bar.addWidget(self.search_text, 1)
            # v2.6.1: 문자 검색에 [이전]을 더했다. 기존 [검색]은 [다음]으로 이름만 바꿨다(동작 그대로).
            self.btn_prev_search = self._add_button(search_bar, '이전', self.find_prev_text, kfont)
            self._set_button_icon(self.btn_prev_search, 'chevron_up', '이전 일치 줄 찾기 (Shift+Enter)')
            self.btn_search = self._add_button(search_bar, '다음', self.find_next_text, kfont)
            self._set_button_icon(self.btn_search, 'chevron_down', '다음 일치 줄 찾기 (Enter)')
            self.search_status = QLabel('')
            search_bar.addWidget(self.search_status)
            left_layout.addLayout(search_bar)

            self.input_splitter = QSplitter(Qt.Vertical)
            self.input_splitter.setChildrenCollapsible(False)
            left_layout.addWidget(self.input_splitter, 1)

            self.src = ProgramTextEdit()
            self.src.setFont(mono)
            self._restore_program_font_size()
            self.src.setLineWrapMode(QPlainTextEdit.NoWrap)
            self.src.setReadOnly(True)
            self.nc_highlighter = NcSyntaxHighlighter(
                self.src.document(), self.theme, lathe=self.is_lathe_program())
            self.src.setAcceptDrops(True)
            self.src.filesDropped.connect(self.drop_file)
            self.src.textChanged.connect(self.source_changed)
            self.src.cursorPositionChanged.connect(self.source_cursor_changed)
            self.src.cursorPositionChanged.connect(self._highlight_current_line)
            self.src.focusGained.connect(lambda: self.set_machine_panel_expanded(False))
            self.src.fontZoomed.connect(self._save_program_font_size)
            self.src.stepRequested.connect(self._step_seq)
            self._highlight_current_line()
            self.input_splitter.addWidget(self.src)

            self.filter_panel = QWidget()
            filter_layout = QVBoxLayout(self.filter_panel)
            # v1.6.2: "텍스트 정지"~"PG 매칭/전체/해제" 구간의 레이아웃·폰트를
            # 15% 키운다(FILTER_SECTION_SCALE) — 요청받은 구간이라 이 아래
            # 위젯들만 scaled()/filter_kfont를 쓰고, 다른 패널은 그대로 둔다.
            filter_layout.setContentsMargins(0, scaled(5), 0, 0)
            filter_layout.setSpacing(scaled(4))

            filter_kfont = QFont('맑은 고딕')
            filter_kfont.setPointSizeF(kfont.pointSize() * FILTER_SECTION_SCALE)

            self.stop_text_check = QCheckBox('텍스트 정지')
            self.stop_text_check.setFont(filter_kfont)
            self.stop_text_check.setStyleSheet(playback_checkbox_style())
            self.stop_text_check.setToolTip(
                '오른쪽 입력창의 문자열이 포함된 줄에서 자동 재생을 멈춥니다.\n'
                '위쪽 "문자 검색"과는 별개의 값입니다.'
            )
            self.stop_text_input = QLineEdit()
            self.stop_text_input.setFont(filter_kfont)
            self.stop_text_input.setPlaceholderText('정지 문자')
            self.stop_text_input.setFixedWidth(scaled(120))
            self.stop_text_input.setToolTip(self.stop_text_check.toolTip())
            self.stop_m00_check = QCheckBox('정지')
            self.stop_m00_check.setFont(filter_kfont)
            self.stop_m00_check.setStyleSheet(playback_checkbox_style())
            self.stop_m00_check.setToolTip('M0 또는 M00에서 자동 재생을 멈춥니다.')
            self.stop_m01_check = QCheckBox('옵션정지')
            self.stop_m01_check.setFont(filter_kfont)
            self.stop_m01_check.setStyleSheet(playback_checkbox_style())
            self.stop_m01_check.setToolTip('M1 또는 M01에서 자동 재생을 멈춥니다.')
            self._load_playback_stop_options()
            self.stop_text_check.toggled.connect(self._on_stop_text_check_toggled)
            self.stop_text_check.toggled.connect(self._save_playback_stop_options)
            self.stop_text_input.textChanged.connect(self._save_playback_stop_options)
            self.stop_m00_check.toggled.connect(self._save_playback_stop_options)
            self.stop_m01_check.toggled.connect(self._save_playback_stop_options)
            self.stop_text_input.setEnabled(self.stop_text_check.isChecked())
            # v2.3.3: PG 매칭 재생 중 공구가 지나가는 대로 소재를 깎아 보인다(소재 적용 후).
            self.sim_live_check = QCheckBox('실시간 형상')
            self.sim_live_check.setFont(filter_kfont)
            self.sim_live_check.setStyleSheet(playback_checkbox_style())
            self.sim_live_check.setChecked(
                self._as_bool_setting(self.layout_settings.value('sim_live_shape', None), False))
            self.sim_live_check.toggled.connect(self._on_sim_live_toggled)
            # v2.6.2: 정지 옵션은 상단바 버튼 대신 3D 화면 큐브 아래 [« 옵션] 창에 풀어서 둔다.
            overlay = getattr(self.viewer, 'projection_overlay', None)
            if overlay is not None and hasattr(overlay, 'set_stop_widgets'):
                overlay.set_stop_widgets(self.stop_text_check, self.stop_text_input,
                                         self.stop_m00_check, self.stop_m01_check, self.sim_live_check)

            filter_bar = QHBoxLayout()
            filter_bar.setSpacing(scaled(6))
            # v2.2.8: 버튼에 아이콘이 붙어 줄이 넓어졌다 — 프로그램 패널 최소 폭에서도
            # 전체/해제 글자가 잘리지 않도록 라벨을 줄이고, 원래 이름은 툴팁에 둔다.
            filter_label = QLabel('공정 필터')
            filter_label.setToolTip('공정별 경로 필터 선택 — 아래 목록에서 3D 화면에 그릴 공정을 고릅니다.')
            filter_label_font = QFont('맑은 고딕', weight=QFont.Medium)
            filter_label_font.setPointSizeF(9 * FILTER_SECTION_SCALE)
            filter_label.setFont(filter_label_font)
            filter_bar.addWidget(filter_label)
            filter_bar.addStretch()
            self.reset_program_button = self._add_button(
                filter_bar, 'Reset', lambda: self.jump_to_process_line(0), filter_kfont
            )
            self._set_button_icon(
                self.reset_program_button, 'home', '프로그램 커서를 맨 상단(첫 줄)으로 이동합니다. (F5)'
            )
            self.pg_match_check = QCheckBox('PG 매칭')
            self.pg_match_check.setFont(filter_kfont)
            self.pg_match_check.setStyleSheet(pg_match_checkbox_style(self.theme))
            self.pg_match_check.setToolTip(
                '체크하면 그려진 경로를 지우고, 커서가 있는 공정만\n'
                '프로그램 방향키에 맞춰 실시간으로 그리고 지웁니다.'
            )
            self.pg_match_check.toggled.connect(self.toggle_pg_match_mode)
            filter_bar.addWidget(self.pg_match_check)
            self.btn_select_all_tools = self._add_button(
                filter_bar, '전체', lambda: self.viewer.select_all_tools(True), filter_kfont)
            self._set_button_icon(self.btn_select_all_tools, 'check_all', '모든 공정 경로 표시')
            self.btn_select_no_tools = self._add_button(
                filter_bar, '해제', lambda: self.viewer.select_all_tools(False), filter_kfont)
            self._set_button_icon(self.btn_select_no_tools, 'check_none', '모든 공정 경로 숨기기')
            filter_layout.addLayout(filter_bar)
            self.tool_filter = QListWidget()
            self.tool_filter.setSelectionMode(QAbstractItemView.MultiSelection)
            self.tool_filter.setFont(QFont('맑은 고딕', 10))
            self.tool_filter.setIconSize(QSize(14, 14))
            self._style_tool_filter_list(self.tool_filter)
            filter_layout.addWidget(self.tool_filter, 1)
            self.input_splitter.addWidget(self.filter_panel)
            self.input_splitter.setSizes(INPUT_SPLITTER_INITIAL_SIZES)
            self.input_splitter.splitterMoved.connect(self.save_splitter_settings)

            self.output_panel = QWidget()
            right_layout = QVBoxLayout(self.output_panel)
            right_layout.setContentsMargins(6, 8, 8, 8)
            right_layout.setSpacing(0)
            self.main_splitter.addWidget(self.output_panel)
            self.main_splitter.setStretchFactor(0, 0)
            self.main_splitter.setStretchFactor(1, 1)
            self.main_splitter.setSizes(MAIN_SPLITTER_INITIAL_SIZES)
            self.main_splitter.splitterMoved.connect(self.save_splitter_settings)

            self.stack = QStackedWidget()
            right_layout.addWidget(self.stack, 1)
            self._build_tool_panel()
            self.viewer.attach_tool_filter(self.tool_filter)
            if hasattr(self.viewer, 'process_activated'):
                self.viewer.process_activated.connect(self.jump_to_process_line)
            if hasattr(self.viewer, 'line_activated'):
                self.viewer.line_activated.connect(self.jump_to_process_line)
            if hasattr(self.viewer, 'dark_mode_toggled'):
                self.viewer.dark_mode_toggled.connect(self.toggle_dark_mode)
            playback_bar = getattr(self.viewer, 'playback_bar', None)
            if playback_bar is not None:
                playback_bar.play_clicked.connect(self.start_playback)
                playback_bar.pause_clicked.connect(self.pause_playback)
                playback_bar.rewind_clicked.connect(self.playback_rewind)
                playback_bar.prev_tool_clicked.connect(self.playback_prev_tool)
                playback_bar.next_tool_clicked.connect(self.playback_next_tool)
                playback_bar.speed_changed.connect(self.set_playback_speed)
                playback_bar.set_speed(self.play_speed)
            if hasattr(self.viewer, 'sim_state_changed'):
                self.viewer.sim_state_changed.connect(self._refresh_sim_live_ui)
            if hasattr(self.viewer, 'set_holder_store'):
                # v2.9.6: 홀더 치수는 선반 스펙과 같은 사용자 설정 폴더에 저장해 계속 쓴다.
                self.viewer.set_holder_store(nc_holder.HolderSpecStore(self.holder_specs_path))
                self.viewer.seq_requested.connect(self._on_collision_seq_requested)
                self.viewer.play_requested.connect(self.start_playback)
            if hasattr(self.viewer, 'stock_applied'):
                self.viewer.stock_applied.connect(self._on_stock_applied)
            if hasattr(self.viewer, 'set_sim_live_enabled'):
                self.viewer.set_sim_live_enabled(self.sim_live_check.isChecked())
            self._refresh_sim_live_ui()
            self.stack.addWidget(self.viewer)
            self.set_mode('tool')

        def _add_button(self, layout, text, slot, font=None):
            button = QPushButton(text)
            if font is not None:
                button.setFont(font)
            button.clicked.connect(slot)
            layout.addWidget(button)
            return button

        # ---------- v2.2.8: 아이콘 툴바 ----------
        TOOLBAR_ICON_PX = 18
        HEADER_ICON_PX = 18
        PANEL_ICON_PX = 16

        def _make_tool_button(self, text, icon_name, slot, tooltip, checkable=False, font=None,
                              icon_size=None, style=None, color_key='icon'):
            """아이콘 + 글자 툴바 버튼(v2.5.6: 한 줄 상단바라 기본은 아이콘 옆에 글자)."""
            button = QToolButton()
            button.setText(text)
            button.setToolTip(tooltip)
            button.setFont(font or QFont('맑은 고딕', 9))
            button.setToolButtonStyle(style if style is not None else Qt.ToolButtonTextBesideIcon)
            size = icon_size or self.TOOLBAR_ICON_PX
            button.setIconSize(QSize(size, size))
            button.setCheckable(checkable)
            button.setAutoRaise(True)
            # 툴바 버튼이 포커스를 가져가면 프로그램 창 방향키 이동이 끊긴다.
            button.setFocusPolicy(Qt.NoFocus)
            button.clicked.connect(slot)
            self._themed_icons.append((button, icon_name, color_key, size))
            return button

        def _add_toolbar_group(self, layout, buttons, separator=True):
            for button in buttons:
                layout.addWidget(button)
            if separator:
                line = QFrame()
                line.setObjectName('toolbarSeparator')
                line.setFrameShape(QFrame.VLine)
                line.setFixedWidth(9)
                layout.addWidget(line)
                return line
            return None

        def _set_button_icon(self, button, icon_name, tooltip=None, color_key='icon'):
            """기존 QPushButton에 아이콘을 붙인다(글자는 그대로 둔다)."""
            size = self.PANEL_ICON_PX
            button.setIconSize(QSize(size, size))
            if tooltip:
                button.setToolTip(tooltip)
            self._themed_icons.append((button, icon_name, color_key, size))

        def _refresh_icons(self):
            """테마 색으로 아이콘을 다시 그린다(apply_theme이 부른다)."""
            t = self.theme
            for target, icon_name, color_key, size in self._themed_icons:
                color = t[color_key]
                # 켜져 있는(강조색 배경) 토글 버튼은 아이콘도 배경 위 글자색으로 바꾼다.
                if color_key == 'icon' and isinstance(target, QToolButton) and target.isChecked():
                    color = t['text']
                if isinstance(target, QLabel):
                    target.setPixmap(ui_icons.icon_pixmap(icon_name, color, size))
                else:
                    target.setIcon(ui_icons.icon(icon_name, color, size))
            if hasattr(self, 'btn_hide_top_bar'):
                self._refresh_hide_button()

        def _refresh_hide_button(self):
            """v2.5.6: 숨김 버튼 — 펼친 상태는 ▲(숨기기), 숨긴 상태(임시 표시 중)는 ▼(고정해서 펼치기)."""
            hidden = bool(getattr(self, 'top_bar_hidden', False))
            self.btn_hide_top_bar.setIcon(ui_icons.icon(
                'chevron_down' if hidden else 'chevron_up', self.theme['icon'], self.HEADER_ICON_PX))
            self.btn_hide_top_bar.setToolTip(
                '상단바 고정해서 펼치기 (Ctrl+H)' if hidden else '상단바 숨기기 (Ctrl+H)')

        def _style_top_bar(self, widget):
            """v2.5.6: 한 줄 상단바 — 흑연색 면 + 얇은 아래 선. 버튼은 테두리 없이 올렸을 때만 면이 생긴다."""
            t = self.theme
            widget.setStyleSheet(
                '#topBar { background: %(toolbar_bg)s; border-bottom: 1px solid %(toolbar_sep)s; }'
                '#topBar #mainToolbar { background: transparent; }'
                '#topBar QLabel { background: transparent; color: %(text)s; }'
                '#topBar QToolButton { background: transparent; color: %(text)s; border: 1px solid transparent;'
                ' border-radius: 6px; padding: 4px 8px; }'
                '#topBar QToolButton:hover { background: %(toolbar_hover)s; }'
                '#topBar QToolButton:checked { background: %(toolbar_active)s; }'
                '#topBar QToolButton:disabled { color: %(faint_text)s; }'
                '#topBar QPushButton { background: transparent; border: 1px solid transparent; border-radius: 6px; }'
                '#topBar QPushButton:hover { background: %(toolbar_hover)s; }'
                '#topBar QFrame#toolbarSeparator { color: %(toolbar_sep)s; }'
                % t
            )

        def _install_shortcuts(self):
            """v1.6.1: F5 리셋 / F6 이전 공구 / F7 재생·정지 / F8 다음 공구.
            기본 컨텍스트(Qt.WindowShortcut)를 그대로 쓴다 — 뷰어의 돋보기
            Escape처럼 ApplicationShortcut을 쓰면 모달(About/도움말) 창이
            떠 있어도 발동해, 창 뒤에서 프로그램 커서가 움직이는 부작용이
            생기기 때문이다. 어떤 위젯이 포커스를 갖고 있어도 발동한다."""
            shortcut_reset = QShortcut(QKeySequence('F5'), self)
            shortcut_reset.activated.connect(lambda: self.jump_to_process_line(0))
            shortcut_prev_tool = QShortcut(QKeySequence('F6'), self)
            shortcut_prev_tool.activated.connect(self.playback_prev_tool)
            shortcut_toggle_play = QShortcut(QKeySequence('F7'), self)
            shortcut_toggle_play.activated.connect(self.toggle_playback)
            shortcut_next_tool = QShortcut(QKeySequence('F8'), self)
            shortcut_next_tool.activated.connect(self.playback_next_tool)
            shortcut_save = QShortcut(QKeySequence('Ctrl+S'), self)
            shortcut_save.activated.connect(lambda: self.edit_mode and self.save_edit())
            # v2.5.6: Ctrl+H — 상단바 숨기기/펼치기
            shortcut_top_bar = QShortcut(QKeySequence('Ctrl+H'), self)
            shortcut_top_bar.activated.connect(self.toggle_top_bar_hidden)
            self._shortcuts = (
                shortcut_reset, shortcut_prev_tool, shortcut_toggle_play, shortcut_next_tool,
                shortcut_save, shortcut_top_bar,
            )

        HELP_TEXT = (
            '■ 단축키\n'
            '  F5   프로그램 커서를 맨 위(첫 줄)로 이동 (Reset)\n'
            '  F6   이전 공구(선택된 공정 중 앞쪽)로 이동\n'
            '  F7   PG 매칭 자동 재생 시작/정지 토글\n'
            '  F8   다음 공구(선택된 공정 중 뒤쪽)로 이동\n'
            '  Esc  뷰어의 위치 찍기 모드(우클릭 드래그 줌 뒤 켜짐) 끝내기\n'
            '\n'
            '■ 상단바 (v2.5.6)\n'
            '  한 줄입니다: [제목 · 프로그램 번호] [파일 열기 · PG ADD · 예제 · 지우기] [편집 모드 · 저장 · 비밀번호]\n'
            '  [Tool List] [툴리스트 산출 · Viewer] ··· [설정 · 도움말 · About · 다크모드 · ▲]\n'
            '  버튼에 마우스를 올리면 설명이 나옵니다.\n'
            '  설정에서 \'상단바 숨김 기능 사용\'을 켜면 상단바 오른쪽 숨김 버튼이나 Ctrl+H로 숨길 수 있습니다. 숨기면 맨 위에 얇은 손잡이만 남습니다.\n'
            '  손잡이에 마우스를 올리면 잠시 내려오고, 손잡이를 누르거나 Ctrl+H를 누르면 고정해서 펼칩니다.\n'
            '  Ctrl+휠 / Ctrl+(+ - 0): 공구 리스트 표 확대·축소(0은 처음 크기).\n'
            '\n'
            '■ 화면 모드\n'
            '  툴바의 "툴리스트 산출" / "Viewer" 버튼으로 전환합니다.\n'
            '\n'
            '■ 설정 (제목 줄의 톱니 버튼)\n'
            '  툴패스 선 굵기: 10%~100%(10% 단위, 기본 90% = 이전 버전 굵기). 바로 반영되고 저장됩니다.\n'
            '  마우스 감도 / 방향 큐브 크기: 3D 화면 위에 있던 슬라이더를 이 창으로 옮겼습니다.\n'
            '\n'
            '■ 프로그램 입력\n'
            '  툴바의 파일 열기 / PG ADD(여러 파일을 이어붙여 추가) / 예제 / 지우기.\n'
            '  프로그램 입력창에 NC 파일을 드래그&드롭해도 열리거나 추가됩니다.\n'
            '  탐색기에서 연결된 확장자(.nc/.mpf/.tap) 파일을 더블클릭해도 바로 열립니다.\n'
            '\n'
            '■ 편집 모드\n'
            '  앱은 항상 읽기 모드로 시작합니다. 툴바 "편집 모드" → 비밀번호(기본 1234) 입력 시 프로그램을\n'
            '  직접 고칠 수 있고, 고친 내용은 잠시 뒤 툴리스트와 공구 패스에 바로 반영됩니다.\n'
            '  저장(Ctrl+S)은 원래 인코딩·줄바꿈을 유지하고 기존 파일을 .bak로 남깁니다.\n'
            '  툴바 "비밀번호"로 바꾼 비밀번호는 해시로 저장됩니다. 잊었으면 관리자가\n'
            '  %APPDATA%\\NC Tool List\\app_settings.json 의 "edit_password" 항목을 지우면 1234로 돌아갑니다.\n'
            '\n'
            '■ 코드 색 (프로그램 입력창)\n'
            '  G0 빨강 / G1 초록 / G2 파랑 / G3 보라 / 사이클(G73·G74·G76·G81~G89) 갈색은 다음 색 코드\n'
            '  (또는 G80·M30·%)까지 이어집니다. 스핀들(S, M3/4/5/19)은 노랑, M8/M9는 주황으로 그 글자만\n'
            '  칠하고 주석은 색이 없습니다. 선반은 G70~G76·G90/92/94가 사이클 색입니다.\n'
            '\n'
            '■ 검색\n'
            '  이전 공구 / 다음 공구: 공구 교체 지점을 위/아래 방향으로 찾습니다(밀링 M6T, 선반\n'
            '  Tnn00). 끝에 닿으면 반대쪽 끝에서 이어서 찾습니다.\n'
            '  문자 검색: 입력한 문자열이 있는 다음 줄을 찾습니다(끝까지 가면 처음부터 재검색). [이전]/[다음] 버튼, Enter = 다음, Shift+Enter = 이전.\n'
            '\n'
            '■ 장비 타입 및 스펙 설정\n'
            '  ▶/▼를 눌러 펼치거나 접을 수 있고, 프로그램 입력창을 클릭하면 자동으로 접힙니다.\n'
            '\n'
            '■ 공구 리스트\n'
            '  행을 더블클릭하면 바로 수정할 수 있습니다.\n'
            '  삭제 / 수정 / 행 추가 / 이름 경우의 수(이름→TYPE 변환표 편집) / 머리글 포함 /\n'
            '  PDF 출력(기본 PDF 프로그램으로 바로 열림) / 표 복사(엑셀에 Ctrl+V로 붙여넣기).\n'
            '  CATIA로 보내기: CATIA V5 드로잉에 펼쳐 둔 시트의 Tool_list_table 테이블에 입력합니다.\n'
            '  T번호 = 행 위치(T01은 첫 행)이고 이전 값은 지웁니다. 새 창에서 바뀌는 값을 확인하고 Y를 누르세요.\n'
            '  REMARK에 직접 적은 글은 남습니다(드로잉 저장은 CATIA에서).\n'
            '\n'
            '■ 3D 뷰어 조작\n'
            '  좌클릭 드래그: 누른 위치 기준 회전 / Ctrl+좌클릭 드래그: 화면 이동\n'
            '  휠: 마우스 위치 기준 확대·축소(줌 중심에 노란 십자가 잠깐 보입니다)\n'
            '  휠 누르기: 누른 자리가 줌 중심 — 누른 채 위로 끌면 확대, 아래로 끌면 축소\n'
            '  Ctrl+휠: 원근감(FOV) 조절 / Alt+휠: 마우스 감도 조절(설정 창의 감도 값과 같음)\n'
            '  우클릭 드래그: 사각형 영역을 화면에 꽉 차게 확대하고 "위치 찍기" 모드를 켭니다.\n'
            '  위치 찍기 모드에서 좌클릭하면 가장 가까운 경로 라인의 프로그램 줄로 커서가 이동합니다.\n'
            '  Esc·그냥 우클릭·뷰 전환(ISO/XY/XZ/YZ·방향 큐브)으로 위치 찍기 모드가 끝납니다.\n'
            '  방향 큐브: 면을 클릭하면 해당 뷰(ISO/XY/XZ/YZ)로 즉시 전환되고,\n'
            '  큐브를 감싼 고리를 드래그하면 스냅 없이 부드럽게 회전합니다.\n'
            '  설정 창에서 큐브 크기를 바꾸면 원점 화살표 크기도 함께 바뀝니다.\n'
            '\n'
            '■ PG 매칭 자동 재생 (Viewer 모드에서 "PG 매칭" 체크 시)\n'
            '  속도 슬라이더(x0.01~x50)로 재생 속도를 조절합니다. 바를 누르면 그 자리로 바로 갑니다.\n'
            '  텍스트 정지 / 정지(M00) / 옵션정지(M01) 체크박스로 자동 정지 조건을 고릅니다.\n'
            '  재생바의 이전 툴 / 되감기 / 재생·정지 / 다음 툴 버튼으로도 조작할 수 있습니다.\n'
            '\n'
            '■ 공정별 경로 필터\n'
            '  목록에서 여러 공정을 선택해 3D 화면에 표시할 경로를 고를 수 있습니다.\n'
            '  항목을 클릭하면 해당 공정의 첫 줄로 프로그램 커서가 이동합니다.\n'
            '  전체 / 해제 버튼으로 한 번에 모두 선택하거나 해제할 수 있습니다.\n'
            '\n'
            '■ 충돌 검사 (밀링 3축, 소재를 적용하면 자동)\n'
            '  홀더와 소재, 급속(G00)과 소재, 공구·홀더와 바이스가 닿는 줄을 3D 화면 왼쪽 위 목록에 보입니다. 재생은 닿는 줄에서 멈춥니다.\n'
            '  홀더 이름과 SO는 NC 주석( T1 // D10 F.EM [SO 25.0] // T1 BT40-SK16-120 )에서 읽습니다. 끝의 120은 기준면에서 홀더 끝까지 길이입니다.\n'
            '  소재 창의 [홀더 등록]에서 척 종류(SK16 등)마다 단 지름·길이를 한 번 저장하면 계속 씁니다. 기본 2단, 1~6단으로 늘리고 줄일 수 있습니다.\n'
            '  치수가 없는 홀더는 "검사 안 함"으로 표시합니다. 경사면·5축, 선반 척, 날 길이를 넘은 자루(생크)는 검사하지 않습니다.\n'
            '\n'
            '■ 소재 설정 (Viewer 모드 밀링, "소재" 버튼)\n'
            '  프로그램 상단 주석 (STOCK SIZE : T50 W95 L385)이 있으면 소재 설정 창의 T/W/L 칸을\n'
            '  그 값으로 채웁니다(숫자만 T W L 순서로 적어도 됩니다). 첫 공구 교환/이동 전까지의\n'
            '  주석만 읽습니다. 칸은 고칠 수 있고, "주석 값 다시 불러오기"로 되돌립니다.\n'
            '  주석이 없으면 이전처럼 직접 입력합니다. 주석에서 가져온 치수는 저장하지 않습니다.\n'
            '  실시간 형상 재생 중에는 가벼운 형상을 보이고, 솔리드는 뒤에서 프로그램 끝까지 미리 계산합니다. 멈추면 솔리드로 바뀝니다.\n'
            '  미리 계산이 아직 멀었으면 거친 솔리드를 먼저 보인 뒤\n'
            '  고른 해상도까지 구역별로 다듬습니다. 급속이송(G00)은 빨간 점선이고, 굵기는 설정한 경로선 굵기의 절반입니다.\n'
            '\n'
            '■ 선반 소재 설정 (Viewer 모드 선반, "소재" 버튼)\n'
            '  해상도는 초고정밀(솔리드)의 형상 오차 0.2 / 0.1 / 0.05 / 0.01 / 0.005 mm 중에서 고릅니다(클수록 빠름, 밀링도 같음).\n'
            '  격자 없이 단면과 입체에서 공구가 지나간 부분을 바로 뺍니다. 턴밀은 재생할 때 소재가 C축만큼 함께 돕니다.\n'
            '  턴밀(M35) 이동이 많은 프로그램은 계산이 수 분 걸릴 수 있습니다. 위쪽 진행률을 보면서 기다리면 됩니다.\n'
            '  뷰어 위쪽의 [단면 3/4] 버튼을 누를 때마다 3/4 → 1/2 → 원통(전체) 보기로 바뀝니다.\n'
            '  초고정밀로 적용한 소재는 [STL 내보내기...]로 저장할 수 있습니다. 단면 보기와 상관없이 전체 형상이 저장됩니다.\n'
            '  나사(G76)는 피치 간격의 V홈 고리로 깎습니다(나선은 표시하지 않습니다).\n'
            '\n'
            '■ About\n'
            '  업데이트 경로 확인·설치, .nc/.mpf/.tap 기본 프로그램 등록/해제.\n'
        )

        def show_help(self):
            dialog = QDialog(self)
            dialog.setWindowTitle('도움말')
            dialog.resize(560, 640)
            layout = QVBoxLayout(dialog)
            title = QLabel('단축키 및 사용법')
            title.setFont(QFont('맑은 고딕', 12, QFont.Bold))
            layout.addWidget(title)
            viewer = QTextEdit()
            viewer.setReadOnly(True)
            viewer.setPlainText(self.HELP_TEXT)
            layout.addWidget(viewer, 1)
            buttons = QDialogButtonBox(QDialogButtonBox.Close)
            buttons.rejected.connect(dialog.reject)
            layout.addWidget(buttons)
            dialog.exec_()

        def show_settings(self):
            """v2.2.8: ⚙ 설정 창. 모달이 아니라 열어 둔 채 3D 화면을 보며 바꿀 수 있다."""
            if self._settings_dialog is None:
                self._settings_dialog = SettingsDialog(self)
            self._settings_dialog.load_from_viewer()
            self._settings_dialog.show()
            self._settings_dialog.raise_()
            self._settings_dialog.activateWindow()
            return self._settings_dialog

        # ---------- v2.3.1: 시작할 때 업데이트 감지 ----------
        def check_for_update_on_startup(self):
            """창이 뜬 뒤 백그라운드에서 업데이트를 찾는다(화면은 멈추지 않는다). 새 버전이 있으면
            권장 창을 띄운다. [나중에]를 누르면 다음 시작 때 다시 묻는다(v2.3.1_PLAN.md D-2 (b))."""
            if os.environ.get('NC_TOOL_LIST_NO_UPDATE_CHECK'):
                return
            result = {}
            server_url = sumpath_license.get_license_server_url()
            share_root = update_root_setting()

            def work():
                try:
                    result['candidate'] = app_update.find_update(
                        APP_VERSION, server_url=server_url, share_root=share_root,
                        share_finder=find_latest_installer,
                    )
                except Exception as error:  # noqa: BLE001 - 업데이트 확인 실패는 앱 사용을 막지 않는다
                    result['error'] = error
                result['done'] = True

            threading.Thread(target=work, name='update-check', daemon=True).start()
            timer = QTimer(self)

            def poll():
                if not result.get('done'):
                    return
                timer.stop()
                if result.get('error') is not None:
                    write_startup_log('Update check failed: %s' % result['error'])
                    return
                candidate = result.get('candidate')
                if candidate is not None:
                    self._prompt_update(candidate)

            timer.timeout.connect(poll)
            timer.start(150)
            self._update_check_timer = timer

        def _prompt_update(self, candidate):
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Information)
            box.setWindowTitle('업데이트 권장')
            box.setText('새 버전 v%s이 있습니다. (현재 v%s)' % (candidate['version_text'], APP_VERSION))
            box.setInformativeText(
                '지금 업데이트하면 설치 화면이 열리고 프로그램은 종료됩니다.\n'
                '작업 중인 내용은 먼저 저장하세요.')
            update_button = box.addButton('지금 업데이트', QMessageBox.AcceptRole)
            box.addButton('나중에', QMessageBox.RejectRole)
            box.setDefaultButton(update_button)
            self._update_prompt_box = box
            box.exec_()
            if box.clickedButton() is update_button:
                self._install_update_candidate(candidate, self, confirm=False)

        def _install_update_candidate(self, candidate, parent, confirm=True):
            """업데이트 설치 파일을 준비해(서버: 내려받고 크기·SHA-256 확인 / 공유 폴더: 임시 폴더로 복사)
            설치 마법사를 띄우고 프로그램을 끝낸다(D-3 (b): 설치 화면은 사용자가 진행)."""
            if confirm and QMessageBox.question(
                parent, '업데이트 설치',
                'v%s 설치 화면을 열면 프로그램이 종료됩니다. 계속할까요?' % candidate['version_text'],
            ) != QMessageBox.Yes:
                return False
            try:
                if candidate['source'] == 'server':
                    installer = self._download_update_with_progress(candidate, parent)
                    if installer is None:
                        return False
                else:
                    installer = copy_installer_to_temp(candidate['path'])
            except (app_update.UpdateError, OSError) as error:
                QMessageBox.critical(parent, '업데이트 실패', str(error))
                return False
            open_error = open_file_with_default_app(installer)
            if open_error:
                QMessageBox.critical(parent, '업데이트 실패', '설치 파일을 실행하지 못했습니다.\n%s' % open_error)
                return False
            write_startup_log('Update installer started: %s (v%s)' % (installer, candidate['version_text']))
            QApplication.instance().quit()
            return True

        def _download_update_with_progress(self, candidate, parent):
            total = max(1, int(candidate['size']))
            progress = QProgressDialog(
                'v%s 업데이트 파일을 받는 중...' % candidate['version_text'], '취소', 0, 1000, parent)
            progress.setWindowTitle('업데이트')
            progress.setWindowModality(Qt.WindowModal)
            progress.setMinimumDuration(0)
            progress.setValue(0)
            state = {'done_bytes': 0}

            def work():
                try:
                    state['path'] = app_update.download_server_update(
                        candidate,
                        progress=lambda done, _total: state.__setitem__('done_bytes', done),
                        cancelled=lambda: state.get('cancel', False),
                    )
                except app_update.UpdateError as error:
                    state['error'] = error
                state['finished'] = True

            threading.Thread(target=work, name='update-download', daemon=True).start()
            waiter = threading.Event()
            while not state.get('finished'):
                if progress.wasCanceled():
                    state['cancel'] = True
                progress.setValue(min(999, int(state['done_bytes'] * 1000 / total)))
                QApplication.processEvents()
                waiter.wait(0.05)
            progress.setValue(1000)
            progress.close()
            error = state.get('error')
            if isinstance(error, app_update.UpdateCancelled):
                return None
            if error is not None:
                raise error
            return state['path']

        def show_third_party_notices(self, parent=None):
            """v2.7.0: 오픈소스 라이선스 고지 창 — 배포본은 _internal/licenses/THIRD_PARTY_NOTICES.txt."""
            dialog = QDialog(parent or self)
            dialog.setWindowTitle('오픈소스 라이선스 고지')
            dialog.resize(760, 620)
            layout = QVBoxLayout(dialog)
            text = QPlainTextEdit()
            text.setReadOnly(True)
            text.setLineWrapMode(QPlainTextEdit.WidgetWidth)
            text.setPlainText(third_party_notices.load_notice_text())
            layout.addWidget(text, 1)
            row = QHBoxLayout()
            self._add_button(row, '전체 복사', lambda: QApplication.clipboard().setText(text.toPlainText()))
            row.addStretch(1)
            self._add_button(row, '닫기', dialog.accept)
            layout.addLayout(row)
            dialog.exec_()

        def show_about(self):
            dialog = QDialog(self)
            dialog.setWindowTitle('About')
            dialog.setMinimumWidth(520)  # v2.3.1: 고정 폭 → 최소 폭(글자 잘림 방지)
            layout = QVBoxLayout(dialog)
            title = QLabel('%s v%s' % (APP_NAME, APP_VERSION))
            title.setFont(QFont('맑은 고딕', 12, QFont.Bold))
            layout.addWidget(title)
            viewer = QTextEdit()
            viewer.setReadOnly(True)
            # v1.6.0: 오픈소스 목록이 늘어나도 세로 스크롤바가 생기지 않도록,
            # 고정 높이 대신 실제 내용 길이에 맞춰 자동으로 늘어나게 한다.
            viewer.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            viewer.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            viewer.setPlainText(
                '용도: %s\n'
                '버전: %s\n'
                '제작 년월일: %s\n'
                '제작자: %s\n\n'
                '사용 오픈소스:\n- %s' % (
                    APP_PURPOSE, APP_VERSION, APP_BUILD_DATE, APP_CREATOR,
                    '\n- '.join(third_party_notices.summary_lines()),
                )
            )
            viewer.document().setTextWidth(480)
            viewer.setFixedHeight(int(viewer.document().size().height()) + 16)
            layout.addWidget(viewer)
            # v2.7.0: 오픈소스 라이선스 고지(요약 + 라이선스 원문)
            notice_row = QHBoxLayout()
            self._add_button(notice_row, '오픈소스 라이선스 고지...',
                             lambda: self.show_third_party_notices(dialog))
            notice_row.addStretch(1)
            layout.addLayout(notice_row)

            # --- 라이선스 (v1.8.0, 체험판/영구는 v1.8.1) ---
            license_group = QGroupBox('라이선스')
            license_layout = QVBoxLayout(license_group)
            license_info_label = QLabel('')
            license_info_label.setWordWrap(True)

            def describe_license(status):
                if status.ok and status.license:
                    lic_data = status.license
                    days_left_text = (
                        '영구' if status.days_left is None else '남은 %d일' % status.days_left
                    )
                    valid_until_text = lic_data.get('valid_until') or '영구'
                    text = '사용자: %s\n기간: %s\n사용 기한: %s (%s)' % (
                        lic_data.get('licensee', ''),
                        sumpath_license.plan_label(lic_data.get('plan_days')),
                        valid_until_text,
                        days_left_text,
                    )
                    # v2.2.9: 로컬/서버 라이선스 구분
                    if getattr(status, 'source', '') == 'server':
                        text = '방식: 서버 라이선스 (%s, 좌석 %s대)\n%s\n%s' % (
                            sumpath_license.get_license_server_url(), lic_data.get('seats', '?'),
                            text, status.message,
                        )
                        # v2.3.1: 서버 > 로컬 — 서버를 쓰는 동안 로컬 라이선스는 해제(보관)된다.
                        if sumpath_license.local_license_released():
                            text += '\n로컬 라이선스: 해제됨 (서버 라이선스 사용 중)'
                    else:
                        text = '방식: 로컬 라이선스 (이 PC 전용)\n' + text
                        if status.message:
                            text += '\n' + status.message
                    return text
                # 체험판(ok=True, license=None)과 실패 사유 모두 미리 사람이
                # 읽을 문구가 status.message에 들어 있다(§ evaluate_trial).
                return status.message

            license_info_label.setText(describe_license(current_license_status()))
            license_layout.addWidget(license_info_label)

            license_code_row = QHBoxLayout()
            license_code_row.addWidget(QLabel('이 PC 코드'))
            license_code = sumpath_license.machine_code()
            license_code_edit = QLineEdit(license_code or '(확인 불가)')
            license_code_edit.setReadOnly(True)
            license_code_edit.setMinimumWidth(
                license_code_edit.fontMetrics().horizontalAdvance(license_code_edit.text()) + 24)
            license_code_edit.setCursorPosition(0)
            license_code_row.addWidget(license_code_edit, 1)
            self._add_button(
                license_code_row, '복사',
                lambda: QApplication.clipboard().setText(license_code or ''),
            )
            license_layout.addLayout(license_code_row)

            def replace_license_file():
                path, _selected_filter = QFileDialog.getOpenFileName(
                    dialog, '라이선스 파일 선택', '', 'License files (*.lic)',
                )
                if not path:
                    return
                outcome = sumpath_license.register_license_file(path)
                license_info_label.setText(describe_license(outcome))
                if outcome.ok:
                    QMessageBox.information(dialog, '라이선스', '라이선스를 교체했습니다.')

            def configure_license_server():
                # v2.2.9: 서버 라이선스 연결/변경/해제. 빈 값 = 서버 라이선스 해제.
                url, ok = QInputDialog.getText(
                    dialog, '라이선스 서버',
                    '라이선스 서버 주소 (예: 192.168.0.210 또는 http://NAS주소:8765)\n'
                    '비워 두고 확인하면 서버 라이선스 연결을 해제합니다.',
                    QLineEdit.Normal, sumpath_license.get_license_server_url(),
                )
                if not ok:
                    return
                if not url.strip():
                    if not sumpath_license.get_license_server_url():
                        return
                    answer = QMessageBox.question(
                        dialog, '라이선스 서버', '서버 라이선스 연결을 해제할까요?\n'
                        '(로컬 라이선스나 체험판이 없으면 다음 실행부터 사용할 수 없습니다.)',
                    )
                    if answer != QMessageBox.Yes:
                        return
                    sumpath_license.set_license_server_url('')
                    license_info_label.setText(describe_license(current_license_status()))
                    return
                outcome = sumpath_license.connect_license_server(url, client_info=license_client_info())
                if outcome.ok:
                    license_info_label.setText(describe_license(current_license_status()))
                    QMessageBox.information(dialog, '라이선스 서버', '라이선스 서버에 연결했습니다.\n' + outcome.message)
                else:
                    QMessageBox.warning(dialog, '라이선스 서버', outcome.message)

            license_button_row = QHBoxLayout()
            self._add_button(license_button_row, '라이선스 파일 등록/교체...', replace_license_file)
            self._add_button(license_button_row, '라이선스 서버 설정...', configure_license_server)
            license_layout.addLayout(license_button_row)
            for button in license_group.findChildren(QPushButton):  # v2.3.1: 글자 잘림 방지
                button.setMinimumWidth(button.sizeHint().width())
            layout.addWidget(license_group)

            # --- 업데이트 경로 및 수동 업데이트 ---
            update_group = QGroupBox('업데이트')
            update_layout = QVBoxLayout(update_group)
            update_path_row = QHBoxLayout()
            update_path_row.addWidget(QLabel('업데이트 경로'))
            update_root_edit = QLineEdit(update_root_setting())
            update_path_row.addWidget(update_root_edit, 1)
            update_layout.addLayout(update_path_row)

            update_status_label = QLabel('')
            update_status_label.setWordWrap(True)
            update_status_label.setStyleSheet('color: #5a6577;')

            pending_update = {}

            def browse_update_root():
                path = QFileDialog.getExistingDirectory(
                    dialog, '업데이트 경로 선택', update_root_edit.text() or DEFAULT_UPDATE_ROOT,
                )
                if path:
                    update_root_edit.setText(path)

            def reset_update_root():
                update_root_edit.setText(DEFAULT_UPDATE_ROOT)

            def save_update_root():
                save_update_root_setting(update_root_edit.text().strip() or DEFAULT_UPDATE_ROOT)
                update_status_label.setText('업데이트 경로를 저장했습니다.')

            def check_for_update():
                # v2.3.1: 라이선스 서버 배포(설정된 경우) → 공유 폴더 순으로 찾는다.
                root = update_root_edit.text().strip() or DEFAULT_UPDATE_ROOT
                server_url = sumpath_license.get_license_server_url()
                candidate = app_update.find_update(
                    APP_VERSION, server_url=server_url, share_root=root, share_finder=find_latest_installer,
                )
                if candidate is None:
                    pending_update.pop('candidate', None)
                    install_button.setEnabled(False)
                    where = '라이선스 서버 %s / %s' % (server_url, root) if server_url else root
                    update_status_label.setText('현재 버전이 최신입니다. (v%s)\n확인한 곳: %s' % (APP_VERSION, where))
                    return
                pending_update['candidate'] = candidate
                install_button.setEnabled(True)
                source_text = '라이선스 서버' if candidate['source'] == 'server' else '공유 폴더'
                update_status_label.setText('새 버전 발견: v%s (현재 v%s, %s)' % (
                    candidate['version_text'], APP_VERSION, source_text))

            def install_update():
                candidate = pending_update.get('candidate')
                if not candidate:
                    return
                self._install_update_candidate(candidate, dialog)

            update_button_row = QHBoxLayout()
            self._add_button(update_button_row, '찾아보기', browse_update_root)
            self._add_button(update_button_row, '기본값 복원', reset_update_root)
            self._add_button(update_button_row, '경로 저장', save_update_root)
            self._add_button(update_button_row, '업데이트 확인', check_for_update)
            install_button = self._add_button(update_button_row, '지금 설치', install_update)
            install_button.setEnabled(False)
            update_layout.addLayout(update_button_row)
            update_layout.addWidget(update_status_label)
            layout.addWidget(update_group)

            # --- 확장자 기본 프로그램 등록 ---
            assoc_group = QGroupBox('확장자 기본 프로그램 등록 (%s)' % ', '.join(FILE_ASSOCIATION_EXTENSIONS))
            assoc_layout = QVBoxLayout(assoc_group)
            assoc_status_label = QLabel('')
            assoc_status_label.setWordWrap(True)
            assoc_status_label.setStyleSheet('color: #5a6577;')

            def refresh_assoc_status():
                connected = file_associations_status()
                assoc_status_label.setText('연결됨' if connected else '연결 안 됨')

            def do_register():
                try:
                    register_file_associations()
                except OSError as error:
                    QMessageBox.critical(dialog, '등록 실패', str(error))
                refresh_assoc_status()

            def do_unregister():
                try:
                    unregister_file_associations()
                except OSError as error:
                    QMessageBox.critical(dialog, '해제 실패', str(error))
                refresh_assoc_status()

            assoc_button_row = QHBoxLayout()
            self._add_button(assoc_button_row, '등록', do_register)
            self._add_button(assoc_button_row, '해제', do_unregister)
            assoc_layout.addLayout(assoc_button_row)
            assoc_layout.addWidget(assoc_status_label)
            layout.addWidget(assoc_group)
            refresh_assoc_status()

            buttons = QDialogButtonBox(QDialogButtonBox.Close)
            buttons.rejected.connect(dialog.reject)
            layout.addWidget(buttons)
            dialog.exec_()

        MACHINE_PANEL_TITLE = '장비 타입 및 스펙 설정'

        def _build_machine_settings_panel(self, font):
            panel = QGroupBox()
            self._style_groupbox_border(panel)
            layout = QVBoxLayout(panel)
            layout.setContentsMargins(8, 8, 8, 8)
            layout.setSpacing(5)

            # 접이식 헤더: 클릭하면 아래 본문(장비 타입/스펙 폼)을 펼치거나 접는다.
            # 프로그램 입력창을 더 넓게 쓰기 위해 기본은 접힘 상태다. 어디 있는지
            # 눈에 잘 띄도록 투명 텍스트가 아닌 채워진 색상 블럭으로 표시한다.
            self.machine_panel_toggle = QPushButton()
            self.machine_panel_toggle.setCheckable(True)
            self.machine_panel_toggle.setFlat(True)
            self.machine_panel_toggle.setCursor(Qt.PointingHandCursor)
            self.machine_panel_toggle.setFont(QFont('맑은 고딕', 9, QFont.Bold))
            self.machine_panel_toggle.toggled.connect(self._on_machine_panel_toggled)
            layout.addWidget(self.machine_panel_toggle)
            self.machine_panel_toggle.setVisible(False)  # v2.3.8: 창 제목이 대신한다

            self.machine_settings_body = QWidget()
            body_layout = QVBoxLayout(self.machine_settings_body)
            body_layout.setContentsMargins(0, 0, 0, 0)
            body_layout.setSpacing(5)
            layout.addWidget(self.machine_settings_body)

            self.machine_type_combo = QComboBox()
            self.machine_type_combo.setFont(font)
            self._fill_machine_combo()
            self.machine_type_combo.currentIndexChanged.connect(self._viewer_machine_type_changed)
            body_layout.addWidget(self.machine_type_combo)
            # v2.6.5: 장비 이름이 잘리지 않게 패널을 넓힌다(시안 제안 2, 282 -> 320px)
            panel.setMinimumWidth(int(round(320 * max(1.0, panel.logicalDpiX() / 96.0))))

            self.machine_spec_form_widget = QWidget()
            self.machine_spec_form = QFormLayout(self.machine_spec_form_widget)
            self.machine_spec_form.setContentsMargins(0, 0, 0, 0)
            self.machine_spec_form.setSpacing(4)
            body_layout.addWidget(self.machine_spec_form_widget)

            self.machine_spec_inputs = {}
            self._rebuild_machine_spec_form()

            self.machine_save_button = QPushButton('스펙 저장')
            self.machine_save_button.setFont(font)
            self._style_neutral_button(self.machine_save_button)
            self.machine_save_button.clicked.connect(self.save_visible_machine_settings)
            body_layout.addWidget(self.machine_save_button)

            # 접힘 여부와 무관하게 항상 보이도록 본문(body_layout)이 아닌 패널
            # 바깥 레이아웃에 둔다 — 저장 후 자동으로 접혀도 상태 문구는 남는다.
            self.machine_settings_status = QLabel('')
            self._style_muted(self.machine_settings_status)
            layout.addWidget(self.machine_settings_status)

            self._sync_machine_toggle(False)
            return panel

        def _load_machine_panel_expanded(self):
            raw = self.layout_settings.value('machine_panel_expanded', False)
            if isinstance(raw, str):
                return raw.strip().lower() in ('1', 'true', 'yes')
            return bool(raw)

        def _on_machine_panel_toggled(self, expanded):
            self.set_machine_panel_expanded(expanded)

        def _sync_machine_toggle(self, expanded):
            self.machine_panel_toggle.setText('%s %s' % ('▼' if expanded else '▶', self.MACHINE_PANEL_TITLE))
            with QSignalBlocker(self.machine_panel_toggle):
                self.machine_panel_toggle.setChecked(bool(expanded))
            self.btn_machine.setDown(bool(expanded))

        def set_machine_panel_expanded(self, expanded):
            """[장비] 드롭다운 메뉴를 열거나 닫는다(저장·프로그램 창 클릭 때 닫는 용도)."""
            menu = getattr(self, 'machine_menu', None)
            if menu is None:
                return
            if expanded and not menu.isVisible():
                button = self.btn_machine
                menu.popup(button.mapToGlobal(button.rect().bottomLeft()))
            elif not expanded and menu.isVisible():
                menu.hide()
            self._style_machine_toggle()

        def _style_machine_toggle(self):
            t = self.theme
            self.machine_panel_toggle.setStyleSheet(
                'QPushButton { text-align: left; border: none; border-radius: 4px;'
                ' background: %s; color: %s; padding: 6px 10px; }'
                'QPushButton:hover { background: %s; }'
                % (t['accent'], t['accent_text'], t['accent_hover'])
            )

        def _rebuild_machine_spec_form(self):
            while self.machine_spec_form.rowCount():
                self.machine_spec_form.removeRow(0)
            self.machine_spec_inputs = {}
            self._machine_unit_labels = []
            machine_type = self.current_machine_combo_value()
            for key, value in self.viewer.machine_spec(machine_type).items():
                edit = QLineEdit(str(value))
                self.machine_spec_inputs[key] = edit
                unit = machine_spec_unit(key)
                if not unit:
                    self.machine_spec_form.addRow(key, edit)
                    continue
                # v2.6.5: 단위(mm · ° · mm/min)를 칸 오른쪽에 둔다(시안 제안 2)
                row = QWidget()
                row_layout = QHBoxLayout(row)
                row_layout.setContentsMargins(0, 0, 0, 0)
                row_layout.setSpacing(6)
                row_layout.addWidget(edit, 1)
                unit_label = QLabel(unit)
                unit_label.setMinimumWidth(unit_label.fontMetrics().horizontalAdvance('mm/min'))
                self._style_muted(unit_label)
                self._machine_unit_labels.append(unit_label)
                row_layout.addWidget(unit_label)
                self.machine_spec_form.addRow(key, row)

        def _fill_machine_combo(self):
            """v2.6.5: 장비 콤보 — 표시는 짧은 이름, 항목 데이터는 저장 이름."""
            combo = self.machine_type_combo
            combo.clear()
            for name in self.viewer.machine_types():
                combo.addItem(machine_display_name(name), name)
            self.set_machine_combo_value(self.viewer.current_machine_type)

        def current_machine_combo_value(self):
            combo = self.machine_type_combo
            value = combo.currentData()
            return value if value else combo.currentText()

        def set_machine_combo_value(self, name):
            combo = self.machine_type_combo
            index = combo.findData(name)
            if index < 0:
                index = combo.findText(name)
            if index >= 0:
                combo.setCurrentIndex(index)

        def clear_stock(self):
            """v2.4.6: [소재 지우기] — 소재·가공 형상을 지우고 열려 있는 소재 창 상태도 맞춘다."""
            if hasattr(self.viewer, 'clear_stock'):
                self.viewer.clear_stock()

        def open_stock_dialog(self):
            """v1.9.0: 밀링 3축 형상 가공 시뮬레이션 — 소재 설정 팝업을 연다."""
            if hasattr(self.viewer, 'open_stock_dialog'):
                self.viewer.open_stock_dialog(self)

        def _viewer_machine_type_changed(self):
            machine_type = self.current_machine_combo_value()
            self._rebuild_machine_spec_form()
            self.viewer.set_machine_type(machine_type)
            self.machine_settings_status.setText('')
            if not is_lathe_machine(machine_type):
                # v1.6.8: 산출 모드 콤보가 "MCT (밀링)"로 되돌아갈 때 어느
                # MCT였는지 기억해 둔다 — 사용자가 직접 장비 콤보를
                # 바꿨을 때도(새 콤보를 거치지 않아도) 항상 최신으로 유지.
                self._last_mct_machine_type = machine_type
                self.viewer.settings.setValue('last_mct_machine_type', machine_type)
            self._sync_tool_mode_combo()
            if self.current_mode == 'viewer':
                self.sync_viewer_from_source()

        def _default_mct_machine_type(self):
            for name in self.viewer.machine_types():
                if not is_lathe_machine(name):
                    return name
            return self.viewer.current_machine_type

        def _load_last_mct_machine_type(self):
            raw = self.viewer.settings.value('last_mct_machine_type', '')
            if raw and raw in self.viewer.machine_types() and not is_lathe_machine(raw):
                return raw
            # 'last_mct_machine_type' 키가 아직 없는(v1.6.8 이전) 첫 실행이면,
            # 무작정 목록 첫 장비로 가지 말고 지금 이미 선택돼 있는 장비가
            # MCT라면 그것을 시드로 쓴다 — 그래야 처음 산출 모드 콤보를
            # 선반->MCT로 되돌려도 사용자가 원래 쓰던 장비 그대로 남는다.
            current = self.viewer.current_machine_type
            if current in self.viewer.machine_types() and not is_lathe_machine(current):
                return current
            return self._default_mct_machine_type()

        def _sync_tool_mode_combo(self):
            """장비 콤보 -> 산출 모드 콤보 방향 동기화. QSignalBlocker로
            _tool_mode_combo_changed()가 다시 불려 재귀하지 않게 막는다."""
            combo = getattr(self, 'tool_mode_combo', None)
            if combo is None:
                return
            with QSignalBlocker(combo):
                # v1.6.9: 산출 모드 콤보 표기에서 "MCT" 문구를 뺐다 —
                # 선반/밀링만 남긴다(사용자 확정, 2026-09-06).
                combo.setCurrentText('선반' if self.is_lathe_program() else '밀링')

        def _tool_mode_combo_changed(self):
            """산출 모드 콤보 -> 장비 콤보 방향 동기화(v1.6.8). 장비 콤보가
            여전히 유일한 진실 원천이다 — 여기서는 그 콤보의 선택을 바꿔
            기존 _viewer_machine_type_changed() 경로(뷰어/QSettings 반영)를
            그대로 태우기만 한다."""
            target_lathe = self.tool_mode_combo.currentText() == '선반'
            if target_lathe == self.is_lathe_program():
                return
            if target_lathe:
                lathe_name = next(
                    (name for name in self.viewer.machine_types() if is_lathe_machine(name)),
                    None,
                )
                if lathe_name is None:
                    return
                target_machine = lathe_name
            else:
                target_machine = self._last_mct_machine_type or self._default_mct_machine_type()
            self.set_machine_combo_value(target_machine)
            # 표 양식(4열<->16열)을 바로 반영한다 — run()이 스키마 불일치를
            # 감지해 알아서 표를 다시 구성한다(NC_Tool_List.py:run()).
            self.run()

        def save_visible_machine_settings(self):
            machine_type = self.current_machine_combo_value()
            specs = {key: edit.text() for key, edit in self.machine_spec_inputs.items()}
            self.viewer.update_machine_spec(machine_type, specs)
            self.machine_settings_status.setText('장비 스펙 설정이 저장되었습니다.')
            if self.current_mode == 'viewer':
                self.sync_viewer_from_source()
            # 저장이 끝나면 프로그램 입력창을 더 넓게 쓰도록 자동으로 접는다.
            self.set_machine_panel_expanded(False)

        def sync_visible_machine_settings(self):
            if not hasattr(self, 'machine_type_combo'):
                return
            with QSignalBlocker(self.machine_type_combo):
                self._fill_machine_combo()
            self._rebuild_machine_spec_form()
            self._sync_tool_mode_combo()

        @staticmethod
        def _normalized_splitter_sizes(value, fallback, count):
            values = value
            if isinstance(values, str):
                values = [part for part in re.split(r'[,;\s]+', values) if part]
            if not isinstance(values, (list, tuple)) or len(values) != count:
                return list(fallback)
            try:
                sizes = [int(v) for v in values]
            except (TypeError, ValueError):
                return list(fallback)
            if any(size <= 0 for size in sizes) or sum(sizes) <= 0:
                return list(fallback)
            return sizes

        def _restore_splitter_sizes(self, splitter, key, fallback):
            sizes = self._normalized_splitter_sizes(
                self.layout_settings.value(key, fallback), fallback, len(fallback)
            )
            splitter.setSizes(sizes)

        def _restore_input_splitter_sizes(self):
            self._restore_splitter_sizes(
                self.input_splitter, 'input_splitter_sizes', INPUT_SPLITTER_INITIAL_SIZES
            )

        def restore_layout_settings(self):
            restored_geometry = False
            geometry = self.layout_settings.value('window_geometry', None)
            if geometry:
                try:
                    restored_geometry = bool(self.restoreGeometry(geometry))
                except TypeError:
                    restored_geometry = False
            state = self.layout_settings.value('window_state', None)
            if state:
                try:
                    self.restoreState(state)
                except TypeError:
                    pass
            self._restore_splitter_sizes(
                self.main_splitter, 'main_splitter_sizes', MAIN_SPLITTER_INITIAL_SIZES
            )
            self._restore_input_splitter_sizes()
            return restored_geometry

        def _current_valid_splitter_sizes(self, splitter):
            sizes = [int(size) for size in splitter.sizes()]
            if any(size <= 0 for size in sizes):
                return None
            return sizes

        def save_splitter_settings(self, *_args):
            main_sizes = self._current_valid_splitter_sizes(self.main_splitter)
            if main_sizes:
                self.layout_settings.setValue('main_splitter_sizes', main_sizes)
            input_sizes = self._current_valid_splitter_sizes(self.input_splitter)
            if input_sizes:
                self.layout_settings.setValue('input_splitter_sizes', input_sizes)
            self.layout_settings.sync()

        def save_layout_settings(self):
            self.layout_settings.setValue('window_geometry', self.saveGeometry())
            self.layout_settings.setValue('window_state', self.saveState())
            self.save_splitter_settings()

        def closeEvent(self, event):
            if not self._confirm_discard_edits():
                event.ignore()
                return
            self.save_layout_settings()
            super().closeEvent(event)

        def _build_tool_panel(self):
            panel = QWidget()
            layout = QVBoxLayout(panel)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(4)

            rbar = QHBoxLayout()
            label = QLabel('② 공구 리스트 (복사용)')
            label.setFont(QFont('맑은 고딕', 10, QFont.Bold))
            rbar.addWidget(label)
            self.count = QLabel('공구 0개')
            self._style_muted(self.count)
            rbar.addWidget(self.count)
            # 조작 버튼들을 패널 오른쪽 끝이 아니라 왼쪽(라벨 바로 옆)에 모아
            # 배치한다(v1.5.9 요청) — addStretch()를 버튼들 뒤로 옮긴다.
            # '표 복사'까지 이 행의 버튼들은 폰트/크기를 1.3배로 키운다(v1.6.0).
            row_button_font = QFont('맑은 고딕', 13)
            self._ghost_buttons = []
            # v1.6.8: 산출 모드에서는 장비 설정 패널이 숨겨져(set_mode) 선반
            # <-> MCT를 바꿀 방법이 없었다 — 장비 콤보와 완전 연동되는 축약
            # 콤보를 여기 둔다(is_lathe_program()이 유일한 진실 원천이므로
            # 파서/표 스키마/PDF/다음공구검색이 전부 자동으로 따라온다).
            self._last_mct_machine_type = self._load_last_mct_machine_type()
            self.tool_mode_combo = QComboBox()
            self.tool_mode_combo.setFont(row_button_font)
            # v1.6.9: 항목 표기에서 "MCT"를 뺐다 — 선반/밀링만 남긴다
            # (사용자 확정, 2026-09-06). 판정 로직(_tool_mode_combo_changed)은
            # '선반' 문자열만 비교하므로 영향 없다.
            self.tool_mode_combo.addItems(['밀링', '선반'])
            self.tool_mode_combo.setCurrentText(
                '선반' if self.is_lathe_program() else '밀링'
            )
            # v1.7.2: 보이는 창에서 문자가 화살표에 가려 잘리는 문제 —
            # 항목 문구 실측 폭 + 여유(TOOL_MODE_COMBO_EXTRA_PX)를 최소
            # 폭으로 두고, 폭 정책도 항상 내용에 맞추게 한다.
            combo_metrics = QFontMetrics(row_button_font)
            widest_item = max(
                combo_metrics.horizontalAdvance(text)
                for text in ('밀링', '선반')
            )
            self.tool_mode_combo.setMinimumWidth(widest_item + TOOL_MODE_COMBO_EXTRA_PX)
            self.tool_mode_combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
            self.tool_mode_combo.currentIndexChanged.connect(self._tool_mode_combo_changed)
            rbar.addWidget(self.tool_mode_combo)
            # v2.2.8: 버튼마다 기능 아이콘을 붙인다(글자는 그대로).
            btn_delete = self._add_button(rbar, '삭제', self.delete_selected, row_button_font)
            self._ghost_buttons.append(btn_delete)
            self._set_button_icon(btn_delete, 'trash', '선택한 행 삭제')
            btn_edit = self._add_button(rbar, '수정', self.edit_selected, row_button_font)
            self._ghost_buttons.append(btn_edit)
            self._set_button_icon(btn_edit, 'pencil', '선택한 행 수정 (더블클릭)')
            btn_add_row = self._add_button(rbar, '행 추가', self.add_row, row_button_font)
            self._ghost_buttons.append(btn_add_row)
            self._set_button_icon(btn_add_row, 'plus', '빈 행 추가')
            btn_type_list = self._add_button(rbar, '이름 경우의 수', self.show_type_list, row_button_font)
            self._ghost_buttons.append(btn_type_list)
            self._set_button_icon(btn_type_list, 'list', '공구 이름 → TYPE 변환표 편집')
            # v2.6.9: 편집 묶음 | 구분선 | 출력 묶음(머리글 포함, 표 복사, PDF 출력 — PDF가 마지막·유일한 채움)
            self._rbar_separator = QFrame()
            self._rbar_separator.setFixedSize(1, 20)
            rbar.addWidget(self._rbar_separator)
            self.with_header = QCheckBox('머리글 포함')
            self.with_header.setFont(row_button_font)
            rbar.addWidget(self.with_header)
            self.copy_button = self._add_button(rbar, '표 복사', self.copy_table, row_button_font)
            self._set_button_icon(self.copy_button, 'copy', '표를 복사 (엑셀에 Ctrl+V)', color_key='text')
            # v2.9.2: 열려 있는 CATIA 드로잉의 테이블에 넣는다(좁으면 아이콘만).
            self._catia_process = None
            self.catia_button = CollapsingButton('CATIA로 보내기')
            self.catia_button.setFont(row_button_font)
            self.catia_button.clicked.connect(self.send_to_catia)
            rbar.addWidget(self.catia_button)
            self._set_button_icon(self.catia_button, 'send_table',
                                  'CATIA로 보내기 — 펼쳐 둔 시트의 Tool_list_table 테이블에 입력', color_key='text')
            self.pdf_button = self._add_button(rbar, 'PDF 출력', self.export_pdf, row_button_font)
            self._set_button_icon(self.pdf_button, 'pdf', 'PDF로 저장하고 바로 열기', color_key='primary_button_text')
            self._style_export_buttons()
            rbar.addStretch()
            layout.addLayout(rbar)

            self.metadata_summary = QLabel('출력 정보: -')
            self._style_info_panel(self.metadata_summary)
            layout.addWidget(self.metadata_summary)

            # v1.6.5: 열 구성은 밀링/선반에 따라 다르므로(_configure_table_
            # columns) 여기서는 빈 표만 만들고, 실제 열 개수/헤더/폭은
            # 아래에서 한 번에 잡는다.
            self.table = ToolTableWidget(0, 0)
            # v1.6.3: 표 폭이 바뀔 때마다(스플리터 드래그 포함) 폰트/셀 폭을
            # 다시 맞춰 가로 스크롤바가 생기지 않게 한다.
            self.table.resized.connect(self._relayout_tool_table)
            # v2.5.5: 표 확대·축소(Ctrl+휠) — 확대하면 가로 스크롤바가 생긴다.
            self._tool_zoom = 1.0
            self.table.zoom_requested.connect(self._zoom_tool_table)
            self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            self.table.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            # v1.7.8: REMARK 열의 "(G41)" 표기만 굵게 그리는 델리게이트.
            # 부모를 self.table로 둬 표와 수명을 같이한다.
            self._remark_delegate = RemarkCompDelegate(self.table)
            # v1.5.9: 표기 폰트를 기존(미지정 기본 폰트, ~9pt)의 1.6배로 키운다
            # — 행 높이는 Qt가 이 폰트 크기에 맞춰 함께 자동으로 커진다.
            # v1.6.2: 요청대로 그 폰트/셀 폭을 다시 15% 줄인다(COPY_TABLE_SCALE).
            table_font = QFont('맑은 고딕')
            table_font.setPointSizeF(TABLE_FONT_PT)
            table_header_font = QFont('맑은 고딕', weight=QFont.Bold)
            table_header_font.setPointSizeF(TABLE_FONT_PT)
            self.table.setFont(table_font)
            self.table.horizontalHeader().setFont(table_header_font)
            self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
            self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
            self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
            self.table.setAlternatingRowColors(True)
            self.table.verticalHeader().setVisible(False)
            header = self.table.horizontalHeader()
            header.setSectionResizeMode(QHeaderView.Interactive)
            self._table_columns_is_lathe = None
            self._configure_table_columns()
            self.table.doubleClicked.connect(lambda _index: self.edit_selected())
            layout.addWidget(self.table, 1)

            self.tool_panel_hint = QLabel('행을 더블클릭하거나 수정/추가 버튼으로 직접 편집할 수 있습니다. (N번호 ~ 공구 교체 사이 괄호 주석을 읽음 / 밀링 M6T, 선반 Tnn00)')
            self._style_faint(self.tool_panel_hint)
            layout.addWidget(self.tool_panel_hint)
            self.stack.addWidget(panel)

        def set_window_icon(self):
            icon_path = resource_path('assets/nc_tool_list.ico')
            if Path(icon_path).exists():
                self.setWindowIcon(QIcon(icon_path))

        def set_mode(self, mode):
            if mode != 'viewer':
                self.pause_playback()
            self.current_mode = mode
            is_viewer = mode == 'viewer'
            self.stack.setCurrentIndex(1 if is_viewer else 0)
            self.filter_panel.setVisible(is_viewer)
            for widget in getattr(self, '_viewer_only_toolbar', ()):
                if widget is not None:
                    widget.setVisible(is_viewer)
            # 버튼 수가 바뀌었으니 한 줄 상단바 폭을 다시 맞춘다(숨김 화살표가 항상 보이게).
            self._update_top_bar_density(force=True)
            if not is_viewer:
                self.set_machine_panel_expanded(False)
            if is_viewer:
                self._restore_input_splitter_sizes()
            self.btn_tool_mode.setChecked(not is_viewer)
            self.btn_viewer_mode.setChecked(is_viewer)
            self._style_mode_buttons()
            if is_viewer:
                self.sync_viewer_from_source()
                self.log_gl_info()

        def _style_mode_buttons(self):
            t = self.theme
            # v1.6.2: "툴리스트 산출 모드"/"Viewer 모드" 버튼을 "도움말" 버튼과
            # 같은 크기로 맞춘다 — 패딩을 도움말/About이 쓰는 전역 기본값
            # (4px 8px)과 같게 둔다(이전엔 7px 12px로 더 컸다).
            # v2.5.6: 활성 모드는 강조색이 아니라 한 단계 밝은 면 + 얇은 선(실행 버튼만 강조색).
            active = ('QToolButton { background: %s; color: %s; border: 1px solid %s; border-radius: 6px;'
                      ' padding: 4px 8px; }' % (t['toolbar_active'], t['text'], t['toolbar_sep']))
            inactive = ('QToolButton { background: transparent; color: %s; border: 1px solid transparent;'
                        ' border-radius: 6px; padding: 4px 8px; }'
                        'QToolButton:hover { background: %s; }' % (t['muted_text'], t['toolbar_hover']))
            self.btn_tool_mode.setStyleSheet(active if self.current_mode == 'tool' else inactive)
            self.btn_viewer_mode.setStyleSheet(active if self.current_mode == 'viewer' else inactive)
            self._refresh_icons()

        def source_changed(self):
            if self.edit_mode:
                # v2.2.7: 편집 내용을 툴리스트/공구 패스에 즉시 반영한다(입력이 멈춘 뒤 디바운스).
                if self.play_timer.isActive():
                    self.pause_playback()
                if self._table_manually_edited and not self._edit_refresh_paused:
                    if not self._confirm_table_loss():
                        self._edit_refresh_paused = True
                if self._edit_refresh_paused:
                    # 표는 그대로 두고 공구 패스만 갱신한다.
                    if self.current_mode == 'viewer':
                        self.viewer_update_timer.start(450)
                else:
                    self.edit_refresh_timer.start(400)
                return
            if self.current_mode == 'viewer':
                self.viewer_update_timer.start(450)

        def source_cursor_changed(self):
            if self.current_mode != 'viewer':
                return
            if self.edit_mode and (
                self.edit_refresh_timer.isActive() or self.viewer_update_timer.isActive()
            ):
                return  # v2.2.7: 아직 반영 전인 낡은 경로 기준으로 커서를 해석하지 않는다
            if self._seq_driven:
                # v1.7.6: _goto_seq()가 옮긴 커서다 — 이미 seq 기준으로
                # 정확히 갱신했으므로 여기서 다시 줄 기준으로 해석하면
                # 오히려 어긋난다(예: 반복 구간에서 마지막 실행으로
                # 되돌아감). 그대로 무시한다.
                return
            # v1.7.6: 문서 줄을 seq로 해석할 때 "마지막 실행"이 아니라
            # 지금 재생 위치(playback_seq)에 가장 가까운 실행 회차를
            # 고른다(§3.5) — 반복 호출 구간에서 클릭 등으로 옮겨도 보고
            # 있던 회차 맥락이 유지된다. 실제로 반영된 seq로
            # playback_seq도 재동기화한다.
            seq = self.viewer.set_cursor_line(
                self.src.textCursor().blockNumber(), near_seq=self.playback_seq
            )
            if seq is not None:
                self.playback_seq = seq
            self._update_playback_progress()

        def toggle_pg_match_mode(self, enabled):
            """PG 매칭 모드를 켜고 끈다.

            켤 때는 프로그램 입력창에 포커스를 줘서 방향키가 바로 먹게 하고, 커서가
            필터에서 선택되지 않은 공정 위에 있으면(= 아무것도 그려지지 않아 고장으로
            오인할 상황) 선택된 공정 중 첫 번째의 시작 지점으로 커서를 옮겨준다.

            v1.7.6: 방향키를 실행 순서(seq) 기준으로 바꾸는 것도 이 모드에서만
            켠다(플랜 결정 B) — 꺼지면 ProgramTextEdit이 기존 문서 줄 이동으로
            돌아간다.
            """
            self.viewer.set_pg_match_mode(enabled)
            self.src.seq_step_enabled = enabled
            if not enabled:
                self.pause_playback()
                return
            self.src.setFocus()
            selected = getattr(self.viewer, 'selected_tools', None)
            first_seq_map = getattr(self.viewer, 'process_first_seq', None)
            line_to_tool = getattr(self.viewer, 'line_to_tool_map', None)
            if not callable(selected) or not first_seq_map or line_to_tool is None:
                return
            selected_processes = selected()
            if not selected_processes:
                return
            current_process = line_to_tool.get(self.src.textCursor().blockNumber())
            if current_process in selected_processes:
                return
            for process_key in first_seq_map:
                if process_key in selected_processes:
                    self._goto_seq(first_seq_map[process_key])
                    return

        def jump_to_process_line(self, line_index):
            """공정별 필터 항목을 클릭하거나(공정 시작 줄) 경로를 클릭하면
            (도착 지점 줄) 프로그램 입력창의 해당 위치로 이동한다.

            텍스트를 선택(KeepAnchor)하지 않고 커서만 놓는다 — 행 강조는
            _highlight_current_line의 전체 폭 블럭이 담당하므로 파란 선택 영역과
            겹치지 않고, 방향키 첫 입력이 선택 해제로 소비되는 것도 막는다.

            v1.7.6: 커서 이동 자체는 그대로 두고(문서 줄 기준 — 필터/경로
            클릭은 언제나 원본 줄번호를 들고 있다), cursorPositionChanged ->
            source_cursor_changed()가 그 줄을 seq로 해석해 시뮬레이션과
            playback_seq를 맞춰 준다. 재생/방향키처럼 seq를 직접 아는
            경우는 이 메서드가 아니라 _goto_seq()를 쓴다.
            """
            block = self.src.document().findBlockByNumber(max(0, int(line_index)))
            if not block.isValid():
                return
            self.src.setTextCursor(QTextCursor(block))
            self.src.ensureCursorVisible()
            self.src.setFocus()

        def _goto_seq(self, seq):
            """v1.7.6: 시뮬레이션 위치를 seq(실행 순서)로 정확히 맞춘다 —
            재생 틱/방향키/되감기/F6·F8가 전부 이걸 거친다. 에디터 커서를
            그 seq가 가리키는 원본 줄로 옮기되, 그 사이
            cursorPositionChanged가 다시 줄 기준으로 재해석하지 않도록
            `_seq_driven`으로 감싼다(그렇지 않으면 반복 구간에서 "마지막
            실행"으로 되튕길 수 있다)."""
            total = self.viewer.sequence_length()
            seq = max(0, min(int(seq), total - 1)) if total else max(0, int(seq))
            self.playback_seq = seq
            self._update_playback_progress()
            # v2.2.5: 다른 위치로 옮기면 진행 중이던 휴즈 대기는 끝난다
            # (재생 틱은 이 호출 뒤에 새 휴즈를 건다).
            self._dwell_remaining = 0.0
            line_index = self.viewer.line_at_seq(seq)
            block = self.src.document().findBlockByNumber(max(0, int(line_index)))
            if block.isValid():
                self._seq_driven = True
                try:
                    self.src.setTextCursor(QTextCursor(block))
                    self.src.ensureCursorVisible()
                    self.src.setFocus()
                finally:
                    self._seq_driven = False
            self.viewer.set_cursor_seq(seq)

        def _step_seq(self, direction):
            """ProgramTextEdit.stepRequested(↓/↑, PG 매칭 모드에서만 발생) —
            현재 재생 위치에서 실행 순서로 한 칸 옮긴다(요구 4). 재생 중이면
            재생 타이머는 그대로 두어(멈추지 않음) 진행 중에도 손으로 미세
            조정할 수 있게 한다."""
            if self.current_mode != 'viewer' or not getattr(self.viewer, 'pg_match_mode', False):
                return
            self._goto_seq(self.playback_seq + (1 if direction > 0 else -1))

        def _load_playback_speed(self):
            raw = self.layout_settings.value('playback_speed', 1)
            try:
                value = int(float(raw))
            except (TypeError, ValueError):
                value = 1
            value = max(1, min(MAX_PLAYBACK_SPEED, value))
            try:
                from nc_viewer_widget import snap_playback_speed
                return snap_playback_speed(value)      # v2.4.2: 드롭업 선택지로 맞춘다
            except ImportError:
                return value

        def _update_playback_progress(self):
            """v2.4.2: 재생바 = 시뮬레이션 진행 상태(실행 순서 위치 / 전체)."""
            bar = getattr(self.viewer, 'playback_bar', None)
            if bar is None:
                return
            bar.set_progress(self.playback_seq, self.viewer.sequence_length())

        def set_playback_speed(self, value):
            self.play_speed = max(1, min(MAX_PLAYBACK_SPEED, int(value)))
            self.layout_settings.setValue('playback_speed', self.play_speed)

        def _load_program_font_size(self):
            raw = self.layout_settings.value('program_font_size', PROGRAM_FONT_DEFAULT_PT)
            try:
                value = float(raw)
            except (TypeError, ValueError):
                value = PROGRAM_FONT_DEFAULT_PT
            return max(PROGRAM_FONT_MIN_PT, min(PROGRAM_FONT_MAX_PT, value))

        def _restore_program_font_size(self):
            """v1.7.3: Ctrl+휠로 바꾼 프로그램 입력창 폰트 크기를 다음 실행에도
            유지한다 — self.src.setFont(mono) 이후에 호출해야 여기서 되돌린
            값이 덮어써지지 않는다."""
            font = self.src.font()
            font.setPointSizeF(self._load_program_font_size())
            self.src.setFont(font)

        def _save_program_font_size(self):
            size = self.src.font().pointSizeF()
            if size <= 0:
                size = self.src.font().pointSize()
            if size <= 0:
                return
            clamped = max(PROGRAM_FONT_MIN_PT, min(PROGRAM_FONT_MAX_PT, size))
            self.layout_settings.setValue('program_font_size', clamped)

        @staticmethod
        def _as_bool_setting(raw, default):
            if raw is None:
                return default
            if isinstance(raw, str):
                return raw.strip().lower() in ('1', 'true', 'yes')
            return bool(raw)

        def _load_playback_stop_options(self):
            """정지 옵션 체크 상태와 텍스트 정지 입력값을 layout_settings에서 복원한다.
            기본값: 정지·옵션정지 켜짐, 텍스트 정지 꺼짐, 정지 문자 비어 있음."""
            self.stop_text_check.setChecked(
                self._as_bool_setting(self.layout_settings.value('stop_at_text', None), False)
            )
            self.stop_text_input.setText(str(self.layout_settings.value('stop_text_value', '') or ''))
            self.stop_m00_check.setChecked(
                self._as_bool_setting(self.layout_settings.value('stop_at_m00', None), True)
            )
            self.stop_m01_check.setChecked(
                self._as_bool_setting(self.layout_settings.value('stop_at_m01', None), True)
            )

        def _on_stop_text_check_toggled(self, checked):
            self.stop_text_input.setEnabled(checked)

        def _save_playback_stop_options(self, *_args):
            self.layout_settings.setValue('stop_at_text', self.stop_text_check.isChecked())
            self.layout_settings.setValue('stop_text_value', self.stop_text_input.text())
            self.layout_settings.setValue('stop_at_m00', self.stop_m00_check.isChecked())
            self.layout_settings.setValue('stop_at_m01', self.stop_m01_check.isChecked())

        # ---------- PG 매칭 실시간 형상 (v2.3.3) ----------
        def _on_sim_live_toggled(self, checked):
            self.layout_settings.setValue('sim_live_shape', bool(checked))
            if hasattr(self.viewer, 'set_sim_live_enabled'):
                self.viewer.set_sim_live_enabled(checked)
            self._refresh_sim_live_ui()

        def _on_collision_seq_requested(self, seq):
            """v2.9.6: 충돌 목록에서 고른 곳으로 이동. 재생 중이었으면 멈춘다."""
            self.pause_playback()
            self._goto_seq(seq)

        def _on_stock_applied(self):
            """v2.6.6: 소재 [적용] 직후 PG 매칭과 실시간 형상을 자동으로 켠다 — 작업자가 빠뜨려
            시뮬레이션이 안 보이는 실수를 막는다. [가공형상 즉시 보기]는 뷰어가 이미 꺼 둔다."""
            if self.current_mode != 'viewer':
                return
            if not self.pg_match_check.isChecked():
                self.pg_match_check.setChecked(True)      # toggled → toggle_pg_match_mode
            if not self.sim_live_check.isChecked():
                self.sim_live_check.setChecked(True)      # toggled → _on_sim_live_toggled
            self._refresh_sim_live_ui()

        def _sim_stock_ready(self):
            return bool(getattr(self.viewer, 'sim_enabled', False)
                        and getattr(self.viewer, 'sim_stock', None) is not None)

        def _refresh_sim_live_ui(self):
            """소재가 적용돼 있을 때만 [실시간 형상]을 켤 수 있다. 재생 배속 상한 표시도 맞춘다."""
            check = getattr(self, 'sim_live_check', None)
            if check is None:
                return
            ready = self._sim_stock_ready()
            check.setEnabled(ready)
            if ready:
                check.setToolTip(
                    'PG 매칭 재생·방향키로 공구가 지나가는 대로 소재를 깎아 보입니다.\n'
                    '재생 배속 제한은 없고, 형상 계산이 늦으면 재생이 기다립니다.')
            else:
                check.setToolTip('[소재]에서 소재를 적용하면 켤 수 있습니다.\n'
                                 'PG 매칭 재생·방향키로 공구가 지나가는 대로 소재를 깎아 보입니다.')
            bar = getattr(self.viewer, 'playback_bar', None)
            if bar is not None and hasattr(bar, 'set_speed_cap'):
                bar.set_speed_cap(self.effective_speed_cap())

        def effective_speed_cap(self):
            cap_of = getattr(self.viewer, 'sim_live_speed_cap', None)
            return cap_of() if cap_of is not None else None

        def effective_playback_speed(self):
            """실제로 재생할 배속(줄/초) — [실시간 형상]이면 상한으로 묶는다(D-4)."""
            cap = self.effective_speed_cap()
            return self.play_speed if cap is None else min(self.play_speed, cap)

        def start_playback(self):
            """PG 매칭 자동 재생을 시작한다. PG 매칭이 꺼져 있거나 뷰어 모드가 아니면 무시한다."""
            if self.current_mode != 'viewer' or not getattr(self.viewer, 'pg_match_mode', False):
                return
            self._play_carry = 0.0
            self._play_clock = None
            self._dwell_remaining = 0.0
            if hasattr(self.viewer, 'clear_collision_stop'):
                self.viewer.clear_collision_stop()
            # v1.7.6: 재생을 이어갈 seq 기준점을 지금 커서 위치로 맞춘다 —
            # 정지 상태에서 사용자가 필터/방향키/클릭으로 다른 곳에 커서를
            # 두고 다시 재생을 누르면 그 자리에서부터 이어져야 한다.
            seq = self.viewer.resolve_seq_for_line(
                self.src.textCursor().blockNumber(), self.playback_seq
            )
            if seq is not None:
                self.playback_seq = seq
            self.play_timer.start()
            bar = getattr(self.viewer, 'playback_bar', None)
            if bar is not None:
                bar.set_playing(True)

        def pause_playback(self):
            self.play_timer.stop()
            finish = getattr(self.viewer, 'table_anim_finish', None)
            if finish is not None:
                finish()                          # v2.6.7: 돌던 회전축은 바로 목표 각도로 맞춘다
            self._dwell_remaining = 0.0
            bar = getattr(self.viewer, 'playback_bar', None)
            if bar is not None:
                bar.set_playing(False)

        def toggle_playback(self):
            """F7 단축키 등에서 쓰는 재생/정지 토글. play_timer의 동작 여부가
            재생 상태의 단일 진실 소스이므로 이를 그대로 확인한다."""
            if self.play_timer.isActive():
                self.pause_playback()
            else:
                self.start_playback()

        def _playback_tick(self):
            """50ms마다 호출된다. 배속에 맞는 만큼 seq(실행 순서)를 전진시키고,
            그 사이에 체크된 정지 옵션(텍스트 정지/M00/M01)이나 시퀀스 끝을
            만나면 그 지점에서 멈춘다.

            v1.7.6: 문서 줄이 아니라 seq를 전진시킨다(§3.2). M98/M99로
            확장된 시퀀스는 이미 "M98 호출 -> 서브프로그램 본문 -> M99
            복귀 -> 다음 줄" 순서로 짜여 있고 마지막 원소가 M30
            줄이라(요구 1), 서브프로그램 진입/복귀/M30 종료가 이 전진
            하나로 전부 해결된다. M98이 없는 파일은 seq == 문서 줄이라
            동작이 예전과 완전히 같다(회귀 없음)."""
            if self.current_mode != 'viewer' or not getattr(self.viewer, 'pg_match_mode', False):
                self.pause_playback()
                return
            total = self.viewer.sequence_length()
            if not total:
                self.pause_playback()
                return
            current_seq = self.playback_seq
            # v3.3.0: 화면 갱신 때문에 틱이 늦어지면 실제로 지난 시간만큼 전진한다(배속이 느려지지 않게, 최대 0.25초)
            interval_sec = self.play_timer.interval() / 1000.0
            now, last = time.monotonic(), self._play_clock
            self._play_clock = now
            if last is not None:
                interval_sec = max(interval_sec, min(now - last, 0.25))
            if self._dwell_remaining > 0.0:
                # v2.2.5: G4 휴즈 중 — 그 줄에 머문다.
                self._dwell_remaining -= interval_sec
                if self._dwell_remaining > 1e-9:
                    return
                self._dwell_remaining = 0.0
                self._play_carry = 0.0
                return
            rotating = getattr(self.viewer, 'table_anim_active', None)
            if rotating is not None and rotating():
                # v2.6.7: A·B·C 회전축이 아직 목표 각도로 도는 중 — 다 돌 때까지 다음 줄로 넘어가지 않는다.
                self._play_carry = 0.0
                return
            busy = getattr(self.viewer, 'sim_live_busy', None)
            if busy is not None and busy():
                # v2.3.3: 실시간 형상 계산이 아직 돌고 있다 — 형상이 공구보다 뒤처지지
                # 않도록 이 틱은 진행하지 않고 기다린다.
                return
            self._play_carry += self.effective_playback_speed() * interval_sec
            steps = int(self._play_carry)
            if steps <= 0:
                return
            self._play_carry -= steps
            target_seq = min(current_seq + steps, total - 1)
            needle = self.stop_text_input.text()
            stop_text = self.stop_text_check.isChecked()
            stop_m00 = self.stop_m00_check.isChecked()
            stop_m01 = self.stop_m01_check.isChecked()
            document = self.src.document()
            dwell_at = getattr(self.viewer, 'dwell_seconds_at_seq', None)
            stop_seq = None
            dwell_seq = None
            rotate_seq = None
            rotate_at = getattr(self.viewer, 'table_rotation_changes_at', None)
            collision_at = getattr(self.viewer, 'collision_stop_seq', None)
            collision_seq = collision_at(current_seq, target_seq) if collision_at is not None else None
            for seq in range(current_seq + 1, target_seq + 1):
                block = document.findBlockByNumber(self.viewer.line_at_seq(seq))
                if block.isValid() and line_stops_playback(
                    block.text(), needle, stop_text, stop_m00, stop_m01
                ):
                    stop_seq = seq
                    break
                if seq == collision_seq:
                    stop_seq = seq                # v2.9.6: 홀더·바이스·급속 충돌
                    break
                if dwell_at is not None and dwell_at(seq) > 0.0:
                    dwell_seq = seq
                    break
                if rotate_at is not None and rotate_at(seq):
                    rotate_seq = seq              # v2.6.7: 회전축 인덱스 줄에서 한 번 멈춰 회전을 보인다
                    break
            if stop_seq is not None:
                destination = stop_seq
            elif dwell_seq is not None:
                destination = dwell_seq
            elif rotate_seq is not None:
                destination = rotate_seq
            else:
                destination = target_seq
            if destination != current_seq:
                # v2.6.0: 재생 중에만 테이블 회전이 천천히 따라 돈다(방향키·클릭 이동은 바로 맞춘다).
                self.viewer.table_anim_speed = self.effective_playback_speed()
                try:
                    self._goto_seq(destination)
                finally:
                    self.viewer.table_anim_speed = None
            if stop_seq is not None or destination >= total - 1:
                self.pause_playback()
                if collision_seq is not None and destination == collision_seq:
                    self.viewer.show_collision_stop(collision_seq)
            elif dwell_seq is not None:
                self._dwell_remaining = dwell_at(dwell_seq)
                self._play_carry = 0.0

        def playback_rewind(self):
            """현재 커서가 속한 공정의 시작 지점(seq)으로 되감고 정지한다."""
            self.pause_playback()
            first_seq_map = getattr(self.viewer, 'process_first_seq', None)
            line_to_tool = getattr(self.viewer, 'line_to_tool_map', None)
            start_seq = 0
            if first_seq_map and line_to_tool is not None:
                current_process = line_to_tool.get(self.src.textCursor().blockNumber())
                start_seq = first_seq_map.get(current_process, 0)
            self._goto_seq(start_seq)

        def playback_prev_tool(self):
            self._jump_relative_tool(-1)

        def playback_next_tool(self):
            self._jump_relative_tool(1)

        def _jump_relative_tool(self, direction):
            """필터에서 선택된 공정들의 시작 지점(seq) 중, 현재 재생 위치
            기준 앞/뒤로 가장 가까운 곳으로 점프한다. 재생 중이었으면 재생
            상태를 유지한다."""
            # v1.6.1: F6/F8 단축키가 뷰어/PG 매칭 모드 밖에서도 커서를
            # 움직이지 않도록, start_playback()과 같은 조건으로 막는다.
            if self.current_mode != 'viewer' or not getattr(self.viewer, 'pg_match_mode', False):
                return
            # v2.6.6: 공구 교체(M6) 줄이 아니라 그 공정의 첫 N 시퀀스 줄로 간다 — 공정 머리말
            # 주석이 함께 보인다. 시작 N 줄에 서 있으면 그 공정 안에 있는 것으로 본다(다음 = 다음 공정).
            selected = getattr(self.viewer, 'selected_tools', None)
            marker_list = getattr(self.viewer, 'process_marker_list', None)
            if not callable(selected) or not callable(marker_list):
                return
            ordered_seqs = [seq for seq, _key in marker_list(selected())]
            if not ordered_seqs:
                return
            target = pick_relative_marker(ordered_seqs, self.playback_seq, direction)
            self._goto_seq(target)

        def _highlight_current_line(self):
            """읽기전용 프로그램 편집기에서 커서가 있는 행을 가로 전체 폭 블럭으로 칠한다."""
            selection = QTextEdit.ExtraSelection()
            selection.format.setBackground(QColor(self.theme['current_line']))
            selection.format.setProperty(QTextFormat.FullWidthSelection, True)
            selection.cursor = self.src.textCursor()
            selection.cursor.clearSelection()
            self.src.setExtraSelections([selection])

        def is_lathe_program(self):
            """현재 선택된 장비가 선반인가. 공구 교체 기준(M6 Tnn / Tnn00)이
            갈리므로 파싱과 '다음공구검색'이 이 값을 본다(v1.6.4)."""
            combo = getattr(self, 'machine_type_combo', None)
            if combo is not None:
                return is_lathe_machine(combo.currentData() or combo.currentText())
            return is_lathe_machine(getattr(self, 'current_machine_type', ''))

        def active_columns(self):
            """현재 장비가 선반이면 선반 전용 4열(TOOL NO/INSERT/홀더/
            REMARK), 아니면 기존 밀링 16열(v1.6.5). 표 생성/편집/복사가
            전부 이 메서드를 거치므로 두 양식이 서로 섞이지 않는다."""
            return LATHE_COLUMNS if self.is_lathe_program() else COLUMNS

        def active_col_width(self, key):
            if self.is_lathe_program():
                widths = self._lathe_dynamic_col_width or LATHE_COL_WIDTH
                return widths.get(key, 60)
            if key == 'REMARK':
                return self._mill_remark_width
            return COL_WIDTH.get(key, 60)

        def _active_col_width_total(self):
            if self.is_lathe_program():
                widths = self._lathe_dynamic_col_width or LATHE_COL_WIDTH
                return sum(widths.values())
            return _COL_WIDTH_TOTAL - COL_WIDTH['REMARK'] + self._mill_remark_width

        def _update_lathe_dynamic_col_width(self, rows):
            """v1.6.6: 선반 표는 폰트를 줄이지 않고(요청) 셀이 잘리지 않게
            해야 하므로, 실제 헤더/행 내용의 표시 폭을 재서 고정폭
            (LATHE_COL_WIDTH)보다 넓은 경우에만 그 값을 쓴다."""
            if not self.is_lathe_program():
                self._lathe_dynamic_col_width = {}
                # v2.5.8: 밀링 REMARK도 "M300H3: N3, N7 · M200: N3" 같은 긴 2줄이
                # 잘리지(가려지지) 않게 내용 폭만큼 넓힌다(기준 폭보다 좁아지진 않음).
                font = QFont('맑은 고딕')
                font.setPointSizeF(TABLE_FONT_PT)
                bold_font = QFont('맑은 고딕', weight=QFont.Bold)
                bold_font.setPointSizeF(TABLE_FONT_PT)
                metrics, bold_metrics = QFontMetrics(font), QFontMetrics(bold_font)
                widest = max((_measure_remark_width(str(row.get('REMARK') or ''), metrics, bold_metrics)
                              for row in rows), default=0)
                self._mill_remark_width = max(COL_WIDTH['REMARK'],
                                              widest + TABLE_CELL_PADDING_PX * 2 + 12)
                return
            font = QFont('맑은 고딕')
            font.setPointSizeF(TABLE_FONT_PT)
            metrics = QFontMetrics(font)
            bold_font = QFont('맑은 고딕', weight=QFont.Bold)
            bold_font.setPointSizeF(TABLE_FONT_PT)
            bold_metrics = QFontMetrics(bold_font)
            widths = {}
            for key, label in LATHE_COLUMNS:
                content_width = metrics.horizontalAdvance(str(label))
                for row in rows:
                    text = str(row.get(key, ''))
                    if not text:
                        continue
                    # v1.7.8: REMARK의 "(G41)" 부분은 굵은 글꼴로 그려지므로
                    # 그만큼 더 넓게 재야 셀이 잘리지 않는다.
                    if key == 'REMARK':
                        width = _measure_remark_width(text, metrics, bold_metrics)
                    else:
                        width = metrics.horizontalAdvance(text)
                    content_width = max(content_width, width)
                measured = content_width + TABLE_CELL_PADDING_PX * 2 + 12
                widths[key] = max(measured, LATHE_COL_WIDTH.get(key, 60))
            self._lathe_dynamic_col_width = widths

        def _configure_table_columns(self):
            """선반/밀링 전환에 맞춰 표 열 구성(개수/헤더/폭)을 다시 잡는다
            (v1.6.5). 열 스키마 자체가 바뀌므로 기존 행은 비운다.

            여기서는 "기준(1배)" 폭만 잡고 _relayout_tool_table()은 부르지
            않는다 — __init__ 시점(패널이 아직 실제 폭으로 배치되기 전)에도
            불리므로, 지금 리레이아웃을 하면 뷰포트 폭이 임시로 작아 보여
            표 폰트가 영구히 축소된 채로 굳어버린다(초기 폰트는 기존처럼
            resized 시그널/run()이 나중에 알아서 맞춘다)."""
            lathe = self.is_lathe_program()
            columns = LATHE_COLUMNS if lathe else COLUMNS
            self.table.setRowCount(0)
            self.table.setColumnCount(len(columns))
            self.table.setHorizontalHeaderLabels([label for _key, label in columns])
            for index, (key, _label) in enumerate(columns):
                self.table.setColumnWidth(index, self.active_col_width(key))
                if key == 'REMARK':
                    self.table.setItemDelegateForColumn(index, self._remark_delegate)
            self._table_columns_is_lathe = lathe
            self.update_count()

        def parsed_program_data(self, source_text=None):
            source_text = self.src.toPlainText() if source_text is None else source_text
            lathe = self.is_lathe_program()
            if hasattr(self, 'nc_highlighter'):
                self.nc_highlighter.set_lathe(lathe)
            # 장비를 바꾸면 같은 원문이라도 공구 교체 기준/열 양식이 달라지므로
            # 캐시 키에 선반 여부도 함께 넣는다.
            if source_text != self._last_parsed_source or lathe != self._last_parsed_lathe:
                self._last_parsed_source = source_text
                self._last_parsed_lathe = lathe
                self._last_parsed_metadata = parse_program_metadata(source_text)
                if lathe:
                    # v1.6.5: 선반은 밀링 parse_program()과 다른 전용 파서를
                    # 쓴다 — N번호/괄호 주석 2줄/Tnnnn 규약이 서로 다르다.
                    self._last_parsed_rows = parse_lathe_program(source_text, self.lathe_store)
                else:
                    self._last_parsed_rows = parse_program(source_text, self.name_types, lathe=False)
            return self._last_parsed_metadata, list(self._last_parsed_rows)

        def invalidate_parse_cache(self):
            self._last_parsed_source = None
            self._last_parsed_rows = []
            self._last_parsed_metadata = {key: '' for key in METADATA_ALIASES}

        def sync_viewer_from_source(self):
            source_text = self.src.toPlainText()
            if not source_text.strip():
                self.viewer.clear()
                return
            _metadata, rows = self.parsed_program_data(source_text)
            rows = rows or self.current_rows()
            self.viewer.set_source_text(
                source_text, self.tool_name_map(rows), self.tool_shape_map(rows),
            )
            # v1.7.6: 다시 파싱했으니 seq 테이블도 새로 만들어졌다 —
            # playback_seq를 그 커서 위치에 맞는 seq로 재동기화한다
            # (없으면 0으로, 기존 동작과 동일).
            seq = self.viewer.set_cursor_line(self.src.textCursor().blockNumber())
            self.playback_seq = seq if seq is not None else 0
            self._update_playback_progress()

        def mill_check_counts(self):
            """v2.3.2: (S값 불일치 공구 수, H번호 불일치 공구 수). 선반은 (0, 0)."""
            if self.is_lathe_program():
                return 0, 0
            keys = [key for key, _label in self.active_columns()]
            counts = []
            for key in ('SPINDL', 'NO'):
                col = keys.index(key)
                counts.append(sum(
                    1 for r in range(self.table.rowCount())
                    if self.table.item(r, col) is not None and self.table.item(r, col).data(Qt.UserRole)
                ))
            return tuple(counts)

        def mill_d_alert_count(self):
            """v2.6.9: 공구명 D ↔ 주석 DC가 다른 공구 수. 선반은 0."""
            if self.is_lathe_program():
                return 0
            keys = [key for key, _label in self.active_columns()]
            if 'D' not in keys:
                return 0
            col = keys.index('D')
            return sum(1 for r in range(self.table.rowCount())
                       if self.table.item(r, col) is not None and self.table.item(r, col).data(Qt.UserRole))

        def update_count(self):
            text = '공구 %d개' % self.table.rowCount()
            s_bad, h_bad = self.mill_check_counts()
            d_bad = self.mill_d_alert_count()
            if s_bad or h_bad or d_bad:
                # v2.3.2: 불일치 안내 — 붉은 칸에 마우스를 올리면 줄 번호가 보인다.
                if s_bad or h_bad:
                    text += ' · S값 불일치 %d · H번호 불일치 %d' % (s_bad, h_bad)
                if d_bad:
                    text += ' · D값 불일치 %d' % d_bad          # v2.6.9: 공구명 D ↔ 주석 DC
                self.count.setStyleSheet('color: %s;' % self.theme['error'])
                self.count.setToolTip('붉은 SPINDL/NO/D 칸에 마우스를 올리면 내용(프로그램 위치·값)이 보입니다.')
            else:
                self._style_muted(self.count)
                self.count.setToolTip('')
            self.count.setText(text)

        def update_metadata_summary(self):
            values = []
            for _column, label, key in PDF_METADATA_FIELDS:
                value = self.metadata.get(key) or '-'
                values.append('%s %s' % (label, value))
            self.metadata_summary.setText('출력 정보: ' + ' | '.join(values))

        def source_cursor_offset(self):
            return self.src.textCursor().position()

        def select_source_span(self, start, end):
            cursor = self.src.textCursor()
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.KeepAnchor)
            self.src.setTextCursor(cursor)
            self.src.ensureCursorVisible()
            self.src.setFocus()

        def set_search_status(self, text, error=False):
            self._search_status_error = error
            color = self.theme['error'] if error else self.theme['muted_text']
            self.search_status.setText(text)
            self.search_status.setStyleSheet('color: %s;' % color)

        def find_next_tool_change(self):
            lathe = self.is_lathe_program()
            result = find_next_tool_change_span(
                self.src.toPlainText(), self.source_cursor_offset(), lathe=lathe
            )
            if not result:
                self.set_search_status('Tnn00 항목 없음' if lathe else 'M6T 항목 없음', True)
                self.src.setFocus()
                return
            start, end, wrapped = result
            self.select_source_span(start, end)
            self.set_search_status('처음부터 검색' if wrapped else '공구 위치 선택')

        def find_prev_tool_change(self):
            """'이전공구검색' — 다음공구검색과 왕복해도 같은 지점을 다시 잡지 않도록
            선택 시작(selectionStart) 기준으로 위쪽을 찾는다(v1.7.9)."""
            lathe = self.is_lathe_program()
            result = find_prev_tool_change_span(
                self.src.toPlainText(), self.src.textCursor().selectionStart(), lathe=lathe
            )
            if not result:
                self.set_search_status('Tnn00 항목 없음' if lathe else 'M6T 항목 없음', True)
                self.src.setFocus()
                return
            start, end, wrapped = result
            self.select_source_span(start, end)
            self.set_search_status('끝에서부터 검색' if wrapped else '공구 위치 선택')

        def find_next_text(self):
            needle = self.search_text.text()
            if not needle:
                self.set_search_status('검색어 입력 필요', True)
                return
            result = find_next_literal_span(self.src.toPlainText(), needle, self.source_cursor_offset())
            if not result:
                self.set_search_status('검색 결과 없음', True)
                self.src.setFocus()
                return
            start, end, wrapped = result
            self.select_source_span(start, end)
            self.set_search_status('처음부터 검색' if wrapped else '검색 위치 선택')

        def _on_search_return_pressed(self):
            """Enter = 다음, Shift+Enter = 이전."""
            if QApplication.keyboardModifiers() & Qt.ShiftModifier:
                self.find_prev_text()
            else:
                self.find_next_text()

        def find_prev_text(self):
            """v2.6.1: 문자 검색 '이전' — 선택 시작 위치 기준으로 위쪽을 찾는다(다음과 왕복해도 같은 곳을 다시 잡지 않는다)."""
            needle = self.search_text.text()
            if not needle:
                self.set_search_status('검색어 입력 필요', True)
                return
            result = find_prev_literal_span(
                self.src.toPlainText(), needle, self.src.textCursor().selectionStart())
            if not result:
                self.set_search_status('검색 결과 없음', True)
                self.src.setFocus()
                return
            start, end, wrapped = result
            self.select_source_span(start, end)
            self.set_search_status('끝에서부터 검색' if wrapped else '검색 위치 선택')

        def next_tool_no(self):
            if self.is_lathe_program():
                # 선반은 TOOL NO가 Tnnnn(공구+옵셋)이라 밀링식 T%02d 자동
                # 채번이 맞지 않는다 — 빈칸으로 두고 직접 입력하게 한다.
                return ''
            numbers = []
            for row in range(self.table.rowCount()):
                value = self.table_text(row, 'NO').upper()
                match = re.fullmatch(r'T?(\d+)', value)
                if match:
                    numbers.append(int(match.group(1)))
            return 'T%02d' % (max(numbers, default=0) + 1)

        def add_row(self):
            values = {key: '' for key, _ in self.active_columns()}
            values['NO'] = self.next_tool_no()
            self.show_row_editor(values)

        def edit_selected(self):
            selected_rows = self.selected_rows()
            if not selected_rows:
                QMessageBox.information(self, '알림', '수정할 행을 먼저 선택하세요.')
                return
            row_index = selected_rows[0]
            row = {key: self.table_text(row_index, key) for key, _label in self.active_columns()}
            self.show_row_editor(row, row_index, self._row_sources(row_index))

        def delete_selected(self):
            selected_rows = self.selected_rows()
            if not selected_rows:
                QMessageBox.information(self, '알림', '삭제할 행을 먼저 선택하세요.')
                return
            reply = QMessageBox.question(
                self, '행 삭제', '%d개 행을 삭제할까요?' % len(selected_rows),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                return
            for row in sorted(selected_rows, reverse=True):
                self.table.removeRow(row)
            self._table_manually_edited = True
            self.update_count()
            if self.current_mode == 'viewer':
                self.sync_viewer_from_source()

        def selected_rows(self):
            return sorted({index.row() for index in self.table.selectionModel().selectedRows()})

        def table_text(self, row, key):
            column = [item_key for item_key, _label in self.active_columns()].index(key)
            item = self.table.item(row, column)
            return item.text() if item else ''

        # v1.6.5: 왼쪽 정렬할 열(문구가 긴 열) — 밀링/선반 공통으로 이 키에
        # 해당하면 왼쪽 정렬, 그 외(짧은 코드/숫자 열)는 가운데 정렬한다.
        _LEFT_ALIGN_COLUMN_KEYS = ('NAME', 'HOLDER', 'REMARK', 'INSERT')

        def show_row_editor(self, values, row_index=None, sources=None):
            dialog = QDialog(self)
            dialog.setWindowTitle('공구 행 수정' if row_index is not None else '공구 행 추가')
            grid = QGridLayout(dialog)
            columns = self.active_columns()
            lathe = self.is_lathe_program()
            editors = {}
            for index, (key, label) in enumerate(columns):
                column = (index // 8) * 2
                row = index % 8
                grid.addWidget(QLabel(label), row, column)
                current = str(values.get(key, ''))
                if lathe and key in self._LATHE_CHOICES:
                    editor = QComboBox()
                    editor.addItem('', '')
                    for data, text in self._LATHE_CHOICES[key]:
                        editor.addItem(text, data)
                else:
                    editor = QLineEdit()
                self._set_editor_value(editor, current)
                if lathe and key in LATHE_SPEC_KEYS:
                    hint = self._LATHE_FIELD_HINTS.get(key, '')
                    if (sources or {}).get(key) in lathe_insert_spec.PROGRAM_SPECIFIC_SOURCES:
                        hint += '\n※ 프로그램에서 온 값입니다 — 고쳐도 이번 표에서만 바뀝니다'
                    editor.setToolTip(hint)
                editors[key] = editor
                grid.addWidget(editor, row, column + 1)

            def value_of(key):
                editor = editors[key]
                if isinstance(editor, QComboBox):
                    return str(editor.currentData() or '').strip()
                return editor.text().strip()

            def set_value(key, text):
                self._set_editor_value(editors[key], text)

            buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
            if lathe:
                # v2.1.0: INSERT/홀더 문구에서 R/T/PITCH/종류/방향을 다시 추천받는다(고칠 수 있다).
                auto_button = QPushButton('자동 추천')
                auto_button.setToolTip(
                    'INSERT/홀더 문구로 R·T·PITCH·종류·방향을 다시 채웁니다.\n'
                    '추천할 값이 없는 칸은 그대로 둡니다.')

                def apply_recommendation():
                    recommended = lathe_insert_spec.recommend_fields(
                        value_of('INSERT'), value_of('HOLDER'))
                    for spec_key in LATHE_SPEC_KEYS:
                        if recommended.get(spec_key):
                            set_value(spec_key, recommended[spec_key])

                auto_button.clicked.connect(apply_recommendation)
                grid.addWidget(auto_button, 8, 0, 1, 2)
                grid.addWidget(buttons, 9, 0, 1, 4)
            else:
                grid.addWidget(buttons, 8, 0, 1, 4)

            def save():
                row = {key: value_of(key) for key, _label in columns}
                if 'TYPE' in row and not row['TYPE'] and row.get('NAME'):
                    row['TYPE'] = derive_type(row['NAME'], self.name_types)
                if 'D' in row and not row['D'] and row.get('NAME'):
                    row['D'] = derive_d(row['NAME'])
                target = row_index
                changed = []
                if lathe:
                    row = LatheRow(row)
                    baseline = dict(values)
                    if target is None:
                        # 새 행은 비워 둔 R/T/PITCH/종류/방향을 문구·저장값으로 자동 채운다
                        # (자동 채운 값은 사용자가 바꾼 값이 아니므로 기준값에 넣어 저장 대상에서 뺀다)
                        resolved, resolved_sources = lathe_insert_spec.resolve_fields(
                            row.get('INSERT', ''), row.get('HOLDER', ''), store=self.lathe_store)
                        for spec_key in LATHE_SPEC_KEYS:
                            if not row.get(spec_key) and resolved.get(spec_key):
                                row[spec_key] = resolved[spec_key]
                                row.sources[spec_key] = resolved_sources[spec_key]
                                baseline[spec_key] = resolved[spec_key]
                    else:
                        row.sources = dict(sources or {})
                    changed = self._save_lathe_spec_edits(baseline, row)
                if target is None:
                    target = self.table.rowCount()
                    self.table.insertRow(target)
                self.set_table_row(target, row)
                self._table_manually_edited = True
                if lathe:
                    self._propagate_lathe_specs(target, values, row, changed)
                self.table.selectRow(target)
                self.update_count()
                if lathe and self._lathe_notice:
                    # update_count()가 라벨을 '공구 N개'로 덮어쓰므로 안내는 그 뒤에 다시 보여 준다
                    self._flash_count_message(self._lathe_notice, 6000)
                if self.current_mode == 'viewer':
                    self.sync_viewer_from_source()
                dialog.accept()

            buttons.accepted.connect(save)
            buttons.rejected.connect(dialog.reject)
            dialog.exec_()

        # v2.1.0 ---- 선반 인서트/공구 규격 값(R/T/PITCH/종류/방향) 처리 ----------------
        _LATHE_FIELD_HINTS = {
            'R': '노즈 R / 코너 R (mm)',
            'T': '홈 바이트 폭 (mm) — 규격을 못 찾으면 직접 입력',
            'PITCH': '나사 피치 (mm)',
            'KIND': '공구 종류 — 자동 추천 후 고칠 수 있습니다',
            'DIR': '공구 방향: R 우수 / L 좌수 / N 중립',
            'TIP': '가상 인선 번호(화면에서 X 위, Z 오른쪽 기준): 1 우상 / 2 우하 / 3 좌하 / 4 좌상 / 9 중심',
            'D': '턴밀·중심 드릴 공구 지름 (mm) — 문구의 D값 자동, 없으면 직접 입력',
        }

        # [수정] 창 콤보(종류/방향) 선택지: (저장 값, 표시 문구)
        _LATHE_CHOICES = {
            'KIND': [(kind, kind) for kind in lathe_insert_spec.KINDS],
            'DIR': [(direction, lathe_insert_spec.DIRECTION_LABELS[direction])
                    for direction in lathe_insert_spec.DIRECTIONS],
            'TIP': [(tip, lathe_insert_spec.TIP_LABELS[tip]) for tip in lathe_insert_spec.TIPS],
        }

        @staticmethod
        def _set_editor_value(editor, text):
            """입력칸(QLineEdit/QComboBox)에 값을 넣는다. 콤보에 없는 값이면 항목을 추가해 보존한다."""
            text = str(text or '')
            if isinstance(editor, QComboBox):
                if text and editor.findData(text) < 0:
                    editor.addItem(text, text)
                editor.setCurrentIndex(max(0, editor.findData(text)))
            else:
                editor.setText(text)

        def _flash_count_message(self, text, msec=5000):
            """공구 개수 라벨에 안내 문구를 잠깐 보여 준 뒤 원래 문구로 되돌린다. 되돌리는 타이머는
            창에 딸려 있어(부모 = 이 창) 창이 먼저 사라져도 파괴된 창을 건드리지 않는다."""
            timer = getattr(self, '_count_message_timer', None)
            if timer is None:
                timer = QTimer(self)
                timer.setSingleShot(True)
                timer.timeout.connect(self.update_count)
                self._count_message_timer = timer
            self.count.setText(text)
            timer.start(msec)

        def _row_sources(self, row_index):
            """표의 R/T/PITCH/종류/방향 셀에 붙여 둔 값 출처(없으면 빈 문자열)."""
            found = {}
            for column, (key, _label) in enumerate(self.active_columns()):
                if key in LATHE_SPEC_KEYS:
                    item = self.table.item(row_index, column)
                    found[key] = (item.data(Qt.UserRole) or '') if item else ''
            return found

        def _save_lathe_spec_edits(self, original, row):
            """[수정] 창에서 바꾼 R/T/PITCH/종류/방향을 처리하고 row.sources의 출처 표시를 갱신한다.

            - 문구만으로 나오는 추천값(ISO 해석 등)과 같으면 저장값을 지우고 그 출처로 표시한다.
            - 원래 값이 프로그램에서 온 것(주석 태그/인서트 표기/G76·G32)이면 인서트 이름별 저장값보다
              우선하므로 저장해도 다음 파싱에서 적용되지 않는다 — 저장하지 않고 이번 표에만 둔다.
            - 그 밖에는 인서트(종류/방향은 홀더+인서트) 이름별로 저장한다. 실제로 저장소가 바뀔 때만
              파일에 쓴다.
            돌려줌: 바꾼 키 목록."""
            self._lathe_notice = ''
            changed = [key for key in LATHE_SPEC_KEYS
                       if str(row.get(key, '')) != str(original.get(key, ''))]
            if not changed:
                return []
            insert_text = row.get('INSERT', '')
            holder_text = row.get('HOLDER', '')
            auto_values, auto_sources = lathe_insert_spec.resolve_fields(insert_text, holder_text)
            program_specific = lathe_insert_spec.PROGRAM_SPECIFIC_SOURCES
            insert_values, tool_values = {}, {}
            for key in changed:
                typed = str(row.get(key, ''))
                auto_value = auto_values.get(key, '')
                if typed and typed == auto_value:
                    stored, source = '', auto_sources[key]
                elif row.sources.get(key, '') in program_specific:
                    stored, source = None, lathe_insert_spec.SOURCE_MANUAL      # 이번 표에서만 유지
                elif not typed:
                    # 비우기 — 추천값이 있으면 "일부러 비움"으로 저장해야 다음 파싱에도 비어 있다
                    if auto_value:
                        stored, source = lathe_insert_spec.BLANK, lathe_insert_spec.SOURCE_SAVED
                    else:
                        stored, source = '', ''
                else:
                    stored, source = typed, lathe_insert_spec.SOURCE_SAVED
                row.sources[key] = source
                if stored is None:
                    continue
                if key in lathe_insert_spec.LatheSpecStore.INSERT_FIELDS:
                    insert_values[key] = stored
                else:
                    tool_values[key] = stored
            if any(row.sources.get(key) == lathe_insert_spec.SOURCE_MANUAL for key in changed):
                self._lathe_notice = '프로그램(주석 태그/G76·G32)에서 온 값은 고쳐도 이번 표에서만 바뀝니다'
                self._flash_count_message(self._lathe_notice, 6000)
            store = self.lathe_store
            snapshot = json.dumps([store.insert, store.tool], sort_keys=True, ensure_ascii=False)
            store.update_insert(insert_text, insert_values, holder_text)
            store.update_tool(holder_text, insert_text, tool_values)
            if json.dumps([store.insert, store.tool], sort_keys=True,
                          ensure_ascii=False) != snapshot:
                try:
                    store.save()
                except OSError:
                    # 이번 실행에서는 메모리 값으로 계속 동작하지만 다음 실행에는 남지 않는다 — 알린다
                    self._lathe_notice = '입력값을 저장하지 못했습니다 · 이번 실행에서만 유지'
                    self._flash_count_message(self._lathe_notice, 6000)
                self.invalidate_parse_cache()
            return changed

        def _propagate_lathe_specs(self, edited_index, original, row, changed):
            """같은 인서트(종류/방향은 같은 홀더+인서트)를 쓰는 다른 행의 비었거나 옛 값 그대로인
            칸에 방금 바꾼 값을 채운다."""
            if not changed:
                return
            insert_key = lathe_insert_spec.normalize_key(row.get('INSERT', ''))
            holder_key = lathe_insert_spec.normalize_key(row.get('HOLDER', ''))
            if not insert_key:
                return
            columns = [key for key, _label in self.active_columns()]
            for index in range(self.table.rowCount()):
                if index == edited_index:
                    continue
                if lathe_insert_spec.normalize_key(self.table_text(index, 'INSERT')) != insert_key:
                    continue
                same_holder = (lathe_insert_spec.normalize_key(self.table_text(index, 'HOLDER'))
                               == holder_key)
                for key in changed:
                    if row.sources.get(key) == lathe_insert_spec.SOURCE_MANUAL:
                        continue                    # 이번 표에서만 쓰는 값은 다른 행에 퍼뜨리지 않는다
                    if key in ('KIND', 'DIR') and not same_holder:
                        continue
                    if self.table_text(index, key) not in ('', str(original.get(key, ''))):
                        continue
                    target_item = self.table.item(index, columns.index(key))
                    target_source = (target_item.data(Qt.UserRole) or '') if target_item else ''
                    if target_source in lathe_insert_spec.PROGRAM_SPECIFIC_SOURCES:
                        continue                    # 그 행은 자기 프로그램의 값(태그/G76 등)이 이긴다
                    source = (getattr(row, 'sources', None) or {}).get(
                        key, lathe_insert_spec.SOURCE_SAVED)
                    item = QTableWidgetItem(str(row.get(key, '')))
                    item.setTextAlignment(Qt.AlignCenter)
                    item.setData(Qt.UserRole, source)
                    tip = self._lathe_cell_tooltip(key, {key: row.get(key, '')}, {key: source})
                    if tip:
                        item.setToolTip(tip)
                    self.table.setItem(index, columns.index(key), item)

        def _lathe_cell_tooltip(self, key, row, sources):
            if key == 'INSERT':
                return lathe_insert_spec.describe_insert(row.get('INSERT', ''))
            if key == 'HOLDER':
                return lathe_insert_spec.describe_holder(row.get('HOLDER', ''))
            if key in LATHE_SPEC_KEYS:
                hint = self._LATHE_FIELD_HINTS.get(key, '')
                if str(row.get(key, '')):
                    source = sources.get(key) or lathe_insert_spec.SOURCE_SAVED
                    return '%s\n출처: %s' % (hint, source)
                return '%s\n비어 있음 — [수정]에서 입력하세요' % hint
            return ''

        def _style_mill_so_item(self, item, row_index, column, row):
            """v2.2.6: 밀링 SO 칸 — 공구명 SO와 주석 SO가 다르면 붉은색 + 툴팁.
            주석 SO는 셀(UserRole+1)에 보관해 두었다가 [수정]으로 SO를 바꿀 때 다시 비교한다."""
            if 'SO_CMT' in row:
                comment_so = str(row.get('SO_CMT') or '')
                alert = str(row.get('SO_ALERT') or '')
            else:
                old = self.table.item(row_index, column)
                comment_so = str((old.data(Qt.UserRole + 1) if old else '') or '')
                alert = ''
                shown = str(row.get('SO', '')).strip()
                if comment_so and shown and not _same_number(shown, comment_so):
                    alert = '주석 SO %s / 표 SO %s' % (comment_so, shown)
            item.setData(Qt.UserRole + 1, comment_so)
            item.setData(Qt.UserRole, alert)
            if alert:
                item.setForeground(QColor(self.theme['error']))
                item.setToolTip(alert)

        def _style_mill_check_item(self, item, row_index, column, row, key):
            """v2.3.2: 밀링 SPINDL 칸(프로그램 S… M3 ↔ SPINDL)과 NO 칸(T ↔ G43 H) — 다르면 붉은색 + 툴팁.
            SPINDL 검사 목록은 셀(UserRole+1)에 보관해 [수정]으로 SPINDL을 바꾸면 다시 비교한다."""
            old = self.table.item(row_index, column) if row_index < self.table.rowCount() else None
            if key == 'SPINDL':
                if 'SPINDL_CHECKS' in row:
                    checks = list(row.get('SPINDL_CHECKS') or [])
                else:
                    checks = list((old.data(Qt.UserRole + 1) if old else None) or [])
                item.setData(Qt.UserRole + 1, checks)
                alert = spindle_alert_text(checks, str(row.get('SPINDL', '')).strip())
            elif key == 'D':
                # v2.6.9: 공구명 D ↔ 주석 DC. [수정]으로 D를 고치면 표 D와 공구명 D를 다시 비교한다.
                if 'D_ALERT' in row:
                    alert = str(row.get('D_ALERT') or '')
                else:
                    name_d = derive_d(str(row.get('NAME', '')))
                    shown = str(row.get('D', '')).strip()
                    alert = ''
                    if name_d and shown and not _same_number(name_d, shown):
                        alert = '공구명 D%s / 표 D%s' % (name_d, shown)
            else:
                if 'NO_ALERT' in row:
                    alert = str(row.get('NO_ALERT') or '')
                elif old is not None and old.text() == item.text():
                    alert = str(old.data(Qt.UserRole) or '')
                else:
                    alert = ''
            item.setData(Qt.UserRole, alert)
            if alert:
                item.setForeground(QColor(self.theme['error']))
                item.setToolTip(alert)

        def set_table_row(self, row_index, row):
            lathe = self.is_lathe_program()
            sources = getattr(row, 'sources', None) or {}
            for column, (key, _label) in enumerate(self.active_columns()):
                item = QTableWidgetItem(str(row.get(key, '')))
                if key not in self._LEFT_ALIGN_COLUMN_KEYS:
                    item.setTextAlignment(Qt.AlignCenter)
                if lathe:
                    if key in LATHE_SPEC_KEYS:
                        item.setData(Qt.UserRole, sources.get(key, ''))
                    tip = self._lathe_cell_tooltip(key, row, sources)
                    if tip:
                        item.setToolTip(tip)
                elif key == 'SO':
                    self._style_mill_so_item(item, row_index, column, row)
                elif key in ('SPINDL', 'NO', 'D'):
                    self._style_mill_check_item(item, row_index, column, row, key)
                self.table.setItem(row_index, column, item)
            if not lathe:
                self.update_count()

        def run(self):
            source_text = self.src.toPlainText()
            self._table_manually_edited = False
            self._edit_refresh_paused = False
            self.metadata, rows = self.parsed_program_data(source_text)
            # v1.6.5: 밀링<->선반 전환으로 표 열 스키마 자체가 바뀌었으면
            # 다시 만든다(열 개수/헤더/폭이 다르므로 재사용할 수 없다).
            if getattr(self, '_table_columns_is_lathe', None) != self.is_lathe_program():
                self._configure_table_columns()
            self._update_lathe_dynamic_col_width(rows)
            self.table.setUpdatesEnabled(False)
            try:
                self.table.setRowCount(len(rows))
                for row_index, row_data in enumerate(rows):
                    self.set_table_row(row_index, row_data)
            finally:
                self.table.setUpdatesEnabled(True)
            self.update_count()
            self.update_metadata_summary()
            self.update_program_no_label(source_text)
            self._relayout_tool_table()
            if self.current_mode == 'viewer':
                self.sync_viewer_from_source()

        def update_program_no_label(self, source_text):
            """v1.7.3: 좌상단 프로그램 번호 표시를 현재 입력 프로그램의 첫
            `Onnnn` 줄로 갱신한다(§4 요구, 주석 없으면 괄호 생략)."""
            full = program_header_text(source_text)
            metrics = QFontMetrics(self.program_no_label.font())
            self.program_no_label.setText(metrics.elidedText(full, Qt.ElideRight, PROGRAM_LABEL_MAX_PX))
            self.program_no_label.setToolTip(full if full else '')

        def _relayout_tool_table(self):
            """공구 리스트 표의 폰트/셀 폭을 현재 패널 폭에 맞춰 가변으로
            조정한다(v1.6.3 요청) — 내용이 넓어 가로 스크롤바가 생기는 대신,
            패널에 맞게 전체적으로 줄어들어(또는 기준 크기까지 커져) 한
            화면에 들어오게 한다. COL_WIDTH/TABLE_FONT_PT가 그 "기준(1배)"
            크기이고, 실제 배율은 [TOOL_TABLE_MIN_SCALE, 1.0] 범위로 자른다
            (기준보다 커지지는 않지만, 너무 작아져 읽기 힘들어지지도 않게)."""
            table = getattr(self, 'table', None)
            columns = self.active_columns()
            width_total = self._active_col_width_total()
            if table is None or width_total <= 0:
                return
            available = table.viewport().width()
            if available <= 0:
                return
            # v1.6.6: 선반 표는 폰트 축소/말줄임을 금지(요청) — 항상 기준
            # 크기(1.0)로 그리고, 내용이 패널보다 넓으면 가로 스크롤을 허용한다.
            # 밀링은 기존 그대로 패널 폭에 맞춰 줄어든다(변경 없음).
            if self.is_lathe_program():
                scale = 1.0
            else:
                scale = min(1.0, max(TOOL_TABLE_MIN_SCALE, available / width_total))
            # v2.5.5: 사용자 확대/축소 배율(1.0 = 패널에 맞춤)을 곱한다.
            scale *= getattr(self, '_tool_zoom', 1.0)

            table_font = QFont('맑은 고딕')
            table_font.setPointSizeF(TABLE_FONT_PT * scale)
            header_font = QFont('맑은 고딕', weight=QFont.Bold)
            header_font.setPointSizeF(TABLE_FONT_PT * scale)
            table.setFont(table_font)
            table.horizontalHeader().setFont(header_font)
            # round()가 아니라 int()(내림)로 자른다 — 열마다 반올림해 올린 몇
            # px가 누적되면 합계가 available을 살짝 넘어 가로 스크롤바가
            # 다시 생기는 경우가 있었다(내림이면 합계가 항상 available 이하).
            for index, (key, _label) in enumerate(columns):
                table.setColumnWidth(index, max(1, int(self.active_col_width(key) * scale)))
            # 폰트가 바뀐 뒤 기존 행들의 높이도 새 폰트 크기에 맞게 다시
            # 계산해야 한다 — setFont()만으로는 이미 만들어진 행 높이가
            # 자동으로 갱신되지 않는다.
            table.resizeRowsToContents()

        def _zoom_tool_table(self, step):
            """v2.5.5: 공구 리스트 표 확대/축소. step +1/-1은 한 단계(약 12%),
            0은 패널에 맞춘 처음 크기. 0.5~3배로 제한하고, 1배보다 크면
            가로 스크롤바로 옆을 본다."""
            if step == 0:
                zoom = 1.0
            else:
                zoom = self._tool_zoom * (1.12 if step > 0 else 1 / 1.12)
                zoom = min(3.0, max(0.5, zoom))
                if abs(zoom - 1.0) < 0.04:
                    zoom = 1.0
            self._tool_zoom = zoom
            self._relayout_tool_table()
            self.count.setText('표 확대 %d%% (Ctrl+0 처음 크기)' % round(zoom * 100))
            QTimer.singleShot(1800, self.update_count)

        def resizeEvent(self, event):
            super().resizeEvent(event)
            self._update_top_bar_density()
            if getattr(self, '_top_bar_peeking', False):
                self._place_peeking_top_bar()
            self._relayout_tool_table()

        # ---------- 상단바 숨김 (v2.5.6) ----------
        def _update_top_bar_density(self, force=False):
            """v2.5.7: 상단바 버튼 이름을 항상 보이게 한다. 한 줄에 다 안 들어가면 툴바를 둘째 줄로 내린다.
            글자를 줄이거나 버튼을 숨기지 않는다. 한 줄에 필요한 폭은 첫 줄 최소 폭(+툴바)으로 잰다."""
            bar = getattr(self, 'top_bar', None)
            central = self.centralWidget()
            if bar is None or central is None or not hasattr(self, '_top_layout'):
                return
            # 레이아웃이 실제로 주는 폭은 '권장 크기' 기준이라 최소 폭이 아니라 권장 폭으로 잰다.
            row1_min = self._top_layout.sizeHint().width()
            toolbar_min = self.main_toolbar.sizeHint().width()
            # 한 줄일 때 툴바는 폭 계산에서 빠져 있으므로(Ignored) 첫 줄 최소 폭 + 툴바 최소 폭이 한 줄에 필요한 폭이다.
            need = row1_min + toolbar_min
            two = need > central.width()
            if two != self._top_bar_two_rows or force:
                self._set_top_bar_rows(two)

        def _set_top_bar_rows(self, two):
            # 한 줄일 땐 툴바가 창 최소 폭을 키우지 않게 Ignored, 둘째 줄일 땐 버튼이 잘리지 않게 Preferred
            self.main_toolbar.setSizePolicy(QSizePolicy.Preferred if two else QSizePolicy.Ignored,
                                            QSizePolicy.Preferred)
            if two:
                self._top_layout.removeWidget(self.main_toolbar)
                self._row2_layout.addWidget(self.main_toolbar)
                self._top_spacer.show()
                self.top_row2.show()
                height = TOP_BAR_HEIGHT_PX + TOP_BAR_ROW2_PX
            else:
                self._row2_layout.removeWidget(self.main_toolbar)
                self._top_layout.insertWidget(self._toolbar_slot, self.main_toolbar, 1)
                self._top_spacer.hide()
                self.top_row2.hide()
                height = TOP_BAR_HEIGHT_PX
            self._top_bar_two_rows = two
            self._top_bar_height = height
            self.top_bar.setFixedHeight(height)
            self._top_layout.activate()
            if getattr(self, '_top_bar_peeking', False):
                self._place_peeking_top_bar()

        def set_top_bar_hide_enabled(self, enabled, save=True):
            """v2.5.7: 상단바 숨김은 설정에서 켜는 선택 기능이다(기본 꺼짐). 끄면 숨겨 둔 상단바도 펼친다."""
            enabled = bool(enabled)
            self.top_bar_hide_enabled = enabled
            self.btn_hide_top_bar.setVisible(enabled)
            if not enabled and self.top_bar_hidden:
                self.set_top_bar_hidden(False)
            if save:
                self.layout_settings.setValue('top_bar_hide_enabled', enabled)
                if not enabled:
                    self.layout_settings.setValue('top_bar_hidden', False)
                self.layout_settings.sync()
            self._update_top_bar_density(force=True)

        def eventFilter(self, obj, event):
            if obj is getattr(self, 'top_bar', None) and getattr(self, 'top_bar_hidden', False):
                if event.type() == QEvent.Leave:
                    self._top_bar_peek_timer.start()
                elif event.type() == QEvent.Enter:
                    self._top_bar_peek_timer.stop()
            return super().eventFilter(obj, event)

        def toggle_top_bar_hidden(self):
            if not self.top_bar_hide_enabled:
                return
            self.set_top_bar_hidden(not self.top_bar_hidden)

        def set_top_bar_hidden(self, hidden, save=True):
            """상단바(제목 + 툴바)를 숨기거나 고정해서 펼친다. 숨기면 맨 위에 8px 손잡이만 남고,
            마우스를 올리면 임시로 내려온다. 상태는 ui_layout 설정에 저장한다."""
            hidden = bool(hidden)
            if hidden == self.top_bar_hidden:
                return
            self._top_bar_peek_timer.stop()
            self._top_bar_peeking = False
            layout = self._root_layout
            if hidden:
                layout.removeWidget(self.top_bar)
                self.top_bar.hide()
                layout.insertWidget(0, self.top_bar_edge)
                self.top_bar_edge.show()
            else:
                layout.removeWidget(self.top_bar_edge)
                self.top_bar_edge.hide()
                layout.insertWidget(0, self.top_bar)
                self.top_bar.show()
            self.top_bar_hidden = hidden
            self._refresh_hide_button()
            self._update_top_bar_density()
            if save:
                self.layout_settings.setValue('top_bar_hidden', hidden)
                self.layout_settings.sync()

        def _place_peeking_top_bar(self):
            central = self.centralWidget()
            self.top_bar.setGeometry(0, 0, central.width(), self._top_bar_height)

        def _peek_top_bar(self, on):
            if not self.top_bar_hidden:
                return
            if not on:
                self._top_bar_peek_timer.start()
                return
            self._top_bar_peek_timer.stop()
            if not self._top_bar_peeking:
                self._top_bar_peeking = True
                self._place_peeking_top_bar()
                self.top_bar.show()
                self.top_bar.raise_()

        def _end_top_bar_peek(self):
            """임시 표시를 닫는다. 메뉴가 열려 있거나 마우스가 아직 상단바 위면 다시 기다린다."""
            if not (self.top_bar_hidden and self._top_bar_peeking):
                return
            inside = self.top_bar.rect().contains(self.top_bar.mapFromGlobal(QCursor.pos()))
            if inside or QApplication.activePopupWidget() is not None or QApplication.activeModalWidget() is not None:
                self._top_bar_peek_timer.start()
                return
            self._top_bar_peeking = False
            self.top_bar.hide()

        def _ensure_maximized_on_start(self):
            """시작 직후 한 번: 보이는데 최대화가 아니면(최소화 제외) 최대화한다."""
            if not self.isVisible() or self.isMaximized() or self.isMinimized():
                return
            self.showMaximized()

        def changeEvent(self, event):
            super().changeEvent(event)
            if event.type() == QEvent.WindowStateChange:
                # 최소화가 아닐 때의 최대화 여부를 기억해 둔다 — 최소화된
                # 창을 되살릴 때 최대화 이력대로 복원하기 위해서다
                # (bring_window_to_front, v1.7.9). Qt5는 보통 최소화해도
                # WindowMaximized 비트를 남기지만, 일부 경로에서 비트가
                # 사라지는 경우를 대비한 이중 안전장치다.
                if not (self.windowState() & Qt.WindowMinimized):
                    self._restore_maximized = bool(self.windowState() & Qt.WindowMaximized)
            elif event.type() == QEvent.ActivationChange and self.isActiveWindow():
                # v2.3.3: NAS·네트워크 폴더는 변경 알림이 빠질 수 있어, 창이 다시
                # 활성화될 때 수정 시각·크기도 확인한다(D-2).
                self._check_file_stamps()

        # ---------- 편집 모드 (v2.2.7) ----------
        def toggle_edit_mode(self, checked):
            if checked:
                self._enter_edit_mode()
            else:
                self._leave_edit_mode()

        def _enter_edit_mode(self):
            password, ok = QInputDialog.getText(
                self, '편집 모드', '비밀번호를 입력하세요.', QLineEdit.Password)
            if not ok:
                self.btn_edit_mode.setChecked(False)
                return
            if not verify_edit_password(password):
                QMessageBox.warning(self, '편집 모드', '비밀번호가 올바르지 않습니다.')
                self.btn_edit_mode.setChecked(False)
                return
            if self._table_manually_edited and not self._confirm_table_loss():
                self.btn_edit_mode.setChecked(False)
                return
            self.pause_playback()
            self._saved_text = self.src.toPlainText()
            self.src.document().setModified(False)
            self._set_edit_mode(True)

        def _leave_edit_mode(self):
            if self.src.document().isModified():
                choice = self._ask_save_changes()
                if choice == QMessageBox.Cancel:
                    self.btn_edit_mode.setChecked(True)
                    return
                if choice == QMessageBox.Save and not self.save_edit():
                    self.btn_edit_mode.setChecked(True)
                    return
                if choice == QMessageBox.Discard:
                    self._restore_saved_text()
            self._set_edit_mode(False)

        def _set_edit_mode(self, enabled):
            self.edit_mode = bool(enabled)
            self.edit_refresh_timer.stop()
            self._edit_refresh_paused = False
            self.src.setReadOnly(not self.edit_mode)
            self.btn_edit_mode.setChecked(self.edit_mode)
            self.edit_mode_label.setVisible(self.edit_mode)
            self.btn_edit_save.setVisible(self.edit_mode)
            self.btn_edit_password.setVisible(self.edit_mode)
            self._update_top_bar_density(force=True)
            self._apply_edit_mode_style()
            if self.edit_mode:
                self.src.setFocus()

        def _apply_edit_mode_style(self):
            if not hasattr(self, 'btn_edit_mode'):
                return
            t = self.theme
            if self.edit_mode:
                self.btn_edit_mode.setStyleSheet(
                    'background: %s; color: %s; padding: 4px 8px;' % (t['accent'], t['accent_text']))
                self.src.setStyleSheet('QPlainTextEdit { border: 2px solid %s; }' % t['accent'])
                self.edit_mode_label.setStyleSheet('color: %s;' % t['accent'])
            else:
                self.btn_edit_mode.setStyleSheet('')
                self.src.setStyleSheet('')
            self._refresh_icons()

        def _ask_save_changes(self):
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Question)
            box.setWindowTitle('편집 내용')
            box.setText('저장하지 않은 변경이 있습니다. 저장할까요?')
            box.setStandardButtons(QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
            box.setDefaultButton(QMessageBox.Save)
            box.button(QMessageBox.Save).setText('저장')
            box.button(QMessageBox.Discard).setText('저장 안 함')
            box.button(QMessageBox.Cancel).setText('취소')
            return box.exec_()

        def _confirm_discard_edits(self):
            """편집 중 저장하지 않은 변경이 있으면 저장/버림/취소를 묻는다. 계속해도 되면 True."""
            if not (self.edit_mode and self.src.document().isModified()):
                return True
            choice = self._ask_save_changes()
            if choice == QMessageBox.Cancel:
                return False
            if choice == QMessageBox.Save:
                return self.save_edit()
            self._restore_saved_text()
            return True

        def _restore_saved_text(self):
            with QSignalBlocker(self.src):
                self.src.setPlainText(self._saved_text)
            self.src.document().setModified(False)
            self.invalidate_parse_cache()
            self.run()

        def _confirm_table_loss(self):
            reply = QMessageBox.question(
                self, '편집 모드',
                '프로그램을 고치면 툴리스트가 다시 만들어져 표에서 직접 수정한 내용이 사라집니다.\n계속할까요?',
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            return reply == QMessageBox.Yes

        def _apply_edit_refresh(self):
            try:
                self.run()
            except Exception as error:
                write_startup_log('Edit refresh failed: %s\n%s' % (error, traceback.format_exc()))
                self.set_search_status('편집 내용 반영 실패: %s' % error, True)

        def save_edit(self):
            """편집 내용을 파일에 저장한다(.bak 백업 + 원래 인코딩/줄바꿈). 저장했으면 True."""
            text = self.src.toPlainText()
            path = self.current_file_path
            if path and self._edit_merged:
                reply = QMessageBox.question(
                    self, '저장', '여러 파일을 합친 내용이 모두 "%s" 한 파일에 저장됩니다.\n계속할까요?'
                    % Path(path).name, QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                if reply != QMessageBox.Yes:
                    return False
            if path and self._file_lossy:
                QMessageBox.information(
                    self, '저장',
                    '원본에 읽을 수 없는 글자가 있어 덮어쓰면 그 글자가 손상됩니다.\n다른 이름으로 저장하세요.')
                path = None
            if not path:
                path, _filter = QFileDialog.getSaveFileName(
                    self, '다른 이름으로 저장', os.getcwd(),
                    'NC/텍스트 파일 (*.nc *.mpf *.txt *.tap *.min *.prg);;모든 파일 (*.*)')
                if not path:
                    return False
                self._file_lossy = False
            try:
                save_program_text(path, text, self._file_encoding, self._file_newline)
            except UnicodeEncodeError:
                QMessageBox.critical(
                    self, '저장 실패',
                    '현재 인코딩(%s)으로 표현할 수 없는 글자가 있어 저장하지 않았습니다.' % self._file_encoding)
                return False
            except OSError as error:
                QMessageBox.critical(self, '저장 실패', str(error))
                return False
            self.current_file_path = path
            self._edit_merged = False
            self._saved_text = text
            self.src.document().setModified(False)
            # v2.3.3: 앱이 직접 저장한 변경은 묻지 않는다 — 저장한 파일 하나를 새 기준으로 삼는다.
            self._set_file_sources([path], first_raw=True)
            self._flash_count_message('저장했습니다: %s' % Path(path).name)
            return True

        def change_edit_password(self):
            current, ok = QInputDialog.getText(
                self, '비밀번호 변경', '현재 비밀번호', QLineEdit.Password)
            if not ok:
                return
            if not verify_edit_password(current):
                QMessageBox.warning(self, '비밀번호 변경', '현재 비밀번호가 올바르지 않습니다.')
                return
            new, ok = QInputDialog.getText(
                self, '비밀번호 변경', '새 비밀번호 (4자 이상)', QLineEdit.Password)
            if not ok:
                return
            if len(new) < 4:
                QMessageBox.warning(self, '비밀번호 변경', '비밀번호는 4자 이상이어야 합니다.')
                return
            again, ok = QInputDialog.getText(
                self, '비밀번호 변경', '새 비밀번호 확인', QLineEdit.Password)
            if not ok:
                return
            if again != new:
                QMessageBox.warning(self, '비밀번호 변경', '새 비밀번호가 서로 다릅니다.')
                return
            try:
                set_edit_password(new)
            except OSError as error:
                QMessageBox.critical(self, '비밀번호 변경', '저장하지 못했습니다.\n%s' % error)
                return
            QMessageBox.information(self, '비밀번호 변경', '비밀번호를 변경했습니다.')

        def open_file(self):
            path, _filter = QFileDialog.getOpenFileName(
                self,
                'NC 프로그램 파일 선택',
                str(Path(self.current_file_path).parent) if self.current_file_path else os.getcwd(),
                'NC/텍스트 파일 (*.nc *.mpf *.txt *.tap *.min *.prg);;모든 파일 (*.*)',
            )
            if path:
                self.load_file(path)

        def open_add_program_files(self):
            paths, _filter = QFileDialog.getOpenFileNames(
                self,
                '추가할 NC 프로그램 파일 선택',
                str(Path(self.current_file_path).parent) if self.current_file_path else os.getcwd(),
                'NC/텍스트 파일 (*.nc *.mpf *.txt *.tap *.min *.prg);;모든 파일 (*.*)',
            )
            if paths:
                self.add_program_files(paths)

        def read_program_file(self, path):
            # v2.2.7: UTF-8(BOM 포함)/CP949를 구분해 읽고, 저장할 때 같은 형식으로 쓰도록 기억한다.
            raw = Path(path).read_bytes()
            text, self._file_encoding, self._file_newline, self._file_lossy = decode_program_bytes(raw)
            return text

        def load_file(self, path):
            if not self._confirm_discard_edits():
                return
            try:
                data = self.read_program_file(path)
            except Exception as error:
                QMessageBox.critical(self, '열기 실패', str(error))
                return
            self.current_file_path = path
            self._edit_merged = False
            with QSignalBlocker(self.src):
                self.src.setPlainText(data)
            self.src.document().setModified(False)
            self._saved_text = data
            self._highlight_current_line()
            self.invalidate_parse_cache()
            self.run()
            self._set_file_sources([path], first_raw=True)

        def add_program_files(self, paths):
            if not self._confirm_discard_edits():
                return
            additions = []
            last_path = None
            for path in paths:
                try:
                    additions.append(self.read_program_file(path))
                    last_path = path
                except Exception as error:
                    QMessageBox.critical(self, '추가 실패', '%s\n%s' % (path, error))
                    return
            if not additions:
                return
            self.current_file_path = last_path or self.current_file_path
            self._edit_merged = True
            append_text = '\n\n'.join(text.strip() for text in additions if text.strip())
            if not append_text:
                return
            started_empty = self.src.document().isEmpty()
            with QSignalBlocker(self.src):
                if started_empty:
                    self.src.setPlainText(append_text)
                else:
                    cursor = self.src.textCursor()
                    cursor.movePosition(QTextCursor.End)
                    cursor.insertText('\n\n' + append_text)
            self._highlight_current_line()
            self.invalidate_parse_cache()
            self.run()
            # v2.3.3: 합친 내용도 그 파일들로 다시 만들 수 있을 때만 지켜본다(예제·직접
            # 붙여 넣은 글 위에 추가했으면 다시 읽어 만들 수 없으니 지켜보지 않는다).
            if started_empty:
                self._set_file_sources(list(paths), first_raw=False)
            elif self._file_sources:
                self._set_file_sources(self._file_sources + list(paths), self._file_sources_first_raw)
            else:
                self._set_file_sources([])

        def drop_file(self, paths):
            if not paths:
                return
            if self.src.toPlainText().strip():
                self.add_program_files(paths)
                return
            self.load_file(paths[0])
            if len(paths) > 1:
                self.add_program_files(paths[1:])

        # ---------- 파일 변경 감지 (v2.3.3) ----------
        def _set_file_sources(self, paths, first_raw=True):
            """지금 프로그램 내용을 만든 파일 목록을 바꾸고 그 파일들을 지켜본다."""
            watched = self.file_watcher.files()
            if watched:
                self.file_watcher.removePaths(watched)
            self.file_change_timer.stop()
            self._file_sources = [str(p) for p in paths]
            self._file_sources_first_raw = bool(first_raw)
            self._file_ignored_digest = None
            self._file_missing_notified = False
            self._file_known_digest = self._file_sources_digest() if self._file_sources else None
            self._file_stamps = {p: file_stamp(p) for p in self._file_sources}
            existing = [p for p in self._file_sources if os.path.exists(p)]
            if existing:
                self.file_watcher.addPaths(existing)

        def _read_file_sources(self):
            """지켜보는 파일들을 다시 읽어 이어 붙인 내용. 읽지 못하면 None."""
            try:
                texts = [decode_program_bytes(Path(p).read_bytes())[0] for p in self._file_sources]
            except OSError:
                return None
            return compose_program_texts(texts, self._file_sources_first_raw)

        def _file_sources_digest(self):
            text = self._read_file_sources()
            return None if text is None else program_text_digest(text)

        def _on_watched_file_changed(self, path):
            # 지우고 새로 쓰는 저장 방식이면 감시가 풀린다 — 다시 생겼으면 다시 건다.
            if path not in self.file_watcher.files() and os.path.exists(path):
                self.file_watcher.addPath(path)
            self.file_change_timer.start()

        def _check_file_stamps(self):
            if not self._file_sources or self._file_prompt_open:
                return
            if any(file_stamp(p) != self._file_stamps.get(p) for p in self._file_sources):
                self.file_change_timer.start()

        def check_file_sources_changed(self):
            """파일이 바뀌었으면(내용이 실제로 다를 때만) 다시 불러올지 묻는다."""
            if not self._file_sources or self._file_prompt_open:
                return
            watched = self.file_watcher.files()
            for path in self._file_sources:
                if path not in watched and os.path.exists(path):
                    self.file_watcher.addPath(path)
            self._file_stamps = {p: file_stamp(p) for p in self._file_sources}
            missing = [p for p in self._file_sources if not os.path.exists(p)]
            if missing:
                if not self._file_missing_notified:
                    self._file_missing_notified = True
                    self.set_search_status(
                        '불러온 파일이 지워졌거나 이름이 바뀌었습니다: %s' % Path(missing[0]).name, True)
                return
            self._file_missing_notified = False
            digest = self._file_sources_digest()
            if digest is None or digest in (self._file_known_digest, self._file_ignored_digest):
                return
            self._file_prompt_open = True
            try:
                self.pause_playback()
                names = [Path(p).name for p in self._file_sources]
                modified = bool(self.edit_mode and self.src.document().isModified())
                reload_it = self._ask_reload_changed_files(names, modified)
            finally:
                self._file_prompt_open = False
            if reload_it:
                self.reload_file_sources()
            else:
                self._file_ignored_digest = digest
            # 묻는 동안 또 바뀌었을 수 있다 — 한 번 더 확인한다(같은 내용이면 조용히 끝난다).
            self.file_change_timer.start()

        def _ask_reload_changed_files(self, names, modified):
            """[새로고침]이면 True. 테스트는 이 메서드를 바꿔 끼운다."""
            if len(names) == 1:
                text = '"%s" 파일이 바뀌었습니다.\n다시 불러올까요?' % names[0]
            else:
                text = '불러온 파일 중 바뀐 것이 있습니다(%s).\n다시 불러올까요?' % ', '.join(names)
            if modified:
                text += '\n\n편집 중 저장하지 않은 수정 내용은 사라집니다.'
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Question)
            box.setWindowTitle('파일 변경')
            box.setText(text)
            reload_button = box.addButton('새로고침', QMessageBox.AcceptRole)
            box.addButton('무시', QMessageBox.RejectRole)
            box.setDefaultButton(reload_button)
            box.exec_()
            return box.clickedButton() is reload_button

        def reload_file_sources(self):
            """지켜보던 파일들을 다시 읽어 프로그램을 바꾼다. 커서 줄·화면 위치·공정 필터
            선택·소재 설정은 그대로 둔다. 다시 읽었으면 True."""
            paths = list(self._file_sources)
            first_raw = self._file_sources_first_raw
            if not paths:
                return False
            try:
                texts = [self.read_program_file(p) for p in paths]
            except Exception as error:
                QMessageBox.critical(self, '새로고침 실패', str(error))
                return False
            text = compose_program_texts(texts, first_raw)
            cursor_line = self.src.textCursor().blockNumber()
            scroll = self.src.verticalScrollBar().value()
            selected = None
            if self.current_mode == 'viewer' and hasattr(self.viewer, 'selected_tools'):
                selected = set(self.viewer.selected_tools())
            with QSignalBlocker(self.src):
                self.src.setPlainText(text)
                block = self.src.document().findBlockByNumber(
                    min(cursor_line, self.src.document().blockCount() - 1))
                if block.isValid():
                    self.src.setTextCursor(QTextCursor(block))
            self.src.document().setModified(False)
            self._saved_text = text
            self.edit_refresh_timer.stop()
            self._highlight_current_line()
            self.invalidate_parse_cache()
            self.run()
            if selected is not None and hasattr(self.viewer, 'set_selected_tools'):
                self.viewer.set_selected_tools(selected)
            self.src.verticalScrollBar().setValue(scroll)
            self._set_file_sources(paths, first_raw)
            self._flash_count_message('다시 불러왔습니다: %s' % ', '.join(Path(p).name for p in paths))
            return True

        def load_example(self):
            if not self._confirm_discard_edits():
                return
            self._edit_merged = False
            self.current_file_path = None
            self._set_file_sources([])
            with QSignalBlocker(self.src):
                self.src.setPlainText(EXAMPLE)
            self.invalidate_parse_cache()
            self.run()

        def clear(self):
            if not self._confirm_discard_edits():
                return
            self._edit_merged = False
            self._set_file_sources([])
            self.src.clear()
            self.src.document().setModified(False)
            self._saved_text = ''
            self.table.setRowCount(0)
            self.update_count()
            self.metadata = {key: '' for key in METADATA_ALIASES}
            self.invalidate_parse_cache()
            self.metadata_summary.setText('출력 정보: -')
            self.program_no_label.setText('')
            self.viewer.clear()

        def show_type_list(self):
            dialog = QDialog(self)
            dialog.setWindowTitle('이름 → TYPE 경우의 수')
            dialog.resize(520, 470)
            layout = QVBoxLayout(dialog)
            title = QLabel('공구 이름 → TYPE 변환표')
            title.setFont(QFont('맑은 고딕', 10, QFont.Bold))
            layout.addWidget(title)
            table = QTableWidget(0, 2)
            table.setHorizontalHeaderLabels(['이름(약어·표현)', 'TYPE'])
            table.setSelectionBehavior(QAbstractItemView.SelectRows)
            table.setSelectionMode(QAbstractItemView.SingleSelection)
            table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
            layout.addWidget(table, 1)

            def refresh():
                table.setRowCount(0)
                for abbr, typ in self.name_types:
                    row = table.rowCount()
                    table.insertRow(row)
                    table.setItem(row, 0, QTableWidgetItem(abbr))
                    table.setItem(row, 1, QTableWidgetItem(typ))

            def save_mappings():
                try:
                    save_name_types(self.name_types)
                except OSError as error:
                    QMessageBox.critical(dialog, '저장 실패', str(error))
                    return False
                return True

            def selected_index():
                rows = table.selectionModel().selectedRows()
                if not rows:
                    QMessageBox.information(dialog, '알림', '수정하거나 삭제할 경우를 선택하세요.')
                    return None
                return rows[0].row()

            def open_editor(index=None):
                current = self.name_types[index] if index is not None else ('', '')
                editor = QDialog(dialog)
                editor.setWindowTitle('이름 경우 수정' if index is not None else '이름 경우 추가')
                form = QFormLayout(editor)
                name_edit = QLineEdit(current[0])
                type_edit = QLineEdit(current[1])
                form.addRow('이름(약어·표현)', name_edit)
                form.addRow('TYPE', type_edit)
                buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
                form.addRow(buttons)

                def commit():
                    abbr = name_edit.text().strip()
                    typ = type_edit.text().strip()
                    if not abbr or not typ:
                        QMessageBox.warning(editor, '입력 확인', '이름과 TYPE을 모두 입력하세요.')
                        return
                    duplicate = next(
                        (i for i, pair in enumerate(self.name_types)
                         if pair[0].upper() == abbr.upper() and i != index),
                        None,
                    )
                    if duplicate is not None:
                        QMessageBox.warning(editor, '중복 이름', '같은 이름 경우가 이미 있습니다.')
                        return
                    if index is None:
                        self.name_types.append((abbr, typ))
                    else:
                        self.name_types[index] = (abbr, typ)
                    if save_mappings():
                        refresh()
                        editor.accept()

                buttons.accepted.connect(commit)
                buttons.rejected.connect(editor.reject)
                editor.exec_()

            controls = QHBoxLayout()
            self._add_button(controls, '＋ 추가', lambda: open_editor())

            def edit_case():
                index = selected_index()
                if index is not None:
                    open_editor(index)

            self._add_button(controls, '수정', edit_case)

            def delete_case():
                index = selected_index()
                if index is None:
                    return
                if QMessageBox.question(dialog, '이름 경우 삭제', '선택한 이름 경우를 삭제할까요?') == QMessageBox.Yes:
                    del self.name_types[index]
                    if save_mappings():
                        refresh()

            def restore_defaults():
                if QMessageBox.question(dialog, '기본값 복원', '기본 이름 경우의 수로 되돌릴까요?') == QMessageBox.Yes:
                    self.name_types = list(DEFAULT_NAME_TYPES)
                    if save_mappings():
                        refresh()

            self._add_button(controls, '삭제', delete_case)
            self._add_button(controls, '기본값 복원', restore_defaults)
            controls.addStretch()
            self._add_button(controls, '닫기', dialog.accept)
            layout.addLayout(controls)
            table.doubleClicked.connect(lambda _index: open_editor(selected_index()))
            refresh()
            dialog.exec_()

        def export_pdf(self):
            rows = self.current_rows()
            if not rows:
                QMessageBox.information(self, '알림', '먼저 공구 리스트를 생성하세요.')
                return
            # v1.6.4: 저장 위치를 묻지 않는다. 임시 폴더에 만든 뒤 곧바로
            # 기본 PDF 프로그램으로 띄우고, 저장은 사용자가 그 프로그램에서
            # 필요할 때만 하도록 한다.
            self.save_pdf(pdf_preview_path(self.metadata), rows)

        def save_pdf(self, path, rows):
            try:
                if self.is_lathe_program():
                    export_lathe_tool_list_pdf(path, rows, self.metadata)
                else:
                    export_tool_list_pdf(path, rows, self.metadata)
            except Exception as error:
                QMessageBox.critical(self, 'PDF 출력 실패', str(error))
                return
            open_error = open_file_with_default_app(path)
            if open_error:
                QMessageBox.warning(
                    self, 'PDF 열기 실패',
                    'PDF를 만들었지만 기본 프로그램으로 열지 못했습니다.\n%s\n%s'
                    % (path, open_error),
                )

        def current_rows(self):
            columns = self.active_columns()
            rows = []
            for row_index in range(self.table.rowCount()):
                row = {key: self.table_text(row_index, key) for key, _label in columns}
                if not self.is_lathe_program():
                    so_col = [key for key, _label in columns].index('SO')
                    so_item = self.table.item(row_index, so_col)
                    if so_item and so_item.data(Qt.UserRole):
                        row['_SO_ALERT'] = so_item.data(Qt.UserRole)
                    # v2.3.2: S값·H번호 불일치도 PDF에 붉은색(D-5 a)
                    for check_key in ('SPINDL', 'NO', 'D'):
                        check_item = self.table.item(row_index, [key for key, _label in columns].index(check_key))
                        if check_item and check_item.data(Qt.UserRole):
                            row['_%s_ALERT' % check_key] = check_item.data(Qt.UserRole)
                rows.append(row)
            return rows

        def tool_name_map(self, rows):
            # v1.6.5: 선반은 필터 라벨에 NAME 대신 INSERT를 쓴다(요청).
            if self.is_lathe_program():
                return lathe_tool_name_map_from_rows(rows)
            return tool_name_map_from_rows(rows)

        def tool_shape_map(self, rows):
            # v2.2.0: 선반은 v2.1.0 규격표의 공구 형상 맵(종류·방향·인선·R·폭·피치·D·SO·ISO 해석)을
            # 준다 — 뷰어의 선반 시뮬레이션(nc_lathe_sim)이 공구 단면을 만드는 데 쓴다.
            if self.is_lathe_program():
                return lathe_insert_spec.geometry_map_from_rows(rows)
            return tool_shape_map_from_rows(rows)

        def copy_table(self):
            if self.table.rowCount() == 0:
                QMessageBox.information(self, '알림', '먼저 공구 리스트를 생성하세요.')
                return
            QApplication.clipboard().setText(self.table_tsv(self.with_header.isChecked()))
            self.count.setText('복사됨! 엑셀에서 Ctrl+V')
            QTimer.singleShot(1800, self.update_count)

        def table_tsv(self, with_header):
            columns = self.active_columns()
            lines = []
            if with_header:
                lines.append('\t'.join(label for _key, label in columns))
            for row in self.current_rows():
                lines.append('\t'.join(str(row.get(key, '')).replace(chr(10), ' ') for key, _label in columns))
            return '\n'.join(lines)

        def send_to_catia(self):
            """v2.9.2: 표를 클립보드에 담고 CATIA 테이블 입력 도구(catia_table)를 실행한다."""
            if self.table.rowCount() == 0:
                QMessageBox.information(self, '알림', '먼저 공구 리스트를 생성하세요.')
                return
            if self._catia_process is not None and self._catia_process.poll() is None:
                QMessageBox.information(self, '알림', 'CATIA 입력 창이 이미 열려 있습니다. 그 창을 먼저 끝내 주세요.')
                return
            QApplication.clipboard().setText(self.table_tsv(False))    # CATIA 테이블에는 머리글이 없다
            try:
                self._catia_process = launch_catia_table_fill()
            except OSError as error:
                QMessageBox.critical(self, 'CATIA로 보내기 실패', str(error))
                return
            self.count.setText('새로 열린 창에서 계속하세요')
            QTimer.singleShot(1800, self.update_count)


def _add_dialog_button(layout, text, slot):
    button = QPushButton(text)
    button.clicked.connect(slot)
    layout.addWidget(button)
    return button


def license_client_info():
    """v2.2.9: 라이선스 서버에 함께 보내는 정보(관리 화면 표시용)."""
    return {'app_version': APP_VERSION}


def current_license_status():
    """v2.2.9: 로컬 → 서버 → 체험판 순으로 판정한다(sumpath_license.ensure_license)."""
    return sumpath_license.ensure_license(client_info=license_client_info())


def show_license_registration_dialog(status):
    """라이선스가 없거나 무효일 때 뜨는 등록 창(v1.8.0). App 창을 만들기
    전에 호출되므로 부모 없이 최상위 창으로 띄운다. 유효한 라이선스를
    등록하면 True, 사용자가 [종료]를 누르면 False를 돌려준다."""
    dialog = QDialog()
    dialog.setWindowTitle('%s 라이선스' % APP_NAME)
    # v2.3.1: 고정 폭(460px)을 없앴다. 글꼴·화면 배율에 따라 버튼 글자와 PC 코드 앞자리가
    # 잘렸다(사용자 보고). 최소 폭만 글자 폭 기준으로 잡고 나머지는 레이아웃에 맡긴다.
    metrics = dialog.fontMetrics()
    dialog.setMinimumWidth(max(460, metrics.horizontalAdvance('가') * 34))
    layout = QVBoxLayout(dialog)

    message_label = QLabel(status.message)
    message_label.setObjectName('license_message_label')
    message_label.setWordWrap(True)
    layout.addWidget(message_label)

    code = sumpath_license.machine_code()
    code_row = QHBoxLayout()
    code_row.addWidget(QLabel('이 PC 코드'))
    code_edit = QLineEdit(code or '(확인 불가)')
    code_edit.setObjectName('license_code_edit')
    code_edit.setReadOnly(True)
    # PC 코드 전체가 보이도록 글자 폭 + 여백만큼 최소 폭을 둔다.
    code_edit.setMinimumWidth(code_edit.fontMetrics().horizontalAdvance(code_edit.text()) + 24)
    code_edit.setCursorPosition(0)
    code_row.addWidget(code_edit, 1)
    _add_dialog_button(code_row, '복사', lambda: QApplication.clipboard().setText(code or ''))
    layout.addLayout(code_row)

    hint_label = QLabel(
        '위 PC 코드를 관리자에게 보내 라이선스 파일(.lic)을 받거나, '
        '사내 라이선스 서버(NAS)가 있으면 [라이선스 서버 연결]로 서버 주소를 입력하세요.'
    )
    hint_label.setWordWrap(True)
    hint_label.setStyleSheet('color: #5a6577;')
    layout.addWidget(hint_label)

    result = {'accepted': False}

    def register():
        path, _selected_filter = QFileDialog.getOpenFileName(
            dialog, '라이선스 파일 선택', '', 'License files (*.lic)',
        )
        if not path:
            return
        outcome = sumpath_license.register_license_file(path)
        if outcome.ok:
            result['accepted'] = True
            dialog.accept()
        else:
            message_label.setText(outcome.message)

    def connect_server():
        url, ok = QInputDialog.getText(
            dialog, '라이선스 서버 연결',
            '라이선스 서버 주소 (예: 192.168.0.210 또는 http://NAS주소:8765)',
            QLineEdit.Normal, sumpath_license.get_license_server_url(),
        )
        if not ok or not url.strip():
            return
        outcome = sumpath_license.connect_license_server(url, client_info=license_client_info())
        if outcome.ok:
            result['accepted'] = True
            dialog.accept()
        else:
            message_label.setText(outcome.message)

    # v2.3.1: 버튼을 두 줄로 — [라이선스 파일 등록...] [라이선스 서버 연결...] / [종료]
    button_row = QHBoxLayout()
    _add_dialog_button(button_row, '라이선스 파일 등록...', register)
    _add_dialog_button(button_row, '라이선스 서버 연결...', connect_server)
    layout.addLayout(button_row)
    exit_row = QHBoxLayout()
    exit_row.addStretch(1)
    _add_dialog_button(exit_row, '종료', dialog.reject)
    layout.addLayout(exit_row)
    for button in dialog.findChildren(QPushButton):
        button.setMinimumWidth(button.sizeHint().width())
    dialog.adjustSize()

    dialog.exec_()
    return result['accepted']


def run_license_gate():
    """앱 시작 시 부른다(v1.8.0). 유효한 라이선스가 있으면 바로 그 상태를
    돌려준다. 없거나 무효면 등록 창을 띄우고, 사용자가 유효한 라이선스를
    등록하면 그 결과를, [종료]를 누르면 원래의 실패 상태를 돌려준다.
    main()은 돌아온 status.ok로 계속 진행할지 결정한다."""
    status = current_license_status()
    if status.ok:
        return status
    if show_license_registration_dialog(status):
        return current_license_status()
    return status


def main():
    def log_unhandled_exception(exc_type, exc_value, exc_tb):
        write_startup_log('Unhandled exception: %s\n%s' % (
            exc_value, ''.join(traceback.format_exception(exc_type, exc_value, exc_tb))
        ))
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = log_unhandled_exception
    write_startup_log('Starting %s v%s frozen=%s argv=%s' % (
        APP_NAME, APP_VERSION, bool(getattr(sys, 'frozen', False)), sys.argv
    ))
    missing = missing_viewer_dependencies()
    if missing:
        raise SystemExit('GUI 실행에 필요한 Python 패키지가 없습니다: ' + ', '.join(missing))
    try:
        initial_file = startup_file_argument(sys.argv)
        app = QApplication(sys.argv)
        # v1.6.7: 이미 떠 있는 창이 있으면 그 창에 파일만 넘기고 물러난다.
        # 창(App)을 만들기 전에 끝내므로 화면에는 아무것도 뜨지 않는다.
        if send_to_running_instance(initial_file):
            write_startup_log('Handed off to running instance: %s' % initial_file)
            return
        # v1.8.0: 라이선스가 없거나 무효면 등록 창만 띄우고 App 창은 만들지
        # 않는다(§ run_license_gate). 이미 떠 있는 창에 파일만 넘기는 위
        # 핸드오프 경로는 그 창이 이미 통과한 상태이므로 다시 검사하지 않는다.
        license_status = run_license_gate()
        if not license_status.ok:
            write_startup_log('License not accepted: %s' % license_status.reason)
            return
        try:
            if ensure_gpu_preference():
                write_startup_log('GPU preference auto-set to high performance (applies from next launch)')
        except Exception as error:   # 그래픽 설정이 실패해도 앱은 켜져야 한다
            write_startup_log('GPU preference auto-set skipped: %r' % (error,))
        window = App()
        start_single_instance_server(window)
        if initial_file:
            QTimer.singleShot(0, lambda path=initial_file: window.load_file(path))
        # v2.2.8: 처음부터 최대화로 띄운다. 예전에는 show()(보통 크기)로 먼저 띄우고
        # App.__init__이 예약한 showMaximized에 맡겼는데, 실행 경로(바로가기, 설치 직후
        # 실행, 파일 더블클릭)에 따라 보통 크기로 남는 경우가 있었다(사용자 보고).
        # 예약 호출은 그대로 둬 이중 안전장치로 쓴다.
        window.showMaximized()
        window.update_title_for_license(license_status)
        # v1.8.1: 30일 체험판이 이번 실행에서 막 시작됐으면 한 번만 안내한다(결정 E).
        if license_status.reason == 'trial_started':
            QMessageBox.information(window, '체험판 시작', license_status.message)
        window._maybe_show_license_expiry_notice(license_status)
        # v2.3.1: 창이 뜬 뒤 업데이트를 확인한다(라이선스 서버 배포 → 공유 폴더, 백그라운드).
        QTimer.singleShot(1500, window.check_for_update_on_startup)
        sys.exit(app.exec_())
    except Exception as error:
        write_startup_log('Fatal startup failure: %s\n%s' % (error, traceback.format_exc()))
        raise

EXAMPLE = """NC PGM
%
O0001
( ** TECH STAR ** )
( PGM NO :  OP10_SSTR4171 )
( COMPLETE TIME : 11:15:01 )
( DATE : 2026-08-25 )
( PROGRAMER : S M.HWANG)
( MACHINE : M2-5AX / WORK CODE: 501 )
G0 G90 G49 G69 G80 G40 G17
M111
N1(#1: Tool Change)
 (T2 // D10 F.EM [SO 40] // T2 BT40-SK16-120 )
 (LCF   38.500000 FL   26.000000 GL  160.000000 F 3)
 (DC   10.000000 RE    0.000000 SIG PL )
 (SPINDL 10000.000000 FEED  4100.000000)
M6 T2
N2(#2: Tool Change)
 (T3 // D6 B.EM [SO 30] // T3 BT40-SK10-120 )
 (LCF   30.000000 FL   10.000000 GL  150.000000 F 2)
 (DC    6.000000 RE    3.000000 SIG PL )
 (SPINDL 10000.000000 FEED  3600.000000)
M6 T3
N3(#3: Tool Change)
 (T4 // D2.3 DRILL [SO 20] // T4 BT40-SK10-90 )
 (LCF   20.000000 FL   15.000000 GL  140.000000 F 2)
 (DC    2.300000 RE SIG  118.000000 PL    0.691000 )
 (SPINDL  3800.000000 FEED   152.000000)
M6 T4
N4(#4: Tool Change)
 (T2 // D10 F.EM [SO 40] // T2 BT40-SK16-120 )
 (LCF   38.500000 FL   26.000000 GL  160.000000 F 3)
 (DC   10.000000 RE    0.000000 SIG PL )
 (SPINDL 10000.000000 FEED  3600.000000)
M6 T2
N5(#5: Tool Change)
 (T6 // D1 B.EM [SO 22] // T6 BT40-SK10-120 )
 (LCF   22.000000 FL    4.000000 GL  142.000000 F 2)
 (DC    1.000000 RE    0.500000 SIG PL )
 (SPINDL  8000.000000 FEED   320.000000)
M6 T6
N6(#6: Tool Change)
 (T4 // D2.3 DRILL [SO 20] // T4 BT40-SK10-90 )
 (LCF   20.000000 FL   15.000000 GL  140.000000 F 2)
 (DC    2.300000 RE SIG  118.000000 PL    0.691000 )
 (SPINDL  3800.000000 FEED   152.000000)
M6 T4
N7(#7: Tool Change)
 (T2 // D10 F.EM [SO 40] // T2 BT40-SK16-120 )
 (LCF   38.500000 FL   26.000000 GL  160.000000 F 3)
 (DC   10.000000 RE    0.000000 SIG PL )
 (SPINDL 10000.000000 FEED  1500.000000)
M6 T2
N8(#8: Tool Change)
 (T5 // D6 F.EM [SO 35] // T5 BT40-SK13-120 )
 (LCF   35.000000 FL   15.000000 GL  155.000000 F 3)
 (DC    6.000000 RE    0.000000 SIG PL )
 (SPINDL 10000.000000 FEED  1500.000000)
M6 T5
N9(#9: Tool Change)
 (T5 // D6 F.EM [SO 35] // T5 BT40-SK13-120 )
 (LCF   35.000000 FL   15.000000 GL  155.000000 F 3)
 (DC    6.000000 RE    0.000000 SIG PL )
 (SPINDL 10000.000000 FEED  1500.000000)
M6 T5
N10(#10: Tool Change)
 (T5 // D6 F.EM [SO 35] // T5 BT40-SK13-120 )
 (LCF   35.000000 FL   15.000000 GL  155.000000 F 3)
 (DC    6.000000 RE    0.000000 SIG PL )
 (SPINDL 10000.000000 FEED  1500.000000)
M6 T5
M30
%"""


if __name__ == '__main__':
    main()

