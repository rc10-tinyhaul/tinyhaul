# AGENTS.md

AI 코딩 도구(Claude Code, Codex, Cursor 등)를 위한 작업 지침입니다. 브랜치, 커밋, PR 규칙은 [CONTRIBUTING.md](CONTRIBUTING.md)를 따릅니다.

## 프로젝트

- 주행로봇 Pinky Pro 두 대(트럭)와 로봇팔 OMX 세 대(적재소, 하역장, 충전소)를 하나의 흐름으로 묶는 작은 물류 기지입니다.
- 팔의 일은 모두 모방학습(LeRobot)입니다. 화물 인식, 좌표 기반 집기, 마커 보정은 쓰지 않습니다.
- 트럭과 관제센터의 ROS 2 패키지(`ros/pinky_parking_*`)는 [pinky_parking](https://github.com/rc10-tinyhaul/pinky_parking)에서 가져왔고 이 저장소에서 이어 고칩니다. 로봇팔 제어기의 바탕은 [omx_loading](https://github.com/rc10-tinyhaul/omx_loading)입니다.

## 실행과 확인

Docker 컨테이너 두 개를 씁니다: `ros`(트럭, 시뮬레이션, 관제)와 `arm`(로봇팔, LeRobot). 준비와 구조는 [docs/setup.md](docs/setup.md)에 있습니다.

```bash
./run.sh                                   # 호스트에서. 그래픽을 감지해 컨테이너 셸로 들어감
# 아래는 컨테이너의 /ws 에서
colcon build --symlink-install --packages-up-to $(src/tinyhaul/scripts/ros_packages.sh)
colcon test --packages-select $(src/tinyhaul/scripts/ros_packages.sh test) && colcon test-result
src/tinyhaul/scripts/smoke_test.sh         # 마지막 줄이 "SMOKE TEST PASSED"
```

- 코드를 바꾸면 `colcon test`와 smoke test를 통과시킨 뒤 커밋합니다.
- `./run.sh`는 대화형 셸을 엽니다. 셸 없이 명령 하나를 실행하려면 컨테이너를 띄운 뒤 `exec`를 씁니다. `exec`는 ROS 환경을 불러오지 않으므로 직접 source 합니다(smoke test는 스스로 불러옵니다).

  ```bash
  ./run.sh up
  docker compose exec -T ros bash -c 'source /opt/ros/jazzy/setup.bash && source install/setup.bash && colcon test --packages-select pinky_parking_control'
  docker compose exec -T ros src/tinyhaul/scripts/smoke_test.sh
  ```

- 파이썬 코드 수정은 바로 반영됩니다. 새 파일(launch, 설정, 월드)이나 새 실행 파일을 추가했으면 `colcon build`를 다시 합니다. `docker/ros/Dockerfile`, `package.xml`의 의존성, `tinyhaul.repos`를 바꿨으면 `docker compose build ros`를 실행합니다.
- 컨테이너는 호스트와 네트워크를 공유하지 않습니다. 호스트의 `ros2` 명령으로는 시뮬레이션 토픽이 보이지 않습니다. 실물 트럭용은 `PINKY_NETWORK=host ./run.sh`이고, 이 모드에서는 시뮬레이션을 띄우지 않습니다.
- 파이썬 가상환경이 켜진 셸에서는 colcon 빌드가 실패합니다. 컨테이너 안에서 빌드합니다.
- 컨테이너에서는 `scripts/ros_packages.sh`가 고르는 패키지(`pinky_parking_*`, `loading_ui`)만 빌드하고 시험합니다. `ros/loading_sim`, `loading_bringup`, `loading_lane`은 이미지에 없는 외부 패키지가 필요해 호스트에서 빌드합니다(README). 이 폴더들에 `COLCON_IGNORE`를 넣지 않습니다.
- 로봇팔 쪽은 `./run.sh arm`으로 들어가 `/tinyhaul/arm`에서 `python -m pytest -q`로 확인합니다. 명령은 [arm/README.md](arm/README.md)에 있습니다. `arm/omx_loading/`은 LeRobot 없이 시험이 돌게 유지합니다.
- **`arm/scripts/`의 `teleop.sh`, `record.sh`, `replay.sh`, `rollout.sh`는 팔을 움직입니다.** 스크립트를 시험할 때 그대로 실행하지 않습니다.
- LeRobot이나 ROS 패키지의 버전은 `scripts/setup_lerobot.sh`, `docker/arm/constraints.txt`, `tinyhaul.repos`에서만 바꿉니다.

## 문서

| 문서 | 내용 |
|---|---|
| `docs/prd.md` | 왜 만드는지, 무엇을 만드는지, 성공 기준, 범위 |
| `docs/functional-spec.md` | 기능별 동작, 요구사항 번호와 합격 기준, 우선순위 |
| `docs/trd.md` | 성능 목표, 인터페이스, 안전, 검증 방법 |
| `docs/plan.md` | 기지 배치, 시스템 구조, 일정, 측정, 위험과 대비 |
| `docs/setup.md` | 개발 환경: 준비, 실행, 확인, 폴더 구조 |

- 요구사항 번호(`DCK-4`, `LOD-1` 등)가 그대로 이슈가 됩니다. 작업을 제안할 때는 어느 번호의 일인지부터 밝힙니다.
- 범위에서 뺀 것(PRD 6장)을 다시 넣지 않습니다. 필요해 보이면 사람에게 먼저 묻습니다.
- `docs/scenario.svg`는 `docs/base-visual.html`을 재생해 만든 그림입니다. 손으로 고치지 않습니다.

## 알아 둘 것

- 문서의 숫자에는 출처 표시(`[가정]`, `[확인 필요]`, `[실측]`)를 붙입니다. 실측하지 않은 값을 실측한 것처럼 쓰지 않습니다.
- 특정 PC의 경로, 로봇 주소, 계정, 세션 인계 메모를 저장소에 넣지 않습니다.
- 데이터셋, 가중치, 영상은 저장소에 넣지 않습니다. 외부 서비스에 올리는 명령(`push_to_hub` 등)은 사람의 확인이 필요합니다.
- **실물 로봇을 움직이는 명령은 사람이 확인한 뒤 실행합니다.**
- push, PR 병합, 이슈 생성처럼 밖으로 나가는 작업은 사람의 확인 뒤에 합니다.
