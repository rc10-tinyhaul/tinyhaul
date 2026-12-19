#!/usr/bin/env bash
# 텔레오퍼레이션. 실행하면 팔이 바로 움직입니다.
set -eu
source "$(dirname "$0")/env.sh"
python3 "$(dirname "$0")/camera_setup.py"
echo "쌍 $OMX_SET 을 조종합니다."
omx_park_on_exit
omx_lerobot lerobot-teleoperate \
  --robot.type=omx_follower --robot.port="$OMX_FOLLOWER_PORT" --robot.id="$OMX_FOLLOWER_ID" --robot.calibration_dir="$OMX_CALIBRATION_DIR" "${OMX_KEEP_TORQUE[@]}" \
  --robot.cameras="$OMX_CAMERAS" \
  --teleop.type=omx_leader --teleop.port="$OMX_LEADER_PORT" --teleop.id="$OMX_LEADER_ID" --teleop.calibration_dir="$OMX_CALIBRATION_DIR" \
  --display_data=true "$@"
