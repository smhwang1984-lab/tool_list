# -*- coding: utf-8 -*-
"""충돌 검사 골든 — 원본 nc_collision.run_check(numpy 경로)의 결과를 남긴다(원본 v2.9.6 / 안드로이드 v2.3.4).

export_zmap.py와 같은 가상 공구표에 홀더 이름·돌출 길이를 붙여 tests/golden/collision/<파일>.json에 쓴다.
다른 골든은 건드리지 않는다.

실행: ..\\..\\nc_build_venv\\Scripts\\python.exe tools\\golden\\export_collision.py ..  (tool_list_android 폴더에서)
"""
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from export_zmap import FIXTURES, M3, MARGIN, MAX_LINES, RES, ROOT, fake_shape_map, nc_sim_clean  # noqa: E402

OUT = ROOT / 'tests' / 'golden' / 'collision'
FILES = ['zmap3_plain.nc', 'zmap3_ramp.nc', 'O3210_excerpt.nc', 'O4811.nc', 'O4812.nc']
HOLDERS = ['BT40-SK16-120', 'BT40- SK10-90', 'BT40-FMC22-90', 'ER25', '']
STORE = {
    'version': 1,
    'chuck': {'SK16': {'stages': [[40, 35], [44, None]]}, 'SK10': {'stages': [[27.5, 20], [30, 15], [46, None]]}},
    'holder': {'BT40-FMC22-90': {'stages': [[48, None]]}},
    'flange': {},
}
OPTIONS = {'holder': True, 'rapid': True, 'vise': True, 'stop': True, 'clearance': 0.5,
           'vise_axis': 'Y', 'vise_grip': 6.0, 'vise_width': 60.0, 'vise_thick': 25.0}


def shape_map():
    out = fake_shape_map()
    for n in range(1, 100):
        out[str(n)].update(HOLDER=HOLDERS[n % 5], SO=float(8 + n % 9))      # T01·T1·1은 같은 dict를 가리킨다
    return out


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    source = Path(argv[1]).resolve()
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    os.environ['NC_TOOL_LIST_GL_SAFE_MODE'] = '0'
    sys.path.insert(0, str(source))
    os.chdir(source)
    from PyQt5.QtWidgets import QApplication
    import nc_collision
    import nc_holder
    import nc_viewer_widget as nv
    app = QApplication.instance() or QApplication([])  # noqa: F841 - 참조를 잡아 둔다
    viewer = nv.NCViewerWidget()
    store = nc_holder.HolderSpecStore()
    store.replace_with(STORE)
    shapes = shape_map()
    OUT.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        raw = (FIXTURES / name).read_bytes()
        try:
            text = raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = raw.decode('cp949', errors='replace')
        viewer.current_machine_type = M3
        viewer.last_render_signature = None
        viewer.process_nc_lines(text.splitlines()[:MAX_LINES])
        viewer.tool_shape_map = shapes
        viewer._rebuild_sim_nodes()
        if viewer.sim_seg is None or viewer.sim_engine != 'zmap':
            print('건너뜀', name)
            continue
        holders = []
        for tool_no in viewer._sim_tool_nos:
            found = store.resolve(shapes[tool_no]['HOLDER'], shapes[tool_no]['SO'])
            holders.append(found['solids'] if found['ok'] else None)
        bounds = viewer.toolpath_bounds(margin=MARGIN)
        groups = nc_collision.run_check(viewer.sim_seg, viewer._sim_tools, holders, bounds, OPTIONS,
                                        resolution=RES, use_numba=False)
        meta = {'file': name, 'bounds': {k: list(v) for k, v in bounds.items()}, 'resolution': RES,
                'store': STORE, 'options': OPTIONS, 'tool_nos': viewer._sim_tool_nos, 'holders': holders,
                'segments': len(viewer.sim_seg['seq1']), 'groups': groups}
        (OUT / (Path(name).stem + '.json')).write_text(
            json.dumps(nc_sim_clean(meta), ensure_ascii=False, indent=1), encoding='utf-8')
        kinds = {}
        for g in groups:
            key = g['kind'] + ('' if g['hit'] else '(여유)')
            kinds[key] = kinds.get(key, 0) + 1
        print(name, 'segs', meta['segments'], 'tools', meta['tool_nos'], kinds)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
