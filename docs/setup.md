# 개발 환경

팀원이 모두 같은 환경에서 개발하도록 Docker 컨테이너 두 개를 씁니다. PC에 ROS나 LeRobot을 따로 설치하지 않습니다.

| 환경 | 쓰임 | 들어가기 |
|---|---|---|
| `ros` | 트럭과 로봇팔의 시뮬레이션, 주행, 조종판 (ROS 2 Jazzy, Gazebo, Nav2) | `./run.sh` |
| `arm` | 로봇팔 조종·기록·학습·제어기 (LeRobot 0.7.1) | `./run.sh arm` |

두 환경은 서로의 패키지를 설치하지 않고 HTTP로만 주고받습니다([기술 요구사항](trd.md) 5장). 자기 일에 필요한 쪽만 띄우면 됩니다.

## 1. 준비

- Ubuntu 24.04를 권합니다 `[확인 필요: 다른 배포판에서는 돌려 보지 않았습니다]`.
- [Docker Engine](https://docs.docker.com/engine/install/ubuntu/)과 Compose 플러그인을 설치하고, 사용자를 `docker` 그룹에 넣습니다.

  ```bash
  sudo usermod -aG docker $USER    # 그 뒤 로그아웃하고 다시 로그인
  ```

- NVIDIA GPU가 있으면 드라이버가 동작해야 합니다(`nvidia-smi`).
- 나머지 준비는 스크립트가 빠진 것을 보여 주고 하나씩 물어 가며 합니다(sudo 필요). `check`를 붙이면 보여 주기만 합니다.

  ```bash
  scripts/setup_host.sh
  ```

  | 항목 | 필요한 PC |
  |---|---|
  | `docker` 그룹 | 모두 |
  | 팔 제어 보드의 권한 규칙 (udev) | 로봇팔을 꽂는 PC |
  | NVIDIA Container Toolkit | NVIDIA GPU가 있는 PC |

- 디스크는 `ros` 이미지에 약 9 GB, `arm` 이미지에 약 12 GB가 듭니다.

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
| `./run.sh` | `ros` 컨테이너를 띄우고 셸로 들어감 |
| `./run.sh arm` | `arm` 컨테이너를 띄우고 셸로 들어감 |
| `./run.sh sim [옵션]` | `ros` 컨테이너를 띄우고 시뮬레이션과 조종판까지 실행 (3장) |
| `./run.sh [ros\|arm] up` | 컨테이너만 띄움 |
| `./run.sh [ros\|arm] down` | 종료. 이름을 적지 않으면 둘 다 |
| `./run.sh check` | 감지한 그래픽, 고를 설정, 버전을 출력 |

- **PC끼리 환경이 같은지는 `./run.sh check`의 버전 줄을 비교합니다.** 컨테이너가 떠 있으면 그 안에서 읽은 버전도 나옵니다.

- 그래픽은 `run.sh`가 감지합니다(NVIDIA, Intel·AMD, CPU). 직접 고르려면 `TINYHAUL_GPU=nvidia|intel|cpu ./run.sh`입니다.

## 3. 눈으로 보기 (ros)

호스트에서 한 번에 띄웁니다.

```bash
./run.sh sim              # Gazebo 창 + 조종판
./run.sh sim nav:=true    # 트럭 두 대에 Nav2 를 더함
```

`./run.sh sim`은 컨테이너를 띄우고 그 안에서 `ros2 launch loading_bringup loading.launch.py`를 실행합니다. 뒤에 적은 옵션은 launch에 그대로 넘어갑니다. `./run.sh`로 들어간 셸에서 이 launch 명령을 직접 실행해도 같습니다.

- Gazebo에 적재소(OMX 두 대), 트럭 두 대(pinky1은 트레일러를 끕니다)가 뜨고, 조종판(PyQt 창)이 함께 열립니다.
- 조종판에서 트럭을 방향 버튼으로 움직이고, 팔의 자세와 그리퍼를 조종하고, 카메라를 봅니다. `nav:=true`이면 목적지를 골라 보낼 수 있습니다. 화면의 각 부분은 [ros/loading_ui/README.md](../ros/loading_ui/README.md)에 있습니다.
- 관제 화면은 `./run.sh sim nav:=true mission:=true control:=true`로 띄우고 호스트의 브라우저에서 `http://localhost:8080`을 엽니다. 포트를 바꾸려면 컨테이너를 띄우기 전에 `CONTROL_PORT=8081`처럼 줍니다. 이 포트는 `compose.yaml`에 있어, 예전에 띄운 컨테이너가 있으면 `docker compose down` 뒤에 다시 띄워야 열립니다.
- 옵션(`gui`, `rviz`, `lane`, `nav` 등)과 실물 모드(`sim:=false`)는 [ros/loading_bringup/README.md](../ros/loading_bringup/README.md)에 있습니다.
- **조종판 창을 닫으면 시뮬레이션이 모두 꺼집니다.** 터미널에서 `Ctrl + C`를 누르거나 터미널을 닫아도 같습니다. Gazebo가 종료 신호에 늦게 반응해 다 꺼지기까지 20초쯤 걸립니다 `[실측]`. Gazebo 창만 닫으면 창만 닫히고 시뮬레이션은 계속 돕니다. 컨테이너는 남으며, 끄려면 `./run.sh down`입니다.
- `./run.sh sim`은 끝날 때 남은 Gazebo를 정리합니다. 셸에서 launch를 직접 실행했는데 Gazebo가 남으면 8장을 봅니다.
- 시뮬레이션은 각자 자기 PC의 컨테이너에서 돕니다. 조종판은 한 사람이 쓰는 화면이라, 실물에서는 조종판을 띄운 PC 한 대에서 조작합니다.

## 4. 확인 (ros)

push 하기 전에 호스트에서 실행합니다.

```bash
scripts/check.sh          # 마지막 줄이 "CHECK PASSED"
```

- 이 저장소의 ROS 2 패키지(`ros/`)를 컨테이너에서 빌드하고 시험(`colcon test`)을 돌립니다. 화면에는 결과 한 줄만 나오고, 실패하면 오류의 끝부분이 나옵니다. 전체 기록은 컨테이너의 `/tmp/tinyhaul_check.log`입니다.
- 먼저 기지 배치를 검사합니다(`scripts/make_base.py --check`). 기지의 치수 도면, 바닥 그림, 시뮬레이션 월드, Nav2 지도는 `ros/loading_sim/config/base.yaml`에서 만든 것이라 손으로 고치지 않습니다. 배치를 고쳤으면 `python3 scripts/make_base.py`로 다시 만들어 함께 커밋합니다.
- 빌드와 시험은 launch 파일의 오타나 빠진 설정 파일을 잡지 못합니다. launch, 월드, 모델을 고쳤으면 3장처럼 한 번 띄워 봅니다.
- 컨테이너의 `/ws`에서 직접 빌드할 때는 이 저장소의 패키지만 고릅니다. 외부 저장소에는 쓰지 않는 패키지가 함께 들어 있어 전체 빌드는 실패합니다.

  ```bash
  colcon build --symlink-install --packages-up-to $(colcon list --names-only --base-paths src/tinyhaul/ros)
  ```

## 5. 구조

```
tinyhaul/               ros 컨테이너의 /ws/src/tinyhaul, arm 컨테이너의 /tinyhaul 에 연결됩니다
├── ros/                ROS 2 패키지
├── arm/                로봇팔 코드 (ROS 없음)
├── scripts/            확인(check.sh), 기지 생성(make_base.py), 시나리오 그림 생성(make_scenario.js), 호스트 준비, 설치
├── docker/ros, arm/    이미지 정의
├── compose*.yaml       컨테이너 설정
├── tinyhaul.repos      이미지에 넣는 외부 저장소와 고정한 버전
└── run.sh
```

- 저장소 폴더가 컨테이너에 연결되어 있어, 호스트의 편집기로 고친 코드가 바로 반영되고 호스트에 남습니다.
- `/ws/build`와 `/ws/install`은 컨테이너 안에만 있습니다. `./run.sh down` 뒤에는 이미지를 빌드했을 때의 상태로 돌아가므로, 새 파일(launch, 설정, 월드)이나 새 실행 파일을 추가했으면 `colcon build`를 다시 합니다. 파이썬 코드 수정은 빌드 없이 반영됩니다.
- `docker/ros/Dockerfile`, `package.xml`의 의존성, `tinyhaul.repos`를 바꿨으면 이미지를 다시 빌드합니다.

  ```bash
  ./run.sh down && docker compose build ros
  ```

- 이미지에는 `tinyhaul.repos`의 외부 저장소(Pinky, OMX) 가운데 이 저장소의 패키지가 기대는 것만 빌드되어 있습니다.
- 가상에서 학습한 정책은 실물에 쓰지 않으므로([수행 계획](plan.md) 5장), 가상 학습 환경은 공용 컨테이너에 넣지 않습니다. `ros/loading_sim/omx_demo`의 기록·학습 스크립트(`simrec.py`, `simrun.py`)는 ROS와 LeRobot을 함께 설치한 호스트에서만 돕니다. 같은 폴더의 `pickplace.py`는 ROS만 쓰므로 가상 로봇팔의 후보입니다 `[확인 필요: 컨테이너에서 돌려 보지 않았습니다]`.
- 컨테이너 없이 호스트에 직접 빌드하는 순서는 [README](../README.md)의 "호스트에서 빌드하기"에 있습니다.

## 6. 로봇팔 환경 (arm)

```bash
./run.sh arm                 # 컨테이너의 /tinyhaul/arm 으로 들어감
python -m pytest -q          # 로봇 없이 도는 시험
```

명령과 쌍(OMX 한 쌍 = 팔 두 개와 카메라 두 대) 규칙은 [arm/README.md](../arm/README.md)에 있습니다.

- LeRobot의 버전은 `scripts/setup_lerobot.sh`(커밋)와 `docker/arm/constraints.txt`(하위 패키지)에만 적혀 있습니다. 버전을 올릴 때는 이 두 파일을 고치고 `docker compose build arm`을 실행합니다.
- 팔과 카메라는 컨테이너를 띄운 뒤에 꽂아도 보이도록 호스트의 `/dev`를 연결합니다. 경로는 호스트와 같습니다(`/dev/serial/by-id`, `/dev/v4l/by-id`).
- 데이터셋(`arm/data/`)과 가중치(`arm/outputs/`)는 저장소 폴더에 남고 git에는 들어가지 않습니다. 내려받은 공개 데이터는 호스트의 `~/.cache/huggingface`에 둡니다. 팔의 보정 파일은 쌍마다 저장소의 `arm/config/calibration/`에 있습니다.
- 로봇팔 제어기는 자리를 골라 띄웁니다: `omx-station --place charge`(충전소, 포트 8093). 적재소는 `load`(8091), 하역장은 `unload`(8092)입니다. `ros` 컨테이너의 임무 관리자는 `http://arm:8093`으로 부릅니다.
- 호스트나 다른 PC에서 부르려면 그 포트를 컨테이너 밖으로 엽니다: `ARM_PORT=8093 ./run.sh arm up`. 기본은 8091만 엽니다.
- NVIDIA GPU가 없어도 조종과 기록은 됩니다. 학습과 추론은 GPU가 있는 PC에서 합니다.

**확인한 것과 아직 확인하지 않은 것**

| 항목 | 상태 |
|---|---|
| LeRobot 0.7.1, PyTorch가 GPU를 씀, 공개 데이터로 ACT 학습 | `[실측]` RTX 4050에서 2.2 스텝/초 (배치 8) |
| USB 카메라를 경로로 열어 640 × 480, 30 fps | `[실측]` 노트북 내장 카메라 |
| 로봇팔 제어기(`omx-station`)에 호스트에서 요청 | `[실측]` |
| `ros` 컨테이너의 임무 관리자가 `arm` 컨테이너의 충전소 제어기(가짜 실행기)에 `/charge` 요청 | `[실측]` 성공, 실패, 사람 호출, 전체 정지, 제어기 없음 |
| 정책 실행기를 팔 없이(`omx-station --executor policy --dry-run`): 단계 순서, `/signal`, `/stop` | `[실측]` 호스트에서 |
| 하차를 켜고(`unload.enabled: true`) 가짜 트럭과 팔 없는 정책 실행기로 한 바퀴: 창고 칸의 정책 고르기, 칸이 없는 요청 거절, 하차 중 전체 정지 뒤 확인·건너뛰기 | `[실측]` `ros` 컨테이너에서 |
| 정책 실행기로 실물 팔: 꽂기 정책 뒤 쥔 채 버팀, 뽑기 정책이 이어 시작, 그리퍼 원값, `/stop` 뒤 힘 유지 | `[확인 필요]` |
| 기록 중 키 입력을 받는 프로그램이 뜸 | `[실측]` 실제 기록에서 키가 먹는지는 아래 |
| 팔 읽기와 쌍 인식, 조종용 팔의 USB를 다시 꽂은 뒤 읽기(컨테이너를 다시 띄우지 않고) | `[실측]` 쌍 A (2026-12-19) |
| 팔과 함께 쓰는 USB 카메라 두 대, 640 × 480 | `[실측]` 쌍 A: 전체 29.7 fps, 손목 30.1 fps |
| 조종과 카메라 화면, 기록(시연 하나, 최대 시간에 자동으로 끝남), 재생 | `[실측]` 쌍 A |
| 기록 중 `→` 키로 시연을 넘기기, 작업용 팔의 전원을 껐다 켠 뒤 읽기, 이어서 기록(`--resume`), 추론 | `[확인 필요]` |
| RTX 5070(학습용 PC)에서 학습 | `[확인 필요]` |

**새 PC나 새 쌍에서의 확인 순서.** 팔을 움직이는 명령은 사람이 확인한 뒤 실행합니다.

1. `python scripts/check_arms.py`: 두 팔이 읽히고 어느 쌍인지 나오는지
2. 작업용 팔의 전원을 껐다 켜고, 조종용 팔의 USB를 뽑았다 꽂은 뒤 1을 다시 (컨테이너를 다시 띄우지 않고)
3. `python scripts/camera_setup.py --check`: 카메라 두 대가 30 fps이고 노출이 적용되는지
4. `scripts/teleop.sh`: 조종과 카메라 화면 (시작할 때 작업용 팔이 조종용 팔의 자세까지 천천히 따라붙음)
5. `scripts/record.sh env_check 1`: 시연 하나. `→` 키로 넘어가는지
6. `scripts/replay.sh`, 학습한 정책이 있으면 `scripts/rollout.sh`

**컨테이너에서 막히면 호스트에 설치합니다.** 같은 스크립트가 같은 버전을 설치하므로 환경은 같습니다. 막힌 단계와 증상은 이슈로 남깁니다.

```bash
scripts/setup_lerobot.sh                 # ~/lerobot 에 받아 ~/lerobot/.venv 에 설치 (Python 3.12 필요)
source ~/lerobot/.venv/bin/activate
pip install -e 'arm[test]'               # 이 저장소의 로봇팔 패키지
cd arm && scripts/teleop.sh              # 이후 명령은 같음
```

## 7. 네트워크

| 모드 | 실행 | 쓰임 |
|---|---|---|
| 격리 (기본) | `./run.sh` | 시뮬레이션. ROS 2 통신이 컨테이너 안에만 머물러 같은 와이파이의 실물 로봇과 섞이지 않습니다 |
| 호스트 | `TINYHAUL_NETWORK=host ./run.sh` | 실물 트럭. 이 모드에서는 시뮬레이션을 띄우지 않습니다 |

- 호스트의 `ros2` 명령으로는 격리 모드의 토픽이 보이지 않습니다. 모든 터미널은 `./run.sh`로 같은 컨테이너에 들어갑니다.
- 모드를 바꾸려면 `./run.sh down` 뒤에 다시 띄웁니다.
- 실물 트럭과 팔을 붙이는 순서는 [ros/loading_bringup/README.md](../ros/loading_bringup/README.md)의 "실물 모드에서 할 일"에 있습니다. 컨테이너에서 실물 모드는 아직 돌려 보지 않았습니다 `[확인 필요]`. **실물 로봇을 움직이는 명령은 사람이 확인한 뒤 실행합니다.**

## 8. 문제가 생기면

| 증상 | 확인할 것 |
|---|---|
| `docker 에 접속할 수 없습니다` | `docker` 그룹에 넣은 뒤 다시 로그인했는지 |
| Gazebo·RViz 창이 뜨지 않음 | 호스트 터미널의 `echo $DISPLAY`가 비어 있지 않은지. 원격 접속(SSH)에서는 창이 뜨지 않습니다 |
| 시뮬레이션을 끈 뒤 다시 띄웠더니 로봇이 겹치거나 시간이 이상함 | 앞선 Gazebo가 남은 것입니다. 컨테이너에서 `pgrep -af "gz sim"`으로 확인하고 `pkill -f "gz sim"`으로 끕니다. 그래도 이상하면 `./run.sh down` 뒤 다시 띄웁니다 |
| 띄울 때 `Switch controller timed out`이 나오고 팔 하나의 제어기가 올라오지 않음 | 시뮬레이션이 느린 것입니다. 노트북이 배터리로 돌고 있으면 전원을 꽂고 다시 띄웁니다. 그래도 버거우면 `lane:=false`, `gui:=false`로 줄입니다 |
| 조종판의 한글이 네모로 나옴 | 옛 이미지입니다. `docker compose build ros`로 다시 빌드합니다 |
| 창이 깨지거나 매우 느림 | `./run.sh check`로 고른 그래픽을 보고 `TINYHAUL_GPU=cpu`로 바꿔 비교 |
| 커널 업데이트 뒤 NVIDIA가 동작하지 않음 | 호스트의 `nvidia-smi`. 드라이버 문제는 컨테이너가 해결하지 못합니다. 드라이버를 다시 설치하거나 이전 커널로 부팅합니다 |
| 팔의 포트를 열 권한이 없음 | `scripts/setup_host.sh check`로 권한 규칙이 있는지. `sudo chmod`로 준 권한은 다시 꽂으면 풀립니다 |
| `arm`에서 `torch.cuda.is_available()`이 `False` | `./run.sh check`의 선택이 `nvidia`인지, NVIDIA Container Toolkit이 있는지 |
| 덮개를 닫으면 학습이 멈춤 | 노트북이 절전에 들어간 것입니다. 긴 학습 전에 절전을 끕니다 |
| `colcon build`가 쓰지 않는 패키지에서 실패 | 범위 없이 전체를 빌드한 것입니다. 4장의 명령처럼 이 저장소의 패키지만 고릅니다 |
| `colcon build`가 `catkin_pkg` 오류로 실패 | 파이썬 가상환경이 켜진 셸입니다. 컨테이너 안에서 빌드합니다 |
