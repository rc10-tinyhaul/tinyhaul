"""Pinky front camera as a pinhole looking at a flat floor.

Robot frame: x ahead, y left, z up, origin = base_footprint (between the wheels,
on the floor). The camera sits at (cam_x, 0, cam_z) and is pitched down by tilt.

Default mount from pinky_description (pinky.urdf.xacro, cam_tilt_deg 8):
    base_link            0.028 above base_footprint
    front_camera_mount   (0.020, 0, 0.0495) from base_link, pitched cam_tilt_deg
    front_camera_link    (0.015, 0, -0.0121) in the mount frame
which puts the lens at about x 0.033, z 0.063 [문서, sim URDF]. The real mount
and tilt are [확인 필요].
"""

import math
from dataclasses import dataclass

import numpy as np

SIM_TILT_DEG = 8.0


def mount_pose(tilt_deg=SIM_TILT_DEG):
    """(cam_x, cam_z) of front_camera_link for a given mount tilt, from the URDF chain."""
    t = math.radians(tilt_deg)
    dx, dz = 0.015, -0.0121
    x = 0.020 + dx * math.cos(t) + dz * math.sin(t)
    z = 0.028 + 0.0495 - dx * math.sin(t) + dz * math.cos(t)
    return x, z


@dataclass
class Camera:
    width: int = 1280
    height: int = 720
    hfov: float = 1.1519            # rad, pinky_gz urdf
    cam_x: float = mount_pose()[0]
    cam_z: float = mount_pose()[1]
    tilt: float = math.radians(SIM_TILT_DEG)   # rad, + = looking down
    fx: float = 0.0                 # 0 -> from hfov
    fy: float = 0.0
    cx: float = 0.0
    cy: float = 0.0

    def __post_init__(self):
        if not self.fx:
            self.fx = (self.width / 2.0) / math.tan(self.hfov / 2.0)
        if not self.fy:
            self.fy = self.fx
        if not self.cx:
            self.cx = self.width / 2.0
        if not self.cy:
            self.cy = self.height / 2.0

    def scaled(self, width, height):
        """Same camera for an image resized to width x height."""
        sx, sy = width / self.width, height / self.height
        return Camera(width, height, self.hfov, self.cam_x, self.cam_z, self.tilt,
                      self.fx * sx, self.fy * sy, self.cx * sx, self.cy * sy)

    def project(self, X, Y):
        """Floor points (robot frame, arrays) -> pixel (u, v) and a mask of points in front."""
        X = np.asarray(X, dtype=np.float64)
        Y = np.asarray(Y, dtype=np.float64)
        c, s = math.cos(self.tilt), math.sin(self.tilt)
        dx, dz = X - self.cam_x, -self.cam_z
        zc = dx * c - dz * s            # along the optical axis
        xc = -Y                         # image right = robot right
        yc = -(dx * s + dz * c)         # image down
        front = zc > 1e-3
        zc = np.where(front, zc, 1.0)
        u = self.fx * xc / zc + self.cx
        v = self.fy * yc / zc + self.cy
        return u, v, front


@dataclass
class Grid:
    """Bird's-eye grid on the floor. Row 0 = farthest, column 0 = leftmost."""
    x_min: float = 0.12
    x_max: float = 0.50
    y_max: float = 0.30
    step: float = 0.005

    @property
    def xs(self):
        n = int(round((self.x_max - self.x_min) / self.step)) + 1
        return self.x_max - np.arange(n) * self.step

    @property
    def ys(self):
        n = int(round(2 * self.y_max / self.step)) + 1
        return self.y_max - np.arange(n) * self.step


def birdseye_maps(camera, grid):
    """cv2.remap maps (float32) and a validity mask for the grid."""
    X, Y = np.meshgrid(grid.xs, grid.ys, indexing='ij')
    u, v, front = camera.project(X, Y)
    valid = front & (u >= 0) & (u <= camera.width - 1) & (v >= 0) & (v <= camera.height - 1)
    map_u = np.where(valid, u, -1).astype(np.float32)
    map_v = np.where(valid, v, -1).astype(np.float32)
    return map_u, map_v, valid
