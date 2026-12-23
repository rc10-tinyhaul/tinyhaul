# tinyhaul_mission

임무 관리자입니다. 주문을 임무로 나눠 트럭에 배정하고, 트럭과 로봇팔 제어기 사이의 순서를 지키며 한 바퀴를 진행시키는 창 없는 ROS 2 노드입니다([기술 요구사항](../../docs/trd.md) 3.1·3.3·3.4절).

들어 있는 것: 주문과 임무 목록(ORD-1·2), 배차(DSP-1), 한 바퀴 진행(INT-1: 적재소 → 상차 → 도크), 사람 호출과 이어가기(INT-5), 충전(CHG)과 차고 복귀, 단계 기록(INT-4). 하차는 쓰지 않는 구성이 기본이고(UNL-5), 로봇팔은 가짜 제어기로도 돕니다(INT-3). 상차·하차 정책과 후진 접안은 아래 "자기 일을 붙이는 방법"으로 붙입니다.

## 실행

`ros` 컨테이너(`./run.sh`)에서 실행합니다. 처음이거나 파일을 더했으면 먼저 빌드합니다([개발 환경](../../docs/setup.md) 4장).

```bash
ros2 run tinyhaul_mission mission                    # 가짜 트럭, 충전소 제어기 http://localhost:8093
ros2 run tinyhaul_mission mission_cmd watch          # 다른 터미널: 상태가 바뀔 때마다 한 줄
```

| 매개변수 (`--ros-args -p 이름:=값`) | 기본 | 뜻 |
|---|---|---|
| `truck` | `fake` | `fake`: 사람이 `stopped`로 "섰음"을 알림. `auto`: 보내면 바로 선 것으로 함(로봇 없이 흐름만 볼 때). `nav`: Nav2로 보내고, 위치와 속도로 섰는지 확인(시뮬레이션의 `nav:=true`). `route`: 임시 주행(아래 "임시 주행", 시뮬레이션의 `drive:=route`) |
| `trucks` | `[pinky1, pinky2]` | 트럭 이름 |
| `dispatch` | `trucks`와 같음 | 임무를 맡길 트럭. 한 대로만 돌리려면 `"[pinky2]"`, 아무에게도 맡기지 않으려면 `"[none]"` |
| `load_url`, `unload_url`, `charge_url` | `http://localhost:8091`, `8092`, `8093` | 로봇팔 제어기 주소. `arm` 컨테이너에 띄웠으면 `http://arm:8093` |
| `record` | 비어 있음 | 단계 기록 파일. 비우면 남기지 않음. 호스트에 남기려면 저장소 안 경로(`/ws/src/tinyhaul/logs/mission.jsonl`, git에 들어가지 않음) |

### 로봇 없이 주문부터 한 바퀴 (가짜 트럭, 가짜 제어기)

```bash
./run.sh                                          # 터미널 1: 가짜 로봇팔 제어기 셋 (2초 뒤 성공)
cd /ws/src/tinyhaul/arm
for place in load unload charge; do python3 -m omx_loading.station --place $place --fake-seconds 2 & done

./run.sh                                          # 터미널 2: 임무 관리자 (보내면 바로 서는 트럭)
ros2 run tinyhaul_mission mission --ros-args -p truck:=auto \
  -p record:=/ws/src/tinyhaul/logs/mission.jsonl

./run.sh                                          # 터미널 3: 진행 보기
ros2 run tinyhaul_mission mission_cmd watch

./run.sh                                          # 터미널 4: 주문
ros2 run tinyhaul_mission mission_cmd order --count 2
```

임무가 `queued → to_load → loading → hauling → docking → done`으로 가고, 두 임무가 끝나면 트럭이 충전(`to_charge … released`)한 뒤 차고로 돌아갑니다(`returning → parked`). 기록 파일에는 단계마다 한 줄, 임무마다 `step`이 `mission`인 줄이 하나 남습니다.

- 적재소 제어기를 `--fake-result failed`로 띄우면 임무가 `need_human`(멈춘 단계 `loading`)에서 멈춥니다. `mission_cmd ack pinky1`이면 싣기부터 다시 하고, `mission_cmd ack pinky1 --skip`이면 싣기를 된 것으로 보고 도크로 갑니다.
- `truck:=fake`(기본)로 띄우면 트럭이 적재소에 섰다고 사람이 `mission_cmd stopped pinky1`로 알려야 싣기를 시작합니다.
- 하차까지 돌리려면 `config/stations.yaml`의 `unload.enabled`를 `true`로 바꿉니다.

