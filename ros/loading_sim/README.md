# loading_sim

적재소 시뮬레이션입니다. 보통은 조종판과 함께 `ros2 launch loading_bringup loading.launch.py`로 띄웁니다. 아래는 시뮬레이션만 띄울 때입니다.

 한 Gazebo 월드에 OMX-F 팔 3대(`omx1`, `omx2`, `omx3`), 트레일러를 끄는 Pinky Pro 트럭 2대(`pinky1` + `pinky1_trailer`, `pinky2` + `pinky2_trailer`)를 띄웁니다.

```bash
ros2 launch loading_sim loading_station.launch.py              # Gazebo 창 포함
ros2 launch loading_sim loading_station.launch.py rviz:=true   # RViz도 함께
ros2 launch loading_sim loading_station.launch.py gui:=false   # 창 없이 서버만
ros2 launch loading_sim loading_station.launch.py robots:=pinky1,omx1   # 일부 로봇만
ros2 launch loading_sim loading_station.launch.py pinky2_at:=charge   # 트럭을 차고 대신 base.yaml 의 다른 자리에서 시작
```

## 팀 작업 구조 (2026-12-15)

로봇 5대(`pinky1`, `pinky2`, `omx1`, `omx2`, `omx3`)를 한 사람이 한 대씩 맡습니다. 같은 파일을 여럿이 고치지 않도록 나눴습니다.

| 위치 | 내용 | 누가 고치나 |
|---|---|---|
| `config/robots/<이름>.yaml` | 그 로봇의 값: 네임스페이스, 자리(`pose`: x, y m, yaw 도), 트레일러 여부, 시작 자세 | 그 로봇 담당자 |
| `launch/robots.py` | 로봇 종류별로 띄우는 코드 한 벌(`arm_actions`, `pinky_actions`). 같은 종류 두 대가 같은 코드를 씀 | 바꿀 때 팀이 함께 봄 |
| `launch/loading_station.launch.py` | 월드, 정차 자리, 위·사이드 카메라, 실행 인자(`robots`, `omx_only` 등) | 거의 안 고침 |

- 로봇을 더하려면 `config/robots/`에 파일을 만들고 `robots.py`의 `ROBOTS`에 이름을 넣습니다.
- 자리는 `config/base.yaml`(기지 배치)에 있습니다. 로봇 설정은 좌표 대신 그 파일의 자리 이름을 적습니다(Pinky는 `place`, 팔은 `station`). 관제 지도(`loading_ui/layout.py`)와 OMX 스크립트(`omx_demo/armio.py`)도 같은 파일을 읽으므로, 자리를 바꿀 때는 `base.yaml`만 고칩니다.
- 두 팔은 이름이 대칭입니다: `/omx1/...`, `/omx2/...`, Gazebo 모델 `omx1`, `omx2`, TF 프레임 `omx1/<링크>`, `omx2/<링크>` (2026-12-15, `[사용자 지정]`). 각 팔의 `omxN/world`는 그 팔 밑동에 있고 기지의 `world`와 이어져 있지 않습니다.
- 각자 짜는 동작 코드는 한 파일을 나눠 쓰지 말고 로봇별 폴더나 패키지에 둡니다(OMX 시연 코드는 `omx_demo/`).

## 배치 (기지 좌표, m)

기지는 2500 × 1600 mm 판입니다 `[가정]`. 원점은 판의 남서쪽 모서리이고, +x는 동쪽, +y는 북쪽입니다.

![기지 치수 도면](../../docs/base-plan.svg)

배치는 `config/base.yaml` 하나에 mm로 적혀 있고, `scripts/make_base.py`가 거기서 네 가지를 만듭니다.

| 생성물 | 내용 |
|---|---|
| `worlds/base.sdf` | 이 패키지의 Gazebo 월드 |
| `loading_bringup/maps/nav/base.yaml`, `base.pgm` | Nav2 지도 |
| `loading_bringup/maps/base.svg` | 바닥 그림. 조종판 배경이자 인쇄 원본 |
| `docs/base-plan.svg` | 치수 도면 (위 그림) |

```bash
python3 scripts/make_base.py           # 저장소 루트에서. base.yaml 을 고친 뒤 다시 생성
python3 scripts/make_base.py --check   # 치수 검사 + 생성물이 설정과 같은지 (scripts/check.sh 가 돌림)
```

생성물은 손으로 고치지 않습니다. 치수 검사는 판을 벗어나는 것, 차고 칸과 도크의 길이, 두 트럭(꺾이는 트레일러, 고정 트레일러)이 모퉁이를 도는 여유, 팔이 닿는 거리, 트럭 치수가 이 패키지의 모델과 같은지를 봅니다.

