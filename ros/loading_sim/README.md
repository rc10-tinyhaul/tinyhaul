# loading_sim

적재소 시뮬레이션입니다. 보통은 조종판과 함께 `ros2 launch loading_bringup loading.launch.py`로 띄웁니다. 아래는 시뮬레이션만 띄울 때입니다.

 한 Gazebo 월드에 OMX-F 팔 2대(`omx1`, `omx2`), 트레일러를 끄는 Pinky Pro 트럭 1대(`pinky1` + `pinky1_trailer`), 기본 Pinky Pro 1대(`pinky2`)를 띄웁니다.

```bash
ros2 launch loading_sim loading_station.launch.py              # Gazebo 창 포함
ros2 launch loading_sim loading_station.launch.py rviz:=true   # RViz도 함께
ros2 launch loading_sim loading_station.launch.py gui:=false   # 창 없이 서버만
ros2 launch loading_sim loading_station.launch.py robots:=pinky1,omx1   # 일부 로봇만
```

## 팀 작업 구조 (2026-12-15)

로봇 4대(`pinky1`, `pinky2`, `omx1`, `omx2`)를 한 사람이 한 대씩 맡습니다. 같은 파일을 여럿이 고치지 않도록 나눴습니다.

| 위치 | 내용 | 누가 고치나 |
|---|---|---|
| `config/robots/<이름>.yaml` | 그 로봇의 값: 네임스페이스, 자리(`pose`: x, y m, yaw 도), 트레일러 여부, 시작 자세 | 그 로봇 담당자 |
| `launch/robots.py` | 로봇 종류별로 띄우는 코드 한 벌(`arm_actions`, `pinky_actions`). 같은 종류 두 대가 같은 코드를 씀 | 바꿀 때 팀이 함께 봄 |
| `launch/loading_station.launch.py` | 월드, 정차 자리, 위·사이드 카메라, 실행 인자(`robots`, `omx_only` 등) | 거의 안 고침 |

- 로봇을 더하려면 `config/robots/`에 파일을 만들고 `robots.py`의 `ROBOTS`에 이름을 넣습니다.
- 자리를 바꾸면 관제 지도(`loading_ui/layout.py`)와 OMX 스크립트(`omx_demo/armio.py`의 `ARM_BASE`, omx1만)도 맞춥니다. 아직 이 둘은 설정 파일을 읽지 않습니다.
- 두 팔은 이름이 대칭입니다: `/omx1/...`, `/omx2/...`, Gazebo 모델 `omx1`, `omx2`, TF 프레임 `omx1/<링크>`, `omx2/<링크>` (2026-12-15, `[사용자 지정]`). 각 팔의 `omxN/world`는 그 팔 밑동에 있고 아레나의 `world`와 이어져 있지 않습니다.
- 각자 짜는 동작 코드는 한 파일을 나눠 쓰지 말고 로봇별 폴더나 패키지에 둡니다(OMX 시연 코드는 `omx_demo/`).

## 배치 (아레나 좌표, m)

바닥은 2000 × 2000 mm 아레나 지도입니다(`loading_bringup/maps/area_map.svg`, 기준표 `area_map.yaml`). 원점은 트랙 타원의 중심이고, +x는 오른쪽, +y는 지도의 위쪽입니다. 바닥은 x -1.2 ~ 0.8, y -1.0 ~ 1.0입니다.

가상 지도는 인쇄 매트와 세 군데가 다릅니다 `[사용자 지정, 2026-12-15]`: 빨간 칸(x -1.09 ~ -0.90, y -0.375 ~ -0.025)을 '적재구역 LOAD'로 적었고, omx2 앞(같은 x, y +0.455 ~ +0.805)에 파란 '주유구역 FUEL' 칸을 새로 그렸고, 그 자리에 있던 바닥 메모와 300 mm 축척은 1400 mm 아래(y -0.88 ~ -0.48)로 옮겼습니다. SVG를 고치면 PyQt5 `QSvgRenderer`로 2000 × 2000 PNG를 다시 그려 `area_map.png`와 `arena.png` 두 곳에 넣습니다(rsvg·inkscape 없음). 인쇄 매트의 일부 한글이 깨져 그려지는 것은 원래 PNG도 같습니다.

