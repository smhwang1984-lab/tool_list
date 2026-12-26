# 선반 솔리드 시뮬레이션 — Windows PC 작업 계획

- 설계와 근거: `PLAN_lathe_solid_sim.md` (권장안 확정 2026-12-25)
- 기준: 데스크톱 v2.9.6 / 안드로이드 v2.3.4 → 목표: **v3.0.0 / v2.4.0**
- W0부터 순서대로 한다. 각 단계의 "확인"이 통과해야 다음으로 간다. 끝난 단계는 `[x]`로 바꾼다.
- 모든 명령은 저장소 루트의 **명령 프롬프트(cmd)** 기준이다. 빌드 가상환경은 저장소 옆 `..\nc_build_venv`로 적었다
  (작업 폴더가 `C:\dev`든 `E:\dev`든 같다).

PC의 Claude Code에는 이렇게 시키면 된다.

> `WORK_PLAN_lathe_solid_pc.md`를 읽고 W0부터 순서대로 진행해 줘. 단계마다 확인을 통과시키고 체크 표시한 뒤 다음으로 가.

---

## [x] W0. 준비

```bat
git_sync.bat
set PY=..\nc_build_venv\Scripts\python.exe
%PY% -c "import manifold3d, numba, numpy; print('ok')"
%PY% -m pytest tests -q
cd tool_list_android && npm install && npm test && cd ..
```

- `manifold3d`가 없으면 `%PY% -m pip install manifold3d==4.0.0`.
- 고치기 전에 실패하는 테스트를 적어 둔다. v2.9.1 기록에는 파일 연결 테스트
  (`test_register_and_unregister_file_associations_round_trip`) 1건이 원래 실패한다고 되어 있다.

**확인**: 고치기 전 통과/실패 수를 적었다.

## [x] W1. 데스크톱 엔진 — 선삭

새 파일 `nc_lathe_mesh.py`, 클래스 `LatheMeshStock`. 기존 `nc_lathe_sim.py`는 고치지 않는다.

- 메서드 모양은 `TurnMillStock`과 같게: `cut_batch, reset, clone, snapshot, snapshot_bytes, restore, any_cut, removed_fraction, extent,
  cell_count, display_mesh(section=...), to_mesh`, 속성 `rapid_cut_warnings, thread_cut_count, resolution`.
- 표시값: `is_lathe=True`, `is_voxel=False`, `heavy=True`, `engine_name='mesh'`, `is_turnmill`은 만들 때 정한다.
- 이동마다 공구 다각형(시작점 + 끝점)의 볼록 껍질을 `CrossSection`으로 만들고 64개씩 모아 뺀다.
- 반경 계산(X 음수, y ≠ 0)은 `LatheStock.cut_batch`의 `R0/R1` 식과 같게 한다.
- **선삭 급속은 깎지 않고 경고만 남긴다.** 접촉 면적 기준은 `RAPID_HIT_MIN_AREA`를 쓴다.
- 나사는 `LatheStock._cut_thread`와 같은 위치 · 각도 · 높이의 V홈 단면을 뺀다.
- 원주 분할은 0.005 mm를 만족할 때까지 올린다. `nc_sim_mesh.circle_segments`는 160에서 잘리므로 상한을 따로 둔다.
- 원형(R) 인서트는 솔리드용 단면만 더 잘게 만든다(기존 `insert_polygon` 결과는 그대로).
- 단면의 변마다 깎은 공구 색을 기록한다.

**확인** `tests/test_nc_lathe_mesh.py`: 원통 · 홈 · 내경 체적이 이론값과 0.05% 이내, 0.02 mm 격자와 0.05% 이내, 나사 홈 수 일치,
급속은 체적이 줄지 않고 경고만 남음, 스냅샷 복원, 취소.

## [x] W2. 데스크톱 엔진 — 턴밀

- 단면을 `Manifold.revolve`로 돌린다. 좌표는 월드 `(x, y, z) = (기계 Z, r sin, r cos)`로 맞춘다.
- 스윕은 `nc_sim_mesh.ToolSolid`와 `MeshStock._sweep`을 다시 쓴다. C축 회전으로 축이 바뀌는 이동도 이 함수가 나눠 처리한다.
- **턴밀 급속은 소재를 깎는다**(지금 `TurnMillStock`과 같은 규칙). 빼먹으면 O1699에서 체적이 3% 달라진다.
- **Z 방향으로 나눠** 128개 안팎씩 바로 뺀다. 스윕을 전부 만들어 두면 메모리가 넘친다(실험에서 강제 종료됨).
- 턴밀 뒤의 선삭은 새로 깎인 단면만 회전체로 만들어 뺀다.

