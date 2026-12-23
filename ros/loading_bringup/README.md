# loading_bringup

적재소를 명령 하나로 띄웁니다.

```bash
ros2 launch loading_bringup loading.launch.py               # 시뮬레이션 + 조종판
ros2 launch loading_bringup loading.launch.py sim:=false    # 실물 + 조종판
```

조종판 창을 닫으면 launch 전체가 꺼집니다(`Ctrl + C`와 같음). `ui:=false`로 띄웠으면 `Ctrl + C`로 끕니다.

| 옵션 | 기본 | 뜻 |
|---|---|---|
| `sim` | `true` | `true`: Gazebo 시뮬레이션(`loading_sim`). `false`: 실물 |
| `ui` | `true` | 조종판(`loading_ui`)을 함께 띄움 |
| `gui` | `true` | Gazebo 창 (시뮬레이션일 때만) |
| `rviz` | `false` | RViz (시뮬레이션일 때만) |
| `lane` | `false` | pinky1 앞 카메라 차선 검출, 차선 주행, 채점(`loading_lane`)을 함께 띄움 (시뮬레이션일 때만). 지금 기지에는 차선이 없어 기본은 끔 |
| `nav` | `false` | pinky1·pinky2 Nav2와 지도 (시뮬레이션일 때만, 아래 Nav2 참고) |
| `lane_log` | `''` | 차선 검출 값과 Gazebo 실제 값을 이 CSV 파일에 기록. 비우면 기록 안 함 |
| `score_log` | `''` | 채점(트럭·트레일러와 선 사이 여유)을 이 CSV 파일에 기록. 비우면 기록 안 함 |
| `control` | `false` | 관제 화면(`tinyhaul_control`)을 함께 띄움. 호스트의 브라우저에서 `http://localhost:8080`. `mission:=true`와 함께 씀 |
| `mission` | `false` | 임무 관리자(`tinyhaul_mission`: 주문, 배차, 한 바퀴, 충전)를 함께 띄움. 시뮬레이션에서는 가짜 로봇팔 제어기 셋(적재소 8091, 하역장 8092, 충전소 8093. 팔 없이 5~10초 뒤 성공)도 띄움. `nav:=true`면 Nav2로 트럭을 보내고, 아니면 사람이 "섰음"을 알림 |
| `drive` | `nav2` | `nav:=true mission:=true`일 때 트럭을 움직이는 방법. `nav2`: Nav2 목표. `route`: 임시 주행(정해진 길을 `tinyhaul_mission`이 직접 따라감). 이때는 위치 추정만 띄우고 Nav2의 경로 계획·추종은 띄우지 않으므로 조종판의 **목적지 → 가기**는 쓸 수 없음 |
| `arms` | `true` | `false`: 로봇팔 없이 띄움. 팔 한 대가 트럭 두 대만큼 계산을 써서, 팔 셋을 빼면 창 없는 시뮬레이션이 실제 시간의 약 0.4배에서 1배가 됨 `[실측: 개발용 노트북 한 대]`. 주행과 임무 흐름만 볼 때 |
| `cameras` | `true` | `false`: 트럭과 팔의 카메라 센서를 뺌(조금 빨라짐). `lane:=true`와 함께 쓸 수 없음 |
| `pinky1_at`, `pinky2_at` | `''` | 그 트럭을 차고 대신 `base.yaml`의 이 자리에서 시작(예: `pinky2_at:=charge`). Gazebo의 시작 자리와 Nav2의 처음 위치가 함께 바뀜. 시뮬레이션일 때만 |
| `station` | `true` | omx-station을 함께 띄움 (실물일 때만) |
| `station_port` | `8091` | omx-station 포트 |
| `station_url` | `http://localhost:8091` | 조종판이 부를 omx-station 주소. 다른 PC에서 돌리면 그 주소 |
| `omx_loading_dir` | 이 저장소의 `arm/` | `python3 -m omx_loading.station`을 실행할 폴더. `--symlink-install`로 빌드했으면 스스로 찾고, 아니면 `~/tinyhaul_ws/src/tinyhaul/arm` |

## 무엇이 뜨는가

| | `sim:=true` | `sim:=false` |
|---|---|---|
| Gazebo, OMX, pinky1·pinky2(트럭+트레일러) | 뜸 | 안 뜸 |
| pinky1 차선 검출·차선 주행·채점 (`loading_lane`) | `lane:=true`일 때만 | 안 뜸 |
| omx-station (omx_loading 적재소 제어기) | 안 뜸 | 뜸 (`station:=false`로 끔) |
| 임무 관리자 (`tinyhaul_mission`) | `mission:=true`일 때만. 가짜 로봇팔 제어기 셋과 함께 | `mission:=true`일 때만. 로봇팔 제어기는 자리마다의 PC에서 따로 띄움 |
| 조종판 | 시뮬레이션 모드: 관절 슬라이더 | 실물 모드: Pinky 주행, OMX는 싣기·멈춤·상태만, 트레일러 버튼 없음 |
| 실물 팔이 움직이는가 | 아니요 | 조종판에서 싣기를 확인했을 때만. 지금은 omx-station이 가짜 실행기라 움직이지 않음 |

## 실물 모드에서 할 일

