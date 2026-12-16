"""Controller on a kinematic unicycle with perfect lane numbers (no camera, no Gazebo)."""

import math

from loading_lane.follow import FollowParams, LaneFollower
from loading_lane.track import LANES, STRAIGHT_HALF, lane_truth, lane_truth_ahead

AHEAD = 0.22


def lane_curvature(x, y):
    return 0.0 if abs(y) <= STRAIGHT_HALF else 1.0 / LANES[2]


def run(lane=2, start_offset=0.03, start_heading=0.1, delay_steps=3, seconds=80.0, dt=0.05):
    """Drive ccw from the right straight; the lane numbers arrive delay_steps late."""
    r = LANES[lane] - start_offset
    x, y, yaw = r, -0.25, math.pi / 2 + start_heading
    f = LaneFollower(FollowParams())
    queue, worst, t = [], 0.0, 0.0
    while t < seconds:
        truth = lane_truth(x, y, yaw)
        centre, _, _ = lane_truth_ahead(x, y, yaw, AHEAD)
        k = 0.0 if abs(y) <= STRAIGHT_HALF else 1.0 / LANES[lane]
        queue.append({'centre_ahead_m': centre, 'ahead_m': AHEAD,
                      'curvature_1pm': k, 'confidence': 1.0})
        if len(queue) > delay_steps:
            f.update(queue.pop(0), t)
        v, w = f.command(t)
        x += v * math.cos(yaw) * dt
        y += v * math.sin(yaw) * dt
        yaw += w * dt
        t += dt
        if t > 10.0:
            worst = max(worst, abs(truth['offset_m']))
    return worst


def test_settles_and_stays_centred():
    # pure pursuit on the look-ahead: worst at the straight/bend joints, where the
    # look-ahead sees the bend first and it turns a little early (lane 1 ~13 mm, lane 2 ~9 mm)
    assert run(lane=2) < 0.011
    assert run(lane=1) < 0.015


def test_lost_lane_stops():
    f = LaneFollower(FollowParams())
    f.update({'centre_ahead_m': 0.0, 'ahead_m': AHEAD, 'curvature_1pm': 0.0,
              'confidence': 1.0}, 0.0)
    assert f.command(0.1)[0] > 0
    assert f.command(5.0) == (0.0, 0.0) and f.state == 'lost'


def test_jump_to_next_lane_is_ignored():
    f = LaneFollower(FollowParams())
    f.update({'centre_ahead_m': 0.01, 'ahead_m': AHEAD, 'curvature_1pm': 0.0,
              'confidence': 1.0}, 0.0)
    used = f.update({'centre_ahead_m': -0.18, 'ahead_m': AHEAD, 'curvature_1pm': 0.0,
                     'confidence': 0.5}, 0.1)
    assert not used and abs(f.est[0] - 0.01) < 1e-9


def test_start_needs_both_lines_or_agreeing_frames():
    f = LaneFollower(FollowParams())
    one = {'ahead_m': AHEAD, 'curvature_1pm': 0.0, 'confidence': 0.5}
    # a mark taken for a line, then the real lane: no start on the odd frame
    assert not f.update({**one, 'centre_ahead_m': -0.08}, 0.0)
    assert not f.update({**one, 'centre_ahead_m': 0.01}, 0.05)
    assert not f.update({**one, 'centre_ahead_m': 0.012}, 0.1)
    assert f.update({**one, 'centre_ahead_m': 0.011}, 0.15)
    assert abs(f.est[0] - 0.011) < 1e-3
    g = LaneFollower(FollowParams())
    assert g.update({**one, 'centre_ahead_m': 0.02, 'confidence': 1.0}, 0.0)


def test_waits_for_first_frame_after_turning_on():
    f = LaneFollower(FollowParams())
    f.reset(10.0)
    assert f.command(10.05) == (0.0, 0.0) and f.state == 'wait'
    f.update({'centre_ahead_m': 0.0, 'ahead_m': AHEAD, 'curvature_1pm': 0.0,
              'confidence': 1.0}, 10.1)
    assert f.command(10.15)[0] > 0 and f.state == 'follow'
    g = LaneFollower(FollowParams())
    g.reset(10.0)
    assert g.command(11.5) == (0.0, 0.0) and g.state == 'lost'
