# CATIA 테이블에 툴리스트 넣기

Sum Path v2.9.2부터 공구 리스트 줄의 **CATIA로 보내기** 버튼이 이 도구를 실행한다(표 복사는 자동).
앱 없이 따로 쓸 수도 있다. 그때는 CATIA V5가 있는 PC에 `catia_table_fill.bat`과 `catia_table_fill.ps1`을 같은 폴더에 두고 쓴다.

1. Sum Path에서 **표 복사**를 누른다. 머리글 줄은 있어도 자동으로 빠진다.
2. CATIA에서 드로잉을 맨 앞에 열고, 넣을 **테이블을 클릭해 선택**한다(하나뿐이면 선택하지 않아도 된다).
3. `catia_table_fill.bat`을 실행한다. 시작 행을 넣고(Enter = 1행), 바뀌는 값을 확인한 뒤 `Y`.

- 왼쪽 칸부터 표 순서대로 넣는다. 빈 값의 칸은 비운다.
- 행이 모자라면 맨 끝에 추가한다. 테이블 열이 모자라면 넣을 열을 번호로 고른다.
- 드로잉은 저장하지 않는다. 삽입한 엑셀 시트(OLE)에는 넣지 못한다.
- CATIA와 이 도구의 실행 권한(일반/관리자)이 같아야 한다.

검사(CATIA 불필요): `powershell -NoProfile -ExecutionPolicy Bypass -File catia_table\test_catia_table_fill.ps1`