### 로봇 없이 충전 한 번 (가짜 트럭, 가짜 제어기)

```bash
./run.sh arm                                      # 터미널 1: 충전소 제어기 (가짜 실행기, 10초)
omx-station --place charge --fake-seconds 10

./run.sh                                          # 터미널 2: 임무 관리자
ros2 run tinyhaul_mission mission --ros-args -p charge_url:=http://arm:8093 \
  -p record:=/ws/src/tinyhaul/logs/mission.jsonl

./run.sh                                          # 터미널 3: 명령
ros2 run tinyhaul_mission mission_cmd charge pinky1 --here
ros2 run tinyhaul_mission mission_cmd stopped pinky1      # 사람이 "섰음"
ros2 run tinyhaul_mission mission_cmd state
```

상태가 `at_charge → charging → released`로 가고, 기록 파일에 단계마다 한 줄씩 남습니다. 제어기를 `--fake-result failed`로 띄우면 `released`(충전 없이 출발), `need_human`이면 `need_human`에서 멈춥니다. 멈춘 트럭은 `mission_cmd ack pinky1`로 풉니다.

### 정책 실행기로 충전 한 번

충전소 제어기를 정책 실행기로 띄우면 팔의 단계가 `inserting → confirming → holding → removing`으로 가고, 트럭 표시가 충전 중 → 완료 → 끔으로 바뀝니다. 터미널 2·3은 위와 같습니다.

```bash
./run.sh arm                                      # 터미널 1: 충전소 제어기
omx-station --place charge --executor policy --dry-run   # 팔 없이 순서만 (정책 대신 그 시간만큼 기다림)
omx-station --place charge --executor policy             # 실물 정책. 팔이 움직입니다 (사람이 확인한 뒤)

./run.sh arm                                      # 다른 터미널: 체결 확인(confirming) 중에 체결 신호를 보내 보기
curl -X POST localhost:8093/signal -d '{"plug": "failed"}'
```

- 신호를 보내지 않으면 5초 뒤 체결로 보고 충전합니다. 실패 신호를 보내면 충전 없이 뽑고 `failed`라 트럭은 충전 없이 출발합니다(`released`).
- 끝날 때 팔이 충전기를 쥐고 있으면 제어기가 `need_human`을 알려 트럭이 멈춰 있습니다.
- 정책 이름과 시간은 `arm/config/policies.yaml`, 실물에서 돌리는 순서는 [충전기 문서](../../arm/docs/charger.md)의 "제어기로 돌리기"에 있습니다.

### 시뮬레이션에서 (Nav2 트럭)

```bash
./run.sh sim nav:=true mission:=true              # 터미널 1 (창이 뜹니다): 시뮬레이션, Nav2, 임무 관리자, 가짜 로봇팔 제어기 셋

./run.sh                                          # 터미널 2
ros2 run tinyhaul_mission mission_cmd watch                      # 상태가 바뀔 때마다 한 줄

./run.sh                                          # 터미널 3
ros2 run tinyhaul_mission mission_cmd order                      # 주문. 트럭이 준비되면(Nav2 가 켜지면) 임무를 맡아 출발
ros2 run tinyhaul_mission mission_cmd charge pinky2 --wait       # 또는 충전만: 차고에서 충전 자리로 보내 충전
```

창 없이 돌리려면 컨테이너 안에서 `ros2 launch loading_bringup loading.launch.py nav:=true mission:=true gui:=false ui:=false`를 씁니다.

충전만 바로 보려면 트럭을 충전 자리에서 시작시킵니다. 충전은 충전 자리에 섰는지 확인하는 데서 시작하므로 주행을 기다리지 않아도 됩니다.

```bash
./run.sh sim nav:=true mission:=true pinky2_at:=charge          # 터미널 1: 트럭 B 를 충전 자리에서 시작 (loading_bringup 의 옵션)
ros2 run tinyhaul_mission mission_cmd charge pinky2 --here      # 다른 터미널: 보내지 않고 충전
```

