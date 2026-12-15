"""Detector on floor images rendered from the same pinhole model (no Gazebo, no ROS)."""

import math

import numpy as np
import pytest

from loading_lane.camera import Camera
from loading_lane.detect import LaneDetector
from loading_lane.track import LANES, LINE_RADII, lane_truth, lane_truth_ahead, radial

CAM = Camera().scaled(640, 360)


def render(x, y, yaw, cam=CAM):
    """Grey floor with the three black track lines, seen from a robot at (x, y, yaw)."""
    u, v = np.meshgrid(np.arange(cam.width) + 0.5, np.arange(cam.height) + 0.5)
    xc, yc = (u - cam.cx) / cam.fx, (v - cam.cy) / cam.fy
    c, s = math.cos(cam.tilt), math.sin(cam.tilt)
    down = s + yc * c
    t = np.where(down > 1e-6, cam.cam_z / np.maximum(down, 1e-6), np.inf)
    X = cam.cam_x + t * (c - yc * s)
    Y = -t * xc
    wx = x + X * math.cos(yaw) - Y * math.sin(yaw)
    wy = y + X * math.sin(yaw) + Y * math.cos(yaw)
    img = np.full(u.shape, 200, np.uint8)
    img[~np.isfinite(t)] = 120                       # above the horizon
    straight = np.abs(wy) <= 0.3
    r = np.where(straight, np.abs(wx), np.hypot(wx, wy - np.copysign(0.3, wy)))
    for radius in LINE_RADII:
        img[np.isfinite(t) & (np.abs(r - radius) <= 0.010)] = 30
    return img


AHEAD = LaneDetector(CAM).p.ahead


def check(x, y, yaw, tol_c=0.006, tol_a=math.radians(3)):
    result, _ = LaneDetector(CAM).process(render(x, y, yaw))
    centre, angle, _ = lane_truth_ahead(x, y, yaw, AHEAD)
    assert result['centre_ahead_m'] == pytest.approx(centre, abs=tol_c)
    assert result['angle_ahead_rad'] == pytest.approx(angle, abs=tol_a)
    return result


@pytest.mark.parametrize('x,y,yaw', [
    (0.595, -0.20, math.pi / 2),          # lane 2, right straight, centred
    (0.625, -0.20, math.pi / 2),          # 3 cm right of the centre (outward)
    (0.405, -0.20, math.pi / 2 + 0.15),   # lane 1, turned left
    (-0.595, 0.20, -math.pi / 2 - 0.10),  # lane 2, left straight, driving down
])
def test_straight(x, y, yaw):
    result = check(x, y, yaw)
    truth = lane_truth(x, y, yaw)
    assert result['confidence'] == 1.0
    # on a straight the estimate at the robot is as good as the look-ahead
    assert result['offset_m'] == pytest.approx(truth['offset_m'], abs=0.01)


@pytest.mark.parametrize('lane', [1, 2])
@pytest.mark.parametrize('y', [-0.05, 0.05, 0.15, 0.25])
@pytest.mark.parametrize('dyaw', [-0.15, 0.0, 0.15])
def test_straight_into_curve(lane, y, dyaw):
    """Right straight with the top bend in the camera's range (in Gazebo, one arc fitted to
    straight + bend and extrapolated back to the robot was off by 3-4 cm here)."""
    check(LANES[lane], y, math.pi / 2 + dyaw, tol_a=math.radians(5))


def test_blank_floor():
    result, _ = LaneDetector(CAM).process(np.full((360, 640), 200, np.uint8))
    assert result['confidence'] == 0.0 and result['centre_ahead_m'] is None


def sweep():
    errs, missed = [], 0
    for R in np.arange(0.33, 0.68, 0.02):
        for top in (True, False):
            for dyaw in (-0.25, -0.1, 0.0, 0.1, 0.25):
                x, y = (R * math.cos(0.5), 0.3 + R * math.sin(0.5)) if top else (R, -0.25)
                yaw = radial(x, y)[1] + dyaw
                t = lane_truth_ahead(x, y, yaw, AHEAD)
                if t is None or abs(t[0]) > 0.06:     # look-ahead on a line: lane ambiguous
                    continue
                result, _ = LaneDetector(CAM).process(render(x, y, yaw))
                if result['centre_ahead_m'] is None:
                    missed += 1
                    continue
                errs.append((abs(result['centre_ahead_m'] - t[0]),
                             abs(result['angle_ahead_rad'] - t[1])))
    return np.array(errs), missed


def test_sweep_accuracy():
    """Both lanes, straights and bends, heading +-0.25 rad. Synthetic images: checks the
    geometry, not Gazebo's or the real camera's look."""
    e, missed = sweep()
    assert missed <= 0.05 * (len(e) + missed)
    assert np.median(e[:, 0]) < 0.003 and np.percentile(e[:, 0], 90) < 0.005
    assert np.median(e[:, 1]) < 0.03 and np.percentile(e[:, 1], 90) < math.radians(4)
