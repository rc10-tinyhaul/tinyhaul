"""Station layout and robot outlines for the 2D viewer (metres, arena frame).

Arena frame = loading_bringup/maps/area_map.yaml: origin at the track centre,
+x right, +y up on the drawing. The drawing covers x -1.2..0.8, y -1.0..1.0.

[가정] station values. Keep in sync with loading_sim:
    config/robots/*.yaml               robot places (pose)
    launch/loading_station.launch.py  DOCK
    worlds/loading_station.sdf        supply_bin, arena_floor
"""

import math

AREA = (-1.2, 0.8, -1.0, 1.0)               # floor drawing: x min, x max, y min, y max
MAP_SVG = ('loading_bringup', 'maps/area_map.svg')   # (package, path in its share dir)
DOCK_BOX = (-1.09, -0.90, -0.375, -0.025)   # fuel zone = truck dock: x min, x max, y min, y max
DOCK = (-0.995, -0.115)                     # bed centre when docked, truck facing -y
BIN = (-1.175, -0.093, 0.17, 0.22)           # centre x, y, outer size x, y
ARM_BASE = (-1.15, -0.28, 0.0)              # x, y, yaw
ARM2_BASE = (-1.15, 0.55, 0.0)              # second OMX (/omx2), loading_sim omx2:=true: bracket line end, facing +x

# Pinkies that pull a trailer (area_map.yaml: T10 -> pinky1). Real mode has no
# trailer sensor, so the viewer draws it straight behind the Pinky as an estimate.
TRUCKS = {'pinky1'}
PINKY_HITCH_X = -0.090                       # hitch behind the Pinky axle (loading_sim HITCH_X)

# Start poses (x, y, yaw): parking slots from area_map.yaml (T10 -> P_DN, T00 -> P_UP).
# Used in real mode, where only odometry is known.
PINKY_START = {
    'pinky1': (0.0, -0.245, -math.pi / 2),
    'pinky2': (0.0, 0.162, math.pi / 2),
}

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


# Nav2 destinations (arena = map frame, m, rad) for the panel's 목적지 list.
# 적재 위치: bed centre on DOCK with the truck facing -y (bed 0.18 m behind the axle).
NAV_PLACES = {
    '적재 위치 (적재구역)': (DOCK[0], DOCK[1] - 0.18, -math.pi / 2),
    '적재구역 앞 (파란 선 위)': (DOCK[0], 0.20, -math.pi / 2),
    '1번 트랙 오른쪽': (0.405, 0.0, math.pi / 2),
    '2번 트랙 오른쪽': (0.595, 0.0, math.pi / 2),
    '2번 트랙 왼쪽': (-0.595, 0.0, -math.pi / 2),
    '출발 위치': None,                      # PINKY_START of that robot
}
