# tinyhaul

두산 로봇팔, Pinky Pro, OMX를 하나의 흐름으로 묶는 최종 프로젝트입니다.

지금은 기획 단계입니다. 통합 전에 정해야 할 것은 [이슈](../../issues)에 있습니다.

## 구성

```
tinyhaul/
├── ros/              ROS 2 패키지 (Jazzy, Gazebo Harmonic)
├── arm/              실물 OMX 모방학습 (LeRobot)
└── loading.repos     적재소 패키지가 기대는 외부 패키지 목록 (vcs import 로 받음)
```

| 위치 | 내용 |
|---|---|
| [ros/loading_sim](ros/loading_sim) | 적재소 가상 환경: Gazebo 월드, 로봇 설정(`config/robots/*.yaml`, 로봇마다 한 파일), OMX 가상 시연·학습 스크립트(`omx_demo/`) |
| [ros/loading_bringup](ros/loading_bringup) | 전체 런처와 아레나 지도(`maps/`) |
| [ros/loading_ui](ros/loading_ui) | 관제 UI: 2D 지도, Pinky 주행, OMX 팔(omx1, omx2) 조종, 카메라 |
| [ros/loading_lane](ros/loading_lane) | Pinky 차선 카메라: 차선 찾기, 따라가기, 점수 |
| [arm](arm) | 실물 OMX: 시연 기록, 학습, 추론 스크립트와 오프라인 날 순서표. 2026-12-15 에 따로 있던 `rc10-tinyhaul/omx_loading` 을 커밋 기록째 옮겨 옴 |

데이터셋과 가중치는 저장소에 넣지 않습니다.

## 받아서 빌드하기

ROS 2 Jazzy, `python3-vcstool`, `python3-rosdep` 이 깔린 Ubuntu 24.04 기준입니다.

```bash
mkdir -p ~/tinyhaul_ws/src && cd ~/tinyhaul_ws/src
git clone -b dev https://github.com/rc10-tinyhaul/tinyhaul
vcs import < tinyhaul/loading.repos            # ROBOTIS·Pinky 패키지 받기
cd ~/tinyhaul_ws
source /opt/ros/jazzy/setup.bash
rosdep install --from-paths src -iy            # apt 로 받는 의존 패키지
colcon build --packages-up-to loading_bringup loading_sim loading_ui loading_lane
source install/setup.bash
ros2 launch loading_bringup loading.launch.py  # Gazebo + 관제 UI
```

- 저장소는 작업공간(`~/tinyhaul_ws`)의 `src/` 아래에 둡니다. `build/`, `install/`, 외부 패키지는 저장소 밖에 생깁니다.
- `colcon build` 에 `--packages-up-to` 를 붙여 적재소에 필요한 패키지만 빌드합니다. 외부 저장소의 나머지 패키지는 이 PC에 없는 의존(`realsense2_description` 등)이 있어 전체 빌드가 실패할 수 있습니다.
- 실행 방법은 패키지마다의 README, 실물 OMX 는 [arm/README.md](arm/README.md)에 있습니다.

## 관련 저장소

| 저장소 | 내용 |
|---|---|
| [doosan-gripper-camera-game](https://github.com/coding-haniii/doosan-gripper-camera-game) | 두산 E0509: 카메라로 종이를 보고 펜으로 미로·틱택토를 그림 |
| [pinky_parking](https://github.com/rc10-tinyhaul/pinky_parking) | Pinky Pro 두 대: 자율주행, 주차, 주유 |

## 라이선스

[Apache-2.0](LICENSE)
