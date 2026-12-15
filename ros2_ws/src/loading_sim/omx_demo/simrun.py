"""Run a trained LeRobot policy (ACT) on the Gazebo OMX and count parts it puts in the truck bed.

Observations and actions use exactly the same conversion as simrec.py (the dataset), so the
policy sees what it was trained on. Every 1/30 s of sim time: read both cameras and the
joints -> policy -> joint targets to the arm controller and the gripper.

    source /opt/ros/jazzy/setup.bash; source ~/tinyhaul/ros2_ws/install/setup.bash
    export ROS_DOMAIN_ID=88 GZ_PARTITION=lanetest          # same as the sim (omx_only:=true)
    ~/lerobot/.venv/bin/python simrun.py \
        ~/omx_data/omx1/outputs/train/act_sim_pick_v1/checkpoints/last/pretrained_model --trials 10

One trial: all parts back in the bin (bed empty), arm at HOME, run the policy for --seconds
of sim time, then count the parts in the bed. With --keep the bed is not emptied between
trials (fill-up run: stop when it holds all 5).
A trial is OK when the part nearest the arm (simrec.next_part) is in the bed.
Parts go to random places like in simrec (--fixed: the default layout PART_HOME + jitter).
"""
import argparse
import sys
import time

# LeRobot first: with the system dist-packages on the path (needed below for gz's protobuf),
# its imports would pick up the system scipy, built for numpy 1.x, and fail
from lerobot.policies.act.modeling_act import ACTPolicy  # noqa: E402
from lerobot.policies.factory import make_pre_post_processors  # noqa: E402
from lerobot.policies.utils import prepare_observation_for_inference  # noqa: E402

sys.path.append('/usr/lib/python3/dist-packages')

import numpy as np
import rclpy
import torch
from sensor_msgs.msg import Image

import pickplace as pp
from armio import ARM_JOINTS, PART_HOME, Arm, go
from simrec import CAMERAS, FPS, H, TARGET, TASK, W, from_lerobot, next_part, reset_parts, to_lerobot


class Runner:
    def __init__(self, arm, path, device, chunk=None):
        self.prepare = prepare_observation_for_inference
        self.arm, self.device = arm, torch.device(device)
        self.policy = ACTPolicy.from_pretrained(path)
        self.policy.to(self.device).eval()
        if chunk:                          # predict a new chunk every `chunk` frames (trained: 100)
            self.policy.config.n_action_steps = chunk
        self.pre, self.post = make_pre_post_processors(
            self.policy.config, pretrained_path=path,
            preprocessor_overrides={'device_processor': {'device': device}})
        self.msg = {}
        for cam, topic in CAMERAS.items():
            arm.create_subscription(Image, topic, lambda m, c=cam: self.msg.__setitem__(c, m), 2)
        arm.create_timer(1.0 / FPS, self._tick)
        self.on = False
        self.grip_sent = None
        self.steps = 0

    def start(self):
        self.policy.reset()                # empty the action queue of the last trial
        self.grip_sent, self.steps, self.on = None, 0, True

    def stop(self):
        self.on = False

    def _tick(self):
        if not self.on:
            return
        j = self.arm.joints
        state = [j.get(n, np.nan) for n in ARM_JOINTS + ['gripper_joint_1']]
        if np.isnan(state).any() or len(self.msg) < len(CAMERAS):
            return
        obs = {'observation.state': to_lerobot(state)}
        for cam in CAMERAS:
            m = self.msg[cam]
            obs[f'observation.images.{cam}'] = np.frombuffer(m.data, np.uint8).reshape(H, W, 3).copy()
        with torch.inference_mode():
            batch = self.pre(self.prepare(obs, self.device, TASK, 'omx_follower'))
            action = self.post(self.policy.select_action(batch))
        q = from_lerobot(action.squeeze(0).cpu().numpy())
        self.arm.move(q[:5], 2.0 / FPS)          # short move to the next target, like a teleop stream
        g = float(q[5])
        if self.grip_sent is None or abs(g - self.grip_sent) > 0.02:
            self.arm.gripper(g)
            self.grip_sent = g
        self.steps += 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('policy', help='.../checkpoints/<step>/pretrained_model')
    ap.add_argument('--trials', type=int, default=10)
    ap.add_argument('--seconds', type=float, default=30.0, help='sim time per trial (HOME to HOME demos: ~20 s [추정])')
    ap.add_argument('--jitter', type=float, default=0.003)
    ap.add_argument('--keep', action='store_true', help='do not empty the bed between trials')
    ap.add_argument('--device', default='cuda')
    ap.add_argument('--chunk', type=int, default=None, help='frames run from one prediction (default: as trained, 100)')
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--fixed', action='store_true', help='default layout PART_HOME (+ jitter) instead of random places')
    args = ap.parse_args()
    np.random.seed(args.seed)

    rclpy.init()
    a = Arm()
    r = Runner(a, args.policy, args.device, args.chunk)
    t0 = time.time()
    while len(a.parts.get()) < len(PART_HOME) and time.time() - t0 < 30:
        a.spin_for(0.2)

    ok = 0
    for k in range(args.trials):
        if not args.keep or k == 0:
            layout = reset_parts(a, args.fixed, args.jitter)
            print('parts: ' + ' '.join(f'{n} ({x:.3f},{y:.3f})' for n, (x, y, _) in layout.items()), flush=True)
        a.gripper(pp.GRIP_OPEN)
        pp.go_home(a)
        a.spin_for(0.5)
        before = pp.count_in_bed(a.parts.get())
        want = next_part(a.parts.get())
        if before >= TARGET or want is None:
            print('bed full: stop', flush=True)
            break
        t = time.time()
        r.start()
        a.spin_for(args.seconds)
        r.stop()
        a.spin_for(1.0)                          # let a dropped part settle
        parts = a.parts.get()
        after = pp.count_in_bed(parts)
        moved = [n for n, p in parts.items()
                 if np.hypot(*(p[:2] - np.array(layout[n][:2]))) > 0.01 and not pp.in_bed(p)]
        good = pp.in_bed(parts[want])
        ok += good
        print(f'trial {k}: bed {before} -> {after}, target {want} {"OK" if good else "FAIL"}'
              f'{", knocked out of place: " + ", ".join(moved) if moved else ""}'
              f' ({r.steps} policy steps, wall {time.time() - t:.0f} s)', flush=True)
    print(f'success {ok}/{k + 1}')


if __name__ == '__main__':
    main()
