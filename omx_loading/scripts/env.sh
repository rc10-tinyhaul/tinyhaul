# 모든 명령이 함께 쓰는 값입니다. 기록할 때와 추론할 때 이 값이 같아야 합니다.
# 사용: source scripts/env.sh

OMX_REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export OMX_REPO

# 포트: 팔마다 제어 보드(OpenRB-150)의 일련번호로 고정합니다. USB 를 다시 꽂아도 바뀌지 않습니다.
# 다른 세트를 쓰면 scripts/check_arms.py 를 실행해 나오는 값으로 바꿉니다.
export OMX_FOLLOWER_PORT="${OMX_FOLLOWER_PORT:-/dev/serial/by-id/usb-ROBOTIS_OpenRB-150_82ACFCAC50323952582E3120FF071703-if00}"
export OMX_LEADER_PORT="${OMX_LEADER_PORT:-/dev/serial/by-id/usb-ROBOTIS_OpenRB-150_018AE73550323952582E3120FF052F23-if00}"
export OMX_FOLLOWER_ID="omx_follower_arm"
export OMX_LEADER_ID="omx_leader_arm"

# 카메라: /dev/videoN 의 번호는 다시 꽂으면 바뀌므로 /dev/v4l/by-id 의 경로로 고정합니다.
# 이름(top, wrist)은 바꾸지 않습니다. MJPG 로 지정하지 않으면 어떤 카메라는 30 fps 가 나오지 않습니다.
export OMX_CAM_TOP="${OMX_CAM_TOP:-/dev/v4l/by-id/usb-Jieli_Technology_USB_Composite_Device-video-index0}"
export OMX_CAM_WRIST="${OMX_CAM_WRIST:-/dev/v4l/by-id/usb-Innomaker_Innomaker-U20CAM-720P_SN0001-video-index0}"
export OMX_CAMERAS="{ top: {type: opencv, index_or_path: '${OMX_CAM_TOP}', width: 640, height: 480, fps: 30, fourcc: MJPG}, wrist: {type: opencv, index_or_path: '${OMX_CAM_WRIST}', width: 640, height: 480, fps: 30, fourcc: MJPG}}"

# 카메라 노출. 자동 노출은 어두운 곳에서 fps 를 떨어뜨리므로 고정합니다(scripts/camera_setup.py).
# 숫자가 클수록 밝습니다. auto 로 두면 자동 노출입니다. 장소의 조명이 바뀌면 --check 로 다시 맞춥니다.
export OMX_EXPOSURE_TOP="${OMX_EXPOSURE_TOP:-auto}"
export OMX_EXPOSURE_WRIST="${OMX_EXPOSURE_WRIST:-300}"

# 시연 하나의 최대 길이와 자리 되돌리는 시간 [초]. → 키로 일찍 넘길 수 있습니다.
export OMX_EPISODE_S="${OMX_EPISODE_S:-30}"
export OMX_RESET_S="${OMX_RESET_S:-15}"

# 작업 문장: 데이터셋과 추론에서 같아야 합니다.
export OMX_TASK="Pick the cube and place it in the tray"

# 데이터셋과 가중치를 두는 곳 (저장소 밖이어도 됩니다)
export OMX_DATA_ROOT="${OMX_DATA_ROOT:-$OMX_REPO/data}"
export OMX_OUTPUT_ROOT="${OMX_OUTPUT_ROOT:-$OMX_REPO/outputs}"
