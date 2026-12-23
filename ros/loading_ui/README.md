# loading_ui

적재소 조종판입니다 (PyQt5). 시나리오 실행, 가운데의 2D 뷰어, Pinky 주행, 트레일러 떼기·붙이기, OMX 팔 자세와 그리퍼, 비상 정지가 있습니다.

보통은 `loading_bringup`으로 시뮬레이션이나 실물과 함께 띄웁니다.

```bash
ros2 launch loading_bringup loading.launch.py               # 시뮬레이션 + 조종판
ros2 launch loading_bringup loading.launch.py sim:=false    # 실물 + 조종판
```

조종판만 따로 띄울 때:

```bash
ros2 run loading_ui loading_ui                                     # 시뮬레이션 모드
ros2 run loading_ui loading_ui --mode real --trailer               # 실물 모드 (OMX는 omx-station으로)
ros2 run loading_ui loading_ui --pinkies pinky1 --trailer pinky1   # Pinky 1대만
```

## 화면

| 부분 | 동작 |
|---|---|
| 시나리오 1, 2, 3 | 정해 둔 단계를 차례로 실행합니다. `시나리오 멈춤`이나 비상 정지로 멈춥니다. 단계는 아직 비어 있습니다(아래 '시나리오') |
| 2D 뷰어 (가운데) | 위에서 본 2500 × 1600 mm 기지 바닥 그림(`loading_bringup/maps/base.svg`)과 적재소. Pinky, 트레일러(꺾이는 각도 포함), 부품, OMX 팔(관절 값으로 그린 모습)이 0.1초마다 갱신됩니다. 마우스 휠로 확대·축소(커서 기준, 0.5 ~ 8배), 왼쪽 버튼으로 끌어서 이동, 두 번 클릭하면 처음 크기로 |
| Pinky 방향 버튼 | 한 번 누르면 그 방향으로 계속 갑니다(버튼이 초록으로 눌린 채 표시). `■`나 다른 방향을 누를 때까지 이어집니다. 좌우는 제자리 회전입니다. 달리는 중에 속도를 바꾸면 바로 반영됩니다 |
| Pinky 카메라 | 방향 버튼 오른쪽. `/pinkyN/camera/image_raw`를 0.1초마다 갱신합니다. 2초 동안 영상이 없으면 "영상 없음" |
| 목적지 | Pinky 칸 (시뮬레이션만). 목록에서 고르고 **가기**를 누르면 Nav2(`/pinkyN/navigate_to_pose`)로 보냅니다. 상태 줄에 남은 거리, 도착, 실패가 나옵니다. **취소**, ■, 방향 버튼, 비상 정지는 Nav2 목표를 취소합니다. `loading_bringup nav:=true`로 띄워야 동작합니다(`drive:=route`와 함께면 Nav2의 주행 부분이 뜨지 않아 동작하지 않습니다). 목록은 `layout.py`의 `NAV_PLACES`, 좌표는 `loading_sim/config/base.yaml`의 `places` `[가정]`. 하역장 도크와 차고 칸은 후진으로 들어가는 자리라 목록에는 그 앞의 도로 위 자리가 있습니다 |
| 차선 검출 표시 | Pinky 카메라 아래 (시뮬레이션만, `lane:=true`로 띄웠을 때). 켜면 `/pinkyN/lane/debug_image`(찾은 선을 그린 영상)로 바뀝니다. 위치 줄 아래에 `/pinkyN/lane`의 차선 중심 거리, 방향, 신뢰도와 Gazebo 실제 값이 나옵니다 (`loading_lane`) |
| 차선 주행 (카메라) | 트럭 칸 (시뮬레이션만, `lane:=true`로 띄웠을 때. 차선 노드는 pinky1에만 떠서 pinky2 칸의 버튼은 받는 곳이 없음). 켜면 `/pinky1/lane_follow/enable`로 `loading_lane`의 차선 주행을 켭니다. 차선 위에 올려 둔 뒤 켭니다. 차선을 1초 넘게 잃으면 스스로 서고 꺼집니다. ■, 방향 버튼, 목적지 가기, 비상 정지로 꺼집니다. 아래 줄에 주행 상태(속도, 각속도)와 채점(`/pinky1/lane_score`, Gazebo 실제 위치로 계산)이 나옵니다: 지금 트럭·트레일러와 선 사이 여유, 바퀴마다 선 밟은 시간 비율, 최소 여유, 평균 벗어남 |
| 트레일러 | `떼기`, `붙이기`. 상태(attached/detached)가 아래에 나옵니다 |
| OMX 자세 버튼 | `처음 자세`, `상자 위`, `적재함 위`(omx2는 `처음 자세`만). `처음 자세`는 가상 팔이 처음 뜨는 자세 `[0, -1.57, 1.57, 1.57, 0]`(`loading_sim/config/robots/omxN.yaml`의 `rest`와 손으로 같게). 나머지는 `[예시]`라 실제로 맞춰야 합니다 |
| 관절 슬라이더 | 움직이면 바로 `/omxN/arm_controller/joint_trajectory`로 보냅니다(마지막 변화 0.1 s 뒤, 0.5 s 동안 이동). 처음에는 처음 자세에 놓여 있습니다. `현재 자세 가져오기`는 지금 값을 슬라이더에 옮기기만 하고 팔은 움직이지 않습니다 |
| OMX 손목 카메라 | 오른쪽 위, 두 팔 나란히: omx1(왼쪽) `/omx1/wrist_camera/image_raw`, omx2(오른쪽) `/omx2/wrist_camera/image_raw` (640 × 480) |
| OMX 팔 패널 | 시뮬레이션에서는 `OMX 팔 - omx1`, `OMX 팔 - omx2` 두 개(omx2가 오른쪽, 2026-12-15). 자세 버튼·슬라이더·카메라 각도·그리퍼가 각자 `/omxN/...`로 갑니다. 실물 모드는 omx-station 패널 하나 |
| 카메라 각도 | 관절 슬라이더 아래. 손목 카메라를 위아래로 돌립니다(+ = 아래, -17° ~ +86°). 움직이는 즉시 `/omxN/camera_tilt`로 보냅니다 |
| 그리퍼 | `열기`(1.1), `닫기`(0.0) |
| 비상 정지 | 시나리오를 멈추고, Pinky를 모두 멈추고, 팔을 그 자리에 세웁니다. `Space`나 `Esc` 키도 같습니다 |

