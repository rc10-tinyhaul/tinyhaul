"""OMX-F kinematics from loading_sim's URDF (omx_f_station.urdf.xacro, ROBOTIS model).

Arm frame = link0 (base). Joints joint1..joint5 in rad.
"""
import numpy as np


def rz(a):
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def ry(a):
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def rx(a):
    c, s = np.cos(a), np.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


# (origin xyz, rotation fn) from the URDF
CHAIN = [
    ((-0.01125, 0, 0.034), rz),
    ((0, 0, 0.0635), ry),
    ((0.0415, 0, 0.11315), ry),
    ((0.162, 0, 0), ry),
    ((0.0287, 0, 0), rx),
]
EE = np.array([0.09193, -0.0016, 0.0])   # end_effector_link in link5


def fk(q, tool=EE):
    """Return (position, rotation) of the tool point in the arm frame."""
    R = np.eye(3)
    p = np.zeros(3)
    for (xyz, rot), a in zip(CHAIN, q):
        p = p + R @ np.array(xyz)
        R = R @ rot(a)
    return p + R @ tool, R


SEEDS = [[0, 0.3, 0.3, 1.0, 0], [0, 0.0, 0.0, 1.5, 0], [0, 0.5, -0.5, 1.5, 0], [0, -0.3, 0.6, 1.2, 0]]


def ik_down(target, yaw=0.0, q0=None, tool=EE, iters=200):
    """Like _ik_down, retrying from several seeds; best solution."""
    best = None
    for seed in ([q0] if q0 is not None else []) + SEEDS:
        q, e = _ik_down(target, yaw, seed, tool, iters)
        if best is None or e < best[1]:
            best = (q, e)
        if e < 1e-4:
            break
    return best


def _ik_down(target, yaw=0.0, q0=None, tool=EE, iters=200):
    """Joint angles putting `tool` at `target` with the gripper pointing straight
    down (link5 x = -z) and the fingers' closing direction rotated by `yaw`
    about the vertical. Damped least squares; returns (q, error_m)."""
    q = np.array(q0 if q0 is not None else [0, 0.3, 0.3, 1.0, 0], float)
    q[0] = np.arctan2(target[1], target[0] + 0.01125)
    for _ in range(iters):
        e = residual(q, target, yaw, tool)
        if np.linalg.norm(e) < 1e-6:
            break
        J = np.zeros((len(e), 5))
        for i in range(5):
            dq = np.zeros(5)
            dq[i] = 1e-6
            J[:, i] = (residual(q + dq, target, yaw, tool) - e) / 1e-6
        q -= np.linalg.solve(J.T @ J + 1e-6 * np.eye(5), J.T @ e)
    q = (q + np.pi) % (2 * np.pi) - np.pi          # wrap to [-pi, pi)
    p, _ = fk(q, tool)
    return q, float(np.linalg.norm(p - target))


def residual(q, target, yaw, tool):
    p, R = fk(q, tool)
    x_axis = R[:, 0]                       # gripper pointing direction
    y_axis = R[:, 1]                       # finger closing direction
    want_y = np.array([-np.sin(yaw), np.cos(yaw), 0])
    return np.concatenate([p - target, 0.3 * (x_axis - [0, 0, -1]),
                           [0.3 * (1 - y_axis @ want_y)]])


def ik_tilt(target, tilt, q0=None, tool=EE, iters=200, roll=0.0):
    """Like ik_down, but the gripper leans `tilt` rad from straight down, its tip pointing
    away from the base (more reach low over a far target). No finger yaw: joint5 is held
    at `roll` (the part is already in the hand). Returns (q, error_m)."""
    r = np.array([target[0] + 0.01125, target[1], 0.0])
    want = np.array([0, 0, -np.cos(tilt)]) + np.sin(tilt) * r / np.linalg.norm(r)

    def res(q):
        p, R = fk(q, tool)
        return np.concatenate([p - target, 0.3 * (R[:, 0] - want), [0.3 * (q[4] - roll)]])
    best = None
    for seed in ([q0] if q0 is not None else []) + SEEDS:
        q = np.array(seed, float)
        q[0] = np.arctan2(target[1], target[0] + 0.01125)
        for _ in range(iters):
            e = res(q)
            if np.linalg.norm(e) < 1e-7:
                break
            J = np.zeros((len(e), 5))
            for i in range(5):
                dq = np.zeros(5)
                dq[i] = 1e-6
                J[:, i] = (res(q + dq) - e) / 1e-6
            q -= np.linalg.solve(J.T @ J + 1e-6 * np.eye(5), J.T @ e)
        q = (q + np.pi) % (2 * np.pi) - np.pi
        err = float(np.linalg.norm(fk(q, tool)[0] - target))
        if best is None or err < best[1]:
            best = (q, err)
        if err < 1e-4:
            break
    return best


if __name__ == '__main__':
    for t in [(0.07, -0.19, 0.06), (0.155, 0.165, 0.12), (0.2, 0, 0.05)]:
        q, err = ik_down(np.array(t))
        p, R = fk(q)
        print(t, np.round(q, 3), f'err {err*1000:.2f} mm', 'x', np.round(R[:, 0], 3))
