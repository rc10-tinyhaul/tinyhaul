"""정해진 길 만들기와 따라가기. 로봇 없이 바퀴 두 개짜리 모델로 굴려 본다."""

import math
from pathlib import Path

import pytest

from tinyhaul_mission.route import Backer, Follower, _project, axle, network, plan, plan_back, rig, trail
from tinyhaul_mission.truck import load_base, place_pose

BASE = load_base(Path(__file__).resolve().parents[2] / 'loading_sim' / 'config' / 'base.yaml')
ROADS = ('load', 'charge', 'wait_load', 'wait_dock_mid', 'wait_dock_south',
         'garage_a_road', 'garage_b_road', 'garage_a_back', 'garage_b_back')


RIG = rig(BASE)


def drive(path, pose, dt=0.1, **options):
    """Follower 의 명령대로 움직인 끝 자세와 경로에서 가장 멀어진 거리."""
    follower = Follower(path, **options)
    x, y, yaw = pose
    worst = 0.0
    for _ in range(20000):
        speed, spin, done, note = follower.step((x, y, yaw))
        if done or note:
            return (x, y, yaw), worst, note
        x, y, yaw = x + speed * math.cos(yaw) * dt, y + speed * math.sin(yaw) * dt, yaw + spin * dt
        worst = max(worst, min(math.dist((x, y), p) for p in path))
    return (x, y, yaw), worst, '끝나지 않음'


def off_centre(path):
    net = network(BASE)
    return max(min(_project(edge, p)[1] for edge in net) for p in path)


def turn(a, b):
    return abs(math.atan2(math.sin(a - b), math.cos(a - b)))


@pytest.mark.parametrize('start', ROADS)
@pytest.mark.parametrize('goal', ROADS)
def test_every_road_place_is_reached_along_the_centre_lines(start, goal):
    pose = place_pose(BASE, start)
    path = plan(BASE, pose, goal)
    if start == goal:
        assert path == []
        return
    assert off_centre(path) < 0.07                    # 모퉁이를 둥글린 만큼만 중심선에서 벗어난다
    end, worst, note = drive(path, pose)
    target = place_pose(BASE, goal)
    assert note == ''
    # 모퉁이 바로 뒤의 자리(wait_dock_south)는 방향이 덜 돌아온 채 서고, 모퉁이 바로 앞에서 떠나면
    # (garage_b_back) 안쪽으로 질러 간다. 도로 가장자리까지의 여유는 95 mm 다 (도로 폭 320, 트럭 폭 130)
    assert math.dist(end[:2], target[:2]) < 0.015 and turn(end[2], target[2]) < math.radians(8)
    assert worst < 0.05


@pytest.mark.parametrize('start', ('load', 'wait_dock_mid', 'wait_dock_south'))
def test_the_backing_place_is_straight_past_the_corner(start):
    # 도크에 넣기 전에는 모퉁이에서 꺾지 않고 동쪽 도로를 곧장 지나친다. 모퉁이를 돌고 나면 트레일러가 꺾인 채라
    # 후진으로 들어가는 길이 그때그때 달라진다
    pose = place_pose(BASE, start)
    path = plan(BASE, pose, 'dock_pass')
    target = place_pose(BASE, 'dock_pass')
    east = BASE['roads']['east']['x'] / 1000.0
    assert all(abs(x - east) < 1e-6 for x, y in path if y > BASE['roads']['mid']['y'] / 1000.0 + 0.2)
    end, worst, note = drive(path, pose)
    assert note == '' and math.dist(end[:2], target[:2]) < 0.015 and turn(end[2], target[2]) < math.radians(3)


def test_a_place_just_behind_is_reached_by_going_round():
    path = plan(BASE, place_pose(BASE, 'garage_a_back'), 'garage_a_road')    # 140 mm 뒤
    assert sum(math.dist(a, b) for a, b in zip(path, path[1:])) > 3.0


@pytest.mark.parametrize('start, goal', [('garage_a', 'load'), ('garage_b', 'load'), ('garage_a', 'wait_load'),
                                          ('dock', 'charge'), ('dock', 'load')])
def test_a_truck_off_the_road_joins_it_with_a_curve(start, goal):
    pose = place_pose(BASE, start)
    path = plan(BASE, pose, goal)
    assert math.dist(path[0], pose[:2]) < 1e-6
    end, worst, note = drive(path, pose)
    target = place_pose(BASE, goal)
    assert note == ''
    assert math.dist(end[:2], target[:2]) < 0.015 and turn(end[2], target[2]) < math.radians(3)
    assert worst < 0.03


def test_garage_b_joins_the_west_road_instead_of_the_short_north_road():
    path = plan(BASE, place_pose(BASE, 'garage_b'), 'load')
    assert sum(math.dist(a, b) for a, b in zip(path, path[1:])) < 1.0
    assert min(x for x, _ in path) > 0.34            # 서쪽 도로의 중심선을 넘지 않는다


def test_a_place_off_the_road_is_refused():
    with pytest.raises(ValueError):
        plan(BASE, place_pose(BASE, 'dock_pass'), 'dock')


