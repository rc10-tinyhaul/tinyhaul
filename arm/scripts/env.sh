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

# 작업 문장: 데이터셋과 추론에서 같아야 합니다.
export OMX_TASK="Pick the cube and place it in the tray"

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

  # 카메라 이름(top, wrist)은 바꾸지 않습니다. MJPG 로 지정하지 않으면 어떤 카메라는 30 fps 가 나오지 않습니다.
  export OMX_CAMERAS="{ top: {type: opencv, index_or_path: '${OMX_CAM_TOP}', width: 640, height: 480, fps: 30, fourcc: MJPG}, wrist: {type: opencv, index_or_path: '${OMX_CAM_WRIST}', width: 640, height: 480, fps: 30, fourcc: MJPG}}"
fi