- **트럭이 가는 동안에는 `mission_cmd state`를 되풀이해 띄우지 않습니다.** 진행은 `watch` 하나로 봅니다. 명령을 몇 초마다 새로 띄우면 그 부하로 Nav2가 "앞에 충돌"을 되풀이하다 포기하는 일이 있었습니다 `[이 PC에서 확인: 8초마다 띄우면 5번 중 5번 실패, 띄우지 않으면 2번 중 2번 도착]`.
- **Nav2가 켜지기 전에는 트럭을 보낼 수 없습니다.** Nav2는 트럭마다 차례로 켜지고, 느린 PC에서는 몇 분 걸립니다. 그 전의 명령은 "아직 준비되지 않았습니다"로 거절됩니다. `--wait`를 붙이면 준비될 때까지 기다렸다 보내고, `mission_cmd state`에는 준비되지 않은 트럭이 "(준비 안 됨)"으로 나옵니다.
- **Gazebo 창이나 조종판 창을 닫으면 전체가 꺼집니다**([loading_bringup](../loading_bringup/README.md)). 임무 관리자도 함께 꺼집니다.
- 임무 관리자는 하나만 뜹니다. 이미 떠 있으면 나중에 띄운 것은 알리고 끝납니다.
- 임무 관리자를 따로 띄울 때(`ros2 run tinyhaul_mission mission --ros-args -p truck:=nav`)는 시뮬레이션을 다시 띄워도 그대로 둘 수 있습니다. 시뮬레이션 시간이 되돌아가면 위치 기억을 비웁니다.

## 명령과 상태

| 명령 (`mission_cmd …`) | 하는 일 |
|---|---|
| `order` | 주문. 정해진 개수(`config/dispatch.yaml`의 `order_count`)의 임무가 됨. `--count N`으로 개수를, `--item`, `--to`로 화물 종류와 창고 칸을 정할 수 있음. 정하지 않은 종류와 칸은 적재소 제어기가 실은 뒤 `/state`의 `item`, `to`로 알려 주면 채움 |
| `cancel <임무>` | 기다리는 임무나 사람을 기다리는 임무를 취소(`failed`). 진행 중인 임무는 취소하지 못함 |
| `charge <트럭>` | 충전 자리로 보내고 충전. `--here`면 이미 충전 자리에 있는 것으로 함. `--wait`면 트럭이 준비될 때까지 기다렸다 보냄(`go`도 같음) |
| `stopped <트럭>` | 가짜 트럭이 가던 자리에 섰다고 알림 |
| `go <트럭> <자리>` | `base.yaml`의 `places`로 보냄 |
| `stop` | 전체 정지: 하던 일을 멈추고 모든 로봇팔 제어기에 `/stop`. 정지 중에도 주문은 받고 배차만 미룸 |
| `resume` | 전체 정지를 풂. 정지로 멈춘 트럭만 멈춘 단계부터 이어 감. 정지 전에 실패로 사람을 부른 트럭은 그대로 남음 |
| `ack <트럭>` | 실패로 사람을 부른 트럭(`need_human`)을 사람이 확인함. 멈춘 임무는 그 단계부터 다시 함. `--skip`이면 그 단계를 된 것으로 보고 다음 단계부터. 전체 정지 중에는 받지 않음 |
| `state`, `watch` | 상태 출력 |

`mission_cmd`는 `/mission/command`(std_msgs/String, JSON)에 명령을 싣고, 노드는 `/mission/state`에 트럭별 상태를 싣습니다. 형식은 기술 요구사항 3.4절에 있습니다. 관제 화면도 이 두 토픽을 씁니다.

임무의 상태(기술 요구사항 3.1절):

```mermaid
stateDiagram-v2
    [*] --> queued: order
    queued --> to_load: 트럭에 배정 (적재소가 비었을 때)
    to_load --> loading: 적재소 도착
    loading --> hauling: 팔이 물러남
    hauling --> docking: 도크 앞 도착 (도크가 비었을 때 출발)
    docking --> unloading: 하차를 쓰는 구성
    docking --> done: 하차를 쓰지 않는 구성
    unloading --> done: 팔이 물러남
    to_load --> need_human
    loading --> need_human
    hauling --> need_human
    docking --> need_human
    unloading --> need_human
    need_human --> loading: ack, 전체 정지로 멈췄으면 resume (멈춘 단계로. 그림은 loading 에서 멈춘 경우)
    need_human --> failed: cancel
    queued --> failed: cancel
```

배차는 1초마다 비어 있는 트럭(`idle`, `released`, `parked`)에게 다음 일을 줍니다: 맡은 임무가 있으면 이어서, 기다리는 임무가 있으면 그 임무, 없으면 충전하고 차고로. 자리(적재소, 도크, 충전 자리, 차고 칸)는 한 번에 한 대만 씁니다. 사람이 `go`나 `charge`로 직접 보낸 트럭도 일이 끝나면 배차의 대상이 됩니다.

트럭의 충전 상태:

