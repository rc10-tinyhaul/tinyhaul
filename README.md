# tinyhaul

주문을 넣으면 트럭이 스스로 길을 찾아가고, 로봇팔이 화물을 나눠 싣고, 내리고, 충전기를 꽂는 작은 물류 기지입니다. 주행로봇 Pinky Pro 두 대와 로봇팔 OMX 세 대를 하나의 흐름으로 묶습니다.

이름은 tiny(작은)와 haul(화물을 실어 나르다)을 합친 말입니다.

## 시나리오

![시나리오: 트럭 두 대가 화물을 싣고, 내리고, 충전하고 차고로 돌아오는 한 바퀴](docs/scenario.svg)

1. 적재소에 섞여 들어온 화물을 로봇팔이 종류별 칸에 나눕니다.
2. 운영자가 화면에서 주문 버튼을 누릅니다. 주문 한 건이 화물마다의 임무로 나뉩니다.
3. 트럭이 차고에서 나와 적재소에 서고, 로봇팔이 주문한 화물을 적재함에 싣습니다.
4. 트럭이 도로망을 따라 하역장으로 갑니다. 길이 막히면 돌아가고, 건널목에 사람이 있으면 멈춥니다.
5. 하역장 도크에 후진으로 붙이고, 로봇팔이 화물을 창고 칸에 내립니다.
6. 임무를 마친 트럭은 길가 충전 자리에서 충전하고, 차고에 후진으로 들어갑니다.

단계별로 눌러 보거나 도로를 막아 볼 수 있는 그림은 [docs/base-visual.html](docs/base-visual.html)을 내려받아 브라우저로 열면 됩니다.

## 구성

| 로봇 | 맡는 일 | 기술 |
|---|---|---|
| Pinky Pro 2대 (트럭) | 지도 작성, 도로망 주행, 우회, 정차, 후진 접안, 사람 인식 | SLAM, Nav2, LiDAR, YOLO |
| OMX 1 (적재소) | 화물 분류와 상차 | LeRobot 모방학습 (ACT, Diffusion Policy) |
| OMX 2 (하역장) | 하차 | 같음 |
| OMX 3 (충전소) | 자석 충전기 꽂기 | 같음 |

임무 관리자가 주문을 임무로 나눠 트럭과 로봇팔에 차례로 요청을 보냅니다. 트럭이 섰다고 확인된 뒤에만 팔이 움직이고, 팔이 물러난 뒤에만 트럭이 출발합니다.

![시스템 구성도](docs/architecture.svg)

## 시작하기

Docker가 설치된 Ubuntu에서 실행합니다. 자세한 준비와 확인 방법은 [개발 환경](docs/setup.md)에 있습니다.

```bash
git clone -b dev https://github.com/rc10-tinyhaul/tinyhaul.git
cd tinyhaul
./run.sh sim              # 시뮬레이션(Gazebo)과 조종판을 한 번에 띄웁니다. 처음에는 이미지를 빌드합니다
./run.sh sim nav:=true    # 트럭 두 대에 자율주행(Nav2)을 더합니다. 조종판에서 목적지를 골라 보냅니다
./run.sh                  # 시뮬레이션·주행·조종판 환경(ROS 2)의 셸로 들어갑니다
./run.sh arm              # 로봇팔 환경(LeRobot)의 셸로 들어갑니다
```

조종판을 닫거나, `Ctrl + C`를 누르거나, 터미널을 닫으면 시뮬레이션이 모두 꺼집니다. 다른 옵션(`gui`, `rviz`, `lane` 등)은 [ros/loading_bringup/README.md](ros/loading_bringup/README.md)에 있습니다.

## 문서

| 문서 | 내용 |
|---|---|
| [PRD](docs/prd.md) | 왜 만드는지, 무엇을 만드는지, 성공 기준, 범위 |
| [기능명세](docs/functional-spec.md) | 기능별 동작, 요구사항 번호와 합격 기준, 우선순위 |
| [기술 요구사항](docs/trd.md) | 성능 목표, 인터페이스, 안전, 검증 방법 |
| [수행 계획](docs/plan.md) | 기지 배치, 시스템 구조, 6주 일정, 측정, 위험과 대비 |
| [개발 환경](docs/setup.md) | 준비, 실행, 확인, 폴더 구조 |

## 일정

6주 과정입니다(2026-12-14 시작).

