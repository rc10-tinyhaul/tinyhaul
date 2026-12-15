"""두 팔이 제대로 연결됐는지 읽기만 해서 확인합니다. 팔을 움직이지 않고, 모터에 아무것도 쓰지 않습니다.

포트마다 모터 번호를 찾아 어느 쪽이 작업용 팔(모터 11~16)이고 어느 쪽이 조종용 팔(모터 1~6)인지
알려 주고, 각 모터의 현재 위치, 온도, 전압, 힘(토크) 상태를 읽습니다.

LeRobot 가상환경에서 실행합니다.
    python scripts/check_arms.py                 # /dev/serial/by-id 의 모든 OpenRB-150
    python scripts/check_arms.py /dev/ttyACM0    # 포트를 직접 지정
    python scripts/check_arms.py --align         # 두 팔의 자세 차이를 실시간으로 보여 줌

--align: 조종을 시작하면 작업용 팔이 조종용 팔의 자세로 곧바로 움직입니다. 시작 전에 조종용 팔을
손으로 움직여 작업용 팔과 같은 자세로 맞춥니다. 모든 관절이 ±5° 안에 들면 "맞음"이 나옵니다.
그리퍼는 두 팔의 단위가 달라 비교하지 않습니다(전류 제한이 걸려 있어 세게 물지 않습니다).
"""
import glob
import os
import sys
import time

from lerobot.motors import Motor, MotorNormMode, SerialMotorsBus

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from omx_loading import sets as omx_sets  # noqa: E402

ARMS = {
    'follower': {  # 작업용 팔 OMX-F
        'shoulder_pan': (11, 'xl430-w250'), 'shoulder_lift': (12, 'xl430-w250'),
        'elbow_flex': (13, 'xl430-w250'), 'wrist_flex': (14, 'xl330-m288'),
        'wrist_roll': (15, 'xl330-m288'), 'gripper': (16, 'xl330-m288'),
    },
    'leader': {  # 조종용 팔 OMX-L
        'shoulder_pan': (1, 'xl330-m288'), 'shoulder_lift': (2, 'xl330-m288'),
        'elbow_flex': (3, 'xl330-m288'), 'wrist_flex': (4, 'xl330-m288'),
        'wrist_roll': (5, 'xl330-m288'), 'gripper': (6, 'xl330-m077'),
    },
}
NAMES = {'follower': '작업용 팔 (omx_follower)', 'leader': '조종용 팔 (omx_leader)'}
READS = ['Present_Position', 'Present_Temperature', 'Present_Input_Voltage', 'Torque_Enable', 'Hardware_Error_Status']


def bus_for(port, arm):
    motors = {name: Motor(mid, model, MotorNormMode.RANGE_M100_100) for name, (mid, model) in ARMS[arm].items()}
    return SerialMotorsBus(port=port, motors=motors)


def which_arm(port):
    """포트에 어떤 팔이 붙어 있는지 모터 하나에 물어봐서 정합니다."""
    for arm in ('follower', 'leader'):
        bus = bus_for(port, arm)
        try:
            bus.connect(handshake=False)
            if bus.ping('shoulder_pan') is not None:
                return arm, bus
        except Exception:
            pass
        try:
            bus.disconnect(disable_torque=False)
        except Exception:
            pass
    return None, None


