# -*- coding: utf-8 -*-
"""선반 초고정밀(솔리드): 원본 nc_lathe_mesh.LatheMeshStock 결과를 골든으로 남긴다.

export_lathe.py 와 같은 가상 공구·고정 소재로 깎아 tests/golden/lathe_mesh/<파일>.json 에
체적·급속 경고·나사 수·단면 보기별 표시 면적을 쓴다. 원본은 고치지 않는다.

실행: nc_build_venv 의 python 으로 tools/golden/export_lathe_mesh.py ..  (tool_list_android 폴더에서)
"""
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from export_lathe import FILES, FIXTURES, LATHE, ROOT, SPEC, fake_geometry    # noqa: E402

OUT = ROOT / 'tests' / 'golden' / 'lathe_mesh'
MAX_LINES = 900
CUT_LIMIT = {'TurnMill_Test.nc': 250, 'sub_pg_test.nc': 120}      # 턴밀이 많은 프로그램은 앞쪽 선분만 깎는다(시험 시간)


def main(argv):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    if len(argv) < 2:
        print(__doc__)
        return 2
    source = Path(argv[1]).resolve()
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    os.environ['NC_TOOL_LIST_GL_SAFE_MODE'] = '0'
    sys.path.insert(0, str(source))
    os.chdir(source)
    import numpy as np
    from PyQt5.QtWidgets import QApplication
    import nc_lathe_mesh
    import nc_lathe_sim
    import nc_viewer_widget as nv
    app = QApplication.instance() or QApplication([])      # noqa: F841 (참조를 쥐고 있어야 한다)
    viewer = nv.NCViewerWidget()
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob('*.json'):
        old.unlink()
    for name in FILES:
        raw = (FIXTURES / name).read_bytes()
        try:
            text = raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = raw.decode('cp949', errors='replace')
        viewer.current_machine_type = LATHE
        viewer.last_render_signature = None
        viewer.process_nc_lines(text.splitlines()[:MAX_LINES])
        viewer.tool_shape_map = fake_geometry()
        viewer._rebuild_sim_nodes()
        seg = viewer.sim_seg
        if seg is None:
            print('경로 없음', name)
            continue
        total = int(len(seg['seq1']))
        cut = min(total, CUT_LIMIT.get(name, total))
        seg = {k: v[:cut] if isinstance(v, np.ndarray) and len(v) == total else v for k, v in seg.items()}
        stock = nc_lathe_mesh.LatheMeshStock(nc_lathe_sim.LatheStockSpec(**SPEC).bounds(), turnmill=viewer.sim_engine == 'lathe3d')
        stock.cut_batch(seg['p0'], seg['p1'], viewer._sim_tools, seg['slot'], seg['rapid'], seg['color'], src_lines=seg['src'],
                        seqs=seg['seq1'], thread_pitch=seg['thread_pitch'], thread_height=seg['thread_height'],
                        mill=seg.get('mill'), axes0=seg.get('axis0'), axes1=seg.get('axis1'))
        area = {}
        for section in ('3q', 'half', 'full'):
            verts, faces = stock.display_mesh(section=section)[:2]
            tri = np.asarray(verts, dtype=np.float64)[faces]
            area[section] = float(np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1).sum() / 2)
        # v3.2.0: 고를 수 있는 다른 오차도 두 앱이 같은 부피인지 본다
        tol_volume = {}
        for tol in (0.01, 0.05, 0.1, 0.2):
            other = nc_lathe_mesh.LatheMeshStock(nc_lathe_sim.LatheStockSpec(**SPEC).bounds(), turnmill=viewer.sim_engine == 'lathe3d', tol=tol)
            other.cut_batch(seg['p0'], seg['p1'], viewer._sim_tools, seg['slot'], seg['rapid'], seg['color'], src_lines=seg['src'],
                            seqs=seg['seq1'], thread_pitch=seg['thread_pitch'], thread_height=seg['thread_height'],
                            mill=seg.get('mill'), axes0=seg.get('axis0'), axes1=seg.get('axis1'))
            tol_volume[str(tol)] = other.volume()
        meta = {'file': name, 'tol_volume': tol_volume, 'line_count': MAX_LINES, 'engine': viewer.sim_engine, 'spec': SPEC, 'segments': total, 'cut_segments': cut,
                'n_theta': stock.n_theta, 'volume': stock.volume(), 'thread_cut_count': int(stock.thread_cut_count),
                'rapid_warnings': [[int(a), int(b)] for a, b in stock.rapid_cut_warnings], 'display_area': area}
        (OUT / (Path(name).stem + '.json')).write_text(json.dumps(meta, ensure_ascii=False), encoding='utf-8')
        print(name, meta['engine'], meta['segments'], '%.3f' % meta['volume'], 'warn', len(meta['rapid_warnings']), 'thread', meta['thread_cut_count'])
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