- Pinky: 각 Pinky의 보드에서 `ros2 launch pinky_bringup bringup_robot.launch.xml`을 켭니다. 조종판의 Pinky 패널마다 있는 `연결 설정`에서 그 Pinky의 `ROS_DOMAIN_ID`, 이름공간(기본 bringup이면 비움), 필요하면 IP를 넣습니다. 값은 저장되어 다음에 그대로 씁니다(`loading_ui` README).
- OMX: 실물 팔은 ROS가 아니라 omx_loading으로 움직입니다. bringup이 `omx_loading_dir`에서 `python3 -m omx_loading.station`을 띄우고, 조종판은 그 `/load`, `/state`, `/stop`만 씁니다. 싣기는 매번 확인 창을 거칩니다.
- 팔을 움직이는 명령은 omx_loading의 규칙대로 사람이 확인한 뒤 보냅니다.

## 지도 (`maps/`)

| 파일 | 내용 |
|---|---|
| `base.svg` | 기지 바닥 그림(2500 × 1600 mm, 1 mm = 1 단위): 도로, 차고, 정차 구역, 건널목, 대기선과 벽·건물이 놓일 자리. 조종판 2D 뷰어의 배경이고 인쇄 원본 |
| `nav/base.yaml`, `nav/base.pgm` | Nav2 지도(1 cm 칸). 테두리 벽과 건물 4개만 있고, 바닥 그림은 없습니다 |

둘 다 `scripts/make_base.py`가 `loading_sim/config/base.yaml`(기지 배치)에서 만듭니다. `loading_sim`의 월드도 같은 파일에서 나오므로 지도와 월드가 어긋나지 않습니다. 손으로 고치지 않고, 배치를 고친 뒤 다시 생성합니다(`loading_sim` README의 "배치").

이 지도는 가상 기지의 것입니다. 실물 기지의 지도는 현장에서 SLAM으로 만듭니다(MAP-1).

## Nav2 (`nav:=true`, 시뮬레이션)

```bash
ros2 launch loading_bringup loading.launch.py nav:=true
```

pinky1과 pinky2에 각각 Nav2(AMCL, 경로 계획, 경로 추종)를 띄웁니다(`launch/nav.launch.py`). `drive:=route`를 주면 위치 추정(지도 서버와 AMCL)만 띄우고(`nav.launch.py`의 `navigation:=false`), AMCL을 더 촘촘히 고치는 값으로 바꿉니다.

- **가져온 것**: pinky_parking의 Nav2 파라미터 변경(`pinky_parking_navigation/params.py`). 바꾼 값은 시작 위치, 경유점 하나라도 실패하면 멈춤, 진행 감시를 15초에 0.15 m로 완화한 것입니다. 기준 파라미터는 `pinky_navigation/params/nav2_params.yaml`입니다. 관제센터는 가져오지 않았습니다.
- **다른 점**: pinky_parking은 로봇마다 `ROS_DOMAIN_ID`를 따로 쓰고 프레임 이름이 `odom`, `base_footprint`입니다. 여기는 한 도메인에서 이름공간(`/pinky1`)과 앞붙은 프레임(`pinky1/odom`)을 씁니다. 그래서 `nav.launch.py`가 Nav2 노드를 직접 띄우며 프레임과 `/scan` 토픽 이름을 로봇별로 바꿉니다.
- **TF**: `world`(= `map`) → AMCL → `pinkyN/odom` → `pinkyN/base_footprint`. `nav:=true`이면 `loading_sim`의 고정 `world → pinkyN/odom`은 끕니다(`odom_tf:=false`).
- **트럭 footprint**: 두 트럭 모두 트레일러 끝까지 늘린 직사각형(앞 0.07 m, 뒤 0.300 m, 폭 0.13 m)입니다. 트레일러가 꺾이는 건 반영하지 않습니다.
- Nav2는 바닥 그림(도로, 칸)을 모릅니다. 벽과 건물 사이를 지나는 길을 계획하므로, 도로의 정해진 방향을 지키지는 않습니다.
- Nav2 파라미터는 벽이 멀리 있던 2차 경기장에서 가져온 그대로입니다. 폭 320 mm 도로에 맞춘 값이 아닙니다 `[확인 필요]`.

목표는 조종판 Pinky 칸의 **목적지** 목록에서 고르고 **가기**를 누르면 됩니다(아래 `loading_ui` README). 명령어로 보내려면 (지도 좌표 = 기지 좌표, m, rad):

```bash
ros2 action send_goal /pinky1/navigate_to_pose nav2_msgs/action/NavigateToPose \
  "{pose: {header: {frame_id: map}, pose: {position: {x: 0.35, y: 0.77}, orientation: {z: -0.7071, w: 0.7071}}}}"
```

RViz에서 보내려면 2D Goal Pose의 토픽을 `/pinky1/goal_pose`로 바꿉니다. 위치를 다시 잡으려면 `/pinky1/initialpose`입니다.

| 인자 (`nav.launch.py`) | 기본 | 설명 |
|---|---|---|
| `map` | `maps/nav/base.yaml` | Nav2 지도 |
| `params_file` | `pinky_navigation/params/nav2_params.yaml` | 기준 파라미터 |
| `goal_tolerance` | `0.05` | 도착 허용 거리 [m]. pinky_navigation 기본 0.25 m로는 폭 190 mm인 정차 구역 밖에서 멈출 수 있어 줄였습니다 |