| 물건 | 위치 | 비고 |
|---|---|---|
| 도로 | 서 x 0.35, 동 x 1.80, 남 y 0.19, 가운데 y 0.57, 북 y 1.17 (중심선). 폭 0.32 | 그림만 있고 충돌은 없음. 한 방향으로 돎(서쪽 도로는 남으로, 북쪽 도로는 서로) |
| 적재소 정차 자리 (`places.load`) | 바퀴 축 (0.35, 0.77), 남쪽(-y)을 봄 | 서쪽 도로에 그대로 섬. 적재함 가운데 (0.35, 0.985) |
| OMX 밑동 (`omx1`) | (0.195, 0.82), 방향 0° | 적재함 가운데에서 (-155, -165) mm. 2차 경기장 때와 같은 관계 |
| 공급 상자 + 녹색 부품 5개 | (0.17, 1.007), 90° 돌림(바깥 x 170 × y 220) | 팔의 트레일러 쪽(+y). 팔, 상자, 적재함의 서로 간 위치는 전과 같음 `[사용자 지정, 2026-12-15]`. 부품은 라운드마다 무작위 자리(아래 "시연 기록") |
| 두 번째 OMX(`omx2`) 밑동 | (2.30, 0.87), 방향 180° | 하역장 도크 뒤에서 서쪽(-x)을 봄. 팔만(창고 칸은 그림). `omx2:=false`로 끔 |
| 세 번째 OMX(`omx3`) 밑동 | (1.60, 1.39), 방향 -90° | 충전 자리 북쪽에서 도로(-y)를 봄. 팔만(충전기와 충전구 모형은 없음). `robots:=`에서 빼면 끔 |
| pinky1 (트럭+트레일러) | 차고 A (1.19, 1.45), 서쪽(-x)을 봄 | `config/robots/pinky1.yaml`의 `place: garage_a` |
| pinky2 (트럭+트레일러) | 차고 B (0.59, 1.45), 서쪽을 봄 | `place: garage_b` |
| OMX 시작 자세 | `[0, -1.57, 1.57, 1.57, 0]` | ROBOTIS omx_f `home`(웅크린 자세). 두 팔 모두 이 자세로 생성(`ARM_REST`), 시연도 여기서 시작하고 끝남 `[사용자 지정, 2026-12-15]` |
| 사이드 카메라 | (0.265, 1.55, 0.15), -y를 봄 | `side_camera:=true`일 때만. 팔 높이를 보는 가상 전용 카메라(`/sim/side_camera/image_raw`), 시연 데이터에 넣지 않음 `[사용자 지정, 2026-12-15]` |
| xyz 축 | 원점 (0, 0) | x 빨강, y 초록, z 파랑, 0.2 m. 보이기만 함(`world_axes`) |

하역장 도크(후진으로 트레일러를 넣는 자리), 충전 자리, 차고 칸, 대기선, 건널목의 좌표는 `config/base.yaml`에 있습니다. 정지턱과 가이드는 지금 그림만 있고 충돌이 없습니다 `[가정]`.

## 벽과 건물 (라이다용)

판 둘레의 벽 4개(두께 0.03 m, 높이 0.15 m)와 도로 사이의 건물 4개(높이 0.15 m)에만 충돌이 있습니다. Nav2 지도 `loading_bringup/maps/nav/base.pgm`이 이것을 그린 것이고, 위치 추정(AMCL)이 이 벽과 건물을 봅니다. 팔과 공급 상자는 지도에 없습니다.

`odom_tf:=false`이면 `world → pinkyN/odom` 고정 변환을 내지 않습니다. Nav2를 띄울 때(`loading_bringup nav:=true`) AMCL이 대신 `map → pinkyN/odom`을 냅니다.

## 공급 상자와 부품

OMX가 집어 트럭 적재함으로 옮기는 부품입니다. 따로 적지 않은 값은 `[가정]`입니다.

| 물건 | 값 | 파일 |
|---|---|---|
| 공급 상자 | 빨강, 바깥 220 × 170(90° 돌려 x 170 × y 220), 벽 높이 6 (바닥 위), 고정 | `worlds/base.sdf`의 `supply_bin` (`scripts/make_base.py`가 만듦) |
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

`ros2 launch loading_sim loading_station.launch.py omx_only:=true`는 OMX, 공급 상자, 정차한 pinky1과 바퀴 달린 트레일러(`truck:=false`면 고정 적재함 `models/truck_bed`), 위 카메라(`models/top_camera`, `/omx1/top_camera/image_raw`)만 띄웁니다. 위 카메라는 (0.235, 1.00), 높이 0.45 m에서 똑바로 내려다보며 x 0.005~0.465, y 0.69~1.31을 담습니다 `[가정]`(실물 위치 모름, 2026-12-15 상자를 옮기며 가운데를 옮김). 화면 없이 돌리려면 `gui:=false`.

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
| 트레일러 | `/pinkyN/trailer/detach`, `/pinkyN/trailer/attach` (`std_msgs/Empty`), `/pinkyN/trailer/state` (`std_msgs/String`), `/pinkyN/trailer/joint_state` (`sensor_msgs/JointState`: 연결부 `hitch_joint`와 두 바퀴. 실물에는 없는 값) |
| TF | `world → link0 …`, `world → pinkyN/odom → pinkyN/base_footprint` |

## pinky_pro를 고치지 않고 바꾼 것

`urdf/pinky_gz_ns.urdf.xacro`는 `pinky_description/urdf/pinky_gz.urdf.xacro`(pinky_pro `b1600c3`)를 복사해 고친 것입니다. 원본은 `namespace`를 주면 라이다, 카메라, IMU, 바퀴 마찰이 붙을 링크 이름에도 접두어를 붙여서, 아무 링크에도 붙지 않습니다(링크 이름에는 접두어가 없음). 그래서 이름공간을 쓰는 두 대 이상에서는 센서가 나오지 않습니다. 복사본은 링크 이름을 그대로 씁니다.
