"""Record scripted OMX pick-and-place demos in Gazebo as a LeRobot dataset.

The dataset has the same features as a real `lerobot-record` with omx_loading's scripts
(robot_type omx_follower, motors shoulder_pan..gripper `.pos`, cameras top and wrist
640 x 480, 30 fps, the same task sentence), so a real dataset can replace it later.

Run with LeRobot's python after sourcing ROS, with the sim up (omx_only:=true):
    source /opt/ros/jazzy/setup.bash; source ~/tinyhaul/ros2_ws/install/setup.bash
    export ROS_DOMAIN_ID=88 GZ_PARTITION=lanetest      # same as the sim
    ~/lerobot/.venv/bin/python simrec.py --name sim_pick_v1 --episodes 50

Frames are taken every 1/30 s of sim time, so the dataset plays at real speed however
fast or slow the sim runs. Failed demos are thrown away.
[사용자 지정, 2026-12-15 저녁] 5 green parts at random places in the bin each round (armio.
random_layout); one episode = the part nearest the arm, from the crouched start pose (HOME)
into the trailer and back to HOME; the round ends when all 5 are in the bed. --fixed: the
default layout (armio.PART_HOME) with jitter, for tests.
"""
import argparse
import random
import _thread
import sys
import threading
import time
from pathlib import Path

# gz python bindings need the system protobuf; appended last so the venv's packages win
sys.path.append('/usr/lib/python3/dist-packages')

import numpy as np
import rclpy
from control_msgs.msg import JointTrajectoryControllerState
from sensor_msgs.msg import Image

import pickplace as pp
from armio import ARM_JOINTS, ARM_NS, DATA_ROOT, N_PARTS, PART_HOME, Arm, base_dist, go, random_layout

FPS = 30
TASK = 'Pick the cube and place it in the tray'   # = OMX_TASK in omx_loading/scripts/env.sh
MOTORS = ['shoulder_pan', 'shoulder_lift', 'elbow_flex', 'wrist_flex', 'wrist_roll', 'gripper']
CAMERAS = {'top': '/omx1/top_camera/image_raw', 'wrist': '/omx1/wrist_camera/image_raw'}
H, W = 480, 640

TARGET = N_PARTS     # the round ends when all parts are in the bed


def next_part(parts):
    """The part not in the bed yet that is nearest the arm base (None when all are in).
    Spacing rules keep the distances 10 mm apart (armio.MIN_STEP): never a tie."""
    left = [n for n in sorted(PART_HOME) if not pp.in_bed(parts[n])]
    return min(left, key=lambda n: base_dist(parts[n][:2])) if left else None


def to_lerobot(q):
    """Sim joint angles [rad] (joint1..5, gripper_joint_1) -> LeRobot omx_follower units.

    [가정] Factory calibration (omx_follower.calibrate: range 0..4095, no homing offset),
    Dynamixel 2048 = 0 rad and the same sign as the URDF. Body: RANGE_M100_100, gripper:
    RANGE_0_100. The real gripper motor angle is not the sim finger angle [확인 필요].
    """
    raw = 2048 + np.asarray(q, float) * 4096 / (2 * np.pi)
    v = raw / 4095 * 200 - 100
    v[5] = raw[5] / 4095 * 100
    return v.astype(np.float32)


def from_lerobot(v):
    """Inverse of simrec.to_lerobot: LeRobot omx_follower units -> sim joint angles [rad]."""
    v = np.asarray(v, float)
    raw = (v + 100) / 200 * 4095
    raw[5] = v[5] / 100 * 4095
    return (raw - 2048) * 2 * np.pi / 4096


class Recorder:
    """Adds 30 Hz (sim time) sampling to the Arm node; frames go straight into the dataset."""

    def __init__(self, arm, ds):
        self.arm, self.ds = arm, ds
        self.msg = {}
        self.ref = {}
        self.grip_cmd = pp.GRIP_OPEN
        self.on = False
        self.frames = 0
        for cam, topic in CAMERAS.items():
            arm.create_subscription(Image, topic, lambda m, c=cam: self.msg.__setitem__(c, m), 2)
        arm.create_subscription(JointTrajectoryControllerState, f'{ARM_NS}/arm_controller/controller_state',
                                self._ref, 10)
        arm.create_timer(1.0 / FPS, self._tick)
        # the gripper has no command topic: remember what the script asks for
        send = arm.gripper

        def gripper(pos, effort=10.0):
            self.grip_cmd = pos
            send(pos, effort)
        arm.gripper = gripper

    def _ref(self, m):
        self.ref = dict(zip(m.joint_names, m.reference.positions))

    def _tick(self):
        if not self.on:
            return
        j = self.arm.joints
        state = [j.get(n, np.nan) for n in ARM_JOINTS + ['gripper_joint_1']]
        action = [self.ref.get(n, j.get(n, np.nan)) for n in ARM_JOINTS] + [self.grip_cmd]
        if np.isnan(state).any() or len(self.msg) < len(CAMERAS):
            return
        frame = {'observation.state': to_lerobot(state), 'action': to_lerobot(action), 'task': TASK}
        for cam in CAMERAS:
            m = self.msg[cam]
            assert m.encoding == 'rgb8' and (m.height, m.width) == (H, W), (cam, m.encoding)
            frame[f'observation.images.{cam}'] = np.frombuffer(m.data, np.uint8).reshape(H, W, 3).copy()
        self.ds.add_frame(frame)
        self.frames += 1

    def start(self):
        self.frames, self.t0, self.on = 0, self.arm.now(), True

    def stop(self):
        self.on = False
        return self.frames, self.arm.now() - self.t0


