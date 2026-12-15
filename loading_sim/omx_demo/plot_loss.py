"""Live plot of lerobot-train loss from its log (lines 'step:200 ... loss:6.769 ... l1_loss:... kld_loss:...').

    python3 plot_loss.py <train log> [<more logs> ...] [total steps]     (system python: it has matplotlib)
The window re-reads the logs every 10 s. With several logs (a run resumed from a checkpoint),
a later log replaces the earlier one's points from the same step on.
"""
import re
import sys

import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation

ARGS = sys.argv[1:]
STEPS_TOTAL = int(ARGS.pop()) if ARGS and ARGS[-1].isdigit() else None
LOGS = ARGS
PAT = re.compile(r'step:(\d+(?:\.\d+)?)(K?) .*?loss:([\d.]+).*?l1_loss:([\d.]+) kld_loss:([\d.]+)')


LOG_FREQ = 200   # lerobot-train default log_freq


def read():
    """The log rounds big steps ('step:5K'), so count log lines instead: a run starts at
    (total steps - the run's tqdm total), e.g. 0, or 5000 when resumed from checkpoint 5000,
    and logs every LOG_FREQ steps. A later run replaces earlier points from its start on."""
    rows = []
    for log in LOGS:
        with open(log, errors='ignore') as f:
            text = f.read().replace('\r', '\n')
        for run in text.split('Start offline training')[1:]:
            m = re.search(r'\| *\d+/(\d+) \[', run)
            total = STEPS_TOTAL or 20000
            start = total - int(m[1]) if m else 0
            rows = [r for r in rows if r[0] <= start]
            k = 0
            for line in run.split('\n'):
                m = PAT.search(line)
                if m:
                    k += 1
                    rows.append((start + k * LOG_FREQ, float(m[3]), float(m[4]), float(m[5])))
    return rows


fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.5))
fig.canvas.manager.set_window_title('ACT training loss')


def draw(_):
    rows = read()
    if not rows:
        return
    s = [r[0] for r in rows]
    for ax in (ax1, ax2):
        ax.clear()
        ax.grid(alpha=0.3)
        ax.set_xlabel('step')
        if STEPS_TOTAL:
            ax.set_xlim(0, STEPS_TOTAL)
    ax1.plot(s, [r[1] for r in rows], color='tab:blue')
    ax1.set_yscale('log')
    ax1.set_title(f'total loss (now {rows[-1][1]:.3f})')
    ax2.plot(s, [r[2] for r in rows], label='l1 (action error)', color='tab:orange')
    ax2.plot(s, [r[3] for r in rows], label='kld', color='tab:green')
    ax2.set_title(f'parts (step {int(s[-1])})')
    ax2.legend()
    fig.tight_layout()


anim = FuncAnimation(fig, draw, interval=10000, cache_frame_data=False)
draw(None)
plt.show()