자세 값을 맞췄으면 슬라이더 옆의 `현재` 값을 `loading_ui/window.py`의 `ARM_PRESETS`에 적습니다.

## 2D 뷰어의 위치 출처

| 모드 | 위치 출처 | 보이는 것 |
|---|---|---|
| 시뮬레이션 | Gazebo의 월드 위치(`/world/loading_station/dynamic_pose/info`, Gazebo Python 바인딩으로 직접 읽음) | Pinky, 트레일러, 부품 12개, 팔 |
| 실물 | Pinky의 `odom` + `layout.py`의 시작 위치 | Pinky, 트럭의 트레일러(추정), 팔(관절 값이 오면) |

실물에는 트레일러 위치를 재는 장치가 없어, 트럭(`layout.py`의 `TRUCKS`, 지금은 두 대 모두)의 트레일러를 Pinky 뒤에 곧게 붙은 것으로 보고 점선과 "추정" 표시로 그립니다. 꺾인 각도는 나오지 않습니다.

ROS 다리(bridge)로 받으면 물체 이름이 빠져서, 시뮬레이션에서는 Gazebo 토픽을 직접 읽습니다.

좌표는 기지 좌표(원점 = 판의 남서쪽 모서리)입니다. 바닥 범위, 정차 구역, 상자, 팔 밑동은 `loading_ui/layout.py`가 `loading_sim/config/base.yaml`(기지 배치)에서 읽고, Pinky 시작 위치는 `loading_sim/config/robots/pinkyN.yaml`의 `place`에서 읽습니다. 배치를 바꿀 때 이 패키지는 고치지 않습니다. 바닥 그림 SVG를 찾지 못하면 500 mm 격자만 그립니다.

## 시나리오

`loading_ui/scenarios.py`의 `SCENARIOS`에 단계를 적습니다. 지금은 셋 다 비어 있어 누르면 "아직 단계가 정해지지 않았습니다"가 나옵니다.

| 단계 | 뜻 |
|---|---|
| `('drive', 'pinky1', 0.1, 0.0, 2.0)` | 직진 0.1 m/s, 회전 0으로 2초 달린 뒤 멈춤 |
| `('trailer', 'pinky1', False)` | 트레일러 떼기 (`True`면 붙이기) |
| `('arm', [j1, j2, j3, j4, j5], 2.0)` | 팔을 2초에 걸쳐 그 자세로 |
| `('gripper', 1.1)` | 그리퍼 (0.0 닫힘 ~ 1.1 열림) |
| `('wait', 1.0)` | 1초 기다림 |

## 실물 Pinky 연결 (`--mode real`)

실물 모드에서는 Pinky 패널마다 `연결 설정` 버튼이 생깁니다. 누르면 그 Pinky의 연결 값을 묻는 창이 뜹니다.

| 칸 | 뜻 |
|---|---|
| Pinky IP | 비워 두면 자동으로 찾습니다. 같은 망에서 자동으로 못 찾을 때만 적습니다(`ROS_STATIC_PEERS`로 들어감) |
| ROS_DOMAIN_ID | 그 Pinky의 domain ID. Pinky마다 달라도 됩니다 |
| 이름공간 | 토픽 앞에 붙는 이름. 비우면 `/cmd_vel`, `/odom`, `/camera/image_raw`(기본 Pinky bringup) |

