"""Scripted pick (from bin) and place (into the docked truck bed) test."""
import sys, time, numpy as np, rclpy
from armio import Arm, ARM_BASE, ARM_JOINTS, BIN_CENTRE, PART_HOME, go, part_yaw
from armio import DOCK as _DOCK
from omx_kin import ik_down, ik_tilt

DOCK = np.array(_DOCK)   # truck_bed body centre at the loading stop (config/base.yaml; facing -y: its front/lid toward -y)
BED_FLOOR = 0.040   # truck_bed floor above the ground (models/truck_bed, 2026-12-12)
RIM_TOP = 0.085
BED_HALF = (0.030, 0.080)   # inner 60 (world x) x 160 (world y) around DOCK
OPENING = DOCK + np.array([0.0, 0.0325])   # centre of the top opening (rear 100 mm; lid over the front 70)
# [계산] the opening centre is 251 mm from the arm base; straight down the arm reaches it only below
# ~90 mm, nearly straight-armed. So the drop leans the gripper DROP_TILT outward (tip away from the
# base, its body over the lid side): solved to 0.1-0.2 mm at 95-130 mm [사용자 지정, 2026-12-12].
DROP_TILT = np.radians(20)
# tool point above the rim: arrive at 130 (the carry height), open at 120 [사용자 지정, 2026-12-15:
# release above the opening; at 95 mm the tilted fingers went into it]
DROP_ABOVE, RELEASE_ABOVE = 0.045, 0.035
# Carry [사용자 지정, 2026-12-15]: lift straight up to CARRY_Z, then the shortest way (a straight
# line in xy at that height) to over the opening. One joint move from the bin to the drop sagged
# low and the gripper knocked the docked Pinky + trailer (moved 93 mm, turned 50 deg).
CARRY_Z = RIM_TOP + 0.045
CARRY_STEPS = 8
PART_Z = 0.011      # centre of the 10 mm tall part resting on the bin floor (floor at 0.006)
import os
GRIP_CLOSE = float(os.environ.get('GRIP_CLOSE', 0.05))   # 10 mm part: 0.10 missed it, 0.0 flung it on release; 0.03-0.07 clean (2026-12-15)
GRIP_RELEASE = float(os.environ.get('GRIP_RELEASE', 0.4))  # 1.0 flung the part out
# 0.0 (full close) drives the fingers into the 2 g part and it sticks on release; 0.05 releases late; 0.10 clean
GRIP_OPEN = 0.4   # rad: fingertips ~49 mm apart. 0.5 hit the bin wall (32 mm from edge parts); 1.1 swings them 65 mm out
# [사용자 지정, 2026-12-15] Start/rest pose = the real arm's default: ROBOTIS omx_f "home"
# (open_manipulator_moveit_config/config/omx_f/omx_f.srdf): facing forward, folded down on the
# base; tool point 38 mm ahead, 18 mm up [계산]. The arm leaves and returns to it on the bin side:
# it turns folded (compact, near the base), then unfolds to TRAVEL over the bin, never over the Pinky.
HOME = [0.0, -1.57, 1.57, 1.57, 0.0]
# Folded-up shape the arm swings round in: tool ~132 mm out, 285 mm up [계산]
TRAVEL = [0.0, -1.0, 0.1, 1.2, 0.0]
SIDE_J1 = float(np.arctan2(BIN_CENTRE[1] - ARM_BASE[1], BIN_CENTRE[0] - ARM_BASE[0]))   # joint1 facing the bin (~97 deg)

def ik(c, z, yaw=0.0, q0=None):
    """Fingers close across two flats of the hexagon at part yaw `yaw` (vertices on the
    part's x axis, so across-flats = part y, then every 60 deg). Only the diagonal ones
    (+-60, +-120 deg): along the bin's rows the open fingers hit the next part (50 mm).
    Of those, the one that turns the wrist least."""
    yaws = [yaw + k * np.pi / 3 for k in (-2, -1, 1, 2)]
    sols = [ik_down(np.array([c[0], c[1], z]), yaw=y, q0=q0) for y in yaws]
    sols = [(q, e) for q, e in sols if e < 3e-3]
    assert sols, (c, z)
    if q0 is not None:   # stay on the same branch as the pose above (a flipped elbow got stuck)
        return min(sols, key=lambda s: np.linalg.norm(s[0] - q0))[0]
    return min(sols, key=lambda s: abs(s[0][4]))[0]