def check(port):
    print(f'\n== {port}')
    arm, bus = which_arm(port)
    if arm is None:
        print('  모터가 답하지 않습니다. 작업용 팔이면 12 V 전원이 켜져 있는지, 케이블이 꽂혀 있는지 봅니다.')
        return None
    print(f'  {NAMES[arm]}')
    missing = [name for name in ARMS[arm] if bus.ping(name) is None]
    if missing:
        print(f'  답하지 않는 모터: {", ".join(missing)}')
    present = [name for name in ARMS[arm] if name not in missing]
    for item in READS:
        try:
            values = bus.sync_read(item, present, normalize=False)
            print(f'  {item:24s} ' + '  '.join(f'{k}={v}' for k, v in values.items()))
        except Exception as error:
            print(f'  {item:24s} 읽지 못함: {error}')
            continue
        if item == 'Present_Position':
            out = {k: v for k, v in values.items() if not 0 <= v <= 4095}
            if out:
                print(f'  ** 범위 밖(0~4095): {out}. 관절이 한 바퀴 기준점을 넘어 돌았습니다. LeRobot 은 이 값을')
                print('     끝값으로 잘라 쓰므로, 상대 팔이 엉뚱한 자세로 크게 움직입니다. 이 팔의 전원(조종용 팔은 USB)을')
                print('     뽑았다 꽂으면 0~4095 로 돌아옵니다.')
        if item == 'Hardware_Error_Status':
            bad = {k: v for k, v in values.items() if v}
            if bad:
                print(f'  ** 오류가 있습니다: {bad}. 32 는 과부하입니다. 힘이 꺼진 상태이고, 전원을 껐다 켜야 풀립니다.')
    bus.disconnect(disable_torque=False)
    return arm


TICKS_PER_DEGREE = 4096 / 360
ALIGN_JOINTS = ['shoulder_pan', 'shoulder_lift', 'elbow_flex', 'wrist_flex', 'wrist_roll']
ALIGN_TOLERANCE = 5.0  # 도


def align(ports):
    """두 팔의 관절 위치를 계속 읽어 차이를 도 단위로 보여 줍니다. Ctrl+C 로 끝냅니다."""
    buses = {}
    for port in ports:
        arm, bus = which_arm(port)
        if arm:
            buses[arm] = bus
    if set(buses) != {'follower', 'leader'}:
        print('두 팔을 모두 찾지 못했습니다. 먼저 인자 없이 실행해 상태를 봅니다.')
        return 1
    print('조종용 팔을 손으로 움직여 작업용 팔과 같은 자세로 맞춥니다. Ctrl+C 로 끝냅니다.\n')
    try:
        while True:
            f = buses['follower'].sync_read('Present_Position', ALIGN_JOINTS, normalize=False)
            l = buses['leader'].sync_read('Present_Position', ALIGN_JOINTS, normalize=False)
            diffs = {j: (l[j] - f[j]) / TICKS_PER_DEGREE for j in ALIGN_JOINTS}
            ok = all(abs(d) <= ALIGN_TOLERANCE for d in diffs.values())
            line = '  '.join(f'{j}={d:+6.1f}°' for j, d in diffs.items())
            print(f'\r{line}   {"맞음" if ok else "    "}', end='', flush=True)
            time.sleep(0.1)
    except KeyboardInterrupt:
        print()
    finally:
        for bus in buses.values():
            bus.disconnect(disable_torque=False)
    return 0


def main(argv):
    if '--align' in argv:
        argv = [a for a in argv if a != '--align']
        return align(argv or sorted(glob.glob('/dev/serial/by-id/*OpenRB*')))
    ports = argv or sorted(glob.glob('/dev/serial/by-id/*OpenRB*'))
    if not ports:
        print('OpenRB-150 을 찾지 못했습니다. USB 케이블을 확인합니다.')
        return 1
    try:
        registry = omx_sets.load_sets()
    except Exception:
        registry = {}
    owner = {str(cfg.get(role, '')).upper(): name for name, cfg in registry.items()
             for role in ('follower_board', 'leader_board')}
    found = {}
    for port in ports:
        if not os.access(port, os.R_OK | os.W_OK):
            print(f'\n== {port}\n  포트를 열 권한이 없습니다. scripts/setup_host.sh 로 권한 규칙을 넣습니다 (docs/setup.md).')
            print('  (chmod 로 준 임시 권한은 USB 나 전원을 다시 꽂으면 풀립니다)')
            continue
        arm = check(port)
        if arm:
            found[arm] = port
    print('\n== 쌍')
    for arm in ('follower', 'leader'):
        if arm in found:
            serial = omx_sets.board_serial(found[arm])
            name = owner.get(serial or '', '등록되지 않음 → python scripts/register_set.py')
            print(f'  {NAMES[arm]}: 쌍 {name}  (보드 {serial})')
        else:
            print(f'  {NAMES[arm]}: 찾지 못함')
    return 0 if len(found) == 2 else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
