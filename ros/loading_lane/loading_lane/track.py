"""True lane position from a known pose (sim ground truth). No ROS here.

Arena frame (loading_bringup/maps/area_map.yaml, same as the Gazebo world):
origin = track centre, +x right, +y up. The track is a stadium: straights at
x = +-R for |y| <= 0.3, half circles around (0, +-0.3). [문서]
"""

import math

STRAIGHT_HALF = 0.300                   # [문서] straight_mm 600 / 2
LINE_RADII = (0.310, 0.500, 0.690)      # [문서]
LANES = {1: 0.405, 2: 0.595}            # [문서] lane centre radius


def wrap(a):
    return math.atan2(math.sin(a), math.cos(a))


def radial(x, y):
    """(distance from the track's centre line, ccw tangent direction) at a point."""
    if abs(y) <= STRAIGHT_HALF:
        return abs(x), (math.pi / 2 if x >= 0 else -math.pi / 2)
    cy = math.copysign(STRAIGHT_HALF, y)
    return math.hypot(x, y - cy), math.atan2(y - cy, x) + math.pi / 2


def lane_truth(x, y, yaw):
    """Same fields as the detector, measured from the pose. None outside the track.

    The driving direction (ccw or cw) is taken from the robot's heading, so the
    signs match the detector: offset + = robot left of the lane centre.
    """
    r, tangent = radial(x, y)
    if not LINE_RADII[0] - 0.05 <= r <= LINE_RADII[-1] + 0.05:
        return None
    ccw = abs(wrap(yaw - tangent)) <= math.pi / 2
    if not ccw:
        tangent += math.pi
    lane = min(LANES, key=lambda k: abs(LANES[k] - r))
    inward = LANES[lane] - r            # + = robot nearer the centre than the lane centre
    offset = inward if ccw else -inward   # left of travel = inward when ccw
    return {'lane': lane, 'offset_m': offset, 'heading_rad': wrap(yaw - tangent), 'radius_m': r}


def lane_truth_ahead(x, y, yaw, ahead):
    """True lane centre at the detector's look-ahead point (robot frame): (centre_m, angle_rad),
    or None off the track. centre_m + = lane centre left of the robot's heading line."""
    px, py = x + ahead * math.cos(yaw), y + ahead * math.sin(yaw)
    t = lane_truth(px, py, yaw)
    if t is None:
        return None
    return -t['offset_m'] / math.cos(t['heading_rad']), -t['heading_rad'], t['lane']


# ---- footprint vs lines (sim scoring)
PINKY_BOX = (-0.07, 0.07, -0.065, 0.065)     # [문서] Pinky 140 x 130 mm around base_footprint [가정 centred]
TRAILER_BOX = (-0.085, 0.085, -0.035, 0.035)  # loading_sim models/trailer.sdf body box (170 x 70), around the body link
HALF_LINE = 0.010                            # [문서] line width 20 mm


def box_points(pose, box, n=6):
    """Points along the edges of a box (x0, x1, y0, y1) placed at pose (x, y, yaw)."""
    x, y, yaw = pose
    x0, x1, y0, y1 = box
    c, s = math.cos(yaw), math.sin(yaw)
    pts = []
    for i in range(n + 1):
        a = i / n
        for bx, by in ((x0 + a * (x1 - x0), y0), (x0 + a * (x1 - x0), y1),
                       (x0, y0 + a * (y1 - y0)), (x1, y0 + a * (y1 - y0))):
            pts.append((x + c * bx - s * by, y + s * bx + c * by))
    return pts


def clearance(points, lane):
    """Smallest gap [m] between the points and the two lines of a lane (< 0 = touching or over).
    Returns (inner_gap, outer_gap)."""
    rs = [radial(px, py)[0] for px, py in points]
    r_in, r_out = LINE_RADII[lane - 1], LINE_RADII[lane]     # lane 1: 0.31 / 0.50, lane 2: 0.50 / 0.69
    return min(rs) - (r_in + HALF_LINE), (r_out - HALF_LINE) - max(rs)
