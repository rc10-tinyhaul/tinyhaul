#!/usr/bin/env bash
# 학습한 정책을 실물에서 실행합니다. 실행하면 팔이 바로 움직입니다.
# 사용: scripts/rollout.sh <학습 이름> [초]
# 예: scripts/rollout.sh act_load_easy_sat1 30
set -eu
source "$(dirname "$0")/env.sh"
job="${1:?학습 이름}"; duration="${2:-30}"; shift $(( $# > 1 ? 2 : 1 ))
python3 "$(dirname "$0")/camera_setup.py"
echo "$job 을 ${duration}초 실행합니다."
lerobot-rollout \
  --strategy.type=base \
  --policy.path="$OMX_OUTPUT_ROOT/train/$job/checkpoints/last/pretrained_model" \
  --robot.type=omx_follower --robot.port="$OMX_FOLLOWER_PORT" --robot.id="$OMX_FOLLOWER_ID" \
  --robot.cameras="$OMX_CAMERAS" \
  --task="$OMX_TASK" --duration="$duration" "$@"
