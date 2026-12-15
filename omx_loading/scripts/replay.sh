#!/usr/bin/env bash
# 기록한 시연을 그대로 다시 실행합니다. 정해진 동작 재생 비교(LOD-4)에도 씁니다. 팔이 바로 움직입니다.
# 사용: scripts/replay.sh <데이터셋 이름> [시연 번호]
set -eu
source "$(dirname "$0")/env.sh"
name="${1:?데이터셋 이름}"; episode="${2:-0}"; shift $(( $# > 1 ? 2 : 1 ))
echo "$name 의 $episode 번 시연을 재생합니다."
lerobot-replay \
  --robot.type=omx_follower --robot.port="$OMX_FOLLOWER_PORT" --robot.id="$OMX_FOLLOWER_ID" \
  --dataset.repo_id="local/$name" --dataset.root="$OMX_DATA_ROOT/$name" \
  --dataset.episode="$episode" "$@"