**확인**: O4811 · O4812 · O2222 · O4006 · O1699를 `TurnMillStock`과 비교한다. 복셀 0.305 mm는 그 자체 오차가 6%까지 나므로
0.2 mm 이하로 비교하고 1% 이내인지 본다. `TurnMill_Test.nc`는 메모리 부족 없이 끝나고 취소가 된다.
NC는 `tool_list_android\tests\fixtures`에 있다.

## [x] W3. 데스크톱 엔진 — 표시와 STL

- 색: 공구별 / 단색 / 깊이(반경 기준). 회전면은 (Z, 반경)으로 가까운 단면 변의 색을 찾고, 턴밀 면은 원본 ID로 찾는다.
- 단면 보기(3/4 · 반 · 전체): 솔리드를 잘라 그리고 잘린 면은 `CAP_COLOR`로 칠한다. 버전 + 단면 방식으로 캐시한다.
- Z로 나눈 경계면은 화면에 보이지 않게 한다.
- `to_mesh`는 단면 보기와 상관없이 전체 형상을 합쳐 돌려준다.

**확인**: 단면 3종에서 메쉬가 나온다. STL 체적 = 소재 체적이고 닫힌 솔리드다.

## [x] W4. 데스크톱 화면 연결 — `nc_viewer_widget.py`

| 위치 | 할 일 |
|---|---|
| `LatheStockDialog` | 묶음 머리글 목록. 선반 CPU 키는 `자동, 0.02, 0.05, 0.1, 0.2`(밀링의 `SIM_RES_CPU_KEYS`에는 0.02가 없으니 따로 둔다) |
| `_save_settings` / `_load_settings` | 글자 대신 키로 저장. 예전 값 `0.05` 등은 그대로 읽는다 |
| 품질 | 솔리드를 고르면 흐리게(`StockDialog._on_resolution_changed`와 같음) |
| STL 버튼 | `STL 내보내기...` 테두리 버튼. `StockDialog._export_stl` 재사용, 솔리드가 아니면 흐리게 |
| `_apply_lathe_stock_spec` | `mesh:ultra`면 `LatheMeshStock` 생성. 지금은 `float(resolution)`이라 키를 그대로 넘기면 오류가 난다 |
| 소재 자동 재생성(`_rebuild_sim_nodes` 끝) | `self.sim_resolution`(숫자)을 넘기고 있다. 고른 키를 기억해 넘기지 않으면 **프로그램을 바꿀 때 솔리드가 풀린다** |
| `_SimJob.run` | `wants_axes` 분기가 `is_lathe`보다 먼저라 `seg['tilt']`를 찾는다. 새 클래스에 `wants_axes`를 두지 않는다 |
| `sim_engine_info_text` | 솔리드 정보 줄은 이미 있다(`engine_name == 'mesh'`, `triangle_count()` 필요). 선반 격자 엔진의 정보도 확인 |
| `_refresh_lathe_status_text` | 솔리드일 때 "3D 복셀로 계산" 문구를 솔리드 안내로 바꾼다 |
| `export_stock_stl` | `is_lathe` 차단을 솔리드가 아닐 때만으로 좁힌다 |

`NC_Tool_List.spec`의 hiddenimports에 `'nc_lathe_mesh'`를 넣는다. 새 라이브러리는 없으므로 오픈소스 고지는 그대로다.

**확인**: `tests/test_nc_lathe_viewer.py`에 고르기 · 저장/복원 · 프로그램 교체 뒤 솔리드 유지 · STL · 라이브러리 없음 테스트 추가.
기존 테스트의 `setCurrentText('0.1')`은 목록 글자가 바뀌면 키로 고르게 고친다. `%PY% -m pytest tests -q` 통과.
앱을 직접 띄워 O4812로 목록 · 단면 · 색 · STL · 재생을 눈으로 본다.

## [x] W5. 안드로이드 — `tool_list_android/src`

| 파일 | 할 일 |
|---|---|
| 새 `sim/latheMeshStock.ts` | W1~W3을 같은 식으로 옮긴다. WASM 객체는 `delete()`로 직접 놓는다(스냅샷이 쥔 것은 남긴다) |
| `sim/simEngine.ts` | `makeStock`이 선반이면 `meshRequest`를 보기 전에 돌아간다. 선반 분기 안에서 솔리드를 고른다. `engineOf`, `status`, `refreshMesh`(단면 전달), `disposeStock`도 새 클래스를 다룬다 |
| `ui/latheStockDialog.ts` | `resolutionKeys.ts`의 묶음을 쓰되 GPU 묶음은 빼고 0.02를 넣는다. `apply`가 숫자만 받으므로 `SimResolution`으로 넓힌다 |
| `ui/latheStockDialog.ts` 상태 줄 | 엔진 · 오차 · 삼각형 수, 라이브러리 오류를 보인다 |
| `viewer/simLayer.ts` `exportStl` | 지금은 **화면 메쉬를 그대로 저장해 3/4로 잘린 STL이 나온다**. 솔리드면 엔진에서 전체 형상을 받아 저장한다 |

