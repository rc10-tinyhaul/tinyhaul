"""작업용 팔을 쉬는 자세로 천천히 내린 뒤 힘을 풉니다. **팔이 움직입니다.**

조종·기록·재생·추론 스크립트가 끝날 때 부릅니다. 그 스크립트들은 끝나도 팔의 힘을 풀지 않게 해 두어
(LeRobot 의 disable_torque_on_disconnect=false), 팔이 마지막 자세에서 버티고 있습니다.

    python scripts/park.py            쉬는 자세로 내리고 힘을 풂
    python scripts/park.py --save     지금 자세를 쉬는 자세로 저장(팔을 손으로 내려놓고 실행. 팔을 움직이지 않음)

- 힘이 이미 풀려 있으면 아무것도 하지 않습니다(내려놓은 팔을 다시 들어 올리지 않음).
- 내려가는 중에 Ctrl+C 를 누르면 그 자리에서 멈추고 힘은 유지합니다. 다시 실행하거나 팔을 받치고 전원을 끕니다.
- 그리퍼는 건드리지 않습니다. 힘이 풀릴 때 함께 풀립니다.

LeRobot 가상환경에서 실행합니다.
"""
import glob
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from check_arms import which_arm  # noqa: E402
from omx_loading import park  # noqa: E402

HZ = 50
SPEED_DEG_S = float(os.environ.get('OMX_PARK_SPEED', '30'))
# 이보다 멀면 값이 한 바퀴 어긋났거나 쉬는 자세가 잘못된 것으로 보고 움직이지 않습니다
MAX_TRAVEL_DEG = 200.0


def follower_bus():
    """작업용 팔의 버스. 연결만 하고 설정은 건드리지 않습니다(설정을 다시 쓰면 그동안 힘이 풀립니다)."""
    ports = [os.environ['OMX_FOLLOWER_PORT']] if os.environ.get('OMX_FOLLOWER_PORT') else \
        sorted(glob.glob('/dev/serial/by-id/*OpenRB*'))
    for port in ports:
        arm, bus = which_arm(port)
        if arm == 'follower':
            return bus
        if bus is not None:
            bus.disconnect(disable_torque=False)
    return None


def main(argv):
    bus = follower_bus()
    if bus is None:
        print('[쉬는 자세] 작업용 팔을 찾지 못했습니다.')
        return 1
    release = False
    try:
        now = bus.sync_read('Present_Position', park.JOINTS, normalize=False)
        if '--save' in argv:
            park.save_rest(now)
            print(f'[쉬는 자세] 지금 자세를 저장했습니다: {now}')
            return 0
        rest = park.load_rest()
        if rest is None:
            print('[쉬는 자세] 저장된 쉬는 자세가 없습니다. 팔을 내려놓고 python scripts/park.py --save 를 실행합니다.')
            return 1
        torque = bus.sync_read('Torque_Enable', park.JOINTS, normalize=False)
        if not all(torque.values()):
            return 0        # 이미 힘이 풀려 있음
        far = park.far_joints(now, rest, MAX_TRAVEL_DEG)
        if far:
            detail = ', '.join(f'{joint} {degrees:+.0f}°' for joint, degrees in far.items())
            print(f'[쉬는 자세] 쉬는 자세가 너무 멉니다({detail}). 움직이지 않습니다. 팔을 받치고 전원을 껐다 켭니다.')
            return 1
        steps = park.path(now, rest, SPEED_DEG_S, HZ)
        print(f'[쉬는 자세] 팔을 쉬는 자세로 내립니다({len(steps) / HZ:.1f}초). 멈추려면 Ctrl+C.')
        for goal in steps:
            started = time.perf_counter()
            bus.sync_write('Goal_Position', goal, normalize=False)
            time.sleep(max(0.0, 1 / HZ - (time.perf_counter() - started)))
        time.sleep(0.5)     # 마지막 목표에 다다를 시간
        release = True
        print('[쉬는 자세] 내려놓았습니다. 힘을 풉니다.')
        return 0
    except KeyboardInterrupt:
        print('\n[쉬는 자세] 멈췄습니다. 팔은 힘을 준 채 그 자리에 있습니다. '
              '다시 내리려면 python scripts/park.py, 끄려면 팔을 받치고 전원을 끕니다.')
        return 130
    finally:
        bus.disconnect(disable_torque=release)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
