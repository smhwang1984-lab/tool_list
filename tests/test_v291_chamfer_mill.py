"""v2.9.1: 챔퍼 엔드밀 D<끝날 지름>X<각도>X<지름> — D는 마지막 숫자, 형상은 끝 평면 + 챔퍼."""
import lathe_insert_spec as spec
import nc_sim
from NC_Tool_List import derive_d, derive_type, parse_program, tool_shape_map_from_rows

PROGRAM = """N1
(T01 // D1X90X6 CH.EM // BT40)
(DC 6.000000)
M6 T1
"""


def test_parses_type_diameter_and_has_no_alert():
    row = parse_program(PROGRAM)[0]
    assert (row['TYPE'], row['D'], row['D_ALERT']) == ('CHAMF MILL', '6', '')


def test_saved_name_list_without_chamfer_entries_still_detects():
    assert derive_type('D1X90X6 CH.EM', [('F.EM', 'FLAT E/M')]) == 'CHAMF MILL'
    assert derive_d('D1X90X6 CHAMF E/M') == '6'


def test_other_names_are_unchanged():
    assert spec.parse_chamfer_name('D10 X 90 NC DRILL') is None
    assert spec.parse_chamfer_name('D1X90X6 F.EM') is None
    assert derive_d('D10 F.EM') == '10'


def test_shape_is_flat_tip_then_chamfer():
    values = tool_shape_map_from_rows([{'NO': 'T01', 'TYPE': 'CHAMF MILL', 'NAME': 'D1X90X6 CH.EM', 'D': '6'}])['T1']
    shape = nc_sim.tool_shape_from_values(values['type'], values['D'], tip_d=values['TIP_D'], tip_angle=values['ANGLE'])
    assert shape.radius == 3.0
    assert shape.height_at(0.5) == 0.0
    assert abs(shape.height_at(3.0) - 2.5) < 1e-9
    steep = nc_sim.tool_shape_from_values('CHAMF MILL', 6.0, tip_d=1.0, tip_angle=60.0)
    assert abs(steep.height_at(3.0) - 2.5 * 3 ** 0.5) < 1e-9
