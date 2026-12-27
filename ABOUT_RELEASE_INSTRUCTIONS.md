# About / Release Instructions

Last updated: 2026-11-05 (NC_Tool_List v2.3.0 — 로컬 v2.2.9(STOCK SIZE)와 GitHub v2.2.9(서버 라이선스) 병합)

## About button requirements

- Add an About button using the same application version as the current release.
- The About popup must be lightweight and viewer-style, with no changes to unrelated features.
- The popup must display:
  - Application purpose
  - Version
  - Open source software used
  - Build/creation date in year-month-day format
  - Creator: Hwang.seonmun

## Release packaging requirements

- Create the installer/package for the same version after adding or updating the About popup.
- Do not modify unrelated behavior or features while preparing this release.
- Prefer PyInstaller onedir packaging with UPX disabled for Windows security software compatibility.
- Install the complete `dist/NC_Tool_List` folder, including `_internal`, rather than a single self-extracting executable.
- Prefer TSERP-style installation under `C:\NC_Tool_List` when matching existing accepted plant PC deployment behavior.
- As of v1.5.0, the user explicitly asked for `.nc`/`.mpf`/`.tap` to be registered as this app's default program, so the installer now writes HKCR file-association registry entries (`ChangesAssociations=yes`) with `uninsdeletekey`/`uninsdeletevalue` so they're removed cleanly on uninstall. Do not revert this without the user asking.

## Git sync rule (항상 적용, 2026-11-05~)

- 메인 브랜치는 `master`. 작업이 끝나면 매번 commit → push → `master`에 병합 → push까지 끝내고,
  GitHub 기본 브랜치 `agent/drag-drop-installer`도 `master`와 같은 커밋으로 맞춘다. GitHub와 Windows 로컬의 Git 데이터는 항상 같아야 한다.
- Windows: 시작 전 `git_sync.bat`, 끝낼 때 `git_publish.bat "메시지"`. 자세한 규칙은 `CLAUDE.md`, 한 번 맞추는 절차는 `GIT_SYNC_PLAN.md`.

## Version numbering rule (v2.2.9~)

- Version is `MAJOR.MINOR.PATCH`, each digit 0–9. When a digit would become 10 it resets to 0 and the next digit up increments:
  `2.2.8 → 2.2.9 → 2.3.0`, `2.9.9 → 3.0.0`. Two-digit patches like v1.5.10 / v1.6.10 are no longer used.
- Use `python bump_version.py` (or `py bump_version.py` on Windows) to bump. It updates `NC_Tool_List.py` (`APP_VERSION`, `APP_BUILD_DATE`),
  `NC_Tool_List.iss` (`MyAppVersion`) and `version_info.txt` together. `--check` only prints; `--set X.Y.Z` sets a specific valid version.

## Version history maintenance

- Every time a new version is created, append a record here.
- Each record must include:
  - Version
  - Release/build date
  - Summary of the version change
  - Open source software used or changed in that version
  - Installer/package creation status

## Version history

### 2026-12-27 (latest, 데스크톱 v3.4.0 / 안드로이드 v2.8.0)

- Version: 데스크톱 3.3.0 → 3.4.0, 안드로이드 2.7.0 → 2.8.0.
- Summary: 사용자 요청 — 재생이 끝난 뒤 시작하던 솔리드 계산을 뒤에서 미리 해서 멈춘 뒤 기다리는 시간을 줄인다.
  - 두 앱: 소재를 적용하면 솔리드를 프로그램 끝까지 미리 깎고 도중 형상을 남긴다. 멈추면 그 자리 이하에서 가장 가까운 형상부터 이어 깎는다(`nc_viewer_widget.py` `_SimAhead`, `simEngine.ts` aheadStep). 재생 중 데스크톱은 CPU 절반만 쓰고, 화면 형상을 만드는 동안에는 쉰다.
  - 데스크톱: Manifold 안쪽 스레드(TBB)가 작은 계산마다 헛돌던 것을 끈다(`_stop_inner_threads`). 같은 계산의 CPU 시간이 318 → 32초.
  - 선반·턴밀 솔리드의 Z 구간을 최대 8개에서 64개로 나눈다. 데스크톱은 경계면 판정 거리를 안드로이드와 같은 `SEAM_TOL`로 맞췄다(안쪽 벽이 남지 않게).
  - 안드로이드: 계산 스레드마다 복사하던 줄별 글자·시간·모달 정보를 보내지 않는다(`simLayer.ts` slimSource). K10M41017 재생 때 탭 메모리 최대 약 1.8GB → 1.0GB.
- Open source: 변경 없음.
- `test files` 500배속, 0.1 mm, 멈춘 뒤 정밀 형상 완성까지(초, v3.3.0·v2.7.0 → 지금):
  - 데스크톱(전원 연결): new.NC 44.2 → 0.8, 5ax-A To C 55.2 → 0.8, O3210 35.1 → 0.7, K10M41017 전체 재생 뒤 3.4.
  - 안드로이드(PC Edge, 4스레드): 같은 때 번갈아 잰 5ax-A To C 69.0 → 49.5, K10M41017 100.8 → 86.8. 다른 때 잰 값과 비교하면 new.NC 20.5 → 4.7, O3210 30.6 → 16.9. new.NC 재생은 60.6 → 84.2로 길어졌다(다른 때 잰 값이라 원인은 확인하지 못했다). 5ax-A To C는 소재 적용 40초 뒤에 재생하면 기다림이 없다.
- 알려진 한계: TurnMill Test.nc는 데스크톱(배터리)에서 멈춘 뒤 300초 안에 완성되지 않았고, 재생 시작 때 화면이 2.0~2.4초 멈춘다(미리 계산을 끄면 1.35초). 안드로이드 측정에서는 PC 메모리 여유가 2GB 남짓일 때 TurnMill Test와 K10M41017에서 Edge 탭이 종료된 적이 있다. K10M41017은 v2.7.0에서도 같은 일이 있었다. 미리 계산은 메모리와 배터리를 더 쓴다.
- 시험: `test_nc_sim_mesh.py`에 미리 계산 시험 4개, 안드로이드 `meshAhead.test.ts` 추가. 선반 솔리드 골든 재추출(부피 차이 1e-9 이내). 키홈 바닥 시험은 살피는 폭을 ±0.5에서 ±2.5 mm로 넓혔다(구간이 바뀌어 좁은 폭에는 꼭짓점이 없다, 오차 기준은 그대로).
- 확인: 데스크톱 1,012개 통과, 1개 실패(파일 연결 시험, 전부터 있던 실패). 큰 프로그램 읽기 시험은 PC가 절전에 들어간 사이 한 번 실패했고 다시 돌려 통과. 안드로이드 480개 모두 통과. `tools/ui_check7.mjs`·`ui_check8.mjs` 통과. **실제 휴대폰에서는 확인 전이다.**
- Installer/package status: **설치본·APK 생성 완료.** dist exe 실행 20초 확인.
  - `installer/NC_Tool_List_Setup_v3.4.0.exe` SHA-256 549B86D9087FB9FBB4879732A954A1D8554A88B93DF7340A377A08D6D279FF1C
  - `tool_list_android/out/SumPath_v2.8.0.apk` SHA-256 ED62627230D6B273CF961D8121ACEA3D066406928B17F898207B4BCE166FC369

### 2026-12-27 (데스크톱 v3.3.0 / 안드로이드 v2.7.0)

- Version: 데스크톱 3.2.0 → 3.3.0, 안드로이드 2.6.0 → 2.7.0.
- Summary: 사용자 요청 — 안드로이드에서 긴 밀링이 정밀한 형상으로 돌아오지 않는 문제, 데스크톱 재생이 솔리드 계산 때문에 느린 문제, 급속이송 선을 빨간 점선(설정 굵기의 50%)으로.
  - 솔리드 엔진(밀링): XY 타일을 XYZ 타일 약 1,000개로 바꾸고, 급속 판정을 타일별 순서 안에서 한다. new.NC 전체 0.1 mm 97.6 → 33.7초, 부피·급속 경고는 같다.
  - 단계별 계산(두 앱, 밀링 이동 1,500개 이상): 공구 R을 거칠게 나눈 솔리드(오차 0.3 mm)를 먼저 보이고, 네 구역씩 고른 해상도까지 바로잡는다. 마지막 형상은 한 번에 깎은 것과 같다.
  - 데스크톱 재생: 재생 중에는 기본 엔진의 가벼운 형상을 깎아 보이고, 멈추면 솔리드로 채운다. 급속 경고 수와 STL은 솔리드에서만 읽는다.
  - 두 앱: 인덱스 회전 한 번은 100/배속 초를 넘기지 않는다(500배속 0.2초). 데스크톱 재생은 실제 지난 시간만큼 나아간다.
  - 데스크톱 재생 첫 순간 화면이 1~8초 멈추던 것(numba 첫 불러오기)을 소재 적용 때 뒤에서 미리 한다.
  - 급속이송(G00) 선: 빨간 점선, 설정 굵기의 50%. 같은 자리를 왕복해도 점선이 겹쳐 실선이 되지 않게 위상을 맞춘다.
- Open source: 변경 없음.
- `test files` 500배속, 0.1 mm(재생 / 멈춘 뒤 거친 솔리드 / 멈춘 뒤 완성, 초):
  - 데스크톱: new.NC 106.3 / 11.0 / 44.2, 5ax-A To C 73.1 / 12.2 / 55.2, O3210 64.7 / 11.3 / 35.1, O1699·O2222·O4006·O4811·O4812는 재생 0.8~5.9, 완성 0.9~6.2. K10M41017은 뒤 15%만 재생하고 완성까지 207.4(배터리 상태).
  - 안드로이드(PC Edge, 4스레드): new.NC 60.6 / 1.0 / 20.5, 5ax-A To C 25.4 / 7.6 / 52.1, O3210 24.5 / 5.2 / 30.6, K10M41017 29.9 / 7.3 / 75.2.
  - 배터리로 돌리면 같은 계산이 약 2.5배 느리다(new.NC 엔진 33.7 → 82.6초). 뒤쪽 측정 일부는 배터리 상태였을 수 있다.
- 알려진 한계: TurnMill Test.nc(턴밀 이동 약 4.8만 개)의 솔리드 완성은 두 앱 모두 측정 시간(약 2분) 안에 끝나지 않는다. 선반 솔리드 엔진은 이번에 바꾸지 않았다. sub_pg test.nc는 공구 지름을 읽지 못해(툴리스트 D 칸이 비어 있음) 깎지 않는다.
- 시험: 구역 나눔·단계별 계산·재생 중 가벼운 형상(`test_nc_sim_mesh.py`), 점선(`test_ui_refresh.py`, `rapidDash.test.ts`), 안드로이드 `meshStaged.test.ts` 추가. 솔리드 골든 3개 재추출. `test_v241_pick_button.py`는 QApplication 참조를 잡지 않아 강제 종료되던 시험 코드를 고쳤다.
- 확인: 안드로이드 477개 중 전체 실행에서 시간 제한 3건(perf, zmapGpuRef, meshStaged)이 걸렸고 단독 실행은 모두 통과. `tools/ui_check7.mjs`·`ui_check8.mjs` 통과. 데스크톱은 3건 실패, 나머지 통과: 파일 연결 1건과 `test_section_button_cycles_saves_and_follows_the_dialog`(전부터 있던 실패), `test_handoff_returns_false_when_no_instance_is_running`(시험 중 설치된 앱이 켜져 있었음). **실제 휴대폰에서는 확인 전이다.**
- Installer/package status: **설치본·APK 생성 완료.** dist exe 실행 20초 확인.
  - `installer/NC_Tool_List_Setup_v3.3.0.exe` SHA-256 82C9B665FB9C65A4E3E78BF6CD1CB5559CC2E4D3DDBF063FC93800D1926EF32E
  - `tool_list_android/out/SumPath_v2.7.0.apk` SHA-256 A5263369F4B70ACD7A2DBF61ABD35A4161F52417EB353884AAFF7B2A708D19E8

### 2026-12-27 (데스크톱 v3.2.0 / 안드로이드 v2.6.0)

- Version: 데스크톱 3.1.0 → 3.2.0, 안드로이드 2.5.0 → 2.6.0.
- Summary: 사용자 요청 — 소재 해상도를 초고정밀(솔리드) 오차 다섯 가지로 정리, 진행률 0% 문구가 남는 문제, 선반 턴밀 소재 회전, A/B/C축 회전이 0점에서 다시 시작하는 문제.
  - 소재 창(밀링·선반) 해상도는 0.2 / 0.1 / 0.05 / 0.01 / 0.005 mm만 보인다. 기본값 0.1 mm. 새 저장 키 `mesh:0.2`·`mesh:0.05`.
  - 기본·GPU 엔진은 지우지 않고 숨겼다(`SIM_RES_SHOW_ALL` / `RES_SHOW_ALL` = false). 안드로이드의 거친 미리 보기와, 솔리드를 못 쓸 때의 대체 계산이 이 엔진을 쓴다. 예전 저장값 0.05 / 0.1 / 0.2는 같은 숫자의 솔리드로, 나머지는 0.1 mm로 연다. 품질 칸과 [확대 고정밀] 버튼도 숨겼다.
  - 안드로이드 "초고정밀 계산 0%": 추가 계산 스레드가 솔리드 라이브러리를 불러오는 동안 온 요청에서 진행률 표시를 버려, 가장 낮은 값(0%)에 묶였다. 불러오는 중에도 요청을 기억하고, 표시값은 스레드 평균, 끝남은 모든 스레드의 응답으로 판단한다.
  - 선반 턴밀 재생(PG 매칭): 경로와 가공 형상이 C축만큼 함께 돌고 공구는 제자리다. 급속 분할은 회전축 속도로, 절삭 중 회전은 재생을 그대로 따른다.
  - 5축: G69로 경사면이 풀리면 표시 각도를 0으로 되돌려 다음 회전이 0°에서 시작했다. 이제 마지막 A/B/C 각도를 유지한다(`table_hold_angles`). 프로그램에 A0 C0 지령(원점 복귀 포함)이 있으면 그때 0°로 돈다. 경사면 없이 기운 채로 깎는 구간은 예전처럼 세워서 보여 준다.
- Open source: 변경 없음.
- 시험: 소재 창 목록·저장값, 선반 소재 회전, 회전 유지, 진행률 시험 추가(`tableHold.test.ts`, `simLayerPreview.test.ts`, `tools/ui_check8.mjs`). 솔리드 골든 `tol_volume`에 0.2 / 0.05 추가.
- 확인: 안드로이드 475개 통과(전체 실행에서 시간 제한 시험 2건이 걸렸으나 단독 실행은 통과). 데스크톱은 3건 실패, 나머지 통과. `test_startup_recheck_maximizes_a_normal_window`는 v3.1.0 커밋에서도 같음을 확인, 파일 연결 1건과 `test_section_button_cycles_saves_and_follows_the_dialog`는 v3.1.0 때부터 있던 실패. `tests/test_edit_mode.py`는 여섯 번 중 네 번은 끝까지 통과, 한 번은 저장 실패 알림 줄에서 비정상 종료, 한 번은 멈춤(이번에 고치지 않은 저장 코드, 원인 미확인). 0.2 / 0.05 / 0.005의 급속 경고는 비교한 8개 프로그램에서 같다. `ui_check7`·`ui_check8` 통과. **실제 휴대폰에서는 확인 전이다.**
- Installer/package status: **설치본·APK 생성 완료.** dist exe 실행 15초 확인.
  - `installer/NC_Tool_List_Setup_v3.2.0.exe` SHA-256 49F5B69FE9FB156EE331847C9B84DDDF10F3629FE83A1D076AC0124D4C25629F
  - `tool_list_android/out/SumPath_v2.6.0.apk` SHA-256 7BA34DC2DFB598A792F56825231250EEBB09C8F0E1CBF195A89F5F14100DF2A0

### 2026-12-27 (데스크톱 v3.1.0 / 안드로이드 v2.5.0)

- Version: 데스크톱 3.0.2 → 3.1.0, 안드로이드 2.4.2 → 2.5.0.
- Summary: 사용자 요청 — 초고정밀(솔리드) 오차에 0.01 mm, 0.1 mm 추가. 안드로이드에서 밀링·턴밀이 들어가면 정밀한 형상이 나오지 않는 문제 개선.
  - 소재 창(밀링·선반) 초고정밀 묶음에 오차 0.005 / 0.01 / 0.1 mm. 방식은 같고 공구 다면체·원주·C축 회전을 나누는 허용 오차만 다르다. 저장 키 `mesh:ultra`(0.005, 예전 저장값 그대로) / `mesh:0.01` / `mesh:0.1`.
  - 0.01 / 0.1은 이어진 절삭 이동을 (오차 - 0.005 mm) 안에서 더 긴 직선으로 합친다(`thin_path`). 급속은 합치지 않는다. 0.005의 결과는 전과 같다.
  - 데스크톱 계산 시간(0.005 / 0.01 / 0.1): O4812 4.5 / 3.4 / 0.4초, O3210 앞 3,000선분 22.9 / 11.9 / 2.9초, 5축 앞 1,500선분 44.1 / 36.0 / 26.7초. 비교한 9개 프로그램에서 급속 경고는 세 오차 모두 같다.
  - 안드로이드 원인: 솔리드 계산 자체는 맞지만 한 스레드라 느려서, 끝날 때까지 거친 미리 보기(턴밀 복셀, Ø100x120 소재에서 약 1.1 mm)가 보였다. 솔리드를 많아야 4개 스레드로 나눠 계산한다(`simLayer.ts`, 타일·조각을 나눠 맡고 끝나면 합친다). PC Edge에서 O4812 0.005 mm 29.7 → 15.4초. 한 스레드라도 실패하면 이유를 알리고 기본 엔진으로 간다.
- Open source: 변경 없음.
- 시험: 데스크톱 오차별 분할·경로 합치기·부피·소재 창, 안드로이드 `meshParts.test.ts`(나눈 결과 = 한 스레드 결과). 솔리드 골든에 오차 0.01 / 0.1의 부피(`tol_volume`) 추가.
- 확인: 안드로이드 464개 통과. 데스크톱은 파일 연결 1건과 `test_section_button_cycles_saves_and_follows_the_dialog` 1건 실패(둘 다 v3.0.2 커밋에서도 같음), 나머지 통과. `tools/ui_check7.mjs`는 세 오차 모두 통과. **실제 휴대폰에서는 확인 전이다.** dist exe는 파일 버전만 확인했다.
- Installer/package status: **설치본·APK 생성 완료.**
  - `installer/NC_Tool_List_Setup_v3.1.0.exe` SHA-256 E643B3885043E199941F52C61AC42BF17F6E64264209BB013BC72D6CD1C242DB
  - `tool_list_android/out/SumPath_v2.5.0.apk` SHA-256 10ABCA4FA704176F194FB0C52008E7B53096897C741EDDC0FF4DC11EF1905FBC
  - 빌드 참고: Claude Code 셸은 `NoDefaultCurrentDirectoryInExePath`가 켜져 있어 `build_release.bat` 안의 `gradlew.bat`을 못 찾는다. 그 변수를 빼고 실행한다.

### 2026-12-26 (데스크톱 v3.0.2 / 안드로이드 v2.4.2)

- Version: 데스크톱 3.0.1 → 3.0.2, 안드로이드 2.4.1 → 2.4.2.
- Summary: 사용자 요청 — 밀링 원호(G02/G03) 분할 오차도 선반과 같은 0.005 mm로.
  - 현 오차 0.05 → 0.005 mm(`ARC_CHORD_TOLERANCE_MM`), 온원 분할 상한 720 → 2880(반경 약 8,400 mm까지 0.005 mm를 지킨다). 원호의 선분 수는 약 3.2배가 된다.
  - 밀링 초고정밀(솔리드) 엔진이 스윕을 한꺼번에 빼지 않고 하나씩 뺀다. 비교한 구간에서 부피는 같고 데스크톱 2~5배 빠르다(zmap3_ramp 32.3 → 6.6초). 안드로이드(PC Node)는 같은 파일에서 옛 방식이 27초에 48/420 선분, 새 방식이 24초에 420 선분 전부.
- Open source: 변경 없음.
- 시험: 데스크톱 `test_milling_arcs_stay_within_5_microns_of_the_true_circle`, 안드로이드 `millArc.test.ts` 추가. 밀링 골든 재추출. `test_real_shader_close_to_golden`은 동률 칸을 개수 비율(2%) 대신 공구 경계까지의 거리(1e-4 mm 안)로 본다(차이 칸은 모두 2.1e-5 mm 안).
- 확인: 안드로이드 457개 통과. 데스크톱은 파일 연결 1건(이전과 같음)과 `test_handoff_returns_false_when_no_instance_is_running` 1건 실패, 나머지 통과. `tools/ui_check7.mjs`는 PC가 배터리로 동작해 솔리드 대기 110초를 넘겼다. 대기를 230초로 늘리면 통과하고, v2.4.1도 같은 조건에서 시간이 같다(130초). **실제 휴대폰에서는 확인 전이다.** dist exe는 파일 버전만 확인했다.
- Installer/package status: **설치본·APK 생성 완료.**
  - `installer/NC_Tool_List_Setup_v3.0.2.exe` SHA-256 AC853F07167354A8ECADAD2A0CF44351E810230B57F7CBCEAE135A45A157E27D
  - `tool_list_android/out/SumPath_v2.4.2.apk` SHA-256 2F2971D148E0C3DE00EC63E56595D279AA8FB302F0B1E828AF85607FD4AD98CE

### 2026-12-26 (데스크톱 v3.0.1 / 안드로이드 v2.4.1)

- Version: 데스크톱 3.0.0 → 3.0.1, 안드로이드 2.4.0 → 2.4.1.
- Summary: 사용자 보고 — 안드로이드에서 재생 중 형상과 즉시 보기가 안 나옴, 데스크톱에 3/4·1/2·원통 보기 버튼이 없음.
  - 데스크톱: 선반 뷰어 위쪽에 [단면 3/4] 버튼(누를 때마다 3/4 → 1/2 → 원통, 안드로이드와 같다). 소재 창의 [보기]와 같은 값으로 저장된다.
  - 안드로이드: 초고정밀을 고르면 기본 엔진을 함께 돌려 재생·즉시 보기에 바로 보이고, 솔리드가 끝나면 바꾼다. STL은 솔리드가 끝난 뒤 저장한다.
  - 안드로이드: 날장이 없는(무제한) 공구의 턴밀 복셀 계산이 소재 전체를 훑던 것을 지나는 구간만 보게 했다. 결과는 칸 단위로 같고 O4812 7.3 → 2.0초(PC Node).
  - 안드로이드: 재생이 형상 계산을 기다린다(3초 상한 제거, 계산 스레드가 3초간 소식이 없을 때만 그냥 재생). 재생 중 즉시 보기를 누르면 재생을 멈춘다(전에는 다음 프레임에 취소됐다). 계산 오류를 화면에 알린다.
- Open source: 변경 없음.
- 확인: PC 브라우저 `tools/ui_check7.mjs` 통과(O4812 즉시 보기 2.5초, 솔리드 완료 43초). 안드로이드 445개 중 성능 시험 1건은 전체 실행에서만 실패(단독 통과). pytest는 파일 연결 1건(이전과 같음)과, 사용자 앱이 켜져 있어 `test_handoff_returns_false_when_no_instance_is_running` 1건 실패, 나머지 통과. **실제 휴대폰에서는 확인하지 못했다.** 같은 이유로 dist exe 기동 확인도 하지 않았다(파일 버전만 확인).
- Installer/package status: **설치본·APK 생성 완료.**
  - `installer/NC_Tool_List_Setup_v3.0.1.exe` SHA-256 61B015AADEB79BD6E482390AD31832545F0EFD04638993A72B64A3005F2868BA
  - `tool_list_android/out/SumPath_v2.4.1.apk` SHA-256 332237D3DD3E16FD38192FEAA482F17ACD163AB49C10DC0DCA2D05A74461E293

### 2026-12-26 (데스크톱 v3.0.0 / 안드로이드 v2.4.0)

- Version: 데스크톱 2.9.6 → 3.0.0, 안드로이드 2.3.4 → 2.4.0.
- Summary: **선반 초고정밀(솔리드) 시뮬레이션, 선반 원호·C축 분할 오차 0.005mm** (`WORK_PLAN_lathe_solid_pc.md` W0~W10 + 사용자 추가 요청).
  - 선반 소재 창 해상도에 `초고정밀 (솔리드 · 오차 0.005 mm)`를 추가했다. 선삭은 단면에서, 턴밀은 입체에서 바로 뺀다(`nc_lathe_mesh.py` / `src/sim/latheMeshStock.ts`). 기본 엔진은 그대로 있고 기본값도 바꾸지 않았다.
  - 솔리드일 때 STL 내보내기가 된다. 3/4·반 단면으로 보고 있어도 전체 형상이 저장된다(안드로이드는 그동안 잘린 채 저장됐다).
  - 선반 G02/G03 원호는 현 오차 0.05 → 0.005mm, 절삭 중 C축 회전은 5도 고정 간격 → 반경에 맞춘 간격(0.005mm)으로 나눈다. 급속 회전은 5도 그대로다. **밀링 경로는 바꾸지 않았다.** 그래서 선반 경로·격자 골든과 C축 시험 2개의 기대값이 바뀌었다.
  - 안드로이드는 솔리드 계산이 실패하면(메모리 부족 등) 이유를 알리고 기본 엔진으로 다시 계산한다.
- 한계: 턴밀 이동이 많으면 오래 걸린다(`TurnMill_Test.nc` 36,833선분 145초). G41/G42 인선 R 보정과 나사 나선 형상은 넣지 않았다.
- Open source: 새 라이브러리 없음(이미 쓰던 manifold3d / manifold-3d 4.0.0).
- 확인: 복셀 엔진(0.12~0.2mm)과 체적 차이 O2222 0.60%, O4811 0.15%, O4812 0.16%, O1699 0.09%, O4006 0.02%, 급속 경고 수 같음. 두 앱의 솔리드 골든 6개 체적 차이 0.01% 이내.
  pytest는 파일 연결 등록/해제 1건 실패(이전과 같음), 나머지 1,082개 통과. 안드로이드 443개 중 성능·시간 제한 2건이 전체 실행에서 실패했고 따로 돌리면 통과. 화면 확인 `tools/ui_check7.mjs` 통과. 휴대폰과 CAD 확인 전.
- 미해결: `save_edit` 시험의 간헐 비정상 종료(v2.9.6 항목)가 6묶음 동시 실행에서 1번 더 났다. 2묶음으로 다시 돌리면 통과한다.
- Installer/package status: **설치본·APK 생성 완료.**
  - `installer/NC_Tool_List_Setup_v3.0.0.exe` SHA-256 B0DA2E6319415BC32DA6852C955C7CEA8D22105F94794F176017525925553CC0 (dist exe 파일 버전 3.0.0.0, 실행 15초 유지 확인)
  - `tool_list_android/out/SumPath_v2.4.0.apk` SHA-256 A75F2AC7E8B3D805DB340C385F40FE4028C917052140A183AA4FAB7239F3D1CE (서명 인증서가 v2.3.4와 같음)

### 2026-12-24 (데스크톱 v2.9.6 / 안드로이드 v2.3.4)

- Version: 데스크톱 2.9.5 → 2.9.6, 안드로이드 2.3.3 → 2.3.4.
- Summary: **홀더·바이스·급속 충돌 검사와 홀더 사양 저장** (사용자 승인한 시안대로, `PLAN_sim_accuracy_and_collision.md` 2단계).
  - 소재를 적용하면 프로그램 전체를 백그라운드에서 검사해 홀더와 소재, 급속(G00)과 소재, 공구·홀더와 바이스가 닿는 줄을 목록으로 보이고, 재생을 그 줄에서 멈춘다. 여유 부족은 표시만 한다.
  - 홀더 이름(`BT40-SK16-120`, 120 = 기준면에서 홀더 끝까지)과 SO는 NC 주석에서 읽는다. 단 치수는 기본 2단, 1~6단으로 늘리고 줄이며 `holder_specs.json`에 저장해 계속 쓴다. 두 앱이 같은 파일을 내보내고 가져온다.
  - 치수가 없는 홀더는 "검사 안 함"으로 표시한다. 선반 척, 경사면·5축, 날 길이를 넘은 자루(생크)는 검사하지 않는다.
  - 검사 시간(119,999선분, 볼 D8, 바이스 포함): 데스크톱 4.3~6.5초, 안드로이드 코드(PC Node) 8.6~12.7초. 태블릿 실제 시간은 재지 않았다.
- Open source: 변경 없음.
- 확인: 충돌 골든 2개에서 두 앱의 줄 번호·종류가 같고 깊이 차이 0.001mm 이내(SOURCE_REV c46d997). 안드로이드 428 통과, 화면 확인 `tools/ui_check6.mjs` 통과. pytest는 파일 연결 등록/해제 1건 실패(이전과 같음), 나머지 통과. 사용자 동작 확인 전.
- 미해결: 시험 여러 묶음을 동시에 돌릴 때 `save_edit`의 저장 실패 메시지창에서 비정상 종료가 3번 났다(v2.9.5 때 1번). 다시 돌리면 통과하고, 저장 함수만 13,600번 반복했을 때는 오류가 없었다. PC 사양(당시 여유 메모리 약 2GB) 영향으로 추정하지만 원인은 확정하지 못했다. 시험은 한 번에 2묶음까지만 돌린다.
- Installer/package status: **설치본·APK 생성 완료.**
  - `installer/NC_Tool_List_Setup_v2.9.6.exe` SHA-256 D0A4C9748B4AD572C15DDB03EDE3AC97586C002BC6EB9A0422BFFF4F3D88ED42 (dist exe 파일 버전 2.9.6.0, 실행 15초 유지 확인)
  - `tool_list_android/out/SumPath_v2.3.4.apk` SHA-256 D6D5369164364E851B48015882469CF7A92079E694EF145E8C1F09605301EE54

### 2026-12-24 (데스크톱 v2.9.5 / 안드로이드 v2.3.3)

- Version: 데스크톱 2.9.4 → 2.9.5, 안드로이드 2.3.2 → 2.3.3.
- Summary: **R 값이 있는 공구(코너 R)의 절삭 계산 속도 개선** (사용자 요청 — v2.9.4에서 이 공구만 빨라지지 않았다).
  - 코너 R의 최저점 계산을 이분법 24회에서 끝점 검사 + 뉴턴법 3회로 바꿨다. 오차는 0.001mm 미만이고 덜 깎는 쪽으로만 난다.
  - 이미 더 깊게 깎인 칸은 거리 계산 전에 건너뛴다(모든 공구, 결과는 같다).
  - 데스크톱(100x100mm, 격자 0.2mm, 경로 같음, v2.9.4 → v2.9.5): 곡면 D10 R1 312 → 143ms, D10 R3 430 → 189ms, D50 R5 2287 → 670ms. 수평 D10 R1 51 → 16ms, D50 R5 788 → 173ms.
  - 안드로이드 코드(PC Node 측정, v2.3.1 → v2.3.3): 곡면 D10 R1 664 → 227ms, D50 R5 11999 → 1329ms.
- Open source: 변경 없음.
- 확인: 골든 `zmap3_ramp` 다시 추출(SOURCE_REV af4bd96). 안드로이드 404 통과. pytest는 파일 연결 등록/해제 1건 실패(이전과 같음), 단일 실행 시험 1건 실패(시험하는 PC에 앱이 떠 있었음), 나머지 통과.
  `test_edit_mode.py`가 한 번 `save_edit`에서 비정상 종료했고, 다시 돌리면 그 묶음 200건 모두 통과했다(원인 미확인). 사용자 동작 확인 전.
- Installer/package status: **설치본·APK 생성 완료.**
  - `installer/NC_Tool_List_Setup_v2.9.5.exe` SHA-256 954124697845040A635AE299FF8155CF1792F0B833DD30F2003F317B00B689BA (dist exe 파일 버전 2.9.5.0, 실행 14초 유지 확인)
  - `tool_list_android/out/SumPath_v2.3.3.apk` SHA-256 729A7377094C9DAE5F89EE8B3D24E3D319E4AD58B73760A9A2DD21542D0BBD73

### 2026-12-24 (데스크톱 v2.9.4 / 안드로이드 v2.3.2)

- Version: 데스크톱 2.9.3 → 2.9.4, 안드로이드 2.3.1 → 2.3.2.
- Summary: **기본(CPU) 엔진이 경사 이동을 실제보다 깊게 깎던 오차 수정** (`PLAN_sim_accuracy_and_collision.md` 1단계).
  - Z와 XY가 함께 변하는 이동을 조각으로 나눠 낮은 끝 Z로 깎던 방식을, 칸마다 최저점을 식으로 구하는 방식으로 바꿨다. 형상을 직접 만든 공구만 예전 방식을 쓴다.
  - 곡면 경로(D10, 격자 0.3125mm)에서 GPU 기준과의 평균 차이: 볼 -0.058 → 0.000mm, 코너 R1 -0.052 → 0.000mm, 평 -0.028 → 0.000mm.
  - 계산 시간(같은 경로, numba, 격자 0.2mm): 볼 361 → 128ms, 평 355 → 77ms, 코너 R1 384 → 317ms. 격자 0.3125mm의 코너 R1은 102 → 146ms로 늘었다.
  - 수평·수직 이동, GPU·초고정밀·3D 복셀·선반 엔진은 그대로다.
- Open source: 변경 없음.
- 확인: 경사·나선 골든 `zmap3_ramp` 추가(SOURCE_REV c4094e2). pytest 1022 통과, 2 건너뜀, 파일 연결 등록/해제 1건 실패(이전과 같은 실패). 안드로이드 404 통과. 사용자 동작 확인 전.
  - 시험 참고: `test_v241_pick_button.py`는 단독 실행하면 비정상 종료하고 다른 뷰어 시험 뒤에서는 통과한다. `test_ui_refresh.py`의 창 최대화 시험은 가끔 실패한다. 둘 다 v2.9.3에서도 같다.
- Installer/package status: **설치본·APK 생성 완료.**
  - `installer/NC_Tool_List_Setup_v2.9.4.exe` SHA-256 5F42619D3B9E309EE2EE87C300BA9729AFA14D8A3EFE3284442FE84A520AA07E (dist exe 파일 버전 2.9.4.0, 실행 14초 유지 확인)
  - `tool_list_android/out/SumPath_v2.3.2.apk` SHA-256 6A6EEA81D0F5DD00DE56B53F27C1E95BC99910DD64277BF7808EE96023232BF2

### 2026-12-23 (데스크톱 v2.9.3 / 안드로이드 v2.3.1 그대로)

- Version: 데스크톱 2.9.2 → 2.9.3. 안드로이드는 2.3.1 그대로(CATIA 입력은 데스크톱 전용이고 계산 로직은 바뀌지 않음).
- Summary: **[CATIA로 보내기] 입력 규칙을 CATIA 매크로 `02_ToolList_ToTable.CATScript`에 맞춤.**
  - 밀링은 T번호 = 행 위치. 없는 번호의 행과 아래쪽 이전 값은 지운다. 선반은 옵셋마다 행이 따로라 표 순서를 유지한다(매크로에 없는 규칙).
  - 드로잉마다 펼쳐 둔 시트에서 이름이 `Tool_list_table`인 테이블만 찾는다(창이 가려져 있어도 됨). CATIA에서 선택한 테이블은 보지 않는다.
  - 시작 행을 묻지 않고 1행부터 넣는다. 행이 모자라면 추가하지 않고 멈춘다.
  - REMARK에 직접 적은 글은 남긴다. 글자 열은 앞에 한 칸을 띄우고, 홀더 앞 T번호는 뗀다. 끝나면 드로잉 창으로 이동한다.
- Open source: 변경 없음.
- 확인: 가짜 드로잉 검사 통과. 사용자 확인(2026-12-23): v2.9.3 정상 동작 확인.
- Installer/package status: **설치본 생성 완료**(APK는 변경 없음). pytest 1021 통과, 2 건너뜀, 파일 연결 등록/해제 1건 실패(v2.9.2와 같은 실패).
  - `installer/NC_Tool_List_Setup_v2.9.3.exe` SHA-256 4022DF4C6090AA76F70C6FAA712215AA4AC96B405F0929C327880FA3B40E98A3 (dist exe 파일 버전 2.9.3.0, 실행 12초 유지 확인)

### 2026-12-23 (데스크톱 v2.9.2 / 안드로이드 v2.3.1 그대로)

- Version: 데스크톱 2.9.1 → 2.9.2. 안드로이드는 2.3.1 그대로(CATIA가 없는 데스크톱 전용 기능이고 계산 로직은 바뀌지 않음).
- Summary: **공구 리스트 줄에 [CATIA로 보내기] 버튼 추가.** 표를 머리글 없이 클립보드에 담고 `catia_table/catia_table_fill.ps1`을 새 창으로 실행해, 열려 있는 CATIA V5 드로잉의 테이블에 순서대로 넣는다.
  - 시작 행을 묻고, 바뀌는 값을 보여 준 뒤 Y를 받아야 쓴다. 넣은 뒤 다시 읽어 확인한다. 드로잉은 저장하지 않는다.
  - 자리가 좁으면 버튼은 아이콘만 보인다. 입력 창이 열려 있으면 또 열지 않는다. 도구는 설치본에 함께 들어간다(따로 쓰는 법은 `catia_table/README.md`).
- Open source: 변경 없음(Windows에 들어 있는 PowerShell 5.1 사용).
- 사용자 확인(2026-12-23): 버튼을 넣기 전의 단독 도구로 실제 CATIA에서 정상 입력. 이후 v2.9.2 앱도 정상 작동 확인. 행 자동 추가를 실제 CATIA에서 써 봤는지는 따로 확인받지 않음.
- Installer/package status: **설치본 생성 완료**(APK는 변경 없음). pytest 1021 통과, 2 건너뜀, 파일 연결 등록/해제 1건 실패(v2.9.1과 같은 실패).
  - `installer/NC_Tool_List_Setup_v2.9.2.exe` SHA-256 E291AAB8250F9D96E6A4310CA65CFB90B6448BF2959018E4AB0598000C2C8FF4 (dist exe 파일 버전 2.9.2.0, 실행 12초 유지 확인)

### 2026-12-22 (데스크톱 v2.9.1 / 안드로이드 v2.3.1)

- Version: 데스크톱 2.9.0 → 2.9.1, 안드로이드 2.3.0 → 2.3.1
- Summary: **챔퍼 엔드밀 표기 오류 수정.** `D1X90X6 CH.EM` = 끝날 Ø1, 90°, 지름 6. 전에는 첫 숫자(1)를 지름으로 읽어 주석 DC 6과 불일치 경고가 났고, TYPE이 비어 시뮬레이션이 평엔드밀이었다.
  - `D<끝날 지름>X<각도>X<지름>` + 챔퍼 키워드(CH.EM, CH.E/M, CHAMF…, C.MIL, 챔퍼)면 D = 마지막 숫자, TYPE = CHAMF MILL(저장해 둔 약어 목록에 없어도).
  - 시뮬레이션·공구 표시: 끝 평면 + 챔퍼(각도 반영). 챔퍼 프로파일에 기울기 매개변수를 더했다(CPU·GPU 셰이더·초고정밀 엔진). 선반 턴밀의 챔퍼밀도 끝 평면을 반영한다.
  - 약어 목록 기본값에 CH.EM, CH.E/M, CHAMF EM, CHAMF E/M 추가.
- Open source: 변경 없음.
- Installer/package status: **설치본·APK 모두 생성 완료.** 데스크톱 pytest 1015개 중 파일 연결 등록/해제 1건 실패(이번 변경을 빼도 같은 실패), npm test 401 통과.
  - `installer/NC_Tool_List_Setup_v2.9.1.exe` SHA-256 8729833FA12B07C4B8AF5EF4B05B5B87876D700C2109E540D3AE375930B21D6B (dist exe 파일 버전 2.9.1.0, 실행 12초 유지 확인)
  - `tool_list_android/out/SumPath_v2.3.1.apk` SHA-256 9527294A1F4FEE5F2D15EC67E3FC1B259313E79896A91754074585C7F23F5D8E (versionCode 231, 서명 인증서는 v2.3.0과 같음)
  - 빌드 참고: Android SDK를 `E:\dev\sdk\android`에 새로 설치했다(platform 36, build-tools 35.0.0). `build_release.bat`이 이 위치를 자동으로 찾는다. 서명 키·JDK 백업 복사본은 `E:\dev\sdk`(저장소 밖).
- 사용자 확인(2026-12-22): 데스크톱 v2.9.1과 안드로이드 v2.3.1 모두 정상 작동 확인.
- Git: **`master`와 GitHub 기본 브랜치 `agent/drag-drop-installer`에 반영 완료**(2026-12-22). `master`에 직접 커밋 → push → `git push origin master:agent/drag-drop-installer`(빨리감기). PR은 만들지 않았다. 커밋: `27fd1cc`(챔퍼 엔드밀 수정·버전), `74ab7ab`(Android 선반 챔퍼밀 지름·골든), `1053535`(APK 빌드 기록·`build_release.bat`), `56f38c8`(사용자 동작 확인). 그 사이에 설치본 빌드 기록 커밋 1건.
- 남은 사항:
  - `D6 CH.EM`처럼 끝날 지름이 없는 이름은 TYPE은 `CHAMF MILL`이지만, 주석에 `PL`이 없으면 형상은 평바닥이다.
  - 데스크톱 `test_register_and_unregister_file_associations_round_trip` 1건 실패(이번 변경 전에도 같음).
  - 골든 내보내기가 이 PC에 저장된 급속 속도(24000)를 읽는다(기존 골든은 7000). 이번에는 속도만 달라진 골든을 되돌렸다. 다음에 다시 뽑을 때도 확인이 필요하다.

### 2026-12-21 (데스크톱 v2.9.0 / 안드로이드 v2.3.0)

- Version: 데스크톱 2.8.2 → 2.9.0, 안드로이드 2.2.2 → 2.3.0
- Summary: **'초고정밀' 가공 시뮬레이션 엔진 추가**(해상도 목록 맨 아래 새 묶음 "초고정밀 엔진 · 솔리드", 저장 키 `mesh:ultra`, 목록 글자 "초고정밀 (솔리드 · 오차 0.005 mm)"). 기존 엔진(Z-map·복셀·GPU)의 계산 코드는 바꾸지 않고 따로 붙인 엔진이다(사용자 지시: 기존 시뮬레이션 로직은 손대지 않고 기능 하나 추가).
  - 방식: 격자(셀) 없이 **솔리드 불리언** — 공구 회전체를 현 오차 0.005mm 안의 볼록 다면체로 만들고, 직선 이동마다 정확한 스윕 입체(민코프스키 합: 앞면은 끝점, 뒷면은 시작점, 실루엣 모서리는 사각형)를 만들어 소재에서 뺀다. 결과 형상의 벽·모서리·스캘럽이 셀 크기와 상관없이 정확하다(상용 CAM 검증 프로그램 방식). 면마다 원본 ID로 '그 면을 만든 공구' 색을 칠하고, 화면 색에 빛 방향 밝기를 구워 곡면이 보이게 했다. 급속 절삭 경고·스냅샷 되감기·STL 내보내기(닫힌 솔리드) 지원. 3축은 Z-map처럼 생크까지, 경사면/5축은 복셀처럼 날장(FL)까지 깎는다. 확대 고정밀은 쓰지 않는다(셀이 없음).
  - 속도: 소재를 XY 타일(긴 변 16등분)로 나누고 타일마다 스윕 256개씩 모아 한 번에 뺀다(데스크톱은 타일을 스레드로 나눠 계산). 이동 1개당 데스크톱 약 8~10ms(이 PC) — 이동 수만 개 프로그램은 수 분 걸린다. 안드로이드(WebAssembly)는 더 느리다.
  - 코드: 데스크톱 `nc_sim_mesh.py`(MeshStock), `nc_viewer_widget.py`는 연결만(해상도 키·소재 생성 분기·정보 줄·작업에 공구 축 전달). 안드로이드 `src/sim/meshStock.ts`, `simEngine`(라이브러리를 처음 고를 때 계산 스레드가 불러옴, 못 부르면 기본 엔진), `resolutionKeys`·`stockDialog`·`simLayer`.
  - 시험: 데스크톱 `tests/test_nc_sim_mesh.py`(홈 부피 해석해 대비 0.1% 이내, 스윕 = 볼록 껍질, 조각 선분 = 한 선분, 스냅샷·급속 경고, 타일 경계면 숨김, STL 닫힘, 뷰어 연결), 기존 `test_dialog_resolution_combo...` 기대값에 새 묶음 추가. 안드로이드 골든 `tests/golden/mesh/*__mesh.json`(데스크톱이 만든 부피·공구 색별 표면적·급속 경고) ↔ `tests/meshStock.test.ts` 일치(부피 1e-6 이내), 실제 브라우저 계산 스레드 확인 `node tools/mesh_check.mjs`.
- Open source: **Manifold 4.0.0 (Apache-2.0) 추가** — 데스크톱 `manifold3d`(Python), 안드로이드 `manifold-3d`(WebAssembly). 오픈소스 고지(`third_party_notices.COMPONENTS`, 안드로이드 `collect_licenses.mjs`·About 요약)에 추가, PyInstaller hiddenimports에 `nc_sim_mesh`, `manifold3d`. 빌드 PC 가상환경에 `manifold3d` 설치 필요(`pip install manifold3d==4.0.0`).
- Installer/package status: **설치본·APK 모두 생성 완료**. pytest 1011 통과, npm test 399 통과.
  - `installer/NC_Tool_List_Setup_v2.9.0.exe` SHA-256 A198ADF873D426C403D39DDFD7BA41CE6C72B8F20B59367F5A59C731A245239F (dist exe 파일 버전 2.9.0.0, 실행 12초 유지 확인)
  - `tool_list_android/out/SumPath_v2.3.0.apk` SHA-256 D46AC01A181F5885BCEA671FA5B4A36650DAEF97DEA9A3F757517FAB1E87C034
  - 빌드 참고: 가상환경을 E:\dev로 옮긴 뒤 `pyinstaller.exe` 실행 파일이 옛 경로를 가리켜 실패한다 → `python -m PyInstaller --noconfirm --clean NC_Tool_List.spec`로 빌드. APK는 `JAVA_HOME=E:\dev\jdk-21`(시스템 JAVA_HOME이 JDK 25라 Gradle이 실패).
- Git: **`master`와 GitHub 기본(메인) 브랜치 `agent/drag-drop-installer`에 병합 완료**(2026-12-21) — 커밋 `69006e8`(v2.9.0 / 안드로이드 v2.3.0 초고정밀 엔진) + `cca5831`(골든 SOURCE_REV 갱신). `master`에 커밋 → push → `git push origin master:agent/drag-drop-installer`(빨리감기)로 맞췄다. 메인과 차이가 없어 별도 PR은 만들지 않았다. 로컬의 `FANUC VC/` 폴더(컨트롤러 설정·장비 파일)는 사용자 지시로 커밋하지 않는다.

### 2026-11-22 (데스크톱 v2.8.2 / 안드로이드 v2.2.2)

- Version: 데스크톱 2.8.1 → 2.8.2, 안드로이드 2.2.1 → 2.2.2
- Summary: **'최고' 해상도 추가**(고해상도 엔진 · GPU 묶음의 마지막 항목, 저장 키 `gpu:max`, 목록 글자 "최고 (CAM 수준 · 목표 0.01 mm)"). 상용 CAM 검증 프로그램이 쓰는 0.01mm급 셀을 목표로, 소재 크기에 맞춰 긴 변 칸 수를 자동으로 키운다: `칸 수 = clamp(소재 긴 변 / 0.01 + 1, 2048, 상한)`. 데스크톱 상한 8192칸(그래픽 텍스처 한계 `GL_MAX_TEXTURE_SIZE`도 넘지 않음 — 프로브가 기록, 모르면 4096), 안드로이드 상한 4096칸(휴대폰 그래픽 메모리, 원본과 다른 점). 소재가 82mm(안드로이드 41mm)보다 크면 상한 때문에 셀이 0.01mm보다 굵어지므로, 그때는 [보는 영역 정밀 계산]으로 보는 곳만 0.002mm까지 내릴 수 있다. 데스크톱 `nc_sim_gpu.max_quality_cells/max_quality_cap`, 안드로이드 `gpuCells.maxQualityCells`·`resolutionKeys`(`{ gpu: null, max: true }`). 계산이 오래 걸린다(Intel Iris Plus 8192칸 · 2000선분 약 24초) — 외장 GPU에서 측정 예정.
  - 시험: 데스크톱 `test_max_quality_key_targets_a_cam_grade_cell_and_stays_within_the_gpu_limit`, 안드로이드 `resolutionKeys.test.ts`(최고 항목), 앱 확인 `node tools/gpu_app_check.mjs <폴더> <nc> gpu:max`(4096칸 적용).
- Installer/package status: **설치본·APK 모두 생성 완료**. pytest 1001 통과, npm test 392 통과(perf·zmapGpuRef는 부하 때 시간 초과가 날 수 있어 단독 실행으로 확인).
  - `installer/NC_Tool_List_Setup_v2.8.2.exe` SHA-256 4D5FD51DF1CBE2B9F124274DDF2A94F3A033ED1BD116215D5602594CBFDD3163 (dist exe 파일 버전 2.8.2.0, 실행 10초 유지 확인)
  - `tool_list_android/out/SumPath_v2.2.2.apk` SHA-256 F48165B44C3F72764E840394DF3F8AF7E2794DCE843EC3C78BB857B3CD01619A

### 2026-11-22 (데스크톱 v2.8.1 / 안드로이드 v2.2.1)

- Version: 데스크톱 2.8.0 → 2.8.1, 안드로이드 2.2.0 → 2.2.1
- Summary: **GPU Z-map 마무리(G5~G8)** — `PLAN_gpu_sim_and_licensing.md`.
  - G5 골든: `export_zmap.py`가 GPU 기준 구현(`ZMapGpuRef`) 결과를 `zmap3_plain__gpuref.*`로 내보낸다. 데스크톱 `tests/test_nc_sim_gpu_golden.py`(Python 기준 구현 = 골든, 실제 ModernGL 셰이더 ≈ 골든), 안드로이드 `tests/zmap.test.ts`(TS 기준 구현 = 골든). 칸 중심이 공구 반지름 위에 정확히 놓인 칸은 float32 셰이더와 float64 기준이 깎음/안 깎음으로 갈릴 수 있어(이 경로에서 가장자리 칸의 1.9%) 시험이 가장자리 칸의 2%까지 허용한다.
  - G6 성능 측정 도구: `tests/bench_nc_sim_gpu.py [선분수] [칸수] [걸음mm]`. 개발 PC(Intel Iris Plus 내장) 13k 선분(걸음 1mm): 2048칸 1.02초, 4096칸 2.52초(긴 무작위 선분 13k는 4.7초 / 16.5초). **GTX 1060(작업 현장 PC)과 휴대폰 측정은 아직 — 그 PC에서 같은 스크립트를 돌려 기록할 것.**
  - G7 정보 표시: 소재 창 상태 줄에 엔진(CPU/GPU/복셀)·셀 크기·칸 수를 보인다(데스크톱 `sim_engine_info_text`, 안드로이드는 같은 내용으로 셀 크기 표기를 보강). 해상도 목록의 엔진별 묶음·안전 모드 CPU 복귀·저장/복원은 이미 있던 것을 시험으로 확인.
  - G8 확대 고정밀(Quality Zoom): 소재 창의 [보는 영역 정밀 계산]이 지금 화면에 보이는 영역만 소재로 잘라 더 작은 셀로 다시 계산한다. GPU가 되면 긴 변 4096칸(셀 최소 0.002mm — 일반 GPU 엔진의 0.01mm 바닥을 넘는다), 안 되면 기본 엔진 1200칸. [전체로 되돌리기]로 원래 소재·해상도 복귀. Z-map 엔진 전용(경사면·5축·선반은 거절). 안드로이드: `src/sim/zoomRegion.ts`, `simLayer.setZoom`, 소재 창 버튼.
  - G9(G68.2 면별 소재 경계 정리)는 사용자 확인이 필요한 항목이라 구현하지 않았다.
- 시험: 데스크톱 pytest 전체(1000개 통과 — 선반 소재 창이 공유하는 상태 줄 갱신에 확대 버튼이 없어 4개가 실패하던 것을 고침), 안드로이드 npm test 391 통과(새 `zoomRegion.test.ts`), 실제 GPU `node tools/gpu_check.mjs --software` 일치, 앱 확대 확인 `node tools/gpu_zoom_check.mjs`(셀 0.2mm → 0.024mm, 되돌리기 확인).
- Installer/package status: **설치본·APK 모두 생성 완료**.
  - `installer/NC_Tool_List_Setup_v2.8.1.exe` SHA-256 64394B6B052963A05BBF46B20DE27CE98111E8531AD93A64E823DB1237F1337C (dist exe 파일 버전 2.8.1.0, 실행 10초 유지 확인, `_internal/sim_shaders` 동봉).
  - `tool_list_android/out/SumPath_v2.2.1.apk` SHA-256 AEC0B726F891376D4CE49A2E5BA508EAE83047C90663F38D547058C3286F98D2
  - 남은 확인: 작업 현장 PC(GTX 1060)에서 GPU 성능(G6)·확대 고정밀 실제 동작, 실제 휴대폰에서 확대 고정밀.

### 2026-11-22 (데스크톱 v2.8.0 그대로 / 안드로이드 v2.2.0)

- Version: 안드로이드 2.1.2 → 2.2.0 (데스크톱은 올리지 않음 — 데스크톱 로직 변경 없음, `sim_shaders/height.frag` 추가만 있고 PC는 쓰지 않는다)
- Summary: **고해상도 엔진 · GPU 도입(안드로이드)** — `PLAN_gpu_sim_and_licensing.md` G4. 소재 창의 "고해상도 엔진 · GPU"(자동 · 2048 · 4096 칸)가 이 기기가 WebGL2 하드웨어 그래픽을 쓸 수 있을 때 열린다(못 쓰면 흐리게 두고 이유를 툴팁으로). 데스크톱과 같은 셰이더 원본(`sim_shaders/`)을 three.js로 돌려 칸 단위 음영·공정 색·옆면이 있는 소재 표시를 600칸 제한 없이 그린다. GPU 실패 시 기본 엔진(CPU)으로 자동 복귀하고 이유를 소재 창에 보인다.
  - 원본과 다른 점(안드로이드 CLAUDE.md 4절 6번에 따라 기록): 자동 2048 칸(원본 4096)·8192 없음 — 휴대폰 그래픽 메모리. 화면 표시 격자 상한 2048(원본 4096). 안드로이드는 소재가 있는 동안 GPU 문맥을 계속 쥔다.
  - 결과 차이(의도, 원본과 같음): 수평·수직 이동은 CPU 엔진과 1e-3mm 이내로 같다. 경사 이동은 GPU가 연속 선분이라 더 정확하다.
  - 엔진 연결 버그 하나를 시험이 잡아 고침: GPU 급속 질의를 기다리는 동안 들어온 목표 변경이 무시되던 문제(기다린 뒤 목표가 바뀌었으면 이어서 깎는다).
- 시험: 안드로이드 npm test 385 통과(새 `zmapGpu.test.ts` 10개 포함). 실제 GPU 대조: `node tools/gpu_check.mjs` — Intel Iris Plus(D3D11)·SwiftShader 모두 기준 구현과 일치. 앱 전체(파일 열기 → Viewer → 소재 → GPU → 적용 → 재생 끝)는 `node tools/gpu_app_check.mjs`로 Edge에서 확인했다. 데스크톱 pytest 48(GPU 셰이더·기준·표시) 통과.
- 측정(Intel Iris Plus 내장, 개발 PC, 브라우저): 13k 선분(길이 25mm) · 2048칸 약 2.9초 · 4096칸 약 10초(읽기 포함). 휴대폰·외장 GPU 측정은 G6.
- Installer/package status: **APK 생성 완료, 데스크톱 설치본은 새로 만들지 않음**(v2.8.0 설치본 그대로). `tool_list_android\out\SumPath_v2.2.0.apk`
  - APK SHA-256: 8E6054171AD02BEDD5FE4FFC4B878D70C201995A8F62CB7BB7282A23ADDD6C8C
  - 남은 확인: 실제 휴대폰(Adreno·Mali)에서 GPU 묶음이 열리는지, 적용·재생·STL이 되는지, 성능(G6). 이 PC에서는 휴대폰을 쓰지 못해 Edge(WebGL2)에서만 확인했다.

### 2026-11-22 (v2.8.0 / 안드로이드 v2.1.2 그대로)

- Version: 2.7.1 → 2.8.0 (안드로이드는 올리지 않음 — APK는 안드로이드 GPU 엔진 G4 단계에서 빌드)
- Summary: **고해상도 엔진 · GPU 도입(PC)** — `PLAN_gpu_sim_and_licensing.md` G1~G3. 소재 해상도 목록의 "고해상도 엔진 · GPU" 묶음(자동 · 2048 · 4096 · 8192 칸)이 이 PC가 쓸 수 있으면(OpenGL 3.3 이상 하드웨어 그래픽, 그래픽 안전 모드 아님) 열린다. 못 쓰면 흐리게 두고 이유를 툴팁으로 보인다. 골라서 [적용]하면 그래픽카드가 소재를 깎고(`nc_sim_gpu.GpuZMapStock`, 셰이더 `sim_shaders/cut.*`) 셰이더가 높이 텍스처를 직접 그린다(`nc_sim_surface.py`, `sim_shaders/surface.*`: 칸 단위 법선 음영·공정 색·깎인 깊이·단색·옆면, 메쉬 600칸 표시 제한 없음). 급속(G00) 소재 침범 경고·되감기·공정 스냅샷·취소는 기존과 같다. GPU를 못 쓰거나 GPU가 모르는 공구 형상이면 CPU 엔진으로, 화면 표시를 못 만들면 기존 메쉬 표시로 자동으로 돌아간다. 5축·경사면(복셀) 소재는 CPU 복셀 엔진 그대로다.
  - 결과 차이(의도): 수평·수직 이동은 CPU 엔진과 1e-3mm 이내로 같다. 경사 이동은 GPU가 연속 선분이라 CPU 엔진(경사를 조각으로 쪼개 낮은 끝 Z를 씀)보다 최대 격자 간격 × 0.25 만큼 덜 깊게 깎아 더 정확하다.
  - `ZMapStock.clone()`이 하위 클래스를 유지하도록 고침.
  - 안드로이드(버전·APK 그대로 2.1.2): **사용자에게 보이는 변경 없음.** GPU 엔진의 기준 구현(`src/sim/zmapGpuRef.ts`, `toolShape.profileParams`)만 들어갔고, 해상도 목록의 GPU 묶음은 안드로이드에서 계속 "준비 중"이다(안드로이드 GPU 엔진 = 계획 G4, 별도 단계). 휴대폰은 4096 칸까지.
- Open source: **ModernGL 5.13.0(MIT)·glcontext 3.1.0(MIT) 추가** — `third_party_notices.COMPONENTS`, 고지문(라이선스 원문 동봉), 시험, `NC_Tool_List.spec`(숨은 import·`sim_shaders/` 동봉). 안드로이드는 새 라이브러리 없음.
- 시험: 데스크톱 pytest 995 통과(GPU 셰이더·소재·표시·뷰어 연결 시험 포함, GPU 문맥이 없는 환경에서는 건너뜀) · 안드로이드 npm test 통과.
- 측정(Intel Iris Plus 내장, 개발 PC): 13k 무작위 선분 · 4096칸 약 5초 · 2048칸 약 3초. 1초 목표는 외장 GPU(현장 GTX 1060)에서 G6로 확인한다.
- Installer/package status: **설치본 생성 완료, APK는 만들지 않음**(안드로이드 GPU 엔진 G4 단계에서 빌드). `installer\NC_Tool_List_Setup_v2.8.0.exe`(dist exe 파일 버전 2.8.0.0, 실행 10초 확인, `_internal\sim_shaders`·`moderngl`·`glcontext\wgl.pyd`·ModernGL 고지문 동봉 확인).
  - Setup EXE SHA-256: AD62D6DBE3E3A66206B823E3796D793794536C15B08B615556683F42097D3AB2
  - 남은 확인: 외장 GPU가 있는 PC(현장 GTX 1060)에서 설치본으로 소재 창의 GPU 묶음이 열리는지, 적용·재생이 되는지, 성능(G6). 설치본(동결 빌드)에서 GPU 동작은 이 PC에서 직접 확인하지 못했다.

### 2026-11-21 (v2.7.1 / 안드로이드 v2.1.2)

- Version: 2.7.0 → 2.7.1 (안드로이드 2.1.1 → 2.1.2)
- Summary: **소재 해상도 목록을 엔진별 두 묶음으로**(시안 승인 2026-11-21, `PLAN_gpu_sim_and_licensing.md` G7 준비). 묶음 안에서 항목을 고르면 엔진도 같이 정해진다. **기본 엔진 · CPU** = 지금 쓰는 자동 · 0.05 · 0.1 · 0.2 · 0.5 · 1.0 mm(저장 키 그대로라 예전 저장값이 그대로 읽힌다). **고해상도 엔진 · GPU** = 소재 긴 변의 칸 수(자동 · 2048 · 4096 · 8192, 안드로이드는 휴대폰 메모리 때문에 4096까지). 고해상도 엔진(G 단계)은 아직 없어서 이 묶음은 "준비 중"으로 흐리게 두고 고를 수 없다 — 저장 키(`gpu:auto`, `gpu:4096` …)·불러올 때 바로잡기(쓸 수 없는 엔진이면 '자동')·품질 칸(기본 엔진에서만 켬)까지 넣어 두었다. 엔진을 넣을 때 `nc_viewer_widget.GPU_ENGINE_AVAILABLE`(안드로이드 `sim/resolutionKeys.ts`)만 바꾸면 열린다. 선반 소재 창은 그대로. **그래픽카드 자동 선택**: 값이 없는 PC에서 앱이 처음 한 번 Windows 그래픽 설정에 "고성능"(`GpuPreference=2`)을 직접 쓴다(`ensure_gpu_preference`) — 외장이 있으면 외장, 내장뿐이면 내장이 선택된다. 설치 프로그램이 안 닿는 포터블 ZIP·다른 관리자 계정 설치용이다. 이미 값이 있거나(설치 프로그램·사용자 선택), 뷰어 안전 모드이거나, 한 번 적용한 뒤에는 건드리지 않는다. Windows는 프로세스 시작 때 값을 읽으므로 **처음 쓴 실행이 아니라 다음 실행부터** 적용된다.
- Open source: 변경 없음.
- Installer/package status: **생성 완료**(데스크톱 pytest 942 통과 · 안드로이드 npm test 360 통과). `installer\NC_Tool_List_Setup_v2.7.1.exe`(dist exe 파일 버전 2.7.1.0, 실행 10초 확인, `_internal\licenses\THIRD_PARTY_NOTICES.txt` 동봉 확인) + 안드로이드 `tool_list_android\out\SumPath_v2.1.2.apk`.
  - Setup EXE SHA-256: 66932C93628444A7D3E4E71B9AF141DE02C3A8C0236D1B560827AEE56DA7AD7F
  - APK SHA-256: 9060D5DC1BA341047160474BF84CC413E6C22B102FF9228991A257694849BECE
  - 빌드 메모: 셸에 `NoDefaultCurrentDirectoryInExePath=1`이 있으면 `build_release.bat`의 `gradlew.bat`을 못 찾는다(Claude Code 셸) — 그 변수를 지우고 실행한다.
  - 남은 확인: 외장 그래픽이 있는 PC에서 포터블로 두 번 실행해 두 번째 실행부터 외장을 쓰는지.

### 2026-11-21 (v2.7.0 / 안드로이드 v2.1.1)

- Version: 2.6.9 → 2.7.0 (안드로이드 2.1.0 → 2.1.1)
- Summary: **오픈소스 라이선스 고지**(상업 배포 준비, `PLAN_gpu_sim_and_licensing.md` L1). 데스크톱: `third_party_notices.py`가 사용 오픈소스 목록(COMPONENTS)을 한 곳에서 관리하고, PyInstaller 빌드 때 빌드 venv에 설치된 패키지의 LICENSE/COPYING/NOTICE 원문과 의존 패키지(PyQt5_sip, pillow 등)까지 모아 `_internal\licenses\THIRD_PARTY_NOTICES.txt`로 동봉한다(`NC_Tool_List.spec`). About 본문의 오픈소스 목록에 라이선스를 함께 표시하고 `오픈소스 라이선스 고지...` 버튼(전체 보기·전체 복사)을 추가했다. 안드로이드: `tools/collect_licenses.mjs`(`npm run licenses`, `npm run build`가 먼저 실행)가 package-lock의 배포용 패키지 69개 원문 + Noto Sans KR(OFL-1.1) + AndroidX(Apache-2.0)를 `public/THIRD_PARTY_NOTICES.txt`로 만들고, About에 `오픈소스 라이선스` 버튼을 추가했다. 함께 GPU 소재 시뮬레이션·PySide6 전환 작업 플랜(`PLAN_gpu_sim_and_licensing.md`)을 추가했다. **주의: PyQt5는 GPL-3.0 또는 Riverbank 상용 라이선스다 — 상용 라이선스가 없으면 L2(PySide6 전환)가 필요하다.**
- Open source: 변경 없음(고지만 추가). 고지 대상 — Python, PyQt5, Qt 5, pyqtgraph, NumPy, Numba, llvmlite, PyOpenGL, ReportLab, PyInstaller, Inno Setup / 안드로이드 Capacitor, three.js, CodeMirror, pdfmake, Noto Sans KR, AndroidX.
- Installer/package status: **미생성**(코드·테스트만 완료. 설치본·APK는 빌드 PC에서 만든다). 빌드 후 `_internal\licenses\THIRD_PARTY_NOTICES.txt`가 있는지 확인한다.

### 2026-11-21 (v2.6.9 / 안드로이드 v2.0.9)

- Version: 2.6.8 → 2.6.9 (안드로이드 2.0.8 → 2.0.9)
- Summary: 사용자 시안 승인. **① unslop을 작업 규칙으로**: `CLAUDE.md`(두 파일) 5절 "화면(UI) 작업 규칙" + 메모리 `ui-unslop-rule`. **② 표 복사 · PDF 출력 버튼 위계**: 화면당 채운 버튼은 하나 — PDF 출력만 글자색 계열로 채우고(`primary_button` 토큰), 표 복사는 테두리(`border_strong`), 삭제·수정·행 추가·이름 경우의 수는 투명 버튼. 두 버튼만 1.3배였던 글꼴·패딩을 없애고 높이를 맞췄다. 편집 묶음 | 구분선 | 머리글 포함 · 표 복사 · PDF 출력 순서. 안드로이드도 같은 위계(터치 대상은 최소 높이 40px로 데스크톱과 다름). **③ 공구명 D ↔ 주석 DC 불일치 점검**: 공구명의 지름(`D10 F.EM`)과 주석 `DC`가 다르면 D 칸 붉은색 + 툴팁 `공구명 D6 / 주석 DC 8` + 개수 줄 `D값 불일치 N` + PDF 붉은 글자(`d_alert_text`, 행 `D_ALERT`; [수정]으로 D를 고치면 공구명 D와 표 D를 다시 비교). 점검 대상은 공구명 앞에 D가 붙은 모든 공구(드릴·엔드밀·커터·리머·TAP 포함). 이름 변환표에 `TAP → TAP` 추가(저장된 이름표 파일이 있으면 그 파일이 우선). **④ 재생 시작 때도 회전을 같은 속도로**: 재생 중 처음 나타나는 A·B·C 회전도 장비 원점(A0 B0 C0)에서 같은 속도(기본 30°/초)로 돌고 다 돈 뒤에 재생이 이어진다(`_table_sync`, `table_rotation_changes_at`). 방향키·클릭·되감기는 그대로 바로 맞춘다. 안드로이드도 같은 로직. 골든은 `02d60fc`로 다시 뽑았다.
- Open source: 변경 없음.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.6.9.exe`(dist exe 파일 버전 2.6.9.0, 실행 10초 확인) + 안드로이드 `tool_list_android\out\SumPath_v2.0.9.apk`.
  - Setup EXE SHA-256: 97C665E63D83F049F2635CD2B4681B1D57174EF6DFBE949DF10AA83B0148C173
  - APK SHA-256: 303B7E6AB3B7F0E2927D74B9AEE35B769C863286A59FECFD8C996492FC229A1F
- 후속(안드로이드 전용): 안드로이드 v2.1.0에서 재생 정보 판 접기 · 프로그램 창 접기 · 회전 중 줄 수정을 넣었다. 데스크톱 변경 없음(v2.6.9 그대로).

### 2026-11-21 (v2.6.8 / 안드로이드 v2.0.8)

- Version: 2.6.7 → 2.6.8 (안드로이드 2.0.7 → 2.0.8)
- Summary: UI 정리(unslop, 사용자 시안 승인). **① 데스크톱 다크·라이트 테마를 안드로이드와 같은 흑연 계열로**(`THEMES`: 남색 슬레이트 `#1b1f27`/`#242a35`/`#3a4250` → `#121315`/`#1a1b1e`/`#2b2d31`, 활성 모드 탭은 파랑 채움 대신 회색 한 단계, 강조색 `#3a78c2` 통일, 라이트는 `#eef0f2` 계열). 3D 뷰어 오버레이·재생 바·메뉴의 하드코딩 색도 같은 값으로 맞췄다. **② 보더 투명도 3단계**: 구분선 .10 / 컨트롤 .18 / 활성·호버 .32(안드로이드 `--v-line-soft/--v-line/--v-line-strong`, 데스크톱 알파 26/46/82). **③ `⚠` 글자 기호 제거**(상태 줄·선반 소재 창·저장 실패 알림은 문구로 전달, 내경 오류는 오류색). NC 코드 색과 3D 캔버스는 그대로. 안드로이드에는 `⚠`가 없어 ①~②만 해당.
- Open source: 변경 없음.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.6.8.exe`(dist exe 파일 버전 2.6.8.0, 실행 10초 확인) + 안드로이드 `tool_list_android\out\SumPath_v2.0.8.apk`. v2.6.7/v2.0.7은 설치본·APK 없이 v2.6.8/v2.0.8에 합쳐 빌드했다.
  - Setup EXE SHA-256: 8838A1A00C62EFC61835C9471BB76BE784D0EB6E36EFE776756ABC3F705E80CE
  - APK SHA-256: B37BA5C0935EB29FDFFA016E4DB949592D0A96B5D24E8D26B9DA1E2BD4C96D3C

### 2026-11-21 (v2.6.7 / 안드로이드 v2.0.7)

- Version: 2.6.6 → 2.6.7 (안드로이드 2.0.6 → 2.0.7)
- Summary: 회전축(A·B·C) 인덱스 회전 개선(사용자 시안 승인). 예전에는 지수 곡선으로 목표에 다가가 끝부분이 몹시 느렸고(C 180°에 약 3분), 회전과 재생이 따로 돌아 회전이 덜 끝난 채 절삭이 진행됐다. **① 회전축 속도**: A·B·C를 한 번에 제어하는 °/초 값(기본 30, 5~180, 5 단위)을 설정 창 슬라이더와 옵션 창 − + 에 추가했다(`ROTARY_SPEED_*`, `set_rotary_speed`). 일정 속도로 돌고, 여러 축은 가장 큰 회전량 기준으로 **동시에 끝난다**. 재생 배속과 상관없다. **② G43.4 동시 5축 절삭 이동은 예전처럼** 재생(이송 · 배속)을 그대로 따른다(`seq_table_follow`). **③ 회전이 끝날 때까지 재생은 다음 줄로 넘어가지 않는다**(`table_anim_active`, 재생 틱은 회전 인덱스 줄 `table_rotation_changes_at`에서 한 번 멈춘다). 정지·일시정지하면 바로 목표 각도로 맞춘다. 도는 동안 왼쪽 위에 `회전 중… C 45.0° → 180.0°`를 보인다. 안드로이드: 같은 규칙(`rotarySpeed`, `tableAnimating`).
- Open source: 변경 없음.
- Installer/package status: **미생성**(코드·테스트만 완료. 설치본·APK는 빌드 PC에서 만든다).

### 2026-11-21 (latest, v2.6.6 / 안드로이드 v2.0.6)

- Version: 2.6.5 → 2.6.6 (안드로이드 2.0.5 → 2.0.6)
- Summary: 시뮬레이션 창 공정 이동·소재 설정 흐름(사용자 시안 승인). **① 재생 바 [이전 공구]/[다음 공구]**는 공구 교체(M6) 줄이 아니라 그 공정의 **첫 N 시퀀스 줄**로 이동한다(`nc_process_marker.py`: 교체 줄에서 위로 올라가며 앞 공정의 마지막 G0~G3 이동 줄 또는 N 뒤 M00/M01/M30에서 멈추고 가장 위 N 줄 선택, N이 없으면 교체 줄). 시작 N 줄에서 [다음 공구]는 다음 공정, 공정 중간의 [이전 공구]는 그 공정 시작 줄. 재생 바 지금 공구 칸에 공정 머리말 주석 **2줄**을 함께 표시한다(N 줄 위치부터 그 공정 공구·주석). 프로그램 패널의 검색 버튼은 그대로. **② 소재 [적용]**은 "가공 시뮬레이션을 하시겠습니까?"를 묻지 않고 바로 켜며, PG 매칭과 실시간 형상을 자동으로 켠다(`viewer.stock_applied` → `App._on_stock_applied`). **③ [가공형상 즉시 보기]**는 작업자가 직접 켜는 선택이며 소재를 적용할 때와 프로그램 시작 때 늘 꺼짐이다. 안드로이드: 같은 규칙(`core/processMarker.ts`), 소재 대화상자의 '가공 형상 표시' 체크는 숨김.
- Open source: 변경 없음.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.6.6.exe`(dist exe 파일 버전 2.6.6.0, 실행 10초 확인) + 안드로이드 `tool_list_android\out\SumPath_v2.0.6.apk`.
  - Setup EXE SHA-256: F9B6B2D9A7C0E4D3383937B61C3E0A0C4E49F96C510C32D9F80959626E7F2F6E
  - APK SHA-256: D967FC6BCFB56AE4D405E7D1ABDF60B9728CDD1F2B45FEFF3B71F1D54F9E95C8
- Verification: 데스크톱 pytest 전체 통과(새 `tests/test_v266_process_marker.py`, 소재 적용 테스트 갱신), 안드로이드 `npm test` 344 통과(새 `tests/processMarker.test.ts`), `tsc --noEmit` 통과. 골든은 로직 변경이 없어 재생성하지 않음.

### 2026-11-20 (v2.6.5 / 안드로이드 v2.0.5)

- Version: 2.6.4 → 2.6.5 (안드로이드 2.0.4 → 2.0.5)
- Summary: VERICUT Fanuc 제어(`FANUC VC/`, 저장소에 넣지 않음)와 비교 검토 뒤 사용자 승인 반영. **① 고정 사이클 해제**: 사이클 중 G00~G03이 나오면 사이클을 끝낸다(경로·모달 정보 G80). **② G28/G30 뒤 길이 보정 G49**(모달 정보만). **③ G30**: G28과 같은 원점 복귀로 본다(장비별 2번째 원점 없음). **④ G91 증분(밀링)**: G90까지 모달, X/Y/Z 이동과 A/B/C 표시를 이전 값에 더한다. G28/G30 줄의 회전축 표시는 0. 선반은 그대로. **⑤ 실제 장비 4대**(VERICUT .mch 행정·회전 범위, 피벗은 넣지 않음): 5축 A→C 화천 M2/M4, 5축 B→C 화천 D2, 3축 화천 VESTA-2000. **⑥ 급속 속도**: 장비 스펙에 '급속 속도' 칸, 모든 장비 24000mm/min(기본값도 7000 → 24000), 가공시간 G00 구간에 쓴다. 이전에 저장한 장비 스펙에는 새 칸이 기본값으로 채워진다. **⑦ 회전 속도 고정**: A·B·C 회전(인덱스)은 재생 배속과 상관없이 10x 빠르기로 고정(`TABLE_ANIM_FIXED_RATE`), 동시 5축(G43.4 중 회전축이 든 G01~G03)은 재생(이송·배속)을 그대로 따른다. **⑧ 장비 패널(시안 제안 2)**: 목록 표시 '화천 D2 · 5축 B→C'(저장 이름은 그대로), 스펙 칸 오른쪽 단위(mm · ° · mm/min · rpm), 패널 폭 320px, 버튼 '스펙 저장'. **⑨ 테스트 설정 분리**: `tests/conftest.py`가 QSettings를 임시 ini로 돌린다(이전에는 테스트가 실제 레지스트리 설정에 썼다).
- Open source: 변경 없음.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.6.5.exe`(dist exe 파일 버전 2.6.5.0, 실행 10초 확인) + 안드로이드 `tool_list_android\out\SumPath_v2.0.5.apk`.
  - Setup EXE SHA-256: 772361636DB8EFA9348C896D1823D022B759E40AC0676882ED13DAEE149560DF
  - APK SHA-256: 04D7EA32C8238F3CE533EF64BE4151C12DFD497C2BB67180CFC9ACEE84121EDE
- Verification: 데스크톱 pytest 919 통과·2 건너뜀(새 `tests/test_v265_vericut.py`), 전체 실행 전후 실제 설정 변화 없음 확인. 안드로이드 `npm test` 340 통과(새 `tests/v265.test.ts`), 골든 재생성.

### 2026-11-20 (v2.6.4 / 안드로이드 v2.0.4)

- Version: 2.6.3 → 2.6.4 (안드로이드 2.0.3 → 2.0.4)
- Summary: 사용자 승인 시안(Viewer 화면 — 글꼴·켜짐 색 정리와 재생 정보 줄) 그대로 반영. **① 재생 정보 묶음**: 좌표 · [모달 정보] · 진행 막대 · 재생 버튼을 3D 화면 아래 한 판에(좌표는 축 이름 흐리게·값 한 가지 색 고정폭, 시간은 오른쪽 끝). **② [모달 정보](기본 접힘, 펼침 상태 기억 `modal_info_open`)**: 접혀도 한 줄 요약(`S10000 M03 · F3600 · G01 G68.2`), 펼치면 주축 S·회전 M·이송 F·단위, G코드 그룹별 마지막 값(밀링 01 이동~16 좌표회전 12개 / 선반 9개), M코드 묶음(주축·절삭유·정지·기타), 그 줄에서 바뀐 값은 파랗게. 새 모듈 `nc_modal.py`(실행 순서 seq 기준, 표시 전용 — 경로 계산에 영향 없음). 선반 G50 S는 최고 회전수라 주축 값에서 제외, G70~G76은 한 줄짜리라 사이클 그룹에서 제외, `/` 블록 스킵 줄은 경로 계산과 같이 읽는다. **③ 이전 공구 / 다음 공구**: 재생 줄 양 끝에 글자 붙은 버튼, 가운데 처음으로·재생과 지금 공구(`T03 D6 B.EM`). **④ 켜짐 색 하나**: 정지 옵션·실시간 형상 체크(초록 굵은 글씨 → 강조색 체크), PG 매칭(옆 버튼과 같은 틀, 켜지면 옅은 강조색 면), 가공형상즉시보기(초록 → 강조색), 투영 버튼, 공정 목록 선택(꽉 찬 파랑 → 옅은 강조색 + 왼쪽 막대). **⑤ 글꼴·굵기**: 제목 굵게 → 중간, 공정 목록 굵게 → 보통, 재생 묶음 글자는 pt(윈도우 배율을 따라 앱 글자와 같은 크기). 옵션 버튼 글자 '옵션 열기 / 옵션 닫기'. 안드로이드 v2.0.4에 같은 내용 반영(`src/core/modal.ts`, 골든 `modal_timeline` 비교).
- Open source: 변경 없음.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.6.4.exe`(dist exe 파일 버전 2.6.4.0, 실행 10초 확인) + 안드로이드 `tool_list_android\out\SumPath_v2.0.4.apk`.
  - Setup EXE SHA-256: 50F0F1FF9064C89C5050FAAEF086A56FEF049C83F32C89A0F9A08DA81D95B98A
  - APK SHA-256: 2AC7C2135A9C6AD5E12925C6EF73EC91E5DAF5D1CE1109E89C344ADF0245FD3B
- Verification: 데스크톱 pytest 906 중 903 통과·2 건너뜀(기존 `ToolListModeComboTests` 1건 제외). 새 `tests/test_v264_modal_info.py`. 안드로이드 `npm test` 325 통과(골든 22개 파일 모달 타임라인 일치). 실제 Windows 화면(배율 150%) 다크·라이트 캡처로 시안과 비교.

### 2026-11-20 (v2.6.3 / 안드로이드 v2.0.3)

- Version: 2.6.2 → 2.6.3 (안드로이드 2.0.2 → 2.0.3)
- Summary: 사용자 확인(B축 회전 정상) 뒤 요청 반영. **① 테이블·A·B·C 회전 속도를 v2.6.2의 30%로**(`TABLE_ANIM_SPEED_SCALE = 0.3`). **② 옵션 창 글자 겹침 수정**: 화면 배율이 큰 PC(150% 등)에서 창 크기가 내용보다 작게(168×225, 필요 263×328) 잡혀 버튼 높이가 8px로 눌렸다. 창을 내용 크기 그대로 다시 잡고(`_fit_dock`, 위치 잡을 때도 확인), 창 안 글자 12px·버튼 여백을 한 가지로 맞췄다. **③ 안드로이드 v2.0.3에 v2.6.0~v2.6.3을 한 번에 반영**: G68.2 해 선택(A→C A 음수, B→C B 양수), B→C 소재 기울임(공구 수직), 재생 중 천천히 회전(30%), 축 원점 회전, 지난 경로 숨김(100~500블록), 큐브 아래 [« 옵션] 창(테이블 회전·가공형상 즉시 보기·정지 옵션·실시간 형상·지난 경로 숨김), 상단바 [정지 옵션] 제거, 설정 창 'Viewer 5축 · 재생 경로', 문자 검색 이전/다음.
- Open source: 변경 없음.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.6.3.exe`(dist exe 파일 버전 2.6.3.0, 실행 10초 확인) + 안드로이드 `tool_list_android\out\SumPath_v2.0.3.apk`.
  - Setup EXE SHA-256: 9EAC8C07612F84B3AB27009FCB21EAF58A1899B047E50574F970D91964E24727
  - APK SHA-256: 92DCCF58E754B9EBFB4EBD978945D5DED751473401361F6BDE33D76DDC613949
- Verification: 데스크톱 pytest 896 중 893 통과·2 건너뜀(기존부터 실패하던 `ToolListModeComboTests` 1건 제외). 옵션 창은 실제 Windows 화면(배율 100%·150%)에서 캡처해 겹침이 없어진 것을 확인. 안드로이드 `npm test` 317 통과(새 `tests/v262.test.ts`: G68.2 해 선택 A→C/B→C, 블록 수, 문자 검색 이전), 골든 재생성(SOURCE_REV 720bf88). 안드로이드 옵션 창은 브라우저(헤드리스, 배율 1.5)로 열어 확인. 실기기 확인은 아직 안 함.

### 2026-11-20 (v2.6.2)

- Version: 2.6.1 → 2.6.2
- Summary: **윈도우용만 — 안드로이드는 사용자가 한 번에 버전업하기로 함.** **① B축(B→C)도 A축처럼 표시**: 공구는 수직으로 고정하고 소재가 `(Rz(C)·Ry(B))ᵀ`로 기운다(공구 축 Rᵀ·z = Rz(C)·Ry(B)·z 관계 유지). 정면(XZ)에서 B-90.은 소재 윗면이 오른쪽(+X), B90.은 왼쪽. B→C의 G68.2는 B 양수 해로 읽는다(`G68.2 P1 X0 Y0 Z0 I0 J90 K-90` = B90 C-90). **② 옵션 창**: 큐브 아래 `« 옵션` 버튼, 왼쪽으로 열리는 별도 창에 테이블 회전 · 가공형상즉시보기 · 정지 옵션(텍스트 정지/정지/옵션정지/실시간 형상, 풀어서) · 지난 경로 숨김(− +)을 모두 나열. 왼쪽 위 `>>` 줄과 투영 줄의 가공형상 버튼은 없앴다. **③ 상단바의 [정지 옵션] 버튼 제거.**
- Open source: 변경 없음.
- 안드로이드: **아직 반영하지 않았다**. 옮길 것: v2.6.0~v2.6.2 항목(B축 `tableMats` 'bc' = `rotZ(c)·rotY(b)` 전치·공구 수직, 옵션 창은 안드로이드 UI에 맞게).
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.6.2.exe`(dist exe 파일 버전 2.6.2.0, 실행 10초 확인).
  - Setup EXE SHA-256: 9B2D0053A857DFCB48DD249FC91497E9BE9AB2E2E480E7F0A9A83571D5A99F0E
- Verification: 데스크톱 pytest 896 중 895 통과(기존부터 실패하던 `ToolListModeComboTests` 1건 제외). 새 시험: B→C 공구 수직·소재 기움, B-90 윗면 +X, `G68.2 P1 I0 J90 K-90` = B90 C-90, 옵션 창 위치. 화면에서 직접 돌려본 확인은 아직 안 함. `FANUC VC/`(베리컷 파낙 파라미터 자료)는 나중에 비교 검토 예정이라 커밋하지 않았다.

### 2026-11-20 (v2.6.1)

- Version: 2.6.0 → 2.6.1
- Summary: 사용자 확인 결과 반영(**윈도우용만 — 안드로이드는 아직**). **① v2.6.0의 방향 수정을 바로잡았다.** v2.6.0은 A 부호만 뒤집어 공구 축과 소재 회전의 관계(공구 축 = `Rz(C)·Rx(A)·z` 가 소재 쪽에서 정확히 +Z)를 깨뜨렸다 — 그래서 공구 모양 방향과 진입 화살표 방향이 어긋나고 가공면도 반대로 보였다. 소재 회전은 2.5.9와 같은 `(Rz(C)·Rx(A))ᵀ`로 되돌렸다. **② G68.2는 장비 A축 범위 안의 해로 읽는다.** 같은 공구 축을 만드는 A·C 해가 둘(A+tilt·C+180° / A-tilt·C)인데, 5축 A to C의 A 범위가 -120~+30이라 A 음수 쪽을 쓴다(`a_axis_prefers_negative`, 3축 설정에서 읽은 5축이면 마지막 5축 A to C 설정을 본다). 그 결과 `I0 J-90. K0` = A-90 C0 — 정면에서 소재가 바로 앞으로 넘어오고, `I180. J-90. K0` = A-90 C180 — 테이블이 먼저 돌고 A가 앞으로 넘어온다. 직접 쓴 A값(`A-90.`)은 2.5.9와 같다. **③ 문자 검색 [이전]** — [이전]/[다음] 버튼(기존 [검색]은 [다음]으로 이름만 변경), Enter = 다음, Shift+Enter = 이전, 맨 위에서 이전이면 끝에서부터. 다음과 왕복해도 같은 곳을 다시 잡지 않는다.
- Open source: 변경 없음.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.6.1.exe`(dist exe 파일 버전 2.6.1.0, 실행 10초 확인).
  - Setup EXE SHA-256: 5E3EEABC54300089257CDFDD30D866DAE9158E7F45A8D9DA24490ABC318C57B8
- 안드로이드: **아직 반영하지 않았다**(사용자 지시 — 데스크톱 확인 뒤). 옮길 것: v2.6.0 항목 + 위 ②(`seq_to_table_rot`의 G68.2 해 선택, 소재 회전 `tableMats`는 2.5.9 그대로).
- Verification: 새 시험 `test_v261_g682_j_minus_90_comes_forward_in_both_cases_and_tool_stays_consistent`(A-90, C 0/180, 윗면이 앞으로, 공구 축이 소재 쪽에서 수직), `PrevTextSearchTests`. 데스크톱 pytest 891 중 890 통과(기존부터 실패하던 `ToolListModeComboTests` 1건 제외). 화면에서 직접 돌려본 확인은 아직 안 함.

### 2026-11-20 (v2.6.0)

- Version: 2.5.9 → 2.6.0
- Summary: 사용자 요청(시안 승인, **윈도우용 먼저 — 안드로이드는 사용자가 확인한 뒤 따로 반영**). **① 테이블 회전 방향 반대로 보기(A→C).** A·C를 읽는 규칙(G68.2 J-90 → 기울기 A+90°, I0은 C180·I180은 C0, 직접 A값은 그대로)은 2.5.9와 같고, 화면에 그리는 기움 부호만 바꿨다 — 소재 = `Rx(A)·Rz(-C)`(예전 `(Rz(C)·Rx(A))ᵀ`). 그래서 G68.2 `I0 J-90 K0`·`I180 J-90 K0`은 소재 윗면이 앞(-Y)으로 넘어오고 `A-90.`은 뒤(+Y)로 넘어간다. B→C·4축 B는 그대로. **② 천천히 회전.** 재생 중에만 목표 각도를 지수로 따라간다(`_table_sync`/`_table_anim_step`, 재생 x1에서 큰 회전이 약 3초, 배속에 반비례, 방향키·클릭 이동은 바로 맞춤). **③ 축 원점 표기도 같이 회전**(축 선·화살촉은 변환, 축 문자는 위치를 직접 회전). **④ 화면 왼쪽 위 `>>`** — 테이블 회전, 정지 옵션(툴바와 같은 메뉴), 지난 경로 숨김과 블록 수(− +)를 접어 둔다(기본 접힘, 접힌 동안 켜진 옵션 수 표시, 펼침 상태 기억). **⑤ 지난 경로 숨김**(기본 꺼짐) — 재생 중 현재 실행 순서(블록) 기준 앞쪽 N블록만 그린다(100~500, 50 단위, 기본 200, 숨기는 쪽은 잘라 냄·옅어짐 없음). **⑥ 설정 창** `Viewer 5축 · 재생 경로` 그룹 — 테이블 회전 사용, 지난 경로 숨김, 표시 블록 수(`>>`와 같은 값, 서로 따라간다, 기본값 버튼 포함).
- Open source: 변경 없음.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.6.0.exe`(dist exe 파일 버전 2.6.0.0, 실행 10초 확인).
  - Setup EXE SHA-256: 902017FF4BA68DDDE6E5E5745F8122C1B6F8B37BC754882D1B2732A54FE57B9A
- 안드로이드: **이번에는 반영하지 않았다**(사용자 지시 — 데스크톱 확인 뒤 같은 변경을 `tool_list_android`에 옮긴다. `tableMats`의 `rotX(a)` 전치 부호, 축 원점 회전, 접이식 옵션, 지난 경로 숨김). CLAUDE.md 4절의 "같은 작업 묶음" 규칙의 일시 예외다. 골든은 바뀌지 않는다(화면 표시만 바뀜).
- Verification: 데스크톱 pytest 890 중 889 통과(기존부터 실패하던 `ToolListModeComboTests` 1건 제외). `[>>]` 줄이 생겨 `test_projection_overlay_buttons_are_spaced_apart`·`test_v246_shape_button`의 구조 가정을 새 배치(첫 줄 맨 끝 [>>], 그 앞 [가공형상즉시보기])로 고쳤다. 화면에서 직접 돌려본 확인은 아직 안 함. `TableRotationTests`에 방향(A-90 뒤, G68.2 앞)·천천히 회전·지난 경로 창·블록 수 범위·축 원점 회전 시험 5건 추가.

### 2026-11-19 (v2.5.9)

- Version: 2.5.8 → 2.5.9
- Summary: 사용자 요청 3건. **① REMARK 한 줄 표기.** 2줄 표기를 폐지하고 한 줄로 쓴다 — 모든 N이 같은 측정 코드를 쓰면 `M300 N1, N2, N3`, 안 쓰는 N이 섞이면 안 쓰는 N을 먼저 적고 `N1, M300:N2, N3`, H가 있으면 `N1, M300H1:N2, N3`, 코드가 둘이면 같은 N 묶음은 `M300H1·M200:N3`, 묶음이 다르면 ` · `로 잇는다(H 불일치 `M300H6≠H5`는 빨간 굵은 글씨 그대로, 구분은 쉼표). PDF 맞춤은 넘치면 `M300H3:N3 외2`로 줄인다. **② 5축 테이블 회전 표시.** PG 매칭 재생 중 3D 뷰 `테이블 회전`(기본 켜짐, 설정에 기억)이 켜져 있으면 공구는 기계 방향에 고정하고 소재·툴패스·가공 형상이 A/B/C 값만큼 돈다(A→C: 공구 수직·테이블이 A로 기울고 C로 돎, B→C: 공구가 B만큼 기울고 테이블이 C로 돎, 4축: B 회전, G68.2 경사면은 공구 축에서 각도를 구함, 회전 중심은 공작물 원점). 진입 방향 화살표·커서 구도 같이 돈다. **③ G43.4에서 공구가 수직으로 보이던 문제.** 원인은 뷰어 장비 설정이 3축 MCT여서 회전축 값으로 공구 축을 계산하지 않았기 때문 — 3축 설정이어도 프로그램에 G43.4/G68.2와 회전축 워드가 있으면 B 워드는 B→C, A 워드는 A→C로 읽어 계산하고 좌표 표시줄에 `5축 B→C로 계산 · 장비 설정 3축`을 띄운다(장비 설정 자체는 안 바꿈).
- Open source: 변경 없음.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.5.9.exe`(dist exe 파일 버전 2.5.9.0, 실행 10초 확인).
  - Setup EXE SHA-256: 3AB8493FDF6088EADB15759F01B72CF56D9D54D4A09FD61237E8BD6AD45B8D18
- 같이 반영한 안드로이드: tool_list_android v2.0.2(같은 REMARK 표기·`fitRemarkLine`, 같은 자동 판정 `detectRotaryMachine`, three.js 뷰어 `테이블 회전` 토글). 골든은 3축 설정 툴패스가 5축으로 읽히므로 다시 뽑았고, Z-map 골든은 5축 파일이 3D 엔진으로 가서 순수 3축 샘플 `zmap3_plain.nc`로 바꿨다.
- Verification: 데스크톱 pytest 883 통과(기존부터 실패하던 `ToolListModeComboTests` 1건 제외 — 원본 HEAD에서도 같은 실패), 안드로이드 `npm test` 300 통과. 새 시험: `test_v237_probe_remark.py`(한 줄 표기·PDF 맞춤), `test_nc_sim_viewer.py`(`TableRotationTests`, 3축 설정 자동 판정), `tests/rotaryAuto.test.ts`. 화면에서 직접 돌려본 확인은 아직 안 함.


### 2026-11-19 (v2.5.8)

- Version: 2.5.7 → 2.5.8
- Summary: 사용자 요청. **REMARK에서 M300/M200을 어느 N에서 측정했는지 보이게.** 둘째 줄을 `M300H3: N3, N7 · M200: N3`처럼 코드별 측정 N번호와 함께 적는다(H 불일치는 `M300H6≠H5: N5`, 코드만 빨간 굵은 글씨 그대로). 길어진 문구가 v2.5.5에서 고친 겹침·가림을 되살리지 않게 함께 손봄: ① PDF 밀링·선반 REMARK 셀 폭에 맞춰 글자를 줄이고(최소 4.2pt), 그래도 넘치면 N 나열을 `N3 외2`로 줄임(`_fit_remark_line`) — 줄바꿈으로 다음 줄과 겹치지 않음. ② 선반 PDF 열 비율 REMARK 74→130(INSERT 175→148, 홀더 175→146, 합계 동일) — 선반은 기본 문구도 3줄로 넘쳤다. ③ 밀링 화면 REMARK 열이 내용 폭만큼 넓어져 잘림(가림)이 없음(기준 176px보다 좁아지지 않음).
- Open source: 변경 없음.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.5.8.exe`(dist exe 파일 버전 2.5.8.0, 실행 10초 확인).
  - Setup EXE SHA-256: 062FBA0EBB7345F1F521CE7DAF1F0B85814F5FA184E8F025ED6D5218866BFCB3
  - 같이 만든 안드로이드: tool_list_android v2.0.1 `out\SumPath_v2.0.1.apk`(release 서명 확인), SHA-256 EFBA317D8845052AC89D468F3442E6C164404423A3254DCC2F97536D623828E3
- 같이 반영한 안드로이드: tool_list_android v2.0.1(같은 문구·PDF 맞춤 `fitRemarkLine`, 선반 PDF 열 비율).
- Verification: `tests/test_v237_probe_remark.py`(2줄 표기 N번호, PDF 맞춤) — 이 PC에는 PySide6가 없어 pytest는 건너뛰었고, `_format_remark`/`_fit_remark_line`/`_pdf_remark_cell`을 맑은 고딕 실폰트로 직접 실행해 확인: 밀링·선반 PDF 모두 N 8개까지 2줄(행 15.5pt 안).


### 2026-11-19 (v2.5.7)

- Version: 2.5.6 → 2.5.7
- Summary: 사용자 요청(시안 승인). ① **모든 상단바 버튼에 이름을 항상 보인다** — 설정·도움말·About·PG ADD·예제·지우기·장비·정지 옵션·소재·소재 지우기·저장·비밀번호·다크모드까지 아이콘 옆에 글자. 아이콘만 남기는 접힘은 없앴다(처음 쓰는 사람이 헷갈린다). ② 폭이 모자라면 글자를 줄이지 않고 **툴바를 둘째 줄로 자동으로 내린다**(제목 줄 48px + 툴바 줄 44px, `_update_top_bar_density`/`_set_top_bar_rows`, 창을 넓히면 한 줄로 복귀). ③ **상단바 숨김은 설정 창의 선택 항목**(`상단바 숨김 기능 사용`, 기본 꺼짐, `top_bar_hide_enabled`). 꺼져 있으면 숨김 버튼과 Ctrl+H가 없고, 끄면 숨겨 둔 상단바도 펼친다. 켜면 v2.5.6의 숨김·임시 표시·저장이 그대로 동작. 도움말 문구 갱신.
- Open source: 변경 없음.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.5.7.exe`(dist exe 파일 버전 2.5.7.0, 실행 10초 확인).
  - Setup EXE SHA-256: E7F71212F296CE530A02CDAB77B7F4C18A586C894A2BD2E89E98911881B393D7
  - 같이 만든 안드로이드: tool_list_android v2.0.0 `out\SumPath_v2.0.0.apk`(release 서명 확인), SHA-256 E92A005E9E31C21BD7B211302356BEE4E1D746DBC4209CC7BAD42A1C8E8DFF55
- 같이 반영한 안드로이드: tool_list_android v2.0.0(두 줄 상단바·모든 버튼 이름 표시·소재 버튼 앞쪽 배치·숨김 선택 설정).
- Verification: `tests/test_v257_top_bar.py` 9개(모든 버튼 이름 표시, 숨김 기본 꺼짐, 설정에서 켜기·저장·복원, 끄면 펼침, 넓은 창 한 줄, 좁은 창 두 줄 + 되돌림, 숨김 버튼 창 안) 통과. v2.5.6의 `test_v256_top_bar.py`는 이 파일로 대체.


### 2026-11-19 (v2.5.6)

- Version: 2.5.5 → 2.5.6
- Summary: 사용자 요청(시안 승인: 한 줄 합침, 밝은 테마도 흑연색). **상단바 숨김 + 상단바 정리.** ① 제목 줄과 아이콘 툴바를 48px 한 줄로 합침(104px → 48px). 남색 고정 제목 줄을 없애고 라이트/다크 모두 흑연색 면 + 얇은 선. 강조색은 Tool List 실행 버튼 하나만, 활성 모드는 한 단계 밝은 면. 글자 굵기 400~500, 보조 버튼(설정/도움말/About/다크모드)과 PG ADD·예제·지우기·장비 등은 아이콘만(마우스를 올리면 설명). ② **숨김**: Ctrl+H 또는 맨 오른쪽 ▲ — 제목+툴바가 함께 사라지고 맨 위 8px 손잡이만 남음. 손잡이에 마우스를 올리면 상단바가 본문을 밀지 않고 위에 겹쳐 내려오며(벗어나면 0.3초 뒤 닫힘, 메뉴가 열려 있으면 유지), 손잡이를 누르거나 Ctrl+H면 고정해서 펼침. 숨김 상태는 ui_layout 설정에 저장. ③ **숨김 화살표가 화면 밖으로 나가지 않게**: 화살표는 항상 맨 오른쪽 고정 칸이고, 폭이 모자라면 글자 버튼을 아이콘만 남기며(`_update_top_bar_density`, 리사이즈·Viewer/편집 모드 전환 때 재계산), 프로그램 번호는 260px에서 말줄임. ④ 다크모드 아이콘 색을 테마에 맞춤(밝은 바에서 안 보이던 문제 방지). ⑤ 도움말에 Ctrl+H 안내. v2.5.5 내용(REMARK M300/M200 2줄 표기, 공구 리스트 확대/축소)을 함께 배포.
- Open source: 변경 없음.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.5.6.exe`(dist exe 파일 버전 2.5.6.0, 실행 10초 확인).
  - Setup EXE SHA-256: 4570F93EA0BD23CAFC47F730861CC9A58D8DCA2DA129E7C1A7D91DDEB2611C93
  - 같이 만든 안드로이드: tool_list_android v1.9.9 `out\SumPath_v1.9.9.apk`(release 서명 확인), SHA-256 1C1509D745ECAC9F69B0788EDAB03D58B6E758B9B078939715A311B33FE3DDEB
- 같이 반영한 안드로이드: tool_list_android v1.9.9(한 줄 상단바·숨김 손잡이·Ctrl+H, 주요 버튼 앞으로, 보조 버튼 아이콘만).
- Code review(빌드 전): 리사이즈마다 상단바 폭을 다시 재던 부분은 "펼쳤을 때 필요한 폭"을 기억해 상태가 바뀔 때만 스타일을 바꾸게 고침, 모달 대화상자가 떠 있는 동안 임시 표시가 닫히지 않게 고침, 실행 버튼 스타일을 전용 문자열로 분리, 안 쓰는 `TOP_BAR_EDGE_GAP_PX`·`header_*` 색 키 삭제. Ctrl+H는 편집창이 쓰지 않는 키라 충돌 없음(Windows QPlainTextEdit 기본 바인딩 없음).
- Verification: 빌드 venv pytest — 새 `tests/test_v256_top_bar.py` 9개(숨김/펼침, 임시 표시가 본문을 밀지 않음, 저장·복원, Ctrl+H, 최소 폭에서 숨김 화살표가 창 안, Viewer·편집 모드 후에도 유지) 통과. 기존 테스트 중 상단바 구성 3개를 새 구성에 맞게 고침. 기존에 실패하던 `test_switching_to_lathe_changes_table_schema_and_machine` 1개만 실패.


### 2026-11-19 (v2.5.5)

- Version: 2.5.4 → 2.5.5
- Summary: 사용자 요청(시안 A 승인). **REMARK의 M300/M200을 2줄로** — 1줄 `N3(G41), N7`, 2줄 `M300H3 · M200`(같은 코드는 합침, H 불일치는 빨간색). PDF에서 REMARK 글이 위·아래 행에 겹치던 문제와 화면에서 가려지던 문제를 같이 해결. PDF 열 비율 REMARK 88→130(NAME 150→135, 홀더 140→113). 2줄 행은 PDF 글자 6.0/5.4pt·위아래 여백 0.3pt로 15.5pt 행 안에 맞춤. 엑셀 복사 시 줄바꿈은 공백으로. **공구 리스트 확대/축소**: Ctrl+휠, Ctrl+`+`/`-`, Ctrl+0(처음 크기), 확대하면 가로 스크롤바.
- Open source: 변경 없음.
- Installer/package status: 미생성(빌드 PC에서 생성 필요).
- 같이 반영한 안드로이드: tool_list_android v1.9.8(REMARK 2줄 표기·PDF 배치, 정규식 u 플래그/lastIndex 버그 수정).
- Verification: tests/test_v237_probe_remark.py 2개 통과. 이 PC 파이썬에는 PyQt5/numpy가 없어 GUI 테스트(34개)는 실행 못 함(변경 전과 동일). 화면·PDF 실제 모양은 빌드 PC에서 확인 필요.


### 2026-11-17 (v2.5.4)

- Version: 2.5.3 → 2.5.4
- Summary: 사용자 요청. **G68.2 경사면 회전을 실제 Fanuc 정의(오일러 Z-X-Z, R = Rz(I)·Rx(J)·Rz(K))로 수정 — A→C/B→C 공통.** 예전 A→C 계산은 K를 월드 Z 둘레로 돌려(Rz(K)·Rz(I)·Rx(J)) K≠0이면 공구 축까지 바뀌었다(`G68.2 I0 J35 K180`이 반대편 면으로 그려짐; 기계에서는 `I180 J-35 K0`과 같은 평면). 예전 B→C 계산(Rz(K)·Ry(J)·Rx(I))은 롤-피치-요라 이제 `G68.2 P1`(Q 회전 순서, 기본 Q123)에만 쓴다. K=0인 A→C 프로그램은 결과 변화 없음. B→C에서 P 없이 I/J/K를 쓴 프로그램은 그림이 바뀐다(실제 기계와 맞게). P2/P3 등은 아직 P0으로 계산.
- Open source: 변경 없음.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.5.4.exe`(dist exe 파일 버전 2.5.4.0). 기동 확인은 설치본 앱이 실행 중이라 단일 실행 핸드오프로 바로 넘어가 생략.
  - Setup EXE SHA-256: 8179A68ED7C0181D7E5366F8992210490209C77A37164D8408FEAC0B866F73C6
  - 같이 만든 안드로이드: tool_list_android v1.9.7 `out\SumPath_v1.9.7.apk`(release 서명 확인), SHA-256 DBDB314A53E4C02EBF6C591B8A139325C5A8193816BF428AB4B1A4DF8C18959B
  - CLAUDE.md 4절 추가: 안드로이드 앱과 연계 규칙(로직 변경·빌드는 두 저장소 같이).
- Verification: pytest(빌드 venv) 867 통과 / 2 실패(이번 변경과 무관: 선반↔밀링 장비 타입 복귀 테스트, 실행 중 앱 인스턴스 때문에 단일 실행 핸드오프 테스트). 신규 테스트: `I0 J35 K180` = `I180 J-35 K0`, `I0 J-35 K0` 반대편 면(A→C/B→C), P1 롤-피치-요.

### 2026-11-11 (v2.5.3)

- Version: 2.5.2 → 2.5.3
- Summary: 사용자 요청. **PG 매칭을 끄면 가공 형상이 저절로 보이던 것 수정 — 안드로이드와 같은 방식으로.** PG 매칭 중 소재 적용 [예]로 켠 실시간 형상은 PG 매칭을 끄면 같이 꺼지고(다시 켜면 되살아남), PG 매칭이 꺼진 상태에서는 [가공형상즉시보기] 버튼을 눌러야만 가공 형상이 보인다. 버튼으로 켠 것은 PG 매칭을 켜고 꺼도 유지된다. [소재 지우기]는 두 상태를 모두 초기화.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.5.3.exe`. dist exe 기동 8초 뒤 실행 중.
  - Setup EXE SHA-256: 17CD1113070D736AA78FBFAC3E22BBAA9A2C765556259A277AC1B724BD0095F4
- Verification: pytest 866 통과 / 1 실패(이번 변경과 무관한 기존 건: 선반↔밀링 장비 타입 복귀 테스트).

### 2026-11-11 (v2.5.2)

- Version: 2.5.1 → 2.5.2
- Summary: 사용자 요청. **PG 매칭 실시간 형상의 재생 속도 상한(일반 200줄/초, 복셀 50줄/초) 제거.** 이제 배속을 마음대로 올릴 수 있고, 형상 계산이 못 따라오면 재생이 기다리는 동작만 남는다. [실시간 형상] 체크 툴팁도 맞췄다.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.5.2.exe`. dist exe 기동 8초 뒤 실행 중.
  - Setup EXE SHA-256: EFF2C87127A32AE9862208E29A4669F6C13E97D6C5486D7894C0578672812F87
- Verification: pytest 865 통과 / 1 실패(이번 변경과 무관한 기존 건: 선반↔밀링 장비 타입 복귀 테스트).

### 2026-11-11 (v2.5.1)

- Version: 2.5.0 → 2.5.1
- Summary: 사용자 요청 2건.
  1. **소재 가공(실시간 형상) 속도: Windows가 안드로이드보다 느리던 것 개선.** 소재 창에 **품질 [빠름 / 정밀]** 선택 추가, 기본 **빠름**. 빠름 = 자동 해상도의 격자 수 목표를 1/4(밀링 약 25만 칸, 선반 동일 비율, 5축·경사면 복셀 300만 개 — 안드로이드와 같은 값)로, 화면에 그리는 격자를 한 변 최대 300으로 줄인다. 정밀 = 예전 값(약 100만 칸, 복셀 2천만, 표시 600). [적용] 때 반영되며 선택은 기억된다. 해상도를 직접 고르면 그 값을 따른다.
  2. **시뮬레이션 중 진입 방향 화살표가 안 보이던 것 수정.** (a) 가공 형상(소재 메쉬)에 파묻혀 깊이 검사로 가려지던 것 → 화살표는 깊이 검사를 끄고 소재 위에 늦게 그린다. (b) 툴리스트에 공구 정보가 없으면 화살표까지 사라지던 것 → 공구 모양만 비우고 화살표는 항상 만든다.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.5.1.exe`. dist exe 기동 8초 뒤 실행 중.
  - Setup EXE SHA-256: 7A99912F18E9674248400B1F5A67D1AAC853694CA2DA7252F9131D2F31106355
- Verification: pytest 865 통과 / 1 실패(이번 변경과 무관한 기존 건: 선반↔밀링 장비 타입 복귀 테스트). 실제 화면(GL) 확인은 못 했다.

### 2026-11-11 (v2.5.0)

- Version: 2.4.9 → 2.5.0
- Summary: 사용자 요청. **PG 매칭 실시간 형상에서 "선택한 공정까지 깎을 이동이 없습니다."가 뜨던 것 수정.** 커서가 아직 첫 절삭 앞(또는 급속 이동뿐)인 정상 상태인데도 경고가 떴다. 이제 실시간 형상 중에는 이 "아직 안 닿음" 경고를 띄우지 않는다(비실시간 모드의 진단 문구는 그대로).
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.5.0.exe`. dist exe 기동 8초 뒤 실행 중.
  - Setup EXE SHA-256: 2CF4DCBD224AF4BFC31E703A78FB85BDD2C1BC988B1D8C938A9B6ABE16E61027
- Verification: pytest 862 통과 / 1 실패(이번 변경과 무관한 기존 건: 선반↔밀링 장비 타입 복귀 테스트).

### 2026-11-11 (v2.4.9)

- Version: 2.4.8 → 2.4.9
- Summary: 사용자 요청. **PG 매칭을 끈 상태에서 소재 [적용] → [예]를 누르면 선택 공정 전체의 가공 형상이 한꺼번에 나타나던 것 수정.** 이제 [예]는 PG 매칭 중일 때만 가공 시뮬레이션을 켠다. PG 매칭이 꺼져 있으면 소재만 적용하고 안내창("PG 매칭을 켜거나 [가공형상즉시보기]를 누르면 볼 수 있습니다")을 띄우며 형상은 켜지 않는다. 전체 형상은 [가공형상즉시보기] 버튼으로 직접 본다. 밀링/선반 공통.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.4.9.exe`. dist exe 기동 8초 뒤 실행 중.
  - Setup EXE SHA-256: 394A7714441A33DEA7949D406C86328CD4760692E740929912D5F0F558E990BC
- Verification: pytest 861 통과 / 1 실패(이번 변경과 무관한 기존 건: 선반↔밀링 장비 타입 복귀 테스트).

### 2026-11-11 (v2.4.8)

- Version: 2.4.7 → 2.4.8
- Summary: 사용자 요청. **소재 [적용] 때 가공형상 즉시보기가 묻지 않고 바로 켜지던 문제 수정.** 이미 시뮬레이션이 켜져 있거나 이전 설정에 켜짐이 저장돼 있으면 확인창 없이 켜졌다. 이제 [적용]을 누를 때마다 "가공 시뮬레이션을 하시겠습니까?"를 묻고, [예]면 가공형상 즉시보기 실행, [아니오]면 소재만 적용(시뮬레이션 꺼짐). 밀링/선반 소재 창 공통.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.4.8.exe`. dist exe 기동 8초 뒤 실행 중.
  - Setup EXE SHA-256: 252799AFBF500D509AF82D1858DCC21E8E47BC5A4D559A74C5D1B6F2AE90F644
- Verification: pytest 860 통과 / 1 실패(이번 변경과 무관한 기존 건: 선반↔밀링 장비 타입 복귀 테스트).

### 2026-11-11 (v2.4.7)

- Version: 2.4.6 → 2.4.7
- Summary: 사용자 요청.
  1. **공구 표기에서 음영 제거**: 셰이더를 끄고(평평한 색) 공정 색을 더 밝게 섞어 어둡게 보이는 면이 없게 했다.
  2. **[가공형상즉시보기] 진행률 % 크기를 지금의 50%로**(글자 크기 = 뷰 큐브 크기(px)의 50%). 큐브 크기 슬라이더를 따라간다.
  3. **뷰어 모드에서 NC 편집 후 공정 선택 유지**: 공정 필터에서 일부 공정만 골라 보다가 프로그램을 편집하면 전체가 다시 선택돼 모든 경로가 보이던 문제를 고쳤다. 편집으로 다시 그려도 고른 공정 선택이 그대로 유지돼 그 공정만 보인다(전체를 선택해 둔 경우는 그대로 전체). 편집으로 공정 번호가 바뀌어 고른 공정이 하나도 남지 않으면 전체 선택으로 되돌린다.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.4.7.exe`. dist exe 기동 8초 뒤 실행 중.
  - Setup EXE SHA-256: 7E01CD3476197E5CC0D634C3C5CE1B60E070EECE51971B93E3EAE963A9114EBB
- Verification: pytest 860 통과 / 1 실패(이번 변경과 무관한 기존 건: 선반↔밀링 장비 타입 복귀 테스트).

### 2026-11-11 (v2.4.6)

- Version: 2.4.5 → 2.4.6
- Summary: 사용자 요청(소재·가공 시뮬레이션 조작 정리).
  1. **[소재 지우기] 버튼**: 상단 툴바 [소재] 옆. 적용한 소재·가공 형상(메쉬)·진행 표시를 모두 지우고 시뮬레이션을 끈다(밀링/선반 공통).
  2. **소재 입력 후 가공 시뮬레이션 전환 확인**: 소재 창에서 [적용]을 누르면 "가공 시뮬레이션을 하시겠습니까?"를 묻고, [예]면 가공 시뮬레이션으로 전환한다. [아니오]면 소재만 적용(시뮬레이션 꺼짐). 이미 켜져 있으면 다시 묻지 않는다.
  3. **"소재 / 가공 시뮬레이션 표시" 체크 제거**(밀링·선반 소재 창). 켜고 끄기는 아래 뷰어 버튼이 맡는다.
  4. **[가공형상즉시보기] 버튼**: 뷰어 투영 버튼들 맨 끝(옆). 누르면 **초록색**으로 활성화되며 소재를 깎은 가공 형상을 바로 보인다. 소재가 없으면 안내만 하고 켜지지 않는다. 다른 경로(소재 적용 확인 등)로 켜지거나 꺼져도 버튼 상태가 따라간다.
  5. **가공 형상 계산 진행률을 화면 가운데에 "NN%"로 표시**, 글자 크기는 뷰 큐브 크기(px)와 같다(큐브 크기 슬라이더를 따라감). 예전 왼쪽 위 노란 진행 상자는 없앴고, "깎이지 않은 이유" 경고(빨강)는 왼쪽 위에 그대로 둔다.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.4.6.exe`. dist exe 기동 8초 뒤 실행 중.
  - Setup EXE SHA-256: 153E21F192F27AB4B8D7B7BE085DA9CF6E704D0F2490D6A1FA0430CEA785F9F4
- Verification: pytest 857 통과 / 1 실패(이번 변경과 무관한 기존 건: 선반↔밀링 장비 타입 복귀 테스트).

### 2026-11-11 (v2.4.5)

- Version: 2.4.4 → 2.4.5
- Summary: 사용자 요청(시뮬레이션 표시 개선).
  1. **시뮬레이션 공구 색을 밝은 톤으로**(공정 색을 흰색 쪽으로 섞고 거의 불투명하게).
  2. **경로를 보는 원형 구슬(커서 구)을 거의 안 보일 만큼 작게**(반지름 2.0 → 0.5).
  3. **진입 방향 화살표 위치/시점 변경**: 같은 공구 축으로 *처음 만난 실제 가공*(G1 / G2·G3 / 사이클의 가공 이동) 시작점에 표시. 공정 첫 줄이 아니라 접근 이동(G0) 뒤 실제 절삭이 시작되는 곳이다.
  4. **축 회전(공구 축 변경) 뒤에는 새 진입을 다시 표시**, 축 회전 직후~새 절삭 전에는 화살표를 지우고, **공정이 끝나면 자동으로 지운다**.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.4.5.exe`. dist exe 기동 8초 뒤 실행 중.
  - Setup EXE SHA-256: 43944B2ADB1D64DDF47A36FB500545CF71BA0973B7B3350A42A01A4DB99C3CDD
- Verification: pytest 852 통과 / 1 실패(이번 변경과 무관한 기존 건: 선반↔밀링 장비 타입 복귀 테스트).

### 2026-11-11 (v2.4.4)

- Version: 2.4.3 → 2.4.4
- Summary: 사용자 정정(v2.4.3의 공구 모양은 "시뮬레이션(재생) 때" 필요하다는 뜻).
  1. **공구 모양은 PG 매칭 재생 중에만** 표시. 단순 툴패스 보기에서는 보이지 않는다. 공구 모양은 재생 위치(현재 줄 좌표)에 세워지고 공구 축(경사면이면 그 축, 아니면 +Z)을 따른다. 현재 공정의 공구만 보인다.
  2. **진입 방향 화살표 길이 = 원점 표기(축 화살표) 길이의 50%**. 화면 확대/축소에 따라 원점 표기와 같이 따라간다.
  3. **[위치 찍기]도 본래 크기로 복귀**(글자 12px, 아이콘 14px). 모든 투영 버튼이 같은 크기. 파란 활성 표시는 그대로.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.4.4.exe`. dist exe 기동 8초 뒤 실행 중.
  - Setup EXE SHA-256: 27E933AC34F9A7E51293A51B2B229A7190BC5F34BBFAF19E214980449885176B
- Verification: pytest 851 통과 / 1 실패(이번 변경과 무관한 기존 건: 선반↔밀링 장비 타입 복귀 테스트).

### 2026-11-11 (v2.4.3)

- Version: 2.4.2 → 2.4.3
- Summary: 사용자 요청(실사용 PC에서 확인).
  1. **투영 버튼(ISO/XY/XZ/YZ·선반·드래그줌)을 본래 크기로 복귀**(글자 12px, 아이콘 14px). [위치 찍기]만 2.5배 크기를 유지. 파란 활성 표시는 그대로.
  2. **공정마다 공구 모양 표시**(밀링): 각 공정의 첫 절삭 진입점에 툴리스트 공구값(TYPE/D/FL/R/SIG/PL/SO)대로 만든 회전체 모델(플랫/볼/코너R/드릴 원뿔/챔퍼)을 공정 색으로 세운다.
     공구 팁이 진입점에 놓이고 몸통은 공구 축(경사면 G68.2/G43.4면 그 축, 아니면 +Z)으로 뻗는다.
  3. **진입 방향 화살표**(노란색): 진입점에서 첫 절삭 이동 방향으로 뻗는 화살표(화살촉 포함). 수직 진입이면 아래(소재 쪽)를 향한다.
     공정 필터·경로선 표시 설정·PG 매칭 모드를 경로선과 똑같이 따른다. 선반은 이번에 대상 아님. 공구값이 없거나 절삭 이동이 없는 공정은 표시하지 않는다.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.4.3.exe`. dist exe 기동 8초 뒤 실행 중.
  - Setup EXE SHA-256: D43F49E4796062D33208E84AF7FA3B019D3FA0C5C993CCB2120307871BBB445B
- Verification: pytest 848 통과 / 1 실패(이번 변경과 무관한 기존 건: 선반↔밀링 장비 타입 복귀 테스트).

### 2026-11-11 (v2.4.2)

- Version: 2.4.1 → 2.4.2
- Summary: 사용자 요청.
  1. **투영 오버레이 버튼 크기 2.5배**(글자 12→30px, 아이콘 14→35px, 여백 비례). 이름 **[위치] → [위치 찍기]**.
  2. **눌린(활성) 버튼은 파란색**: [위치 찍기]는 켜져 있는 동안, ISO/XY/XZ/YZ는 마지막으로 누른 뷰가 파랗게 표시.
  3. **다시 그리면(렌더링) 투영 뷰 버튼 활성은 풀리고, 위치 찍기는 유지**. 뷰를 바꿔도 위치 찍기는 더 이상 꺼지지 않는다(Esc·우클릭·버튼으로만 끔).
  4. **배속 드롭업**: 재생바 앞 버튼을 누르면 위로 펼쳐지는 목록에서 1x · 5x · 10x · 50x · 100x · 500x · 1000x · 5000x 선택.
     배속은 **초당 실행 줄 수 그대로**(5000x = 이전 슬라이더 최대 5000). 예전 `x50` 표기(값÷100)는 없앰. 저장돼 있던 배속은 가장 가까운 선택지로 맞춤.
     [실시간 형상] 상한이 걸리면 버튼에 실제 배속(예 200x)을 주황색으로 표시.
  5. **재생바 = 시뮬레이션 진행 상태**(실행 순서 위치 ÷ 전체, 오른쪽에 %). 조작용이 아니라 표시용.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.4.2.exe`. dist exe 기동 10초 뒤 실행 중.
  - Setup EXE SHA-256: 812D5EDECE9506928D1BAD4BF7501EA18A711F470810753EEDA93D98A6510400
- Verification: pytest 843 통과 / 2 실패(이번 변경과 무관한 기존 2건).

### 2026-11-11 (v2.4.1)

- Version: 2.4.0 → 2.4.1
- Summary: 사용자 요청.
  1. **투영 오버레이(ISO/XY/XZ/YZ)를 툴패스 뷰어 화면 왼쪽 위로 이동**. 좌표값 · 재생바는 하단 위치 그대로.
  2. **[위치] 버튼 신설**(투영 ISO 앞, 조준 아이콘): 눌러 켜면 위치 찍기 모드(경로 클릭 → 프로그램 줄 이동). 뷰를 바꾸거나 Esc/우클릭이면 꺼지고 버튼도 같이 풀림.
  3. **재생바 속도 슬라이더가 안 움직이던 문제**: PG 매칭이 꺼져 있으면 바 전체가 비활성이라 속도도 못 맞췄다. 이제 **속도 슬라이더는 항상 활성**,
     재생·되감기·이전/다음 툴 버튼만 PG 매칭일 때 활성.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.4.1.exe`. dist exe 기동 10초 뒤 실행 중.
  - Setup EXE SHA-256: 84678401CAFC49235E3391CC4DB39E9AB5BE5095FF5E0971F0132EFFF1144D92
- Verification: pytest 842 통과 / 2 실패(이번 변경과 무관한 기존 2건).

### 2026-11-11 (v2.4.0)

- Version: 2.3.9 → 2.4.0
- Summary: 사용자 요청 — 장비 · 정지 옵션 · 소재 3종 아이콘을 3D 화면 위가 아니라 **상단 툴바, 편집 모드 앞**으로 되돌림(Viewer 모드에서만 보임).
  v2.3.9의 장비 드롭다운 메뉴(타입 콤보+스펙+저장)와 공정 필터 클릭 동작(켤 때만 이동, 끄면 위치 유지)은 그대로.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.4.0.exe`. dist exe 기동 10초 뒤 실행 중.
  - Setup EXE SHA-256: 7AFFED01A234CB754063BC41B805EB8C3EEEA3565389B734078A8A861D93E39F
- Verification: pytest 840 통과 / 2 실패(이번 변경과 무관한 기존 2건).

### 2026-11-10 (v2.3.9)

- Version: 2.3.8 → 2.3.9
- Summary: 사용자 요청.
  1. **장비 · 정지 옵션 · 소재 아이콘을 3D 화면(투영뷰) 왼쪽 위로 이동**(상단 툴바에서 뺌). 좌표값·재생바·투영 버튼 위치는 그대로.
  2. **장비 아이콘 = 드롭다운 메뉴**: 메뉴 안에 장비 타입 콤보(드롭다운) + 스펙 입력 + 저장. (예전 별도 창 대신)
  3. **공정 필터 클릭 동작**: 클릭해서 **켤 때만** 그 공정 위치로 프로그램 커서 이동. 켜진 항목을 눌러 **끄면 그냥 꺼지고** 프로그램 위치는 마지막 선택 위치 그대로.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.3.9.exe`. dist exe 기동 10초 뒤 실행 중.
  - Setup EXE SHA-256: 0A54DE403B04FA7DA5F7F412D238808C7B0B0703EAC634E38FA6FDD71CBC8864
- Verification: pytest 840 통과 / 2 실패(이번 변경과 무관한 기존 2건 — 설정 의존 테스트, PC에 앱이 떠 있을 때 생기는 단일 실행 테스트).

### 2026-11-10 (v2.3.8)

- Version: 2.3.7 → 2.3.8
- Summary: 사용자 요청 — 왼쪽 패널의 설정 줄들을 상단 아이콘 툴바로 옮김(Viewer 모드에서만 보임).
  툴바 순서: [파일 묶음] | **장비 · 정지 옵션 · 소재** | [편집 모드 묶음] | Tool List | 모드.
  1. **장비**(새 아이콘): 「장비 타입 및 스펙 설정」 패널을 누르면 버튼 아래에 뜨는 창으로 옮김. 저장·프로그램 창 클릭·X 로 닫힘.
  2. **정지 옵션**(드롭다운): 텍스트 정지(+입력) · 정지(M00) · 옵션정지(M01) · 실시간 형상 체크박스를 한 드롭다운으로 묶음. 저장 방식·동작 그대로.
  3. **소재**: 공정 필터 줄의 소재 버튼을 툴바 아이콘으로 이동(밀링/선반 소재 창 그대로).
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.3.8.exe`. dist exe 기동 10초 뒤 실행 중.
  - Setup EXE SHA-256: 19A1FE380713A9DCFE3BD7E207C6C2A71CD08D551E97F9385B84156A4DD17638 (78.3 MB)
- Verification: pytest 841 통과 / 2 실패(둘 다 이번 변경과 무관 — 하나는 변경 전에도 실패하는 설정 의존 테스트, 하나는 PC에 앱이 떠 있어서 생기는 단일 실행 테스트).

### 2026-11-10 (v2.3.7)

- Version: 2.3.6 → 2.3.7
- Summary: 사용자 요청 2건.
  1. **3D 화면 휠 버튼 드래그 = 화면 이동(pan)**: 이전엔 확대/축소였다. 확대/축소는 휠 굴리기만 쓴다(줌 십자 표시는 휠 굴릴 때만).
  2. **REMARK에 M300/M200 표기**: G41처럼 N번호 뒤에 `N1(M300H1)`, H가 없으면 `N1(M300)`. 같은 공정의 G43 H(없으면 M6 T번호)와
     다르면 `N1(M300H5≠H2)`로 적고 화면·PDF에서 빨간 굵은 글씨. (`≠H값`은 비교 기준 H를 알려 주려고 덧붙인 표기)
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.3.7.exe`.
  `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` → `ISCC.exe NC_Tool_List.iss`. dist exe 기동 10초 뒤 실행 중.
  - Setup EXE SHA-256: 16E0E98AC3149CAD8857D1F12B7A0F3EEA6EBC293233F21822CA7C0E7ABB6194 (78.3 MB)
- 서명 상태: 미서명(기존과 동일).

### 2026-11-10 (v2.3.6)

- Version: 2.3.5 → 2.3.6 (라이선스 서버 v1.1.0, 발급 프로그램 v1.4.2 그대로)
- Release/build date: 2026-11-10
- Summary: 사용자 요청 — 속도바(PG 매칭 재생 바) 조작 문제와 배속 표기.
  1. **속도바 위 마우스가 3D 화면으로 넘어가던 문제**: 바 여백(슬라이더·버튼 밖)을 누르거나 바가 꺼져 있을 때(PG 매칭 해제)
     좌클릭·휠 누르기·휠이 아래 3D 화면으로 전달돼 회전이 시작되고 회전 중심·줌 십자가 떴다. `PlaybackBarWidget`에
     `WA_NoMousePropagation`을 걸어 바 범위 안의 마우스·휠은 3D 화면으로 넘기지 않는다.
  2. **슬라이더 홈을 눌러도 거의 안 움직이던 문제**: 범위 1~5000에서 기본 동작은 한 번에 10씩이었다. `_ClickJumpSlider`로
     누른 자리로 바로 가고, 이어서 끌 수 있다.
  3. **배속 표기**: 내부 값(1~5000, 줄/초 배속)은 그대로 두고 표기만 100으로 나눠 `x0.01`~`x50`(`format_playback_speed()`).
     [실시간 형상] 상한(200/50)은 `x2`/`x0.5`로 보인다. 도움말·툴팁 문구도 같이 바꿨다. 저장된 설정값은 호환된다.
  4. 정리: `installer\`의 옛 설치파일(Setup v2.2.4~v2.3.4, Portable zip v2.2.4~v2.3.0, 약 1.6GB)을 지웠다(Git 대상 아님).
     v2.3.5 설치파일·SumPath_License_Maker zip·라이선스 관련 파일, `test files\`, `PLAN_stock_simulation.md`는 그대로 뒀다.
- Open source software: 변경 없음.
- Verification: `python -m pytest tests` (빌드 venv) → 840 passed, 1 failed, 2 skipped. 실패는 기존과 같은 이 PC 장비 설정 의존
  `test_switching_to_lathe_changes_table_schema_and_machine`.
  신규 `tests/test_v236_speed_bar.py`(표기 x50/x0.01/x1/x2.5, 상한 표기, PG 매칭 켬/끔 모두 바 여백 클릭·휠 누르기가 회전·줌·십자를
  일으키지 않음, 홈 클릭 이동).
- Installer/package status: **미생성**. PyInstaller는 끝났다(`dist\NC_Tool_List\NC_Tool_List.exe` 파일 버전 2.3.6.0). Inno Setup 컴파일은
  PC 메모리 부족으로 중간에 중단돼, 덜 만들어진 `NC_Tool_List_Setup_v2.3.6.exe`(58.7MB)는 지웠다.
  메모리 여유가 있을 때 `ISCC.exe NC_Tool_List.iss`(필요하면 PyInstaller부터)를 다시 돌린다.
- 서명 상태: 미서명(기존과 동일).

### 2026-11-09 (v2.3.5)

- Version: 2.3.4 → 2.3.5 (라이선스 서버 v1.1.0, 발급 프로그램 v1.4.2 그대로)
- Release/build date: 2026-11-09
- Summary: 사용자 요청 — 좌클릭 드래그 회전이 원점(카메라 중심) 기준으로 돌던 것을 **클릭한 위치 기준**으로 바꿨다.
  1. 좌클릭을 누른 자리 근처(24px 안)에 그려진 경로선이 있으면 그 경로 위 지점이 회전 중심, 없으면 누른 화면 위치(현재 중심 깊이)가 중심.
     회전하는 동안 중심 지점은 화면에서 제자리에 남고, 그 자리에 십자 표시가 뜬다(놓으면 잠시 뒤 사라짐).
  2. `OrthographicGLViewWidget.orbit()`을 덮어써 회전 전 중심점의 뷰 좌표를 기억했다가 회전 뒤 카메라 중심(`opts['center']`)을 옮겨 맞춘다
     (euler/quaternion 모두). 뷰 큐브 고리 회전·Ctrl+좌드래그 이동·선반 평면 잠금(좌드래그 = 이동)은 예전 그대로.
  3. `pick_source_line()`의 화면 투영 계산을 `_nearest_pick_segment()`로 나눠 회전 중심 찾기(`orbit_pivot_at()`)와 같이 쓴다.
  4. 도움말 "좌클릭 드래그: 누른 위치 기준 회전".
- Open source software: 변경 없음.
- Verification: `python -m pytest tests` (빌드 venv) → 834 passed, 2 failed, 2 skipped. 실패 1은 기존과 같은 이 PC 장비 설정 의존
  `test_switching_to_lathe_changes_table_schema_and_machine`, 실패 2 `test_handoff_returns_false_when_no_instance_is_running`은
  테스트 중 이 PC에 NC_Tool_List.exe가 실행 중이어서(단일 실행 핸드오프가 실제 창에 붙음) — 코드 변경과 무관.
  신규 `tests/test_v235_orbit_pivot.py` 11개(ISO/XY에서 경로 위 클릭 지점 고정, 빈 곳 클릭 화면 위치 고정, 십자 표시·해제,
  클릭만 하면 카메라 그대로, Ctrl 이동·뷰 큐브 회전 중심 유지, 선반 잠금 이동).
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.3.5.exe`.
  `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` → `ISCC.exe NC_Tool_List.iss`.
  - Setup EXE SHA-256: ACC24C3EF466A0E2ACA63851AD01D60136CB8AB6D697618EA2D00A746E976E00 (78.3 MB)
  dist exe 파일 버전 2.3.5.0. 기동 확인 때 이 PC에 설치본이 실행 중이라 단일 실행 핸드오프로 곧바로 종료(exit 0) —
  단독 기동은 실행 중인 창을 닫고 확인할 것.
  배포: NAS `\\192.168.0.210\docker\SumPath_License_Server\updates`에 넣으면 v2.3.4 PC는 시작 시 업데이트 권장 창이 뜬다.
- 서명 상태: 미서명(기존과 동일).

### 2026-11-09 (v2.3.4)

- Version: 2.3.3 → 2.3.4 (라이선스 서버 v1.1.0, 발급 프로그램 v1.4.2 그대로)
- Release/build date: 2026-11-09
- Summary: 사용자 요청 — 3D 뷰어 마우스 줌. 상세는 `v2.3.4_PLAN.md`(D-1~D-5 모두 [추천] 승인).
  1. **우클릭 드래그 줌**: 우클릭한 채 끌어 사각형을 그리면 그 영역이 화면에 꽉 차게 확대(밀링·선반). 돋보기(3배 렌즈)는 없앴다.
     드래그 줌 뒤에는 **위치 찍기 모드**(왼쪽 위 안내) — 좌클릭하면 가까운 경로선의 프로그램 줄로 커서 이동(찍기 반경 4 → 6px).
     Esc·끌지 않은 우클릭·뷰 전환(ISO/XY/XZ/YZ·방향 큐브)으로 끝난다. 선반 [드래그줌] 버튼은 그대로.
  2. **줌 중심 표시**: 휠 줌 때 커서 위치에 노란 십자가 0.8초 보인다. **휠 누르기** = 그 자리를 줌 중심으로 고정(누르는 동안 표시),
     누른 채 **위로 끌면 확대, 아래로 끌면 축소**. 휠 드래그 화면 이동은 없어졌다(이동은 Ctrl+좌드래그).
  3. **줌 기준점 어긋남 수정(v1.6.7부터)**: pyqtgraph pan은 화면 폭 기준 픽셀, 직교 투영은 높이 기준이라 휠 줌 때 커서 아래 지점이
     바깥으로 밀렸다(800x600에서 약 17px). `pan_pixels()`로 보정해 0.05px 이내. 드래그 사각형 줌의 중심 맞춤도 같이 정확해졌다.
  4. 도움말(3D 뷰어 조작·Esc) 갱신.
- Open source software: 변경 없음.
- Verification: `python -m pytest tests` (빌드 venv) → 824 passed, 1 failed, 2 skipped. 실패는 기존과 같은 이 PC 장비 설정 의존
  `test_switching_to_lathe_changes_table_schema_and_machine`. 돋보기 테스트 3개를 우클릭 드래그 줌·위치 찍기 테스트 2개로 바꿨고,
  휠 줌 보정량을 고정하던 `test_wheel_zoom_pans_toward_the_cursor`를 폭/높이 보정값으로 고쳤다. 신규 `tests/test_v234_mouse_zoom.py`
  (줌 중심 표시·숨김, 표시가 마우스를 막지 않음, 휠 드래그 줌 방향·중심 고정, 휠 드래그 이동 없음, 좌드래그 회전·Ctrl 이동, 선반 드래그줌 버튼,
  XY/ISO에서 휠 줌 기준점 고정, 드래그 사각형 중심 맞춤).
  실제 창: `O3210.NC` ISO에서 우클릭 드래그 사각형 → 확대 + 위치 찍기 안내, 휠 줌 십자 표시 확인.
  dist exe 기동 12초 뒤 실행 중(파일 버전 2.3.4.0).
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.3.4.exe`.
  `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` → `ISCC.exe NC_Tool_List.iss`.
  - Setup EXE SHA-256: 08BFD4EA290B221B5AEE432EAE2454825F3BBCF8BAD4AA0031AE9F63F7666063 (78.2 MB)
  배포: NAS `\\192.168.0.210\docker\SumPath_License_Server\updates`에 넣으면 v2.3.3 PC는 시작 시 업데이트 권장 창이 뜬다.
- 서명 상태: 미서명(기존과 동일).

### 2026-11-09 (v2.3.3)

- Version: 2.3.2 → 2.3.3 (라이선스 서버 v1.1.0, 발급 프로그램 v1.4.2 그대로)
- Release/build date: 2026-11-09
- Summary: 사용자 요청 3가지. 상세·측정값은 `v2.3.3_PLAN.md`(D-1~D-5 모두 [추천] 승인).
  1. **파일 변경 감지**: 읽은 파일(합쳐 읽은 파일 모두)을 `QFileSystemWatcher`로 지켜보고, 0.5초 뒤 다시 읽어 내용이 실제로 다를 때만
     "다시 불러올까요?"([새로고침]/[무시])를 묻는다. 커서 줄·화면 위치·공정 필터 선택·소재 설정은 유지. 편집 중 저장 안 한 수정이 있으면 경고 문구를 덧붙임.
     [무시]한 내용은 다시 묻지 않음, 앱이 직접 저장한 변경은 묻지 않음, 지워지면 상태 표시줄에만 안내, NAS용으로 창 활성화 때 수정 시각·크기도 확인.
  2. **PG 매칭 [실시간 형상]**(정지 옵션 줄의 체크박스, 소재 적용 시에만 켜짐, 설정 저장): 재생·방향키로 커서 위치까지 소재를 이어 깎는다.
     메쉬는 초당 최대 5번(안전 모드 2번), 계산이 늦으면 재생이 기다림, 배속 상한 밀링 200x / 5축·경사면·선반 50x(속도 표시 주황색).
     복셀 소재는 재생 중 거칠게 그리고 멈추면 원래 품질로(`nc_sim3d.VoxelStock.display_mesh(quads_max=)`), 다음 갱신은 지난 갱신 시간의 2배 이상 뒤.
  3. **경로선 규칙**: '가공 경로 선 표시'를 꺼도 공정 필터에서 **일부 공정만** 고르면 그 공정 경로선(PG 매칭 궤적 포함)을 보인다. 전체 선택이면 옵션대로.
- Open source software: 변경 없음.
- Verification: `python -m pytest tests` (빌드 venv) → 812 passed, 1 failed, 2 skipped. 실패는 기존과 같은 이 PC 장비 설정 의존
  `test_switching_to_lathe_changes_table_schema_and_machine`. 신규 `tests/test_v233_live_reload.py` 17개(이어 붙이기, 변경 감지/무시/수정 시각만 바뀜/자체 저장/
  편집 중/삭제·재생성/합친 파일/예제, 경로선 규칙·PG 궤적, 실시간 형상 앞·뒤 결과 = 새로 계산한 결과, 메쉬 갱신 간격, 복셀 거친 메쉬, 배속 상한·계산 대기, 체크박스).
  실제 창: `K10M41017…O1017.NC` 실시간 형상 재생(1000x 선택 → 200x 주황 표시, 드릴 구멍이 커서까지 깎임), 옵션 끈 채 공정 03만 선택 시 경로선 표시 확인.
  dist exe 기동 12초 뒤 실행 중(파일 버전 2.3.3.0).
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.3.3.exe`.
  `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` → `ISCC.exe NC_Tool_List.iss`.
  - Setup EXE SHA-256: E2F7FFEC0CCBE4BC213C7599F1C81538F9E970F6057639B056FC8B01913ACC2D (78.2 MB)
  배포: NAS `\\192.168.0.210\docker\SumPath_License_Server\updates`에 넣으면 v2.3.2 PC는 시작 시 업데이트 권장 창이 뜬다.
- 서명 상태: 미서명(기존과 동일).

### 2026-11-05 (v2.3.2)

- Version: 2.3.1 → 2.3.2 (라이선스 서버 v1.1.0, 발급 프로그램 v1.4.2 그대로)
- Release/build date: 2026-11-05
- Summary: 사용자 요청 — 밀링 툴리스트 일치성 확인. 상세는 `v2.3.2_PLAN.md`(D-1~D-5 모두 (a) 승인). **밀링만**, 선반은 다음에 따로 정한다.
  1. **S값**: 공구 블록(`M6 Tn` ~ 다음 `M6`)의 `M3`/`M4` 줄 S값을 그 블록 SPINDL 주석과 비교(같은 공구를 다른 회전수로 다시 쓰는 경우 블록별 비교,
     1rpm 미만 차이는 같음). 다르면 **SPINDL 칸 붉은색** + 툴팁 `프로그램 S300 (22, 28행) / SPINDL 1500`. [수정]으로 SPINDL을 고치면 다시 비교.
  2. **T ↔ H**: `G43`(`G43.4`/`G43.5` 포함) 줄의 H번호가 T번호와 다르면 **NO 칸 붉은색** + 툴팁 `T03 블록에서 H04 사용 (7행)`.
     `G28 … H0.` 등 다른 줄의 H는 보지 않고, `G43 H`가 없는 공구는 표시하지 않는다.
  3. 표 위 공구 개수 옆에 `S값 불일치 n · H번호 불일치 m`(붉은 글씨), PDF 출력에도 같은 칸을 붉은색으로 표시.
  샘플 점검: `K10M41017…O1017.NC` T11(SPINDL 1500 / S300), `5ax-A To C.nc` 두 번째 T4(3800 / S10000), `O3210.NC` T2·T3 불일치 발견, H 불일치는 없음.
- Open source software: 변경 없음.
- Verification: `python -m pytest tests` → 795 passed, 1 failed, 2 skipped. 실패는 기존과 같은 이 PC 장비 설정 의존
  `test_switching_to_lathe_changes_table_schema_and_machine`. 신규 `tests/test_spindle_h_check.py` 21개(일치/불일치, M4·`G97S900M3`·M30 구분,
  반올림, 블록별 비교, 첫 M6 이전 무시, G43.4/G43.5·G28 H0·G49, 선반 제외, 실제 샘플 4개, PDF, 화면 붉은색·개수·[수정] 재비교).
  실제 화면: `K10M41017…O1017.NC`를 열어 T11 SPINDL 붉은색, "S값 불일치 1 · H번호 불일치 0" 확인. dist exe 기동 12초 뒤 실행 중(파일 버전 2.3.2.0).
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.3.2.exe`.
  `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` → `ISCC.exe NC_Tool_List.iss`.
  - Setup EXE SHA-256: 6E5D497810462AE6DC3399C27A4849C7F73B9C3FAF4A481EB517BAED303022E7 (78.2 MB)
  배포: NAS `\\192.168.0.210\docker\SumPath_License_Server\updates`에 넣으면 v2.3.1 PC는 시작 시 업데이트 권장 창이 뜬다.
- 서명 상태: 미서명(기존과 동일).

### 2026-11-05 (v2.3.1 + 라이선스 서버 v1.1.0)

- Version: 2.3.0 → 2.3.1, 라이선스 서버 1.0.0 → 1.1.0 (발급 프로그램 v1.4.2 그대로)
- Release/build date: 2026-11-05
- Summary: 사용자 요청 4가지. 상세는 `v2.3.1_PLAN.md`(D-1 a, D-2 b, D-3 b, D-4 a, D-5 승인).
  1. **등록 창 글자 잘림**: `setFixedWidth(460)` 때문에 버튼 글자·PC 코드 앞자리가 잘렸다 → 최소 폭(글자 폭 기준)만 두고,
     PC 코드 칸·버튼은 글자 폭만큼 최소 폭, 버튼 두 줄([라이선스 파일 등록...] [라이선스 서버 연결...] / [종료]). About도 고정 폭 520 → 최소 폭.
  2. **서버 업데이트 배포 + 시작 시 감지**: 서버 `updates` 폴더(NAS `\\192.168.0.210\docker\SumPath_License_Server\updates` → 컨테이너 `/updates:ro`)의
     최고 버전 `NC_Tool_List_Setup_vX.Y.Z.exe`를 `GET /api/v1/update`(버전·크기·SHA-256)와 `GET /api/v1/update/download/{file}`로 배포, 관리 화면에 "배포 중인 업데이트" 표시.
     앱은 시작 1.5초 뒤 백그라운드로 서버(주소가 있으면) → 공유 폴더 순으로 확인(신규 `app_update.py`), 새 버전이면 "업데이트 권장" 창
     [지금 업데이트]/[나중에]. 지금 업데이트 → 진행률 창으로 내려받고 크기·SHA-256 확인 → 설치 마법사 실행 후 앱 종료. [나중에]는 다음 시작 때 다시 묻는다.
     About [업데이트 확인]도 서버 배포를 같이 본다. `.iss` 변경 없음.
  3. **서버 > 로컬**: 서버 주소가 있는 PC는 서버를 먼저 묻는다. 사용권을 받으면 로컬 `license.lic` → `license_released.lic`(보관),
     exe 옆 `license.lic`는 상태 파일에 해제 표시. 서버 거부(차단·좌석 없음·만료)면 로컬로 돌아가지 않고, 연결 불가 + 저장된 사용권(7일) 만료일 때만
     보관본을 비상용으로 쓴다. 서버 연결 해제(About에서 주소 비우기) 시 복원. About에 "로컬 라이선스: 해제됨 (서버 라이선스 사용 중)".
     서버 주소가 없는 PC는 이전과 같다(로컬 → 체험판).
  4. **장기 미접속 PC 좌석 자동 회수 30일 → 100일**(서버 기본값·compose·`.env.example`·문서).
  가이드 PDF(`docs/license_guide/`) 갱신: 판정 순서, 등록 창 그림, About 그림, 관리 화면 그림, 업데이트 배포, 100일.
- Open source software: 변경 없음(앱은 표준 라이브러리 urllib/hashlib/threading만 추가 사용, 서버는 기존 FastAPI `FileResponse`).
- Verification: `python -m pytest tests` → 778 passed, 1 failed, 1 skipped. 실패는 기존과 같은 이 PC 장비 설정 의존
  `test_switching_to_lathe_changes_table_schema_and_machine`(HEAD에서도 동일하게 실패 확인). 신규: 서버 우선 6개, 업데이트 배포 4개 + HTTP 왕복,
  `tests/test_auto_update.py` 11개, 등록 창 잘림(기본·1.5배 글꼴) 1개.
  실제 확인: 로컬에 서버 1.1.0을 띄우고 `updates`에 v2.3.0·v2.3.1 설치 파일을 넣은 뒤 앱을 v2.3.0으로 실행 → 시작 시 "업데이트 권장
  (새 버전 v2.3.1, 현재 v2.3.0)" 표시 → [지금 업데이트] → 82,038,324바이트 다운로드·SHA-256 일치 → 설치 파일 실행 호출 + 앱 종료 요청.
  dist exe 기동 12초 뒤 실행 중(파일 버전 2.3.1.0).
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.3.1.exe`.
  `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean`(`app_update` hidden import 추가) → `ISCC.exe NC_Tool_List.iss`.
  - Setup EXE SHA-256: BBABB5FC77B75BA0D467B2C42EAE4C7A6B44E14F502399970187D7BE58826EDE (78.2 MB)
- NAS 반영: `license_server/` 새 파일 복사(`data/` 유지) → `updates` 폴더 확인 → `.env`에 `SUMPATH_SEAT_IDLE_DAYS=30`이 있으면 100으로 →
  프로젝트 중지·빌드·시작 → `updates`에 설치 파일 복사. (`DEPLOY_Synology.md` 11장)
- 서명 상태: 미서명(기존과 동일).

### 2026-11-05 (SumPath License Maker v1.4.2 — 앱은 v2.3.0 그대로)

- Version: License Maker 1.4.1 → 1.4.2 (NC_Tool_List 앱 변경 없음)
- Release/build date: 2026-11-05
- Summary: 사용자 보고 "동일해 — 문제 파악 후 새 빌드". v1.4.1의 경고 창으로도 막지 못했다: zip을 새 폴더
  (USB의 `SumPath_License_Maker_v1.4.1`, OneDrive 문서)에 풀면 키가 없고, 화면의 [새 서명 키 생성]이 그 폴더를 쓰려면
  눌러야 하는 버튼처럼 보여 눌렀다 → 앱과 맞지 않는 새 키가 그 폴더에 생겨 발급이 막혔다(이날 같은 경로로 새 키 3개 생성,
  앱과 맞는 키는 USB `F:\Licenser\Sum Path_License Maker\signing_key.pem` 하나뿐).
  1. **기존 키 자동 찾기**(`key_location()` / `find_app_matching_key()`): exe 옆에 앱과 맞는 키가 없으면 exe 상위 폴더,
     시스템 드라이브가 아닌 로컬/이동식 드라이브(USB, 3단계까지), 기존 `%APPDATA%`에서 **앱 공개키와 일치하는** `signing_key.pem`을 찾아
     복사 없이 그 자리에서 쓴다(OneDrive 등에 개인키가 복사되지 않음). 맞지 않는 키는 건너뛴다. 발급 기록·발급 파일도 그 키 폴더에 쌓인다.
     화면: "자동 연결 — 앱과 일치하는 기존 키를 찾아 그 자리에서 사용 중(복사하지 않음)". 이 PC에서 OneDrive/USB 새 폴더 모두 0.03초에 찾음.
  2. **[새 서명 키 생성] 버튼 제거** → [기존 서명 키 다시 찾기 (USB 등)](USB를 나중에 꽂았을 때). 새 키는 앱을 다시 빌드할 때만 필요하므로
     명령줄 `SumPath_License_Maker.exe --new-key <경로>`로만 만든다(이미 있으면 덮어쓰지 않음, 공개키 출력).
  서명 방식·키 파일 이름·앱 공개키(`98325d41…`)는 그대로. exe 옆 키가 앱과 맞으면 이전처럼 그 키를 쓴다(찾지 않음).
- Open source software: 변경 없음.
- Verification: `tests/test_license.py` 91 passed(신규 `LicenseMakerFindExistingKeyTests` 6개: USB에서 맞는 키 찾기·잘못된 키 무시·복사 안 함,
  exe 옆 맞는 키 우선, 키 없음, 생성 버튼 없음, 다시 찾기, `--new-key` 덮어쓰기 금지). 테스트 중에는 실제 드라이브를 찾지 않는다(`tests/conftest.py`).
  빌드한 exe를 키 없는 새 폴더 / 잘못된 키가 있는 새 폴더에서 실행 → 둘 다 USB 키를 자동 연결, "서명 키 준비됨(현재 앱의 공개키와 일치)".
- Installer/package status: **생성 완료**. `installer\SumPath_License_Maker_v1.4.2.zip`. USB `F:\Licenser\Sum Path_License Maker\`에 배포(v1.4.1은 `_old_v1.4.1`로 보관).
  - Maker v1.4.2 ZIP SHA-256: 160E1D38F5EF7A4B9E7FECFB8BC44DBDA9692B8C600E4659401DC33C96BC4BD1 (39.4 MB)
  - Maker v1.4.2 EXE SHA-256: 1FA8CD059B1E23F404821015FD0E0497BD517145E2C6E070DF2A0F5E2C024619
- 서명 상태: 미서명(기존과 동일).

### 2026-11-05 (SumPath License Maker v1.4.1 — 앱은 v2.3.0 그대로)

- Version: License Maker 1.4.0 → 1.4.1 (NC_Tool_List 앱 변경 없음, v2.3.0 설치본 그대로 유효)
- Release/build date: 2026-11-05
- Summary: 사용자 보고 "서명키 생성 시 동일 폴더로 연결되어 다시 동일 현상(공개키 불일치)".
  키 없는 폴더(USB 키 옆이 아닌 곳)에 v1.4.0을 풀어 실행하면 `%APPDATA%`로 넘어가고, [새 서명 키 생성]이 확인 없이
  `%APPDATA%`에 앱과 맞지 않는 새 키를 만들었다. 그 뒤로 키 없는 복사본은 모두 그 키를 잡아 "공개키와 일치하지 않습니다"가 떴다.
  1. [새 서명 키 생성]은 키가 있든 없든 항상 경고(기본값 '아니요') — 새 키로 발급한 라이선스는 현재 앱에서 통과되지 않음을 알린다.
  2. 새 키는 `%APPDATA%`가 아니라 이 exe 폴더에 만든다(`generate_signing_key(path)`, 기본 `portable_dir()`).
  3. 키가 없을 때 안내: "signing_key.pem이 있는 USB 폴더에 exe + _internal을 복사해 실행 / 외부 키 불러오기"를 먼저 보여 준다.
  서명 방식·키 파일 이름·포터블 인식(`maker_dir()`)·앱 공개키(`98325d41…`)는 그대로.
  테스트 격리: 발급 프로그램 테스트가 실제 `%APPDATA%\SumPath License Maker`에 발급 기록을 남기던 문제를 `tests/conftest.py`에서 막았다.
- Open source software: 변경 없음.
- Verification: `tests/test_license.py` 87 passed(신규 `LicenseMakerGenerateKeyGuardUiTests` 2개: 경고에서 '아니요' → 어디에도 키 없음, '예' → exe 폴더에만 생성).
  USB 원래 폴더(`signing_key.pem` 옆)에서 실행해 "서명 키 준비됨(현재 앱의 공개키와 일치) · 포터블 모드" 확인.
- Installer/package status: **생성 완료**. `installer\SumPath_License_Maker_v1.4.1.zip`(빌드 venv, cryptography 44.0.0).
  - Maker v1.4.1 ZIP SHA-256: 5AF3AC5695963D8D338BBEAFB7725BF24FAB3075F64BCD5FA34E424DA042CBE0 (39.3 MB)
  - Maker v1.4.1 EXE SHA-256: EBD957169214F47797576589AF5AFCF049D2C73F85E195539790A09B429F3516
- 서명 상태: 미서명(기존과 동일).

### 2026-11-05 (v2.3.0)

- Version: 2.2.9 → 2.3.0 (새 번호 규칙)
- Release/build date: 2026-11-05
- Summary: v2.2.8에서 따로 만들어진 두 "v2.2.9"를 하나로 합쳤다. 상세는 `v2.3.0_PLAN.md`.
  1. Windows 로컬 v2.2.9(10-28, 소재 설정 STOCK SIZE 주석 연동 — 아래 내부 빌드 기록)
  2. GitHub v2.2.9(11-05, 서버 라이선스 겸용·버전 규칙·홍보영상 생성기·Git 동기화 규칙 — 아래 v2.2.9 기록)
  코드는 자동 병합(겹치는 파일 없음), 문서 충돌만 정리. 기능 변경 없음. GitHub v2.2.9 설치본은 만들지 않고 v2.3.0으로 바로 낸다.
  10-28 로컬 v2.2.9 설치본(SHA `42F2D8FE…`)은 서버 라이선스가 없는 내부 빌드로, v2.3.0이 대체한다.
  병합 후 Windows 테스트에서 찾아 고친 것(앱 동작 변경 없음):
  - `license_server/core.py`: `with sqlite3.connect(...)`는 commit/rollback만 하고 연결을 닫지 않는다 → `_connect()`를 닫는 컨텍스트 매니저로.
    Windows에서 DB 파일이 잠겨 `tests/test_license_server.py` 16개가 실패했다(Linux 컨테이너에서는 증상 없음, 연결 누수만).
  - `tests/test_license.py` 등록 창 테스트: 고정 날짜(2026-09-01, 30일) 라이선스가 10-01부터 만료로 거부돼 `exec_()`가 멈췄다
    (v2.2.9 기록의 "Linux에서 모달 창에서 멈춤"의 실제 원인) → 오늘 시작 라이선스로 만든다.
- Open source software: 변경 없음(라이선스 서버 컨테이너 전용 패키지는 v2.2.9 기록과 같음). 발급 프로그램은 cryptography 44.0.0 포함(기존과 같음).
- Verification: `python -m pytest tests` (빌드 venv `C:\dev\nc_build_venv` + 테스트용으로 cryptography/fastapi/uvicorn/httpx를 임시 경로에 설치, 빌드 venv는 변경 없음)
  → 751 passed, 1 failed, 1 skipped. 실패는 기존과 같은 이 PC 장비 설정 의존 `test_switching_to_lathe_changes_table_schema_and_machine`.
  서버 라이선스 20개, 라이선스 85개(등록 창 UI 4개 포함), STOCK SIZE 9개, bump_version 3개 통과.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.3.0.exe`, `installer\NC_Tool_List_Portable_v2.3.0.zip`, `installer\SumPath_License_Maker_v1.4.0.zip`.
  `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` → `ISCC.exe NC_Tool_List.iss`, 포터블은 dist 폴더 압축.
  발급 프로그램: 빌드 venv에 cryptography가 없어 `PYTHONPATH=<cryptography 설치 경로>`로 `SumPath_License_Maker.spec` 빌드(없으면 PyInstaller가 ed25519 hidden import 오류를 내고 깨진 exe를 만든다).
  같은 날 빌드 venv에 `cryptography==44.0.0`을 설치했다 — 다음부터는 `python -m PyInstaller SumPath_License_Maker.spec --noconfirm --clean`만 하면 된다
  (앱 `NC_Tool_List.spec` 빌드는 cryptography를 쓰지 않아 영향 없음). 발급 프로그램의 서명 키·서명 방식·포터블(USB) 동작은 v1.3.0과 같다:
  exe 옆에 `signing_key.pem`이 있으면 그 폴더(USB)를 쓰고, 앱 공개키 `98325d41…`도 그대로다. 배포 zip에는 키/발급 기록이 들어 있지 않다.
  dist exe 둘 다 기동해 12초 뒤에도 실행 중 확인(앱: 파일 버전 2.3.0.0, 이 PC는 라이선스가 없어 등록 창 표시 / 발급 프로그램: 창 제목 `SumPath License Maker v1.4.0`).
  - Setup EXE SHA-256: 890C0E2BF46682760F66B3675A432B84B378A54A0B7B80AC4ACB1936B3D1B1DF (78.0 MB)
  - Portable ZIP SHA-256: D5F77B18A74000252338358D8A9DA16828E7C677C4770920D9906299E57A6E4D (109.4 MB)
  - App EXE SHA-256: 348B8A07677C580389B5197D6DA45DEC999072B8FD3B2628F522ED3411A79C74
  - Maker v1.4.0 ZIP SHA-256: 44EB6B25CDB2BDF5AD148AF9A246DE0878196D69F82B9B1F7FBC40028D0F5E4A (39.3 MB)
  - Maker v1.4.0 EXE SHA-256: 5B7E70936E0D270E429537E888F56F8F4E51203A57E036DCC74E62AE9BFE9CD3
- 서명 상태: 미서명(기존과 동일).

### 2026-11-05 (v2.2.9)

- Version: 2.2.8 → 2.2.9 (새 번호 규칙: 다음은 2.3.0)
- Release/build date: 2026-11-05
- Summary: 사용자 요청 "업데이트 규칙: 0.0.0 단위에서 10이 되면 다음으로" + "TSERP 서버 라이선스 방식과 로컬 라이선스 방식 겸용". 상세는 `v2.2.9_PLAN.md`.
  1. **서버 라이선스(신규)**: NAS 컨테이너 `license_server/`(FastAPI + SQLite, 포트 8765)가 좌석 수만큼 PC에 서명된 사용권을 준다.
     서버는 처음 기동 때 자기 Ed25519 키를 만들고 그 공개키에서 서버 ID를 계산한다. 발급 프로그램이 서버 ID·좌석 수로 서버 라이선스를 서명하고,
     앱은 서버 라이선스 → 서버 ID ↔ 서버 키 → 사용권 서명 → PC 코드 → 기한을 오프라인으로 검증한다(공유 비밀 없음).
     오프라인 7일 허용, 30일 미접속 PC 좌석 자동 회수, 관리 화면(`http://NAS:8765`)에서 좌석 해제/차단/서버 라이선스 등록. 배포: `license_server/DEPLOY_Synology.md`.
  2. **겸용 판정 순서**: 로컬 `.lic`(유효하면 서버에 묻지 않음) → 서버 라이선스 → 30일 체험판. 서버가 명시적으로 거부하면 저장된 사용권을 지운다.
  3. **앱 UI**: 등록 창에 [라이선스 서버 연결...], About 라이선스 묶음에 [라이선스 서버 설정...](빈 값 = 해제)과 방식(로컬/서버) 표시.
     서버 주소는 `%PROGRAMDATA%\NC Tool List\license_server.json`(또는 exe 옆 `license_server.json`, 환경변수 `SUMPATH_LICENSE_SERVER`).
  4. **발급 프로그램 v1.4.0**: '서버 라이선스' 탭(서버 ID + 좌석 수), 확인 탭이 서버 라이선스도 표시. 서버 라이선스를 PC에 등록하려 하면 안내 후 거부.
  5. **버전 규칙**: 신규 `bump_version.py`(위 Version numbering rule).
- Open source software: 앱 변경 없음(표준 라이브러리 urllib/socket). 라이선스 서버 컨테이너 전용: FastAPI 0.115.6, Uvicorn 0.34.0, cryptography 44.0.0(python:3.12-slim).
- Verification (Linux 작업 환경, offscreen Qt): 신규 `tests/test_license_server.py` 20개(실제 uvicorn HTTP 왕복 포함), `tests/test_bump_version.py` 3개 통과.
  기존 `tests/test_license.py` 81개 통과 — `LicenseRegistrationDialogUiTests` 4개는 이 Linux 환경에서 v2.2.8 원본 코드로도 모달 창에서 멈춰 제외했다(Windows에서 재확인 필요).
- Installer/package status: **미생성** — 이 작업 환경이 Linux라 PyInstaller/Inno Setup 빌드를 하지 못했다. Windows 빌드 PC에서
  `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` → `ISCC.exe NC_Tool_List.iss`로 `NC_Tool_List_Setup_v2.2.9.exe`를 만든다.
  발급 프로그램은 `SumPath_License_Maker.spec`으로 v1.4.0 재빌드. 라이선스 서버는 NAS에서 Container Manager가 빌드한다.
- Git: `master`(메인)와 GitHub 기본 브랜치 `agent/drag-drop-installer`가 갈라져 있던 것(#34 홍보영상은 기본 브랜치에만, #35는 master에만)을
  이 버전에서 하나로 합쳤다 — v2.2.9를 `master`에 병합하고 기본 브랜치를 같은 커밋으로 맞췄다. 같은 날 Git 동기화 규칙(`CLAUDE.md`)과
  Windows용 `git_sync.bat` / `git_publish.bat`, 1회 정리·빌드 절차 `GIT_SYNC_PLAN.md`를 추가했다.
- 서명 상태: 미서명(기존과 동일).

### 2026-10-28 (v2.2.9 내부 빌드 — STOCK SIZE, v2.3.0으로 대체)

- Version: 2.2.8 -> 2.2.9
- Release/build date: 2026-10-28
- Summary: 사용자 요청 "Viewer 소재 설정에서 프로그램 상단 주석 STOCK SIZE(T W L)의 값을 가져오고, 없으면 기존대로 입력". 상세는 `v2.3.0_PLAN.md` 부록 A(D-2~D-4 추천안 승인, D-1 실제 주석 `(STOCK SIZE : T50 W95 L385)`).
  1. `nc_sim.parse_stock_size_comment()`: 첫 공구 교환/이동 전(최대 200줄)의 `(STOCK SIZE ...)` 주석에서 T/W/L을 읽는다. T/W/L 글자 또는 숫자 3개(T,W,L 순서). 못 읽거나 0 이하면 None. `STOCK SPEC` 주석은 무시.
  2. 소재 설정 창(밀링): 열 때 주석 값으로 T/W/L 칸을 채우고 `NC 주석에서 가져옴` 안내 + `주석 값 다시 불러오기` 버튼. 같은 프로그램에서 고친 값은 유지, 프로그램(주석 값)이 바뀌면 다시 채움. [적용]은 사용자가 누른다. 주석 값 그대로면 QSettings에 치수를 저장하지 않는다. 주석이 없으면 이전과 동일. 선반 창은 변경 없음.
- Open source software: 변경 없음.
- Verification: `python -m pytest` (빌드 venv) -> 669 passed, 1 failed(이 PC 저장 장비 설정 의존 `test_switching_to_lathe_changes_table_schema_and_machine`, 기존과 동일), 60 skipped. 신규 테스트 `StockSizeCommentTests` 4개 + 소재 창 5개 통과.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.2.9.exe`, `installer\NC_Tool_List_Portable_v2.2.9.zip`.
  `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` → `ISCC.exe NC_Tool_List.iss`, 포터블은 dist 폴더 압축. dist exe를 기동해 12초 뒤에도 실행 중임을 확인.
  - Setup EXE SHA-256: 42F2D8FEE895FB64638AEC91AE030DB284451EEE6E1CE50341EF3E8FDB74480B
  - Portable ZIP SHA-256: 8120DE38616EC3F9CC5748F76F8A9B348E9AD97FFB38439E8BF86484F2015D88
  - App EXE SHA-256: 09EDE46CE6BF30DFB4DFF6628E3D1DD8C0608C4BDB97EF8C907CCC415F4C50E4
  - Setup 77.9 MB / Portable 109.4 MB.

### 2026-10-28 (v2.2.8)

- Version: 2.2.7 → 2.2.8
- Release/build date: 2026-10-28
- Summary: 사용자 요청 "UI 전면 개편(기능·코드 유지, 버튼 위치 조정 허용, CAM 툴패스 뷰어 참고, 버튼에 기능 아이콘) + Viewer 툴패스 선 굵기 설정". 상세는 `v2.2.8_PLAN.md`(D-1~D-4 추천안 승인).
  1. **제목 줄**: [제목][프로그램 번호] … [설정][도움말][About][다크모드]. 보조 버튼은 아이콘+글자.
  2. **아이콘 툴바(신설)**: 제목 줄 아래 한 줄에 [파일 열기·PG ADD·예제·지우기] | [편집 모드·저장·비밀번호] | [Tool List] | [툴리스트 산출·Viewer]. 아이콘 위·글자 아래, 묶음은 세로 구분선.
     왼쪽 패널의 버튼 줄과 편집 버튼은 이 툴바로 옮겼다. 연결 함수·위젯 속성 이름은 그대로.
  3. **아이콘**: 신규 `ui_icons.py` — 외부 이미지·아이콘 세트 없이 QPainter로 일반 기호만 직접 그린다(라이선스 문제 없음, 설치 자원 증가 없음). 테마를 바꾸면 테마 색으로 다시 그린다.
     검색 줄(이전 공구/다음 공구/문자 검색/검색), 공정 필터(Reset/전체/해제/소재), 공구 리스트(삭제/수정/행 추가/이름 경우의 수/PDF 출력/표 복사), 선반 드래그줌에 아이콘.
     (1차 빌드에서 전체/해제를 아이콘만 뒀다가, 사용자 요청으로 글자를 되살렸다 — 아래 6번.)
  4. **⚙ 설정 창(신설, 모달 아님)**: 툴패스 선 굵기 드롭다운 10~100%(10% 단위, 굵기별 미리보기 선, 기본 90% = 이전 굵기). 10% = 1px, 90% = 이전 굵기, 100% = 1.1배로 10단계가 모두 다르게 보인다.
     경로를 다시 계산하지 않고 정적 경로·재생 궤적 굵기만 바꾸며 PC별로 저장(`toolpath_line_width_pct`). 3D 화면 위에 있던 마우스 감도·방향 큐브 크기 슬라이더를 이 창으로 옮겼다(저장 키·Alt+휠 연동 그대로). "기본값으로" 버튼.
  6. **수정 요청 반영(같은 2.2.8)**: (a) 공정 필터 `전체`/`해제`에 글자를 되살리고(아이콘+글자), 줄 라벨을 `공정 필터`로 줄였다(원래 이름은 툴팁).
     화면 배율이 크면(150%) 고정 최소 폭 520px에 이 줄이 안 들어가 버튼 글자가 잘렸으므로, 프로그램 패널 최소 폭을 실제 필요한 폭으로 늘린다(100% 배율은 520px 그대로).
     (b) 시작은 처음부터 최대화: `main()`이 `show()` 대신 `showMaximized()`로 띄우고, 0.3초 뒤 실제로 최대화됐는지 한 번 더 확인한다(바로가기/설치 직후 실행 등 Windows가 첫 창 상태를 덮어쓰는 경우 대비).
  5. 테스트 인프라: `tests/conftest.py`에서 GL 안전 모드 카운터를 끈다. 한 파일만 돌리면 사용자의 실제 `viewer_gl_unsafe.flag`가 올라가 앱이 안전 모드로 떨어지던 문제(개발 중 실측, 플래그는 삭제해 원복).
- Open source software: 변경 없음.
- Verification: `python -m pytest` (빌드 venv) → 659 passed, 2 failed, 60 skipped. 신규 `tests/test_ui_refresh.py` 28개 통과. 옛 배치를 고정한 테스트 2개(`test_v142_ui_layout_defaults_and_machine_settings_panel`,
  `test_top_caption_removed_and_top_bar_buttons_left_aligned`)와 최소 폭 단언(같음 → 이상), `main()` 소스 검사(`window.showMaximized()`)를 고쳤다.
  실패 2건은 v2.2.7과 같은 환경 의존 테스트: `test_switching_to_lathe_changes_table_schema_and_machine`(저장된 장비 설정), `test_handoff_returns_false_when_no_instance_is_running`(이 PC에서 설치본이 실행 중).
  실제 창(라이트/다크, 툴리스트/Viewer, 설정 창·드롭다운)을 캡처해 확인했다.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.2.8.exe`, `installer\NC_Tool_List_Portable_v2.2.8.zip`.
  `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` → `ISCC.exe NC_Tool_List.iss`. 1차 빌드 dist exe는 기동해 OpenGL 초기화(Intel Iris Plus)를 확인했다.
  수정 반영 재빌드는 설치본이 실행 중이라(단일 인스턴스 핸드오프) dist exe 기동 확인을 하지 못했다. 빌드는 numba / llvmlite 포함.
  - Setup EXE SHA-256: FD190CE369E755A53EF03802C92A0FF8BB75F212000E8AEB97DB10EDA184047C
  - Portable ZIP SHA-256: B69156EB77AF19D66B076F0CCC0601328ECCFE97EA93CCA52A7097969056B6E5
  - App EXE SHA-256: 36FDF7525E21E0670517B26BD5AFDDDBA5C462B611A6422877F05C8B2B28F6A6
  - Setup 77.9 MB / Portable 109.3 MB(압축 해제 합계는 v2.2.7과 같은 284.1 MB — 폴더 항목 수와 압축 차이).
- 서명 상태: 설치본과 앱 실행 파일 모두 미서명이다(기존과 동일).

### 2026-10-28 (v2.2.7)

- Version: 2.2.6 → 2.2.7
- Release/build date: 2026-10-28
- Summary: 사용자 요청 "편집 모드(비밀번호) + NC 코드 색 표시 + 수정 즉시 반영, 앱 시작은 항상 읽기 모드". 상세는 `v2.2.7_PLAN.md`.
  1. **편집 모드**: 프로그램 입력창 위 `편집 모드` 토글 → 비밀번호(기본 1234). 새 비밀번호는 PBKDF2-SHA256(+salt) 해시로 `%APPDATA%\NC Tool List\app_settings.json`의 `edit_password`에 저장
     (키를 지우면 1234로 초기화). 앱은 어떤 경로로 시작해도 읽기 모드이며 상태를 저장하지 않는다. 저장(Ctrl+S)은 원래 인코딩(UTF-8/BOM/CP949)·줄바꿈을 유지하고 `.bak`을 남긴다.
     저장 안 한 변경이 있으면 끄기/파일 열기/종료 때 저장·저장 안 함·취소를 묻는다. 비밀번호 변경은 편집 모드 안에서만 가능.
  2. **즉시 반영**: 편집 모드에서 입력이 0.4초 멈추면 툴리스트(표/공구 수/출력 정보)와 공구 패스(Viewer 모드)를 다시 만든다. 재생 중이면 먼저 멈춘다. 표에서 직접 고친 내용이 있으면 사라진다고 먼저 묻는다.
  3. **NC 코드 색**: G0 빨강/G1 초록/G2 파랑/G3 보라/사이클 갈색은 다음 색 코드(또는 G80·M30·%)까지 줄을 넘어 이어진다. 스핀들(S, M3/4/5/19) 노랑, M8/M9 주황은 그 글자만. 주석은 색 없음.
     라이트/다크 테마별 색, 편집창 배경·현재 줄 배경 모두에서 대비 4.5 이상(라이트 스핀들은 가독성 때문에 계획의 #8a6d00 대신 #7a6000). 6만 줄 하이라이트 0.23초.
  4. **파일 읽기**: UTF-8(BOM 포함)/CP949를 구분해 읽는다(이전에는 CP949 한글이 깨져 보였다). 화면 표시는 UTF-8 파일에서 변함없다.
- Open source software: 변경 없음(표준 라이브러리 hashlib/hmac 사용).
- Verification: `python -m pytest` (빌드 venv) → 631 passed, 2 failed, 60 skipped. 신규 `tests/test_edit_mode.py`, `tests/test_nc_highlight.py` 61개 통과.
  실패 2건은 이번 변경과 무관한 환경 의존 테스트: `test_switching_to_lathe_changes_table_schema_and_machine`(저장된 장비 설정, v2.2.6부터 동일),
  `test_handoff_returns_false_when_no_instance_is_running`(이 PC에서 NC_Tool_List.exe가 실행 중이라 핸드오프가 True).
  offscreen 환경에는 글꼴이 없어 글자 색은 화면 캡처로 못 봤고, 서식은 하이라이터 단위 테스트로 확인했다. 실제 화면 확인은 설치 후 필요.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.2.7.exe`, `installer\NC_Tool_List_Portable_v2.2.7.zip`.
  `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` → `ISCC.exe NC_Tool_List.iss`. 이 PC에 앱이 이미 실행 중이라 단일 인스턴스 때문에 dist exe 기동 확인은 하지 못했다.
  - Setup EXE SHA-256: 6CE3FF0E318B3502A7A9D68C5120ACE438C771830132A622689228A5E3BFF656
  - Portable ZIP SHA-256: EA5CF4F10C3873F6F944A3349CD71738EA98D1B0CE2A3B42FC4F0BFBE1E062BA
  - App EXE SHA-256: 4BCAB791B662D2F2A120316E162D39DC63DCE4A864D657982181E4B85D83F80D
  - Setup 81.7 MB / Portable 117.3 MB.
- 서명 상태: 설치본과 앱 실행 파일 모두 미서명이다(기존과 동일).

### 2026-10-28 (v2.2.6)

- Version: 2.2.5 → 2.2.6
- Release/build date: 2026-10-28
- Summary: 사용자 요청 "공구 번호는 M6 Tn, SO는 공구 정보 주석 `(SO nn ...)`을 기준으로, 공구명 뒤 [SO]와 다르면 붉은색 강조".
  1. **주석 SO 기준**(`parse_program`, 밀링): 공구 정보 주석의 `(SO 90.000000 GL ...)` 값을 SO로 쓴다. 주석 SO가 없으면 공구명 뒤 `[SO nn]`를 그대로 쓴다(이전 프로그램 출력 불변).
  2. **불일치 강조**: 공구명 SO와 주석 SO가 둘 다 있고 숫자로 다르면 주석 SO를 표시하고 화면 표 SO 칸을 붉은색(+툴팁 "공구명 SO 80 / 주석 SO 85")으로,
     PDF는 해당 행 SO 칸 글자를 붉은색으로 출력한다. 같은 공구가 여러 블록에 나오면 어느 한 블록이라도 어긋날 때 강조한다. [수정]으로 SO를 바꾸면 주석 SO와 다시 비교한다.
  3. **공구명 줄 형식 완화**(`TOOL_RE`): 공구명 뒤 `[SO nn]`와 홀더 앞 `T번호`를 선택 항목으로 바꿨다. 이전에는 둘 중 하나라도 없으면 NAME/HOLDER가 모두 비었다.
- Open source software: 변경 없음.
- Verification: `python -m pytest` → 571 passed, 1 failed, 60 skipped (빌드 환경 Python 3.12 venv, `C:\dev\nc_build_venv`). 신규 `tests/test_so_comment.py` 10개 통과.
  실패 1건(`test_switching_to_lathe_changes_table_schema_and_machine`)은 이번 변경과 무관하다 — 변경 전 코드에서도 동일하게 실패하며, 저장된 장비 설정 때문에 '5축 MCT'가 선택되는 환경 의존 테스트다.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.2.6.exe`, `installer\NC_Tool_List_Portable_v2.2.6.zip`.
  `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` → `ISCC.exe NC_Tool_List.iss`. dist exe를 기동해 12초 뒤에도 실행 중임을 확인(파일 버전 2.2.6.0).
  - Setup EXE SHA-256: DC0559F39F2751B12862DA28F734A5712E56756B18D382803303E1F90AE1D5F2
  - Portable ZIP SHA-256: 9FF58718A0CB47D53A2A12FE42A871DBBBD95DF3FF56038CC5F67609022399A0
  - App EXE SHA-256: 40255DB0D94F138B80D1BC21D6113CA9F6BA731FE87C2C96288E4DBAB80781E1
  - Setup 77.9 MB / Portable 109.3 MB.
- 서명 상태: 설치본과 앱 실행 파일 모두 미서명이다(기존과 동일).

### 2026-10-08 (v2.2.5)

- Version: 2.2.4 → 2.2.5
- Release/build date: 2026-10-08
- Summary: 사용자 요청 "PLAN_stock_simulation.md 바탕으로 시뮬레이션 개선 및 G4 휴즈 기능 — G4 X1.0 또는 G4 P1000이면 1초, P500이면 0.5초".
  1. **G4 휴즈 해석**(`nc_viewer_widget.parse_dwell`): 이전에는 `G4 X1.0`의 X를 좌표로 읽어 공구가 X1.0(선반은 지름 1, 반경 0.5)으로
     움직였고, 툴패스와 소재 절삭 시뮬레이션이 그만큼 틀렸다. 이제 G4/G04 블록의 시간 워드는 좌표로 읽지 않는다.
     P=밀리초(P1000=1초, P500=0.5초), X/U=소수점 있으면 초(X1.0·X1.=1초)·없으면 밀리초(X1000=1초), F=초, 워드 없음=0초.
  2. **가공시간**: 휴즈 시간을 공정 시간과 전체 시간에 더한다(그 공정 안, 휴즈 뒤 첫 이동 전에). 경로 없는 구간의 휴즈는 다음 공정에 붙인다.
  3. **PG 매칭 자동 재생**: 휴즈 줄을 건너뛰지 않고 그 줄에서 멈춘 뒤 지령 시간(배속과 무관한 실제 초)만큼 기다렸다가 이어간다.
     일시정지, 방향키 이동, 되감기를 하면 대기가 풀린다.
- 코드 리뷰(`/code-review medium`)에서 반영한 것: `X1.`처럼 소수점으로 끝나는 값, 시간 워드 하나만 지우기(`M98P..` 보존), `G4 F`가 이송속도로
  오인되는 문제, 경로 없는 구간 휴즈의 누적 시간, 위치 이동 시 휴즈 대기 해제.
  반영하지 않은 것: 배속 비례 대기(요청대로 실제 시간), 휴즈 줄 표시 시간(이동 줄과 같이 "줄 완료 시점" 기준), 공구 교체와 같은 줄의 G4 공정 귀속(드문 경우).
- Open source software: 변경 없음.
- Verification: `python -m pytest` → 562 passed, 60 skipped (신규 `tests/test_dwell.py` 13개 — 수정 전 코드에서는 경로 테스트가 실패함을 확인).
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.2.5.exe`, `installer\NC_Tool_List_Portable_v2.2.5.zip`.
  dist exe를 기동해 12초 뒤에도 실행 중임을 확인(파일 버전 2.2.5.0). 빌드는 numba / llvmlite 포함.
  - Setup EXE SHA-256: 0FC65F4664D0BFE9A16178728465F138CBDA22B6FD50B6278215002B6D4A3D57
  - Portable ZIP SHA-256: 41C8F99B71EA4332568AA4C31684FEFA2F06693FD53F85E6764777E957F134D6
  - App EXE SHA-256: 20A4673DA24C2EFB6FF1AC9534DEEE853FE04C6B7099893D4A3BEC077BD8C7CB
  - Setup 77.9 MB / Portable 109.3 MB.
- 서명 상태: 설치본과 앱 실행 파일 모두 미서명이다(기존과 동일).

### 2026-10-06 (v2.2.4)

- Version: 2.2.3 → 2.2.4
- Release/build date: 2026-10-06
- Summary: 체험판 남은 기간이 7일 이하일 때 시작 직후 `AttributeError: 'NoneType' object has no attribute 'get'`
  (`_maybe_show_license_expiry_notice`) 오류 창이 뜨고 확인 시 프로그램이 닫히던 문제 수정. 체험판은 라이선스 파일이 없어
  `status.license`가 None인데 `valid_until`을 읽었다. 체험판이면 남은 일수로 종료일을 계산해 "체험판 만료 예정" 안내를 띄운다.
- Open source software: 변경 없음.
- Verification: `python -m pytest` → 549 passed, 60 skipped (새 빌드 환경 Python 3.12 venv, `C:\dev\nc_build_venv`: PyQt5 5.15.11, pyqtgraph 0.14.0,
  PyOpenGL 3.1.10, numpy 2.5.3, numba 0.68.0 / llvmlite 0.50.0, reportlab 5.0.1, PyInstaller 6.22.3).
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.2.4.exe`, `installer\NC_Tool_List_Portable_v2.2.4.zip`.
  dist exe를 `USERNAME`을 바꿔 기동해 12초 뒤에도 실행 중임을 확인(파일 버전 2.2.4.0). 빌드는 numba 0.68 / llvmlite 0.50 포함.
  - Setup EXE SHA-256: 591A48EC049B089D49E89895D227CF566C21D7177BED1A1814DAAAC43BC9FB8A
  - Portable ZIP SHA-256: 384214DA5E115ACA41119CDD47B44482DCB9FB01EAE94C634D75083FAB685FC5
  - App EXE SHA-256: 23CCE96DDB61F232203A84B9E1966F77BC1EAA0594129F51004AB5E6CCC5D63B
  - Setup 77.9 MB / Portable 109.3 MB.
- 서명 상태: 설치본과 앱 실행 파일 모두 미서명이다(기존과 동일).

### 2026-09-27 (v2.2.3)

- Version: 2.2.2 → 2.2.3
- Release/build date: 2026-09-27
- Summary: 사용자 요청 "TurnMill Test.nc C축 가공 시뮬레이션에서 회전축을 넘어감 — 3공정·4공정, 축을 넘어가면 안 되고 다음 C점으로 가공되어야 함"
  ("본래 시뮬레이션에서는 넘어가지 않았음").
  1. **절대 C 지령 롤오버**: v2.2.2 C축 원호가 지령 차이를 그대로 돌아 `C355.23 → C0.`에서 -355°(거의 한 바퀴)를 거꾸로 돌며 축 반대편을
     가로질렀다. 절대 C는 최단 경로(±180° 이내, 이 예는 +4.77°)로, H(증분)는 지령 그대로 돈다. 툴패스 표시와 시뮬레이션이 함께 바뀐다.
     3·4공정: 20점 넘는 긴 회전 줄 0개, 절삭점 반경 최소 약 19mm(축을 가로지르지 않음).
  2. **TurnMill Test 공구 인식**: T06 `D2X90X6 CHAMF EN`(챔퍼밀 원뿔), T10 `D10XR0.8 FILLET EN`, T08/T09 `.2500-28 UNJF_3B`(측면 리지드 탭 →
     드릴 형상, 지름 6.35/7.9375)가 공구 종류를 몰라 시뮬레이션에서 제외되던 것을 인식 — 이제 제외 공구 없음(전체 15.9초).
     홀더 문구 `MILL TOOL`이면 구동공구로 보고 지름이 있으면 엔드밀 추천(O4812 `MTI 0808 D30`도 엔드밀 추천으로 바뀜, 수정 가능).
- Open source software: 변경 없음.
- Verification: `python -m pytest` → 606 passed, 1 skipped, 2 failed(이 PC 환경: 저장된 장비 설정, 설치된 앱 실행 중 — v2.2.2와 동일).
  롤오버 테스트(0° 건너기, H 증분 유지), TurnMill Test 공구 문구·챔퍼밀 원뿔·나사 호칭 지름 테스트 추가, C0→C270 원호 기대를 최단 -90°로 갱신.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.2.3.exe`, `installer\NC_Tool_List_Portable_v2.2.3.zip`.
  dist exe를 `USERNAME`을 바꿔 기동해 12초 뒤에도 실행 중임을 확인(파일 버전 2.2.3.0).
  - Setup EXE SHA-256: CD23C4126AE9CA4180F7CC1A030AC044B082BB9DF290FE56B43027BFCDF9B9C8
  - Portable ZIP SHA-256: 9C874156CD4831FEF31C3FF6E96A1535604DD5C4C43035FEC9FB3BCDB567A8B3
  - App EXE SHA-256: 0619D72F172174B7F779B1DF1C25BD12DC34904CCE6EA3628364F54CED4C1E9F
  - Setup 80.2 MB / Portable 112.0 MB.
- 서명 상태: 설치본과 앱 실행 파일 모두 미서명이다(기존과 동일).

### 2026-09-27 (v2.2.2)

- Version: 2.2.1 → 2.2.2
- Release/build date: 2026-09-27
- Summary: 사용자 요청 2건.
  1. **"C축 회전 급속을 직선 대신 원호로"** — C(또는 H)가 바뀌는 선반 이동(`G0 C90.`, `H-180.`, `G28 H0.`, `G1 X.. C..`)과 사이클 반복 줄(`C60.`)을
     5° 간격 원호로 그린다(X/Z가 함께 바뀌면 나선, 방향은 지령 그대로, 극좌표 G12.1 구간은 제외). 툴패스 표시와 시뮬레이션이 함께 바뀐다.
     원호 점에 C 각도를 붙이고 턴밀 공구 축도 C와 함께 돌린다(소재 기준에서 공구 자세가 C만큼 돈다) — 반대편에서 공구 몸체가 소재를
     관통하는 것으로 계산되던 급속 경고가 사라진다(O4811 24건 → 7건, 남은 223·224행은 G87 R점 문제).
  2. **"턴밀에서 밀링 공정만 진행할 때 가공이 안 됨"** — 원인: 공구 종류를 판정하지 못해 턴밀 공구가 제외됨(O4006 `D4 X R0.3 FILLET EN MILL`).
     `EN MILL`·`FLAT`·`FILLET`·`BALL`을 엔드밀로, 문구로 못 정해도 M35·G12.1 구간 공구에 지름 D가 있으면 엔드밀로 추천(수정 가능),
     M35 없는 G12.1 극좌표 구간도 턴밀(3D)로 계산. O4006(밀링만) 8.9초, O4812 T12(`MTI 0808 D30`)도 계산됨.
- 알려진 점: 지름 30 공구로 해석된 O4812 T12는 이동마다 약 300만 복셀을 훑어 약 90초 걸린다(백그라운드·진행률·취소 가능). 실제 지름이
  다르면 툴리스트 D를 고치면 빨라진다. C축 원호 점이 늘어 턴밀 샘플 계산이 2~3배 길어졌다(O1699 4.8→12.9초).
- Open source software: 변경 없음.
- Verification: `python -m pytest` → 603 passed, 1 skipped, 2 failed(이 PC 환경: 저장된 장비 설정, 설치된 앱 실행 중). C축 원호 테스트 추가,
  점 순번에 기대던 C 회전 테스트 5개를 "줄별 끝 위치"로 갱신, 축 회전·실제 샘플 문구 테스트 추가.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.2.2.exe`, `installer\NC_Tool_List_Portable_v2.2.2.zip`.
  dist exe를 `USERNAME`을 바꿔 기동해 12초 뒤에도 실행 중임을 확인(파일 버전 2.2.2.0).
  - Setup EXE SHA-256: A4E8CADDB621F9C4E8DA79B73A362910D7EFB3DF18282F2CBEB9BB6A2A89039A
  - Portable ZIP SHA-256: 892ADDC7A21D99EE7FD1CEF14ACC62774F8B299D87D6910789F7D555019D9F9C
  - App EXE SHA-256: 4D3E8D925DF7C6F0BC652627DEA0EA986CD9E4AD4821829497F225A28BE86B15
  - Setup 80.2 MB / Portable 112.0 MB.
- 서명 상태: 설치본과 앱 실행 파일 모두 미서명이다(기존과 동일).

### 2026-09-26 (v2.2.1)

- Version: 2.2.0 → 2.2.1
- Release/build date: 2026-09-26
- Summary: 사용자 결정 "절대 좌표로 바꿔서" — 선반 드릴 고정 사이클(G83/G87 등, 선반에서 인식하는 G81~G89)의 **깊이 Z(X)를 구멍 바닥의
  절대 좌표**로 해석한다(Fanuc 선반 규격). X는 지름이라 반경 = X/2. R은 기존대로 진입 직전 위치 기준 증분(반경 공간).
  v1.6.8~v2.2.0은 깊이도 증분으로 봐서 실제 샘플 O1699 `G83Z-4.95R-9.2`(초기 Z10)의 바닥이 Z5.05(R점 Z0.8 위)가 되어 드릴이 소재 밖으로
  뒤로 그려졌고 시뮬레이션에서 구멍이 뚫리지 않았다. 수정 후 O1699 정면 구멍 12개(30° 간격)+4개(45°)가 뚫린다. **툴패스 표시도 함께 바뀐다.**
  - 턴밀 급속 축: 급속 구간이 공정 경계를 넘으면 경계 앞은 앞 묶음, 경계부터는 뒤 묶음의 자세(O4811 페이스커터 접근이 앞 공정 드릴의
    C-180 자세를 물려받아 몸체가 소재를 관통하는 것으로 계산되던 것).
  - 남은 관찰(판단 보류, 선반 지침 §12): C축만 도는 급속(`H-180.`)을 뷰어가 직선(현)으로 그려 급속 경고로 나타남, O4811 G87 `R-39.11`의 R점
    반경 10.89가 선삭 외경(반경 45) 안쪽 — R 해석 또는 이전 공정 형상 확인 필요.
- Open source software: 변경 없음.
- Verification: `python -m pytest` → 602 passed, 1 skipped, 1 failed(이 PC 저장 장비 설정 — 기존 환경 실패). 선반 사이클 테스트 6개의 기대값을
  절대 깊이로 갱신하고 O1699 실사례 테스트를 추가.
- Installer/package status: **생성 완료**. `installer\NC_Tool_List_Setup_v2.2.1.exe`, `installer\NC_Tool_List_Portable_v2.2.1.zip`.
  dist exe를 `USERNAME`을 바꿔 기동해 12초 뒤에도 실행 중임을 확인(파일 버전 2.2.1.0).
  - Setup EXE SHA-256: EE256F2F207ADA39C13FD95B1405C524B4D21F796EB1DA1C109972E89B6218B9
  - Portable ZIP SHA-256: E4194DA15DDF8FAC39AE56B2BB4CD6D7AC6D0AFAD4208E78A5C2A70EE8FED12A
  - App EXE SHA-256: 937589F389839F61535064B659D794F62A754CEDEC548940032E99E986BB8AD4
  - Setup 80.2 MB / Portable 112.0 MB.
- 서명 상태: 설치본과 앱 실행 파일 모두 미서명이다(기존과 동일).

### 2026-09-26 (v2.2.0)

- Version: 2.1.0 → 2.2.0
- Release/build date: 2026-09-26
- Summary: 사용자 요청 "선반 시뮬레이션 플랜 구성해줘" → 결정(A 턴밀까지 한 번에, B~H 권장안, **I 턴밀 공구 축 = 진입 벡터**, **J SO = 날장 최대**).
  플랜 `v2.2.0_PLAN.md`, 규약 `LATHE_MODE_GUIDELINES.md` §12.
  - **M0 규격 해석기 보강**(실제 샘플 문구): 띄어 쓴 ISO 코드(`CNMG 12 04 08`), 대시 없는 보링 바(`S16R STFPR`→내경), `16ER 16UNJ` 등 TPI 나사,
    종류 `엔드밀`·`페이스커터`·`비절삭`, 문구의 지름 `D<숫자>`. 툴리스트 14열(**인선**·**D** 추가), 태그 `[D ..]`.
  - **M1 선삭(축대칭)** `nc_lathe_sim.py`(Qt 비의존, 선반 전용): 반단면 점유 격자(약 400만 칸), 공구 단면 다각형(ISO 인서트·홈·나사·중심 드릴, 인선 1~4/9),
    쓸어낸 볼록 껍질 절삭(numba 커널 `cut_chunk_lathe` + numpy 동일), **G76 나사를 피치 간격 V홈으로 근사**(뷰어의 급속 사선 대신, 사이클 뒤 시작점 복귀),
    급속 절삭 경고(겹친 단면적 0.5mm² 이상), 3/4·반·전체 단면 회전체 표시, 공정 색. 선반 소재 창(지름·길이·앞면 Z·내경, 밀링 소재와 별도 저장).
  - **M2 턴밀**: M35 구간 절삭이 있으면 `TurnMillStock` = 축대칭 격자 + 3D 복셀(`nc_sim3d.VoxelStock` 재사용, 약 2,000만 복셀). 선삭은 격자, 턴밀은 복셀에서 깎고
    턴밀 직전·표시 직전에 격자를 복셀에 반영(교환 법칙). 공구 축 = 가공 묶음 진입 벡터의 반대(측면 진입은 평면 법선으로 보정 — G19 법선은 C 각도의 기계 X),
    날장 = SO(없으면 무제한). 표시는 복셀 메쉬(선삭 세부는 복셀 크기).
  - 뷰어 연결은 선반 분기에서만(줄 정보 `line_lathe_map`, `sim_engine` `lathe`/`lathe3d`). 밀링 엔진 코드 경로는 그대로.
  - `tests/conftest.py`: 테스트마다 예약된 Qt 창 삭제를 처리 — 창이 쌓여 전체 실행이 접근 위반으로 죽던 문제(전체 실행 250초 → 130초).
- 실측(이 PC, numba, 소재는 추정 치수): O1699 4.8초 / O2222 6.2초 / O4811 3.4초 / O4812 0.5초(선삭만).
- 알려진 한계·열린 문제: G41/G42 인선 R 보정 미적용, 나사는 나선이 아닌 V홈 고리, 홀더·척 간섭 미검사, 인선 번호 규약은 현장 확인 필요,
  **선반 드릴 고정 사이클(G83/G87) 깊이 해석** — 현 규약(진입 위치 기준 증분)이면 실제 샘플의 정면·레이디얼 구멍이 뚫리지 않음(사용자 결정 대기).
- 코드 리뷰(`/code-review high`) 지적 반영: 턴밀 유무가 바뀔 때 소재 재생성, 동기 경로 numba, M35 밖 턴밀 공구 안내, C가 남은 선삭 점의 반경,
  상태 문구 정확화, 동기화 캐시 무효화 조건, 단면 사본 메모리, 중심 공구 형상 중복 생성.
- Open source software: 변경 없음(numba/llvmlite 포함 유지).
- Verification: `python -m pytest` → 601 passed, 1 skipped, 1 failed(이 PC의 저장된 장비 설정 — 변경 전에도 동일한 환경 실패).
  신규 `tests/test_nc_lathe_sim.py`(엔진·턴밀 소재·진입 축), `tests/test_nc_lathe_viewer.py`(뷰어·소재 창), `tests/test_lathe_insert_spec.py` 확장.
- Installer/package status: **생성 완료**.
  - `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` — onedir, UPX 비활성, numba/llvmlite 포함, 숨은 import에 `nc_lathe_sim` 추가(PYZ 포함 확인).
  - `ISCC.exe NC_Tool_List.iss` — `installer\NC_Tool_List_Setup_v2.2.0.exe`, 포터블 `installer\NC_Tool_List_Portable_v2.2.0.zip`.
  - dist 폴더의 exe를 `USERNAME`을 바꿔 기동해 12초 뒤에도 실행 중임을 확인(파일 버전 2.2.0.0). 동결 exe에서 선반 시뮬레이션 실행 자체는 확인하지 못함.
  - Setup EXE SHA-256: DA2DF34DD1B1F86160614B3CFB06C534D6A0003AE6D5038969059212AEB0057A
  - Portable ZIP SHA-256: 7AE304F68744425F92E25C8EED192307326BB0B7E29127BC529FE373F32B6FB9
  - App EXE SHA-256: B2D77EDCD0337B6AF2A8B36A3B6B10442DE19C700DA29B4CC133128D7856E561
  - Setup 80.2 MB / Portable 112.0 MB.
- 서명 상태: 설치본과 앱 실행 파일 모두 미서명이다(기존과 동일).

### 2026-09-26 (v2.1.0)

- Version: 2.0.2 → 2.1.0
- Release/build date: 2026-09-26
- Summary: 사용자 요청 "선반 시뮬레이션에 쓸 인서트 규격표 만들어줘 … 규격을 찾을 수 없는 경우 툴리스트에 인서트 옆에 R T Pith 등의 데이터를
  넣을 수 있는 공간 … 넣을 수 있는 데이터는 자동으로" + 결정(A: T = 홈바이트 폭, B/C 권장안, D: 종류·방향도 입력, SO와 SPINDL 사이, 자동 추천 + 수정 가능).
  **선반 형상 시뮬레이션 자체는 아직 없다 — 이번은 그 시뮬레이션이 쓸 공구 데이터 기반**이다. 규약은 `LATHE_MODE_GUIDELINES.md` §11.
  - **규격표 모듈 `lathe_insert_spec.py`**(Qt 비의존, 선반 전용): ISO 1832 선삭 인서트(`CNMG 120408` → 형상·날끝각·여유각·내접원·두께·노즈 R·날 길이),
    나사 인서트(`16ER 1.5 ISO` 외경/내경·좌우·피치·나사각), 잘 알려진 홈 인서트 표기 몇 가지(`N123..-0300-0004`·`MGMN300`·`GTN-3`·`GIP 3.00-0.40`),
    ISO 5608 홀더(`PCLNR 2525M 12` → 접근각·좌우·섕크·길이·내경 바). 읽지 못한 값은 지어내지 않고 빈칸(노즈 코드 `00`도 R 빈칸).
  - **툴리스트 12열**: `NO / INSERT / R / T / PITCH / 홀더 / SO / 종류 / 방향 / SPINDL / FEED / REMARK`. 종류 = 외경·내경·외경홈·내경홈·정면홈·외경나사·내경나사·절단·드릴,
    방향 = R 우수 / L 좌수 / N 중립. 셀 툴팁에 값의 출처, INSERT/홀더 툴팁에 규격 해석 요약. 화면 표·PDF(열 비율 12개)·복사가 모두 새 열을 따른다.
  - **자동 입력**: 주석 태그 `[R 0.8] [T 3.0] [P 1.5]` > 직접 입력 저장값 > 인서트 문구의 `R-0.8` > ISO 해석(PITCH는 태그 > 인서트 표기 > 프로그램 G76/G32의 같은 줄 F > 저장값),
    종류/방향은 문구 키워드·인서트·홀더 구조 > 프로그램(G76/G32·G75·G74·G70~G73) 순으로 추천. 태그는 표시 문구에서 걷어낸다.
  - **직접 입력 저장**(`%APPDATA%\NC Tool List\lathe_insert_specs.json`): [수정] 창에서 바꾼 값만 인서트별(R/T/PITCH, 인서트가 비면 홀더 이름) / 홀더+인서트별(종류/방향)로 저장,
    추천값과 같으면 삭제, 추천값을 일부러 비우면 `-`(BLANK)로 저장. [수정] 창에 종류·방향 콤보와 [자동 추천] 버튼. 새 행은 빈 칸을 자동으로 채운다.
    프로그램에서 온 값(태그/인서트 표기/G76·G32)을 고친 것은 저장해도 다음 파싱에서 프로그램 값이 이기므로 저장하지 않고 "이번 표에서만"으로 표시하고 안내한다.
    같은 인서트를 쓰는 다른 행의 빈/옛 값 칸은 바로 갱신(단, 자기 프로그램 값인 행은 건드리지 않음). 저장 실패는 상태 표시줄에 경고.
  - **시뮬레이션용 형상 맵** `geometry_map_from_rows(rows)`(밀링 `tool_shape_map`과 같은 `T01/T1/1` 키). 밀링 코드·밀링 열은 변경 없음.
  - `NC_Tool_List.spec` 숨은 import에 `lathe_insert_spec` 추가(빌드에 포함됨을 확인).
- 코드 리뷰 4회(`/code-review`) 지적 사항을 모두 반영: 홀더 코드 앞 영어 단어(`BORING BAR PCLNR`)에서 코드를 놓치던 것, 노즈 코드 `00`이 R 0으로 표시되던 것,
  프로그램 값 수정이 다음 파싱에서 사라지던 것, 인서트가 빈 행의 수정이 저장되지 않던 것, 자동 추천을 지워도 되살아나던 것, 나사와 무관한 이송 F를 피치로 읽던 것,
  전파가 자기 태그 값을 덮어쓰던 것, 저장 실패·안내 문구가 조용히 사라지던 것, 해석 결과 캐시.
- Open source software: 변경 없음(numba/llvmlite 포함 유지).
- Verification: `python -m pytest` → 524 passed, 1 skipped, 1 failed. 실패 1건은 이 PC의 환경 조건이며 변경 전 HEAD에서도 동일:
  `test_switching_to_lathe_changes_table_schema_and_machine`(저장된 장비 설정). 신규 `tests/test_lathe_insert_spec.py` 58건(해석기·우선순위·저장소·파서 통합·표/수정 창).
  **테스트 주의**: 앱 창(뷰어 포함)을 테스트마다 새로 만들어 쌓으면 전체 실행에서 뒤쪽 기존 테스트가 접근 위반으로 죽는다(실측) — 창 테스트는 클래스당 하나를 공유한다.
- Installer/package status: **생성 완료**.
  - `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` — onedir, UPX 비활성, numba/llvmlite 포함.
  - `ISCC.exe NC_Tool_List.iss` — `installer\NC_Tool_List_Setup_v2.1.0.exe`.
  - 포터블: `installer\NC_Tool_List_Portable_v2.1.0.zip`.
  - dist 폴더의 exe를 `USERNAME`을 바꿔 기동해 12초 뒤에도 실행 중임을 확인(파일 버전 2.1.0.0, PYZ에 `lathe_insert_spec` 포함).
  - Setup EXE SHA-256: EEF183E3C05EF4EEB72E83EFB4A97516266B90CD350EE8C45D18869EB10874EE
  - Portable ZIP SHA-256: 2B56785B0C4BD1E05428F5ED169EE797BF71A1D6CCBA9D68CA02C3CF0E908D5B
  - App EXE SHA-256: 191BFC29A8FCDD4D8033F713871304DC497B2AD52F87341FD610310B2A2E0371
  - Setup 80.2 MB / Portable 111.9 MB. 구 v1.x·v2.0.x 패키지는 `installer`에 그대로 남겨 둠.
- 서명 상태: 설치본과 앱 실행 파일 모두 미서명이다(기존과 동일).

### 2026-09-24 (v2.0.2)

- Version: 2.0.1 → 2.0.2
- Release/build date: 2026-09-24
- Summary: v2.0.1 사용자 피드백 "색을 입히긴 하는데 색이 번져서 가공하지 않은 부분까지 번짐". 사용자 결정: 선택 없이 **선명 방식으로 고정**.
  - 원인: 색이 정점마다 하나라 깎인 정점과 안 깎인 정점을 잇는 삼각형 안에서 그라데이션으로 섞였다(번지는 폭 ≈ 표시 격자 한 칸 —
    2D 0.27~0.40mm, 3D 복셀 0.5~1.0mm, 3D는 표면 사각형 70만 개 초과 시 복셀을 합쳐 더 넓어짐). 측정 전 섞이는 면은 전체의 0.1~0.6%.
  - `nc_sim.sharpen_color_edges()` 신설 — 색이 섞이는 삼각형만 정점을 복제해 면 하나를 한 색으로 칠한다(다수결, 셋 다 다르면 기본색이 아닌 첫 정점 색).
    깎인 정점이 하나뿐인 면은 기본색, 둘 이상이면 공정 색. 나머지 면은 정점을 그대로 공유해 정점은 섞이는 면 x 3개만 늘어난다(측정 +3.5%, 극단적 합성 메쉬 +30%).
    140만 삼각형에서도 0.07초. 2D(`ZMapStock.display_mesh`)·3D(`VoxelStock.display_mesh`) 모두 '공정 색'(`tool`) 모드에서만 적용 —
    '깎인 깊이'는 원래 연속 그라데이션이라 그대로, STL(`to_mesh`)도 그대로. 3D 모서리 선은 캐시된 원래 정점 기준으로 계산.
  - 적용 후 섞이는 면 0%. 계단 모양의 한 칸 이내 경계는 남는다(더 줄이려면 표시 해상도를 올려야 하며 그만큼 무거워진다).
  - 테스트: `SharpenColorEdgesTests`(다수결·기하 불변·균일 메쉬 그대로·3색), `DisplayMeshTests`·`SurfaceMeshTests`에 선명 경계·정점 증가 상한·깊이 모드 불변,
    3D 닫힌 메쉬 검사는 위치 기준으로 합쳐서 보도록, 뷰어 색상 모드 테스트는 정점 수 차이를 허용하도록 갱신.
- Open source software: 변경 없음(numba/llvmlite 포함 유지).
- Verification: `python -m pytest` → 관련 시뮬레이션 테스트 119건 통과, 전체 실행에서 실패는 이 PC의 환경 조건 1건뿐
  (`test_switching_to_lathe_changes_table_schema_and_machine` — 레지스트리에 저장된 장비 `5축 MCT (B to C)`, 변경 전 HEAD에서도 동일).
  코드 리뷰(`/code-review medium`): 지적 사항 없음.
- Installer/package status: **생성 완료**.
  - `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` — onedir, UPX 비활성, numba/llvmlite 포함.
  - `ISCC.exe NC_Tool_List.iss` — `installer\NC_Tool_List_Setup_v2.0.2.exe`.
  - 포터블: `installer\NC_Tool_List_Portable_v2.0.2.zip`.
  - dist 폴더의 exe를 `USERNAME`을 바꿔 기동해 12초 뒤에도 실행 중임을 확인(파일 버전 2.0.2.0).
  - Setup EXE SHA-256: 23C71D1FCE3734F4F0A37F1EB4DEF588DE5747AC2CC66878C79C80CFF0158D24
  - Portable ZIP SHA-256: AE16AB759468E9DE66779BC2DF8E41AE718CC36EA24608BFFE0BF449888F1E96
  - App EXE SHA-256: AA1311501B3EDA2B18E208DFF7C2FC6CD72D3FC477D81A89C68BB09BB7CC74AF
  - Setup 80.1 MB / Portable 111.9 MB. 구 v1.x·v2.0.x 패키지는 `installer`에 그대로 남겨 둠.
- 서명 상태: 설치본과 앱 실행 파일 모두 미서명이다(기존과 동일).

### 2026-09-24 (v2.0.1)

- Version: 2.0.0 → 2.0.1
- Release/build date: 2026-09-24
- Summary: v2.0.0 사용자 피드백 "색입히는 부분에 대해서 적용이 안됨". 조사 결과 코드는 정상(2D·3D 엔진 모두 메쉬 정점에 공정 색이 정확히 들어감)이었고,
  이 PC의 저장 설정 `HKCU\Software\NC Tool List\EmbeddedViewer\stock\color_mode = solid`(소재 색 콤보 = 단색)가 공정 색 모드를 가리고 있었다.
  - **한 번만 되돌리는 마이그레이션**: `StockDialog._load_settings`가 표식 키 `stock/color_mode_migrated_v2`가 없으면 저장된 `color_mode`가
    `tool`이 아닐 때 `tool`(공정 색)로 되돌리고 표식을 남긴다. 이후 사용자가 다시 고른 값(단색·깎인 깊이 포함)은 유지된다.
  - 테스트: `test_saved_solid_or_depth_mode_is_reset_to_tool_once`, `test_color_mode_chosen_after_migration_is_kept`,
    `test_already_migrated_settings_are_left_alone`(격리된 `QSettings` ini 사용). 실제 QSettings로 팝업을 만들던
    `test_dialog_status_shows_progress_and_rapid_button`도 격리 설정으로 바꿨다(마이그레이션이 실제 레지스트리에 쓰지 않도록).
  - 설정 값은 팝업을 처음 열 때 적용된다(그 전에는 저장 값이 그대로). 이 PC 레지스트리는 수동으로 바꾸지 않았다.
- Open source software: 변경 없음(numba/llvmlite 포함 유지).
- Verification: `python -m pytest` → 461 passed, 1 skipped, 1 failed. 실패 1건은 이 PC의 환경 조건이며 변경 전 HEAD에서도 동일:
  `test_switching_to_lathe_changes_table_schema_and_machine`(레지스트리에 저장된 장비가 `5축 MCT (B to C)`). 실행 후 실제 레지스트리 `color_mode`가 그대로 `solid`임을 확인.
  코드 리뷰(`/code-review medium`): 지적 사항 없음.
- Installer/package status: **생성 완료**.
  - `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` — onedir, UPX 비활성, numba/llvmlite 포함.
  - `ISCC.exe NC_Tool_List.iss` — `installer\NC_Tool_List_Setup_v2.0.1.exe`.
  - 포터블: `installer\NC_Tool_List_Portable_v2.0.1.zip`.
  - dist 폴더의 exe를 `USERNAME`을 바꿔 기동해 12초 뒤에도 실행 중임을 확인(파일 버전 2.0.1.0).
  - Setup EXE SHA-256: 112B25F7FF5CE2E07F45C5BD40B4F21514FF8452BAA6AFF1431A34986CF88E4C
  - Portable ZIP SHA-256: 2A741C90AAE44A38A4AFE0D2CA8C30EFC8D380C2CE4E7F678039315238C3C181
  - App EXE SHA-256: 29255FC200ED9CC84F0A14CE6878A7CF28E56F49A2125F7650F462C14F15704C
  - Setup 80.1 MB / Portable 111.9 MB. 구 v1.x·v2.0.0 패키지는 `installer`에 그대로 남겨 둠.
- 서명 상태: 설치본과 앱 실행 파일 모두 미서명이다(기존과 동일).

### 2026-09-24 (v2.0.0)

- Version: 1.10.0 → 2.0.0
- Release/build date: 2026-09-24
- Summary: 사용자 요청 "공정 목록 표의 공정 색과 똑같게 맞춰줘(A안)". 소재 시뮬레이션의 절삭면 색을 공정 목록 칩·툴패스 선과
  **완전히 같은 색**으로 맞췄다.
  - 원인: 순번(공정 idx → `tool_color_for_index`)은 이미 같았지만 `_sim_color_map()`이 `0.45 + 0.55·c`로 흰색 쪽에 섞어 소재만 연하게 보였다.
    섞는 부분(`lighten`)을 없애 팔레트 원색을 그대로 쓴다(2D 소재·3D 복셀 소재가 이 함수 하나를 공유).
  - 색상 모드 콤보의 표시 이름 `공구 색` → `공정 색`(내부 값 `'tool'`과 저장된 설정 키는 그대로 — 기존 설정 호환).
  - 색표 값만 바뀌므로 절삭·메쉬·렌더링 비용은 그대로. 미절삭 면은 기존 연한 기본색 유지.
  - 테스트: `test_tool_colors_are_light` → `test_sim_colors_match_process_list`(모든 공정 idx에서 `_sim_color_map()[idx][:3] == tool_color_for_index(idx)`).
- Open source software: 변경 없음(numba/llvmlite 포함 유지).
- Verification: `python -m pytest` → 457 passed, 1 skipped, 2 failed. 실패 2건은 이 PC의 환경 조건이며 변경 전 HEAD에서도 동일하다:
  `test_switching_to_lathe_changes_table_schema_and_machine`(레지스트리에 저장된 장비가 `5축 MCT (B to C)`), `SingleInstanceTests`(설치된 앱이 실행 중).
  코드 리뷰(`/code-review medium`): 지적 사항 없음.
- Installer/package status: **생성 완료**.
  - `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` — onedir, UPX 비활성, numba/llvmlite 포함, 폴더 275MB.
  - `ISCC.exe NC_Tool_List.iss` — `installer\NC_Tool_List_Setup_v2.0.0.exe`.
  - 포터블: `installer\NC_Tool_List_Portable_v2.0.0.zip`.
  - dist 폴더의 exe를 기동해 12초 뒤에도 실행 중임을 확인(설치본이 떠 있어 `USERNAME`을 바꿔 단일 실행 인계를 피함).
  - Setup EXE SHA-256: 9BF2C796762F3248A9C9432CB51BBE552A275013ECBE4D42CEE0036C4AF72C50
  - Portable ZIP SHA-256: BCC8CBF3349C7BFCF04AE93859F408B2D6E404425D81B9BE91FC6CFED34780C2
  - App EXE SHA-256: F75CAA1FECCDAA32F60A2D72D5BF86B761FE0BE4DC8571DCC8DEB9E48D4337E6
  - Setup 80.2 MB / Portable 111.9 MB. 구 v1.x 패키지는 `installer`에 그대로 남겨 둠.
- 서명 상태: 설치본과 앱 실행 파일 모두 미서명이다(기존과 동일).

### 2026-09-24 (v1.10.0)

- Version: 1.9.3 → 1.10.0
- Release/build date: 2026-09-24
- Summary: 사용자 요청 "추가로 G68.2 G43.4 가공에 대해서도 시뮬레이션 표현 필요"(샘플 `O3210.NC` — B→C 동시 5축, "벡터 방향 진입으로 가공",
  "프로그램에서 G68.2 기본 설정 → G69 취소 → G43.4 보정", "G43.4는 I/J/K 미사용, A/B/C가 벡터를 결정") 구현. 자세한 플랜·측정은 `v1.10.0_PLAN.md`.
  - **3D 소재(복셀) 엔진 `nc_sim3d.py`** — 공구 축이 +Z가 아닌 이동(G68.2 경사면, G43.4 회전축 값)이 하나라도 있는 프로그램은 자동으로 3D 점유 격자로 시뮬레이션한다
    (순수 3축 프로그램은 기존 Z-map 그대로). 이동마다 그 시점의 공구 축으로 공구 회전체를 빼며, 이동 중 축이 돌면(동시 5축) 2° 단위 조각으로 나눈다. 날장(FL)까지만 깎는다.
  - **파서**: G43.4(켜짐)/G49·일반 G43(꺼짐) 추적, 모달 A/B/C 값으로 줄별 공구 축 기록(`line_axis_map`), G68.2 **원점 X Y Z** 반영(G69에서 해제).
    공구 축 규칙: A→C `Rz(C)·Rx(A)·z`, B→C `Rz(C)·Ry(B)·z` — O3210.NC 진입 이동과 0.0005°, ncdata.nc와 0.0000° 일치로 검증.
  - **표시**: 조명 없는 밝은 단색 + 표면 넷 메쉬(계단 없는 표면), 이웃 면이 40° 넘게 꺾이는 곳만 모서리 선, 절삭면은 그 면을 만든 공구 색. 화면 사각형 상한 초과 시 자동으로 거칠게.
    색상 모드 전환은 메쉬 캐시로 즉시.
  - **성능/안정**: numba 커널(`nc_sim_numba.cut_chunk3d`, numpy와 복셀 단위 동일), 스냅샷 zlib 압축(40MB→2MB), 백그라운드 계산·취소·진행률(v1.9.2 구조 재사용),
    깎이기 전 소재는 상자 메쉬로 즉시 표시. 자동 해상도는 복셀 약 2,000만(numba 없으면 250만).
  - **결함 수정**: 공정별 스냅샷이 M6 줄과 seq가 같은 선분에만 잡혀 실제 프로그램에서 한 개도 안 잡히던 문제(Z-map 포함).
  - **배포에 numba 포함**(결정 C ★): `NC_Tool_List.spec`의 `NC_INCLUDE_NUMBA`(기본 1)로 전환. 배포 폴더 151MB → 275MB(llvmlite). 빼려면 빌드 전에 `NC_INCLUDE_NUMBA=0`.
    동결 exe에서 3D 절삭·캐시(재실행 후 0.3초) 동작 확인.
  - 소재 팝업 해상도 콤보에 1.0 추가, 진단 문구는 3D 기준으로 갱신(경사면은 더 이상 "제외"가 아니라 3D로 계산).
- 측정(이 PC): `O3210.NC` 26,153줄 numba 28~37초(0.59mm), numpy 45초(1.18mm로 자동 하향) / `ncdata.nc` 32,903줄 numba 16초(0.43mm).
- Open source software: **numba 0.67 / llvmlite 0.49를 배포물에 포함**(BSD 라이선스). About 화면 오픈소스 목록(`OPEN_SOURCE_COMPONENTS`)에 Numba·llvmlite 추가.
- Verification: `python -m pytest` → 459 passed, 1 skipped, 10 subtests passed(신규 `tests/test_nc_sim3d.py` 24건, `tests/test_nc_sim_viewer.py` 확장,
  `tests/data/O3210_excerpt.nc` 발췌). (`SingleInstanceTests`는 설치된 앱이 실행 중이면 실패하는 환경 조건 — 앱을 끄면 통과.)
- Installer/package status: **생성 완료**.
  - `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` — onedir, UPX 비활성, **numba/llvmlite 포함**(`NC_INCLUDE_NUMBA=1` 기본). `_internal`에 numba·llvmlite·`nc_sim_numba.py`(캐시용 소스) 포함, 폴더 275MB.
  - `ISCC.exe NC_Tool_List.iss`(Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.10.0.exe`.
  - 포터블: `installer\NC_Tool_List_Portable_v1.10.0.zip`.
  - dist 폴더의 exe를 직접 기동해 12초 뒤에도 실행 중임을 확인. 앱 전체 구성 점검 exe로 3+2 프로그램의 3D 절삭(스레드 + numba)·화면 갱신 확인.
  - Setup EXE SHA-256: D279F6CCAD5CDE5AFC6C3B49D76DB424E08EC3EB6B9E06EEC668A1BD4B25F96F
  - Portable ZIP SHA-256: 092BCF8C464D5E2B3BA0056EE1959371B973ECEBD9C409E0C2BC9B43F15CFF97
  - App EXE SHA-256: D2B710F5CE29118E60F0C216B028329FD2B62440C78B27B24798B8890DF0A2A1
  - Setup 80.1 MB / Portable 111.9 MB (v1.9.3: 46.5 / 64.1 MB — numba 포함분). 구 v1.9.x 패키지는 `installer`에 그대로 남겨 둠.
  - numba 없는 작은 빌드가 필요하면 `set NC_INCLUDE_NUMBA=0` 후 위 절차(그 경우 3D 시뮬레이션은 numpy 경로, 해상도가 거칠어짐).
- 서명 상태: 설치본과 앱 실행 파일 모두 미서명이다(기존과 동일). llvmlite(JIT)를 포함하므로 백신 오탐 여부는 현장 PC에서 확인 필요.

### 2026-09-24 (v1.9.3)

- Version: 1.9.2 → 1.9.3
- Release/build date: 2026-09-24
- Summary: v1.9.2 설치 후 사용자 피드백 2건 — "소재가 깎여나가지 않아 / 일반 3축
  가공에서도 모델이 깎이지 않음", "소재 설정 시 툴패스 영역에서 확장되는 형태로 나오는데
  소재는 내가 선택한 걸로 지정이 되어야 함".
  1. **소재 자동 확장 제거** — 소재 팝업을 처음 열 때 툴패스 범위(+여유)로 치수·위치를
     자동으로 채우던 동작(v1.9.0 결정 E)을 없앴다. 저장된 값이 없으면 기본 소재
     (L100 × W100 × T50, 윗면 = 0, 중심)로 시작하고, 사용자가 입력한 값은 그대로 쓰인다.
     툴패스에 맞추기는 [툴패스 범위에 맞추기] 버튼을 눌렀을 때만 동작한다.
  2. **"깎이지 않은 이유" 진단 표시** — 계산이 끝났는데 소재가 하나도 깎이지 않았으면
     3D 화면 왼쪽 위에 빨간 경고로 이유를 알려주고 소재 팝업 상태줄에도 ⚠로 표시한다:
     ① 툴패스의 가장 낮은 Z가 소재 윗면보다 위(소재 Z 기준 위치/이동 확인),
     ② 툴패스 X/Y 범위가 소재와 겹치지 않음(소재 XY 기준 확인),
     ③ 경사면(G68.2, 3+2) 가공이라 3축 시뮬레이션에서 제외됨,
     ④ 공구 지름(D) 값이 없어 제외됨, ⑤ 공구 번호(T)가 잡히지 않은 이동이 제외됨.
     ⑤는 v1.9.2까지 조용히 건너뛰던 경우다(상태줄에도 개수를 표시).
  - 조사 결과: 3축 프로그램은 오프스크린·실제 GL 화면·**PyInstaller 동결 exe(스레드
    경로, numpy)** 모두에서 정상적으로 깎이고 화면 메쉬도 자동 갱신됨을 확인했다.
    즉 엔진/패키징 결함은 재현되지 않았고, 사용자 환경에서 안 깎이는 경우는 위 ①~⑤
    입력 조건(특히 ③ — `ncdata.nc` 같은 3+2 프로그램은 선분 32,416개가 전부 경사면
    구간이라 3축 엔진에서는 원래 제외됨)이 원인일 가능성이 높다. 3+2 가공 시뮬레이션은
    별도 엔진(다방향 소재 표현)이 필요한 다음 단계다.
- Open source software: 추가 없음(numpy만 사용, numba는 배포물 미포함).
- Verification: `python -m pytest` → 423 passed, 1 skipped, 10 subtests passed
  (`tests/test_nc_sim_viewer.py`에 자동 확장 없음·사용자 소재 그대로·진단 5종 신규 8건).
- Installer/package status: **생성 완료**.
  - `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` — onedir, UPX 비활성. `_internal`에 numba/llvmlite 없음.
  - `ISCC.exe NC_Tool_List.iss`(Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.9.3.exe`.
  - 포터블: `installer\NC_Tool_List_Portable_v1.9.3.zip`.
  - dist 폴더의 exe를 직접 기동해 10초 뒤에도 실행 중임을 확인.
  - Setup EXE SHA-256: 0988946D254308B3E36568E215474FC055388108636C953D41E84F5F3C665716
  - Portable ZIP SHA-256: 9DCE8239AFAFA41D99209590D32CEED3D4E002647788909E0D321DB2849FA83C
  - App EXE SHA-256: 48350BD2978A20DEE81261C213FD87A7EFBD7341F424DBEA795DA06B718A8CE7
  - Setup 46.5 MB / Portable 64.1 MB. (구 v1.9.1/v1.9.2 패키지는 `installer`에 그대로 남겨 둠)
- 서명 상태: 설치본과 앱 실행 파일 모두 미서명이다(기존과 동일).

### 2026-09-24 (v1.9.2)

- Version: 1.9.1 → 1.9.2
- Release/build date: 2026-09-24
- Summary: 형상(소재) 시뮬레이션 **속도 개선 + 저사양 표시 최적화**. 외부 플랜
  `PLAN_stock_simulation.md`에서 지금 구조에 붙일 수 있는 것만 골라
  `v1.9.2_PLAN.md`로 정리·승인(결정 A~G 모두 권장안)받아 구현했다.
  - **절삭 계산 28~130배 빠름** — 칸마다 "이동 선분까지의 수평 거리 d"로
    `팁 Z + h(d)`를 바로 계산한다(공구 반경별 높이표 보간, 격자 맞춤 오차
    없음, Z 변화 구간은 잘게 나눔). 소재 위/밖 선분은 건너뛴다. 높이는
    float32, 공구 색 id는 int16(스냅샷 12MB → 6MB). D6 공구 3만 선분:
    v1.9.1 약 139초 → numpy 4.9초 / numba 1.05초.
  - **백그라운드 계산** — `QThread` 대신 데몬 스레드 + 큐 신호로, 워커가 소재
    **복사본**만 깎고 끝나면 UI가 넘겨받는다. 진행률을 뷰 왼쪽 위와 소재
    팝업에 표시하고, 새 요청이 오면 청크(2,000선분) 사이에서 취소한다.
    [적용] 클릭 후 UI가 막히는 시간 0.07초. 300선분 이하는 바로 계산한다.
  - **표시 최적화** — 계산 격자와 화면 격자를 분리(화면 최대 600×600, 블록
    **최솟값**으로 줄여 좁은 홈 보존), 정점을 공유하는 닫힌 인덱스 메쉬(정점
    608만 → 약 17만), 면 인덱스 재사용. STL은 전체 해상도 그대로.
  - **사용자 추가 지시 반영: 샤이닝 없는 밝은 단색 + 모서리 선** —
    `GLMeshItem(shader=None, smooth=True, computeNormals=False)`로 조명·법선
    없이 정점 색만 그리고, 모서리(소재 외곽 + 기울기가 45° 넘게 꺾이는 절삭
    단차의 윗/아랫 테두리)를 `GLLinePlotItem`으로 그린다. 면은 polygon
    offset으로 살짝 뒤로 밀어 선과 깜빡이지 않게 했다.
  - **색상 모드** — 소재 팝업에 "소재 색" 콤보(공구 색 / 깎인 깊이 / 단색),
    QSettings `stock/color_mode`에 저장. 공구 색은 흰색 쪽으로 섞어 밝게.
  - **급속(G00) 절삭 위치 목록** — 팝업의 [급속 절삭 위치 보기...]에서 줄
    번호를 누르면 프로그램 편집기 커서가 그 줄로 이동한다.
  - **결함 수정** — 되감은 뒤 다시 깎으면 급속 절삭 경고가 중복으로 쌓이던
    문제(스냅샷에 경고 개수를 함께 저장). 소재를 껐다 켤 때 그 사이 바뀐
    공정 선택이 반영되지 않던 문제.
  - **Numba는 선택 의존성** — `nc_sim_numba.py`(별도 모듈, 지연 import)는 개발
    PC에 numba가 있을 때만 쓰고 결과는 numpy 경로와 비트 단위로 같다. 배포
    exe에는 넣지 않는다(`NC_Tool_List.spec` `excludes`에 numba/llvmlite/
    nc_sim_numba 명시 — 포함 시 약 +60MB). exe에서는 numpy 경로로 계산한다.
  - 내부 API 변경: `ZMapStock.cut_batch()` 신설(기존 `cut_segment/cut_point`
    유지), `to_mesh()`는 정점 공유 인덱스 메쉬, `ToolShape.radial_lut()`,
    `ZMapStock.display_mesh()/display_grid()/clone()`, 뷰어 `sim_segments`
    (dict 목록) → `sim_seg`(numpy 배열 묶음).
- Open source software: 런타임 추가 없음(numpy만). 개발용 선택 의존성으로
  numba 0.67 / llvmlite 0.49를 설치해 가속 경로를 검증했다(배포물 미포함).
- Verification: `python -m pytest` → 415 passed, 1 skipped, 10 subtests
  passed(v1.9.1 기준 378 passed; 신규 `tests/test_nc_sim.py` 21건 + 신규
  `tests/test_nc_sim_viewer.py` 16건). numba 경로 = numpy 경로 비트 단위
  일치, 무작위 seek 20회 = 처음부터 계산, 긴 프로그램 도중 연속 요청 후 결과
  일치를 테스트로 확인. 실제 GL 화면 스크린샷으로 3가지 색상 모드와 모서리
  선 확인. `tests/bench_nc_sim.py`로 속도 측정. (`test_nc_tool_list.py`의
  일부는 저장된 장비가 선반이면 실패하는 기존 문제가 있다 — v1.9.1에서도
  동일하게 재현되며 이번 변경과 무관.)
- Installer/package status: **생성 완료**.
  - `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` — onedir, UPX 비활성. `_internal`에 numba/llvmlite 없음(numpy 경로로 동작).
  - `ISCC.exe NC_Tool_List.iss`(Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.9.2.exe`.
  - 포터블: `installer\NC_Tool_List_Portable_v1.9.2.zip`.
  - dist 폴더의 exe를 직접 기동해 10초 뒤에도 실행 중임을 확인.
  - Setup EXE SHA-256: 4A1E0D18A79EE5D34B9D70D7184A0E1267ACAF1F28B92D739805FB0761B6D61E
  - Portable ZIP SHA-256: 88AF2D230C820AE3C0C355F661B7FB30F62D4AC010E63ED4E0135F133CB70CBD
  - App EXE SHA-256: 1079AA5C4FC12C0793D6B89264D424BBA63C20E6D7652D5758943449BE3CCC89
  - Setup 46.5 MB / Portable 64.1 MB.
- 서명 상태: 설치본과 앱 실행 파일 모두 미서명이다(기존과 동일).

### 2026-09-24 (v1.9.1)

- Version: 1.9.0 → 1.9.1
- Release/build date: 2026-09-24
- Summary: v1.9.0 형상 시뮬레이션에 대한 사용자 피드백 2건 반영.
  1. **계산을 가볍게** — "계산 후 공정 선택 시 산출되는 모양만 보이면
     될 것 같아 실시간 시물레이션은 너무 무겁네." 재생/커서 이동
     프레임마다(`set_cursor_seq`) STOCK을 다시 깎던 것을 없애고,
     **공정 필터에서 선택이 바뀔 때만**(`update_visible_paths` ->
     `_sim_recompute_for_selection`) 계산하도록 바꿨다. 선택된 공정
     중 가장 뒤(seq가 큰) 공정 끝까지 누적 절삭 결과 하나만 계산해
     보여준다 — 전체 공정 기준 누적은 그대로(결정 G), 계산 자체(Z-map
     엔진·스냅샷·되돌리기)는 손대지 않고 "언제 부르는가"만 바꿨다.
     `apply_stock_spec()`([적용] 버튼)도 같은 기준으로 맞췄다.
  2. **절삭면에 공구 색 입히기** — "추가로 공구툴패스 색을 가공
     모델에 입혀줘." `nc_sim.ZMapStock`이 XY 칸마다 "마지막으로 깎은
     공구 색 id"(`color_ids`)를 함께 들고 있다가, `to_mesh(color_map=...)`
     로 윗면 정점마다 그 공구의 RGBA를 입힌다(옆벽/바닥/미절삭 칸은
     회색 기본색). 색 id는 공정 순번이라 툴패스 선 색(`tool_color_for_
     index`)과 그대로 맞아떨어진다. 스냅샷/되돌리기에도 색이 함께
     저장·복원된다.
  - `nc_sim.ZMapStock.snapshot()`/`.restore()`가 이제 `(heights,
    color_ids)` 튜플을 주고받는다(내부 API, 호출부 전부 갱신).
  - `to_mesh()`가 `(verts, faces, colors)` 3-튜플을 돌려준다(기존
    2-튜플에서 변경, 내부 API).
- Open source software: 추가 없음(기존 numpy만 사용).
- Verification: `python -m pytest` → 377 passed, 1 skipped, 10 subtests
  passed(`tests/test_nc_sim.py` 30건 — 색 관련 신규 3건 포함). 2공구
  데모 프로그램으로 스크린샷 확인 — 서로 다른 공정이 절삭면에 각자
  다른 색(주황/청록)으로 표시됨을 확인. 재생 커서만 움직였을 때는
  절삭이 다시 계산되지 않고(무겁던 부분 제거), 공정 필터 선택을 바꿀
  때만 계산됨을 별도 검증.
- Installer/package status: **생성 완료**.
  - `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` — onedir, UPX 비활성.
  - `ISCC.exe NC_Tool_List.iss`(Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.9.1.exe`.
  - 포터블: `installer\NC_Tool_List_Portable_v1.9.1.zip`(구 v1.9.0 패키지는 삭제).
  - dist 폴더의 exe를 직접 기동해 정상 실행 확인.
  - Setup EXE SHA-256: FF1E7B2A045359C0BCC3B588885647E970B501A6F31E8FE53D1A9BD3C86AE98D
  - Portable ZIP SHA-256: 3B832D6B836DC59A7221D7CB89950EB6C6070D1FB4188163141FCC487DFD34D7
  - App EXE SHA-256: 58D881BEC6D3CB3E034AF6DD198B9C7C274D388B504367E96C7BF2DC353EC94B
  - Setup 46.5 MB / Portable 64.1 MB.
- 서명 상태: 설치본과 앱 실행 파일 모두 미서명이다(기존과 동일).
- 참고: 이전 빌드 검증 중 강제 종료되지 않은 exe 프로세스가 남아
  `SingleInstanceTests` 테스트 1건을 일시적으로 실패시킨 적이 있다
  (코드 문제 아님) — 패키징 검증 후에는 launched exe를 확실히 종료
  했는지 확인할 것.

### 2026-09-23 (v1.9.0)

- Version: 1.8.4 → 1.9.0
- Release/build date: 2026-09-23
- Summary: 밀링 3축 형상 가공 시뮬레이션(신규 기능) — 사용자 확정(2026-09-23,
  결정 A~H 승인)에 따라 구현.
  - 새 모듈 `nc_sim.py`(순수 numpy, Qt 비의존): 공구 형상(ToolShape) —
    FLAT/DYNAMIC E/M은 평바닥, FILLET E/M·CUTTER·FACE MILL은 바닥 R,
    BALL E/M은 반구, DRILL은 SIG 각도(기본 118도) 원뿔, PL 값이 있는 그
    외 공구는 45도 챔퍼(각진 U자), 나머지는 평바닥 원기둥으로 대체.
    StockSpec(T/W/L 축 배정·기준 위치·추가 이동 -> bounds),
    ZMapStock(Z-map 절삭·스냅샷·삼각형 더미 메쉬),
    write_stl_binary(바이너리 STL, 외부 의존성 없음).
  - `NC_Tool_List.py`: `tool_shape_map_from_rows()`로 툴리스트 값을
    뷰어에 전달, 필터 바에 `[소재]` 버튼 추가(선반 모드에서는 숨김).
  - `nc_viewer_widget.py`: `StockDialog` 팝업(T/W/L·축 배정 스왑·기준
    위치·추가 이동·해상도·툴패스 범위 맞추기·STL 내보내기), 재생
    위치(seq)와 연동한 증분 절삭/공정 경계 스냅샷 되돌리기, G68.2~G69
    구간 자동 제외, 가공 경로 선 표시/숨기기 토글, 메쉬 표시.
  - 소재를 설정한 적이 없으면 툴패스 범위 + 여유 2mm로 자동 채움, 설정은
    전역 하나만 기억, 공구 필터와 무관하게 전체 공정을 절삭.
  - **3축 전용** — 3+2(G68.2)/동시 5축 실제 절삭, 선반 모드 형상 표시는
    범위 밖(LATHE_MODE_GUIDELINES.md 그대로 유지). 다음 단계에서 확장
    검토.
  - 버그 수정: `(G68.2 INDEX CHG.)` 같은 괄호 주석 문구까지 그대로
    매칭해 실제 명령보다 앞서 경사면 구간으로 잘못 켜지던 문제 —
    `_code_without_comments()`로 주석을 걷어낸 코드 부분만 보도록 수정.
  - 실행 화면(3D 뷰어 + 소재 설정 팝업)을 스크린샷으로 확인해 STOCK
    절삭 결과가 올바르게 표시됨을 검증(간단한 3축 데모 프로그램 사용 —
    제공된 실 샘플 `ncdata.nc`는 처음부터 끝까지 G68.2 3+2 가공이라
    전량 제외 대상이었음).
- Open source software: 추가 없음(신규 모듈 `nc_sim.py`는 numpy만 사용,
  이미 쓰고 있던 의존성).
- Verification: `python -m pytest` → 375 passed, 1 skipped, 10 subtests
  passed(신규 `tests/test_nc_sim.py` 27건 포함). 실제 샘플(ncdata.nc)로
  형상 생성 -> 소재 적용 -> 재생 -> 되감기 -> STL 내보내기까지 수동
  스모크 테스트 확인.
- Installer/package status: **생성 완료**.
  - `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` — onedir, UPX 비활성.
  - `ISCC.exe NC_Tool_List.iss`(Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.9.0.exe`.
  - 포터블: `installer\NC_Tool_List_Portable_v1.9.0.zip`.
  - dist 폴더의 exe를 직접 기동해 정상 실행 확인(2회 빌드 모두).
  - Setup EXE SHA-256: 592F0AA5F5D21E044DEFC468D0ED4E65F7A7BB7B16413D2A5A041DB0453A354C
  - Portable ZIP SHA-256: DD0F56FD2E02B4FA7CE3147D3E231C0C2A1CBF2075F3E22B0AC38C8BD8D453DA
  - App EXE SHA-256: 35AED497A6F83E3E8D0377744D43C2CCB09B3287BD0BFBF4B2B46AFDF09FD733
  - Setup 46.5 MB / Portable 64.1 MB.
- 서명 상태: 설치본과 앱 실행 파일 모두 미서명이다(기존과 동일).
- 참고: 이 빌드는 작업 worktree(`worktree-v190-sim-plan`)에서 만들었다.
  메인 브랜치에 병합한 뒤 배포용으로 다시 빌드하는 것을 권장한다.

### 2026-09-22 (v1.8.4)

- Version: 1.8.3 → 1.8.4
- Release/build date: 2026-09-22
- Summary: (1) 밀링 고정 사이클이 G80까지 모달로 반복되도록 고쳤고,
  (2) 그래픽 안전 모드 화면에서 실행 중인 계정에 GPU 선호도를 직접 쓰는
  버튼을 넣었다(v1.8.3에서 남긴 후속 조치).

**(1) 밀링/MCT 고정 사이클 모달 반복 — 사용자 리포트**

- 증상: "g98 g81 등 사이클 동작시 다음 좌표가 나오면 g80을 만날 때까지는
  동일한 동작인데 지금은 g0 라인으로만 표기됨".
- 원인: 사이클 줄 끝에서 `cz`를 **가공 깊이**로 남겨 뒀다. 다음 줄이 그
  깊이를 출발 높이로 물려받고, R은 "현재 Z"를 깊이는 "직전 `cz`"를 폴백으로
  써서 접근/R점/깊이/복귀 네 점이 전부 같은 Z에 겹쳤다. 그래서 화면에는
  구멍 사이를 잇는 급속 직선 하나만 보였다. 재현 결과 후속 구멍의 네 점이
  전부 `Z=-5`(깊이)로 찍히는 것을 확인했다.
- 수정: R 평면과 가공 깊이를 모달 상태(`mill_cycle_r`, `mill_cycle_depth`)로
  들고, 사이클 진입 시점의 Z를 초기점 높이(`mill_cycle_initial_z`)로 기억한다.
  구멍마다 복귀 높이(G98=초기점, G99=R점)까지 그린 뒤 `cz`를 그 높이로
  되돌린다.
- **동작 변경(의도적):** `g98_active`의 초기값을 False → True로 바꿨다.
  Fanuc 전원 투입 기본값이 G98(초기점 복귀)이다. 예전에는 G98이 없으면
  복귀를 아예 안 그렸는데, 실제 기계에서 복귀하지 않는 경우는 없고 그
  모델이 위 버그의 뿌리였다. 이 때문에 G98 없는 사이클의 전개가 3점 →
  4점으로 늘어난다. 기존 테스트 3건(`test_mct_g87_g88_g89_g74_g76_...`,
  `test_mct_g73_is_still_recognized_...`, `test_mct_g80_cancels_cycle`)의
  기대값을 근거와 함께 갱신했다.
- G80 취소 줄의 모션 타입이 `"G80"`으로 남아 그 줄의 이동이 CUT(절삭)으로
  분류돼 절삭선으로 그려지던 것도 급속(G00)으로 바로잡았다.
- 검증한 시나리오: 여러 구멍 반복(G98), G99 R점 복귀, 도중 Z 변경의 모달
  승계, 사이클 도중 G99→G98 전환, G83 + 여러 구멍, G80 이후 복귀.
- 선반 경로는 건드리지 않았다(가이드라인 0항) — 선반 사이클은 별도
  `lathe_cycle_*` 상태를 쓰고 이번 변경은 밀링 분기에만 있다.

**(2) 안전 모드의 그래픽 어댑터 버튼**

- v1.8.3에서 남긴 후속 조치를 구현했다. 안전 모드 화면에 "① 고성능
  그래픽(외장)으로 지정 / ① 절전 그래픽(내장)으로 지정 / Windows 자동
  선택으로 되돌리기" 버튼과 현재 설정 표시를 넣고, 그 아래에 기존
  "② 3D Viewer 다시 사용" 버튼을 둔다.
- 앱이 **실행 중인 계정의** HKCU에 직접 쓴다(`winreg`). 설치본의 HKCU
  기록만으로 부족한 이유는 두 가지다: 관리자 승격 계정이 다르면 값이 그
  관리자 하이브로 가고(ISCC가 매 컴파일마다 경고한다), 포터블 ZIP에는
  설치 과정 자체가 없다.
- **사용자가 누를 때만 쓴다.** 앱이 자동으로 고성능을 강제하면, 외장 GPU
  드라이버가 고장난 PC를 오히려 망가뜨릴 수 있다.
- 빌드 검증 중 또 하나: 카운터 파일을 `utf-8`로만 읽고 있어 BOM이 붙으면
  파싱이 깨져 안전 모드가 영영 안 걸렸다. 사람이 메모장으로 열어 저장하면
  붙는다. `utf-8-sig`로 읽도록 고치고 회귀 테스트를 넣었다.
- Verification: `python -m pytest tests/test_nc_tool_list.py` → 263 passed,
  1 skipped, 0 failed(사이클 회귀 테스트 2건, GPU 선호도 테스트 2건 신규).
  프리즈된 exe로 **정상 기동 / 강제 안전 모드(BOM 유·무 양쪽)** 를 확인했고,
  안전 모드에서는 플래그가 자동 해제되지 않는 것도 확인했다.
- Installer/package status: **생성 완료**.
  - `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` — onedir, UPX 비활성.
  - `ISCC.exe NC_Tool_List.iss`(Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.8.4.exe`
    (컴파일 54.141초).
  - 포터블: `installer\NC_Tool_List_Portable_v1.8.4.zip`.
  - 세 경로(dist / 포터블 압축 해제 / `C:\NC_Tool_List` 설치본) 모두 기동
    확인, 설치 후 레지스트리에
    `C:\NC_Tool_List\NC_Tool_List.exe = GpuPreference=2;` 기록 확인.
  - Setup EXE SHA-256: 5D8376A1C317EFEDFA84C88AEFE62A6CFF2E08556B1DF0D6160A2CA3B38E37F1
  - Portable ZIP SHA-256: 78DD35C81FE1D939D0A850A06FEC2BFD0246BB46EA5BA696D8EC01D888CE49AA
  - App EXE SHA-256: B7DE67D9DFE49C571A355CCA40CE57FE5E6CDF1B306B3E1D82156435C43021AA
  - Setup 46.5 MB / Portable 64.1 MB.
- ISCC의 HKCU/admin 경고는 그대로 남아 있다(설치본 항목에 한함). 이제는
  위 (2)의 앱 내 버튼이 그 경로를 보완하므로 실사용상 공백은 없다.
- 서명 상태: 설치본과 앱 실행 파일 모두 미서명이다.

### 2026-09-21 (v1.8.3)

- Version: 1.8.2 → 1.8.3
- Release/build date: 2026-09-21
- Summary: 특정 현장 PC에서 설치 후 창만 깜박이고 즉시 종료되던 문제의
  원인이 **보안 프로그램이 아니라 그래픽(OpenGL)**으로 확인됐다. 사용자가
  Windows 설정 → 시스템 → 디스플레이 → 그래픽에서 이 프로그램의 어댑터를
  직접 지정하자 정상 실행됐다. 즉 그 PC의 기본 어댑터 OpenGL 드라이버가
  3D Viewer의 GL 컨텍스트를 만드는 도중 프로세스를 죽인 것이다. v1.4.3
  조사에서 AhnLab을 배제했던 결론과도 일치한다(해당 기록은 아래 2026-09-04
  항목).
- 왜 잡히지 않았나: 드라이버 안에서 나는 네이티브 크래시(ntdll,
  0xC0000409)이므로 Python 예외가 아니다. `try/except`로 못 잡고
  `startup.log`에도 흔적이 남지 않으며, 화면에는 "창이 깜박이고 종료"로만
  보인다.
- 조치 1 — 설치본 GPU 선호도 고정 (`NC_Tool_List.iss`):
  `HKCU\Software\Microsoft\DirectX\UserGpuPreferences`에 설치된 exe 경로를
  값 이름으로 `GpuPreference=2;`(고성능)를 기록한다. 이 키가 바로 위의
  Windows 그래픽 설정 화면이 값을 저장하는 곳이라, 사용자가 손으로 한 조치를
  설치 시점에 미리 넣어 두는 것과 같다. GPU가 하나뿐인 PC에서는 Windows가
  이 값을 무시하므로 부작용이 없다. `uninsdeletevalue`로 제거 시 함께 지운다.
- 조치 2 — 그래픽 안전 모드 (`NC_Tool_List.py`): 네이티브 크래시는 프로세스
  안에서 못 잡으므로 프로세스 밖에 흔적을 남긴다. GL을 건드리기 직전에
  `%LOCALAPPDATA%\NC_Tool_List\viewer_gl_unsafe.flag`에 카운터를 올리고,
  창이 뜬 뒤 `confirm_gl_healthy()`까지 살아서 도달하면 지운다. 확인 없이
  끝난 실행이 연속 `GL_SAFE_MODE_STRIKE_LIMIT`(=2)회 쌓이면 다음 실행은
  3D Viewer를 아예 만들지 않고 `ViewerFallbackWidget`으로 뜬다. 공구 리스트
  생성/복사/PDF 출력은 그대로 쓸 수 있다.
- 1회가 아니라 2회인 이유: 사용자가 기동 직후 창을 강제로 닫거나 작업
  관리자로 죽이면 드라이버가 멀쩡해도 흔적이 남는다. 진짜 드라이버 크래시는
  매번 재현되므로 금방 한계에 도달하고, 한 번의 강제 종료는 다음 정상 실행이
  카운터를 0으로 되돌린다.
- 안전 모드 화면에는 드라이버 업데이트/그래픽 어댑터 재지정 안내와
  "3D Viewer 다시 사용 (재시작 필요)" 버튼이 있다. 이 버튼만이 플래그를
  해제한다 — 안전 모드로 뜬 실행은 GL을 건드리지 않았으므로 "GL이 멀쩡하다"는
  근거가 없고, 여기서 자동 해제하면 크래시 → 안전 모드 → 크래시 무한 반복이
  된다.
- 덤: `confirm_gl_healthy()`가 시작 직후 컨텍스트를 확정하므로, 이제
  `OpenGL vendor/renderer/version` 줄이 (Viewer 모드에 한 번도 안 들어간
  실행에서도) 항상 `startup.log`에 남는다. 앞으로 뷰어 관련 신고가 오면 이
  줄부터 볼 것.
- 다시 강조 — **소프트웨어 OpenGL 강제는 해법이 아니다.** v1.4.4에서 검은
  화면 회귀를 냈고 회귀 테스트가 걸려 있다. 이번 작업도 그 규칙을 지켰다.
- Verification: `python -m pytest tests/test_nc_tool_list.py` → 258 passed,
  1 skipped, 0 failed. 안전 모드 생애주기는 별도 스모크 실행으로 확인
  (정상 실행 → `NCViewerWidget` + 카운터 0, 강제로 2회 누적 → 
  `ViewerFallbackWidget(safe_mode=True)` + 카운터 유지).
- 주의(테스트): 테스트는 한 프로세스에서 App을 수십 번 만들며 이벤트 루프를
  돌리지 않아 GL 확인이 영영 오지 않는다. 그래서 `tests/test_nc_tool_list.py`
  상단이 `NC_TOOL_LIST_GL_SAFE_MODE=0`으로 이 장치를 끈다. 장치 자체는 전용
  테스트가 함수를 직접 불러 검증한다.
- **빌드 검증 중 잡은 실제 결함(중요):** 첫 빌드의 프리즈된 exe를 실행했더니
  멀쩡한 개발 PC가 안전 모드로 떴다 — `viewer_gl_unsafe.flag`에 20회가
  쌓여 있었다. 원인은 그래픽이 아니라 코드였다. `mark_viewer_gl_pending()`이
  `NC_TOOL_LIST_GL_SAFE_MODE=0` opt-out을 무시해, 테스트가 App을 만들 때마다
  **사용자의 실제 카운터 파일**을 올렸고(이벤트 루프가 없어 확인은 영영 오지
  않는다) 그게 그대로 남아 있었던 것이다. opt-out이 "세지도 않는다"가 되도록
  고치고 전용 회귀 테스트를 추가했다. **교훈: 프로세스 밖 상태를 쓰는 장치는
  opt-out이 읽기뿐 아니라 쓰기까지 막아야 한다.** 안 그러면 테스트가 사용자
  상태를 오염시킨다(같은 계열의 함정: QSettings 공유).
- Installer/package status: **생성 완료**(사용자 직접 지시로 빌드).
  - `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` — onedir, UPX 비활성.
  - `ISCC.exe NC_Tool_List.iss`(Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.8.3.exe`
    (컴파일 58.671초).
  - 포터블: `installer\NC_Tool_List_Portable_v1.8.3.zip` (315 엔트리, 기존
    릴리스와 같은 구조 — `NC_Tool_List.exe`와 `_internal\`이 ZIP 루트에 온다).
  - 빌드 검증: 프리즈된 exe의 파일/제품 버전이 `1.8.3.0`으로 찍히고,
    **세 경로(dist 직접 실행 / 포터블 ZIP 압축 해제 후 실행 / `C:\NC_Tool_List`
    설치본 실행) 모두** 트레이스백 없이 기동하며 `startup.log`에
    `Starting Sum Path v1.8.3 frozen=True`와 새 OpenGL 줄이 남는 것을 확인했다.
  - **새 기능의 실기 확인**: 이 PC의 실제 GPU에서
    `OpenGL vendor=Intel renderer=Intel(R) Iris(R) Plus Graphics version=4.6.0 - Build 31.0.101.2130`이
    매 실행 기록됐고(Viewer 모드에 들어가지 않아도), 실행 후 안전 모드 플래그가
    정상 해제됐다.
  - **레지스트리 확인**: 무인 설치(`/VERYSILENT`) 후
    `HKCU\Software\Microsoft\DirectX\UserGpuPreferences`에
    `C:\NC_Tool_List\NC_Tool_List.exe = GpuPreference=2;`가 실제로 기록된 것을
    확인했다(설치 전에는 키 자체가 없었다).
  - Setup EXE SHA-256: 4A5AC178F2858F38B4D6765B65956E31E295DF06FE3784B4D3C1ECD09C75C974
  - Portable ZIP SHA-256: FFB3002167B042495C5222BEA9545AB9834D85B7C400F399AC9FF6ACBCCF2F12
  - App EXE SHA-256: 2F9A12681D7544CBF2586319D2092717A5CE5A9016FFE3146FF23955379C5028
  - Setup 46.5 MB / Portable 64.1 MB.
- **ISCC 경고 — 후속 조치 필요:** 컴파일 시 Inno Setup이 경고를 냈다.
  `PrivilegesRequired=admin`인데 스크립트가 per-user 영역(HKCU)을 쓴다는 것이다.
  기존 HKCR 파일 연결은 관리자 설치에서 `HKLM\Software\Classes`로 매핑돼
  문제가 없지만, 새로 넣은 `UserGpuPreferences`는 **HKCU 전용**이다(Windows가
  HKLM에서는 읽지 않는다). 설치를 시작한 작업자가 관리자가 아니라 UAC에서
  *다른* 관리자 계정으로 승격하면, 값이 그 관리자 하이브에 들어가고 정작 앱을
  쓰는 계정에는 적용되지 않는다. 이 개발 PC에서는 같은 계정이 승격해 정상
  기록됐으므로 이 경로로는 재현되지 않는다.
  - 권장 후속: 안전 모드 화면의 안내 옆에 "이 프로그램을 고성능 그래픽으로
    지정" 버튼을 넣어 **실행 중인 계정의** HKCU에 직접 쓰게 한다. 사용자가
    누를 때만 동작하므로 멀쩡한 PC의 GPU 선택을 임의로 바꾸지 않고(외장 GPU
    드라이버가 고장난 PC를 오히려 망가뜨릴 위험이 없다), 설치 과정이 없는
    포터블 ZIP의 공백도 같이 메운다.
- 남은 항목: **포터블 ZIP**에는 GPU 선호도 레지스트리 항목이 들어가지 않는다
  (설치 과정이 없으므로). 포터블 사용자는 현재로서는 그래픽 안전 모드와 수동
  그래픽 설정으로 대응한다 — 위 후속 조치가 이 공백도 함께 메운다.
- 서명 상태: 설치본과 앱 실행 파일 모두 미서명이다(이전 버전과 동일).

### 2026-09-13 (SumPath License Maker v1.3.0 — NC_Tool_List는 변경 없음, v1.8.2 그대로)

- Version: SumPath License Maker 1.2.0 → 1.3.0 (NC_Tool_List, `sumpath_license.py` 변경 없음)
- Release/build date: 2026-09-13
- Summary: 사용자가 v1.2.0의 "USB 등 외부 파일에서 키 불러오기..."
  버튼으로는 부족하다고 정정했다 — 실제로 원한 것은 "발급 프로그램
  자체를 USB에서 실행하고, 서명 키도 USB에 저장돼 있어서 다른
  컴퓨터에 꽂아도 클릭 한 번 없이 즉시 발급되는" 완전 포터블
  방식이었다. 이어서 "발급되면 자동으로 프로그램 폴더로 이동"까지
  요청해, 발급 결과 저장 방식도 함께 바꿨다.
  1. **포터블(USB) 키 자동 인식** — `maker_dir()`이 이제 exe와 같은
     폴더(`portable_dir()`)에 `signing_key.pem`이 있으면 그 폴더를
     그대로 쓴다. `%APPDATA%`는 전혀 거치지 않는다. USB에
     `SumPath_License_Maker.exe`와 `signing_key.pem`을 나란히
     넣어 두면, 어느 PC에 꽂아 실행하든 창을 열자마자(`_refresh_key_status()`
     는 `__init__`에서 자동 호출됨) 키가 자동으로 인식되고 발급
     버튼이 바로 활성화된다 — 클릭 한 번도 필요 없다. `signing_key.pem`
     이 그 폴더에 없으면 기존처럼 `%APPDATA%\SumPath License
     Maker\`를 쓴다(v1.2.0까지의 동작과 동일 — 이미 그렇게 설치된
     PC는 변화 없음). v1.2.0의 "USB 등 외부 파일에서 키 불러오기..."
     버튼은 그대로 남겨 뒀다(파일명이 다르거나 다른 위치에 둔
     경우를 위한 수동 대안).
  2. **발급 결과 자동 저장** — "라이선스 발급"을 누르면 더는 저장
     대화상자로 위치를 묻지 않는다. exe와 같은 폴더 밑
     `발급된 라이선스\` 폴더(`issued_license_dir()`, 포터블 키
     사용 여부와 무관하게 항상 exe 위치 기준)에 자동으로 저장된다 —
     USB에 프로그램을 두고 쓰면 발급 결과도 그 USB에 그대로 남아
     바로 배포할 수 있다. 같은 조건(사용자/PC 코드/기간/시작일)으로
     다시 발급해 파일명이 겹치면 `license_id`(uuid) 일부를 붙여
     기존 파일을 덮어쓰지 않는다.
  3. **상태 표시 개선** — 서명 키가 준비되면 상태 줄에 포터블
     모드인지("이 프로그램과 같은 폴더의 키를 자동으로 사용 중")
     아니면 `%APPDATA%` 경로를 쓰는지 표시한다. 발급 완료 메시지도
     "발급 완료(자동 저장): <경로>"로 바뀌었다.
- Open source software used: 변경 없음.
- Tests: `tests/test_license.py`에 `LicenseMakerPortableModeTests`
  3개(포터블 폴더 우선 인식, 키 없으면 %APPDATA% 폴백, 발급 결과
  폴더는 항상 exe 위치 기준) + `LicenseMakerAutoSaveIssuedFileUiTests`
  2개(발급 시 자동 저장 확인, 같은 조건 재발급 시 덮어쓰지 않음)
  추가 — 전체 85개 전부 통과(25.93초, 서브테스트 10개 포함).
- Installer/package status: **생성 완료**. SumPath License Maker만
  `python -m PyInstaller SumPath_License_Maker.spec --noconfirm
  --clean`로 재빌드해 `installer\SumPath_License_Maker_v1.3.0.zip`으로
  재배포(v1.1.0/v1.2.0 zip은 그대로 유지). 실행해 5초간 트레이스백
  없이 유지되는 것을 확인(정상 기동). NC_Tool_List 앱 설치본/포터블은
  변경이 없어 다시 만들지 않았다(v1.8.2 그대로 유효).
  - Maker v1.3.0 ZIP SHA-256: C39AA5CE508E013D32EBD50C045E3105CE4A709311AB5EFDB3EA2FF57D3D1BFB
  - Maker v1.3.0 EXE SHA-256: C657BED91289585DC25077785CC40C442A085356FC3F504DE292414B0999B2E7
  - 포터블/자동 인식 로직(`maker_dir()`이 exe와 같은 폴더의
    `signing_key.pem`을 우선하는 것, `issued_license_dir()`이 항상
    exe 위치를 기준으로 하는 것)은 `sumpath_license.py`의
    `bundled_license_path()`와 같은 `sys.frozen`/`sys.executable`
    패턴을 그대로 따른 것이라 프리즈된 exe에서도 동일하게 동작한다 —
    다만 실제 USB에 꽂아 다른 PC에서 발급까지 해 보는 손 테스트는
    사용자가 직접 확인해 주는 게 좋다(자동화 테스트는 소스 레벨
    함수 단위로 커버했다).

### 2026-09-13 (SumPath License Maker v1.2.0)

- Version: SumPath License Maker 1.1.0 → 1.2.0 (NC_Tool_List, `sumpath_license.py` 변경 없음)
- Release/build date: 2026-09-13
- Summary: 사용자 요청(2026-09-13) — "라이센스 작성 파일 인증서를 USB에서
  보관하고 읽을 수 있나?"에 답한 뒤, 발급 프로그램(SumPath License
  Maker)에 **"USB 등 외부 파일에서 키 불러오기..."** 버튼을 추가했다.
  1. **기존 방식의 한계** — 발급 프로그램은 서명 개인키를 항상
     `%APPDATA%\SumPath License Maker\signing_key.pem`(고정 경로)에서만
     읽었다. USB에 개인키를 보관하고 발급할 때만 꽂아 쓰려면, 매번 그
     경로로 복사했다가 끝나면 지우는 수작업이 필요했다.
  2. **새 버튼** — `_load_external_key()`가 파일 선택 대화상자로 임의
     경로(USB 포함)의 `.pem` 파일을 읽어 `self.signing_key`에 바로
     쓴다. **PC 디스크(`signing_key_path()`)에는 전혀 쓰지 않는다** —
     프로그램을 닫거나 다른 키를 불러오면 메모리에서 사라지고, 다시
     쓰려면 그 버튼으로 다시 불러와야 한다. 상태 표시 줄에 불러온
     파일 경로와 "디스크에 저장하지 않았다"는 안내를 같이 보여준다.
  3. **리팩터링** — 기존 `_refresh_key_status()`(디스크에서 읽어 상태
     갱신)와 새 경로가 상태 표시/버튼 활성화 로직을 공유하도록
     `_apply_key_state(note=None)`로 뽑아냈다. `note`에 키 출처를
     넣어 두 경로("디스크에서 읽음" vs "외부 파일에서 불러옴")를 같은
     화면에서 구분해 보여준다.
  4. **방어적 수정** — `public_key_matches_app()`이 Raw 인코딩을
     지원하지 않는 키 타입(RSA/EC 등, 사용자가 실수로 엉뚱한 키 파일을
     골랐을 때)을 만나면 예외 대신 `False`(불일치)를 돌려주도록
     고쳤다 — 이전에는 그런 파일을 발급 프로그램에서 열면(표준 위치든
     이번 새 버튼이든) 처리되지 않은 예외로 죽을 수 있었다.
  5. **기존 라이선스 파일 형식/검증 로직은 전혀 건드리지 않았다** —
     `sumpath_license.py`, `NC_Tool_List.py` 변경 없음. 이미 발급된
     라이선스나 설치된 앱(v1.8.2)에는 영향이 없다.
- Open source software used: 변경 없음(`cryptography`는 이미 발급
  프로그램에만 있었음).
- Tests: `tests/test_license.py`에 `LicenseMakerExternalKeyUiTests` 3개
  추가(외부 키 로드 후 발급 가능·표준 경로 무변경 확인, 잘못된 파일
  선택 시 크래시 없이 거부, 대화상자 취소 시 기존 상태 유지) — 전체
  80개 전부 통과(23.11초, 서브테스트 10개 포함). `test_no_private_key_material_embedded_in_source`
  등 기존 봉인 테스트도 그대로 통과.
- Installer/package status: **생성 완료**. NC_Tool_List용 설치본/포터블은
  변경이 없어 다시 만들지 않았다(v1.8.2 그대로 유효). SumPath License
  Maker만 `python -m PyInstaller SumPath_License_Maker.spec --noconfirm
  --clean`로 재빌드해 `installer\SumPath_License_Maker_v1.2.0.zip`(새
  파일명 — v1.1.0 zip은 그대로 남겨 둠)으로 재패키징했다. 실행해 5초간
  트레이스백 없이 유지되는 것을 확인(정상 기동).
  - Maker v1.2.0 ZIP SHA-256: 839477164E0654DB4037E20F53AE14BB330891D33AF80571FE422A81F50A5C22
  - Maker v1.2.0 EXE SHA-256: 40F05F3E67D42C120DBEB6AA7E5C0462CAF968AB4502C5972F27DCFDE8EFD5AF

### 2026-09-13 (v1.8.2)

- Version: 1.8.2
- Release/build date: 2026-09-13
- Summary: 사용자 보고(2026-09-13) — v1.8.1로 영구 라이선스를 발급/등록해
  보다가 두 가지를 확인했다: (1) 발급 프로그램은 발급 직후 파일 저장
  대화상자에서 고른 위치에만 `.lic`을 만든다(자동 위치 없음) — 실제
  코드에는 문제가 없었고, 이는 zip을 풀지 않고 실행했거나 저장 경로를
  놓친 사용 습관 문제로 판단했다(코드 변경 없음). (2) 이미 유효한
  라이선스/체험판이 있는 PC에서는 시작 시 등록 창이 뜨지 않는 것이
  의도된 동작임을 확인했다(설정 → 라이선스 → "라이선스 파일
  등록/교체..."로 언제든 교체 가능, 코드 변경 없음). 이 과정에서 실제
  버그 하나를 찾아 고쳤다:
  1. **`register_license_file()`의 `trial_started` 소실 버그** —
     라이선스 파일을 새로 등록/교체할 때 `license_state.json`을
     `{'last_seen': ...}`로 통째로 덮어써, 체험판을 쓰다가 정식
     라이선스를 등록하면 `trial_started` 기록이 사라졌다. 이 상태에서
     나중에 그 라이선스가 만료되거나 다른 계정에서 실행하면 30일
     체험판이 다시 시작될 수 있는 구멍이었다(라이선스를 지우고 다시
     등록하는 식으로 반복하면 체험판을 계속 연장 가능). 이제
     `register_license_file()`은 기존 상태에 `trial_started`가 있으면
     그대로 보존하고 `last_seen`만 새로 기록한다(`sumpath_license.py`).
     `read_trial_started()`가 공용 폴더/레지스트리 중 더 이른 날짜를
     쓰는 기존 로직(v1.8.1 결정 B)과 합쳐, 라이선스를 몇 번을 교체해도
     맨 처음 체험 시작일만 유효하게 됐다.
- Open source software used: 변경 없음.
- Tests: `tests/test_license.py`에 회귀 테스트 2개 추가
  (`test_register_license_file_preserves_trial_started`,
  `test_register_license_file_without_prior_trial_state`) — 총 77개
  전부 통과(60.37초). `tests/test_nc_tool_list.py` 포함 전체 스위트
  (331개 + 서브테스트 10개)도 재실행해 330 passed, 1 skipped을 확인 —
  `ToolListModeComboTests::test_switching_to_lathe_changes_table_schema_and_machine`
  1개가 이 개발 PC의 실제 QSettings(`HKCU\Software\NC Tool List\EmbeddedViewer`)에
  남아 있던 이전 수동 테스트의 장비 선택 값 때문에 실패했다(라이선스 변경과
  무관한 파일 — `sumpath_license.py`/`tests/test_license.py`만 건드렸음 —
  이고, 단독 실행해도 같은 값으로 실패해 테스트 순서 문제가 아니라 이 PC의
  QSettings 오염임을 확인함; 격리된 CI/클린 PC에서는 재현되지 않을
  환경 문제로, 사용자 실제 설정을 건드리지 않기 위해 이번 릴리스에서는
  건드리지 않음).
- Installer/package status: **생성 완료**(사용자 직접 지시로 빌드).
  - `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` — onedir, UPX 비활성.
  - `ISCC.exe NC_Tool_List.iss`(Inno Setup 6.5.2) — `installer\NC_Tool_List_Setup_v1.8.2.exe`
    (컴파일 117.343초).
  - 포터블: `installer\NC_Tool_List_Portable_v1.8.2.zip`.
  - 빌드 검증: 프리즈된 `NC_Tool_List.exe`의 파일/제품 버전이 `1.8.2.0`로
    찍히고, 실행하면(6초 대기 후 정상 종료) `startup.log`에 트레이스백
    없이 `Starting Sum Path v1.8.2 frozen=True`가 남는 것을 확인했다.
  - Setup EXE SHA-256: DE965301479688D11240FFD581484465D6CC08B3137D5C3E7F342E6C5AC6AB61
  - Portable ZIP SHA-256: 7186FA127D72AB9B9F0B6C852B1B956C1533ADCA275424DFAEA66633BBB2939A
  - App EXE SHA-256: 8F442B70CE8D7436245B2EDDCD514A35ABA2E4937BCEADD07945FF305172B4D9
  - **발급 프로그램(SumPath License Maker, 별도 배포물)** — 버전은
    1.1.0 그대로다(발급 프로그램 자체의 동작은 바뀌지 않았고, 함께
    번들되는 공용 모듈 `sumpath_license.py`만 고쳐졌다). 그래도 고친
    모듈을 반영하기 위해 `SumPath_License_Maker.spec`으로 다시 빌드하고
    `installer\SumPath_License_Maker_v1.1.0.zip`을 새로 패키징했다(같은
    파일명, 이전 v1.8.1용 빌드를 덮어씀). 정상 기동 확인(5초간 트레이스백
    없이 실행 유지).
    - Maker ZIP SHA-256: FCFA32340A62AC395B03182E37493AEB57DE6EB93D2D12802EA2BCF959DEFD2C
    - Maker EXE SHA-256: 1980259F62991D2BA31AE7B5CDA32A5D5BA1EA39DDD1F3869E06C52F09753584
  - 이 개발 PC에는 여전히 v1.8.0에서 발급했던 실제 유효 라이선스(7일,
    사용 기한 2026-09-18)가 `C:\ProgramData\NC Tool List\license.lic`에
    남아 있다 — v1.8.1과 마찬가지로 그 정식 라이선스 경로로 메인 창까지
    정상 진입하는 것을 확인했다.

### 2026-09-12 (v1.8.1)

- Version: 1.8.1
- Release/build date: 2026-09-12
- Summary: 사용자 요청(2026-09-12). v1.8.0의 라이선스 제도에 두 가지를
  더했다(`v1.8.1_PLAN.md` 참고, 결정 A~F 전부 권장안대로 승인) — v1.8.0
  결정 B("유예 없음")를 뒤집는 변경이다.
  1. **30일 체험판** — 라이선스가 없거나 무효여도 설치 후 첫 실행부터 30일
     동안은 그대로 쓸 수 있다(`evaluate_trial()`). 체험 시작일은 공용 폴더
     (`license_state.json`)와 레지스트리(`HKCU\Software\NC Tool List\License`
     `TrialStarted`) 두 곳에 적고, 둘 중 더 이른 날짜를 진짜 시작일로 쓰며
     지워지거나 어긋난 쪽을 그 값으로 복구한다(`read_trial_started()`) — 한
     쪽만 지워서는 체험이 늘어나지 않는다. 시계 되돌림 방지(24시간 여유)도
     체험에 그대로 적용된다. 라이선스 파일이 있었지만 무효한 경우(다른
     PC·만료 등), 체험이 끝난 뒤에는 라이선스 쪽 실패 사유를 보여 준다 —
     체험 종료 문구로 뭉뚱그리지 않는다.
  2. **영구 라이선스** — `plan_days: 0` + `valid_until: null` 조합으로
     표현한다(형식 번호는 그대로 1). 서명·PC 고정·시작일 검사는 기간제와
     같고, 만료 검사만 건너뛴다(`days_left`는 `None`). 만료 임박 안내도
     뜨지 않는다.
  3. **발급 프로그램 기간 변경** — 라디오 버튼을 7일/30일/1년/3년에서
     **1년/3년/영구**로 바꾸고(`ISSUABLE_PLANS`) 기본 선택을 1년으로
     했다. `plan_label()`은 7일/30일도 계속 인식해 v1.8.0에서 이미 발급된
     파일은 그대로 표시된다(재발급만 막힘). 발급 프로그램 버전
     1.0.0 → 1.1.0.
  4. **화면** — 체험 중에는 제목 표시줄에 "— 체험판 (남은 N일)"이 붙는다
     (`App.update_title_for_license()`, `main()`과 1시간 재확인에서만
     갱신 — `App.__init__`의 기본 제목은 그대로 둬 `App()`을 직접 만드는
     기존 테스트에 영향 없음). 체험이 이번 실행에서 막 시작됐으면
     `main()`이 `window.show()` 뒤에 안내 창을 한 번 띄운다. About의
     라이선스 그룹은 체험판/영구 문구를 같이 보여주고, 버튼 이름을
     "라이선스 파일 등록/교체..."로 바꿨다(체험 중 최초 등록에도 쓰므로).
  5. **회귀 방지** — 처음에는 `App.__init__`에서 `QTimer.singleShot(0, ...)`
     로 시작 시점 체험 안내를 예약했으나, 기존 테스트 다수가 `App()` 생성
     직후 `qapp.processEvents()`를 호출해(v1.7.9 `showMaximized` 예약과
     같은 이유) 그 즉시-검사가 실제로 발동돼 "라이선스" 모달이 뜨며 테스트가
     멈추는 것을 발견하고 제거했다. 체험 안내/제목 갱신은 `main()`에서
     `window.show()` 뒤에 명시적으로만 부른다 — [[project_tests_share_real_qsettings]]
     와 같은 종류의 "숨은 전역 부작용" 함정이라 v1.8.0 기록에 이어 다시
     남겨 둔다.
- Open source software used: 변경 없음(PyQt5/pyqtgraph/numpy/reportlab,
  발급 프로그램만 `cryptography`).
- Tests: `tests/test_license.py` 75개(v1.8.0의 51개 + 신규 24개 — 체험
  시작/진행/30일째/31일째, 공용 폴더·레지스트리 상호 복구, 값이 어긋날 때
  더 이른 쪽 채택, 체험 중 시계 되돌림, 유효 라이선스가 체험보다 우선,
  무효 라이선스+체험 중엔 체험으로 통과, 무효 라이선스+체험 종료 시
  라이선스 사유 노출, 영구 라이선스 검증(먼 미래·시작 전·형식 오류·PC
  고정·변조), `LicenseStatus` 5-인자 호환, 발급 프로그램 라디오 버튼
  1년/3년/영구·기본 1년·영구 미리보기, 영구 발급 왕복·파일명, About/
  main() 소스 봉인) 전부 통과(27.55초). 기존 `tests/test_nc_tool_list.py`
  전체 재실행 결과는 아래 "빌드 검증"에 기록.
- Installer/package status: **생성 완료**(사용자 직접 지시로 빌드).
  - `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` — onedir, UPX 비활성.
  - `ISCC.exe NC_Tool_List.iss`(Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.8.1.exe`
    (컴파일 56.672초).
  - 포터블: `installer\NC_Tool_List_Portable_v1.8.1.zip` 64.1 MB.
  - 빌드 검증: 프리즈된 `NC_Tool_List.exe`의 파일/제품 버전이 `1.8.1.0`로
    찍히고, 실행하면 `startup.log`에 트레이스백 없이
    `Starting Sum Path v1.8.1 frozen=True`가 남는 것을 확인했다. 이
    개발 PC에는 이미 v1.8.0에서 발급했던 실제 유효 라이선스(7일,
    사용 기한 2026-09-18)가 `C:\ProgramData\NC Tool List\license.lic`에
    남아 있어, 체험판이 아니라 **그 정식 라이선스 경로로 메인 창까지
    정상 진입**하는 것을 실제로 확인했다(체험판 로직 자체는
    `tests/test_license.py`의 격리된 24개 신규 테스트로 별도 검증 완료).
  - Setup EXE SHA-256: C8820AA1B5E277C08C276609307CEA8405840CF9A18CC206F240412E6ECA2832
  - Portable ZIP SHA-256: 61EEB62FF59A4548A2BC66EBF40251907BF1609FA6D50952D3A611B5F5BF74AF
  - App SHA-256: 13057EA7F779B08628DA971402D764BD669CC22C9251EA740EC81E379B6DB0F1
  - **발급 프로그램(SumPath License Maker, 별도 배포물, v1.1.0)** —
    `SumPath_License_Maker.spec` 빌드 후
    `installer\SumPath_License_Maker_v1.1.0.zip`(41 MB)로 패키징. 정상
    기동 확인(트레이스백 없음). 이 프로그램은 **NC_Tool_List
    설치본/포터블/업데이트 공유 폴더에 포함하지 않는다.**
    - Maker ZIP SHA-256: 98105B739C55BA84071C6C07ABAA8D3BB3E7EF3551CF9D876488756B009A00AE
    - Maker EXE SHA-256: A0BC8648B08566A5223CBA3DEA7462575135F4A317050BFB00F3D6E1BEA2D57D
  - **배포 절차**(`v1.8.1_PLAN.md` §8, v1.8.0의 "배포 전 발급 필수" 제약을
    대체): 체험판이 있으므로 v1.8.1을 업데이트 공유 폴더에 먼저 올려도
    된다. 30일 안에 각 PC의 About에서 PC 코드를 받아 1년/3년/영구
    라이선스를 발급·등록하면 된다. v1.8.0 설치본/포터블은 배포하지
    않는다(체험판이 없어 즉시 등록을 요구함).

### 2026-09-12 (v1.8.0)

- Version: 1.8.0
- Release/build date: 2026-09-12
- Summary: 사용자 요청(2026-09-12). Sum Path에 라이선스 제도를 도입했다
  (`v1.8.0_PLAN.md` 참고, 결정 A~F 전부 권장안대로 승인).
  1. **신규 공용 모듈 `sumpath_license.py`** — 라이선스 파일(.lic, UTF-8
     JSON) 형식/기간(7일·30일·365일(1년)·1095일(3년))/PC 코드/Ed25519 서명
     검증을 담당한다. 서명 검증은 순수 파이썬(RFC 8032 알고리즘, 내장 모듈
     `pow()` 기반 모듈러 거듭제곱만 사용)으로 구현해 **앱에는 `cryptography`
     등 서명 라이브러리를 넣지 않는다**(결정 F) — `cryptography`가 만든
     서명 다수를 교차 검증해 정확성을 확인했다.
  2. **신규 발급 프로그램 `SumPath_License_Maker.py`**(별도 exe, 1.0.0) —
     사용자/PC 코드/기간/시작일을 입력하면 서명된 `.lic` 파일을 만든다.
     발급마다 `%APPDATA%\SumPath License Maker\issued_licenses.csv`에
     이력을 남기고, [확인] 탭에서 기존 라이선스 파일의 서명/기간을 볼 수
     있다. 서명 개인키는 `%APPDATA%\SumPath License Maker\signing_key.pem`
     에만 있다 — **저장소·설치본·포터블·업데이트 공유 폴더에는 절대
     포함하지 않는다.** 이번에 실제 서명 키 쌍을 생성해 개인키는 이
     PC의 위 경로에만 두었고, 공개키만 `sumpath_license.py`의
     `LICENSE_PUBLIC_KEY` 상수로 커밋했다(`.gitignore`에 `*.pem`/`*.lic`
     추가, 저장소에 개인키 문자열이 없음을 테스트로 봉인).
  3. **PC 고정**(결정 A) — Windows `MachineGuid`를 SHA-256 해시한 뒤 사람이
     옮겨 적기 쉬운 `XXXX-XXXX-XXXX-XXXX` 형식으로 바꾼 "PC 코드"에
     라이선스를 묶는다. 원래 GUID는 라이선스 파일에 남지 않는다.
  4. **앱 쪽 검사**(`main()`의 `run_license_gate()`, `send_to_running_instance`
     핸드오프 뒤 · `App()` 생성 전) — 유효한 라이선스가 없으면 등록 창을
     띄운다(이 PC 코드 표시 + 복사, `.lic` 파일 선택 시 즉시 검증 후 통과하면
     `%PROGRAMDATA%\NC Tool List\license.lic`로 복사하고 실행 계속, 실패하면
     이유를 보여주고 창 유지, [종료]로 나갈 수 있음). **유예 기간 없음**
     (결정 B) — v1.8.0부터는 첫 실행부터 라이선스가 필요하다. 이미 떠 있는
     창에 파일만 넘기는 v1.6.7 단일 실행 핸드오프 경로는 그 창이 이미
     통과한 상태이므로 다시 검사하지 않는다.
  5. **실행 중 재확인**(결정 C) — `App` 안에 1시간 간격 `QTimer`를 두어
     만료/PC 불일치 등을 다시 확인하고, 유효하지 않게 되면 안내 후 앱을
     닫는다. 이 타이머는 실제로 1시간이 지나야 발동하므로(즉시 실행되는
     `QTimer.singleShot(0, ...)` 방식이 아님) 기존 테스트의
     `processEvents()` 호출로 저절로 실행되는 일이 없다 — 처음에는
     `App.__init__`에서 즉시 검사를 예약했다가, 기존 테스트 다수가 `App()`
     생성 직후 `processEvents()`를 호출해 그 즉시-검사가 실제로 발동되며
     "라이선스 없음" 모달이 떠 테스트가 멈추는 회귀를 발견하고 제거했다
     (시작 시점의 만료 임박 안내는 `main()`이 `window.show()` 직후 한 번만
     명시적으로 부르는 방식으로 옮겼다) — [[project_tests_share_real_qsettings]]
     와 같은 종류의 "숨은 전역 부작용" 함정이라 여기 기록해 둔다.
  6. **만료 임박 안내** — 남은 기간이 7일 이하(7일짜리 라이선스는 2일
     이하)면 하루 한 번만 안내 창을 띄운다(`license_state.json`에 안내
     날짜 기록). About 창에 라이선스 그룹을 추가해 사용자/기간/사용
     기한/남은 일수/PC 코드(복사)/`[라이선스 파일 교체...]`를 보여준다.
  7. **시계 되돌림 방지** — 마지막 확인 시각(`license_state.json`)이나
     라이선스 발급 시각보다 PC 시계가 24시간 넘게 과거면 거부한다(표준시
     변경/BIOS 오차 대비 24시간 여유, 결정 E와 별개로 발급 키 자체에는
     비밀번호를 두지 않음).
  8. **설치 스크립트** — `[Dirs]`에 `{commonappdata}\NC Tool List` 폴더를
     `users-modify` 권한으로 만들어, 관리자 권한 없는 Windows 계정에서도
     라이선스를 등록/교체할 수 있게 했다. 제거해도 이 폴더는 지우지
     않아(재설치/업데이트해도 라이선스 유지) `MyAppVersion`만 1.8.0으로
     올렸다.
  9. 파서/툴패스/3D 뷰어/PDF/공구리스트 산출/검색/파일 연결/업데이트
     기능은 이번 변경 범위 밖이며 손대지 않았다.
- Open source software used: 변경 없음(PyQt5/pyqtgraph/numpy/reportlab) —
  단, **발급 프로그램(SumPath_License_Maker)에 한해** `cryptography`를
  새로 쓴다(본 앱 exe에는 포함되지 않음).
- Tests: 신규 `tests/test_license.py` 51개 전부 통과(18.6초) — Ed25519
  서명 검증 교차 검증(cryptography로 만든 서명 다수 + 변조/오류 입력),
  7·30·365·1095일 기간 계산(윤년 포함), PC 코드 정규화, 서명·PC·기간
  변조 전부 거부, 시계 되돌림 검출, 저장 위치(ProgramData 우선/exe 폴더
  보조) 탐색, 등록 창 UI(모달 이벤트 루프를 `QTimer.singleShot`으로
  구동해 PC 코드 표시/무효 파일 시 창 유지/유효 파일 시 수락·복사 확인),
  발급 프로그램 왕복(발급→앱 검증기 통과, 기본 파일명, CSV 이력, 키
  불일치 검출), 소스 봉인(main() 순서, 개인키 미포함, 설치 스크립트가
  발급 프로그램을 담지 않음, 공용 폴더 권한). 기존 `tests/test_nc_tool_list.py`
  전체 재실행(회귀 없음 확인) — 상세는 아래 실행 결과 참고.
- Installer/package status: **생성 완료**(사용자 직접 지시로 빌드).
  - `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` — onedir, UPX 비활성.
  - `ISCC.exe NC_Tool_List.iss`(Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.8.0.exe`
    (컴파일 56.985초).
  - 포터블: `installer\NC_Tool_List_Portable_v1.8.0.zip` 64.1 MB.
  - 빌드 검증: 프리즈된 `NC_Tool_List.exe`의 파일/제품 버전이 `1.8.0.0`로
    찍히고, 실행하면 `startup.log`에 트레이스백 없이
    `Starting Sum Path v1.8.0 frozen=True`가 남는 것을 확인했다(다른
    인스턴스가 떠 있지 않음을 먼저 확인한 뒤 짧게 띄워 로그만 확인 —
    라이선스가 등록되어 있지 않아 등록 창이 뜬 상태에서 바로 종료,
    사용자 환경에 영향 없음).
  - Setup EXE SHA-256: 3A71A9A7B4C4CE1FCC5BAD844CCBE30323F362A03FF01D20ED3D4137A571F160
  - Portable ZIP SHA-256: 506E705C29F9B1EC2B565E29A40B0BD2BDADDB49FC47E7AB920047F32AB020B0
  - App SHA-256: FB1A60D2F6B295F62632FD4D3E94AF11D85B1A7503100248AC46051CF5FA31C9
  - **발급 프로그램(SumPath License Maker, 별도 배포물, v1.0.0)** — 같은
    onedir 방식으로 `SumPath_License_Maker.spec` 빌드 후
    `installer\SumPath_License_Maker_v1.0.0.zip`(41 MB)로 패키징.
    발급자 PC(이 PC)에 이미 있는 서명 키(`%APPDATA%\SumPath License Maker\
    signing_key.pem`)로 실행해 정상 기동을 확인했다(트레이스백 없음,
    라이선스 발급 프로그램은 **NC_Tool_List 설치본/포터블/업데이트 공유
    폴더에 포함하지 않는다** — 별도로만 전달).
    - Maker ZIP SHA-256: 20B6C7DCD2128C4083BA791068F64128665AC93A54EF951F42CCD6ABB881B375
    - Maker EXE SHA-256: 0C749DA7FDD0F7D3D59A44EBCFEEAA68CF772B1C1732F8E8997AB9979D746FD2
  - **배포 전 필수 절차**(`v1.8.0_PLAN.md` §8): 발급 프로그램을 준비하고
    개인키를 백업한 뒤, 각 PC에 v1.8.0을 설치 → 뜨는 등록 창의 PC 코드를
    모아 라이선스를 발급·전달해야 한다 — 순서를 지키지 않으면 업데이트한
    PC가 즉시 못 쓰게 된다.

### 2026-09-11 (v1.7.9)

- Version: 1.7.9
- Release/build date: 2026-09-11
- Summary: 사용자 요청(2026-09-11). 두 건 — 이전공구검색 버튼 추가, 파일을
  넘겨받을 때 최대화 유지(`v1.7.9_PLAN.md` 참고, 결정 A·B 권장안대로 승인).
  1. 검색줄의 '다음공구검색' 버튼 바로 앞에 '이전공구검색' 버튼을 추가했다.
     `find_prev_regex_span()`/`find_prev_tool_change_span()` 신설 — 다음공구검색과
     같은 정규식(밀링 `M6_SEARCH_RE`, 선반 `LATHE_T_SEARCH_RE`)을 그대로 재사용해
     커서 앞에서 가장 가까운 공구 교체 지점을 찾고, 없으면 끝에서부터 다시 찾는다
     (다음공구검색의 거울상). 이전/다음을 번갈아 눌러도(각각 selectionStart/
     selectionEnd 기준) 같은 지점을 다시 잡지 않고 정확히 왕복한다.
  2. 창이 떠 있는 상태에서 탐색기 더블클릭(연결 프로그램, v1.6.7 단일 실행)으로
     다른 NC 파일을 열면 창 최대화가 풀리던 문제를 고쳤다. 원인은
     `start_single_instance_server()`의 `read_path()`가 최소화 해제 목적으로
     넣었던 `window.showNormal()` 호출이 최대화 상태의 창까지 일반 크기로
     되돌리던 것(v1.7.3 "항상 최대화" 정책 도입 이후 생긴 회귀). `bring_window_to_front()`
     를 신설해 최소화돼 있을 때만 창을 복원하고, 최대화 상태는 건드리지 않는다.
     `App.changeEvent()`로 최소화 직전의 최대화 여부(`_restore_maximized`)를
     기록해 두어, 최소화 → 복원 시에도 최대화 이력대로 돌아온다.
  3. 문자 검색(`검색` 버튼)과 첫 실행 최대화 경로는 손대지 않았다(결정 B —
     '이전' 기능은 공구 검색에만 적용). 파서/툴패스/3D 뷰어/PDF는 이번 변경
     범위 밖이다.
- Open source software used: 변경 없음(PyQt5/pyqtgraph/numpy/reportlab).
- Tests: `tests/test_nc_tool_list.py` 275개(스킵 1개 제외 274개 실행) —
  v1.7.8의 255개(스킵 1개 포함) + 신규 20개(`find_prev_tool_change_span`
  밀링/선반 순수 함수 왕복·wrap, 검색줄 버튼 순서(`PrevToolSearchUiTests`),
  다음→이전 왕복이 같은 지점을 다시 잡지 않는지, 밀링 원문에서 선반 기준
  매치 없음, `bring_window_to_front()` 4종(최대화 유지/최소화+최대화 복원/
  이력 기반 복원/이력 없을 때 일반 크기 복원), `start_single_instance_server`
  소스 봉인(`showNormal` 직접 호출 금지)). 전체 스위트 재실행
  254 passed, 1 skipped(리포지터리에 없는 `test files/` 실제 예제 스모크,
  기존과 동일 — [[project_tests_share_real_qsettings]]와 무관, 회귀 없음.
- Installer/package status: **생성 완료**(사용자 직접 지시로 빌드).
  - `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` — onedir, UPX 비활성,
    `_internal\OpenGL\DLLS` 폴더 부재 유지(freeglut/gle32/64 DLL 배제,
    MSVCR90.dll 경고는 기존과 동일하게 무해).
  - `ISCC.exe NC_Tool_List.iss`(Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.7.9.exe`
    (컴파일 52.9초, 46.5 MB).
  - 포터블: `installer\NC_Tool_List_Portable_v1.7.9.zip` 64.0 MB, 361개 항목.
  - 빌드 검증: 프리즈된 `NC_Tool_List.exe`의 파일/제품 버전이 `1.7.9.0`로
    찍히고, 실행하면 `startup.log`에 트레이스백 없이
    `Starting Sum Path v1.7.9 frozen=True`가 남는 것을 확인했다(다른
    인스턴스가 떠 있지 않음을 먼저 확인한 뒤 짧게 띄워 로그만 확인하고
    바로 종료 — 사용자 환경에 영향 없음).
  - Setup EXE SHA-256: 521610ED70DD85DFE7D2035834FD0885A1C4891216963B59222007E50BA11673
  - Portable ZIP SHA-256: 510F580ECD1EE2B2370159A8595958A7F2FAA686DEC5053D8A68DB5A7DC2C88C
  - App SHA-256: 5FD4E8455382EC60D0C68DE4D06EC6FD9852A26C319A7D7EBC650B87039FB13C

### 2026-09-11 (v1.7.8)

- Version: 1.7.8
- Release/build date: 2026-09-11
- Summary: 사용자 요청(2026-09-11). 공구리스트 REMARK 열에 경보정(G41/G42)
  표기를 추가했다(`v1.7.8_PLAN.md` 참고, 승인 완료: A 밀링+선반 둘 다,
  B 권장안, C G42도 표기, D 권장안, E 권장안).
  1. REMARK의 N번호 뒤에 그 N 공정 코드에 있는 경보정을 붙인다 —
     `N8(G41), N9`. 밀링(`parse_program()`)/선반(`parse_lathe_program()`)
     REMARK 조립에 공용으로 적용(밀링 전용 기능이 아니다).
  2. G41뿐 아니라 G42도 표기하고, 한 블록에 둘 다 있으면 등장 순서대로
     `N3(G41/G42)`로 잇는다. 검출은 코드부(주석 걷어낸 뒤)에서만 하고
     (`RADIUS_COMP_RE`), `G40`/`G410`/`G41.1` 같은 다른 코드는 잡지 않는다.
  3. `M98 P<n>`으로 부르는 서브프로그램(`O<n>` 헤더 ~ `M99`) 안의 G41/G42도
     재귀로 따라가 그것을 부르는 N에 귀속시킨다(`_subprogram_bodies()`/
     `_radius_comp_codes_for_block()`, 순환 호출 방문 표시로 방어) — 이
     탐색은 REMARK 경보정 검출에만 쓰고 TOOL NO/홀더/인서트/SO/SPINDL/FEED
     추출 규칙은 그대로 뒀다. 뷰어의 상태 추적형 `_expand_subprograms()`
     (`nc_viewer_widget.py`, 툴패스 재생 전용)는 재사용하지 않았다 —
     **툴패스 계산·3D 뷰어·가공시간 로직은 이번 변경으로 전혀 손대지
     않았다.**
  4. 화면 표는 REMARK 열에만 건 `RemarkCompDelegate`가 `(G41)` 부분만
     굵게 그린다(표기가 없는 셀은 기본 그리기 그대로 — 회귀 없음). 선반
     동적 열 폭 계산도 굵은 글씨 폭을 반영해 셀이 잘리지 않게 했다.
  5. PDF는 REMARK 셀 전체가 이미 굵은 글꼴이라, `(G41)`이 있는 셀만
     `Paragraph`로 바꿔 N번호는 보통 글꼴로 되돌리고 `(G41)`만 굵게
     유지한다(`_pdf_remark_cell()`). 표기가 없는 셀은 지금처럼 평문
     문자열 그대로다.
  6. 클립보드 복사는 서식 없는 평문 그대로(변경 없음).
- Open source software used: 변경 없음(PyQt5/pyqtgraph/numpy/reportlab).
- Tests: `tests/test_nc_tool_list.py` 245개(스킵 1개 제외 244개 실행) —
  v1.7.7의 231개 + 신규 `RadiusCompRemarkTests` 14개(밀링/선반 REMARK
  경보정 표기, 주석 오검출 방지, G40/G41.1 등 다른 코드 제외, G42/결합
  표기, 서브프로그램 귀속, 순환 호출 방어, `_format_remark()` 헬퍼,
  화면 델리게이트 굵게 처리·열 배정, PDF 셀 굵게 처리·통과, 밀링/선반
  PDF 빌드 스모크, 실제 예제 `O1699.nc`/`sub_pg test.nc` 스모크). 회귀
  확인: 전체 스위트 재실행 243 passed(알려진 QSettings 잔존 상태 1건
  제외 — [[project_tests_share_real_qsettings]], 이번 변경과 무관, 재실행
  시 그대로 통과 확인). 툴패스 계산(`CannedCycleTests`/`MachiningTimeTests`/
  `SubprogramTests`/`LatheModeTests`) 105개도 별도로 재확인해 전부 통과.
- Installer/package status: **생성 완료**(사용자 직접 지시로 빌드).
  - `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` — onedir, UPX 비활성,
    `_internal\OpenGL\DLLS` 폴더 부재 유지(freeglut/gle32/64 DLL 배제,
    MSVCR90.dll 경고는 기존과 동일하게 무해).
  - `ISCC.exe NC_Tool_List.iss`(Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.7.8.exe`
    (컴파일 56.3초, 46.5 MB).
  - 포터블: `installer\NC_Tool_List_Portable_v1.7.8.zip` 64.0 MB, 315개 항목.
  - 빌드 검증: 프리즈된 `NC_Tool_List.exe`의 파일/제품 버전이 `1.7.8.0`로
    찍히고, 실행하면 `startup.log`에 트레이스백 없이
    `Starting Sum Path v1.7.8 frozen=True`가 남는 것을 확인했다(다른
    인스턴스가 떠 있지 않음을 먼저 확인한 뒤 짧게 띄워 로그만 확인하고
    바로 종료 — 사용자 환경에 영향 없음).
  - Setup EXE SHA-256: EAEA3D763E51A9CEF67981D0693838BF2B7A492B9B874C38B2ABD1EC17E33C7F
  - Portable ZIP SHA-256: 339117E9A7B0AB992F63CEE9850871320E8CD499DE7CB29C2995CEF3447A467E
  - App SHA-256: 133782D35601F1F124E03FBC5CBED7447B6281BBEC9201A32BD7CF341B37D191

### 2026-09-07 (v1.7.7)

- Version: 1.7.7
- Release/build date: 2026-09-07
- Summary: 사용자 요청(2026-09-07). 선반 툴리스트에 SO와 REMARK 사이 SPINDL/
  FEED 2열을 자동 입력하도록 추가했다(`v1.7.7_PLAN.md` 참고, 플랜 승인 완료).
  1. `LATHE_COLUMNS`가 `NO/INSERT/홀더/SO/SPINDL/FEED/REMARK` 7열이 됐다
     (기존 5열에서 2열 추가). 표/행 편집/복사/PDF는 전부 `active_columns()`를
     거치므로 자동으로 새 스키마를 따른다.
  2. `parse_lathe_program()`이 N 블록 코드부(주석 걷어낸 뒤)에서 SPINDL/FEED
     를 자동으로 뽑는다. SPINDL은 `G96`/`G97` 모달을 만날 때마다 기억해 뒀다가
     뒤따르는 단독 `S<숫자>`에 그 모달을 접두어로 붙이고(`G96S225`,
     `G97S800` — 모달 코드는 값에서 지우지 않는다, 사용자 확정),
     `G50`/`G92` 바로 뒤의 S(주축 최고 회전수 클램프)는 절삭 회전수가
     아니므로 제외한다. FEED는 모달 구분 없이 코드부의 `F<숫자>` 전부(접근/
     도피 이송, 나사 리드 F 포함)를 모은다.
  3. 값이 여러 개면 숫자 크기 오름차순으로 `최소~최대`를 잇되, 프로그램
     원문 표기를 그대로 보존한다(정규화하지 않음) — 사용자 예시
     "F.1~.35" → `F.1~F0.35`, "F1000.~F5000" 형태.
  4. 선반 전용 PDF(`LATHE_PDF_COLUMN_WEIGHTS`)도 7열로 재배분하고 SPINDL/
     FEED를 SO와 같이 가운데 정렬에 포함시켰다. 표 셀 폭(`_LATHE_COL_WIDTH_
     BASE`)에도 두 열을 추가했다.
  5. 밀링 16열 툴리스트와 밀링 툴패스 계산은 손대지 않았다
     (`LATHE_MODE_GUIDELINES.md` §0 완전 분리 원칙 준수).
- Open source software used: 변경 없음(PyQt5/pyqtgraph/numpy/reportlab).
- Tests: `tests/test_nc_tool_list.py` 231개(스킵 1개 제외 230개 실행) —
  v1.7.6의 226개(스킵 포함) + 신규 5개(SPINDL/FEED 단일값·범위·G50 클램프
  제외·주석 오검출 방지·빈칸 처리) + 기존 열 스키마 테스트 갱신(5열 → 7열).
  회귀 확인: 미수정 `main` 브랜치로 같은 스위트를 두 번 돌려 실패 집합이
  동일함을 확인 — 이번 변경 전후로 남는 실패 2건(`ToolListModeComboTests.
  test_switching_to_lathe_changes_table_schema_and_machine`의 QSettings
  잔존 상태, `SingleInstanceTests.test_handoff_returns_false_when_no_
  instance_is_running`의 로컬 소켓 의존)은 이 변경과 무관한 환경 요인임을
  검증했다(회귀 없음).
- Installer/package status: **생성 완료**(사용자 직접 지시로 빌드).
  - `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` — onedir, UPX 비활성,
    `_internal\OpenGL\DLLS` 폴더 부재 유지(freeglut/gle32/64 DLL 배제,
    MSVCR90.dll 경고는 기존과 동일하게 무해).
  - `ISCC.exe NC_Tool_List.iss`(Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.7.7.exe`
    (컴파일 46.4초, 46.5 MB).
  - 포터블: `installer\NC_Tool_List_Portable_v1.7.7.zip` 64.0 MB, 298개 항목.
  - 빌드 검증: 프리즈된 `NC_Tool_List.exe`의 파일 버전이 `1.7.7.0`로
    찍히고, 실행하면 `startup.log`에 트레이스백 없이
    `Starting Sum Path v1.7.7 frozen=True`가 남는 것을 확인했다(다른
    OpenGL 관련 경고 줄은 이전 세션에서 남은 것으로 이번 실행과 무관).
  - Setup EXE SHA-256: 5932E2FF4EE74218A5E980A53383F409504E80CE8DDD416028B6FB17FDFDC33D
  - Portable ZIP SHA-256: 17B88196EBEDB4AA5855712FA8D00C44AF64BF2C054A0BA5663777ED8EFCD3B1

### 2026-09-07 (v1.7.6)

- Version: 1.7.6
- Release/build date: 2026-09-07
- Summary: 사용자 요청(2026-09-07). 시뮬레이션(PG 매칭 재생 + 방향키)이
  M98/M99 서브프로그램 호출을 실제 기계처럼 재생하도록 고쳤다
  (`v1.7.6_PLAN.md` 참고, 플랜 승인 완료).
  1. v1.7.4에서 경로 파싱은 이미 "실행 순서(seq)" 기준으로 돌고 있었지만,
     재생기(`_playback_tick()`)와 방향키는 여전히 **문서 줄 번호**를
     그대로 따라갔다 — 그래서 `M98 P..` 다음 줄에서 서브프로그램 전체가
     한 틱에 나타나 버리고, M30 뒤에 붙는 `O<번호>` 서브프로그램 본문을
     끝까지 다시 재생하는 것처럼 보였다.
  2. 뷰어(`nc_viewer_widget.py`)에 seq 키 맵(`seq_to_tool_map` /
     `seq_to_coord_map` / `seq_to_modal_state` / `seq_to_c_rot` /
     `seq_to_line` / `process_first_seq`)을 추가하고, 재생/커서 갱신의
     실체를 새 `set_cursor_seq()`로 옮겼다 — 반복 호출(`M98 P.. L<n>`)
     구간에서도 회차별 값이 더 이상 섞이지 않는다.
  3. 재생기(`NC_Tool_List.py`)의 `_playback_tick`/`playback_rewind`/
     `_jump_relative_tool`/`toggle_pg_match_mode`를 전부 seq 기준
     `_goto_seq()`로 전환했다. 이제 `M98 P0001`을 만나면 그 자리에서
     `O0001` 본문이 재생되고, `M99`에서 `M98` 바로 다음 줄로 복귀하며
     (중첩 호출도 동일), 재생은 시퀀스의 마지막 원소인 `M30` 줄에서
     끝난다 — `M98`이 없는 파일은 seq == 문서 줄이라 기존 동작과 완전히
     같다(회귀 없음).
  4. 방향키(↓/↑)도 PG 매칭 모드에서는 같은 실행 순서로 한 걸음씩
     움직인다(`ProgramTextEdit.stepRequested`) — PG 매칭이 꺼져 있으면
     기존 문서 줄 이동 그대로다.
- Open source software used: 변경 없음(PyQt5/pyqtgraph/numpy).
- Tests: `tests/test_nc_tool_list.py` 226개 통과(v1.7.5의 221 + 신규 5,
  서브프로그램 호출/복귀·중첩·반복(L) 회차 구분·방향키 실행 순서·PG
  매칭 꺼졌을 때 방향키 폴백).
- Installer/package status: **생성 완료**(사용자 직접 지시로 빌드).
  - `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` — onedir, UPX 비활성,
    `_internal\OpenGL\DLLS` 폴더 부재 유지(freeglut/gle32/64 DLL 배제,
    MSVCR90.dll 경고는 기존과 동일하게 무해).
  - `ISCC.exe NC_Tool_List.iss`(Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.7.6.exe`
    (컴파일 54.8초, 46.5 MB).
  - 포터블: `installer\NC_Tool_List_Portable_v1.7.6.zip` 64.0 MB, 315개 항목.
  - 빌드 검증: 프리즈된 `NC_Tool_List.exe`의 파일 버전이 `1.7.6.0`로
    찍히고, 실행하면 `startup.log`에 트레이스백 없이
    `Starting Sum Path v1.7.6 frozen=True`가 남는 것을 확인했다(다른
    인스턴스가 떠 있지 않음을 먼저 확인한 뒤 짧게 띄워 로그만 확인하고
    바로 종료 — 사용자 환경에 영향 없음).
  - Installer SHA-256: DE2ABD9217E51D3DE5A13AA170CB3FE1837F3B0C74BF19ADDBF4A5BDCA4EB1CD
  - Portable ZIP SHA-256: 5A5C20E509A9FA8748BFD370273F650A3D748A0F26C40BDD3619CFA0DFD46D1E
  - App SHA-256: 31FDAB420414DEE4FA08DB6AC6703AB783288BADEB5ECD73F73F8A148AE6C846

### 2026-09-07 (v1.7.5)

- Version: 1.7.5
- Release/build date: 2026-09-07
- Summary: 사용자 요청(2026-09-07). 선반 툴리스트 파서(`parse_lathe_program()`)가
  예전 포스트 양식으로만 고정돼 있던 문제를 고쳐 **신규 포스트도 동시에**
  지원한다(`v1.7.5_PLAN.md` 참고, 플랜 승인 완료).
  1. 신규 포스트는 `N<번호>` 바로 아래 홀더/인서트보다 먼저 옵셋 포함
     공구번호만 든 통짜 주석(`( T0404 )`)을 한 줄 더 찍는데, 기존 파서는
     이걸 홀더로 잘못 읽어 한 칸씩 밀리고(홀더 칸에 `T0404`가 들어가고)
     진짜 인서트 문구가 유실됐다(실제 예제 `test files/1111.nc`, `O4006.nc`
     로 원인 확정).
  2. 홀더/인서트를 아직 하나도 못 모은 상태에서 `LATHE_TOOL_NO_COMMENT_RE`
     (괄호 안이 `T`+숫자 2/4자리뿐)에 걸리는 주석이 나오면 건너뛰고, 그다음
     두 통짜 주석을 홀더/인서트로 읽는다. 예전 포스트(`O1699.nc` 등, 홀더
     주석이 항상 `T06 - SLEEVE`처럼 문구를 가짐)는 이 패턴에 안 걸려 회귀
     없이 그대로 동작 — 두 포스트 양식을 한 파서로 동시 지원.
  3. 블록 코드 안에 T워드가 전혀 없을 때에 한해, 건너뛴 주석의 4자리
     값을 TOOL NO 폴백으로 쓴다(코드 쪽 T워드가 있으면 항상 우선 —
     기존 결과 무변화).
  4. 3D 뷰어(`_lathe_n_blocks`, 공정 분리, 필터 라벨)는 주석을 걷어낸
     코드에서 T워드를 찾는 방식이라 이번 변경의 영향을 받지 않는다(확인
     완료) — 선반 툴리스트 파서 한 곳만 수정했다.
- Open source software used: 변경 없음(PyQt5/pyqtgraph/numpy).
- Tests: `tests/test_nc_tool_list.py` 221개 통과(v1.7.4의 215 + 신규 5,
  선반 신규 포스트 머리줄 건너뛰기/예전 포스트 무영향/가공범위 주석
  무시/필터 라벨/코드에 T워드 없을 때 주석 폴백). 실행 중 처음 나온 11건
  실패는 재실행 시 전부 통과해 순서 의존 환경 요인(공유 QSettings)으로
  확인, 변경과 무관.
- Installer/package status: **생성 완료**(사용자 직접 지시로 빌드).
  - `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` — onedir, UPX 비활성,
    `_internal\OpenGL\DLLS` 폴더 부재 유지(freeglut/gle32/64 DLL 배제,
    MSVCR90.dll 경고는 기존과 동일하게 무해).
  - `ISCC.exe NC_Tool_List.iss`(Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.7.5.exe`
    (컴파일 52.6초).
  - 포터블: `installer\NC_Tool_List_Portable_v1.7.5.zip` 64.0 MB, 361개 항목.
  - 빌드 검증: 프리즈된 `NC_Tool_List.exe`의 파일·제품 버전이 `1.7.5.0`로
    찍히고, 실행하면 `startup.log`에 트레이스백 없이
    `Starting Sum Path v1.7.5 frozen=True`가 남는 것을 확인했다(이 PC에
    이미 떠 있던 인스턴스로 정상 핸드오프 후 종료 — 사용자의 실행 중인
    앱은 건드리지 않았다).
  - Installer SHA-256: B04C1014D788722ECB3F63E3BBE18B4B52F3C31A6CCAC73B58AC961C76D341B9
  - Portable ZIP SHA-256: 555362C28A9129DF925A662434776E44942C663C7296FF2060C03A80490B1518
  - App SHA-256: F50A58495DDA789961D32DA486938A002E817F45F625C2708BB077B155935AC8
  - Signature status: still unsigned.

### 2026-09-07 (v1.7.4)

- Version: 1.7.4
- Release/build date: 2026-09-07
- Summary: 사용자 요청(2026-09-07). M98/M99 서브프로그램 호출을 선반 전용
  기능에서 **선반·밀링 공용**으로 확장했다(`v1.7.4_PLAN.md` 참고, 2차
  플랜에서 결정사항 A~G 확정 후 구현).
  1. **호출 스택 인터프리터로 교체**. `_expand_lathe_subprograms()`(재귀
     제너레이터, 본문 끝 = "다음 O헤더")를 `_expand_subprograms()`(pc +
     프레임 스택)로 바꿔, M99에서 정확히 멈추고 M98 바로 다음 줄로
     복귀하며, 같은 M98을 다시 만나면 다시 펼쳐진다.
  2. **선반·밀링 공용 적용**. 단, 파일 전체에 M98이 하나도 없으면 확장을
     하지 않고 원본 그대로 돌려준다 — 밀링 기존 동작은 완전히 그대로고,
     선반은 M30 뒤 내용(이어붙인 프로그램 포함)도 계속 그려진다.
  3. **M99 P<n> = N<n> 라벨 점프**. 서브프로그램 안이면 호출자(caller)의
     N<n>으로, 본 프로그램 안이면 자기 자신의 N<n>으로 점프한다. 라벨이
     없으면: 서브프로그램은 일반 M99(호출자 복귀)로 폴백, 본 프로그램은
     그 자리에서 끝낸다. P 없는 본 프로그램의 M99은 무시하고 계속
     진행한다. 반복은 `M98 P… L<n>` 형태일 때만 적용된다.
  4. **커서·재생 트리밍을 실행 순서(seq) 기준으로 전환**. 서브프로그램
     확장으로 원본 줄번호가 단조 증가하지 않게 되면서, 커서/재생 트레이스가
     첫 M98에서 끊기던 기존 결함(선반에서 이미 존재)도 함께 고쳤다.
     가공시간 누적도 seq 기준으로 옮겨, 반복 구간에서 시간이 되감기지
     않는다.
  5. 무한 루프 방어(스텝 상한 20만)와 실제 사용자 제공 예제
     (`test files/1111.nc`, 9,870줄 -> 확장 19,653줄)로 회귀 없음을 확인.
- Open source software used: 변경 없음(PyQt5/pyqtgraph/numpy).
- Tests: `tests/test_nc_tool_list.py` 215개 통과(v1.7.3의 202 + 신규 13,
  `SubprogramTests` 신설 — 밀링 M98 확장/복귀, M98 없는 파일 회귀 봉인,
  M99 본문 종료, 같은 M98 재호출, O0001~O0003 번호 디스패치, `L` 워드
  반복 확정, 서브프로그램 M99 P→호출자 N라벨, 본 프로그램 M99 P→N라벨
  (앞 N 건너뜀), 본 프로그램 P 없는 M99 무시, 무한 루프 스텝 상한 2건,
  seq 기준 커서 트리밍, 실제 예제 `test files/1111.nc` 스모크(파일 없으면
  스킵)). 무관한 `SingleInstanceTests` 1건은 이 PC에서 실행 중이던 구버전
  인스턴스 때문에 환경 요인으로 실패(빌드한 새 exe도 그 인스턴스로
  정상 핸드오프 후 종료됨 — 단일 실행 로직 자체가 의도대로 동작).
- Installer/package status: **생성 완료**(사용자 직접 지시로 빌드).
  - `python -m PyInstaller NC_Tool_List.spec --noconfirm --clean` — onedir, UPX 비활성,
    `_internal\OpenGL\DLLS` 폴더 부재 유지(freeglut/gle32/64 DLL 배제,
    MSVCR90.dll 경고는 기존과 동일하게 무해).
  - `ISCC.exe NC_Tool_List.iss`(Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.7.4.exe`
    (컴파일 79.0초).
  - 포터블: `installer\NC_Tool_List_Portable_v1.7.4.zip` 64.0 MB, 361개 항목.
  - 빌드 검증: 프리즈된 `NC_Tool_List.exe`/설치 파일의 파일·제품 버전이
    `1.7.4.0`/`1.7.4`로 찍히고, 실행하면 `startup.log`에 트레이스백 없이
    `Starting Sum Path v1.7.4 frozen=True`가 남는 것을 확인했다(이 PC에
    이미 떠 있던 구버전 인스턴스로 정상 핸드오프 후 종료 — 사용자의
    실행 중인 앱은 건드리지 않았다).
  - Installer SHA-256: C193C437FFAA794B59662EBDDDA8D82417D3CC64838C83E1504EAE8F0FDDB0C7
  - Portable ZIP SHA-256: D575DFA0C7AE16404B2EA836BE0A324F071B9B00B785342263769D441137C1CE
  - App SHA-256: 33BD0E83538BF202BB15B71BAB478DA03C5354643D1049D3DCE4B96B69F93105
  - Signature status: still unsigned.

### 2026-09-06 (v1.7.3)

- Version: 1.7.3
- Release/build date: 2026-09-06 (플랜 승인 후 구현, 빌드는 별도 확인 대기)
- Summary: 사용자 요청 4건(2026-09-06). 1번은 선반 전용, 2~4번은 선반/밀링
  공통. 실제 프로그램 `O4811.nc` N5 공정(측면 드릴 G87 + `H-180.`)으로
  1번 원인을 확정했다.
  1. **선반 H = C축 증분 좌표(모션 안 나오던 버그)**. "선반 가공 중 H= C축의
     증분 좌표. 사이클 가공 중 C0에서 가공 후 H-180.이라면 반대로 회전해서
     가공 필요. 확인 결과 O4811.nc 모션이 안 나옴". 좌표 생성 게이트가
     X/Y/Z/C/R 워드가 없는 `H-180.Q2500` 같은 줄을 통째로 걸러내 모달
     드릴 사이클(G87) 반복이 아예 트리거되지 않았다. H를 게이트에 추가하고
     "현재 C에서의 증분 회전"(`cc_deg += H`)으로 해석하도록 고쳐, 사이클
     중이면 새 C 각도에서 4점이 다시 그려지고 G0/G1 모드에서도 그대로
     누적 회전한다. 대화 중 사용자가 정정·확정: "G91g28h0은 c축을
     기계원점으로 복귀한다는 뜻" / "선반에는 G91개념이 없어 G28 H0일 때
     원점 복귀 맞음" — `G28`+`H`는 G91 유무와 무관하게 C축 기계원점
     복귀로 인식하도록 넓혔다(`G28V0.H0.`도 인식). "M89는 c축 클램프
     M90은 c축 클램프 해제" — 툴패스에 영향이 없어 계속 파싱하지 않는다.
  2. **프로그램 입력창 폰트 크기 유지**. "프로그램 입력창에 콘트롤
     드래그로 폰트 사이즈 지정되면 다음 번에 열 때도 동일한 폰트 사이즈로
     표기". Ctrl+휠 확대/축소(Qt 기본 동작)가 지금까지 재시작하면 사라졌다
     — `layout_settings`(`App(_root=...)`로 테스트 격리되는 저장소)에
     `program_font_size`로 저장하고 다음 실행 시 복원한다.
  3. **기본 프로그램 항상 최대화로 열기**. "기본프로그램 열 때 항상
     최대화로 열리게". 이전에는 저장된 창 기하가 있으면 최대화하지
     않았는데, 이제 항상 최대화를 예약한다(스플리터 비율/저장 크기 복원은
     그대로 유지 — 최대화를 풀었을 때를 위해).
  4. **좌상단 운용 중인 프로그램 번호 표기**. "화면 왼쪽 상단에 지금 운용
     중인 프로그램 번호 기재. 프로그램은 입력 프로그램 % 아래 Onnnn(내용)
     (내용이 없는 것은 () 생략)". 메인 창 상단 바(제목 옆)에 라벨을 추가해
     `run()`/`clear()`에서 갱신한다.
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller,
  Inno Setup (새 의존성 없음).
- Details:
  - **`nc_viewer_widget.py`**: `process_nc_lines()`의 `G28` 분기(3141행
    부근)를 `g28_here`/`g28_c_home`으로 나눠 선반은 G91 없이도 `G28`+`H`를
    C축 원점 복귀로 인식하게 했다. 좌표 생성 게이트(옛 3194행)에
    `h_incr_match`를 추가하고, 비극좌표 C 처리(`else: if c_match: ...`)
    옆에 `elif h_incr_match: cc_deg += float(...)`를 추가했다 — `G28`이나
    `G43`이 있는 줄, 극좌표(G12.1) 구간은 제외한다. M89/M90/Q/P는 여전히
    파싱하지 않는다(오인식되지 않음을 회귀 테스트로 못박음).
  - **`NC_Tool_List.py`**: `ProgramTextEdit`에 `fontZoomed` 신호와
    `wheelEvent` 오버라이드를 추가(Ctrl 상태에서만 발신, 확대/축소 자체는
    Qt 기본 동작 그대로). `_load_program_font_size()`/
    `_restore_program_font_size()`/`_save_program_font_size()`를
    `_load_playback_speed()`와 같은 패턴으로 추가하고 `layout_settings`에
    `program_font_size`로 저장(범위 6~48pt, 기본 10pt). `App.__init__`의
    `if not self.restore_layout_settings(): QTimer.singleShot(...)`을
    무조건 호출로 바꿨다. `PROGRAM_HEADER_RE`/`program_header_text()`를
    추가(기존 `PROGRAM_NO_RE`/`parse_program_metadata()`의 'program' 키는
    헤더 주석 `PROGRAM:` 값을 O번호보다 우선해 표기 목적이 달라 재사용하지
    않음). 상단 바에 `self.program_no_label`을 추가하고 `run()`/`clear()`
    에서 갱신한다.
- Tests: `tests/test_nc_tool_list.py` 202개 통과(v1.7.2의 191 + 신규 11,
  무관한 `SingleInstanceTests` 1건은 여전히 이 PC의 실행 중인 인스턴스
  때문에 환경 요인으로 실패). 신규는 `LatheModeTests`에 6건(G91 없는
  `G28V0.H0.` 원점 복귀, H 없는 `G28V0.` 회귀 방어, G0/G1 모드 H 누적
  회전, O4811.nc N5 축약형 사이클 반복, M89/M90 무영향, 밀링 회귀 방어)과
  `ToolListModeComboTests`에 5건(폰트 크기 저장/복원·클램프, 항상 최대화
  소스 검증, `program_header_text()` 포맷 3케이스, 라벨 갱신/초기화) 추가.
  기존 `test_top_caption_removed_and_top_bar_buttons_left_aligned`은 새
  `program_no_label`을 반영해 갱신.
- Installer/package status: **생성 완료** (사용자 직접 지시로 빌드).
  - `python -m PyInstaller --noconfirm --clean NC_Tool_List.spec` — onedir, UPX 비활성,
    `dist\NC_Tool_List` 151 MB, `_internal\OpenGL` 폴더 부재 유지(freeglut/gle32/64
    DLL 배제, MSVCR90.dll 경고는 기존과 동일하게 무해).
  - `ISCC.exe NC_Tool_List.iss` (Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.7.3.exe`
    (컴파일 85.8초).
  - 포터블: `installer\NC_Tool_List_Portable_v1.7.3.zip` 64.0 MB, 315개 항목
    (이전 버전과 같은 구성 — 새 의존성 없음).
  - 빌드 검증: 프리즈된 `NC_Tool_List.exe`의 파일/제품 버전이 `1.7.3.0`으로 찍히고,
    실행하면 `startup.log`에 트레이스백 없이 `Starting Sum Path v1.7.3 frozen=True`가
    남고 창 제목도 `Sum Path v1.7.3`으로 뜨는 것을 확인했다(테스트 실행 후 정상 종료).
  - Installer SHA-256: 1465C59BBBEA98DB274DB916F4CEAF7C01D6A9CAB8D41F0D79CD5019B9E0ABD8
  - Portable ZIP SHA-256: 3B3BA413204461D26907B08DBB4DE2500FCEFFE75C5F08B2AF1CB2A8F082459E
  - App SHA-256: 874976B7BDF9DD102C5986FF5F82BA8E89E221042E57337F341574CE33970CDD
  - Signature status: still unsigned.

### 2026-09-06 (v1.7.2)

- Version: 1.7.2
- Release/build date: 2026-09-06 (플랜 승인 후 구현·빌드)
- Summary: 사용자 요청 3건(2026-09-06), 실제 프로그램 `O3230.nc`로 가공시간
  버그 원인 확정.
  1. **가공시간 — 선반 G98/G99가 모션 코드를 덮던 버그(핵심)**. "선반에서
     극좌표나 밀링 가공 시 mm/min속도 계산이 맞지 않는 것으로 보임 지금
     테스트 했던 파일에서 13공정 시간이 2시간이 넘음". 밀링/MCT의
     `G98/G99`는 고정 사이클 복귀 레벨이라 만나면 `current_motion`을
     `"G98"`로 덮어써도 맞지만, **선반의 G98/G99는 이송 단위**(mm/min↔
     mm/rev)일 뿐 모션 코드가 아니다. 이 처리를 선반에도 그대로 태우면
     자기 G-워드 없는 모달 이동(보통 위치 복귀 G00)이 절삭 이동으로
     오인되고, 직전 나사가공의 mm/rev 값(F1.5875)이 mm/min으로 잘못
     적용됐다(`O3230.nc:486` "G98X100.Z10.T0404"). 선반은 이 블록을
     건너뛰게 고쳤다 — `g98_active` 자체는 선반에서 아무도 읽지 않는다.
     방어선으로, 이송 단위가 실제로 바뀐 줄에 새 F가 없으면 이전 F를
     무효화한다(mm/rev↔mm/min 숫자를 그대로 넘기면 시간이 어긋나므로).
  2. **선반 SO 열**. "추후 선반 주석에 인서트 부분에 [SO nn] 값을
     넣겠음 넣은 so 길이를 홀더와 remark 사이에 SO를 넣어서 그 데이터를
     넣어줘". `LATHE_COLUMNS`가 `NO/INSERT/HOLDER/SO/REMARK` 5열이 됐다.
     홀더/인서트 두 주석 줄 중 어느 쪽에 `[SO nn]`이 있어도 읽어 SO 열에
     넣고, 표시 문구에서는 그 표기를 걷어낸다.
  3. **산출 모드 콤보 폭**. "툴리스트 산출 모드에서 선반/밀링 드롭선택에서
     보이는 창이 문자가 가려져 드롭창의 가로길이를 늘려 문자 가려짐 없게
     설정". `tool_mode_combo`에 항목 실측 폭 + 여유를 최소 폭으로 걸고
     `AdjustToContents`를 켜, 다크/라이트 공용 QSS 테두리 때문에 화살표가
     글자를 가리던 문제를 없앴다.
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller,
  Inno Setup (새 의존성 없음).
- Details:
  - **`nc_viewer_widget.py`**: `if g98_pattern.search(...): current_motion =
    "G98"` 블록을 `if not is_lathe:`로 감쌌다(2946행 부근). 선반 전용
    이송 단위 판정 블록(2875행 부근)에 `prev_feed_per_rev` 비교를 추가해,
    `lathe_feed_per_rev`가 이 줄에서 실제로 바뀌었고(`f_match`가 없으면)
    `current_feed = 0.0`으로 되돌린다.
  - **`NC_Tool_List.py`**: `LATHE_SO_RE`(밀링 `TOOL_RE`와 같은 `[SO nn]`
    표기)를 추가하고 `parse_lathe_program()`에서 홀더/인서트 주석 두 줄
    모두를 검사해 먼저 나오는 SO 값을 쓰고 표기를 걷어낸다. `LATHE_COLUMNS`/
    `_LATHE_COL_WIDTH_BASE`/`LATHE_PDF_COLUMN_WEIGHTS`에 SO를 추가하고,
    `make_lathe_pdf_info_row()`의 4칸 하드코딩을 `len(LATHE_COLUMNS)`
    기반으로 고쳐 열 개수가 바뀌어도 안전하게 했다. `style_lathe_pdf_table()`
    에서 SO 열만 TOOL NO처럼 가운데 정렬한다. `tool_mode_combo`에
    `TOOL_MODE_COMBO_EXTRA_PX`(46px) 상수 기반 최소 폭과
    `AdjustToContents`를 걸었다.
- Tests: `tests/test_nc_tool_list.py` 191개 통과(v1.7.1의 180 + 신규 11,
  무관한 `SingleInstanceTests` 1건은 여전히 이 PC의 실행 중인 인스턴스
  때문에 환경 요인으로 실패). 신규는 `LatheModeTests`에 추가: G98 바닥줄이
  모션 타입을 오염시키지 않음(핵심 회귀 테스트), 이송 단위 전환 시 F
  무효화(양방향 — 같은 줄 F 있으면 유지), MCT의 G98은 종전대로 사이클
  복귀로 동작(밀링 회귀 방지), `O3230.nc` N12~N13 축약 실사례(시간이
  수십 초 이내), SO 파싱 3케이스(인서트 줄/홀더 줄/부재), 열 스키마,
  PDF 가중치·정보행 칸수 일치; `App` 테스트에 콤보 최소 폭 확인 1건 추가.
  기존 표 스키마 테스트(4열→5열)도 갱신.
- Installer/package status: **생성 완료** (사용자 직접 지시로 즉시 빌드).
  - `python -m PyInstaller --noconfirm --clean NC_Tool_List.spec` — onedir, UPX 비활성,
    `dist\NC_Tool_List` 151 MB, `_internal\OpenGL` 폴더 부재 유지(freeglut/gle32/64
    DLL 배제, MSVCR90.dll 경고는 기존과 동일하게 무해).
  - `ISCC.exe NC_Tool_List.iss` (Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.7.2.exe`
    46.5 MB.
  - 포터블: `installer\NC_Tool_List_Portable_v1.7.2.zip` 64.0 MB, 315개 항목
    (이전 버전과 같은 구성 — 새 의존성 없음).
  - 빌드 검증: 프리즈된 `NC_Tool_List.exe`의 파일/제품 버전이 `1.7.2.0`으로 찍히고,
    실행하면 `startup.log`에 트레이스백 없이 `Starting Sum Path v1.7.2 frozen=True`가
    남는 것을 확인했다(이 PC에 이미 떠 있던 인스턴스로 정상 핸드오프 후 종료).
    설치 프로그램 자체의 VersionInfo도 `1.7.2`로 확인.
  - **실측 검증(O3230.nc)**: 13번 공정(`P013_T04`)이 2시간 넘던 것에서
    118.01초로, 전체 14공정 합계가 807.9초(약 13.5분)로 정상화된 것을 확인.
  - Installer SHA-256: 496340C158FFB98FFDB5C145A531EEBBD0AD490797A61A3FC08247D88792A91F
  - Portable ZIP SHA-256: 803B00B3011CF20C929CF416E73D86F6C0A1C9688EA9B019A55480FC9203A967
  - App SHA-256: 42BBB53E4E42BBDBD0782A787E58FA8379CD1ADAE1B6ABAFC6A6D0E526E0019B
  - Signature status: still unsigned.
  - 산출물은 저장소의 `installer\` 폴더(gitignore 대상이라 커밋되지 않음)에 둔다.

### 2026-09-06 (v1.7.1)

- Version: 1.7.1
- Release/build date: 2026-09-06 (플랜 승인 후 구현·빌드)
- Summary: 사용자 리포트 2건(2026-09-06), 실제 프로그램 `O3230.nc`로 원인 확정.
  1. **선반 G76 나사가공 오인식 차단** — "m34읽고 홈 팩 가공 xz 이송 후 x축으로
     가공하는데 사이클 같은 형태로 가공이 됨". 근본 원인은 선반의 `G76`(나사가공,
     그룹 00 복합형 사이클, `G80`으로 취소되지 않음)을 v1.6.8부터 밀링 파인보링
     `G76`(드릴 계열, 그룹 10)으로 오인식한 것 — `O3230.nc`가 나사가공(428행)
     뒤 `G80`을 한 번도 안 써서 그 뒤로 파일 끝까지 고정 사이클 모드가 켜진 채
     남았다. 선반은 이제 `G81~G89/G80`(그룹 10)만 고정 사이클로 인식하도록
     `cycle_pattern`을 밀링/선반용으로 분리했다(`lathe_cycle_pattern`). MCT는
     `G73/G74/G76` 포함 v1.6.8 그대로.
  2. **M34/M35 가공 모드 구간 관리** — "m35를 읽고 다음 m34를 만나기전까지는
     그사이 공정은 밀링 가공임 m34부터 m35를 읽기 전까지는 선반 공정임 2가지
     코드가 없을 시 선반 모드 시작이 원칙임". `M35`~다음 `M34` 전=밀링,
     `M34`~다음 `M35` 전=선반, 둘 다 없으면 전체가 선반이라는 원칙을 명문화하고
     (기존 `lathe_milling_active` 초기값이 이미 만족), 모드 전환 시 선반 고정
     사이클 모달을 리셋하는 방어선을 추가했다(`G80`에 의한 정상 취소와 별개로
     병존, 사용자 확인: "추가로 G80이 취소 코드임").
  3. **극좌표 XC 투영 뷰** — "극좌표 가공 패스 나타 낼 시 x c 평면으로 표기를
     할 것 지금 단순 x축에 라인이 묶여있음". 선반 모드 투영 버튼에 "XC"를
     추가했다(ISO/선반/XC) — 극좌표(G12.1) 형상이 놓이는 월드 YZ 평면을 주축
     방향(elevation 0, azimuth 0)에서 정면으로 보는 뷰. 기존 "선반" 뷰와 극좌표
     정적 경로/시뮬레이션 계산은 손대지 않았다.
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller,
  Inno Setup (새 의존성 없음).
- Details:
  - **`nc_viewer_widget.py`**: `cycle_pattern`(밀링/MCT용, 변경 없음)과
    `lathe_cycle_pattern`(선반용, `G81~G89|G80`만)을 나누고, 루프의 `cycle_match`
    탐색을 `is_lathe` 여부로 갈라 쓴다. M35/M34 처리에 `cycle_active`/
    `lathe_cycle_axis`/`lathe_cycle_ref`/`lathe_cycle_r`/`lathe_cycle_depth`/
    `lathe_plane_explicit` 리셋과, 사이클 코드로 남아있던 `current_motion`을
    `"G00"`으로 되돌리는 코드를 추가했다. `_AXIS_GLYPH_COLORS`에 `"C"` 색을
    추가하고, `ProjectionOverlayWidget.LATHE_BUTTONS`에 `("XC","LATHE_XC")`를,
    `_VIEW_PROJECTIONS`에 `"LATHE_XC": (0, 0)`을 추가했다. `set_camera_projection`의
    `orbit_locked` 조건을 `view_type in ("LATHE","LATHE_XC")`로 넓혔다(뷰 큐브
    숨김·바운딩박스 리센터는 기존 `if lathe:` 분기를 그대로 타 추가 변경 없음).
  - **`LATHE_MODE_GUIDELINES.md`**: §3에 XC 뷰 설명 추가, §8 v1.6.8 항목에
    "선반은 G73/G74/G76 제외" 정정, §8에 v1.7.1 항목 추가, §9(신설) "가공 모드
    구간 — M34/M35"에 3줄 규칙 명문화, §10(구 §9) 승인 절차에 기록.
- Tests: `tests/test_nc_tool_list.py` 180개 통과(v1.7.0의 173 + 신규 10,
  무관한 `SingleInstanceTests` 1건은 여전히 이 PC의 실행 중인 인스턴스 때문에
  환경 요인으로 실패). 신규는 `LatheModeTests`에 추가: G76 나사가공이 사이클을
  열지 않음(핵심 회귀 테스트), MCT의 G73 인식 유지(밀링 회귀 방지), M34가
  미취소 G83 사이클 모달을 리셋함, `O3230.nc` 축약 실사례 통합 검증(나사가공 +
  극좌표 + 홈 펙 12점 전부 개별 이동), 가공 모드 구간 3케이스(M34/M35 없음,
  M35~M34 밀링 구간, M34 이후 선반 복귀), XC 투영(각도/회전잠금/뷰큐브숨김).
  기존 투영 버튼 테스트 3개는 XC 반영으로 갱신.
- Installer/package status: **생성 완료** (사용자 직접 지시로 즉시 빌드).
  - `python -m PyInstaller --noconfirm --clean NC_Tool_List.spec` — onedir, UPX 비활성,
    `dist\NC_Tool_List` 151 MB, `_internal\OpenGL` 폴더 부재 유지(freeglut/gle32/64
    DLL 배제, MSVCR90.dll 경고는 기존과 동일하게 무해).
  - `ISCC.exe NC_Tool_List.iss` (Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.7.1.exe`
    46.5 MB.
  - 포터블: `installer\NC_Tool_List_Portable_v1.7.1.zip` 64.0 MB, 315개 항목
    (이전 버전과 같은 구성 — 새 의존성 없음).
  - 빌드 검증: 프리즈된 `NC_Tool_List.exe`의 파일/제품 버전이 `1.7.1.0`으로 찍히고,
    실행하면 `startup.log`에 트레이스백 없이 `Starting Sum Path v1.7.1 frozen=True`가
    남는 것을 확인했다. 설치 프로그램 자체의 VersionInfo도 `1.7.1`로 확인.
  - Installer SHA-256: E15DBB01FB3F208A3F478BE22A8FF7E89D302A8E675BE46AB418325E2CF2FA3F
  - Portable ZIP SHA-256: 5DACE82634940A172E7F0CE775CA8835D3F9EC10D65B6CBA618B8C482232823C
  - App SHA-256: 747C280EA0075065B7F6234DB548DBF031B81629EF85C39AC16ADB4EBA3E1D5B
  - Signature status: still unsigned.
  - 산출물은 저장소의 `installer\` 폴더(gitignore 대상이라 커밋되지 않음)에 둔다.

### 2026-09-06 (v1.7.0)

- Version: 1.7.0
- Release/build date: 2026-09-06 (사용자가 직접 지시한 재구현·재빌드)
- Summary: v1.6.10 배포 뒤 사용자 리포트 2건.
  1. **극좌표 연속 X 가공 회전 고정** — "시뮬레이션에서 회전은 확인했지만, X로만
     연속 가공하는(펙/플런지) 형태에서는 반경만 바뀌는데도 회전이 흔들려 다른 축으로
     끌려가는 것처럼 보인다. 선반에서는 X만 움직이면 된다." v1.6.10은 극좌표 구간의
     매 대상점마다 그 순간의(로컬 Y, 반경)으로 회전각(theta)을 매번 새로 계산했다.
     C 없이 X(반경)만 바뀌는 연속 줄에서는 Y가 고정인데 반경만 바뀌어 매 줄 theta가
     흔들렸다. 이제는 `lathe_polar_theta_deg`를 C가 실제로 새로 지정된 줄에서만
     다시 계산하고, C가 없는 줄은 그 값을 그대로 물려받는다.
  2. **M34가 극좌표 블록 안에서 Y를 밀던 버그** — "M35 밀링 가공 모드, M34 선반
     가공 모드 차이" 확인 요청에서 발견. M35~M34 토글은 G12.1~G13.1 극좌표 블록
     안에서도 나올 수 있는데, 기존 M34 처리가 `polar_interpolation` 상태와
     무관하게 `cy_lathe`를 0으로 밀어버려 그 순간 좌표가 꺾여 보였다. G12.1~G13.1이
     아직 열려 있는 동안은 M34가 나와도 리셋하지 않도록 고쳤다(G13.1에서만 리셋).
  3. 정적 전체 경로(X-Y(C) 평면에 납작한 라인/원호)는 이번에도 그대로 뒀다.
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller,
  Inno Setup (새 의존성 없음).
- Details:
  - **`nc_viewer_widget.py`**: 선반 모션 블록에 `lathe_polar_theta_deg` 모달 상태를
    추가했다. `polar_interpolation` 중 `c_match`가 있는 줄에서만 그 시점의 `cx/2.0`
    (반경)과 새 `cy_lathe`로 `np.arctan2`를 다시 구해 저장하고, `line_to_c_rot[idx]`
    계산은 매번 `cc_deg + lathe_polar_theta_deg`(저장된 값)를 쓰도록 바꿨다(v1.6.10은
    매 줄 `target_local`의 그 순간 y/z로 다시 계산했었다). `G13.1`에서 0으로 리셋.
    M34 핸들러의 `cy_lathe = 0.0`도 `if not polar_interpolation:`으로 감쌌다.
    `target_pt`/`target_local`(정적 경로)은 전혀 손대지 않았다.
- Tests: `tests/test_nc_tool_list.py` 173개 통과(v1.6.10의 171 + 신규 2, 무관한
  `SingleInstanceTests` 1건은 여전히 이 PC의 실행 중인 인스턴스 때문에 환경 요인으로
  실패). 신규 `test_lathe_g12_1_c_less_continuation_lines_freeze_rotation_angle`은
  C가 지정된 줄과 그 뒤를 잇는 C 없는 연속 X 줄들의 `line_to_c_rot` 값이 전부
  동일한지, `test_lathe_m34_inside_polar_block_does_not_reset_c_as_y`는 극좌표
  블록 안의 M34가 극좌표 Y를 밀지 않는지 검증한다.
- Installer/package status: **생성 완료** (사용자 직접 지시로 즉시 빌드).
  - `python -m PyInstaller --noconfirm --clean NC_Tool_List.spec` — onedir, UPX 비활성,
    `_internal\OpenGL` 폴더 부재 유지.
  - `ISCC.exe NC_Tool_List.iss` (Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.7.0.exe`
    46.4 MB.
  - 포터블: `installer\NC_Tool_List_Portable_v1.7.0.zip` 64.0 MB, 315개 항목
    (이전 버전과 같은 구성).
  - 빌드 검증: 프리즈된 `NC_Tool_List.exe`의 파일/제품 버전이 `1.7.0.0`으로 찍히고,
    실행하면 `startup.log`에 트레이스백 없이 `Starting Sum Path v1.7.0 frozen=True`가
    남는 것을 확인했다.
  - Installer SHA-256: 42BA53CCF11815F583B4B14AC9AC5E2E32868F2AEEFD9BFA09570CA36A0B5906
  - Portable ZIP SHA-256: F1E744FE325A28A76AA051318E3C1432F6746F3CEDF643D8D19B674A1218FCD4
  - App SHA-256: 1D904ACC7348FF1A56FFAB48DCE74F4A12D540264D6ED2BE2E9C51C74A6C1F8A
  - Signature status: still unsigned.
  - 산출물은 저장소의 `installer\` 폴더(gitignore 대상이라 커밋되지 않음)에 둔다.

### 2026-09-06 (v1.6.10)

- Version: 1.6.10
- Release/build date: 2026-09-06 (사용자가 직접 지시한 재구현·재빌드)
- Summary: v1.6.9 배포 뒤 사용자 리포트 — "극좌표 가공 모션이 안나옴". v1.6.9의
  G12.1/G13.1 극좌표 계산 자체(X-C를 Cartesian 평면으로 그리는 것)는 맞았지만,
  그 결과가 월드 Y(화면 깊이 축)에 놓여 재생 커서/동적 트레이스에서 사실상
  움직이지 않는 것처럼 보였다.
  1. **극좌표 시뮬레이션 재구현** — 정적 전체 경로(X-C 평면에 납작한 라인/원호)는
     그대로 두고, 재생 커서/동적 트레이스만 재구현했다. 극좌표 구간의 각
     대상점에서 로컬 (C, 반경)을 극좌표로 분해해(`r=hypot`, `theta=atan2`)
     `theta`를 v1.6.6 "C축 회전 시뮬레이션"이 쓰는 `line_to_c_rot`에 얹었다.
     기존 되돌리기 메커니즘(`lathe_rotate_c(pt, -c_rot)`)이 그대로 재사용되어,
     커서가 반경(항상 +) 축 위에 고정되고 동적 트레이스는 반대로 회전한다 —
     "X축이 상하로 움직이며(항상 +) C축이 회전"하는 실제 기계 동작처럼 보인다.
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller,
  Inno Setup (새 의존성 없음).
- Details:
  - **`nc_viewer_widget.py`**: `process_nc_lines()`의 선반 모션 블록에서
    `target_local`을 계산한 직후, `polar_interpolation`이면 로컬 (y=C, z=반경)을
    `np.arctan2`/`hypot`로 분해해 `self.line_to_c_rot[idx] = cc_deg + theta_deg`를
    덮어쓴다. `target_pt`/`start_pt`/원호 계산은 전혀 손대지 않았다 — 정적 경로는
    v1.6.9 그대로다. `set_cursor_line()`/`_rotate_gl_items()`는 기존 코드 그대로
    재사용(변경 없음).
- Tests: `tests/test_nc_tool_list.py` 171개 통과(v1.6.9의 170 + 신규 1, 무관한
  `SingleInstanceTests` 1건은 여전히 이 PC의 실행 중인 인스턴스 때문에 환경
  요인으로 실패). 신규 `test_lathe_g12_1_simulation_shows_positive_radius_
  with_c_absorbing_rotation`은 v1.6.6 `test_lathe_c_axis_simulation_keeps_tool_
  fixed_at_plus_x_center`와 같은 방식으로 커서 구/동적 트레이스/정적 경로
  세 가지를 모두 검증한다.
- Installer/package status: **생성 완료** (사용자 직접 지시로 즉시 빌드).
  - `python -m PyInstaller --noconfirm --clean NC_Tool_List.spec` — onedir, UPX 비활성,
    `_internal\OpenGL` 폴더 부재 유지.
  - `ISCC.exe NC_Tool_List.iss` (Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.6.10.exe`
    46.5 MB.
  - 포터블: `installer\NC_Tool_List_Portable_v1.6.10.zip` 64.0 MB, 315개 항목
    (v1.6.9와 같은 구성).
  - 빌드 검증: 프리즈된 `NC_Tool_List.exe`의 파일/제품 버전이 `1.6.10.0`으로 찍히고,
    실행하면 `startup.log`에 트레이스백 없이 `Starting Sum Path v1.6.10 frozen=True`가
    남는 것을 확인했다(이 PC에 이미 떠 있던 인스턴스로 정상 핸드오프 후 종료).
  - Installer SHA-256: 8ED42C1300D52DC62D5362199F83ACE704DBC75CE93CDD867AA48E231104621E
  - Portable ZIP SHA-256: E89A2C1BDA86A625DF96499B0E7A06D659324C8DE1AD6B39C433A37472B4AEC8
  - App SHA-256: 9C93D07CF31E1AA5C60224A3DE4738056EEB6C979A8CAC90BF5BB5C79CB5A068
  - Signature status: still unsigned.
  - 산출물은 저장소의 `installer\` 폴더(gitignore 대상이라 커밋되지 않음)에 둔다.

### 2026-09-06 (v1.6.9)

- Version: 1.6.9
- Release/build date: 2026-09-06 (코드/테스트 완료 — 설치본·포터블 패키지는 사용자 승인 후 생성)
- Summary: 사용자 요청 3건(2026-09-06). 선반 3D 공정 경계를 N번호 기준으로 바로잡은 것과
  G12.1 극좌표 보간의 M35/평면 의존성 제거가 핵심이고, 나머지는 산출 모드 콤보 표기다.
  1. **선반 3D 공정 경계 — `N번호 ~ M0/M1/M30`** — 복귀+다음공구 예약이 한 줄에 있는
     프로그램(`G00 X200. Z200. T0300`)에서 그 T워드가 새 공정을 열어버려, 복귀 이동이
     이전 위치가 아니라 새 공정 쪽에 그려지던 버그를 고쳤다. N 라인이 없는 프로그램은
     기존 `Tnn00` 기준으로 자동 폴백한다. '다음공구검색'은 여전히 `Tnn00` 기준이다.
  2. **G12.1/G13.1 극좌표 보간 수정** — G12.1을 M35(구동공구 ON)와 무관하게 인식하고,
     극좌표 원호는 G17/G18/G19 평면 지령과 무관하게 X(반경)-C(Y) 평면으로 강제
     보간한다("G17 평면 설정이 없어도 가공 가능"이라는 요구). G13.1로 극좌표를 빠져나오면
     로컬 Y를 리셋하고, `G28 H0.`(C축 원점 복귀)도 새로 인식한다.
  3. **툴리스트 산출 모드 콤보에서 "MCT" 문구 제거** — `['MCT (밀링)', '선반']`이
     `['밀링', '선반']`이 됐다.
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller,
  Inno Setup (새 의존성 없음).
- Details:
  - **공정 경계(`nc_viewer_widget.py`):** `process_nc_lines()`에 N 블록 사전 스캔
    (`_lathe_n_blocks`)을 추가했다 — `_expand_lathe_subprograms` 결과(서브프로그램 반복
    포함)와 같은 시퀀스를 시퀀스 내 위치 기준으로 훑어, `LATHE_N_LINE_RE`(단독 `N<번호>`
    라인)로 블록 경계를 찾고 블록별 대표 공구번호를 `parse_lathe_program`과 같은
    우선순위(옵셋 살아있는 T 우선)로 고른다. N 라인이 있으면 이 기준으로, 없으면
    기존 `Tnn00`+`active_lathe_tool` 로직(v1.6.7)으로 폴백한다. 공정이 닫힌 구간
    (M0/M1/M30 ~ 다음 N)에서는 `current_tool`을 더미 버킷(`_LATHE_CLOSED_PROCESS_KEY`)
    으로 돌려 그 구간의 경로 노드가 어느 공정에도 붙지 않게 하고, 파싱 끝에서 그 버킷을
    통째로 버린다 — 모달 위치(`cx`/`cz`/`cc_deg`)는 그 구간에도 계속 갱신되므로 다음
    공정은 정확히 그 실제 위치에서 시작한다. 밀링 경로(`M6 Tnn` 판정)는 손대지 않았다.
  - **G12.1 극좌표(`nc_viewer_widget.py`):** `g12_1_pattern`/`g13_1_pattern`/`g28_pattern`에
    `(?!\d)` 가드를 추가했다. G12.1/G13.1 처리에서 `lathe_milling_active` 게이팅을 뺐다
    (`is_lathe`만 확인) — M35 밖에서도 C가 Y(mm)로 해석되고, 같은 줄에 모션 워드가
    붙어도 버려지지 않는다. 극좌표 원호는 평면 분기(`current_plane in ("G17","G19")`)보다
    먼저 `polar_interpolation` 분기를 둬 항상 `"LATHE_G17"`(반경-Y 평면)으로 보간한다.
    `G13.1`에서 `cy_lathe = 0.0`을 추가했고, `G28`+`G91`+`H` 워드 조합에서 `cc_deg`를
    0으로 리셋하는 분기를 추가했다(음수 X는 여전히 `abs()` 없이 그대로 둔다).
  - **산출 모드 콤보(`NC_Tool_List.py`):** `addItems`/`setCurrentText` 3곳의
    `'MCT (밀링)'`을 `'밀링'`으로 바꿨다. 판정 로직(`_tool_mode_combo_changed`)은
    `'선반'` 문자열만 비교하므로 영향 없다.
- Tests: `tests/test_nc_tool_list.py` 170개 통과(기존 159 + 신규 11, 무관한
  `SingleInstanceTests` 1건은 이 PC에 실제로 실행 중인 `NC_Tool_List.exe`
  인스턴스 때문에 환경 요인으로 실패 — v1.6.9 변경과 무관). 신규는 `LatheModeTests`에
  추가: N 블록 패턴 일치, 공정 경계 버그 재현 케이스, 실제 프로그램 양식(N1~N4) 기준
  공구 우선순위·시작점, 닫힌 구간 비귀속, N 없는 프로그램 폴백, G12.1 M35 비의존 +
  같은 줄 모션 보존, G18에서도 극좌표 평면 강제, G13.1 리셋, 음수 X, G28 H0 리셋;
  `ToolListModeComboTests`에 콤보 항목 문구 확인 1건 추가.
- Installer/package status: **생성 완료** (사용자 승인 후 빌드).
  - `python -m PyInstaller --noconfirm --clean NC_Tool_List.spec` — onedir, UPX 비활성,
    `dist\NC_Tool_List` 151 MB, `_internal` 포함. `_internal\OpenGL` 폴더 부재로
    freeglut/gle32/gle64 DLL 배제 유지 확인.
  - `ISCC.exe NC_Tool_List.iss` (Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.6.9.exe`
    46.4 MB, 설치 경로 `C:\NC_Tool_List`, `.nc`/`.mpf`/`.tap` 파일 연결 등록 포함.
  - 포터블: `installer\NC_Tool_List_Portable_v1.6.9.zip` 64.0 MB, 315개 항목(v1.6.8과 동일 —
    새 의존성이 없어 구성이 그대로다), `_internal` + `NC_Tool_List.exe`가 zip 루트.
  - 빌드 검증: 프리즈된 `NC_Tool_List.exe`의 파일/제품 버전이 `1.6.9.0`으로 찍히고,
    실행하면 `startup.log`에 트레이스백 없이 `Starting Sum Path v1.6.9 frozen=True`가
    남는 것(이 PC에 이미 떠 있던 인스턴스로 정상 핸드오프 후 종료)을 확인했다.
  - Installer SHA-256: 4D61A913317FB97A32A144F4B101C22DE33315B1D6ABF199DC9758D6CD48D102
  - Portable ZIP SHA-256: 90455B529F34B882C281B290C157413C6CEE6400DD6CD051F067DA197106B12F
  - App SHA-256: BDE1ADBCF07835CCFCAFD94EF5FB6143508BC45A9943D3C5C266C909D68A2D3E
  - Signature status: still unsigned.
  - 산출물은 저장소의 `installer\` 폴더(gitignore 대상이라 커밋되지 않음)에 둔다.

### 2026-09-06 (v1.6.8)

- Version: 1.6.8
- Release/build date: 2026-09-06 (코드/테스트 완료 — 설치본·포터블 패키지는 사용자 승인 후 생성)
- Summary: 사용자 요청 3건(2026-09-06). 고정 사이클 지원이 이번 버전의 핵심이고,
  나머지는 툴리스트 산출 모드의 선반/MCT 선택, 좌표·투영 오버레이 공통 배치다.
  1. **고정 사이클(G73/G74/G76/G81~G89, 취소 G80)** — MCT/선반 양쪽에서 인식한다.
     코드별 세부 동작은 구분하지 않고 전부 동일한 4점(접근/R점/깊이/복귀) 전개다.
     MCT는 R=절대 초기점 Z, Z=절대 가공깊이(기존 그대로). 선반은 R/깊이 모두
     **사이클 진입 직전 위치에서의 증분**이다 — 평면(G17=Z축/G19=X축)이 명시됐으면
     그걸 따르고, 없으면 사이클 블록의 깊이 워드로 자동 판정한다. 선반은 이송
     단위(G98/G99)와 무관하게 항상 초기점으로 복귀한다(이전엔 G99에서 복귀 경로가
     통째로 안 그려지던 문제).
  2. **툴리스트 산출 모드 선반/MCT 콤보** — 산출 모드는 장비 설정 패널이 숨겨져
     선반/MCT를 바꿀 방법이 없던 문제를 고쳤다. 새 축약 콤보가 기존 장비 콤보와
     완전히 연동되며(진실 원천은 하나), 직전에 쓰던 MCT 장비를 기억해 돌아간다.
  3. **좌표/투영 오버레이 하단 공통 배치** — 이전엔 선반일 때만 좌표 표시가
     화면 하단(재생 속도바 위)으로 내려가고 밀링은 좌상단에 남았다. 이제
     밀링·선반 공통으로 항상 하단이고, 투영 버튼이 그 좌표 표시 왼쪽에 나란히 붙는다.
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller,
  Inno Setup (새 의존성 없음).
- Details:
  - **고정 사이클(`nc_viewer_widget.py`):** `cycle_pattern`을 `G81|G83|G85|G73|G84|G80`
    5개에서 `G73|G74|G76|G81|G82|G83|G84|G85|G86|G87|G88|G89|G80` 12개+취소로 넓혔다
    — 확장 전에는 이 코드들이 정규식에 안 걸려 조용히 직선으로 이어지던(오동작) 것을
    바로잡았다. MCT 쪽 4점 전개 로직(`g43_active` 게이트 포함)은 손대지 않았다 —
    인식 범위만 넓어지면 자동으로 적용된다. 선반은 `process_nc_lines()`의 사이클
    블록을 전면 재작성했다: `lathe_cycle_axis`/`lathe_cycle_ref`/`lathe_cycle_r`/
    `lathe_cycle_depth` 모달 상태를 새로 두고, 평면이 한 번이라도 명시됐는지
    (`lathe_plane_explicit`)를 추적해 축 방향을 판정한다(G19=X축, 그 외=Z축;
    평면이 전혀 없었으면 사이클 블록의 Z/X 워드 유무로 자동 판정). R과 깊이 워드는
    둘 다 진입 시 기준점(Z는 mm, X는 반경 mm)에서 독립적으로 더하는 증분값이고,
    X축 방향의 R·깊이는 반경 공간 값 그대로 쓴다(다시 나누지 않음 — 2026-09-06
    사용자 정정). 사이클이 끝나면 항상 초기점으로 복귀하는 세그먼트를 추가하고
    (기존 `g98_active` 게이트를 선반에서만 제거), 모달 절대 위치(`cz`/`cx`)도
    그 초기점으로 되돌려 다음 일반 이동이 어긋나지 않게 한다. G80을 만나면
    선반 사이클 모달 상태를 전부 비운다.
  - **산출 모드 콤보(`NC_Tool_List.py`):** `_build_tool_panel()`의 공구 개수 라벨
    뒤에 `tool_mode_combo`(`MCT (밀링)`/`선반`)를 추가했다. `_tool_mode_combo_changed()`가
    기존 `machine_type_combo`의 선택을 바꿔 `_viewer_machine_type_changed()` 경로를
    그대로 태우므로(뷰어/QSettings 반영까지 자동), `is_lathe_program()`은 여전히
    유일한 진실 원천이다. `_last_mct_machine_type`(+ QSettings `last_mct_machine_type`
    키)이 마지막으로 쓰던 MCT 장비를 기억해 "선반→MCT" 왕복 시 그 장비로 돌아간다.
    첫 실행이라 저장된 값이 없으면 지금 선택돼 있는 장비가 MCT일 때 그것을 시드로
    쓴다(목록 첫 항목으로 임의 폴백하지 않는다). `sync_visible_machine_settings()`도
    이 콤보를 함께 동기화한다.
  - **오버레이 배치(`nc_viewer_widget.py`):** `_place_coord_overlay()`가 이제
    `lathe` 인자와 무관하게 좌표 오버레이와 투영 오버레이를 둘 다
    `top_left_widgets`에서 빼 `bottom_coord_widget`/`bottom_projection_widget`로
    옮긴다. `_reposition_bottom_coord()`를 확장해 두 위젯을 하나의 묶음으로 보고
    가로 중앙에 맞추며(투영이 왼쪽, 좌표가 오른쪽), 각자 자기 높이만큼만 재생
    속도바 위로 띄워 높이가 달라도 바닥선이 맞게 정렬한다. 카메라/투영 각도
    로직(`set_camera_projection`)은 손대지 않은 순수 화면 배치 변경이다.
- Tests: `tests/test_nc_tool_list.py` 160개 통과(기존 148 + 신규 12). 신규는
  `CannedCycleTests`(MCT 새 코드 인식, G98 복귀, G80 취소), `LatheModeTests` 추가분
  (Z축/X축 증분 계산, 평면 없을 때 자동 판정, 평면 명시 시 우선, 모달 반복,
  G99에서도 복귀, 가공시간 반영), `ToolListModeComboTests`(4열↔16열 전환, 양방향
  동기화, 직전 MCT 기억, no-op 무변경). 기존 2개(`test_coord_overlay_is_transparent_
  with_white_axis_labels`, `test_lathe_mode_moves_coord_overlay_above_playback_bar`)는
  바뀐 배치 규약(밀링도 항상 하단)에 맞춰 갱신했다.
- Installer/package status: **생성 완료** (사용자 승인 후 빌드).
  - `python -m PyInstaller --noconfirm --clean NC_Tool_List.spec` — onedir, UPX 비활성,
    `dist\NC_Tool_List` 151 MB, `_internal` 포함. `_internal\OpenGL` 폴더 부재로
    freeglut/gle32/gle64 DLL 배제 확인(MSVCR90.dll 경고는 v1.6.3부터 동일하게 무해).
  - `ISCC.exe NC_Tool_List.iss` (Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.6.8.exe`
    46.4 MB, 설치 경로 `C:\NC_Tool_List`, `.nc`/`.mpf`/`.tap` 파일 연결 등록 포함.
  - 포터블: `installer\NC_Tool_List_Portable_v1.6.8.zip` 64.0 MB, 315개 항목(v1.6.7과 동일 —
    새 의존성이 없어 구성이 그대로다), `_internal` + `NC_Tool_List.exe`가 zip 루트.
  - 빌드 검증: 프리즈된 `NC_Tool_List.exe`의 파일/제품 버전이 `1.6.8.0`으로 찍히고,
    실행하면 `startup.log`에 트레이스백 없이 `Starting Sum Path v1.6.8 frozen=True`가
    남는 것을 확인한 뒤 종료했다. 설치 프로그램 자체의 VersionInfo도
    1.6.8 / NC Tool List / S M.HWANG으로 확인했다.
  - 산출물은 저장소의 `installer\` 폴더(gitignore 대상이라 커밋되지 않음)에 둔다.

### 2026-09-05 (v1.6.7)

- Version: 1.6.7
- Release/build date: 2026-09-05 (코드/테스트 완료 — 설치본·포터블 패키지는 사용자 승인 후 생성)
- Summary: 사용자 요청 4건(`v1.6.7.md`). 가공시간 산출이 이번 버전의 핵심이며, 나머지는 단일 실행,
  선반 공정 필터 중복 제거, 커서 기준 휠 줌이다.
  1. **프로그램 단일 실행** — `.nc`를 여러 번 열어도 창이 하나만 뜨고, 뒤에 실행된 프로세스는
     열려는 파일 경로만 기존 창에 넘기고 즉시 종료한다.
  2. **가공시간 적용** — MCT/선반 각각의 F 해석 규칙으로 공정별·전체 시간을 계산해, 공정별 경로
     필터 항목 끝과 3D 화면 좌표 오버레이 끝("진행중 / 전체")에 표기한다.
     장비 명칭도 함께 변경: `5축 밀링` -> `5축 MCT`, `2축 선반 (X Z 평면, X 2배)` -> `CNC 선반 (턴밀 포함)`.
  3. **선반 공정 필터 중복 제거** — `T0100`으로 시작해 옵셋 취소용 `T0100`으로 끝나는 한 공정이
     필터에 두 번 뜨던 문제를 고쳤다.
  4. **커서 기준 휠 줌** — 휠 확대/축소가 화면 중앙이 아니라 마우스 커서 위치를 기준으로 동작한다.
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5(QtNetwork 추가 사용), pyqtgraph, NumPy, PyOpenGL, ReportLab,
  PyInstaller, Inno Setup (새 의존성 없음 — QtNetwork는 이미 설치된 PyQt5의 일부이며
  `NC_Tool_List.spec`의 `hiddenimports`에만 추가했다).
- Details:
  - **단일 실행(`NC_Tool_List.py`):** `single_instance_server_name()`이 사용자명 기반(원격
    데스크톱 등 다중 계정 대비) 소켓 이름을 만들고, `send_to_running_instance(path)`가
    `QLocalSocket`으로 기존 창에 경로를 넘긴다(성공하면 `main()`이 `App()`을 만들기 전에
    빠져나가 빈 창이 깜빡이지 않는다). `start_single_instance_server(window)`는 `QLocalServer`를
    열어 경로를 받으면 창을 `showNormal`/`raise_`/`activateWindow`로 앞에 세우고 `load_file()`을
    부른다. QtNetwork import나 listen이 실패하면 **단일화만 포기하고** 예전처럼 그냥 실행한다.
  - **가공시간(`nc_viewer_widget.py`):** 규칙은 모듈 상수/함수로 분리했다 —
    `RAPID_FEED_MM_PER_MIN=7000`, `SHORT_SEGMENT_MM=0.5`, `SLOW_FEED_RATIO=0.7`,
    `effective_feed_mm_per_min(motion, feed, distance)`(G00은 F 무시 7000, G02/G03과 0.5mm 이하
    G01은 70%, 그 외 G01은 100%, F가 없으면 0), `lathe_spindle_rpm(mode, S, 지름, 최대)`
    (G97은 S가 회전수, G96은 `N = V x 1000 / (pi x D)`, 둘 다 G50 상한 클램프),
    `format_duration()`(1시간 미만 MM:SS, 이상 H:MM:SS). F는 **모달**이라 한 번 나오면 이후
    절삭 이동에 계속 적용되고 G00 구간만 급속으로 본다(사용자 확정).
    파싱 루프는 줄마다 `line_feed_state[idx] = (F, G99여부, G96/G97, S, G50상한)`만 기록하고
    (선반 분기에서만 이송 단위/회전 모드를 읽는다 — 밀링의 G98/G99는 고정 사이클 복귀 레벨이라
    뜻이 다르다), 경로 계산에는 손대지 않는다. 파싱이 끝난 뒤 `_compute_machining_times()`가
    이미 만들어진 `tool_paths`의 점 사이 거리를 재고 `src_line`으로 상태를 되읽어
    `process_time_sec`/`line_to_elapsed_sec`/`total_time_sec`를 채운다. 선반 G99는 그 순간의
    회전수를 곱해 mm/min으로 바꾸며, G96 회전수에 쓰는 지름은 선반 월드 좌표에서
    `2 x hypot(Y, Z)`(세그먼트 양 끝 평균)로 역산한다.
  - **시간 표기(`nc_viewer_widget.py`):** `_tool_display_text()` 끝에 `_process_time_suffix()`가
    붙어 `공정 01 | T01 | FACE MILL | 00:20` 형태가 된다(0초 공정도 `00:00`으로 적어 목록 표기를
    일관되게 유지). `CoordOverlayWidget`에 `time_label`을 추가하고 `set_cursor_line()`이
    `_update_time_overlay()`로 `진행중 / 전체`를 갱신한다 — 선반 모드에서 좌표 오버레이가 화면
    하단으로 옮겨가도 같은 위젯이라 시간도 따라간다. 커서가 경로 없는 줄(주석 등)에 있으면
    `elapsed_seconds_at_line()`이 이분 탐색으로 직전 값을 쓴다(재생 중 매 틱 호출).
  - **장비 명칭(`nc_viewer_widget.py`, `NC_Tool_List.py`):** `MACHINE_5AXIS_AC`/`MACHINE_5AXIS_BC`/
    `MACHINE_LATHE` 상수로 이름을 모으고 하드코딩 비교를 상수로 바꿨다. A to C / B to C는 설정이
    서로 달라 구분을 유지한다. `RENAMED_MACHINE_TYPES` + `migrate_machine_type_name()`이 옛
    이름으로 저장된 QSettings(선택 장비 + 사용자가 고쳐 둔 행정값)를 새 이름으로 옮겨 받는다 —
    이게 없으면 업데이트 직후 장비 설정이 초기화된다. `is_lathe_machine()`은 "선반" 키워드
    판정이라 새 이름에도 그대로 걸린다(로직 변경 없음).
  - **선반 공정 중복(`nc_viewer_widget.py`):** 선반 분기에서만 `active_lathe_tool`로 지금 물고
    있는 공구 번호를 기억해, 같은 번호의 `Tnn00`이 다시 나오면 공정의 끝(옵셋 취소)으로 보고 새
    공정을 만들지 않는다. `M00`/`M01`/`M30`(`lathe_process_end_pattern`)을 지나면 기억을 지워,
    같은 공구를 연속된 두 공정에 다시 써도 각각 잡힌다. 밀링의 `M6 Tnn` 판정은 손대지 않았다
    (LATHE_MODE_GUIDELINES.md 0항).
  - **커서 기준 휠 줌(`nc_viewer_widget.py`):** 픽셀당 월드 거리가 `distance`에 정비례하므로
    (`projectionMatrix()`의 `view_height = 2*distance*tan(fov/2)`), 커서가 화면 중앙에서 `px`
    떨어져 있으면 거리가 `f`배로 바뀔 때 그 지점은 `px/f`로 밀린다. `_zoom_toward_cursor()`가
    `distance`를 바꾼 **뒤** `pan(px*(1 - 1/f), py*(1 - 1/f), 0, relative='view')`로 되돌린다
    (드래그줌 `_apply_drag_zoom()`이 쓰는 것과 같은 픽셀 규약). 보정이 실패해도 줌 자체는
    살아 있다. `Ctrl+휠`(FOV)과 `Alt+휠`(감도)은 기존 동작 그대로다.
- Tests: `tests/test_nc_tool_list.py` 148개 통과(기존 128 + v1.6.7 신규 20). 신규는
  `MachiningTimeTests`(G00 7000 고정, 100%/70% 규칙, G96/G97/G50 회전수, 시간 포맷, 모달 F 통합,
  오버레이 진행/전체), `MachineNameRenameTests`(새 이름 + QSettings 마이그레이션 + 앱 폴백 일치),
  `SingleInstanceTests`(서버 이름, 미실행 시 False, 창 생성 전 handoff), `CursorAnchoredZoomTests`
  (보정량/부호, 중앙에서는 무보정), `LatheModeTests` 추가분(옵셋 취소 중복 제거, M01 뒤 재분리,
  G99/G98/G96+G50 시간). 기존 테스트가 옛 장비 이름으로 `set_machine_type()`을 부르던 3곳은 새
  이름으로 갱신했다(QSettings에 장비 선택이 저장되어 다른 테스트로 모드가 새는 것을 막기 위함).
- Installer/package status: **생성 완료** (사용자 승인 후 빌드).
  - `python -m PyInstaller --noconfirm --clean NC_Tool_List.spec` — onedir, UPX 비활성,
    `dist\NC_Tool_List` 151 MB, `_internal` 포함. `_internal\OpenGL` 폴더 자체가 없어
    freeglut/gle32/gle64 DLL이 배제됐음을 확인(경고 로그의 "Library not found: MSVCR90.dll"은
    이 DLL들이 애초에 안 쓰여 링크 대상만 못 찾는 것 — 이전 버전들과 동일). `PyQt5\QtNetwork.pyd`와
    `Qt5Network.dll`이 새로 포함됨(v1.6.7 단일 실행용).
  - `ISCC.exe NC_Tool_List.iss` (Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.6.7.exe` 46.4 MB,
    설치 경로 `C:\NC_Tool_List`, `.nc`/`.mpf`/`.tap` 파일 연결 등록 포함.
  - 포터블: `installer\NC_Tool_List_Portable_v1.6.7.zip` 64.0 MB, 315개 항목(v1.6.3~v1.6.6은 311개 —
    이번에 늘어난 4개는 QtNetwork 추가분(`Qt5Network.dll`/`QtNetwork.pyd` 및 부속 항목)이고, 그 외
    레이아웃은 동일(`_internal` + `NC_Tool_List.exe`가 zip 루트)).
  - 빌드 검증: 프리즈된 `NC_Tool_List.exe`의 파일/제품 버전이 `1.6.7.0`으로 찍히고, 실행하면
    `startup.log`에 트레이스백 없이 `Starting Sum Path v1.6.7 frozen=True`가 남는 것을 확인한 뒤
    종료했다. 설치 프로그램 자체의 VersionInfo도 1.6.7 / NC Tool List / S M.HWANG으로 확인했다.
    **단일 실행도 프리즈된 exe로 실제 검증**: 첫 실행은 창이 뜨고(`MainWindowTitle` = "Sum Path
    v1.6.7"), 그 상태에서 두 번째로 실행한 프로세스는 창을 만들지 않고 `startup.log`에
    "Handed off to running instance" 를 남긴 뒤 곧바로 종료해 프로세스가 하나만 남는 것을 확인했다.
  - 산출물은 저장소의 `installer\` 폴더(gitignore 대상이라 커밋되지 않음)에 둔다.

### 2026-09-05 (v1.6.6)

- Version: 1.6.6
- Release/build date: 2026-09-05 (사용자 승인 후 설치본·포터블 패키지 생성 완료)
- Summary: 사용자 요청 6건, 선반 모드의 "밀링 툴(구동공구) 혼합 가공" 단계(LATHE_MODE_GUIDELINES.md §8
  승인 후 별도 단계)로 진입.
  1. **선반 툴리스트** — 공정 순서 정렬을 MCT처럼 공구번호 순 + 빈 행 유지로 바꾸고, INSERT/홀더
     셀 폭을 내용에 맞춰 넓혀 폰트 축소·말줄임을 없앴다(화면 표 + PDF).
  2. **M35 턴밀 Y축** — `M35`(구동공구 ON)~`M34`(선삭 복귀) 상태를 추적해 실제 기계 Y워드를
     반영하고, `G12.1`/`G112` 극좌표 보간 중에는 C 워드를 각도가 아니라 Y(mm)로 해석한다.
  3. **평면별 원호** — M35 중 `G17`(기계 X-Y)/`G19`(기계 Y-Z) 평면 원호를 로컬 좌표로 계산한 뒤
     C만큼 배치 회전(밀링 4/5축 원호와 같은 방식).
  4. **M98 서브프로그램** — `M30` 뒤 `O<번호>` 헤더 ~ 다음 헤더(또는 파일 끝)를 본문으로 보고
     `M98 P<번호> [L<반복>]` 호출 지점에 펼친다.
  5. **C축 회전 시뮬레이션** — 재생 커서가 있을 때(동적 트레이스 + 커서 구)만 공구가 +X 센터에
     고정된 것처럼 회전을 상쇄한다. 정적 전체 경로는 기존(v1.6.4~5) 표현 그대로 유지.
  6. **뷰 제한** — 선반 ISO 투영에서도 뷰 큐브를 숨겨 ISO/선반 두 각도로만 보게 제한.
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller, Inno Setup
  (변경 없음 — 의존성 추가/제거 없음).
- Details:
  - **선반 툴리스트 정렬/셀 폭(`NC_Tool_List.py`):** `parse_lathe_program()`이 이제 TOOL NO의
    앞 두 자리(공구번호)/뒤 두 자리(옵셋)로 정렬하고, 빠진 공구번호는 밀링(`parse_program`의
    `range(1, max+1)` 빈 행 로직)과 같은 모양으로 빈 행을 채운다. T워드를 못 찾은 항목은 정렬된
    본문 뒤에 원래 순서로 붙인다. `App._update_lathe_dynamic_col_width()`가 `QFontMetrics`로
    헤더/셀 실제 내용 폭을 재서 `LATHE_COL_WIDTH`보다 넓으면 그 값을 쓰고, `_relayout_tool_table()`은
    선반일 때 `scale`을 1.0으로 고정(밀링은 패널 폭에 맞춰 줄어드는 기존 동작 그대로). PDF도
    `LATHE_PDF_COLUMN_WEIGHTS`를 INSERT/홀더 쪽으로 재배분.
  - **M35 구동공구 Y축(`nc_viewer_widget.py`):** `lathe_local_point(z, x_diameter, y_value)`(C
    회전 전 로컬 좌표) + `lathe_rotate_c(point, c_deg)`(주축 둘레 회전)로 `lathe_world_point()`를
    분해 — `y_value=0`이면 v1.6.4 결과와 완전히 동일(회귀 없음). `M35`/`M34` 모달 플래그
    (`lathe_milling_active`)를 `is_lathe` 분기에서만 추적. `G12.1`/`G13.1`은 이제 `is_lathe and
    lathe_milling_active`일 때 `continue`를 건너뛰어 같은 블록의 모션 워드도 처리하고, 극좌표 중
    C 워드는 각도가 아니라 Y(mm)로 해석(`O4006.nc:107` "X-.076Z-11.C-.067R.077"이 근거).
  - **평면별 원호(`nc_viewer_widget.py`):** `ARC_PLANE_AXES`에 `LATHE_G17`(반경-Y, I/J)/
    `LATHE_G19`(Y-기계Z, J/K) 키를 추가(기존 G17/G18/G19/LATHE 키는 그대로). M35 중 G17/G19
    원호는 로컬(`start_local`/`target_local`) 평면에서 `_arc_points()`로 보간한 뒤 결과 점마다
    `lathe_rotate_c(pt, cc_deg)`를 적용 — 밀링 4/5축 원호가 로컬로 그리고 배치 회전하는 것과
    같은 방식(v1.4.5).
  - **M98 서브프로그램(`nc_viewer_widget.py`):** `NCViewerWidget._expand_lathe_subprograms()`
    신설 — `M30` 뒤 `O<번호>` 헤더들을 스캔해 본문 범위를 잡고, 메인 프로그램을 순회하며
    `M98 P<번호> [L<반복>]`을 만나면 그 자리에 본문을 펼친다(재귀 10단계 상한, 미정의 P번호는
    무시). 반환값은 `(원본 줄번호, 텍스트)` 쌍이라 `process_nc_lines()`의 `idx` 기반
    `line_to_tool_map`/`line_to_coord_map`/`src_line`이 그대로 맞는다 — 커서 동기화가 깨지지
    않는다. 선반이 아니면 기존 `enumerate(lines)` 그대로. **G90/G91 증분 모드는 이번 단계에
    넣지 않았다** — 이 선반 방언에서 G90은 고정 사이클(G70~G76 계열) 표기와 겹쳐, 밀링처럼
    단순 절대/증분 스위치로 해석하면 오히려 잘못될 위험이 있다(LATHE_MODE_GUIDELINES.md §8
    "선반 고정 사이클"과 같은 사유로 별도 승인 단계로 미룸).
  - **C축 회전 시뮬레이션(`nc_viewer_widget.py`):** `line_to_c_rot[idx]`에 줄마다 유효 C
    회전각을 기록(`modal_state_map`과 같은 자리에서 우선 채우고, C가 실제로 갱신되는 곳에서
    덮어씀). `set_cursor_line()`이 `is_lathe_mode()`일 때 그 값을 `_rotate_gl_items()`로
    동적 트레이스(`dynamic_trace_items`)에 걸고, 커서 구는 `lathe_rotate_c(pt, -c_rot)`로 회전
    성분을 뺀 위치(+X 센터)에 둔다. 정적 전체 경로(`plot_items`)는 손대지 않아 "툴패스를 볼
    때는 지금과 같이" 요구를 지킨다.
  - **뷰 제한(`nc_viewer_widget.py`):** `set_camera_projection()`의 뷰 큐브 가시성을
    `not (lathe or orbit_locked)`로 바꿔 — 기존엔 `orbit_locked`(= "선반" 뷰에서만 True)만
    봐서 선반 ISO에서 뷰 큐브가 그대로 보이고 클릭돼 임의 각도로 샐 수 있었다. 밀링은 `lathe`가
    항상 False라 기존 동작(뷰 큐브 항상 보임) 그대로.
- Verification: `pytest tests/test_nc_tool_list.py` **128/128 통과**(기존 120개 + v1.6.6 신규 8개:
  선반 툴리스트 정렬+빈행, `lathe_world_point(y_value=...)`가 로컬+회전 합성과 일치 및 `y=0`일 때
  회귀 없음, M35+G17/G19 원호가 기계 XY/YZ 평면과 C 회전을 반영하는지, G12.1 중 C가 Y(mm)로
  처리되는지, M98 반복 호출 확장 + 호출 안 된 서브프로그램 미포함 + 원본 줄번호 보존, C축 회전
  시 커서 구가 +X 센터에 고정되고 동적 트레이스만 회전(정적 경로는 항등)하는지, 선반 ISO에서도
  뷰 큐브가 숨겨지는지). 실제 `O4006.nc`(M35+G12.1)/`O1699.nc`(M35+G17+Y축 헬리컬)를 뷰어에
  직접 로드해 크래시 없이 처리되고 G12.1 구간의 Y값이 실제 파일 수치(mm)와 일치하는지 육안
  확인했다. 개발 중 전체 pytest 실행에서 10개가 실패한 적이 있었는데, v1.6.5와 같은 원인
  (`QSettings("NC Tool List", "EmbeddedViewer")`가 이 PC의 다른 세션/스크립트와 공유되어 생기는
  외부 간섭 — 이번엔 릴리스 전 O4006.nc/O1699.nc 육안 확인 스크립트가 남긴 값)이었고, 그 값을
  정리한 뒤 재실행해 128/128이 안정적으로 재현됨을 두 번 확인했다. 코드 회귀가 아니다.
- Installer/package: **생성 완료** (사용자 승인 후 빌드).
  - `python -m PyInstaller --noconfirm --clean NC_Tool_List.spec` — onedir, UPX 비활성,
    `dist\NC_Tool_List` 146 MB, `_internal` 포함. `OpenGL\DLLS` 제외 확인(freeglut/gle32/gle64 DLL 없음).
  - `ISCC.exe NC_Tool_List.iss` (Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.6.6.exe` 47.4 MB,
    설치 경로 `C:\NC_Tool_List`, `.nc`/`.mpf`/`.tap` 파일 연결 등록 포함.
  - 포터블: `installer\NC_Tool_List_Portable_v1.6.6.zip` 62.4 MB (dist 내용물을 zip 루트에 담는 기존
    구조, 311개 항목으로 v1.6.3~v1.6.5와 동일).
  - 빌드 검증: 프리즈된 `NC_Tool_List.exe`의 파일/제품 버전이 `1.6.6.0`으로 찍히고, 실제로 실행해
    `startup.log`에 트레이스백 없이 `Starting Sum Path v1.6.6 frozen=True`가 남는 것을 확인한 뒤 종료했다.
    설치 프로그램 자체의 VersionInfo도 1.6.6 / NC Tool List / S M.HWANG으로 확인했다.
  - 산출물은 저장소의 `installer\` 폴더(gitignore 대상이라 커밋되지 않음)에 둔다.

### 2026-09-05 (v1.6.5)

- Version: 1.6.5
- Release/build date: 2026-09-05 (사용자 승인 후 설치본·포터블 패키지 생성 완료)
- Summary: 사용자 요청 3건, 플랜 구성 후 승인받아 진행.
  1. **선반 뷰 카메라** — "선반" 투영에서는 툴패스가 화면 상단에 고정돼 보이던 문제를 고치고,
     좌드래그로 상하좌우 이동(팬)만 되게 하며(회전은 잠금), 사각형을 그려 한 번에 확대하는
     "드래그줌" 버튼을 추가했다.
  2. **좌표 오버레이 위치** — 선반 뷰일 때 좌표 표시를 좌상단에서 화면 하단(재생 속도바 바로
     위)으로 옮긴다.
  3. **선반 전용 툴리스트** — 밀링 양식과 완전히 별개인 4열(TOOL NO/INSERT/홀더/REMARK) 표를
     신설. TOOL NO는 옵셋까지 포함하고, 1번째 주석 줄이 홀더, 2번째가 인서트다. 3D 뷰어 공정
     필터 라벨도 선반에서는 인서트 이름을 쓴다.
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller, Inno Setup
  (변경 없음 — 의존성 추가/제거 없음).
- Details:
  - **선반 뷰 카메라(`nc_viewer_widget.py`):** `OrthographicGLViewWidget`에 `orbit_locked`(선반
    "선반" 투영에서만 True) — 켜져 있으면 좌드래그가 pyqtgraph 기본 orbit 대신 `pan(dx, dy, 0,
    'view')`을 직접 호출한다(기존 Ctrl+좌드래그 팬과 같은 호출 규약). "ISO" 버튼은 항상
    `orbit_locked=False`로 자유 회전. 잠금 중에는 뷰 큐브(모서리 오리엔테이션 큐브)도 숨겨
    드래그/면 클릭으로 우회 회전하지 못하게 한다. `NCViewerWidget._lathe_path_center_and_radius()`
    로 로드된 경로의 바운딩박스 중심/반지름을 구해, 선반 투영에서는 원점이 아니라 그 중심으로
    카메라를 리센터한다 — 선반은 X(지름)가 반경으로 바뀌어 항상 월드 Z≥0(화면 절반)에만 그려져
    원점 리센터로는 위로 쏠려 보였다. 밀링 리센터(`_zoom_to_fit_distance`, 원점 recenter)는
    `is_lathe_mode()` 분기 밖에 그대로 둬 전혀 손대지 않았다. 선반 전용 "드래그줌" 토글 버튼
    (`ProjectionOverlayWidget`, 밀링에는 없음) — 켜진 동안 좌드래그가 `QRubberBand` 사각형을
    그리고, 손을 떼면 `_apply_drag_zoom()`이 그 사각형 중심을 화면 중앙으로 `pan()`한 뒤 사각형이
    차지하던 비율만큼 `distance`를 줄이고 자동으로 꺼진다(직교 투영이라 화면 픽셀 비율 = 확대
    비율이 정확히 성립).
  - **좌표 오버레이 하단 배치(`nc_viewer_widget.py`):** `top_left_widgets` 목록(좌표+투영 오버레이가
    좌상단에 쌓이던 곳)과 별개로 `bottom_coord_widget` 슬롯을 추가. `NCViewerWidget._place_coord_overlay()`
    가 선반 모드면 좌표 오버레이를 그 목록에서 빼서 `bottom_coord_widget`으로 옮기고, 밀링으로
    돌아오면 원래 자리(좌상단 첫 번째)로 되돌린다. `_reposition_bottom_coord()`가 재생 속도바
    바로 위 중앙에 배치한다.
  - **선반 전용 툴리스트 파서(`NC_Tool_List.py`):** `parse_lathe_program()` 신설 — 실제 선반
    프로그램(`O1699.nc`, 사용자 제공 샘플) 양식 기준. 밀링의 `N#(#: Tool Change)`/`[SO ..]` 표기와
    달리, 선반은 `N<번호>` 단독 라인 바로 아래 통짜 괄호 주석 두 줄이 각각 **1번째 = 홀더,
    2번째 = 인서트**다(`LATHE_N_RE`, `LATHE_FULL_COMMENT_LINE_RE`). 그 블록(다음 N 라인 전까지)
    안에서 옵셋이 살아있는 `Tnnnn`(뒤 두 자리 ≠ `00`, `T0000` 제외, `LATHE_ANY_T_RE`)을 TOOL NO로
    삼고, 없으면 옵셋 00짜리 T워드를 그대로 쓴다 — v1.6.4의 `Tnn00` 우선순위와 같은 규약. 같은
    TOOL NO(옵셋까지 동일)를 쓰는 N 블록은 한 행으로 합치고 REMARK에 N번호를 누적하며, 옵셋이
    다르면(`T0101` vs `T0111`) 별도 행으로 남는다(사용자 승인 규약). O1699.nc(공구 9개, N1~N9)로
    실측 검증.
  - **표 스키마 분리(`NC_Tool_List.py`):** `LATHE_COLUMNS`(TOOL NO/INSERT/홀더/REMARK) 4열과
    전용 폭(`LATHE_COL_WIDTH`)을 추가. `App.active_columns()`/`active_col_width()`/
    `_active_col_width_total()`이 `is_lathe_program()`을 보고 밀링 16열/선반 4열을 갈아 끼우며,
    표 생성(`_configure_table_columns()`)·행 편집(`show_row_editor`/`set_table_row`/`table_text`)·
    복사(`copy_table`)·리사이즈(`_relayout_tool_table`)가 전부 이 메서드를 거친다. 밀링 열 상수
    (`COLUMNS`/`COL_WIDTH`)와 그 로직은 그대로 둬 기존 동작에 영향이 없다.
  - **선반 전용 PDF(`NC_Tool_List.py`):** 기존 16열 고정 레이아웃(`export_tool_list_pdf` 등)과 별도로
    `export_lathe_tool_list_pdf`/`make_lathe_pdf_table`/`LATHE_PDF_COLUMN_WEIGHTS`(4열)를 신설.
    `App.save_pdf()`가 `is_lathe_program()`에 따라 둘 중 하나를 부른다.
  - **3D 뷰어 필터 라벨(`NC_Tool_List.py`):** `lathe_tool_name_map_from_rows()` — 선반은 필터
    라벨의 이름 자리에 NAME 대신 INSERT를 쓴다(뷰어의 2자리 공구번호 키 `T01`~에 매핑).
    `App.tool_name_map()`이 `is_lathe_program()`으로 밀링용 `tool_name_map_from_rows()`와 갈라 쓴다.
- Verification: `pytest tests/test_nc_tool_list.py` **120/120 통과**(기존 113개 유지 + v1.6.5 신규 18개:
  선반 뷰 좌드래그가 각도는 그대로 두고 중심만 옮기는지(팬), 드래그줌이 사각형만큼 확대 후
  자동으로 꺼지는지, "선반" 투영이 회전을 잠그고 바운딩박스 중심으로 리센터하는지(밀링과 달리
  원점이 아님을 명시적으로 확인) + "ISO"가 잠금을 푸는지, 좌표 오버레이가 선반에서 재생바
  위로 옮겨졌다가 밀링 복귀 시 좌상단으로 되돌아오는지, `parse_lathe_program`이 O1699.nc 양식의
  홀더/인서트/TOOL NO/REMARK를 정확히 읽는지 + 같은 TOOL NO 병합/다른 옵셋 별도 행 규약,
  `lathe_tool_name_map_from_rows`가 INSERT를 2자리 공구번호로 매핑하는지). 실제 `O1699.nc`
  샘플로 표/PDF/필터맵까지 엔드투엔드 스모크 테스트를 돌려 확인했다. 개발 중 pytest 전량 실행에서
  간헐적 실패가 몇 차례 나왔는데, 원인을 추적한 결과 이 PC에서 동시에 도는 다른 세션/워크트리와
  `QSettings("NC Tool List", "EmbeddedViewer")`(실제 Windows 레지스트리 키, 테스트별로 격리되지
  않음)를 공유해서 생기는 외부 간섭이었다(격리된 반복 실행에서는 항상 120/120 통과). 코드
  회귀가 아니라는 것을 확인했다 — 이 QSettings 공유 문제 자체는 이번 작업 범위 밖의 기존 구조라
  손대지 않았다.
- Installer/package: **생성 완료** (사용자 승인 후 빌드).
  - `python -m PyInstaller --noconfirm --clean NC_Tool_List.spec` — onedir, UPX 비활성,
    `dist\NC_Tool_List` 146 MB, `_internal` 포함. `OpenGL\DLLS` 제외 확인(freeglut/gle32/gle64 DLL 없음).
  - `ISCC.exe NC_Tool_List.iss` (Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.6.5.exe` 46 MB,
    설치 경로 `C:\NC_Tool_List`, `.nc`/`.mpf`/`.tap` 파일 연결 등록 포함.
  - 포터블: `installer\NC_Tool_List_Portable_v1.6.5.zip` 62.4 MB (dist 내용물을 zip 루트에 담는 기존
    구조, 311개 항목으로 v1.6.3~v1.6.4와 동일).
  - 빌드 검증: 프리즈된 `NC_Tool_List.exe`의 파일/제품 버전이 `1.6.5.0`으로 찍히고, 실제로 실행해
    `startup.log`에 트레이스백 없이 `Starting Sum Path v1.6.5 frozen=True`가 남는 것을 확인한 뒤 종료했다.
    설치 프로그램 자체의 VersionInfo도 1.6.5 / NC Tool List / S M.HWANG으로 확인했다.
  - 산출물은 저장소의 `installer\` 폴더(gitignore 대상이라 커밋되지 않음)에 둔다.

### 2026-09-05 (v1.6.4)

- Version: 1.6.4
- Release/build date: 2026-09-05 (사용자 승인 후 설치본·포터블 패키지 생성 완료)
- Summary: 사용자 요청 3건.
  1. **PDF 출력 방식 변경**: 툴 리스트 PDF를 낼 때 저장 위치를 묻지 않는다. 임시 폴더에 만들어
     곧바로 기본 PDF 프로그램으로 띄우고, 저장은 사용자가 그 뷰어에서 필요할 때만 하게 한다.
  2. **CNC 선반(Lathe) 모드 개념 도입 — 기본 모드까지**. 새 문서 `LATHE_MODE_GUIDELINES.md`에
     설계 지침을 먼저 못박았다. **최우선 규칙: 선반은 기존 밀링/MCT 장비 툴패스에 절대 영향을
     주지 않는다.**
  3. **선반 공구 교체 기준 `Tnn00`** (사용자가 별도로 지시·승인). 선반은 M6가 없고 옵셋 00인
     T 워드가 공구 교체 지점이다.
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller, Inno Setup
  (변경 없음 — 의존성 추가/제거 없음).
- Details:
  - **PDF 바로 열기(`NC_Tool_List.py`):** 새 `pdf_preview_dir()` / `pdf_preview_path(metadata, directory=None)`.
    `%TEMP%\NC_Tool_List_PDF` 아래에 `default_pdf_filename()` 이름으로 파일을 만든다. 같은 이름의
    PDF가 이미 뷰어에 열려 있어 지울 수 없으면(Windows 파일 잠김) `이름(1).pdf`, `이름(2).pdf` …로
    최대 50회까지 새 이름을 찾는다. `App.export_pdf()`에서 `QFileDialog.getSaveFileName` 호출을
    제거하고 이 경로로 바로 `save_pdf()`를 부른다. `save_pdf()`는 더 이상 "PDF 출력 완료" 안내창을
    띄우지 않는다(저장한 게 아니므로) — 생성 실패/열기 실패 시에만 메시지를 보여준다. 도움말
    문구도 "PDF 출력(기본 PDF 프로그램으로 바로 열림)"으로 갱신.
  - **선반 좌표계(`nc_viewer_widget.py`):** 새 모듈 함수 `is_lathe_machine()`, `lathe_world_point(z, x_diameter, c_deg)`.
    선반은 축을 스왑해 월드에 올린다 — **기계 Z -> 월드 X(화면 수평), 기계 X 반경 -> 월드 Z(화면 수직)**,
    C축은 반경을 주축(월드 X) 둘레로 회전시킨 성분(월드 Y). **X 워드는 지름이므로 반경 = X / 2**로
    환산한다(X20 -> 실제 반경 10). `process_nc_lines()`의 선반 분기에서 `cx`가 이제 지름 값을 그대로
    들고 있고, 월드로 내릴 때만 `lathe_world_point()`를 거친다. 좌표 오버레이(X~C)는 프로그램에
    적힌 지령값을 그대로 보여주므로 X는 여전히 지름으로 표시된다.
  - **선반 원호(`nc_viewer_widget.py`):** `ARC_PLANE_AXES`에 **새 키** `"LATHE": (0, 2, 1, "k", "i")`를
    추가했다(기존 G17/G18/G19 항목은 손대지 않음 — 밀링 무영향). 선반 G02/G03은 이 평면으로 보간하며,
    시작/끝점이 이미 반경 공간이라 지름 개념이 원호에도 반영되고, I(X 방향 중심 오프셋)와 R은 선반
    관례대로 **반경 값**이므로 다시 절반으로 나누지 않는다. (u=월드 X, v=월드 Z) 배치라 기존 보간
    루틴의 G02 규약이 선반 뷰에서도 그대로 시계 방향이 된다.
  - **선반 전용 G28 / 고정 사이클(`nc_viewer_widget.py`):** 두 곳 모두 선반 전용 분기를 앞에 두고
    `continue` 하도록 분리했고, 뒤따르는 밀링 블록의 조건은 `(g43_active or is_lathe)` -> `g43_active`로
    바꿨다(밀링에서는 `is_lathe`가 항상 False라 동작은 동일, 의도만 명시적으로). 선반 사이클은
    밀링처럼 수직 Z로 내려가지 않고 **주축 방향(기계 Z)으로** R점 -> 최종 깊이로 움직인다.
  - **선반 전용 투영(`nc_viewer_widget.py`):** `_VIEW_PROJECTIONS`에 `"LATHE": (0, -90)` 추가 — 월드 XZ
    평면 정면 뷰라 화면에서 기계 Z가 수평, 기계 X(지름)가 수직으로 보인다. `ProjectionOverlayWidget`을
    버튼 목록 교체형으로 리팩터링(`MILL_BUTTONS` / `LATHE_BUTTONS`, `_rebuild_buttons()`, `set_lathe_mode()`,
    `button_labels()`). 선반 모드에서는 XY/XZ/YZ 대신 **ISO(축이 바뀐 상태) + 선반** 2개만 노출한다.
  - **투영 오버레이 찌그러짐 버그 수정(`nc_viewer_widget.py`):** 실제 앱을 띄워 장비를 선반으로 바꿨더니
    오버레이가 라벨 폭(40x20)까지 줄어들고 버튼이 2px 폭으로 잘려 보였다. 원인은 **이미 화면에 떠 있는
    오버레이의 레이아웃에 나중에 끼워 넣은 위젯이 숨김 상태로 들어와, 레이아웃 크기 계산에서 아예
    빠지는 것**이었다(단위 테스트에서는 위젯을 띄우지 않아 드러나지 않았다). `_rebuild_buttons()`가
    새 버튼을 `ensurePolished()` 후 `show()` 하고, 새 `_fit_to_contents()`가 레이아웃 캐시를 무효화한 뒤
    `QApplication.sendPostedEvents(self, QEvent.LayoutRequest)`로 보류 중인 레이아웃 갱신을 동기로
    흘려보내고 크기를 다시 잡은 다음 부모의 `_reposition_top_left()`로 위치까지 맞춘다.
  - **선반 공구 교체 기준 `Tnn00`(사용자 승인, `NC_Tool_List.py` + `nc_viewer_widget.py`):** 선반은 M6가
    없고 **`Tnn00`(옵셋 00)이 공구 교체 지점**이다. T 뒤 네 자리 중 앞 두 자리가 공구 번호, 뒤 두 자리가
    옵셋 번호이며, `T0101`처럼 옵셋이 살아 있는 블록은 교체가 아니고 `T0000`은 옵셋 취소라 제외한다
    (`LATHE_T_RE = r'T(?!0000)(\d{2})00(?!\d)'`). 적용 지점 3곳: ① `parse_program(text, name_types, lathe=False)`이
    선반일 때 주석을 걷어낸(`code_without_comments`) 코드에서 `Tnn00`을 찾아 공구 블록을 끊는다,
    ② 뷰어 `process_nc_lines()`의 공정 분리가 선반에서 `M6` 대신 `Tnn00`을 본다(밀링의 `M6 Tnn` 분기는
    그대로 두고 `if is_lathe / else`로 완전히 갈랐다), ③ `find_next_tool_change_span(text, start, lathe=False)`
    ('다음공구검색')도 선반에서 `Tnn00`만 짚고, 없을 때 안내 문구가 "Tnn00 항목 없음"으로 바뀐다.
    `App.is_lathe_program()`이 장비 콤보를 보고 이 플래그를 넘기며, 장비를 바꾸면 같은 원문이라도
    다시 파싱하도록 파싱 캐시 키에 `_last_parsed_lathe`를 추가했다. 뷰어 의존성 없이도 툴 리스트가
    동작해야 하므로 `is_lathe_machine()`은 `NC_Tool_List.py`에도 따로 둔다.
  - **선반 축 화살표 라벨(`nc_viewer_widget.py`):** 새 `_LATHE_AXIS_LABELS = ("Z", "C", "X")`와
    `is_lathe_mode()` / `current_axis_labels()`. `set_machine_type()`이 새 `_apply_lathe_mode_ui()`를 불러
    장비를 바꿀 때마다 투영 버튼과 축 문자를 갱신하고, 선반 최초 진입 시 카메라를 `"XZ"`가 아니라
    `"LATHE"` 프리셋으로 맞춘다. 밀링으로 되돌리면 전부 원상복구된다.
- Verification: `pytest tests/test_nc_tool_list.py` **113/113 통과** (기존 98개 전부 유지 + v1.6.4 신규 15개:
  `Tnn00` 정규식이 T0101/T0000/T012345/M6T1을 걸러내는지, 선반 `parse_program`이 Tnn00으로 공구를
  끊는지(같은 원문을 밀링 기준으로 읽으면 0개), '다음공구검색'이 선반에서 Tnn00만 짚는지,
  밀링의 M6 Tnn 인식이 그대로인지, 뷰어 공정 분리가 Tnn00에서만 갈라지는지,
  `lathe_world_point` 지름/축스왑/C축, 선반 경로 반경 환산, 선반 원호 R 정확도 + G02 시계방향,
  선반 투영버튼·축라벨 전환/복구, **선반을 거쳤다 돌아와도 밀링 툴패스가 완전히 동일한지**,
  투영 오버레이가 버튼 교체 후에도 찌그러지지 않는지(위 버그 회귀 고정 — 수정을 되돌리면 20 != 30으로
  실패하는 것을 확인했다), PDF 임시 경로 이름/재사용/잠김 시 폴백, `export_pdf`에 저장 다이얼로그가 없는지).
  또한 **실제 앱 창(1600x950)을 띄워** 선반 프로그램을 넣고 Viewer 모드 -> 장비 콤보에서 "2축 선반" 선택 ->
  투영 "선반"/"ISO" 버튼을 실제로 클릭하는 사용자 경로 그대로 구동해 스크린샷으로 확인했다.
  선반 샘플(`G00 X100. Z5.` / `G01 X100. Z-20.` / `G02 X60. Z-40. R20.` / `G01 X20. Z-40.`)을 오프스크린으로
  돌려 X100 -> 월드 (5, 0, 50), 원호 12점이 중심 (-40, 50)에서 반지름 20.000000을 유지하고 각도가
  단조 감소(선반 뷰 기준 시계 방향)하는 것을 확인했다.
- Installer/package: **생성 완료** (사용자 승인 후 빌드).
  - `python -m PyInstaller --noconfirm --clean NC_Tool_List.spec` — onedir, UPX 비활성(보안 프로그램 오탐 회피),
    `dist\NC_Tool_List` 145.0 MB, `_internal` 포함.
  - `ISCC.exe NC_Tool_List.iss` (Inno Setup 6) — `installer\NC_Tool_List_Setup_v1.6.4.exe` 45.2 MB,
    설치 경로 `C:\NC_Tool_List`, `.nc`/`.mpf`/`.tap` 파일 연결 등록 포함.
  - 포터블: `installer\NC_Tool_List_Portable_v1.6.4.zip` 62.4 MB (dist 내용물을 zip 루트에 담는 기존 구조,
    311개 항목으로 v1.6.3과 동일).
  - 빌드 검증: 프리즈된 `NC_Tool_List.exe`의 파일/제품 버전이 `1.6.4.0`으로 찍히고, 실제로 실행해
    `startup.log`에 트레이스백 없이 `Starting Sum Path v1.6.4 frozen=True`가 남는 것을 확인한 뒤 종료했다.
    설치 프로그램 자체의 VersionInfo도 1.6.4 / NC Tool List / S M.HWANG으로 확인했다.
  - 산출물은 저장소의 `installer\` 폴더(gitignore 대상이라 커밋되지 않음)에 둔다.

### 2026-09-05 (v1.6.3)

- Version: 1.6.3
- Release/build date: 2026-09-05
- Summary: v1.6.2 실사용 피드백 8건:
  1. **Bug fix**: 다크모드 토글 버튼이 v1.6.2에서 앱 상단 바로 옮겨졌는데, 그 상단 바 배경은 테마와 무관하게 항상 어두운 남색이다. 그런데도 아이콘 색을 테마에 따라 밝음/어두움으로 바꾸고 있어서, 라이트 테마일 때 어두운 아이콘(#1f2937)이 똑같이 어두운 상단 바 위에서 거의 안 보였다(다크 테마일 때만 우연히 밝은 아이콘이라 보였음). 이제 아이콘 색을 테마와 무관하게 항상 밝게(#f2f5fa) 고정한다.
  2. "큐브" 슬라이더/라벨이 v1.6.2에서 실수로 그대로 남아 있었다 — 감도와 같은 비율(40%)로 폰트·바 폭을 줄인다. 실제 3D 오리엔테이션 큐브 자체의 크기 범위/기본값은 이전과 같이 그대로 둔다(사용자가 명시적으로 손대지 말라고 요청한 부분).
  3. "좌표"(X~C) 표시를 불투명 배경의 QGroupBox 행에서 3D 화면 왼쪽 위의 투명 오버레이(`CoordOverlayWidget`)로 바꿔, 그 자리의 공구 경로가 가려지지 않게 했다. 축 프리픽스 글자(X:, Y: 등)는 어두운 3D 캔버스 위에서도 보이도록 흰색으로 고정했다(값 자체의 축별 색상은 그대로 유지).
  4. 투영(ISO/XY/XZ/YZ) 버튼 간격이 너무 붙어 있다는 피드백으로 4px -> 10px로 넓혔다.
  5. 재생 시 쓰는 체크박스(텍스트 정지/정지/옵션정지/PG 매칭)가 체크되면 눈에 띄도록, 체크 시 인디케이터를 초록으로 채우고 글자도 굵은 초록으로 바꾸는 전용 스타일(`PLAYBACK_CHECKBOX_STYLE`)을 추가했다.
  6. 공구 리스트 표가 패널 폭보다 넓어 가로 스크롤바가 생기던 문제 — 표 폰트/셀 폭이 현재 패널 폭에 맞춰 가변으로 줄어들거나(최대 v1.6.2의 15%-축소 기준 크기까지) 늘어나도록 `App._relayout_tool_table()`을 추가하고, 새 `ToolTableWidget`(자체 `resized` 시그널)으로 표 크기가 바뀔 때마다(스플리터 드래그 포함) 자동으로 다시 계산한다.
  7. ISO 버튼을 누르면 좌표가 화면 중앙에 오도록(v1.6.2) 했던 동작에 더해, 로드된 경로 전체가 화면 안에 다 들어오도록 카메라 거리도 자동으로 맞춘다(줌 전체 보기, `_zoom_to_fit_distance()`).
  8. 위 줌 전체 보기 + 좌표 중앙 정렬 동작을 ISO뿐 아니라 XY/XZ/YZ 4개 투영 버튼 모두에 동일하게 적용한다(요청: "투영 아이콘 4가지 전부 같은 기능으로").
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller, Inno Setup (unchanged — no dependency added or removed).
- Details:
  - **다크모드 아이콘 색 고정(`nc_viewer_widget.py`, `_refresh_dark_mode_button`):** `icon_color = "#e4e8f0" if self._dark_mode else "#1f2937"` -> 고정값 `"#f2f5fa"`.
  - **큐브 UI 축소(`nc_viewer_widget.py`, `NCViewerWidget._build_ui`):** `cube_font`를 `QFont("맑은 고딕", 14)`에서 `setPointSizeF(14 * CONTROL_SHRINK)`로, `view_cube_size_slider`/`view_cube_size_label` 고정폭을 `shrink(135)`/`shrink(57)`로 변경. `view_cube_size_slider`의 `range(60, 240)`과 `self._initial_cube_size` 초기값은 그대로.
  - **좌표 오버레이(`nc_viewer_widget.py`):** 새 `CoordOverlayWidget` 클래스(투명 배경, `QLabel { color: white }`, 값 라벨만 축별 인라인 색상). `OrthographicGLViewWidget.top_left_widget`(단일 위젯)을 `top_left_widgets`(목록)로 리팩터링해 좌표(위)·투영(아래) 오버레이를 위→아래로 쌓는다(`_reposition_top_left`, `TOP_LEFT_OVERLAY_STACK_GAP_PX=6`). `NCViewerWidget._build_coord_overlay()`가 실패해도 뷰어 전체를 잃지 않도록 try/except로 감쌌고, `self.coord_labels`가 비어 있어도 `_set_coordinate_labels()`가 안전하게 동작하도록 `.get(axis)` 가드를 추가했다.
  - **투영 버튼 간격(`nc_viewer_widget.py`, `ProjectionOverlayWidget`):** `row.setSpacing(4)` -> `10`, "투영" 라벨과 첫 버튼 사이에 `addSpacing(4)` 추가.
  - **재생 체크박스 스타일(`NC_Tool_List.py`):** 새 상수 `PLAYBACK_CHECKBOX_STYLE`(`QCheckBox::indicator:checked { background: #2ecc71; ... }`, `QCheckBox:checked { color: #1e9e5a; font-weight: 700; }`)을 `stop_text_check`/`stop_m00_check`/`stop_m01_check`/`pg_match_check`에 적용.
  - **공구 리스트 표 반응형(`NC_Tool_List.py`):** 새 `ToolTableWidget(QTableWidget)` 서브클래스(`resized` 시그널을 `resizeEvent`에서 emit — `QSplitter.splitterMoved`는 `setSizes()` 같은 프로그램적 크기 변경에는 발생하지 않아 이 경로가 필요했다). 새 `App._relayout_tool_table()`이 `table.viewport().width()`와 `_COL_WIDTH_TOTAL`(모든 COL_WIDTH의 합, 새 모듈 상수)의 비율로 스케일(`TOOL_TABLE_MIN_SCALE=0.45` ~ `1.0`으로 클램프)을 구해 폰트(`TABLE_FONT_PT * scale`)와 각 열 폭(`int(COL_WIDTH[key] * scale)`, 반올림이 아니라 내림 — 합계가 available을 넘지 않도록)을 다시 설정하고 `resizeRowsToContents()`로 행 높이도 갱신한다. `self.table.resized`와 `App.resizeEvent`(신규 오버라이드) 양쪽에서 호출하고, `run()` 끝에서도 한 번 호출한다.
  - **줌 전체 보기(`nc_viewer_widget.py`, `NCViewerWidget`):** 새 `_zoom_to_fit_distance()`가 `gl_view.scene_radius`(경로 전체를 감싸는 구 반지름)와 현재 뷰포트 종횡비·FOV로부터, 두 방향(가로/세로) 모두 경로가 잘리지 않는 최소 거리에 여유 배율(`_ZOOM_TO_FIT_MARGIN=1.25`)을 곱해 반환한다(경로가 없으면 `None` -> 기존 고정값 200 사용). `set_camera_projection()`이 이제 4개 뷰 타입 모두에서 이 거리와 `recenter=True`를 함께 쓴다(v1.6.2에서는 ISO만 recenter했다).
- Verification: 98 unit tests passed (기존 91개 + v1.6.3 신규 7개: 다크모드 아이콘 색 고정, 큐브 UI 축소, 투영 버튼 간격, 좌표 오버레이 투명·흰색 축 글자, 4개 투영 버튼 리센터+줌 전체 보기, 재생 체크박스 스타일, 표 반응형 축소). `pytest tests/test_nc_tool_list.py` 98/98 통과. 1920x1080으로 실제 창을 띄워 라이트/다크 테마 모두에서 스크린샷으로 다크모드 아이콘·좌표 오버레이·체크박스 스타일을 육안 확인했고(라이트 테마에서 기존에는 아이콘이 상단 바와 거의 같은 색이라 사실상 안 보였던 것을 확인 후 수정), 카메라를 팬(pan)한 뒤 ISO/XY/XZ/YZ 각각을 눌러 `gl_view.opts['center']`가 매번 원점으로 돌아오고 `distance * tan(fov/2) >= scene_radius`(경로 전체가 화면 안에 들어옴)를 만족하는 것을 스크립트로 검증했다. 표 반응형도 뷰포트 폭을 좁혔다 넓혔다 하며 가로 스크롤바가 한 번도 나타나지 않는 것을 확인했다. 프리즈된 exe도 직접 실행해 `startup.log`에 트레이스백 없이 `Starting Sum Path v1.6.3 frozen=True`가 찍히는 것을 확인한 뒤 정상 종료시켰다.
- Installer/package: Created `installer/NC_Tool_List_Setup_v1.6.3.exe` and `installer/NC_Tool_List_Portable_v1.6.3.zip` from a fresh PyInstaller onedir rebuild after deleting `build/` and `dist/` (`dist/NC_Tool_List/_internal/OpenGL` confirmed absent, no `freeglut`/`gle32`/`gle64` DLLs present, `upx=False` in the spec; `version_info.txt` and `NC_Tool_List.iss`'s `MyAppVersion` bumped to 1.6.3 so the built exe's version resource reads `1.6.3.0`/`S M.HWANG`). Portable ZIP matches the v1.5.0–v1.6.2 layout (`_internal` + `NC_Tool_List.exe` at the archive root, 311 entries).
- Installer SHA-256: 87A03423C834B5CE84E0790176A7055951ED0AA44297445133CD73B0E759B58B
- Portable ZIP SHA-256: 00D422E0F133E549FD8192414EB658531916585A565265042ADEEE654957ED89
- App SHA-256: CAF739E94726BAEF491318C7BD63C0D07B151953306530CC6E0770A79CE5EC4F
- Signature status: still unsigned.
- Out of scope (left untouched): actual code-signing; merging into `agent/drag-drop-installer`; the exe filename/install directory/Start-Menu display name/file-association ProgId (still "NC Tool List"/"NC_Tool_List"); lathe (2-axis) coordinate mapping; G90/G91 incremental-mode support; the `ViewerFallbackWidget` fallback screen; the magnifier lens (still fixed 220px/3x); the "큐브" 슬라이더 범위(60~240)와 3D 큐브 위젯 자체의 기본 크기(사용자가 명시적으로 손대지 말라고 요청). **v1.6.2's installer/ZIP should be treated as superseded and not distributed** — the 8 fixes above are not in it.

### 2026-09-05 (v1.6.2)

- Version: 1.6.2
- Release/build date: 2026-09-05
- Summary: 1920x1080 실사용 피드백 8건:
  1. **Bug fix**: 프로그램 입력 패널을 최소 폭까지 좁히면 '지우기'~'Tool List' 버튼 줄(합계 필요폭 506px)이 다 들어가지 못해 'Tool List' 버튼이 가려지던 문제 — `PROGRAM_PANE_MIN_WIDTH`를 430 -> 520px로 늘려 고쳤다.
  2. 다크/라이트 모드 토글 버튼을 뷰어의 감도/큐브 바에서 앱 상단 바(모드 전환 버튼들 뒤, 창 오른쪽 끝에서 한 칸 띄운 위치)로 옮겼다. `NCViewerWidget.take_dark_mode_button()`으로 버튼을 재부모화하되 시그널 연결과 다크모드 상태는 그대로 유지한다.
  3. 재생바(속도바/재생·되감기·이전툴·다음툴 버튼)와 감도 슬라이더/라벨, 다크모드 아이콘을 기존 대비 40% 축소(`CONTROL_SHRINK=0.6`) — 1920x1080 모니터에서 컨트롤이 지나치게 크다는 피드백 반영. **큐브 슬라이더/라벨과 3D 오리엔테이션 큐브 자체는 사용자가 명시적으로 손대지 말라고 요청해 그대로 두었다.**
  4. 투영(ISO/XY/XZ/YZ) 표기부를 뷰어 상단의 별도 행에서 3D 화면 왼쪽 위의 반투명 오버레이(`ProjectionOverlayWidget`)로 옮겨, 그 자리에 있던 공구 경로가 버튼 사이로 비쳐 보이게 했다.
  5. ISO 버튼을 클릭하면 카메라 방향뿐 아니라 카메라 중심(pos)도 원점으로 되돌려, 드래그로 치우쳐 있던 좌표가 화면 정중앙으로 다시 오게 했다(`set_camera_angles(recenter=True)`, ISO 클릭에만 적용).
  6. "툴리스트 산출 모드"/"Viewer 모드" 버튼의 패딩을 "도움말"/"About" 버튼과 같은 4px 8px로 맞췄다(기존 7px 12px로 더 컸다).
  7. "텍스트 정지"~"공정별 경로 필터 선택"~"PG 매칭/전체/해제" 구간의 레이아웃과 폰트를 15% 키웠다(`FILTER_SECTION_SCALE=1.15`).
  8. 공구 리스트(복사용 표기) 표의 폰트 크기와 셀 폭을 15% 줄였다(`COPY_TABLE_SCALE=0.85`) — v1.5.9에서 1.6배로 키운 값 기준.
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller, Inno Setup (unchanged — no dependency added or removed).
- Details:
  - **최소 폭(`NC_Tool_List.py`):** `PROGRAM_PANE_MIN_WIDTH = 520`(계산 근거: 버튼 합 468px + 간격 24px + 좌우 여백 14px = 506px, 여기에 여유를 둠). `MAIN_SPLITTER_INITIAL_SIZES`가 이 상수를 그대로 참조하므로 초기 창 폭도 함께 90px 늘었다.
  - **다크모드 버튼 이동(`nc_viewer_widget.py`, `NCViewerWidget`):** 새 `take_dark_mode_button(new_parent)`가 버튼을 `setParent()`로 옮기고 `show()`한다 — 뷰어 쪽 `view_bar` 레이아웃에는 더 이상 추가하지 않고 `hide()` 상태로만 만들어 둔다. (`NC_Tool_List.py`, `App._build_ui`): `self.viewer = self._create_viewer()` 직후 `hasattr(self.viewer, 'take_dark_mode_button')`를 확인해 상단 바 `top_layout`에 `addStretch()` 다음으로 추가하고, 새 상수 `TOP_BAR_EDGE_GAP_PX=8`만큼 오른쪽 가장자리에서 띄운다.
  - **컨트롤 40% 축소(`nc_viewer_widget.py`):** 새 `CONTROL_SHRINK=0.6`과 헬퍼 `shrink(value)`. `PlaybackBarWidget`의 스타일시트(패딩/폰트/슬라이더 두께/버튼 아이콘)와 바 폭 비율(`_BOTTOM_BAR_WIDTH_RATIO`: 0.7 -> 0.42, 버튼이 가로로 늘어나는 위젯이라 폭도 같은 비율로 줄여야 실제 버튼 크기가 줄어든다), 감도 슬라이더/라벨 폭·폰트, `DARK_MODE_BUTTON_PX = round(52 * 0.6) = 31`에 모두 적용. "큐브" 라벨/슬라이더는 별도 `cube_font`/고정폭(135/57px, 14pt)으로 분리해 손대지 않았다.
  - **투영 오버레이(`nc_viewer_widget.py`):** 새 `ProjectionOverlayWidget`(반투명 배경, 버튼만 옅은 배경) — `gl_view.top_left_widget`으로 등록하고 `_reposition_top_left()`가 화면 왼쪽 위 모서리(10px 여백)에 고정한다. `NCViewerWidget._build_projection_overlay()`가 실패해도 뷰어 전체를 잃지 않도록 try/except로 감쌌다(다른 오버레이들과 같은 패턴).
  - **ISO 리센터(`nc_viewer_widget.py`):** `set_camera_angles(elevation, azimuth, distance=None, recenter=False)`에 `recenter=True`면 `pos=Vector(0,0,0)`을 `setCameraPosition()`에 함께 넘기는 분기 추가. `set_camera_projection()`이 `view_type == "ISO"`일 때만 `recenter=True`로 호출한다.
  - **모드 버튼 패딩(`NC_Tool_List.py`, `App._style_mode_buttons`):** `padding: 7px 12px` -> `4px 8px`(전역 QPushButton 기본값과 동일, `_build_global_stylesheet` 참고).
  - **필터 섹션 15% 확대(`NC_Tool_List.py`):** 새 상수 `FILTER_SECTION_SCALE=1.15`와 헬퍼 `scaled(value)`. `filter_layout`의 margin/spacing, `stop_bar`/`filter_bar`의 spacing, 새 `filter_kfont`(kfont 10pt * 1.15)를 텍스트 정지/정지/옵션정지/Reset/PG 매칭/전체/해제 체크박스·버튼에, `filter_label_font`(9pt * 1.15, Bold)를 "공정별 경로 필터 선택" 라벨에, `stop_text_input`의 고정폭(120 -> 138)에 적용했다. `tool_filter` 리스트 자체 폰트(10pt Bold)는 대상 범위 밖이라 그대로 뒀다.
  - **공구 리스트 표 15% 축소(`NC_Tool_List.py`):** 새 상수 `COPY_TABLE_SCALE=0.85`, `TABLE_FONT_PT = 14 * 0.85`, `TABLE_CELL_PADDING_PX = round(8 * 0.85) = 7`(패딩도 같은 비율로 줄여 칸 폭이 정확히 15% 작아지게 함). `COL_WIDTH = {key: round(width * 0.85) + TABLE_CELL_PADDING_PX * 2 ...}`. `self.table`/헤더 폰트를 `setPointSizeF(TABLE_FONT_PT)`로 설정.
- Verification: 91 unit tests passed (기존 90개 중 1개를 새 동작에 맞게 갱신 — `test_dark_mode_button_and_icon_enlarged`를 `test_dark_mode_button_size_matches_v162_shrink`/`test_dark_mode_button_moves_to_app_top_bar`로 분리, `test_tool_list_table_cells_and_font_scaled_1_6x`를 `..._then_shrunk_15pct`로 갱신; 신규 1개 순증). `pytest tests/test_nc_tool_list.py` 91/91 통과. 실제 창을 1920x1080으로 띄워 툴리스트 모드/뷰어 모드를 스크린샷으로 육안 확인했고, 카메라를 팬(pan)으로 원점에서 치우친 뒤 ISO 버튼을 눌러 `gl_view.opts['center']`가 `(400, 250, 0)` -> `(0, 0, 0)`으로 정확히 복귀하는 것을 스크립트로 검증했다. 프리즈된 exe(`dist/NC_Tool_List/NC_Tool_List.exe`)도 직접 실행해 `startup.log`에 트레이스백 없이 `Starting Sum Path v1.6.2 frozen=True`가 찍히는 것을 확인한 뒤 정상 종료(`taskkill`)시켰다.
- Installer/package: Created `installer/NC_Tool_List_Setup_v1.6.2.exe` and `installer/NC_Tool_List_Portable_v1.6.2.zip` from a fresh PyInstaller onedir rebuild after deleting `build/` and `dist/` (`dist/NC_Tool_List/_internal/OpenGL` confirmed absent, no `freeglut`/`gle32`/`gle64` DLLs present, `upx=False` in the spec; `version_info.txt` and `NC_Tool_List.iss`'s `MyAppVersion` bumped to 1.6.2 so the built exe's version resource reads `1.6.2.0`/`S M.HWANG`). Portable ZIP matches the v1.5.0–v1.6.1 layout (`_internal` + `NC_Tool_List.exe` at the archive root, 311 entries).
- Installer SHA-256: 2D26B37CF8C986AF1F70C63608E9983AA6C6BEE75BF7352BCFBACF7E12FDF601
- Portable ZIP SHA-256: BF313368605B588E27560A08E38C3F268FB28FC1D3C5CE933C2454A71FB049E2
- App SHA-256: 0BB515843414835272A901C0C0B31BF3308449C29FB865DEEA94773B6435BBFF
- Signature status: still unsigned.
- Out of scope (left untouched): actual code-signing; git commit/push for this release step itself (the UI-change commit from the prior turn was already pushed to `feat/pg-match-mode` at the user's request; this version-bump + installer commit follows the same branch); merging into `agent/drag-drop-installer`; the exe filename/install directory/Start-Menu display name/file-association ProgId (still "NC Tool List"/"NC_Tool_List"); lathe (2-axis) coordinate mapping; G90/G91 incremental-mode support; the `ViewerFallbackWidget` fallback screen; the magnifier lens (still fixed 220px/3x); the "큐브" orientation-cube slider/label and the 3D cube widget itself (explicitly excluded from the 40% shrink per user request). **v1.6.1's installer/ZIP should be treated as superseded and not distributed** — the 8 fixes above are not in it.

### 2026-09-05 (v1.6.1)

- Version: 1.6.1
- Release/build date: 2026-09-05
- Summary: 5 fixes/additions found after actually using v1.6.0:
  1. **Bug fix**: in light mode the playback (speed) bar and its text were invisible — the app-wide theme stylesheet's `QWidget { background: ... }` rule (a Qt type selector matches subclasses) was painting an opaque light background over the bar's child `QLabel`/`QSlider` widgets, while the bar's own sheet still forced `color: white` — white text on a near-white background. Fixed by giving the bar's own stylesheet explicit `background: transparent` rules for its children plus a full `QSlider` groove/handle style, so the bar always renders with its dark design regardless of app theme (it always floats over the always-dark 3D canvas anyway).
  2. The origin's +X/+Y/+Z arrows now render at a **screen-fixed size equal to the orientation cube's pixel size** (previously scaled with the cube but in world units, so zooming in/out changed their apparent size) — computed via the orthographic projection's world-units-per-pixel; resizing the cube slider resizes the arrows identically. Line thickness doubled (2.0 -> 4.0). Each arrow tip now shows its axis letter (X/Y/Z) via `pyqtgraph.opengl.GLTextItem`, sized with the same ratio the view cube uses for its own face labels, so both stay visually consistent and both scale together with the cube-size slider.
  3. New global shortcuts: **F5** Reset (cursor to line 0), **F6** previous tool, **F7** play/pause toggle, **F8** next tool — work regardless of which widget has focus; F6/F8 do nothing outside Viewer + PG 매칭 mode (matching the existing playback-bar behavior).
  4. A new **도움말** (Help) button next to About opens a separate scrollable popup listing shortcuts and every notable interactive feature actually implemented in the app (drag ring, magnifier, PG 매칭 auto-playback, filters, etc.).
  5. The dark/light mode toggle icon doubled again, this time to exactly 2x (26px -> 52px button/icon); the toolbar row's top/bottom margins were trimmed (5px -> 0px) to limit the resulting row-height growth to +6px (46 -> 52px) instead of the full +16px.
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller, Inno Setup (unchanged — no dependency added or removed).
- Details:
  - **Playback bar theme fix (`nc_viewer_widget.py`, `PlaybackBarWidget.__init__`):** added `QLabel { background: transparent; ... }`, a new `QSlider { background: transparent; }` block plus `QSlider::groove/sub-page/handle:horizontal` rules (translucent white groove, blue sub-page, light handle sized for the bar's 68px-tall slider), and `background: transparent` on `speed_value_label`'s instance stylesheet (instance styles win outright, so this was the one place the app-theme leak couldn't be blocked by the bar's own class-level rules alone).
  - **Screen-fixed origin arrows (`nc_viewer_widget.py`, `NCViewerWidget`):** `_AXIS_ARROW_BASE_LENGTH` (a fixed 500.0 world-unit constant) removed; new `_screen_units_per_pixel()` derives `2 * opts['distance'] * tan(radians(opts['fov'])/2) / gl_view.height()` (the same formula `OrthographicGLViewWidget.projectionMatrix()` uses internally) and `_axis_arrow_length()` returns `cube_size_px * units_per_pixel`. New `_axis_label_font()` mirrors `ViewCubeWidget._paint()`'s label ratio (`half * 7.2/26.0`, `half = (cube_px/2) * 0.65`) so cube and axis-letter fonts move together. `_add_axis_lines()` now also creates one `gl.GLTextItem` per axis (color converted from the existing 0–1 float RGBA to 0–255 ints, since `GLTextItem` requires that or a `QColor`); a new `_update_axis_lines_live()` is connected to `gl_view.camera_changed` and updates existing items' `pos`/`font` via `setData(...)` (no add/remove per frame) so the fixed-size effect tracks zooming smoothly. `_remove_axis_lines()` also clears the new `_axis_label_items` list.
  - **Shortcuts (`NC_Tool_List.py`):** `QShortcut`/`QKeySequence` added to the existing try/except Qt import block; new `App._install_shortcuts()` (called right after `_build_ui()`) wires F5/F6/F7/F8 with the default `Qt.WindowShortcut` context (not `ApplicationShortcut`, so they don't fire behind a modal About/Help dialog the way the viewer's Escape shortcut intentionally does). New `App.toggle_playback()` checks `self.play_timer.isActive()` — the same single source of truth existing tests already assert on — rather than adding a separate boolean flag. `_jump_relative_tool()` (backing F6/F8 and the playback-bar's prev/next-tool buttons) gained the same `current_mode != 'viewer' or not pg_match_mode` guard `start_playback()` already had, since it previously moved the cursor even in 툴리스트 모드. Reset/재생/이전툴/다음툴 tooltips now mention their shortcut keys.
  - **Help dialog (`NC_Tool_List.py`):** new `self.btn_help` in the top bar (same font as About/모드 buttons, placed between About and the mode-button gap). New `show_help()` copies `show_type_list()`'s resizable-dialog pattern (`resize(560, 640)`, a stretch-1 content widget, a plain Close button) with a read-only `QTextEdit` (scrollbars left on, unlike the About box) filled from a new `HELP_TEXT` constant — written strictly from the actually-implemented feature set (verified against the code, nothing invented).
  - **2x dark-mode icon (`nc_viewer_widget.py`):** `dark_mode_button.setFixedSize(36,36)` -> `(52,52)`; `_refresh_dark_mode_button()`'s `sun_icon`/`moon_icon(..., size=26)` -> `size=52`, `setIconSize` -> `QSize(52,52)`; `view_bar.setContentsMargins(6,5,6,5)` -> `(6,0,6,0)` to cap the row-height increase at +6px.
- Verification: 90 unit tests passed (88 pre-existing + 2 updated: the dark-mode button/icon size assertions now expect 52px, and the top-bar widget-order test now expects `[btn_about, btn_help, btn_tool_mode, btn_viewer_mode]`). A real bug was caught and fixed during this verification pass itself — the first `_update_axis_lines_live()` implementation had an off-by-one in its flat index into `_axis_items` (it never advanced past each axis's trailing `GLTextItem` slot before moving to the next axis's shaft), which surfaced as a `ValueError` from `GLTextItem.setData` during the existing `test_top_caption_removed_and_top_bar_buttons_left_aligned` test's teardown (a queued camera-changed signal firing during `processEvents()`); fixed by adding the missing `index += 1` after each axis's label update. Ran `pytest tests/test_nc_tool_list.py` to a clean 90/90 afterward. Also ran the app directly (`python NC_Tool_List.py`) and the freshly built frozen exe separately: both `startup.log` entries showed a clean `Starting Sum Path v1.6.1 frozen=False/True` line with no traceback, and both processes stayed running until explicitly stopped. As with v1.6.0, this was a headless/no-display session — visual confirmation of the light-mode playback bar's readability, the arrows' on-screen size matching the cube across zoom levels, the X/Y/Z label legibility, and the toolbar's new row height is left for the user to spot-check.
- Installer/package: Created `installer/NC_Tool_List_Setup_v1.6.1.exe` and `installer/NC_Tool_List_Portable_v1.6.1.zip` from a fresh PyInstaller onedir rebuild after deleting `build/` and `dist/` (`dist/NC_Tool_List/_internal/OpenGL` confirmed absent, no `freeglut`/`gle32`/`gle64` DLLs present, `upx=False` in the spec; `version_info.txt` and `NC_Tool_List.iss`'s `MyAppVersion` bumped to 1.6.1 so the built exe's version resource reads `1.6.1.0`/`S M.HWANG`). Portable ZIP matches the v1.5.0–v1.6.0 layout (`_internal` + `NC_Tool_List.exe` at the archive root, 311 entries).
- Installer SHA-256: 632D127D7B32B9660D7039035E2E661D23768D7AE5958389B1A7B23C473E2022
- Portable ZIP SHA-256: A48DF257E9457992668256AD5D1B9E57D79FCB79AAB703A2C3268E8602FE7F95
- App SHA-256: 54F5E0A38F7DD5757549E2FDE2DC277BC4B2B01872006D855B5FEB0C8C1A91CB
- Signature status: still unsigned.
- Out of scope (left untouched): actual code-signing; git commit/push/merge for this release (deferred until the user asks, matching the v1.6.0 pattern — changes exist only in this worktree pending review); the exe filename/install directory/Start-Menu display name/file-association ProgId (still "NC Tool List"/"NC_Tool_List"); lathe (2-axis) coordinate mapping; G90/G91 incremental-mode support; the `ViewerFallbackWidget` fallback screen (intentionally light-only); the magnifier lens (still fixed 220px/3x); giving the play/pause button's tooltip/icon a live "지금 재생 중" vs "정지" state (it still always shows "재생 (F7)" — out of scope, not asked for); code-level i18n of the new Help text (Korean only, matching the rest of the UI). **v1.6.0's installer/ZIP should be treated as superseded and not distributed** — the light-mode playback-bar fix, screen-fixed labeled origin arrows, F5–F8 shortcuts, Help popup, and 2x dark-mode icon described above are not in it.

### 2026-09-05 (v1.6.0)

- Version: 1.6.0
- Release/build date: 2026-09-05
- Summary: 11 UI/UX refinements requested together, split across the tool-list panel and the 3D viewer:
  1. In the copy-list row ("② 공구 리스트 (복사용)"), the buttons up through 표 복사 (삭제/수정/＋ 행 추가/이름 경우의 수/머리글 포함/PDF 출력/표 복사) got a 1.3x font and larger padding.
  2. The 툴리스트 산출 모드/Viewer 모드 buttons in the top bar now sit ~5cm (96DPI-assumed) further from the About button, keeping visual distance from the machine-panel's ▶/▼ collapse toggle lower in the layout.
  3. The copy-list table's cell width was widened by a half-character's worth of padding on each side (via a new `QTableWidget::item` padding rule) so text is no longer flush against the cell edge.
  4. The "장비 타입 및 스펙 설정" panel and the "다음공구검색" row swapped vertical order (machine settings now above the search row).
  5. Dark mode is now the default theme for a fresh install (previously light); existing users' saved choice is unaffected.
  6. The About dialog's 용도/오픈소스 description box no longer shows a vertical scrollbar — its height is computed from actual content instead of a fixed 150px cap.
  7. The viewer's ISO/XY/XZ/YZ projection buttons and the orientation cube's own XY/-XY/XZ/-XZ/YZ/-YZ face labels got their font shrunk 0.8x; borders/outlines are unchanged.
  8. The "좌표" coordinate box keeps its existing font and text position but gained extra empty space below it (height 70 -> 92, via a `QVBoxLayout` + trailing stretch instead of vertical centering).
  9. The orientation cube's drag ring got thicker (width ratio 0.22 -> 0.36, tick marks 0.14 -> 0.22) and the cube itself is now 50% translucent by default, becoming fully opaque while the ring is being dragged.
  10. The playback speed bar doubled in thickness (34px -> 68px) and its speed value label's font grew 1.7x (15px -> 26px, isolated to that one label).
  11. Alt+wheel over the 3D viewer now adjusts the 감도 (sensitivity) slider directly; Ctrl+wheel's existing FOV-zoom behavior is untouched.
  - Also: the 3D scene's origin marker changed from two infinite bidirectional lines per axis to short +X/+Y/+Z arrows (with a simple 4-line chevron head), whose length now scales with the orientation cube's size slider instead of being a fixed huge constant.
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller, Inno Setup (unchanged — no dependency added or removed).
- Details:
  - **Copy-row buttons 1.3x (`NC_Tool_List.py`):** new `_style_accent_button_large`/`_style_success_button_large` wrap the existing `_style_accent_button`/`_style_success_button` (used elsewhere by `run_button`, left untouched) and append `padding: 7px 12px`; a local `row_button_font = QFont('맑은 고딕', 13)` and `row_button_style = 'padding: 5px 10px;'` are applied to the plain buttons/checkbox in the same row.
  - **Mode-button gap (`NC_Tool_List.py`):** `MODE_BUTTON_GAP_PX = round(5 * 96.0 / 2.54)` inserted via `top_layout.addSpacing(...)` between `btn_about` and `btn_tool_mode`.
  - **Table cell padding (`NC_Tool_List.py`):** new `TABLE_CELL_PADDING_PX = 8` constant; `COL_WIDTH` is now derived from a renamed `_COL_WIDTH_BASE` dict plus `TABLE_CELL_PADDING_PX * 2` per column (so the padding doesn't shrink the visible text area); `_build_global_stylesheet` adds `QTableWidget::item { padding: 0 8px; }`.
  - **Search/machine-panel swap (`NC_Tool_List.py`):** the two `left_layout.addWidget/addLayout` calls for `machine_settings_panel` and `search_bar` were reordered (no other logic changed).
  - **Dark mode default (`NC_Tool_List.py`):** `_load_dark_mode`'s `QSettings.value('dark_mode', False)` default changed to `True`.
  - **About dialog auto-height (`NC_Tool_List.py`):** `viewer.setMaximumHeight(150)` removed; the box's scrollbars are explicitly turned off and its height is computed via `viewer.document().setTextWidth(480)` + `document().size().height()`. `dialog.resize(520, 600)` was replaced with `dialog.setFixedWidth(520)`, letting the dialog's height follow its layout's `sizeHint()`.
  - **Projection/cube-label font 0.8x (`nc_viewer_widget.py`):** toolbar `projection_font` 13pt -> 10pt; `ViewCubeWidget`'s face-label point-size ratio `9.0/26.0` -> `7.2/26.0` (border/outline `pen_width` untouched).
  - **Coordinate box bottom margin (`nc_viewer_widget.py`):** `coord_group`'s layout changed from a bare `QHBoxLayout` to an outer `QVBoxLayout` holding the original `coord_layout` row plus a trailing `addStretch()`; `setFixedHeight` 70 -> 92.
  - **Cube ring/translucency (`nc_viewer_widget.py`, `ViewCubeWidget`):** ring pen-width ratio 0.22 -> 0.36, tick ratio 0.14 -> 0.22; face `QColor` brushes gained an alpha channel driven by a new `face_alpha = 255 if self._ring_dragging else 128` (the existing `_ring_dragging` flag, previously only used for ring/tick color, now also gates cube opacity).
  - **Playback bar size (`nc_viewer_widget.py`, `PlaybackBarWidget`):** `speed_slider.setFixedHeight` 34 -> 68; `speed_value_label` now carries its own instance-level stylesheet (`font-size: 26px`) instead of inheriting the bar's shared `QLabel { font-size: 15px }` rule, so only that label grew; its fixed width grew 72 -> 122 to fit the larger "5000x" text.
  - **Alt+wheel sensitivity (`nc_viewer_widget.py`):** `OrthographicGLViewWidget` gained `self.alt_wheel_callback` (set by `NCViewerWidget` to a new `_on_alt_wheel_sensitivity` method); `wheelEvent` checks `Qt.AltModifier` first and, if the callback is set, delegates to it and returns before touching `distance`/`fov` — Ctrl+wheel's branch is unmodified. The callback nudges `sensitivity_slider`'s value by ±5 per notch, clamped to its existing 5–200 range; the slider's own `valueChanged` -> `_on_sensitivity_changed` still does the actual `navigation_sensitivity`/`QSettings` update, so no logic was duplicated.
  - **Origin arrows (`nc_viewer_widget.py`):** `_add_axis_lines` was rewritten to draw one `GLLinePlotItem` shaft per +X/+Y/+Z direction (length = `_AXIS_ARROW_BASE_LENGTH (500.0) * (cube_size_px / 160.0)`) plus 4 short chevron-wing segments per axis at the tip; all created items are tracked in `self._axis_items` and cleared by a new `_remove_axis_lines()` before each rebuild. `_on_view_cube_size_changed` now also calls `_add_axis_lines()` so dragging the 큐브 크기 slider live-resizes the arrows.
- Verification: 90 unit tests passed (87 pre-existing + 3 updated for the new intended behavior: `test_tool_list_table_cells_and_font_scaled_1_6x` now expects `COL_WIDTH` values plus `TABLE_CELL_PADDING_PX * 2`; `test_dark_mode_toggle_switches_theme_and_persists` and `test_viewer_dark_mode_button_click_notifies_app` now start from the new `'dark'` default and toggle to `'light'` instead of the old light-default/toggle-to-dark direction — the toggle/persistence mechanism itself is unchanged and still covered). Ran `pytest tests/test_nc_tool_list.py` once green (90/90) after the fixes (pytest was not previously installed for this Python interpreter and was added via `pip install --user pytest` to run the suite; no project dependency was added). Also ran the app directly (`python NC_Tool_List.py`) and separately launched the freshly built frozen exe: both `startup.log` entries showed a clean `Starting Sum Path v1.6.0 frozen=False/True` line with no traceback, and both processes stayed running (not a crash-exit) until explicitly stopped. Visual/behavioral confirmation of each of the 11 items beyond the automated tests was not done in an interactive session (no display attached to this run) — the app was only confirmed to start and stay up without errors; the user should spot-check the visual sizing/spacing values (font points, pixel gaps, ring thickness) against their own screen/DPI and report any that need further adjustment.
- Installer/package: Created `installer/NC_Tool_List_Setup_v1.6.0.exe` and `installer/NC_Tool_List_Portable_v1.6.0.zip` from a fresh PyInstaller onedir rebuild after deleting `build/` and `dist/` (`dist/NC_Tool_List/_internal/OpenGL` confirmed absent, no `freeglut`/`gle32`/`gle64` DLLs present, `upx=False` in the spec; `version_info.txt` and `NC_Tool_List.iss`'s `MyAppVersion` were also bumped to 1.6.0 so the built exe's version resource reads `1.6.0.0`/`S M.HWANG`). Portable ZIP matches the v1.5.0–v1.5.10 layout (`_internal` + `NC_Tool_List.exe` at the archive root, 311 entries).
- Installer SHA-256: 897AB63DDCC283546FAB16FC572BEDB91EAB1E3901047DDA0755E3785712DA03
- Portable ZIP SHA-256: 3D418F168365A1C3B5CCCD5926CDD60E002D8062526562268771C5CF583D91BE
- App SHA-256: 0B3750620B31B2D44F496422948FBC82B2D69C8284F7EED861B5FC6E5946FE6A
- Signature status: still unsigned.
- Out of scope (left untouched): actual code-signing; git commit/push for this release (explicitly deferred by the user's request — changes exist only in this worktree pending review); the exe filename/install directory/Start-Menu display name/file-association ProgId (still "NC Tool List"/"NC_Tool_List"); lathe (2-axis) coordinate mapping; G90/G91 incremental-mode support; the `ViewerFallbackWidget` fallback screen (intentionally light-only); the magnifier lens (still fixed 220px/3x); an actual 3D cone/mesh arrowhead for the origin marker (used a simple 4-line chevron instead, drawn with the same `GLLinePlotItem` primitive already used elsewhere in this file); exact real-world scaling of the origin arrow's length (it's tied to the cube-size slider's pixel value via an arbitrary constant, not to the loaded program's actual physical dimensions). **v1.5.10's installer/ZIP should be treated as superseded and not distributed** — the 11 UI refinements and origin-arrow change described above are not in it.

### 2026-09-05 (v1.5.10)

- Version: 1.5.10
- Release/build date: 2026-09-05
- Summary: Implements v1.5.9's deferred item 3 — a draggable ring around the 3D viewer's orientation cube (ViewCubeWidget), confirmed by the user (after an AskUserQuestion clarification) to be a ring that can be dragged for smooth camera rotation, as opposed to the cube's existing instant-snap-on-click faces.
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller, Inno Setup (unchanged — no dependency added or removed).
- Details:
  - **Drag ring (`nc_viewer_widget.py`, `ViewCubeWidget`):** a circular ring (with four small cross-shaped tick marks at 0°/90°/180°/270° for grip affordance) is now painted in the annulus between the cube's outer radius (`half`) and the widget's own bounding radius (`raw_half`), recomputed every `_paint()` call and stored as `_ring_inner_radius`/`_ring_outer_radius`. `mousePressEvent()` still checks cube face polygons first (unchanged snap-on-click behavior); a miss that lands within the ring band (`_ring_hit()`) now starts a drag (`_ring_dragging=True`) instead of falling through to a no-op. New `mouseMoveEvent()`/`mouseReleaseEvent()` overrides: while dragging, each mouse move calls `gl_view.orbit(-dx * sensitivity, dy * sensitivity)` — the same sign convention and `navigation_sensitivity` scaling pyqtgraph's own `GLViewWidget.mouseMoveEvent()` uses for a plain viewport drag, so the ring feels identical in direction/speed to dragging the 3D view itself — and manually emits `gl_view.camera_changed` (since `orbit()` mutates `opts` directly without going through `setCameraPosition()`, which is what normally fires that signal), so other camera-reactive overlays (the magnifier lens) keep working correctly during a ring drag. The ring is drawn slightly brighter/highlighted while actively being dragged. The widget's tooltip was updated from "드래그: 회전 | 면 클릭: 해당 뷰로 전환" to "고리 드래그: 부드럽게 회전 | 큐브 면 클릭: 해당 뷰로 즉시 전환" to describe the actual two distinct interactions.
- Verification: 91 unit tests passed (90 existing from v1.5.9 + 1 new: a synthetic press/move/release sequence on a point inside the ring band confirms `_ring_dragging` toggles correctly, `face_clicked` never fires during the drag, and `gl_view.opts['azimuth']`/`['elevation']` change by a bounded, non-snapping amount). Ran the full suite twice in a row (both 91/91 green) to rule out interaction with the earlier splitter-test flake fix. Also built and launched the actual frozen exe: `startup.log` showed a clean `Starting Sum Path v1.5.10 frozen=True` line with no traceback, and the process stayed running (not a crash-exit) for several seconds until explicitly stopped.
- Installer/package: Created `installer/NC_Tool_List_Setup_v1.5.10.exe` and `installer/NC_Tool_List_Portable_v1.5.10.zip` from a fresh PyInstaller onedir rebuild after deleting `build/` and `dist/` (`upx=False` in the spec, built exe's version resource reads `1.5.10.0`/`S M.HWANG`). Portable ZIP matches the v1.5.0–v1.5.9 layout (`_internal` + `NC_Tool_List.exe` at the archive root, 311 entries).
- Installer SHA-256: DDA60AC1FF2DB9C4B9F4AC8D28EB99F8B39C677B3F9F91ED227F6AA39B33F1DA
- Portable ZIP SHA-256: 885C94E4E7605F70B4807D3A340FB2B5CC517DAB8D1DCE12D0575640014D846A
- App SHA-256: 70BBC116817A72EC8B36BA9E5CAA09805CD540644883EF5855F2F7A0D0576B4B
- Signature status: still unsigned.
- Out of scope (left untouched): actual code-signing; the exe filename/install directory/Start-Menu display name/file-association ProgId (still "NC Tool List"/"NC_Tool_List"); lathe (2-axis) coordinate mapping; G90/G91 incremental-mode support; a settings UI for cube face labels/colors or ring size/color; the `ViewerFallbackWidget` fallback screen (intentionally light-only); the magnifier lens (still fixed 220px/3x); the ring doesn't currently support Ctrl-modified pan the way the main viewport drag does (out of scope — the ring is orbit-only, matching what was asked). **v1.5.9's installer/ZIP should be treated as superseded and not distributed** — the drag-ring described above is not in it.

### 2026-09-04 (v1.5.9)

- Version: 1.5.9
- Release/build date: 2026-09-04
- Summary: Six of seven items the user requested after confirming v1.5.8's install (numbered 1/2/3/5/6/6/7 in the request, with two items both labeled "6"); item 3 (a proposed ring/compass control around the ViewCube) is deliberately **not** implemented this round — it's a substantial new interactive widget and the request text supports multiple designs, so it needs a quick confirmation before being built rather than a guess. Everything else:
  1. The program-input buttons (지우기/예제/파일 열기/PG ADD/Tool List), previously split across two rows, are now on one row.
  2. The "NC 프로그램을 넣고 공구 리스트를 생성하세요" caption next to the title was removed.
  3. *(reserved — see above; not implemented this round)*
  4. In the 3D viewer's toolbar: extra spacing was added between the 감도 and 큐브 slider groups (they were crowding together at the enlarged v1.5.8 sizes); the whole 감도+큐브+다크모드 button group was shifted left by ~2cm (a fixed trailing spacer, rather than sitting flush against the panel's right edge); the dark/light-mode toggle button and its icon were enlarged.
  5. The top bar's About/툴리스트 산출 모드/Viewer 모드 buttons moved from the far right (past a stretch) to sit right next to the title, and their font+padding were enlarged 1.3x.
  6. In the tool-list panel, the control buttons (삭제/수정/＋ 행 추가/이름 경우의 수/머리글 포함/PDF 출력/표 복사) moved from the panel's right edge to sit left, right after the count label.
  7. The tool-list table's column widths and font were enlarged 1.6x.
  - (Also addressed via a separate mid-turn request in the same session): auto-playback max speed raised again, 2000x → 5000x.
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller, Inno Setup (unchanged — no dependency added or removed).
- Details:
  - **Program buttons merged to one row (`NC_Tool_List.py`):** `program_button_row1`/`program_button_row2` collapsed into a single `program_button_row` holding all five buttons in original left-to-right order, followed by one `addStretch()`.
  - **Caption removed (`NC_Tool_List.py`):** `self.top_caption` `QLabel` and its construction/`addWidget()` call deleted from the top bar; the now-unused `_style_header_caption()` helper and its call in `_apply_widget_themes()` were removed too (the `header_caption` theme tokens are left in `THEMES` as harmless unused entries).
  - **Top bar left-aligned + 1.3x (`NC_Tool_List.py`):** `top_layout.addStretch()` moved from before the About/mode buttons to after them; all three now share a new `top_bar_button_font = QFont('맑은 고딕', 12, QFont.Bold)` (was 9pt); `_style_mode_buttons()`'s inline padding raised `5px 9px` → `7px 12px` (same 1.3x ratio).
  - **Tool-panel controls left-aligned (`NC_Tool_List.py`):** in `_build_tool_panel()`'s `rbar`, `addStretch()` moved from right after the count label to after the last button (표 복사), so 삭제/수정/추가/이름경우의수/머리글/PDF/복사 now sit packed on the left.
  - **감도/큐브 spacing + 2cm left shift + dark-icon enlarge (`nc_viewer_widget.py`):** `view_bar.addSpacing(18)` inserted both between the 감도 value label and the 큐브 label, and between the 큐브 value label and the dark-mode button; a trailing `view_bar.addSpacing(round(2 * PX_PER_CM))` (reusing the existing `PX_PER_CM` constant) added after the dark-mode button so the whole 감도~큐브~다크모드 group sits ~2cm in from the panel's right edge instead of flush against it. `dark_mode_button` grew 26px → 36px, its icon 18px → 26px (`sun_icon`/`moon_icon` called with `size=26` so the source pixmap doesn't get blurrily upscaled).
  - **Tool-list table 1.6x (`NC_Tool_List.py`):** `COL_WIDTH` values all multiplied by 1.6 (e.g. `NO` 45→72, `HOLDER` 120→192); `self.table.setFont(QFont('맑은 고딕', 14))` and `self.table.horizontalHeader().setFont(QFont('맑은 고딕', 14, QFont.Bold))` added (row height grows automatically with Qt's font-driven default section size — no explicit row-height override needed).
  - **5000x speed cap:** both `MAX_PLAYBACK_SPEED` constants (in `NC_Tool_List.py` and `nc_viewer_widget.py`) bumped 2000 → 5000, matching the v1.5.7/v1.5.8 pattern.
  - **Test-suite flake fixed (`tests/test_nc_tool_list.py`):** `test_main_splitter_keeps_program_panel_minimum_width` intermittently failed depending on test execution order — `App.__init__`'s `QTimer.singleShot(0, self.showMaximized)` (queued whenever `restore_layout_settings()` finds no saved geometry, which is every test using a fresh settings dir) is not reliably cancelled by `deleteLater()`, and firing during a *different* test's `processEvents()` call maximizes that window onto the `QT_QPA_PLATFORM=offscreen` test platform's small fixed 800x600 virtual screen — smaller than the splitter's combined minimum widths, so `QSplitter` can't honor `PROGRAM_PANE_MIN_WIDTH` (430px) and falls back to an even split (396/396). Root-caused by direct reproduction (bisecting the exact 89-test alphabetical order down to a 2-test pair, then confirming the mechanism with `isMaximized()`/`availableGeometry()` prints). Fixed at the test level (the shipped app's behavior is unchanged) by flushing pending events and explicitly restoring the window to `showNormal()` + its intended `resize()` before asserting.
- Verification: 89 unit tests passed (85 existing from v1.5.8, 1 updated for the merged single-row buttons, + 4 new: caption removed / top-bar buttons ordered left of the trailing stretch; tool-panel control buttons packed left with only a trailing stretch; table column widths match the new `COL_WIDTH` 1.6x values and the table font is 14pt; the dark-mode button and its icon report the enlarged sizes). Ran the full suite twice in a row to confirm the splitter-test fix holds (both 89/89 green, no flake). Also built and launched the actual frozen exe: `startup.log` showed a clean `Starting Sum Path v1.5.9 frozen=True` line with no traceback, and the process stayed running (not a crash-exit) for several seconds until explicitly stopped.
- Installer/package: Created `installer/NC_Tool_List_Setup_v1.5.9.exe` and `installer/NC_Tool_List_Portable_v1.5.9.zip` from a fresh PyInstaller onedir rebuild after deleting `build/` and `dist/` (`upx=False` in the spec, built exe's version resource reads `1.5.9.0`/`S M.HWANG`). Portable ZIP matches the v1.5.0–v1.5.8 layout (`_internal` + `NC_Tool_List.exe` at the archive root, 311 entries).
- Installer SHA-256: 5558C35EB34F0A2C6B0360BD455B2436A1F17FFC26869A63F98BD92A1844843A
- Portable ZIP SHA-256: 6027AEC9D64ADA14126A3242374FE2E4EF48E1B046E71A93AD0C8B7B6D7188BB
- App SHA-256: 67EBC77AB3292229E09047B67ADE152909CCBBD2F7EEC4BFCE8B3E4155E1F1EB
- Signature status: still unsigned.
- Out of scope (left untouched this round, pending confirmation): **item 3 — a ring/compass-shaped control wrapped around the 3D-viewer's orientation cube, so that dragging/clicking the ring (not the cube itself) sets the camera direction without the abrupt "click near the cube and the render angle jumps" behavior the user described.** Also left untouched: actual code-signing; the exe filename/install directory/Start-Menu display name/file-association ProgId (still "NC Tool List"/"NC_Tool_List"); lathe (2-axis) coordinate mapping; G90/G91 incremental-mode support; a settings UI for cube face labels/colors; the `ViewerFallbackWidget` fallback screen (intentionally light-only); the magnifier lens (still fixed 220px/3x). **v1.5.8's installer/ZIP should be treated as superseded and not distributed** — the single-row program buttons, removed caption, left-aligned top-bar/tool-panel buttons with enlarged top-bar font, spaced-out and left-shifted 감도/큐브/다크모드 group with a bigger dark-mode icon, 1.6x tool-list table, and 5000x speed cap described above are not in it.

### 2026-09-04 (v1.5.8)

- Version: 1.5.8
- Release/build date: 2026-09-04
- Summary: Six follow-up requests on top of v1.5.7:
  1. The "투영"/"좌표" font+icon sizes from v1.5.7 (18pt/30px) felt too large — scaled down to 0.7x (13pt/21px); the "좌표" group's fixed height was reduced 100→70px to match.
  2. The "감도"/"큐브" labels and their slider bars, previously at the unset default font and 110px/90px widths, were scaled up 1.5x (14pt font; 165px/135px slider widths; value-label widths 38→57px).
  3. The app's main title (window title bar, in-app header label, About dialog heading, startup-log line) changed from "NC 공구 리스트 생성기" to "Sum Path" (`APP_NAME` constant) — the app's purpose text, exe filename, install folder, and file-association ProgId are unchanged (out of scope, see below).
  4. In the program-input row, "프로그램 추가" was renamed to "PG ADD" and "공구 리스트 생성" was renamed to "Tool List" ("지우기"/"예제"/"파일 열기" were left as-is — only these two were requested).
  5. Auto-playback max speed raised again, 2000x → 5000x.
  6. A new "Reset" button was added to the filter bar, immediately before the "PG 매칭" checkbox — it moves the program cursor straight to the top of the program (line 0), reusing the existing `jump_to_process_line(0)`.
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller, Inno Setup (unchanged — no dependency added or removed).
- Details:
  - **투영/좌표 0.7x (`nc_viewer_widget.py`):** `projection_font`/`coord_font` changed from `QFont('맑은 고딕', 18)` to `QFont('맑은 고딕', 13)`; ISO/XY/XZ/YZ icon size 30→21px; `coord_group.setFixedHeight()` 100→70.
  - **감도/큐브 1.5x (`nc_viewer_widget.py`):** new `sensitivity_cube_font = QFont('맑은 고딕', 14)` applied to the "감도"/"큐브" `QLabel`s and their value labels (previously unset/inherited default font, ~9pt); `sensitivity_slider`/`view_cube_size_slider` fixed widths 110→165 / 90→135; `sensitivity_value_label`/`view_cube_size_label` fixed widths 38→57.
  - **App rename (`NC_Tool_List.py`):** `APP_NAME = 'NC 공구 리스트 생성기'` → `'Sum Path'`. This alone drives the window title (`setWindowTitle`), the in-app header `QLabel`, the About dialog's title `QLabel`, and `write_startup_log`'s first line, since all four format off the same constant. Left untouched: `APP_PURPOSE` description text, the PyInstaller/Inno Setup exe filename (`NC_Tool_List.exe`), the install directory (`C:\NC_Tool_List`, the documented TSERP-style path), `version_info.txt`'s `FileDescription`/`ProductName`, and `NC_Tool_List.iss`'s `MyAppName`/Start-Menu/shortcut strings — none of these were named as "메인제목" and changing them would ripple into existing shortcuts/registry entries/plant deployment conventions that weren't part of this request.
  - **Button renames (`NC_Tool_List.py`):** the `'프로그램 추가'`/`'공구 리스트 생성'` string literals passed to `_add_button()` changed to `'PG ADD'`/`'Tool List'`; `self.run_button` still refers to the same button (its handler/`open_add_program_files` wiring unchanged).
  - **2000x → 5000x (`NC_Tool_List.py` + `nc_viewer_widget.py`):** both `MAX_PLAYBACK_SPEED` constants bumped to 5000 (kept in sync, as before). No label-width change needed — `"5000x"` is the same character count as `"2000x"`.
  - **Reset button (`NC_Tool_List.py`):** `self.reset_program_button = self._add_button(filter_bar, 'Reset', lambda: self.jump_to_process_line(0), kfont)` added to `filter_bar` right before `self.pg_match_check` is constructed, so it renders immediately to its left.
- Verification: 85 unit tests passed (84 existing from v1.5.7, with 2 updated for the renamed buttons/5000x cap and one v1.5.7 magnifier-gated-click test's target point moved off a segment-junction vertex to fix a corner-tie flake the tighter 4px pick radius exposed, + 1 new: a real button click moves the program cursor to line 0 from elsewhere, and the Reset button is confirmed to render before the PG-매칭 checkbox in the filter bar). Also built and launched the actual frozen exe: `startup.log` showed a clean `Starting Sum Path v1.5.8 frozen=True` line with no traceback, and the process stayed running (not a crash-exit) for several seconds until explicitly stopped.
- Installer/package: Created `installer/NC_Tool_List_Setup_v1.5.8.exe` and `installer/NC_Tool_List_Portable_v1.5.8.zip` from a fresh PyInstaller onedir rebuild after deleting `build/` and `dist/` (`upx=False` in the spec, built exe's version resource reads `1.5.8.0`/`S M.HWANG`). Portable ZIP matches the v1.5.0–v1.5.7 layout (`_internal` + `NC_Tool_List.exe` at the archive root, 311 entries).
- Installer SHA-256: 75451E23C75DD46A381858A8A593E43F70F58282A8C53754A88340EAD6F523D0
- Portable ZIP SHA-256: 228F0470F61CDB89605E997E10BA7178E8973D6098744FE2F6116C524CEEAC68
- App SHA-256: D55739C55E07BBEE9A9723962892A45D38DCC3FD7053380EBFB61FC6A89C4675
- Signature status: still unsigned.
- Out of scope (left untouched): actual code-signing; running the installer elevated on this dev machine; the exe filename/install directory/Start-Menu display name/file-association ProgId (all still say "NC Tool List"/"NC_Tool_List" — only the in-app "메인제목" was renamed, see above); lathe (2-axis) coordinate mapping; G90/G91 incremental-mode support for ordinary moves; a settings UI for cube face labels/colors; the `ViewerFallbackWidget` (no-viewer fallback screen) is intentionally left light-only; the magnifier lens is still a fixed 220px/3x; 다크모드 button size was left as-is (not requested this round). **v1.5.7's installer/ZIP should be treated as superseded and not distributed** — the resized 투영/좌표/감도/큐브 UI, "Sum Path" rename, PG ADD/Tool List button labels, 5000x speed cap, and the Reset button described above are not in it.

### 2026-09-04 (v1.5.7)

- Version: 1.5.7
- Release/build date: 2026-09-04
- Summary: Three requested fixes/changes to the v1.5.6 viewer, all follow-up corrections to that release's dark-mode/line-picking/magnifier work:
  1. The 3D canvas (and the magnifier lens, which is just a screenshot of it) now stays on a dark background at all times, regardless of the app's light/dark theme — in light mode the previously-white canvas made the (mostly bright-colored) path lines hard to see.
  2. Line picking is now gated behind the magnifier: a plain left-click no longer jumps the program cursor to a nearby path line (only orbits the camera as before); picking only fires while the magnifier is open, and the magnifier itself now opens centered on the exact point that was right-clicked (previously it appeared at the last tracked mouse position instead). The picking cache was also rescoped: in PG-matching mode only the *progressed* segment of the *current cursor's* tool/process is eligible to be picked — previously the cache still held the entire selected-tools' path data regardless of PG-matching or cursor position, so clicking could jump to a different process's line or to a not-yet-reached part of the current one.
  3. The "투영" (projection) row's label/ISO-XY-XZ-YZ buttons and the "좌표" (coordinate) group's label/axis values got their font size and icon size doubled for legibility (both were using the small default/unset font).
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller, Inno Setup (unchanged — no dependency added or removed).
- Details:
  - **Dark canvas always-on (`nc_viewer_widget.py`):** `NCViewerWidget._VIEWER_BG_LIGHT`/`_VIEWER_BG_DARK` collapsed into a single `_VIEWER_BG` constant, used both at initial `gl_view.setBackgroundColor()` and never touched again by `set_dark_mode()` (which now only refreshes the sun/moon toggle-button icon). The dead `viewer_bg` entries in `NC_Tool_List.py`'s `THEMES['light']`/`THEMES['dark']` dicts were removed since nothing reads them anymore.
  - **Click-to-pick gated behind the magnifier (`nc_viewer_widget.py`):** `NCViewerWidget._on_gl_left_clicked()` now returns immediately unless `self._magnifier_active` is true, so `pick_source_line()`/`line_activated` only fire while the lens is open.
  - **Magnifier opens at the click point:** `OrthographicGLViewWidget.right_clicked` now carries `(float, float)` local coordinates (previously a bare signal), set from the press event's position; `NCViewerWidget._on_gl_right_clicked(x, y)` (renamed from `_toggle_magnifier`) calls `magnifier.move_center_to(x, y)` before showing it. Added a small red crosshair at the lens's exact center (`MagnifierLensWidget.paintEvent`) marking where a click actually lands, since `WA_TransparentForMouseEvents` means the lens is purely visual. `_PICK_RADIUS_PX` tightened 12→4px since picking is now always aimed through the 3x lens.
  - **Pick cache scoped to what's actually drawn (`nc_viewer_widget.py`):** `_build_pick_cache()` now branches on `pg_match_mode` — off, it behaves as before (all selected tools' full static paths); in PG-matching mode it collects segments from only `line_to_tool_map[current_cursor_line]`'s path, cut off at `current_cursor_line` via the same `line_limit`-break logic `_render_segments()` already uses for the drawn trace (factored into the shared `_collect_pick_segments()` helper), and returns nothing if that tool isn't itself selected. The cache key (`_pick_cache_scope_key()`) now also includes the PG-matching flag and, while in that mode, the current cursor line, so it invalidates itself as the trace grows/shrinks or the tool filter changes.
  - **Projection/coordinate font & icon size doubled (`nc_viewer_widget.py`):** the "투영" `QLabel` and ISO/XY/XZ/YZ `QPushButton`s now get an explicit `QFont('맑은 고딕', 18)` (icon size 15→30px); the "좌표" `QGroupBox` and its axis-letter/value `QLabel`s get the same 18pt font (title bolded), with the group's fixed height raised 54→100px so the larger text fits. The 감도/큐브/다크모드 controls in the same row were left untouched (out of the requested scope).
- Verification: 84 unit tests passed (80 existing from v1.5.6 unchanged + 4 new: a real `QTest` right-click centers the magnifier lens on the click position; a real `QTest` left-click does not activate a line while the magnifier is closed but does once it's opened by right-click; in PG-matching mode, `pick_source_line()` finds the progressed segment of the cursor's tool but returns `None` for both the not-yet-progressed rest of that same tool and for the other (unreached) tool/process; the viewer's `gl_view.opts['bgcolor']` stays the same dark value across `set_dark_mode(True)`/`set_dark_mode(False)`). Also built and launched the actual frozen exe: `startup.log` showed a clean `Starting NC 공구 리스트 생성기 v1.5.7 frozen=True` line with no traceback, and the process stayed running (not a crash-exit) for 10+ seconds until explicitly stopped.
- Installer/package: Created `installer/NC_Tool_List_Setup_v1.5.7.exe` and `installer/NC_Tool_List_Portable_v1.5.7.zip` from a fresh PyInstaller onedir rebuild after deleting `build/` and `dist/` (`upx=False` in the spec, built exe's version resource reads `1.5.7.0`/`S M.HWANG`). Portable ZIP matches the v1.5.0–v1.5.6 layout (`_internal` + `NC_Tool_List.exe` at the archive root, 311 entries).
- Installer SHA-256: D248D5F8B2AE6044B2A0033DE1B939CDA354E658F7C5A8B4C980CC586B500FC3
- Portable ZIP SHA-256: 0FA808F83A250DF364418F4743577147D4E409AD2B818E420F9141D9B29D2EED
- App SHA-256: D1984AC41D22C8F77604FA45074163554DCE69585184A0E62A3B43ED98E7FB2B
- Signature status: still unsigned.
- Out of scope (left untouched): actual code-signing; running the installer elevated on this dev machine (the `[Registry]` association behavior is unchanged since v1.5.0); lathe (2-axis) coordinate mapping; G90/G91 incremental-mode support for ordinary moves; a settings UI for cube face labels/colors; the `ViewerFallbackWidget` (no-viewer fallback screen) is intentionally left light-only; the magnifier lens is still a fixed 220px/3x (no size/zoom control); dark-mode icon colors on the ISO/XY/XZ/YZ projection buttons are fixed rather than re-drawn per theme; 감도/큐브/다크모드 button sizes were left as-is (not requested). **v1.5.6's installer/ZIP should be treated as superseded and not distributed** — the always-dark canvas, magnifier-gated picking with correct centering/scoping, and the larger 투영/좌표 fonts described above are not in it.

### 2026-09-04 (v1.5.6)

- Version: 1.5.6
- Release/build date: 2026-09-04
- Summary: Seven requested changes across the program panel and 3D viewer:
  1. "텍스트 정지" now has its own dedicated input field next to the checkbox, instead of sharing the "문자 검색" box — searching no longer changes what the auto-playback stops on.
  2. The "장비 타입 및 스펙 설정" collapsible header (added in v1.5.5) is now a filled color block (accent-colored, white text) instead of transparent text, so it's easy to spot.
  3. Auto-playback max speed raised from 500x to 2000x.
  4. The 3D viewer's grid plane was removed (it obscured long programs), and the orthographic projection's near/far clipping — previously tied only to camera distance, so it shrank when zooming in and cut off long paths mid-screen — is now sized from the actual rendered path extent, so nothing gets clipped regardless of zoom.
  5. Clicking a drawn path segment jumps the program editor's cursor to that line (reusing the same jump used by process-filter clicks); right-click toggles a magnifier lens near the cursor for precise aiming before clicking; Escape closes it.
  6. App-wide dark mode, toggled by a sun/moon icon button next to the view-cube size slider; the choice persists and applies on next launch.
  7. Playback-bar and viewer-bar buttons got hand-drawn (QPainter) icons in place of unicode glyphs (◀◀/▶/❚❚ etc.) for legibility, plus small axis/plane glyphs on the ISO/XY/XZ/YZ projection buttons.
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller, Inno Setup (unchanged — no dependency added or removed).
- Details:
  - **Dedicated text-stop input (`NC_Tool_List.py`):** new `self.stop_text_input` (`QLineEdit`, placeholder "정지 문자") next to the `텍스트 정지` checkbox, enabled only while that checkbox is checked. `_playback_tick()` now reads `self.stop_text_input.text()` instead of `self.search_text.text()`. Persisted under a new `stop_text_value` `QSettings` key via `_load_playback_stop_options`/`_save_playback_stop_options` (same pattern as the `stop_at_*` keys from v1.5.5).
  - **Machine panel header as a color block:** `set_machine_panel_expanded()` now sets `self.machine_panel_toggle`'s stylesheet to a filled `accent`/`accent_hover` background with white text and rounded corners (previously transparent-background text), refreshed on every expand/collapse and on theme change.
  - **500x → 2000x speed cap:** `MAX_PLAYBACK_SPEED` bumped in both `NC_Tool_List.py` and `nc_viewer_widget.py`; `PlaybackBarWidget`'s speed-label width grew 64px → 72px so "2000x" doesn't clip.
  - **Grid removal + clipping fix (`nc_viewer_widget.py`):** the `gl.GLGridItem()` creation/add was deleted from `NCViewerWidget._build_ui()` (axis lines remain for orientation). `OrthographicGLViewWidget.projectionMatrix()`'s depth range was `near = distance*0.001` / `far = distance*1000` — both shrink together as the camera zooms in (small `distance`), so a long path whose depth extent along the view axis exceeded the shrunk `far` got clipped mid-screen. Fixed by adding `OrthographicGLViewWidget.scene_radius` (updated by `NCViewerWidget._compute_scene_radius()`, called from `_build_path_items()`/reset in `clear()`, as the farthest rendered point's distance from the origin) and using `depth = max(distance, scene_radius) * 20 + 1000` with `transform.ortho(left, right, bottom, top, -depth, depth)` — a depth range that never shrinks below the actual scene size regardless of zoom.
  - **Line picking (`nc_viewer_widget.py`):** `OrthographicGLViewWidget` gained `left_clicked`/`right_clicked`/`mouse_moved` signals and press/move/release overrides that distinguish a genuine click (≤4px movement) from an orbit-drag, so left-drag camera rotation is never misread as a line click. `NCViewerWidget.pick_source_line(view_x, view_y, radius_px=12)` projects cached world-space path segments (built once per render+filter-selection in `_build_pick_cache()`, keyed off `last_render_signature` + selected tools, reusing each node's existing `pt`/`src_line`) through the current `projectionMatrix() * viewMatrix()` with NumPy, and returns the nearest segment's destination `src_line` within `radius_px` screen pixels (or `None`). A hit emits `line_activated(int)` (App connects it to the existing `jump_to_process_line`, same as `process_activated`) and briefly shows a dedicated flash sphere (`_pick_flash_sphere`, separate from the PG-matching `cursor_sphere` so the two don't fight over visibility) at the picked point for 700ms.
  - **Magnifier lens (`nc_viewer_widget.py`, new `MagnifierLensWidget`):** a circular overlay (220px, 3x zoom) parented to `gl_view` like the view cube/playback bar, toggled by right-click and closed by right-click again or Escape (`QShortcut` with `Qt.ApplicationShortcut` context so it works regardless of focus). It sets `Qt.WA_TransparentForMouseEvents` so it never intercepts clicks — real picking always happens against `gl_view`'s own raw (unmagnified) coordinates; the lens is purely a visual aiming aid, painted from a `gl_view.grabFramebuffer()` snapshot re-captured whenever the camera moves (hidden mid-move to avoid showing a stale frame).
  - **Dark mode (`NC_Tool_List.py` + `nc_viewer_widget.py`):** new `THEMES` dict (`light`/`dark`) with semantic color tokens. `App.apply_theme(name)` sets a `QApplication`-wide stylesheet (`_build_global_stylesheet`, covering `QPlainTextEdit`/`QLineEdit`/`QPushButton`/`QComboBox`/`QTableWidget`/`QHeaderView`/`QListWidget`/etc. — instance-level `setStyleSheet()` calls still win for the properties they set) and re-applies the ~19 previously-hardcoded inline styles (top bar, buttons, status labels, the tool-filter list, the machine-panel header/border) via small `_style_*` helper methods shared between initial construction and theme refresh. Persisted under `dark_mode` in `App.layout_settings` (the single source of truth — the viewer widget doesn't store its own copy). The toggle button itself (`NCViewerWidget.dark_mode_button`, next to `view_cube_size_label`) emits `dark_mode_toggled(bool)`; `App.toggle_dark_mode()` calls `apply_theme()`, which calls back into `viewer.set_dark_mode()` to swap `gl_view`'s background color and refresh the button's icon. `ViewerFallbackWidget.set_dark_mode()` is a no-op stub (matching its other stubs) since the fallback screen never renders 3D.
  - **Hand-drawn icons (`nc_viewer_widget.py`, new `_make_icon` + `moon_icon`/`sun_icon`/`play_icon`/`pause_icon`/`rewind_icon`/`skip_icon`/`plane_icon`/`iso_icon`):** each renders into a transparent `QPixmap` via `QPainter` and returns a `QIcon` — no image assets added to the PyInstaller build, and icons stay crisp at any DPI/theme unlike the font-dependent unicode glyphs they replace. Playback-bar buttons (previously `◀툴`/`◀◀`/`▶`/`❚❚`/`툴▶`) now show icon-only with tooltips; `set_playing()` swaps the play/pause icon. Projection buttons (ISO/XY/XZ/YZ) keep their text and gain a small prepended glyph (a 3-axis gizmo for ISO, two axis-colored perpendicular strokes for the plane buttons).
- Verification: 80 unit tests passed (68 existing pre-v1.5.6, with 2 updated for the new stop-text-input/2000x-speed changes, + 12 new: text-stop input isolation from "문자 검색" during actual playback and via settings round-trip; the machine-panel header's filled-block stylesheet; dark-mode toggle switching `App.theme_name`/persisting/restoring on a fresh `App`, and the viewer button's click reaching `App` through `dark_mode_toggled`; playback-bar buttons carry non-null icons; `viewer.grid` no longer exists; the projection matrix's depth range provably grows with `scene_radius` even at a small camera distance; `scene_radius` is computed from a loaded path and reset by `clear()`; `pick_source_line()` round-trips a known 3D point through the real projection/view matrices back to its source line and returns `None` outside the pick radius; a real `QTest` click activates a line while a real drag does not; the magnifier opens on right-click and closes on the `Escape` shortcut). Also built and launched the actual frozen exe: `startup.log` showed a clean `Starting NC 공구 리스트 생성기 v1.5.6 frozen=True` line with no traceback, and the process stayed running (not a crash-exit) until explicitly stopped.
- Installer/package: Created `installer/NC_Tool_List_Setup_v1.5.6.exe` and `installer/NC_Tool_List_Portable_v1.5.6.zip` from a fresh PyInstaller onedir rebuild after deleting `build/` and `dist/` (`dist/NC_Tool_List/_internal/OpenGL` confirmed absent, no `freeglut`/`gle32`/`gle64` DLLs present, `upx=False` in the spec, built exe's version resource reads `1.5.6.0`/`S M.HWANG`). Portable ZIP matches the v1.5.0–v1.5.5 layout (`_internal` + `NC_Tool_List.exe` at the archive root, 311 entries).
- Installer SHA-256: 98C3866CEF04C3A5263F17490D1A8400486E7454EE55572FDCF2C990BDA6B30A
- Portable ZIP SHA-256: 70BF0BBFD3C78F2C6F91681F76FA75C8933ADE7F80CC461B70A349648415FAB0
- App SHA-256: E2DF8825BD2056C2259244291016AC4405C3C64BB8836C702A41CCE20B1DD401
- Signature status: still unsigned.
- Out of scope (left untouched): actual code-signing; running the installer elevated on this dev machine (the `[Registry]` association behavior is unchanged since v1.5.0); lathe (2-axis) coordinate mapping; G90/G91 incremental-mode support for ordinary moves; a settings UI for cube face labels/colors; the `ViewerFallbackWidget` (no-viewer fallback screen) is intentionally left light-only — it's a rare error screen, not the normal themed UI; the magnifier lens is a fixed 220px/3x (no size/zoom control); dark-mode icon colors on the ISO/XY/XZ/YZ projection buttons are fixed rather than re-drawn per theme. **v1.5.5's installer/ZIP should be treated as superseded and not distributed** — the dedicated text-stop input, color-block header, 2000x speed, grid removal/clipping fix, line picking/magnifier, dark mode, and icon changes described above are not in it.

### 2026-09-04 (v1.5.5)

- Version: 1.5.5
- Release/build date: 2026-09-04
- Summary: Three requested UI changes to the program-input/viewer panel:
  1. The "장비 타입 및 스펙 설정" (machine type/spec settings) panel is now collapsible — a clickable header (▶/▼ + title) shows/hides the type combo, spec form, and save button, so the program input pane can be wider when the panel isn't in use. Collapsed by default; auto-collapses after "현재 장비 스펙 기록/저장" is clicked and whenever the program input editor gains keyboard focus. Expand/collapse state persists via `QSettings`.
  2. The now-redundant top-bar "장비 설정" button and its separate dialog (duplicating the same settings panel) were removed — the collapsible panel is the only entry point.
  3. A new row was added directly above "공정별 경로 필터 선택": three checkboxes — 텍스트 정지 / 정지 / 옵션정지 (label text only, no parenthetical codes; the M0/M00 and M1/M01 detail is in each checkbox's tooltip) — that independently control what the PG-matching auto-playback stops on. 텍스트 정지 reuses the existing "문자 검색" input as its match string (case-insensitive substring). Defaults: 정지 and 옵션정지 checked, 텍스트 정지 unchecked (matches pre-v1.5.5 behavior). Checkbox state persists via `QSettings`.
  4. Auto-playback max speed raised from 200x to 500x (`MAX_PLAYBACK_SPEED` constant in both `NC_Tool_List.py` and `nc_viewer_widget.py`); the speed slider range and its value-label width were updated to match.
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller, Inno Setup (unchanged — no dependency added or removed).
- Details:
  - **Collapsible machine settings panel (`NC_Tool_List.py`, `_build_machine_settings_panel`):** the previous static title `QLabel` was replaced with a checkable, flat `QPushButton` header (`self.machine_panel_toggle`) whose text toggles between `▶ 장비 타입 및 스펙 설정` / `▼ 장비 타입 및 스펙 설정`. The combo/spec-form/save-button now live in a `self.machine_settings_body` container whose visibility follows the header's checked state via `set_machine_panel_expanded()`. The status label (`machine_settings_status`) stays in the panel's outer layout (not inside the collapsible body) so the "저장되었습니다" message remains visible even after the panel auto-collapses. Expanded/collapsed state is read/written under the `machine_panel_expanded` `QSettings` key (`_load_machine_panel_expanded`), defaulting to collapsed. Auto-collapse triggers: end of `save_visible_machine_settings()`, and a new `ProgramTextEdit.focusGained` signal (emitted from an added `focusInEvent` override) wired to `self.src.focusGained.connect(lambda: self.set_machine_panel_expanded(False))`.
  - **Removed duplicate entry point:** the top-bar `장비 설정` `QPushButton` (and its `_style_mode_buttons` styling line) and the `open_machine_settings()` method (a separate `QDialog` with its own combo/form/save, functionally identical to the panel) were deleted in full; `QDialog`/`QFormLayout`/`QComboBox`/`QLineEdit` imports remain in use elsewhere (About dialog, row editor, type-list editor) so no import changes were needed.
  - **Stop-option row and playback logic (`NC_Tool_List.py`):** `PROGRAM_STOP_RE` was split into `M00_STOP_RE` (`M0?0(?!\d)`) and `M01_STOP_RE` (`M0?1(?!\d)`); new pure functions `line_has_m00_stop`/`line_has_m01_stop` back a reworked `line_has_program_stop` (kept as their OR, so its existing test/behavior are unchanged) plus a new `line_stops_playback(line, needle, stop_text, stop_m00, stop_m01)` that combines all three conditions (returns `False` for all three unchecked, rather than falling back to any default). `_playback_tick()` now calls `line_stops_playback()` with the three checkbox states and the current `search_text` value instead of the old hardcoded `line_has_program_stop()` call. New checkboxes `stop_text_check`/`stop_m00_check`/`stop_m01_check` sit in a new row inserted above the existing filter-header row inside `filter_layout`; their checked state is persisted via `_load_playback_stop_options()`/`_save_playback_stop_options()` under `stop_at_text`/`stop_at_m00`/`stop_at_m01` `QSettings` keys.
  - **500x speed cap:** new `MAX_PLAYBACK_SPEED = 500` module constant added to both `NC_Tool_List.py` (used by `_load_playback_speed`/`set_playback_speed`, replacing the hardcoded `200` clamp) and `nc_viewer_widget.py` (used by `PlaybackBarWidget`'s `speed_slider.setRange(1, MAX_PLAYBACK_SPEED)`, replacing `setRange(1, 200)`); the slider's value label width grew from 56px to 64px so "500x" doesn't clip. The two constants are independent (the viewer module is optionally imported and must not depend on the main module) but kept numerically in sync intentionally.
- Verification: 68 unit tests passed (60 existing pre-v1.5.5 + 8 new: `line_stops_playback()` behavior for each option independently including the all-off and empty-search-text cases; `_playback_tick()` skips past M01 when 옵션정지 is unchecked and runs to end of document instead; `_playback_tick()` stops on a 텍스트 정지 match when only that option is checked; the collapsible panel's default-collapsed state, expand/collapse toggling, auto-collapse after save, and auto-collapse when the program editor gains real keyboard focus (via `window.show()` + `QTest`-style `setFocus()`/`processEvents()`, matching the existing focus-test pattern); the speed slider's 1–500 range and `set_playback_speed()` clamping 1000→500 and 0→1). Also built and launched the actual frozen exe twice: `startup.log` showed a clean `Starting NC 공구 리스트 생성기 v1.5.5 frozen=True` line both times with no traceback, and the process stayed running (not a crash-exit) until explicitly stopped.
- Installer/package: Created `installer/NC_Tool_List_Setup_v1.5.5.exe` and `installer/NC_Tool_List_Portable_v1.5.5.zip` from a fresh PyInstaller onedir rebuild after deleting `build/` and `dist/` (`dist/NC_Tool_List/_internal/OpenGL` confirmed absent, no `freeglut`/`gle32`/`gle64` DLLs present, `upx=False` in the spec, built exe's version resource reads `1.5.5.0`/`S M.HWANG`). Portable ZIP matches the v1.5.0–v1.5.4 layout (`_internal` + `NC_Tool_List.exe` at the archive root, 311 entries).
- Installer SHA-256: C48C7C2EB3E84C772EBAB7DE804FD4D1F200D697428BC8BF167D6CE1C61EB1DB
- Portable ZIP SHA-256: 9AA4F4EA38D020310D581A42597C6BE925DAAEAE4FBA6B1A154D71254E1BF8B0
- App SHA-256: CC059AF33DF7FF78CA5FF4E2AD312691B7310FEE65FCF7D3DB75A91388B900EB
- Signature status: still unsigned.
- Out of scope (left untouched): actual code-signing; running the installer elevated on this dev machine (the `[Registry]` association behavior is unchanged since v1.5.0); lathe (2-axis) coordinate mapping; G90/G91 incremental-mode support for ordinary moves; a settings UI for cube face labels/colors. **v1.5.4's installer/ZIP should be treated as superseded and not distributed** — the collapsible machine-settings panel, stop-option row, and 500x speed cap described above are not in it.

### 2026-09-04 (v1.5.4)

- Version: 1.5.4
- Release/build date: 2026-09-04
- Summary: Three requested additions to the "PG 매칭" (PG matching) mode, plus one focus-theft fix:
  1. Auto-playback: a control bar (prev-tool / rewind / pause / play / next-tool, plus a 1x–200x speed slider) that steps the program cursor automatically instead of requiring arrow-key presses. 1x = 1 line/second. Auto-pauses on M00/M01 (must press play again to continue), auto-pauses at end of document, and on leaving PG matching mode or viewer mode. Only enabled while PG matching is checked.
  2. The view cube (added in v1.5.2) doubled from 80px to 160px by default, with a 60–240px slider (next to the existing sensitivity slider) to resize and persist it via `QSettings`.
  3. Clicking inside the 3D viewer no longer breaks arrow-key program stepping.
  4. Follow-up sizing pass (same day, user watched the live-built exe and asked for adjustments): playback bar enlarged to ~2.75x overall height with buttons at exactly 2.5x size, and both the playback bar and view cube repositioned to float ~2cm from the viewer's edges (bottom-center for the bar, top-right for the cube) instead of the initial fixed 10–16px margins.
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller, Inno Setup (unchanged — no dependency added or removed).
- Details:
  - **Auto-playback engine (`NC_Tool_List.py`):** new `App.play_timer` (`QTimer`, 50ms/20Hz fixed interval, not scaled by speed) plus a fractional accumulator (`_play_carry`) absorb the requested speed — at 1x the accumulator crosses 1.0 once every 20 ticks (1 line/sec), at 200x it crosses 10.0 every tick (200 lines/sec) — so the UI always repaints at a steady 20Hz regardless of speed, and `NCViewerWidget.set_cursor_line()`'s per-call cost (it re-walks the whole current process's path from scratch, `nc_viewer_widget.py`) never has to run faster than that. Each tick moves the *editor* cursor via the existing `App.jump_to_process_line()` (keeping `self.src` as the single source of truth the viewer already follows via `cursorPositionChanged`), scanning every intervening line for `PROGRAM_STOP_RE` (`M0?[01](?!\d)`, comments stripped first) so a multi-line skip at high speed still stops exactly on the first M00/M01 it would have crossed, never past it. New `App` methods: `start_playback`/`pause_playback`/`_playback_tick`/`set_playback_speed`/`playback_rewind`/`playback_prev_tool`/`playback_next_tool`/`_jump_relative_tool`. `playback_prev_tool`/`playback_next_tool` jump between entries of the existing `NCViewerWidget.process_first_line` map, skipping processes deselected in the filter (same pattern `toggle_pg_match_mode` already used). `playback_rewind` returns to the current process's first line (matching PG matching's existing per-process trace baseline) rather than the program start. Playback is force-stopped from `set_mode()` (leaving viewer mode) and from `toggle_pg_match_mode(False)`.
  - **Playback bar widget (`nc_viewer_widget.py`, new `PlaybackBarWidget`):** a `QWidget` overlay (not OpenGL) parented to `gl_view`, floating bottom-center at 70% of the viewer's width, `QWidget.WA_TranslucentBackground` with a semi-transparent rounded panel, matching the `ViewCubeWidget` overlay precedent. Disabled by default; `NCViewerWidget.set_pg_match_mode()` enables/disables it alongside the existing trace-visibility toggle. `OrthographicGLViewWidget` gained a second overlay slot (`bottom_bar_widget`, alongside the pre-existing single-slot `overlay_widget` used by the cube) and `_reposition_bottom_bar()`, called from the same `resizeEvent` as the cube's `_reposition_overlay()`.
  - **View cube resizing:** `_load_view_cube_size()` mirrors the existing `_load_navigation_sensitivity()` pattern (read from the same `QSettings("NC Tool List", "EmbeddedViewer")`, clamp, tolerate bad values), default 160, persisted under `view_cube_size`. `ViewCubeWidget._paint()`'s previously-hardcoded 80px-derived constants (14px inset, 36×16 label box, 1px pen) were changed to scale proportionally with the cube's actual half-extent, so the cube stays legible at any configured size instead of the label shrinking in relative terms as the cube grows.
  - **Viewer focus fix (`nc_viewer_widget.py`):** root cause was pyqtgraph's `GLViewWidget.__init__` setting `Qt.FocusPolicy.ClickFocus` and its own `keyPressEvent` capturing Left/Right/Up/Down/PageUp/PageDown for camera-orbit key-repeat — a single click into the 3D view was silently redirecting all subsequent arrow-key presses from the program editor to camera rotation. Fixed by `self.gl_view.setFocusPolicy(Qt.NoFocus)` right after construction; since a widget with no focus policy never receives keyboard focus, its `keyPressEvent` is never invoked and arrow keys always reach `self.src`. The same `Qt.NoFocus` was applied to the pre-existing ISO/XY/XZ/YZ projection buttons and the sensitivity slider (which had the identical latent bug — dragging the slider then pressing an arrow key moved the slider instead of the cursor) and to every playback-bar control.
  - **~2cm-from-edge overlay spacing (follow-up, same day):** a `PX_PER_CM = 96.0 / 2.54` constant (96 DPI / 100% Windows scaling assumption — approximate by nature, since actual display DPI varies) replaces the cube's and bar's previous fixed-pixel margins (10px / 16px). `_reposition_bottom_bar()`'s original "midpoint between view-center and bottom" placement was simplified to a fixed ~2cm gap above the bottom edge, per direct user feedback after watching the freshly built exe.
- Verification: 64 unit tests passed (51 existing pre-v1.5.4 + 13 new: `line_has_program_stop()` M00/M0/M01/M1 detection including the `G54M01` and commented-`(M01 STOP)` edge cases; tick-to-line-count math at 20x and 100x; a tick that skips several lines still stops exactly on an M01 crossed mid-skip; auto-stop at end of document; playback force-stopped when PG matching is unchecked or viewer mode is left; prev/next-tool and rewind jump to the correct `process_first_line` entries; `gl_view` and every playback-bar control report `Qt.NoFocus`; the view cube's default size is 160 and the slider round-trips through a faked `QSettings`; and — the most direct regression test for the reported bug — a real `QTest.mouseClick` on `window.viewer.gl_view` followed by `QTest.keyClick(window.src, Qt.Key_Down)` still moves the program cursor). Also built and ran the actual frozen exe twice (before and after the same-day sizing follow-up): `startup.log` showed a clean `Starting NC 공구 리스트 생성기 v1.5.4 frozen=True` line both times with no traceback and successful `OpenGL vendor/renderer` initialization (grid, axis lines, and the view cube all rendered); loaded the built-in 예제 program, switched to Viewer mode, and checked PG 매칭 — confirmed via full-resolution screenshots (captured with the PowerShell host process explicitly set to per-monitor-v2 DPI awareness, since the first capture attempt was silently downscaled by Windows' DPI virtualization and read the wrong physical coordinates) and UI Automation `BoundingRectangle` measurements that: the playback bar and its four buttons render and are enabled once PG 매칭 is on; button height measured 55px (exactly 2.5x the pre-follow-up ~22px) and the bar's total height measured 165px (~2.75x the pre-follow-up ~60px); both the bar's bottom margin and the cube's top-right margin visually and numerically match the requested ~2cm spacing. (Note: a first verification attempt used a synthetic global mouse click to press the 예제 button; it landed on an unrelated foreground window instead of the target exe due to the same DPI-coordinate mismatch, so all further interaction was redone through UI Automation's Invoke/Toggle patterns, which target the exe's window directly without moving the real system cursor.)
- Installer/package: Created `installer/NC_Tool_List_Setup_v1.5.4.exe` and `installer/NC_Tool_List_Portable_v1.5.4.zip` from the same PyInstaller onedir `dist/NC_Tool_List` build used for the exe verification above (rebuilt fresh after the sizing follow-up commit; `dist/NC_Tool_List/_internal/OpenGL` confirmed absent, no `freeglut`/`gle32`/`gle64` DLLs present, `upx=False` in the spec). Exe version resource confirmed `1.5.4.0` (`FileVersion`/`ProductVersion`, `CompanyName` "S M.HWANG"). Portable ZIP built with `_internal` and `NC_Tool_List.exe` at the archive root (294 entries — the exact count drifts release to release with dependency contents, e.g. pyqtgraph's bundled colormap/icon files, and isn't itself meaningful). Launched the packaged exe directly from `dist/NC_Tool_List/`; `startup.log` showed a clean `Starting NC 공구 리스트 생성기 v1.5.4 frozen=True` line with no traceback, closed normally.
- Installer SHA-256: AB4DD5F12072836C7583DF6C1DB90F79DEFD6E1070EF99DD0794D7A18FACB2C1
- Portable ZIP SHA-256: 209BF1BAA5CCA527FF49E0D53C1CBF51F167901EF7BF066892440A6ED6562CEA
- App SHA-256: 15D006F686FC01B573FBDD03B95972D4F6F9F01B9D2A9FDBD377F571EC9D5EB0
- Signature status: still unsigned.
- Out of scope (left untouched): actual code-signing; running the installer elevated on this dev machine (the `[Registry]` association behavior is unchanged since v1.5.0); lathe (2-axis) coordinate mapping; G90/G91 incremental-mode support for ordinary moves; a settings UI for cube face labels/colors; exact-cm accuracy of the new overlay spacing across different monitor DPI settings (the 96-DPI assumption is approximate by design, per the user's "약 2cm/정도" phrasing). **v1.5.3's installer/ZIP should be treated as superseded and not distributed** — the auto-playback, larger view cube, and click-focus fixes described above are not in it.

### 2026-09-04 (v1.5.3)

- Version: 1.5.3
- Release/build date: 2026-09-04
- Summary: Critical fix — loading a real-size NC program (`ncdata.nc`, 32,903 lines) into the program editor would hang the app (user report: "파일 불러오기중 멈춤" / freezes while loading a file). Traced this directly to v1.5.2's current-line highlight feature.
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller, Inno Setup (unchanged — no dependency added or removed).
- Root cause and fix (`NC_Tool_List.py`): `ProgramTextEdit` was a `QTextEdit` (rich-text widget). v1.5.2 added `_highlight_current_line()`, called right after every `setPlainText`, which calls `setExtraSelections([...FullWidthSelection...])`. On a `QTextEdit` in `NoWrap` mode that's actually embedded in a live layout (here, `self.input_splitter`, a `QSplitter`), that single call forces `QTextDocument`'s rich-text layout engine to lay out the *entire* ~33K-line document to resolve scrollbar/geometry — and this became so slow it read as a total hang (20+ seconds observed via a `faulthandler.dump_traceback_later` stack dump pinned to that exact line; a bare, unparented `ProgramTextEdit` with the identical document completed in 0.24s, isolating the layout-in-a-live-container combination as the trigger). Fix: switched `ProgramTextEdit`'s base class from `QTextEdit` to `QPlainTextEdit` — Qt's purpose-built widget for large plain-text documents (this app never used rich-text features; `toPlainText`/`setPlainText` only). The same splitter-embedded, `NoWrap`, 33K-line, `setExtraSelections` scenario now completes in 0.14s. `QPlainTextEdit` shares essentially the whole API surface used elsewhere on `self.src` (`textCursor`, `setTextCursor`, `document()`, `ensureCursorVisible`, `cursorPositionChanged`, `setTextInteractionFlags`, `extraSelections`/`setExtraSelections`), so no other call site needed to change beyond the `NoWrap` enum reference (`QPlainTextEdit.NoWrap` instead of `QTextEdit.NoWrap` — same underlying value, correct class going forward). `QTextEdit.ExtraSelection()` is still used to build the selection object, since PyQt5 doesn't expose a separate `QPlainTextEdit.ExtraSelection` alias (confirmed — Qt's C++ header defines `QPlainTextEdit::ExtraSelection` as a typedef of `QTextEdit::ExtraSelection`, and `setExtraSelections()` accepts it either way).
- Verification: 53 unit tests passed (51 existing + 2 new: `test_loading_large_real_program_does_not_hang` loads the real `ncdata.nc` into a real `App()` and asserts it completes in under 5 seconds — generous margin against the pre-fix ≥20s/effectively-unbounded hang, tight enough to catch a regression; `test_program_editor_is_plain_text_edit_not_rich_text_edit` pins `ProgramTextEdit`'s base class so a future revert can't silently reintroduce this). This is also a coverage-gap fix in its own right: every prior interactive test used the tiny synthetic `REAL_NC_SAMPLE` (~42 lines), which never reproduced the problem — only a real, large document embedded in the live splitter layout triggers it. Reproduced and confirmed the fix end-to-end in three ways: (1) headless with fine-grained `faulthandler`-timestamped steps — hang pinpointed to `NC_Tool_List.py`'s `setExtraSelections()` line before the fix, 0.15s to clear that same line after; (2) a real (non-offscreen) windowed run loading `ncdata.nc` and switching to viewer mode — went from "never returns" to a full 2.88s end-to-end including 3D path build; (3) full test suite green.
- Installer/package: Created `installer/NC_Tool_List_Setup_v1.5.3.exe` and `installer/NC_Tool_List_Portable_v1.5.3.zip` from a fresh PyInstaller onedir rebuild after deleting `build/` and `dist/` (`dist/NC_Tool_List/_internal/OpenGL` confirmed absent, no `freeglut`/`gle32`/`gle64` DLLs present, `upx=False` in the spec, built exe's version resource reads 1.5.3.0). Portable ZIP matches the v1.5.0–v1.5.2 layout (`_internal` + `NC_Tool_List.exe` at the archive root, 311 entries). Launched the built exe directly; `startup.log` showed a clean `Starting NC 공구 리스트 생성기 v1.5.3 frozen=True` line with no traceback, exited cleanly.
- Installer SHA-256: 77EDCF7A2D406A99866D9AB7125D4AEF6BB8E7DCB1B9D71350BB45234753855D
- Portable ZIP SHA-256: 6B98E0274531D3CD897B83619E00931094E403678C7D5E1D463CD1D1430084ED
- App SHA-256: 3D5893765415FA3E6BDD64C0EC5DEEC8425B68AEE8D5AE07FCD0ABFCB7EFFD7D
- Signature status: still unsigned.
- Out of scope (left untouched): actual code-signing; running the installer elevated on this dev machine (the `[Registry]` association behavior is unchanged since v1.5.0); lathe (2-axis) coordinate mapping; G90/G91 incremental-mode support for ordinary moves; a settings UI for cube face labels/colors. **v1.5.2's installer/ZIP should be treated as superseded and not distributed** — they contain the hang described above.

### 2026-09-04 (v1.5.2)

- Version: 1.5.2
- Release/build date: 2026-09-04
- Summary: Two field-test fixes reported after v1.5.1's PG 매칭 mode:
  1. The program editor's cursor could only move by clicking — arrow keys/PgUp/PgDn did nothing, which broke PG 매칭's whole point (scrubbing the toolpath with the keyboard). Root cause: Qt's `QTextEdit.setReadOnly(True)` overwrites the interaction flags down to `TextSelectableByMouse` only, silently dropping `TextSelectableByKeyboard`. Fixed, and the current line is now highlighted as a full-width block so the cursor's position reads clearly even off-screen to the right.
  2. 3D view mouse sensitivity was too high — added an adjustable sensitivity slider, plus a CAD-style orientation cube overlaid in the viewer's top-right corner (click a face to snap to that view).
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller, Inno Setup (unchanged from v1.5.1 — no dependency added or removed; the view cube is drawn with QPainter, not a second GL surface).
- Details:
  - **Keyboard cursor + line highlight (`NC_Tool_List.py`):** `ProgramTextEdit.setReadOnly` (already the sole entry point for toggling read-only, since it also re-enables drag/drop there) now re-applies `Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard` whenever switching to read-only. New `App._highlight_current_line` builds a `QTextEdit.ExtraSelection` with `QTextFormat.FullWidthSelection` set, wired to `src.cursorPositionChanged` (in addition to the existing `source_cursor_changed`, which stays scoped to viewer mode) so it applies in both modes, and refreshed explicitly after `load_file`/`add_program_files` (they mutate the document inside `QSignalBlocker`, which would otherwise leave the highlight pointing at a stale cursor). `jump_to_process_line` (used by the process filter's click-to-jump and by PG 매칭's auto-jump) no longer does `KeepAnchor` to end-of-line — placing the cursor without a text selection avoids double-highlighting against the new full-width block and stops the first arrow-key press after a jump from being consumed by clearing the old selection instead of moving.
  - **Navigation sensitivity (`nc_viewer_widget.py`):** `OrthographicGLViewWidget` gained `navigation_sensitivity` (default 0.4, persisted per-PC in the existing `QSettings("NC Tool List", "EmbeddedViewer")`, unlike PG 매칭's deliberately-not-persisted mode) and a `camera_changed` signal. Rather than reimplementing pyqtgraph's orbit/pan math (which would drift out of sync on a pyqtgraph upgrade), `mouseMoveEvent` pulls the stored `mousePos` toward the new position by `(1 - sensitivity)` *before* calling `super().mouseMoveEvent()` — the library then computes a proportionally smaller `diff` internally and everything else (orbit/pan formulas, `rotationMethod` branching) stays untouched. `wheelEvent` multiplies `delta` by the same sensitivity before pyqtgraph's `0.999**delta` zoom formula. A slider (5–200%, default 40%) sits in the existing 투영 bar, right of a stretch so it reads "투영 [ISO][XY][XZ][YZ]　　감도 ──●─── 40%".
  - **View cube (`nc_viewer_widget.py`, new `ViewCubeWidget`):** a plain `QWidget` (not `QOpenGLWidget`) child of `gl_view`, painted with `QPainter` by projecting a unit cube's 8 corners through the exact same rotation `GLViewWidget.viewMatrix()` applies (`rotate(elevation-90, 1,0,0)` then `rotate(azimuth+90, 0,0,-1)`), so it always agrees with the real 3D view. Deliberately avoids a second GL surface — this app has a field history of OpenGL init failures on some plant PCs (v1.4.3→v1.4.4's black-viewer fix), and `_build_view_cube` wraps the whole thing in try/except so a failure here degrades to "no cube" rather than losing the 3D viewer. 80×80px, pinned to the top-right corner via `OrthographicGLViewWidget.resizeEvent`/`_reposition_overlay`, repainted on every `camera_changed` emission so it tracks drags/zooms/button clicks live. Clicking a face emits `face_clicked(elevation, azimuth)`, connected to new `NCViewerWidget.set_camera_angles(elevation, azimuth, distance=None)` — omitting `distance` keeps the current zoom (unlike the ISO/XY/XZ/YZ toolbar buttons, refactored to call the same method with `distance=200`, which still reset zoom as before). All six faces are mapped (existing buttons only exposed four), using the same angle convention so a face click and its equivalent toolbar button (where one exists) land on the identical view.
- Verification: 51 unit tests passed (43 existing + 8 new: read-only editor keeps `TextSelectableByKeyboard`; a real `App` instance actually moves the cursor via `QTest.keyClick` for Down/PageDown/Up and keeps the 3D cursor line in sync; the current-line highlight is a single `FullWidthSelection` extra-selection that follows `jump_to_process_line` without leaving a text selection behind; mouse-drag rotation and wheel-zoom scale linearly with `navigation_sensitivity`, exact ratio checked; the sensitivity slider round-trips through a faked `QSettings`; a view-cube face click sets the exact expected `elevation`/`azimuth` without touching `distance`; the cube paints to an offscreen `QPixmap` and handles a click without raising). Also headless-smoke-tested against the real `ncdata.nc`: arrow/PageDown/Up cursor movement and the live line highlight all confirmed on the fully-loaded app; on a live `NCViewerWidget`, the sensitivity slider (40%→80%) updated the label and stored ratio, a synthetic 100px drag rotated the camera exactly 100.0°/40.0° at 100%/40% sensitivity (ratio 0.4 to 5 decimal places), the cube painted all 6 faces and sat pinned at `gl_view.width() - 90` (80px cube + 10px margin), a simulated top-face click set `elevation=90.0, azimuth=-90.0` while leaving `distance` at its prior 200, and the ISO button still worked afterward.
- Installer/package: Created `installer/NC_Tool_List_Setup_v1.5.2.exe` and `installer/NC_Tool_List_Portable_v1.5.2.zip` from a fresh PyInstaller onedir rebuild after deleting `build/` and `dist/` (`dist/NC_Tool_List/_internal/OpenGL` confirmed absent, no `freeglut`/`gle32`/`gle64` DLLs present, `upx=False` in the spec, built exe's version resource reads 1.5.2.0). Portable ZIP matches the v1.5.0/v1.5.1 layout — `_internal` and `NC_Tool_List.exe` at the archive root, 311 entries. Launched the built exe directly; `startup.log` showed a clean `Starting NC 공구 리스트 생성기 v1.5.2 frozen=True` line with no traceback, and it closed normally with exit code 0.
- Installer SHA-256: AE1315C50F52C697F57E50AC94EA1396D0F3FB26A56E81EB77CDF979A9E8A7C4
- Portable ZIP SHA-256: B8329DF101F44954E4EE1DDE57F61BEA0974281CCB4994E2468EB50EA2A834D6
- App SHA-256: BDE3A39E0F2A481D38BEF0C7C969DE2149869583EBB1A71063FE81CE894563CD
- Signature status: still unsigned.
- Out of scope (left untouched): actual code-signing; running the installer elevated on this dev machine (the `[Registry]` association behavior is unchanged since v1.5.0, so plant-PC install verification carries over); lathe (2-axis) coordinate mapping; G90/G91 incremental-mode support for ordinary moves; a settings UI for cube face labels/colors.

### 2026-09-04 (v1.5.1)

- Version: 1.5.1
- Release/build date: 2026-09-04
- Summary: One requested feature for the next version — a "PG 매칭" checkbox next to 전체 in the process path filter bar. When checked, the viewer clears the drawn static paths and draws only the cursor's process, growing and erasing in real time as the program cursor moves with the arrow keys, so a program line can be matched 1:1 against the actual tool path.
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller, Inno Setup (unchanged from v1.5.0 — no dependency added or removed).
- Details:
  - **PG 매칭 mode (`nc_viewer_widget.py`):** the dynamic-trace machinery already drew "from the process's first line up to the cursor line" (`_render_segment_buckets(path_data, line_limit)` + `update_trace_item`), but it was invisible underneath the always-on static paths. So the feature is just a mode flag: new `pg_match_mode` state (deliberately NOT persisted to `QSettings` — a temporary inspection mode should always start off) and `set_pg_match_mode()`, with `update_visible_paths()` changed to `visible = (not self.pg_match_mode) and (tool in selected_items)`. `set_cursor_line` is untouched: it already resolves the cursor's process via `line_to_tool_map` (populated for *every* line including blanks/comments, so arrow-keying past a comment doesn't make the line flicker away) and honors the filter selection via `_tool_selected`. Because `process_nc_lines` → `_refresh_tool_filter` → `update_visible_paths` is the load path, opening a new file while the mode is on does not make static paths reappear.
  - **Checkbox + handler (`NC_Tool_List.py`):** `QCheckBox('PG 매칭')` added to `filter_bar` immediately left of the 전체 button, with a tooltip explaining the behavior. New `toggle_pg_match_mode` forwards to the viewer; when switching on it also focuses the program editor so the arrow keys work immediately, and — if the cursor happens to sit on a process that is *not* selected in the filter, which would draw nothing and read as a malfunction — jumps the cursor to the first selected process's start line by reusing the existing `jump_to_process_line`. With no process selected at all it leaves the cursor alone. `ViewerFallbackWidget` gained a no-op `set_pg_match_mode` so a PC where the 3D viewer fails to initialize does not die with `AttributeError`.
  - **Confirmed behaviors (user-approved during planning):** only the cursor's process is drawn even when several processes are selected; the trace baseline is that process's first line (not cumulative from the top of the program); the checkbox never persists across restarts.
  - **Version-sync test hardening:** `test_installer_uses_c_drive_onedir_package_without_direct_taskkill` had the version string hardcoded as `1.5.0`, so it broke on every version bump. It now asserts the `.iss` version equals `app.APP_VERSION`, and additionally covers `version_info.txt` (`filevers`/`prodvers`/`FileVersion`/`ProductVersion`) against the same source of truth — `version_info.txt` previously had no test at all.
- Verification: 43 unit tests passed (39 existing + 4 new: static paths all hidden when the mode is on and restored when off; only the cursor's process is traced and nothing is drawn once that process is deselected; the trace grows when the cursor moves down and returns to exactly its former size when moved back up; and an App-level test that the checkbox toggles `viewer.pg_match_mode` and hides the static items, starting unchecked). Also headless-smoke-tested against the real `ncdata.nc` (11 processes): static items 20 visible → 0 on check → 20 on uncheck; simulated arrow-key travel of 30 lines took the trace from 2 to 62 points and back to 2; and the auto-jump path was exercised by selecting only the last process while parking the cursor on `Initial`, confirming the cursor moved to that process's start line (30823) with focus on the program editor, and that a zero-selection state leaves the cursor untouched.
- Installer/package: Created `installer/NC_Tool_List_Setup_v1.5.1.exe` and `installer/NC_Tool_List_Portable_v1.5.1.zip` from a fresh PyInstaller onedir rebuild after deleting `build/` and `dist/` (`dist/NC_Tool_List/_internal/OpenGL` confirmed absent, no `freeglut`/`gle32`/`gle64` DLLs present, `upx=False` in the spec, built exe's version resource reads 1.5.1.0). Portable ZIP was rebuilt to match the v1.5.0 layout exactly — `_internal` and `NC_Tool_List.exe` at the archive root, 311 entries — after a first attempt wrapped everything in an extra `NC_Tool_List` folder. Launched the built exe directly; `startup.log` showed a clean `Starting NC 공구 리스트 생성기 v1.5.1 frozen=True` line with no traceback, and it closed normally with exit code 0.
- Installer SHA-256: A5E47ACB0514DF59629551FC1079572A489528F0D80FE3C84754B10A8D5C28CC
- Portable ZIP SHA-256: F3910516400B88BC83C66A200FB4F4A6A0FE20F59D64AC7C334CA0C39DE5B373
- App SHA-256: E661E6B654EBE9CC21B7945FFDB78A32D17C5DBE6612A3C52F8D3155F33743C2
- Signature status: still unsigned.
- Out of scope (left untouched): actual code-signing; running the installer elevated on this dev machine (the `[Registry]` association behavior is unchanged from v1.5.0, so plant-PC install verification carries over); lathe (2-axis) coordinate mapping; G90/G91 incremental-mode support for ordinary moves.

### 2026-09-04 (v1.5.0)

- Version: 1.5.0
- Release/build date: 2026-09-04
- Summary: Three requested features for the next version:
  1. User-configurable update root path + manual update from the About popup (default `\\192.168.0.210\생산부서\05. 생산자료\Update_Files`).
  2. `.nc`/`.mpf`/`.tap` registered as this app's default program.
  3. Clicking a process-filter entry now jumps the program editor's cursor to that process's start line.
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller, Inno Setup (unchanged).
- Details:
  - **Update root + manual update (`NC_Tool_List.py`):** new `%APPDATA%\NC Tool List\app_settings.json` stores a per-PC `update_root` override (`load_app_settings`/`save_app_settings`/`update_root_setting`/`save_update_root_setting`); falls back to the default UNC share when unset. About popup gained an "업데이트" group: path field + 찾아보기/기본값 복원/경로 저장/업데이트 확인/지금 설치 buttons. `find_latest_installer` scans the root for `NC_Tool_List_Setup_v<major>.<minor>.<patch>.exe`, picks the highest version via `parse_installer_version`, and only enables install when it's newer than `APP_VERSION`. Install copies the network exe to `%TEMP%` first (`copy_installer_to_temp`, avoids share/lock issues), confirms with the user that the app will close, launches it via the existing `open_file_with_default_app` (`os.startfile`), then quits.
  - **File association (`NC_Tool_List.py` + `NC_Tool_List.iss`):** installer now writes HKCR entries at install time (admin, already required) registering `.nc`/`.mpf`/`.tap` under ProgId `NCToolList.NCProgram` pointing at the installed exe, all under `uninsdeletekey`/`uninsdeletevalue` so uninstall removes them. `ChangesAssociations` flipped from `no` to `yes`. About popup adds a "확장자 기본 프로그램 등록" group with 등록/해제 buttons that write/remove the same ProgId under `HKCU\Software\Classes` (no admin required, works even for a portable/no-installer deployment) via `register_file_associations`/`unregister_file_associations`, and a status label (`file_associations_status`, checked through the merged `HKEY_CLASSES_ROOT` view so it reports true regardless of which of HKCU/HKLM made the association) refreshed after each action; `SHChangeNotify(SHCNE_ASSOCCHANGED)` tells Explorer to pick up the change immediately. File-open/add dialogs' filter also gained `*.mpf`.
  - **Process filter → program cursor jump (`nc_viewer_widget.py` + `NC_Tool_List.py`):** `NCViewerWidget.process_nc_lines` now records each process key's first source line in `process_first_line` (including the `"Initial"` pre-M6 segment at line 0). A new `process_activated(int)` Qt signal fires from a new `itemClicked`-driven handler (`_on_tool_filter_item_clicked`) on the filter list — deliberately using `itemClicked` rather than `itemSelectionChanged` so 전체/해제 and multi-select don't also yank the cursor, only an explicit click on one entry does. The main window connects it (`hasattr` guarded, since the OpenGL-less `ViewerFallbackWidget` doesn't define the signal) to a new `jump_to_process_line`, which moves/selects that line in the program editor and scrolls it into view.
- Verification: 39 unit tests passed (28 existing + 11 new: update-root settings round-trip, installer filename/version parsing, latest-version selection incl. ignoring lower/invalid names, `copy_installer_to_temp`, file-association constants/command string, a real HKCU register→verify→unregister→verify round trip with cleanup confirmed afterward via a separate registry read, a viewer-level test that a filter-item click emits the correct first line, an App-level integration test that the click actually moves `QTextEdit` cursor to that line, and an updated `.iss` test asserting the `[Registry]`/`ChangesAssociations=yes` associations exist). Also manually smoke-tested that `show_about()` builds and opens without raising (via a monkeypatched non-blocking `QDialog.exec_`), and confirmed the HKCU test round trip left no `NCToolList.NCProgram` key and no leftover `.nc`/`.mpf`/`.tap` default values behind on the dev machine.
- Installer/package: Created `installer/NC_Tool_List_Setup_v1.5.0.exe` and `installer/NC_Tool_List_Portable_v1.5.0.zip` from a fresh PyInstaller onedir rebuild (`dist/NC_Tool_List/_internal/OpenGL` confirmed absent, `upx=False` confirmed in the built spec). Launched the built exe directly; `startup.log` showed a clean `Starting NC 공구 리스트 생성기 v1.5.0 frozen=True` line with no traceback, then closed normally.
- Installer SHA-256: 91A9AA47D75CF8C6EA64DB61F4AFFDE06C744511912F8F9AEC9BB685951FBE67
- Portable ZIP SHA-256: BE4F4C1258F8716C9FBE05F48DA47EB588515DACA71EE7BCC8EE71CBF144722B
- App SHA-256: 3AE3C5CE2D0832D37E5A4A2FD890A65C2BCFD17E1B7AB07DDACD254758025023
- Signature status: still unsigned.
- Out of scope (left untouched): actual code-signing; testing the update flow against the real `\\192.168.0.210` share from this dev machine (verified instead against a local temp directory standing in for the share; real share access and an actual admin-elevated install exercising the new `[Registry]` associations remain plant-PC verification items); lathe (2-axis) coordinate mapping; G90/G91 incremental-mode support for ordinary moves.

### 2026-09-04 (v1.4.5)

- Version: 1.4.5
- Release/build date: 2026-09-04
- Summary: Fixed G02/G03 circular interpolation defects across 3/4/5-axis, and improved the process filter list's readability.
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller, Inno Setup (unchanged).
- Context: G2/G3 arc code already existed in `nc_viewer_widget.py` (`_arc_points`), but had several defects reported by the user as "arcs not rendering correctly" across 3/4/5-axis programs. User confirmed 3-axis I/J/R arcs were already fine, which matched the root-cause analysis (the 4/5-axis rotation matrix is only non-identity for 4/5-axis machines, so the coordinate-frame bug below was invisible on 3-axis).
- Arc fixes in `nc_viewer_widget.py`:
  - **4/5-axis coordinate-frame bug (the actual reported defect):** the arc's start point was captured pre-rotation while its end point was already rotated by the active 4/5-axis matrix, so the two endpoints lived in different coordinate spaces and the interpolated arc was garbled. Fixed by building the whole arc in the pre-rotation ("local") frame — matching `start_pt` — and rotating every generated arc point as one batch with `active_matrix`, the same pattern the existing canned-cycle code already used. Verified empirically: the pre-fix code produced a ~14-unit discontinuity jump between a rapid move's endpoint and the following arc's first point once a G68.2/G53.1 tilt was active; the fix reduces this to a normal small interpolation step. Lathe arcs were left untouched (no rotation matrix involved there).
  - Full-circle arcs (`G02 I.. J..` with no X/Y/Z word) previously never entered the motion-parsing block at all and were silently dropped; now detected via the presence of I/J/K parameters (guarded against colliding with the unrelated G68.2 I/J/K tilt-vector usage).
  - G17/G18/G19 plane selection is now tracked and honored — arcs on G18 (ZX, using I/K) and G19 (YZ, using J/K) planes are computed in their own plane instead of always assuming XY.
  - Segment count switched from a fixed angle-based formula (which turned very short arcs, e.g. small corner fillets, into a single straight line) to chord-error-based adaptive resolution with a minimum segment floor, so short arcs stay curved and long arcs don't over-generate points.
  - The arc's final point is snapped exactly to the commanded end coordinate rather than the parametric circle formula, so small I/J rounding no longer leaves a visible gap to the next segment.
- Filter list readability (`nc_viewer_widget.py` + `NC_Tool_List.py`): per-tool color moved from the list item's text color (low contrast against the default light background) to a small color-swatch icon (`color_chip_icon`) next to the label; the list now uses a larger bold font and a high-contrast selected-row style (blue background, white text) matching the app's existing button color scheme.
- Verification: 28 unit tests passed (22 existing + 6 new arc regression tests covering G02/G03 direction, short-arc minimum segments, full circles, G18/G19 planes, helical Z interpolation, and the 4/5-axis coordinate-frame fix specifically). Offscreen-rendered screenshot confirmed arcs draw as curves (including a complete circle from a single I/J-only line) and the filter list shows color chips with readable bold selected rows. Rebuilt frozen exe launched and logged a healthy GL context.
- Installer/package: Created `installer/NC_Tool_List_Setup_v1.4.5.exe` and `installer/NC_Tool_List_Portable_v1.4.5.zip`.
- Installer SHA-256: 31C8DAD8C5EE5A51CA20F032F4BF46754EA7C791AEADCE50242D5DDFCEF88BF5
- Portable ZIP SHA-256: 66EBE6DD72BD287D3153EC75EB2DD25292E630EAD756EBB41982887C36AA1857
- App SHA-256: B93CEE89C8E73A5DEC401A9CC6206F3AD72E77189E1970AD8481406F1F501DA9
- Signature status: still unsigned.
- Out of scope (left untouched): lathe (2-axis) coordinate mapping; G90/G91 incremental-mode support for ordinary moves.
- User field confirmation (2026-09-04): user installed v1.4.5 and confirmed the fix works correctly.

### 2026-09-04 (v1.4.4)

- Version: 1.4.4
- Release/build date: 2026-09-04
- Summary: Fixed the v1.4.3 regression that made the 3D viewer render a fully black screen with no toolpath lines on a normally working PC.
- Creator displayed: Hwang.seonmun
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller, Inno Setup (unchanged).
- Root cause (measured, not guessed): v1.4.3 added `os.environ.setdefault('QT_OPENGL', 'software')` and `QApplication.setAttribute(Qt.AA_UseSoftwareOpenGL, True)` as secured-PC hardening. That makes Qt build its context on `opengl32sw.dll` (Mesa llvmpipe) while pyqtgraph's PyOpenGL keeps dispatching into the system `opengl32.dll`. PyOpenGL therefore has no current context and every GL call fails — `GLError 1282 (GL_INVALID_OPERATION)` starting at `glClearColor`, so even the configured background never paints. Qt's `paintGL` swallows the exception, leaving a black viewport instead of a crash. `nc_viewer_widget.py` was unchanged since v1.4.2, confirming the regression came from these two lines.
- A/B measurement on the affected PC (offscreen `grabFramebuffer` pixel sampling of the real viewer widget):
  - Fixed build: 23 distinct colors, background `#21252B` 89.1%, pure black 0.0% → lines rendered.
  - v1.4.3 setting: 1 distinct color, background 0.0%, pure black 100.0% → blank black screen.
- Fix:
  - Removed both software-OpenGL lines from `NC_Tool_List.py`. This forcing never delivered its intended benefit either — the secured PC still crashed with it in place — so there is no trade-off in removing it.
  - Restored `collect_submodules('OpenGL')` in `NC_Tool_List.spec` and dropped the `OpenGL.raw.GLX` / `OpenGL.raw.GLES1-3` / `OpenGL.raw.GLUT` excludes added in v1.4.3. PyOpenGL resolves submodules dynamically, so these only break the frozen build — source runs would not reveal it. `OpenGL.Tk` / `OpenGL.GLUT` excludes and the `OpenGL\DLLS` folder exclusion are kept (genuinely unused).
  - Inverted the unit test that previously asserted `QT_OPENGL == 'software'` — it was locking the bug in. It now guards against software-OpenGL forcing ever returning.
- New diagnostic: the app logs `OpenGL vendor=... renderer=... version=...` to `startup.log` the first time Viewer mode opens. The packaged app has no console, which is why this class of GL failure was invisible until a user reported it; the log line now makes it checkable on any PC.
- Kept from v1.4.3: onedir + `upx=False`, exe version resource (`version_info.txt`), installer `VersionInfo*`/icon settings, startup logging, viewer fallback screen.
- Verification: 22 unit tests passed; offscreen render check confirmed lines draw; rebuilt frozen exe launched and logged a healthy hardware context (`vendor=Intel renderer=Intel(R) Iris(R) Plus Graphics version=4.6.0`), which also validates the `.spec` restoration in the packaged build.
- Installer/package: Created `installer/NC_Tool_List_Setup_v1.4.4.exe` and `installer/NC_Tool_List_Portable_v1.4.4.zip`.
- Installer SHA-256: 5BB4B17D426C0293AC563568850F1E5F713DA40FD7DDC5557019B8DF4F595608
- Portable ZIP SHA-256: 94ED0500413368DF1E67957A590AC4F826FE5EE42DECB6E4A685B6593EB9D07F
- App SHA-256: EE12403F94A075AB334946EB9B3389D1033ED12BE61A49AC0AEBC2F9B53104CB
- Signature status: still unsigned.

### 2026-09-04

- Version: 1.4.3
- Release/build date: 2026-09-04
- Summary: Version bump only; hardened installer/build configuration against Windows security software false positives.
- Creator displayed: Hwang.seonmun
- Scope: About popup version/date fields, `.iss`, `.spec` only. No unrelated feature changes.
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller, Inno Setup (unchanged).
- Packaging hardening:
  - Excluded leftover `OpenGL\DLLS` license/README text files from `a.datas` (previously only `a.binaries` was filtered), completing the cleanup noted as outstanding after v1.4.2.
  - Embedded a Windows version-info resource (`version_info.txt`: CompanyName, FileDescription, FileVersion, ProductName, ProductVersion, LegalCopyright) into `NC_Tool_List.exe` via PyInstaller's `version=` option, since an unsigned executable with no version metadata is a common heuristic AV/SmartScreen flag.
  - Installer (`NC_Tool_List.iss`): added `SetupIconFile`, `UninstallDisplayIcon`, and explicit `VersionInfoVersion`/`VersionInfoCompany`/`VersionInfoDescription`/`VersionInfoProductName`/`VersionInfoProductVersion` so the setup EXE also carries legitimate-looking metadata.
- Verification: All 22 unit tests passed. Rebuilt with PyInstaller onedir; confirmed `dist/NC_Tool_List/_internal/OpenGL` no longer exists (freeglut/gle DLLs and their license/README text are fully gone). Launched the built exe; `startup.log` showed a clean start (`Starting NC 공구 리스트 생성기 v1.4.3`, frozen=True) with no traceback, and the process was closed normally.
- Installer/package: Recreated `installer/NC_Tool_List_Setup_v1.4.3.exe` from PyInstaller onedir output `dist/NC_Tool_List/NC_Tool_List.exe`. Also recreated `installer/NC_Tool_List_Portable_v1.4.3.zip`.
- Installer SHA-256: 587ED5C5A195A917EB9C3080738BBFE0D6FE0A038F2334686DB8E3B48DFF5FA5
- Portable ZIP SHA-256: DF6BDAF97CFD26B349C0CB245A76710C25CE8FFCC219AD04755A937B8526F4F0
- App SHA-256: A40B176D5B3B98C2A1E829163F960DA35AB89EA9A6F812EAD8477E532304965F
- Not yet done for 1.4.3: an actual admin-elevated install/uninstall pass to `C:\NC_Tool_List` (skipped here to avoid making a system-level change to this machine without confirmation).
- Signature status: still unsigned; code signing remains the real fix for SmartScreen/"Unknown Publisher" — see "보안 PC 대응 판단" 근본 해결책.

### Field test on one secured plant PC (2026-09-04)

- Install succeeded via `NC_Tool_List_Setup_v1.4.3.exe`; the window flashed and closed immediately on launch, but only on this one PC — other PCs tested fine.
- `startup.log` on the affected PC showed only the `Starting NC 공구 리스트 생성기 v1.4.3` line with no exception/traceback recorded, meaning the process died before or during Qt/window init, not from a caught Python exception.
- Windows Event Viewer (`Application` log, exported as evtx) showed:
  - `Application Error` (Id 1000): Faulting application `NC_Tool_List.exe` 1.4.3.0, faulting module `ntdll.dll`, exception code `0xC0000409` (STATUS_STACK_BUFFER_OVERRUN / __fastfail).
  - `Windows Error Reporting` (Id 1001): Fault bucket type 5, Event Name `BEX64`.
- AhnLab V3 was installed on the affected PC but showed no threat/detection record. Tested with the app path excluded from AhnLab, and again with AhnLab real-time protection fully disabled — the exact same crash still occurred both times.
- Conclusion: ruled out AhnLab as the cause. The crash is treated as specific to that one PC's environment (background hooking agent other than AhnLab, or a GPU/graphics driver incompatibility with the bundled software-OpenGL fallback) rather than a defect introduced in v1.4.3 — the app starts cleanly (per `startup.log`) and only this one PC, among those tested, reproduces it.
- Follow-up if this recurs: identify any other security/monitoring agent (keyboard-security, document DRM, asset-management) on the affected PC, and/or test the app in Windows Safe Mode there to isolate a background hook vs. a graphics-driver cause.

### 2026-09-03

- Version: 1.4.2
- Release/build date: 2026-09-03
- Summary: Added a lightweight About popup viewer with application purpose, version, build/creation date, creator, and open source usage.
- Creator displayed: Hwang.seonmun
- Scope: About UI and installer/package only. No unrelated feature changes.
- Open source used: Python, PyQt5, pyqtgraph, NumPy, PyOpenGL, ReportLab, PyInstaller, Inno Setup.
- Installer/package: Recreated `installer/NC_Tool_List_Setup_v1.4.2.exe` from PyInstaller onedir output `dist/NC_Tool_List/NC_Tool_List.exe`.
- Packaging note: Changed from single-file PyInstaller output to onedir output with UPX disabled, matching the TSERP-style deployment structure more closely.
- Installer hardening: Switched installer target to TSERP-style `C:\NC_Tool_List` with no HKLM file association registry writes after security software still removed files during installation.
- C:\\NC_Tool_List install verification: Silent install completed, `C:\NC_Tool_List\NC_Tool_List.exe` and `C:\NC_Tool_List\_internal` were created, and installed app launch passed.
- Verification: Unit tests passed, built app launch passed, installer install/run/uninstall/reinstall passed.
- Installer SHA-256: 4969694A2761CE838AE33D131127FED9B41DAF792ACF574E42C809D62881B18F
- Portable ZIP: Created `installer/NC_Tool_List_Portable_v1.4.2.zip` for no-installer deployment.
- Portable ZIP SHA-256: F13AC4E04F1D4D912B53B9B92D667893DF829924B9CEC1ED8B9AC6F478A9779B
- App SHA-256: 0769E952A85CF2321133FD78F1A0BA5154749FEDA1F016816684A205463AB8D4
- Runtime hardening: Added startup logging, software OpenGL preference, OpenGL viewer fallback, and reduced bundled OpenGL submodules after installed app was reported to exit immediately on secured PCs.
- OpenGL fallback log path: `%LOCALAPPDATA%\NC_Tool_List\startup.log`.
- Signature status: Installer and app executable are unsigned; code signing is still required for maximum SmartScreen/endpoint trust.
