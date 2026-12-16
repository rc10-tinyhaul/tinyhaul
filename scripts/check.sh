#!/usr/bin/env bash
# push 전에 돌리는 확인: 이 저장소의 ROS 2 패키지를 빌드하고 시험(colcon test)을 돌린다.
#
#   scripts/check.sh          호스트에서. ros 컨테이너를 띄워 그 안에서 실행한다
#   src/tinyhaul/scripts/check.sh   컨테이너의 /ws 에서
#
# 화면에는 결과 한 줄만 낸다. 실패하면 빌드 오류나 실패한 시험의 끝부분을 낸다.
# 전체 기록은 컨테이너의 /tmp/tinyhaul_check.log 에 있다.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

if [ ! -f /.dockerenv ]; then   # 호스트: 컨테이너 안에서 다시 실행
  ./run.sh ros up > /dev/null 2>&1 || { ./run.sh ros up; exit 1; }
  exec docker compose exec -T ros src/tinyhaul/scripts/check.sh
fi

set +u; source /opt/ros/jazzy/setup.bash; set -u
cd /ws

# 기지 배치(base.yaml)의 치수 검사와, 도면·월드·지도가 그 설정에서 만든 것과 같은지
if ! python3 src/tinyhaul/scripts/make_base.py --check > /tmp/tinyhaul_base.log 2>&1; then
  grep ERROR /tmp/tinyhaul_base.log | head -10
  echo "CHECK FAILED: 기지 배치 (scripts/make_base.py --check)"
  exit 1
fi
LOG=/tmp/tinyhaul_check.log
PACKAGES=$(colcon list --names-only --base-paths src/tinyhaul/ros)
if ! colcon build --symlink-install --packages-up-to $PACKAGES > "$LOG" 2>&1; then
  grep -E "^(Failed|Aborted)|stderr:" "$LOG" | head -10
  echo "--- 기록의 마지막 30줄 ($LOG)"
  tail -30 "$LOG"
  echo "CHECK FAILED: 빌드"
  exit 1
fi

# 시험. 시험이 없는 패키지는 colcon 이 건너뜁니다. 앞선 실행의 결과가 섞이지 않게 지우고 돌립니다.
set +u; source install/setup.bash; set -u
for package in $PACKAGES; do rm -rf "build/$package/test_results" "build/$package/pytest.xml"; done
colcon test --packages-select $PACKAGES >> "$LOG" 2>&1
RESULT=$(colcon test-result --all 2>&1)
SUMMARY=$(echo "$RESULT" | grep "^Summary:" | tail -1)
echo "$RESULT" >> "$LOG"
if colcon test-result > /dev/null 2>&1; then
  TESTS=$(echo "$SUMMARY" | grep -oE "[0-9]+ tests" | grep -oE "[0-9]+")
  echo "CHECK PASSED: 패키지 $(echo "$PACKAGES" | wc -w)개 빌드, 시험 ${TESTS:-0}개 통과"
else
  # 실패한 시험의 이름과 메시지 앞부분. 전체는 $LOG 에 있다.
  colcon test-result --verbose 2>&1 | head -40
  echo "CHECK FAILED: 시험"
  exit 1
fi
