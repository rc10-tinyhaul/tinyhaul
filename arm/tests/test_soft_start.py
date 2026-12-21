from omx_loading import soft_start as s

REST = {'shoulder_pan.pos': 0.0, 'shoulder_lift.pos': -60.0, 'elbow_flex.pos': 50.0,
        'wrist_flex.pos': 40.0, 'wrist_roll.pos': 0.0, 'gripper.pos': 10.0}


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def run(soft, clock, goal, present, ticks, hz=60):
    sent = []
    for _ in range(ticks):
        sent.append(soft.limit(goal, present if not sent else None))
        clock.t += 1 / hz
    return sent


def test_far_goal_is_approached_slowly_then_passed_through():
    clock = Clock()
    soft = s.SoftStart(speed_deg_s=30, clock=clock)
    goal = dict(REST, **{'shoulder_lift.pos': 0.0, 'gripper.pos': 80.0})      # 어깨를 108° 들어 올린 자세
    sent = run(soft, clock, goal, REST, 400)
    limit = 30 * s.UNITS_PER_DEGREE / 60 + 1e-6
    lift = [REST['shoulder_lift.pos']] + [a['shoulder_lift.pos'] for a in sent]
    assert all(0 <= b - a <= limit for a, b in zip(lift, lift[1:]) if b != 0.0)   # 한 주기에 0.5° 이하
    assert sent[0]['gripper.pos'] == 80.0                                         # 그리퍼는 제한하지 않음
    assert not any(a is goal for a in sent[:200]) and sent[-1] is goal            # 3.6초쯤 뒤에 다다름
    assert soft.engaged
    assert soft.limit(REST) is REST                                               # 다다른 뒤에는 멀어도 그대로


def test_near_goal_is_not_limited():
    clock = Clock()
    soft = s.SoftStart(clock=clock)
    goal = dict(REST, **{'elbow_flex.pos': 50.5})
    assert soft.limit(goal, REST) is goal and soft.engaged


def test_moving_goal_is_followed_without_a_jump():
    # 시작하고 조종용 팔을 계속 움직여도 튀지 않고, 멈추면 다다름
    clock = Clock()
    soft = s.SoftStart(speed_deg_s=30, clock=clock)
    previous = REST['shoulder_pan.pos']
    for i in range(600):
        target = 40.0 if i < 100 else -40.0 if i < 200 else 20.0
        sent = soft.limit(dict(REST, **{'shoulder_pan.pos': target}), REST if i == 0 else None)
        if not soft.engaged:
            assert abs(sent['shoulder_pan.pos'] - previous) <= 30 * s.UNITS_PER_DEGREE / 60 + 1e-6
        previous = sent['shoulder_pan.pos']
        clock.t += 1 / 60
    assert soft.engaged


def test_slow_loop_does_not_make_a_big_step():
    clock = Clock()
    soft = s.SoftStart(speed_deg_s=30, clock=clock)
    goal = dict(REST, **{'shoulder_lift.pos': 0.0})
    soft.limit(goal, REST)
    clock.t += 3.0                                                               # 주기가 3초 멈춤
    sent = soft.limit(goal)
    assert sent['shoulder_lift.pos'] - REST['shoulder_lift.pos'] <= 30 * s.UNITS_PER_DEGREE * 0.1 + 1e-6


def test_without_present_position_passes_through():
    soft = s.SoftStart()
    goal = dict(REST, **{'shoulder_lift.pos': 0.0})
    assert soft.limit(goal, None) is goal


def test_keeps_config_only_when_asked_and_every_motor_holds():
    holding = {'shoulder_pan': 1, 'elbow_flex': 1, 'gripper': 1}
    assert s.keeps_config('1', holding)
    assert not s.keeps_config(None, holding)                    # 평소: 설정을 씀
    assert not s.keeps_config('0', holding)
    assert not s.keeps_config('1', dict(holding, gripper=0))    # 힘이 풀린 모터가 있으면 평소대로
    assert not s.keeps_config('1', {})