- 포트는 없습니다. ROS 2(DDS)는 같은 domain ID 안에서 서로를 찾고, 포트도 domain ID로 정해집니다.
- Pinky마다 따로 연결합니다(`loading_ui/pinky_link.py`, Pinky마다 rclpy Context 하나). 그래서 두 Pinky가 domain이 달라도 한 창에서 다룹니다.
- 패널 아래에 `연결됨`(2초 안에 `odom`이 옴) / `응답 없음`과 지금 설정이 나옵니다.
- 값은 `~/.config/loading_ui/real_pinkies.json`에 저장되어 다음에 그대로 씁니다. 처음 값은 domain = 이 PC의 `ROS_DOMAIN_ID`, 이름공간 = `pinky1` / `pinky2`입니다.
- 다시 연결하면 그 Pinky에 정지 명령을 보낸 뒤 새 설정으로 바꿉니다.

## 실물 OMX (`--mode real`)

실물 팔은 관절 명령이 아니라 omx_loading의 실행기(정책, 동작 재생)가 움직입니다. 그래서 실물 모드의 OMX 패널은 `omx-station`에 요청만 보냅니다(`loading_ui/station_client.py`, 주소는 `--station-url`, 기본 `http://localhost:8091`).

| 부분 | 동작 |
|---|---|
| 상태 | `GET /state`를 0.5초마다 물어 대기 / 싣는 중 / 멈춤 / 오류, 작업 번호, 결과, 팔이 트럭에서 비켰는지를 보여 줍니다. 연결이 안 되면 빨갛게 "연결 안 됨" |
| 싣기 | `POST /load {"mission", "item", "slot"}`. 보내기 전에 매번 확인 창을 띄웁니다(omx_loading 규칙: 팔을 움직이는 명령은 사람이 확인한 뒤). `mission`은 `ui-0001`부터 자동 |
| 멈춤 | `POST /stop`. 멈춘 뒤에는 `need_human` 상태가 되어 사람이 확인하고 다시 싣기를 보냅니다 |
| 비상 정지 | 실물 모드에서는 Pinky 정지와 함께 `omx-station`에 `/stop`도 보냅니다 |

bringup이 띄우는 `omx-station`은 가짜 실행기라 실물 팔은 움직이지 않습니다(2초 뒤 `ok`). 정책 실행기(`omx-station --executor policy`, [arm/README.md](../../arm/README.md))는 있지만 싣기 정책을 `arm/config/policies.yaml`에 더해야 씁니다. 그때도 조종판은 그대로 쓰고 실행기만 바뀝니다.

## 구조

| 파일 | 내용 |
|---|---|
| `loading_ui/window.py` | 화면. 로봇과는 백엔드의 메서드로만 이야기합니다 |
| `loading_ui/viewer.py` | 가운데 2D 뷰어 |
| `loading_ui/sim_poses.py` | Gazebo 월드 위치 읽기 (시뮬레이션 모드) |
| `loading_ui/scenarios.py` | 시나리오 단계와 실행기 |
| `loading_ui/station_client.py` | omx-station 연결 (`/load`, `/state`, `/stop`, 표준 라이브러리만) |
| `loading_ui/pinky_link.py` | 실물 Pinky 하나의 연결 (domain ID, IP, 이름공간), 설정 저장 |
| `loading_ui/layout.py` | 적재소 배치, Pinky·트레일러·OMX 치수 |
| `loading_ui/ros_backend.py` | ROS 2 토픽과 액션. 토픽 이름은 파일 머리에 있습니다 |
| `loading_ui/main.py` | 실행. `--mode sim|real`로 대상을 고릅니다. `--screenshot out.png`은 창을 그림 파일로 한 번 저장하고 끝냅니다 |

## 실물로 넘어갈 때

- Pinky 카메라: 실물 Pinky의 영상 토픽 이름과 형식(압축 여부)은 확인이 필요합니다 `[확인 필요]`. 지금은 압축하지 않은 `rgb8`, `bgr8`, `mono8`, `rgba8`만 그립니다.
- Pinky: 실물 bringup도 `cmd_vel`, `odom`을 씁니다. domain ID와 이름공간은 `연결 설정`에서 맞춥니다(위 '실물 Pinky 연결').
- 트레일러: 시뮬레이션에만 있는 토픽입니다. 실물에는 해당 버튼이 필요 없습니다.
- OMX: 실물 팔은 ROS가 아니라 omx_loading(LeRobot)으로 움직입니다. `--mode real`에서는 관절 슬라이더 대신 `omx-station` 패널이 나옵니다(아래 '실물 OMX').
- OMX 손목 카메라: 실물 카메라는 omx_loading(LeRobot)이 직접 열기 때문에 ROS 토픽이 없습니다. 실물 모드에서는 "영상 없음"으로 나옵니다 `[확인 필요]`. 실물 손목 카메라에는 각도를 바꾸는 모터가 없으면 각도 슬라이더도 필요 없습니다.
- 팔을 움직이는 명령은 omx_loading의 규칙대로 사람이 확인한 뒤 보냅니다.
