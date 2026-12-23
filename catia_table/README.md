# CATIA 테이블에 툴리스트 넣기

Sum Path 공구 리스트 줄의 **CATIA로 보내기** 버튼이 이 도구를 실행한다(표 복사는 자동).
앱 없이 따로 쓸 수도 있다. 그때는 CATIA V5가 있는 PC에 `catia_table_fill.bat`과 `catia_table_fill.ps1`을 같은 폴더에 두고,
Sum Path에서 **표 복사**를 누른 뒤 bat을 실행한다. 머리글 줄은 있어도 자동으로 빠진다.

1. CATIA에서 이름이 `Tool_list_table`인 테이블이 있는 시트를 펼쳐 둔다(드로잉 창은 뒤에 가려져 있어도 된다).
2. **CATIA로 보내기**를 누르고, 바뀌는 값을 확인한 뒤 `Y`. 끝나면 CATIA가 그 드로잉 창으로 바뀐다.

입력 규칙은 v2.9.3부터 CATIA 매크로 `02_ToolList_ToTable.CATScript`와 같다.

- 밀링은 T번호 = 행 위치(T01은 첫 행). 없는 번호의 행과 아래쪽에 남은 이전 값은 지운다.
- 선반은 옵셋마다 행이 따로라(T0101, T0111) 앱의 표 순서대로 넣는다. 매크로에는 없는 규칙이다.
- REMARK는 앞쪽 N번호만 새로 쓰고, 드로잉에 직접 적은 글은 그 뒤에 남긴다. N번호는 NC 프로그램의 번호다.
- TYPE, NAME, INSERT, 홀더, SPINDL, FEED, REMARK는 값 앞에 한 칸을 띄운다. 홀더 앞의 `T1 `은 뗀다.
- 이름이 같은 테이블이 여러 개면 번호로 고른다. 없으면 넣지 않고 그 시트의 다른 테이블 이름을 알려 준다.
- 행이 모자라면 아무것도 바꾸지 않고 멈춘다. 열이 모자라면 넣을 열을 번호로 고른다.
- 번호가 겹치거나 T번호가 없는 공구는 빼고 알려 준다.
- 테이블 첫 줄이 제목이면 `catia_table_fill.ps1`의 `$StartRow`를 2로 바꾼다.
- 드로잉은 저장하지 않는다. 삽입한 엑셀 시트(OLE)에는 넣지 못한다.
- CATIA와 이 도구의 실행 권한(일반/관리자)이 같아야 한다.

검사(CATIA 불필요): `powershell -NoProfile -ExecutionPolicy Bypass -File catia_table\test_catia_table_fill.ps1`