def make_dataset(name, root, resume=False):
    from lerobot.datasets.lerobot_dataset import LeRobotDataset
    if resume:     # append to a finalized dataset (LeRobotDataset.resume, as lerobot-record --resume)
        # loading the episodes makes `datasets` try scipy: hide the system dist-packages (its scipy
        # wants numpy 1.x) so the import is skipped, as it is without ROS
        sysdist = '/usr/lib/python3/dist-packages'
        sys.path[:] = [p for p in sys.path if p != sysdist]
        try:
            return LeRobotDataset.resume(f'local/{name}', root=root, image_writer_threads=4 * len(CAMERAS))
        finally:
            sys.path.append(sysdist)
    from lerobot.utils.feature_utils import hw_to_dataset_features
    motors = {f'{m}.pos': float for m in MOTORS}
    cams = {c: (H, W, 3) for c in CAMERAS}
    features = {**hw_to_dataset_features(motors, 'action'),
                **hw_to_dataset_features({**motors, **cams}, 'observation')}
    return LeRobotDataset.create(f'local/{name}', FPS, features, root=root, robot_type='omx_follower',
                                 use_videos=True, image_writer_threads=4 * len(CAMERAS))


def vehicle_moved(a, ref, pos_tol=0.005, ang_tol_deg=2.0):
    """Has the docked Pinky or its trailer moved off `ref` (poses at the start)? Returns a
    message, or '' when they are in place. On 2026-12-15 the Pinky was knocked over between
    rounds and the next demos would have filmed it lying there."""
    now = a.parts.get_vehicles()
    for n, r in ref.items():
        p = now.get(n)
        if p is None:
            return f'{n}: no pose'
        d = np.linalg.norm(p[:3] - r[:3])
        ang = np.degrees(2 * np.arccos(min(1.0, abs(float(np.dot(p[3:], r[3:]))))))
        if d > pos_tol or ang > ang_tol_deg:
            return f'{n} moved {d * 1000:.0f} mm, turned {ang:.1f} deg (now {np.round(p[:3], 3)})'
    return ''


def reset_parts(a, fixed=False, jitter=0.003):
    """All parts back in the bin: at random places (armio.random_layout), or with fixed the
    default layout PART_HOME a few mm off and turned (hexagon: +-30 deg). Returns
    {part: (x, y, yaw)}."""
    if fixed:
        layout = {}
        for n, (x, y) in PART_HOME.items():
            dx, dy = np.random.uniform(-jitter, jitter, 2) if jitter else (0, 0)
            yaw = float(np.random.uniform(-np.pi / 6, np.pi / 6)) if jitter else 0.0
            layout[n] = (x + dx, y + dy, yaw)
    else:
        layout = random_layout()
    for n, (x, y, yaw) in layout.items():
        a.parts.set_pose(n, x, y, pp.PART_Z, yaw)
    a.spin_for(0.5)
    return layout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--name', required=True)
    ap.add_argument('--episodes', type=int, default=2)
    ap.add_argument('--root', default=str(DATA_ROOT / 'sim'))
    ap.add_argument('--jitter', type=float, default=0.003, help='--fixed: part position noise [m]')
    ap.add_argument('--spread', type=float, default=0.0,
                    help='drop point: +- this from the opening centre [m]; 0 = always the centre [사용자 지정, 2026-12-12]')
    ap.add_argument('--seed', type=int, default=0)
    ap.add_argument('--fixed', action='store_true', help='default layout PART_HOME (+ jitter) instead of random places')
    ap.add_argument('--resume', action='store_true',
                    help='append to the existing dataset NAME; --episodes is then the total wanted. '
                         'Use another --seed than before, or the same jitter comes again')
    args = ap.parse_args()
    random.seed(args.seed); np.random.seed(args.seed)

    root = Path(args.root) / args.name
    ds = make_dataset(args.name, root, args.resume)
    rclpy.init()
    a = Arm()
    rec = Recorder(a, ds)
    t0 = time.time()
    while len(a.parts.get()) < len(PART_HOME) and time.time() - t0 < 30:
        a.spin_for(0.2)
    a.gripper(pp.GRIP_OPEN)
    pp.go_home(a)

    # if the sim stops (window closed, crash) sim time freezes and go() would wait forever:
    # interrupt the main thread so the episodes saved so far are still finalized
    def watchdog():
        last, t = a.now(), time.time()
        while True:
            time.sleep(1.0)
            if a.now() != last or not rec.on:   # saving an episode does not spin: sim time looks frozen
                last, t = a.now(), time.time()
            elif time.time() - t > 15:
                print('sim time stopped for 15 s: stopping', flush=True)
                _thread.interrupt_main()
                return
    threading.Thread(target=watchdog, daemon=True).start()

    count = {'saved': 0, 'tried': 0}
    try:
        record(a, ds, rec, args, count)
    except KeyboardInterrupt:
        ds.clear_episode_buffer()
    finally:
        ds.finalize()
    print(f"saved {count['saved']} episodes ({count['tried']} tried) to {root}")


