#!/usr/bin/env bash
# 기록한 시연을 그대로 다시 실행합니다. 정해진 동작 재생 비교(LOD-4)에도 씁니다. 팔이 바로 움직입니다.
# 사용: scripts/replay.sh <데이터셋 이름> [시연 번호] [--allow-other-set]
# 쌍 이름을 빼면 지금 꽂힌 쌍의 데이터셋을 씁니다. 다른 쌍의 데이터셋이면 멈춥니다.
set -eu
source "$(dirname "$0")/env.sh"
allow=""; args=()
for a in "$@"; do [ "$a" = "--allow-other-set" ] && allow="$a" || args+=("$a"); done
set -- "${args[@]}"
name="$(omx_sets robot-name "${1:?데이터셋 이름}" $allow)"; episode="${2:-0}"; shift $(( $# > 1 ? 2 : 1 ))
echo "쌍 $OMX_SET: $name 의 $episode 번 시연을 재생합니다."
omx_park_on_exit
omx_lerobot lerobot-replay \
  --robot.type=omx_follower --robot.port="$OMX_FOLLOWER_PORT" --robot.id="$OMX_FOLLOWER_ID" --robot.calibration_dir="$OMX_CALIBRATION_DIR" "${OMX_KEEP_TORQUE[@]}" \
  --dataset.repo_id="local/$name" --dataset.root="$OMX_DATA_ROOT/$name" \
  --dataset.episode="$episode" "$@"
