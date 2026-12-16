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
| `lane` | `true` | pinky1 앞 카메라 차선 검출, 차선 주행, 채점(`loading_lane`)을 함께 띄움 (시뮬레이션일 때만). 차선 주행은 조종판 버튼을 눌러야 움직임 |
| `nav` | `false` | pinky1·pinky2 Nav2와 지도 (시뮬레이션일 때만, 아래 Nav2 참고) |
| `lane_log` | `''` | 차선 검출 값과 Gazebo 실제 값을 이 CSV 파일에 기록. 비우면 기록 안 함 |
| `score_log` | `''` | 채점(트럭·트레일러와 선 사이 여유)을 이 CSV 파일에 기록. 비우면 기록 안 함 |
| `station` | `true` | omx-station을 함께 띄움 (실물일 때만) |
| `station_port` | `8091` | omx-station 포트 |
| `station_url` | `http://localhost:8091` | 조종판이 부를 omx-station 주소. 다른 PC에서 돌리면 그 주소 |
| `omx_loading_dir` | 이 저장소의 `arm/` | `python3 -m omx_loading.station`을 실행할 폴더. `--symlink-install`로 빌드했으면 스스로 찾고, 아니면 `~/tinyhaul_ws/src/tinyhaul/arm` |

## 무엇이 뜨는가

| | `sim:=true` | `sim:=false` |
|---|---|---|
| Gazebo, OMX, pinky1(트럭+트레일러), pinky2 | 뜸 | 안 뜸 |
| pinky1 차선 검출·차선 주행·채점 (`loading_lane`, Gazebo 실제 위치와 비교) | 뜸 (`lane:=false`로 끔). 주행은 조종판에서 켤 때만 | 안 뜸 |
| omx-station (omx_loading 적재소 제어기) | 안 뜸 | 뜸 (`station:=false`로 끔) |
| 조종판 | 시뮬레이션 모드: 관절 슬라이더 | 실물 모드: Pinky 주행, OMX는 싣기·멈춤·상태만, 트레일러 버튼 없음 |
| 실물 팔이 움직이는가 | 아니요 | 조종판에서 싣기를 확인했을 때만. 지금은 omx-station이 가짜 실행기라 움직이지 않음 |

## 실물 모드에서 할 일

- Pinky: 각 Pinky의 보드에서 `ros2 launch pinky_bringup bringup_robot.launch.xml`을 켭니다. 조종판의 Pinky 패널마다 있는 `연결 설정`에서 그 Pinky의 `ROS_DOMAIN_ID`, 이름공간(기본 bringup이면 비움), 필요하면 IP를 넣습니다. 값은 저장되어 다음에 그대로 씁니다(`loading_ui` README).
- OMX: 실물 팔은 ROS가 아니라 omx_loading으로 움직입니다. bringup이 `omx_loading_dir`에서 `python3 -m omx_loading.station`을 띄우고, 조종판은 그 `/load`, `/state`, `/stop`만 씁니다. 싣기는 매번 확인 창을 거칩니다.
- 팔을 움직이는 명령은 omx_loading의 규칙대로 사람이 확인한 뒤 보냅니다.

## 지도 (`maps/`)

| 파일 | 내용 |
|---|---|
| `area_map.svg` | 2000 × 2000 mm 아레나 그림(원본). 조종판 2D 뷰어의 배경. 가상용으로 고침(2026-12-15): 빨간 칸 = 적재구역, omx2 앞 파란 칸 = 주유구역, 바닥 메모는 아래로 옮김. 인쇄 매트와 다름 |
| `area_map.png` | 위 SVG를 1 mm = 1 픽셀로 바꾼 그림(2000 × 2000). Gazebo 바닥 그림(`loading_sim/models/arena_floor`)과 같은 것 |
| `area_map.yaml` | 아레나 기준표: 바닥, 트랙, 주차칸, 주유구역(가상 지도에서는 적재구역)·`fuel_sim`(가상의 파란 주유구역), 마커의 mm 좌표. 원점 = 트랙 중심 |

