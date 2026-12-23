# AGENTS.md

AI 코딩 도구(Claude Code, Codex, Cursor 등)를 위한 작업 지침입니다. 브랜치, 커밋, PR 규칙은 [CONTRIBUTING.md](CONTRIBUTING.md)를 따릅니다.

## 프로젝트

- 주행로봇 Pinky Pro 두 대(트럭)와 로봇팔 OMX 세 대(적재소, 하역장, 충전소)를 하나의 흐름으로 묶는 작은 물류 기지입니다.
- 팔의 일은 모두 모방학습(LeRobot)입니다. 화물 인식, 좌표 기반 집기, 마커 보정은 쓰지 않습니다.
- ROS 2 패키지는 `ros/`에 있습니다: 가상 환경(`loading_sim`), 전체 런처와 지도(`loading_bringup`), 조종판(`loading_ui`), 차선 카메라(`loading_lane`), 임무 관리자(`tinyhaul_mission`), 관제 화면(`tinyhaul_control`). 실물 로봇팔 코드는 `arm/`에 있고 ROS를 쓰지 않습니다.
- 임무 관리자(`tinyhaul_mission`)는 조종판(`loading_ui`) 안에 넣지 않습니다([기술 요구사항](docs/trd.md) 3.4절). 상차·하차 같은 자리 작업은 순서를 새로 짜지 않고 그 패키지의 `StationStep`에 붙입니다(패키지 README의 "자기 단계를 붙이는 방법").
- 관제 화면(`tinyhaul_control`)은 운영자가 주문을 넣고 지켜보는 브라우저 화면이고, 조종판(`loading_ui`)은 각자 로봇을 손으로 움직여 보는 디버깅 도구입니다. 주문·임무·전체 정지 같은 운영 기능은 조종판이 아니라 관제 화면에 넣습니다. 화면 파일(`web/`)은 빌드 없이 그대로 쓰고 외부 주소(CDN, 글꼴)를 부르지 않습니다.

## 실행과 확인

Docker 컨테이너 두 개를 씁니다: `ros`(시뮬레이션, 주행, 조종판)와 `arm`(로봇팔, LeRobot). 준비와 구조는 [docs/setup.md](docs/setup.md)에 있습니다.

```bash
./run.sh                    # 호스트에서. 그래픽을 감지해 ros 컨테이너의 셸(/ws)로 들어감
scripts/check.sh            # 호스트에서. 컨테이너에서 빌드하고 시험을 돌려 "CHECK PASSED" 한 줄을 냄
```

- **확인은 push 하기 전에 한 번 합니다.** 커밋마다 돌리지 않습니다. `scripts/check.sh`는 결과 한 줄만 내고 전체 기록은 파일에 남기므로, 기록을 화면에 쏟는 `colcon build`·`colcon test`를 직접 돌리지 않고 이 스크립트를 씁니다.
- 빌드와 시험으로 잡히지 않는 것(launch, 월드, 모델)을 고쳤으면 사람이 `./run.sh sim`으로 띄워 봅니다. 창이 뜨는 명령이라 AI 도구가 확인 삼아 띄우지 않습니다.
- 컨테이너에서 직접 빌드할 때는 범위를 줍니다: `colcon build --symlink-install --packages-up-to $(colcon list --names-only --base-paths src/tinyhaul/ros)`. 외부 저장소에 쓰지 않는 패키지가 있어 전체 빌드는 실패합니다.
- `./run.sh`는 대화형 셸을 엽니다. 셸 없이 명령 하나를 실행하려면 `./run.sh up` 뒤에 `docker compose exec -T ros bash -c 'source /opt/ros/jazzy/setup.bash && source install/setup.bash && <명령>'`을 씁니다.
- 파이썬 코드 수정은 바로 반영됩니다. 새 파일(launch, 설정, 월드)이나 새 실행 파일을 추가했으면 다시 빌드합니다. `docker/ros/Dockerfile`, `package.xml`의 의존성, `tinyhaul.repos`를 바꿨으면 `docker compose build ros`를 실행합니다.
- 컨테이너는 호스트와 네트워크를 공유하지 않습니다. 호스트의 `ros2` 명령으로는 시뮬레이션 토픽이 보이지 않습니다. 실물 트럭용은 `TINYHAUL_NETWORK=host ./run.sh`이고, 이 모드에서는 시뮬레이션을 띄우지 않습니다.
- 파이썬 가상환경이 켜진 셸에서는 colcon 빌드가 실패합니다. 컨테이너 안에서 빌드합니다.
- 로봇팔 쪽은 `./run.sh arm`으로 들어가 `/tinyhaul/arm`에서 `python -m pytest -q`로 확인합니다. 명령은 [arm/README.md](arm/README.md)에 있습니다. `arm/omx_loading/`은 LeRobot 없이 시험이 돌게 유지합니다.
- **`arm/scripts/`의 `teleop.sh`, `record.sh`, `replay.sh`, `rollout.sh`, `park.py`(`--save` 없이)와 `omx-station --executor policy`(`--dry-run` 없이)는 팔을 움직입니다.** 스크립트를 시험할 때 그대로 실행하지 않습니다. 정책 실행기의 순서는 `--dry-run`이나 가짜 명령(`arm/tests/test_policy_executor.py`)으로 봅니다.
- LeRobot이나 ROS 패키지의 버전은 `scripts/setup_lerobot.sh`, `docker/arm/constraints.txt`, `tinyhaul.repos`에서만 바꿉니다.