```mermaid
stateDiagram-v2
    [*] --> idle
    idle --> to_charge: charge
    to_charge --> at_charge: 도착
    idle --> at_charge: charge --here
    at_charge --> charging: 섰음 확인, /charge 요청
    at_charge --> released: 서지 않음 (충전 없이)
    charging --> released: ok, 또는 failed (충전 없이)
    charging --> need_human: need_human, 시간 초과, 전체 정지
    released --> idle: 다른 곳으로 이동 (그때까지 충전 자리를 차지함)
    need_human --> idle: ack, 전체 정지로 멈췄으면 resume
```

팔의 단계(`/state`의 `phase`)를 보고 트럭에 표시합니다: `holding`(충전)이면 충전 중, 그 뒤 `removing`(뽑기)이면 충전 완료, 끝나면 끔. 체결에 실패해 `holding` 없이 뽑으면 아무것도 켜지 않습니다. 표정과 색은 [기술 요구사항](../../docs/trd.md) 3.4절에 있습니다. 실물 트럭에서는 Pinky의 화면 표정과 LED(`pinky_pro`의 `set_emotion`, `set_led` 서비스)로 보이고, 서비스가 없으면(시뮬레이션) 기록만 남깁니다. 실물에서 뜨는지는 아직 확인하지 않았습니다 `[확인 필요]`.

## 파일

| 파일 | 하는 일 | ROS |
|---|---|---|
| `station_step.py` | 자리 작업 순서: 섰는지 확인 → 팔에 요청 → 기다림(시간 제한, 넘으면 `/stop`) → 물러났는지 확인 → 결과 | 없이 돎 |
| `mission.py` | 임무와 임무 목록: 주문 나누기, 배정, 취소, 사람이 확인한 뒤 이어가기 | 없이 돎 |
| `haul.py` | 임무 하나를 트럭 한 대로: 적재소로, 싣기, 도크로, 붙이기, (내리기) | 없이 돎 |
| `dispatch.py` | 배차: 비어 있는 트럭의 다음 일(임무, 충전, 차고 복귀, 대기 자리로 비켜서기) | 없이 돎 |
| `charge.py` | 충전: 충전 자리로 보내기, 자리 작업 순서, 표시, 출발 허용 | 없이 돎 |
| `arm_client.py` | 로봇팔 제어기에 요청하고 상태를 읽음 | 없이 돎 |
| `truck.py` | 트럭에게 시키는 일의 틀, 가짜 트럭, 자리 점유, `base.yaml` 읽기 | 없이 돎 |
| `ros_truck.py` | Nav2 트럭: 자리로 보내기, TF(`world → pinkyN/base_footprint`)와 `odom`으로 섰는지, 표시 | 필요 |
| `route.py`, `route_truck.py` | 임시 주행: 정해진 길 따라가기와 트레일러 후진(`route.py`, ROS 없이 돎), 그것으로 움직이는 트럭 `RouteTruck` | `route_truck.py`만 필요 |
| `record.py` | 단계마다 시각과 결과를 JSON 한 줄씩 (INT-4) | 없이 돎 |
| `node.py`, `command.py` | 노드와 터미널 도구 | 필요 |
| `config/stations.yaml` | 자리별 값: 요청 종류, 포트, 시간 제한, 정차 방향 허용, 팔을 쓰는지(`enabled`), 거쳐 가는 자리(`route`). 좌표는 `loading_sim/config/base.yaml`에서 읽음 | |
| `config/dispatch.yaml` | 주문과 배차의 값: 주문 한 건의 화물 수, 화물 종류와 종류별 칸, 창고 칸, 충전 여부, 대기 자리, 트럭마다의 차고 칸 | |

시험(`test/`)은 가짜 트럭과 가짜 팔로 성공, 실패, 사람 호출과 이어가기, 시간 초과, 순서 위반, 자리가 찼을 때의 대기를 확인합니다. `scripts/check.sh`가 함께 돌립니다.

## 자기 일을 붙이는 방법

임무의 흐름(`haul.py`)과 배차(`dispatch.py`)는 그대로 두고 아래 자리만 채웁니다.