| `nav/arena.yaml`, `nav/arena.pgm` | Nav2 지도(2 cm 칸). [pinky_parking](https://github.com/rc10-tinyhaul/pinky_parking)의 `pinky_parking_navigation/maps`에서 가져왔습니다. 경기장 둘레 벽(3.0 × 3.6 m, 높이 0.25 m)과 블록 4개만 있고, 바닥 선은 없습니다 |

`area_map.yaml`은 Nav2 지도가 아니라 아레나의 치수표입니다. 바닥 선은 라이다에 보이지 않으므로, Nav2 지도에는 라이다가 볼 수 있는 벽과 블록만 있습니다. 같은 벽과 블록이 `loading_sim`의 월드에도 있어야 지도와 맞습니다.

## Nav2 (`nav:=true`, 시뮬레이션)

```bash
ros2 launch loading_bringup loading.launch.py nav:=true
```

pinky1과 pinky2에 각각 Nav2(AMCL, 경로 계획, 경로 추종)를 띄웁니다(`launch/nav.launch.py`).

- **가져온 것**: 지도와 pinky_parking의 Nav2 파라미터 변경(`pinky_parking_navigation/params.py`). 바꾼 값은 시작 위치, 경유점 하나라도 실패하면 멈춤, 진행 감시를 15초에 0.15 m로 완화한 것입니다. 기준 파라미터는 `pinky_navigation/params/nav2_params.yaml`입니다. 관제센터는 가져오지 않았습니다.
- **다른 점**: pinky_parking은 로봇마다 `ROS_DOMAIN_ID`를 따로 쓰고 프레임 이름이 `odom`, `base_footprint`입니다. 여기는 한 도메인에서 이름공간(`/pinky1`)과 앞붙은 프레임(`pinky1/odom`)을 씁니다. 그래서 `nav.launch.py`가 Nav2 노드를 직접 띄우며 프레임과 `/scan` 토픽 이름을 로봇별로 바꿉니다.
- **TF**: `world`(= `map`) → AMCL → `pinkyN/odom` → `pinkyN/base_footprint`. `nav:=true`이면 `loading_sim`의 고정 `world → pinkyN/odom`은 끕니다(`odom_tf:=false`).
- **트럭 footprint**: pinky1은 트레일러 끝까지 늘린 직사각형(앞 0.07 m, 뒤 0.300 m, 폭 0.13 m)입니다. 트레일러가 꺾이는 건 반영하지 않습니다.
- Nav2는 바닥 선을 모릅니다. 목표까지 선을 가로질러 갑니다. 트랙 위 차선 주행은 `loading_lane`(카메라)이 맡습니다. 조종판에서 목적지로 트랙 위에 보낸 뒤 **차선 주행 (카메라)**를 켭니다.

목표는 조종판 Pinky 칸의 **목적지** 목록에서 고르고 **가기**를 누르면 됩니다(아래 `loading_ui` README). 명령어로 보내려면 (지도 좌표 = 아레나 좌표, m, rad):

```bash
ros2 action send_goal /pinky1/navigate_to_pose nav2_msgs/action/NavigateToPose \
  "{pose: {header: {frame_id: map}, pose: {position: {x: -0.995, y: -0.2}, orientation: {z: 0.7071, w: 0.7071}}}}"
```

RViz에서 보내려면 2D Goal Pose의 토픽을 `/pinky1/goal_pose`로 바꿉니다. 위치를 다시 잡으려면 `/pinky1/initialpose`입니다.

| 인자 (`nav.launch.py`) | 기본 | 설명 |
|---|---|---|
| `map` | `maps/nav/arena.yaml` | Nav2 지도 |
| `params_file` | `pinky_navigation/params/nav2_params.yaml` | 기준 파라미터 |
| `goal_tolerance` | `0.05` | 도착 허용 거리 [m]. pinky_navigation 기본 0.25 m로는 폭 190 mm인 주유구역 밖에서 멈출 수 있어 줄였습니다 |

실물 경기장에는 이 벽과 블록이 없습니다. 실물에서 이 지도를 쓰려면 같은 벽을 세우거나, 현장에서 SLAM으로 지도를 새로 그려야 합니다 `[확인 필요]`.
