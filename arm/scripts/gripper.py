"""작업용 팔의 그리퍼 위치(모터 원값)를 읽어 한 줄로 냅니다. 팔을 움직이지 않고 힘도 그대로 둡니다.

정책 실행기가 작업 끝에 충전기를 놓았는지(그리퍼가 열렸는지) 볼 때 부릅니다. 열림·닫힘의 기준값은
config/policies.yaml 의 gripper_open_above(또는 _below)에 있고, 그 값을 정할 때도 이 명령으로 잽니다.

    python scripts/gripper.py        원값 한 줄 (예: 2150). 읽지 못하면 종료 코드 1

LeRobot 가상환경에서 실행합니다.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from park import follower_bus  # noqa: E402


def main():
    bus = follower_bus()
    if bus is None:
        print('[그리퍼] 작업용 팔을 찾지 못했습니다.', file=sys.stderr)
        return 1
    try:
        value = bus.sync_read('Present_Position', ['gripper'], normalize=False)['gripper']
    except Exception as error:  # 모터가 답하지 않음 등
        print(f'[그리퍼] 읽지 못했습니다: {error}', file=sys.stderr)
        return 1
    finally:
        bus.disconnect(disable_torque=False)
    print(int(value))
    return 0


if __name__ == '__main__':
    sys.exit(main())
