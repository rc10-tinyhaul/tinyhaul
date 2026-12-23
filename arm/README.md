# arm

로봇팔(OMX) 쪽 코드입니다. 조종, 시연 기록, 학습, 추론 스크립트와 로봇팔 제어기가 있습니다. ROS를 쓰지 않고 LeRobot 환경에서 돕니다.

3차 프로젝트 [omx_loading](https://github.com/rc10-tinyhaul/omx_loading)에서 가져왔습니다. 장비 사양, 첫 연결 때 읽은 값, 과부하 복구, 쌍 등록처럼 장비에 대한 내용은 [docs/hardware.md](docs/hardware.md)에 있습니다.

## 실행

환경 준비는 [개발 환경](../docs/setup.md)의 "로봇팔 환경"을 봅니다.

```bash
./run.sh arm                  # 저장소 폴더에서. 컨테이너의 /tinyhaul/arm 으로 들어감
python -m pytest -q           # 이 폴더의 프로그램 시험 (로봇 없이 돎)
omx-station --place charge    # 로봇팔 제어기 (가짜 실행기). 자리: load 8091, unload 8092, charge 8093
```

| 명령 | 하는 일 | 로봇 |
|---|---|---|
| `python scripts/check_arms.py` | 두 팔의 모터를 읽고 어느 쌍인지 알려 줌. 팔을 움직이지 않음 | 필요 |
| `python scripts/check_arms.py --align` | 두 팔의 자세 차이를 보여 줌 | 필요 |
| `python scripts/register_set.py` | 처음 꽂은 쌍을 `config/sets.yaml`에 등록 | 필요 |
| `python scripts/camera_setup.py --check` | 노출을 적용하고 카메라마다 fps와 밝기를 잼 | 카메라 |
| `scripts/teleop.sh` | 조종. 시작할 때 작업용 팔이 조종용 팔의 자세까지 천천히 따라붙음. **팔이 바로 움직입니다** | 필요 |
| `scripts/record.sh <이름> <시연 수>` | 시연 기록. 같은 이름이 있으면 이어서 기록할지 물음. **팔이 움직입니다** | 필요 |
| `scripts/replay.sh`, `scripts/rollout.sh` | 재생, 추론. **팔이 움직입니다** | 필요 |
| `python scripts/park.py` | 작업용 팔을 쉬는 자세로 천천히 내린 뒤 힘을 풂. 위 네 명령이 끝날 때 자동으로 실행됨. **팔이 움직입니다** | 필요 |
| `python scripts/park.py --save` | 손으로 내려놓은 지금 자세를 쉬는 자세(`config/rest_pose.yaml`)로 저장. 팔을 움직이지 않음 | 필요 |
| `python scripts/gripper.py` | 작업용 팔의 그리퍼 위치(원값)를 읽음. 팔을 움직이지 않음 | 필요 |
| `omx-station --place <자리> --executor policy` | 로봇팔 제어기가 `config/policies.yaml`의 정책을 돌림(정책 실행기). `--dry-run`을 붙이면 팔 없이 순서만 봄. **`--dry-run` 없이는 팔이 움직입니다**. 충전의 쓰는 법은 [docs/charger.md](docs/charger.md)의 "제어기로 돌리기" | 필요 |
| `scripts/train.sh <act\|diffusion> <데이터셋>` | 학습. `--steps`를 주지 않으면 데이터셋 크기에 맞춰 5 에폭으로 정함 | |
| `scripts/merge.sh <새 이름> <데이터셋> <데이터셋>…` | 같은 쌍의 데이터셋을 하나로 합침(더 모은 시연으로 다시 학습할 때). 원래 것은 그대로 둠 | |
| `scripts/train_trial.sh` | 공개 데이터로 학습 속도와 GPU 메모리를 잼 | |

**팔을 움직이는 명령은 사람이 확인한 뒤 실행합니다.** 실행 전에 주변을 비우고, 두 팔을 쉬는 자세에 내려놓은 채 시작합니다. 팔을 움직이는 명령은 시작할 때 작업용 팔이 첫 목표 자세까지 천천히 따라붙고, 끝날 때 쉬는 자세로 천천히 내려갑니다([docs/hardware.md](docs/hardware.md)). `OMX_PARK=0`을 주면 끝날 때 내리지 않고 힘만 유지합니다(정책 실행기가 씀). 이때는 팔을 받칠 준비를 합니다.

## 쌍

OMX 한 쌍은 작업용 팔, 조종용 팔, 카메라 두 대입니다. 어느 PC에 어느 쌍을 꽂아도 설정을 고치지 않고 같은 명령으로 돕니다.

- `config/sets.yaml`에 쌍마다 보드 일련번호, 카메라 이름, 노출 값이 있습니다. 장비에 딸린 값이라 어느 PC에서나 같습니다.
- `scripts/env.sh`가 꽂혀 있는 보드를 보고 어느 쌍인지 알아냅니다(`omx_loading/sets.py`).
- 데이터와 정책은 쌍마다 나눕니다. `record.sh`가 데이터셋 이름 끝에 쌍 이름을 붙입니다(`load_20261219` → `load_20261219_A`). 다른 쌍의 데이터를 섞지 않습니다.
- 데이터셋 이름은 작업 종류로 시작합니다: `charge_`, `load_`, `unload_`, `sort_`. `record.sh`와 `rollout.sh`가 이 첫 단어로 작업 문장(LeRobot의 task)을 고릅니다(`scripts/env.sh`의 `omx_task_for`). 다른 이름이면 싣기 문장을 쓰고 알려 줍니다.
- 데이터셋 이름은 `<작업>[_<구성>]_<연월일>`로 씁니다: `charge_20261219`, 구성이 다르면 `charge_fixed_20261219`. 시각은 넣지 않습니다. 데이터셋 하나는 같은 날 같은 배치에서 모은 시연 묶음이라, 수집이 끊기면 같은 이름으로 `record.sh`를 다시 실행합니다. 이미 있는 이름이면 이어서 기록할지, 덮어쓸지, 그만둘지 묻습니다. 시연 수는 이번에 더 기록할 개수이고, 덮어써도 옛 것은 `<이름>.old-<시각>`으로 남습니다. 시연을 저장하기 전에 끝나 빈 폴더만 남은 것은 묻지 않고 지웁니다. 같은 날 배치를 바꿔 새로 모을 때만 끝에 글자를 붙입니다(`charge_20261219b`).

## 데이터와 가중치

- 데이터셋은 `arm/data/`, 가중치는 `arm/outputs/`에 생깁니다. 저장소에 넣지 않습니다(`.gitignore`).
- 다른 곳에 두려면 `OMX_DATA_ROOT`, `OMX_OUTPUT_ROOT`를 정합니다. 컨테이너에서는 저장소 폴더 안의 경로여야 호스트에 남습니다.
- 외부 서비스에 올리는 옵션(`push_to_hub`)은 꺼 두었습니다. 켜려면 사람의 확인이 필요합니다.

## 구조

| 위치 | 내용 |
|---|---|
| `omx_loading/station.py` | 로봇팔 제어기(`omx-station`). 로봇팔 API([기술 요구사항](../docs/trd.md) 3.2절)를 구현. 세 자리가 `--place`만 바꿔 같이 씀 |
| `omx_loading/policy_executor.py`, `config/policies.yaml` | 정책 실행기와 작업마다 돌릴 정책. `scripts/rollout.sh`를 따로 띄워 정책을 돌리고, 충전은 꽂기·체결 확인·충전·뽑기를 차례로 함. 하차는 요청의 `to`(창고 칸)로 정책을 고르고, 그 칸의 정책이 없으면 요청을 거절함(HTTP 400). 정책 자리에 `replay`를 적으면 기록한 시연을 그대로 재생함(정해진 동작 재생과의 비교). 자리 담당자는 `policies.yaml`에 자기 작업을 더함 |
| `omx_loading/evaluation.py` | 평가 기록(`omx-eval`) |
| `omx_loading/sets.py`, `config/sets.yaml` | 쌍 인식과 이름 규칙 |
| `scripts/` | 조종, 기록, 재생, 학습, 추론 |
| `docs/hardware.md` | 장비 사양, 주의할 점, 연결과 쌍, 카메라, 학습에 드는 자원 |
| `docs/charger.md` | 충전기·충전구·거치대 만드는 법과 실물 시험 기록 |
| `tests/` | 시험. LeRobot 없이 돕니다 |
