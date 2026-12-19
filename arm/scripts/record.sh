#!/usr/bin/env bash
# 시연 기록. 사용: scripts/record.sh <데이터셋 이름> <시연 수> [추가 옵션]
# 예: scripts/record.sh load_20261219 30      → 쌍 이름이 붙어 load_20261219_A 로 저장됩니다
# 이름은 <작업>[_<구성>]_<연월일> 로 씁니다. 같은 이름에 이어서 기록하려면 --resume=true 를 붙입니다
# 이름의 첫 단어(charge, load, unload, sort)가 작업 문장을 정합니다(env.sh 의 omx_task_for)
# 키: → 다음 시연, ← 방금 것 다시, ESC 끝
set -eu
source "$(dirname "$0")/env.sh"
name="$(omx_sets record-name "${1:?데이터셋 이름}")"; count="${2:?시연 수}"; shift 2
OMX_TASK="${OMX_TASK:-$(omx_task_for "$name")}"
python3 "$(dirname "$0")/camera_setup.py"
echo "쌍 $OMX_SET: 데이터셋 $name 에 시연 $count 개를 기록합니다. 작업 문장: $OMX_TASK"
lerobot-record \
  --robot.type=omx_follower --robot.port="$OMX_FOLLOWER_PORT" --robot.id="$OMX_FOLLOWER_ID" --robot.calibration_dir="$OMX_CALIBRATION_DIR" \
  --robot.cameras="$OMX_CAMERAS" \
  --teleop.type=omx_leader --teleop.port="$OMX_LEADER_PORT" --teleop.id="$OMX_LEADER_ID" --teleop.calibration_dir="$OMX_CALIBRATION_DIR" \
  --display_data=true \
  --dataset.repo_id="local/$name" --dataset.root="$OMX_DATA_ROOT/$name" \
  --dataset.num_episodes="$count" --dataset.single_task="$OMX_TASK" \
  --dataset.episode_time_s="$OMX_EPISODE_S" --dataset.reset_time_s="$OMX_RESET_S" \
  --dataset.push_to_hub=false "$@"
