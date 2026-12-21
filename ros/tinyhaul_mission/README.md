# tinyhaul_mission

임무 관리자입니다. 트럭과 로봇팔 제어기 사이의 순서를 지키게 하는 창 없는 ROS 2 노드입니다([기술 요구사항](../../docs/trd.md) 3.3·3.4절).

지금은 **충전(CHG) 한 가지만** 들어 있습니다. 주문, 배차, 임무 진행(INT-1, DSP-1, ORD-1)은 아직 없고, 상차·하차는 아래 "자기 단계를 붙이는 방법"으로 붙입니다.

## 실행

`ros` 컨테이너(`./run.sh`)에서 실행합니다. 처음이거나 파일을 더했으면 먼저 빌드합니다([개발 환경](../../docs/setup.md) 4장).

```bash
ros2 run tinyhaul_mission mission                    # 가짜 트럭, 충전소 제어기 http://localhost:8093
ros2 run tinyhaul_mission mission_cmd watch          # 다른 터미널: 상태가 바뀔 때마다 한 줄
```

| 매개변수 (`--ros-args -p 이름:=값`) | 기본 | 뜻 |
|---|---|---|
| `truck` | `fake` | `fake`: 사람이 `stopped`로 "섰음"을 알림. `nav`: Nav2로 보내고, 위치와 속도로 섰는지 확인(시뮬레이션의 `nav:=true`) |
| `trucks` | `[pinky1, pinky2]` | 트럭 이름 |
| `charge_url` | `http://localhost:8093` | 충전소 제어기 주소. `arm` 컨테이너에 띄웠으면 `http://arm:8093` |
| `record` | 비어 있음 | 단계 기록 파일. 비우면 남기지 않음. 호스트에 남기려면 저장소 안 경로(`/ws/src/tinyhaul/logs/mission.jsonl`, git에 들어가지 않음) |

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
./run.sh sim nav:=true mission:=true              # 터미널 1 (창이 뜹니다): 시뮬레이션, Nav2, 임무 관리자, 가짜 충전소 제어기

./run.sh                                          # 터미널 2
ros2 run tinyhaul_mission mission_cmd watch                      # 상태가 바뀔 때마다 한 줄

./run.sh                                          # 터미널 3
ros2 run tinyhaul_mission mission_cmd charge pinky2 --wait       # 트럭이 준비되면 차고에서 충전 자리로 보내 충전
```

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
| `charge <트럭>` | 충전 자리로 보내고 충전. `--here`면 이미 충전 자리에 있는 것으로 함. `--wait`면 트럭이 준비될 때까지 기다렸다 보냄(`go`도 같음) |
| `stopped <트럭>` | 가짜 트럭이 충전 자리에 섰다고 알림 |
| `go <트럭> <자리>` | `base.yaml`의 `places`로 보냄 |
| `stop` | 전체 정지: 하던 일을 멈추고 모든 로봇팔 제어기에 `/stop` |
| `ack <트럭>` | 사람이 확인함. `need_human`과 전체 정지를 풂 |
| `state`, `watch` | 상태 출력 |

`mission_cmd`는 `/mission/command`(std_msgs/String, JSON)에 명령을 싣고, 노드는 `/mission/state`에 트럭별 상태를 싣습니다. 형식은 기술 요구사항 3.4절에 있습니다. 조종판에 충전 패널을 만들 때도 이 두 토픽을 씁니다.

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
    need_human --> idle: ack
```

팔의 단계(`/state`의 `phase`)를 보고 트럭에 표시합니다: `holding`(충전)이면 충전 중, 그 뒤 `removing`(뽑기)이면 충전 완료, 끝나면 끔. 체결에 실패해 `holding` 없이 뽑으면 아무것도 켜지 않습니다. 표정과 색은 [기술 요구사항](../../docs/trd.md) 3.4절에 있습니다. 실물 트럭에서는 Pinky의 화면 표정과 LED(`pinky_pro`의 `set_emotion`, `set_led` 서비스)로 보이고, 서비스가 없으면(시뮬레이션) 기록만 남깁니다. 실물에서 뜨는지는 아직 확인하지 않았습니다 `[확인 필요]`.

## 파일

| 파일 | 하는 일 | ROS |
|---|---|---|
| `station_step.py` | 자리 작업 순서: 섰는지 확인 → 팔에 요청 → 기다림(시간 제한, 넘으면 `/stop`) → 물러났는지 확인 → 결과 | 없이 돎 |
| `charge.py` | 충전: 충전 자리로 보내기, 자리 작업 순서, 표시, 출발 허용 | 없이 돎 |
| `arm_client.py` | 로봇팔 제어기에 요청하고 상태를 읽음 | 없이 돎 |
| `truck.py` | 트럭에게 시키는 일의 틀, 가짜 트럭, `base.yaml` 읽기 | 없이 돎 |
| `ros_truck.py` | Nav2 트럭: 자리로 보내기, TF(`world → pinkyN/base_footprint`)와 `odom`으로 섰는지, 표시 | 필요 |
| `record.py` | 단계마다 시각과 결과를 JSON 한 줄씩 (INT-4) | 없이 돎 |
| `node.py`, `command.py` | 노드와 터미널 도구 | 필요 |
| `config/stations.yaml` | 자리별 값: 요청 종류, 포트, 시간 제한, 정차 방향 허용. 좌표는 `loading_sim/config/base.yaml`에서 읽음 | |

시험(`test/`)은 가짜 트럭과 가짜 팔로 성공, 실패, 사람 호출, 시간 초과, 순서 위반을 확인합니다. `scripts/check.sh`가 함께 돌립니다.

## 자기 단계를 붙이는 방법

상차(적재소)나 하차(하역장)도 같은 순서입니다. 순서를 새로 짜지 않고 `StationStep`을 씁니다.

1. `config/stations.yaml`에 자리를 더합니다(`kind`, `port`, `place`, `zone`, `timeout`, `stop_wait`). 좌표는 `base.yaml`에 있는 이름만 적습니다.
2. `charge.py`처럼 그 자리의 일을 만듭니다. 트럭을 보내고, `StationStep(place, kind, arm, truck, record, ...)`의 `run(트럭, 요청 본문)`을 부르고, 결과에 따라 출발을 허용하거나 사람을 부릅니다. 다시 시도(INT-6)도 여기서 정합니다.
3. `node.py`에 명령을 하나 더합니다.
4. 가짜 트럭과 가짜 팔(`test/fakes.py`)로 시험을 씁니다.

하역장 도크처럼 정차 구역이 `zone`이 아닌 자리는 `ros_truck.py`의 `stopped`를 그 자리에 맞게 넓혀야 합니다.

## 아직 없는 것

- 주문, 임무 목록, 배차, 한 바퀴 자동 진행(INT-1, DSP-1, ORD-1). 맡을 사람을 정해야 합니다.
- 충전하러 갈지 정하는 일(기다리는 임무가 없을 때만 충전)과 충전 뒤 차고 복귀. 임무 진행과 함께 만듭니다.
- 조종판의 충전 패널. 그때까지 `mission_cmd`를 씁니다.
