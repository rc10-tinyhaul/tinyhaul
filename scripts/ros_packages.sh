#!/bin/bash
# 공용 컨테이너(ros)에서 빌드하고 시험하는 이 저장소의 ROS 2 패키지 이름을 출력한다.
#   colcon build --symlink-install --packages-up-to $(src/tinyhaul/scripts/ros_packages.sh)
#   colcon test --packages-select $(src/tinyhaul/scripts/ros_packages.sh test)
#
# 트럭과 관제의 pinky_parking_* 와 조종판 loading_ui 만 고른다. 적재소 가상 환경
# (loading_sim, loading_bringup, loading_lane)은 이미지에 없는 외부 패키지가 필요해
# 호스트에서 빌드한다 (README 의 "적재소 가상 환경 빌드하기").
#
# test 를 붙이면 그 가운데 시험(test/)이 있는 패키지만 출력한다. 시험이 없는 패키지를
# colcon test 에 넘기면 "NO TESTS RAN" 으로 실패 처리된다.
set -e
cd "$(dirname "${BASH_SOURCE[0]}")/.."
colcon list --base-paths ros | while read -r name path _; do
  [[ "$name" =~ ^(pinky_parking_.*|loading_ui)$ ]] || continue
  [ "${1:-}" = test ] && [ ! -d "$path/test" ] && continue
  echo "$name"
done