# ---- 트레일러를 끄는 트럭: 트레일러 바퀴는 옆으로 미끄러지지 않는다고 보고 함께 굴린다
def haul(pose, trailer, goal, dt=0.05):
    """앞으로 goal 까지. (끝 자세, 트레일러 방향, 가장 크게 꺾인 각도)."""
    follower = Follower(plan(BASE, pose, goal))
    bend = 0.0
    for _ in range(40000):
        speed, spin, done, note = follower.step(pose)
        if done or note:
            assert note == ''
            return pose, trailer, bend
        after = (pose[0] + speed * math.cos(pose[2]) * dt, pose[1] + speed * math.sin(pose[2]) * dt,
                 pose[2] + spin * dt)
        pose, trailer = after, trail(pose, trailer, after, *RIG)
        bend = max(bend, turn(pose[2], trailer))
    raise AssertionError('끝나지 않음')


def back_in(pose, trailer, goal, guess=0.0, dt=0.05):
    """뒤로 goal 에 붙인다. guess 는 꺾인 각도를 잘못 알고 시작하는 만큼. (끝 자세, 트레일러 방향, 이유)."""
    backer = Backer(plan_back(BASE, pose, trailer, goal), *RIG)
    known = trailer + guess
    for _ in range(40000):
        speed, spin, done, note = backer.step(pose, known)
        if done or note:
            return pose, trailer, note
        after = (pose[0] + speed * math.cos(pose[2]) * dt, pose[1] + speed * math.sin(pose[2]) * dt,
                 pose[2] + spin * dt)
        trailer, known, pose = trail(pose, trailer, after, *RIG), trail(pose, known, after, *RIG), after
    return pose, trailer, '끝나지 않음'


def bed_error(pose, trailer, goal):
    target = place_pose(BASE, goal)
    return (math.dist(axle(pose, trailer, *RIG), axle(target, target[2], *RIG)), turn(trailer, target[2]))


def test_the_trailer_follows_and_straightens_on_a_straight_road():
    start = place_pose(BASE, 'load')
    pose, trailer, bend = haul(start, start[2] + math.radians(25), 'wait_dock_south')    # 25 도 꺾인 채 출발
    assert bend < math.radians(65)                    # 모퉁이에서도 연결부가 닿을 만큼 꺾이지 않는다
    pose, trailer, _ = haul(place_pose(BASE, 'charge'), math.pi + math.radians(25), 'garage_a_back')
    assert turn(pose[2], trailer) < math.radians(2)   # 곧은 길 900 mm 뒤에는 펴진다


@pytest.mark.parametrize('before, pass_by, goal', [('load', 'dock_pass', 'dock'),
                                                    ('charge', 'garage_a_back', 'garage_a'),
                                                    ('charge', 'garage_b_back', 'garage_b')])
def test_backing_puts_the_trailer_in_its_place(before, pass_by, goal):
    start = place_pose(BASE, before)
    pose, trailer, _ = haul(start, start[2], pass_by)
    pose, trailer, note = back_in(pose, trailer, goal)
    assert note == ''
    distance, angle = bed_error(pose, trailer, goal)
    assert distance < 0.02 and angle < math.radians(3)             # 팔이 닿는 것은 트레일러다
    assert turn(pose[2], trailer) < math.radians(30)               # 트럭은 조금 비스듬히 설 수 있다


def test_backing_ends_at_the_end_even_when_it_comes_in_beside_the_line():
    # 끝에서 옆으로 20 mm 비켜 있어도 끝 점을 지나면 멈춘다 (지나서도 밀면 도크의 팔에 닿는다)
    path = [(0.0, 0.0), (0.3, 0.0)]
    hitch, length = RIG
    pose = (0.3 - 0.004 - hitch - length, 0.02, math.pi)              # 트레일러 바퀴 축이 끝 점 4 mm 앞, 옆으로 20 mm
    speed, spin, done, note = Backer(path, *RIG).step(pose, math.pi)
    assert done and note == ''


def test_backing_needs_the_measured_bend():
    # 꺾인 각도를 재지 않고 따라 계산하면, 처음에 0.5 도만 틀려도 뒤로 가는 동안 커져 트레일러가 자리를 벗어난다.
    # ros_truck.py 가 각도를 읽지 못하면 뒤로 가지 않는 이유다
    start = place_pose(BASE, 'charge')
    pose, trailer, _ = haul(start, start[2], 'garage_a_back')
    pose, trailer, _ = back_in(pose, trailer, 'garage_a', guess=math.radians(0.5))
    assert bed_error(pose, trailer, 'garage_a')[0] > 0.1


def test_backing_from_the_road_beside_the_dock_is_given_up():
    # 도크 바로 앞(동쪽 도로)에서는 트레일러가 이미 도크를 지나쳐 있어 들어가지 못한다
    pose = (1.8, 1.06, math.pi / 2)
    _, _, note = back_in(pose, pose[2], 'dock')
    assert note != ''


def test_a_truck_far_from_the_path_is_stopped():
    path = plan(BASE, place_pose(BASE, 'load'), 'dock_pass')
    x, y, yaw = place_pose(BASE, 'load')
    speed, spin, done, note = Follower(path).step((x + 0.2, y, yaw))
    assert (speed, spin, done) == (0.0, 0.0, False) and '벗어' in note


def test_the_last_stretch_is_slow_and_ends_stopped():
    path = plan(BASE, place_pose(BASE, 'wait_load'), 'garage_a_back')[-6:]
    follower = Follower(path)
    x, y = path[0]
    speed, _, done, _ = follower.step((x, y, math.pi))
    assert 0 < speed <= 0.06 and not done
    assert follower.step((path[-1][0], path[-1][1], math.pi)) == (0.0, 0.0, True, '')
