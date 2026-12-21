#!/usr/bin/env bash
# 시연 기록. 사용: scripts/record.sh <데이터셋 이름> <이번에 기록할 시연 수> [추가 옵션]
# 예: scripts/record.sh load_20261219 30      → 쌍 이름이 붙어 load_20261219_A 로 저장됩니다
# 이름은 <작업>[_<구성>]_<연월일> 로 씁니다
# 이름의 첫 단어(charge, load, unload, sort)가 작업 문장을 정합니다(env.sh 의 omx_task_for)
# 키: → 다음 시연, ← 방금 것 다시, ESC 끝
# 같은 이름의 데이터셋이 이미 있으면 이어서 기록할지, 덮어쓸지, 그만둘지 묻습니다(덮어써도 옛 것은 옆에 남깁니다)
set -eu
source "$(dirname "$0")/env.sh"
name="$(omx_sets record-name "${1:?데이터셋 이름}")"; count="${2:?시연 수}"; shift 2
OMX_TASK="${OMX_TASK:-$(omx_task_for "$name")}"

# 같은 이름의 폴더가 있으면 LeRobot 은 긴 오류로 끝납니다. 팔을 켜기 전에 여기서 정합니다.
root="$OMX_DATA_ROOT/$name"
omx_dataset() { PYTHONPATH="$OMX_REPO${PYTHONPATH:+:$PYTHONPATH}" python3 -m omx_loading.dataset "$@"; }
resume=()
for option in "$@"; do case "$option" in --resume|--resume=*) resume=(given) ;; esac; done
if [ "${#resume[@]}" -eq 0 ]; then
  have="$(omx_dataset state "$root")"
  case "$have" in
    new) ;;
    empty)
      echo "$name 폴더가 있지만 시연이 없습니다(기록이 저장 전에 끝난 흔적). 지우고 새로 기록합니다."
      rm -rf "$root" ;;
    *)
      if [ "$have" = unknown ]; then
        echo "$root 가 이미 있는데 시연 수를 읽을 수 없습니다."
        choices="o 덮어쓰기(옛 것은 옆에 남김) / Enter 그만두기"
      else
        echo "$name 에 시연 $have 개가 이미 있습니다."
        choices="r 이어서 기록 / o 덮어쓰기(옛 것은 옆에 남김) / Enter 그만두기"
      fi
      if [ ! -t 0 ]; then
        echo "묻지 못해(터미널이 아님) 그만둡니다. 이어서 기록하려면 --resume=true 를 붙이고, 새로 하려면 다른 이름을 씁니다." >&2
        exit 1
      fi
      read -r -p "어떻게 할까요? [$choices] " answer
      case "$answer" in
        r|R) [ "$have" != unknown ] || { echo "그만둡니다."; exit 1; }
             resume=(--resume=true)
             echo "$have 번 시연부터 $count 개를 더 기록합니다." ;;
        o|O) echo "옛 데이터셋을 $(omx_dataset set-aside "$root") 로 옮겼습니다. 필요 없으면 직접 지웁니다." ;;
        *)   echo "그만둡니다. 바뀐 것은 없습니다."; exit 1 ;;
      esac ;;
  esac
fi
[ "${resume[0]:-}" != given ] || resume=()

python3 "$(dirname "$0")/camera_setup.py"
echo "쌍 $OMX_SET: 데이터셋 $name 에 시연 $count 개를 기록합니다. 작업 문장: $OMX_TASK"
omx_park_on_exit
omx_lerobot lerobot-record \
  --robot.type=omx_follower --robot.port="$OMX_FOLLOWER_PORT" --robot.id="$OMX_FOLLOWER_ID" --robot.calibration_dir="$OMX_CALIBRATION_DIR" "${OMX_KEEP_TORQUE[@]}" \
  --robot.cameras="$OMX_CAMERAS" \
  --teleop.type=omx_leader --teleop.port="$OMX_LEADER_PORT" --teleop.id="$OMX_LEADER_ID" --teleop.calibration_dir="$OMX_CALIBRATION_DIR" \
  --display_data=true \
  --dataset.repo_id="local/$name" --dataset.root="$OMX_DATA_ROOT/$name" \
  --dataset.num_episodes="$count" --dataset.single_task="$OMX_TASK" \
  --dataset.episode_time_s="$OMX_EPISODE_S" --dataset.reset_time_s="$OMX_RESET_S" \
  --dataset.push_to_hub=false "${resume[@]}" "$@"
