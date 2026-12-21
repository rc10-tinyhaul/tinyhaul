# 장비

OMX와 LeRobot에 대해 공식 문서에서 확인한 내용과 3차 프로젝트([omx_loading](https://github.com/rc10-tinyhaul/omx_loading))에서 실물로 확인한 내용입니다. 설치와 실행은 [개발 환경](../../docs/setup.md)의 "로봇팔 환경"에 있습니다.

**표시**

| 표시 | 뜻 |
|---|---|
| `[문서]` | 공식 문서에서 확인했습니다. 우리 장비로는 아직 해 보지 않았습니다 |
| `[추정]` | 문서에 없어 짐작한 내용입니다 |
| `[실물]` | 우리 장비로 확인했습니다 |

실물로 확인할 때마다 표시를 `[실물]`로 바꾸고 다른 점을 적습니다.

## 1. 장비

출처: [OMX 소개](https://ai.robotis.com/omx/introduction_omx.html), [하드웨어 사양](https://ai.robotis.com/omx/hardware_omx.html)

| 항목 | 작업용 팔 (OMX-F) | 조종용 팔 (OMX-L) |
|---|---|---|
| 자유도 | 5축 + 그리퍼 | 5축 + 그리퍼 |
| 도달 거리 | 400 mm | 335 mm |
| 가반 하중 | **최대 100 g**으로 봅니다. 공식 사양은 끝까지 뻗었을 때 100 g, 보통 자세에서 250 g이지만 과정에서 100 g으로 안내받았습니다 | 해당 없음 |
| 무게 | 560 g | 360 g |
| 전원 | 12 V 어댑터 | USB로 공급 (5 V) |
| 모터 | XL430-W250-T 3개, XL330-M288-T 3개 | XL330 계열 |
| PC 연결 | USB-C | USB-C |

- 두 팔을 묶은 세트 이름은 OMX-AI입니다. 우리 장비가 이 세트일 것으로 봅니다 `[추정]`.
- 모터 설정과 보정은 공장에서 되어 나오므로, LeRobot에서 보정 단계 없이 바로 조종할 수 있다고 되어 있습니다 `[문서]`.
- **카메라는 세트에 없고 따로 팝니다** `[문서]`.
- 관절 범위: 1번 −270°~+360°, 2·3번 −120°~+90°, 4번 ±100°, 5번 ±270°, 그리퍼 0~100° `[문서]`.
- 그리퍼가 벌어지는 폭(mm)과 반복 정밀도는 문서에 없고, 아직 재지 않았습니다.

## 2. 주의할 점

출처: [XL330-M288 설명서](https://emanual.robotis.com/docs/en/dxl/x/xl330-m288/), [LeRobot의 OMX 코드](https://github.com/huggingface/lerobot/blob/main/src/lerobot/robots/omx_follower/omx_follower.py)

- 조종이나 추론 명령을 실행하면 팔이 바로 움직입니다. 실행 전에 주변을 비웁니다 `[문서]`.
- 모터는 과부하, 과열(70 °C), 전압 이상이 생기면 스스로 힘을 끕니다. 다시 켜려면 전원을 껐다 켜야 하고, 과열 뒤에는 20분 이상 식히라고 되어 있습니다 `[문서]`.
- 그리퍼는 전류를 제한하는 방식으로 쥡니다 `[문서]`. 화물을 오래 쥐고 있으면 과부하로 꺼질 수 있으니, 시연에서 쥐고 멈춰 있는 시간을 짧게 합니다 `[추정]`.
- 연결을 끊으면 힘이 풀립니다 `[문서]`. 그대로 두면 떠 있던 팔이 떨어지므로, 우리 스크립트는 끝날 때 팔을 쉬는 자세로 내린 뒤 힘을 풉니다(아래 "조종을 시작하기 전"의 주의할 점).
- 전원이 켜진 채로 케이블을 꽂거나 빼지 않습니다 `[문서]`.

## 3. 연결과 쌍

LeRobot은 OMX를 기본으로 지원합니다. 타입 이름은 로봇이 `omx_follower`, 조종 장치가 `omx_leader`입니다 `[문서]`. 버전은 0.7.1이고, 설치는 [개발 환경](../../docs/setup.md)을 따릅니다.

### 포트

두 팔은 각각 제어 보드(ROBOTIS OpenRB-150)로 USB에 연결되고 `/dev/ttyACM0`, `/dev/ttyACM1`로 잡힙니다 `[실물]`. 어느 쪽이 작업용 팔인지는 꽂는 순서에 따라 바뀌므로 아래 스크립트로 찾습니다.

```bash
python scripts/check_arms.py
```

- 팔을 움직이지 않고 모터에 아무것도 쓰지 않습니다. 모터 번호로 작업용 팔(11~16)과 조종용 팔(1~6)을 가리고, 위치·온도·전압·오류를 읽습니다.
- 마지막에 두 팔이 어느 쌍인지 나옵니다(아래 "두 쌍과 여러 PC"). 포트는 보드 일련번호가 들어간 `/dev/serial/by-id/...` 경로로 찾으므로 USB를 다시 꽂아도 바뀌지 않습니다.
- 공식 문서의 udev 규칙 예시는 제조사 번호가 `0403`인데, 우리 보드(OpenRB-150)는 `2f5d`입니다. 예시를 그대로 쓰면 동작하지 않습니다 `[실물]`.
- **포트를 열 권한이 없다고 나오면** 저장소의 `scripts/setup_host.sh`로 권한 규칙을 넣습니다([개발 환경](../../docs/setup.md) 1장). 팔의 제어 보드(제조사 번호 `2f5d`)가 연결될 때마다 권한을 주는 규칙이라, 다시 꽂아도 유지됩니다 `[실물]`. `sudo chmod 666 /dev/ttyACM*`로 준 권한은 USB나 팔의 전원을 다시 꽂을 때마다 풀립니다. 첫 연결 때 이것 때문에 세 번 막혔습니다.

**처음 연결했을 때 읽은 값** (2026-11-30) `[실물]`

| 항목 | 작업용 팔 | 조종용 팔 |
|---|---|---|
| 모터 | 6개 모두 답함 | 6개 모두 답함 |
| 전압 | 어깨·팔꿈치 11.6 V, 손목·그리퍼 6.0 V | 4.5 V (USB) |
| 온도 | 24~33 °C | 22~23 °C |
| 오류 | 없음 | 없음 |
| 모터에 저장된 보정값 | LeRobot이 연결할 때 쓰는 기본값과 같음 | 같음 (그리퍼만 방향 반대, 기준점 100) |

LeRobot은 연결할 때 모터의 보정값이 보정 파일과 다르면(파일이 없으면) 기본값을 모터에 씁니다. 그래서 보정 파일을 PC의 캐시가 아니라 저장소의 `config/calibration/`에 두고, 스크립트가 그 파일을 쓰게 했습니다. 어느 PC에서나 같은 보정이 됩니다.

**쌍 A의 조종용 팔은 손목 돌림(wrist_roll)의 기준값이 1024입니다** (2026-12-19) `[실물]`. 그리퍼가 손목 모터에 한 칸(90°) 돌아간 채 끼워져 있어, 두 팔이 겉으로 같은 자세일 때 손목 값이 1024(90°) 달랐습니다. 그대로 조종하면 조종용은 위아래로, 작업용은 좌우로 닫힙니다. 모터의 Homing_Offset과 `config/calibration/omx_leader_A.json`에 1024를 넣어 메웠습니다. 조립을 바로잡으면 두 곳 모두 0으로 되돌립니다.

### 두 쌍과 여러 PC

OMX는 쌍마다 이름(A, B, …)이 있고, 어느 PC에 어느 쌍을 꽂아도 **설정을 고치지 않고 같은 명령으로 돌아갑니다.**

- **쌍 목록**: `config/sets.yaml`에 쌍마다 작업용·조종용 팔의 보드 일련번호, 카메라 두 대의 이름, 노출 값이 있습니다. 이 값은 PC가 아니라 장비에 딸린 값이라 어느 PC에서나 같습니다.
- **자동 인식**: `scripts/env.sh`가 꽂혀 있는 보드를 보고 어느 쌍인지 알아내, 포트와 카메라 경로를 정합니다(`omx_loading/sets.py`). 등록되지 않은 보드, 두 쌍이 섞인 경우, 카메라가 빠진 경우에는 이유를 알리고 멈춥니다.
- **스티커**: 팔 두 개, 보드, 카메라 두 대, 케이블에 쌍 이름(A, B)을 붙여 둡니다. 쌍을 옮겨 꽂을 때 섞지 않기 위해서입니다.
- **쌍 이름**은 대문자 한 글자입니다.

**데이터는 쌍마다 나눕니다.** 카메라의 기종과 위치, 팔의 미세한 차이 때문에 두 쌍의 데이터를 섞으면 학습이 오히려 나빠질 수 있습니다.

| 이름 | 규칙 | 예 |
|---|---|---|
| 데이터셋 | `record.sh`가 끝에 쌍 이름을 붙임 | `load_20261219` → `load_20261219_A` |
| 학습 | `<정책>_<데이터셋>`이라 쌍 이름이 끝에 남음 | `act_load_20261219_A` |
| 로봇 이름 | 쌍마다 다름. 보정 파일 `config/calibration/<로봇 이름>.json`의 이름 | `omx_follower_A` |

- `replay.sh`, `rollout.sh`는 이름의 쌍과 꽂힌 쌍이 다르면 실행 전에 멈춥니다. 일부러 다른 쌍에서 돌려 볼 때만 `--allow-other-set`을 붙입니다.
- `record.sh`는 다른 쌍의 이름으로 기록하지 않습니다.
- 학습(`train.sh`)은 로봇 없이 돌므로 쌍을 알아내지 않습니다. 쌍 이름을 빼면 `data/`에 있는 폴더로 찾습니다.

**새 쌍 등록** (그 쌍을 처음 꽂은 PC에서 한 번)

```bash
python scripts/register_set.py
```

팔은 움직이지 않습니다. 모터 번호로 두 팔의 보드를 찾고, 카메라마다 사진을 찍어 보여 준 뒤 전체(`top`)와 손목(`wrist`)을 고르게 하고 `config/sets.yaml`에 적습니다. 이어서 `camera_setup.py --check`로 노출을 맞춰 같은 파일에 적고, **커밋해 올리면** 다른 PC들도 그 쌍을 알아봅니다. 처음 조종하면 LeRobot이 기본 보정 파일 두 개를 `config/calibration/`에 만드니 그것도 함께 커밋합니다.

한 쌍의 카메라 두 대가 같은 기종이라 `/dev/v4l/by-id` 이름이 같으면 구분할 수 없습니다. 그때는 한 대를 다른 기종으로 바꿉니다.

**새 PC 준비** (쌍과 상관없이 PC마다 한 번)

| 할 일 | 위치 |
|---|---|
| 컨테이너 준비와 포트 권한 규칙 | [개발 환경](../../docs/setup.md) 1장 |
| `python scripts/check_arms.py`로 두 팔과 쌍 확인 | 이 문서 "포트" |
| `python scripts/camera_setup.py --check`로 30 fps 확인 | 이 문서 "카메라" |

### 조종을 시작하기 전: 두 팔의 자세 맞추기

**조종을 시작하면 작업용 팔이 조종용 팔의 자세로 곧바로 움직입니다.** 두 팔의 자세가 다르면 작업용 팔이 순간적으로 크게 돕니다. 처음 연결했을 때 어깨 회전이 116° 달랐습니다 `[실물]`.

그래서 우리 스크립트는 **작업용 팔이 첫 목표 자세에 다다를 때까지만 속도를 제한합니다**(`omx_loading/soft_start.py`, 관절마다 초당 30° 이하, `OMX_SOFT_START_SPEED`로 바꿈). 다다른 뒤에는 목표를 그대로 따라가므로 평소 조종은 느려지지 않습니다. 조종, 기록, 재생, 추론 모두에 적용됩니다. 두 팔의 자세를 따로 맞출 필요가 없습니다.

LeRobot은 연결할 때마다 모터 설정을 쓰는 동안 전체 모터의 힘을 끕니다 `[코드: LeRobot 0.7.1의 OmxFollower.configure]`. 쉬는 자세에서 시작하면 문제가 없지만, 팔이 떠서 버티는 중에 다음 명령을 이어 띄우면 그 사이에 팔이 처집니다. 이어서 띄울 때는 `OMX_KEEP_CONFIG=1`을 주면 모든 모터에 힘이 들어가 있을 때 설정 쓰기를 건너뜁니다(같은 파일). 실물에서 처지지 않는지는 아직 보지 않았습니다 `[확인 필요]`.

- 시작 전에 자세를 미리 맞추는 방식은 쓰지 않습니다. LeRobot이 카메라를 여는 데 3초쯤 걸려 `[실물]`, 그 사이 조종용 팔이 움직이면 맞춘 것이 소용없었습니다.
- 기록에는 조종용 팔의 목표가 그대로 남습니다. 따라붙는 구간이 시연에 들어가지 않게, **두 팔을 모두 쉬는 자세에 내려놓고 시작합니다.** 그러면 제한할 것이 없습니다.
- 그리퍼는 제한하지 않습니다(전류 제한이 걸려 있어 세게 물지 않습니다).
- LeRobot의 명령(`lerobot-teleoperate` 등)을 직접 부르면 이 제한이 걸리지 않습니다. `scripts/`의 스크립트로 실행합니다.

두 팔의 차이를 눈으로 보려면 아래 명령을 씁니다. 관절마다 차이가 도 단위로 계속 나오고, 모든 관절이 ±5° 안이면 "맞음"이 나옵니다.

```bash
python scripts/check_arms.py --align
```

### 바닥 회전이 범위를 넘으면 (첫 연결 때 과부하의 원인)

관절 값은 한 바퀴를 0~4095로 셉니다. 바닥 회전(`shoulder_pan`)을 손으로 크게 돌리면 기준점을 넘어 −688이나 6147 같은 범위 밖 값이 됩니다 `[실물]`. LeRobot은 이 값을 0이나 4095로 잘라 상대 팔에 보내므로, **작업용 팔이 엉뚱한 방향으로 크게(최대 300°쯤) 돕니다.** 첫 연결 때 큰 모터 세 개(바닥 회전, 어깨, 팔꿈치)가 과부하로 꺼진 것이 이 때문으로 보입니다.

- 과부하가 나면 모터가 스스로 힘을 끄고 오류(값 32)를 남깁니다. **작업용 팔의 12 V 전원을 뽑았다 꽂아야** 풀립니다.
- 범위 밖 값은 그 팔의 전원을 다시 넣으면 0~4095로 돌아옵니다. 조종용 팔은 USB가 전원이라 **조종용 팔의 USB를 뽑았다 꽂습니다**(작업용 팔이나 허브가 아닙니다).
- **두 팔의 바닥 회전 값이 2048 근처일 때가 정면입니다.** 이 자세에서 전원을 넣으면 좌우로 180°씩 여유가 있어 기준점을 넘을 일이 거의 없습니다. 조종용 팔의 USB는 이 자세에서 꽂습니다.
- `scripts/check_arms.py`가 범위 밖 값과 오류를 경고합니다. 조종 전에 한 번 돌립니다.
- 정렬 화면(`--align`)을 켜 둔 채로는 조종이 포트를 열지 못합니다(`Device or resource busy`). Ctrl+C로 끄고 조종을 시작합니다.
- 조종·기록·재생·추론이 끝나면 작업용 팔이 쉬는 자세(`config/rest_pose.yaml`)로 천천히 내려간 뒤 힘이 풀립니다 `[실물]`(`scripts/park.py`, 가장 많이 도는 관절이 초당 30° 이하). 끝난 자세에서 쉬는 자세까지 관절을 곧장 움직이므로, 그 사이에 물건이 있으면 닿을 수 있습니다. 시연은 쉬는 자세 가까이에서 끝냅니다.
- 쉬는 자세는 팔을 손으로 내려놓고 `python scripts/park.py --save`로 저장합니다. 배치를 바꾸면 다시 저장합니다. 이 파일이 없으면 끝날 때 힘이 바로 풀려 팔이 떨어지므로 손으로 받친 채로 끕니다.
- 내려가는 중에 Ctrl+C를 누르면 그 자리에서 멈추고 힘을 유지합니다. `python scripts/park.py`로 다시 내리거나, 팔을 받치고 전원을 끕니다.

### 카메라

```bash
lerobot-find-cameras opencv
ls -l /dev/v4l/by-id/
```

- `/dev/video0` 같은 번호는 다시 꽂으면 바뀝니다. 그래서 `config/sets.yaml`에는 `/dev/v4l/by-id`의 이름으로 적습니다.
- 카메라 하나가 두 개의 장치(`video-index0`, `video-index1`)로 잡힙니다. 영상은 `index0`입니다.
- 형식을 MJPG로 지정해야 640 × 480에서 30 fps가 나옵니다. 지정하지 않으면 한 카메라가 22 fps였습니다 `[실물]`.

**노출을 고정합니다.** 손목 카메라는 자동 노출로 두면 어두운 곳에서 노출 시간을 늘리느라 15 fps로 떨어졌습니다. 노출을 고정하면 30 fps가 나옵니다 `[실물]`. 모방학습은 기록할 때와 추론할 때 화면이 같아야 하므로 고정하는 편이 낫습니다.

```bash
source scripts/env.sh
python scripts/camera_setup.py --check    # 노출을 적용하고 카메라마다 fps 와 밝기를 잼
```

- 값은 `config/sets.yaml`의 쌍마다 `exposure`입니다. 숫자가 클수록 밝고, `auto`는 자동 노출입니다. 밝기가 60~160 사이이고 30 fps가 나오는 값을 고르고, 고친 값은 커밋합니다.
- `teleop.sh`, `record.sh`, `rollout.sh`는 시작할 때 이 설정을 자동으로 적용합니다.
- 장소나 조명이 바뀌면 다시 맞춥니다. **수집을 시작한 뒤에는 값을 바꾸지 않습니다.**

처음 연결했을 때 쓴 카메라 `[실물]`

| 이름 | 장치 | 노출 | 결과 |
|---|---|---|---|
| `top` (전체) | Jieli USB 카메라 | 자동 | 29.7 fps. 그 뒤 기록 시험 중에 크기가 맞지 않는 깨진 프레임이 섞였고, 얼마 뒤에는 영상을 아예 보내지 않아 USB를 다시 꽂아야 했습니다. 계속되면 바꿉니다 |
| `wrist` (손목) | Innomaker U20CAM-720P | 300 | 30.2 fps |
| 두 대 동시에 (LeRobot) | | | 30.3 fps |

## 4. 명령

아래 명령은 [scripts/](../scripts/)에 들어 있습니다. 포트, 카메라, 로봇 이름은 `scripts/env.sh`가 꽂힌 쌍을 보고 정하므로, 아래의 포트와 이름(`omx_follower_arm` 등)은 LeRobot 문서의 예시입니다. 실제로는 스크립트를 씁니다.

공식 문서에 OMX로 적힌 예시는 텔레오퍼레이션뿐입니다. 기록, 재생, 학습, 추론은 다른 로봇(SO-101)의 예시에서 타입 이름만 바꾼 것이라 `[추정]`입니다. 옵션 이름은 설치한 0.7.1의 `--help`와 대조해 모두 있는 것을 확인했지만, 기록부터 추론까지를 실물로 돌려 본 결과는 여기에 적지 않았습니다.

### 텔레오퍼레이션 `[문서]`

```bash
lerobot-teleoperate \
  --robot.type=omx_follower \
  --robot.port=/dev/omx_follower \
  --robot.id=omx_follower_arm \
  --robot.cameras="{front: {type: opencv, index_or_path: '/dev/video0', width: 640, height: 480, fps: 30}}" \
  --teleop.type=omx_leader \
  --teleop.port=/dev/omx_leader \
  --teleop.id=omx_leader_arm \
  --display_data=true
```

### 기록 `[추정]`

출처: [LeRobot 모방학습 안내](https://huggingface.co/docs/lerobot/en/il_robots)

```bash
lerobot-record \
  --robot.type=omx_follower \
  --robot.port=/dev/omx_follower \
  --robot.id=omx_follower_arm \
  --robot.cameras="{ wrist: {type: opencv, index_or_path: 0, width: 640, height: 480, fps: 30}, top: {type: opencv, index_or_path: 1, width: 640, height: 480, fps: 30}}" \
  --teleop.type=omx_leader \
  --teleop.port=/dev/omx_leader \
  --teleop.id=omx_leader_arm \
  --display_data=true \
  --dataset.repo_id=local/load_20261219 \
  --dataset.num_episodes=30 \
  --dataset.single_task="Pick the cube and place it in the tray"
```

- 기록 중 키: `→` 다음 시연, `←` 방금 것 다시, `ESC` 끝 `[문서]`.
- 기본값은 시연 60초, 되돌리기 60초입니다 `[문서]`. 우리 과제는 짧으므로 `--dataset.episode_time_s`와 `--dataset.reset_time_s`로 줄입니다. `scripts/record.sh`는 30초와 15초로 둡니다(`scripts/env.sh`에서 바꿉니다).
- 데이터셋 이름 뒤에 날짜와 시각이 자동으로 붙습니다. 붙이지 않으려면 `--dataset.no_stamp=true`를 줍니다 `[문서]`.
- **기록한 데이터를 Hugging Face에 올리는 것이 기본값입니다**(`--dataset.push_to_hub`의 기본이 `True`). `scripts/record.sh`는 이것을 끄고 `--dataset.root`로 PC에만 저장합니다.

### 재생 `[추정]`

```bash
lerobot-replay \
  --robot.type=omx_follower \
  --robot.port=/dev/omx_follower \
  --robot.id=omx_follower_arm \
  --dataset.repo_id=local/load_20261219 \
  --dataset.episode=0
```

기록이 제대로 됐는지 확인하는 데 씁니다.

### 학습 `[문서]`

```bash
lerobot-train \
  --dataset.repo_id=local/load_20261219 \
  --policy.type=act \
  --output_dir=outputs/train/act_load_20261219 \
  --job_name=act_load_20261219 \
  --policy.device=cuda
```

- Diffusion Policy는 `--policy.type=diffusion`입니다 `[문서]`.
- `--steps`를 주지 않으면 100,000 스텝입니다. 보통 5~10 에폭이면 된다고 되어 있습니다. 스텝 수는 `에폭 × (전체 프레임 ÷ 배치)`로 계산합니다 `[문서]`.
- 스텝을 줄였으면 `--save_freq`도 맞춰 줄입니다 `[문서]`.

### 추론 `[추정]`

지금 문서는 추론에 `lerobot-rollout`을 씁니다 `[문서]`.

```bash
lerobot-rollout \
  --strategy.type=base \
  --policy.path=outputs/train/act_load_20261219/checkpoints/last/pretrained_model \
  --robot.type=omx_follower \
  --robot.port=/dev/omx_follower \
  --robot.id=omx_follower_arm \
  --robot.cameras="{ wrist: {type: opencv, index_or_path: 0, width: 640, height: 480, fps: 30}, top: {type: opencv, index_or_path: 1, width: 640, height: 480, fps: 30}}" \
  --task="Pick the cube and place it in the tray" \
  --duration=30
```

**추론할 때는 기록할 때와 같은 `robot.id`, 카메라 이름, 해상도, 작업 문장을 써야 합니다** `[문서]`. 그래서 이 값들은 `scripts/env.sh` 한 곳에만 둡니다.

## 5. 학습에 드는 자원

출처: [LeRobot 하드웨어 안내](https://huggingface.co/docs/lerobot/en/hardware_guide)

| 정책 | 필요한 GPU 메모리 (배치 8) | RTX 4090에서 시연 50개 |
|---|---|---|
| ACT | 2~6 GB | 30~60분 |
| Diffusion Policy | 8~14 GB | 2~4시간 |

- CPU만으로는 학습하지 말라고 되어 있습니다 `[문서]`.

`scripts/train_trial.sh`로 잽니다. 공개 데이터(시연 50개, 약 12,000프레임, 카메라 2대)로 짧게 돌린 값입니다.

| PC | GPU | ACT (배치 8) | Diffusion Policy |
|---|---|---|---|
| 수집용 | RTX 4050, 6 GB | 1.9 스텝/초, 메모리 4.5 GB `[실물]` | 원래 크기(640 × 480): 배치 8과 4는 메모리 부족, 배치 2는 1.46 스텝/초. 절반 크기(320 × 240): 배치 8에서 1.85 스텝/초, 메모리 5.8 GB `[실물]` |
| 학습용 | RTX 5070, 12 GB (CPU Ultra 9 275HX, RAM 15 GB) | 아직 재지 않음 | 아직 재지 않음. 공식 기준 8~14 GB라 원래 크기로 될 것으로 봄 `[추정]` |

- 수집용 PC에서 ACT를 5 에폭 돌리는 데 걸리는 시간: 시연 100개(약 60,000프레임)면 37,500스텝, 약 5.5시간입니다. 50개는 그 절반, 25개는 4분의 1입니다.
- **수집용 PC는 Diffusion Policy를 원래 설정으로 학습할 수 없습니다.** 배치 2는 돌지만 시연 80개를 5 에폭 돌리는 데 약 23시간이 걸립니다. 영상을 절반 크기로 줄이면(`--policy.resize_shape="[240, 320]"`) 배치 8로 돌고 ACT와 같은 속도가 나옵니다. 다만 메모리가 한계에 가깝고(80스텝만 돌려 봤습니다), ACT와 영상 크기가 달라집니다.
- **학습용 PC는 RTX 5070(12 GB)입니다.** 아직 재지 않았고, `scripts/train_trial.sh`로 잽니다. 수집용 PC에서 Diffusion Policy 배치 2가 5.7 GB를 썼으므로, 12 GB면 원래 크기에 배치 8이 들어갈 것으로 봅니다 `[추정]`. RTX 5070은 최신 세대라 설치한 PyTorch가 지원하는지도 이때 확인합니다 `[확인 필요]`. RAM이 15 GB라 학습 중에는 다른 프로그램을 줄입니다.
- 시스템에 `ffmpeg`가 없어도 학습에서 영상을 읽는 데 문제가 없었습니다 `[실물]`.

## 6. 카메라 배치

- LeRobot 문서는 손목 카메라와 위에서 보는 카메라 2대, 각각 640 × 480, 30 fps를 예시로 듭니다 `[문서]`.
- 카메라는 고정하고, 물체가 화면에 보여야 하며, "카메라 화면만 보고 사람이 그 작업을 할 수 있어야 한다"고 안내합니다 `[문서]`.
- 시연은 50개 이상, 위치마다 10개씩 모으라고 권합니다 `[문서]`.
- 전체를 보는 카메라에는 화물을 집는 곳, 놓는 곳, 팔이 모두 들어와야 합니다. 손목 카메라는 집는 순간을 봅니다 `[추정]`.

## 7. 찾지 못한 것

그리퍼가 벌어지는 폭, 반복 정밀도, 전원 어댑터의 정격, LeRobot의 최소 버전, OMX 전용 기록·학습 명령 예시, 권장 카메라 모델은 공식 문서에서 찾지 못했습니다.