def over_part(c, qa):
    """Straight over the part at CARRY_Z, wrist as at the approach qa (lean only if needed)."""
    for tilt in np.arange(0.0, np.radians(45), np.radians(5)):
        q, e = ik_tilt(np.array([c[0], c[1], CARRY_Z]), tilt, q0=qa, roll=qa[4])
        if e < 2e-3:
            return q
    raise AssertionError(('over part', c))


def carry_path(c, b, qd):
    """Joint waypoints from straight over the part `c` to straight over the drop `b` (arm frame),
    all at CARRY_Z, on the straight line between them [사용자 지정, 2026-12-15]: lift with the arm
    as it is, then the shortest way across. The wrist (joint5) stays at the grasp angle all the
    way. The bin sits on the trailer's side of the arm, so the line keeps ~190 mm off the base
    (with the bin on the far side it passed ~50 mm over it and folded the arm).
    The lean goes 0 -> DROP_TILT (more where a far point needs it)."""
    qs, q0 = [], qd
    for s in np.linspace(0, 1, CARRY_STEPS + 1):
        xy = (1 - s) * c[:2] + s * b[:2]
        for tilt in np.arange(s * DROP_TILT, np.radians(45), np.radians(5)):
            q, e = ik_tilt(np.array([xy[0], xy[1], CARRY_Z]), tilt, q0=q0, roll=qd[4])
            if e < 2e-3:
                break
        assert e < 2e-3, (xy, e)
        qs.append(q); q0 = q
    return qs


def high_turn(q_from, j1):
    """TRAVEL's folded-up shape turned to joint1 = j1: swings round at ~285 mm, over everything."""
    q = np.array(TRAVEL, float)
    q[0] = j1
    return q


def rest_at(j1):
    """HOME's folded-down shape turned to joint1 = j1 (compact, all within ~40 mm of the base)."""
    q = np.array(HOME, float)
    q[0] = j1
    return q


def home_path(q):
    """From q back to HOME: fold up where the arm points, swing to the bin side, fold down, face front."""
    return [high_turn(q, q[0]), high_turn(q, SIDE_J1), rest_at(SIDE_J1), np.array(HOME, float)]


def go_home(a, sec=4.0):
    """To HOME without sweeping low or over the Pinky. Already folded down near HOME (spawn, or
    the end of the last pick; joints sag a few degrees): straight there, no unfolding up first
    [사용자 지정, 2026-12-15: "처음 팔을 다 폈다가 다시 웅크리는 건 제거"]."""
    q = a.q()
    err = np.abs(np.degrees(q - np.array(HOME)))
    if np.all(err < 2.0):
        return
    if np.all(err < 20.0):
        go(a, np.array(HOME, float), sec=1.0)
        return
    go_path(a, home_path(q), sec)


def go_path(a, qs, sec):
    """One trajectory through all of qs in `sec`, then wait to arrive at the last."""
    from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint
    from builtin_interfaces.msg import Duration
    t = JointTrajectory(); t.joint_names = ARM_JOINTS
    for i, q in enumerate(qs, 1):
        p = JointTrajectoryPoint(); p.positions = [float(v) for v in q]
        ts = sec * i / len(qs)
        p.time_from_start = Duration(sec=int(ts), nanosec=int((ts % 1) * 1e9))
        t.points.append(p)
    a.pub.publish(t)
    go(a, qs[-1], sec=sec, timeout=sec + 8.0, resend=False)


def in_bed(p):
    return (abs(p[0] - DOCK[0]) < BED_HALF[0] and abs(p[1] - DOCK[1]) < BED_HALF[1]
            and BED_FLOOR < p[2] < RIM_TOP + 0.03)


def count_in_bed(parts):
    """How many parts are in the bed (sim: from Gazebo poses)."""
    return sum(in_bed(p) for p in parts.values())


