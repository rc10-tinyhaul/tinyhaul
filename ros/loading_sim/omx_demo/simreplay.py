"""Replay a recorded episode's actions on the Gazebo OMX through simrun's control path.

Checks the path dataset action -> from_lerobot -> arm/gripper commands without a policy:
if the replay puts the part in the bed, the path is fine and failures come from the policy.

    ~/lerobot/.venv/bin/python simreplay.py sim_pick_v1 0
Actions are read first in a separate process: the dataset code imports scipy lazily, and with
the system dist-packages on the path (for gz) it would get the system scipy built for numpy 1.x.
Only episode 0 of a recording starts from a known scene (seed 0 layout, empty bed; a --fixed
recording needs reset_parts(a, True) here).
"""
import subprocess
import sys
from pathlib import Path

READ = """
import sys, numpy as np
from pathlib import Path
from lerobot.datasets.lerobot_dataset import LeRobotDataset
name, ep, out, root = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]
ds = LeRobotDataset(f'local/{name}', root=Path(root) / name, episodes=[ep])
np.save(out, np.stack([ds.hf_dataset[i]['action'].numpy() for i in range(len(ds.hf_dataset))]))
"""

sys.path.append('/usr/lib/python3/dist-packages')

import numpy as np  # noqa: E402
import rclpy  # noqa: E402

import pickplace as pp  # noqa: E402
from armio import DATA_ROOT, PART_HOME, Arm, go  # noqa: E402
from simrec import FPS, from_lerobot, reset_parts  # noqa: E402


def main():
    name, ep = sys.argv[1], int(sys.argv[2])
    out = str(DATA_ROOT / 'outputs' / 'eval' / f'replay_{name}_{ep}.npy')
    subprocess.run([sys.executable, '-c', READ, name, str(ep), out, str(DATA_ROOT / 'sim')], check=True,
                   env={k: v for k, v in __import__('os').environ.items() if k != 'PYTHONPATH'})
    actions = np.load(out)
    print(f'episode {ep}: {len(actions)} frames')

    rclpy.init()
    a = Arm()
    while len(a.parts.get()) < len(PART_HOME):
        a.spin_for(0.2)
    np.random.seed(0)                      # simrec's seed: the first reset_parts gives the same scene
    reset_parts(a)                         # random places, as simrec's first round (no --fixed)
    a.gripper(pp.GRIP_OPEN)
    pp.go_home(a)
    a.spin_for(0.5)

    state = {'k': 0, 'grip': None}

    def tick():
        k = state['k']
        if k >= len(actions):
            return
        q = from_lerobot(actions[k])
        a.move(q[:5], 2.0 / FPS)
        if state['grip'] is None or abs(q[5] - state['grip']) > 0.02:
            a.gripper(float(q[5]))
            state['grip'] = float(q[5])
        state['k'] = k + 1
    a.create_timer(1.0 / FPS, tick)
    while state['k'] < len(actions):
        rclpy.spin_once(a, timeout_sec=0.05)
    a.spin_for(1.5)
    n = pp.count_in_bed(a.parts.get())
    print(f'replay done: {n} part(s) in bed ->', 'OK' if n else 'FAIL')


if __name__ == '__main__':
    main()
