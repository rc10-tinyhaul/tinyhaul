# 모든 명령이 함께 쓰는 값입니다. 기록할 때와 추론할 때 이 값이 같아야 합니다.
# 사용: source scripts/env.sh
#
# 팔의 포트, 카메라 경로, 노출은 여기에 적지 않습니다. 꽂혀 있는 보드를 보고 어느 쌍인지 알아내
# config/sets.yaml 에서 가져옵니다(omx_loading/sets.py). 그래서 어느 PC 에 어느 쌍을 꽂아도 같은 명령으로 됩니다.
# 로봇 없이 쓰는 명령(학습)은 OMX_NO_ROBOT=1 을 주고 불러 쌍을 찾지 않습니다.

OMX_REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export OMX_REPO

# 시연 하나의 최대 길이와 자리 되돌리는 시간 [초]. → 키로 일찍 넘길 수 있습니다.
export OMX_EPISODE_S="${OMX_EPISODE_S:-30}"
export OMX_RESET_S="${OMX_RESET_S:-15}"

# 작업 문장: 데이터셋과 추론에서 같아야 합니다. record.sh 와 rollout.sh 가 이름의 첫 단어로 고릅니다
# (load_20261219_A → 싣기, act_charge_20261219_A → 충전). 정책 이름(act_, diffusion_)은 건너뜁니다.
# 싣기 문장은 OMX 과정에서 모은 데이터와 같게 둡니다. 나머지는 [제안]입니다. 직접 정하려면 OMX_TASK 를 줍니다.
# 충전은 꽂기(charge_plug_)와 뽑기(charge_unplug_)를 따로 모으고 정책도 따로 학습합니다. charge_ 만 쓴 이름은
# 집기부터 놓기까지 한 번에 모은 데이터입니다(2026-12-19 까지).
omx_task_for() {
  local name="${1#act_}"
  name="${name#diffusion_}"
  case "$name" in
    charge_plug*)   echo "Pick up the charger and plug it into the truck" ;;
    charge_unplug*) echo "Unplug the charger from the truck and put it back on the stand" ;;
    charge*) echo "Plug the charger into the truck and put it back" ;;
    unload*) echo "Pick the cube from the truck and place it in the bin" ;;
    sort*)   echo "Sort the cubes into the bins by colour" ;;
    load*)   echo "Pick the cube and place it in the tray" ;;
    *)       echo "작업 문장을 이름($1)에서 알 수 없어 싣기 문장을 씁니다. 이름을 charge_, load_, unload_, sort_ 로 시작하거나 OMX_TASK 를 주세요." >&2
             echo "Pick the cube and place it in the tray" ;;
  esac
}

# 데이터셋과 가중치를 두는 곳 (저장소 밖이어도 됩니다)
export OMX_DATA_ROOT="${OMX_DATA_ROOT:-$OMX_REPO/data}"
export OMX_OUTPUT_ROOT="${OMX_OUTPUT_ROOT:-$OMX_REPO/outputs}"

# 쌍 이름 규칙(omx_loading/sets.py)을 부르는 함수
omx_sets() { PYTHONPATH="$OMX_REPO${PYTHONPATH:+:$PYTHONPATH}" python3 -m omx_loading.sets "$@"; }

# 꽂혀 있는 쌍 찾기
if [ "${OMX_NO_ROBOT:-0}" != 1 ]; then
  if ! _omx_env="$(omx_sets env)"; then
    unset _omx_env
    return 1 2>/dev/null || exit 1
  fi
  eval "$_omx_env"
  unset _omx_env

  # LeRobot 은 이 이름으로 보정 파일을 저장합니다. 쌍마다 나눠 두 쌍의 보정이 섞이지 않게 합니다.
  export OMX_FOLLOWER_ID="omx_follower_${OMX_SET}"
  export OMX_LEADER_ID="omx_leader_${OMX_SET}"
  # 보정 파일은 PC 의 캐시가 아니라 저장소(config/calibration)에서 읽습니다. 조립 차이를 메운 값(Homing_Offset)이
  # 모터에 들어 있어도, 파일이 없는 PC 에서는 LeRobot 이 기본값으로 덮어써 버리기 때문입니다.
  export OMX_CALIBRATION_DIR="$OMX_REPO/config/calibration"

  # 끝날 때 팔이 떨어지지 않게 합니다. 팔을 움직이는 스크립트가 LeRobot 을 부르기 전에 omx_park_on_exit 을 부르면,
  # 끝나도 힘을 풀지 않게 하는 옵션(OMX_KEEP_TORQUE)이 정해지고, 스크립트가 끝날 때 park.py 가 팔을 쉬는 자세로
  # 천천히 내린 뒤 힘을 풉니다. 쉬는 자세(config/rest_pose.yaml)가 없으면 예전처럼 끝날 때 바로 힘이 풀립니다.
  # LeRobot 의 명령은 omx_lerobot 으로 부릅니다. 시작할 때 작업용 팔이 첫 목표 자세까지 천천히 따라붙게 합니다
  # (omx_loading/soft_start.py). 속도는 OMX_SOFT_START_SPEED [도/초], 기본 30.
  # OMX_PARK=0 이면 끝나도 힘만 유지하고 내리지 않습니다. 팔이 충전기를 쥔 채 버텨야 하는 정책 실행기
  # (omx_loading/policy_executor.py)가 꽂기 정책 뒤와 멈출 때 씁니다. 사람이 직접 줄 때는 팔을 받칠 준비를 합니다.
  omx_lerobot() { PYTHONPATH="$OMX_REPO${PYTHONPATH:+:$PYTHONPATH}" python3 -m omx_loading.soft_start "$@"; }
  OMX_KEEP_TORQUE=()
  omx_park_on_exit() {
    if [ "${OMX_PARK:-1}" = 0 ]; then
      OMX_KEEP_TORQUE=(--robot.disable_torque_on_disconnect=false)
      return 0
    fi
    [ -f "$OMX_REPO/config/rest_pose.yaml" ] || return 0
    OMX_KEEP_TORQUE=(--robot.disable_torque_on_disconnect=false)
    trap 'python3 "$OMX_REPO/scripts/park.py" || true' EXIT
  }

  # 카메라 이름(top, wrist)은 바꾸지 않습니다. MJPG 로 지정하지 않으면 어떤 카메라는 30 fps 가 나오지 않습니다.
  export OMX_CAMERAS="{ top: {type: opencv, index_or_path: '${OMX_CAM_TOP}', width: 640, height: 480, fps: 30, fourcc: MJPG}, wrist: {type: opencv, index_or_path: '${OMX_CAM_WRIST}', width: 640, height: 480, fps: 30, fourcc: MJPG}}"
fi