| 맡은 일 | 채울 곳 |
|---|---|
| 상차·하차 정책 (적재소, 하역장 팔) | 로봇팔 제어기(`arm/`)가 `/load`, `/unload`에 답하면 됩니다. 임무 관리자는 주소만 바꿉니다(`load_url`, `unload_url`). 하차를 켜려면 `config/stations.yaml`의 `unload.enabled: true` |
| 도크 후진 접안, 차고 후진 주차 | `ros_truck.py`의 `RosTruck`에 `dock(name, place, cancel)`(도크)와 `park(name, place, cancel)`(차고)를 만듭니다. 지금은 `truck.py`의 기본 동작(Nav2 목표로 그 자리까지 감, `park`는 `dock`과 같음)을 씁니다. 임시 주행(`route_truck.py`)은 참고용입니다. `go`와 같이 `(성공, 이유)`를 돌려주면 임무 흐름은 그대로입니다 |
| 도크에 섰는지의 기준 | `config/stations.yaml`의 `unload.near`(자리에서의 거리)와 `yaw_tolerance` `[가정]`. 정차 구역을 상자로 정하면 `base.yaml`에 `zone`을 두고 `stations.yaml`에 `zone: unload`를 적습니다 |
| 상차 결과 확인과 다시 시도 (INT-6) | `haul.py`의 `_loading`. 지금은 팔이 실패를 알리면 바로 사람을 부릅니다 |
| 실은 화물의 종류와 창고 칸 알리기 | 적재소 제어기가 끝난 작업의 `/state`에 `item`, `to`를 실으면 임무에 채워지고, 하차 요청(`/unload`의 `to`)에 그대로 넘어갑니다 `[제안]` |
| 주문 한 건의 화물 수, 화물 종류, 창고 칸, 차고 칸, 대기 자리 | `config/dispatch.yaml` |

새 자리나 새 종류의 일을 더할 때는 순서를 새로 짜지 않고 `StationStep`을 씁니다.

1. `config/stations.yaml`에 자리를 더합니다(`kind`, `port`, `place`, `zone`이나 `near`, `timeout`, `stop_wait`). 좌표는 `base.yaml`에 있는 이름만 적습니다.
2. `charge.py`나 `haul.py`의 `_station`처럼 `StationStep(place, kind, arm, truck, record, ...)`의 `run(트럭, 요청 본문)`을 부르고, 결과에 따라 출발을 허용하거나 사람을 부릅니다.
3. 가짜 트럭과 가짜 팔(`test/fakes.py`)로 시험을 씁니다.

## 임시 주행 (`drive:=route`)

관제 화면과 배차를 주문부터 차고 복귀까지 돌려 보려고 만든 주행입니다. 주행 담당의 구현이 들어오면 지웁니다. 기본값이 아니고 `./run.sh sim nav:=true mission:=true drive:=route`로 줄 때만 씁니다.

- Nav2의 길 찾기를 쓰지 않습니다. `config/stations.yaml`의 거쳐 가는 자리(`route`)를 이은 길을 따라가고, 위치는 AMCL에서 읽습니다.
- 도크와 차고에는 트레일러의 꺾인 각도를 읽으며 뒤로 들어갑니다. 차고에서는 비스듬하면 앞으로 뺐다가 다시 넣습니다(`park`).
- 창 없는 시뮬레이션에서 주문 한 건(임무 3개, 트럭 2대)이 하역장 접안, 충전, 차고 주차까지 돕니다 `[실측: 개발용 노트북 한 대, 실제 시간의 약 0.4배]`.

알려진 한계:

- 하역장 접안이 약 30° 비스듬하게 끝나고, 나가는 길의 건물 모퉁이 여유가 수십 mm입니다. 시뮬레이션을 실제 시간의 1배로 돌리면(`arms:=false cameras:=false`) 그 모퉁이에 걸립니다(3번 중 3번).
- 걸려서 바퀴가 헛돌아도 알아채지 못합니다.
- 실물에는 트레일러의 꺾인 각도를 재는 장치가 없어 후진을 그대로 쓸 수 없습니다 `[확인 필요]`. 시뮬레이션 모델의 연결부는 ±80°까지 꺾이고, 실물은 그보다 훨씬 작습니다 `[확인 필요]`.
- 두 트럭이 같은 후진 구역을 동시에 쓰는 것을 막지 않습니다.

## 아직 없는 것

- 도크 후진 접안과 차고 후진 주차(위 표). 기본 구성의 시뮬레이션에서는 Nav2가 앞으로 가서 그 자리에 섭니다. 임시 주행에만 후진이 있습니다.
- 상차 결과 확인과 다시 시도(INT-6), 트럭이 멈췄을 때 다른 트럭에 다시 배정(DSP-4).
- 트럭 두 대의 동시 운행(DSP-2·3)은 자리 점유와 대기까지 만들어 시험으로 확인했지만, 시뮬레이션과 실물에서는 한 대로만 확인했습니다 `[확인 필요]`.
- 임무 관리자를 다시 띄우면 임무 목록이 비워집니다(파일에 남는 것은 단계 기록뿐).
