import pytest

from omx_loading import park as p

START = {'shoulder_pan': 2048, 'shoulder_lift': 2000, 'elbow_flex': 2500, 'wrist_flex': 2900, 'wrist_roll': 2040}
REST = {'shoulder_pan': 2048, 'shoulder_lift': 700, 'elbow_flex': 3150, 'wrist_flex': 3000, 'wrist_roll': 2040}


def test_path_ends_at_rest_and_is_slow():
    steps = p.path(START, REST, speed_deg_s=30, hz=50)
    assert steps[-1] == REST
    # 가장 많이 도는 관절(어깨 들기 114°)이 한 칸에 30°/초 × 1/50초 보다 조금만 더 감(반올림 한 칸)
    limit = 30 / 50 * p.TICKS_PER_DEGREE + 1
    previous = START
    for step in steps:
        assert all(abs(step[j] - previous[j]) <= limit for j in p.JOINTS)
        previous = step
    assert all(a['shoulder_lift'] >= b['shoulder_lift'] for a, b in zip(steps, steps[1:]))    # 되돌아가지 않음


def test_path_when_already_there_takes_the_minimum_time():
    steps = p.path(REST, REST, hz=50, min_seconds=1.0)
    assert len(steps) == 50 and all(step == REST for step in steps)


def test_far_joints():
    assert p.far_joints(START, REST, 200) == {}
    turned = dict(START, wrist_roll=START['wrist_roll'] + 4096)      # 한 바퀴 어긋난 값
    assert list(p.far_joints(turned, REST, 200)) == ['wrist_roll']


def test_rest_file(tmp_path):
    path = str(tmp_path / 'rest_pose.yaml')
    assert p.load_rest(path) is None
    p.save_rest(dict(REST, gripper=1234), path)                       # 그리퍼는 저장하지 않음
    assert p.load_rest(path) == REST
    (tmp_path / 'bad.yaml').write_text('rest: {shoulder_pan: 1}\n')
    with pytest.raises(p.ParkError):
        p.load_rest(str(tmp_path / 'bad.yaml'))