| 물건 | 위치 | 비고 |
|---|---|---|
| 아레나 바닥 그림 | 가운데 (-0.2, 0) | `models/arena_floor`. 그림만 있고 충돌은 없음 |
| 정차 자리 | 적재구역(인쇄 매트의 주유구역) x -1.09 ~ -0.90, y -0.375 ~ -0.025 | 트럭이 아래(-y)를 보고 섬. 적재함 가운데 (-0.995, -0.115) `[가정]` |
| OMX 밑동 | (-1.15, -0.28) | 적재구역 왼쪽, 바닥 왼쪽 끝 `[가정]` |
| OMX 시작 자세 | `[0, -1.57, 1.57, 1.57, 0]` | ROBOTIS omx_f `home`(웅크린 자세). 두 팔 모두 이 자세로 생성(`ARM_REST`), 시연도 여기서 시작하고 끝남 `[사용자 지정, 2026-12-15]` |
| 사이드 카메라 | (-1.08, +0.45, 0.15), -y를 봄 | `side_camera:=true`일 때만. 팔 높이를 보는 가상 전용 카메라(`/sim/side_camera/image_raw`), 시연 데이터에 넣지 않음 `[사용자 지정, 2026-12-15]` |
| xyz 축 | 원점 (0, 0) | x 빨강, y 초록, z 파랑, 0.2 m. 보이기만 함(`world_axes`) |
| 두 번째 OMX(`omx2`) 밑동 | (-1.15, +0.55), 방향 0° | 원래 바닥 메모 옆 검은 괄호선 아래 끝(약 x -1.09, y +0.55 `[계산]`, 메모는 지금 아래로 옮김)에 밑판 +x 가장자리를 맞춤. 앞에 파란 주유구역, x는 첫 OMX와 같음 `[사용자 지정, 2026-12-15]`. 팔만(공급 상자·정차 자리 없음). `omx2:=false`로 끔 |
| 공급 상자 + 녹색 부품 5개 | (-1.175, -0.093), 90° 돌림(바깥 x 170 × y 220) | 팔의 트레일러 쪽(+y). +x 가장자리를 OMX 밑판(x -1.09)에 맞춤, 트레일러 몸체와 x로 약 60 mm `[사용자 지정, 2026-12-15]`. 상자→입구를 직선으로 옮길 수 있고(밑동에서 약 190 mm 떨어져 지나감), Pinky 위를 지나지 않음. 부품은 라운드마다 무작위 자리(아래 "시연 기록") |
| pinky1 (트럭, T10) | 주차칸 P_DN (0, -0.245), 아래(-y)를 봄. 트레일러는 위쪽으로 칸 안에 들어감 | `area_map.yaml`의 parking.assignment |
| pinky2 (기본 Pinky, T00) | 주차칸 P_UP (0, 0.162), 위(+y)를 봄 | 같음 |

배치는 로봇 자리 `config/robots/*.yaml`, 정차 자리 `launch/loading_station.launch.py`의 `DOCK`, `worlds/loading_station.sdf`, `loading_ui/layout.py`에 있습니다. 바꿀 때는 함께 고칩니다.

바닥 그림을 바꾸려면 SVG를 2000 × 2000 픽셀 PNG로 다시 만들어 `models/arena_floor/materials/textures/arena.png`에 넣습니다. Gazebo는 상자 윗면에 그림을 -90° 돌려 붙이므로, `models/arena_floor/model.sdf`의 그림을 +90° 돌려 두었습니다. 그림 파일 자체는 돌리지 않습니다.

## 벽과 블록 (라이다용)