def pick_place(a, name, slot=0, off=None):
    """off: (dx, dy) from the opening centre to drop at; default the centre (slot unused)."""
    p = a.parts.get()[name]; c = p[:3] - ARM_BASE
    a.gripper(GRIP_OPEN); go_home(a)
    yaw = part_yaw(p)
    for up in (0.08, 0.06, 0.045):          # far corner parts: a lower approach is still reachable
        try:
            qa = ik(c, c[2] + up, yaw)
            break
        except AssertionError:
            if up == 0.045:
                raise
    # [사용자 지정, 2026-12-15] out of HOME: turn folded down to face the part, rise straight to
    # CARRY_Z over it, then down to the approach. No unfolding up to TRAVEL first ("다 폈다가 다시
    # 웅크리는 건 제거"): the joint-space rise keeps the tool >= 88 mm over the bin (walls 11 mm,
    # parts 10 mm) once it is 90 mm out from the base, for all six greens [계산]
    q_over = over_part(c, qa)
    go_path(a, [rest_at(qa[0]), q_over, qa], 3.0)
    qd = ik(c, c[2], yaw, q0=qa); go(a, qd)
    a.spin_for(0.3)
    ee = a.ee_world()
    print(f'  down: ee - part = {np.round((ee + ARM_BASE - p[:3]) * 1000, 1)} mm, part yaw {np.degrees(yaw):.0f} deg')
    a.gripper(GRIP_CLOSE); a.spin_for(1.5)
    print(f'  closed: gripper {a.joints.get("gripper_joint_1", 0):.2f}, part z {a.parts.get()[name][2]:.3f}, xy shift {np.hypot(*(a.parts.get()[name][:2]-p[:2]))*1000:.0f} mm')
    b = np.array([OPENING[0], OPENING[1], 0]) - ARM_BASE
    if off is not None:
        b[:2] += off
    path = carry_path(c, b, qd)
    go_path(a, path[:1], 1.0)            # straight up
    print(f'  lifted: part z {a.parts.get()[name][2]:.3f}')
    go_path(a, path[1:], 2.0)            # along the line at CARRY_Z
    qb, e1 = ik_tilt(np.array([b[0], b[1], RIM_TOP + DROP_ABOVE]), DROP_TILT, q0=path[-1], roll=qd[4])
    qbd, e2 = ik_tilt(np.array([b[0], b[1], RIM_TOP + RELEASE_ABOVE]), DROP_TILT, q0=qb, roll=qd[4])
    assert max(e1, e2) < 3e-3, (b, e1, e2)
    go(a, qb); go(a, qbd)
    print(f'  over bed: part z {a.parts.get()[name][2]:.3f}')
    a.gripper(GRIP_RELEASE); a.spin_for(1.0)
    print(f'  opened: gripper {a.joints.get("gripper_joint_1", 0):.2f}, part z {a.parts.get()[name][2]:.3f}')
    go(a, qb)
    go_path(a, home_path(qb), 4.0)   # fold up over the opening, swing to the bin side, fold down
    a.spin_for(1.0)
    e = a.parts.get()[name]
    d = np.hypot(e[0] - DOCK[0], e[1] - DOCK[1])
    ok = in_bed(e)
    print(f'{name}: end ({e[0]:.3f},{e[1]:.3f},{e[2]:.3f}) dist to bed centre {d*1000:.0f} mm ->', 'IN BED' if ok else 'MISS')
    return ok

def main():
    rclpy.init(); a = Arm()
    t0 = time.time()
    while len(a.parts.get()) < len(PART_HOME) and time.time() - t0 < 30:
        a.spin_for(0.2)
    for n, (x, y) in PART_HOME.items():
        a.parts.set_pose(n, x, y, PART_Z)
    a.spin_for(1.0)
    a.gripper(GRIP_OPEN); go_home(a); a.spin_for(1.0)   # settle before the first episode
    names = sys.argv[1:] or sorted(PART_HOME)
    ok = 0
    for i, n in enumerate(names):
        t = time.time(); ok += pick_place(a, n, i); print(f'  wall {time.time()-t:.0f} s')
        a.parts.set_pose(n, *PART_HOME[n], PART_Z)      # empty the bed: part back to its default place
    print(f'success {ok}/{len(names)}')

if __name__ == '__main__':
    main()