| 주 | 끝났을 때의 상태 |
|---|---|
| 1 | 사람이 팔 역할을 하는 뼈대가 실물 트럭으로 한 바퀴 동작 |
| 2 | 새 기지에서 뼈대 동작, 상차 정책 첫 판, 도크 후진 접안 |
| 3 | 상차를 로봇팔로 교체 |
| 4 | 사람 손 없이 연속 3회 성공 |
| 5 | 분류, 하차, 충전, 트럭 2대, 우회, 사람 인식을 더함 |
| 6 | 반복 측정, 시연, 보고서 |

## 폴더 구조

```
tinyhaul/
├── ros/              ROS 2 패키지 (Jazzy, Gazebo Harmonic)
├── arm/              실물 OMX 모방학습 (LeRobot)
├── docs/             기획 문서와 개발 환경 안내
├── docker/           컨테이너 이미지 정의
├── scripts/          확인(check.sh), 기지 생성(make_base.py), 시나리오 그림 생성(make_scenario.js), 호스트 준비, 설치
├── run.sh            컨테이너 실행
└── tinyhaul.repos    외부 패키지(Pinky, OMX)와 고정한 버전
```

| 위치 | 내용 |
|---|---|
| [ros/loading_sim](ros/loading_sim) | 적재소 가상 환경: Gazebo 월드, 로봇 설정(`config/robots/*.yaml`, 로봇마다 한 파일), OMX 가상 시연·학습 스크립트(`omx_demo/`) |
| [ros/loading_bringup](ros/loading_bringup) | 전체 런처와 아레나 지도(`maps/`) |
| [ros/loading_ui](ros/loading_ui) | 조종판(PyQt): 2D 지도, Pinky 주행, OMX 팔(omx1, omx2) 조종, 카메라 |
| [ros/loading_lane](ros/loading_lane) | Pinky 차선 카메라: 차선 찾기, 따라가기, 점수 |
| [ros/tinyhaul_control](ros/tinyhaul_control) | 관제 화면(브라우저): 주문, 지도, 임무 진행, 사람 호출, 전체 정지 |
| [ros/tinyhaul_mission](ros/tinyhaul_mission) | 임무 관리자(창 없음): 주문, 배차, 한 바퀴 진행, 충전. 트럭과 로봇팔 제어기 사이의 순서를 지킴 |
| [arm](arm) | 실물 OMX: 시연 기록, 학습, 추론 스크립트와 로봇팔 제어기(`omx-station`). 2026-12-15 에 따로 있던 `rc10-tinyhaul/omx_loading` 을 커밋 기록째 옮겨 옴 |

데이터셋과 가중치는 저장소에 넣지 않습니다.

## 호스트에서 빌드하기

보통은 컨테이너(`./run.sh`)를 씁니다. 컨테이너 없이 직접 빌드하려면 ROS 2 Jazzy, `python3-vcstool`, `python3-rosdep`이 깔린 Ubuntu 24.04에서 아래 순서로 합니다.

```bash
mkdir -p ~/tinyhaul_ws/src && cd ~/tinyhaul_ws/src
git clone -b dev https://github.com/rc10-tinyhaul/tinyhaul
vcs import < tinyhaul/tinyhaul.repos           # ROBOTIS·Pinky 패키지 받기
cd ~/tinyhaul_ws
source /opt/ros/jazzy/setup.bash
rosdep install --from-paths src -iy            # apt 로 받는 의존 패키지
colcon build --symlink-install --packages-up-to loading_bringup loading_sim loading_ui loading_lane tinyhaul_mission tinyhaul_control
source install/setup.bash
ros2 launch loading_bringup loading.launch.py  # Gazebo + 조종판
```

- 저장소는 작업공간(`~/tinyhaul_ws`)의 `src/` 아래에 둡니다. `build/`, `install/`, 외부 패키지는 저장소 밖에 생깁니다.
- `--packages-up-to`로 필요한 패키지만 빌드합니다. 외부 저장소의 나머지 패키지는 없는 의존(`realsense2_description` 등)이 있어 전체 빌드가 실패할 수 있습니다.
- 실행 방법은 패키지마다의 README, 실물 OMX는 [arm/README.md](arm/README.md)에 있습니다.

## 관련 저장소

| 저장소 | 내용 |
|---|---|
| [pinky_parking](https://github.com/rc10-tinyhaul/pinky_parking) | Pinky Pro 두 대의 자율주행과 주차(실물 측정 포함). Nav2 지도와 파라미터를 여기서 가져왔습니다 |
| [omx_loading](https://github.com/rc10-tinyhaul/omx_loading) | OMX 모방학습으로 트럭 모형에 화물 싣기. `arm/`의 코드를 여기서 가져왔습니다 |

## 라이선스

[Apache-2.0](LICENSE)