def record(a, ds, rec, args, count):
    """One episode = the part nearest the arm (next_part) from the bin into the bed, HOME to HOME.
    Parts stay in the bed; when it holds TARGET (5) the round ends and the parts go back into
    the bin at new random places (--fixed: the default layout)."""
    count['saved'] = ds.meta.total_episodes if args.resume else 0
    count['tried'] = 0
    left = args.episodes - count['saved']
    print(f"{count['saved']} episodes already in the dataset, {left} to go", flush=True)
    t0 = time.time()
    while not a.parts.get_vehicles().keys() >= set(a.parts.VEHICLES) and time.time() - t0 < 10:
        a.spin_for(0.2)
    ref = a.parts.get_vehicles()        # docked Pinky + trailer as they stand now
    print('vehicles: ' + ', '.join(f'{n} {np.round(p[:3], 3)}' for n, p in ref.items()), flush=True)
    while count['saved'] < args.episodes and count['tried'] < left * 2:
        bad = vehicle_moved(a, ref)
        if bad:
            print(f'STOP before the round reset: {bad}', flush=True)
            return
        layout = reset_parts(a, args.fixed, args.jitter)
        bad = vehicle_moved(a, ref)
        if bad:
            print(f'STOP after the round reset (parts moved back to the bin): {bad}', flush=True)
            return
        print('round: ' + ' '.join(f'{n} ({x:.3f},{y:.3f})' for n, (x, y, _) in layout.items()), flush=True)
        a.gripper(pp.GRIP_OPEN); pp.go_home(a); a.spin_for(0.5)
        while count['saved'] < args.episodes and count['tried'] < left * 2:
            parts = a.parts.get()
            n_bed = pp.count_in_bed(parts)
            name = next_part(parts)
            if n_bed >= TARGET or name is None:
                print(f'bed full ({n_bed}): new round', flush=True)
                break
            off = np.random.uniform(-args.spread, args.spread, 2)
            count['tried'] += 1
            a.spin_for(0.2)          # saving the last episode did not spin: refresh the sim clock first
            t = time.time()
            rec.start()
            try:
                ok = pp.pick_place(a, name, off=off)
            except AssertionError as e:          # no IK solution: skip this one
                print(f'  no reach for {name}: {e}', flush=True)
                ok = False
            n, sim_s = rec.stop()
            print(f"episode {count['saved']}: {name} {'ok' if ok else 'FAIL'}, bed {pp.count_in_bed(a.parts.get())}, "
                  f'{n} frames / {sim_s:.1f} s sim, wall {time.time() - t:.0f} s', flush=True)
            bad = vehicle_moved(a, ref)
            if bad:      # do not keep a demo that filmed the Pinky being knocked about
                print(f'STOP during episode {count["saved"]} ({name}): {bad}; not saved', flush=True)
                ds.clear_episode_buffer()
                return
            if ok and n > 0.9 * sim_s * FPS:
                ds.save_episode()
                count['saved'] += 1
            else:
                ds.clear_episode_buffer()
                x, y, yaw = layout[name]          # a dropped part goes back to its place in the bin
                a.parts.set_pose(name, x, y, pp.PART_Z, yaw)
                a.spin_for(0.5)


if __name__ == '__main__':
    main()
