"""Station layout and robot outlines for the 2D viewer (metres, base frame).

Base frame = loading_sim/config/base.yaml: origin at the south-west corner of the board, +x east,
+y north. Places are read from that file (the world, the Nav2 map and the floor drawing are
generated from it by scripts/make_base.py), so a changed measurement is edited there only.
Which place each Pinky starts from is in loading_sim/config/robots/<name>.yaml.
"""

import math
import os

import yaml
from ament_index_python.packages import get_package_share_directory

_CONFIG = os.path.join(get_package_share_directory('loading_sim'), 'config')
with open(os.path.join(_CONFIG, 'base.yaml')) as _f:
    BASE = yaml.safe_load(_f)


def _pose(p):
    """[x mm, y mm, yaw deg] -> (x m, y m, yaw rad)."""
    return (p[0] / 1000.0, p[1] / 1000.0, math.radians(p[2]))


def _box(d):
    """{x: [a, b], y: [c, d]} in mm -> (x min, x max, y min, y max) in m."""
    return (d['x'][0] / 1000.0, d['x'][1] / 1000.0, d['y'][0] / 1000.0, d['y'][1] / 1000.0)


def _start(robot):
    with open(os.path.join(_CONFIG, 'robots', f'{robot}.yaml')) as f:
        return _pose(BASE['places'][yaml.safe_load(f)['place']])


_LOAD, _PLACES = BASE['stations']['load'], BASE['places']
AREA = (0.0, BASE['board']['width'] / 1000.0, 0.0, BASE['board']['height'] / 1000.0)   # the board
MAP_SVG = ('loading_bringup', 'maps/base.svg')   # (package, path in its share dir): floor drawing
DOCK_BOX = _box(_LOAD['zone'])              # loading stop zone: x min, x max, y min, y max
BIN = (*(v / 1000.0 for v in _LOAD['supply_bin']['centre']),
       *(v / 1000.0 for v in _LOAD['supply_bin']['size']))     # centre x, y, outer size x, y
ARM_BASE = _pose(_LOAD['arm'])              # x, y, yaw: omx1 at the loading station
ARM2_BASE = _pose(BASE['stations']['unload']['arm'])   # omx2 behind the dock, facing -x

# Pinkies that pull a trailer (both trucks). Real mode has no
# trailer sensor, so the viewer draws it straight behind the Pinky as an estimate.
TRUCKS = {'pinky1', 'pinky2'}
PINKY_HITCH_X = BASE['truck']['hitch'] / 1000.0   # hitch behind the Pinky axle (loading_sim HITCH_X)
# trailer body centre when the truck stands at the loading stop (bed 0.215 m behind the axle)
DOCK = (_PLACES['load'][0] / 1000.0 + BASE['truck']['bed_centre'] / 1000.0 * math.cos(_pose(_PLACES['load'])[2]),
        _PLACES['load'][1] / 1000.0 + BASE['truck']['bed_centre'] / 1000.0 * math.sin(_pose(_PLACES['load'])[2]))

# Start poses (x, y, yaw): each Pinky's garage bay.
# Used in real mode, where only odometry is known, and as the Nav2 initial pose.
PINKY_START = {name: _start(name) for name in ('pinky1', 'pinky2')}

# Pinky body outline in base_footprint (collision mesh bounds)
PINKY_BODY = (-0.0745, 0.0387, -0.045, 0.045)   # x min, x max, y min, y max
PINKY_WHEEL = (0.028, 0.0478)                    # radius, y offset

# Trailer (models/trailer.sdf): body frame = bed centre, hitch at +0.125 in x
TRAILER_SIZE = (0.170, 0.070)               # body length, width
TRAILER_OPEN = (-0.080, 0.015, 0.030)       # top opening (inside): x min, x max, half width; lid over the front 70 mm
TRAILER_HITCH_X = 0.125

PART_RADIUS = 0.0058                         # hexagon circumradius (10 mm across flats)

# OMX-F kinematics (open_manipulator_description omx_f), arm plane (r, z)
OMX_J1 = (-0.01125, 0.034)                   # joint1 x offset, height
OMX_LINKS = [                                # (dr, dz) from each pitch joint
    (0.0, 0.0635),        # joint1 -> joint2 (before pitch)
    (0.0415, 0.11315),    # joint2 -> joint3
    (0.162, 0.0),         # joint3 -> joint4
    (0.0287, 0.0),        # joint4 -> joint5
    (0.09193, 0.0),       # joint5 -> end effector
]


# Nav2 destinations (base = map frame, m, rad) for the panel's 목적지 list. The dock and the garage
# bays are entered in reverse, so the list has the road places in front of them instead.
NAV_PLACES = {
    '적재소 (정차 구역)': _pose(_PLACES['load']),
    '적재소 앞 대기선': _pose(_PLACES['wait_load']),
    '하역장 도크 앞 (후진 시작 자리)': _pose(_PLACES['dock_pass']),
    '도크 앞 대기선 (가운데 도로)': _pose(_PLACES['wait_dock_mid']),
    '도크 앞 대기선 (동쪽 도로)': _pose(_PLACES['wait_dock_south']),
    '충전 자리': _pose(_PLACES['charge']),
    '차고 A 앞': _pose(_PLACES['garage_a_road']),
    '차고 B 앞': _pose(_PLACES['garage_b_road']),
    '출발 위치': None,                      # PINKY_START of that robot
}
