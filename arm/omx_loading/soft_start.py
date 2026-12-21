"""시작할 때 작업용 팔이 목표 자세까지 천천히 따라붙게 합니다.

LeRobot 은 조종·재생·추론을 시작하는 순간 작업용 팔을 첫 목표 자세로 최고 속도로 보냅니다. 두 팔의 자세가
다르면 크게 튑니다. 시작 전에 자세를 맞춰 두어도, LeRobot 이 카메라를 여는 몇 초 사이에 조종용 팔이
움직이면 소용이 없습니다. 그래서 LeRobot 의 명령을 이 파일을 거쳐 실행해, 작업용 팔이 목표에 처음 다다를
때까지만 속도를 제한합니다. 다다른 뒤에는 목표를 그대로 보냅니다(평소 조종은 느려지지 않습니다).

    python3 -m omx_loading.soft_start lerobot-teleoperate --robot.type=omx_follower ...

- 속도는 관절마다 초당 OMX_SOFT_START_SPEED 도(기본 30) 이하입니다.
- 그리퍼는 제한하지 않습니다(전류 제한이 걸려 있어 세게 물지 않습니다).
- 기록에는 조종용 팔의 목표가 그대로 남습니다. 따라붙는 구간이 시연에 들어가지 않게, 두 팔을 쉬는 자세에
  두고 시작합니다(그러면 제한할 것이 없습니다).

이어서 돌릴 때(OMX_KEEP_CONFIG=1)는 연결할 때의 모터 설정 쓰기도 건너뜁니다. LeRobot 은 연결할 때마다 설정을
쓰느라 전체 모터의 힘을 잠깐 끄는데, 팔이 물건을 쥔 채 버티는 중이면 그 사이에 팔이 처지고 그리퍼가 풀립니다.
정책 실행기(policy_executor.py)가 꽂기 정책에 이어 뽑기 정책을 띄울 때 씁니다. 직전 실행이 같은 설정을 이미
써 두었으므로 다시 쓰지 않아도 됩니다. 힘이 풀려 있는 모터가 하나라도 있으면 평소대로 설정을 씁니다.

SoftStart 와 keeps_config 는 LeRobot 없이 돕니다.
"""
import os
import sys
import time

# 팔 관절의 값은 한 바퀴(360°)가 -100~100 입니다(use_degrees=False, 보정 범위 0~4095)
UNITS_PER_DEGREE = 200 / 360
LIMITED = ('shoulder_pan.pos', 'shoulder_lift.pos', 'elbow_flex.pos', 'wrist_flex.pos', 'wrist_roll.pos')
KEEP_CONFIG_ENV = 'OMX_KEEP_CONFIG'
COMMANDS = ('lerobot-teleoperate', 'lerobot-record', 'lerobot-replay', 'lerobot-rollout')


class SoftStart:
    """목표에 처음 다다를 때까지 보낼 값을 천천히 옮깁니다.

    limit(목표, 지금 자리) 는 이번에 보낼 값을 돌려줍니다. 지금 자리는 처음 한 번만 씁니다.
    """

    def __init__(self, speed_deg_s=30.0, tolerance_deg=2.0, clock=time.monotonic):
        self.speed = speed_deg_s * UNITS_PER_DEGREE
        self.tolerance = tolerance_deg * UNITS_PER_DEGREE
        self.clock = clock
        self.engaged = False
        self.command = None
        self.last = None

    def limit(self, goal, present=None):
        if self.engaged:
            return goal
        keys = [key for key in LIMITED if key in goal]
        now = self.clock()
        if self.command is None:
            if present is None or any(key not in present for key in keys):
                self.engaged = True         # 지금 자리를 모르면 제한할 수 없습니다
                return goal
            self.command = {key: float(present[key]) for key in keys}
            self.last = now
        # 한 번에 갈 수 있는 거리. 주기가 늘어져도 한 번에 0.1초 치 넘게 가지 않습니다
        step = self.speed * min(max(now - self.last, 0.0), 0.1)
        self.last = now
        for key in keys:
            gap = float(goal[key]) - self.command[key]
            self.command[key] += max(-step, min(step, gap))
        if all(abs(float(goal[key]) - self.command[key]) <= self.tolerance for key in keys):
            self.engaged = True
            return goal
        return {**goal, **self.command}


def keeps_config(flag, torque):
    """연결할 때 모터 설정 쓰기를 건너뛸지. flag 는 OMX_KEEP_CONFIG 의 값, torque 는 {모터: Torque_Enable}.

    이어서 돌리라고 했고(flag 가 '1') 모든 모터에 힘이 들어가 있을 때만 건너뜁니다.
    """
    return flag == '1' and bool(torque) and all(torque.values())


def install(speed_deg_s):
    """작업용 팔(OmxFollower)이 명령을 보낼 때 SoftStart 를 거치게 합니다."""
    from lerobot.robots.omx_follower import OmxFollower

    send = OmxFollower.send_action

    def send_action(self, action):
        soft = self.__dict__.setdefault('_omx_soft_start', SoftStart(speed_deg_s))
        if soft.engaged:
            return send(self, action)
        present = None
        if soft.command is None:
            present = {f'{motor}.pos': value for motor, value in self.bus.sync_read('Present_Position').items()}
        limited = soft.limit(action, present)
        if soft.engaged:
            print('[천천히 시작] 목표 자세에 다다랐습니다. 이제 그대로 따라갑니다.', flush=True)
        elif present is not None:
            print('[천천히 시작] 작업용 팔이 목표 자세까지 천천히 움직입니다.', flush=True)
        return send(self, limited)

    OmxFollower.send_action = send_action

    configure = OmxFollower.configure

    def keep_or_configure(self):
        flag = os.environ.get(KEEP_CONFIG_ENV)
        if flag == '1':
            torque = self.bus.sync_read('Torque_Enable', normalize=False)
            if keeps_config(flag, torque):
                print('[이어서 시작] 팔이 버티는 중이라 모터 설정을 다시 쓰지 않습니다(힘을 끄지 않음).', flush=True)
                return None
            print('[이어서 시작] 힘이 풀린 모터가 있어 평소대로 설정을 씁니다.', flush=True)
        return configure(self)

    OmxFollower.configure = keep_or_configure


def main(argv):
    if not argv or argv[0] not in COMMANDS:
        print(__doc__, file=sys.stderr)
        return 2
    from importlib.metadata import entry_points

    install(float(os.environ.get('OMX_SOFT_START_SPEED', '30')))
    entry = next(e for e in entry_points(group='console_scripts') if e.name == argv[0])
    sys.argv = argv
    return entry.load()()


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
