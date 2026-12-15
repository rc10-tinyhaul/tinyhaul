# 개발 환경

팀원이 모두 같은 환경에서 개발하도록 ROS 쪽은 Docker 컨테이너에서 돌립니다. PC에 ROS를 따로 설치하지 않습니다.

| 환경 | 쓰임 | 상태 |
|---|---|---|
| `ros` 컨테이너 | 트럭 주행, 시뮬레이션, 임무 관리자, 관제 화면 | 이 문서 |
| `arm` 컨테이너 | 로봇팔 수집·학습·제어기 (LeRobot) | 준비 중 |

## 1. 준비

- Ubuntu 24.04를 권합니다 `[확인 필요: 다른 배포판에서는 돌려 보지 않았습니다]`.
- [Docker Engine](https://docs.docker.com/engine/install/ubuntu/)과 Compose 플러그인을 설치하고, 사용자를 `docker` 그룹에 넣습니다.

  ```bash
  sudo usermod -aG docker $USER    # 그 뒤 로그아웃하고 다시 로그인
  ```

- NVIDIA GPU가 있으면 드라이버가 동작해야 합니다(`nvidia-smi`). NVIDIA Container Toolkit은 `run.sh`가 없을 때 설치할지 묻습니다.
- 디스크는 이미지에 약 8 GB가 듭니다.

## 2. 실행

```bash
git clone -b dev https://github.com/rc10-tinyhaul/tinyhaul.git
cd tinyhaul
./run.sh
```

- 처음에는 이미지를 빌드합니다(수 분). 끝나면 컨테이너의 셸(`/ws`)에 들어갑니다.
- 터미널이 더 필요하면 새 터미널에서 `./run.sh`를 다시 실행합니다. 같은 컨테이너에 들어갑니다.

| 명령 | 하는 일 |
|---|---|
| `./run.sh` | 컨테이너를 띄우고 셸로 들어감 |
| `./run.sh up` | 컨테이너만 띄움 |
| `./run.sh down` | 종료 |
| `./run.sh check` | 감지한 그래픽과 고를 설정을 출력 |

- 그래픽은 `run.sh`가 감지합니다(NVIDIA, Intel·AMD, CPU). 직접 고르려면 `TINYHAUL_GPU=nvidia|intel|cpu ./run.sh`입니다.
- 관제 화면은 호스트 브라우저에서 `http://localhost:8080`입니다. 포트가 겹치면 `CONTROL_PORT=8081 ./run.sh up`으로 바꿉니다.

## 3. 눈으로 보기

터미널 두 개에서 각각 `./run.sh`로 들어가 실행합니다.

```bash
ros2 launch pinky_parking_bringup sim.launch.py              # 터미널 1: Gazebo 창, 트럭 두 대, Nav2
ros2 launch pinky_parking_control ui.launch.py               # 터미널 2: 화면 (기본은 웹 관제)
```

화면은 둘 중 하나를 고릅니다. 둘 다 트럭에 속도 명령을 내므로 함께 띄우지 않습니다.

| | 웹 관제 (`ui:=web`, 기본) | PyQt 조종판 (`ui:=qt`) |
|---|---|---|
| 쓰임 | 팀이 함께 보는 화면, 시연 | 혼자 쓰는 디버깅 도구 |
| 여는 곳 | 브라우저 `http://localhost:8080` | 컨테이너가 띄우는 창 |
| 할 수 있는 것 | 시나리오, 목적지 주행, 주차, 직접 운전, 상태 | 방향 버튼, 위치, 카메라, 비상 정지 |
| 여러 명 | 서버를 띄운 PC의 주소로 다른 PC에서 접속 `[확인 필요]` | 한 명 |

- 웹 관제는 서버 하나가 트럭에 붙고 로봇마다 작업을 하나만 받습니다. 시뮬레이션에서는 각자 자기 PC의 서버를 보고, 실물에서는 서버를 띄운 PC 한 대에 나머지가 브라우저로 접속합니다.
- 조종판(`ros/loading_ui`)은 트럭마다 `ROS_DOMAIN_ID`를 받아 직접 붙습니다. `ui:=qt`로 띄우면 `robots.yaml`의 도메인(11, 12)이 연결 설정에 들어가므로 따로 넣지 않습니다. 지도 그림과 Nav2 목적지는 적재소 가상 환경(`loading_bringup`)에서만 나옵니다.

- 호스트 브라우저에서 `http://localhost:8080`을 엽니다. 두 대가 "준비"가 되면(20초쯤) 시나리오 단계를 눌러 움직여 봅니다.
- 1단계(주차 구역에서 시작)는 트럭이 이미 칸에 서 있어 움직임 없이 끝납니다. 2단계부터 움직입니다.
- 서 있는 동안 "위치 미확인"이 나오는 것은 정상입니다. 위치 추정은 트럭이 움직일 때 새 값을 냅니다.
- Gazebo 창은 닫아도 시뮬레이션이 계속 돕니다. 다시 열려면 `./run.sh`로 들어가 `gz sim -g`를 실행합니다.
- 끄려면 터미널 1에서 `Ctrl + C`입니다. Gazebo 서버와 창도 함께 꺼집니다.
- 카메라 영상이 필요하면 `camera:=true`를 붙입니다. 무거워서 기본은 꺼져 있습니다.
- 화면이 버거운 PC에서는 `gui:=false`로 Gazebo 창 없이 띄우고 관제 화면만 봅니다.

## 4. 확인

컨테이너의 `/ws`에서 실행합니다.

```bash
colcon build --symlink-install --packages-up-to $(src/tinyhaul/scripts/ros_packages.sh)
colcon test --packages-select $(src/tinyhaul/scripts/ros_packages.sh test) && colcon test-result
src/tinyhaul/scripts/smoke_test.sh        # 마지막 줄이 "SMOKE TEST PASSED"
```

- smoke test는 화면 없이 시뮬레이션을 띄워 트럭 두 대를 움직입니다. 지금은 2차 경기장의 출차·주행·주차를 검사하고, 가상 로봇팔이 생기면 임무 한 바퀴로 바꿉니다(기능명세 INT-3).
- 실패하면 실패한 단계가 나오고 로그는 컨테이너의 `/tmp/pinky_smoke/`에 있습니다.

## 5. 구조

```
tinyhaul/               컨테이너의 /ws/src/tinyhaul 에 연결됩니다
├── ros/                ROS 2 패키지
├── scripts/            smoke test, 실물 연결, 측정 도구
├── docker/ros/         이미지 정의
├── compose*.yaml       컨테이너 설정
├── tinyhaul.repos      이미지에 넣는 외부 저장소와 고정한 버전
├── loading.repos       적재소 가상 환경이 기대는 외부 저장소 (호스트 빌드용)
└── run.sh
```

- 저장소 폴더가 컨테이너에 연결되어 있어, 호스트의 편집기로 고친 코드가 바로 반영되고 저장한 지도와 기록(`logs/`)이 호스트에 남습니다.
- `/ws/build`와 `/ws/install`은 컨테이너 안에만 있습니다. `./run.sh down` 뒤에는 이미지를 빌드했을 때의 상태로 돌아가므로, 새 파일(launch, 설정, 월드)이나 새 실행 파일을 추가했으면 `colcon build`를 다시 합니다. 파이썬 코드 수정은 빌드 없이 반영됩니다.
- `docker/ros/Dockerfile`, `package.xml`의 의존성, `tinyhaul.repos`를 바꿨으면 이미지를 다시 빌드합니다.

  ```bash
  ./run.sh down && docker compose build ros
  ```

- 트럭과 관제의 ROS 2 패키지는 2차 프로젝트 [pinky_parking](https://github.com/rc10-tinyhaul/pinky_parking)에서 가져왔고 이름(`pinky_parking_*`)을 그대로 씁니다.
- 컨테이너에서 빌드하고 시험하는 패키지는 `scripts/ros_packages.sh`가 고릅니다: `pinky_parking_*`와 조종판 `loading_ui`입니다. 적재소 가상 환경(`ros/loading_sim`, `loading_bringup`, `loading_lane`)은 이미지에 없는 외부 패키지(`loading.repos`)가 필요해 호스트에서 빌드합니다. 순서는 [README](../README.md)의 "적재소 가상 환경 빌드하기"에 있습니다.

## 6. 네트워크

| 모드 | 실행 | 쓰임 |
|---|---|---|
| 격리 (기본) | `./run.sh` | 시뮬레이션. ROS 2 통신이 컨테이너 안에만 머물러 같은 와이파이의 실물 로봇과 섞이지 않습니다 |
| 호스트 | `PINKY_NETWORK=host ./run.sh` | 실물 트럭. 이 모드에서는 시뮬레이션을 띄우지 않습니다 |

- 호스트의 `ros2` 명령으로는 격리 모드의 토픽이 보이지 않습니다. 모든 터미널은 `./run.sh`로 같은 컨테이너에 들어갑니다.
- 모드를 바꾸려면 `./run.sh down` 뒤에 다시 띄웁니다.
- 실물 트럭을 켜는 순서는 `scripts/real_up.sh`의 머리말에 있고, 자세한 절차는 2차의 [실물 로봇 문서](https://github.com/rc10-tinyhaul/pinky_parking/blob/main/docs/real_robot.md)에 있습니다(그 문서의 경로는 2차 저장소 기준입니다). **실물 로봇을 움직이는 명령은 사람이 확인한 뒤 실행합니다.**

## 7. 문제가 생기면

| 증상 | 확인할 것 |
|---|---|
| `docker 에 접속할 수 없습니다` | `docker` 그룹에 넣은 뒤 다시 로그인했는지 |
| Gazebo·RViz 창이 뜨지 않음 | 호스트 터미널의 `echo $DISPLAY`가 비어 있지 않은지. 원격 접속(SSH)에서는 창이 뜨지 않습니다 |
| 한 대만 "준비"가 되고 다른 한 대는 Nav2가 켜지다 멈춤 | PC가 버거운 것입니다. 시뮬레이션을 끄고 `camera:=false`(기본), `nav_delay:=25.0`으로 다시 띄웁니다. 그래도 되면 `gui:=false` |
| 시뮬레이션을 다시 띄웠더니 주행이 실패하거나 시간이 이상함 | 앞선 Gazebo가 남아 있을 수 있습니다. 컨테이너에서 `pgrep -af "gz sim"`으로 확인하고 남은 것을 끕니다. 그래도 이상하면 `./run.sh down` 뒤 다시 띄웁니다 |
| 관제 화면에 "로봇 응답 없음" | 시뮬레이션(터미널 1)이 꺼진 것입니다. 다시 띄우면 관제 서버는 그대로 둬도 다시 붙습니다. 하던 작업은 "Nav2 가 꺼졌습니다"로 끝나 있습니다 |
| 창이 깨지거나 매우 느림 | `./run.sh check`로 고른 그래픽을 보고 `TINYHAUL_GPU=cpu`로 바꿔 비교 |
| 커널 업데이트 뒤 NVIDIA가 동작하지 않음 | 호스트의 `nvidia-smi`. 드라이버 문제는 컨테이너가 해결하지 못합니다. 드라이버를 다시 설치하거나 이전 커널로 부팅합니다 |
| 포트 8080이 이미 쓰임 | 2차의 `pinky_parking` 컨테이너가 떠 있는지. `CONTROL_PORT`로 바꿉니다 |
| `colcon build`가 `catkin_pkg` 오류로 실패 | 파이썬 가상환경이 켜진 셸입니다. 컨테이너 안에서 빌드합니다 |
