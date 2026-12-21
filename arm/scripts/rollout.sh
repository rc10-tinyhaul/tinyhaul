#!/usr/bin/env bash
# 학습한 정책을 실물에서 실행합니다. 실행하면 팔이 바로 움직입니다.
# 사용: scripts/rollout.sh <학습 이름> [초] [--allow-other-set]
# 예: scripts/rollout.sh act_load_20261219_A 30
# 끝나면 팔을 쉬는 자세로 내립니다. OMX_PARK=0 이면 힘만 유지하고 그 자리에 둡니다(정책 실행기가 씀).
# 학습 이름의 쌍과 지금 꽂힌 쌍이 다르면 멈춥니다. 일부러 다른 쌍에서 돌려 볼 때만 --allow-other-set 을 붙입니다.
set -eu
source "$(dirname "$0")/env.sh"
allow=""; args=()
for a in "$@"; do [ "$a" = "--allow-other-set" ] && allow="$a" || args+=("$a"); done
set -- "${args[@]}"
job="$(omx_sets robot-name "${1:?학습 이름}" $allow)"; duration="${2:-30}"; shift $(( $# > 1 ? 2 : 1 ))
policy="$OMX_OUTPUT_ROOT/train/$job/checkpoints/last/pretrained_model"
[ -d "$policy" ] || { echo "정책이 없습니다: $policy" >&2; exit 1; }
OMX_TASK="${OMX_TASK:-$(omx_task_for "$job")}"
python3 "$(dirname "$0")/camera_setup.py"
echo "쌍 $OMX_SET: $job 을 ${duration}초 실행합니다. 작업 문장: $OMX_TASK"
omx_park_on_exit
omx_lerobot lerobot-rollout \
  --strategy.type=base \
  --policy.path="$policy" \
  --robot.type=omx_follower --robot.port="$OMX_FOLLOWER_PORT" --robot.id="$OMX_FOLLOWER_ID" --robot.calibration_dir="$OMX_CALIBRATION_DIR" "${OMX_KEEP_TORQUE[@]}" \
  --robot.cameras="$OMX_CAMERAS" \
  --task="$OMX_TASK" --duration="$duration" "$@"