## 문서

| 문서 | 내용 |
|---|---|
| `docs/prd.md` | 왜 만드는지, 무엇을 만드는지, 성공 기준, 범위 |
| `docs/functional-spec.md` | 기능별 동작, 요구사항 번호와 합격 기준, 우선순위 |
| `docs/trd.md` | 성능 목표, 인터페이스, 안전, 검증 방법 |
| `docs/plan.md` | 기지 배치, 시스템 구조, 일정, 측정, 위험과 대비 |
| `docs/setup.md` | 개발 환경: 준비, 실행, 확인, 폴더 구조 |

- 코드를 바꾸면 그 내용이 적힌 문서를 같은 PR에서 함께 고치고, 고친 문서를 PR에 적습니다(CONTRIBUTING.md의 "문서"). 시나리오, 범위, 목표 수치를 바꾸기 전에 사람에게 묻고, 바꾸기로 했으면 관련 문서와 그림을 같은 PR에서 모두 고친 뒤 PR 초안의 "시나리오·범위 변경"에 적습니다.
- 한 내용은 한 문서에만 적습니다. 다른 문서에 같은 내용을 다시 쓰지 말고 그 절을 가리킵니다.
- 요구사항 번호(`DCK-4`, `LOD-1` 등)가 그대로 이슈가 됩니다. 작업을 제안할 때는 어느 번호의 일인지부터 밝힙니다.
- 다른 사람의 코드(문서가 아니고, `git log --follow -- <파일>`에 다른 작성자가 있는 파일)를 고쳤으면 PR 초안의 "다른 사람의 코드를 고친 곳"에 그 사람을 `@아이디`로 부르고 파일과 이유를 적습니다. 검토자는 지정하지 않고, 올린 사람이 병합합니다(CONTRIBUTING.md의 "PR").
- 커밋 본문 마지막 줄에 `Refs #번호`로 이슈를 적고, PR 초안에는 `Closes #번호`를 넣습니다. 이슈가 없거나 닫혀 있을 때의 처리는 CONTRIBUTING.md의 "이슈"에 있습니다. 맞는 이슈를 모르면 사람에게 묻고, 번호를 지어내지 않습니다.
- 범위에서 뺀 것(PRD 6장)을 다시 넣지 않습니다. 필요해 보이면 사람에게 먼저 묻습니다.
- `docs/scenario.svg`는 `scripts/make_scenario.js`가 `docs/base-visual.html`을 재생해 만든 그림입니다. 손으로 고치지 않고, 애니메이션을 고친 뒤 `node scripts/make_scenario.js`로 다시 만듭니다(Node.js가 없으면 `gjs`로도 실행됩니다).
- `docs/base-visual.html`의 좌표는 `ros/loading_sim/config/base.yaml`의 값을 옮겨 적은 것입니다(그림 단위 = mm × 0.75). 배치를 고치면 애니메이션도 함께 고칩니다.
- 기지의 치수 도면(`docs/base-plan.svg`), 바닥 그림과 Nav2 지도(`ros/loading_bringup/maps/base.*`), 월드(`ros/loading_sim/worlds/base.sdf`)는 `scripts/make_base.py`가 `ros/loading_sim/config/base.yaml`에서 만듭니다. 손으로 고치지 않고, 배치를 고친 뒤 다시 생성합니다.

## 알아 둘 것

- 문서의 숫자에는 출처 표시(`[가정]`, `[확인 필요]`, `[실측]`)를 붙입니다. 실측하지 않은 값을 실측한 것처럼 쓰지 않습니다.
- 특정 PC의 경로, 로봇 주소, 계정, 세션 인계 메모를 저장소에 넣지 않습니다.
- 데이터셋, 가중치, 영상은 저장소에 넣지 않습니다. 외부 서비스에 올리는 명령(`push_to_hub` 등)은 사람의 확인이 필요합니다.
- **실물 로봇을 움직이는 명령은 사람이 확인한 뒤 실행합니다.**
- push, PR 병합, 이슈 생성처럼 밖으로 나가는 작업은 사람의 확인 뒤에 합니다. 이슈로 남길 것을 찾으면 제목과 본문 초안을 보여 주고, 사람이 확인한 뒤에 만듭니다.