- 메모리가 모자라거나 계산이 실패하면 이유를 알리고 기본 엔진으로 돌아간다.

**확인**: `npm test`와 `npm run build` 통과.

## [x] W6. 골든

- 새 `tool_list_android\tools\golden\export_lathe_mesh.py` → 결과는 **새 폴더** `tests\golden\lathe_mesh`에 쓴다.
  `export_lathe.py`는 `golden\lathe` 폴더를 비우고 쓰므로 섞으면 지워진다.
- 담을 것: 체적, 공구 색별 면적, 단면 꼭짓점, 급속 경고, 나사 수.
- 안드로이드 테스트 `latheMeshStock.test.ts`: 체적 차이 0.01% 이내.
- 기존 골든은 다시 뽑아도 바뀌지 않아야 한다. PC에 저장된 급속 속도 때문에 속도 값만 달라진 골든은 되돌린다(v2.9.1 기록).
- 데스크톱 코드를 커밋한 뒤 그 커밋 번호를 `tests\golden\SOURCE_REV`에 적는다.

**확인**: `git diff --stat tool_list_android/tests/golden`에 새 폴더와 `SOURCE_REV`만 있다.

결과: 원호 · C축 분할을 함께 고쳐서 선반 toolpath · lathe 골든도 바뀌었다(의도한 변경). 밀링 골든은 그대로다.

## [x] W7. 버전과 기록

```bat
%PY% bump_version.py --set 3.0.0
cd tool_list_android && npm run bump -- --minor && cd ..
```

- `ABOUT_RELEASE_INSTRUCTIONS.md`와 `tool_list_android\ANDROID_PLAN.md`에 서로의 버전을 적는다.
- 도움말의 선반 소재 설명을 고친다.

**확인**: `%PY% bump_version.py --check`, 안드로이드 `npm run bump -- --check`가 일치, 양쪽 테스트 통과.

## [x] W8. 빌드

```bat
%PY% -m PyInstaller --noconfirm --clean NC_Tool_List.spec
ISCC.exe NC_Tool_List.iss
tool_list_android\build_release.bat
```

- `ISCC.exe`가 PATH에 없으면 Inno Setup 설치 폴더의 것을 쓴다.
- APK는 JDK 21이 필요하다. 시스템 `JAVA_HOME`이 JDK 25면 Gradle이 실패하니 먼저 `set JAVA_HOME=<작업 폴더>\jdk-21`.
- `installer\`와 `tool_list_android\out\`에는 최신 빌드만 남긴다. SHA-256을 버전 기록에 적는다.

**확인**: 설치본 앱이 켜지고 선반 솔리드 항목이 활성이다(`manifold3d`가 빌드에 들어갔다는 뜻). APK는 이전 버전 위에 설치된다.

## [ ] W9. 실제 확인 (PC 완료, 휴대폰·CAD·실제 프로그램은 사용자 확인 대기)

| 확인 | PC | 휴대폰 |
|---|---|---|
| O4812 솔리드 계산 시간 | 5초 | |
| O1699 솔리드 계산 시간 | 6초(다른 작업과 겹치면 19초) | |
| `TurnMill_Test.nc` 시간 · 취소 · 메모리 | 145초 · 취소 됨 · 최대 0.17 GB | |
| 단면 3종, 공구별 색 | 됨(O4812) | |
| STL을 CAD로 열기 | 사용자 확인 필요(닫힌 솔리드·체적은 시험으로 확인) | |
| 실제 가공 프로그램 1개 | 사용자 확인 필요 | |

클라우드 실험에서 `TurnMill_Test.nc`는 약 9분 이상으로 추정했다. 휴대폰은 재지 못했으니 이 표가 첫 실측이다.

## [x] W10. Git

```bat
git add -A
git status
git_publish.bat "v3.0.0 / 안드로이드 v2.4.0: 선반 초고정밀(솔리드) 시뮬레이션"
```

- `git status`에 `*.pem`, `*.lic`, `*.jks`, `keystore.properties`, `license_server/data/`가 보이면 멈춘다.
- `git_publish.bat`이 `master` 병합, push, 기본 브랜치 맞추기까지 한다.

## 이번에 하지 않는 것

- 선반 GPU 엔진
- (v3.0.2에서 완료) 밀링 경로 원호의 분할 오차 0.05 → 0.005 mm(선반 원호 · C축은 2026-12-26 사용자 요청으로 이번에 넣었다)
- G41/G42 인선 R 보정, 나사 나선 형상