경기장 둘레에 벽 4개(안쪽 x -1.70 ~ 1.30, y -1.50 ~ 2.00, 높이 0.25 m, 두께 0.05 m)와 바닥 밖 블록 4개가 있습니다. [pinky_parking](https://github.com/rc10-tinyhaul/pinky_parking)의 `arena.world`에서 그대로 옮겨 왔고, Nav2 지도 `loading_bringup/maps/nav/arena.pgm`이 이것을 그린 것입니다. 바닥 선은 라이다에 보이지 않아서, 위치 추정(AMCL)은 이 벽과 블록을 봅니다. 실물 경기장에는 없습니다 `[가정]`.

`odom_tf:=false`이면 `world → pinkyN/odom` 고정 변환을 내지 않습니다. Nav2를 띄울 때(`loading_bringup nav:=true`) AMCL이 대신 `map → pinkyN/odom`을 냅니다.

## 공급 상자와 부품

OMX가 집어 트럭 적재함으로 옮기는 부품입니다. 따로 적지 않은 값은 `[가정]`입니다.

| 물건 | 값 | 파일 |
|---|---|---|
| 공급 상자 | 빨강, 바깥 220 × 170(90° 돌려 x 170 × y 220), 벽 높이 6 (바닥 위), 고정 | `worlds/loading_station.sdf`의 `supply_bin` |
| 부품 | 정육각기둥, 면 사이 10 mm, 꼭짓점 사이 11.5(계산), 높이 10 mm, 2 g `[사용자 지정, 2026-12-12]`. 실물(꼭짓점 사이 20 `[실물]`)보다 작습니다. 그리퍼 닫는 값 `GRIP_CLOSE`는 17 mm 부품 기준이라 `[확인 필요]` | `models/part_green`, `models/part_white` |
| 개수 | 녹색 5개, 흰색 없음 `[사용자 지정, 2026-12-15 저녁]`. 기본 배치(`armio.PART_HOME`, 월드): 상자 가운데와 네 귀퉁이 근처. 시연·시험에서는 라운드마다 무작위 자리 | 월드의 `part_01` ~ `part_05` |

그리퍼를 수직으로 내려 집을 수 있는 거리는 OMX 밑동에서 약 280 mm까지입니다(`[계산]`, URDF 기구학). 가장 먼 부품은 약 260 mm, 가장 가까운 부품은 약 140 mm에 있습니다. 부품이 서로 붙어 있으면 손가락이 들어갈 틈이 없고, 여러 층으로 쌓으면 접촉 계산 때문에 시뮬레이션이 실제 시간의 약 0.1배로 느려져서(`[실측]`, 30개 두 층) 한 층으로 폈습니다. 벽을 6 mm로 낮춘 것은 그리퍼 때문입니다. 손가락은 손목 쪽이 폭 42 mm의 판이라, 부품 가운데를 잡을 때 그 판이 벽 위에 걸려 벽 옆 줄의 부품까지 내려가지 못했습니다(`[실측]`, 40 mm 벽과 30 mm 부품, 15 mm 벽과 12 mm 부품). 벽은 부품보다 낮아야 합니다.

시뮬레이션 그리퍼는 `gripper_joint_1` 0.10 rad까지 닫습니다(`[실측]`, 12개 중 12개 성공). 0.0(끝까지)으로 닫으면 손가락이 2 g 부품을 파고들어 놓을 때 떨어지지 않았고, 0.05는 늦게 떨어졌습니다. 실물 그리퍼와는 다를 수 있습니다.

부품 크기를 바꾸려면 두 `model.sdf`의 꼭짓점(`<point>`)과 높이를 고치고, 개수나 배치를 바꾸려면 월드의 `<include>` 줄을 고칩니다.

## 트럭과 트레일러

트레일러는 Pinky와 다른 물체(별도 모델)이고, 기차 객차처럼 연결 고리 하나로 이어집니다.

| 파일 | 내용 |
|---|---|
| `models/trailer.sdf` | 트레일러 모델(바퀴 빼고 모두 노란색, 2026-12-15). 앞쪽 연결 고리(`hitch`)를 축으로 몸체가 좌우로 꺾이고(±80°), 뒤쪽 바퀴 2개로 굴러갑니다 |
| `urdf/pinky_truck.urdf.xacro` | Pinky Pro. `trailer:=true`이면 연결 장치(Gazebo DetachableJoint)가 들어가, 트레일러의 연결 고리를 Pinky 몸체에 붙입니다. `false`이면 기본 Pinky Pro |

어느 Pinky가 트레일러를 끄는지는 `config/robots/pinkyN.yaml`의 `trailer`입니다. `omx_only:=true`에서 정차 자리에 세울 Pinky는 `docked_for_omx: true`인 것입니다.

| 치수 | 값 | 출처 |
|---|---|---|
| 트레일러 몸체 | 길이 170 × 폭 70, 테두리 위 85, 적재함 바닥 40(모두 땅에서). 위는 앞에서 70까지 뚜껑으로 막고 뒤 100만 열림 | `[사용자 지정, 2026-12-12]` |
| 벽·뚜껑 두께, 밑면 | 5 mm, 밑면은 땅에서 10 띄움(바닥까지 꽉 찬 몸체) | `[가정]` |
| 적재함 | 안쪽 160 × 60, 깊이 45. 열린 입구 안쪽 95 × 60, 몸체 가운데보다 32.5 뒤 | `[계산]` |
| 연결 고리 위치 | Pinky 바퀴 축 뒤 90 mm, 높이 30 mm | `[가정]` |
| 연결 고리 → 적재함 가운데 | 125 mm (막대 40 + 몸체 반 85) | `[가정]` |
| 뒷바퀴 | 반지름 30 mm, 적재함 가운데 뒤 20 mm | `[가정]` |

곧게 연결했을 때 적재함 가운데는 Pinky 바퀴 축 뒤 215 mm이고(`BED_OFFSET`), 트레일러 뒤끝은 300 mm입니다. 관제 패널(`loading_ui/layout.py`), 차선 채점(`loading_lane/track.py`의 `TRAILER_BOX`), Nav2 트럭 footprint(`loading_bringup/launch/nav.launch.py`)도 같은 치수로 맞췄습니다.

## OMX 데이터 수집용 (`omx_only:=true`)

`ros2 launch loading_sim loading_station.launch.py omx_only:=true`는 OMX, 공급 상자, 정차한 pinky1과 바퀴 달린 트레일러(`truck:=false`면 고정 적재함 `models/truck_bed`), 위 카메라(`models/top_camera`, `/omx1/top_camera/image_raw`)만 띄웁니다. 위 카메라는 (-1.11, -0.10), 높이 0.45 m에서 똑바로 내려다보며 x -1.34~-0.88, y -0.41~+0.21을 담습니다 `[가정]`(실물 위치 모름, 2026-12-15 상자를 옮기며 가운데를 옮김). 화면 없이 돌리려면 `gui:=false`.

| 고정 적재함 | 값 | 출처 |
|---|---|---|
| 위치 | 정차 자리 적재함 가운데 (-0.995, -0.115) | `[가정]` |
| 안쪽 / 테두리 위 | 80 × 80 / 70 mm | `omx_loading` 저장소의 `docs/jig.md` |
| 바닥 높이 | 15 mm (깊이 55 mm, 몸체가 허락하는 최대) | 사용자 지정. `omx_loading` 저장소의 `docs/jig.md`는 60 mm |

Pinky 트레일러(`models/trailer.sdf`)는 2026-12-12에 170 × 70 × 85로 바꿨지만, 이 고정 적재함은 아직 옛 치수(안쪽 80 × 80, 테두리 위 70)입니다.

### 자동 시연 기록 (`omx_demo/`)

| 파일 | 내용 |
|---|---|
| `omx_kin.py` | URDF에서 옮긴 OMX-F 기구학(FK, 위에서 내려 잡는 IK) |
| `armio.py` | 팔·그리퍼 명령, 관절 읽기, 부품 위치 읽기·옮기기(Gazebo) |
| `pickplace.py` | 자동 집기·놓기 시험. 그리퍼는 0.10 rad까지 닫음 |
| `simrec.py` | 자동 시연을 LeRobot 데이터셋으로 저장 |
| `simrun.py` | 학습한 가중치(ACT)로 Gazebo 팔을 움직이고, 적재함에 넣은 개수를 셈 |
| `plot_loss.py` | 학습 로그의 손실 그래프(10초마다 갱신) |

`simrec.py`는 실물 `scripts/record.sh`와 같은 형식으로 저장합니다: `robot_type` omx_follower, 30 fps, 모터 6개 `.pos`(상태와 행동), 카메라 top·wrist 640 × 480 영상, 작업 문장 `scripts/env.sh`의 것. 시뮬레이션 시간 1/30초마다 한 장씩 찍어서 시뮬레이션 속도와 상관없이 실제 속도로 재생됩니다. 행동(action)은 팔 제어기의 목표 자세와 그리퍼 명령입니다. 실패한 시연은 버립니다.

라디안을 LeRobot 단위로 바꾸는 식은 공장 보정값(0~4095, 2048 = 0 rad)을 가정했습니다 `[가정]`. 그리퍼는 시뮬레이션 손가락 각도를 그대로 넣어서 실물 그리퍼 값과 다릅니다 `[확인 필요]`.

```bash
ros2 launch loading_sim loading_station.launch.py omx_only:=true gui:=false   # 다른 창
source /opt/ros/jazzy/setup.bash; source ~/tinyhaul_ws/install/setup.bash
cd ~/tinyhaul_ws/src/tinyhaul/ros/loading_sim/omx_demo
~/lerobot/.venv/bin/python simrec.py --name sim_pick_v1 --episodes 50          # ~/omx_data/omx1/sim/sim_pick_v1
```

시연 하나는 **녹색 부품 1개**를 웅크린 시작 자세(HOME)에서 집어 트레일러 입구 가운데 위에서 놓고 다시 HOME으로 돌아오는 것입니다. 옮길 부품은 **남은 부품 중 팔 밑동에 가장 가까운 것**입니다. 옮긴 부품은 적재함에 두고, 5개가 모두 들어가면 라운드가 끝납니다. 개수는 가상에서는 Gazebo 위치로 셉니다. (규칙 `[사용자 지정, 2026-12-15 저녁]`: 목표 = "제품 5개를 모두 잡아서 트레일러에 넣는다", 시연 단위는 제품 하나)

라운드마다 5개를 상자 안 **무작위 자리**에 놓습니다(`armio.random_layout`, 자리 표 없음). 규칙 `[계산]`:
- 부품 가운데가 상자 가운데에서 x ±50, y ±75 mm 안(옛 4 × 3 자리의 바깥 줄까지). 안쪽 벽에서 30 mm라 벌린 손가락(약 49 mm)이 벽에 닿지 않고, 어디든 팔이 닿음(무작위 배치 60판, 300개 모두 역기구학 풀림)
- 부품 가운데끼리 45 mm 이상(벌린 손가락이 옆 부품을 치지 않게)
- 팔 밑동에서의 거리가 서로 10 mm 이상 달라서 "가장 가까운 것"이 늘 하나로 정해짐
- 회전은 육각형 한 주기(±30°) 안에서 무작위

`--fixed`를 주면 기본 배치(`PART_HOME`)에 ±3 mm, ±30°만 흔들어 둡니다(시험용).

예전 규칙(12자리, 녹색 6 + 흰색 6, 섞기 또는 고정)으로 만든 데이터와 가중치는 가상 시험에서 모두 실패했습니다(v3 0/10, 고정 배치 0/3). 시작 장면이 거의 같은데 목표가 달라 "다음 차례"를 정하지 못한 것으로 봅니다 `[추정]`.

### 학습과 저장 위치

옵션은 `arm/scripts/train.sh`와 같습니다. 실물 데이터셋으로 바꿀 때는 `repo_id`, `root`, 이름만 바꿉니다.

```bash
~/lerobot/.venv/bin/lerobot-train \
  --dataset.repo_id=local/sim_pick_v1 --dataset.root=$HOME/omx_data/omx1/sim/sim_pick_v1 \
  --policy.type=act --policy.device=cuda --policy.push_to_hub=false \
  --output_dir=$HOME/omx_data/omx1/outputs/train/act_sim_pick_v1 --job_name=act_sim_pick_v1 \
  --steps=20000 --save_freq=5000 --batch_size=8
```

| 무엇 | 위치 |
|---|---|
| 데이터셋 | `~/omx_data/omx1/sim/sim_pick_v1` (시연 50개, 약 16,500프레임) |
| 가중치 | `~/omx_data/omx1/outputs/train/act_sim_pick_v1/checkpoints/` (5,000스텝마다: `005000` ~ `020000`, 최종본 `last/pretrained_model`) |

오래 걸리는 학습은 터미널이나 Claude Code 세션이 꺼져도 계속 돌게 `setsid nohup ... &`로 띄웁니다. 덮개를 닫으면 절전으로 들어가 학습이 죽습니다(`[실측]`). 손실 그래프: `python3 omx_demo/plot_loss.py <학습 로그> 20000`.

가상에서 가중치 시험(시뮬레이션을 `omx_only:=true`로 띄운 뒤):

```bash
cd ~/tinyhaul_ws/src/tinyhaul/ros/loading_sim/omx_demo
~/lerobot/.venv/bin/python simrun.py ~/omx_data/omx1/outputs/train/act_sim_pick_v1/checkpoints/last/pretrained_model --trials 10
```

한 번의 시험은 부품을 모두 공급함으로 되돌리고(적재함 비움) 가중치를 30초(시뮬레이션 시간) 돌린 뒤 적재함 개수가 늘었는지 봅니다. `--keep`이면 적재함을 비우지 않고 5개가 찰 때까지 이어 갑니다. 팔에 가장 가까운 부품이 들어가야 성공입니다. 부품은 `simrec.py`처럼 무작위 자리에 놓습니다(`--fixed`면 기본 배치). 입력과 출력은 `simrec.py`와 같은 변환을 씁니다.

중간에 멈췄으면 마지막 저장(`checkpoints/last`)부터 이어서 돌립니다:

```bash
~/lerobot/.venv/bin/lerobot-train --resume=true \
  --config_path=$HOME/omx_data/omx1/outputs/train/act_sim_pick_v1/checkpoints/last/pretrained_model/train_config.json
```

- 스텝 수: 50개 × 약 330프레임 ÷ 배치 8 ≈ 1에폭 2,000스텝, 10에폭 = 20,000스텝 (`arm/docs/hardware.md`의 "5~10 에폭").
- 데이터셋과 가중치는 저장소에 넣지 않고, 외부 업로드(`push_to_hub`)는 끕니다.
- 가상 가중치는 실물에 그대로 쓰지 않습니다. 화면, 관절 단위 `[가정]`, 그리퍼 값이 실물과 다릅니다. 실물은 실물 데이터로 학습하고, 가상 가중치는 연습과 미세조정 출발점으로 씁니다.

### 떼고 붙이기

```bash
ros2 topic pub --once /pinky1/trailer/detach std_msgs/msg/Empty   # 떼기
ros2 topic pub --once /pinky1/trailer/attach std_msgs/msg/Empty   # 붙이기
ros2 topic echo /pinky1/trailer/state                             # attached / detached
```

붙이기는 그 순간의 자리 그대로 고정합니다. 떼어 둔 트레일러에 다시 붙이려면 Pinky를 연결 고리 앞에 맞춰 세운 뒤 보냅니다.

트레일러는 ROS의 TF에는 나오지 않습니다(RViz에 보이지 않음). Gazebo 화면에서만 보입니다.

## OMX 손목 카메라

`urdf/omx_f_station.urdf.xacro`: ROBOTIS의 OMX-F 모델(고치지 않음)에 손목 카메라를 더한 것입니다. `[가정]`

두 OMX는 같은 설명(`urdf/omx_f_station.urdf.xacro`)을 쓰고 각자 네임스페이스 아래에 둡니다(`config/robots/omxN.yaml`의 `namespace`): `/omxN/controller_manager`, `/omxN/arm_controller/joint_trajectory`, `/omxN/gripper_controller/gripper_cmd`, `/omxN/joint_states`, `/omxN/wrist_camera/image_raw`, `/omxN/camera_tilt`. TF 프레임은 `omxN/link0`처럼 앞에 `omxN/`가 붙고, `omxN/world`는 그 팔 밑동이라 아레나의 `world`와 이어져 있지 않습니다. 런처(`launch/robots.py`)가 설명의 `/omx/` 토픽을 `/omxN/`으로 바꾸고 gz_ros2_control 플러그인에 `<ros><namespace>/omxN</namespace></ros>`를 넣습니다(컨트롤러 yaml은 `/**` 키라 그대로 맞음). 관제 지도(`loading_ui`)는 두 팔의 `joint_states`를 받아 그립니다. 데이터 기록·시험 스크립트(`omx_demo/`)는 omx1만 씁니다(`armio.ARM_NS`). 2026-12-15 전까지 omx1은 네임스페이스 없이(`/joint_states`, `/omx/...`) 떴습니다.

- 손목(link5) 위, 그리퍼 쪽을 바라봄. 640 × 480, 30 Hz (실물 기록 설정 `arm/scripts/env.sh`와 같게)
- 위아래 각도 관절(`omx_camera_tilt_joint`): -0.3 ~ 1.5 rad(+ = 아래), 처음 0.6 rad. Gazebo의 JointPositionController가 `/omx1/camera_tilt`를 따라 돌립니다
- 이 관절은 ros2_control에 들어 있지 않아 팔 제어기와 따로 움직입니다

## 토픽

| 대상 | 토픽 |
|---|---|
| OMX (`omx1`, `omx2`) | `/omxN/arm_controller/follow_joint_trajectory`, `/omxN/gripper_controller/gripper_cmd`, `/omxN/joint_states`, `/omxN/wrist_camera/image_raw`, `/omxN/camera_tilt` (`std_msgs/Float64`, rad, + = 아래) |
| pinkyN | `/pinkyN/cmd_vel`, `/pinkyN/odom`, `/pinkyN/scan`, `/pinkyN/camera/image_raw`, `/pinkyN/imu_raw` |
| 트레일러 | `/pinky1/trailer/detach`, `/pinky1/trailer/attach` (`std_msgs/Empty`), `/pinky1/trailer/state` (`std_msgs/String`) |
| TF | `world → link0 …`, `world → pinkyN/odom → pinkyN/base_footprint` |

## pinky_pro를 고치지 않고 바꾼 것

`urdf/pinky_gz_ns.urdf.xacro`는 `pinky_description/urdf/pinky_gz.urdf.xacro`(pinky_pro `b1600c3`)를 복사해 고친 것입니다. 원본은 `namespace`를 주면 라이다, 카메라, IMU, 바퀴 마찰이 붙을 링크 이름에도 접두어를 붙여서, 아무 링크에도 붙지 않습니다(링크 이름에는 접두어가 없음). 그래서 이름공간을 쓰는 두 대 이상에서는 센서가 나오지 않습니다. 복사본은 링크 이름을 그대로 씁니다.
